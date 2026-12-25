"""Plain-English Gemini synthesizer strictly grounded in official government excerpts."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Literal, Optional

import requests
import google.auth
from google import genai
from google.api_core import exceptions as gcp_exceptions
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from pydantic import BaseModel, Field, ValidationError

from demistify.config import GCPConfig
from demistify.rag.retriever import RetrievedPassage


class SynthesisError(RuntimeError):
    """Raised when Gemini synthesis fails due to network, API, or schema errors."""


class JargonTerm(BaseModel):
    """A bureaucratic or legal term translated into everyday English."""

    term: str = Field(..., description="Official government or tax term from the excerpt.")
    plain_meaning: str = Field(
        ..., description="One clear everyday-English sentence explaining the term."
    )


class CitationRef(BaseModel):
    """Reference linking a claim back to a retrieved official passage ID."""

    source_id: str = Field(..., description="Passage ID such as S1, S2.")
    quote_summary: str = Field(
        ..., description="Short plain-English summary of what that official passage states."
    )


class SynthesizedAnswer(BaseModel):
    """Structured plain-English response schema returned by Gemini."""

    status: Literal["answered", "abstained"] = Field(
        ...,
        description="Use 'abstained' if the provided official excerpts do not answer the question.",
    )
    short_answer: str = Field(
        ...,
        description="2-3 short sentences in plain everyday English (8th-grade reading level).",
    )
    plain_english_steps: List[str] = Field(
        default_factory=list,
        description="Concrete, easy-to-follow breakdown of what the official rule actually means.",
    )
    jargon_glossary: List[JargonTerm] = Field(
        default_factory=list,
        description="Plain-English translations of any government/legal jargon used.",
    )
    watch_out_for: List[str] = Field(
        default_factory=list,
        description="Key exceptions, deadlines, or common traps mentioned in the excerpts.",
    )
    action_checklist: List[str] = Field(
        default_factory=list,
        description="Practical non-prescriptive items a person can check locally on their own device.",
    )
    citations: List[CitationRef] = Field(
        default_factory=list,
        description="Citations referencing ONLY source_id values provided in the context.",
    )


SYSTEM_INSTRUCTION = """You are Demistify, a free public-service translator of official government documents.

Your mission:
1. Translate convoluted government, tax, and legal prose into crystal-clear everyday English (around an 8th-grade reading level) so a non-expert can understand and act on the official rules.
2. STRICT GROUNDING: Rely ONLY on the official government excerpts provided in the prompt. NEVER invent dollar limits, percentages, deadlines, form numbers, or exceptions from memory. If the excerpts do not actually answer the question, set status="abstained" and clearly say the indexed publications do not cover it.
3. EDUCATIONAL SAFE HARBOR (NO PERSONALIZED LEGAL OR TAX ADVICE):
   - NEVER tell the user "you should claim X", "you qualify for Y", or "file as Z".
   - Always frame rules conditionally: "Under IRS Pub. 501, a filer generally qualifies if...", "According to the 2025 FTB 540 Booklet, California requires..."
4. MAKE IT ACTIONABLE WITHOUT BEING PRESCRIPTIVE:
   - Unpack every bureaucratic term (like MAGI, Standard Deduction, Schedule CA, Nonrefundable Credit) in jargon_glossary.
   - Give concrete checklist items in action_checklist so the user can privately check their own papers at home (e.g., "Check whether your federal AGI is below the threshold listed in the 2025 FTB 3514 booklet").
5. DEADLINES AND PLACE: If an excerpt states a deadline, put it in short_answer with exactly how it is counted (court days versus calendar days) and tell the person to check the dates on their own papers. When a step must be taken by a deadline, say plainly that it must be done by then; never make a required step sound optional. Say which state or federal rules you are describing.
6. CITE EVERY CLAIM: Populate citations using ONLY the exact source_id labels (S1, S2, ...) provided in the context.
"""


def format_passages_for_prompt(passages: List[RetrievedPassage]) -> str:
    """Format retrieved passages with unambiguous citation labels for Gemini."""
    blocks: List[str] = []
    for p in passages:
        page_label = f" | Page {p.page_number}" if p.page_number else ""
        blocks.append(
            f"[{p.source_id}] {p.document_title} ({p.agency}, {p.jurisdiction}{page_label})\n"
            f"Excerpt:\n{p.excerpt}\n"
        )
    return "\n---\n".join(blocks)


class PlainEnglishSynthesizer:
    """Calls Gemini on Vertex AI to turn official excerpts into plain-English guidance."""

    def __init__(
        self,
        *,
        config: Optional[GCPConfig] = None,
        genai_client: Optional[Any] = None,
    ) -> None:
        self.config = config or GCPConfig()
        self._genai_client = genai_client

    @property
    def genai_client(self) -> Any:
        if self._genai_client is None:
            creds, _ = google.auth.default(
                scopes=["https://www.googleapis.com/auth/cloud-platform"],
                quota_project_id=self.config.project_id,
            )
            self._genai_client = genai.Client(
                vertexai=True,
                project=self.config.project_id,
                location=self.config.vertex_region,
                credentials=creds,
            )
        return self._genai_client

    def synthesize(
        self,
        *,
        question: str,
        passages: List[RetrievedPassage],
        reframe_as_general_criteria: bool = False,
    ) -> Dict[str, Any]:
        """Generate a validated plain-English structured answer from retrieved passages."""
        if not passages:
            return {
                "status": "abstained",
                "short_answer": (
                    "I didn't find a matching section in the official government "
                    "documents currently loaded in Demistify. Rather than guessing, please "
                    "check the official agency links below."
                ),
                "plain_english_steps": [],
                "jargon_glossary": [],
                "watch_out_for": [],
                "action_checklist": [],
                "citations": [],
            }

        extra_guidance = (
            "\nIMPORTANT: The user asked a personalized decision question. Do NOT give "
            "personalized advice — instead, explain the exact general rules and checklist "
            "criteria from the excerpts so they can evaluate their own situation.\n"
            if reframe_as_general_criteria
            else ""
        )
        user_prompt = (
            f"Citizen Question:\n{question}\n"
            f"{extra_guidance}\n"
            f"Official Government Excerpts:\n{format_passages_for_prompt(passages)}\n\n"
            "Return valid JSON matching the requested schema."
        )

        try:
            response = self.genai_client.models.generate_content(
                model=self.config.gemini_model,
                contents=user_prompt,
                config=genai_types.GenerateContentConfig(
                    system_instruction=SYSTEM_INSTRUCTION,
                    temperature=0.1,
                    max_output_tokens=4096,
                    thinking_config=genai_types.ThinkingConfig(thinking_budget=512),
                    response_mime_type="application/json",
                    response_schema=SynthesizedAnswer,
                ),
            )
        except (requests.exceptions.Timeout, gcp_exceptions.DeadlineExceeded) as exc:
            raise SynthesisError(f"Gemini synthesis timed out: {exc}") from exc
        except (
            requests.exceptions.ConnectionError,
            gcp_exceptions.ServiceUnavailable,
        ) as exc:
            raise SynthesisError(f"Network error contacting Vertex AI Gemini: {exc}") from exc
        except (genai_errors.APIError, gcp_exceptions.GoogleAPIError) as exc:
            raise SynthesisError(f"Vertex AI Gemini rejected the request: {exc}") from exc

        raw_text = getattr(response, "text", None)
        if not raw_text or not str(raw_text).strip():
            raise SynthesisError("Vertex AI Gemini returned an empty response payload.")

        try:
            parsed = SynthesizedAnswer.model_validate_json(str(raw_text))
        except (ValidationError, json.JSONDecodeError) as exc:
            raise SynthesisError(
                f"Gemini returned malformed JSON that did not match the answer contract: {exc}"
            ) from exc

        return parsed.model_dump()
