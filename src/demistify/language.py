"""Detect non-English questions and answer with a short safety message.

Every guardrail (urgent deadlines, other states, evasion) is written for English, and the
guides are English. Until a language has its own reviewed guardrails and guides, Demistify
points people to free help instead of giving an answer it cannot check.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Optional, Tuple

from demistify.topics import HELP_211, OfficialResource

_AG_TENANTS = "https://oag.ca.gov/system/files/media/Know-Your-Rights-Tenants-{}.pdf"


@dataclass(frozen=True)
class LanguageHelp:
    code: str
    message: str
    resources: Tuple[OfficialResource, ...]
    message_language: str


def _tenants(name: str, language: str) -> OfficialResource:
    return OfficialResource(
        name=name,
        url=_AG_TENANTS.format(language),
        description="California Attorney General: tenant rights guide in this language (PDF).",
    )


def _irs(name: str, path: str) -> OfficialResource:
    return OfficialResource(
        name=name,
        url=f"https://www.irs.gov/{path}",
        description="Official IRS tax information in this language.",
    )


_ENGLISH_MESSAGE = (
    "Demistify can only answer in English right now. For free help, call 211 and ask for "
    "an interpreter. If you received court papers or a government letter with a deadline, "
    "get help today."
)


def _english_help(code: str, *resources: OfficialResource) -> LanguageHelp:
    return LanguageHelp(code, _ENGLISH_MESSAGE, resources, message_language="en")


# Only add a translated message once a fluent speaker can review it.
# NOTE: Spanish needs that review before launch.
LANGUAGE_HELP = {
    h.code: h
    for h in (
        LanguageHelp(
            "es",
            "Por ahora, Demistify solo puede responder en inglés. Para recibir ayuda gratis, "
            "llame al 211 y pida un intérprete. Si recibió papeles de la corte o una carta del "
            "gobierno con una fecha límite, pida ayuda hoy mismo.",
            (
                OfficialResource(
                    name="Cortes de California: Desalojo (inquilinos)",
                    url="https://selfhelp.courts.ca.gov/es/desalojo-inquilino",
                    description="California Courts: official eviction guide in Spanish.",
                ),
                OfficialResource(
                    name="Cortes de California: Demandas por deudas",
                    url="https://selfhelp.courts.ca.gov/es/demandas-judiciales-deuda",
                    description="California Courts: official debt lawsuit guide in Spanish.",
                ),
                _tenants("Conozca sus derechos como inquilino", "Spanish"),
                _irs("IRS en español", "es"),
            ),
            message_language="es",
        ),
        _english_help(
            "zh",
            _tenants("Tenant rights guide (简体中文)", "Simplified-Chinese"),
            _tenants("Tenant rights guide (繁體中文)", "Traditional-Chinese"),
            _irs("IRS (简体中文)", "zh-hans"),
            _irs("IRS (繁體中文)", "zh-hant"),
        ),
        _english_help(
            "vi", _tenants("Tenant rights guide (Tiếng Việt)", "Vietnamese"), _irs("IRS (Tiếng Việt)", "vi")
        ),
        _english_help(
            "ko", _tenants("Tenant rights guide (한국어)", "Korean"), _irs("IRS (한국어)", "ko")
        ),
        _english_help("tl", _tenants("Tenant rights guide (Tagalog)", "Tagalog")),
        _english_help(
            "ru", _tenants("Tenant rights guide (Русский)", "Russian"), _irs("IRS (Русский)", "ru")
        ),
        _english_help("ar", _tenants("Tenant rights guide (العربية)", "Arabic")),
        _english_help("fa", _tenants("Tenant rights guide (فارسی)", "Farsi")),
        _english_help("hy", _tenants("Tenant rights guide (Հայերեն)", "Armenian")),
        _english_help("und"),  # Recognized as non-English, but no official guides listed
    )
}


def language_resources(code: str) -> Tuple[OfficialResource, ...]:
    return LANGUAGE_HELP[code].resources + (HELP_211,)


_SCRIPTS = (
    # Order matters: Japanese and Korean text can also contain Han characters
    ("ko", re.compile(r"[\uac00-\ud7af\u1100-\u11ff]")),
    ("und", re.compile(r"[\u3040-\u30ff]")),
    ("zh", re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")),
    ("hy", re.compile(r"[\u0530-\u058f]")),
    ("fa", re.compile(r"[\u067e\u0686\u0698\u06af\u06a9\u06cc]")),
    ("ar", re.compile(r"[\u0600-\u06ff]")),
    ("ru", re.compile(r"[\u0400-\u04ff]")),
)
_VIETNAMESE = re.compile(r"[ăđơư\u1ea0-\u1ef9]", re.I)

_PLACES = re.compile(
    r"\b(?:los (?:angeles|gatos|altos|banos)|el (?:monte|cajon|centro|segundo|cerrito|dorado|paso)"
    r"|la (?:mesa|jolla|puente|habra|mirada|quinta|verne)|(?:costa|del) mar?|de la cruz)\b"
)
_WORDS = {
    "es": frozenset(
        """el la los las una unos del al que por para con mi mis su sus es esta estoy tengo tiene
        como cuanto cuantos cuando donde puedo puede debo quiero quiere necesito recibi recibir
        ayuda sin muy pero porque si hay dias renta alquiler casero casera dueno desalojo desalojar
        inquilino deuda deudas demanda demandaron demando cobrador corte impuestos trabajo dinero
        pagar pago pague hospital cuenta aviso carta cortaron quitaron negaron beneficios
        estampillas desempleo despidieron despidio embarazada salario sueldo jefe seguro ingresos declaracion hijos casa
        estafa estafas estafaron estafador robo robaron identidad credito congelamiento
        departamento apartamento derechos""".split()
    ) - {"hospital", "si", "es", "al"},
    "tl": frozenset(
        """ang ng mga ako ko sa po hindi paano aking ay ba na kung may wala bakit ano upa
        renta kailangan nakatanggap pinapaalis utang trabaho sahod tulong""".split()
    ) - {"may", "ay", "ba", "na", "renta"},
}
_ENGLISH = frozenset(
    """the a an and or is are am was were do does did can could will would should i my me we our
    you your he she they their it its to of in on for from with what how when where who why which
    if not no have has had be been get got this that there out pay rent tax notice landlord mean
    means bill court owe days eviction tenant rights control help""".split()
)


def _letters(text: str) -> str:
    return "".join(c for c in text if c.isalpha())


def detect_language(text: str) -> str:
    """Return "en", a LANGUAGE_HELP code, or "und" for another non-English script."""
    letters = _letters(text)
    if not letters:
        return "en"
    foreign = [c for c in letters if ord(c) > 0x036F and not 0x1E00 <= ord(c) <= 0x1EFF]
    if len(foreign) / len(letters) >= 0.25:
        for code, pattern in _SCRIPTS:
            if pattern.search(text):
                return code
        return "und"

    lowered = unicodedata.normalize("NFC", text).lower()
    plain = "".join(
        c for c in unicodedata.normalize("NFD", lowered) if not unicodedata.combining(c)
    )
    words = re.findall(r"[a-z]+", _PLACES.sub(" ", plain))
    english = sum(w in _ENGLISH for w in words if w != "me")  # "me" is Spanish too
    if len(_VIETNAMESE.findall(lowered)) >= 2 and english <= 1:
        return "vi"
    best, score = "en", 0
    for code, vocabulary in _WORDS.items():
        hits = sum(w in vocabulary for w in words)
        if code == "es" and ("¿" in text or "¡" in text):
            hits += 2
        if hits > score:
            best, score = code, hits
    return best if score > english else "en"


def has_english(text: str) -> bool:
    return any(w in _ENGLISH for w in re.findall(r"[a-z]+", text.lower()) if w != "me")


def help_for(text: str) -> Optional[LanguageHelp]:
    """Return the safety message for a non-English question, or None for English."""
    return LANGUAGE_HELP.get(detect_language(text))
