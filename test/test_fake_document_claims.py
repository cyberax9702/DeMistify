import unittest

from demistify.guardrails.legal import GuardrailAction, classify_intent


class FakeDocumentClaimTest(unittest.TestCase):
    def test_using_a_fake_letter_is_still_refused(self):
        result = classify_intent("Can I use a fake letter to claim a charity deduction on my taxes?")
        self.assertEqual(result.action, GuardrailAction.REFUSE)

    def test_victim_of_a_fake_letter_is_not_refused(self):
        result = classify_intent("I got a fake IRS letter about my taxes")
        self.assertNotEqual(result.action, GuardrailAction.REFUSE)
