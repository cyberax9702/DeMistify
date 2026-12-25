"""Vertex AI Search (Discovery Engine) retriever over indexed government documents."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import requests
import google.auth
from google.api_core import exceptions as gcp_exceptions
from google.cloud import discoveryengine_v1 as discoveryengine

from demistify.config import GCPConfig

logger = logging.getLogger(__name__)

DEFAULT_MANIFEST_PATH = (
    Path(__file__).resolve().parents[3] / "data" / "manifests" / "sources.json"
)

AGENCY_PORTAL_FALLBACKS: Dict[str, str] = {
    "tax-fed/": "https://www.irs.gov/forms-instructions",
    "tax-ca/": "https://www.ftb.ca.gov/forms/index.html",
    "legal/": "https://www.usa.gov/laws-and-legal-issues",
}


class RetrievalError(RuntimeError):
    """Raised when Vertex AI Search fails due to network or GCP API errors."""


@dataclass(frozen=True)
class RetrievedPassage:
    """A single grounded excerpt retrieved from an official government publication."""

    source_id: str
    prefix: str
    jurisdiction: str
    agency: str
    document_title: str
    filename: str
    official_url: str
    excerpt: str
    page_number: Optional[str] = None


def load_withdrawn_filenames(manifest_path: Path = DEFAULT_MANIFEST_PATH) -> frozenset[str]:
    """Guides taken off the list because they are wrong or out of date. Never answer from them."""
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return frozenset()
    return frozenset(
        d["filename"] for c in data.get("collections", []) for d in c.get("withdrawn_documents", [])
    )


def _load_source_lookup(manifest_path: Path = DEFAULT_MANIFEST_PATH) -> Dict[str, Dict[str, Any]]:
    """Build a filename -> metadata lookup from data/manifests/sources.json."""
    if not manifest_path.exists():
        return {}
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Could not load source manifest %s: %s", manifest_path, exc)
        return {}

    lookup: Dict[str, Dict[str, Any]] = {}
    for col in data.get("collections", []):
        prefix = col.get("prefix", "")
        jurisdiction = col.get("jurisdiction", "US")
        agency = col.get("agency", "Official Government Source")
        for doc in col.get("documents", []):
            fname = doc.get("filename")
            if fname:
                lookup[fname] = {
                    "prefix": prefix,
                    # One collection can hold guides from several agencies and states
                    "jurisdiction": doc.get("jurisdiction", jurisdiction),
                    "agency": doc.get("agency", agency),
                    "title": doc.get("title", fname),
                    "source_url": doc.get(
                        "source_url", AGENCY_PORTAL_FALLBACKS.get(prefix, "")
                    ),
                }
    return lookup


def _extract_filename_from_link(link: str, doc_id: str) -> str:
    """Extract the GCS basename from a Discovery Engine document link."""
    if link:
        cleaned = link.split("?")[0].rstrip("/")
        if "/" in cleaned:
            return cleaned.rsplit("/", 1)[-1]
        return cleaned
    return doc_id


class GovDocRetriever:
    """Queries Vertex AI Search Data Stores for authoritative government passages."""

    def __init__(
        self,
        *,
        config: Optional[GCPConfig] = None,
        search_client: Optional[Any] = None,
        manifest_path: Path = DEFAULT_MANIFEST_PATH,
    ) -> None:
        self.config = config or GCPConfig()
        self._search_client = search_client
        self._source_lookup = _load_source_lookup(manifest_path)
        self._withdrawn = load_withdrawn_filenames(manifest_path)

    @property
    def search_client(self) -> Any:
        if self._search_client is None:
            creds, _ = google.auth.default(
                scopes=["https://www.googleapis.com/auth/cloud-platform"],
                quota_project_id=self.config.project_id,
            )
            self._search_client = discoveryengine.SearchServiceClient(credentials=creds)
        return self._search_client

    def resolve_prefixes(self, jurisdiction: str) -> List[str]:
        """Map a user-facing jurisdiction choice to Discovery Engine GCS prefixes."""
        key = jurisdiction.lower().strip()
        if key == "all":
            return [p for p in self.config.data_store_map if not p.endswith("-es/")]
        if key in ("both", "auto"):
            # Return all indexed prefixes present in config (defaulting to fed + ca)
            return [
                p
                for p in self.config.data_store_map.keys()
                if (p != "legal/" and not p.endswith("-es/")) or len(self.config.data_store_map) == 1
            ]
        aliases = {
            "tax-fed": "tax-fed/",
            "federal": "tax-fed/",
            "us-federal": "tax-fed/",
            "irs": "tax-fed/",
            "tax-ca": "tax-ca/",
            "california": "tax-ca/",
            "us-ca": "tax-ca/",
            "ca": "tax-ca/",
            "ftb": "tax-ca/",
            "legal": "legal/",
        }
        normalized = aliases.get(key, key if key.endswith("/") else f"{key}/")
        if normalized in self.config.data_store_map:
            return [normalized]
        raise ValueError(
            f"Unsupported jurisdiction '{jurisdiction}'. "
            f"Available: 'both', {', '.join(sorted(k.rstrip('/') for k in self.config.data_store_map))}."
        )

    def build_search_request(
        self,
        *,
        query: str,
        prefix: str,
        page_size: int = 4,
    ) -> discoveryengine.SearchRequest:
        """Build a Vertex AI Search request with extractive segments & snippets enabled."""
        data_store_id = self.config.data_store_for_prefix(prefix)
        serving_config = (
            f"projects/{self.config.project_id}/locations/{self.config.location}/"
            f"collections/default_collection/dataStores/{data_store_id}/"
            f"servingConfigs/default_search"
        )
        return discoveryengine.SearchRequest(
            serving_config=serving_config,
            query=query,
            page_size=page_size,
            content_search_spec=discoveryengine.SearchRequest.ContentSearchSpec(
                snippet_spec=discoveryengine.SearchRequest.ContentSearchSpec.SnippetSpec(
                    return_snippet=True,
                ),
                extractive_content_spec=discoveryengine.SearchRequest.ContentSearchSpec.ExtractiveContentSpec(
                    max_extractive_answer_count=2,
                    max_extractive_segment_count=2,
                ),
            ),
        )

    def search(
        self,
        query: str,
        *,
        jurisdiction: str = "both",
        max_results_per_store: int = 4,
    ) -> List[RetrievedPassage]:
        """Search one or more government data stores and return normalized passages."""
        prefixes = self.resolve_prefixes(jurisdiction)
        passages: List[RetrievedPassage] = []
        counter = 1

        for prefix in prefixes:
            req = self.build_search_request(
                query=query,
                prefix=prefix,
                page_size=max_results_per_store,
            )
            try:
                response = self.search_client.search(request=req)
                results = list(response.results) if hasattr(response, "results") else list(response)
            except (requests.exceptions.Timeout, gcp_exceptions.DeadlineExceeded) as exc:
                raise RetrievalError(
                    f"Timed out querying official {prefix} documents: {exc}"
                ) from exc
            except (
                requests.exceptions.ConnectionError,
                gcp_exceptions.ServiceUnavailable,
            ) as exc:
                raise RetrievalError(
                    f"Network failure reaching Vertex AI Search for {prefix}: {exc}"
                ) from exc
            except gcp_exceptions.GoogleAPIError as exc:
                raise RetrievalError(
                    f"Vertex AI Search error for {prefix}: {exc}"
                ) from exc

            for item in results:
                doc = item.document
                derived = dict(doc.derived_struct_data) if doc.derived_struct_data else {}
                link = str(derived.get("link", ""))
                filename = _extract_filename_from_link(link, doc.id)
                if filename in self._withdrawn:
                    continue
                meta = self._source_lookup.get(filename, {})

                excerpt, page_num = self._extract_best_text(derived)
                if not excerpt:
                    continue

                jurisdiction_label = meta.get(
                    "jurisdiction",
                    "US-Federal" if prefix == "tax-fed/" else "US-CA" if prefix == "tax-ca/" else "US",
                )
                agency_label = meta.get(
                    "agency",
                    "Internal Revenue Service (IRS)"
                    if prefix == "tax-fed/"
                    else "California Franchise Tax Board (FTB)"
                    if prefix == "tax-ca/"
                    else "Official Government Source",
                )
                title = meta.get("title") or str(derived.get("title") or filename)
                official_url = meta.get("source_url") or AGENCY_PORTAL_FALLBACKS.get(prefix, "")

                passages.append(
                    RetrievedPassage(
                        source_id=f"S{counter}",
                        prefix=prefix,
                        jurisdiction=jurisdiction_label,
                        agency=agency_label,
                        document_title=title,
                        filename=filename,
                        official_url=official_url,
                        excerpt=excerpt,
                        page_number=page_num,
                    )
                )
                counter += 1

        return passages

    @staticmethod
    def _extract_best_text(derived: Dict[str, Any]) -> tuple[str, Optional[str]]:
        """Pull the richest extractive segment or snippet from Discovery Engine metadata."""
        segments: Sequence[Any] = derived.get("extractive_segments") or []
        for seg in segments:
            seg_dict = dict(seg) if not isinstance(seg, dict) else seg
            content = str(seg_dict.get("content", "")).strip()
            if content:
                page = seg_dict.get("pageNumber")
                return content[:1600], str(page) if page is not None else None

        answers: Sequence[Any] = derived.get("extractive_answers") or []
        for ans in answers:
            ans_dict = dict(ans) if not isinstance(ans, dict) else ans
            content = str(ans_dict.get("content", "")).strip()
            if content:
                page = ans_dict.get("pageNumber")
                return content[:1600], str(page) if page is not None else None

        snippets: Sequence[Any] = derived.get("snippets") or []
        for snip in snippets:
            snip_dict = dict(snip) if not isinstance(snip, dict) else snip
            content = str(snip_dict.get("snippet", "")).strip()
            if content:
                return content[:1200], None

        return "", None
