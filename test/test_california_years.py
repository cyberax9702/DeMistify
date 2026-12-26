"""California's index has no year filter, so the year of each cited document is checked."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock

import no_local_env  # noqa: F401
from demistify.config import load_manifest_collections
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
        self.assertIn("uses the 2025 forms", out["framing_notice"])

    def test_a_2026_document_never_passes_for_2025(self):
        _, out = ask("What is the standard deduction for 2025?", NEW)
        self.assertEqual((out["status"], out["citations"]), ("abstained", []))

    def test_a_year_not_held_is_refused_with_the_years_that_are(self):
        search, out = ask("What was the standard deduction for 2023?", OLD)
        self.assertFalse(search.searched)
        self.assertIn("2025 and 2026 only", out["short_answer"])

    def test_no_year_named_works_as_before(self):
        for file in (OLD, NEW):
            _, out = ask("How do I pay estimated tax?", file)
            self.assertEqual((out["status"], out["framing_notice"]), ("answered", None))

    def test_a_federal_question_is_not_moved(self):
        search, out = ask("What is the federal and California deduction for 2026?", "tax-fed/p590a.pdf", scope="both")
        self.assertEqual(out["jurisdiction_scope"], "both")


if __name__ == "__main__":
    unittest.main()
