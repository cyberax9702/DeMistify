"""Everyday-problem topics: detection, urgent signals, scope notices, and free help links.

Topics decide three things, none of which require an extra cloud call:
1. Which data stores a default ("both") question should search.
2. Whether the wording suggests a short deadline, so help links are shown first.
3. Which free official help fits (tenant help for an eviction, not tax help).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional, Pattern, Tuple


@dataclass(frozen=True)
class OfficialResource:
    """Verified public/free government or legal-aid resource link."""

    name: str
    url: str
    description: str


@dataclass(frozen=True)
class Topic:
    """One everyday problem area backed by documents in the `legal/` data store."""

    id: str
    pattern: Pattern[str]
    urgent: Optional[Pattern[str]]
    resources: Tuple[OfficialResource, ...]
    notice: Optional[str] = None
    california_only: bool = False


def _rx(body: str) -> Pattern[str]:
    return re.compile(rf"(?i)\b(?:{body})")


_NUM = r"(?:\d{1,2}|three|five|ten|fifteen|thirty|sixty|ninety)"
HELP_211 = OfficialResource(
    name="211 (Free Local Help)",
    url="https://www.211.org/",
    description="Call 211 for local rent, food, utility, and shelter help.",
)

HOUSING = Topic(
    id="housing",
    pattern=_rx(
        r"evict\w*|landlords?\b|tenants?\b|renters?\b|roommates?\b|(?:my|our)\s+(?:apartment|lease)\b"
        r"|(?:my|our|the)\s+rent\b(?!al)|section\s+8|unlawful\s+detainer|notice\s+to\s+(?:quit|vacate)"
        r"|pay\s+(?:the\s+)?rent\s+or\s+(?:quit|leave)|security\s+deposit|rent\s+(?:increase|control|hike)"
        r"|rais(?:e|ed|ing)\s+(?:my|our|the)\s+rent|behind\s+on\s+(?:my\s+|our\s+)?rent"
        r"|(?:can.?t|cannot)\s+(?:pay|afford)\s+(?:my\s+|our\s+|the\s+)?rent\b"
        rf"|{_NUM}[\s-]+days?\s+(?:eviction\s+|written\s+)?notice"
    ),
    urgent=_rx(
        r"evict\w*|unlawful\s+detainer|notice\s+to\s+(?:quit|vacate)"
        r"|pay\s+(?:the\s+)?rent\s+or\s+(?:quit|leave)"
        rf"|{_NUM}[\s-]+days?\s+(?:eviction\s+|written\s+)?notice"
        rf"|{_NUM}\s+days?\s+to\s+(?:leave|move|vacate|get\s+out)"
        r"|kick(?:ed|ing)?\s+(?:me\s+|us\s+)?out|sheriff\b.{0,40}\b(?:out|lock|evict\w*|notice)"
        r"|(?:be|get|move)\s+out\s+(?:by|in|within|before)\b|(?:paper|notice)\s+on\s+my\s+door"
        r"|lock(?:ed)?\s+(?:me|us)\s+out|chang(?:e|ed|ing)\s+(?:my|our|the)\s+locks"
        r"|(?:shut|turn|cut)(?:ting|ed)?\s+off\s+(?:my|our|the)\s+(?:power|water|gas|heat|electric\w*|utilit\w+)"
    ),
    resources=(
        OfficialResource(
            name="California Courts: Eviction Help for Tenants",
            url="https://selfhelp.courts.ca.gov/eviction-tenant",
            description="Official step-by-step guide to notices, court papers, and responding.",
        ),
        OfficialResource(
            name="California Courts: Free Legal and Housing Help",
            url="https://selfhelp.courts.ca.gov/resources-legal-and-housing-help",
            description="Find legal aid, a court self-help center, or a housing agency.",
        ),
        HELP_211,
    ),
    notice=(
        "California Rules: Demistify's housing guides cover California only. "
        "Some cities add stronger protections, and other states have different rules and deadlines."
    ),
    california_only=True,
)

DEBT = Topic(
    id="debt",
    pattern=_rx(
        r"debts?\b|(?:owe|behind)\b.{0,30}\b(?:cards?|loans?)\b|tak(?:e|ing|en)\s+(?:money\s+)?(?:out\s+of|from)\s+my\s+(?:pay\w*|wages|bank)"
        r"|(?:tak(?:e|ing)\s+me\s+to\s+court|summons)|debt\s+collect\w*|collections?\s+(?:agency|agencies|account|calls?|letters?)"
        r"|bill\s+collectors?|(?:in|to|sent\s+to)\s+collections\b|garnish\w*"
        r"|sued\s+(?:me\s+)?(?:by|over|for)\s+(?:a\s+|my\s+|an\s+)?(?:credit|loan|bank|unpaid|collector)"
        r"|credit\s+card\s+(?:company\s+)?(?:sued|lawsuit|suing|debt)|repossess\w*"
    ),
    urgent=_rx(
        r"su(?:ed|es|ing)\b|to\s+court\b|summons|tak(?:e|ing|en)\s+(?:money\s+)?(?:out\s+of|from)\s+my\s+(?:pay\w*|wages|bank)|lawsuit|garnish\w*|default\s+judgment|court\s+(?:papers|summons)|repossess\w*"
    ),
    resources=(
        OfficialResource(
            name="California Courts: Debt Lawsuits",
            url="https://selfhelp.courts.ca.gov/debt-lawsuits",
            description="Official guide to what a debt lawsuit is and how responding works.",
        ),
        OfficialResource(
            name="California Courts: Free Help With Debt Cases",
            url="https://selfhelp.courts.ca.gov/resources-debt-lawsuits",
            description="Legal aid and self-help resources for people sued over a debt.",
        ),
        OfficialResource(
            name="CFPB: Submit a Complaint",
            url="https://www.consumerfinance.gov/complaint/",
            description="Report a debt collector or lender to the federal consumer agency.",
        ),
    ),
    notice=(
        "Federal and California Rules: Debt-collector rules are federal, but the court steps "
        "and deadlines here are California's. Other states have different court deadlines."
    ),
)

MEDICAL = Topic(
    id="medical_bills",
    pattern=_rx(
        r"(?:medical|hospital|doctor.?s?|ambulance|emergency\s+room|er)\s+(?:bills?|debts?|charges?)\b"
        r"|hospitals?\b.{0,30}\bbill\w*|bill\w*\b.{0,25}\b(?:hospital|emergency\s+room|er\b|ambulance|clinic)|charity\s+care|hospital\s+(?:financial\s+assistance|discount)|surprise\s+bill\w*"
    ),
    urgent=None,
    resources=(
        OfficialResource(
            name="California Hospital Bill Complaint Program (HCAI)",
            url="https://hcai.ca.gov/affordability/hospital-fair-billing-program/hospital-bill-complaint-program/",
            description="For patients wrongly denied help paying a California hospital bill.",
        ),
        OfficialResource(
            name="Health Consumer Alliance (888-804-3536)",
            url="https://healthconsumer.org/",
            description="Free help for Californians with health coverage and medical bills.",
        ),
    ),
    notice=(
        "California Rules: Demistify's guides on lowering a hospital bill cover California "
        "hospitals only. Bills from separate doctors or other states may follow different rules. "
        "Federal surprise-bill protections apply in every state."
    ),
    california_only=True,
)

BENEFITS = Topic(
    id="benefits",
    pattern=_rx(
        r"calfresh|food\s+stamps?|snap\s+benefits?|snap\b(?=.*\b(?:food|benefits?|eligib\w*))|ebt\b"
        r"|calworks|medi-?cal\b(?!\s+(?:bill|debt))|general\s+assistance|state\s+hearing|fair\s+hearing"
        r"|notice\s+of\s+action|public\s+benefits"
        r"|(?:my|our)\s+benefits\b|help\s+(?:buying|getting|paying\s+for)\s+(?:food|groceries)|(?:no|out\s+of)\s+food\b"
    ),
    urgent=_rx(
        r"(?:cut|cutting|shut|turned|stopp?(?:ed|ing)?|end(?:ed|ing)|terminat\w+|den(?:y|ied|ying)|reduc(?:ed|ing))\b"
        r"|notice\s+of\s+action|no\s+food|out\s+of\s+food"
    ),
    resources=(
        OfficialResource(
            name="California State Hearings (800-743-8525)",
            url="https://www.cdss.ca.gov/inforesources/Civil-Rights/Your-Rights-Under-California-Welfare-Programs",
            description="Your official rights if benefits are denied, cut, or stopped.",
        ),
        HELP_211,
    ),
    notice=(
        "California Rules: Demistify's benefits guides cover California programs only. "
        "Other states run these programs differently."
    ),
    california_only=True,
)

WORKPLACE = Topic(
    id="workplace",
    pattern=_rx(
        r"(?:didn.?t|did\s+not|won.?t|hasn.?t|not)\s+(?:pay|paid|paying)\s+me\b|(?:got|was|been)\s+fired|fired\s+(?:me|for)"
        r"|fmla\b|flsa\b|eeoc\b|overtime|minimum\s+wage|unpaid\s+wages|wage\s+theft"
        r"|(?:job|workplace|employment|employer)\b.*\bdiscriminat\w*|discriminat\w*.*\b(?:job|work|boss|employer)"
        r"|(?:family|medical|maternity)\s+leave|sick\s+(?:leave|days?|pay|time)\b|wage\s+claim"
        r"|(?:final|last)\s+pay\s?check|(?:meal|lunch|rest)\s+breaks?\b|minimum\s+wage|fired\b"
    ),
    urgent=None,
    resources=(
        OfficialResource(
            name="U.S. Department of Labor: Wage and Hour Division",
            url="https://www.dol.gov/agencies/whd",
            description="Official federal help with pay, overtime, and family leave rights.",
        ),
        OfficialResource(
            name="California Labor Commissioner",
            url="https://www.dir.ca.gov/dlse/",
            description="File a claim for unpaid wages, overtime, or breaks in California.",
        ),
    ),
    notice=(
        "Federal and California Rules: Demistify's workplace guides cover federal and California "
        "rules. California often gives workers more, and other states have different rules."
    ),
)

JOB_LOSS = Topic(
    id="income_support",
    pattern=_rx(
        r"unemploy\w*|laid\s+off|lay\s?offs?\b|lost\s+my\s+job|paid\s+family\s+leave|pfl\b|edd\b"
        r"|(?:state|short[\s-]term)\s+disability|disability\s+insurance|sdi\b"
    ),
    urgent=_rx(
        r"(?:den(?:y|ied|ial)|stopp?ed|cut\s+off|disqualif\w+|overpa\w+|appeal\w*)\b"
    ),
    resources=(
        OfficialResource(
            name="California EDD: Unemployment",
            url="https://edd.ca.gov/en/unemployment/",
            description="Official site to apply, certify, or appeal unemployment benefits.",
        ),
        HELP_211,
    ),
    notice=(
        "California Rules: Demistify's unemployment, disability, and paid family leave guides "
        "cover California only. Other states run their own programs."
    ),
    california_only=True,
)

TOPICS: Tuple[Topic, ...] = (HOUSING, DEBT, MEDICAL, BENEFITS, WORKPLACE, JOB_LOSS)

_TAX_CONTEXT = re.compile(
    r"(?i)\b(?:tax\w*|irs|ftb|deductible|standard\s+deduction|1099\w*|w-?2s?|eitc|caleitc|schedule\s+[a-e]\b)"
)


def detect_topics(text: str) -> Tuple[Topic, ...]:
    """Return every everyday-problem topic mentioned in the question."""
    return tuple(t for t in TOPICS if t.pattern.search(text) or _implied(t, text))


def _implied(topic: Topic, text: str) -> bool:
    """Housing emergencies often name no landlord ("they changed the locks")."""
    return topic is HOUSING and bool(HOUSING.urgent and HOUSING.urgent.search(text))


def is_tax_question(text: str) -> bool:
    return bool(_TAX_CONTEXT.search(text))


def is_urgent(topics: Tuple[Topic, ...], text: str) -> bool:
    return any(t.urgent is not None and t.urgent.search(text) for t in topics)
