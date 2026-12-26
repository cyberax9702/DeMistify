"""Spanish answers get the same checks as English ones, using only wording already on the site."""

from __future__ import annotations

import unittest

import no_local_env  # noqa: F401
from demistify import spanish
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


class SpanishTaxYears(unittest.TestCase):
    def test_a_year_the_guides_do_not_cover_is_not_answered(self):
        for q in ("¿Cuál era la deducción estándar en 2023?", "¿Cuánto era el crédito tributario por hijos para 2024?",
                  "Mi declaración de impuestos de 2022, ¿cómo la corrijo?", "¿Cuál es la deducción estándar para 2026?"):
            with self.subTest(q=q):
                search, out = ask(q)
                self.assertFalse(search.searched)
                self.assertEqual((out["status"], out["intent_category"]), ("abstained", "tax_year_not_held"))
                self.assertIn("prior-year", out["official_resources"][0]["url"])

    def test_other_questions_are_searched(self):
        for q in ("¿Cuál es la deducción estándar para 2025?", "¿Cuál es la deducción estándar?",
                  "Mi hijo nació en 2010, ¿puedo reclamar el crédito tributario por hijos?",
                  "Me desalojaron en 2023, ¿qué hago?", "¿Debo impuestos si gané 2000 dólares?"):
            with self.subTest(q=q):
                search, out = ask(q)
                self.assertTrue(search.searched)
                self.assertEqual(out["status"], "answered")


if __name__ == "__main__":
    unittest.main()
