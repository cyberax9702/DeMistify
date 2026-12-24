"""Download the official everyday-legal guides listed in sources.json and index them.

Covers housing, debt, medical bills, public benefits, and workplace rights. Every PDF or
HTML page is checked before upload, then imported into DATA_STORE_LEGAL.
"""

from __future__ import annotations

import argparse
import html
import logging
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import google.auth
import requests
from google.api_core import exceptions as gcp_exceptions
from google.cloud import discoveryengine_v1 as discoveryengine
from google.cloud import storage

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from demistify.config import GCPConfig, load_manifest_collections  # noqa: E402
from demistify.html_clean import main_content_html  # noqa: E402

logger = logging.getLogger(__name__)

LEGAL_PREFIX = "legal/"

CONTENT_TYPES = {".pdf": "application/pdf", ".html": "text/html"}


def load_legal_documents(prefix: str = LEGAL_PREFIX) -> List[Dict[str, str]]:
    """Read the `legal/` guides from sources.json, the single source of truth."""
    return [
        doc
        for col in load_manifest_collections()
        if col.get("prefix") == prefix
        for doc in col.get("documents", [])
        if doc.get("source_url")
        and (doc.get("retrieval_mode") == "automated" or doc.get("local_path"))
    ]


def payload_problem(filename: str, payload: bytes, expect_text: str = "") -> str:
    """Return why a download must not be indexed, or "" when it looks right.

    Government sites often answer bots with an HTML error or "verify you are human"
    page and a 200 status. Indexing one would let Demistify cite it as official text.
    """
    if not payload:
        return "Zero-byte file"
    if filename.endswith(".pdf"):
        return "" if payload.startswith(b"%PDF-") else "Non-PDF payload"
    text = payload.decode("utf-8", errors="replace")
    visible = re.sub(r"(?is)<(script|style)\b.*?</\1>|<[^>]+>", " ", text)
    visible = " ".join(html.unescape(visible).split())
    if "<html" not in text[:5000].lower():
        return "Not an HTML page"
    if len(visible) < 800:
        return "Page has almost no text (possible bot check or script-only page)"
    if expect_text and expect_text.lower() not in visible.lower():
        return f"Expected text not found: {expect_text!r}"
    return ""


def decode_page(payload: bytes) -> str:
    try:
        return payload.decode("utf-8")
    except UnicodeDecodeError:
        return payload.decode("cp1252", errors="replace")


def prepare_payload(doc: Dict[str, str], payload: bytes) -> Tuple[bytes, str]:
    """Check a download and strip web menus. Returns (bytes to index, problem or "")."""
    filename, expect_text = doc["filename"], doc.get("expect_text", "")
    problem = payload_problem(filename, payload, expect_text)
    if problem or filename.endswith(".pdf"):
        return payload, problem
    cleaned = main_content_html(decode_page(payload), doc["title"], doc.get("language", "en")).encode("utf-8")
    problem = payload_problem(filename, cleaned, expect_text)
    return cleaned, f"After removing menus: {problem}" if problem else ""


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
    prefix: str = LEGAL_PREFIX,
) -> Dict[str, object]:
    """Download available official legal PDFs, upload to GCS `legal/`, and index them."""
    cfg = config or GCPConfig()
    data_store_id = cfg.data_store_for_prefix(prefix)
    documents = load_legal_documents(prefix)

    if dry_run:
        return {
            "dry_run": True,
            "bucket": cfg.bucket_name,
            "data_store_id": data_store_id,
            "planned_documents": [d["filename"] for d in documents],
        }

    creds, _ = google.auth.default(
        scopes=["https://www.googleapis.com/auth/cloud-platform"],
        quota_project_id=cfg.project_id,
    )
    storage_client = storage.Client(project=cfg.project_id, credentials=creds)
    bucket = storage_client.bucket(cfg.bucket_name)

    uploaded: List[Dict[str, str]] = []
    skipped: List[Dict[str, str]] = []

    for doc in documents:
        filename = doc["filename"]
        url = doc["source_url"]
        gcs_path = f"{prefix}{filename}"
        payload = b""

        print(f"Reading {doc.get('local_path') or url} ...")
        try:
            if doc.get("local_path"):  # saved by hand: the site blocks automated downloads
                content = (PROJECT_ROOT / doc["local_path"]).read_bytes()
            else:
                resp = requests.get(url, headers=HEADERS, timeout=60)
                resp.raise_for_status()
                content = resp.content
            payload, problem = prepare_payload(doc, content)
        except (requests.exceptions.RequestException, OSError) as exc:
            problem = f"{type(exc).__name__}: {exc}"
        if problem:
            print(f"  [SKIP] {problem}")
            skipped.append({"filename": filename, "url": url, "reason": problem})
            continue

        blob = bucket.blob(gcs_path)
        content_type = CONTENT_TYPES[Path(filename).suffix]
        blob.upload_from_string(payload, content_type=content_type)
        print(f"  [OK] Uploaded {gcs_path} ({len(payload) / 1_048_576:.2f} MB)")
        uploaded.append(doc)

    if skipped:
        print("\nSave these in your browser to data/raw/legal/ under the exact filename shown,")
        print("then run scripts/upload_local_docs.py --prefix legal/ --local-dir data/raw/legal")
        for item in skipped:
            print(f"  {item['filename']}  <-  {item['url']}")

    if not uploaded:
        return {"uploaded": [], "skipped": skipped, "status": "no_files_uploaded"}

    de_client = discoveryengine.DocumentServiceClient(credentials=creds)
    parent = de_client.branch_path(
        project=cfg.project_id,
        location=cfg.location,
        data_store=data_store_id,
        branch="default_branch",
    )
    suffixes = sorted({Path(d["filename"]).suffix for d in uploaded})
    gcs_uris = [f"gs://{cfg.bucket_name}/{prefix}*{ext}" for ext in suffixes]
    request = discoveryengine.ImportDocumentsRequest(
        parent=parent,
        gcs_source=discoveryengine.GcsSource(
            input_uris=gcs_uris,
            data_schema="content",
        ),
        reconciliation_mode=discoveryengine.ImportDocumentsRequest.ReconciliationMode.INCREMENTAL,
    )
    print(f"\nTriggering import for {data_store_id} from {', '.join(gcs_uris)} ...")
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
    parser.add_argument("--prefix", default=LEGAL_PREFIX, choices=["legal/", "legal-es/"])
    args = parser.parse_args()
    result = seed_legal_documents(
        dry_run=args.dry_run,
        wait_for_completion=not args.no_wait,
        prefix=args.prefix,
    )
    print("\nSummary:", result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
