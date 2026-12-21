"""Download official US Federal & California public legal rights PDFs into GCS and index them.

Targets high-impact, plain-text-friendly official government legal handbooks (tenant rights,
workplace rights, fair labor / wage rights, consumer & bankruptcy basics) under the `legal/`
prefix and triggers Vertex AI Search indexing on DATA_STORE_LEGAL.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional

import google.auth
import requests
from google.api_core import exceptions as gcp_exceptions
from google.cloud import discoveryengine_v1 as discoveryengine
from google.cloud import storage

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from demistify.config import GCPConfig  # noqa: E402

logger = logging.getLogger(__name__)

LEGAL_PREFIX = "legal/"

LEGAL_DOCUMENTS: List[Dict[str, str]] = [
    {
        "filename": "ca-tenants-guide-residential-rights-and-responsibilities.pdf",
        "title": "California Tenants: A Guide to Residential Tenants' and Landlords' Rights and Responsibilities",
        "agency": "California Department of Real Estate / California Courts",
        "jurisdiction": "US-CA",
        "url": "https://www.courts.ca.gov/documents/California-Tenants-Guide.pdf",
    },
    {
        "filename": "eeoc-know-your-rights-workplace-discrimination.pdf",
        "title": "EEOC Know Your Rights: Workplace Discrimination is Illegal",
        "agency": "U.S. Equal Employment Opportunity Commission (EEOC)",
        "jurisdiction": "US-Federal",
        "url": "https://www.eeoc.gov/sites/default/files/2023-06/22-088_EEOC_KnowYourRights6.12ScreenRdr.pdf",
    },
    {
        "filename": "dol-handy-reference-guide-fair-labor-standards-act.pdf",
        "title": "U.S. Department of Labor: Handy Reference Guide to the Fair Labor Standards Act (FLSA)",
        "agency": "U.S. Department of Labor (DOL)",
        "jurisdiction": "US-Federal",
        "url": "https://www.dol.gov/sites/dolgov/files/WHD/legacy/files/FairLaborStandAct.pdf",
    },
    {
        "filename": "dol-employee-guide-fmla-family-medical-leave.pdf",
        "title": "U.S. Department of Labor: The Employee's Guide to the Family and Medical Leave Act (FMLA)",
        "agency": "U.S. Department of Labor (DOL)",
        "jurisdiction": "US-Federal",
        "url": "https://www.dol.gov/sites/dolgov/files/WHD/legacy/files/employeeguide.pdf",
    },
    {
        "filename": "cfpb-consumer-guide-debt-collection-rights.pdf",
        "title": "CFPB: Know Your Rights When a Debt Collector Calls",
        "agency": "Consumer Financial Protection Bureau (CFPB)",
        "jurisdiction": "US-Federal",
        "url": "https://files.consumerfinance.gov/f/documents/cfpb_your-money-your-goals_debt_collection_handout.pdf",
    },
]

HEADERS = {
    "User-Agent": os.environ.get(
        "DEMISTIFY_USER_AGENT",
        "Mozilla/5.0 (compatible; DemistifyOpenGovBot/1.0)",
    )
}


def seed_legal_documents(
    *,
    config: Optional[GCPConfig] = None,
    dry_run: bool = False,
    wait_for_completion: bool = True,
) -> Dict[str, object]:
    """Download available official legal PDFs, upload to GCS `legal/`, and index them."""
    cfg = config or GCPConfig()
    data_store_id = cfg.data_store_for_prefix(LEGAL_PREFIX)

    if dry_run:
        return {
            "dry_run": True,
            "bucket": cfg.bucket_name,
            "data_store_id": data_store_id,
            "planned_documents": [d["filename"] for d in LEGAL_DOCUMENTS],
        }

    creds, _ = google.auth.default(
        scopes=["https://www.googleapis.com/auth/cloud-platform"],
        quota_project_id=cfg.project_id,
    )
    storage_client = storage.Client(project=cfg.project_id, credentials=creds)
    bucket = storage_client.bucket(cfg.bucket_name)

    uploaded: List[Dict[str, str]] = []
    skipped: List[Dict[str, str]] = []

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        for doc in LEGAL_DOCUMENTS:
            filename = doc["filename"]
            url = doc["url"]
            local_file = tmp_path / filename
            gcs_path = f"{LEGAL_PREFIX}{filename}"

            print(f"Downloading {url} ...")
            try:
                with requests.get(url, headers=HEADERS, stream=True, timeout=60) as resp:
                    resp.raise_for_status()
                    content_type = resp.headers.get("Content-Type", "").lower()
                    if "pdf" not in content_type and not url.lower().endswith(".pdf"):
                        print(f"  [SKIP] Unexpected Content-Type: {content_type}")
                        skipped.append({"filename": filename, "reason": f"Content-Type {content_type}"})
                        continue
                    with open(local_file, "wb") as handle:
                        for chunk in resp.iter_content(chunk_size=65536):
                            if chunk:
                                handle.write(chunk)
            except requests.exceptions.Timeout as exc:
                print(f"  [TIMEOUT] {url}: {exc}")
                skipped.append({"filename": filename, "reason": f"Timeout: {exc}"})
                continue
            except requests.exceptions.RequestException as exc:
                print(f"  [ERROR] {url}: {exc}")
                skipped.append({"filename": filename, "reason": str(exc)})
                continue

            size_bytes = local_file.stat().st_size
            if size_bytes == 0:
                print(f"  [SKIP] Zero-byte download for {filename}")
                skipped.append({"filename": filename, "reason": "Zero-byte file"})
                continue

            # Verify PDF magic header so HTML error pages aren't uploaded as PDFs
            with open(local_file, "rb") as check_f:
                magic = check_f.read(5)
            if magic != b"%PDF-":
                print(f"  [SKIP] Not a valid PDF binary (header={magic!r}) for {filename}")
                skipped.append({"filename": filename, "reason": "Non-PDF payload"})
                continue

            size_mb = size_bytes / (1024 * 1024)
            print(f"  Downloaded {size_mb:.2f} MB -> uploading to gs://{cfg.bucket_name}/{gcs_path}")
            blob = bucket.blob(gcs_path)
            blob.content_type = "application/pdf"
            blob.upload_from_filename(str(local_file))
            print(f"  [OK] Uploaded {gcs_path}")
            uploaded.append(doc)

    if not uploaded:
        return {"uploaded": [], "skipped": skipped, "status": "no_files_uploaded"}

    de_client = discoveryengine.DocumentServiceClient(credentials=creds)
    parent = de_client.branch_path(
        project=cfg.project_id,
        location=cfg.location,
        data_store=data_store_id,
        branch="default_branch",
    )
    gcs_uri = f"gs://{cfg.bucket_name}/{LEGAL_PREFIX}*.pdf"
    request = discoveryengine.ImportDocumentsRequest(
        parent=parent,
        gcs_source=discoveryengine.GcsSource(
            input_uris=[gcs_uri],
            data_schema="content",
        ),
        reconciliation_mode=discoveryengine.ImportDocumentsRequest.ReconciliationMode.INCREMENTAL,
    )
    print(f"\nTriggering import for {data_store_id} from {gcs_uri} ...")
    try:
        operation = de_client.import_documents(request=request)
        print(f"  Operation started: {operation.operation.name}")
        summary: Dict[str, object] = {
            "uploaded": [d["filename"] for d in uploaded],
            "skipped": skipped,
            "operation_name": operation.operation.name,
            "status": "started",
        }
        if wait_for_completion:
            print("  Waiting for indexing to finish...")
            response = operation.result()
            metadata = discoveryengine.ImportDocumentsMetadata(operation.metadata)
            print(
                f"  [DONE] Success: {metadata.success_count}, "
                f"Failure: {metadata.failure_count}"
            )
            summary["status"] = "completed"
            summary["success_count"] = metadata.success_count
            summary["failure_count"] = metadata.failure_count
            if response.error_samples:
                print(f"  Error samples: {response.error_samples[:3]}")
        return summary
    except gcp_exceptions.GoogleAPIError as exc:
        raise RuntimeError(f"Discovery Engine import failed for legal/: {exc}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed official US/CA public legal guides.")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-wait", action="store_true")
    args = parser.parse_args()
    result = seed_legal_documents(
        dry_run=args.dry_run,
        wait_for_completion=not args.no_wait,
    )
    print("\nSummary:", result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
