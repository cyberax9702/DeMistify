"""The page's own scripts, run by Node.js over a stand-in for the browser (page_harness.js)."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

import no_local_env  # noqa: F401

HARNESS = Path(__file__).resolve().parent / "page_harness.js"
QUESTION = "How do I answer an eviction?"
GENERAL = "Something went wrong looking up the official rules."


def run(*steps, **options):
    done = subprocess.run(["node", str(HARNESS)], input=json.dumps({"steps": steps, **options}),
                          capture_output=True, text=True, timeout=30)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


def answer(text="Answer in 10 court days.", checklist=()):
    return {"json": {"status": "answered", "short_answer": text, "action_checklist": list(checklist)}}


def ask(question=QUESTION, reply=None):
    return {"do": "ask", "question": question, "reply": reply}


@unittest.skipUnless(shutil.which("node"), "needs Node.js")
class Checklist(unittest.TestCase):
    def test_a_tick_stays_with_its_step(self):
        out = run(ask(reply=answer(checklist=["Find the summons", "Call legal aid"])), {"do": "tick", "step": 0},
                  ask(reply=answer(checklist=["Look for the 10-day deadline on the summons", "Find the summons"])))
        self.assertEqual(out["seen"][-1]["ticks"],
                         [["Look for the 10-day deadline on the summons", False], ["Find the summons", True]])

    def test_a_tick_can_be_taken_back(self):
        out = run(ask(reply=answer(checklist=["A", "B"])), {"do": "tick", "step": 1}, {"do": "tick", "step": 1},
                  ask(reply=answer(checklist=["A", "B"])))
        self.assertEqual(out["seen"][-1]["ticks"], [["A", False], ["B", False]])

    def test_ticks_saved_by_position_are_not_guessed_at(self):
        first = run(ask(reply=answer(checklist=["A"])), {"do": "tick", "step": 0})
        key = next(k for k in first["storage"] if ".checklist." in k)
        for old in ('{"0":true}', "null", "[true]", "not json", '{"constructor":true}'):
            with self.subTest(old=old):
                out = run(ask(reply=answer(checklist=["A", "constructor"])), storage={key: old})
                self.assertEqual(out["seen"][-1]["ticks"][0], ["A", False])


@unittest.skipUnless(shutil.which("node"), "needs Node.js")
class Failures(unittest.TestCase):
    def last(self, reply, **options):
        return run(ask(reply=answer("Old answer")), ask("Can they raise my rent?", reply), **options)["seen"][-1]

    def test_every_failure_shows_one_plain_sentence(self):
        for name, reply, message in (
            ("crash", {"status": 500, "raw": "Internal Server Error"}, GENERAL),
            ("timeout page", {"status": 504, "raw": "<html>upstream</html>"}, GENERAL),
            ("list of details", {"status": 422, "json": {"detail": [{"msg": "too short"}]}}, GENERAL),
            ("nothing", {"status": 500, "raw": ""}, GENERAL),
            ("odd success", {"status": 200, "raw": "null"}, GENERAL),
            ("offline", {"offline": True}, "Could not reach Demistify right now."),
            ("our own message", {"status": 503, "json": {"detail": "Please try again tomorrow."}}, "Please try again tomorrow."),
        ):
            with self.subTest(name):
                seen = self.last(reply)
                self.assertEqual(seen["error"], message)
                self.assertIsNone(seen["answer"])  # the old answer is not the reply to this question
                self.assertEqual((seen["openTab"], seen["focused"]), ("tab-answer", "error-banner"))
                self.assertFalse(seen["loading"])

    def test_the_spanish_page_never_shows_an_english_error(self):
        spanish = "Hubo un problema al buscar las reglas oficiales."
        for detail, message in (("Please try again tomorrow.", spanish), ("x" * 5, spanish), (
                "You've reached the temporary rate limit for this free public service. Please wait a minute and try again.",
                "Llegó al límite temporal de este servicio gratuito. Espere un minuto e intente de nuevo.")):
            with self.subTest(detail):
                self.assertEqual(self.last({"status": 429, "json": {"detail": detail}}, language="es")["error"], message)

    def test_a_too_short_question_says_so_from_any_tab(self):
        seen = run({"do": "tab", "name": "notes"}, ask("a"))["seen"][-1]
        self.assertIn("Please type a short question", seen["error"])
        self.assertEqual((seen["openTab"], seen["focused"]), ("tab-answer", "error-banner"))

    def test_a_good_answer_clears_the_error(self):
        seen = run(ask(reply={"offline": True}), ask(reply=answer("New answer")))["seen"][-1]
        self.assertEqual((seen["error"], seen["answer"]), (None, "New answer"))


@unittest.skipUnless(shutil.which("node"), "needs Node.js")
class FeedbackTab(unittest.TestCase):
    ITEM = {"id": "c" * 32, "kind": "comment", "name": "", "text": "Hi", "up": 0, "down": 0,
            "created": 1, "updated": 1, "replies": []}

    def open(self, **options):
        return {"do": "tab", "name": "feedback", "reply": {"json": {"items": [self.ITEM]}}}

    def test_nothing_is_loaded_until_a_tab_is_opened(self):
        out = run(ask(reply=answer()))
        self.assertEqual([c[1] for c in out["calls"]], ["/v1/ask"])
        self.assertIn("/v1/feedback", [c[1] for c in run(self.open())["calls"]])
        self.assertIn("/v1/results", [c[1] for c in run({"do": "tab", "name": "tests"})["calls"]])

    def test_only_your_own_posts_can_be_changed(self):
        self.assertNotIn("Edit", run(self.open())["seen"][-1]["feedbackButtons"])
        out = run({"do": "write", "text": "Hi", "reply": {"json": self.ITEM}})
        self.assertIn("Edit", out["seen"][-1]["feedbackButtons"])
        self.assertRegex(out["calls"][0][2]["author"], r"^[a-f0-9]{32}$")
        owner = run(self.open(), storage={"demistify.local.testerCode": "abc123"})
        self.assertIn("Remove", owner["seen"][-1]["feedbackButtons"])

    def test_removing_asks_once_more(self):
        press = {"do": "press", "within": "feedback-list", "label": "Remove"}
        out = run({"do": "write", "text": "Hi", "reply": {"json": self.ITEM}}, press,
                  {**press, "reply": {"json": {"id": self.ITEM["id"], "removed": True}}})
        self.assertIn("Cancel", out["seen"][1]["feedbackButtons"])
        self.assertEqual([c[0] for c in out["calls"]], ["POST", "GET", "DELETE"])
        self.assertEqual(out["seen"][-1]["feedbackButtons"], [])


if __name__ == "__main__":
    unittest.main()
