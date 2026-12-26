"""The bill can't run away: calls per question, questions per visitor, and calls per day."""

from __future__ import annotations

import json
import unittest
from unittest import mock
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from google.api_core import exceptions as gcp_exceptions

import no_local_env  # noqa: F401
from demistify.api.app import create_app
from demistify.feedback import MemoryBackend
from demistify.limits import (
    DailyCalls,
    DailyLimitReached,
    DistinctPerDay,
    SlidingWindowRateLimiter,
    network,
)
from test_answer_safety import CONFIG, FEDERAL, Search


class CallsPerQuestion(unittest.TestCase):
    def setUp(self):
        sleep = mock.patch("demistify.rag.discovery_answer.time.sleep")
        self.sleep = sleep.start()
        self.addCleanup(sleep.stop)

    def test_a_busy_google_costs_three_calls_at_most(self):
        for q in ("What was the IRA limit for 2026?", "I was fired and they owe me tax refund money for 2026"):
            with self.subTest(q=q):
                search = Search(files=("tax-fed/p590a.pdf",), years="2024 2025 2026")
                search.google.answer_query.side_effect = gcp_exceptions.ResourceExhausted("quota")
                with self.assertRaises(Exception):
                    search.ask(q)
                self.assertEqual(search.google.answer_query.call_count, 3)

    def test_unanswered_statements_cost_three_calls_at_most(self):
        # Without a cap this is asked as written, reworded, then both again for the 2025 forms
        search = Search(cited=(), files=("tax-fed/p590a.pdf",), years="2024 2025 2026")
        self.assertEqual(search.ask("Tell me the IRA limit for 2026")["status"], "abstained")
        self.assertEqual(search.google.answer_query.call_count, 3)

    def test_no_call_starts_when_time_is_nearly_up(self):
        clock = iter([0.0] + [41.0] * 50)
        search = Search(cited=())
        with mock.patch("demistify.limits.time.monotonic", lambda: next(clock)):
            search.ask("I was fired and they kept my wages")
        self.assertEqual(search.google.answer_query.call_count, 1)

    def test_each_call_gets_only_the_time_that_is_left(self):
        search = Search()
        search.ask("Can my landlord evict me?")
        self.assertLessEqual(search.google.answer_query.call_args.kwargs["timeout"], 45)


class CallsPerDay(unittest.TestCase):
    def take(self, *servers, tries=200):
        made = 0
        for i in range(tries):
            try:
                servers[i % len(servers)].take()
                made += 1
            except DailyLimitReached:
                pass
        return made

    def test_all_servers_share_one_total(self):
        backend = MemoryBackend()
        servers = [DailyCalls(50, backend, day=lambda: "2026-12-26") for _ in range(3)]
        self.assertEqual(self.take(*servers), 50)

    def test_a_restart_does_not_reset_it_and_a_new_day_does(self):
        backend, today = MemoryBackend(), ["2026-12-26"]
        day = lambda: today[0]  # noqa: E731
        self.assertEqual(self.take(DailyCalls(40, backend, day=day)), 40)
        self.assertEqual(self.take(DailyCalls(40, backend, day=day)), 0)
        today[0] = "2026-12-27"
        self.assertEqual(self.take(DailyCalls(40, backend, day=day)), 40)

    def test_with_storage_down_each_server_keeps_to_its_share(self):
        backend = MagicMock()
        backend.create.side_effect = gcp_exceptions.ServiceUnavailable("503")
        with self.assertLogs("demistify.limits", "ERROR"):
            self.assertEqual(self.take(DailyCalls(30, backend)), 10)

    def test_the_site_says_so_and_still_shows_crisis_lines(self):
        search = Search(files=(FEDERAL,))
        search.pipeline.daily_calls = DailyCalls(1, MemoryBackend())
        client = TestClient(create_app(pipeline=search.pipeline, config=CONFIG, password=""))
        ask = lambda q: client.post("/v1/ask", json={"question": q})  # noqa: E731
        self.assertEqual(ask("How do I dispute a debt?").status_code, 200)
        with self.assertLogs("demistify", "ERROR"):
            over = ask("How do I stop a debt collector?")
        self.assertEqual(over.status_code, 503)
        self.assertIn("tomorrow", over.json()["detail"])
        self.assertEqual(search.google.answer_query.call_count, 1)
        self.assertEqual(ask("How do I dispute a debt?").headers["X-Demistify-Cache"], "HIT")
        self.assertIn("7233", ask("My husband hits me. Can I break my lease?").json()["crisis_notice"])


class QuestionsPerVisitor(unittest.TestCase):
    def test_one_address_has_a_daily_limit(self):
        with mock.patch.dict("os.environ", {"DAILY_QUESTIONS_PER_VISITOR": "2", "K_SERVICE": "x"}):
            client = TestClient(create_app(pipeline=Search(files=(FEDERAL,)).pipeline, config=CONFIG, password="p"),
                                headers={"Authorization": "Basic OnA="})

            def ask(q, address="198.51.100.7"):
                return client.post("/v1/ask", json={"question": q}, headers={"X-Forwarded-For": address})

            self.assertEqual([ask(f"How do I dispute debt {n}?").status_code for n in "abc"], [200, 200, 429])
            self.assertIn("today", ask("How do I dispute debt d?").json()["detail"])
            self.assertEqual(ask("How do I dispute debt a?").status_code, 200)  # answered before, so free
            self.assertEqual(ask("How do I dispute debt e?", "198.51.100.8").status_code, 200)

    def test_an_ipv6_block_counts_as_one_visitor(self):
        self.assertEqual(network("2001:db8:1:2::1"), network("2001:db8:1:2:ffff::9"))
        self.assertNotEqual(network("2001:db8:1:2::1"), network("2001:db8:1:3::1"))
        self.assertEqual(network("::ffff:198.51.100.7"), "198.51.100.7")
        self.assertEqual((network("198.51.100.7"), network("testclient")), ("198.51.100.7", "testclient"))

    def test_the_address_list_shrinks_again(self):
        limiter = SlidingWindowRateLimiter(max_requests=5, window_seconds=60)
        for i in range(5000):
            limiter.allow(f"address {i}", now=float(i))
        self.assertLess(len(limiter._hits), 1100)

    def test_different_things_per_day(self):
        today = ["a"]
        votes = DistinctPerDay(2, day=lambda: today[0])
        self.assertEqual([votes.allow("ip", v) for v in "xyzx"], [True, True, False, True])
        today[0] = "b"
        self.assertTrue(votes.allow("ip", "z"))


class SharedCountStorage(unittest.TestCase):
    def test_a_new_day_never_overwrites_the_count(self):
        backend = MemoryBackend()
        backend.create("2026-12-26", json.dumps({"calls": 7}))
        backend.create("2026-12-26", json.dumps({"calls": 0}))
        self.assertEqual(json.loads(backend.read("2026-12-26")), {"calls": 7})


if __name__ == "__main__":
    unittest.main()
