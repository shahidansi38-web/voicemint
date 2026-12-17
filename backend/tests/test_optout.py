import unittest
from app.agent import is_stop

class OptOutTests(unittest.TestCase):
    def test_software_migration_is_not_optout(self):
        for phrase in ["We want to stop using NAV and migrate to Business Central.",
                       "We need to stop manual reporting.",
                       "We will stop running our legacy ERP next year."]:
            with self.subTest(phrase=phrase): self.assertFalse(is_stop(phrase))
    def test_direct_refusal_remains_immediate(self):
        for phrase in ["Stop.", "Please stop!", "Stop please.", "Can you stop?",
                       "Please stop using my data.", "Stop calling me.",
                       "Don’t call me again.", "No thanks.", "I am not interested.",
                       "Leave me alone.", "Please remove me from your list."]:
            with self.subTest(phrase=phrase): self.assertTrue(is_stop(phrase))
