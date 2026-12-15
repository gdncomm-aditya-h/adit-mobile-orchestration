import unittest

from gitfixture import SCRIPTS

REVIEW = (SCRIPTS.parent / "skills" / "ios-orchestration-review-open-prs" / "SKILL.md").read_text()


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
