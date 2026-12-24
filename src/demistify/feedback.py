"""Tester comments and feature requests, one small JSON object per entry."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any, Callable, Dict, List, Optional

from demistify.guardrails.pii import scan_and_scrub_pii

MAX_ENTRIES = 500
MAX_REPLIES = 100
MAX_VOTERS = 500


class MemoryBackend:
    def __init__(self) -> None:
        self.items: Dict[str, str] = {}

    def read_all(self) -> List[str]:
        return list(self.items.values())

    def read(self, key: str) -> Optional[str]:
        return self.items.get(key)

    def write(self, key: str, value: str) -> None:
        self.items[key] = value

    def update(self, key: str, change: Callable[[str], str]) -> Optional[str]:
        if key not in self.items:
            return None
        self.items[key] = change(self.items[key])
        return self.items[key]


class BucketBackend:
    """A private Cloud Storage bucket; object versioning keeps earlier edits."""

    def __init__(self, bucket_name: str, folder: str = "feedback") -> None:
        from google.cloud import storage

        self.bucket = storage.Client().bucket(bucket_name)
        self.folder = folder

    def read_all(self) -> List[str]:
        return [b.download_as_text() for b in self.bucket.list_blobs(prefix=f"{self.folder}/")]

    def read(self, key: str) -> Optional[str]:
        blob = self.bucket.get_blob(f"{self.folder}/{key}.json")
        return blob.download_as_text() if blob else None

    def write(self, key: str, value: str) -> None:
        self.bucket.blob(f"{self.folder}/{key}.json").upload_from_string(
            value, content_type="application/json"
        )

    def update(self, key: str, change: Callable[[str], str]) -> Optional[str]:
        """Rewrite one entry, retrying if someone else saved it in between."""
        from google.api_core.exceptions import PreconditionFailed

        for attempt in range(5):
            blob = self.bucket.get_blob(f"{self.folder}/{key}.json")
            if blob is None:
                return None
            try:
                value = change(blob.download_as_text(if_generation_match=blob.generation))
                blob.upload_from_string(
                    value, content_type="application/json", if_generation_match=blob.generation
                )
                return value
            except PreconditionFailed:
                time.sleep(0.2 * (attempt + 1))
        raise ValueError("Many people are saving at once. Please try again.")


def _clean(text: str) -> str:
    return scan_and_scrub_pii(text.strip(), mode="redact").redacted_text


def _tally(entry: Dict[str, Any]) -> Dict[str, Any]:
    """Replace who voted how with plain counts, so voter codes never leave the server."""
    votes = entry.pop("votes", {}).values()
    entry["up"] = sum(1 for v in votes if v > 0)
    entry["down"] = sum(1 for v in votes if v < 0)
    return entry


def _public(item: Dict[str, Any]) -> Dict[str, Any]:
    item["replies"] = [_tally(r) for r in item.get("replies", [])]
    return _tally(item)


class FeedbackStore:
    def __init__(self, backend: Any) -> None:
        self.backend = backend

    def list(self) -> List[Dict[str, Any]]:
        items = [_public(json.loads(raw)) for raw in self.backend.read_all()]
        return sorted(items, key=lambda i: i["created"], reverse=True)

    def add(self, *, kind: str, name: str, text: str) -> Dict[str, Any]:
        if len(self.backend.read_all()) >= MAX_ENTRIES:
            raise ValueError("The feedback list is full.")
        now = time.time()
        item = {"id": uuid.uuid4().hex, "kind": kind, "name": _clean(name),
                "text": _clean(text), "created": now, "updated": now}
        self.backend.write(item["id"], json.dumps(item))
        return _public(item)

    def _change(self, key: str, apply: Callable[[Dict[str, Any]], None]) -> Optional[Dict[str, Any]]:
        def rewrite(raw: str) -> str:
            item = json.loads(raw)
            apply(item)
            return json.dumps(item)

        saved = self.backend.update(key, rewrite)
        return None if saved is None else _public(json.loads(saved))

    def edit(self, key: str, *, kind: str, name: str, text: str) -> Optional[Dict[str, Any]]:
        return self._change(key, lambda item: item.update(
            kind=kind, name=_clean(name), text=_clean(text), updated=time.time()))

    def reply(self, key: str, *, name: str, text: str) -> Optional[Dict[str, Any]]:
        def apply(item: Dict[str, Any]) -> None:
            replies = item.setdefault("replies", [])
            if len(replies) >= MAX_REPLIES:
                raise ValueError("This discussion is full.")
            replies.append({"id": uuid.uuid4().hex, "name": _clean(name),
                            "text": _clean(text), "created": time.time()})

        return self._change(key, apply)

    def vote(self, key: str, *, voter: str, value: int, reply_id: str = "") -> Optional[Dict[str, Any]]:
        """One vote per browser on an entry or a reply; 0 takes it back."""
        found = True

        def apply(item: Dict[str, Any]) -> None:
            nonlocal found
            target = item
            if reply_id:
                target = next((r for r in item.get("replies", []) if r["id"] == reply_id), None)
                found = target is not None
                if target is None:
                    return
            votes = target.setdefault("votes", {})
            if value == 0:
                votes.pop(voter, None)
            elif voter in votes or len(votes) < MAX_VOTERS:
                votes[voter] = value

        saved = self._change(key, apply)
        return saved if found else None
