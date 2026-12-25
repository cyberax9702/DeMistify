"""Download the official everyday-legal guides listed in sources.json and index them.

Covers housing, debt, medical bills, public benefits, and workplace rights. Every PDF or
HTML page is checked before upload, then imported into DATA_STORE_LEGAL.

Some sites refuse automated downloads. For those, a copy saved by hand in a browser to
data/raw/<prefix>/<filename> is used instead and gets the same checks.
"""

from __future__ import annotations

import argparse
import html
import logging
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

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


def fetch_document(doc: Dict[str, str], prefix: str) -> Tuple[bytes, str, str]:
    """Get one guide ready to index. Returns (bytes, where they came from, problem or "").

    The live page is used when the site allows it, so a saved copy can't hide a newer version.
    """
    problem = ""
    if not doc.get("local_path"):
        try:
            resp = requests.get(doc["source_url"], headers=HEADERS, timeout=60)
            resp.raise_for_status()
            payload, problem = prepare_payload(doc, resp.content)
        except requests.exceptions.RequestException as exc:
            payload, problem = b"", f"{type(exc).__name__}: {exc}"
        if not problem:
            return payload, "website", ""

    saved = PROJECT_ROOT / (doc.get("local_path") or f"data/raw/{prefix}{doc['filename']}")
    try:
        payload, saved_problem = prepare_payload(doc, saved.read_bytes())
    except FileNotFoundError:
        return b"", "", problem or "This site refuses automated downloads and no saved copy was found"
    except OSError as exc:
        return b"", "", f"{type(exc).__name__}: {exc}"
    return payload, "saved copy", f"Saved copy: {saved_problem}" if saved_problem else ""


def print_skipped(skipped: List[Dict[str, object]], prefix: str) -> None:
    """Say which guides are missing, and which of them the site can do without."""
    groups = (
        ("Missing", [s for s in skipped if not s["optional"]]),
        ("Optional, only if you want to save them by hand", [s for s in skipped if s["optional"]]),
    )
    for heading, items in groups:
        if items:
            print(f"\n{heading}:")
            for item in items:
                print(f"  {item['filename']}  <-  {item['url']}  ({item['reason']})")
    if skipped:
        print(f"\nTo add one, save the page in your browser as data/raw/{prefix}<filename shown above>")
        print(f"and run this again: scripts/seed_gov_legal_docs.py --prefix {prefix}")


def seed_legal_documents(
    *,
    config: Optional[GCPConfig] = None,
    dry_run: bool = False,
    check_only: bool = False,
    wait_for_completion: bool = True,
    prefix: str = LEGAL_PREFIX,
) -> Dict[str, object]:
    """Download available official legal PDFs, upload to GCS `legal/`, and index them.

    check_only downloads and checks every guide, and changes nothing in Google Cloud.
    """
    documents = load_legal_documents(prefix)
    uploaded: List[Dict[str, str]] = []
    skipped: List[Dict[str, object]] = []

    def ready_documents():
        for doc in documents:
            print(f"Reading {doc['source_url']} ...")
            payload, came_from, problem = fetch_document(doc, prefix)
            if problem:
                print(f"  [SKIP] {problem}")
                skipped.append({
                    "filename": doc["filename"], "url": doc["source_url"],
                    "reason": problem, "optional": bool(doc.get("optional")),
                })
            else:
                yield doc, payload, came_from

    if check_only:
        for doc, payload, came_from in ready_documents():
            print(f"  [OK] {doc['filename']} from the {came_from} ({len(payload) / 1_048_576:.2f} MB)")
            uploaded.append(doc)
        print_skipped(skipped, prefix)
        return {"checked": [d["filename"] for d in uploaded], "skipped": skipped, "status": "checked"}

    cfg = config or GCPConfig()
    data_store_id = cfg.data_store_for_prefix(prefix)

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

    for doc, payload, came_from in ready_documents():
        gcs_path = f"{prefix}{doc['filename']}"
        blob = bucket.blob(gcs_path)
        blob.upload_from_string(payload, content_type=CONTENT_TYPES[Path(doc["filename"]).suffix])
        print(f"  [OK] Uploaded {gcs_path} from the {came_from} ({len(payload) / 1_048_576:.2f} MB)")
        uploaded.append(doc)

    print_skipped(skipped, prefix)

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


def remove_withdrawn_documents(
    prefix: str,
    *,
    config: Optional[GCPConfig] = None,
    dry_run: bool = False,
    bucket: Optional[Any] = None,
    documents: Optional[Any] = None,
) -> Dict[str, object]:
    """Delete guides listed under withdrawn_documents from the bucket and from the data store.

    Both matter: every import reads the whole bucket folder, so a copy left there comes back.
    """
    cfg = config or GCPConfig()
    names = {
        f"gs://{cfg.bucket_name}/{prefix}{d['filename']}": f"{prefix}{d['filename']}"
        for col in load_manifest_collections()
        if col.get("prefix") == prefix
        for d in col.get("withdrawn_documents", [])
    }
    bucket = bucket or storage.Client(project=cfg.project_id).bucket(cfg.bucket_name)
    documents = documents or discoveryengine.DocumentServiceClient()
    branch = (
        f"projects/{cfg.project_id}/locations/{cfg.location}/collections/default_collection/"
        f"dataStores/{cfg.data_store_for_prefix(prefix)}/branches/default_branch"
    )
    files = [path for path in names.values() if bucket.blob(path).exists()]
    indexed = [d for d in documents.list_documents(parent=branch) if d.content.uri in names]
    if not dry_run:
        for path in files:
            bucket.blob(path).delete()
        for document in indexed:
            documents.delete_document(name=document.name)
    return {
        "status": "would_remove" if dry_run else "removed",
        "bucket_files": files,
        "index_documents": [d.content.uri for d in indexed],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed official US/CA public legal guides.")
    parser.add_argument("--dry-run", action="store_true", help="List the guides and stop.")
    parser.add_argument(
        "--check", action="store_true",
        help="Download and check every guide without changing anything in Google Cloud.",
    )
    parser.add_argument(
        "--remove-withdrawn", action="store_true",
        help="Delete withdrawn guides from the bucket and the index. Add --dry-run to only list them.",
    )
    parser.add_argument("--no-wait", action="store_true")
    parser.add_argument("--prefix", default=LEGAL_PREFIX, choices=["legal/", "legal-es/"])
    args = parser.parse_args()
    if args.remove_withdrawn:
        print(remove_withdrawn_documents(args.prefix, dry_run=args.dry_run))
        return 0
    result = seed_legal_documents(
        dry_run=args.dry_run,
        check_only=args.check,
        wait_for_completion=not args.no_wait,
        prefix=args.prefix,
    )
    print("\nSummary:", {**result, "skipped": [s["filename"] for s in result.get("skipped", [])]})
    missing = [s for s in result.get("skipped", []) if not s["optional"]]
    return 1 if args.check and missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
