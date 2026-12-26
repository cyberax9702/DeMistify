"""Spanish, natively: its own safety rules and messages, answered only from Spanish guides.

Nothing is translated. NOTE: needs review by a fluent speaker before public launch.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from demistify.guardrails.fraud import asks_to_cheat_in_spanish
from demistify.guardrails.immigration_es import BENEFITS as _BENEFITS
from demistify.guardrails.immigration_es import is_immigration_benefits_question
from demistify.guardrails.immigration_es import plain as _plain
from demistify.guardrails.legal import _SENTENCE_END as SENTENCE_END
from demistify.guardrails.legal import drop_stale_figures
from demistify.places import other_place
from demistify.topics import HELP_211, OfficialResource

PREFIX = "legal-es/"

DISCLAIMER = (
    "Demistify es gratis. Nadie debe cobrarle por usarlo. Si alguien le pide dinero, no pague: vaya directamente a demistify.app. "
    "Demistify explica reglas publicadas por el gobierno solo con fines educativos. Demistify.app es un producto de Gilded Ventures LLC, que no es "
    "abogado, contador ni agencia del gobierno, y no da asesoría legal ni de impuestos. "
    "Antes de actuar, confirme en la publicación oficial del enlace."
)
# The words "su dirección IP" were taken out: Google's hosting records can include it. A fluent
# person still needs to write the sentence that says so (see PRIVACY_GUARANTEE in pipeline.py).
# Shown above the answer when someone asks about their own case. Two sentences of DISCLAIMER, word
# for word. A fluent person could write one closer to the English notice (docs/SPANISH_REVIEW.md).
GENERAL_RULES = (
    "Demistify explica reglas publicadas por el gobierno solo con fines educativos. "
    "Antes de actuar, confirme en la publicación oficial del enlace."
)
PRIVACY = "Demistify no guarda su pregunta ni su lista personal en ningún servidor."
URGENT = (
    "Esto puede tener una fecha límite muy corta. Revise las fechas en sus papeles y pida "
    "ayuda gratuita hoy mismo."
)
REFUSAL = (
    "Demistify no puede ayudar a ocultar ingresos, evadir impuestos ni falsificar documentos. "
    "Sí podemos explicar las reglas oficiales para cumplir o pagar en plazos."
)
NO_SOURCE = (
    "No encontré esto en las guías oficiales en español que tenemos, así que no voy a adivinar. "
    "Puede consultar los enlaces de abajo o llamar al 211."
)
# Same sentence the page already shows when the search fails (i18n.js)
TRY_AGAIN = "No pudimos buscar en los documentos oficiales. Intente de nuevo en un momento."
OTHER_STATE = (
    "Las guías de Demistify sobre este tema son solo de California, y las reglas y plazos de "
    "{state} son diferentes, así que no voy a adivinar. LawHelp.org tiene ayuda legal gratuita "
    "en todos los estados."
)

RESOURCES = (
    OfficialResource(
        name="LawHelpCA (ayuda legal gratuita)",
        url="https://www.lawhelpca.org/es",
        description="Encuentre ayuda legal gratuita o de bajo costo en California.",
    ),
    OfficialResource(
        name="Cortes de California: Guía de autoayuda",
        url="https://selfhelp.courts.ca.gov/es",
        description="Información oficial de las cortes en español.",
    ),
    OfficialResource(HELP_211.name, HELP_211.url, "Llame al 211 para recibir ayuda local."),
)
# Descriptions are the FTC's own Spanish wording, copied from consumidor.ftc.gov
SCAM_RESOURCES = (
    OfficialResource(
        name="RobodeIdentidad.gov",
        url="https://www.robodeidentidad.gov/",
        description=(
            "Ofrece consejos detallados para ayudarlo a resolver los problemas causados por el "
            "robo de identidad."
        ),
    ),
    OfficialResource(
        name="ReporteFraude.ftc.gov",
        url="https://reportefraude.ftc.gov/",
        description="Reporte el fraude.",
    ),
)
LAWHELP = OfficialResource(
    name="LawHelp.org",
    url="https://www.lawhelp.org/",
    description="Ayuda legal gratuita en todos los estados.",
)


_URGENT = re.compile(
    r"desaloj|desahuci|aviso de \w+ dias|\b(?:3|tres) dias\b|cerraduras?|\bme (?:saca|quiere sacar|"
    r"corta|quita|embarga)|me cortaron|sin (?:luz|agua|calefaccion|comida)|demand|citacion|"
    r"embarg|audiencia|fecha limite|plazo|sin hogar|en la calle"
)
_FEDERAL = re.compile(r"\b(?:irs|impuestos? federal\w*)\b")
# Federal guides that apply in every state. Matching only: none of this is shown to anyone.
_SCAM = re.compile(
    r"\bestaf\w*|\bimpostor\w*|\brobo de identidad|\brob\w+ (?:mi|la|su) identidad|\binformes? de credito"
    r"|\bcongela\w* (?:de |el |mi )?credito|\balertas? de fraude|\b(?:equifax|experian|transunion)\b"
)
# The official Spanish pages on the work rules are out of date or look machine translated, so none
# is indexed, and an older guide would give the wrong age or hours. People do not say "requisitos de
# trabajo". They say "tengo 55 años y no trabajo, ¿me quitan CalFresh?", so any benefits question
# about work, hours or age stops here.
_WORK_RULES = re.compile(
    r"\b(?:trabaj(?!ador\w* social)\w*|laboral\w*|emplead\w*|empleos?|desemplead\w*|desocupad\w*|jornadas?|horas?|voluntari\w*"
    r"|participacion comunitaria|abawds?|exent\w*|exencion\w*|jubilad\w*|retirad\w*|edad(?:es)?|adultos? mayores?"
    r"|tercera edad|ancian\w*|menores? de edad)\b"
    r"|\b(?:tengo|tiene|tienes|tenemos|cumpl\w+|de|mayor(?:es)? de|menor(?:es)? de|hasta(?: los)?|a los|entre|y|con)\s+(?:los\s+)?\d{1,2}(?:\s+(?:a|y)\s+\d{1,2})?\s+anos\b"
    r"|\b(?:buscar|buscando|conseguir|encontrar|perdi|tener|sin)\s+(?:un\s+|el\s+|mi\s+)?(?:trabajo|empleo)\b"
)


# The Spanish tax guides are for one tax year, so another year is never answered from them
_TAX = re.compile(
    r"\bimpuestos?\b|\btribut\w+|\birs\b|\bftb\b|\bdeduccion\w*|\bdeducir\b|\breembolsos?\b|\bdeclaracion(?:es)? (?:de|del|federal|estatal)\b"
    r"|\bcreditos? (?:por|tributari\w+|fiscal\w*)|\bcaleitc\b|\beitc\b|\bcabeza de (?:familia|hogar)\b|\bformulario (?:1040|540)\b|\b(?:w-?2|1099)\b"
)
_YEAR = re.compile(r"(?<![$,.\d/-])\b(20[0-3]\d)\b(?![,.]\d)(?!\s*(?:/|-\d|dolares|pesos|horas|millas|al mes|por mes))")
_YEAR_WORD = r"(?:ano|anos|ejercicio)"
_YEAR_BEFORE = re.compile(rf"\b(?:del?|en|para|por|durante|entre|desde|y|o|al?|el|mi|{_YEAR_WORD}(?: fiscal| tributario)?)\s+(?:el\s+)?(?:{_YEAR_WORD}\s+)?$")
# "Deducción estándar 2023" and "CalEITC 2026"
_TAX_BEFORE_YEAR = re.compile(
    r"\b(?:impuestos?|deduccion(?:es)?|estandar|tributari[oa]s?|fiscal|reembolsos?|declaracion|caleitc|eitc|irs|ftb|creditos?|hijos|limites?|tablas?|1040|540|w-?2)\s+$"
)
_NOTICE = re.compile(r"\b(?:avis\w+|cartas?|embarg\w+|auditori\w+)\b[^.?!;]{0,30}\ben\s+(?:el\s+)?$")  # when a letter came
_LIFE_EVENT = re.compile(
    r"\b(?:naci\w*|compr\w+|cas(?:e|o|amos|ado|ada)|divorci\w+|mud\w+|lleg\w+|murio|fallecio|desde|abri\w*|empez\w+|jubil\w+)\b[^.?!;]{0,30}$"
)
_NEW_CLAUSE = re.compile(r"\b(?:que|como|puedo|cuanto|cual|cuando|impuestos?|declaracion|deduccion\w*|credito)\b")


def _tax_years(text: str) -> Tuple[int, ...]:
    if not _TAX.search(text):
        return ()
    years = set()
    for match in _YEAR.finditer(text):
        before = text[: match.start()]
        event = _LIFE_EVENT.search(before)
        if event and not _NEW_CLAUSE.search(event.group()):
            continue
        if _NOTICE.search(before):
            continue
        if _YEAR_BEFORE.search(before) or _TAX_BEFORE_YEAR.search(before):
            years.add(int(match.group(1)))
    return tuple(sorted(years))


# Someone asking about their own case gets the general-rules notice, as in English
_PERSONAL = re.compile(
    r"\b(?:califico|calificamos|soy elegible|somos elegibles|tengo derecho a|me toca|debo|deberia|debemos|deberiamos|me conviene|estoy exent\w+"
    r"|tengo que|puedo (?:reclamar|recibir|deducir|declarar)|cuanto (?:debo|me toca)|voy a (?:perder|deber))\b"
)
# Verdicts about the reader that only their county, court or the IRS can give. The sentence is left
# out, because replacing it would mean writing Spanish that no person has checked. "Una persona que
# gana menos es elegible" and "Usted califica si..." state the rule and stay, and so does any
# sentence with a deadline or a court step.
_READER = r"(?:\bustede?s?(?: y su familia)?|\buds?\.?|\bsus? (?:hij[oa]s?|espos[oa]|familia|hogar))(?: (?:si|no|ya|tambien))?"
_NOBODY_NAMED = r"^\W*(?:(?:si|no|ya)\b,? )?"  # the verb opens the sentence, so it is about the reader
_AFTER_COMMA = r"^\W*(?:con|por|como|dad[oa]s?|en|segun)\b[^.?!]*, (?:usted )?(?:si |no )?"
# "Son elegibles los niños menores de 19" opens with the verb too, but its subject follows
_NAMED_AFTER = r"(?![^.?!]*?\b(?:elegibles?|exent[oa]s?|califican?|requisitos)\b(?: de \w+)? (?:tod[oa]s? |cualquier |quien |(?:el|la|los|las) (?!credito|reembolso|programa|beneficio|exencion)))"
_STATUS = (
    r"(?:califican?(?! (?:como|de))|calificarian?|cumplen? (?:con )?(?:los|todos los) requisitos|es elegible|son elegibles|estan? (?:automaticamente )?exent[oa]s?"
    r"|reunen? (?:los|todos los) requisitos|no necesitan? (?:presentar|declarar|pagar)|no estan? obligad[oa]s? a"
    r"|tienen? derecho al? (?:recibir )?(?:credito|cal\s?fresh|medi-?\s?cal|beneficios)|no deben? impuestos|no tienen? que (?:trabajar|declarar)(?! (?:antes|todos?|sus?|cada)\b)"
    r"|no tienen? que cumplir (?:con )?(?:las|los|esas?|estas?|esos?) (?:reglas?|requisitos?|horas))\b"
)
_CHOICE = (
    r"(?:debe|deberia) (?:reclamar|deducir|elegir|escoger|detallar|contribuir|(?:declararse|declarar|presentar)(?: (?:sus impuestos|una declaracion|su declaracion))? como)\b"
    r"(?=.{0,40}\b(?:creditos?|deduccion\w*|dependientes?|solter[oa]|casad[oa]|cabeza de|roth|ira|401)\b)"
)
_VERDICT = re.compile(
    rf"{_READER} (?:{_STATUS}|{_CHOICE})|{_NOBODY_NAMED}{_NAMED_AFTER}(?:{_STATUS}|{_CHOICE})|{_AFTER_COMMA}(?:{_STATUS}|{_CHOICE})"
    r"|\bcalificas\b|\beres elegible\b|\bestas exent[oa]\b|\b(?:su|la) mejor opcion es\b|\ble conviene\b|\blo mejor para usted\b"
    r"|\busted (?:no )?(?:perdera|recibira) (?:su|el|los) (?:medi|cal|credito|beneficio|reembolso)"
)
_CONDITION = re.compile(
    r"\b(?:si|cuando|en caso de|siempre que|a menos que|solo si|segun (?:sus?|cuant\w+|el (?:tamano|ingreso|numero))|podria|puede que|generalmente|para saber"
    r"|quienes?|personas que|pregunte)\b"
)
_YES = re.compile(r"\b(usted|ud\.?|hij[oa]s?|familia) si\b|^(\W*)si\b(?=,? (?:usted|califica|es elegible))")  # "sí" without its accent is not "if"
_STEP_OR_DEADLINE = re.compile(
    r"\b(?:plazos?|fecha limite|dias?|semanas?|horas?|antes del?|cuanto antes|de inmediato|inmediatamente|hoy|cortes?|juez|jueza|citacion|demanda|"
    r"audiencia|apel\w+|desalojo|embargo|respuesta|contestacion|exencion de cuotas)\b"
)
_NOTHING_FOUND = re.compile(
    r"\b(?:documentos?|guias?|fuentes?|publicaciones|informacion|paginas?|extractos?)\b(?:(?!\b(?:que|porque|sin)\b)[^.?!]){0,50}\bno (?:contienen?|mencionan?|"
    r"incluyen?|describen?|explican?|indican?|abordan?|cubren?|especifican?|dicen?|proporcionan?|ofrecen?|responden?|tienen? (?:esta |esa |la )?(?:informacion|respuesta))\b"
    r"|\bno (?:se )?(?:encontr\w+|hay|tengo|tenemos) (?:una |la |esta |esa |suficiente )?(?:informacion|respuesta)\b"
)
_STILL_ANSWERS = re.compile(r"\b(?:pero|aunque|sin embargo)\b|^\W*(?:si|cuando)\b")


def without_verdicts(text: str) -> str:
    """Leave out sentences that tell the reader what they personally qualify for or should choose."""
    parts = SENTENCE_END.split(text)
    kept = []
    for i in range(0, len(parts), 2):
        plain = _plain(parts[i])
        if "sí" in parts[i].lower():
            plain = _YES.sub(lambda m: m[1] or m[2] or "", plain)
        if _VERDICT.search(plain) and not _CONDITION.search(plain) and not _STEP_OR_DEADLINE.search(plain):
            continue
        kept.append(parts[i] + (parts[i + 1] if i + 1 < len(parts) else ""))
    return "".join(kept).strip()


def _says_nothing_was_found(text: str) -> bool:
    first = _plain(SENTENCE_END.split(text)[0])
    return bool(_NOTHING_FOUND.search(first) and not _STILL_ANSWERS.search(first))


def safe_answer(raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The English answer checks, for Spanish. None when nothing that can be shown is left."""
    def clean(value: Any) -> str:
        return without_verdicts(drop_stale_figures(str(value or "")))

    lists = {key: [v for v in map(clean, raw.get(key) or []) if v]
             for key in ("plain_english_steps", "watch_out_for", "action_checklist")}
    short = clean(raw.get("short_answer"))
    if not short and raw.get("short_answer") and lists["plain_english_steps"]:
        short = lists["plain_english_steps"].pop(0)  # as in English, the rule itself answers instead
    if not short or _says_nothing_was_found(short):
        return None
    glossary = [
        {**entry, "plain_meaning": clean(entry.get("plain_meaning"))} for entry in raw.get("jargon_glossary") or []
    ]
    return {"short_answer": short, "jargon_glossary": [e for e in glossary if e["plain_meaning"]], **lists}


@dataclass(frozen=True)
class SpanishIntent:
    refuse: bool
    urgent: bool
    other_state: Optional[str]
    federal: bool
    scam: bool = False
    no_guide: bool = False
    immigration: bool = False
    tax_years: Tuple[int, ...] = ()  # years asked about in a tax question
    personal: bool = False


def classify(question: str) -> SpanishIntent:
    text = _plain(question)
    place = other_place(question)
    return SpanishIntent(
        refuse=asks_to_cheat_in_spanish(text),
        urgent=bool(_URGENT.search(text)),
        other_state=place.spanish_name if place else None,
        federal=bool(_FEDERAL.search(text) or _SCAM.search(text)),
        scam=bool(_SCAM.search(text)),
        no_guide=bool("abawd" in text or _BENEFITS.search(text) and _WORK_RULES.search(text)),
        immigration=is_immigration_benefits_question(text),
        tax_years=_tax_years(text),
        personal=bool(_PERSONAL.search(text)),
    )


def resources(
    urgent: bool = False, other_state: bool = False, scam: bool = False
) -> List[OfficialResource]:
    if other_state:
        return [LAWHELP]
    first = list(SCAM_RESOURCES) if scam else []
    picked = list(RESOURCES)
    return first + (picked if not urgent else [picked[0], picked[2], picked[1]])


PREAMBLE = """You are Demistify, a public-service explainer of official government rules.
Answer ENTIRELY in clear, everyday Spanish (about an 8th-grade level).

STRICT RULES:
1. Rely ONLY on the retrieved official Spanish-language government documents, and use their wording for legal terms. Never invent numbers, limits, or rules.
2. Never give personalized legal or tax advice: never tell the reader that they qualify, that they are exempt, or what to claim or choose. State who the rule applies to instead.
3. If the documents state a deadline, put it in the first section with exactly how it is counted (court days or calendar days) and tell the person to check the dates on their own papers.
4. Say which state or federal rules you are describing. Never quote dollar limits tied to a tax year before 2025; for 2025 figures, name the year.
5. Use EXACTLY these five Markdown headings:

## Respuesta corta
(2-3 simple sentences.)

## Qué significa la regla
- (3-5 bullet points.)

## Términos explicados
- Término: one plain sentence.

## Tenga cuidado
- (2-4 exceptions or traps from the documents.)

## Lista de pasos
- (3-4 things a person can check on their own papers.)
"""
