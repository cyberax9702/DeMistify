"""End-to-end privacy-first, legally guarded Demistify Q&A pipeline."""

from __future__ import annotations

import logging
import re
from dataclasses import replace
from typing import Any, Dict, List, Optional, Sequence

from demistify import spanish
from demistify.config import GCPConfig, load_manifest_collections
from demistify.guardrails.crisis import SUICIDE_ANSWER_EN, Crisis, detect_crisis
from demistify.guardrails.legal import (
    EDUCATIONAL_DISCLAIMER,
    LATEST_TAX_YEAR,
    GuardrailAction,
    IntentAssessment,
    classify_intent,
    drop_stale_figures,
    immigration_resources,
    nationwide_resources,
    select_resources,
    verify_grounded_response,
)
from demistify.guardrails.pii import PIIScanResult, scan_and_scrub_pii
from demistify.rag.discovery_answer import DiscoveryEngineAnswerClient
from demistify.rag.retriever import GovDocRetriever, RetrievedPassage
from demistify.rag.synthesizer import PlainEnglishSynthesizer
from demistify.tax_year import (
    PRIOR_YEARS_URL,
    california_notice,
    california_plan,
    not_used_notice,
    plan_years,
    split_years,
)
from demistify.limits import DailyCalls, QuestionCalls
from demistify.language import detect_language, has_english, help_for, language_resources
from demistify.topics import (
    MEDI_CAL,
    MEDI_CAL_WORK_RULES_PAGE,
    OfficialResource,
    is_work_rules_question,
)

logger = logging.getLogger(__name__)

# Must stay true of everything the server and its host keep. The request log holds the visitor's
# address and the page, never the question, which travels in the body of the request.
PRIVACY_GUARANTEE = (
    "Demistify does not save your question or your personal checklist. Your question is sent to "
    "Google Cloud to find the answer. Google's hosting records that a visit happened, which can "
    "include your IP address, but not what you asked."
)


def _citation(passage: RetrievedPassage, quote: str) -> Dict[str, Any]:
    return {
        "source_id": passage.source_id,
        "document_title": passage.document_title,
        "agency": passage.agency,
        "jurisdiction": passage.jurisdiction,
        "filename": passage.filename,
        "page_number": passage.page_number,
        "official_url": passage.official_url,
        "quote_summary": quote,
        "official_excerpt": passage.excerpt[:450],
    }


# California's own tax, not a federal question from someone who mentions living there
_ABOUT_CALIFORNIA_TAX = re.compile(
    r"(?i)\b(?:ftb|caleitc|franchise\s+tax\s+board|540-?(?:es|nr)|form\s+540|(?:california|calif|ca)(?:['’]s)?\s+"
    r"(?:(?:state|income|estimated|earned|personal|standard|itemized|child|young|renter['’]?s?|20\d\d|nonresident|resident|540|minimum|llc)\s+){0,3}"
    r"(?:tax(?:es)?|deductions?|credits?|exemptions?|returns?|brackets?|rates?|withholding|540|sdi|llc\s+fee)"
    r"|(?:my|the)\s+540\b|forms?\s+(?:3522|568|3514|3519)|llc\s+fee\s+in\s+(?:california|calif)"
    r"|(?:tax(?:es)?|deductions?|credits?|exemptions?|brackets?|rates?)\s+(?:in|for|to|of)\s+(?:the\s+state\s+of\s+)?(?:california|calif))\b"
)
# "I got an FTB notice for 2023" asks what to do now, which any year's guide can answer
_ABOUT_A_BILL = re.compile(r"(?i)\b(?:notices?|letters?|bills?|owe[ds]?|payment\s+plan|refunds?|penalt\w+|levy|garnish\w*|audit\w*|amend\w*)\b")
_ABOUT_FEDERAL_TAX = re.compile(r"(?i)\b(?:federal|irs|1040(?:-?es)?)\b")
# Other names the API takes for the same scope
_SCOPES = {
    **dict.fromkeys(("california", "ftb", "ca", "us-ca"), "tax-ca"),
    **dict.fromkeys(("federal", "irs", "us-federal"), "tax-fed"),
}
_FTB_FORMS = OfficialResource(
    "California FTB forms", "https://www.ftb.ca.gov/forms/", "Official California forms for every tax year."
)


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
        daily_calls: Optional[DailyCalls] = None,
    ) -> None:
        self.config = config or GCPConfig()
        self.daily_calls = daily_calls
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
        self._topic_files = {
            (doc.get("topic"), doc.get("filename"))
            for col in load_manifest_collections()
            for doc in col.get("documents", [])
        }

        # Tax year of each California tax document
        self._california_years: Dict[str, int] = {
            doc["filename"]: int(doc["tax_year"])
            for col in load_manifest_collections()
            if col.get("prefix") == "tax-ca/"
            for doc in col.get("documents", [])
            if doc.get("tax_year")
        }

    def federal_editions(self) -> List[Dict[str, Any]]:
        """The federal tax guides by year, when questions are answered from those. Otherwise empty."""
        years = getattr(self.discovery_answer_client, "tax_years", ())
        if not isinstance(years, tuple) or not years or self.synthesis_backend != "discoveryengine":
            return []
        editions = self.discovery_answer_client.editions.values()
        return [e for e in editions if not e["tax_year"] or e["tax_year"] in years]

    def _cites_other_year(self, passages: List[RetrievedPassage], years: Sequence[int]) -> bool:
        """California's index can't be searched by year, so check the year of what was cited.

        A document whose year is not in sources.json could be from any year, so it counts as another.
        """
        return any(self._california_years.get(p.filename) not in years for p in passages)

    @staticmethod
    def _cited(raw_answer: Dict[str, Any], passages: List[RetrievedPassage]) -> List[RetrievedPassage]:
        """Of the passages found, those the answer cites. The vertex_gemini backend finds more than it uses."""
        ids = {c.get("source_id") for c in raw_answer.get("citations") or []}
        return [p for p in passages if p.source_id in ids] or passages

    def _california_years_cited(self, passages: List[RetrievedPassage]) -> List[int]:
        return sorted({self._california_years[p.filename] for p in passages if p.filename in self._california_years})

    def _cites_topic(self, passages: List[RetrievedPassage], topic: str) -> bool:
        return any((topic, p.filename) in self._topic_files for p in passages)

    def _route(self, jurisdiction: str, intent: IntentAssessment) -> str:
        """Widen or focus the default scope; an explicit user choice is always respected.

        Keyword topics will never cover how everyone talks, so a question we cannot
        place still searches every guide instead of silently searching tax only.
        """
        if jurisdiction.lower().strip() not in ("both", "auto"):
            return jurisdiction
        if not self.config.has_data_store("legal/"):
            return jurisdiction
        if intent.topics:
            return "all" if intent.is_tax_question else "legal"
        return jurisdiction if intent.is_tax_question else "all"

    def ask(
        self,
        question: str,
        *,
        jurisdiction: str = "both",
        pii_mode: str = "block",
        language: str = "en",
    ) -> Dict[str, Any]:
        """Process a user question statelessly without persisting any user text."""
        # 0. Someone in danger sees the crisis lines first, whatever happens to the question
        crisis = detect_crisis(question)
        if crisis is None:
            return self._ask(
                question, jurisdiction=jurisdiction, pii_mode=pii_mode, language=language
            )
        if crisis.stop:
            return self.crisis_response(question, crisis, language=language)
        try:
            result = self._ask(
                question, jurisdiction=jurisdiction, pii_mode=pii_mode, language=language
            )
        except Exception as exc:  # noqa: BLE001 - the numbers must show whatever went wrong
            logger.error("Search failed: %s", type(exc).__name__)
            return self.crisis_response(question, crisis, language=language, failed=True)
        return self._with_crisis(result, crisis)

    def crisis_response(
        self, question: str, crisis: Crisis, *, language: str = "en", failed: bool = False
    ) -> Dict[str, Any]:
        """Crisis lines and free legal help, with no search and no generated answer."""
        safe = scan_and_scrub_pii(question, mode="redact").redacted_text
        typed = detect_language(safe)
        spanish_page = (
            typed == "es" or crisis.language == "es" or (language == "es" and not has_english(question))
        )
        if spanish_page:
            intent = spanish.classify(safe)
            response = self._in_spanish(self._early_response(
                status="crisis",
                short_answer=spanish.TRY_AGAIN if failed else "",
                jurisdiction=spanish.PREFIX.rstrip("/"),
                pii_warning=None,
                intent_category="crisis",
                synthesis_backend=self.synthesis_backend,
                resources=spanish.resources(
                    intent.urgent, scam=intent.scam, other_state=bool(intent.other_state)
                ),
            ))
            return self._with_crisis(response, crisis)
        legal = classify_intent(safe)
        response = self._early_response(
            status="crisis",
            short_answer=(
                SUICIDE_ANSWER_EN
                if crisis.stop
                else "Demistify couldn't look up the official rules right now. Please try again in a moment."
            ),
            jurisdiction="both",
            pii_warning=None,
            intent_category="crisis",
            synthesis_backend=self.synthesis_backend,
            resources=(
                nationwide_resources()
                if legal.detected_out_of_scope_jurisdiction or not legal.topics
                else select_resources(legal.topics, urgent=legal.is_urgent_crisis)
            ),
        )
        return self._with_crisis(response, crisis)

    @staticmethod
    def _with_crisis(result: Dict[str, Any], crisis: Crisis) -> Dict[str, Any]:
        """Put the crisis lines above everything, in the language the answer is shown in."""
        lang = "es" if "es" in (result.get("answer_language"), crisis.language) else "en"
        lines = [
            {"name": r.name, "url": r.url, "description": r.description}
            for r in crisis.resources(lang)
        ]
        return {
            **result,
            "crisis_notice": crisis.notice(lang),
            "official_resources": lines + list(result.get("official_resources") or []),
        }

    def _ask(
        self,
        question: str,
        *,
        jurisdiction: str,
        pii_mode: str,
        language: str,
    ) -> Dict[str, Any]:
        # 1. Privacy / PII gate BEFORE anything leaves our server
        pii_scan = scan_and_scrub_pii(question, mode=pii_mode)
        if self.config.has_data_store(spanish.PREFIX):
            typed = detect_language(pii_scan.redacted_text)
            # With the page in Spanish, a short question with no English words is Spanish
            if typed == "es" or (language == "es" and typed == "en" and not has_english(question)):
                return self._ask_spanish(pii_scan)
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

        # 2a. Guardrails only understand English, so never answer other languages unchecked
        language_help = help_for(safe_question)
        if language_help is not None:
            response = self._early_response(
                status="abstained",
                short_answer=language_help.message,
                jurisdiction=jurisdiction,
                pii_warning=pii_scan.user_warning,
                intent_category="unsupported_language",
                synthesis_backend=self.synthesis_backend,
                resources=list(language_resources(language_help.code)),
            )
            response["answer_language"] = language_help.message_language
            return response

        # 2b. Pre-generation legal & scope guardrail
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
                framing_notice=intent.framing_notice,
                resources=(
                    immigration_resources()
                    if intent.category == "immigration_status"
                    else select_resources(intent.topics)
                    if intent.action == GuardrailAction.REFUSE and intent.topics
                    else nationwide_resources()
                    if intent.category == "out_of_scope_jurisdiction"
                    and not intent.is_tax_question
                    else None
                ),
            )

        chosen = jurisdiction.lower().strip()
        jurisdiction = self._route(_SCOPES.get(chosen, chosen), intent)
        reframe = intent.action == GuardrailAction.EDUCATIONAL_REFRAME

        other_state = intent.detected_out_of_scope_jurisdiction
        model_question = safe_question
        if other_state:
            model_question = (
                f"{safe_question}\n(This person is in {other_state}, not California. "
                f"Explain federal rules only and leave out California rules.)"
            )

        # Pick the tax year when the federal store can filter on it. California's years come from
        # sources.json, so they are always checked.
        tax_years = getattr(self.discovery_answer_client, "tax_years", ())
        plan = None
        california_tax = bool(_ABOUT_CALIFORNIA_TAX.search(safe_question)) and not _ABOUT_FEDERAL_TAX.search(safe_question)
        about_tax = intent.is_tax_question or jurisdiction.startswith("tax-") or california_tax
        california = california_plan(safe_question, self._california_years.values()) if about_tax else None
        default_scope = chosen in ("both", "auto") and jurisdiction in ("both", "all") and not other_state
        if california and not california.years and (
            jurisdiction == "tax-ca" or default_scope and california_tax and not _ABOUT_A_BILL.search(safe_question)
        ):
            return self._no_california_year(california.notice, pii_scan)
        if isinstance(tax_years, tuple) and tax_years and self.synthesis_backend == "discoveryengine":
            plan = plan_years(safe_question, tax_years)
            # "California estimated tax for 2026" needs California's own 2026 documents, which are
            # left out when every tax guide is searched for a year other than the latest
            if (
                default_scope and california_tax and california and california.years and LATEST_TAX_YEAR not in california.years
            ):
                jurisdiction = "tax-ca"
            if not about_tax:  # a year in "evicted in 2020" is not a tax year
                plan = plan_years("", tax_years)
                mentioned = sorted(set().union(*split_years(safe_question)))
                if mentioned:  # shown only if a federal tax document ends up cited
                    plan = replace(plan, notice=not_used_notice(mentioned))
            elif jurisdiction == "tax-ca":
                # With no year named, the latest documents answer as they are
                plan = california or replace(plan, years=(), fallback=None)
            elif not plan.years:
                return self._early_response(
                    status="abstained",
                    short_answer=plan.notice,
                    jurisdiction=jurisdiction,
                    pii_warning=pii_scan.user_warning,
                    intent_category="tax_year_not_held",
                    synthesis_backend=self.synthesis_backend,
                    resources=[OfficialResource("IRS prior-year forms", PRIOR_YEARS_URL,
                                                "Official forms and instructions for earlier tax years.")],
                )
        elif jurisdiction == "tax-ca":
            plan = california
        years = plan.years if plan else ()
        year_notice = plan.notice if plan else ""
        calls = QuestionCalls(self.daily_calls)
        by_california_year = bool(jurisdiction == "tax-ca" and years)

        # 3 & 4. Retrieval + Plain-English synthesis via selected backend
        if self.synthesis_backend == "discoveryengine":
            raw_answer, passages = self.discovery_answer_client.answer(
                question=model_question,
                jurisdiction=jurisdiction,
                reframe_as_general_criteria=reframe,
                calls=calls,
                **({"years": years} if years else {}),
            )
            wrong_year = by_california_year and self._cites_other_year(self._cited(raw_answer, passages), years)
            if (
                plan and plan.fallback and calls.can_call()
                and (raw_answer.get("status") != "answered" or wrong_year)
            ):
                asked_years, years = years, (plan.fallback,)
                year_notice = (
                    f"No published source for the year you asked about answers this, "
                    f"so this uses the {plan.fallback} forms."
                )
                raw_answer, passages = self.discovery_answer_client.answer(
                    question=model_question,
                    jurisdiction=jurisdiction,
                    reframe_as_general_criteria=reframe,
                    years=years,
                    calls=calls,
                )
                wrong_year = by_california_year and self._cites_other_year(
                    self._cited(raw_answer, passages), (*years, *asked_years))
        else:
            calls.take()
            passages = self.retriever.search(safe_question, jurisdiction=jurisdiction)
            calls.take()
            raw_answer = self.synthesizer.synthesize(
                question=model_question,
                passages=passages,
                reframe_as_general_criteria=reframe,
            )
            wrong_year = by_california_year and self._cites_other_year(self._cited(raw_answer, passages), years)
        if wrong_year:
            return self._no_california_year(
                "I did not find a California document for the tax year you asked about that answers "
                "this, so I won't guess.", pii_scan)

        if other_state and all(p.jurisdiction == "US-CA" for p in passages):
            return self._early_response(
                status="abstained",
                short_answer=(
                    f"I did not find a federal guide that answers this. Demistify's state guides "
                    f"cover California only, and {other_state}'s rules may be different, so I won't "
                    f"guess. LawHelp.org lists free legal help in every state."
                ),
                jurisdiction=jurisdiction,
                pii_warning=pii_scan.user_warning,
                intent_category="out_of_scope_jurisdiction",
                synthesis_backend=self.synthesis_backend,
                resources=nationwide_resources(),
            )

        # Answering a Medi-Cal work-rule question from CalFresh pages makes it look as if there
        # were no new Medi-Cal rules
        if (
            MEDI_CAL in intent.topics
            and is_work_rules_question((MEDI_CAL,), safe_question)
            and raw_answer.get("status") == "answered"
            and not self._cites_topic(passages, MEDI_CAL.id)
        ):
            return self._early_response(
                status="abstained",
                short_answer=(
                    "New Medi-Cal work rules for some adults start in January 2027, but I could not "
                    "find an official Medi-Cal guide to answer from, so I won't guess. The state's "
                    "own page is linked below."
                ),
                jurisdiction=jurisdiction,
                pii_warning=pii_scan.user_warning,
                intent_category="no_medi_cal_source",
                synthesis_backend=self.synthesis_backend,
                is_urgent_crisis=intent.is_urgent_crisis,
                framing_notice=intent.framing_notice,
                resources=[MEDI_CAL_WORK_RULES_PAGE, *select_resources((MEDI_CAL,))],
            )

        oldest = min((*years, LATEST_TAX_YEAR))
        for key in ("short_answer", "plain_english_steps", "watch_out_for", "action_checklist"):
            value = raw_answer.get(key)
            if isinstance(value, str):
                raw_answer[key] = drop_stale_figures(value, oldest=oldest)
            elif isinstance(value, list):
                raw_answer[key] = [
                    v for v in (drop_stale_figures(x, oldest=oldest) for x in value) if v
                ]

        passage_map: Dict[str, RetrievedPassage] = {p.source_id: p for p in passages}

        # 5. Post-generation verification (cite-or-abstain + prescriptive tone softening)
        verified = verify_grounded_response(
            raw_answer,
            allowed_source_ids=list(passage_map.keys()),
            is_urgent_crisis=intent.is_urgent_crisis,
            topics=intent.topics,
            tax_question=intent.is_tax_question,
            tax_answer=intent.is_tax_question or jurisdiction.startswith("tax-"),
        )

        # Enrich verified citations with authoritative metadata & official .gov links
        enriched_citations: List[Dict[str, Any]] = []
        for cit in verified.get("citations", []):  # type: ignore[union-attr]
            sid = cit.get("source_id")
            passage = passage_map.get(sid)
            if passage is not None:
                enriched_citations.append(_citation(passage, cit.get("quote_summary", "")))

        verified["citations"] = enriched_citations
        verified["jurisdiction_scope"] = jurisdiction
        verified["synthesis_backend"] = self.synthesis_backend
        verified["intent_category"] = intent.category
        # Mention the year only when a federal tax document is actually cited
        cited_years = self._california_years_cited(self._cited(raw_answer, passages))
        asked = split_years(safe_question)[0]
        if by_california_year:
            if cited_years:  # a comparison of two years can come back with a document for only one
                year_notice = california_notice(cited_years, asked)
        elif year_notice and not any(p.prefix == "tax-fed/" for p in passages):
            year_notice = ""
        elif years and LATEST_TAX_YEAR not in years and intent.is_tax_question:
            year_notice += " California documents were left out." + (
                " To use them, choose California Tax." if set(years) & set(self._california_years.values()) else ""
            )
        if not by_california_year and cited_years and cited_years != list(asked or (LATEST_TAX_YEAR,)):
            year_notice = " ".join(filter(None, [year_notice, california_notice(cited_years, asked)]))
        verified["framing_notice"] = " ".join(filter(None, [intent.framing_notice, year_notice])) or None
        verified["pii_warning"] = pii_scan.user_warning
        verified["privacy_guarantee"] = PRIVACY_GUARANTEE
        return verified

    def _no_california_year(self, message: str, pii_scan: PIIScanResult) -> Dict[str, Any]:
        return self._early_response(
            status="abstained",
            short_answer=message,
            jurisdiction="tax-ca",
            pii_warning=pii_scan.user_warning,
            intent_category="tax_year_not_held",
            synthesis_backend=self.synthesis_backend,
            resources=[_FTB_FORMS],
        )

    def _ask_spanish(self, pii_scan: PIIScanResult) -> Dict[str, Any]:
        """Spanish question, Spanish safety rules, official Spanish guides only."""
        warning = None
        if pii_scan.user_warning:
            warning = (
                "Detectamos datos personales. Por su privacidad, no escriba números de Seguro "
                "Social, de cuentas, teléfonos ni correos."
            )
        intent = spanish.classify(pii_scan.redacted_text)

        def early(
            status: str, text: str, category: str, first: Sequence[OfficialResource] = (), **kwargs: Any
        ) -> Dict[str, Any]:
            return self._in_spanish(
                self._early_response(
                    status=status,
                    short_answer=text,
                    jurisdiction=spanish.PREFIX.rstrip("/"),
                    pii_warning=warning,
                    intent_category=category,
                    synthesis_backend=self.synthesis_backend,
                    framing_notice=" ".join(filter(None, [
                        spanish.URGENT if intent.urgent else "",
                        spanish.GENERAL_RULES if intent.personal and status == "answered" else "",
                    ])) or None,
                    resources=[*first, *spanish.resources(intent.urgent, scam=intent.scam, **kwargs)],
                )
            )

        if pii_scan.blocked:
            return early("blocked_pii", warning or "", "pii_blocked")
        if intent.refuse:
            return early("refused", spanish.REFUSAL, "evasion_refusal")
        if intent.other_state and not intent.federal:
            return early(
                "abstained",
                spanish.OTHER_STATE.format(state=intent.other_state),
                "out_of_scope_jurisdiction",
                other_state=True,
            )

        if intent.immigration:
            return early("abstained", spanish.NO_SOURCE, "immigration_status")
        if intent.no_guide:
            return early("abstained", spanish.NO_SOURCE, "no_spanish_source")
        if any(year != LATEST_TAX_YEAR for year in intent.tax_years):
            # The page itself is in English only, so it keeps its English name
            return early(
                "abstained", spanish.NO_SOURCE, "tax_year_not_held",
                first=[OfficialResource("IRS prior-year forms", PRIOR_YEARS_URL, "")],
            )

        raw, passages = self.discovery_answer_client.answer(
            question=pii_scan.redacted_text, jurisdiction="legal-es", calls=QuestionCalls(self.daily_calls)
        )
        passages = [p for p in passages if p.prefix == spanish.PREFIX]
        if raw.get("status") != "answered" or not passages:
            return early("abstained", spanish.NO_SOURCE, "no_spanish_source")

        checked = spanish.safe_answer(raw)
        if checked is None:
            return early("abstained", spanish.NO_SOURCE, "no_spanish_source")
        category = "personalized_advice_request" if intent.personal else "general_rule_explanation"
        response = {**early("answered", "", category), **checked}
        response["citations"] = [_citation(p, p.excerpt[:220]) for p in passages]
        return response

    @staticmethod
    def _in_spanish(response: Dict[str, Any]) -> Dict[str, Any]:
        response["answer_language"] = "es"
        response["disclaimer"] = spanish.DISCLAIMER
        response["privacy_guarantee"] = spanish.PRIVACY
        return response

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
        framing_notice: Optional[str] = None,
        resources: Optional[List[OfficialResource]] = None,
    ) -> Dict[str, Any]:
        resources = resources or select_resources(urgent=is_urgent_crisis)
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
            "framing_notice": framing_notice,
            "pii_warning": pii_warning,
            "disclaimer": EDUCATIONAL_DISCLAIMER,
            "official_resources": [
                {"name": r.name, "url": r.url, "description": r.description}
                for r in resources
            ],
            "guardrail_notes": [],
            "privacy_guarantee": PRIVACY_GUARANTEE,
        }
