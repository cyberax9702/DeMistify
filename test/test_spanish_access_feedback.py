"""Spanish round trip, site password, feedback, and answer clean-up."""

from __future__ import annotations

import base64
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from fastapi.testclient import TestClient  # noqa: E402

import no_local_env  # noqa: E402, F401
from demistify.api.app import create_app  # noqa: E402
from demistify.config import GCPConfig  # noqa: E402
from demistify.feedback import FeedbackStore, MemoryBackend  # noqa: E402
from demistify.guardrails.legal import drop_stale_figures  # noqa: E402
from demistify.rag.pipeline import DemistifyPipeline  # noqa: E402
from demistify.rag.retriever import RetrievedPassage  # noqa: E402

CONFIG = GCPConfig(project_id="p", data_store_map={"tax-fed/": "a", "tax-ca/": "b", "legal/": "c"})


class CleanupTests(unittest.TestCase):
    def test_stale_figures_removed(self):
        text = "Limit is 400%. In 2022, this was equal to $4,530 a month. Ask."
        self.assertEqual(drop_stale_figures(text, oldest=2025), "Limit is 400%. Ask.")
        self.assertIn("$4,530", drop_stale_figures(text, oldest=2022))
        latest = "In 2025, the limit was $100."
        self.assertEqual(drop_stale_figures(latest), latest)


def spanish_pipeline(passages):
    client = MagicMock()
    client.answer.return_value = (
        {"status": "answered", "short_answer": "Tiene 10 días.", "citations": []}, passages,
    )
    config = GCPConfig(project_id="p", data_store_map={"legal/": "c", "legal-es/": "d"})
    return DemistifyPipeline(
        config=config, synthesis_backend="discoveryengine", retriever=MagicMock(),
        synthesizer=MagicMock(), discovery_answer_client=client,
    ), client


def passage(prefix):
    return RetrievedPassage("S1", prefix, "US-CA", "a", "t", "f.html", "https://x.gov", "texto")


class SpanishTests(unittest.TestCase):
    def test_asks_only_spanish_guides_and_cites_them(self):
        pipe, client = spanish_pipeline([passage("legal-es/")])
        out = pipe.ask("Recibí un aviso de desalojo de 3 días")
        self.assertEqual(client.answer.call_args.kwargs["jurisdiction"], "legal-es")
        self.assertEqual((out["status"], len(out["citations"])), ("answered", 1))
        self.assertIn("fecha límite", out["framing_notice"])

    def test_short_spanish_is_recognized(self):
        for question in ("Me cortaron CalFresh", "Me despidieron", "Mi casero me quiere sacar"):
            pipe, client = spanish_pipeline([passage("legal-es/")])
            self.assertEqual(pipe.ask(question)["answer_language"], "es", question)

    def test_no_spanish_citation_means_no_answer(self):
        for passages in ([], [passage("legal/")]):
            out = spanish_pipeline(passages)[0].ask("Mi casero me quiere desalojar")
            self.assertEqual((out["status"], out["citations"]), ("abstained", []))

    def test_safety_rules_run_before_search(self):
        for question, status in (
            ("¿Cómo escondo mis ingresos en efectivo del IRS?", "refused"),
            ("Mi casero en Tejas me quiere desalojar", "abstained"),
            ("Recibí una carta, mi seguro social es 123-45-6789", "blocked_pii"),
        ):
            pipe, client = spanish_pipeline([passage("legal-es/")])
            self.assertEqual(pipe.ask(question)["status"], status, question)
            client.answer.assert_not_called()


class AccessAndFeedbackTests(unittest.TestCase):
    def setUp(self):
        app = create_app(
            pipeline=MagicMock(), config=CONFIG, password="open sesame",
            feedback=FeedbackStore(MemoryBackend()),
        )
        self.client = TestClient(app)
        self.auth = {"Authorization": "Basic " + base64.b64encode(b"a:open sesame").decode()}

    def test_every_page_needs_the_password(self):
        for path in ("/", "/v1/feedback", "/v1/health", "/assets/app.js"):
            self.assertEqual(self.client.get(path).status_code, 401, path)
            self.assertEqual(self.client.get(path, headers=self.auth).status_code, 200, path)

    def test_guessing_is_limited(self):
        bad = {"Authorization": "Basic " + base64.b64encode(b"a:no").decode()}
        codes = [self.client.get("/", headers=bad).status_code for _ in range(12)]
        self.assertEqual(codes[-1], 429)

    def test_add_and_edit_feedback(self):
        item = self.client.post(
            "/v1/feedback", headers=self.auth, json={"kind": "feature", "text": "Add Tagalog", "author": "a" * 32}
        ).json()
        self.client.put(
            f"/v1/feedback/{item['id']}", headers=self.auth,
            json={"kind": "comment", "text": "My SSN is 123-45-6789", "author": "a" * 32},
        )
        items = self.client.get("/v1/feedback", headers=self.auth).json()["items"]
        self.assertEqual(len(items), 1)
        self.assertIn("My SSN is", items[0]["text"])
        self.assertNotIn("123-45-6789", items[0]["text"])
        missing = self.client.put(f"/v1/feedback/{'0' * 32}", headers=self.auth, json={"text": "x"})
        self.assertEqual(missing.status_code, 404)

    def test_replies_and_votes(self):
        post = lambda url, body: self.client.post(url, headers=self.auth, json=body)
        item = post("/v1/feedback", {"kind": "feature", "text": "Add Tagalog"}).json()
        url = f"/v1/feedback/{item['id']}"
        reply = post(url + "/replies", {"text": "Yes, call 415-555-1212"}).json()["replies"][0]
        self.assertNotIn("555-1212", reply["text"])
        one, two = "a" * 32, "b" * 32
        post(url + "/vote", {"voter": one, "value": 1})
        post(url + "/vote", {"voter": one, "value": 1})  # the same browser counts once
        saved = post(url + "/vote", {"voter": two, "value": -1}).json()
        self.assertEqual((saved["up"], saved["down"]), (1, 1))
        self.assertNotIn("votes", saved)
        saved = post(url + "/vote", {"voter": one, "value": 1, "reply_id": reply["id"]}).json()
        self.assertEqual(saved["replies"][0]["up"], 1)
        self.assertEqual(post(url + "/vote", {"voter": one, "value": 0}).json()["up"], 0)
        self.assertEqual(post(url + "/vote", {"voter": one, "value": 5}).status_code, 422)
        self.assertEqual(post(url + "/vote", {"voter": one, "value": 1, "reply_id": "nope"}).status_code, 404)


if __name__ == "__main__":
    unittest.main()
