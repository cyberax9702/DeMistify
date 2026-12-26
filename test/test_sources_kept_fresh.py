"""Every page has a phrase to check, every upload has a date, and dropped guides can be removed."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import no_local_env  # noqa: E402, F401
import seed_gov_legal_docs as seeder  # noqa: E402
from demistify.config import load_manifest_collections  # noqa: E402
from demistify.source_checks import payload_problem  # noqa: E402
from test_answer_safety import CONFIG  # noqa: E402

DOCS = [(c["prefix"], d) for c in load_manifest_collections() for d in c["documents"]]


def named(name, **attrs):
    blob = MagicMock(**attrs)
    blob.name = name
    return blob


class Phrases(unittest.TestCase):
    def test_every_web_page_has_one(self):
        self.assertEqual([d["filename"] for _, d in DOCS if d["filename"].endswith(".html") and not d.get("expect_text")], [])

    def test_no_two_pages_share_one(self):
        # The older English entries use broad words, so this covers the pages added since
        phrases = [d["expect_text"].lower() for p, d in DOCS if p in ("legal-es/", "tax-ca/") and d.get("expect_text")]
        self.assertEqual(len(phrases), len(set(phrases)))
        self.assertFalse([(a, b) for a in phrases for b in phrases if a != b and a in b])

    def test_an_error_page_is_refused_and_a_guide_about_errors_is_not(self):
        text = "Lo que hay que saber. " * 60
        for title in ("Página no encontrada", "Page Not Found | CFPB", "Acceso denegado", "403 Forbidden", "Error 404",
                      "Just a moment...", "Sorry, this page can't be found", "California Courts | Page not found",
                      "We can’t find that page", "Human Verification", "Error"):
            with self.subTest(title=title):
                page = f"<html><title>{title}</title><body>{text}</body></html>"
                self.assertIn("error page", payload_problem("a.html", page.encode()))
        for title in ("Cómo disputar los errores de sus informes de crédito", "403(b) plans", "Form 540 booklet",
                      "What to do if your payment was not found", "Error messages on MyFTB"):
            with self.subTest(title=title):
                page = f"<html><title>{title}</title><body>{text}</body></html>"
                self.assertEqual(payload_problem("a.html", page.encode()), "")


class DatesAndRemoval(unittest.TestCase):
    def test_every_upload_records_when_it_was_fetched(self):
        doc = {"filename": "x.html", "title": "T", "source_url": "https://x.gov/"}
        bucket = MagicMock()
        with mock.patch.object(seeder, "load_legal_documents", return_value=[doc]), \
                mock.patch.object(seeder, "fetch_document", return_value=(b"page", "website", "")), \
                mock.patch.object(seeder.google.auth, "default", return_value=(None, None)), \
                mock.patch.object(seeder.storage, "Client", return_value=MagicMock(bucket=lambda name: bucket)), \
                mock.patch.object(seeder.discoveryengine, "DocumentServiceClient", side_effect=RuntimeError("stop here")):
            with self.assertRaisesRegex(RuntimeError, "stop here"):
                seeder.seed_legal_documents(config=CONFIG)
        saved = bucket.blob.return_value.metadata
        self.assertRegex(saved["retrieved"], r"^20\d\d-\d\d-\d\d$")
        self.assertEqual((saved["came_from"], saved["source_url"]), ("website", "https://x.gov/"))

    def test_the_oldest_guides_are_listed_first(self):
        bucket = MagicMock()
        bucket.list_blobs.return_value = [
            named("legal/new.html", metadata={"retrieved": "2026-12-26"}), named("legal/unknown.pdf", metadata=None),
            named("legal/old.html", metadata={"retrieved": "2026-01-02"}), named("legal/notes.txt", metadata=None)]
        self.assertEqual(seeder.list_dates("legal/", config=CONFIG, bucket=bucket),
                         [("", "unknown.pdf"), ("2026-01-02", "old.html"), ("2026-12-26", "new.html")])

    def remove(self, **options):
        listed = next(d["filename"] for p, d in DOCS if p == "legal/")
        bucket, documents = MagicMock(), MagicMock()
        bucket.list_blobs.return_value = [named(f"legal/{listed}"), named("legal/dropped.html"), named("legal/list.jsonl")]
        entries = []
        for i, uri in enumerate((f"gs://b/legal/{listed}", "gs://b/legal/dropped.html", "gs://b/gov/us/tax/p17.pdf")):
            entry = named(f"docs/{i}")
            entry.content.uri = uri
            entries.append(entry)
        documents.list_documents.return_value = entries
        out = seeder.remove_withdrawn_documents("legal/", config=CONFIG, bucket=bucket, documents=documents, **options)
        return out, [c.kwargs["name"] for c in documents.delete_document.call_args_list]

    def test_a_guide_taken_off_the_list_can_be_removed(self):
        self.assertEqual(self.remove(unlisted=False)[0]["index_documents"], [])
        out, deleted = self.remove(unlisted=True)
        self.assertEqual((out["bucket_files"], deleted), (["legal/dropped.html"], ["docs/1"]))
        out, deleted = self.remove(unlisted=True, dry_run=True)
        self.assertEqual((out["status"], out["bucket_files"], deleted), ("would_remove", ["legal/dropped.html"], []))

    def test_an_empty_list_never_deletes_everything(self):
        with mock.patch.object(seeder, "load_manifest_collections", return_value=[]):
            with self.assertRaisesRegex(ValueError, "delete every guide"):
                self.remove(unlisted=True)


if __name__ == "__main__":
    unittest.main()
