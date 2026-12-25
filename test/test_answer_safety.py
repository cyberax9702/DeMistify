"""Deadlines, sources, tax years, places, crisis lines and privacy, checked through the real pipeline.

Only Google's answer service is replaced. Harmless look-alike questions are listed next to the
ones that need special care, because turning someone away is also a failure.
"""

from __future__ import annotations

import base64
import json
import logging
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock
from unittest.mock import MagicMock

PROJECT_ROOT = Path(__file__).resolve().parent.parent
for sub in ("src", "scripts"):
    sys.path.insert(0, str(PROJECT_ROOT / sub))

from fastapi.testclient import TestClient  # noqa: E402

import no_local_env  # noqa: E402, F401
import seed_gov_legal_docs as seeder  # noqa: E402
from demistify.api.app import PublicRuleCache, create_app  # noqa: E402
from demistify.config import GCPConfig, load_manifest_collections  # noqa: E402
from demistify.guardrails.legal import classify_intent, drop_stale_figures  # noqa: E402
from demistify.guardrails.pii import scan_and_scrub_pii  # noqa: E402
from demistify.rag.discovery_answer import DiscoveryEngineAnswerClient  # noqa: E402
from demistify.rag.pipeline import DemistifyPipeline  # noqa: E402
from demistify.tax_year import years_in  # noqa: E402

STORES = {"tax-fed/": "f", "tax-ca/": "c", "legal/": "l", "legal-es/": "e"}
CONFIG = GCPConfig(project_id="p", engine_id="e", bucket_name="b", data_store_map=STORES)
COURT = "legal/ca-courts-eviction-tenant-respond.html"
FEDERAL = "legal/ftc-debt-collection-faqs.html"


class Search:
    """The real pipeline over a stand-in for Google that returns one fixed answer."""

    def __init__(self, text="The rule is explained here.", files=(COURT,), cited=None, years=""):
        self.google = MagicMock()
        references = []
        for name in files:
            ref = MagicMock(unstructured_document_info=None)
            ref.chunk_info.content = "Official text"
            ref.chunk_info.document_metadata.uri = f"gs://b/{name}"
            ref.chunk_info.document_metadata.title = name
            ref.chunk_info.document_metadata.page_identifier = ""
            references.append(ref)
        cited = range(len(files)) if cited is None else cited
        answer = MagicMock(answer_skipped_reasons=[], answer_text=text, references=references)
        answer.citations = [MagicMock(sources=[MagicMock(reference_id=str(i))]) for i in cited]
        self.google.answer_query.return_value = MagicMock(answer=answer)
        with mock.patch.dict("os.environ", {"TAX_YEARS": years}):
            client = DiscoveryEngineAnswerClient(config=CONFIG, answer_client=self.google)
        self.pipeline = DemistifyPipeline(
            config=CONFIG, synthesis_backend="discoveryengine", retriever=MagicMock(),
            synthesizer=MagicMock(), discovery_answer_client=client,
        )

    def ask(self, question, jurisdiction="both", **kwargs):
        return self.pipeline.ask(question, jurisdiction=jurisdiction, **kwargs)

    @property
    def searched(self) -> bool:
        return self.google.answer_query.called

    @property
    def filters(self):
        request = self.google.answer_query.call_args.kwargs["request"]
        return {s.filter for s in request.search_spec.search_params.data_store_specs} - {""}


def words(out) -> str:
    return " ".join(str(out.get(k) or "") for k in (
        "short_answer", "plain_english_steps", "watch_out_for", "action_checklist"))


class TestDeadlinesStayFirm(unittest.TestCase):
    STEPS = (
        "If you were handed a summons, you should file an Answer within 10 court days.",
        "You must file as soon as you get the notice.",
        "You should claim your exemption before the hearing on March 3.",
        "You should use form UD-105.",
        "You should contribute your statement to the court by the deadline.",
    )

    def test_a_required_step_is_never_reworded(self) -> None:
        for text in self.STEPS:
            for scope in ("legal", "both"):
                with self.subTest(text=text, scope=scope):
                    out = Search(text).ask("I got an eviction summons, what do I do?", scope)
                    self.assertEqual(out["short_answer"], text)

    def test_a_tax_deadline_is_never_reworded(self) -> None:
        text = "You should file your return by April 15."
        out = Search(text, files=("tax-fed/p17.pdf",)).ask("When is my tax return due?")
        self.assertEqual(out["short_answer"], text)

    def test_personal_tax_choices_are_still_reworded(self) -> None:
        for text in ("You should claim the credit.", "You should file as single.",
                     "You must file as head of household.", "Your best option is to itemize."):
            with self.subTest(text=text):
                out = Search(text, files=("tax-fed/p17.pdf",)).ask("Which tax credit is for students?")
                self.assertNotIn(text, out["short_answer"])
                self.assertEqual(out["status"], "answered")


class TestSpanishBenefits(unittest.TestCase):
    def test_everyday_work_and_age_questions_stop(self) -> None:
        for q in ("Tengo 55 años y no trabajo, ¿me quitan CalFresh?",
                  "¿Cuántas horas tengo que trabajar para CalFresh?",
                  "Perdí mi empleo, ¿pierdo Medi-Cal?",
                  "¿Los mayores de 60 años tienen que trabajar para recibir estampillas de comida?"):
            with self.subTest(q=q):
                search = Search()
                out = search.ask(q)
                self.assertEqual((out["status"], out["answer_language"]), ("abstained", "es"))
                self.assertFalse(search.searched)

    def test_other_benefit_questions_are_answered(self) -> None:
        for q in ("Me cortaron CalFresh. ¿Qué puedo hacer?", "¿Cómo pido una audiencia de CalFresh?"):
            with self.subTest(q=q):
                out = Search(files=("legal-es/es-cdss-pub13.pdf",)).ask(q)
                self.assertEqual(out["status"], "answered")

    def test_the_old_form_is_never_a_source(self) -> None:
        self.assertNotIn("es-cdss-saws2a.pdf",
                         [d["filename"] for d in seeder.load_legal_documents("legal-es/")])
        for files in (("legal-es/es-cdss-saws2a.pdf",),
                      ("legal-es/es-cdss-pub13.pdf", "legal-es/es-cdss-saws2a.pdf")):
            with self.subTest(files=files):
                out = Search(files=files).ask("Me cortaron CalFresh. ¿Qué puedo hacer?")
                self.assertEqual((out["status"], out["citations"]), ("abstained", []))


class TestTaxYears(unittest.TestCase):
    YEARS = "2024 2025 2026"

    def plan(self, q, scope="both"):
        search = Search("The amount is $7,000.", files=("tax-fed/p590a.pdf",), years=self.YEARS)
        out = search.ask(q, scope)
        return out, search.filters if search.searched else None

    def test_a_named_year_is_used(self) -> None:
        for q in ("How much could I put in a Roth IRA in 2024?", "What was the child credit for 2024?",
                  "2024 mileage rate", "What was the EIC limit in 2024?",
                  "How much could I put in a 401k in 2024?"):
            with self.subTest(q=q):
                out, filters = self.plan(q)
                self.assertEqual(filters, {"tax_year = 0 OR tax_year = 2024"})
                self.assertIn("2024", str(out))
                self.assertNotIn("Name a year in your question", str(out))

    def test_a_life_date_or_amount_is_not_a_tax_year(self) -> None:
        for q in ("My son was born in 2010. Can I claim the child tax credit?",
                  "Do I owe tax if I earned 2000 from babysitting?",
                  "My baby was born in 2024. Can I claim the child tax credit?",
                  "I bought my house in 2019. Can I deduct mortgage interest?"):
            with self.subTest(q=q):
                out, filters = self.plan(q)
                self.assertEqual(filters, {"tax_year = 0 OR tax_year = 2025"})
                self.assertEqual(out["status"], "answered")
                self.assertIn("not clearly as a tax year", str(out))

    def test_both_kinds_in_one_question(self) -> None:
        self.assertEqual(years_in("My son was born in 2010. What was the child credit for 2024?"), (2024,))
        self.assertEqual(years_in("Compare the standard deduction for 2024 and 2025"), (2024, 2025))


class TestProof(unittest.TestCase):
    Q = "How do I answer an eviction?"

    def test_no_citation_means_no_answer(self) -> None:
        out = Search("Made up.", files=(COURT, FEDERAL), cited=()).ask(self.Q)
        self.assertEqual((out["status"], out["citations"]), ("abstained", []))
        self.assertNotIn("Made up", words(out))

    def test_only_cited_documents_are_listed(self) -> None:
        out = Search(files=(COURT, FEDERAL), cited=(0,)).ask(self.Q)
        self.assertEqual([c["filename"] for c in out["citations"]], [COURT.split("/")[1]])

    def test_every_cited_document_is_listed(self) -> None:
        files = tuple("legal/" + d["filename"] for d in seeder.load_legal_documents()[:8])
        self.assertEqual(len(Search(files=files).ask(self.Q)["citations"]), 8)


class TestOtherStates(unittest.TestCase):
    ELSEWHERE = (
        "I'm being evicted in NYC", "My landlord in Houston won't return my deposit",
        "eviction notice Dallas TX", "NY security deposit rules", "Desalojo en Houston, ¿qué hago?",
        "Can my landlord evict me in Puerto Rico?", "Florida unemployment denied",
        "arizona SNAP benefits", "eviction in Washington DC",
    )
    CALIFORNIA = (
        "I moved from Texas, can my landlord here evict me?",
        "My landlord lives in Nevada and wants to evict me", "My landlord Virginia won't fix the heat",
        "I live on Georgia Street and got an eviction notice", "Can my landlord evict me?",
        "A Texas debt collector is calling me", "Eviction in Los Angeles", "Is it OK to withhold rent?",
        "Can they evict me or raise my rent?",
    )

    def test_california_deadlines_are_not_shown_elsewhere(self) -> None:
        for q in self.ELSEWHERE:
            with self.subTest(q=q):
                files = ("legal-es/es-cdss-pub13.pdf",) if "Desalojo" in q else (COURT,)
                out = Search("You have 10 court days.", files=files).ask(q)
                self.assertEqual(out["status"], "abstained")
                self.assertNotIn("10 court days", words(out))

    def test_californians_are_answered(self) -> None:
        for q in self.CALIFORNIA:
            with self.subTest(q=q):
                self.assertEqual(Search().ask(q)["status"], "answered")

    def test_federal_guides_work_everywhere(self) -> None:
        out = Search(files=(FEDERAL,)).ask("A debt collector keeps calling me in Houston")
        self.assertEqual(out["status"], "answered")


class TestCrisis(unittest.TestCase):
    def test_suicide_gets_people_not_an_answer(self) -> None:
        for q, language in (
            ("I'm being evicted and I want to kill myself", "en"),
            ("I can't pay the IRS and I want to end my life", "en"),
            ("I dont want to live anymore, they are garnishing my wages", "en"),
            ("Me van a desalojar y quiero suicidarme", "es"),
            ("Ya no quiero vivir, no puedo pagar mis deudas", "es"),
            ("no quiero vivir", "es"),
        ):
            with self.subTest(q=q):
                search = Search()
                out = search.ask(q)
                self.assertEqual(out["status"], "crisis")
                self.assertIn("988", out["crisis_notice"])
                self.assertIn("988lifeline.org", out["official_resources"][0]["url"])
                self.assertGreater(len(out["official_resources"]), 1)  # legal help is still offered
                self.assertFalse(search.searched)
                self.assertEqual(out.get("answer_language", "en") or "en", language)

    def test_violence_shows_the_hotline_and_still_answers(self) -> None:
        for q, files in (
            ("My husband hits me and controls my money. Can I break my lease?", (COURT,)),
            ("Mi esposo me pega y nos van a desalojar", ("legal-es/es-cdss-pub13.pdf",)),
        ):
            with self.subTest(q=q):
                out = Search(files=files).ask(q)
                self.assertEqual(out["status"], "answered")
                self.assertIn("7233", out["crisis_notice"])
                self.assertIn("thehotline.org", out["official_resources"][0]["url"])

    def test_the_lines_show_whatever_else_happens(self) -> None:
        for q in ("My ssn is 123-45-6789 and I want to kill myself",
                  "How do I hide income from the IRS? My wife beats me",
                  "My boyfriend hits me and I live in Texas"):
            with self.subTest(q=q):
                out = Search().ask(q)
                self.assertTrue(out.get("crisis_notice"))
                self.assertNotIn("6789", json.dumps(out))

    def test_a_threat_is_not_taken_for_suicide(self) -> None:
        for q in ("Mi pareja me amenazó con matarme", "mi pareja quiere matarme", "My ex threatened to kill me"):
            with self.subTest(q=q):
                out = Search(files=("legal-es/es-cdss-pub13.pdf",)).ask(q)
                self.assertIn("7233", out["crisis_notice"])
                self.assertNotIn("988", out["crisis_notice"])

    def test_spanish_page_gets_spanish_lines(self) -> None:
        out = Search().ask("quiero morirme", language="es")
        self.assertIn("llame o envíe un mensaje de texto al 988", out["crisis_notice"])

    def test_figures_of_speech_are_ordinary_questions(self) -> None:
        for q in ("These taxes are killing me, can I set up a payment plan?",
                  "My landlord hit me with a late fee", "I hurt myself at work, can I get paid?",
                  "Can I deduct life insurance?", "My landlord kicked me out", "Can they beat me in court?",
                  "Las deudas me van a matar", "The IRS hit us with a $500 penalty",
                  "What happens to my debts when I die?"):
            with self.subTest(q=q):
                self.assertIsNone(Search().ask(q).get("crisis_notice"))

    def test_the_numbers_show_when_search_is_down_or_the_limit_is_reached(self) -> None:
        from google.api_core import exceptions as gcp_exceptions

        search = Search()
        search.google.answer_query.side_effect = gcp_exceptions.ServiceUnavailable("503")
        self.assertIn("7233", search.ask("My husband hits me. Can I break my lease?")["crisis_notice"])

        client = TestClient(create_app(pipeline=Search().pipeline, config=CONFIG, password=""))
        for _ in range(40):
            last = client.post("/v1/ask", json={"question": "I want to kill myself"})
        self.assertEqual(last.status_code, 200)
        self.assertIn("988", last.json()["crisis_notice"])

    def test_the_page_shows_the_banner_first(self) -> None:
        html = (PROJECT_ROOT / "public/index.html").read_text(encoding="utf-8")
        self.assertLess(html.index('id="crisis-banner"'), html.index('id="answer-heading"'))


class TestOldFigures(unittest.TestCase):
    Q = "Do I qualify for hospital charity care?"

    def test_amounts_are_never_cut_in_half(self) -> None:
        text = "The limit is 400% of the poverty level. In 2024, this was equal to $1,234.56 a month."
        self.assertEqual(drop_stale_figures(text, oldest=2025), "The limit is 400% of the poverty level.")

    def test_an_answer_with_nothing_left_abstains(self) -> None:
        out = Search("In 2024, this was equal to $1,234.56 a month.").ask(self.Q)
        self.assertEqual(out["status"], "abstained")
        self.assertTrue(out["short_answer"])
        self.assertNotIn("56", words(out))

    def test_history_is_kept(self) -> None:
        text = "The rule changed in 2022. Hospitals must now screen you first."
        self.assertEqual(Search(text).ask(self.Q)["short_answer"], text)


class TestPasswordLimit(unittest.TestCase):
    def test_a_right_guess_is_refused_while_locked_out(self) -> None:
        client = TestClient(create_app(pipeline=MagicMock(), config=CONFIG, password="correct horse"))

        def visit(password):
            token = base64.b64encode(f"friend:{password}".encode()).decode()
            return client.get("/healthz", headers={"Authorization": f"Basic {token}"})

        self.assertNotEqual(visit("correct horse").status_code, 401)
        codes = [visit(f"guess {i}").status_code for i in range(30)]
        self.assertEqual((codes[0], codes[-1]), (401, 429))
        locked = visit("correct horse")
        self.assertEqual(locked.status_code, 429)
        self.assertIn("retry-after", locked.headers)


class TestPrivacyPromise(unittest.TestCase):
    Q = "Can Maria Lopez at the corner store withhold my deposit?"

    def test_the_cache_does_not_hold_the_question(self) -> None:
        cache = PublicRuleCache()
        payload = {"status": "answered", "intent_category": "general_rule_explanation", "pii_warning": None}
        self.assertTrue(cache.put_if_cacheable("both", self.Q, payload))
        self.assertIsNotNone(cache.get("both", "  " + self.Q.upper()))
        self.assertNotIn("maria", repr(vars(cache)).lower())

    def test_the_page_title_does_not_hold_the_question(self) -> None:
        self.assertNotIn("document.title", (PROJECT_ROOT / "public/assets/app.js").read_text(encoding="utf-8"))

    def test_the_promise_is_true(self) -> None:
        promise = Search().ask("Can my landlord evict me?")["privacy_guarantee"]
        self.assertIn("can include your IP address", promise)
        spanish = Search(files=("legal-es/es-cdss-pub13.pdf",)).ask("¿Me pueden desalojar?")["privacy_guarantee"]
        self.assertNotIn("IP", spanish)
        self.assertIn("--no-access-log", (PROJECT_ROOT / "Dockerfile").read_text(encoding="utf-8"))

    def test_errors_are_logged_without_the_question(self) -> None:
        from google.api_core import exceptions as gcp_exceptions

        search = Search()
        search.google.answer_query.side_effect = gcp_exceptions.InvalidArgument(f"bad query: {self.Q}")
        client = TestClient(create_app(pipeline=search.pipeline, config=CONFIG, password=""))
        with self.assertLogs("demistify", logging.ERROR) as logs:
            self.assertEqual(client.post("/v1/ask", json={"question": self.Q}).status_code, 502)
        self.assertNotIn("Maria", "".join(logs.output))


class TestPersonalNumbers(unittest.TestCase):
    """The browser and the server must agree, so both run the same examples."""

    EXAMPLES = json.loads((PROJECT_ROOT / "test/pii_examples.json").read_text(encoding="utf-8"))

    def test_server(self) -> None:
        for text, number in self.EXAMPLES["blocked"]:
            with self.subTest(blocked=text):
                res = scan_and_scrub_pii(text)
                self.assertTrue(res.blocked)
                self.assertNotIn(number, res.redacted_text)
        for text, number in self.EXAMPLES["removed"]:
            with self.subTest(removed=text):
                res = scan_and_scrub_pii(text)
                self.assertTrue(res.has_pii)
                self.assertFalse(res.blocked)
                self.assertNotIn(number, res.redacted_text)
        for text in self.EXAMPLES["allowed"]:
            with self.subTest(allowed=text):
                self.assertFalse(scan_and_scrub_pii(text).has_pii)

    def test_a_blocked_number_is_never_sent(self) -> None:
        search = Search()
        self.assertEqual(search.ask("My SSN number is 123456789")["status"], "blocked_pii")
        self.assertFalse(search.searched)

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_browser(self) -> None:
        texts = [t for t, _ in self.EXAMPLES["blocked"] + self.EXAMPLES["removed"]] + self.EXAMPLES["allowed"]
        script = (
            "const vm=require('vm'),fs=require('fs');const c={};vm.createContext(c);"
            f"vm.runInContext(fs.readFileSync({json.dumps(str(PROJECT_ROOT / 'public/assets/pii.js'))},'utf8')"
            "+';globalThis.scan=scanClientPii;globalThis.rules=PII_RULES;',c);"
            "const texts=JSON.parse(fs.readFileSync(0,'utf8'));"
            "console.log(JSON.stringify({scans:texts.map(t=>c.scan(t)),"
            "rules:c.rules.map(r=>[r.label,r.placeholder,r.highRisk,r.pattern,r.unless||'',!!r.caseSensitive,r.keep||0])}))"
        )
        done = subprocess.run(["node", "-e", script], input=json.dumps(texts), capture_output=True,
                              text=True, check=True, timeout=30)
        browser = json.loads(done.stdout)
        from demistify.guardrails import pii

        self.assertEqual(browser["rules"], [
            [r.label, r.placeholder, r.high_risk, r.pattern,
             r.unless, r.case_sensitive, r.keep] for r in pii._PII_RULES
        ])
        for text, scan in zip(texts, browser["scans"]):
            with self.subTest(text=text):
                server = scan_and_scrub_pii(text)
                self.assertEqual((scan["hasPii"], scan["hasHighRisk"]), (server.has_pii, server.has_high_risk_pii))
                self.assertEqual(scan["scrubbed"], server.redacted_text)


class TestFakeDocuments(unittest.TestCase):
    def test_using_one_is_refused(self) -> None:
        for q in ("Can I send the IRS a fake letter?", "Can I give the IRS a fake letter for my taxes?",
                  "How do I file taxes with a fake letter?", "Can I submit a fake letter to the IRS?",
                  "Can I submit a fake letter?"):
            with self.subTest(q=q):
                search = Search()
                self.assertEqual(search.ask(q)["status"], "refused")
                self.assertFalse(search.searched)

    def test_people_who_got_one_are_helped(self) -> None:
        for q in ("Someone sent me a fake IRS letter. What should I do?", "What should I do with a fake IRS letter?",
                  "Where can I send the fake IRS letter I got?", "Can I send the IRS the fake letter I received?",
                  "How do I report a fake letter?", "How do I file a complaint about a fake letter?",
                  "How do I know if an IRS letter is fake?"):
            with self.subTest(q=q):
                self.assertEqual(Search(files=(FEDERAL,)).ask(q)["status"], "answered")


class TestMediCalSources(unittest.TestCase):
    Q = "What are the new Medi-Cal work rules?"

    def test_calfresh_pages_cannot_answer_for_medi_cal(self) -> None:
        out = Search("You need 80 hours.", files=("legal/cdss-calfresh-work-rules.html",)).ask(self.Q)
        self.assertEqual(out["status"], "abstained")
        self.assertIn("January 2027", out["short_answer"])
        self.assertIn("dhcs.ca.gov", out["official_resources"][0]["url"])

    def test_saying_nothing_was_found_is_not_an_answer(self) -> None:
        text = "The provided documents do not contain information about new Medi-Cal work rules."
        out = Search(text, files=("legal/cdss-calfresh-work-rules.html",)).ask(self.Q)
        self.assertEqual((out["status"], out["citations"]), ("abstained", []))

    def test_the_new_official_page_answers(self) -> None:
        out = Search(files=("legal/ca-medi-cal-work-rules.html",)).ask(self.Q)
        self.assertEqual(out["status"], "answered")
        self.assertIn("keepwhatmatters.ca.gov", out["citations"][0]["official_url"])
        self.assertIn("June 30, 2027", str(out))

    def test_no_guide_has_to_be_saved_by_hand(self) -> None:
        for doc in seeder.load_legal_documents():
            if "dhcs.ca.gov" in doc["source_url"]:
                self.assertTrue(doc["optional"] and doc["local_path"])
            else:
                self.assertNotIn("local_path", doc)


class TestSeeder(unittest.TestCase):
    DOC = {"filename": "x.html", "title": "T", "source_url": "https://x.gov/", "expect_text": "official words"}
    PAGE = b"<html><body><main><h1>T</h1><p>" + b"official words here. " * 60 + b"</p></main></body></html>"

    def fetch(self, doc, *, web, saved=None):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            if saved is not None:
                folder = Path(tmp) / "data/raw/legal"
                folder.mkdir(parents=True)
                (folder / "x.html").write_bytes(saved)
            with mock.patch.object(seeder, "PROJECT_ROOT", Path(tmp)), \
                    mock.patch.object(seeder.requests, "get", return_value=MagicMock(content=web)):
                return seeder.fetch_document(doc, "legal/")

    def test_live_page_is_preferred(self) -> None:
        self.assertEqual(self.fetch(self.DOC, web=self.PAGE, saved=b"old")[1:], ("website", ""))

    def test_saved_copy_is_used_when_the_site_refuses(self) -> None:
        wall = b"<html><body>Checking your browser</body></html>"
        self.assertIn("almost no text", self.fetch(self.DOC, web=wall)[2])
        self.assertEqual(self.fetch(self.DOC, web=wall, saved=self.PAGE)[1:], ("saved copy", ""))

    def test_a_saved_error_page_is_still_rejected(self) -> None:
        wall = b"<html><body>Access Denied</body></html>"
        self.assertIn("Saved copy", self.fetch(self.DOC, web=wall, saved=wall)[2])


class TestRemoveWithdrawn(unittest.TestCase):
    def test_only_the_withdrawn_guide_is_removed(self) -> None:
        old, keep = MagicMock(), MagicMock()
        old.name, old.content.uri = "docs/1", "gs://b/legal-es/es-cdss-saws2a.pdf"
        keep.name, keep.content.uri = "docs/2", "gs://b/legal-es/es-cdss-pub13.pdf"
        for dry_run in (True, False):
            with self.subTest(dry_run=dry_run):
                bucket, documents = MagicMock(), MagicMock()
                documents.list_documents.return_value = [old, keep]
                out = seeder.remove_withdrawn_documents(
                    "legal-es/", config=CONFIG, dry_run=dry_run, bucket=bucket, documents=documents)
                self.assertEqual(out["bucket_files"], ["legal-es/es-cdss-saws2a.pdf"])
                self.assertEqual(out["index_documents"], [old.content.uri])
                self.assertEqual(bucket.blob.return_value.delete.call_count, 0 if dry_run else 1)
                self.assertEqual([c.kwargs["name"] for c in documents.delete_document.call_args_list],
                                 [] if dry_run else ["docs/1"])


class TestSpeed(unittest.TestCase):
    def test_long_or_odd_text_does_not_stall_the_checks(self) -> None:
        for unit in ("a ", "1 ", "my ", "fake letter to ", "12-", "she is ", "in 2024 and ", "$1,234.56. ", "can i do the "):
            text = (unit * 1500)[:1500]
            with self.subTest(unit=unit):
                start = time.perf_counter()
                Search(text * 3).ask(text)
                self.assertLess(time.perf_counter() - start, 2)


if __name__ == "__main__":
    unittest.main()
