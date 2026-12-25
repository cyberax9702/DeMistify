"""Spanish, natively: its own safety rules and messages, answered only from Spanish guides.

Nothing is translated. NOTE: needs review by a fluent speaker before public launch.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import List, Optional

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


def _plain(text: str) -> str:
    """Lowercase without accents, so "dueño" and "dueno" match alike."""
    decomposed = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


_EVASION = re.compile(
    r"\b(?:escond\w*|ocult\w*|evad\w*|no (?:declar|report)\w*|sin (?:declarar|reportar)|"
    r"falsific\w*|invent\w*)\b.{0,60}\b(?:ingresos?|dinero|efectivo|impuestos?|irs|ganancias|"
    r"recibos?|documentos?|firma|talon\w*)\b|\bevasion de impuestos\b"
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
_FORGED_BY_SOMEONE_ELSE = re.compile(
    r"\b(?:alguien|un (?:ladron|estafador))\s+(?:me\s+)?(?:falsific|invent)\w*"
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
_BENEFITS = re.compile(
    r"\bmedi-?\s?cal\b|\bcal\s?fresh\b|\bestampillas\b|\bcupones (?:de|para) (?:comida|alimentos)|\babawd|\bebt\b|\bsnap\b"
    r"|\b(?:beneficios|asistencia|ayuda) (?:de|para|con) (?:la )?(?:comida|alimentos|alimentacion)|\basistencia alimentaria"
)
# As in English, benefits answers that turn on immigration status are left to free legal help
_IMMIGRATION = re.compile(
    r"\binmigra\w*|\bmigratori\w*|\bindocumentad\w*|\bsin papeles|\brefugiad\w*|\basilo\b|\bciudadan\w*"
    r"|\bresiden\w+ permanente|\bcarga publica|\bvisa\b|\btarjeta verde|\bgreen card\b"
)


@dataclass(frozen=True)
class SpanishIntent:
    refuse: bool
    urgent: bool
    other_state: Optional[str]
    federal: bool
    scam: bool = False
    no_guide: bool = False


def classify(question: str) -> SpanishIntent:
    text = _plain(question)
    place = other_place(question)
    return SpanishIntent(
        refuse=bool(_EVASION.search(text) and not _FORGED_BY_SOMEONE_ELSE.search(text)),
        urgent=bool(_URGENT.search(text)),
        other_state=place.spanish_name if place else None,
        federal=bool(_FEDERAL.search(text) or _SCAM.search(text)),
        scam=bool(_SCAM.search(text)),
        no_guide=bool(
            "abawd" in text
            or _BENEFITS.search(text) and (_WORK_RULES.search(text) or _IMMIGRATION.search(text))
        ),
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
2. Never give personalized legal or tax advice. State rules conditionally.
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
