"""Upload locally downloaded government PDFs to GCS and trigger Discovery Engine import.

Designed for publications whose official portals block automated scraping (such as
California FTB) or for curated legal/regulatory PDFs staged under data/raw/<prefix>/.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests
from google.api_core import exceptions as gcp_exceptions
from google.cloud import discoveryengine_v1 as discoveryengine
from google.cloud import storage

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from demistify.config import GCPConfig, load_manifest_collections  # noqa: E402
from demistify.source_checks import (  # noqa: E402
    listed_document,
    prepare_payload,
    provenance,
    withdrawn_reason,
)

logger = logging.getLogger(__name__)

# Explicit discrete allowed extensions (no broad wildcards like *.pdf* or *.html*)
ALLOWED_EXTENSIONS = (".pdf", ".html")
CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".html": "text/html",
}
BLOCKED_TEMP_SUFFIXES = (".bak", ".tmp", ".swp", ".swo", ".~", ":zone.identifier")


class ManifestError(ValueError):
    """Raised when a source manifest is missing required fields or malformed."""


class IngestionError(RuntimeError):
    """Raised when uploading or indexing fails due to I/O or cloud API errors."""


def load_manifest(manifest_path: Path) -> Dict[str, Any]:
    """Load and validate data/manifests/sources.json."""
    if not manifest_path.exists():
        raise FileNotFoundError(f"Manifest file not found: {manifest_path}")
    if manifest_path.stat().st_size == 0:
        raise ManifestError(f"Manifest file is empty (0 bytes): {manifest_path}")

    try:
        raw = manifest_path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ManifestError(f"Manifest JSON is malformed: {exc}") from exc

    if not isinstance(data, dict):
        raise ManifestError("Manifest root must be a JSON object.")

    if not (data.get("project_id") or data.get("project_id_env_var")):
        raise ManifestError("Manifest missing required 'project_id' or 'project_id_env_var'.")
    if not (data.get("bucket_name") or data.get("bucket_name_env_var")):
        raise ManifestError("Manifest missing required 'bucket_name' or 'bucket_name_env_var'.")
    if not data.get("location") or "collections" not in data:
        raise ManifestError("Manifest missing required fields: location, collections")

    if not isinstance(data["collections"], list):
        raise ManifestError("Manifest 'collections' must be a list.")

    for idx, col in enumerate(data["collections"]):
        if not isinstance(col, dict):
            raise ManifestError(f"Collection entry #{idx} must be a JSON object.")
        if not col.get("prefix"):
            raise ManifestError(f"Collection entry #{idx} missing required field 'prefix'.")
        if not (col.get("data_store_id") or col.get("data_store_env_var")):
            raise ManifestError(
                f"Collection entry #{idx} missing required 'data_store_id' or 'data_store_env_var'."
            )

    return data


def discover_document_files(local_dir: Path) -> List[Path]:
    """Return sorted, non-empty PDF/HTML document files using explicit extension matching.

    Explicitly rejects hidden files, backup/editor files (.bak, .tmp, .swp, .~),
    Windows NTFS Zone.Identifier metadata streams, directories, and zero-byte files.
    """
    if not local_dir.exists():
        raise FileNotFoundError(f"Local directory does not exist: {local_dir}")
    if not local_dir.is_dir():
        raise NotADirectoryError(f"Expected a directory, got file: {local_dir}")

    # Explicit discrete extension matching — never *.pdf* or .*
    candidates: List[Path] = []
    for ext in ALLOWED_EXTENSIONS:
        candidates.extend(local_dir.glob(f"*{ext}"))
        candidates.extend(local_dir.glob(f"*{ext.upper()}"))

    # Deduplicate while preserving deterministic sort order
    unique_candidates = sorted(set(candidates))
    valid_files: List[Path] = []

    for path in unique_candidates:
        name_lower = path.name.lower()
        if path.name.startswith("."):
            logger.warning("Skipping hidden file: %s", path.name)
            continue
        if any(name_lower.endswith(bad) for bad in BLOCKED_TEMP_SUFFIXES):
            logger.warning("Skipping temporary/backup file: %s", path.name)
            continue
        if path.suffix.lower() not in ALLOWED_EXTENSIONS:
            logger.warning("Skipping unsupported file: %s", path.name)
            continue
        if not path.is_file():
            logger.warning("Skipping non-regular file: %s", path.name)
            continue
        if path.stat().st_size == 0:
            raise ValueError(f"Refusing to upload zero-byte document: {path}")
        valid_files.append(path)

    return valid_files


def check_documents(
    prefix: str, files: List[Path], *, allow_unlisted: bool = False
) -> Tuple[List[Tuple[Path, bytes, Dict[str, str]]], List[Dict[str, str]]]:
    """Put each file through the checks the automated loader uses.

    Returns (files ready to index with their details, files refused with the reason).
    """
    ready: List[Tuple[Path, bytes, Dict[str, str]]] = []
    refused: List[Dict[str, str]] = []
    for path in files:
        doc = listed_document(prefix, path.name)
        reason = withdrawn_reason(prefix, path.name)
        if reason:
            problem = f"Taken off the list: {reason}"
        elif doc is None and not allow_unlisted:
            problem = "Not listed in data/manifests/sources.json, so an answer could not link to it"
        else:
            payload, problem = prepare_payload(
                doc or {"filename": path.name, "title": path.stem}, path.read_bytes()
            )
        if problem:
            logger.warning("Refusing %s: %s", path.name, problem)
            refused.append({"filename": path.name, "reason": problem})
        else:
            saved_on = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
            ready.append((path, payload, provenance(doc or {}, payload, "saved copy", when=saved_on)))
    return ready, refused


def _extensions_to_import(prefix: str, present: List[str], mode: str) -> List[str]:
    """Full mode drops from the index whatever the import doesn't name, so name every kind there is."""
    if mode.lower() != "full":
        return present
    listed = {
        Path(d["filename"]).suffix.lower()
        for c in load_manifest_collections() if c.get("prefix") == prefix
        for d in c.get("documents", [])
    }
    return sorted(set(present) | (listed & set(ALLOWED_EXTENSIONS)))


# Backwards-compatible alias
discover_pdf_files = discover_document_files


def build_import_request(
    *,
    config: GCPConfig,
    prefix: str,
    mode: str = "incremental",
    extensions: Optional[List[str]] = None,
    de_client: Optional[discoveryengine.DocumentServiceClient] = None,
) -> Dict[str, Any]:
    """Construct the exact Discovery Engine import contract payload."""
    normalized_prefix = prefix if prefix.endswith("/") else f"{prefix}/"
    data_store_id = config.data_store_for_prefix(normalized_prefix)

    mode_lower = mode.lower()
    if mode_lower == "incremental":
        reconciliation_mode = (
            discoveryengine.ImportDocumentsRequest.ReconciliationMode.INCREMENTAL
        )
    elif mode_lower == "full":
        reconciliation_mode = (
            discoveryengine.ImportDocumentsRequest.ReconciliationMode.FULL
        )
    else:
        raise ValueError(f"Unsupported mode '{mode}'. Expected 'incremental' or 'full'.")

    if de_client is not None:
        parent = de_client.branch_path(
            project=config.project_id,
            location=config.location,
            data_store=data_store_id,
            branch="default_branch",
        )
    else:
        parent = (
            f"projects/{config.project_id}/locations/{config.location}/"
            f"collections/default_collection/dataStores/{data_store_id}/"
            f"branches/default_branch"
        )

    exts = sorted({e.lower() for e in (extensions or [".pdf"])})
    invalid_exts = [e for e in exts if e not in ALLOWED_EXTENSIONS]
    if invalid_exts:
        raise ValueError(f"Unsupported extensions for import: {', '.join(invalid_exts)}")

    input_uris = [f"gs://{config.bucket_name}/{normalized_prefix}*{ext}" for ext in exts]
    return {
        "parent": parent,
        "data_store_id": data_store_id,
        "gcs_uri": input_uris[0],
        "input_uris": input_uris,
        "data_schema": "content",
        "reconciliation_mode": reconciliation_mode,
    }


def upload_and_index_local_pdfs(
    *,
    prefix: str,
    local_dir: Path,
    config: Optional[GCPConfig] = None,
    mode: str = "incremental",
    dry_run: bool = False,
    wait_for_completion: bool = True,
    storage_client: Optional[Any] = None,
    de_client: Optional[Any] = None,
    allow_unlisted: bool = False,
) -> Dict[str, Any]:
    """Upload validated PDF/HTML docs from local_dir to GCS and trigger Discovery Engine import."""
    cfg = config or GCPConfig()
    normalized_prefix = prefix if prefix.endswith("/") else f"{prefix}/"
    ready, refused = check_documents(
        normalized_prefix, discover_document_files(local_dir), allow_unlisted=allow_unlisted
    )
    present_exts = sorted({p.suffix.lower() for p, _, _ in ready}) or [".pdf"]
    import_payload = build_import_request(
        config=cfg,
        prefix=normalized_prefix,
        mode=mode,
        extensions=_extensions_to_import(normalized_prefix, present_exts, mode),
        de_client=de_client,
    )

    if not ready:
        return {
            "dry_run": dry_run,
            "mode": mode.lower(),
            "uploaded_files": [],
            "refused": refused,
            "import_request": import_payload,
            "operation_name": None,
            "status": "all_files_refused" if refused else "no_files_found",
        }

    planned_blobs = [f"{normalized_prefix}{p.name}" for p, _, _ in ready]
    if dry_run:
        return {
            "dry_run": True,
            "mode": mode.lower(),
            "uploaded_files": planned_blobs,
            "refused": refused,
            "import_request": import_payload,
            "operation_name": None,
            "status": "dry_run",
        }

    try:
        s_client = storage_client or storage.Client(project=cfg.project_id)
        bucket = s_client.bucket(cfg.bucket_name)
        uploaded: List[str] = []

        for doc_path, payload, details in ready:
            gcs_path = f"{normalized_prefix}{doc_path.name}"
            blob = bucket.blob(gcs_path)
            blob.content_type = CONTENT_TYPES[doc_path.suffix.lower()]
            blob.metadata = details
            # The checked copy, with web menus taken out, and not the file as it was saved
            blob.upload_from_string(payload, content_type=blob.content_type)
            uploaded.append(gcs_path)
            logger.info("Uploaded gs://%s/%s (%s)", cfg.bucket_name, gcs_path, blob.content_type)

        d_client = de_client or discoveryengine.DocumentServiceClient()
        request = discoveryengine.ImportDocumentsRequest(
            parent=import_payload["parent"],
            gcs_source=discoveryengine.GcsSource(
                input_uris=import_payload["input_uris"],
                data_schema=import_payload["data_schema"],
            ),
            reconciliation_mode=import_payload["reconciliation_mode"],
        )
        operation = d_client.import_documents(request=request)
        op_name = operation.operation.name
        result: Dict[str, Any] = {
            "dry_run": False,
            "mode": mode.lower(),
            "uploaded_files": uploaded,
            "refused": refused,
            "import_request": import_payload,
            "operation_name": op_name,
            "status": "started",
        }

        if wait_for_completion:
            response = operation.result()
            metadata = discoveryengine.ImportDocumentsMetadata(operation.metadata)
            result["status"] = "completed"
            result["success_count"] = metadata.success_count
            result["failure_count"] = metadata.failure_count
            result["error_samples"] = list(response.error_samples[:3])

        return result
    except (requests.exceptions.Timeout, gcp_exceptions.DeadlineExceeded) as exc:
        raise IngestionError(
            f"Timed out while communicating with Google Cloud APIs: {exc}"
        ) from exc
    except (requests.exceptions.ConnectionError, gcp_exceptions.ServiceUnavailable) as exc:
        raise IngestionError(
            f"Network connection failed while reaching Google Cloud APIs: {exc}"
        ) from exc
    except gcp_exceptions.GoogleAPIError as exc:
        raise IngestionError(f"Google Cloud API rejected the request: {exc}") from exc
    except OSError as exc:
        raise IngestionError(f"Local filesystem error reading PDFs: {exc}") from exc


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Upload local government PDFs to GCS and index in Vertex AI Search."
    )
    parser.add_argument(
        "--prefix",
        required=True,
        help="Target GCS prefix mapped to a data store (e.g., tax-ca/, tax-fed/, legal/).",
    )
    parser.add_argument(
        "--local-dir",
        required=True,
        type=Path,
        help="Directory containing locally staged PDF files.",
    )
    parser.add_argument(
        "--mode",
        choices=("incremental", "full"),
        default="incremental",
        help="Discovery Engine reconciliation mode (default: incremental).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate files and print planned upload/import actions without calling GCP.",
    )
    parser.add_argument(
        "--allow-unlisted",
        action="store_true",
        help="Accept files that data/manifests/sources.json does not list. The other checks still apply.",
    )
    parser.add_argument(
        "--no-wait",
        action="store_true",
        help="Return immediately after starting the Discovery Engine import operation.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = parse_args(argv)
    summary = upload_and_index_local_pdfs(
        prefix=args.prefix,
        local_dir=args.local_dir,
        mode=args.mode,
        dry_run=args.dry_run,
        wait_for_completion=not args.no_wait,
        allow_unlisted=args.allow_unlisted,
    )
    print(json.dumps(summary, default=str, indent=2))
    return 1 if summary.get("refused") else 0


if __name__ == "__main__":
    raise SystemExit(main())
