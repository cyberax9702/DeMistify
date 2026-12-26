"""Work out whether a question is about somewhere other than California.

Housing, benefits and court rules differ by state, so an answer built from California guides
is wrong for someone in Houston. People rarely write "in Texas": they write "Dallas TX", "NYC"
or "florida unemployment denied". They also mention states they are not in ("I moved from
Texas", "my landlord lives in Nevada"), and share names with states ("my landlord Virginia").
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, Iterable, Optional, Tuple

US_STATES: Tuple[str, ...] = (
    "Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado", "Connecticut",
    "Delaware", "Florida", "Georgia", "Hawaii", "Idaho", "Illinois", "Indiana", "Iowa",
    "Kansas", "Kentucky", "Louisiana", "Maine", "Maryland", "Massachusetts", "Michigan",
    "Minnesota", "Mississippi", "Missouri", "Montana", "Nebraska", "Nevada", "New Hampshire",
    "New Jersey", "New Mexico", "New York", "North Carolina", "North Dakota", "Ohio",
    "Oklahoma", "Oregon", "Pennsylvania", "Rhode Island", "South Carolina", "South Dakota",
    "Tennessee", "Texas", "Utah", "Vermont", "Virginia", "Washington", "West Virginia",
    "Wisconsin", "Wyoming",
)
_TERRITORIES = {
    "puerto rico": "Puerto Rico", "guam": "Guam", "american samoa": "American Samoa",
    "u.s. virgin islands": "the U.S. Virgin Islands", "us virgin islands": "the U.S. Virgin Islands",
    "virgin islands": "the U.S. Virgin Islands", "islas virgenes": "the U.S. Virgin Islands",
    "northern mariana islands": "the Northern Mariana Islands",
    "district of columbia": "Washington, D.C.", "distrito de columbia": "Washington, D.C.",
    "washington dc": "Washington, D.C.", "washington, dc": "Washington, D.C.",
    "washington d.c.": "Washington, D.C.", "washington, d.c.": "Washington, D.C.",
}
_SPANISH_NAMES = {
    "tejas": "Texas", "nueva york": "New York", "nueva jersey": "New Jersey",
    "nuevo mexico": "New Mexico", "nueva hampshire": "New Hampshire", "luisiana": "Louisiana",
    "misisipi": "Mississippi", "misuri": "Missouri", "oregon": "Oregon", "pensilvania": "Pennsylvania",
    "carolina del norte": "North Carolina", "carolina del sur": "South Carolina",
    "dakota del norte": "North Dakota", "dakota del sur": "South Dakota",
    "virginia occidental": "West Virginia", "filadelfia": "Pennsylvania",
}
# Large cities, except those that share a name with a place in California (Newark, Mesa, Ontario)
_CITIES = {
    "new york city": "New York", "nyc": "New York", "brooklyn": "New York", "the bronx": "New York",
    "staten island": "New York", "houston": "Texas", "san antonio": "Texas", "fort worth": "Texas",
    "el paso": "Texas", "chicago": "Illinois", "philadelphia": "Pennsylvania", "philly": "Pennsylvania",
    "pittsburgh": "Pennsylvania", "tucson": "Arizona", "seattle": "Washington", "tacoma": "Washington",
    "spokane": "Washington", "boston": "Massachusetts", "nashville": "Tennessee",
    "memphis": "Tennessee", "detroit": "Michigan", "oklahoma city": "Oklahoma", "tulsa": "Oklahoma",
    "las vegas": "Nevada", "reno": "Nevada", "louisville": "Kentucky", "baltimore": "Maryland",
    "milwaukee": "Wisconsin", "albuquerque": "New Mexico", "atlanta": "Georgia",
    "kansas city": "Missouri", "st. louis": "Missouri", "st louis": "Missouri",
    "omaha": "Nebraska", "miami": "Florida", "tampa": "Florida", "jacksonville": "Florida",
    "virginia beach": "Virginia", "minneapolis": "Minnesota", "new orleans": "Louisiana",
    "honolulu": "Hawaii", "cincinnati": "Ohio", "jersey city": "New Jersey",
    "salt lake city": "Utah", "indianapolis": "Indiana", "boise": "Idaho",
    "colorado springs": "Colorado", "san juan": "Puerto Rico",
}
# These are also people's or everyday names, so they need "in ..." or a word like "eviction" next to them
_NAMELIKE_CITIES = {
    "austin": "Texas", "dallas": "Texas", "arlington": "Texas", "phoenix": "Arizona",
    "denver": "Colorado", "charlotte": "North Carolina", "raleigh": "North Carolina",
    "columbus": "Ohio", "cleveland": "Ohio", "orlando": "Florida", "buffalo": "New York",
    "manhattan": "New York", "queens": "New York", "bronx": "New York", "portland": "Oregon",
    "madison": "Wisconsin",
}
_NAMELIKE_STATES = frozenset({"virginia", "georgia", "washington", "montana"})
_ABBREVIATIONS = dict(zip(
    "AL AK AZ AR CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY "
    "NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split(),
    [s for s in US_STATES if s not in ("California", "Washington", "West Virginia", "Wisconsin", "Wyoming")]
    + ["Washington", "West Virginia", "Wisconsin", "Wyoming"],
))
_ABBREVIATIONS["DC"] = "Washington, D.C."
_ABBREVIATIONS["PR"] = "Puerto Rico"
# Safe in any letter case after "in" or a city name. The rest are ordinary words (in, or, me,
# hi, ok) or mean something else here (LA is Los Angeles, VA is Veterans Affairs, CT is court).
_CLEAR_ABBREVIATIONS = frozenset(
    "TX NY NJ FL NC SC NV AZ GA IL MI MN WI TN KY NH VT RI NM UT KS WV WY ND NE".split()
)
_CAPITALS_ONLY = frozenset("AL AK AR CO CT DE HI IA ID MA MD MO MS MT OH OK PA PR SD VA WA DC".split())

_IN = r"(?:in|from|near|outside|around|throughout|across|en|de|desde|cerca\s+de)"
_CIVIC = (
    r"(?:landlords?|tenants?|renters?|rent(?:al)?|evict\w*|lease|housing|apartment|unemployment|"
    r"snap\b|food\s+stamps?|ebt\b|wic\b|tanf\b|cash\s+(?:aid|assistance)|welfare|benefits?|medicaid|"
    r"hospitals?|medical|disability|workers|labor|minimum\s+wage|overtime|wages?|sick\s+leave|"
    r"paid\s+(?:family|sick)|debt|laws?|rules?|courts?|judge|sheriff|small\s+claims|statutes?|"
    r"deadlines?|state|residents?|income|property|sales|tax\w*|security\s+deposits?|squatters?|"
    r"desaloj\w*|desempleo|beneficios|corte|leyes|inquilin\w*)"
)
_CIVIC_BEFORE = (
    r"(?:unemployment|evict\w*|snap|food\s+stamps?|ebt|benefits?|medicaid|rent|lease|court|laws?|"
    r"taxes|tax|housing|overtime|minimum\s+wage|desalojo|desempleo)"
)
_STREET = r"(?!\s+(?:st|street|ave|avenue|blvd|boulevard|rd|road|dr|drive|ln|lane|way|pl|place|pkwy|hwy|title)\b)"
# "a Texas debt collector" says where the company is, not where the person is
_COMPANY = (
    r"(?:debt\s+collect\w*|collection\s+agenc\w*|compan\w+|corporation|lender|bank|law\s+firm|lawyers?|"
    r"attorneys?|phone|number|area\s+code|scammers?|based)"
)
_OTHER_PARTY = (
    r"(?:landlords?|landlady|owners?|property\s+managers?|management|boss|employer|compan\w+|collectors?|"
    r"agency|lender|bank|creditor|scammers?|caller|ex|lawyer|attorney|casero|casera|duen[oa]|jefe|patron|"
    r"cobrador|abogad[oa])"
)
_STAY = (
    r"(?:lives?|living|resides?|is|are|was|moved|based|located|headquartered|works?|vive|esta|es|"
    r"se\s+mudo|reside|queda)"
)
# The dispute is still in the state they left
_BACK_THERE = re.compile(
    r"\b(?:old|former|previous|prior|last|ex)[\s-]+(?:landlord|apartment|place|job|boss|employer|lease|home|house)"
    r"|\b(?:landlord|apartment|lease|boss|court|case)\s+(?:back\s+)?there\b|\bback\s+(?:there|in)\b"
    r"|\b(?:casero|casera|dueno|jefe)\s+(?:anterior|de\s+alla)\b"
)
_CALIFORNIA = re.compile(
    r"\bcalif(?:ornia)?\b|\blos\s+angeles\b|\bsan\s+(?:francisco|diego|jose|bernardino|mateo|ramon)\b|\boakland\b"
    r"|\bsacramento\b|\bfresno\b|\blong\s+beach\b|\bbakersfield\b|\banaheim\b|\bbay\s+area\b"
    r"|\bcontra\s+costa\b|\b(?:in|en)\s+(?:l\.?a\.?|ca)\b"
)


@dataclass(frozen=True)
class Place:
    name: str
    is_city: bool = False  # named only by a city, so federal tax questions stay answerable

    @property
    def spanish_name(self) -> str:
        return _IN_SPANISH.get(self.name, self.name)


def _plain(text: str) -> str:
    """Lowercase without accents. Keeps the length, so positions match the original."""
    out = []
    for char in text:
        base = unicodedata.normalize("NFD", char)[0].lower()
        out.append(base if len(base) == 1 else char)
    return "".join(out).replace("’", "'")


def _names() -> Dict[str, Tuple[str, bool]]:
    names = {s.lower(): (s, False) for s in US_STATES if s != "California"}
    names.update({k: (v, False) for k, v in (*_TERRITORIES.items(), *_SPANISH_NAMES.items())})
    names.update({k: (v, True) for k, v in (*_CITIES.items(), *_NAMELIKE_CITIES.items())})
    return names


_NAMES = _names()
_IN_SPANISH = {
    "New York": "Nueva York", "New Jersey": "Nueva Jersey", "New Mexico": "Nuevo México",
    "North Carolina": "Carolina del Norte", "South Carolina": "Carolina del Sur",
    "North Dakota": "Dakota del Norte", "South Dakota": "Dakota del Sur",
    "Pennsylvania": "Pensilvania", "Louisiana": "Luisiana", "West Virginia": "Virginia Occidental",
    "the U.S. Virgin Islands": "Islas Vírgenes",
}
_NAMELIKE = _NAMELIKE_STATES | frozenset(_NAMELIKE_CITIES)
# Longest first, so "West Virginia" is never read as Virginia
_ANY_NAME = re.compile(
    r"(?<![\w'-])(?:" + "|".join(re.escape(n) for n in sorted(_NAMES, key=len, reverse=True)) + r")(?![\w-])"
)
_ANY_ABBREVIATION = re.compile(r"(?<![\w.'$-])([A-Za-z]{2})(?![\w'-])")


def _not_their_location(before: str, after: str) -> bool:
    """True when the words around a place say it is somewhere else's or in the past."""
    return bool(
        re.search(
            r"\b(?:mov(?:ed|ing|e)|relocat\w+|came|come|coming|transferr?ed|mud\w+|vine|vengo|llegu\w+)\b"
            r"(?:\s+[\w']+){0,5}?\s+(?:from|de|desde)\s+$", before)
        or re.search(r"\b(?:born|raised|grew\s+up|naci\w*)\b(?:\s+\w+){0,2}\s+(?:in|en)\s+$", before)
        or re.search(r"\b(?:used\s+to|formerly|previously|antes)\s+(?:\w+\s+){0,2}(?:in|en)\s+$", before)
        or re.search(
            rf"\b{_OTHER_PARTY}\b(?:\s+(?:who|that|now|currently|also|que|ahora))*\s+{_STAY}"
            r"(?:\s+(?:now|currently|based|located|living|out))*\s+(?:in|to|from|near|of|en|a|de)\s+$", before)
        or re.match(rf"\s+(?:based\s+)?{_COMPANY}\b", after)
        or re.match(r"-based\b", after)
    )


def _candidates(text: str) -> Iterable[Tuple[int, int, str, bool, bool]]:
    """Yield (start, end, state, is_city, needs_context) for every place named."""
    plain = _plain(text)
    for m in _ANY_NAME.finditer(plain):
        state, is_city = _NAMES[m.group()]
        yield m.start(), m.end(), state, is_city, m.group() in _NAMELIKE
    shouting = text.upper() == text
    for m in _ANY_ABBREVIATION.finditer(text):
        raw = m.group(1)
        code = raw.upper()
        if code not in _ABBREVIATIONS:
            continue
        before, after = plain[: m.start()], plain[m.end():]
        # "Portland, OR" or "OH 43004" is an address even for codes that are ordinary words
        if re.search(r"[a-z]{3,},\s*$", before) and raw.isupper() and (not shouting or re.match(r"\s*(?:\d{5}|$|[.?!])", after)):
            yield m.start(), m.end(), _ABBREVIATIONS[code], False, False
        elif code in _CLEAR_ABBREVIATIONS or (code in _CAPITALS_ONLY and raw.isupper() and not shouting):
            known_city = any(re.search(rf"\b{re.escape(c)},?\s*$", before) for c in (*_CITIES, *_NAMELIKE_CITIES))
            if code == "VA" and re.match(r"\s+(?:hospital|benefits?|disability|housing|loan|claim|medical)", after):
                continue  # Veterans Affairs
            english = re.search(r"\b(?:in|from|near|outside|around)\s+(?:[a-z]+\s+){0,2}$", before)
            my = shouting or not raw.isupper() or re.match(r"\s+(?!(?:y|desde|pero|donde|con|hace|que|no)\b)[a-z]", after) and re.search(r"\b(?:en|de)\s+$", before)
            if code == "MI" and my and not known_city and not english:
                continue  # Spanish for "my": "¿Pueden sacarme de mi casa?"
            if (
                known_city
                or re.search(rf"\b{_IN}\s+$", before)
                or code == "NY"
                or (code in _CLEAR_ABBREVIATIONS and (
                    re.match(rf"\s+{_CIVIC}", after)
                    or re.search(r"\b(?:in|en)\s+[a-z]+(?:\s+[a-z]+)?,?\s+$", before)))  # "in Plano TX"
                or (code == "TX" and raw.isupper())
            ):
                yield m.start(), m.end(), _ABBREVIATIONS[code], False, False


def other_place(text: str) -> Optional[Place]:
    """Return the state, territory or D.C. the person is dealing with, or None for California.

    None also covers "no place named" and "a place named that is not where the problem is".
    """
    plain = _plain(text)
    found: Optional[Place] = None
    for start, end, state, is_city, needs_context in sorted(_candidates(text)):
        before, after = plain[:start], plain[end:]
        if re.match(_STREET, after) is None:
            continue
        if _not_their_location(before, after) and not (
            re.search(r"\b(?:from|de|desde)\s+$", before) and _BACK_THERE.search(plain)
        ):
            continue
        if needs_context:
            located = (
                re.search(rf"\b{_IN}\s+$", before)
                or re.match(rf"\s+(?:state\s+)?{_CIVIC}", after)
                # "my landlord Virginia rent" is a person; "eviction Phoenix" is a place
                and not re.search(r"\b(?:landlord|landlady|tenant|roommate|boss|friend|sister|name(?:d)?)\s+$", before)
                or re.search(rf"\b{_CIVIC_BEFORE}\s+$", before) and text[start].isupper() is False
                or re.match(r",?\s+(?:[a-z]{2})\b", after) and re.match(r",?\s+(?:[A-Z]{2})\b", text[end:])
            )
            if not located:
                continue
        if found is None or (found.is_city and not is_city):
            found = Place(state, is_city)
    if found is None or not _CALIFORNIA.search(plain):
        return found
    # Both named: "I moved from California to Texas" is Texas, anything else keeps California's rules
    moved_away = re.search(
        r"\b(?:from|left|de|desde)\s+(?:\w+\s+)?(?:california|los\s+angeles|san\s+\w+|oakland|sacramento)\b.{0,30}\b(?:to|for|a)\s+", plain)
    remote = re.search(
        rf"\b{_OTHER_PARTY}\b(?:\s+\w+){{0,2}}?\s+{_STAY}(?:\s+\w+)?\s+(?:in|en)\s+(?:california|los\s+angeles|san\s+\w+|l\.?a\.?|ca)\b", plain)
    return found if moved_away or remote else None
