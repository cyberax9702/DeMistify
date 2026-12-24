"""Reduce an official web page to its main content so menus never get indexed or cited."""

from __future__ import annotations

import html
from html.parser import HTMLParser
from typing import List, Optional, Tuple

_VOID = frozenset(
    "area base br col embed hr img input link meta param source track wbr".split()
)
_DROP = frozenset(
    "script style noscript template svg iframe nav form select footer dialog".split()
)
_KEEP = frozenset(
    "h1 h2 h3 h4 h5 h6 p ul ol li dl dt dd table thead tbody tr th td blockquote".split()
)
_BLOCK = frozenset("div section article header aside main details summary button".split())
_CONTENT_IDS = frozenset({"dnn_contentpane"})


class _MainContent(HTMLParser):
    def __init__(self, whole_page: bool) -> None:
        super().__init__(convert_charrefs=True)
        self.whole_page = whole_page
        self.stack: List[Tuple[str, bool, bool]] = []  # tag, starts main, starts dropped
        self.in_main = 0
        self.dropped = 0
        self.found_main = False
        self.out: List[str] = []

    def _active(self) -> bool:
        return (self.whole_page or self.in_main > 0) and not self.dropped

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        if tag in _VOID:
            if tag in ("br", "hr") and self._active():
                self.out.append("\n")
            return
        attr = {k: (v or "").lower() for k, v in attrs}
        is_main = (
            tag == "main" or attr.get("role") == "main" or attr.get("id") in _CONTENT_IDS
        )
        # A form wrapping the whole page (ASP.NET) sits outside main and must not be dropped
        is_drop = (self.whole_page or self.in_main > 0) and tag in _DROP
        self.stack.append((tag, is_main, is_drop))
        self.in_main += is_main
        self.dropped += is_drop
        self.found_main |= is_main
        if self._active():
            if tag in _KEEP:
                self.out.append(f"\n<{tag}>")
            elif tag in _BLOCK:
                self.out.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if not any(entry[0] == tag for entry in self.stack):
            return
        while self.stack:
            name, is_main, is_drop = self.stack.pop()
            if self._active() and name in _KEEP:
                self.out.append(f"</{name}>")
            elif self._active() and name in _BLOCK:
                self.out.append("\n")
            self.in_main -= is_main
            self.dropped -= is_drop
            if name == tag:
                return

    def handle_data(self, data: str) -> None:
        if self._active():
            self.out.append(html.escape(data, quote=False))


def main_content_html(page: str, title: str, lang: str = "en") -> str:
    """Return a small HTML document holding only the page's main content."""
    parser = _MainContent(whole_page=False)
    parser.feed(page)
    parser.close()
    if not parser.found_main:
        body = page[max(page.lower().find("<body"), 0):]
        parser = _MainContent(whole_page=True)
        parser.feed(body)
        parser.close()
    lines = (" ".join(line.split()) for line in "".join(parser.out).splitlines())
    text = "\n".join(line for line in lines if line)
    safe_title = html.escape(title)
    return (
        f'<!DOCTYPE html>\n<html lang="{lang}"><head><meta charset="utf-8">'
        f"<title>{safe_title}</title></head>\n<body>\n{text}\n</body></html>\n"
    )
