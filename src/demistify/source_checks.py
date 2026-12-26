"""The checks every official document passes before it is indexed, whichever way it arrived.

Government sites often answer a script with an error or a "verify you are human" page and a normal
200 status, and a person can save one of those pages by hand without noticing. Indexing one would
let Demistify cite it as official text. Both loaders in scripts/ use these checks.
"""

from __future__ import annotations

import hashlib
import html
import re
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

from demistify.config import load_manifest_collections
from demistify.html_clean import main_content_html

_SCRIPTS_AND_TAGS = re.compile(r"(?is)<(script|style)\b.*?</\1>|<[^>]+>")
_TITLE_OR_HEADING = re.compile(r"(?is)<(title|h1)\b[^>]*>(.*?)</\1>")
# Only a page title or main heading counts: an official guide can mention "page not found"
_ERROR_PAGE = re.compile(
    r"(?i)^\W*(?:(?:error\W*)?(?:40[0134]|429|50[0234])\s*(?:$|[-:|!.]|error|not |bad|forbidden|unauthorized|internal|service|page)|error(?:\s*$|\s*[-:|]|\W+(?:occurred|page))|human verification|access (?:is )?(?:denied|restricted)|forbidden|not found"
    r"|(?:sorry\W+)?(?:the |this |that )?(?:web ?)?page (?:(?:was |is |could )?not (?:be )?(?:found|available)|can(?:no|')t be found|unavailable)"
    r"|(?:service|site|website) (?:temporarily )?unavailable|just a moment|attention required|are you (?:a )?(?:human|robot)"
    r"|we can(?:no|')t find (?:the|that|this|your) page|(?:please )?verify (?:that )?you|security check|request (?:rejected|blocked)|pardon our interruption|site maintenance"
    r"|(?:la )?pagina no (?:encontrada|disponible|existe)|(?:no se (?:encontro|pudo encontrar))|acceso denegado)"
)
_ACCENTS = str.maketrans("áéíóúñ’", "aeioun'")
_TITLE_PARTS = re.compile(r"\s+[|–—-]\s+")  # "California Courts | Page not found"


def visible_text(page: str) -> str:
    return " ".join(html.unescape(_SCRIPTS_AND_TAGS.sub(" ", page)).split())


def _error_heading(page: str) -> str:
    for _, inner in _TITLE_OR_HEADING.findall(page):
        heading = visible_text(inner)
        if any(_ERROR_PAGE.search(part.lower().translate(_ACCENTS)) for part in (heading, *_TITLE_PARTS.split(heading))):
            return heading
    start = visible_text(page)[:80]
    return start if _ERROR_PAGE.search(start.lower().translate(_ACCENTS)) else ""


def payload_problem(filename: str, payload: bytes, expect_text: str = "") -> str:
    """Return why a document must not be indexed, or "" when it looks right."""
    if not payload:
        return "Zero-byte file"
    if filename.lower().endswith(".pdf"):
        return "" if payload.startswith(b"%PDF-") else "Non-PDF payload"
    text = decode_page(payload)
    visible = visible_text(text)
    if "<html" not in text[:5000].lower():
        return "Not an HTML page"
    if len(visible) < 800:
        return "Page has almost no text (possible bot check or script-only page)"
    if heading := _error_heading(text):
        return f"This is an error page: {heading[:80]!r}"
    if expect_text and " ".join(expect_text.split()).lower() not in visible.lower():
        return f"Expected text not found: {expect_text!r}"
    return ""


def decode_page(payload: bytes) -> str:
    try:
        return payload.decode("utf-8")
    except UnicodeDecodeError:
        return payload.decode("cp1252", errors="replace")


def prepare_payload(doc: Dict[str, Any], payload: bytes) -> Tuple[bytes, str]:
    """Check a document and strip web menus. Returns (bytes to index, problem or "")."""
    filename, expect_text = doc["filename"], doc.get("expect_text", "")
    problem = payload_problem(filename, payload, expect_text)
    if problem or filename.lower().endswith(".pdf"):
        return payload, problem
    cleaned = main_content_html(decode_page(payload), doc["title"], doc.get("language", "en")).encode("utf-8")
    problem = payload_problem(filename, cleaned, expect_text)
    return cleaned, f"After removing menus: {problem}" if problem else ""


def listed_document(prefix: str, filename: str) -> Optional[Dict[str, Any]]:
    """The entry in sources.json for a file, or None when it is not listed."""
    for col in load_manifest_collections():
        if col.get("prefix") == prefix:
            for doc in col.get("documents", []):
                if doc.get("filename") == filename:
                    return doc
    return None


def withdrawn_reason(prefix: str, filename: str) -> str:
    """Why a guide was taken off the list, or "" when it wasn't."""
    for col in load_manifest_collections():
        if col.get("prefix") == prefix:
            for doc in col.get("withdrawn_documents", []):
                if doc.get("filename") == filename:
                    return str(doc.get("reason") or "It was taken off the list.")
    return ""


def provenance(doc: Dict[str, Any], payload: bytes, came_from: str, *, when: Optional[datetime] = None) -> Dict[str, str]:
    """What to store next to a document, so anyone can see how old it is and where it came from."""
    return {
        "retrieved": (when or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%d"),
        "came_from": came_from,
        "source_url": str(doc.get("source_url", "")),
        "sha256": hashlib.sha256(payload).hexdigest(),
    }
