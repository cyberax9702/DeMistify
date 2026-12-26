"""California's index has no year filter, so the year of each cited document is checked."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock

import no_local_env  # noqa: F401
from demistify.config import load_manifest_collections
from demistify.rag.pipeline import DemistifyPipeline
from test_answer_safety import Search

YEARS = "2024 2025 2026"
NEW, OLD = "tax-ca/2026-540-es-instructions.html", "tax-ca/2025-540-booklet.html"


def ask(q, *files, scope="tax-ca"):
    search = Search("Pay in four parts.", files=files, years=YEARS)
    return search, search.ask(q, scope)


def preamble(search, call=0):
    request = search.google.answer_query.call_args_list[call].kwargs["request"]
    return request.answer_generation_spec.prompt_spec.preamble


class CaliforniaYears(unittest.TestCase):
    def test_every_document_has_its_year(self):
        docs = next(c for c in load_manifest_collections() if c["id"] == "tax-ca")["documents"]
        for d in docs:
            self.assertEqual(str(d["tax_year"]), d["filename"][:4])
        self.assertEqual(sum(d["tax_year"] == 2026 for d in docs), 5)

    def test_2026_is_answered_from_a_2026_document(self):
        for q, scope in (("What is the estimated tax for 2026?", "tax-ca"),
                         ("How do I pay California estimated tax for 2026?", "both")):
            with self.subTest(q=q):
                search, out = ask(q, NEW, scope=scope)
                self.assertEqual((out["status"], out["jurisdiction_scope"]), ("answered", "tax-ca"))
                self.assertIn("tax year 2026", out["framing_notice"])
                self.assertIn("tax year 2026", preamble(search))
                self.assertEqual(search.google.answer_query.call_count, 1)

    def test_a_2025_document_never_passes_for_2026(self):
        search, out = ask("What is the standard deduction for 2026?", OLD)
        self.assertEqual(search.google.answer_query.call_count, 2)
        self.assertIn("tax year 2025", preamble(search, 1))
        self.assertEqual(out["status"], "answered")
        self.assertEqual(out["framing_notice"], (
            "The California documents used here are for tax year 2025. None is for 2026, "
            "so don't use these figures for that year."))

    def test_a_2026_document_never_passes_for_2025(self):
        _, out = ask("What is the standard deduction for 2025?", NEW)
        self.assertEqual((out["status"], out["citations"]), ("abstained", []))

    def test_a_year_not_held_is_refused_with_the_years_that_are(self):
        search, out = ask("What was the standard deduction for 2023?", OLD)
        self.assertFalse(search.searched)
        self.assertIn("2025 and 2026 only", out["short_answer"])

    def test_no_year_named_is_answered_and_a_2026_figure_says_so(self):
        for scope in ("tax-ca", "both"):
            with self.subTest(scope=scope):
                _, out = ask("How do I pay California estimated tax?", OLD, scope=scope)
                self.assertEqual((out["status"], out["framing_notice"]), ("answered", None))
                _, out = ask("How do I pay California estimated tax?", NEW, scope=scope)
                self.assertEqual(out["status"], "answered")
                self.assertIn("tax year 2026", out["framing_notice"])

    def test_comparing_two_years_says_which_one_has_no_document(self):
        for scope in ("tax-ca", "both"):
            for file, used, missing in ((OLD, "2025", "2026"), (NEW, "2026", "2025")):
                with self.subTest(scope=scope, file=file):
                    _, out = ask("California standard deduction for 2025 vs 2026", file, scope=scope)
                    self.assertEqual(out["status"], "answered")
                    self.assertIn(f"for tax year {used}. None is for {missing}", out["framing_notice"])

    def test_the_year_is_checked_however_the_scope_is_named_and_the_server_is_set_up(self):
        for scope in ("california", "ftb", "ca", "us-ca", "TAX-CA"):
            with self.subTest(scope=scope):
                search, out = ask("What was the standard deduction for 2023?", OLD, scope=scope)
                self.assertFalse(search.searched)
                self.assertEqual(out["intent_category"], "tax_year_not_held")
        search = Search("Pay in four parts.", files=(OLD,), years="")
        out = search.ask("What was the standard deduction for 2023?", "tax-ca")
        self.assertFalse(search.searched)
        out = search.ask("What is the standard deduction for 2025?", "tax-ca")
        self.assertEqual(out["status"], "answered")

    def test_other_names_for_the_california_scope_search_only_california(self):
        for scope in ("california", "ftb", "ca", "us-ca"):
            with self.subTest(scope=scope):
                _, out = ask("How do I pay estimated tax for 2026?", NEW, scope=scope)
                self.assertEqual((out["status"], out["jurisdiction_scope"]), ("answered", "tax-ca"))

    def test_forms_and_fees_count_as_california_tax(self):
        for q in ("can i still file my 540 for 2026", "540-ES due dates 2026", "how much is the $800 llc fee in california for 2026"):
            with self.subTest(q=q):
                _, out = ask(q, OLD, scope="both")
                self.assertIn("None is for 2026", out["framing_notice"] or "")

    def test_a_california_year_not_held_is_refused_in_the_default_scope(self):
        search, out = ask("What was the California standard deduction for 2024?", OLD, scope="both")
        self.assertFalse(search.searched)
        self.assertIn("2025 and 2026 only", out["short_answer"])
        self.assertIn("ftb.ca.gov", out["official_resources"][0]["url"])
        # A letter about an earlier year is a question about what to do now
        self.assertTrue(ask("I got an FTB notice for 2024, what do I do?", OLD, scope="both")[0].searched)

    def test_a_document_with_no_known_year_does_not_pass_for_the_year_asked(self):
        _, out = ask("What is the standard deduction for 2026?", "tax-ca/some-old-booklet.pdf")
        self.assertEqual((out["status"], out["citations"]), ("abstained", []))

    def test_moving_away_keeps_the_federal_search(self):
        _, out = ask("I moved from California to Texas, what is the California estimated tax for 2026?", "tax-fed/p590a.pdf", scope="both")
        self.assertNotEqual(out["jurisdiction_scope"], "tax-ca")

    def test_the_other_backend_goes_by_what_is_cited(self):
        found = [MagicMock(filename=f, source_id=i, prefix="tax-ca/", jurisdiction="US-CA", excerpt="x", page_number=1,
                           document_title=f, agency="FTB", official_url="https://www.ftb.ca.gov/")
                 for f, i in (("2025-540-booklet.html", "a"), ("2026-540-es-instructions.html", "b"))]
        retriever, synthesizer = MagicMock(), MagicMock()
        retriever.search.return_value = found
        synthesizer.synthesize.return_value = {
            "status": "answered", "short_answer": "It is $5,540.", "citations": [{"source_id": "a", "quote_summary": "x"}]}
        out = DemistifyPipeline(retriever=retriever, synthesizer=synthesizer).ask(
            "What is the standard deduction for 2025?", jurisdiction="tax-ca")
        self.assertEqual((out["status"], out["framing_notice"]),
                         ("answered", "The California documents used here are for tax year 2025."))

    def test_the_other_backend_checks_the_year_too(self):
        passage = MagicMock(filename="2025-540-booklet.html", source_id="a", prefix="tax-ca/", jurisdiction="US-CA")
        retriever, synthesizer = MagicMock(), MagicMock()
        retriever.search.return_value = [passage]
        synthesizer.synthesize.return_value = {"status": "answered", "short_answer": "It is $5,000."}
        pipeline = DemistifyPipeline(retriever=retriever, synthesizer=synthesizer)
        for year in (2023, 2026):
            with self.subTest(year=year):
                out = pipeline.ask(f"What is the standard deduction for {year}?", jurisdiction="tax-ca")
                self.assertEqual(out["intent_category"], "tax_year_not_held")

    def test_living_in_california_does_not_move_a_federal_question(self):
        for q in ("I live in California, how much can I put in my Roth IRA in 2026?",
                  "im in california whats the 2026 standard deduction",
                  "What's the 2026 mileage rate? I drive in California",
                  "I moved from California to Texas, what is the 2026 standard deduction?",
                  "I got a $540 refund, what is the child tax credit for 2026?"):
            with self.subTest(q=q):
                _, out = ask(q, "tax-fed/p590a.pdf", scope="both")
                self.assertNotEqual(out["jurisdiction_scope"], "tax-ca")

    def test_california_tax_questions_are_moved(self):
        for q in ("What is the CalEITC for 2026?", "what is the calif renters credit for 2026",
                  "What are the tax brackets in California for 2026?", "What is on FTB form 540-ES for 2026?"):
            with self.subTest(q=q):
                _, out = ask(q, NEW, scope="both")
                self.assertEqual(out["jurisdiction_scope"], "tax-ca")

    def test_a_federal_question_is_not_moved(self):
        search, out = ask("What is the federal and California deduction for 2026?", "tax-fed/p590a.pdf", scope="both")
        self.assertEqual(out["jurisdiction_scope"], "both")


if __name__ == "__main__":
    unittest.main()
