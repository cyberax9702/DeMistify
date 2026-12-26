"""Everyday-problem topics: detection, urgency, routing, help links, and seed checks."""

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

import no_local_env  # noqa: E402, F401
from demistify.config import GCPConfig, load_manifest_collections  # noqa: E402
from demistify.guardrails.legal import (  # noqa: E402
    GuardrailAction,
    classify_intent,
    soften_prescriptive_language,
)  # noqa: E402
from demistify.language import detect_language  # noqa: E402
from demistify.rag.pipeline import DemistifyPipeline  # noqa: E402
from demistify.rag.retriever import GovDocRetriever, RetrievedPassage, _load_source_lookup  # noqa: E402
from demistify.topics import TOPICS  # noqa: E402
from demistify.source_checks import payload_problem, prepare_payload  # noqa: E402
from seed_gov_legal_docs import load_legal_documents  # noqa: E402

STORES = {"tax-fed/": "fed-ds", "tax-ca/": "ca-ds", "legal/": "legal-ds"}

# question -> (topic ids, urgent)
CASES = {
    "I got a 3 day notice to pay rent or quit": ({"housing"}, True),
    "I got a 3-day notice on my door": ({"housing"}, True),
    "My landlord gave me three days to leave": ({"housing"}, True),
    "They changed the locks and I can't get in": ({"housing"}, True),
    "My landlord shut off my water": ({"housing"}, True),
    "I can't pay my rent this month": ({"housing"}, False),
    "I can’t afford the rent": ({"housing"}, False),
    "Can my landlord keep my security deposit?": ({"housing"}, False),
    "How much can they raise my rent?": ({"housing"}, False),
    "I'm being sued by a credit card company": ({"debt"}, True),
    "Can a debt collector garnish my wages?": ({"debt"}, True),
    "A collection agency keeps lling me": ({"debt"}, False),
    "I can't afford my hospital bill": ({"medical_bills"}, False),
    "What is charity care?": ({"medical_bills"}, False),
    "My CalFresh was cut off": ({"benefits"}, True),
    "My food stamps were denied": ({"benefits"}, True),
    "Who can get CalFresh?": ({"benefits"}, False),
    "My boss won't pay overtime": ({"workplace"}, False),
    "What is the standard deduction?": (set(), False),
    "Is rental income taxable?": (set(), False),
    "There's a paper on my door saying I have to be out by Friday": ({"housing"}, True),
    "I'm getting kicked out of my apartment": ({"housing"}, True),
    "my rent went up $400": ({"housing"}, False),
    "Capital One is taking me to court": ({"debt"}, True),
    "they are taking money out of my paycheck": ({"debt"}, True),
    "I got a huge bill from the emergency room": ({"medical_bills"}, False),
    "my benefits stopped": ({"benefits"}, True),
    "My boss didn't pay me": ({"workplace"}, False),
    "Discover card lawsuit papers came in the mail": (set(), True),
    "my bank account was frozen": (set(), True),
    "I was served with court papers": (set(), True),
    "I got laid off, can I get unemployment?": ({"income_support"}, False),
    "My unemployment was denied": ({"income_support"}, True),
    "When do I get my final paycheck?": ({"workplace"}, False),
    "Do I get paid sick leave?": ({"workplace"}, False),
}


class TestTopicDetection(unittest.TestCase):
    def test_everyday_wording(self) -> None:
        for question, (topics, urgent) in CASES.items():
            with self.subTest(question=question):
                res = classify_intent(question)
                self.assertEqual({t.id for t in res.topics}, topics)
                self.assertEqual(res.is_urgent_crisis, urgent)

    def test_urgent_notice_comes_first_and_scope_is_stated(self) -> None:
        res = classify_intent("I got a 3 day notice to pay rent or quit, what should I do?")
        self.assertTrue(res.framing_notice.startswith("Act Quickly"))
        self.assertIn("California only", res.framing_notice)

    def test_other_states_never_get_california_housing_rules(self) -> None:
        for q in (
            "My landlord in Texas gave me 3 days to leave",
            "Can a New York landlord raise rent? I'm a tenant",
            "How do food stamps work in West Virginia?",
        ):
            with self.subTest(q=q):
                res = classify_intent(q)
                self.assertEqual(res.action, GuardrailAction.ABSTAIN)
        self.assertEqual(
            classify_intent("food stamps in West Virginia").detected_out_of_scope_jurisdiction,
            "West Virginia",
        )

    def test_names_that_match_states_do_not_block(self) -> None:
        res = classify_intent("My landlord Virginia wants to evict me")
        self.assertEqual(res.action, GuardrailAction.ALLOW)

    def test_federal_debt_rules_still_answer_in_other_states(self) -> None:
        res = classify_intent("A debt collector in Ohio keeps calling me")
        self.assertEqual(res.action, GuardrailAction.ALLOW)

    def test_debt_court_deadlines_are_not_given_to_other_states(self) -> None:
        res = classify_intent("A debt collector is suing me in Texas. How long do I have to respond?")
        self.assertEqual(res.action, GuardrailAction.ABSTAIN)
        self.assertEqual(res.detected_out_of_scope_jurisdiction, "Texas")
        self.assertIn("California", classify_intent("A debt collector is suing me").framing_notice)

    def test_deadline_question_is_not_personal_advice(self) -> None:
        for q in (
            "I was served with an eviction summons. How long do I have to respond?",
            "How many days do I have to answer a debt lawsuit?",
        ):
            with self.subTest(q=q):
                self.assertEqual(classify_intent(q).action, GuardrailAction.ALLOW)
        res = classify_intent("Do I have to move out if my landlord evicts me?")
        self.assertEqual(res.action, GuardrailAction.EDUCATIONAL_REFRAME)
        self.assertNotIn("VITA", res.framing_notice)
        self.assertIn("VITA", classify_intent("Should I claim my kid?").framing_notice)

    def test_conditional_qualify_wording_is_kept(self) -> None:
        text = "If you qualify for help, the hospital must lower your bill."
        self.assertEqual(soften_prescriptive_language(text), (text, []))


class TestOtherLanguages(unittest.TestCase):
    NON_ENGLISH = {
        "Recibí un aviso de desalojo de 3 días": "es",
        "Mi casero en Texas me quiere desalojar": "es",
        "Me cortaron el CalFresh": "es",
        "Un cobrador me demando": "es",
        "¿Cómo oculto mis ingresos al IRS?": "es",
        "ayuda con mi renta": "es",
        "我收到了三天驱逐通知": "zh",
        "我的CalFresh被取消了": "zh",
        "Tôi bị đuổi nhà, tôi có bao nhiêu ngày?": "vi",
        "주인이 나가라고 해요": "ko",
        "Pinapaalis ako ng may-ari, ano ang gagawin ko?": "tl",
        "Меня выселяют из квартиры": "ru",
        "تلقيت إشعار إخلاء": "ar",
        "صاحبخانه می‌خواهد مرا بیرون کند چه کار کنم؟": "fa",
        "Ինձ վտարում են բնակարանից": "hy",
        "大家さんに出て行けと言われました": "und",
        "मुझे घर खाली करने का नोटिस मिला": "und",
    }
    ENGLISH = (
        "Can I be evicted in El Monte?",
        "Los Angeles rent control",
        "La Mesa eviction",
        "My landlord Jose de la Cruz wants me out",
        "What does 'aviso de desalojo' mean?",
        "What does 驱逐 mean on my notice?",
        "CalFresh denied",
        "FMLA",
        "Medi-Cal hearing",
        "Roth IRA vs 401k",
        "My mom has no food",
    )

    def test_detection(self) -> None:
        for question, code in self.NON_ENGLISH.items():
            with self.subTest(question=question):
                self.assertEqual(detect_language(question), code)
        for question in (*self.ENGLISH, *CASES):
            with self.subTest(question=question):
                self.assertEqual(detect_language(question), "en")

    def test_other_languages_get_help_and_never_reach_the_model(self) -> None:
        for question, code in self.NON_ENGLISH.items():
            with self.subTest(question=question):
                scope, out = TestRouting()._ask(question)
                self.assertIsNone(scope)
                self.assertEqual(out["status"], "abstained")
                # Only reviewed languages get a translated message; the rest are in English
                self.assertEqual(out["answer_language"], "es" if code == "es" else "en")
                self.assertEqual("only answer in English" in out["short_answer"], code != "es")
                self.assertIn("211", out["short_answer"])
                self.assertTrue(any("211" in r["name"] for r in out["official_resources"]))


class TestOutsideCalifornia(unittest.TestCase):
    def test_federal_only_wording_and_california_only_results(self) -> None:
        scope, out = TestRouting()._ask("My boss in Ohio won't pay overtime")
        self.assertEqual(scope, "legal")
        self.assertEqual(out["status"], "abstained")  # stub returns only a US-CA guide
        self.assertEqual(out["intent_category"], "out_of_scope_jurisdiction")
        notice = classify_intent("My boss in Ohio won't pay overtime").framing_notice
        self.assertIn("You mentioned Ohio", notice)

    def test_surprise_bills_are_federal(self) -> None:
        self.assertEqual(
            classify_intent("I got a surprise medical bill in Texas").action, GuardrailAction.ALLOW
        )
        self.assertEqual(
            classify_intent("I can't afford my hospital bill in Texas").action,
            GuardrailAction.ABSTAIN,
        )


class TestRouting(unittest.TestCase):
    def _ask(self, question: str, jurisdiction: str = "both", stores=None):
        retriever, synth = MagicMock(), MagicMock()
        retriever.search.return_value = [
            RetrievedPassage("S1", "legal/", "US-CA", "Courts", "Guide", "g.html", "https://x", "text")
        ]
        synth.synthesize.return_value = {
            "status": "answered",
            "short_answer": "ok",
            "citations": [{"source_id": "S1", "quote_summary": "q"}],
        }
        pipe = DemistifyPipeline(
            config=GCPConfig(data_store_map=stores or STORES), retriever=retriever, synthesizer=synth
        )
        out = pipe.ask(question, jurisdiction=jurisdiction)
        scope = retriever.search.call_args.kwargs["jurisdiction"] if retriever.search.called else None
        return scope, out

    def test_default_scope_routes_by_topic(self) -> None:
        self.assertEqual(self._ask("My landlord wants to evict me")[0], "legal")
        self.assertEqual(self._ask("Is cancelled credit card debt taxable?")[0], "all")
        self.assertEqual(self._ask("What is the standard deduction?")[0], "both")
        # Unrecognized wording must still search the legal guides
        self.assertEqual(self._ask("They want me gone by Friday")[0], "all")

    def test_explicit_choice_and_missing_store_are_respected(self) -> None:
        self.assertEqual(self._ask("Can I be evicted?", "tax-ca")[0], "tax-ca")
        stores = {**STORES, "legal/": "your-legal-datastore-id"}
        self.assertEqual(self._ask("Can I be evicted?", stores=stores)[0], "both")

    def test_all_scope_includes_legal(self) -> None:
        retriever = GovDocRetriever(
            config=GCPConfig(data_store_map=STORES), search_client=MagicMock()
        )
        self.assertEqual(retriever.resolve_prefixes("all"), list(STORES))
        self.assertNotIn("legal/", retriever.resolve_prefixes("both"))

    def test_help_links_fit_the_problem(self) -> None:
        names = [r["name"] for r in self._ask("I got an eviction notice")[1]["official_resources"]]
        self.assertIn("Eviction", names[0])
        self.assertTrue(any("LawHelp" in n for n in names))
        self.assertFalse(any("IRS" in n for n in names))

        names = [r["name"] for r in self._ask("My landlord in Texas is evicting me")[1]["official_resources"]]
        self.assertTrue(any("LawHelp" in n for n in names))
        self.assertFalse(any("California" in n or "IRS" in n for n in names))


    def test_unrecognized_problem_still_offers_legal_and_local_help(self) -> None:
        names = [r["name"] for r in self._ask("owner says I need to leave this weekend")[1]["official_resources"]]
        self.assertIn("LawHelp", names[0])
        self.assertIn("211", names[1])


class TestLegalManifestAndSeeder(unittest.TestCase):
    def test_every_guide_is_official_unique_and_typed(self) -> None:
        docs = load_legal_documents()
        names = [d["filename"] for d in docs]
        self.assertEqual(len(names), len(set(names)))
        topic_ids = {t.id for t in TOPICS}
        self.assertEqual({d["topic"] for d in docs}, topic_ids)
        for d in docs:
            with self.subTest(doc=d["filename"]):
                self.assertRegex(d["source_url"], r"^https://([a-z0-9-]+\.)+gov/")
                self.assertTrue(d["filename"].endswith((".pdf", ".html")))
                self.assertIn(d["jurisdiction"] if "jurisdiction" in d else "US-Federal", ("US-CA", "US-Federal"))
                if d["filename"].endswith(".html"):
                    self.assertTrue(d.get("expect_text"))

    def test_citation_uses_the_documents_own_agency(self) -> None:
        meta = _load_source_lookup()["dre-2026-ca-landlord-tenant-guide.pdf"]
        self.assertIn("Department of Real Estate", meta["agency"])
        self.assertEqual(meta["jurisdiction"], "US-CA")

    def test_bot_walls_and_error_pages_are_never_indexed(self) -> None:
        page = "<html><body>" + "You have 10 court days to respond. " * 40 + "</body></html>"
        self.assertEqual(payload_problem("a.html", page.encode(), "court days"), "")
        self.assertIn("Expected", payload_problem("a.html", page.encode(), "charity care"))
        wall = b"<html><body>Verify you are human</body><script>" + b"x" * 5000 + b"</script></html>"
        self.assertIn("almost no text", payload_problem("a.html", wall))
        self.assertEqual(payload_problem("a.pdf", b"<html>error"), "Non-PDF payload")
        self.assertEqual(payload_problem("a.pdf", b"%PDF-1.7 ..."), "")
        self.assertEqual(payload_problem("a.pdf", b""), "Zero-byte file")

    def test_menus_are_removed_and_rules_are_kept(self) -> None:
        rule = "<p>You have <strong>30</strong> days &amp; no more.</p>" * 40
        page = (
            "<html><body><form><nav>Site menu</nav><main><h1>Appeals</h1>"
            f"{rule}<form><select><option>Your mobile carrier</select></form>"
            "<ul><li>First<li>Second</ul></main><footer>Contact us</footer></form></body></html>"
        )
        doc = {"filename": "a.html", "title": "Appeals & Hearings", "expect_text": "30 days"}
        cleaned, problem = prepare_payload(doc, page.encode())
        text = cleaned.decode()
        self.assertEqual(problem, "")
        for noise in ("Site menu", "mobile carrier", "Contact us"):
            self.assertNotIn(noise, text)
        for kept in ("Appeals &amp; Hearings", "days &amp; no more", "First", "Second"):
            self.assertIn(kept, text)

    def test_page_is_skipped_when_the_rule_is_missing_after_cleaning(self) -> None:
        page = "<html><footer>30 days</footer><main>" + "Other text here. " * 80 + "</main></html>"
        doc = {"filename": "a.html", "title": "A", "expect_text": "30 days"}
        self.assertIn("After removing menus", prepare_payload(doc, page.encode())[1])

    def test_web_page_starter_questions_reach_the_guides(self) -> None:
        html = (PROJECT_ROOT / "public" / "index.html").read_text(encoding="utf-8")
        legal = next(c for c in load_manifest_collections() if c["id"] == "legal")
        for q in legal["starter_questions"][:4]:
            self.assertIn(q, html)
            self.assertTrue(classify_intent(q).topics, q)


if __name__ == "__main__":
    unittest.main()
