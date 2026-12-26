"""100% GenAI App Builder (Discovery Engine Answer API) grounded synthesis client.

Runs both official document retrieval and plain-English grounded summarization
inside discoveryengine.googleapis.com so deployments can operate entirely within
GenAI App Builder / Vertex AI Search trial credits.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import google.auth
import requests
from google.api_core import exceptions as gcp_exceptions
from google.cloud import discoveryengine_v1 as discoveryengine

from demistify import spanish
from demistify.config import GCPConfig
from demistify.guardrails.legal import LATEST_TAX_YEAR
from demistify.limits import DailyLimitReached, QuestionCalls
from demistify.rag.retriever import (
    AGENCY_PORTAL_FALLBACKS,
    DEFAULT_MANIFEST_PATH,
    RetrievedPassage,
    _extract_filename_from_link,
    _load_source_lookup,
    load_withdrawn_filenames,
)
from demistify.rag.synthesizer import SynthesisError
from demistify.tax_year import search_filter, year_instruction

_PAST_YEAR_RULE = re.compile(r" Never quote income or dollar limits[^\n]*")

BASE_PREAMBLE = """You are Demistify, a free public-service translator of official government documents.
Explain the official rules in clear, everyday plain English (around an 8th-grade reading level) so a non-expert can understand and act safely.

STRICT RULES:
1. Rely ONLY on the retrieved official government documents. Never invent numbers, limits, or rules.
2. NEVER give personalized legal or tax advice (never say "you should claim", "you qualify for", "you are exempt", or "file as"). Frame all rules conditionally ("Under California rules, filers generally qualify if...").
3. If the documents state a deadline, put it in the Short Answer with exactly how it is counted (for example, court days versus calendar days) and tell the person to check the dates on their own papers. When the documents say a step must be taken by a deadline, such as filing an Answer with the court, say plainly that it must be done by then and what can happen if it is missed. Never make a required step sound optional.
4. If the documents do not answer the question that was asked, say only that. Never answer about a different program instead.
5. Say which state or federal rules you are describing. Never quote income or dollar limits that the documents tie to a tax year before 2025; for 2025 figures, name the year.
6. Format your response using EXACTLY these five Markdown headings:

## Short Answer
(2-3 simple everyday sentences summarizing the rule.)

## What the Rule Actually Means
- (3-5 crisp plain-English bullet points breaking down the criteria.)

## Jargon Translator
- Term: One plain-English sentence defining the bureaucratic or tax term.

## Watch Out For
- (2-4 important exceptions, penalties, or common traps mentioned in the official docs.)

## Action Checklist
- (3-4 non-prescriptive items a person can privately check at home on their own papers.)
"""

REFRAME_ADDON = (
    "\nIMPORTANT: The user asked a personalized decision question. Do NOT advise them "
    "what to choose. Instead explain the published general criteria and checklist steps."
)

_HEADING_RE = re.compile(r"(?m)^#{1,3}\s+(.+?)\s*$")
_BULLET_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+(.*)$")


def parse_structured_markdown(text: str) -> Dict[str, Any]:
    """Parse Discovery Engine Markdown answer into Demistify's UI response sections."""
    cleaned = text.strip()
    if not cleaned:
        return {
            "short_answer": "",
            "plain_english_steps": [],
            "jargon_glossary": [],
            "watch_out_for": [],
            "action_checklist": [],
        }

    matches = list(_HEADING_RE.finditer(cleaned))
    if not matches:
        # Fallback if the model returned plain prose/bullets without our headings
        paragraphs = [p.strip() for p in cleaned.split("\n\n") if p.strip()]
        short = paragraphs[0] if paragraphs else cleaned
        remainder = "\n\n".join(paragraphs[1:]) if len(paragraphs) > 1 else ""
        bullets = _extract_bullets(remainder)
        return {
            "short_answer": _strip_markdown_bold(short),
            "plain_english_steps": bullets,
            "jargon_glossary": [],
            "watch_out_for": [],
            "action_checklist": [],
        }

    sections: Dict[str, str] = {}
    for idx, m in enumerate(matches):
        title = m.group(1).strip().lower()
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(cleaned)
        sections[title] = cleaned[start:end].strip()

    short_raw = _find_section(sections, ("short answer", "respuesta corta", "summary", "overview"))
    if not short_raw:
        # Use any text before first heading or the first section's text
        prefix_text = cleaned[: matches[0].start()].strip()
        short_raw = prefix_text or next(iter(sections.values()), "")
    short_answer = " ".join(
        line.strip() for line in _strip_markdown_bold(short_raw).splitlines() if line.strip()
    )

    steps_raw = _find_section(
        sections, ("what the rule actually means", "qué significa", "who generally qualifies", "rules", "steps")
    )
    jargon_raw = _find_section(sections, ("jargon translator", "términos", "glossary", "key terms"))
    watch_raw = _find_section(sections, ("watch out for", "tenga cuidado", "exceptions", "caveats", "warnings"))
    checklist_raw = _find_section(sections, ("action checklist", "lista de pasos", "checklist", "next steps"))

    jargon_items: List[Dict[str, str]] = []
    for bullet in _extract_bullets(jargon_raw):
        if ":" in bullet:
            term, meaning = bullet.split(":", 1)
            term_clean = term.strip(" -*•\t")
            meaning_clean = meaning.strip()
            if term_clean and meaning_clean:
                jargon_items.append({"term": term_clean, "plain_meaning": meaning_clean})

    return {
        "short_answer": short_answer,
        "plain_english_steps": _extract_bullets(steps_raw),
        "jargon_glossary": jargon_items,
        "watch_out_for": _extract_bullets(watch_raw),
        "action_checklist": _extract_bullets(checklist_raw),
    }


def _find_section(sections: Dict[str, str], keywords: Tuple[str, ...]) -> str:
    for kw in keywords:
        for heading, body in sections.items():
            if kw in heading:
                return body
    return ""


def _strip_markdown_bold(text: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"\1", text).strip()


def _extract_bullets(block: str) -> List[str]:
    if not block:
        return []
    items: List[str] = []
    for line in block.splitlines():
        stripped = line.strip()
        if not stripped or stripped == "---":
            continue
        m = _BULLET_RE.match(stripped)
        if m:
            items.append(_strip_markdown_bold(m.group(1)))
        elif items:
            # Continuation line for previous bullet
            items[-1] = f"{items[-1]} {_strip_markdown_bold(stripped)}"
        else:
            items.append(_strip_markdown_bold(stripped))
    return items


class DiscoveryEngineAnswerClient:
    """Queries GenAI App Builder's Answer API directly without calling Vertex AI."""

    def __init__(
        self,
        *,
        config: Optional[GCPConfig] = None,
        answer_client: Optional[Any] = None,
        manifest_path: Path = DEFAULT_MANIFEST_PATH,
    ) -> None:
        self.config = config or GCPConfig()
        self._answer_client = answer_client
        self._source_lookup = _load_source_lookup(manifest_path)
        self._withdrawn = load_withdrawn_filenames(manifest_path)
        # Years held by the federal tax store; set only when it carries year metadata
        self.tax_years = tuple(int(y) for y in re.findall(r"\d{4}", os.environ.get("TAX_YEARS", "")))
        editions = Path(__file__).resolve().parents[3] / "data" / "manifests" / "tax_fed_editions.json"
        self._editions = (
            {d["path"]: d for d in json.loads(editions.read_text(encoding="utf-8"))["documents"]}
            if editions.exists() else {}
        )

    @property
    def answer_client(self) -> Any:
        if self._answer_client is None:
            creds, _ = google.auth.default(
                scopes=["https://www.googleapis.com/auth/cloud-platform"],
                quota_project_id=self.config.project_id,
            )
            self._answer_client = discoveryengine.ConversationalSearchServiceClient(
                credentials=creds
            )
        return self._answer_client

    def resolve_prefixes(self, jurisdiction: str) -> List[str]:
        key = jurisdiction.lower().strip()
        if key == "all":
            return [p for p in self.config.data_store_map if not p.endswith("-es/")]
        if key in ("both", "auto"):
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

    def build_answer_request(
        self,
        *,
        question: str,
        jurisdiction: str = "both",
        reframe_as_general_criteria: bool = False,
        max_return_results: int = 8,
        years: Tuple[int, ...] = (),
    ) -> discoveryengine.AnswerQueryRequest:
        """Build a Discovery Engine AnswerQueryRequest scoped to selected data stores."""
        prefixes = self.resolve_prefixes(jurisdiction)
        # California files have no year metadata and are all one year: leave them out of others
        if years and LATEST_TAX_YEAR not in years and len(prefixes) > 1:
            prefixes = [p for p in prefixes if p != "tax-ca/"]
        data_store_specs = [
            discoveryengine.SearchRequest.DataStoreSpec(
                data_store=self.config.data_store_path(prefix),
                # Only the federal tax store carries year metadata
                filter=search_filter(years) if years and prefix == "tax-fed/" else "",
            )
            for prefix in prefixes
        ]
        preamble = BASE_PREAMBLE + (REFRAME_ADDON if reframe_as_general_criteria else "")
        if years and ("tax-fed/" in prefixes or prefixes == ["tax-ca/"]):
            preamble = _PAST_YEAR_RULE.sub("", preamble) + year_instruction(years)
        spanish_only = prefixes == [spanish.PREFIX]
        if spanish_only:
            preamble = spanish.PREAMBLE

        return discoveryengine.AnswerQueryRequest(
            serving_config=self.config.engine_serving_config(),
            query=discoveryengine.Query(text=question),
            search_spec=discoveryengine.AnswerQueryRequest.SearchSpec(
                search_params=discoveryengine.AnswerQueryRequest.SearchSpec.SearchParams(
                    max_return_results=max_return_results,
                    data_store_specs=data_store_specs,
                )
            ),
            answer_generation_spec=discoveryengine.AnswerQueryRequest.AnswerGenerationSpec(
                include_citations=True,
                answer_language_code="es" if spanish_only else "en",
                ignore_adversarial_query=True,
                ignore_jail_breaking_query=True,
                ignore_low_relevant_content=True,
                prompt_spec=discoveryengine.AnswerQueryRequest.AnswerGenerationSpec.PromptSpec(
                    preamble=preamble
                ),
            ),
        )

    def answer(
        self,
        *,
        question: str,
        jurisdiction: str = "both",
        reframe_as_general_criteria: bool = False,
        years: Tuple[int, ...] = (),
        calls: Optional[QuestionCalls] = None,
    ) -> Tuple[Dict[str, Any], List[RetrievedPassage]]:
        """Run grounded retrieval + summarization strictly inside Discovery Engine.

        Pass the same `calls` to every answer() for one question: it caps the paid calls.
        """
        calls = calls or QuestionCalls()
        result, passages = self._answer_once(
            question, jurisdiction, reframe_as_general_criteria, years, calls
        )
        # Statements ("I was fired...") are sometimes skipped where questions are answered
        if result["status"] == "abstained" and "?" not in question and calls.can_call():
            ask = (
                "¿Cuáles son mis derechos y qué puedo hacer?"
                if jurisdiction == "legal-es"
                else "What are my rights and what can I do?"
            )
            try:
                result, passages = self._answer_once(
                    f"{ask} {question}",
                    jurisdiction,
                    reframe_as_general_criteria,
                    years,
                    calls,
                )
            except (DailyLimitReached, SynthesisError):
                pass  # the first try already gave a safe "not found"
        return result, passages

    def _answer_once(
        self,
        question: str,
        jurisdiction: str,
        reframe_as_general_criteria: bool,
        years: Tuple[int, ...],
        calls: QuestionCalls,
    ) -> Tuple[Dict[str, Any], List[RetrievedPassage]]:
        req = self.build_answer_request(
            question=question,
            jurisdiction=jurisdiction,
            reframe_as_general_criteria=reframe_as_general_criteria,
            years=years,
        )

        try:
            for wait in (3, 8, None):
                try:
                    calls.take()
                    resp = self.answer_client.answer_query(request=req, timeout=max(1.0, calls.seconds_left()))
                    break
                except gcp_exceptions.ResourceExhausted:  # per-minute quota
                    if wait is None or not calls.can_call(wait):
                        raise
                    time.sleep(wait)
        except (requests.exceptions.Timeout, gcp_exceptions.DeadlineExceeded) as exc:
            raise SynthesisError(
                f"GenAI App Builder answer_query timed out: {exc}"
            ) from exc
        except (
            requests.exceptions.ConnectionError,
            gcp_exceptions.ServiceUnavailable,
        ) as exc:
            raise SynthesisError(
                f"Network error contacting GenAI App Builder: {exc}"
            ) from exc
        except gcp_exceptions.GoogleAPIError as exc:
            raise SynthesisError(
                f"GenAI App Builder rejected the request: {exc}"
            ) from exc

        ans = resp.answer
        skipped = list(getattr(ans, "answer_skipped_reasons", []) or [])
        answer_text = str(getattr(ans, "answer_text", "") or "").strip()

        # List only the sources the answer actually cites. When it cites nothing there is no
        # proof to show, and the documents that were merely searched are not proof.
        references = list(getattr(ans, "references", []) or [])
        cited = {
            str(source.reference_id)
            for citation in getattr(ans, "citations", None) or []
            for source in citation.sources
        }
        used = [r for i, r in enumerate(references) if str(i) in cited]
        passages = self._extract_passages(used)
        # A withdrawn guide can stay in the index until someone deletes it there
        withdrawn = any(p.filename in self._withdrawn for p in passages)

        if skipped or not answer_text or not passages or withdrawn:
            return (
                {
                    "status": "abstained",
                    "short_answer": (
                        "I couldn't find a direct passage in the currently indexed official "
                        "documents to answer this safely. Rather than "
                        "guessing, please check the official portals linked below."
                    ),
                    "plain_english_steps": [],
                    "jargon_glossary": [],
                    "watch_out_for": [],
                    "action_checklist": [],
                    "citations": [],
                },
                [],
            )

        parsed = parse_structured_markdown(answer_text)
        citations = [
            {
                "source_id": p.source_id,
                "quote_summary": p.excerpt[:220],
            }
            for p in passages
        ]

        return (
            {
                "status": "answered",
                **parsed,
                "citations": citations,
            },
            passages,
        )

    def _extract_passages(self, references: List[Any]) -> List[RetrievedPassage]:
        """Normalize Discovery Engine Answer references into RetrievedPassage objects."""
        passages: List[RetrievedPassage] = []
        seen_keys: set[str] = set()
        counter = 1

        for ref in references:
            uri = ""
            title_hint = ""
            excerpt = ""
            page_num: Optional[str] = None

            chunk_info = getattr(ref, "chunk_info", None)
            unstructured = getattr(ref, "unstructured_document_info", None)

            if chunk_info and getattr(chunk_info, "content", ""):
                excerpt = str(chunk_info.content).strip()
                doc_meta = getattr(chunk_info, "document_metadata", None)
                if doc_meta is not None:
                    uri = str(getattr(doc_meta, "uri", "") or "")
                    title_hint = str(getattr(doc_meta, "title", "") or "")
                    page_id = getattr(doc_meta, "page_identifier", None)
                    if page_id:
                        page_num = str(page_id)
            elif unstructured and (
                getattr(unstructured, "uri", "") or getattr(unstructured, "title", "")
            ):
                uri = str(getattr(unstructured, "uri", "") or "")
                title_hint = str(getattr(unstructured, "title", "") or "")
                chunks = getattr(unstructured, "chunk_contents", None) or []
                if chunks:
                    excerpt = str(getattr(chunks[0], "content", "") or "").strip()
                    page_id = getattr(chunks[0], "page_identifier", None)
                    if page_id:
                        page_num = str(page_id)

            if not excerpt and not uri:
                continue

            # Metadata-store files are all named by language, so identify them by path
            edition = self._editions.get("gov/" + uri.split("/gov/", 1)[1]) if "/gov/" in uri else None
            filename = edition["path"] if edition else _extract_filename_from_link(uri, title_hint or f"ref-{counter}")
            dedup_key = f"{filename}:{page_num or ''}"
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)

            meta = self._source_lookup.get(filename, {})
            if edition:
                meta = {"prefix": "tax-fed/", "jurisdiction": "US-Federal", "title": edition["title"],
                        "source_url": edition["official_url"], "agency": "Internal Revenue Service (IRS)"}
            prefix = meta.get("prefix") or (
                "tax-ca/" if "tax-ca/" in uri else "tax-fed/" if "tax-fed/" in uri else "legal/"
            )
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
            title = meta.get("title") or title_hint or filename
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
                    excerpt=(excerpt or title)[:1200],
                    page_number=page_num,
                )
            )
            counter += 1

        return passages
