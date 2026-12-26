"""Small things that broke quietly: the tester script, the issue form, the source list and its checks."""

from __future__ import annotations

import io
import json
import re
import runpy
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import no_local_env  # noqa: F401
from fastapi.testclient import TestClient

from demistify.api.app import create_app
from demistify.language import detect_language, help_for
from demistify.rag.discovery_answer import DiscoveryEngineAnswerClient
from demistify.rag.pipeline import DemistifyPipeline

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import seed_gov_legal_docs  # noqa: E402
import seed_gov_tax_docs  # noqa: E402

MANIFEST = json.loads((ROOT / "data/manifests/sources.json").read_text(encoding="utf-8"))


class AddTester(unittest.TestCase):
    def bucket(self, **env):
        with mock.patch.dict("os.environ", env), mock.patch("sys.argv", ["add_tester.py", "Test"]), \
                mock.patch("demistify.feedback.BucketBackend") as backend, \
                mock.patch("demistify.testing.ScenarioTracker") as tracker, redirect_stdout(io.StringIO()):
            tracker.return_value.invite.return_value = "code"
            try:
                runpy.run_path(str(ROOT / "scripts/add_tester.py"), run_name="__main__")
            except SystemExit as stop:
                return stop.code if stop.code else backend.call_args_list[0].args[0]
        self.fail("the script did not stop")

    def test_the_code_is_saved_where_the_deploy_script_points_the_site(self):
        self.assertEqual(self.bucket(GCP_PROJECT_ID="test-project"), "test-project-demistify-feedback")
        self.assertEqual(self.bucket(GCP_PROJECT_ID="test-project", FEEDBACK_BUCKET="test-bucket"), "test-bucket")

    def test_without_settings_it_stops_and_says_what_to_set(self):
        self.assertIn("GCP_PROJECT_ID", self.bucket())


class IssueForms(unittest.TestCase):
    def test_no_value_breaks_the_form(self):
        """An unquoted ": " or " #" inside a value makes the whole file unreadable, and GitHub hides the form."""
        for form in (ROOT / ".github/ISSUE_TEMPLATE").glob("*.yml"):
            block = None  # indentation of the "|" text we are inside, if any
            for number, line in enumerate(form.read_text(encoding="utf-8").splitlines(), 1):
                indent = len(line) - len(line.lstrip())
                if block is not None and (not line.strip() or indent > block):
                    continue
                block = indent if line.rstrip().endswith("|") else None
                value = re.match(r"\s*(?:- )?[\w-]+: ([^\"'\[|].*)", line)
                with self.subTest(form=form.name, line=number):
                    self.assertFalse(value and re.search(r": | #", value[1]), line)


class SourcesWindow(unittest.TestCase):
    def listed(self, years):
        with mock.patch.dict("os.environ", {"TAX_YEARS": years}):
            client = DiscoveryEngineAnswerClient(answer_client=mock.MagicMock())
        app = create_app(pipeline=DemistifyPipeline(discovery_answer_client=client, synthesis_backend="discoveryengine"))
        return {c["prefix"]: c for c in TestClient(app).get("/v1/sources").json()["collections"]}

    def test_federal_guides_are_the_ones_searched(self):
        by_year = self.listed("2024 2025 2026")["tax-fed/"]
        titles = [d["title"] for d in by_year["documents"]]
        self.assertEqual(by_year["document_count"], len(titles))
        self.assertIn("IRS Form 1040 (2024)", titles)
        self.assertIn("IRS Publication 1: Your Rights as a Taxpayer", titles)  # belongs to no year
        self.assertNotIn("IRS Form 1040 (2024)", [d["title"] for d in self.listed("2025 2026")["tax-fed/"]["documents"]])
        listed = next(c for c in MANIFEST["collections"] if c["prefix"] == "tax-fed/")["documents"]
        self.assertEqual(self.listed("")["tax-fed/"]["documents"], listed)

    def test_a_page_that_may_not_be_loaded_is_not_listed(self):
        legal = self.listed("")["legal/"]
        self.assertEqual(legal["document_count"], len(legal["documents"]))
        self.assertGreater(len(legal["documents"]), 20)
        self.assertFalse([d for d in legal["documents"] if d.get("optional")])


class SourceCheck(unittest.TestCase):
    def check(self, *failing):
        def fetch(doc, prefix):
            return (b"", "", "Blocked") if doc["filename"] in failing else (b"x", "website", "")

        with mock.patch.object(seed_gov_legal_docs, "fetch_document", side_effect=fetch), \
                mock.patch("sys.argv", ["seed", "--check"]), redirect_stdout(io.StringIO()):
            return seed_gov_legal_docs.main()

    def test_it_passes_without_the_santa_clara_page_only(self):
        self.assertEqual(self.check("santa-clara-medi-cal-changes.html"), 0)
        self.assertEqual(self.check("la-county-medi-cal-asset-limits.html"), 1)

    def test_a_web_page_in_place_of_an_irs_pdf_is_not_uploaded(self):
        reply = mock.MagicMock()
        reply.__enter__.return_value = mock.Mock(
            headers={"Content-Type": "text/html"}, iter_content=lambda chunk_size: [b"<html>Sorry</html>"])
        with mock.patch.object(seed_gov_tax_docs.requests, "get", return_value=reply), \
                mock.patch.object(seed_gov_tax_docs, "storage") as storage, redirect_stdout(io.StringIO()):
            self.assertEqual(seed_gov_tax_docs.upload_documents(), [])
        storage.Client.return_value.bucket.return_value.blob.assert_not_called()


class MoreLanguages(unittest.TestCase):
    OTHERS = {
        "und": ("Comment puis-je payer mon loyer?", "J'ai reçu une lettre des impôts", "Como posso pagar o aluguel?",
                "perdi meu emprego e nao tenho dinheiro", "Quels sont mes droits comme locataire", "Ich kann meine Miete nicht bezahlen",
                "Mwen pa ka peye lwaye mwen", "mwen resevwa yon let nan men IRS"),
        "vi": ("toi khong co tien tra tien nha", "chu nha duoi toi ra khoi nha"),
        "es": ("no tengo comida", "no tengo casa", "No tengo dinero para la renta", "nos deben dos semanas de pago",
               "que le digo al edd", "les debo un mes", "como pagar dos multas", "me sube cada mes que le digo",
               "quanto pagar de taxes", "por que nos cobran", "ya le pague este mes",
               "no me pagan overtime", "no nací aqui puedo pedir medi-cal"),
    }
    ENGLISH = (
        "What is a W-2 form?", "no food", "My landlord is Mr. Le Des Moines", "Can I sue my landlord in LA?",
        "my boss Pat Van Der Berg did not pay me", "What does 'que sera' mean", "Do I owe tax on a condo in Porto?",
        "eviction notice from Das Property Management", "Nan Te property manager", "Hans Vermieter fired me", "no heat no water", "Who pays for a sou chef uniform",
    )

    def test_detection(self):
        for code, questions in self.OTHERS.items():
            for question in questions:
                with self.subTest(question=question):
                    self.assertEqual(detect_language(question), code)
                    self.assertIn("211", help_for(question).message)
        for question in self.ENGLISH:
            with self.subTest(question=question):
                self.assertEqual(detect_language(question), "en")


if __name__ == "__main__":
    unittest.main()
