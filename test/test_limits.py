"""The bill can't run away: calls per question, questions per visitor, and calls per day."""

from __future__ import annotations

import json
import threading
import unittest
from unittest import mock
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from google.api_core import exceptions as gcp_exceptions
from starlette.datastructures import Headers

import no_local_env  # noqa: F401
from demistify.api.app import client_address, create_app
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

    def test_with_storage_down_each_server_keeps_to_a_tenth(self):
        backend = MagicMock()
        backend.create.side_effect = gcp_exceptions.ServiceUnavailable("503")
        with self.assertLogs("demistify.limits", "ERROR"):
            self.assertEqual(self.take(DailyCalls(100, backend)), 10)

    def test_calls_made_during_an_outage_are_added_to_the_count(self):
        backend, clock = MemoryBackend(), [0.0]
        with mock.patch("demistify.limits.time.monotonic", lambda: clock[0]):
            server = DailyCalls(100, backend, day=lambda: "2026-12-26")
            with mock.patch.object(backend, "update", side_effect=OSError), self.assertLogs("demistify.limits", "ERROR"):
                self.assertEqual(self.take(server), 10)
            clock[0] = 61.0
            for _ in range(30):
                server.take()
            server._left = 0
            clock[0] = 200.0  # a second outage the same day gets its own tenth
            with mock.patch.object(backend, "update", side_effect=OSError), self.assertLogs("demistify.limits", "ERROR"):
                self.assertEqual(self.take(server), 10)
            clock[0] = 300.0
            made = 10 + 30 + 10 + self.take(server)
            self.assertLessEqual(made, 100)
            self.assertGreater(made, 80)

    def test_servers_that_start_and_stop_do_not_use_up_a_quiet_day(self):
        backend = MemoryBackend()
        for _ in range(100):
            DailyCalls(1000, backend, day=lambda: "2026-12-26").take()
        self.assertEqual(json.loads(backend.read("2026-12-26")), {"calls": 100})

    def test_a_busy_server_saves_the_count_less_often(self):
        backend = MemoryBackend()
        server = DailyCalls(1000, backend, day=lambda: "2026-12-26")
        with mock.patch.object(backend, "update", wraps=backend.update) as update:
            self.take(server, tries=100)
        self.assertLess(update.call_count, 15)

    def test_calls_left_over_from_yesterday_are_not_used_today(self):
        backend, today = MemoryBackend(), ["2026-12-26"]
        server = DailyCalls(1000, backend, day=lambda: today[0])
        self.take(server, tries=20)
        today[0] = "2026-12-27"
        server.take()
        self.assertGreaterEqual(json.loads(backend.read("2026-12-27"))["calls"], 1)

    def test_many_people_at_once_never_pass_the_limit(self):
        backend, lock = MemoryBackend(), threading.Lock()
        plain = backend.update

        def one_at_a_time(key, change):  # as the bucket does
            with lock:
                return plain(key, change)

        backend.update = one_at_a_time
        servers = [DailyCalls(200, backend, day=lambda: "2026-12-26") for _ in range(3)]
        made = []

        def visitor(server):
            for _ in range(20):
                try:
                    server.take()
                    made.append(1)
                except DailyLimitReached:
                    pass

        threads = [threading.Thread(target=visitor, args=(servers[n % 3],)) for n in range(30)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(len(made), 200)

    def test_the_real_site_counts_in_the_shared_bucket_and_does_not_wait_long_for_it(self):
        with mock.patch.dict("os.environ", {"DAILY_SEARCH_LIMIT": "77", "FEEDBACK_BUCKET": "made-up"}), \
                mock.patch("google.cloud.storage.Client"), mock.patch("demistify.api.app.DemistifyPipeline") as pipeline:
            create_app(config=CONFIG, password="p")
        daily = pipeline.call_args.kwargs["daily_calls"]
        self.assertEqual((daily.limit, daily.backend.folder), (77, "usage"))
        self.assertEqual(daily.backend.wait, {"timeout": 3, "retry": None})

    def test_spanish_questions_count_too(self):
        search = Search(files=("legal-es/es-cdss-pub13.pdf",))
        backend = MemoryBackend()
        search.pipeline.daily_calls = DailyCalls(50, backend, day=lambda: "2026-12-26")
        search.ask("¿Cómo pido una audiencia de CalFresh?")
        self.assertEqual(json.loads(backend.read("2026-12-26")), {"calls": 1})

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


class CallsPerVisitor(unittest.TestCase):
    def test_a_costly_question_counts_for_every_call_it_makes(self):
        search = Search(cited=(), files=("tax-fed/p590a.pdf",), years="2024 2025 2026")
        with mock.patch.dict("os.environ", {"DAILY_SEARCHES_PER_VISITOR": "3"}):
            client = TestClient(create_app(pipeline=search.pipeline, config=CONFIG, password=""))
        ask = lambda q: client.post("/v1/ask", json={"question": q}).status_code  # noqa: E731
        self.assertEqual(ask("Tell me the IRA limit for 2026"), 200)
        self.assertEqual(search.google.answer_query.call_count, 3)
        self.assertEqual(ask("Can my landlord evict me?"), 429)

    def test_half_an_emoji_is_dropped(self):
        client = TestClient(create_app(pipeline=Search(files=(FEDERAL,)).pipeline, config=CONFIG, password=""))
        sent = client.post("/v1/ask", content=b'{"question": "How do I dispute a debt? \\ud83d"}', headers={"Content-Type": "application/json"})
        self.assertEqual(sent.status_code, 200)

    def test_the_address_google_adds_last_is_the_one_that_counts(self):
        request = MagicMock()
        request.headers = Headers(raw=[(b"x-forwarded-for", b"1.1.1.1"), (b"x-forwarded-for", b"2.2.2.2, 198.51.100.7")])
        with mock.patch.dict("os.environ", {"K_SERVICE": "x"}):
            self.assertEqual(client_address(request), "198.51.100.7")

    def test_one_address_has_a_daily_limit(self):
        with mock.patch.dict("os.environ", {"DAILY_SEARCHES_PER_VISITOR": "2", "K_SERVICE": "x"}):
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
