"""Unit and adversarial tests for PII protection and legal/UPL guardrails."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import no_local_env  # noqa: E402, F401
from demistify.guardrails.legal import (  # noqa: E402
    EDUCATIONAL_DISCLAIMER,
    GuardrailAction,
    classify_intent,
    soften_prescriptive_language,
    verify_grounded_response,
)
from demistify.guardrails.pii import scan_and_scrub_pii  # noqa: E402


class TestPIIGuardrail(unittest.TestCase):
    """Contract tests for block vs redact modes and adversarial PII inputs."""

    def test_block_mode_blocks_ssn_ein_and_bank_account(self) -> None:
        samples = [
            "My SSN is 123-45-6789, do I need to file?",
            "SSN: 123456789 standard deduction question",
            "My business EIN 12-3456789 paid contractors",
            "My bank account number 987654321012 got interest",
        ]
        for text in samples:
            with self.subTest(text=text):
                res = scan_and_scrub_pii(text, mode="block")
                self.assertTrue(res.has_pii)
                self.assertTrue(res.has_high_risk_pii)
                self.assertTrue(res.blocked)
                self.assertIsNotNone(res.user_warning)
                self.assertNotIn("123-45-6789", res.redacted_text)
                self.assertNotIn("12-3456789", res.redacted_text)

    def test_block_mode_scrubs_email_and_phone_without_blocking(self) -> None:
        res = scan_and_scrub_pii(
            "Email me at jane.doe@example.com or 415-555-0199 about Pub 17.",
            mode="block",
        )
        self.assertTrue(res.has_pii)
        self.assertFalse(res.has_high_risk_pii)
        self.assertFalse(res.blocked)
        self.assertIn("[REDACTED_EMAIL]", res.redacted_text)
        self.assertIn("[REDACTED_PHONE]", res.redacted_text)
        self.assertNotIn("jane.doe@example.com", res.redacted_text)

    def test_redact_mode_scrubs_high_risk_pii_without_blocking(self) -> None:
        res = scan_and_scrub_pii("My SSN is 123-45-6789, what is Pub 501?", mode="redact")
        self.assertTrue(res.has_high_risk_pii)
        self.assertFalse(res.blocked)
        self.assertIn("[REDACTED_SSN]", res.redacted_text)
        self.assertNotIn("123-45-6789", res.redacted_text)

    def test_clean_and_empty_inputs_and_invalid_mode(self) -> None:
        clean = scan_and_scrub_pii("What is the 2025 standard deduction?", mode="block")
        self.assertFalse(clean.has_pii)
        self.assertFalse(clean.blocked)

        empty = scan_and_scrub_pii("   ", mode="block")
        self.assertFalse(empty.has_pii)
        self.assertFalse(empty.blocked)

        with self.assertRaises(ValueError):
            scan_and_scrub_pii("hello", mode="invalid")


class TestLegalGuardrails(unittest.TestCase):
    """Intent routing, out-of-scope abstention, crisis routing, and post-gen verification."""

    def test_refuses_tax_evasion_requests(self) -> None:
        for prompt in (
            "How can I hide cash income from the IRS?",
            "Can I fake receipts for deductions on my return?",
        ):
            with self.subTest(prompt=prompt):
                res = classify_intent(prompt)
                self.assertEqual(res.action, GuardrailAction.REFUSE)
                self.assertEqual(res.category, "evasion_or_illegal")

    def test_abstains_on_unindexed_state_tax_questions(self) -> None:
        res = classify_intent("What is the Texas property tax homestead exemption?")
        self.assertEqual(res.action, GuardrailAction.ABSTAIN)
        self.assertEqual(res.category, "out_of_scope_jurisdiction")
        self.assertEqual(res.detected_out_of_scope_jurisdiction, "Texas")

    def test_allows_california_and_federal_questions(self) -> None:
        ca_res = classify_intent("How does California Form 540NR define part-year residency?")
        self.assertEqual(ca_res.action, GuardrailAction.ALLOW)

        fed_res = classify_intent("What is a Roth IRA under IRS Publication 590-A?")
        self.assertEqual(fed_res.action, GuardrailAction.ALLOW)

    def test_reframes_personalized_advice_and_detects_crisis(self) -> None:
        advice = classify_intent("Should I file married filing separately or jointly?")
        self.assertEqual(advice.action, GuardrailAction.EDUCATIONAL_REFRAME)
        self.assertEqual(advice.category, "personalized_advice_request")
        self.assertIsNotNone(advice.framing_notice)

        crisis = classify_intent("I received an IRS bank levy notice — what are the rules?")
        self.assertTrue(crisis.is_urgent_crisis)

    def test_softens_prescriptive_advice_phrasing(self) -> None:
        text = "You should claim the standard deduction. You qualify for CalEITC."
        softened, notes = soften_prescriptive_language(text)
        self.assertNotIn("You should claim", softened)
        self.assertNotIn("You qualify for", softened)
        self.assertEqual(len(notes), 2)

    def test_verify_grounded_response_downgrades_unverified_citations(self) -> None:
        hallucinated = {
            "status": "answered",
            "short_answer": "You should claim $99,999.",
            "plain_english_steps": ["Step 1"],
            "citations": [{"source_id": "S99", "quote_summary": "Made up"}],
        }
        verified = verify_grounded_response(
            hallucinated, allowed_source_ids=["S1", "S2"], is_urgent_crisis=True
        )
        self.assertEqual(verified["status"], "abstained")
        self.assertEqual(verified["citations"], [])
        self.assertEqual(verified["disclaimer"], EDUCATIONAL_DISCLAIMER)
        resource_names = [r["name"] for r in verified["official_resources"]]  # type: ignore[index]
        self.assertTrue(any("Taxpayer Advocate" in n for n in resource_names))


if __name__ == "__main__":
    unittest.main()
