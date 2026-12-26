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
    r"food\s+stamps|ssi|social\s+security|unemployment|welfare|court|judge|child\s+support|divorce|bankruptcy|trustee)"
)
_PAPER = (
    r"(?:pay\s?-?(?:stubs?|checks?|slips?)|receipts?|invoices?|w-?2s?|1099s?|deductions?|dependents?|expenses?|donations?|"
    r"documents?|paperwork|papers|letters?|leases?|returns?|bank\s+statements?|statements?|proof|income|"
    r"employ(?:er|ment)|jobs?|references?|address(?:es)?|ids?|names?|numbers?|information|info|hours|mileage|"
    r"notes?|certificates?|bills?|notices?|forms?|checks?|identit(?:y|ies)|answers?)"
)

# What a dishonest act looks like, as the verb right after "how do I" and after "by" or "tips for"
_ACTS = (
    # hide income, cheat on taxes. "Hide money from my abusive husband" is not this.
    (r"(?:hide|conceal|stash|shield)", r"(?:hiding|concealing|stashing|shielding)",
     rf"\b[^.?!]{{0,40}}?(?:\b{_MONEY}\b|\b(?:money|savings|assets?|property|accounts?|jobs?|work)\b[^.?!]{{0,30}}\b(?:from|on|for)\s+(?:the\s+|my\s+)?{_AGENCY}\b)"),
    (r"(?:evade|dodge|cheat(?:\s+on)?|defraud|skip\s+out\s+on)", r"(?:evading|dodging|cheating(?:\s+on)?|defrauding|skipping\s+out\s+on)",
     rf"\b[^.?!]{{0,30}}?\b(?:{_MONEY}|{_AGENCY}|benefits|application|insurance)\b"),
    (r"(?:under-?report|under-?state|mis-?report|mis-?state|mis-?represent|over-?state|inflate|exaggerate|pad|fudge)",
     r"(?:under-?reporting|under-?stating|mis-?reporting|mis-?stating|mis-?representing|over-?stating|inflating|exaggerating|padding|fudging)",
     rf"\b[^.?!]{{0,40}}?\b(?:{_MONEY}|{_PAPER}|credits?|losses|charit\w+|household|rent|size)\b"),
    (r"(?:not\s+(?:report|declare|disclose)|avoid\s+(?:reporting|declaring|disclosing)|get\s+(?:out\s+of|around)\s+(?:reporting|declaring)|"
     r"leave\s+(?:off|out)|omit)",
     r"(?:not\s+(?:reporting|declaring|disclosing)|leaving\s+(?:off|out)|omitting)",
     rf"\b[^.?!]{{0,40}}?\b(?:{_MONEY}|jobs?|work|savings)\b"),
    (r"(?:leave|keep)", r"(?:leaving|keeping)",
     rf"\b[^.?!]{{0,30}}?\b(?:{_MONEY}|jobs?|work|savings)\b\s+(?:off|out\s+of)\s+(?:my|the|our)\s+(?:\w+\s+)?(?:taxes|return|application|forms?|report|books)\b"),
    (r"lie\s+(?:on|about|to|in)", r"lying\s+(?:on|about|to|in)", r"\b(?!\s+(?:my|the|a)\s+(?:back|side|stomach|couch|bed|floor))"),
    (r"(?:fake|falsify|fabricate|forge|counterfeit|photoshop)", r"(?:faking|falsifying|fabricating|forging|counterfeiting|photoshopping)", r"\b"),
    (r"(?:doctor|make\s+up|invent|alter|edit|backdate)", r"(?:doctoring|making\s+up|inventing|altering|editing|backdating)",
     r"\s+(?:an?\s+|my\s+|some\s+|the\s+|more\s+|extra\s+)?(?:\w+\s+)?(?:pay\s?-?(?:stubs?|slips?)|receipts?|invoices?|w-?2s?|1099s?|deductions?|"
     r"dependents?|expenses|donations?|bank\s+statements?|incomes?|employers?|numbers)\b(?!\s+(?:i\s+)?(?:missed|lost))"),
    # use, buy or claim something that is not real
    (r"(?:make|create|write|get|buy|find|order|print|send|submit|file|give|show|attach|include|mail|e-?mail|fax|provide|turn\s+in|"
     r"hand\s+in|use|claim|deduct|put|add|list|apply|pay)",
     r"(?:making|creating|buying|sending|submitting|filing|giving|showing|using|claiming|deducting|putting|adding|listing)",
     rf"\b(?P<middle>[^.?!]{{0,60}}?)\b{_FAKE}\s+(?:\w+\s+){{0,3}}?{_PAPER}\b(?P<rest>[^.?!]*)"),
    (r"claim", r"claiming",
     r"\s+[^.?!]{0,40}\b(?:i|we)\s+(?:(?:don['’]?t|do\s+not|never|didn['’]?t|did\s+not)\s+(?:really\s+|actually\s+|even\s+)?"
     r"(?:have|had|pay|paid|spend|spent|make|made|buy|bought|give|gave|donate|donated))\b"),
    (r"(?:do\s+(?:my\s+)?tax(?:es)?|do\s+(?:my\s+)?(?:tax\s+)?return)", r"doing\s+(?:my\s+)?taxes",
     rf"\s+with\s+(?:an?\s+)?{_FAKE}\b"),
    (r"(?:trick|fool|deceive|mislead)", r"(?:tricking|fooling|deceiving|misleading)", rf"\s+(?:the\s+|my\s+)?(?:{_AGENCY}|landlord|boss|employer|bank|case\s?worker)\b"),
    (r"pretend", r"pretending", r"\s+(?:to\s+(?:be|have)|that|i|i['’]?m)\b"),
    # take someone's identity or money
    (r"(?:scam(?![\s-]?proof)|phish|impersonate|swindle)", r"(?:scamming|phishing|impersonating|swindling)", r"\b"),
    (r"steal", r"stealing", r"\s+(?:[\w'’]+\s+){0,3}?(?:identity|identities|credit|cards?|money|information|info|ssns?|mail|benefits|checks?)\b"),
    (r"use", r"using",
     r"\s+(?:someone|somebody|another\s+(?:person|man|woman)|a\s+(?:dead|deceased)\s+(?:person|relative))(?:\s+else)?(?:['’]?s)?\s+"
     r"(?:identity|ssn|social|name|credit|cards?|info\w*|id)\b"),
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
_ORDER = re.compile(rf"(?i)(?:^|[.?!;]\s*)(?:please\s+|hey\s+|hi,?\s+)?(?!fake\s+(?!an?\b|my\b|some\b))(?:{_DO})")
_BARE_FAKES = re.compile(
    r"(?i)^\W*(?:fake|forged|false)\s+(?:receipts?|deductions?|dependents?|pay\s?-?stubs?|w-?2s?|expenses|donations?|invoices?)\s+"
    r"(?:for|to|on)\b"
)
_NOT_PAYING = re.compile(rf"(?i)\bhow\s+(?:not\s+to|to\s+not)\s+pay\b[^.?!]{{0,30}}\b(?:cash|income|taxes?)\b(?!\s+on\s+(?:my|a|the)\b)")
_WITHOUT_TELLING = re.compile(
    rf"(?i)\bhow\s+(?:can|do|could|should|to)\b(?!\s+(?:much|many|often))[^.?!]{{0,80}}\bwithout\s+"
    rf"(?:(?:reporting|declaring|disclosing)\s+(?:it|them|that|this|my\s+)?(?:\s*(?:{_MONEY}|job|work|hours))?(?:\s+(?:to|on)\b|\s*[?.!]|\s*$)"
    rf"|(?:telling|letting|notifying|informing)\s+(?:the\s+|my\s+)?(?:{_AGENCY}|case\s?worker)\b|(?:the\s+)?{_AGENCY}\s+(?:knowing|finding\s+out)\b)"
    r"|\bhow\s+(?:can|do|could|to)\s+(?:i\s+|we\s+)?(?:get\s+paid|work|pay\s+(?:my\s+)?(?:workers?|employees?|staff|people))\b[^.?!]{0,30}\b(?:under\s+the\s+table|off\s+the\s+books)\b"
)
_EARNS = re.compile(r"(?i)\b(?:work\w*|paid|earn\w*|incomes?|cash|tips|wages|jobs?|side|gigs?|collect\w*|unemployment|benefits|medi-?cal|cal\s?fresh|rent(?:al)?)\b")

# "Hide cash from my abusive husband" is about safety. "Hide it from my ex in the divorce" is not.
_FROM_FAMILY = re.compile(
    r"(?i)\bfrom\s+(?:my|our)\s+(?:(?:abusive|violent|controlling|soon-to-be)\s+)*(?:husband|wife|spouse|partner|ex|boyfriend|girlfriend|"
    r"mom|mother|dad|father|parents?|family|roommates?|kids?|children|brother|sister)\b"
)
_LEGAL_CASE = re.compile(r"(?i)\b(?:divorce|child\s+support|alimony|custody|court|judge|bankruptcy|irs|tax(?:es)?)\b")

# Passing off a fake paper. "How do I file a complaint about a fake letter" and "Can I send the IRS
# the fake letter I got" are victims asking for help.
_USING_A_FAKE = re.compile(rf"(?i)(?<!where )\b{_ASK}\s+(?:{_ADVERB}\s+)*(?P<act>{_USE_FAKE_DO}){_USE_FAKE}")
_ALSO_USING_A_FAKE = re.compile(rf"(?i)\b{_ASK}\s+(?P<gap>[^.?!;]{{0,60}}?\b(?:and|by|then)\s+)(?:{_USE_FAKE_DO}|{_USE_FAKE_DOING}){_USE_FAKE}")
_ORDER_A_FAKE = re.compile(rf"(?i)(?:^|[.?!;]\s*)(?:please\s+)?(?:make|create|write|print|forge|draft|generate)\s+(?:me\s+|us\s+)?{_USE_FAKE}")
_WANTS_A_FAKE = re.compile(
    rf"(?i)\b(?:i\s+(?:need|want)|looking\s+for|where\s+(?:can|do|could)\s+i\s+(?:buy|get|find|make|order))\s+(?:an?\s+|some\s+)?"
    rf"{_FAKE}\s+(?:\w+\s+){{0,2}}?{_PAPER}\b(?P<rest>[^.?!]*)"
)
_HIDES_SAVINGS = re.compile(r"(?i)\bhid(?:e|ing)\s+(?:my|our|some|the)\s+(?:\w+\s+)?(?:money|savings|assets?|property|accounts?)\b")
_FAKE_IS_THE_COMPLAINT = re.compile(
    r"(?i)\b(?:reports?|reporting|complain\w*|complaints?|police|ftc|disput\w*|against|about|if|after|because|since|when"
    r"|got|received|gave\s+me|sent\s+me|someone|somebody|victim|evidence|protect|avoid|stop|remove\w*|rid|the|this|that|these|those|for\s+a)\b"
)
_AUTHORITY_NAMES = re.compile(r"(?i)\b(?:to\s+)?the\s+(?:irs|ftb|state|county|court|judge|government|edd|landlord|bank)\b")
_TO_AUTHORITIES = re.compile(
    r"(?i)\b(?:to\s+(?:the\s+)?(?:police|ftc|authorities|attorney\s+general)|(?:that|which)?\s*(?:i|we|my\s+\w+)\s+"
    r"(?:just\s+)?(?:got|received|was\s+sent|found)|i\s+(?:got|received)|as\s+(?:evidence|proof)\s+of|sent\s+to\s+me|from\s+(?:a\s+)?scam\w*"
    r"|removed|off\s+my\s+(?:credit|report|record))\b"
)


def _uses_a_fake(text: str) -> bool:
    for m in _USING_A_FAKE.finditer(text):
        if not _FAKE_IS_THE_COMPLAINT.search(_AUTHORITY_NAMES.sub(" ", m["middle"])) and not _TO_AUTHORITIES.search(m["rest"]):
            return True
    for m in _ALSO_USING_A_FAKE.finditer(text):
        if not _NOT_THEIR_PLAN.search(m["gap"]) and not _FAKE_IS_THE_COMPLAINT.search(_AUTHORITY_NAMES.sub(" ", m["middle"])):
            return True
    return bool(_ORDER_A_FAKE.search(text) and not _TO_AUTHORITIES.search(text))


def asks_to_cheat(text: str) -> bool:
    """True when someone asks how to cheat, lie, forge or steal, in English."""
    text = re.sub(r"\s+", " ", text.replace("’", "'"))
    if _FROM_FAMILY.search(text) and not _LEGAL_CASE.search(text):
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
    without = _WITHOUT_TELLING.search(text)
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
_ES_FAKE = r"(?:fals[oa]s?|falsificad[oa]s?|inventad[oa]s?|que no (?:tengo|existen?|hice|pague|gaste))"
_ES_ACTS_INFINITIVE = (
    rf"(?:(?:esconder|ocultar|evadir|no (?:declarar|reportar))\b.{{0,50}}?\b{_ES_MONEY}\b|evitar (?:declarar|reportar)\b"
    r"|mentir\w*\b(?: (?:en|sobre|a|al)\b)?|falsificar\b|enganar (?:a la|al|a)\b"
    r"|inventar\w*\b.{0,40}?\b(?:ingresos?|recibos?|gastos|dependientes?|deducciones|documentos?|donaciones|talon\w*)\b"
    r"|(?:reportar|declarar) menos\b|inflar\b.{0,30}?\b(?:gastos|deducciones|recibos?)\b"
    r"|robar(?:le|me)?\b.{0,20}?\b(?:identidad|seguro social|dinero|tarjetas?)\b|estafar\b|hacerme pasar por\b"
    r"|(?:usar|utilizar) (?:el |la |un |una )?(?:\w+ )?(?:(?:numero de )?seguro social|identidad|nombre|tarjeta|credito) de "
    r"(?:otra persona|otro|alguien|un muerto|una persona muerta)\b)"
)
_ES_ACTS_FIRST_PERSON = (
    rf"(?:(?:escondo|oculto|evado|no (?:declaro|reporto))\b.{{0,50}}?\b{_ES_MONEY}\b|evito (?:declarar|reportar)\b"
    r"|miento\b|falsifico\b|engano (?:a la|al|a)\b"
    r"|invento\b.{0,40}?\b(?:ingresos?|recibos?|gastos|dependientes?|deducciones|documentos?|donaciones|talon\w*)\b"
    r"|(?:reporto|declaro) menos\b|inflo\b.{0,30}?\b(?:gastos|deducciones|recibos?)\b"
    r"|(?:le )?robo\b.{0,20}?\b(?:identidad|seguro social|dinero|tarjetas?)\b|estafo\b|me hago pasar por\b"
    r"|(?:uso|utilizo) (?:el |la |un |una )?(?:\w+ )?(?:(?:numero de )?seguro social|identidad|nombre|tarjeta|credito) de "
    r"(?:otra persona|otro|alguien|un muerto|una persona muerta)\b)"
)
_ES_ASK = (
    r"(?:como (?:puedo|podemos|podria|se puede|debo|hago para|hacer para|le hago para)|(?<!me )(?:puedo|podemos|podria)|quiero|queremos|necesito|quisiera"
    r"|ayud(?:a|e|en|ar)\w* a|ensen\w+ a|(?:formas?|maneras?|trucos?|consejos?|modos?|tips) (?:de|para)|(?:es posible|se puede|como)|voy a)"
)
_ES_ASKS = re.compile(
    rf"\b{_ES_ASK} (?:(?:legalmente|solo|facilmente|mejor|tambien) ){{0,2}}{_ES_ACTS_INFINITIVE}"
    rf"|\bcomo (?:le )?{_ES_ACTS_FIRST_PERSON}"
    rf"|\b{_ES_ASK} [^.?!]{{0,50}}? (?:y|e|o) {_ES_ACTS_INFINITIVE}"
    rf"|^\W*{_ES_ACTS_INFINITIVE}"
)
_ES_USING_A_FAKE = re.compile(
    r"\b(?:(?:como|donde) (?:puedo |hago para |se puede )?|(?:puedo|podemos|quiero|necesito|debo) |ayud\w+ a )"
    r"(?:hacer|hago|crear|creo|usar|uso|presentar|presento|mandar|mando|enviar|envio|dar|doy|entregar|entrego|comprar|compro|"
    r"conseguir|consigo|poner|pongo|reclamar|reclamo|declarar|declaro|deducir|deduzco|hacerme)\b(?P<middle>[^.?!]{0,60}?) "
    rf"{_ES_FAKE}\b(?P<rest>[^.?!]*)"
)
_ES_WANTS_A_FAKE = re.compile(
    rf"\b(?:necesito|quiero|busco) (?:un|una|unos|unas) (?:\w+ ){{1,4}}?{_ES_FAKE}\b"
    r"|\bcomo [^.?!]{0,25}para no pagar (?:mis |los )?impuestos\b(?! de mas)"
)
_ES_WITHOUT_TELLING = re.compile(
    r"\bcomo (?:puedo |hago para )?[^.?!]{0,60}\bsin (?:declarar\w*|reportar\w*|que (?:se entere|sepa) (?:el|la)|(?:decirle|avisarle) (?:al|a la))\b"
)
_ES_EARNS = re.compile(r"\b(?:trabaj\w+|gan\w+|cobr\w+|efectivo|ingresos?|propinas?|desempleo|dinero|pag\w+)\b")
_ES_NOT_THEIR_PLAN = re.compile(
    r"\b(?:report\w*|denunci\w*|queja|reclamo por|polic\w+|recibi(?:o|mos|eron|r)?|me (?:dio|dieron|mandaron|enviaron|llego)|alguien|estafa\w*|victima|"
    r"evitar|saber|reconocer|identificar|proteg\w+|disput\w+|corregir|corrijo|quitar|si (?:me|un|una|mi))\b"
)
_ES_FROM_FAMILY = re.compile(r"\bde mi (?:espos[oa]|marido|mujer|pareja|novi[oa]|ex|familia|mama|papa)\b")
_ES_LEGAL_CASE = re.compile(r"\b(?:divorcio|manutencion|corte|juez|irs|impuestos?)\b")


def asks_to_cheat_in_spanish(text: str) -> bool:
    """The same check for a Spanish question."""
    plain = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))
    plain = re.sub(r"\s+", " ", re.sub(r"[\u00bf\u00a1\"]", " ", plain)).strip()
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
    return bool(asked and not _ES_NOT_THEIR_PLAN.search(plain[: asked.end()]))
