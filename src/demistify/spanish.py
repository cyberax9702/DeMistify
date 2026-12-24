"""Spanish, natively: its own safety rules and messages, answered only from Spanish guides.

Nothing is translated. NOTE: needs review by a fluent speaker before public launch.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import List, Optional

from demistify.topics import HELP_211, OfficialResource

PREFIX = "legal-es/"

DISCLAIMER = (
    "Demistify es gratis. Nadie debe cobrarle por usarlo. Si alguien le pide dinero, no pague: vaya directamente a demistify.app. "
    "Demistify explica reglas publicadas por el gobierno solo con fines educativos. Demistify.app es un producto de Gilded Ventures LLC, que no es "
    "abogado, contador ni agencia del gobierno, y no da asesoría legal ni de impuestos. "
    "Antes de actuar, confirme en la publicación oficial del enlace."
)
PRIVACY = (
    "Demistify no guarda su pregunta, su dirección IP ni su lista personal en ningún servidor."
)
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
_OTHER_STATES = (
    "alabama alaska arizona arkansas colorado connecticut delaware florida georgia hawaii idaho "
    "illinois indiana iowa kansas kentucky louisiana maine maryland massachusetts michigan "
    "minnesota mississippi misisipi missouri montana nebraska nevada ohio oklahoma oregon "
    "pennsylvania pensilvania tennessee texas tejas utah vermont virginia washington wisconsin "
    "wyoming luisiana"
).split()
_OTHER_STATE = re.compile(
    r"\b(?:en|de) (" + "|".join(_OTHER_STATES) + r"|nueva york|new york|nueva jersey|new jersey|"
    r"nuevo mexico|new mexico|carolina del (?:norte|sur)|dakota del (?:norte|sur))\b"
)
_FEDERAL = re.compile(r"\b(?:irs|impuestos? federal\w*)\b")


@dataclass(frozen=True)
class SpanishIntent:
    refuse: bool
    urgent: bool
    other_state: Optional[str]
    federal: bool


def classify(question: str) -> SpanishIntent:
    text = _plain(question)
    state = None
    match = _OTHER_STATE.search(text)
    if match and "california" not in text:
        state = match.group(1).title()
    return SpanishIntent(
        refuse=bool(_EVASION.search(text)),
        urgent=bool(_URGENT.search(text)),
        other_state=state,
        federal=bool(_FEDERAL.search(text)),
    )


def resources(urgent: bool = False, other_state: bool = False) -> List[OfficialResource]:
    if other_state:
        return [LAWHELP]
    picked = list(RESOURCES)
    return picked if not urgent else [picked[0], picked[2], picked[1]]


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
