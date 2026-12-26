"""Spot a Spanish benefits question that turns on someone's immigration status.

For matching only: none of these words is shown to anyone. English has the same check in topics.py.
"""

from __future__ import annotations

import re
import unicodedata


def plain(text: str) -> str:
    """Lowercase without accents, so "dueño" and "dueno" match alike."""
    decomposed = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


BENEFITS = re.compile(
    r"\bmedi-?\s?cal\b|\bcal\s?fresh\b|\bestampillas\b|\bcupones (?:de|para) (?:comida|alimentos)|\babawd|\bebt\b|\bsnap\b"
    r"|\b(?:beneficios|asistencia|ayuda) (?:de|para|con) (?:la )?(?:comida|alimentos|alimentacion)|\basistencia alimentaria"
)
# As in English, benefits answers that turn on immigration status are left to free legal help
_IMMIGRATION = re.compile(
    r"\binmigra\w*|\bmigratori\w*|\bindocumentad\w*|\brefugiad\w*|\basilo\b(?! de ancianos)(?<!un asilo)|\bciudadan\w*"
    r"|\bresiden\w+ (?:permanente|legal|hace)|\bcarga publica|\btarjeta verde|\bgreen card\b|\bitin\b|\bdeport(?:a|e(?!s?\b)|o\b|ar|ac)\w*|\bdaca\b|\btps\b|\bla migra\b"
    r"|\b(?:a|con|por) ice\b|\bpermiso de trabajo|\bestatus legal|(?<!prueba de )(?<!comprobante de )\b(?:mi|la|tarjeta de|papeles de|solicitud de|(?:tengo|tener|con)(?! residencia en)) residencia\b|\bla mica\b"
    # "Es ilegal que mi casero..." is about the landlord, not about a person's status
    r"|\b(?:estoy|estamos|esta|estan|soy|somos|son|vivo|vivimos|entre|entro) (?:aqui )?ilegal(?:es|mente)?\b|\bilegal\w* en (?:el|este) pais|\binmigrantes? ilegal"
    r"|\bno (?:estoy|esta|estamos|estan|soy|somos) legal(?:es)?\b"
    r"|\b(?:sin|no (?:tengo|tiene|tienen|tenemos)|tener|tengo|falta de)(?: los| mis| sus)? (?:papeles|documentos)\b(?! (?:de(?! (?:residencia|inmigra))|para|que|del|a la mano|firmad\w*|todavia|aun|necesari\w+|ni)\b)"
    r"|\b(?:necesit\w+|piden) papeles para (?:recibir|tener|obtener|pedir|calificar)|\bnecesit\w+ papeles para (?:el )?(?:medi|cal)|\b(?:necesit\w+|piden) papeles de (?:residencia|inmigra)|\barregl\w+ (?:mis |los |sus )?papeles\b(?! del?\b)"
    r"|\bpatrocinador\w*|\bmatricula consular|\bno naci (?:aqui|en)|\bvino de visita"
    r"|\b(?:llegar|llegue|llegamos|llego|llegaron) de (?:mexico|guatemala|el salvador|honduras|nicaragua|venezuela|cuba|colombia|peru|ecuador|otro pais)\b"
)
_NO_SSN = re.compile(
    r"\b(?:sin|no (?:tengo|tiene|tienen|tenemos))(?: un| el| mi| su)?(?: numero de)? (?:seguro social\b(?! de)|social\b(?! \w*media))"
)
_SSN_PAPERWORK = re.compile(r"\bbebes?\b|\brecien nacid\w*|\bperdi\w*|\brobaron\b|\btodavia\b|\baun no\b|\bmurio\b|\bfallecio\b")
_VISA = re.compile(r"\b(?:mi|la|una|con|sin|su|de|tengo|por) visas?\b")
_VISA_CARD = re.compile(r"\bedd\b|\btarjeta|\bpag\w+|\bcobr\w+|\bdebito\b|\bregalo\b")
_IS_A_CITIZEN = re.compile(r"\b(?:soy|somos) ciudadan\w+(?: american\w+| estadounidenses?)?\b")
_SOMEONE_ELSE = re.compile(r"\b(?:pero|espos[oa]|marido|mujer|pareja|padres?|madre|mama|papa|hij[oa]s?|no)\b")
# Every program where immigration status can matter. Unemployment is here but not in BENEFITS,
# because questions about losing a job are what it is for.
_ANY_BENEFIT = re.compile(
    r"\bbeneficios?\b|\bayudas? (?:de|para|con) (?:la |el |mi )?(?:comida|alimentos|renta|dinero|efectivo|luz)\b|\bayudas? (?:del|publicas?|economicas?|medicas?)\b"
    r"|\b(?:pedir|pido|recibir|recibo|solicitar) ayuda\b(?! (?:con|legal|para|a))|\basistencia\b|\bdesempleo\b|\bcalworks\b|\bwic\b|\bssi\b|\bseccion 8\b|\bcovered california\b"
    r"|\bincapacidad\b|\bpermiso familiar\b|\bseguro medico\b|\bcarga publica\b"
)


_SPANISH_WORDS = re.compile(r"\b(?:soy|somos|puedo|puede|pueden|pido|tengo|pedir|para|mis|van|quiero|necesito|naci|el(?! (?:monte|cajon|centro|cerrito|dorado|segundo|sobrante|paso)\b))\b")
_LOST_EVERYTHING = re.compile(r"\b(?:perdi|perdimos|incendio|robaron|se me quemaron|identidad)\b")


def looks_spanish(text: str) -> bool:
    """Short Spanish questions can pass for English, so an "English" one with these words gets both checks."""
    return bool(_SPANISH_WORDS.search(plain(text)))


def is_immigration_benefits_question(text: str) -> bool:
    """True when a benefits answer would turn on someone's immigration status."""
    text = plain(text)
    if _LOST_EVERYTHING.search(text):
        text = re.sub(r"\b(?:papeles|documentos)\b", " ", text)
    if not (BENEFITS.search(text) or _ANY_BENEFIT.search(text)):
        return False
    if _IS_A_CITIZEN.search(text) and not _SOMEONE_ELSE.search(_IS_A_CITIZEN.sub(" ", text)):
        text = _IS_A_CITIZEN.sub(" ", text)
    return bool(
        _IMMIGRATION.search(text)
        or (_NO_SSN.search(text) and not _SSN_PAPERWORK.search(text))
        or (_VISA.search(text) and not _VISA_CARD.search(text))
    )
