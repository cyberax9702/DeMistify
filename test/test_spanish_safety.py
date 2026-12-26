"""Spanish answers get the same checks as English ones, using only wording already on the site."""

from __future__ import annotations

import unittest

import no_local_env  # noqa: F401
from demistify import spanish
from demistify.places import other_place
from test_answer_safety import Search, words

GUIDE = ("legal-es/es-cdss-pub13.pdf",)


def ask(q, text="La regla se explica aquí."):
    search = Search(text, files=GUIDE, years="2024 2025 2026")
    return search, search.ask(q)


class SpanishAnswers(unittest.TestCase):
    def test_a_personal_verdict_is_left_out(self):
        rule = "El condado decide cada caso."
        for verdict in ("Usted califica para CalFresh.", "Está exento de la regla.",
                        "Su mejor opción es detallar sus gastos.", "Usted debe reclamar el crédito."):
            with self.subTest(verdict=verdict):
                self.assertEqual(ask("Me cortaron CalFresh", f"{verdict} {rule}")[1]["short_answer"], rule)
                out = ask("Me cortaron CalFresh", verdict)[1]
                self.assertEqual((out["status"], out["citations"]), ("abstained", []))

    def test_more_ways_to_say_a_verdict(self):
        for text in ("Usted sí califica para CalFresh.", "Usted califica.", "Calificas para CalFresh.", "Sus hijos califican para Medi-Cal.",
                     "Usted tiene derecho al crédito.", "Le conviene detallar sus deducciones.", "Según la guía, usted califica para CalFresh.",
                     "Con esos ingresos, califica para CalFresh.", "Usted debe presentar como cabeza de familia.", "Usted no es elegible para Medi-Cal.",
                     "Usted no necesita presentar una declaración.", "Usted no está obligado a declarar.", "Su hogar califica para CalFresh.",
                     "Sí, usted tiene derecho a recibir Medi-Cal.", "Usted reúne los requisitos para CalFresh.", "Ustedes califican para CalFresh."):
            with self.subTest(text=text):
                self.assertEqual(spanish.without_verdicts(text), "")

    def test_rules_about_people_in_general_and_real_duties_stay(self):
        for text in ("Una persona que gana menos de ese límite es elegible para CalFresh.",
                     "Un hijo menor de 19 años califica para el crédito tributario por hijos.",
                     "El dinero de la cuenta que viene de SSI está exento.", "El Seguro Social está exento del impuesto de California.",
                     "Una mujer embarazada no tiene que cumplir las reglas de trabajo.", "Usted debe reclamar sus beneficios semanales al EDD.",
                     "Usted debe reclamar su sueldo ante el Comisionado Laboral.", "Debe reclamar el depósito por escrito.",
                     "Usted debe elegir un plan de Medi-Cal.", "Usted debe declarar todos sus ingresos.",
                     "Tiene que declarar las propinas como ingresos.", "Debe presentar el formulario 540 para reclamar el crédito.",
                     "Tiene que trabajar con su condado para renovar.", "Es elegible toda persona que vive en California.",
                     "Son elegibles los niños menores de 19.", "Califican los inquilinos con ingresos bajos.", "Está exento de cuotas el que gana poco."):
            with self.subTest(text=text):
                self.assertEqual(spanish.without_verdicts(text), text)

    def test_when_the_short_answer_is_only_a_verdict_the_rule_answers(self):
        text = ("## Respuesta corta\nUsted califica para CalFresh.\n## Qué significa la regla\n- El condado decide cada caso.\n"
                "- El condado revisa sus ingresos.\n## Términos explicados\n- CalFresh: Usted califica para CalFresh.")
        out = ask("Me cortaron CalFresh", text)[1]
        self.assertEqual((out["short_answer"], out["plain_english_steps"]),
                         ("El condado decide cada caso.", ["El condado revisa sus ingresos."]))
        self.assertEqual(out["jargon_glossary"], [])

    def test_good_answers_are_not_taken_for_nothing_found(self):
        for text in ("La información dice que los inquilinos no tienen que irse de inmediato.",
                     "Las guías oficiales no tienen costo y están en español.", "La página no menciona un límite, pero el condado decide."):
            with self.subTest(text=text):
                self.assertEqual(ask("Me cortaron CalFresh", text)[1]["short_answer"], text)
        for text in ("No se encontró información sobre este tema.", "No hay información en los documentos."):
            with self.subTest(text=text):
                self.assertEqual(ask("Me cortaron CalFresh", text)[1]["status"], "abstained")

    def test_lists_are_checked_too(self):
        text = ("## Respuesta corta\nHay reglas.\n## Qué significa la regla\n- Usted califica para CalFresh.\n"
                "- El condado revisa sus ingresos.\n## Lista de pasos\n- Usted debe reclamar el crédito.")
        out = ask("Me cortaron CalFresh", text)[1]
        self.assertEqual(out["plain_english_steps"], ["El condado revisa sus ingresos."])
        self.assertEqual(out["action_checklist"], [])

    def test_conditions_rights_and_deadlines_stay_exactly_as_written(self):
        for text in ("Usted califica para CalFresh si sus ingresos son bajos.",
                     "Usted tiene derecho a recibir una audiencia.",
                     "Debe presentar una respuesta dentro de 10 días de corte.",
                     "Usted está exento de cuotas solo si la corte lo aprueba antes de la audiencia.",
                     "Pregunte al condado si usted califica para CalFresh."):
            with self.subTest(text=text):
                self.assertEqual(ask("Me cortaron CalFresh", text)[1]["short_answer"], text)

    def test_saying_nothing_was_found_is_not_an_answer(self):
        out = ask("Me cortaron CalFresh", "Los documentos oficiales no contienen información sobre esto.")[1]
        self.assertEqual((out["status"], out["short_answer"]), ("abstained", spanish.NO_SOURCE))

    def test_personal_questions_get_the_general_rules_notice(self):
        self.assertIn(spanish.GENERAL_RULES, ask("¿Califico para CalFresh?")[1]["framing_notice"])
        both = ask("Me quieren desalojar, ¿tengo que irme?")[1]["framing_notice"]
        self.assertTrue(both.startswith(spanish.URGENT) and both.endswith(spanish.GENERAL_RULES))
        self.assertIsNone(ask("¿Cómo funciona CalFresh?")[1]["framing_notice"])

    def test_no_new_spanish_was_written(self):
        for sentence in spanish.GENERAL_RULES.split(". "):
            self.assertIn(sentence.rstrip("."), spanish.DISCLAIMER)


class MiIsNotMichigan(unittest.TestCase):
    def test_the_spanish_word_for_my_is_not_a_state(self):
        for q in ("¿Pueden echarme de mi casa?", "hay moho en mi apartamento y el dueño no hace nada", "me robaron dinero de mi cuenta, ¿qué hago?",
                  "ME QUIEREN SACAR DE MI CASA", "mi desempleo fue negado, ¿cómo apelo?",
                  "¿Me pueden sacar de MI casa?"):
            with self.subTest(q=q):
                self.assertIsNone(other_place(q))
        for q in ("eviction in mi", "I live in MI", "Vivo en MI, me desalojan", "Detroit mi eviction", "got evicted in ann arbor mi what now",
                  "i live in flint mi can my landlord raise my rent"):
            with self.subTest(q=q):
                self.assertEqual(other_place(q).name, "Michigan")


class SpanishTaxYears(unittest.TestCase):
    def test_a_year_the_guides_do_not_cover_is_not_answered(self):
        for q in ("¿Cuál era la deducción estándar en 2023?", "¿Cuánto era el crédito tributario por hijos para 2024?",
                  "Mi declaración de impuestos de 2022, ¿cómo la corrijo?", "¿Cuál es la deducción estándar para 2026?",
                  "cuanto es la deduccion estandar 2023", "¿CalEITC 2024?", "¿Cuál es la deducción estándar para 2025 y 2026?"):
            with self.subTest(q=q):
                search, out = ask(q)
                self.assertFalse(search.searched)
                self.assertEqual((out["status"], out["intent_category"]), ("abstained", "tax_year_not_held"))
                self.assertIn("prior-year", out["official_resources"][0]["url"])

    def test_other_questions_are_searched(self):
        for q in ("¿Cuál es la deducción estándar para 2025?", "¿Cuál es la deducción estándar?",
                  "Mi hijo nació en 2010, ¿puedo reclamar el crédito tributario por hijos?",
                  "Me desalojaron en 2023, ¿qué hago?", "Recibí un aviso del IRS en 2024, ¿qué hago?",
                  "me embargaron el sueldo en 2024 por impuestos", "¿Debo impuestos si gané 2000 dólares?"):
            with self.subTest(q=q):
                search, out = ask(q)
                self.assertTrue(search.searched)
                self.assertEqual(out["status"], "answered")


if __name__ == "__main__":
    unittest.main()
