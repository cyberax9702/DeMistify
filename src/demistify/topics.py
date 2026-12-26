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
    urgent_notice: Optional[str] = None  # Replaces the court-deadline warning


def _rx(body: str) -> Pattern[str]:
    return re.compile(rf"(?i)\b(?:{body})")


_NUM = r"(?:\d{1,2}|three|five|ten|fifteen|thirty|sixty|ninety)"
HELP_211 = OfficialResource(
    name="211 (Free Local Help)",
    url="https://www.211.org/",
    description="Call 211 for local rent, food, utility, and shelter help.",
)
HEALTH_CONSUMER_ALLIANCE = OfficialResource(
    name="Health Consumer Alliance (888-804-3536)",
    url="https://healthconsumer.org/",
    description="Free help for Californians with health coverage and medical bills.",
)
STATE_HEARINGS = OfficialResource(
    name="California State Hearings (800-743-8525)",
    url="https://www.cdss.ca.gov/inforesources/Civil-Rights/Your-Rights-Under-California-Welfare-Programs",
    description="Your official rights if benefits are denied, cut, or stopped.",
)
CFPB_COMPLAINT = OfficialResource(
    name="CFPB: Submit a Complaint",
    url="https://www.consumerfinance.gov/complaint/",
    description="Report a debt collector, lender, or credit bureau to the federal consumer agency.",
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
        CFPB_COMPLAINT,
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
        HEALTH_CONSUMER_ALLIANCE,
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
        r"|calworks|general\s+assistance|state\s+hearing|fair\s+hearing"
        r"|notice\s+of\s+action|public\s+benefits"
        r"|(?:my|our)\s+benefits\b|help\s+(?:buying|getting|paying\s+for)\s+(?:food|groceries)|(?:no|out\s+of)\s+food\b"
    ),
    urgent=_rx(
        r"(?:cut|cutting|shut|turned|stopp?(?:ed|ing)?|end(?:ed|ing)|terminat\w+|den(?:y|ied|ying)|reduc(?:ed|ing))\b"
        r"|notice\s+of\s+action|no\s+food|out\s+of\s+food"
    ),
    resources=(
        STATE_HEARINGS,
        HELP_211,
    ),
    notice=(
        "California Rules: Demistify's benefits guides cover California programs only. "
        "Other states run these programs differently."
    ),
    california_only=True,
)

MEDI_CAL = Topic(
    id="medi_cal",
    pattern=_rx(
        r"medi[-\s]cal\b|medicaid\b|denti-?cal\b"
        # People also write "my medical ended", but "medical leave" and "medical bill" are not Medi-Cal
        r"|(?:my|our|on|get|getting|keep|lose|losing|lost|renew|renewing)\s+medical\b"
        r"(?=\s*(?:[?.!,]|$|(?:was|is|has|got|will|if|when|because|after|in|under|ended|stopped|benefits?"
        r"|coverage|renewal|application|work\s+(?:rules?|requirements?))\b))"
    ),
    urgent=_rx(
        r"(?:lost|ended|terminat\w+|stopp?ed|cut|cancel+ed|den(?:y|ied|ying)|discontinued|dropped"
        r"|kicked\s+(?:me\s+)?off)\b|notice\s+of\s+action|miss(?:ed|ing)\b.{0,30}\b(?:renew\w*|deadline|packet)"
    ),
    resources=(
        OfficialResource(
            name="Find Your County Medi-Cal Office",
            url="https://www.dhcs.ca.gov/medi-cal/contact/find-a-county-office/",
            description="Your county decides Medi-Cal cases and can take renewals and proof.",
        ),
        HEALTH_CONSUMER_ALLIANCE,
        STATE_HEARINGS,
    ),
    notice=(
        "California Rules: Demistify's Medi-Cal guides cover California only. "
        "Other states run Medicaid differently."
    ),
    california_only=True,
)

SCAMS = Topic(
    id="scams",
    pattern=_rx(
        r"scam\w*|phish\w*|impost[eo]rs?\b|impersonat\w*|pretend\w*\s+to\s+be|robo-?calls?\b|data\s+breach\w*"
        r"|defrauded|victim\s+of\s+(?:\w+\s+)?fraud|(?:card|bank|check|online|wire|phone)\s+fraud|fraud\s+alerts?|fraudulent\w*|unauthorized\s+(?:charge|payment|transfer|account)s?"
        r"|(?:identity|id)\s+(?:theft|thief|thieves|stolen)|st(?:ole|olen|eal|ealing)\s+(?:(?:my|our|your|an)\s+)?identity"
        r"|credit\s+(?:reports?|bureaus?|freezes?|scores?|file)\b|(?:un)?fr(?:eeze|oze|ozen|eezing)\s+(?:my|your)\s+credit"
        r"|equifax|experian|transunion"
        r"|fake\s+(?:\w+\s+){0,2}(?:calls?|callers?|texts?|e-?mails?|letters?|agents?|messages?|websites?|checks?|jobs?|invoices?)\b"
        r"|(?:someone|somebody|they|he|she|thief)\s+(?:\w+\s+){0,2}(?:used|using|stole|has|got|opened)\s+(?:\w+\s+){0,4}"
        r"(?:my\s+(?:ssn|social|identity|name|information|info|credit|debit|card)|in\s+my\s+name)\b"
        r"|(?:accounts?|loans?|cards?|tax\s+returns?)\s+(?:(?:was|were|opened|filed|taken)\s+){0,2}(?:out\s+)?in\s+my\s+name"
    ),
    urgent=_rx(
        r"(?:sent|paid|wired|transferred|gave|given|bought|shared|clicked)\b|scammed\b|defrauded"
        r"|stole\w*|hacked|in\s+my\s+name|(?:used|using)\s+my\b|unauthorized|fraudulent\w*\s+(?:charge|account)"
    ),
    resources=(
        OfficialResource(
            name="IdentityTheft.gov (Free Recovery Plan)",
            url="https://www.identitytheft.gov/",
            description="Report identity theft to the FTC and get a step-by-step recovery plan.",
        ),
        OfficialResource(
            name="ReportFraud.ftc.gov",
            url="https://reportfraud.ftc.gov/",
            description="Report a scam to the Federal Trade Commission.",
        ),
        OfficialResource(
            name="AnnualCreditReport.com (Free Credit Reports)",
            url="https://www.annualcreditreport.com/index.action",
            description="The site the FTC sends people to for free reports from all three credit bureaus.",
        ),
        CFPB_COMPLAINT,
    ),
    notice=(
        "Federal Rules: These scam, identity theft, and credit report guides come from federal "
        "agencies and apply in every state. Your state may add protections."
    ),
    urgent_notice=(
        "Act Quickly: If you sent money or shared account details, contact your bank, card company, "
        "payment app, wire service, or gift card company right away. Tell them it was a scam and ask "
        "them to reverse the payment. If someone used your identity, call the company where it "
        "happened. Then report it using the links below."
    ),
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

TOPICS: Tuple[Topic, ...] = (
    HOUSING, SCAMS, DEBT, MEDICAL, MEDI_CAL, BENEFITS, WORKPLACE, JOB_LOSS
)

_WORK_RULES = _rx(
    r"(?:work|activity)\s+requirements?\b|community\s+engagement|abawds?\b|able-?\s?bodied\s+adults?"
    r"|(?:80|eighty)[\s-]+hours?\s+(?:a|per|each|every)\s+month|(?:80|eighty)[\s-]+hour\s+(?:work\s+)?(?:rule|requirement)"
)
_WORK_RULES_IN_BENEFITS = _rx(r"work(?:ing)?\s+(?:rules?|hours?)\b|exempt\w*|excused\b|volunteer\w*")
WORK_RULES_NOTICE = (
    "Who Decides: Your county decides who must follow the benefit work rules and who is excused, "
    "not Demistify. Some counties have temporary exceptions, and the dates can change, so check "
    "with your county office."
)
# Checked December 24, 2026 on dhcs.ca.gov/medi-cal/updates/work-rules. Remove after June 30, 2027.
MEDI_CAL_WORK_RULES_DATE = (
    "The state says no one can lose Medi-Cal for missing the work rules until after June 30, 2027."
)
MEDI_CAL_WORK_RULES_PAGE = OfficialResource(
    name="California DHCS: Medi-Cal Work Rules",
    url="https://www.dhcs.ca.gov/medi-cal/updates/work-rules/",
    description="The state's own page on who must follow the rules, who is excused, and the dates.",
)

# A person's status. Everyday papers, a Visa card and a lost Social Security card are not this.
_IMMIGRATION = _rx(
    r"immigra(?:nts?|tion|te)\b|undocumented|green\s+cards?\b(?!\s+from\b)|asylum|asylees?\b"
    r"|refugees?\b|parolees?\b|daca\b|public\s+charge|(?<!senior\s)(?<!elderly\s)(?:non-?)?citizen(?:s|ship)?\b|permanent\s+residen\w*|\blpr\b"
    r"|uscis\b|deport\w*|dreamers?\b(?!\s+(?:mattress|bed))|\btps\b|h-?1b\b|mixed[\s-]status|(?:here|in\s+the\s+(?:us|country))\s+illegally"
    r"|(?:my|our|his|her|their|immigration|without|no|have|has)\s+legal\s+status\b(?!\s+(?:is|was)\s+(?:divorced|married|single|separated|widowed))|(?:have|has|with)\s+no\s+(?:immigration\s+)?status\b"
    r"|illegal(?:s\b|\s+(?:alien|worker|person|people|resident)s?)|employment\s+authorization|overstay\w*"
    r"|ice\s+(?:agents?|raids?|find|finds|come|comes|detain\w*|check\w*)\b|(?:with|will|by|call|calls|tells?|reports?\s+(?:me\s+|us\s+)?to|info(?:rmation)?\s+to)\s+ice\b(?!\s+(?:cream|chest|machine|box|cubes?|my|his|her|the|it))"
    r"|(?:we|they|he|she|i|you|(?:he|she)['\u2019]?s|i['\u2019]?m|(?:we|they|you)['\u2019]?re|husband|wife|parents?|mom|dad)\s+(?:is\s+|are\s+|am\s+)?(?:not|isn['\u2019]?t|aren['\u2019]?t)\s+(?:here\s+)?legal\b(?!\s+(?:to|for|aid|advice|help))"
    r"|(?:i['\u2019]?m|i\s+am|we\s+are|(?:he|she)['\u2019]?s|they['\u2019]?re)\s+illegal\b|(?:need|(?:you|we|they|i|he|she)\s+(?:have|has))\s+to\s+be\s+(?:here\s+)?legal(?:ly)?\b|i-?(?:130|485|551|765|864)\b|affidavit\s+of\s+support|(?:my|immigration)\s+sponsor\s+(?:have|has|pay|owe|income|sign)\w*|(?:crossed|came\s+across|crossing)\s+the\s+border|(?:apply|applying|applied|petition)\s+for\s+(?:my\s+)?residency"
    r"|prucol\b|matricula\b|vawa\b|qualified\s+(?:alien|immigrant)s?|(?:5|five)[\s-]+year\s+bar"
    r"|(?:people|persons?|someone|parents?|husband|wife|mom|dad|mother|father)\s+without\s+(?:documents|papers)\b|not\s+from\s+here\b"
    r"|(?:came|come|arrived|got|moved)\s+(?:here\s+)?from\s+(?:mexico|oaxaca|guatemala|el\s+salvador|honduras|nicaragua|venezuela|cuba|haiti|colombia|peru|ecuador|brazil|china|india|(?:the\s+)?philippines"
    r"|vietnam|korea|ukraine|russia|afghanistan|syria|iraq|iran|another\s+country|outside)\b"
    # "no papers", but not "no papers from the county" or "papers I need to fill out"
    r"|(?:without|no|lack\w*|(?:don.?t|doesn.?t|do\s+not|does\s+not|didn.?t|never)\s+(?:have|got|had))\s+(?:any\s+|legal\s+|proper\s+|valid\s+|the\s+right\s+)?papers\b"
    r"(?!\s+(?:for|from|about|showing|that|proving|saying|to\s+(?:renew|prove|show|sign|send|fill|turn)|left|just|they|on|yet|with|anymore|because|in|ni|can\s+i\s+still)\b)"
    r"|needs?\s+papers\s+to\s+(?:get|qualify|have|receive|be)\b|(?:do|does|will|did)\s+(?:they|\w+)\s+check\s+(?:your\s+|my\s+|for\s+)?papers\b|fix(?:ing)?\s+(?:my|our|his|her)\s+papers\b"
)
_VISA = _rx(
    r"(?:tourist|student|work|expired|visitor|fiance|immigrant|travel|[a-z]-?\d+[a-z]?|[utk])[\s-]+visas?\b|visas?\s+(?:status|expired|application|holders?|denied)\b"
    r"|(?:on|with|have|has|had|get|got|affect|hurt)\s+(?:an?\s+|my\s+|his\s+|her\s+|their\s+)?(?:\w+\s+)?visas?\b"
)
_VISA_CARD = _rx(r"cards?\b|charg\w+|bills?\b|pay(?:ing)?\s+(?:with|by)\b|prepaid|debit|gift\w*|paid\b|refund\w*|balance|deposit\w*|pay(?:ing)?\s+(?:my|the|for)\b|from\s+edd\b|edd\s+(?:money|card)\b|my\s+edd\b")
_WORK_PERMIT = _rx(r"work\s+(?:permit|authorization)\b")
_YOUNG_WORKER = _rx(r"teen\w*|minors?\b|high\s+school|1[4-7][\s-]*(?:year|yr|yo)\w*|summer|(?:daughter|son|kid|child)\s+(?:needs|wants|got|gets)|restrictions?|light\s+duty")
_NO_SSN = _rx(
    r"(?:without|no|(?:don.?t|doesn.?t|do\s+not|does\s+not|didn.?t|never)\s+(?:have|had|got|get))\s+(?:an?\s+|my\s+|his\s+|her\s+|their\s+|any\s+)?"
    r"(?:valid\s+)?(?:ssns?\b|socials?\b(?!\s+(?:security|work\w*|media|life|service\w*|skills))|social\s+security\s+(?:numbers?|cards?)\b)"
    r"|needs?\s+an?\s+(?:ssn|social\s+security\s+number)\b"
)
# A newborn's number, or a card that was lost, is paperwork
_SSN_PAPERWORK = _rx(
    r"bab(?:y|ies)\b|newborns?\b|infants?\b|born\b(?!\s+in\s+[a-z]{4,}\s+(?:mexico|guatemala))|(?:weeks?|months?|days?)\s+old|fire\b|flood\b|hospital\b|lost\b|stolen\b|replac\w+|in\s+the\s+mail|with\s+me\b|on\s+me\b|yet\b|died\b|deceased\b|forgot\w*|memoriz\w+"
)
_IS_A_CITIZEN = _rx(r"(?:i['\u2019]?m|i\s+am|we\s+are|we['\u2019]?re)\s+(?:an?\s+|both\s+|all\s+)*(?:u\.?s\.?\s+|american\s+|natural[\s-]born\s+|naturalized\s+)?citizens?\b|(?:husband|wife|spouse|partner)\s+and\s+i\s+are\s+(?:both\s+)?(?:u\.?s\.?\s+)?citizens?\b|citizens?\s+advice")
_SOMEONE_ELSE = _rx(r"(?:but|husband|wife|spouse|partner|parents?|mother|father|mom|dad|kids?|children|not|isn.?t|aren.?t)\b")
# People with an ITIN also ask ordinary tax questions about their benefits
_ITIN = _rx(r"itins?\b|taxpayer\s+identification\s+numbers?\b")
# Every program where immigration status can matter, whether or not Demistify has a guide on it
_BENEFIT_PROGRAM = _rx(
    r"benefits?\b|cash\s+(?:aid|assistance)|welfare\b|public\s+(?:assistance|charge|housing)|government\s+(?:help|aid|assistance)"
    r"|food\s+(?:assistance|help)|help\s+with\s+food|snap\b(?!\s+(?:on|off))|wic\b|ssi\b|ssp\b|capi\b|tanf\b|calworks|general\s+(?:relief|assistance)|covered\s+california"
    r"|section\s+8|housing\s+vouchers?|obamacare|health\s+(?:insurance|coverage)|liheap\b|ihss\b"
)


def _mentions_status(text: str) -> bool:
    if _IS_A_CITIZEN.search(text) and not _SOMEONE_ELSE.search(_IS_A_CITIZEN.sub(" ", text)):
        text = _IS_A_CITIZEN.sub(" ", text)
    if _SSN_PAPERWORK.search(text):  # "I lost everything in the fire and have no papers"
        text = _rx(r"papers\b").sub(" ", text)
    return bool(
        _IMMIGRATION.search(text)
        or (_VISA.search(text) and not _VISA_CARD.search(text))
        or (_WORK_PERMIT.search(text) and not _YOUNG_WORKER.search(text))
        or (_NO_SSN.search(text) and not _SSN_PAPERWORK.search(text))
        or (_ITIN.search(text) and not is_tax_question(text))
    )

_TAX_CONTEXT = re.compile(
    r"(?i)\b(?:tax\w*|irs|ftb|deductible|standard\s+deduction|1099\w*|w-?2s?|eitc|eic\b|caleitc|schedule\s+[a-e]\b"
    r"|(?:roth|traditional|sep|simple)\s+iras?\b|iras?\b(?=.*\b(?:contribut\w*|limits?|put|deduct\w*|withdraw\w*|rollover|convert\w*|roth))"
    r"|401\s?\(?k\)?|403\s?\(?b\)?|hsas?\b|529\s+plans?"
    r"|(?:child|earned\s+income|dependent\s+care|child\s+care|child\s+and\s+dependent\s+care|education|saver.?s|adoption|american\s+opportunity"
    r"|lifetime\s+learning|energy|ev|electric\s+vehicle|foreign|premium|renter.?s|nonrefundable|refundable)\s+credits?\b"
    r"|mileage\s+(?:rate|deduction)|itemiz\w+|withholding\b|capital\s+gains?|filing\s+status|head\s+of\s+household"
    r"|married\s+filing|estimated\s+payments?|self-?employment|adjusted\s+gross\s+income|agi\b|magi\b|form\s+(?:1040|540|8\d{3})\w*|540(?:nr|\s+booklet)|calfile|depreciat\w+)"
)
# Tax words with an everyday meaning too. They count only when no everyday topic explains them,
# so "refund of my security deposit" stays a housing question.
_MAYBE_TAX = re.compile(
    r"(?i)\b(?:deduct(?:ions?|ing|s|ed)?|write\s+off|mileage|dependents?|withh(?:old|eld)\w*|refunds?|credits?|brackets?|exemptions?)\b"
)
_NOT_TAX = re.compile(
    r"(?i)\bcredit\s+(?:cards?|reports?|scores?|unions?|bureaus?|history|checks?|freeze)|\b(?:store|gift|bill)\s+credit"
    r"|\b(?:store|shops?|seller|merchant|airline|flight|hotel|ticket|contractor|company|product|purchase|bought|order|landlord|deposit|school|tuition"
    r"|paychecks?|wages|boss|employer|insurance|sheets)\b"
)


def detect_topics(text: str) -> Tuple[Topic, ...]:
    """Return every everyday-problem topic mentioned in the question."""
    found = tuple(t for t in TOPICS if t.pattern.search(text) or _implied(t, text))
    if not found and _WORK_RULES.search(text):
        # "the new 80 hours a month rule" names no program, and both programs have one
        found = (MEDI_CAL, BENEFITS)
    return found


def _implied(topic: Topic, text: str) -> bool:
    """Housing emergencies often name no landlord ("they changed the locks")."""
    return topic is HOUSING and bool(HOUSING.urgent and HOUSING.urgent.search(text))


def is_work_rules_question(topics: Tuple[Topic, ...], text: str) -> bool:
    """True for questions about working to keep Medi-Cal or CalFresh."""
    return bool({MEDI_CAL, BENEFITS} & set(topics)) and bool(
        _WORK_RULES.search(text) or _WORK_RULES_IN_BENEFITS.search(text)
    )


def is_immigration_benefits_question(topics: Tuple[Topic, ...], text: str) -> bool:
    """True when a benefits answer would turn on someone's immigration status."""
    if not {MEDI_CAL, BENEFITS, JOB_LOSS} & set(topics) and not _BENEFIT_PROGRAM.search(text):
        return False
    return _mentions_status(text)


def is_tax_question(text: str) -> bool:
    if _TAX_CONTEXT.search(text):
        return True
    return bool(_MAYBE_TAX.search(text) and not _NOT_TAX.search(text) and not detect_topics(text))


def urgent_topics(topics: Tuple[Topic, ...], text: str) -> Tuple[Topic, ...]:
    return tuple(t for t in topics if t.urgent is not None and t.urgent.search(text))


def is_urgent(topics: Tuple[Topic, ...], text: str) -> bool:
    return bool(urgent_topics(topics, text))
