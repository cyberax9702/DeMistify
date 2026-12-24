"""Central configuration and dynamic Jurisdiction Pack loader for Demistify."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ENV_PATH = PROJECT_ROOT / ".env"
DEFAULT_MANIFEST_PATH = PROJECT_ROOT / "data" / "manifests" / "sources.json"


def load_dotenv_file(env_path: Path = DEFAULT_ENV_PATH) -> Dict[str, str]:
    """Load key=value pairs from a local .env file without overriding existing env vars."""
    loaded: Dict[str, str] = {}
    if not env_path.exists() or not env_path.is_file():
        return loaded

    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
                loaded[key] = val
    except OSError as exc:
        logger.warning("Could not read .env file %s: %s", env_path, exc)
    return loaded


# Automatically load local .env if present (gitignored for contributor safety)
load_dotenv_file()


def load_manifest_collections(
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
) -> List[Dict[str, Any]]:
    """Load Jurisdiction Pack collection definitions from data/manifests/sources.json."""
    if not manifest_path.exists():
        return []
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        cols = data.get("collections", [])
        return cols if isinstance(cols, list) else []
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Could not parse manifest %s: %s", manifest_path, exc)
        return []


def _default_data_store_map(
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
) -> Dict[str, str]:
    """Resolve prefix -> Data Store ID dynamically from sources.json + environment variables."""
    mapping: Dict[str, str] = {}
    for col in load_manifest_collections(manifest_path):
        prefix = str(col.get("prefix", "")).strip()
        if not prefix:
            continue
        normalized = prefix if prefix.endswith("/") else f"{prefix}/"
        env_var = str(col.get("data_store_env_var", "")).strip()
        ds_id = (
            os.environ.get(env_var, "").strip() if env_var else ""
        ) or str(col.get("data_store_id", "")).strip()
        if ds_id:
            mapping[normalized] = ds_id

    # Fallback defaults if manifest wasn't present
    mapping.setdefault(
        "tax-fed/", os.environ.get("DATA_STORE_TAX_FED", "your-tax-fed-datastore-id")
    )
    mapping.setdefault(
        "tax-ca/", os.environ.get("DATA_STORE_TAX_CA", "your-tax-ca-datastore-id")
    )
    mapping.setdefault(
        "legal/", os.environ.get("DATA_STORE_LEGAL", "your-legal-datastore-id")
    )
    return mapping


@dataclass(frozen=True)
class GCPConfig:
    """Immutable configuration for Google Cloud Storage, Discovery Engine, and Vertex AI."""

    project_id: str = field(
        default_factory=lambda: os.environ.get("GCP_PROJECT_ID", "your-gcp-project-id")
    )
    location: str = field(
        default_factory=lambda: os.environ.get("GCP_LOCATION", "global")
    )
    bucket_name: str = field(
        default_factory=lambda: os.environ.get(
            "GCS_BUCKET_NAME", "your-gov-docs-bucket-name"
        )
    )
    vertex_region: str = field(
        default_factory=lambda: os.environ.get("VERTEX_REGION", "global")
    )
    gemini_model: str = field(
        default_factory=lambda: os.environ.get("GEMINI_MODEL", "gemini-3-flash-preview")
    )
    engine_id: str = field(
        default_factory=lambda: os.environ.get(
            "DISCOVERY_ENGINE_ID", "your-discovery-engine-id"
        )
    )
    synthesis_backend: str = field(
        default_factory=lambda: os.environ.get("SYNTHESIS_BACKEND", "discoveryengine")
    )
    data_store_map: Dict[str, str] = field(default_factory=_default_data_store_map)

    def data_store_for_prefix(self, prefix: str) -> str:
        """Return the Discovery Engine Data Store ID for a normalized GCS prefix."""
        normalized = prefix if prefix.endswith("/") else f"{prefix}/"
        if normalized not in self.data_store_map:
            raise KeyError(f"Unknown GCS prefix '{normalized}'.")
        return self.data_store_map[normalized]

    def has_data_store(self, prefix: str) -> bool:
        """True when a real (non-placeholder) data store is configured for a prefix."""
        normalized = prefix if prefix.endswith("/") else f"{prefix}/"
        ds_id = self.data_store_map.get(normalized, "")
        return bool(ds_id) and not ds_id.startswith("your-")

    def data_store_path(self, prefix: str) -> str:
        """Return the full Discovery Engine resource path for a GCS prefix."""
        ds_id = self.data_store_for_prefix(prefix)
        return (
            f"projects/{self.project_id}/locations/{self.location}/"
            f"collections/default_collection/dataStores/{ds_id}"
        )

    def engine_serving_config(self) -> str:
        """Return the default_search serving config path for the GenAI App Builder engine."""
        return (
            f"projects/{self.project_id}/locations/{self.location}/"
            f"collections/default_collection/engines/{self.engine_id}/"
            f"servingConfigs/default_search"
        )
