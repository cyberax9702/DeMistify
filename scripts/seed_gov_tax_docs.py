import os
import sys
import tempfile
from pathlib import Path
from typing import Dict, List

import requests
from google.cloud import discoveryengine_v1 as discoveryengine
from google.cloud import storage

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from demistify.config import GCPConfig  # noqa: E402
from demistify.source_checks import payload_problem, provenance  # noqa: E402

_CFG = GCPConfig()
PROJECT_ID = _CFG.project_id
LOCATION = _CFG.location
BUCKET_NAME = _CFG.bucket_name

# Map each GCS folder prefix to its Discovery Engine Data Store ID (loaded from .env / env vars)
DATA_STORE_MAP: Dict[str, str] = dict(_CFG.data_store_map)

DOCUMENTS: Dict[str, List[Dict[str, str]]] = {
    "tax-fed/": [
        {
            "filename": "irs-pub-17-your-federal-income-tax.pdf",
            "url": "https://www.irs.gov/pub/irs-pdf/p17.pdf",
        },
        {
            "filename": "irs-pub-501-dependents-standard-deduction.pdf",
            "url": "https://www.irs.gov/pub/irs-pdf/p501.pdf",
        },
        {
            "filename": "irs-pub-525-taxable-and-nontaxable-income.pdf",
            "url": "https://www.irs.gov/pub/irs-pdf/p525.pdf",
        },
        {
            "filename": "irs-pub-550-investment-income-and-expenses.pdf",
            "url": "https://www.irs.gov/pub/irs-pdf/p550.pdf",
        },
        {
            "filename": "irs-pub-590a-contributions-to-iras.pdf",
            "url": "https://www.irs.gov/pub/irs-pdf/p590a.pdf",
        },
        {
            "filename": "irs-pub-590b-distributions-from-iras.pdf",
            "url": "https://www.irs.gov/pub/irs-pdf/p590b.pdf",
        },
        {
            "filename": "irs-rev-proc-2025-32-tax-year-2026-inflation-adjustments.pdf",
            "url": "https://www.irs.gov/pub/irs-drop/rp-25-32.pdf",
        },
        {
            "filename": "irs-notice-2025-67-tax-year-2026-retirement-and-ira-limits.pdf",
            "url": "https://www.irs.gov/pub/irs-drop/n-25-67.pdf",
        },
        {
            "filename": "irs-2026-form-1040-es-estimated-tax-and-rate-schedules.pdf",
            "url": "https://www.irs.gov/pub/irs-pdf/f1040es.pdf",
        },
        {
            "filename": "irs-2026-pub-15t-federal-income-tax-withholding-methods.pdf",
            "url": "https://www.irs.gov/pub/irs-pdf/p15t.pdf",
        },
        {
            "filename": "irs-pub-1-your-rights-as-a-taxpayer.pdf",
            "url": "https://www.irs.gov/pub/irs-pdf/p1.pdf",
        },
        {
            "filename": "irs-pub-594-collection-process.pdf",
            "url": "https://www.irs.gov/pub/irs-pdf/p594.pdf",
        },
        {
            "filename": "irs-pub-596-earned-income-credit.pdf",
            "url": "https://www.irs.gov/pub/irs-pdf/p596.pdf",
        },
    ],
    "tax-ca/": [
        {
            "filename": "ftb-540-personal-income-tax-booklet.pdf",
            "url": "https://www.ftb.ca.gov/forms/2025/2025-540-booklet.pdf",
        },
        {
            "filename": "ftb-pub-1001-supplemental-guidelines-ca-adjustments.pdf",
            "url": "https://www.ftb.ca.gov/forms/2025/2025-1001-publication.pdf",
        },
        {
            "filename": "ftb-pub-1031-guidelines-determining-resident-status.pdf",
            "url": "https://www.ftb.ca.gov/forms/2025/2025-1031-publication.pdf",
        },
    ],
}

HEADERS = {
    "User-Agent": os.environ.get(
        "DEMISTIFY_USER_AGENT",
        "Mozilla/5.0 (compatible; DemistifyOpenGovBot/1.0)",
    )
}


def upload_documents() -> List[str]:
    """Download PDFs and upload them to GCS. Returns prefixes with >= 1 uploaded file."""
    storage_client = storage.Client(project=PROJECT_ID)
    bucket = storage_client.bucket(BUCKET_NAME)
    uploaded_prefixes: List[str] = []

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)

        for prefix, items in DOCUMENTS.items():
            uploaded_count = 0
            for item in items:
                filename = item["filename"]
                url = item["url"]
                local_file = tmp_path / filename
                gcs_path = f"{prefix}{filename}"

                print(f"Downloading {url} ...")
                try:
                    with requests.get(url, headers=HEADERS, stream=True, timeout=60) as resp:
                        resp.raise_for_status()
                        content_type = resp.headers.get("Content-Type", "").lower()
                        if "pdf" not in content_type and not url.endswith(".pdf"):
                            print(f"  [SKIP] Unexpected Content-Type: {content_type}")
                            continue

                        with open(local_file, "wb") as f:
                            for chunk in resp.iter_content(chunk_size=1024 * 64):
                                if chunk:
                                    f.write(chunk)
                except requests.RequestException as exc:
                    print(f"  [ERROR] Failed to download {url}: {exc}")
                    continue

                payload = local_file.read_bytes()
                problem = payload_problem(filename, payload)
                if problem:
                    print(f"  [SKIP] {problem}")
                    continue

                size_mb = os.path.getsize(local_file) / (1024 * 1024)
                print(f"  Downloaded {size_mb:.2f} MB -> uploading to gs://{BUCKET_NAME}/{gcs_path}")

                blob = bucket.blob(gcs_path)
                blob.content_type = "application/pdf"
                blob.metadata = provenance({"source_url": url}, payload, "website")
                blob.upload_from_filename(str(local_file))
                print(f"  [OK] Uploaded {gcs_path}")
                uploaded_count += 1

            if uploaded_count > 0:
                uploaded_prefixes.append(prefix)

    return uploaded_prefixes


def trigger_imports(prefixes: List[str], wait_for_completion: bool = True) -> None:
    """Trigger Discovery Engine GCS imports for each uploaded prefix."""
    de_client = discoveryengine.DocumentServiceClient()

    for prefix in prefixes:
        data_store_id = DATA_STORE_MAP.get(prefix)
        if not data_store_id:
            print(f"[SKIP] No data store ID mapped for prefix '{prefix}'")
            continue

        parent = de_client.branch_path(
            project=PROJECT_ID,
            location=LOCATION,
            data_store=data_store_id,
            branch="default_branch",
        )
        gcs_uri = f"gs://{BUCKET_NAME}/{prefix}*.pdf"

        request = discoveryengine.ImportDocumentsRequest(
            parent=parent,
            gcs_source=discoveryengine.GcsSource(
                input_uris=[gcs_uri],
                data_schema="content",  # Required for unstructured PDFs
            ),
            # INCREMENTAL adds/updates docs without wiping existing ones.
            # Switch to FULL if you want removed PDFs purged from the index.
            reconciliation_mode=discoveryengine.ImportDocumentsRequest.ReconciliationMode.INCREMENTAL,
        )

        print(f"\nTriggering import for {data_store_id} from {gcs_uri} ...")
        operation = de_client.import_documents(request=request)
        print(f"  Operation started: {operation.operation.name}")

        if wait_for_completion:
            print("  Waiting for indexing to finish (this can take several minutes)...")
            response = operation.result()
            metadata = discoveryengine.ImportDocumentsMetadata(operation.metadata)
            print(
                f"  [DONE] Success: {metadata.success_count}, "
                f"Failure: {metadata.failure_count}"
            )
            if response.error_samples:
                print(f"  Error samples: {response.error_samples[:3]}")


if __name__ == "__main__":
    updated_prefixes = upload_documents()
    if updated_prefixes:
        trigger_imports(updated_prefixes, wait_for_completion=True)
    else:
        print("No files were uploaded; skipping Discovery Engine imports.")
