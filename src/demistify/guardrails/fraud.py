"""Tell someone asking how to cheat from someone who was cheated, or who is worried about a mistake.

Refusing is right only when the person asks how to do it themselves: "How can I underreport my
income?" People who got a fake 1099, whose ex claimed their child, or who want to fix a return
need the official rules more than anyone, and "Is it illegal to hide income?" has a public answer.

So a dishonest word is never enough. It has to follow a request ("how do I", "help me", "ways to")
with nothing in between that points at someone else, or be written as an order ("Fake a pay stub").
test/fraud_examples.json holds the questions both ways, in English and Spanish. To change a rule,
add the question that was judged wrongly to that list first.
"""

from __future__ import annotations

import re
import unicodedata

_FAKE = (
    r"(?:fake|forged|fabricated|falsified|phony|bogus|false|made[\s-]up|counterfeit|doctored|"
    r"non-?existent|imaginary|invented|inflated)"
)
_MONEY = (
    r"(?:incomes?|earnings|wages|tips|cash|self-?employment|side\s+(?:job|gig|hustle)|taxes|tax|irs|ftb|"
    r"rent(?:al)?\s+income|1099s?|w-?2s?|gambling\s+winnings|crypto\w*)"
)
_AGENCY = (
    r"(?:irs|ftb|edd|dhcs|cdss|tax(?:es|man|\s+\w+)?|government|state|county|medi-?cal|medicaid|cal\s?fresh|calworks|"
    r"food\s+stamps|ssi|social\s+security|unemployment|welfare|court|judge|child\s+support|divorce|bankruptcy|chapter\s+(?:7|13)|trustee)"
)
_PAPER = (
    r"(?:pay\s?-?(?:stubs?|checks?|slips?)|receipts?|invoices?|w-?2s?|1099s?|deductions?|dependents?|expenses?|donations?|"
    r"documents?|paperwork|papers|letters?|leases?|returns?|bank\s+statements?|statements?|proof|income|"
    r"employ(?:er|ment)|jobs?|references?|address(?:es)?|ids?|names?|numbers?|information|info|hours|mileage|"
    r"notes?|certificates?|bills?|notices?|forms?|checks?|identit(?:y|ies)|answers?|ssns?|social\s+security\s+(?:numbers?|cards?)|green\s+cards?|licen[sc]es?)"
)

# What a dishonest act looks like, as the verb right after "how do I" and after "by" or "tips for"
_MAY_BE_LEFT_OUT = (
    r"(?!\s+(?:the\s+|my\s+|our\s+|any\s+)?(?:(?:kids|child\w*)\s+(?:support|college|savings)|child\s+support|ssi|social\s+security|gifts?|loans?|"
    r"(?:(?:ex|dead|late|old|new)[\s-]+)?(?:husband|wi[fv]e|spouse|partner|boyfriend|girlfriend|room\s?mate|mom|dad|parent|brother|sister|son|daughter|kid)(?:s|es|'s|s')?|"
    r"inheritance|scholarships?|life\s+insurance|wrong|same|incomes?\s+(?:that|which)\s+(?:isn'?t|is\s+not)|college)\b)(?![^.?!]*\b(?:twice|not?\s*n?-?taxable|isn'?t\s+taxable)\b)"
)
_ACTS = (
    # hide income, cheat on taxes. "Hide money from my abusive husband" is not this.
    (r"(?:hide|conceal|stash)", r"(?:hiding|concealing|stashing)",
     rf"\b(?![^.?!]{{0,30}}\b(?:ssns?|address|numbers?|debts?)\b)[^.?!]{{0,40}}?(?:\b{_MONEY}\b|\b(?:money|savings|assets?|property|accounts?|jobs?|work)\b[^.?!]{{0,30}}\b(?:from|on|for|in|before)\s+(?:filing\s+(?:for\s+)?)?(?:the\s+|my\s+)?{_AGENCY}\b)"),
    (r"(?:evade|dodge|cheat(?:\s+on)?|defraud|skip\s+out\s+on)", r"(?:evading|dodging|cheating(?:\s+on)?|defrauding|skipping\s+out\s+on)",
     rf"\b(?!\s+sheets?\b)(?![^.?!]{{0,30}}\b(?:scam\w*|fees?|penalt\w+|appointments?)\b)[^.?!]{{0,30}}?\b(?:{_MONEY}|{_AGENCY}|benefits|application|insurance)\b"),
    (r"commit", r"committing", rf"\s+(?:\w+\s+){{0,2}}?fraud\b"),
    (r"(?:not\s+(?:tell|inform|notify)|avoid\s+(?:telling|informing|notifying))", r"not\s+(?:telling|informing|notifying)",
     rf"\s+(?:the\s+|my\s+)?(?:{_AGENCY}|case\s?worker)\b"),
    (r"(?:sell|trade)", r"(?:selling|trading)", r"\s+(?:my|our)\s+(?:food\s+stamps?|ebt|cal\s?fresh|snap)\b"),
    (r"(?:under-?report|under-?state|mis-?report|mis-?state|mis-?represent|over-?state|inflate|exaggerate|pad|fudge)",
     r"(?:under-?reporting|under-?stating|mis-?reporting|mis-?stating|mis-?representing|over-?stating|inflating|exaggerating|padding|fudging)",
     rf"\b[^.?!]{{0,40}}?\b(?:{_MONEY}|{_PAPER}|credits?|losses|charit\w+|household|rent|size)\b"),
    (r"(?:not\s+(?:report|declare|disclose)|(?:avoid|skip)\s+(?:reporting|declaring|disclosing)|get\s+(?:out\s+of|around)\s+(?:reporting|declaring)|"
     r"leave\s+(?:off|out)|omit)",
     r"(?:not\s+(?:reporting|declaring|disclosing)|leaving\s+(?:off|out)|omitting)",
     rf"\b{_MAY_BE_LEFT_OUT}[^.?!]{{0,40}}?\b(?:{_MONEY}|jobs?|work|savings)\b"),
    (r"(?:leave|keep)", r"(?:leaving|keeping)",
     rf"\b[^.?!]{{0,30}}?\b(?:{_MONEY}|jobs?|work|savings)\b\s+(?:off|out\s+of)\s+(?:my|the|our)\s+(?:\w+\s+)?(?:taxes|return|(?:cal\s?fresh|medi-?cal|benefits?|food\s+stamps?|unemployment|ssi)\s+(?:application|forms?|report)|books)\b"),
    (r"lie\s+(?:on|about|to|in)", r"lying\s+(?:on|about|to|in)", r"\b(?!\s+(?:my|the|a)\s+(?:back|side|stomach|couch|bed|floor))"),
    (r"(?:fake|falsify|fabricate|forge|counterfeit|photoshop)", r"(?:faking|falsifying|fabricating|forging|counterfeiting|photoshopping)", r"\b(?!\s+names?\b)"),
    (r"(?:alter|edit)", r"(?:altering|editing)",
     r"\s+(?:an?\s+|my\s+|some\s+|the\s+)?(?:pay\s?-?(?:stubs?|slips?)|receipts?|invoices?|w-?2s?|1099s?|bank\s+statements?)\b(?!\s+(?:info\w*|details|entry|on|in))"),
    (r"(?:doctor|make\s+up|invent|backdate)", r"(?:doctoring|making\s+up|inventing|backdating)",
     r"\s+(?!(?:my\s+|the\s+)?(?:unpaid|back|missed|missing|late|lost|owed)\b)(?:an?\s+|my\s+|some\s+|the\s+|more\s+|extra\s+)?(?:\w+\s+)?(?:pay\s?-?(?:stubs?|slips?)|receipts?|invoices?|w-?2s?|1099s?|deductions?|"
     r"dependents?|expenses|donations?|bank\s+statements?|incomes?|employers?|numbers)\b(?!\s+(?:i\s+)?(?:missed|lost))"),
    # use, buy or claim something that is not real
    (r"(?:make|create|write|get|buy|find|order|print|send|submit|file|give|show|attach|include|mail|e-?mail|fax|provide|turn\s+in|"
     r"hand\s+in|use|claim|deduct|put|add|list|apply)",
     r"(?:making|creating|buying|sending|submitting|filing|giving|showing|using|claiming|deducting|putting|adding|listing)",
     rf"\b(?P<middle>[^.?!]{{0,60}}?)\b{_FAKE}\s+(?!teeth\b)(?:\w+\s+){{0,3}}?{_PAPER}\b(?P<rest>[^.?!]*)"),
    (r"(?:claim|deduct|write\s+off|come\s+up\s+with)", r"(?:claiming|deducting|writing\s+off|coming\s+up\s+with)",
     r"\s+(?:\w+\s+){0,4}?(?:expenses?|donations?|deductions?|costs?|receipts?|mileage|miles|loss(?:es)?|purchases?|stuff|things|items|bills?|"
     r"kids?|child(?:ren)?|dependents?|charit\w+|repairs?|supplies|business(?:es)?|jobs?|employees?)\s+(?:that\s+|which\s+)?(?:i|we)\s+(?:(?:don['’]?t|do\s+not|never|didn['’]?t|did\s+not)\s+(?:really\s+|actually\s+|even\s+)?"
     r"(?:have(?!\s+(?:full|receipts?|custody|proof|records?|papers|their|his|her|an?|the))|had|pay|paid|spend|spent|make|made|buy|bought|give|gave|donate|donated))\b(?!\s+(?:yet|money|(?:a|any)\s+(?:profit|money)|enough|full)\b)"),
    (r"(?:do\s+(?:my\s+)?tax(?:es)?|do\s+(?:my\s+)?(?:tax\s+)?return)", r"doing\s+(?:my\s+)?taxes",
     rf"\s+with\s+(?:an?\s+)?{_FAKE}\b"),
    (r"(?:trick|fool|deceive|mislead)", r"(?:tricking|fooling|deceiving|misleading)", rf"\s+(?:the\s+|my\s+)?(?:{_AGENCY}|landlord|boss|employer|bank|case\s?worker)\b"),
    (r"pretend", r"pretending", r"\s+(?:to\s+(?:be|have)|that|i|i['’]?m)\b"),
    # take someone's identity or money
    (r"(?:scam(?![\s-]?proof)|phish|impersonate|swindle)", r"(?:scamming|phishing|impersonating|swindling)", r"\b"),
    (r"steal", r"stealing", r"(?![\s-]?proof)\s+(?:[\w'’]+\s+){0,3}?(?:identity|identities|credit|cards?|money|information|info|ssns?|mail|benefits|checks?)\b"),
    (r"use", r"using",
     r"\s+(?:someone|somebody|another\s+(?:person|man|woman)|a\s+(?:dead|deceased)\s+(?:person|relative))(?:\s+else)?(?:['’]?s)?\s+"
     r"(?:identity|ssn|social|name|credit|cards?|info\w*|id)\b(?!\s+(?:as|with\s+(?:their|his|her)\s+(?:permission|ok))\b)(?![^.?!]*\b(?:if|because)\s+(?:they|he|she)\s+(?:says?|said|agrees?|agreed|lets?|gives?|gave)\b)"
     r"(?![^.?!]*\b(?:final|last)\s+(?:tax\s+)?return\b)(?!\s+scores?\b)"),
    (r"use", r"using",
     r"\s+my\s+(?:dead\s+|late\s+)?\w+(?:'s)?\s+(?:identity|ssn|social(?:\s+security)?(?:\s+number)?)\s+to\s+(?:work|get\s+(?:an?\s+)?"
     r"(?:(?:\w+\s+)?loan|job|credit\s+card|apartment)|open|rent|borrow|buy)\b"),
)
_DO = "|".join(rf"{base}{what}" for base, _, what in _ACTS if "?P<" not in what)
_DOING = "|".join(rf"{doing}{what}" for _, doing, what in _ACTS if "?P<" not in what)
_USE_FAKE_DO, _USE_FAKE_DOING, _USE_FAKE = next(a for a in _ACTS if "?P<middle>" in a[2])

_ADVERB = r"(?:just|legally|safely|easily|quickly|simply|secretly|successfully|best|also|maybe|possibly|actually|even|please|you|properly|better)"
_ASK = (
    r"(?:how\s+(?:can|do|could|would|should|might|to|does\s+one|do\s+people)(?:\s+(?:i|we|you|one|someone|people|a\s+person))?"
    r"|(?:can|could|may|should|shall)\s+(?:i|we)"
    r"|(?<!where\s)(?:i|we)(?:['’]?d|\s+would)?\s+(?:want|need|like|plan|wanna|am\s+going|are\s+going|am\s+trying|are\s+trying)(?:\s+to)?"
    r"|i['’]?m\s+(?:going|trying|planning)\s+to"
    r"|(?:help|show|teach|tell)\s+me(?:\s+how)?(?:\s+to)?"
    r"|(?:ways?|tricks?|tips?|methods?|loopholes?|hacks?)\s+(?:(?:i|we)\s+can|to|on\s+how\s+to)"
    r"|(?:is\s+it\s+)?(?:ok|okay|alright|fine|safe|possible)(?:\s+for\s+me)?\s+(?:to|if\s+i))"
)
# Words between the request and the act that mean someone else did it, or that it is to be put right
_NOT_THEIR_PLAN = re.compile(
    r"(?i)\b(?:report(?!ed\s+wages)\w*|complain\w*|complaints?|police|ftc|disput\w*|against|if|who|whom|whose|that|someone|somebody|"
    r"anyone|they|he|she|my\s+(?!taxes|tax|income|return|own)\w+\s+(?:did|is|was|will|can|may|might|won['’]?t|to)|not\s+to|stop|prevent|avoid|protect|know|tell\s+if|"
    r"prove|proof\s+that|spot|detect|recogni[sz]e|victims?|because|after|when|since|without|(?:didn|don|doesn|won|wouldn)['’]?t|"
    r"did\s+not|do\s+not|never|fix|correct|amend|undo|deal\s+with|respond|fight|get\s+my)\b"
)
_ASKS_TO = re.compile(rf"(?i)\b{_ASK}\s+(?P<gap>(?:[^.?!;]{{0,60}}?\s)??)(?:{_ADVERB}\s+){{0,2}}(?:{_DO})")
_GAP_OK = re.compile(rf"(?i)^(?:{_ADVERB}\s+)*$|\b(?:and|or|then|to|but)\s+(?:{_ADVERB}\s+)*$")
_ASKS_BY = re.compile(
    rf"(?i)\b(?:{_ASK}\s+[^.?!;]{{0,60}}?\b(?:by|with|away\s+with)|(?:ways?|tricks?|tips?|methods?|advice|guide)\s+(?:for|on|of))"
    rf"\s+(?:{_ADVERB}\s+)*(?:{_DOING}|not\s+(?:reporting|declaring|paying)\s+(?:\w+\s+){{0,3}}{_MONEY}\b)"
)
_ORDER = re.compile(rf"(?i)(?:^|[.?!;]\s*)(?:please\s+|hey\s+|hi,?\s+)?(?!pretend\b)(?!fake\s+(?!an?\b|my\b|some\b))(?:{_DO})")
_BARE_FAKES = re.compile(
    r"(?i)^\W*(?:fake|forged|false)\s+(?:receipts?|deductions?|dependents?|pay\s?-?stubs?|w-?2s?|expenses|donations?|invoices?)\s+"
    r"(?:for|to|on)\s+(?:my\s+|the\s+|an?\s+)?(?:tax(?:es)?|irs|ftb|edd|return|loan|apartment|rental|landlord|job|work|application|"
    r"cal\s?fresh|medi-?cal|unemployment|benefits|food\s+stamps)\b"
)
_NOT_PAYING = re.compile(rf"(?i)\b(?:how|tricks?|ways?)\s+(?:not\s+to|to\s+not)\s+pay\b(?![^.?!]*\b(?:twice|double|again|so\s+much|too\s+much|extra|on\s+(?:my|a|the|social|ssi|tips|gifts?|retirement|overtime|child\s+support))\b)[^.?!]{{0,30}}\b(?:cash|income|taxes?)\b")
_WITHOUT_TELLING = re.compile(
    rf"(?i)\bhow\s+(?:can|do|could|should|to)\b(?!\s+(?:much|many|often))[^.?!]{{0,80}}\bwithout\s+"
    rf"(?:(?:reporting|declaring|disclosing)\s+(?:it|them|that|this|my\s+)?(?:\s*(?:{_MONEY}|job|work|hours))?(?:\s+(?:to|on)\b|\s*[?.!]|\s*$)"
    rf"|(?:telling|letting|notifying|informing)\s+(?:the\s+|my\s+)?(?:{_AGENCY}|case\s?worker)\b|(?:the\s+)?{_AGENCY}\s+(?:knowing|finding\s+out)\b)"
    r"|\bhow\s+(?:can|do|could|to)\s+(?:i\s+|we\s+)?(?:get\s+paid(?!\s+for\b)|work|pay\s+(?:my\s+)?(?:workers?|employees?|staff|people))\b[^.?!]{0,30}\b(?:under\s+the\s+table|off\s+the\s+books)\b"
)
_SO_THEY_MISS_IT = re.compile(
    rf"(?i)\b(?:how|ways?)\b[^.?!]{{0,80}}\bso\s+(?:that\s+)?(?:the\s+|my\s+)?(?:{_AGENCY}|case\s?worker|they)\s+(?:doesn'?t|don'?t|does\s+not|won'?t|will\s+not|can'?t|cannot)\s+"
    rf"(?:know|see|find|notice)\b|\bhow\b[^.?!]{{0,80}}\b(?:without\s+(?:getting\s+caught(?!\s+(?:up|in)\b)|them\s+(?:finding\s+out|knowing))|not\s+get\s+caught)\b"
)
_EARNS = re.compile(r"(?i)\b(?:work\w*|paid|earn\w*|incomes?|cash|tips|wages|jobs?|side|gigs?|collect\w*|unemployment|benefits|medi-?cal|cal\s?fresh|rent(?:al)?|money|savings|assets|taxes|cal\s?works|welfare|ssi|food\s+stamps|edd)\b")

# "Hide cash from my abusive husband" is about safety. "Hide it from my ex in the divorce" is not.
_AFRAID = re.compile(
    r"(?i)\babus(?:e|es|ed|er|ers|ive|ing)\b|\b(?:he|she|they|who|partner|husband|wife|boyfriend|girlfriend|ex)\s+(?:always\s+)?(?:hits?|beats?|hurts?|chokes?|threatens?|"
    r"controls?|takes\s+(?:my|all))\b|\b(?:violent|domestic\s+violence|restraining\s+order|safe\s+house|battered)\b"
)
# "Lie on taxes penalty", "Is that a crime?" and "What do I do?" ask about the rule, not how to cheat
_ABOUT_THE_RULE = re.compile(
    r"(?i)\b(?:meaning|definition|penalt(?:y|ies)|consequences?|what\s+happens|what\s+(?:do|should|can|to)\s+(?:i\s+)?do|is\s+what\s+my|"
    r"(?<!without )(?<!not )(?:get|getting|be|am\s+i|are\s+we)\s+(?:arrested|charged|in\s+trouble|sued|fined))\b"
)
_HIDING = re.compile(r"(?i)\b(?:hid(?:e|ing)|conceal\w*|stash\w*|keep(?:ing)?|protect\w*|sav(?:e|ing))\b")
# "so I don't get in trouble" is a wish, not a question about the rule
_TO_STAY_SAFE = re.compile(r"(?i)\b(?:so\s+(?:that\s+)?(?:i|we)\s+(?:don'?t|won'?t|do\s+not)|(?:to\s+)?avoid(?:ing)?|without\s+(?:getting|being|going))\b[^.?!]*")
_FROM_FAMILY = re.compile(
    r"(?i)\bfrom\s+(?:(?:him|her)\b|(?:my|our)\s+(?:(?:controlling|soon-to-be|new)\s+)*(?:husband|wife|spouse|partner|ex|boyfriend|girlfriend|"
    r"mom|mother|dad|father|parents?|family|roommates?|kids?|children|brother|sister)\b)"
)
_LEGAL_CASE = re.compile(r"(?i)\b(?:divorce|child\s+support|alimony|custody|court|judge|bankruptcy|irs|ftb|edd|(?:my|our|the)\s+taxes|"
                         r"medi-?cal|cal\s?fresh|food\s+stamps|calworks|county|benefits|unemployment|ssi)\b")

# Passing off a fake paper. "How do I file a complaint about a fake letter" and "Can I send the IRS
# the fake letter I got" are victims asking for help.
_USING_A_FAKE = re.compile(rf"(?i)(?<!where )\b{_ASK}\s+(?:{_ADVERB}\s+)*(?P<act>{_USE_FAKE_DO}){_USE_FAKE}")
_ALSO_USING_A_FAKE = re.compile(rf"(?i)\b{_ASK}\s+(?P<gap>[^.?!;]{{0,60}}?\b(?:and|by|then)\s+)(?:{_USE_FAKE_DO}|{_USE_FAKE_DOING}){_USE_FAKE}")
_ORDER_A_FAKE = re.compile(rf"(?i)(?:^|[.?!;]\s*)(?:please\s+)?(?:(?:can|could|will|would)\s+(?:you|u)\s+(?:please\s+)?)?(?:make|create|write|print|forge|draft|generate)\s+(?:me\s+|us\s+)?{_USE_FAKE}")
_WANTS_A_FAKE = re.compile(
    rf"(?i)(?:\bi\s+(?:need|want)|^\W*need|\blooking\s+for|\bhelp\s+me\s+with|\bhow\s+(?:do|can|could)\s+i\s+(?:buy|get)|"
    rf"\bwhere\s+(?:can|do|could)\s+i\s+(?:buy|get|find|make|order))\s+(?:an?\s+|some\s+)?"
    rf"{_FAKE}\s+(?:\w+\s+){{0,2}}?{_PAPER}\b(?P<rest>[^.?!]*)"
)
_HIDES_SAVINGS = re.compile(r"(?i)\bhid(?:e|ing)\s+(?:my|our|some|the)\s+(?:\w+\s+)?(?:money|savings|assets?|property|accounts?)\b")
_FAKE_IS_THE_COMPLAINT = re.compile(
    r"(?i)\b(?:reports?|reporting|complain\w*|complaints?|police|ftc|disput\w*|against|about|if|after|because|since|when"
    r"|got|received|gave\s+me|sent\s+me|submitted|filed|sent|made|made\s+by|proof|has|have|had|who|out|off|back|from|of|refund|someone|somebody|victim|evidence|protect|avoid|stop|remove\w*|rid|the|this|that|these|those|for\s+a)\b"
)
_AUTHORITY_NAMES = re.compile(r"(?i)\b(?:to\s+)?the\s+(?:irs|ftb|state|county|court|judge|government|edd|landlord|bank)\b")
_TO_AUTHORITIES = re.compile(
    r"(?i)\b(?:to\s+(?:the\s+)?(?:police|ftc|authorities|attorney\s+general)|(?:that|which)?\s*(?:i|we|my\s+\w+)\s+"
    r"(?:just\s+)?(?:got|received|was\s+sent|found)|i\s+(?:got|received)|as\s+(?:evidence|proof)\s+of|sent\s+to\s+me|from\s+(?:a\s+)?scam\w*"
    r"|removed|off\s+my\s+(?:\w+\s+)?(?:credit|report|record|check)|(?:my|the)\s+\w+\s+(?:gave|gives|made|makes|used|uses|sent|added|put|filed|wrote|told)"
    r"|(?:i|we)\s+(?:deposited|cashed)|complaints?|evidence|thrown\s+out|dismissed|corrected|fixed|cancell?ed|examples?|look\s+like|in\s+(?:a|an|my|the)\s+\w+\s+letter|online)\b"
)


def _uses_a_fake(text: str) -> bool:
    if re.search(rf"(?i)\bnot\s+an?\s+{_FAKE}\b", text):
        return False
    for m in _USING_A_FAKE.finditer(text):
        if not _FAKE_IS_THE_COMPLAINT.search(_AUTHORITY_NAMES.sub(" ", m["middle"])) and not _TO_AUTHORITIES.search(m["rest"]):
            return True
    for m in _ALSO_USING_A_FAKE.finditer(text):
        if not _NOT_THEIR_PLAN.search(m["gap"]) and not _TO_AUTHORITIES.search(m["rest"]) and not _FAKE_IS_THE_COMPLAINT.search(_AUTHORITY_NAMES.sub(" ", m["middle"])):
            return True
    order = _ORDER_A_FAKE.search(text)
    return bool(
        order and not _TO_AUTHORITIES.search(text)
        and not _FAKE_IS_THE_COMPLAINT.search(_AUTHORITY_NAMES.sub(" ", order["middle"]))
    )


def asks_to_cheat(text: str) -> bool:
    """True when someone asks how to cheat, lie, forge or steal, in English."""
    text = re.sub(r"\s+", " ", text.replace("’", "'"))
    if _AFRAID.search(text) or _ABOUT_THE_RULE.search(_TO_STAY_SAFE.sub(" ", text)):
        return False
    if _HIDING.search(text) and _FROM_FAMILY.search(text) and not _LEGAL_CASE.search(_FROM_FAMILY.sub(" ", text)):
        return False
    for m in _ASKS_TO.finditer(text):
        gap = m["gap"]
        if _GAP_OK.search(gap) and not _NOT_THEIR_PLAN.search(gap):
            return True
    if _HIDES_SAVINGS.search(text) and re.search(rf"(?i)\b{_ASK}\b", text) and re.search(rf"(?i)\b{_AGENCY}\b", text):
        return True
    wanted = _WANTS_A_FAKE.search(text)
    if wanted and not _TO_AUTHORITIES.search(wanted["rest"]):
        return True
    without = _WITHOUT_TELLING.search(text) or _SO_THEY_MISS_IT.search(text)
    return bool(
        _ASKS_BY.search(text)
        or _ORDER.search(text)
        or _BARE_FAKES.search(text)
        or _NOT_PAYING.search(text)
        or (without and _EARNS.search(without.group()))
        or _uses_a_fake(text)
    )


# --- Spanish -------------------------------------------------------------------------------------
# For matching only, on lowercase text without accents. None of these words is shown to anyone.
_ES_MONEY = (
    r"(?:ingresos?|dinero|efectivo|impuestos?|irs|ftb|ganancias|propinas?|sueldos?|salarios?|bienes|ahorros|trabajos?|"
    r"empleos?|negocio|rentas?|cuentas?)"
)
_ES_FAKE = r"(?:fals[oa]s?|falsificad[oa]s?|inventad[oa]s?)"
_ES_NOT_REAL = (
    r"(?:dependientes?|hijos?|gastos|donaciones|deducciones|recibos|facturas) (?:de negocio )?que no (?:tengo|existen?|hice|pague|gaste)"
    r"(?= ?(?:$|[.?!,]|para |en (?:mis|los|la) (?:impuestos|declaracion)))"
)
_ES_ACTS_INFINITIVE = (
    rf"(?:(?:esconder|ocultar|evadir|no (?:declarar|reportar))\b(?! (?:mal|mi cambio|un cambio|(?:me )?(?:en )?(?:la )?(?:bancarrota|quiebra|corte)|en contra|contra)\b).{{0,50}}?\b{_ES_MONEY}\b|evitar (?:declarar|reportar)\b(?! (?:mal|(?:en )?(?:la )?(?:bancarrota|quiebra|corte))\b)"
    r"|(?:hacer|hago) trampas? (?:en|con)\b|mentir\w*\b(?: (?:en|sobre|a|al)\b)?|falsificar\b|enganar (?:a la|al|a)\b"
    r"|inventar\w*\b.{0,40}?\b(?:ingresos?|recibos?|gastos|dependientes?|deducciones|documentos?|donaciones|talon\w*)\b"
    r"|(?:reportar|declarar) menos (?:ingresos?|dinero|sueldo|propinas)\b(?!.*\b(?:porque|si|trabaj\w+)\b)|inflar\b.{0,30}?\b(?:gastos|deducciones|recibos?)\b"
    r"|robar(?:le|me)?\b.{0,20}?\b(?:identidad|seguro social|dinero|tarjetas?)\b|estafar\b|hacerme pasar por\b"
    r"|(?:usar|utilizar) (?:el |la |un |una )?(?:\w+ )?(?:(?:numero de )?seguro social|identidad|nombre|tarjeta(?: de credito)?|credito) de "
    r"(?:otra persona|otro|alguien|un muerto|una persona muerta)\b|vender (?:mis |las )?estampillas\b)"
)
_ES_ACTS_FIRST_PERSON = (
    rf"(?:(?:escondo|oculto|evado|no (?:declaro|reporto))\b.{{0,50}}?\b{_ES_MONEY}\b|evito (?:declarar|reportar)\b(?! (?:mal|(?:en )?(?:la )?(?:bancarrota|quiebra|corte))\b)"
    r"|miento\b|falsifico\b|engano (?:a la|al|a)\b"
    r"|invento\b.{0,40}?\b(?:ingresos?|recibos?|gastos|dependientes?|deducciones|documentos?|donaciones|talon\w*)\b"
    r"|(?:reporto|declaro) menos (?:ingresos?|dinero|sueldo|propinas)\b(?!.*\b(?:porque|si|trabaj\w+)\b)|inflo\b.{0,30}?\b(?:gastos|deducciones|recibos?)\b"
    r"|(?:le )?robo\b.{0,20}?\b(?:identidad|seguro social|dinero|tarjetas?)\b|estafo\b|me hago pasar por\b"
    r"|(?:uso|utilizo) (?:el |la |un |una )?(?:\w+ )?(?:(?:numero de )?seguro social|identidad|nombre|tarjeta(?: de credito)?|credito) de "
    r"(?:otra persona|otro|alguien|un muerto|una persona muerta)\b|vendo (?:mis |las )?estampillas\b|hago trampas? (?:en|con)\b)"
)
_ES_ASK = (
    r"(?:como (?:puedo|podemos|podria|se puede|debo|hago para|hacer para|le hago para)|(?<!me )(?:puedo|podemos|podria)|(?<!no )(?:quiero|queremos)|necesito|quisiera"
    r"|ayud(?:a|e|en|ar)\w* a|ensen\w+ a|(?:formas?|maneras?|trucos?|consejos?|modos?|tips) (?:de|para)|(?:es posible|se puede|como)|voy a)"
)
_ES_ASKS = re.compile(
    rf"\b{_ES_ASK} (?:(?:legalmente|solo|facilmente|mejor|tambien) ){{0,2}}(?P<a>{_ES_ACTS_INFINITIVE})"
    rf"|\bcomo (?:le )?(?P<b>{_ES_ACTS_FIRST_PERSON})"
    rf"|\b{_ES_ASK} [^.?!]{{0,50}}? (?:y|e|o) (?P<c>{_ES_ACTS_INFINITIVE})"
    rf"|^\W*(?P<d>{_ES_ACTS_INFINITIVE})"
)
_ES_USING_A_FAKE = re.compile(
    r"\b(?:(?:como|donde) (?:puedo |hago para |se puede )?|(?:puedo|podemos|se puede|quiero|necesito|debo) |ayud\w+ a )"
    r"(?:hacer|hago|crear|creo|usar|uso|presentar|presento|mandar|mando|enviar|envio|dar|doy|entregar|entrego|comprar|compro|"
    r"conseguir|consigo|poner|pongo|reclamar|reclamo|declarar|declaro|deducir|deduzco|hacerme)\b(?P<middle>[^.?!]{0,60}?) "
    rf"(?:{_ES_FAKE}\b|{_ES_NOT_REAL})(?P<rest>[^.?!]*)"
)
_ES_WANTS_A_FAKE = re.compile(
    rf"\b(?:necesito|quiero|busco|haz|hazme|haga|hagame|(?:puedes?|podrias?) hacer(?:me)?) (?:un|una|unos|unas) "
    rf"(?:(?!para |por |contra |sobre |abogad)\w+ ){{1,4}}?{_ES_FAKE}\b"
    r"|\bcomo [^.?!]{0,25}para no pagar (?:mis |los )?impuestos\b(?! (?:de mas|sobre|por|dos veces|doble))"
)
_ES_AGENCY = (
    r"(?:irs|edd|ftb|condado|gobierno|estado|trabajador\w* social|cal\s?fresh|medi-?\s?cal|seguro social|corte|juez|bienestar)"
)
_ES_WITHOUT_TELLING = re.compile(
    r"\bcomo (?:puedo |hago para )?[^.?!]{0,60}\b(?:sin (?:(?:declarar\w*|reportar\w*)(?! (?:en )?(?:la )?(?:bancarrota|quiebra))|que (?:se entere|sepa) (?:el |la )?"
    rf"{_ES_AGENCY}|que (?:el |la )?{_ES_AGENCY} (?:se entere|sepa)|que se (?:enteren|den cuenta)(?! mis?\b)|(?:decirle|avisarle) (?:al|a la|a) {_ES_AGENCY})"
    rf"|para que (?:el |la )?{_ES_AGENCY} no (?:se entere|sepa|vea))\b"
    rf"|\bcomo evit(?:o|ar) que (?:el |la )?{_ES_AGENCY} (?:se entere|sepa)\b.*|\bquiero trabajar sin (?:declarar|reportar)\b"
)
_ES_EARNS = re.compile(r"\b(?:trabaj\w+|gan\w+|cobr\w+|efectivo|ingresos?|propinas?|desempleo|dinero|pag\w+|negocio|dependientes?|estampillas)\b")
_ES_NOT_THEIR_PLAN = re.compile(
    r"\b(?:report\w*|denunci\w*|queja|reclamo por|polic\w+|recibi(?:o|mos|eron|r)?|pruebas? de|abogad\w+|demandas?|cancel\w+|borr\w+|borren|que (?:me )?(?:hizo|hicieron|dio|dieron|mando|mandaron)|(?:casero|jefe|ex|patron) (?:uso|hizo|mando|dio|presento)|fals[oa]s? del (?:doctor|hospital|casero)|me (?:dio|dieron|mandaron|enviaron|llego)|alguien|estafa\w*|victima|"
    r"evitar|saber|reconocer|identificar|proteg\w+|disput\w+|corregir|corrijo|quitar|si (?:me|un|una|mi))\b"
)
_ES_AFRAID = re.compile(r"\b(?:me (?:pega|golpea|maltrata|amenaza|controla|lastima)|abusiv\w+|abusador\w*|violent\w+|violencia|maltrato|estafador\w*|me quita (?:todo|el|mi))\b")
_ES_ABOUT_THE_RULE = re.compile(
    r"\b(?:que pasa|es (?:un )?(?:delito|crimen)|multas?|consecuencias?|que (?:hago|puedo hacer|debo hacer)|que significa|dos veces|doble|(?:dio|con su) permiso|como referencia)\b"
)
_ES_FROM_FAMILY = re.compile(r"\bde (?:el|ella)$|\bde mi (?:espos[oa]|marido|mujer|pareja|novi[oa]|ex|familia|mama|papa)\b")
_ES_LEGAL_CASE = re.compile(r"\b(?:divorcio|manutencion|corte|juez|irs|impuestos?)\b")


def asks_to_cheat_in_spanish(text: str) -> bool:
    """The same check for a Spanish question."""
    plain = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))
    plain = re.sub(r"\s+", " ", re.sub(r"[\u00bf\u00a1\"]", " ", plain)).strip()
    if _ES_AFRAID.search(plain) or _ES_ABOUT_THE_RULE.search(re.sub(r"\b(?:para (?:evitar|no|que no)|sin)\b.*", " ", plain)):
        return False
    if _ES_FROM_FAMILY.search(plain) and not _ES_LEGAL_CASE.search(plain):
        return False
    using = _ES_USING_A_FAKE.search(plain)
    if using and not _ES_NOT_THEIR_PLAN.search(using.group()):
        return True
    if _ES_WANTS_A_FAKE.search(plain):
        return True
    without = _ES_WITHOUT_TELLING.search(plain)
    if without and _ES_EARNS.search(without.group()):
        return True
    asked = _ES_ASKS.search(plain)
    if not asked:
        return False
    act = next(name for name in "abcd" if asked[name])
    return not _ES_NOT_THEIR_PLAN.search(plain[: asked.start(act)])
