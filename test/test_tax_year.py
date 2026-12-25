"""Tax-year choice, search filter and citations for the metadata store."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import no_local_env  # noqa: E402, F401
from demistify.config import GCPConfig  # noqa: E402
from demistify.rag.discovery_answer import DiscoveryEngineAnswerClient  # noqa: E402
from demistify.tax_year import plan_years, search_filter, years_in  # noqa: E402

HELD = (2024, 2025, 2026)


class YearPlanTests(unittest.TestCase):
    def test_no_year_uses_latest_published_and_says_so(self):
        plan = plan_years("What is the standard deduction?", HELD)
        self.assertEqual(plan.years, (2025,))
        self.assertIn("2026 forms are not all published", plan.notice)

    def test_named_year(self):
        self.assertEqual(plan_years("Standard deduction on my 2024 return?", HELD).years, (2024,))

    def test_filing_year_means_the_year_before(self):
        self.assertEqual(years_in("I am filing in 2027, what changed?"), (2026,))

    def test_money_is_not_a_year(self):
        self.assertEqual(years_in("I owe $2024 and 2,025 dollars or $1,2026"), ())

    def test_year_we_do_not_hold(self):
        plan = plan_years("What were the 2019 brackets?", HELD)
        self.assertEqual(plan.years, ())
        self.assertIn("2019", plan.notice)

    def test_partly_published_year_can_fall_back(self):
        self.assertEqual(plan_years("2026 IRA limit?", HELD).fallback, 2025)

    def test_filter_keeps_undated_documents(self):
        self.assertEqual(search_filter((2025,)), "tax_year = 0 OR tax_year = 2025")


class RequestTests(unittest.TestCase):
    def build(self, years):
        config = GCPConfig(project_id="p", engine_id="e",
                           data_store_map={"tax-fed/": "fed", "tax-ca/": "ca"})
        client = DiscoveryEngineAnswerClient(config=config)
        return client, client.build_answer_request(question="q?", jurisdiction="both", years=years)

    def test_only_federal_store_is_filtered(self):
        _, request = self.build((2025,))
        specs = request.search_spec.search_params.data_store_specs
        self.assertEqual([s.filter for s in specs], ["tax_year = 0 OR tax_year = 2025", ""])
        preamble = request.answer_generation_spec.prompt_spec.preamble
        self.assertIn("tax year 2025", preamble)
        self.assertNotIn("before 2025", preamble)

    def test_other_years_leave_out_california(self):
        _, request = self.build((2024,))
        self.assertEqual(len(request.search_spec.search_params.data_store_specs), 1)

    def test_no_years_leaves_request_as_before(self):
        _, request = self.build(())
        self.assertEqual([s.filter for s in request.search_spec.search_params.data_store_specs], ["", ""])

    def test_metadata_store_citation_resolves_to_its_edition(self):
        client, _ = self.build(())
        ref = mock.Mock()
        ref.chunk_info.content = "Standard deduction $14,600"
        ref.chunk_info.document_metadata.uri = "gs://b/gov/us/tax/irs-pub-501/2024/en.pdf"
        ref.chunk_info.document_metadata.title = "en"
        ref.chunk_info.document_metadata.page_identifier = "3"
        passage = client._extract_passages([ref])[0]
        self.assertIn("2024", passage.document_title)
        self.assertEqual(passage.official_url, "https://www.irs.gov/pub/irs-prior/p501--2024.pdf")


if __name__ == "__main__":
    unittest.main()
