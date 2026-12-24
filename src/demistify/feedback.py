"""Tester comments and feature requests, one small JSON object per entry."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any, Dict, List, Optional

from demistify.guardrails.pii import scan_and_scrub_pii

MAX_ENTRIES = 500


class MemoryBackend:
    def __init__(self) -> None:
        self.items: Dict[str, str] = {}

    def read_all(self) -> List[str]:
        return list(self.items.values())

    def read(self, key: str) -> Optional[str]:
        return self.items.get(key)

    def write(self, key: str, value: str) -> None:
        self.items[key] = value


class BucketBackend:
    """A private Cloud Storage bucket; object versioning keeps earlier edits."""

    def __init__(self, bucket_name: str) -> None:
        from google.cloud import storage

        self.bucket = storage.Client().bucket(bucket_name)

    def read_all(self) -> List[str]:
        return [b.download_as_text() for b in self.bucket.list_blobs(prefix="feedback/")]

    def read(self, key: str) -> Optional[str]:
        blob = self.bucket.get_blob(f"feedback/{key}.json")
        return blob.download_as_text() if blob else None

    def write(self, key: str, value: str) -> None:
        self.bucket.blob(f"feedback/{key}.json").upload_from_string(
            value, content_type="application/json"
        )


def _clean(text: str) -> str:
    return scan_and_scrub_pii(text.strip(), mode="redact").redacted_text


class FeedbackStore:
    def __init__(self, backend: Any) -> None:
        self.backend = backend

    def list(self) -> List[Dict[str, Any]]:
        items = [json.loads(raw) for raw in self.backend.read_all()]
        return sorted(items, key=lambda i: i["created"], reverse=True)

    def add(self, *, kind: str, name: str, text: str) -> Dict[str, Any]:
        if len(self.backend.read_all()) >= MAX_ENTRIES:
            raise ValueError("The feedback list is full.")
        now = time.time()
        item = {"id": uuid.uuid4().hex, "kind": kind, "name": _clean(name),
                "text": _clean(text), "created": now, "updated": now}
        self.backend.write(item["id"], json.dumps(item))
        return item

    def edit(self, key: str, *, kind: str, name: str, text: str) -> Optional[Dict[str, Any]]:
        raw = self.backend.read(key)
        if raw is None:
            return None
        item = json.loads(raw)
        item.update(kind=kind, name=_clean(name), text=_clean(text), updated=time.time())
        self.backend.write(key, json.dumps(item))
        return item
