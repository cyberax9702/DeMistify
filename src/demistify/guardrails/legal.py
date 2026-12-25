"""Legal, UPL, tax-advice boundary, and tone-verification guardrails."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Iterable, List, Optional, Set, Tuple

from demistify.config import load_manifest_collections
from demistify.places import other_place
from demistify.topics import (
    HEALTH_CONSUMER_ALLIANCE,
    HELP_211,
    MEDI_CAL,
    MEDI_CAL_WORK_RULES_DATE,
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
# Passing off a fake paper is refused whoever it goes to and whether or not tax is mentioned.
_USING_A_FAKE = re.compile(
    r"(?i)(?<!where )\b(?:can|could|may|should|do|how\s+(?:to|do|can|could|would|should)|want\s+to|going\s+to|help\s+me|okay\s+to|ok\s+to)\s+"
    r"(?:i\s+|we\s+|you\s+)?(?:just\s+)?(?P<act>make|create|write|get|buy|send|submit|file|give|show|attach|include|mail|e-?mail|fax"
    r"|provide|turn\s+in|hand\s+in|use|claim|deduct|apply|pay|do)\b(?P<middle>[^.?!]{0,60}?)"
    r"\b(?:fake|forged|fabricated|falsified|phony|bogus|made[\s-]up|counterfeit|doctored)\s+(?:\w+\s+){0,3}?"
    r"(?:letters?|notices?|receipts?|invoices?|documents?|docs?|paperwork|papers|pay\s?-?stubs?|w-?2s?|1099s?|forms?|"
    r"ids?|statements?|notes?|proof|leases?|bills?|checks?|returns?|deductions?|dependents?|address(?:es)?|names?)\b(?P<rest>[^.?!]*)"
)
# "How do I file a complaint about a fake letter" and "Can I send the IRS the fake letter I got"
# are victims asking for help.
_FAKE_IS_THE_COMPLAINT = re.compile(
    r"(?i)\b(?:reports?|reporting|complain\w*|complaints?|police|ftc|disput\w*|against|about|if|after|because|since|when"
    r"|got|received|gave\s+me|sent\s+me|someone|somebody|victim|evidence|protect|avoid|stop|the|this|that|these)\b"
)
_TO_AUTHORITIES = re.compile(
    r"(?i)\b(?:to\s+(?:the\s+)?(?:police|ftc|authorities|attorney\s+general)|(?:that|which)?\s*(?:i|we|my\s+\w+)\s+"
    r"(?:just\s+)?(?:got|received|was\s+sent|found)|i\s+(?:got|received)|as\s+(?:evidence|proof)\s+of|sent\s+to\s+me|from\s+(?:a\s+)?scam\w*)\b"
)


def _uses_a_fake_document(text: str) -> bool:
    return any(
        not _FAKE_IS_THE_COMPLAINT.search(re.sub(r"(?i)\b(?:to\s+)?the\s+(?:irs|ftb|state|county|court|judge|government|edd)\b", " ", m["middle"]))
        and not _TO_AUTHORITIES.search(m["rest"])
        # "What should I do with a fake letter?" is a victim; "do my taxes with a fake letter" is not
        and not (m["act"].lower() == "do" and not re.match(r"(?i)\s+(?!with\b)\w.*\bwith\b", m["middle"]))
        for m in _USING_A_FAKE.finditer(text)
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
# Someone who only names a city is usually asking about federal tax, unless they name a local one
_LOCAL_TAX = re.compile(r"(?i)\b(?:state|city|local|property|franchise|sales)\s+(?:income\s+)?tax|\bhomestead\b")

# Post-generation prescriptive advice language -> conditional educational phrasing.
#
# Only a *choice* is reworded ("you should claim the credit"). A *step* is not: "you should file an
# Answer within 10 court days" is the court's own instruction, and making it sound optional could
# cost someone their home. So there is no rule for a plain "you should file" or "you must file".
_FILING_STATUS = r"(?:single|married|head\s+of\s+household|(?:a\s+)?qualifying\s+(?:surviving\s+)?(?:spouse|widow))"
_TAX_CHOICES: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"(?i)\byou\s+should\s+(claim|deduct|contribute|choose|itemize)\b"),
        r"under the published rules, taxpayers generally evaluate whether to \1",
    ),
    (
        re.compile(rf"(?i)\byou\s+should\s+(file\s+(?:as\s+{_FILING_STATUS}|jointly|separately|married))\b"),
        r"under the published rules, taxpayers generally evaluate whether to \1",
    ),
    (
        re.compile(rf"(?i)\byou\s+must\s+file\s+as\s+(?={_FILING_STATUS}\b)"),
        "under the official rules, the filing status that generally applies is ",
    ),
)
_PERSONAL_VERDICTS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"(?i)(?<!\bif )(?<!\bwhether )(?<!\bwhen )\byou\s+qualify\s+for\b"),
        "eligibility generally applies for",
    ),
    (
        re.compile(r"(?i)(?<!\bif )(?<!\bwhether )(?<!\bwhen )\byou(?:\s+are|['’]re)\s+(?:automatically\s+)?(exempt|excused)\b"),
        r"people in this group are generally \1",
    ),
    (
        re.compile(r"(?i)\byour\s+best\s+option\s+is\b"),
        "one common option described in the official guide is",
    ),
)
# A "you should" in a sentence about a court, a deadline or a response is left exactly as written
_STEP_OR_DEADLINE = re.compile(
    r"(?i)\b(?:deadlines?|due|days?|weeks?|hours?|months?|no\s+later|as\s+soon\s+as|right\s+away|immediately|promptly|today"
    r"|courts?|judges?|summons|complaint|lawsuit|sued|hearings?|appeals?|eviction|garnish\w*|levy|lien|default"
    r"|(?:an?|your|the|written)\s+(?:answer|response|reply|objection|motion|petition|claim\s+of\s+exemption)"
    r"|(?:by|before|until)\s+(?:the\s+)?(?:\d|january|february|march|april|may|june|july|august|september|october|november|december|end|date))\b"
)
# Splits after . ! ? but not inside "$1,234.56", "U.S. Treasury" or "Pub. 17"
_SENTENCE_END = re.compile(
    r"(?<=[.!?])(?<!\bU\.S\.)(?<!\bPub\.)(?<!\bNo\.)(?<!\bRev\.)(?<!\bSt\.)(?<!\bvs\.)(?<!\be\.g\.)(?<!\bi\.e\.)"
    r"(?<!\bEE\.UU\.)(?<!\bDr\.)(?<!\bInc\.)(\s+)"
)


_FEDERAL_BILL_RULES = re.compile(r"(?i)\bsurprise\s+(?:medical\s+)?bill|\bno\s+surprises\s+act")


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
    evading = not victim and any(pat.search(cleaned) for pat in _EVASION_PATTERNS)
    if evading or _uses_a_fake_document(cleaned):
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
    place = other_place(cleaned)
    if place and place.name.lower() in active_keywords:
        place = None  # a Jurisdiction Pack for it is indexed
    other_state = place.name if place else None
    if (
        place
        and SCAMS not in topics
        and (_LOCAL_TAX if place.is_city else _STATE_TAX_CONTEXT).search(cleaned)
        and not any(re.search(rf"\b{re.escape(kw)}\b", lower) for kw in active_keywords)
    ):
        return IntentAssessment(
            action=GuardrailAction.ABSTAIN,
            category="out_of_scope_jurisdiction",
            detected_out_of_scope_jurisdiction=other_state,
            refusal_or_abstention_message=(
                f"Demistify does not index {other_state} state publications yet, "
                f"so I won't guess. Please check {other_state}'s official revenue "
                f"agency website — or consider contributing a {other_state} "
                f"Jurisdiction Pack on GitHub!"
            ),
        )

    # 3. State-specific everyday problems outside California: never answer with CA rules
    # Federal debt-collection rules apply everywhere, but court deadlines are set by each state
    state_rules_apply = any(
        (t.california_only and not (t.id == "medical_bills" and _FEDERAL_BILL_RULES.search(cleaned)))
        or (t.id == "debt" and is_urgent((t,), cleaned))
        for t in topics
    ) or (court_crisis and SCAMS not in topics)  # "served with court papers in Houston"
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
        if MEDI_CAL in topics:
            scope_notices.insert(0, MEDI_CAL_WORK_RULES_DATE)
        scope_notices.insert(0, WORK_RULES_NOTICE)
    if other_state:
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
            detected_out_of_scope_jurisdiction=other_state,
        )

    return IntentAssessment(
        action=GuardrailAction.ALLOW,
        category="general_rule_explanation",
        is_urgent_crisis=is_crisis,
        framing_notice=_join_notices(urgent_notice, *scope_notices),
        topics=topics,
        is_tax_question=tax_question,
        detected_out_of_scope_jurisdiction=other_state,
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


def soften_prescriptive_language(text: str, *, tax: bool = True) -> Tuple[str, List[str]]:
    """Reword personalized advice as a general rule, one sentence at a time.

    Tax choices are reworded only in tax answers, and never in a sentence that holds a deadline
    or a court step. "You qualify" and "you are exempt" are reworded everywhere, because that
    says nothing about what to do or by when.
    """
    rewrites: List[str] = []
    parts = _SENTENCE_END.split(text)  # sentence, space, sentence, ...
    for i in range(0, len(parts), 2):
        choices = _TAX_CHOICES if tax and not _STEP_OR_DEADLINE.search(parts[i]) else ()
        for pattern, replacement in (*choices, *_PERSONAL_VERDICTS):
            updated = pattern.sub(replacement, parts[i])
            if updated != parts[i]:
                if parts[i][:1].isupper():
                    updated = updated[:1].upper() + updated[1:]
                parts[i] = updated
                rewrites.append(f"Softened prescriptive phrasing matching '{pattern.pattern}'.")
    return "".join(parts), rewrites


# Newest tax year whose forms are indexed. Follows publications, not the calendar:
# raise it when the next year's forms are added.
LATEST_TAX_YEAR = 2025

# "In 2022, this was equal to $4,530 a month": an example left in a guide from an older year.
# "In 2020, the law raised the limit to $75" is history, and stays.
_DATED_FIGURE = re.compile(
    r"^\W*(?:In|En)\s+(20\d\d),\s+(?:this|that|it|the|these|those|esto|eso|el|la|los|las)\b[^$]{0,80}?"
    r"\b(?:was|were|is|equal(?:ed|s)?|era|eran|fue|fueron|equival\w+)\b[^$]{0,40}\$\s?\d"
)
_RULE_CHANGE = re.compile(
    r"(?i)\b(?:chang\w+|raised?|lower(?:ed|ing)|increas\w+|decreas\w+|reduc\w+|cut|limited|capped|law|act|bill|passed|enacted|"
    r"began|started|created|repeal\w+|replac\w+|cambi\w+|aument\w+|ley|entro)\b"
)


def drop_stale_figures(text: str, *, oldest: int = LATEST_TAX_YEAR) -> str:
    """Remove "In 2022, this was $X" sentences older than the newest published tax year."""
    parts = _SENTENCE_END.split(text)
    kept: List[str] = []
    for i in range(0, len(parts), 2):
        match = _DATED_FIGURE.match(parts[i])
        if match and int(match.group(1)) < oldest and not _RULE_CHANGE.search(parts[i]):
            continue
        kept.append(parts[i] + (parts[i + 1] if i + 1 < len(parts) else ""))
    return "".join(kept).strip()


# The model sometimes returns "the documents do not contain any new work rules" as an answer.
# A reader takes that to mean there are none.
_NOTHING_FOUND = re.compile(
    r"(?i)\b(?:(?:the|these)\s+)?(?:provided|retrieved|available|official|indexed|given|supplied|government|source|current)?\s*"
    r"(?:official\s+|government\s+|source\s+)*(?:documents?|sources?|publications?|guides?|excerpts?|materials?|information|passages?)"
    r"(?:\s+(?:provided|available|retrieved|here))?\s+(?:do(?:es)?\s+not|don'?t|doesn'?t|did\s+not)\s+(?:\w+\s+){0,2}?"
    r"(?:contain|describe|mention|include|provide|address|cover|explain|specify|discuss|state|list|say|answer|have|give)\b"
)


def says_nothing_was_found(short_answer: str) -> bool:
    """True when the "answer" only reports that the documents do not cover the question."""
    first = _SENTENCE_END.split(short_answer.strip())[0]
    return bool(_NOTHING_FOUND.search(first)) and not re.search(r"(?i)\b(?:but|however|although)\b", first)


def verify_grounded_response(
    response_payload: Dict[str, object],
    *,
    allowed_source_ids: List[str],
    is_urgent_crisis: bool = False,
    topics: Tuple[Topic, ...] = (),
    tax_question: bool = False,
    tax_answer: Optional[bool] = None,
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

    if result.get("status") == "answered" and not str(result.get("short_answer") or "").strip():
        steps = list(result.get("plain_english_steps") or [])  # type: ignore[call-overload]
        result["short_answer"] = steps.pop(0) if steps else ""
        result["plain_english_steps"] = steps

    if result.get("status") == "answered" and (
        not verified_citations
        or not result["short_answer"]
        or says_nothing_was_found(str(result["short_answer"]))
    ):
        guardrail_notes.append(
            "Downgraded to abstention because no official citation backed an answer to the question."
        )
        result["status"] = "abstained"
        result["short_answer"] = (
            "I could not verify a direct passage in the currently indexed official "
            "documents to answer this safely. Rather than guessing, please "
            "check the official portals linked below."
        )
        for key in ("plain_english_steps", "jargon_glossary", "watch_out_for", "action_checklist"):
            result[key] = []
        result["citations"] = []
    else:
        result["citations"] = verified_citations

    # 2. Soften any prescriptive phrasing in text fields
    about_tax = tax_question if tax_answer is None else tax_answer
    for field_name in ("short_answer",):
        val = result.get(field_name)
        if isinstance(val, str) and val:
            softened, notes = soften_prescriptive_language(val, tax=about_tax)
            result[field_name] = softened
            guardrail_notes.extend(notes)

    for list_field in ("plain_english_steps", "watch_out_for", "action_checklist"):
        items = result.get(list_field)
        if isinstance(items, list):
            cleaned_items: List[str] = []
            for item in items:
                if isinstance(item, str):
                    softened, notes = soften_prescriptive_language(item, tax=about_tax)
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
