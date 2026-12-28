"""Synthetic examples for the trusted homelab pilot. Run from this directory."""

import json
import unittest
from pathlib import Path

from score import FIELDS, blank, score, unique


class ScoreTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(Path(__file__).with_name("example.json").read_text())
        self.rows = self.data["weeks"]

    def decision(self):
        return score(self.data)["decision"]

    def test_example(self):
        self.assertEqual(self.decision(), "ADVANCE")
        self.assertEqual(score(self.data)["completed_of_eligible"], [5, 6])
        self.assertEqual(score(self.data)["weeks_with_reuse"], 3)
        self.assertIsNone(score(self.data)["joint_reuse_of_shared"])

    def test_unmeasured(self):
        self.assertEqual(score(blank())["decision"], "HOLD")
        self.data["preflight_passed"] = False
        self.assertEqual(self.decision(), "HOLD")
        self.data["preflight_passed"] = True
        self.rows[1]["started"] = None
        self.assertEqual(self.decision(), "INCOMPLETE")

    def test_incident_takes_priority(self):
        self.data["incidents"] = 1
        self.assertEqual(self.decision(), "STOP")
        self.data["would_use_again"] = None
        self.data["preflight_passed"] = False
        self.assertEqual(self.decision(), "STOP")

    def test_zero_opportunities(self):
        for row in self.rows:
            row.update(dict.fromkeys(FIELDS, 0))
        self.data.update(opportunity_users=0, repeat_users=0, active_by_day_7=0, would_use_again=0)
        self.assertEqual(self.decision(), "INSUFFICIENT")
        self.assertIsNone(score(self.data)["completed_of_eligible"])

    def test_no_final_opportunity(self):
        self.rows[3].update(dict.fromkeys(FIELDS, 0))
        self.assertEqual(self.decision(), "INSUFFICIENT")

    def test_concentrated_in_two_weeks(self):
        for i in [1, 2]:
            self.rows[i].update(dict.fromkeys(FIELDS, 0))
        self.assertEqual(self.decision(), "INSUFFICIENT")

    def test_last_week_cannot_be_substituted(self):
        self.rows[2], self.rows[3] = self.rows[3], self.rows[2]
        self.assertEqual(self.decision(), "ITERATE")

    def test_three_users_and_conditional_sharing(self):
        self.data.update(homelab_users=4, opportunity_users=3, repeat_users=2, would_use_again=2)
        self.rows[0].update(shared_opportunities=2, joint_reuse=1)
        self.assertEqual(self.decision(), "ADVANCE")
        self.assertEqual(score(self.data)["joint_reuse_of_shared"], [1, 2])
        self.assertEqual(score(self.data)["opportunity_users_of_homelab"], [3, 4])
        self.data["repeat_users"] = 1
        self.assertEqual(self.decision(), "ITERATE")

    def test_tied_votes_are_not_a_majority(self):
        self.data.update(homelab_users=2, opportunity_users=2, repeat_users=2)
        self.assertEqual(self.decision(), "ITERATE")
        self.data["would_use_again"] = 2
        self.assertEqual(self.decision(), "ADVANCE")

    def test_solo_sharing_and_inconsistent_totals(self):
        self.rows[0]["shared_opportunities"] = 1
        with self.assertRaises(ValueError):
            score(self.data)
        self.rows[0]["shared_opportunities"] = 0
        self.data["repeat_users"] = 0
        with self.assertRaises(ValueError):
            score(self.data)

    def test_single_week_cannot_count_as_return(self):
        self.rows[0]["reused"] = self.rows[1]["reused"] = 0
        self.data["repeat_users"] = 0
        self.assertEqual(self.decision(), "ITERATE")

    def test_other_accounts_without_opportunity(self):
        self.data["homelab_users"] = 6
        self.assertEqual(self.decision(), "ADVANCE")
        self.assertEqual(score(self.data)["opportunity_users_of_homelab"], [1, 6])

    def test_completion_threshold(self):
        self.rows[0].update(opportunities=1, started=1, completed=1)
        self.rows[3].update(opportunities=1, started=1, completed=1)
        self.assertEqual(self.decision(), "ADVANCE")
        self.rows[2]["opportunities"] = 2
        self.assertEqual(self.decision(), "ITERATE")

    def test_optional_early_use_and_required_votes(self):
        self.data["active_by_day_7"] = 0
        self.assertEqual(self.decision(), "ADVANCE")
        self.data["would_use_again"] = 0
        self.assertEqual(self.decision(), "ITERATE")

    def test_large_numbers_do_not_replace_return(self):
        self.rows[1].update(opportunities=100, started=100, completed=100, reused=0)
        self.assertEqual(self.decision(), "ITERATE")

    def test_reject_bad_counts_and_identifiers(self):
        for invalid in [True, -1, 1.0, "2", 3]:
            self.rows[0]["completed"] = invalid
            with self.assertRaises(ValueError):
                score(self.data)
        self.rows[0]["completed"] = 2
        self.rows[0]["visit_id"] = "private"
        with self.assertRaises(ValueError):
            score(self.data)

    def test_reject_duplicate_keys(self):
        with self.assertRaises(ValueError):
            json.loads('{"weeks":[],"weeks":[]}', object_pairs_hook=unique)


if __name__ == "__main__":
    unittest.main()
