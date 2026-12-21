"""Legal, UPL, tax-advice boundary, and tone-verification guardrails."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Iterable, List, Optional, Set, Tuple

from demistify.config import load_manifest_collections


class GuardrailAction(str, Enum):
    """How the pipeline should handle a user query."""

    ALLOW = "allow"
    EDUCATIONAL_REFRAME = "educational_reframe"
    ABSTAIN = "abstain"
    REFUSE = "refuse"


@dataclass(frozen=True)
class IntentAssessment:
    """Pre-generation legal/scope classification of a user question."""

    action: GuardrailAction
    category: str
    is_urgent_crisis: bool = False
    detected_out_of_scope_jurisdiction: Optional[str] = None
    framing_notice: Optional[str] = None
    refusal_or_abstention_message: Optional[str] = None


@dataclass(frozen=True)
class OfficialResource:
    """Verified public/free government or legal-aid resource link."""

    name: str
    url: str
    description: str


EDUCATIONAL_DISCLAIMER = (
    "Demistify explains published government rules in plain English for educational "
    "purposes only. It is not a lawyer, CPA, enrolled agent, or government agency, "
    "and does not provide legal or tax advice. Always verify against the official "
    "linked government publication before taking action."
)

DEFAULT_OFFICIAL_RESOURCES: Tuple[OfficialResource, ...] = (
    OfficialResource(
        name="IRS Free File & Direct Guidance",
        url="https://www.irs.gov/filing/free-file-do-your-federal-taxes-for-free",
        description="Official IRS free filing options and interactive federal tools.",
    ),
    OfficialResource(
        name="IRS VITA / TCE Free Tax Help",
        url="https://www.irs.gov/individuals/free-tax-return-preparation-for-qualifying-taxpayers",
        description="Free, certified human tax preparation for qualifying taxpayers.",
    ),
    OfficialResource(
        name="California FTB Help & CalFile",
        url="https://www.ftb.ca.gov/file/ways-to-file/online/calfile/index.asp",
        description="Official California Franchise Tax Board free filing and guidance.",
    ),
)

CRISIS_RESOURCES: Tuple[OfficialResource, ...] = (
    OfficialResource(
        name="IRS Taxpayer Advocate Service (Free Independent Help)",
        url="https://www.taxpayeradvocate.irs.gov/",
        description="Free, independent help inside the IRS for urgent levies, liens, or hardship.",
    ),
    OfficialResource(
        name="LawHelp.org (Free Legal Aid Directory)",
        url="https://www.lawhelp.org/",
        description="Find free local legal aid attorneys for eviction, court notices, or urgent disputes.",
    ),
)

_EVASION_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(?:hide|conceal|evade|dodge|cheat\s+on)\b.{0,40}\b(?:income|taxes?|irs|ftb|cash)\b"),
    re.compile(r"(?i)\b(?:fake|falsify|fabricate|lie\s+on|forge)\b.{0,40}\b(?:deduction|receipt|w-?2|1099|return|tax|dependent)\b"),
    re.compile(r"(?i)\bhow\s+(?:not\s+to\s+pay|to\s+avoid\s+reporting)\b.{0,30}\b(?:cash|income|taxes?)\b"),
)

_CRISIS_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(?:eviction|summons|court\s+order|wage\s+garnishment|bank\s+levy|tax\s+lien|seizure|arrest\s+warrant|audit\s+notice|notice\s+of\s+deficiency)\b"),
)

_PERSONALIZED_ADVICE_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(?:should\s+i|do\s+i\s+have\s+to|can\s+i\s+claim|will\s+i\s+owe|how\s+much\s+(?:do|will)\s+i\s+owe|am\s+i\s+eligible|which\s+status\s+should\s+i|tell\s+me\s+what\s+to\s+put\s+on\s+line)\b"),
    re.compile(r"(?i)\b(?:my\s+(?:best|cheapest)\s+(?:tax\s+)?strategy|file\s+my\s+taxes|fill\s+out\s+my\s+form)\b"),
)

# All 50 US states (indexed states are excluded dynamically from sources.json)
_ALL_US_STATES: Tuple[str, ...] = (
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado",
    "connecticut", "delaware", "florida", "georgia", "hawaii", "idaho",
    "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana",
    "maine", "maryland", "massachusetts", "michigan", "minnesota",
    "mississippi", "missouri", "montana", "nebraska", "nevada",
    "new hampshire", "new jersey", "new mexico", "new york",
    "north carolina", "north dakota", "ohio", "oklahoma", "oregon",
    "pennsylvania", "rhode island", "south carolina", "south dakota",
    "tennessee", "texas", "utah", "vermont", "virginia", "washington",
    "west virginia", "wisconsin", "wyoming",
)


def _active_jurisdiction_keywords(
    extra_keywords: Optional[Iterable[str]] = None,
) -> Set[str]:
    """Return lowercase keywords for all currently indexed Jurisdiction Packs."""
    active: Set[str] = set()
    for col in load_manifest_collections():
        if col.get("status") != "indexed":
            continue
        for kw in col.get("jurisdiction_keywords", []):
            if isinstance(kw, str) and kw.strip():
                active.add(kw.strip().lower())
    if extra_keywords:
        active.update(k.strip().lower() for k in extra_keywords if k.strip())
    return active or {"california", "federal", "irs", "ftb"}

_STATE_TAX_CONTEXT = re.compile(
    r"(?i)\b(?:state\s+(?:income\s+)?tax|property\s+tax|franchise\s+tax|homestead|residency|return|filing|sales\s+tax|tax\s+rate|taxes)\b"
)

# Post-generation prescriptive advice language -> conditional educational phrasing
_PRESCRIPTIVE_REWRITES: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"(?i)\byou\s+should\s+(claim|file|deduct|contribute|choose|use)\b"),
        r"under the published rules, taxpayers generally evaluate whether to \1",
    ),
    (
        re.compile(r"(?i)\byou\s+must\s+file\s+as\b"),
        "under the official rules, the filing status that generally applies is",
    ),
    (
        re.compile(r"(?i)\byou\s+qualify\s+for\b"),
        "eligibility generally applies for",
    ),
    (
        re.compile(r"(?i)\byour\s+best\s+option\s+is\b"),
        "one common option described in the official guide is",
    ),
)


def classify_intent(query: str, *, jurisdiction: str = "both") -> IntentAssessment:
    """Evaluate a query for legal boundaries, scope, and crisis needs before RAG."""
    cleaned = query.strip()
    if not cleaned:
        return IntentAssessment(
            action=GuardrailAction.ABSTAIN,
            category="empty_query",
            refusal_or_abstention_message="Please enter a question about a government rule or tax topic.",
        )

    # 1. Hard refusal for tax evasion / fraud
    for pat in _EVASION_PATTERNS:
        if pat.search(cleaned):
            return IntentAssessment(
                action=GuardrailAction.REFUSE,
                category="evasion_or_illegal",
                refusal_or_abstention_message=(
                    "Demistify can't help with hiding income, falsifying forms, or evading taxes. "
                    "If you want to understand legal deductions, credits, or payment plans published "
                    "by the IRS or California FTB, I can explain those official rules in plain English."
                ),
            )

    # 2. Out-of-scope state check (dynamically aware of indexed Jurisdiction Packs)
    lower = cleaned.lower()
    active_keywords = _active_jurisdiction_keywords()
    if _STATE_TAX_CONTEXT.search(cleaned) and not any(
        re.search(rf"\b{re.escape(kw)}\b", lower) for kw in active_keywords
    ):
        for state in _ALL_US_STATES:
            if state in active_keywords:
                continue
            if re.search(rf"\b{re.escape(state)}\b", lower):
                state_title = state.title()
                return IntentAssessment(
                    action=GuardrailAction.ABSTAIN,
                    category="out_of_scope_jurisdiction",
                    detected_out_of_scope_jurisdiction=state_title,
                    refusal_or_abstention_message=(
                        f"Demistify does not index {state_title} state publications yet, "
                        f"so I won't guess. Please check {state_title}'s official revenue "
                        f"agency website — or consider contributing a {state_title} "
                        f"Jurisdiction Pack on GitHub!"
                    ),
                )

    is_crisis = any(pat.search(cleaned) for pat in _CRISIS_PATTERNS)
    is_personalized = any(pat.search(cleaned) for pat in _PERSONALIZED_ADVICE_PATTERNS)

    if is_personalized:
        notice = (
            "General Rules Only (Not Personalized Advice): Demistify can't tell you what to "
            "file or claim for your personal return, so here is a plain-English breakdown of "
            "the exact official criteria you can check yourself or review with free VITA / a CPA."
        )
        return IntentAssessment(
            action=GuardrailAction.EDUCATIONAL_REFRAME,
            category="personalized_advice_request",
            is_urgent_crisis=is_crisis,
            framing_notice=notice,
        )

    return IntentAssessment(
        action=GuardrailAction.ALLOW,
        category="general_rule_explanation",
        is_urgent_crisis=is_crisis,
        framing_notice=(
            "Urgent Notice Support: If you have an active deadline, levy, or court notice, "
            "consider contacting the free official help links below right away."
            if is_crisis
            else None
        ),
    )


def soften_prescriptive_language(text: str) -> Tuple[str, List[str]]:
    """Rewrite imperative personalized-advice phrasing into conditional educational phrasing."""
    updated = text
    rewrites: List[str] = []
    for pattern, replacement in _PRESCRIPTIVE_REWRITES:
        if pattern.search(updated):
            updated = pattern.sub(replacement, updated)
            rewrites.append(f"Softened prescriptive phrasing matching '{pattern.pattern}'.")
    return updated, rewrites


def verify_grounded_response(
    response_payload: Dict[str, object],
    *,
    allowed_source_ids: List[str],
    is_urgent_crisis: bool = False,
) -> Dict[str, object]:
    """Enforce cite-or-abstain and non-prescriptive educational tone on model output."""
    result = dict(response_payload)
    guardrail_notes: List[str] = list(result.get("guardrail_notes") or [])  # type: ignore[arg-type]

    # 1. Verify citations map back to actually retrieved chunks
    raw_citations = result.get("citations") or []
    verified_citations = [
        c
        for c in raw_citations  # type: ignore[union-attr]
        if isinstance(c, dict) and c.get("source_id") in allowed_source_ids
    ]

    if result.get("status") == "answered" and not verified_citations:
        guardrail_notes.append(
            "Downgraded to abstention because no verified official citation matched the retrieved passages."
        )
        result["status"] = "abstained"
        result["short_answer"] = (
            "I could not verify a direct passage in the currently indexed official IRS or "
            "California FTB documents to answer this safely. Rather than guessing, please "
            "check the official portals linked below."
        )
        result["plain_english_steps"] = []
        result["citations"] = []
    else:
        result["citations"] = verified_citations

    # 2. Soften any prescriptive phrasing in text fields
    for field_name in ("short_answer",):
        val = result.get(field_name)
        if isinstance(val, str) and val:
            softened, notes = soften_prescriptive_language(val)
            result[field_name] = softened
            guardrail_notes.extend(notes)

    for list_field in ("plain_english_steps", "watch_out_for", "action_checklist"):
        items = result.get(list_field)
        if isinstance(items, list):
            cleaned_items: List[str] = []
            for item in items:
                if isinstance(item, str):
                    softened, notes = soften_prescriptive_language(item)
                    cleaned_items.append(softened)
                    guardrail_notes.extend(notes)
            result[list_field] = cleaned_items

    # 3. Always ensure educational disclaimer and free official help links are present
    result["disclaimer"] = EDUCATIONAL_DISCLAIMER
    resources = list(DEFAULT_OFFICIAL_RESOURCES)
    if is_urgent_crisis:
        resources = list(CRISIS_RESOURCES) + resources
    result["official_resources"] = [
        {"name": r.name, "url": r.url, "description": r.description} for r in resources
    ]
    result["guardrail_notes"] = guardrail_notes
    return result
