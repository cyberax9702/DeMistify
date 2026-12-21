"""End-to-end privacy-first, legally guarded Demistify Q&A pipeline."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from demistify.config import GCPConfig
from demistify.guardrails.legal import (
    CRISIS_RESOURCES,
    DEFAULT_OFFICIAL_RESOURCES,
    EDUCATIONAL_DISCLAIMER,
    GuardrailAction,
    classify_intent,
    verify_grounded_response,
)
from demistify.guardrails.pii import scan_and_scrub_pii
from demistify.rag.discovery_answer import DiscoveryEngineAnswerClient
from demistify.rag.retriever import GovDocRetriever, RetrievedPassage
from demistify.rag.synthesizer import PlainEnglishSynthesizer


class DemistifyPipeline:
    """Stateless orchestrator: PII guard -> Legal router -> Grounded Engine -> Verifier.

    Supports two synthesis backends:
    - "discoveryengine" (default): 100% GenAI App Builder (Answer API) — draws
      entirely from Discovery Engine / GenAI App Builder trial credits.
    - "vertex_gemini": Discovery Engine Search + Vertex AI Gemini JSON synthesis.
    """

    def __init__(
        self,
        *,
        config: Optional[GCPConfig] = None,
        retriever: Optional[GovDocRetriever] = None,
        synthesizer: Optional[PlainEnglishSynthesizer] = None,
        discovery_answer_client: Optional[DiscoveryEngineAnswerClient] = None,
        synthesis_backend: Optional[str] = None,
    ) -> None:
        self.config = config or GCPConfig()
        # Preserve backwards compatibility if caller explicitly injected retriever+synthesizer
        if synthesis_backend is not None:
            self.synthesis_backend = synthesis_backend.lower().strip()
        elif retriever is not None or synthesizer is not None:
            self.synthesis_backend = "vertex_gemini"
        else:
            self.synthesis_backend = self.config.synthesis_backend.lower().strip()

        if self.synthesis_backend not in ("discoveryengine", "vertex_gemini"):
            raise ValueError(
                f"Unsupported synthesis_backend '{self.synthesis_backend}'. "
                "Expected 'discoveryengine' or 'vertex_gemini'."
            )

        self.retriever = retriever or GovDocRetriever(config=self.config)
        self.synthesizer = synthesizer or PlainEnglishSynthesizer(config=self.config)
        self.discovery_answer_client = (
            discovery_answer_client or DiscoveryEngineAnswerClient(config=self.config)
        )

    def ask(
        self,
        question: str,
        *,
        jurisdiction: str = "both",
        pii_mode: str = "block",
    ) -> Dict[str, Any]:
        """Process a user question statelessly without persisting any user text."""
        # 1. Privacy / PII gate BEFORE anything leaves our server
        pii_scan = scan_and_scrub_pii(question, mode=pii_mode)
        if pii_scan.blocked:
            return self._early_response(
                status="blocked_pii",
                short_answer=pii_scan.user_warning or "Sensitive personal information detected.",
                jurisdiction=jurisdiction,
                pii_warning=pii_scan.user_warning,
                intent_category="pii_blocked",
                synthesis_backend=self.synthesis_backend,
            )

        safe_question = pii_scan.redacted_text

        # 2. Pre-generation legal & scope guardrail
        intent = classify_intent(safe_question, jurisdiction=jurisdiction)
        if intent.action in (GuardrailAction.REFUSE, GuardrailAction.ABSTAIN):
            return self._early_response(
                status="refused" if intent.action == GuardrailAction.REFUSE else "abstained",
                short_answer=intent.refusal_or_abstention_message
                or "Demistify cannot answer this request.",
                jurisdiction=jurisdiction,
                pii_warning=pii_scan.user_warning,
                intent_category=intent.category,
                synthesis_backend=self.synthesis_backend,
                is_urgent_crisis=intent.is_urgent_crisis,
            )

        reframe = intent.action == GuardrailAction.EDUCATIONAL_REFRAME

        # 3 & 4. Retrieval + Plain-English synthesis via selected backend
        if self.synthesis_backend == "discoveryengine":
            raw_answer, passages = self.discovery_answer_client.answer(
                question=safe_question,
                jurisdiction=jurisdiction,
                reframe_as_general_criteria=reframe,
            )
        else:
            passages = self.retriever.search(safe_question, jurisdiction=jurisdiction)
            raw_answer = self.synthesizer.synthesize(
                question=safe_question,
                passages=passages,
                reframe_as_general_criteria=reframe,
            )

        passage_map: Dict[str, RetrievedPassage] = {p.source_id: p for p in passages}

        # 5. Post-generation verification (cite-or-abstain + prescriptive tone softening)
        verified = verify_grounded_response(
            raw_answer,
            allowed_source_ids=list(passage_map.keys()),
            is_urgent_crisis=intent.is_urgent_crisis,
        )

        # Enrich verified citations with authoritative metadata & official .gov links
        enriched_citations: List[Dict[str, Any]] = []
        for cit in verified.get("citations", []):  # type: ignore[union-attr]
            sid = cit.get("source_id")
            passage = passage_map.get(sid)
            if passage is not None:
                enriched_citations.append(
                    {
                        "source_id": sid,
                        "document_title": passage.document_title,
                        "agency": passage.agency,
                        "jurisdiction": passage.jurisdiction,
                        "filename": passage.filename,
                        "page_number": passage.page_number,
                        "official_url": passage.official_url,
                        "quote_summary": cit.get("quote_summary", ""),
                        "official_excerpt": passage.excerpt[:450],
                    }
                )

        verified["citations"] = enriched_citations
        verified["jurisdiction_scope"] = jurisdiction
        verified["synthesis_backend"] = self.synthesis_backend
        verified["intent_category"] = intent.category
        verified["framing_notice"] = intent.framing_notice
        verified["pii_warning"] = pii_scan.user_warning
        verified["privacy_guarantee"] = (
            "Stateless query: Demistify does not save your question, IP profile, "
            "or personal checklist on any server."
        )
        return verified

    @staticmethod
    def _early_response(
        *,
        status: str,
        short_answer: str,
        jurisdiction: str,
        pii_warning: Optional[str],
        intent_category: str,
        synthesis_backend: str,
        is_urgent_crisis: bool = False,
    ) -> Dict[str, Any]:
        resources = list(DEFAULT_OFFICIAL_RESOURCES)
        if is_urgent_crisis:
            resources = list(CRISIS_RESOURCES) + resources
        return {
            "status": status,
            "short_answer": short_answer,
            "plain_english_steps": [],
            "jargon_glossary": [],
            "watch_out_for": [],
            "action_checklist": [],
            "citations": [],
            "jurisdiction_scope": jurisdiction,
            "synthesis_backend": synthesis_backend,
            "intent_category": intent_category,
            "framing_notice": None,
            "pii_warning": pii_warning,
            "disclaimer": EDUCATIONAL_DISCLAIMER,
            "official_resources": [
                {"name": r.name, "url": r.url, "description": r.description}
                for r in resources
            ],
            "guardrail_notes": [],
            "privacy_guarantee": (
                "Stateless query: Demistify does not save your question, IP profile, "
                "or personal checklist on any server."
            ),
        }
