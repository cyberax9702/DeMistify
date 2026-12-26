"""Unit and adversarial tests for scripts/upload_local_docs.py and source manifest."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock

import requests
from google.api_core import exceptions as gcp_exceptions
from google.cloud import discoveryengine_v1 as discoveryengine

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

import no_local_env  # noqa: E402, F401
from demistify.config import GCPConfig  # noqa: E402
from upload_local_docs import (  # noqa: E402
    IngestionError,
    ManifestError,
    build_import_request,
    check_documents,
    discover_pdf_files,
    load_manifest,
    upload_and_index_local_pdfs,
)


BOOKLET = (
    "<html><body><nav>Site menu</nav><main><h1>2025 Instructions for Form 540</h1><p>"
    + "Form 540 has six sides. Read each line. " * 30 + "</p></main></body></html>"
)


class TestDiscoverPdfFiles(unittest.TestCase):
    """Explicit file-matching and boundary input tests."""

    def test_accepts_valid_pdf_html_and_multidot_and_rejects_temp_backups(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ftb-540.pdf").write_bytes(b"%PDF-1.7 sample")
            (root / "ftb-540-booklet.html").write_text("<html>booklet</html>", encoding="utf-8")
            (root / "ftb.2025.pub.1001.pdf").write_bytes(b"%PDF-1.7 multidot")

            # Negative files: backup, editor, temp, Zone.Identifier, hidden, non-PDF/HTML
            (root / "ftb-540.pdf.bak").write_bytes(b"backup")
            (root / "ftb-540.pdf.tmp").write_bytes(b"temp")
            (root / "ftb-540.pdf.swp").write_bytes(b"swap")
            (root / "ftb-540.pdf.~").write_bytes(b"tilde")
            (root / "ftb-540.pdf:Zone.Identifier").write_bytes(b"[ZoneTransfer]")
            (root / "ftb-540-booklet.html:Zone.Identifier").write_bytes(b"[ZoneTransfer]")
            (root / "ftb-540-booklet.html.bak").write_bytes(b"backup")
            (root / "notes.bak").write_bytes(b"bak")
            (root / "readme.md").write_text("# readme", encoding="utf-8")
            (root / ".hidden.pdf").write_bytes(b"%PDF-1.7 hidden")

            found = discover_pdf_files(root)
            self.assertEqual(
                [p.name for p in found],
                ["ftb-540-booklet.html", "ftb-540.pdf", "ftb.2025.pub.1001.pdf"],
            )

    def test_rejects_zero_byte_pdf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "empty.pdf").write_bytes(b"")
            with self.assertRaises(ValueError):
                discover_pdf_files(root)

    def test_rejects_nonexistent_directory(self) -> None:
        with self.assertRaises(FileNotFoundError):
            discover_pdf_files(Path("/nonexistent/path/demistify_missing"))

    def test_rejects_file_passed_as_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            file_path = Path(tmp) / "single.pdf"
            file_path.write_bytes(b"%PDF-1.7")
            with self.assertRaises(NotADirectoryError):
                discover_pdf_files(file_path)


class TestManifestValidation(unittest.TestCase):
    """Metadata validation and corrupted/incomplete manifest tests."""

    def test_repo_sources_manifest_is_valid_and_timezone_aware(self) -> None:
        manifest_path = PROJECT_ROOT / "data" / "manifests" / "sources.json"
        data = load_manifest(manifest_path)
        self.assertEqual(data["project_id_env_var"], "GCP_PROJECT_ID")
        self.assertEqual(data["bucket_name_env_var"], "GCS_BUCKET_NAME")
        self.assertEqual(data["refresh_schedule"]["timezone"], "America/Los_Angeles")

    def test_rejects_missing_manifest(self) -> None:
        with self.assertRaises(FileNotFoundError):
            load_manifest(Path("/nonexistent/sources.json"))

    def test_rejects_zero_byte_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sources.json"
            p.write_bytes(b"")
            with self.assertRaises(ManifestError):
                load_manifest(p)

    def test_rejects_malformed_json_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sources.json"
            p.write_text("{broken json", encoding="utf-8")
            with self.assertRaises(ManifestError):
                load_manifest(p)

    def test_rejects_incomplete_manifest_missing_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sources.json"
            p.write_text(
                json.dumps({"project_id": "p", "collections": [{"prefix": "tax-ca/"}]}),
                encoding="utf-8",
            )
            with self.assertRaises(ManifestError):
                load_manifest(p)


class TestUploadAndImportContracts(unittest.TestCase):
    """Exhaustive contract tests across dry-run, execute, incremental, full, and error modes."""

    def setUp(self) -> None:
        self.config = GCPConfig(
            project_id="demo-gcp-project",
            location="global",
            bucket_name="demo-gov-docs-bucket",
            data_store_map={
                "tax-fed/": "demo-tax-fed-ds",
                "tax-ca/": "demo-tax-ca-ds",
                "legal/": "demo-legal-ds",
            },
        )

    def test_build_import_request_incremental_and_full_contracts(self) -> None:
        inc = build_import_request(config=self.config, prefix="tax-ca/", mode="incremental")
        self.assertEqual(inc["data_store_id"], "demo-tax-ca-ds")
        self.assertEqual(
            inc["gcs_uri"], "gs://demo-gov-docs-bucket/tax-ca/*.pdf"
        )
        self.assertEqual(inc["data_schema"], "content")
        self.assertEqual(
            inc["reconciliation_mode"],
            discoveryengine.ImportDocumentsRequest.ReconciliationMode.INCREMENTAL,
        )
        self.assertTrue(
            inc["parent"].endswith(
                "/dataStores/demo-tax-ca-ds/branches/default_branch"
            )
        )

        full = build_import_request(config=self.config, prefix="tax-fed", mode="full")
        self.assertEqual(
            full["reconciliation_mode"],
            discoveryengine.ImportDocumentsRequest.ReconciliationMode.FULL,
        )
        self.assertEqual(
            full["gcs_uri"], "gs://demo-gov-docs-bucket/tax-fed/*.pdf"
        )

    def test_build_import_request_rejects_unknown_prefix_and_bad_mode(self) -> None:
        with self.assertRaises(KeyError):
            build_import_request(config=self.config, prefix="unknown/", mode="incremental")
        with self.assertRaises(ValueError):
            build_import_request(config=self.config, prefix="tax-ca/", mode="overwrite")

    def test_dry_run_mode_makes_no_cloud_calls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "2025-540.pdf").write_bytes(b"%PDF-1.7")
            storage_client = MagicMock()
            de_client = MagicMock()

            res = upload_and_index_local_pdfs(
                prefix="tax-ca/",
                local_dir=root,
                config=self.config,
                mode="incremental",
                dry_run=True,
                storage_client=storage_client,
                de_client=de_client,
            )

            self.assertTrue(res["dry_run"])
            self.assertEqual(res["status"], "dry_run")
            self.assertEqual(
                res["uploaded_files"], ["tax-ca/2025-540.pdf"]
            )
            storage_client.bucket.assert_not_called()
            de_client.import_documents.assert_not_called()

    def test_execute_mode_full_sync_verifies_exact_payload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdf = root / "2025-540-ca.pdf"
            pdf.write_bytes(b"%PDF-1.7 content")
            saved = datetime(2026, 1, 2, 12, tzinfo=timezone.utc).timestamp()
            os.utime(pdf, (saved, saved))

            blob_mock = MagicMock()
            bucket_mock = MagicMock()
            bucket_mock.blob.return_value = blob_mock
            storage_client = MagicMock()
            storage_client.bucket.return_value = bucket_mock

            op_mock = MagicMock()
            op_mock.operation.name = "projects/123/operations/import-999"
            op_mock.result.return_value = MagicMock(error_samples=[])
            op_mock.metadata = discoveryengine.ImportDocumentsMetadata(
                success_count=1, failure_count=0
            )
            de_client = MagicMock()
            de_client.branch_path.return_value = (
                "projects/demo-gcp-project/locations/global/"
                "collections/default_collection/"
                "dataStores/demo-tax-ca-ds/branches/default_branch"
            )
            de_client.import_documents.return_value = op_mock

            res = upload_and_index_local_pdfs(
                prefix="tax-ca/",
                local_dir=root,
                config=self.config,
                mode="full",
                dry_run=False,
                wait_for_completion=True,
                storage_client=storage_client,
                de_client=de_client,
            )

            self.assertFalse(res["dry_run"])
            self.assertEqual(res["status"], "completed")
            self.assertEqual(res["success_count"], 1)
            self.assertEqual(res["failure_count"], 0)
            self.assertEqual(blob_mock.content_type, "application/pdf")
            blob_mock.upload_from_string.assert_called_once_with(
                b"%PDF-1.7 content", content_type="application/pdf")
            # The day the person saved it, not the day it was uploaded
            self.assertEqual(blob_mock.metadata["retrieved"], "2026-01-02")

            req_sent = de_client.import_documents.call_args.kwargs["request"]
            self.assertEqual(
                req_sent.reconciliation_mode,
                discoveryengine.ImportDocumentsRequest.ReconciliationMode.FULL,
            )
            self.assertEqual(req_sent.gcs_source.data_schema, "content")
            self.assertEqual(
                list(req_sent.gcs_source.input_uris),
                # Web pages are named too, or full mode would drop them all from the index
                ["gs://demo-gov-docs-bucket/tax-ca/*.html", "gs://demo-gov-docs-bucket/tax-ca/*.pdf"],
            )

    def test_execute_mixed_pdf_and_html_sets_content_types_and_input_uris(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "2025-540.pdf").write_bytes(b"%PDF-1.7 form")
            (root / "2025-540-booklet.html").write_text(BOOKLET, encoding="utf-8")

            blobs_created = {}

            def make_blob(name: str) -> MagicMock:
                m = MagicMock()
                blobs_created[name] = m
                return m

            bucket_mock = MagicMock()
            bucket_mock.blob.side_effect = make_blob
            storage_client = MagicMock()
            storage_client.bucket.return_value = bucket_mock

            op_mock = MagicMock()
            op_mock.operation.name = "projects/123/operations/import-mixed"
            de_client = MagicMock()
            de_client.branch_path.return_value = "projects/p/locations/global/branches/0"
            de_client.import_documents.return_value = op_mock

            res = upload_and_index_local_pdfs(
                prefix="tax-ca/",
                local_dir=root,
                config=self.config,
                mode="incremental",
                dry_run=False,
                wait_for_completion=False,
                storage_client=storage_client,
                de_client=de_client,
            )

            self.assertEqual(res["status"], "started")
            self.assertEqual(blobs_created["tax-ca/2025-540.pdf"].content_type, "application/pdf")
            self.assertEqual(blobs_created["tax-ca/2025-540-booklet.html"].content_type, "text/html")

            req_sent = de_client.import_documents.call_args.kwargs["request"]
            self.assertEqual(
                list(req_sent.gcs_source.input_uris),
                [
                    "gs://demo-gov-docs-bucket/tax-ca/*.html",
                    "gs://demo-gov-docs-bucket/tax-ca/*.pdf",
                ],
            )

    def test_execute_mode_no_wait_returns_started_without_blocking(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "2025-540nr.pdf").write_bytes(b"%PDF-1.7 content")

            storage_client = MagicMock()
            op_mock = MagicMock()
            op_mock.operation.name = "projects/123/operations/import-async"
            de_client = MagicMock()
            de_client.branch_path.return_value = "projects/p/locations/global/branches/0"
            de_client.import_documents.return_value = op_mock

            res = upload_and_index_local_pdfs(
                prefix="tax-ca/",
                local_dir=root,
                config=self.config,
                mode="incremental",
                dry_run=False,
                wait_for_completion=False,
                storage_client=storage_client,
                de_client=de_client,
            )

            self.assertEqual(res["status"], "started")
            self.assertEqual(res["operation_name"], "projects/123/operations/import-async")
            op_mock.result.assert_not_called()

    def test_network_timeout_and_connection_errors_raise_typed_ingestion_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "2025-540.pdf").write_bytes(b"%PDF-1.7 content")

            for exc in (
                requests.exceptions.Timeout("read timed out"),
                requests.exceptions.ConnectionError("connection reset"),
                gcp_exceptions.DeadlineExceeded("deadline exceeded"),
                gcp_exceptions.ServiceUnavailable("503 unavailable"),
                gcp_exceptions.PermissionDenied("403 denied"),
            ):
                blob_mock = MagicMock()
                blob_mock.upload_from_string.side_effect = exc
                bucket_mock = MagicMock()
                bucket_mock.blob.return_value = blob_mock
                storage_client = MagicMock()
                storage_client.bucket.return_value = bucket_mock

                with self.subTest(exception=type(exc).__name__):
                    with self.assertRaises(IngestionError):
                        upload_and_index_local_pdfs(
                            prefix="tax-ca/",
                            local_dir=root,
                            config=self.config,
                            dry_run=False,
                            storage_client=storage_client,
                            de_client=MagicMock(),
                        )


class TestSavedCopiesGetTheSameChecks(unittest.TestCase):
    """A page saved by hand is checked like a downloaded one."""

    def check(self, name: str, content: str, **kwargs):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / name).write_text(content, encoding="utf-8")
            ready, refused = check_documents("tax-ca/", discover_pdf_files(Path(tmp)), **kwargs)
        return ready, refused[0]["reason"] if refused else ""

    def test_error_pages_are_refused(self) -> None:
        filler = "Contact the site owner for help with this problem. " * 40
        for page, reason in (
            (f"<html><title>Access Denied</title><body>{filler}</body></html>", "error page"),
            (f"<html><title>FTB</title><body><h1>Page not found</h1>{filler}</body></html>", "error page"),
            (f"<html><title>404 - FTB</title><body>{filler}</body></html>", "error page"),
            (f"<html><title>Forms</title><body>Access denied. {filler}</body></html>", ""),
            (f"<html><title>Franchise Tax Board</title><body>{filler}</body></html>", "Expected text"),
            ("<html><body>Loading</body></html>", "almost no text"),
        ):
            with self.subTest(page=page[:60]):
                problem = self.check("2025-540-booklet.html", page)[1]
                self.assertTrue(problem)
                self.assertIn(reason, problem)

    def test_menus_are_removed_before_upload(self) -> None:
        ready, problem = self.check("2025-540-booklet.html", BOOKLET)
        self.assertEqual(problem, "")
        self.assertIn(b"Form 540 has six sides", ready[0][1])
        self.assertNotIn(b"Site menu", ready[0][1])

    def test_unlisted_and_withdrawn_files_are_refused(self) -> None:
        self.assertIn("Not listed", self.check("mystery.html", BOOKLET)[1])
        self.assertEqual(self.check("mystery.html", BOOKLET, allow_unlisted=True)[1], "")
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "es-cdss-saws2a.pdf").write_bytes(b"%PDF-1.7")
            for allow in (False, True):
                _, refused = check_documents("legal-es/", discover_pdf_files(Path(tmp)), allow_unlisted=allow)
                self.assertIn("Taken off the list", refused[0]["reason"])

    def test_only_refused_files_means_nothing_is_uploaded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "2025-540-booklet.html").write_text("<html>Access Denied</html>", encoding="utf-8")
            storage_client = MagicMock()
            res = upload_and_index_local_pdfs(
                prefix="tax-ca/", local_dir=Path(tmp), storage_client=storage_client, de_client=MagicMock(),
                config=GCPConfig(project_id="p", bucket_name="b", data_store_map={"tax-ca/": "c"}))
        self.assertEqual(res["status"], "all_files_refused")
        storage_client.bucket.assert_not_called()


if __name__ == "__main__":
    unittest.main()
