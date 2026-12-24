"""Which tax year's federal documents answer a question."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Optional, Tuple

from demistify.guardrails.legal import LATEST_TAX_YEAR

DEFAULT_TAX_YEAR = 2026  # the year people file for in early 2027
WINDOW = 4
PRIOR_YEARS_URL = "https://www.irs.gov/prior-year-forms-and-instructions"

_YEAR = re.compile(r"(?<![$,.\d])\b(20[0-3]\d)\b(?![,.]\d)")
_FILING_IN = re.compile(r"\bfil(?:e|ing)\s+(?:my\s+taxes\s+|a\s+return\s+)?in\s+(20[0-3]\d)\b", re.I)


@dataclass(frozen=True)
class YearPlan:
    years: Tuple[int, ...]  # years to search; empty when we hold none of what was asked
    notice: str
    fallback: Optional[int] = None  # try this year if the first search finds nothing


def years_in(question: str) -> Tuple[int, ...]:
    text = _FILING_IN.sub(lambda m: str(int(m.group(1)) - 1), question)
    return tuple(sorted({int(y) for y in _YEAR.findall(text)}))


def plan_years(question: str, available: Iterable[int]) -> YearPlan:
    have = set(available)
    asked = years_in(question)
    if not asked:
        notice = ""
        if DEFAULT_TAX_YEAR > LATEST_TAX_YEAR:
            notice = (
                f"The {DEFAULT_TAX_YEAR} forms are not all published yet, so this answer uses "
                f"the {LATEST_TAX_YEAR} forms. Name a year in your question to use a different one."
            )
        return YearPlan((LATEST_TAX_YEAR,), notice)

    oldest = DEFAULT_TAX_YEAR - WINDOW + 1
    found = tuple(y for y in asked if y in have and y >= oldest)
    if not found:
        listed = ", ".join(str(y) for y in asked)
        return YearPlan((), f"Demistify does not hold federal forms for tax year {listed}.")
    notice = "This answer uses federal documents for tax year " + " and ".join(map(str, found)) + "."
    missing = [y for y in asked if y not in found]
    if missing:
        notice += " It does not hold " + ", ".join(map(str, missing)) + "."
    newer = max(found) > LATEST_TAX_YEAR
    return YearPlan(found, notice, LATEST_TAX_YEAR if newer else None)


def search_filter(years: Iterable[int]) -> str:
    """Documents for these years, plus those not tied to any year (tax_year 0)."""
    return " OR ".join(f"tax_year = {y}" for y in (0, *years))


def year_instruction(years: Iterable[int]) -> str:
    named = " and ".join(map(str, years))
    return (
        f"\nThe person is asking about tax year {named}. Quote figures for that tax year only "
        "and name the year next to each figure.\n"
    )
