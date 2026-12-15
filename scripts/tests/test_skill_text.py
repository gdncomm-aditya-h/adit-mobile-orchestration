import unittest

from gitfixture import SCRIPTS

REVIEW = (SCRIPTS.parent / "skills" / "review-open-prs" / "SKILL.md").read_text()


class ReviewSkillTextTest(unittest.TestCase):
    def test_request_changes_flag_is_documented_and_opt_in(self):
        self.assertGreaterEqual(REVIEW.count("--request-changes"), 4)
        self.assertIn("never implied", REVIEW)

    def test_approving_is_the_default_and_has_no_flag(self):
        self.assertNotIn("--approve", REVIEW)

    def test_the_old_blanket_ban_is_gone(self):
        self.assertNotIn("Never `REQUEST_CHANGES`", REVIEW)

    def test_only_critical_and_security_request_changes(self):
        self.assertIn("`major` and `risky` findings never request changes", REVIEW)

    def test_a_block_can_be_lifted_without_flags_and_by_dismissal(self):
        for text in ("on every run and with no flag", "/dismissals", "block lifted", "changes-requested",
                     "Only a review whose id is recorded as `block`"):
            self.assertIn(text, REVIEW)


if __name__ == "__main__":
    unittest.main()


SHIP = (SCRIPTS.parent / "skills" / "ticket-to-pr" / "SKILL.md").read_text()


class ShipSkillTextTest(unittest.TestCase):
    def test_model_and_effort_card_defaults_to_keep_current_and_reaches_the_sub_agent(self):
        for text in ("four questions", "Keep current (Recommended)", "set_session_model", "`model` and `effort` arguments", "headless or delegated run"):
            self.assertIn(text, SHIP)
