"""Deterministic PII detection and redaction to keep personal data off the cloud."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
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


# Ordered from most specific to broadest so overlapping patterns don't double-match.
_PII_RULES: Tuple[Tuple[str, str, bool, re.Pattern[str]], ...] = (
    (
        "ssn_or_itin",
        "[REDACTED_SSN]",
        True,
        re.compile(r"\b(?!000|666|9\d{2})\d{3}[-\s]\d{2}[-\s]\d{4}\b|\b9\d{2}[-\s]\d{2}[-\s]\d{4}\b"),
    ),
    (
        "ssn_labeled_compact",
        "[REDACTED_SSN]",
        True,
        re.compile(r"(?i)\b(?:ssn|social(?:\s+security)?(?:\s+number)?|(?:n[uú]mero\s+de\s+)?seguro\s+social|itin)\s*(?:is|was|es|[:#-])?\s*\d{9}\b"),
    ),
    (
        "ein",
        "[REDACTED_EIN]",
        True,
        re.compile(r"\b\d{2}-\d{7}\b"),
    ),
    (
        "bank_or_card_number",
        "[REDACTED_ACCOUNT]",
        True,
        re.compile(
            r"(?i)\b(?:routing|account|acct|card|cuenta|tarjeta|ruta)\s*(?:number|num|no\.?|#)?\s*(?:is|was|es|[:#-])?\s*\d[\d\s-]{6,18}\d\b"
            r"|\b(?:\d{4}[-\s]?){3}\d{4}\b"
            r"|\b3[47]\d{2}[-\s]?\d{6}[-\s]?\d{5}\b"  # 15-digit cards
            r"|\b9\d{7}[a-z](?:\d{5})?\b"  # Medi-Cal card (BIC) and client numbers
        ),
    ),
    (
        "email",
        "[REDACTED_EMAIL]",
        False,
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    ),
    (
        "phone",
        "[REDACTED_PHONE]",
        False,
        re.compile(r"(?<!\d)(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}(?!\d)"),
    ),
)


def scan_and_scrub_pii(text: str, *, mode: str = "block") -> PIIScanResult:
    """Scan text for PII and either block high-risk identifiers or scrub them.

    Args:
        text: User-supplied prompt text.
        mode:
            - "block": Rejects requests containing high-risk identifiers (SSN, ITIN,
              EIN, bank/card numbers) while scrubbing lower-risk PII (email/phone).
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

    redacted = text
    findings: List[PIIFinding] = []

    for category, placeholder, high_risk, pattern in _PII_RULES:
        matches = list(pattern.finditer(redacted))
        if matches:
            for _ in matches:
                findings.append(
                    PIIFinding(
                        category=category,
                        placeholder=placeholder,
                        high_risk=high_risk,
                    )
                )
            redacted = pattern.sub(placeholder, redacted)

    has_pii = bool(findings)
    has_high_risk = any(f.high_risk for f in findings)
    blocked = mode == "block" and has_high_risk

    warning: Optional[str] = None
    if blocked:
        warning = (
            "For your privacy and security, Demistify stopped this question before it "
            "reached the cloud because it looks like it contains sensitive personal numbers "
            "(such as an SSN, ITIN, EIN, or account number). Remove those numbers and ask "
            "about the general rule instead — your details should stay on your own device."
        )
    elif has_pii:
        warning = (
            "Personal contact details were automatically removed before looking up "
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
