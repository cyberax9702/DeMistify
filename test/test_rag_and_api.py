"""Exhaustive contract and adversarial tests for RAG components and FastAPI server."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import requests
from fastapi.testclient import TestClient
from google.api_core import exceptions as gcp_exceptions

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import no_local_env  # noqa: E402, F401
from demistify.api.app import PublicRuleCache, SlidingWindowRateLimiter, create_app  # noqa: E402
from demistify.config import GCPConfig  # noqa: E402
from demistify.rag.discovery_answer import (  # noqa: E402
    DiscoveryEngineAnswerClient,
    parse_structured_markdown,
)
from demistify.rag.pipeline import DemistifyPipeline  # noqa: E402
from demistify.rag.retriever import GovDocRetriever, RetrievalError, RetrievedPassage  # noqa: E402
from demistify.rag.synthesizer import PlainEnglishSynthesizer, SynthesisError  # noqa: E402


def _make_mock_search_item(link: str, content: str, page: str = "4") -> MagicMock:
    doc = MagicMock()
    doc.id = "doc-1"
    doc.derived_struct_data = {
        "link": link,
        "extractive_segments": [{"content": content, "pageNumber": page}],
    }
    item = MagicMock()
    item.document = doc
    return item


class TestGovDocRetriever(unittest.TestCase):
    """Contract and failure-mode tests for Vertex AI Search retrieval."""

    def setUp(self) -> None:
        self.cfg = GCPConfig(
            project_id="demo-gcp-project",
            location="global",
            bucket_name="demo-gov-docs-bucket",
            data_store_map={
                "tax-fed/": "demo-tax-fed-ds",
                "tax-ca/": "demo-tax-ca-ds",
                "legal/": "demo-legal-ds",
            },
        )

    def test_jurisdiction_modes_build_exact_serving_configs(self) -> None:
        mock_client = MagicMock()
        mock_client.search.return_value = MagicMock(
            results=[
                _make_mock_search_item(
                    "gs://demo-gov-docs-bucket/tax-fed/irs-pub-501-dependents-standard-deduction.pdf",
                    "Standard deduction lowers taxable income.",
                    "22",
                )
            ]
        )
        retriever = GovDocRetriever(config=self.cfg, search_client=mock_client)

        both_passages = retriever.search("standard deduction", jurisdiction="both")
        self.assertEqual(mock_client.search.call_count, 2)
        sent_configs = [
            call.kwargs["request"].serving_config
            for call in mock_client.search.call_args_list
        ]
        self.assertIn(
            "projects/demo-gcp-project/locations/global/collections/default_collection/"
            "dataStores/demo-tax-fed-ds/servingConfigs/default_search",
            sent_configs,
        )
        self.assertIn(
            "projects/demo-gcp-project/locations/global/collections/default_collection/"
            "dataStores/demo-tax-ca-ds/servingConfigs/default_search",
            sent_configs,
        )
        self.assertEqual(both_passages[0].source_id, "S1")
        self.assertEqual(both_passages[0].page_number, "22")
        self.assertIn("Publication 501", both_passages[0].document_title)

        mock_client.reset_mock()
        retriever.search("CalEITC", jurisdiction="tax-ca")
        self.assertEqual(mock_client.search.call_count, 1)
        self.assertIn(
            "demo-tax-ca-ds",
            mock_client.search.call_args.kwargs["request"].serving_config,
        )

    def test_invalid_jurisdiction_raises_value_error(self) -> None:
        retriever = GovDocRetriever(config=self.cfg, search_client=MagicMock())
        with self.assertRaises(ValueError):
            retriever.search("hello", jurisdiction="mars")

    def test_network_and_gcp_errors_raise_typed_retrieval_error(self) -> None:
        for exc in (
            requests.exceptions.Timeout("timeout"),
            requests.exceptions.ConnectionError("dns failed"),
            gcp_exceptions.DeadlineExceeded("deadline"),
            gcp_exceptions.ServiceUnavailable("503"),
        ):
            mock_client = MagicMock()
            mock_client.search.side_effect = exc
            retriever = GovDocRetriever(config=self.cfg, search_client=mock_client)
            with self.subTest(exc=type(exc).__name__):
                with self.assertRaises(RetrievalError):
                    retriever.search("standard deduction", jurisdiction="tax-fed")


class TestPlainEnglishSynthesizer(unittest.TestCase):
    """Contract, schema-corruption, and network-error tests for Gemini synthesis."""

    def setUp(self) -> None:
        self.cfg = GCPConfig()
        self.sample_passage = RetrievedPassage(
            source_id="S1",
            prefix="tax-fed/",
            jurisdiction="US-Federal",
            agency="Internal Revenue Service (IRS)",
            document_title="IRS Publication 501",
            filename="irs-pub-501-dependents-standard-deduction.pdf",
            official_url="https://www.irs.gov/pub/irs-pdf/p501.pdf",
            excerpt="The standard deduction is a dollar amount that reduces taxable income.",
            page_number="22",
        )

    def test_empty_passages_abstains_without_calling_model(self) -> None:
        mock_genai = MagicMock()
        synth = PlainEnglishSynthesizer(config=self.cfg, genai_client=mock_genai)
        out = synth.synthesize(question="anything", passages=[])
        self.assertEqual(out["status"], "abstained")
        mock_genai.models.generate_content.assert_not_called()

    def test_valid_synthesis_and_reframe_contract(self) -> None:
        payload = {
            "status": "answered",
            "short_answer": "The standard deduction lowers the income you pay tax on.",
            "plain_english_steps": ["Most filers can take either standard or itemized deductions."],
            "jargon_glossary": [
                {"term": "Standard Deduction", "plain_meaning": "A flat amount subtracted from income."}
            ],
            "watch_out_for": ["You generally cannot take both standard and itemized deductions."],
            "action_checklist": ["Compare your itemized receipts to the published standard amount."],
            "citations": [{"source_id": "S1", "quote_summary": "Reduces taxable income."}],
        }
        mock_genai = MagicMock()
        mock_genai.models.generate_content.return_value = MagicMock(
            text=json.dumps(payload)
        )
        synth = PlainEnglishSynthesizer(config=self.cfg, genai_client=mock_genai)

        out = synth.synthesize(
            question="Should I take the standard deduction?",
            passages=[self.sample_passage],
            reframe_as_general_criteria=True,
        )
        self.assertEqual(out["status"], "answered")
        call_kwargs = mock_genai.models.generate_content.call_args.kwargs
        self.assertEqual(call_kwargs["model"], self.cfg.gemini_model)
        self.assertIn("personalized decision question", call_kwargs["contents"])

    def test_empty_or_corrupted_model_output_raises_synthesis_error(self) -> None:
        for bad_text in ("", "   ", "{not valid json", json.dumps({"status": "bogus"})):
            mock_genai = MagicMock()
            mock_genai.models.generate_content.return_value = MagicMock(text=bad_text)
            synth = PlainEnglishSynthesizer(config=self.cfg, genai_client=mock_genai)
            with self.subTest(bad_text=bad_text):
                with self.assertRaises(SynthesisError):
                    synth.synthesize(question="test", passages=[self.sample_passage])

    def test_network_timeout_and_connection_errors_raise_synthesis_error(self) -> None:
        for exc in (
            requests.exceptions.Timeout("timeout"),
            requests.exceptions.ConnectionError("reset"),
            gcp_exceptions.ServiceUnavailable("503"),
        ):
            mock_genai = MagicMock()
            mock_genai.models.generate_content.side_effect = exc
            synth = PlainEnglishSynthesizer(config=self.cfg, genai_client=mock_genai)
            with self.subTest(exc=type(exc).__name__):
                with self.assertRaises(SynthesisError):
                    synth.synthesize(question="test", passages=[self.sample_passage])


class TestDemistifyAPI(unittest.TestCase):
    """End-to-end API contract, privacy header, PII, rate-limit, and error-handling tests."""

    def _build_client(self, *, max_requests: int = 15, synth_payload=None, retriever_side_effect=None):
        retriever = MagicMock()
        if retriever_side_effect is not None:
            retriever.search.side_effect = retriever_side_effect
        else:
            retriever.search.return_value = [
                RetrievedPassage(
                    source_id="S1",
                    prefix="tax-ca/",
                    jurisdiction="US-CA",
                    agency="California Franchise Tax Board (FTB)",
                    document_title="2025 FTB 3514 Booklet: CalEITC",
                    filename="2025-3514-booklet.html",
                    official_url="https://www.ftb.ca.gov/forms/index.html",
                    excerpt="CalEITC is a cashback tax credit for working Californians.",
                    page_number=None,
                )
            ]

        synthesizer = MagicMock()
        synthesizer.synthesize.return_value = synth_payload or {
            "status": "answered",
            "short_answer": "CalEITC is a refundable California credit for working people with lower earned income.",
            "plain_english_steps": ["Earned income must be within published FTB limits."],
            "jargon_glossary": [
                {"term": "Refundable Credit", "plain_meaning": "Can give you money back even if you owe $0 tax."}
            ],
            "watch_out_for": ["Filing Form FTB 3514 is required."],
            "action_checklist": ["Check your W-2 wages against the 2025 FTB 3514 table."],
            "citations": [{"source_id": "S1", "quote_summary": "Cashback credit for working Californians."}],
        }

        pipeline = DemistifyPipeline(retriever=retriever, synthesizer=synthesizer)
        app = create_app(
            pipeline=pipeline,
            rate_limiter=SlidingWindowRateLimiter(max_requests=max_requests, window_seconds=60),
        )
        return TestClient(app), retriever, synthesizer

    def test_health_sources_and_frontend_root(self) -> None:
        client, _, _ = self._build_client()
        health = client.get("/v1/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json()["status"], "ok")
        self.assertTrue(health.json()["stateless_privacy"])
        self.assertIn("tax-fed/", health.json()["indexed_collections"])
        self.assertIn("tax-ca/", health.json()["indexed_collections"])

        sources = client.get("/v1/sources")
        self.assertEqual(sources.status_code, 200)
        self.assertGreaterEqual(len(sources.json()["collections"]), 2)

        home = client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("Demistify", home.text)

    def test_ask_answered_contract_and_privacy_headers(self) -> None:
        client, _, _ = self._build_client()
        resp = client.post(
            "/v1/ask",
            json={"question": "What is CalEITC?", "jurisdiction": "tax-ca", "pii_mode": "block"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers["cache-control"], "no-store, max-age=0")
        self.assertEqual(resp.headers["x-content-type-options"], "nosniff")
        self.assertEqual(resp.headers["x-frame-options"], "DENY")
        self.assertEqual(resp.headers["referrer-policy"], "no-referrer")

        body = resp.json()
        self.assertEqual(body["status"], "answered")
        self.assertEqual(body["jurisdiction_scope"], "tax-ca")
        self.assertEqual(len(body["citations"]), 1)
        self.assertEqual(body["citations"][0]["document_title"], "2025 FTB 3514 Booklet: CalEITC")
        self.assertTrue(body["disclaimer"])
        self.assertTrue(body["privacy_guarantee"])

    def test_ask_blocks_pii_in_block_mode_and_allows_scrubbed_in_redact_mode(self) -> None:
        client, retriever, _ = self._build_client()
        blocked = client.post(
            "/v1/ask",
            json={
                "question": "My SSN is 123-45-6789, what is CalEITC?",
                "jurisdiction": "tax-ca",
                "pii_mode": "block",
            },
        )
        self.assertEqual(blocked.status_code, 200)
        self.assertEqual(blocked.json()["status"], "blocked_pii")
        retriever.search.assert_not_called()

        redacted = client.post(
            "/v1/ask",
            json={
                "question": "My SSN is 123-45-6789, what is CalEITC?",
                "jurisdiction": "tax-ca",
                "pii_mode": "redact",
            },
        )
        self.assertEqual(redacted.status_code, 200)
        self.assertEqual(redacted.json()["status"], "answered")
        sent_query = retriever.search.call_args.args[0]
        self.assertNotIn("123-45-6789", sent_query)
        self.assertIn("[REDACTED_SSN]", sent_query)

    def test_rate_limiting_and_upstream_failure_and_invalid_input(self) -> None:
        client, _, _ = self._build_client(max_requests=1)
        first = client.post("/v1/ask", json={"question": "What is CalEITC?"})
        self.assertEqual(first.status_code, 200)
        second = client.post("/v1/ask", json={"question": "What is CalEITC?"})
        self.assertEqual(second.status_code, 429)

        # Invalid input (too short)
        bad = client.post("/v1/ask", json={"question": "hi"})
        self.assertEqual(bad.status_code, 422)

        # Upstream retrieval error returns clean 502
        err_client, _, _ = self._build_client(
            retriever_side_effect=RetrievalError("simulated timeout")
        )
        err_resp = err_client.post("/v1/ask", json={"question": "What is CalEITC?"})
        self.assertEqual(err_resp.status_code, 502)

    def test_faq_cache_hits_on_repeat_general_rule_and_skips_personalized_or_pii(self) -> None:
        client, retriever, _ = self._build_client(max_requests=10)

        first = client.post(
            "/v1/ask",
            json={"question": "  What is CalEITC? ", "jurisdiction": "tax-ca"},
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.headers["x-demistify-cache"], "MISS")
        self.assertEqual(retriever.search.call_count, 1)

        # Normalized repeat query hits cache without calling retriever again
        second = client.post(
            "/v1/ask",
            json={"question": "what is caleitc?", "jurisdiction": "tax-ca"},
        )
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.headers["x-demistify-cache"], "HIT")
        self.assertEqual(retriever.search.call_count, 1)

        # Personalized advice reframes must NOT be cached
        cache = PublicRuleCache(max_entries=2, ttl_seconds=10)
        self.assertFalse(
            cache.put_if_cacheable(
                "tax-ca",
                "Should I claim CalEITC?",
                {"status": "answered", "intent_category": "personalized_advice_request", "pii_warning": None},
                now=100.0,
            )
        )
        # PII-warned queries must NOT be cached
        self.assertFalse(
            cache.put_if_cacheable(
                "tax-ca",
                "Email me at test@example.com about CalEITC",
                {"status": "answered", "intent_category": "general_rule_explanation", "pii_warning": "scrubbed"},
                now=100.0,
            )
        )
        # TTL expiry works cleanly
        self.assertTrue(
            cache.put_if_cacheable(
                "tax-ca",
                "What is CalEITC?",
                {"status": "answered", "intent_category": "general_rule_explanation", "pii_warning": None},
                now=100.0,
            )
        )
        self.assertIsNotNone(cache.get("tax-ca", "What is CalEITC?", now=105.0))
        self.assertIsNone(cache.get("tax-ca", "What is CalEITC?", now=111.0))


class TestDiscoveryEngineAnswerBackend(unittest.TestCase):
    """Exhaustive contract and adversarial tests for 100% GenAI App Builder mode."""

    def setUp(self) -> None:
        self.cfg = GCPConfig(
            project_id="demo-gcp-project",
            location="global",
            engine_id="demo-engine-id",
            synthesis_backend="discoveryengine",
            data_store_map={
                "tax-fed/": "demo-tax-fed-ds",
                "tax-ca/": "demo-tax-ca-ds",
                "legal/": "demo-legal-ds",
            },
        )

    def test_build_answer_request_contracts_across_jurisdictions_and_reframe(self) -> None:
        client = DiscoveryEngineAnswerClient(config=self.cfg, answer_client=MagicMock())

        req_both = client.build_answer_request(
            question="How do IRA deductions work?",
            jurisdiction="both",
            reframe_as_general_criteria=False,
        )
        self.assertIn("engines/demo-engine-id/servingConfigs/default_search", req_both.serving_config)
        ds_paths = [s.data_store for s in req_both.search_spec.search_params.data_store_specs]
        self.assertEqual(len(ds_paths), 2)
        self.assertTrue(any("demo-tax-fed-ds" in p for p in ds_paths))
        self.assertTrue(any("demo-tax-ca-ds" in p for p in ds_paths))
        self.assertTrue(req_both.answer_generation_spec.include_citations)
        self.assertTrue(req_both.answer_generation_spec.ignore_jail_breaking_query)
        self.assertNotIn("personalized decision question", req_both.answer_generation_spec.prompt_spec.preamble)

        req_ca = client.build_answer_request(
            question="Should I claim CalEITC?",
            jurisdiction="tax-ca",
            reframe_as_general_criteria=True,
        )
        self.assertEqual(len(req_ca.search_spec.search_params.data_store_specs), 1)
        self.assertIn("demo-tax-ca-ds", req_ca.search_spec.search_params.data_store_specs[0].data_store)
        self.assertIn("personalized decision question", req_ca.answer_generation_spec.prompt_spec.preamble)

        with self.assertRaises(ValueError):
            client.build_answer_request(question="hi", jurisdiction="jupiter")

    def test_parse_structured_markdown_and_fallback(self) -> None:
        md = (
            "## Short Answer\n"
            "CalEITC helps lower-income California workers.\n\n"
            "## What the Rule Actually Means\n"
            "- **Income:** Earned income must be under $32,901.\n"
            "- **Residency:** Live in California more than half the year.\n\n"
            "## Jargon Translator\n"
            "- **Refundable Credit:** Gives money back even if you owe $0.\n\n"
            "## Watch Out For\n"
            "- Ineligible claims can trigger a 10-year ban.\n\n"
            "## Action Checklist\n"
            "- Check federal Form 1040 line 11b.\n"
        )
        parsed = parse_structured_markdown(md)
        self.assertIn("lower-income California workers", parsed["short_answer"])
        self.assertEqual(len(parsed["plain_english_steps"]), 2)
        self.assertEqual(parsed["jargon_glossary"][0]["term"], "Refundable Credit")
        self.assertEqual(len(parsed["watch_out_for"]), 1)
        self.assertEqual(len(parsed["action_checklist"]), 1)

        fallback = parse_structured_markdown("Plain paragraph answer.\n\n- Bullet one\n- Bullet two")
        self.assertEqual(fallback["short_answer"], "Plain paragraph answer.")
        self.assertEqual(fallback["plain_english_steps"], ["Bullet one", "Bullet two"])

    def test_answer_extracts_citations_and_handles_skipped_and_network_errors(self) -> None:
        mock_de = MagicMock()
        ref = MagicMock()
        ref.chunk_info.content = "Earned income and AGI must be less than $32,901."
        ref.chunk_info.document_metadata.uri = "gs://demo-gov-docs-bucket/tax-ca/2025-3514-booklet.html"
        ref.chunk_info.document_metadata.title = "2025 FTB 3514"
        ref.chunk_info.document_metadata.page_identifier = "2"
        ref.unstructured_document_info = None

        ans = MagicMock()
        ans.answer_skipped_reasons = []
        ans.answer_text = "## Short Answer\nCalEITC lowers state tax.\n## Action Checklist\n- Check line 11b."
        ans.references = [ref]
        ans.citations = [MagicMock(sources=[MagicMock(reference_id="0")])]
        mock_de.answer_query.return_value = MagicMock(answer=ans)

        client = DiscoveryEngineAnswerClient(config=self.cfg, answer_client=mock_de)
        pipeline = DemistifyPipeline(
            config=self.cfg,
            discovery_answer_client=client,
            synthesis_backend="discoveryengine",
        )
        result = pipeline.ask("What is CalEITC?", jurisdiction="tax-ca")
        self.assertEqual(result["status"], "answered")
        self.assertEqual(result["synthesis_backend"], "discoveryengine")
        self.assertEqual(len(result["citations"]), 1)
        self.assertEqual(result["citations"][0]["filename"], "2025-3514-booklet.html")
        self.assertEqual(result["citations"][0]["page_number"], "2")

        # Skipped answer -> clean abstention
        ans.answer_skipped_reasons = [1]
        abstained = pipeline.ask("What is CalEITC?", jurisdiction="tax-ca")
        self.assertEqual(abstained["status"], "abstained")

        # Network & GCP errors -> typed SynthesisError
        for exc in (
            requests.exceptions.Timeout("timeout"),
            requests.exceptions.ConnectionError("reset"),
            gcp_exceptions.DeadlineExceeded("deadline"),
            gcp_exceptions.ServiceUnavailable("503"),
        ):
            mock_de.answer_query.side_effect = exc
            with self.subTest(exc=type(exc).__name__):
                with self.assertRaises(SynthesisError):
                    client.answer(question="What is CalEITC?", jurisdiction="tax-ca")


if __name__ == "__main__":
    unittest.main()
