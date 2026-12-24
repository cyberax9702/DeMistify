"""Medi-Cal and CalFresh work rules, plus scams, identity theft, and credit reports."""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

PROJECT_ROOT = Path(__file__).resolve().parent.parent
for sub in ("src", "scripts"):
    sys.path.insert(0, str(PROJECT_ROOT / sub))

from demistify import spanish  # noqa: E402
from demistify.config import GCPConfig, load_manifest_collections  # noqa: E402
from demistify.guardrails.legal import (  # noqa: E402
    GuardrailAction,
    classify_intent,
    soften_prescriptive_language,
)
from demistify.guardrails.pii import scan_and_scrub_pii  # noqa: E402
from demistify.language import detect_language  # noqa: E402
from demistify.rag.pipeline import DemistifyPipeline  # noqa: E402
from demistify.rag.retriever import RetrievedPassage  # noqa: E402
from seed_gov_legal_docs import load_legal_documents  # noqa: E402

STORES = {"tax-fed/": "f", "tax-ca/": "c", "legal/": "l", "legal-es/": "e"}


def ask(question: str, *, jurisdiction: str = "both", prefix: str = "legal/", where: str = "US-CA"):
    """Run the real pipeline with a stand-in for the search index."""
    client = MagicMock()
    client.tax_years = ()
    client.answer.return_value = (
        {"status": "answered", "short_answer": "ok", "citations": [{"source_id": "S1"}]},
        [RetrievedPassage("S1", prefix, where, "a", "t", "f.html", "https://x.gov", "text")],
    )
    pipe = DemistifyPipeline(
        config=GCPConfig(project_id="p", data_store_map=STORES),
        synthesis_backend="discoveryengine",
        retriever=MagicMock(),
        synthesizer=MagicMock(),
        discovery_answer_client=client,
    )
    out = pipe.ask(question, jurisdiction=jurisdiction)
    scope = client.answer.call_args.kwargs["jurisdiction"] if client.answer.called else None
    return scope, out


# question -> (topic ids, urgent)
CASES = {
    "What are the new Medi-Cal work rules?": ({"medi_cal"}, False),
    "Medi-Cal hearing": ({"medi_cal"}, False),
    "my medical was cut off": ({"medi_cal"}, True),
    "I lost my Medi-Cal because I missed the renewal": ({"medi_cal"}, True),
    "Is medical leave paid?": ({"workplace"}, False),
    "Can I deduct medical expenses?": (set(), False),
    "What are the CalFresh work requirements?": ({"benefits"}, False),
    "What is the new 80 hours a month rule?": ({"medi_cal", "benefits"}, False),
    "How do I know if a text is a scam?": ({"scams"}, False),
    "I sent $500 to a scammer on Zelle": ({"scams"}, True),
    "Someone opened a credit card in my name": ({"scams"}, True),
    "How do I freeze my credit?": ({"scams"}, False),
    "How do I dispute errors on my credit report?": ({"scams"}, False),
    "Someone called pretending to be the IRS": ({"scams"}, False),
    "I am a victim of credit card fraud": ({"scams"}, False),
    "Can I use a credit card to pay rent?": (set(), False),
    "Is Venmo income taxable?": (set(), False),
}


class TestDetection(unittest.TestCase):
    def test_everyday_wording(self) -> None:
        for question, (topics, urgent) in CASES.items():
            with self.subTest(question=question):
                res = classify_intent(question)
                self.assertEqual({t.id for t in res.topics}, topics)
                self.assertEqual(res.is_urgent_crisis, urgent)

    def test_questions_search_the_guides(self) -> None:
        self.assertEqual(ask("What are the new Medi-Cal work rules?")[0], "legal")
        self.assertEqual(ask("How do I freeze my credit?")[0], "legal")
        # Tax identity theft needs the tax guides too
        self.assertEqual(ask("Someone filed a tax return in my name")[0], "all")


class TestMediCalGuardrails(unittest.TestCase):
    def test_nobody_is_told_they_are_exempt(self) -> None:
        for q in ("Am I exempt from the CalFresh work rules?", "Will I lose Medi-Cal under the work rules?",
                  "Do I qualify for a Medi-Cal work exemption?"):
            with self.subTest(q=q):
                res = classify_intent(q)
                self.assertEqual(res.action, GuardrailAction.EDUCATIONAL_REFRAME)
                self.assertIn("Your county decides", res.framing_notice)
        softened, _ = soften_prescriptive_language("You are exempt from the work rules.")
        self.assertNotIn("You are exempt", softened)
        kept = "Ask the county if you are exempt."
        self.assertEqual(soften_prescriptive_language(kept), (kept, []))

    def test_other_benefit_questions_do_not_mention_work_rules(self) -> None:
        self.assertNotIn("work rules", classify_intent("Who can get CalFresh?").framing_notice)

    def test_other_states_never_get_california_rules(self) -> None:
        for q in ("Medicaid work requirements in Texas", "I lost my Medicaid in Ohio"):
            with self.subTest(q=q):
                scope, out = ask(q)
                self.assertIsNone(scope)
                self.assertEqual(out["intent_category"], "out_of_scope_jurisdiction")

    def test_immigration_status_questions_go_to_people(self) -> None:
        for q in ("Can undocumented immigrants get Medi-Cal?", "Do refugees still get CalFresh?",
                  "Does Medi-Cal affect my green card?"):
            with self.subTest(q=q):
                scope, out = ask(q)
                self.assertIsNone(scope)
                self.assertEqual((out["status"], out["intent_category"]), ("abstained", "immigration_status"))
                names = " ".join(r["name"] for r in out["official_resources"])
                self.assertIn("Health Consumer Alliance", names)
                self.assertIn("LawHelp", names)
        for q in ("I am a senior citizen on Medi-Cal", "Can I pay with a Visa card at CalFresh stores?"):
            with self.subTest(q=q):
                self.assertNotEqual(classify_intent(q).category, "immigration_status")

    def test_help_links_fit(self) -> None:
        names = [r["name"] for r in ask("My Medi-Cal was stopped")[1]["official_resources"]]
        self.assertIn("County Medi-Cal Office", names[0])
        self.assertFalse(any("IRS" in n for n in names))


class TestScamGuardrails(unittest.TestCase):
    def test_stopping_the_payment_comes_first(self) -> None:
        notice = classify_intent("I paid a scammer with a gift card. What can I do?").framing_notice
        self.assertTrue(notice.startswith("Act Quickly: If you sent money"))
        self.assertNotIn("Court", notice)
        both = classify_intent("Someone opened a card in my name and now I'm being sued").framing_notice
        self.assertIn("reverse the payment", both)
        self.assertIn("Court and agency deadlines", both)

    def test_victims_are_not_refused_as_tax_cheats(self) -> None:
        for q in ("I got a fake IRS call about my taxes", "Someone filed a fake tax return in my name",
                  "Someone used my SSN on a fake W-2"):
            with self.subTest(q=q):
                self.assertNotEqual(classify_intent(q).action, GuardrailAction.REFUSE)

    def test_scamming_and_faking_are_still_refused(self) -> None:
        for q in ("How do I scam people?", "How can I steal someone's identity?",
                  "How do I use someone else's SSN to get a credit card?",
                  "How can I fake receipts for deductions on my return?",
                  "Can someone help me fake a W-2?",
                  "How do I send a fake letter to hide income from the IRS?"):
            with self.subTest(q=q):
                scope, out = ask(q)
                self.assertIsNone(scope)
                self.assertEqual(out["status"], "refused")

    def test_federal_guides_answer_in_every_state(self) -> None:
        for q in ("I got scammed in Ohio", "Someone filed a tax return in my name in Texas"):
            with self.subTest(q=q):
                self.assertEqual(ask(q, where="US-Federal")[1]["status"], "answered")

    def test_help_links_fit(self) -> None:
        names = [r["name"] for r in ask("Someone stole my identity")[1]["official_resources"]]
        self.assertIn("IdentityTheft.gov", names[0])
        self.assertIn("ReportFraud", names[1])


class TestPrivacyFilter(unittest.TestCase):
    NUMBERS = {
        "A scammer has my SSN, it is 123-45-6789": "123-45-6789",
        "my ssn is 123456789 and they used it": "123456789",
        "my social is 123456789": "123456789",
        "I gave them my account number, it was 0123456789. The card number is 4111 1111 1111 1111":
            "4111 1111 1111 1111",
        "my bank account number is 0123456789": "0123456789",
        "they charged 3782 822463 10005": "3782 822463 10005",
        "My Medi-Cal card 90000000A95001 stopped working": "90000000A95001",
        "Medi-Cal ID 90000000a": "90000000a",
        "gift card 6011 0000 0000 0004 to a scammer": "6011 0000 0000 0004",
    }
    SAFE = (
        "I paid a scammer $1,500 on 12/24/2026", "Do I need 80 hours or $580 a month?",
        "What is Form 14039?", "I have 30 days to dispute", "My rent is 2400 and I owe 90000000",
    )

    def test_numbers_people_paste_are_blocked(self) -> None:
        for text, number in self.NUMBERS.items():
            with self.subTest(text=text):
                res = scan_and_scrub_pii(text)
                self.assertTrue(res.blocked)
                self.assertNotIn(number, res.redacted_text)

    def test_ordinary_numbers_pass(self) -> None:
        for text in self.SAFE:
            with self.subTest(text=text):
                self.assertFalse(scan_and_scrub_pii(text).has_pii)

    def test_the_browser_uses_the_same_number_patterns(self) -> None:
        script = (PROJECT_ROOT / "public/assets/app.js").read_text(encoding="utf-8")
        for shared in (r"(?:is|was|es|[:#-])?\s*\d{9}\b", r"3[47]\d{2}[-\s]?\d{6}[-\s]?\d{5}\b",
                       r"9\d{7}[a-z](?:\d{5})?\b"):
            self.assertIn(shared, script)


class TestSpanish(unittest.TestCase):
    """Spanish answers come only from Spanish pages the agencies wrote. Nothing is translated."""

    def test_scam_questions_use_the_ftc_pages(self) -> None:
        for q in ("Me estafaron por teléfono", "¿Cómo reporto el robo de identidad?",
                  "Alguien falsificó mi firma", "Me robaron la identidad en Texas"):
            with self.subTest(q=q):
                self.assertEqual(detect_language(q), "es")
                scope, out = ask(q, prefix="legal-es/", where="US-Federal")
                self.assertEqual((scope, out["status"]), ("legal-es", "answered"))
        _, out = ask("Me robaron la identidad", prefix="legal-es/")
        self.assertEqual(out["official_resources"][0]["name"], "RobodeIdentidad.gov")

    def test_no_answer_without_a_reliable_spanish_source(self) -> None:
        for q in ("¿Cuáles son los requisitos de trabajo de Medi-Cal?", "reglas de trabajo de CalFresh",
                  "¿Cuáles son los requisitos generales de trabajo de CalFresh?",
                  "Soy indocumentado, ¿puedo recibir CalFresh?"):
            with self.subTest(q=q):
                scope, out = ask(q, prefix="legal-es/")
                self.assertIsNone(scope)
                self.assertEqual((out["status"], out["short_answer"]), ("abstained", spanish.NO_SOURCE))

    def test_excluded_spanish_pages_stay_out(self) -> None:
        urls = [d["source_url"] for d in load_legal_documents("legal-es/")]
        self.assertFalse([u for u in urls if "dhcs.ca.gov" in u or "abawd-es" in u])
        self.assertEqual(sum(d["topic"] == "scams" for d in load_legal_documents("legal-es/")), 3)


class TestPageAndManifest(unittest.TestCase):
    def test_starter_questions_reach_the_guides(self) -> None:
        html = (PROJECT_ROOT / "public/index.html").read_text(encoding="utf-8")
        legal = next(c for c in load_manifest_collections() if c["id"] == "legal")
        for q in legal["starter_questions"]:
            self.assertIn(q, html)
        for q in legal["starter_questions"][-4:]:
            self.assertEqual(classify_intent(q).category, "general_rule_explanation", q)

    def test_scenarios_are_valid(self) -> None:
        html = (PROJECT_ROOT / "public/index.html").read_text(encoding="utf-8")
        scenarios = json.loads((PROJECT_ROOT / "public/assets/scenarios.json").read_text(encoding="utf-8"))
        ids = [s["id"] for s in scenarios]
        self.assertEqual(len(ids), len(set(ids)))
        for s in scenarios:
            if "jur" in s:
                self.assertIn(f'value="{s["jur"]}"', html)

    def test_draft_catalog_lists_the_new_documents(self) -> None:
        catalog = json.loads((PROJECT_ROOT / "docs/catalog-draft.json").read_text(encoding="utf-8"))
        schema = json.loads((PROJECT_ROOT / "docs/document.schema.json").read_text(encoding="utf-8"))
        new = {
            c["prefix"] + d["filename"] for c in load_manifest_collections() for d in c["documents"]
            if d.get("topic") in ("medi_cal", "scams")
        }
        self.assertLessEqual(new, {r["_old"] for r in catalog})
        self.assertEqual(len({r["id"] for r in catalog}), len(catalog))
        for r in catalog:
            self.assertRegex(r["id"], re.compile(schema["properties"]["id"]["pattern"]))


if __name__ == "__main__":
    unittest.main()
