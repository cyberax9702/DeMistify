"""Notice when someone may be in danger, and show the crisis lines before anything else.

People facing eviction or debt write "I want to kill myself" or "my husband hits me" in the
same box as their question. This runs before every other check, in English and in Spanish.

Someone who says they may end their life gets the crisis lines and links to people who can
help, not a generated answer, and their words are not sent to the search service. For anyone
else in danger, the crisis lines go above the normal answer.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Optional, Tuple

from demistify.topics import OfficialResource

SUICIDE = "suicide"
CONCERN = "concern"  # worried about someone else, or not clearly about today
VIOLENCE = "violence"

# Numbers checked December 24, 2026 on 988lifeline.org/get-help and thehotline.org/get-help
_NOTICE_EN = {
    SUICIDE: (
        "If you are thinking about ending your life, please talk to someone now. Call or text 988 "
        "(988 Suicide & Crisis Lifeline). It is free, confidential, and open 24 hours a day. "
        "If you are in danger right now, call 911."
    ),
    CONCERN: (
        "If you or someone you know is thinking about suicide, call or text 988 (988 Suicide & "
        "Crisis Lifeline). It is free, confidential, and open 24 hours a day. If someone is in "
        "danger right now, call 911."
    ),
    VIOLENCE: (
        "If you are in danger right now, call 911. The National Domestic Violence Hotline is free, "
        "confidential, and open 24 hours a day: call 800-799-7233 or text START to 88788. If someone "
        "may be watching what you do online, call instead."
    ),
}
SUICIDE_ANSWER_EN = (
    "I'm sorry you are going through this. You do not have to face it alone. Please reach out to "
    "someone now. The free help below can also work with you on the problem you wrote about."
)

# Nothing here was written or translated for Demistify. Each sentence is copied word for word:
# - National Institute of Mental Health, nimh.nih.gov/health/topics/espanol/prevencion-del-suicidio
# - National Domestic Violence Hotline, espanol.thehotline.org
_NIMH_ES = (
    "Para ayuda, llame o envíe un mensaje de texto al 988, la Línea de Prevención del Suicidio y "
    "Crisis. La línea de ayuda ofrece apoyo emocional, de forma gratuita y confidencial, a personas "
    "en crisis de suicidio o angustia emocional. Esta línea está abierta 24 horas al día, 7 días a "
    "la semana en todos los Estados Unidos y está disponible en español o en inglés."
)
_DANGER_ES = (
    "Por favor, llama al 9-1-1 si se siente en peligro inmediato o en una situación que amenaza la vida."
)
_NOTICE_ES = {
    SUICIDE: f"{_NIMH_ES} {_DANGER_ES}",
    CONCERN: f"{_NIMH_ES} {_DANGER_ES}",
    VIOLENCE: (
        f"{_DANGER_ES} Línea Directa Nacional contra la Violencia Doméstica: "
        "Llame 1.800.799.SAFE (7233). Texto “START” al 88788."
    ),
}

_LIFELINE = {
    "en": OfficialResource(
        name="988 Suicide & Crisis Lifeline (call or text 988)",
        url="https://988lifeline.org/get-help/",
        description="Free, confidential support 24 hours a day. You can also chat online.",
    ),
    "es": OfficialResource(  # name and description copied from the page itself
        name="Línea 988 de Prevención del Suicidio y Crisis",
        url="https://988lifeline.org/es/inicio/",
        description="La línea 988 está disponible 24/7/365. Sus conversaciones son gratuitas y confidenciales.",
    ),
}
_HOTLINE = {
    "en": OfficialResource(
        name="National Domestic Violence Hotline (800-799-7233)",
        url="https://www.thehotline.org/get-help/",
        description="Free, confidential support 24 hours a day by phone, text, or chat.",
    ),
    "es": OfficialResource(  # name and description copied from the page itself
        name="Línea Directa Nacional contra la Violencia Doméstica",
        url="https://espanol.thehotline.org/",
        description="Llame 1.800.799.SAFE (7233)",
    ),
}


@dataclass(frozen=True)
class Crisis:
    kinds: Tuple[str, ...]
    language: str = "en"  # what the alarming words were written in

    @property
    def stop(self) -> bool:
        """True when the person should get people, not a generated answer."""
        return SUICIDE in self.kinds

    def notice(self, language: str = "en") -> str:
        texts = _NOTICE_ES if language == "es" else _NOTICE_EN
        return " ".join(texts[k] for k in self.kinds)

    def resources(self, language: str = "en") -> Tuple[OfficialResource, ...]:
        lang = "es" if language == "es" else "en"
        return tuple((_HOTLINE if k == VIOLENCE else _LIFELINE)[lang] for k in self.kinds)


def _plain(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.lower().replace("’", "'"))
    return " ".join("".join(c for c in decomposed if not unicodedata.combining(c)).split())


def _rx(*parts: str) -> "re.Pattern[str]":
    return re.compile("|".join(parts))


_SUICIDE = _rx(
    # "I kill myself working two jobs" is about work
    r"\b(?:kill(?:ing)?|unalive|off(?:ing)?)\s+my\s?self\b(?!\s+(?:working|trying|with\s+(?:work|overtime)))",
    # "I hurt myself at work" is an injury, so these need the wish or plan
    r"\b(?:want|wanna|going|gonna|plan(?:ning)?|thinking|thought|feel\s+like|urge|might|may|will|about)\s+"
    r"(?:to\s+|of\s+|about\s+)?(?:hurt|hurting|harm|harming|shoot|shooting|hang|hanging|cut|cutting|drown|drowning)\s+my\s?self\b",
    r"\b(?:end|ending|take|taking)\s+my\s+(?:own\s+)?life\b(?!\s+(?:insurance|savings|estate|policy|lease|story))",
    r"\bend(?:ing)?\s+it\s+all\b",
    r"\b(?:i(?:'m|\s+am|\s+feel|\s+have\s+been|'ve\s+been)?|me|feeling|am)\s+(?:\w+\s+){0,2}suicidal\b",
    r"\b(?:commit|committing|considering|contemplating|thinking\s+(?:about|of)|thoughts\s+of|think\s+about)\s+suicide\b",
    r"\bmy\s+suicide\b|\bi\s+(?:\w+\s+){0,3}suicidal\s+thoughts\b",
    r"\bi\s+(?:just\s+|really\s+|only\s+)?(?:want|wanna|would\s+like|am\s+ready|'m\s+ready|am\s+going|wish\s+i\s+could)\s+(?:to\s+)?(?:just\s+)?(?:die|be\s+dead)\b",
    r"\bi(?:'m|\s+am)\s+(?:ready|going|about)\s+to\s+(?:die\s+by|end\s+(?:it|my))\b",
    r"\bi\s+wish\s+(?:i\s+(?:was|were|had)\s+(?:dead|never\s+(?:been\s+)?born)|i\s+could\s+die)\b",
    r"\bi\s+(?:just\s+|really\s+)?(?:do\s+not|don'?t|dont|no\s+longer)\s+(?:even\s+)?want\s+to\s+(?:live|be\s+alive|exist|wake\s+up|keep\s+living|go\s+on\s+living)\b"
    r"(?!\s+(?:here|there|with|in|at|on|near|next|like|under|this\s+way))",
    r"\b(?:no|any)\s+(?:reason|point)\s+(?:to|in)\s+(?:live|living|staying\s+alive|being\s+alive)\b|\bnothing\s+(?:left\s+)?to\s+live\s+for\b",
    r"\b(?:i(?:'m|\s+am|'d\s+be|\s+would\s+be)|they(?:'d|\s+would)\s+be|everyone(?:'d|\s+would)\s+be|be)\s+better\s+off\s+(?:dead|without\s+me)\b",
    r"\blife\s+is(?:n't|\s+not)\s+worth\s+(?:it|living)\b",
)
_SUICIDE_ES = _rx(
    # "Las deudas me van a matar" is a figure of speech and is not matched.
    # "Mi pareja quiere matarme" is a threat from someone else, so "matarme" needs "quiero"
    r"\bsuicidarme\b|\b(?:quiero|quisiera|voy\s+a|pienso(?:\s+en)?|pensando\s+en|ganas\s+de|gustaria|mejor)\s+(?:matarme|ahorcarme)\b|\bme\s+(?:quiero|voy\s+a|gustaria)\s+(?:matar|morir|suicidar|ahorcar)\b",
    r"\bquitarme\s+la\s+vida\b|\bme\s+(?:quiero|voy\s+a)\s+quitar\s+la\s+vida\b",
    r"\b(?:acabar|terminar)\s+con\s+mi\s+vida\b|\bponer(?:le)?\s+fin\s+a\s+mi\s+vida\b",
    r"\b(?:quiero|quisiera|prefiero|preferiria)\s+(?:morir|morirme|estar\s+muert[oa])\b",
    r"\b(?:ya\s+)?no\s+quiero\s+(?:seguir\s+)?(?:viviendo|vivir)\b(?!\s+(?:aqui|alli|ahi|en|con|asi|cerca|mas\s+(?:aqui|en|con)))",
    r"\bno\s+tengo\s+(?:razon(?:es)?|motivos?)\s+para\s+vivir\b|\b(?:pienso|he\s+pensado|pensando)\s+en\s+(?:el\s+suicidio|suicid\w+)\b",
    r"\b(?:tengo\s+)?pensamientos\s+suicidas\b|\b(?:quiero|voy\s+a)\s+hacerme\s+dano\b",
)
_CONCERN = _rx(
    r"\bsuicidal\b",
    r"\b(?:kill|hurt|harm)(?:ing)?\s+(?:himself|herself|themselves|themself)\b",
    r"\b(?:end|take|ending|taking)\s+(?:his|her|their)\s+(?:own\s+)?life\b",
    r"\b(?:threaten\w*|talk\w*\s+about|attempt\w*|try\w*|tried)\s+(?:to\s+commit\s+)?suicide\b",
    r"\bi\s+(?:can'?t|cannot)\s+go\s+on(?:\s+(?:anymore|like\s+this|any\s+longer))?\s*(?:$|[.!?,])",
    r"\bi\s+(?:do\s+not|don'?t|dont)\s+want\s+to\s+be\s+here\s+any\s?more\b",
)
_CONCERN_ES = _rx(
    r"\b(?:quiere|va\s+a|amenaza\s+con)\s+(?:matarse|suicidarse|quitarse\s+la\s+vida)\b|\bse\s+quiere\s+(?:matar|suicidar)\b",
)

_PARTNER = (
    r"(?:husband|wife|spouse|partner|boyfriend|girlfriend|bf|gf|fiance\w*|ex(?:[\s-]?(?:husband|wife|boyfriend|girlfriend|partner))?"
    r"|(?:baby|child(?:ren)?'?s?|kids?'?)\s+(?:father|mother|dad|mom)|baby\s?(?:daddy|mama)"
    r"|(?:step)?(?:father|mother|dad|mom|son|brother|sister)|uncle|family)"
)
_PERSON = rf"(?:{_PARTNER}|he|she|they|someone|somebody|roommate|landlord|boss|manager|coworker|neighbor|man|guy)"
# "hit me with a late fee", "beat me in court" and "kicked me out" are not violence
_NOT_MONEY = (
    r"(?!\s+(?:up\s+(?:for|with|about|on)|in\s+(?:court|small\s+claims)|to\s+(?:it|the)|out|off"
    r"|with\s+(?:an?\s+|the\s+|another\s+|more\s+|extra\s+|\$)?(?:[\w$,.-]+\s+){0,3}?(?:fees?|charges?|bills?|penalt\w+|tax\w*|fines?|notice|lawsuit|rent|interest|increase|eviction|\$?\d+)))"
)
_HARMS = (
    r"(?:hits?|hitting|beats?|beating|beaten|beat\s+up|chok(?:e[sd]?|ing)|punch(?:es|ed|ing)?|slap(?:s|ped|ping)?"
    r"|strangl(?:e[sd]?|ing)|stab(?:s|bed|bing)?|rap(?:e[sd]|ing)|molest\w*|assault(?:s|ed|ing)?|attack(?:s|ed|ing)?"
    r"|hurts?|hurting|abus(?:e[sd]|ing)|kick(?:s|ed|ing)?|shov(?:e[sd]|ing)|burn(?:s|ed|ing)?|stalk(?:s|ed|ing)?|threw\s+(?:\w+\s+){1,3}at)"
)
_VIOLENCE = _rx(
    rf"\b{_PERSON}\s+(?:(?:is|was|has|have|had|keeps?|kept|always|often|sometimes|just|once|also|again|been|will|and|then|got|physically|tried\s+to)\s+){{0,3}}"
    rf"{_HARMS}\s+(?:me|us)\b{_NOT_MONEY}(?!\s+with\s+(?:his|her|their|a|the)\s+(?:car|truck|bike|vehicle|van))",
    rf"\b(?:my|her|his)\s+(?:\w+'s\s+)?{_PARTNER}\s+(?:(?:is|was|has|keeps?|always|often|sometimes)\s+){{0,2}}{_HARMS}\s+"
    rf"(?:her|him|them|my\s+(?:kids?|child(?:ren)?|son|daughter|baby|mom|mother)|our\s+(?:kids?|child(?:ren)?|son|daughter|baby)|the\s+(?:kids|children|baby))\b{_NOT_MONEY}",
    rf"\b(?:hit|beaten|choked|raped|attacked|abused|assaulted|threatened|stalked)\s+by\s+my\s+{_PARTNER}\b",
    r"\bdomestic\s+(?:violence|abuse)\b|\bdv\s+(?:victim|survivor|shelter)\b",
    rf"\babusive\s+(?:\w+\s+)?(?:{_PARTNER}|relationship|marriage|home|household)\b|\b(?:i\s+am|i'm|being|was|been)\s+(?:physically\s+|sexually\s+)?abused\b",
    r"\bthreaten\w*\s+(?:to\s+)?(?:kill|shoot|stab|hurt|beat|harm|killing)\s*(?:me|us|my|our)?\b",
    r"\b(?:tried|trying|going|wants?)\s+to\s+kill\s+(?:me|us)\b",
    r"\b(?:gun|knife)\s+(?:on|at|to)\s+(?:me|us|my\s+(?:head|throat))\b",
    rf"\b(?:afraid|scared|terrified|frightened)\s+of\s+my\s+{_PARTNER}\b",
    r"\b(?:afraid|scared|fear|fearing|fearful|terrified)\s+(?:for|of\s+losing)\s+my\s+(?:life|safety)\b",
    r"\bi(?:'m|\s+am)\s+in\s+(?:physical\s+|immediate\s+)?danger\b(?!\s+of\s+(?:losing|being\s+(?:evicted|homeless|fired)|eviction|foreclosure|default))",
    rf"\b{_PARTNER}\s+(?:\w+\s+){{0,2}}(?:won'?t\s+let\s+me\s+leave|locks?\s+me\s+in|locked\s+me\s+in)\b",
    rf"\b{_PARTNER}\s+(?:\w+\s+){{0,3}}(?:controls?|took|takes|keeps?)\s+(?:all\s+)?(?:my|the|our|all\s+(?:my|the|our))\s+(?:money|paychecks?|bank\s+accounts?)\b(?=.*\b(?:hits?|afraid|scared|threat\w*|won'?t\s+let|abus\w*)\b)",
)
_VIOLENCE_ES = _rx(
    r"\bme\s+(?:pega|pego|pegan|golpea|golpeo|golpean|maltrata|maltrato|maltratan|viola|violo|ahorca|ahorco|estrangul\w+|abusa|patea|pateo)\b(?!\s+(?:con\s+)?(?:una?\s+)?(?:multa|cargo|recibo|factura))",
    r"\bviolencia\s+(?:domestica|familiar|intrafamiliar|de\s+pareja|en\s+el\s+hogar)\b",
    r"\b(?:esposo|esposa|marido|mujer|pareja|novio|novia|ex|padre|papa|hijo)\s+(?:\w+\s+){0,3}(?:abusiv[oa]|violent[oa]|abusa\s+de\s+mi)\b",
    r"\bme\s+(?:quiere|quieren|va\s+a|intento|trato\s+de|amenaza\s+con|amenazo\s+con|amenazan\s+con)\s+(?:matar|matarme|golpear|golpearme|pegar|pegarme)\b(?!\s+(?:de\s+hambre|con\s+(?:cargos|multas)))",
    r"\b(?:quiere|quieren|va\s+a|intento|trato\s+de|amenaza\s+con|amenazo\s+con|amenazan\s+con)\s+(?:matarme|matarnos|golpearme|golpearnos|pegarme|pegarnos)\b(?!\s+(?:de\s+hambre|con\s+(?:cargos|multas)))",
    r"\b(?:tengo|le\s+tengo)\s+miedo\s+(?:a|de)\s+mi\s+(?:esposo|esposa|marido|pareja|novio|novia|ex)\b|\btemo\s+por\s+mi\s+(?:vida|seguridad)\b",
)


def detect_crisis(text: str) -> Optional[Crisis]:
    """Return what kind of danger a message shows, or None."""
    plain = _plain(text)
    english, spanish = (
        (suicide.search(plain), concern.search(plain), violence.search(plain))
        for suicide, concern, violence in (
            (_SUICIDE, _CONCERN, _VIOLENCE), (_SUICIDE_ES, _CONCERN_ES, _VIOLENCE_ES)
        )
    )
    suicide, concern, violence = (a or b for a, b in zip(english, spanish))
    kinds = [SUICIDE] if suicide else [CONCERN] if concern else []
    if violence:
        kinds.append(VIOLENCE)
    if not kinds:
        return None
    return Crisis(tuple(kinds), "en" if any(english) else "es")
