"""Deterministic PII detection and redaction to keep personal data off the cloud."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cached_property
from typing import List, Optional, Tuple


@dataclass(frozen=True)
class PIIFinding:
    """Single detected PII occurrence (never stores raw value in logs)."""

    category: str
    placeholder: str
    high_risk: bool


@dataclass(frozen=True)
class PIIScanResult:
    """Result of scanning a user prompt for personal identifiers."""

    has_pii: bool
    has_high_risk_pii: bool
    findings: List[PIIFinding] = field(default_factory=list)
    redacted_text: str = ""
    blocked: bool = False
    user_warning: Optional[str] = None


# The browser runs the same rules first (public/assets/pii.js). Both copies are tested against
# test/pii_examples.json, and the tests check that the patterns are identical, so change them
# together and add an example.
_NORMALIZE = {
    **{c: "-" for c in (*range(0x2010, 0x2016), 0x2212, 0xFE58, 0xFE63, 0xFF0D)},
    **{c: " " for c in (0xA0, 0x1680, *range(0x2000, 0x200C), 0x202F, 0x205F, 0x2060, 0x3000, 0xFEFF)},
    **{c: chr(c - 0xFEE0) for c in range(0xFF10, 0xFF1A)},
    0x2018: "'",
    0x2019: "'",
}

_GAP = (
    r"(?:\s*(?:number|num|no|nos|card|cards|id|is|was|are|it|it's|its|the|my|a|ending|in|with|of|for|and"
    r"|n[uú]mero|es|era|son|mi|de|del|la|el|#|:|,|=|\(|\)|-|\.)){0,6}\s*"
)
_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?"
    r"|nov(?:ember)?|dec(?:ember)?|enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)"
)
_NOT_STREET = (
    r"(?!(?:days?|weeks?|months?|years?|hours?|minutes?|people|persons?|kids|children|percent|dollars?|bedrooms?|court"
    r"|business|calendar|on|in|at|to|the|a|an|my|our|of|for|from|and|or|down|up|per|blocks?|miles?|units?|notice|times?"
    r"|if|is|was|were|as|by|with)\b)"
)


@dataclass(frozen=True)
class _Rule:
    label: str
    placeholder: str
    high_risk: bool
    pattern: str
    unless: str = ""  # skip a match when the words just before it fit this
    case_sensitive: bool = False
    keep: int = 0  # 1 keeps the first group ("born on ") and replaces the rest

    @cached_property
    def regex(self) -> "re.Pattern[str]":
        return re.compile(self.pattern, re.ASCII | (0 if self.case_sensitive else re.IGNORECASE))

    def scrub(self, text: str) -> Tuple[str, int]:
        count = 0

        def replace(match: "re.Match[str]") -> str:
            nonlocal count
            before = match.string[max(0, match.start() - 40): match.start()]
            if self.unless and re.search(self.unless, before, re.ASCII | re.IGNORECASE):
                return match.group()
            count += 1
            return (match.group(1) if self.keep else "") + self.placeholder

        return self.regex.sub(replace, text), count


# Order matters: the most specific rules come first, so a labeled number is named correctly.
_PII_RULES: Tuple[_Rule, ...] = (
    _Rule(
        "Social Security / ITIN number", "[REDACTED_SSN]", True,
        pattern=(
            r"(?<![\d$])\d{3}\s*[-.\s]\s*\d{2}\s*[-.\s]\s*\d{4}(?!\d)"
        ),
    ),
    _Rule(
        "Social Security / ITIN number", "[REDACTED_SSN]", True,
        pattern=(
            r"\b(?:ssn|ss\s?#|ss\s+number|social(?:\s+security)?|(?:n[uú]mero\s+de\s+)?seguro\s+social"
            r"|itin)\b[^\d\n]{0,40}(?:\d[-.\s]{0,3}){8}\d(?![-.\s]?\d)"
        ),
    ),
    _Rule(
        "Social Security / ITIN number", "[REDACTED_SSN]", True,
        pattern=(
            r"(?<!\d)(?<!\d[-.\s])(?:\d[-.\s]{0,3}){8}\d(?![-.\s]?\d)[^\d\n]{0,20}\b(?:ssn|social"
            r"|seguro\s+social|itin)\b"
        ),
    ),
    _Rule(
        "EIN", "[REDACTED_EIN]", True,
        pattern=(
            r"\b(?:f?ein|employer\s+id(?:entification)?"
            r"|tax\s+id)\b[^\d\n]{0,30}(?:\d[-.\s]{0,3}){8}\d(?![-.\s]?\d)"
        ),
    ),
    _Rule(
        "EIN", "[REDACTED_EIN]", True,
        pattern=(
            r"(?<![\d-])\d{2}-\d{7}(?![\d-])"
        ),
        unless=(
            r"\b(?:case|docket|cause|index|file|matter|citation|complaint|claim|confirmation|reference|caso"
            r"|expediente|causa)\s*(?:number|num|no\.?|#|n[uú]mero|id)?\s*(?:is|was|es|[:#-])?\s*$"
        ),
    ),
    _Rule(
        "government ID number", "[REDACTED_ID]", True,
        pattern=(
            r"\bA[-#]?\s?\d{3}[-.\s]?\d{3}[-.\s]?\d{2,3}(?!\d)"
        ),
        case_sensitive=True,
    ),
    _Rule(
        "government ID number", "[REDACTED_ID]", True,
        pattern=(
            r"\b(?:alien(?:\s+registration)?|a-?number|uscis|green\s+card|n[uú]mero\s+de\s+extranjero)\b"
            + _GAP
            + r"[a-z]{0,3}[-\s]?\d(?:[-.\s]?\d){6,12}(?!\d)|\b(?:eac|wac|lin|src|nbc|msc|ioe|ysc)[-\s]?\d{10}\b"
        ),
    ),
    _Rule(
        "government ID number", "[REDACTED_ID]", True,
        pattern=(
            r"\b(?:driver'?s?\s+licen[sc]e|licen[sc]e|licencia(?:\s+de\s+(?:conducir|manejar))?|dl|passport"
            r"|pasaporte)\b"
            + _GAP
            + r"(?=[a-z\d]*\d{5})[a-z]{0,2}\d(?:[-\s]?\d){5,11}(?!\d)"
        ),
    ),
    _Rule(
        "bank or card number", "[REDACTED_ACCOUNT]", True,
        pattern=(
            r"\b(?:routing|account|acct|card|cuenta|tarjeta|ruta)\b"
            + _GAP
            + r"(?!(?:19|20)\d{2}[-.\s]+(?:19|20)\d{2}(?![-.\s]?\d))\d(?:[-.\s]{0,3}\d){7,18}(?!\d)"
        ),
    ),
    _Rule(
        "bank or card number", "[REDACTED_ACCOUNT]", True,
        pattern=(
            r"(?<!\d)(?!20\d{2}[-.\s]+20\d{2})(?:\d{4}[-.\s]{0,3}){3}\d{4}(?!\d)"
            r"|(?<!\d)3[47]\d{2}[-.\s]?\d{6}[-.\s]?\d{5}(?!\d)|\b9\d{7}[a-z](?:\d{5})?\b"
        ),
    ),
    _Rule(
        "email address", "[REDACTED_EMAIL]", False,
        pattern=(
            r"\b[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}\b"
        ),
    ),
    _Rule(
        "phone number", "[REDACTED_PHONE]", False,
        pattern=(
            r"(?<![\d$])(?:\+?1[-.\s]{0,3})?\(?\d{3}\)?[-.\s]{0,3}\d{3}[-.\s]{0,3}\d{4}(?!\d)"
        ),
    ),
    _Rule(
        "birth date", "[REDACTED_DATE]", False,
        pattern=(
            r"(\b(?:born|birth\s?date|date\s+of\s+birth|dob|birthday|nac[ií][oó]?|nacid[oa]"
            r"|nacimiento)(?![a-z])[^\d\n]{0,20}?)(?:\d{1,2}[-/.]\d{1,2}(?:[-/.]\d{2}(?!\d))?|"
            + _MONTH
            + r"\.?\s+\d{1,2}(?:st|nd|rd|th)?\b|\d{1,2}(?:\s+de)?\s+"
            + _MONTH
            + r"\b)"
        ),
        keep=1,
    ),
    _Rule(
        "street address", "[REDACTED_ADDRESS]", False,
        pattern=(
            r"(?<![\d$,.#-])\b\d{1,6}\s+(?:[nsew]\.?\s+|(?:north|south|east|west)\s+)?(?:"
            + _NOT_STREET
            + r"[a-z0-9'.-]+\s+){1,3}(?:street|st|avenue|ave|boulevard|blvd|road|rd|lane|ln|drive|dr|parkway"
            r"|pkwy|highway|hwy|terrace)\b\.?(?:,?\s*(?:apt|apartment|unit|suite|ste"
            r"|#)\.?\s*#?\s*[a-z]?\d*[a-z]?\b)?|\b(?:calle"
            r"|avenida)\s+(?:[a-z\u00e1-\u00fa]+\s+){1,3}#?\d{1,6}\b"
        ),
    ),
    _Rule(
        "street address", "[REDACTED_ADDRESS]", False,
        pattern=(
            r"(?<![\d$,.#-])\b\d{1,6}\s+(?:[NSEW]\.?\s+)?(?:(?!(?:Days?|Weeks?|Months?|Years?|Hours?"
            r"|Business|Calendar|Court|Small|People|In|On|To|The|My|A|Of|For|By"
            r"|At)\b)[A-Z][A-Za-z'.-]*\s+){1,3}(?:Court|Ct|Circle|Cir|Way|Place|Pl|Loop|Trail|Plaza"
            r"|Alley)\b\.?(?:,?\s*(?:Apt|Unit|Suite|Ste|#)\.?\s*#?\s*[A-Za-z]?\d*[A-Za-z]?\b)?"
        ),
        case_sensitive=True,
    ),
)


def scan_and_scrub_pii(text: str, *, mode: str = "block") -> PIIScanResult:
    """Scan text for PII and either block high-risk identifiers or scrub them.

    Args:
        text: User-supplied prompt text.
        mode:
            - "block": Rejects requests containing high-risk identifiers (SSN, ITIN,
              EIN, bank/card, passport, license and immigration numbers) while scrubbing
              lower-risk PII (email, phone, birth date, street address).
            - "redact": Scrubs all detected PII in-place and returns the safe text.
    """
    if mode not in ("block", "redact"):
        raise ValueError(f"Unsupported PII mode '{mode}'. Expected 'block' or 'redact'.")

    if not text or not text.strip():
        return PIIScanResult(
            has_pii=False,
            has_high_risk_pii=False,
            findings=[],
            redacted_text=text,
            blocked=False,
            user_warning=None,
        )

    redacted = text.translate(_NORMALIZE)
    findings: List[PIIFinding] = []

    for rule in _PII_RULES:
        redacted, count = rule.scrub(redacted)
        findings.extend([PIIFinding(rule.label, rule.placeholder, rule.high_risk)] * count)

    has_pii = bool(findings)
    if not has_pii:
        redacted = text  # leave an ordinary question exactly as typed
    has_high_risk = any(f.high_risk for f in findings)
    blocked = mode == "block" and has_high_risk

    warning: Optional[str] = None
    if blocked:
        warning = (
            "For your privacy and security, Demistify stopped this question before it "
            "reached the cloud because it looks like it contains sensitive personal numbers "
            "(such as an SSN, ITIN, EIN, account, license, or passport number). Remove those numbers and ask "
            "about the general rule instead — your details should stay on your own device."
        )
    elif has_pii:
        warning = (
            "Personal details such as a phone number or address were automatically removed before looking up "
            "the official rules so your private information stays off our servers."
        )

    return PIIScanResult(
        has_pii=has_pii,
        has_high_risk_pii=has_high_risk,
        findings=findings,
        redacted_text=redacted,
        blocked=blocked,
        user_warning=warning,
    )
