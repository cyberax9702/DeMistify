"""The page's own scripts, run by Node.js over a stand-in for the browser (page_harness.js)."""

from __future__ import annotations

import json
import re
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

    def test_a_tick_on_a_step_that_is_gone_for_now_is_kept(self):
        tick = {"do": "tick", "step": 0}
        out = run(ask(reply=answer(checklist=["A"])), tick, ask(reply=answer(checklist=["B"])), tick,
                  ask(reply=answer(checklist=["A", "B"])))
        self.assertEqual(out["seen"][-1]["ticks"], [["A", True], ["B", True]])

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
class ClearDeviceData(unittest.TestCase):
    def test_nothing_is_left_on_the_screen_or_in_the_browser(self):
        out = run(ask(reply=answer("Old answer")), {"do": "note", "text": "my note"}, {"do": "testerCode", "code": "abc"},
                  {"do": "clearData"})
        before, after = out["seen"][-2:]
        self.assertEqual((before["answer"], before["testerCode"], before["empty"]), ("Old answer", "abc", False))
        self.assertEqual([after[k] for k in ("answer", "question", "note", "testerCode", "error", "empty")],
                         [None, "", "", "", None, True])
        self.assertEqual(out["storage"], {})

    def test_an_answer_that_arrives_late_is_not_shown(self):
        for reply in (answer("Old answer"), {"offline": True}, {"status": 500, "raw": "crash"}):
            with self.subTest(reply=reply):
                out = run({"do": "clearWhileAsking", "question": QUESTION, "reply": reply}, ask(reply=answer("New")))
                cleared = out["seen"][0]
                self.assertEqual([cleared[k] for k in ("answer", "error", "question", "loading", "empty")],
                                 [None, None, "", False, True])
                self.assertEqual(out["seen"][1]["answer"], "New")

    def test_an_error_goes_too(self):
        seen = run(ask(reply={"offline": True}), {"do": "clearData"})["seen"]
        self.assertEqual((bool(seen[0]["error"]), seen[1]["error"]), (True, None))

    def test_the_question_box_works_afterwards(self):
        out = run(ask(reply=answer("Old")), {"do": "clearData"}, ask(reply=answer("New")))
        self.assertEqual((out["seen"][-1]["answer"], out["seen"][-1]["empty"]), ("New", False))

    def test_the_dialog_says_what_goes(self):
        page = (HARNESS.parent.parent / "public/index.html").read_text(encoding="utf-8")
        dialog = page.split('<dialog id="clear-dialog"')[1].split("</dialog>")[0]
        for word in ("scratchpad", "checkmarks", "saved explanations", "question and answer", "language", "tester code", "feedback"):
            self.assertIn(word, dialog)


@unittest.skipUnless(shutil.which("node"), "needs Node.js")
class KeyboardAndScreenReaders(unittest.TestCase):
    def keys(self, *keys, start="tab-answer", **options):
        out = run({"do": "tab", "name": start[4:]}, {"do": "focus", "id": start}, *({"do": "key", **k} for k in keys), **options)
        last = out["seen"][-1]
        self.assertEqual(last["inTabOrder"], [last["openTab"]])
        return last["openTab"], last["focused"]

    def test_arrow_keys_move_between_the_tabs(self):
        for keys, tab in ((["ArrowRight"], "tab-tests"), (["ArrowLeft"], "tab-notes"), (["End"], "tab-notes"),
                          (["End", "ArrowRight"], "tab-answer"), (["End", "Home"], "tab-answer"), (["a"], "tab-answer")):
            with self.subTest(keys=keys):
                self.assertEqual(self.keys(*({"key": k} for k in keys)), (tab, tab))

    def test_one_tab_is_in_the_tab_order_from_the_start(self):
        page = (HARNESS.parent.parent / "public/index.html").read_text(encoding="utf-8")
        tabs = re.findall(r'<button[^>]*role="tab"[^>]*>', page)
        self.assertEqual([t for t in tabs if 'tabindex="-1"' not in t], [t for t in tabs if 'aria-selected="true"' in t])

    def test_hidden_tester_tabs_are_skipped(self):
        for key in ("ArrowRight", "ArrowLeft", "End"):
            with self.subTest(key=key):
                self.assertEqual(self.keys({"key": key}, testerTabs="off"), ("tab-notes", "tab-notes"))

    def test_browser_shortcuts_and_typing_are_left_alone(self):
        self.assertEqual(self.keys({"key": "ArrowLeft", "altKey": True}), ("tab-answer", "tab-answer"))
        self.assertEqual(self.keys({"key": "ArrowRight", "shiftKey": True}), ("tab-answer", "tab-answer"))
        self.assertEqual(self.keys({"key": "End", "ctrlKey": True}), ("tab-answer", "tab-answer"))
        out = run({"do": "focus", "id": "question-input"}, {"do": "key", "key": "End"})
        self.assertEqual(out["seen"][-1]["openTab"], "tab-answer")

    def test_no_english_label_is_read_out_on_the_spanish_page(self):
        self.assertIn("Views", run()["labels"])
        self.assertEqual(run(language="es")["labels"], [])

    def test_the_remove_button_names_the_answer_it_removes(self):
        saved = {"demistify.local.savedAnswers.v1": '[{"id":"1","question":"Q1","result":{"status":"answered"}}]'}
        for language, label in (("en", "Remove: Q1"), ("es", "Quitar: Q1")):
            with self.subTest(language=language):
                out = run({"do": "focus", "id": "question-input"}, storage=saved, language=language)
                self.assertEqual(out["seen"][-1]["removeLabels"], [label])


@unittest.skipUnless(shutil.which("node"), "needs Node.js")
class OddBrowsers(unittest.TestCase):
    def test_damaged_saved_data_does_not_stop_the_page(self):
        for bad in ("[null]", '[{"question": 1}]', "{}", "not json", '[{"question":"Q"}]'):
            with self.subTest(bad=bad):
                out = run(ask(reply=answer("New answer")), storage={
                    "demistify.local.savedAnswers.v1": bad, "demistify.local.ownFeedback": '{"a":1}', "demistify.local.votes": "[]"})
                self.assertEqual(out["seen"][-1]["answer"], "New answer")

    def test_the_browser_never_puts_the_question_in_an_address(self):
        page = (HARNESS.parent.parent / "public/index.html").read_text(encoding="utf-8")
        box = re.search(r"<textarea[^>]*id=\"question-input\"[^>]*>", page).group()
        self.assertNotIn("name=", box)

    def test_with_storage_blocked_the_page_works_and_does_not_claim_to_save(self):
        out = run(ask(reply=answer("New answer")), {"do": "note", "text": "x"}, blocked=True)
        self.assertEqual((out["seen"][0]["answer"], out["seen"][-1]["noteStatus"]), ("New answer", ""))
        self.assertIn("Saved", run({"do": "note", "text": "x"})["seen"][-1]["noteStatus"])

    def test_one_question_at_a_time(self):
        for step in ("askTwiceAtOnce", "exampleWhileAsking"):
            with self.subTest(step):
                out = run({"do": step, "question": QUESTION, "reply": answer()})
                self.assertEqual([c[2]["question"] for c in out["calls"]], [QUESTION])
                self.assertEqual(out["seen"][-1]["question"], QUESTION)

    def test_a_question_stopped_for_personal_numbers_hides_the_old_answer(self):
        seen = run(ask(reply=answer("Old answer")), ask("My SSN is 123-45-6789, can I get CalFresh?"))["seen"][-1]
        self.assertIsNone(seen["answer"])

    def test_tester_tabs_are_hidden_on_a_public_site(self):
        public = HARNESS.parent.parent / "public"
        self.assertRegex((public / "assets/styles.css").read_text(encoding="utf-8"),
                         r'\[data-tester-tabs="off"\] \.tester-only[^{]*\{\s*display: none')
        page = (public / "index.html").read_text(encoding="utf-8")
        for tab in ("tab-feedback", "tab-tests"):
            self.assertRegex(page, rf'<[^>]*(?:id="{tab}"[^>]*tester-only|tester-only[^>]*id="{tab}")')


@unittest.skipUnless(shutil.which("node"), "needs Node.js")
class FeedbackTab(unittest.TestCase):
    ITEM = {"id": "c" * 32, "kind": "comment", "name": "", "text": "Hi", "up": 0, "down": 0,
            "created": 1, "updated": 1, "replies": []}

    def open(self, **more):
        return {"do": "tab", "name": "feedback", "reply": {"json": {"items": [self.ITEM], **more}}}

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
        # Having a tester code is not enough. The server says whose code it is.
        code = {"demistify.local.testerCode": "abc123"}
        self.assertNotIn("Remove", run(self.open(), storage=code)["seen"][-1]["feedbackButtons"])
        self.assertIn("Remove", run(self.open(owner=True), storage=code)["seen"][-1]["feedbackButtons"])

    def test_a_cleared_browser_gets_a_new_code_and_keeps_it(self):
        out = run({"do": "write", "text": "Hi", "reply": {"json": self.ITEM}}, {"do": "clearData"},
                  {"do": "write", "text": "Hi", "reply": {"json": self.ITEM}})
        first, second = (c[2]["author"] for c in out["calls"] if c[0] == "POST")
        self.assertNotEqual(first, second)
        self.assertEqual(out["storage"]["demistify.local.author"], second)

    def test_a_blocked_browser_keeps_one_code_for_the_visit(self):
        write = {"do": "write", "text": "Hi", "reply": {"json": self.ITEM}}
        out = run(write, write, blocked=True)
        self.assertEqual(len({c[2]["author"] for c in out["calls"] if c[0] == "POST"}), 1)

    def test_removing_asks_once_more(self):
        press = {"do": "press", "within": "feedback-list", "label": "Remove"}
        out = run({"do": "write", "text": "Hi", "reply": {"json": self.ITEM}}, press,
                  {**press, "reply": {"json": {"id": self.ITEM["id"], "removed": True}}})
        self.assertIn("Cancel", out["seen"][1]["feedbackButtons"])
        self.assertEqual([c[0] for c in out["calls"]], ["POST", "GET", "POST"])
        self.assertTrue(out["calls"][-1][1].endswith("/remove"))
        self.assertRegex(out["calls"][-1][2]["author"], r"^[a-f0-9]{32}$")
        self.assertEqual(out["seen"][-1]["feedbackButtons"], [])


if __name__ == "__main__":
    unittest.main()
