"""Tester comments and feature requests, one small JSON object per entry.

Each browser keeps a random code. A post stores only a hash of it, so its writer can change or
remove it later and nobody else can. The site owner can too, with a code from add_tester.py --admin.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import unicodedata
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

    def count(self) -> int:
        return len(self.items)

    def create(self, key: str, value: str) -> None:
        """Write a new entry. An entry that is already there stays as it is."""
        self.items.setdefault(key, value)

    def delete(self, key: str) -> None:
        self.items.pop(key, None)

    def forget_versions(self, key: str) -> None:
        """Nothing to do: only the bucket keeps earlier versions."""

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

    def __init__(self, bucket_name: str, folder: str = "feedback", *, quick: bool = False) -> None:
        from google.cloud import storage

        self.bucket = storage.Client().bucket(bucket_name)
        self.folder = folder
        # Google's library otherwise waits a minute and retries for two, while a question waits too
        self.wait: Dict[str, Any] = {"timeout": 3, "retry": None} if quick else {}

    def read_all(self) -> List[str]:
        from google.api_core.exceptions import NotFound

        texts = []
        for blob in self.bucket.list_blobs(prefix=f"{self.folder}/"):
            try:
                texts.append(blob.download_as_text())
            except NotFound:  # removed while this list was being read
                pass
        return texts

    def count(self) -> int:
        return sum(1 for _ in self.bucket.list_blobs(prefix=f"{self.folder}/"))

    def create(self, key: str, value: str) -> None:
        """Write a new entry. An entry that is already there stays as it is."""
        from google.api_core.exceptions import PreconditionFailed

        try:
            self.bucket.blob(f"{self.folder}/{key}.json").upload_from_string(
                value, content_type="application/json", if_generation_match=0, **self.wait
            )
        except PreconditionFailed:
            pass

    def _versions(self, key: str) -> List[Any]:
        name = f"{self.folder}/{key}.json"
        return [b for b in self.bucket.list_blobs(prefix=name, versions=True) if b.name == name]

    def delete(self, key: str) -> None:
        """Delete an entry and every version of it, also one saved while this runs."""
        for _ in range(5):
            versions = self._versions(key)
            if not versions:
                return
            self._delete(versions)
        raise ValueError("Many people are saving at once. Please try again.")

    def _delete(self, versions: List[Any]) -> None:
        from google.api_core.exceptions import NotFound

        for blob in versions:
            try:
                self.bucket.blob(blob.name, generation=blob.generation).delete()
            except NotFound:  # someone else just removed it
                pass

    def forget_versions(self, key: str) -> None:
        """Delete the earlier versions of an entry and keep the one that is shown."""
        # time_deleted is set once a newer version replaced it
        self._delete([blob for blob in self._versions(key) if blob.time_deleted is not None])

    def read(self, key: str) -> Optional[str]:
        blob = self.bucket.get_blob(f"{self.folder}/{key}.json")
        return blob.download_as_text() if blob else None

    def write(self, key: str, value: str) -> None:
        self.bucket.blob(f"{self.folder}/{key}.json").upload_from_string(
            value, content_type="application/json"
        )

    def update(self, key: str, change: Callable[[str], str]) -> Optional[str]:
        """Rewrite one entry, retrying if someone else saved it in between."""
        from google.api_core.exceptions import NotFound, PreconditionFailed

        for attempt in range(5):
            blob = self.bucket.get_blob(f"{self.folder}/{key}.json", **self.wait)
            if blob is None:
                return None
            try:
                value = change(blob.download_as_text(if_generation_match=blob.generation, **self.wait))
                blob.upload_from_string(
                    value, content_type="application/json", if_generation_match=blob.generation, **self.wait
                )
                return value
            except (NotFound, PreconditionFailed):
                time.sleep(0.2 * (attempt + 1))
        raise ValueError("Many people are saving at once. Please try again.")


_LOOKS_BLANK = "\u2800\u115f\u1160\u3164\uffa0"  # letters and symbols that show nothing


def _clean(text: str) -> str:
    return scan_and_scrub_pii(text.strip(), mode="redact").redacted_text


def _written(text: str) -> str:
    """The cleaned text. Raises ValueError when there is nothing in it to read."""
    if all(c.isspace() or c in _LOOKS_BLANK or unicodedata.category(c) in ("Cc", "Cf", "Zs") for c in text):
        raise ValueError("Please write something first.")
    return _clean(text)


def _hash(author: str) -> str:
    return hashlib.sha256(author.encode()).hexdigest() if author else ""


def _check_may_change(entry: Dict[str, Any], author: str, owner: bool) -> None:
    saved = entry.get("author", "")
    if not owner and not (saved and author and hmac.compare_digest(saved, _hash(author))):
        raise PermissionError("Only the person who wrote this can change it, from the same browser.")


def _tally(entry: Dict[str, Any]) -> Dict[str, Any]:
    """Replace who voted how with plain counts, so voter codes never leave the server."""
    entry.pop("author", None)
    entry.pop("removed", None)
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

    def add(self, *, kind: str, name: str, text: str, author: str = "") -> Dict[str, Any]:
        text = _written(text)
        if self.backend.count() >= MAX_ENTRIES:
            raise ValueError("The feedback list is full.")
        now = time.time()
        item = {"id": uuid.uuid4().hex, "kind": kind, "name": _clean(name),
                "text": text, "created": now, "updated": now, "author": _hash(author)}
        self.backend.write(item["id"], json.dumps(item))
        return _public(item)

    def _change(self, key: str, apply: Callable[[Dict[str, Any]], None]) -> Optional[Dict[str, Any]]:
        def rewrite(raw: str) -> str:
            item = json.loads(raw)
            apply(item)
            return json.dumps(item)

        saved = self.backend.update(key, rewrite)
        return None if saved is None else _public(json.loads(saved))

    def edit(
        self, key: str, *, kind: str, name: str, text: str, author: str = "", owner: bool = False
    ) -> Optional[Dict[str, Any]]:
        text = _written(text)

        def apply(item: Dict[str, Any]) -> None:
            _check_may_change(item, author, owner)
            item.update(kind=kind, name=_clean(name), text=text, updated=time.time())

        return self._change(key, apply)

    def remove(
        self, key: str, *, reply_id: str = "", author: str = "", owner: bool = False
    ) -> Optional[Dict[str, Any]]:
        """Delete a post, or one reply, with its earlier versions: they can hold personal details."""
        if reply_id:
            found = True

            def apply(item: Dict[str, Any]) -> None:
                nonlocal found
                # Who wrote a removed reply is kept, so the same person can try again when a first
                # try stopped before the earlier versions were cleared
                removed = item.setdefault("removed", {})
                reply = next((r for r in item.get("replies", []) if r["id"] == reply_id), None)
                found = reply is not None or reply_id in removed
                if found:
                    _check_may_change(reply or {"author": removed[reply_id]}, author, owner)
                if reply is not None:
                    item["replies"].remove(reply)
                    removed[reply_id] = reply.get("author", "")

            saved = self._change(key, apply)
            if saved is None or not found:
                return None
            self.backend.forget_versions(key)
            return saved
        raw = self.backend.read(key)
        if raw is None:
            return None
        _check_may_change(json.loads(raw), author, owner)
        self.backend.delete(key)
        return {"id": key, "removed": True}

    def reply(self, key: str, *, name: str, text: str, author: str = "") -> Optional[Dict[str, Any]]:
        text = _written(text)

        def apply(item: Dict[str, Any]) -> None:
            replies = item.setdefault("replies", [])
            if len(replies) >= MAX_REPLIES:
                raise ValueError("This discussion is full.")
            replies.append({"id": uuid.uuid4().hex, "name": _clean(name),
                            "text": text, "created": time.time(), "author": _hash(author)})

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
