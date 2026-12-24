"""Legal, UPL, tax-advice boundary, and tone-verification guardrails."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Iterable, List, Optional, Set, Tuple

from demistify.config import load_manifest_collections
from demistify.topics import (
    HEALTH_CONSUMER_ALLIANCE,
    HELP_211,
    OfficialResource,
    SCAMS,
    Topic,
    WORK_RULES_NOTICE,
    detect_topics,
    is_immigration_benefits_question,
    is_tax_question,
    is_urgent,
    is_work_rules_question,
    urgent_topics,
)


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
    topics: Tuple[Topic, ...] = ()
    is_tax_question: bool = False


FREE_NOTICE = "Demistify is free. No one should charge you to use it. If anyone asks you to pay, do not pay them: go straight to demistify.app."

EDUCATIONAL_DISCLAIMER = (
    f"{FREE_NOTICE} "
    "Demistify explains published government rules in plain English for educational "
    "purposes only. Demistify.app is a product of Gilded Ventures LLC, which is not a "
    "law firm, CPA, enrolled agent, or government agency, and does not provide legal or tax advice. Always verify against the official "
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

# "A fake IRS letter about my taxes" and "someone filed a fake return in my name" describe a
# victim, not someone planning tax fraud.
_FAKED_BY_SOMEONE_ELSE = re.compile(
    r"(?i)\bfake\s+(?:\w+\s+){0,3}(?:calls?|callers?|texts?|e-?mails?|letters?|agents?|messages?|websites?|notices?)\b"
    r"|\b(?:someone|somebody|scammers?|thief|thieves|they)\s+(?:\w+\s+){0,2}(?:filed|used|submitted|sent|made)\b.{0,60}\bmy\b"
)
_ASKING_HOW_TO_FAKE = re.compile(
    r"(?i)\b(?:can|could|do|should|how\s+to|want\s+to|help\s+me)\s+(?:i\s+|we\s+)?"
    r"(?:fake|falsify|fabricate|forge|make|create|write|send|submit|file|give|show|attach|include|mail"
    r"|provide|turn\s+in|use|claim|deduct|hide|conceal|evade|dodge)\b"
    # "How do I file a complaint about a fake IRS letter" is a victim asking for help
    r"(?!\s+(?:an?\s+|my\s+|the\s+)?(?:\w+\s+)?(?:report|complaint)s?\b)"
)
_SCAMMING_PATTERN = re.compile(
    r"(?i)\bhow\s+(?:(?:can|do|could|would|should)\s+(?:i|we|you)|to)\s+"
    r"(?:scam(?![\s-]?proof)|phish|defraud|impersonate"
    r"|steal\s+(?:\w+(?:['’]s)?\s+){0,2}(?:identity|identities|credit|card|money|information|ssn)"
    r"|use\s+(?:someone|somebody|another\s+person)(?:\s+else)?(?:['’]s)?\s+(?:identity|ssn|social|credit|card))\b"
)

_CRISIS_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(?:eviction|summons|court\s+order|wage\s+garnishment|bank\s+levy|tax\s+lien|seizure|arrest\s+warrant|audit\s+notice|notice\s+of\s+deficiency)\b"),
    re.compile(r"(?i)\bserved\b.{0,20}\b(?:papers|complaint|lawsuit)\b|\bgarnish\w*"
               r"|\b(?:being|been|was|got|am)\s+sued\b|\bsu(?:ed|ing)\s+me\b|\blawsuit\b|\baccount\b.{0,20}\bfro[zs]en?\b"),
)

_URGENT_NOTICE = (
    "Act Quickly: Court and agency deadlines can be only a few days long, and missing one "
    "can cost you your case. Check your papers today for a deadline, and contact the "
    "free help below right away."
)

_PERSONALIZED_ADVICE_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(?:should\s+i(?!\s+know\b)|(?<!how long )(?<!days )(?<!time )do\s+i\s+have\s+to|can\s+i\s+claim|will\s+i\s+(?:owe|lose)|am\s+i\s+(?:exempt|excused)|do\s+i\s+qualify|how\s+much\s+(?:do|will)\s+i\s+owe|am\s+i\s+eligible|which\s+status\s+should\s+i|tell\s+me\s+what\s+to\s+put\s+on\s+line)\b"),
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
        re.compile(r"(?i)(?<!\bif )\byou\s+qualify\s+for\b"),
        "eligibility generally applies for",
    ),
    (
        re.compile(r"(?i)(?<!\bif )\byou(?:\s+are|['’]re)\s+(?:automatically\s+)?(exempt|excused)\b"),
        r"people in this group are generally \1",
    ),
    (
        re.compile(r"(?i)\byour\s+best\s+option\s+is\b"),
        "one common option described in the official guide is",
    ),
)


_FEDERAL_BILL_RULES = re.compile(r"(?i)\bsurprise\s+(?:medical\s+)?bill|\bno\s+surprises\s+act")


def _named_other_state(text: str) -> Optional[str]:
    """Return a non-California state the user says the problem is in, if any.

    Requires a location phrase ("in Texas", "Texas landlord") so a person named
    Virginia or a street called Georgia does not block a California question.
    """
    if re.search(r"(?i)\bcalifornia\b", text):
        return None
    for state in sorted(_ALL_US_STATES, key=len, reverse=True):
        name = re.escape(state)
        if re.search(
            rf"(?i)\b(?:in|from)\s+{name}\b"
            rf"|\b{name}\s+(?:landlord|tenant|renter|eviction|hospital|medicaid|law|court)",
            text,
        ):
            return state.title()
    return None


def select_resources(
    topics: Tuple[Topic, ...] = (),
    *,
    urgent: bool = False,
    tax_question: bool = False,
) -> List[OfficialResource]:
    """Pick free help that fits the problem; tax help only when tax is involved."""
    picked: List[OfficialResource] = []
    for topic in topics:
        picked.extend(topic.resources)
    if urgent:
        if topics and not tax_question:
            picked.append(CRISIS_RESOURCES[1])  # LawHelp.org covers every state
        else:
            picked.extend(CRISIS_RESOURCES)
    if not topics and not tax_question:
        # We could not place the question, so always offer general legal and local help
        picked.extend(nationwide_resources())
    if tax_question or not topics:
        picked.extend(DEFAULT_OFFICIAL_RESOURCES)
    return list(dict.fromkeys(picked))


def nationwide_resources() -> List[OfficialResource]:
    """Help available in every state, for problems or places Demistify does not cover."""
    return [CRISIS_RESOURCES[1], HELP_211]


def immigration_resources() -> List[OfficialResource]:
    """Free help for benefits questions that turn on immigration status."""
    return [HEALTH_CONSUMER_ALLIANCE, *nationwide_resources()]


def classify_intent(query: str, *, jurisdiction: str = "both") -> IntentAssessment:
    """Evaluate a query for legal boundaries, scope, and crisis needs before RAG."""
    cleaned = query.strip()
    if not cleaned:
        return IntentAssessment(
            action=GuardrailAction.ABSTAIN,
            category="empty_query",
            refusal_or_abstention_message="Please enter a question about a government rule or tax topic.",
        )

    topics = detect_topics(cleaned)
    tax_question = is_tax_question(cleaned)
    court_crisis = any(pat.search(cleaned) for pat in _CRISIS_PATTERNS)
    is_crisis = court_crisis or is_urgent(topics, cleaned)
    urgent_notice = _urgent_notice(topics, cleaned, court_crisis)

    # 1. Hard refusal for scams, tax evasion / fraud
    if _SCAMMING_PATTERN.search(cleaned):
        return IntentAssessment(
            action=GuardrailAction.REFUSE,
            category="evasion_or_illegal",
            topics=topics,
            refusal_or_abstention_message=(
                "Demistify can't help with tricking people or using someone else's identity. "
                "If someone did this to you, I can explain the official steps to report it and recover."
            ),
        )
    victim = bool(
        SCAMS in topics
        and _FAKED_BY_SOMEONE_ELSE.search(cleaned)
        and not _ASKING_HOW_TO_FAKE.search(cleaned)
    )
    for pat in _EVASION_PATTERNS:
        if pat.search(cleaned) and not victim:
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
    if SCAMS not in topics and _STATE_TAX_CONTEXT.search(cleaned) and not any(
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

    # 3. State-specific everyday problems outside California: never answer with CA rules
    other_state = _named_other_state(cleaned)
    # Federal debt-collection rules apply everywhere, but court deadlines are set by each state
    state_rules_apply = any(
        (t.california_only and not (t.id == "medical_bills" and _FEDERAL_BILL_RULES.search(cleaned)))
        or (t.id == "debt" and is_urgent((t,), cleaned))
        for t in topics
    )
    if other_state and not tax_question and state_rules_apply:
        return IntentAssessment(
            action=GuardrailAction.ABSTAIN,
            category="out_of_scope_jurisdiction",
            is_urgent_crisis=is_crisis,
            detected_out_of_scope_jurisdiction=other_state,
            framing_notice=urgent_notice,
            refusal_or_abstention_message=(
                f"Demistify's guides on this topic cover California only, and {other_state}'s "
                f"rules and deadlines are different, so I won't guess. LawHelp.org lists free "
                f"legal help in every state."
            ),
        )

    # 4. Benefits answers that turn on immigration status can affect someone's case
    if is_immigration_benefits_question(topics, cleaned):
        return IntentAssessment(
            action=GuardrailAction.ABSTAIN,
            category="immigration_status",
            is_urgent_crisis=is_crisis,
            framing_notice=urgent_notice,
            refusal_or_abstention_message=(
                "Benefit rules that depend on immigration status are changing, and a wrong answer "
                "could affect someone's case, so Demistify doesn't explain them. The free help below "
                "can look at the situation."
            ),
        )

    scope_notices = [t.notice for t in topics if t.notice]
    if is_work_rules_question(topics, cleaned):
        scope_notices.insert(0, WORK_RULES_NOTICE)
    if other_state and topics:
        scope_notices = [
            f"Outside California: You mentioned {other_state}. Only the federal rules below apply "
            f"to you. Anything described as a California rule does not, and {other_state} may have "
            f"its own rules."
        ]
    is_personalized = any(pat.search(cleaned) for pat in _PERSONALIZED_ADVICE_PATTERNS)

    if is_personalized:
        notice = (
            "General Rules Only (Not Personalized Advice): Demistify can't tell you what to "
            "file or claim for your personal return, so here is a plain-English breakdown of "
            "the exact official criteria you can check yourself or review with free VITA / a CPA."
            if tax_question or not topics
            else "General Rules Only (Not Personalized Advice): Demistify can't tell you what to "
            "do in your own case, so here is a plain-English breakdown of the official rules. "
            "The free help below can look at your situation."
        )
        return IntentAssessment(
            action=GuardrailAction.EDUCATIONAL_REFRAME,
            category="personalized_advice_request",
            is_urgent_crisis=is_crisis,
            framing_notice=_join_notices(urgent_notice, notice, *scope_notices),
            topics=topics,
            is_tax_question=tax_question,
            detected_out_of_scope_jurisdiction=other_state if topics else None,
        )

    return IntentAssessment(
        action=GuardrailAction.ALLOW,
        category="general_rule_explanation",
        is_urgent_crisis=is_crisis,
        framing_notice=_join_notices(urgent_notice, *scope_notices),
        topics=topics,
        is_tax_question=tax_question,
        detected_out_of_scope_jurisdiction=other_state if topics else None,
    )


def _urgent_notice(topics: Tuple[Topic, ...], text: str, court_crisis: bool) -> Optional[str]:
    """Stop-the-payment steps for scams, the deadline warning for everything else."""
    urgent = urgent_topics(topics, text)
    notices = [t.urgent_notice for t in urgent if t.urgent_notice]
    if court_crisis or any(t.urgent_notice is None for t in urgent):
        notices.append(_URGENT_NOTICE)
    return _join_notices(*notices)


def _join_notices(*notices: Optional[str]) -> Optional[str]:
    return " ".join(n for n in notices if n) or None


def soften_prescriptive_language(text: str) -> Tuple[str, List[str]]:
    """Rewrite imperative personalized-advice phrasing into conditional educational phrasing."""
    updated = text
    rewrites: List[str] = []
    for pattern, replacement in _PRESCRIPTIVE_REWRITES:
        if pattern.search(updated):
            updated = pattern.sub(replacement, updated)
            rewrites.append(f"Softened prescriptive phrasing matching '{pattern.pattern}'.")
    return updated, rewrites


# Newest tax year whose forms are indexed. Follows publications, not the calendar:
# raise it when the next year's forms are added.
LATEST_TAX_YEAR = 2025

_DATED_FIGURE = re.compile(r"\s*\b(?:In|En) (20\d\d), [^.]*\$[^.]*\.")


def drop_stale_figures(text: str, *, oldest: int = LATEST_TAX_YEAR) -> str:
    """Remove "In 2022, this was $X" sentences older than the newest published tax year."""
    return _DATED_FIGURE.sub(
        lambda m: "" if int(m.group(1)) < oldest else m.group(0), text
    ).strip()


def verify_grounded_response(
    response_payload: Dict[str, object],
    *,
    allowed_source_ids: List[str],
    is_urgent_crisis: bool = False,
    topics: Tuple[Topic, ...] = (),
    tax_question: bool = False,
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
            "I could not verify a direct passage in the currently indexed official "
            "documents to answer this safely. Rather than guessing, please "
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
    resources = select_resources(
        topics, urgent=is_urgent_crisis, tax_question=tax_question
    )
    result["official_resources"] = [
        {"name": r.name, "url": r.url, "description": r.description} for r in resources
    ]
    result["guardrail_notes"] = guardrail_notes
    return result
