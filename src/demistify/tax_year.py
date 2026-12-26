"""Which tax year's federal documents answer a question."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, List, Optional, Tuple

from demistify.guardrails.legal import LATEST_TAX_YEAR

DEFAULT_TAX_YEAR = 2026  # the year people file for in early 2027
WINDOW = 4
PRIOR_YEARS_URL = "https://www.irs.gov/prior-year-forms-and-instructions"

_YEAR = r"20[0-3]\d"
# One year, or several joined: "2024 and 2025", "2023 vs. 2024", "2023-2024"
_YEARS = re.compile(
    rf"(?<![$,.\d/])\b{_YEAR}\b(?:(?:\s*(?:,|-|–|&|and|or|vs\.?|versus|to|through)\s*)+{_YEAR}\b)*(?![,.]\d)(?!\s*/)"
)
_FILING_IN = re.compile(r"\bfil(?:e|ing)\s+(?:my\s+taxes\s+|a\s+return\s+)?in\s+(20[0-3]\d)\b", re.I)

_TAX_NOUN = (
    r"(?:tax(?:es|able)?|returns?|deductions?|credits?|limits?|brackets?|rates?|refunds?|iras?|roth|401\s?\(?k\)?|hsas?|"
    r"w-?2s?|1099(?:-?\w+)?|1040(?:-?\w+)?|540|forms?|filing|agi|magi|mileage|exemptions?|allowances?|thresholds?|"
    r"contributions?|withholding|eitc|eic|caleitc|booklets?|instructions?|pub(?:lication)?|irs|ftb|federal|california|"
    r"standard|child|earned|tables?|income|rules?|amounts?|maximum|dates?)"
)
# Right after or right before the year, these make it a tax year
_TAX_AFTER = re.compile(rf"(?i)^(?:'s|’s)?\s+(?:\w+\s+)?{_TAX_NOUN}\b")
_TAX_BEFORE = re.compile(rf"(?i)\b(?:tax\s+years?|{_TAX_NOUN})\s+(?:of\s+)?$")
_PREPOSITION = re.compile(r"(?i)\b(?:for|in|during|between|from|on\s+(?:my|our|the|a)|my|our|the|of|filing|filed|file|as\s+of|back\s+in|by)\s+(?:the\s+)?(?:tax\s+)?(?:year\s+)?$")
# "I earned 2000 from babysitting", "over 2010 miles"
_AMOUNT_BEFORE = re.compile(
    r"(?i)(?:\$|\b(?:earned|earn|made|make|paid|pay|owe|owed|got|get|received|spent|spend|won|lost|saved|sold\s+for|over|under|about|around|"
    r"almost|nearly|than|least|most|only|just|exactly|of|worth|cost|costs|was|is|have|had|with|another|extra|total(?:ing)?))\s+$"
)
_AMOUNT_AFTER = re.compile(
    r"(?i)^\s*(?:dollars?|bucks|usd|miles?|hours?|people|square|sq|percent|%|kids|shares?|units?|"
    r"(?:a|per|each|every)\s+(?:month|week|year|day)|(?:from|in)\s+(?:cash|tips|babysitting|interest|side|wages|income|rent|gigs?|uber|doordash|sales?))\b"
)
# A date in someone's life is not the tax year they are asking about
_LIFE_EVENT = re.compile(
    r"(?i)\b(?:born|birth(?:day|date)?|bought|purchased|buying|since|married|wed|divorced|separated|widowed|moved|"
    r"died|passed\s+away|death|adopted|immigrated|came|arrived|graduated|hired|retired|started|opened|built|inherited|founded|formed|"
    r"turned|diagnosed|evicted|fired|laid\s+off|released)\b"
    r"(?P<between>[^.?!;]{0,45})$"
)
_NEW_CLAUSE = re.compile(rf"(?i)\b(?:what|how|can|do|does|did|is|are|should|which|when|who|{_TAX_NOUN})\b")


@dataclass(frozen=True)
class YearPlan:
    years: Tuple[int, ...]  # years to search; empty when we hold none of what was asked
    notice: str
    fallback: Optional[int] = None  # try this year if the first search finds nothing


def _is_tax_year(before: str, after: str) -> bool:
    if re.search(r"(?i)\btax\s+years?\s+$", before):
        return True
    if _AMOUNT_AFTER.match(after):
        return False
    event = _LIFE_EVENT.search(before)
    if event and not _NEW_CLAUSE.search(event["between"]):
        return False
    if _TAX_AFTER.match(after):
        return True
    if _AMOUNT_BEFORE.search(before) and not re.search(r"(?i)\b(?:limit|rate|amount|deduction|credit|maximum)\s+(?:was|is|of)\s+$", before):
        return False
    return bool(_PREPOSITION.search(before) or _TAX_BEFORE.search(before))


def split_years(question: str) -> Tuple[Tuple[int, ...], Tuple[int, ...]]:
    """Return (tax years asked about, other years mentioned)."""
    text = _FILING_IN.sub(lambda m: f"for tax year {int(m.group(1)) - 1}", question)
    asked: List[int] = []
    other: List[int] = []
    for match in _YEARS.finditer(text):
        years = [int(y) for y in re.findall(_YEAR, match.group())]
        target = asked if _is_tax_year(text[: match.start()], text[match.end():]) else other
        target.extend(years)
    return tuple(sorted(set(asked))), tuple(sorted(set(other) - set(asked)))


def years_in(question: str) -> Tuple[int, ...]:
    return split_years(question)[0]


def _listed(years: Iterable[int]) -> str:
    return " and ".join(map(str, years))


def not_used_notice(years: Iterable[int], used: int = LATEST_TAX_YEAR) -> str:
    """Say so whenever a year someone wrote did not decide which documents were searched."""
    return (
        f"You mentioned {_listed(years)}, but not clearly as a tax year, so federal tax figures here are "
        f"for {used}. To ask about another year, write \"tax year\" before it."
    )


def plan_years(question: str, available: Iterable[int]) -> YearPlan:
    have = set(available)
    asked, other = split_years(question)
    if not asked:
        if other:
            return YearPlan((LATEST_TAX_YEAR,), not_used_notice(other))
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
    notice = "This answer uses federal documents for tax year " + _listed(found) + "."
    missing = [y for y in asked if y not in found]
    if missing:
        notice += " It does not hold " + ", ".join(map(str, missing)) + "."
    newer = max(found) > LATEST_TAX_YEAR
    return YearPlan(found, notice, LATEST_TAX_YEAR if newer else None)


def california_notice(cited: Iterable[int], asked: Iterable[int] = ()) -> str:
    """Name the years of the California documents an answer cites, and any year asked about that has none."""
    cited = list(cited)
    missing = [y for y in asked if y not in cited]
    notice = f"The California documents used here are for tax year {_listed(cited)}."
    if missing:
        notice += f" None is for {_listed(missing)}, so don't use these figures for {'that year' if len(missing) == 1 else 'those years'}."
    return notice


def california_plan(question: str, held: Iterable[int]) -> Optional[YearPlan]:
    """The years to answer from when only California's tax documents are searched.

    None when no year was asked about. Each California document has its year in sources.json, and
    only a few are for 2026, so a question about 2026 that they don't cover falls back to 2025.
    """
    asked = split_years(question)[0]
    if not asked:
        return None
    held = sorted(set(held))
    found = tuple(y for y in asked if y in held)
    if not found:
        return YearPlan((), (
            f"Demistify holds California tax documents for {_listed(held)} only, "
            f"so it can't answer for {_listed(asked)}."
        ))
    missing = [y for y in asked if y not in found]
    return YearPlan(
        found,
        f"This answer uses California documents for tax year {_listed(found)}."
        + (f" Demistify does not hold {_listed(missing)}." if missing else ""),
        None if LATEST_TAX_YEAR in found else LATEST_TAX_YEAR,
    )


def search_filter(years: Iterable[int]) -> str:
    """Documents for these years, plus those not tied to any year (tax_year 0)."""
    return " OR ".join(f"tax_year = {y}" for y in (0, *years))


def year_instruction(years: Iterable[int]) -> str:
    return (
        f"\nThe person is asking about tax year {_listed(years)}. Quote figures for that tax year only "
        "and name the year next to each figure.\n"
    )
