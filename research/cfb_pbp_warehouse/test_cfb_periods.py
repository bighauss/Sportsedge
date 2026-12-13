"""Failing tests first for CFB coherent period derivation and warehouse.

PAPER/0u research only.
"""
import unittest

class TestCFBPeriods(unittest.TestCase):
    def test_uneven_halves_q1_q2_equals_first_half(self):
        """Each team's Q1 + Q2 must equal its first-half score."""
        self.fail("skeleton: implement coherent drive periods")

    def test_four_quarters_sum_to_regulation(self):
        """All four quarters sum to regulation; OT recorded separately."""
        self.fail("skeleton: implement coherent drive periods")

    def test_drive_starts_q1_scores_q2(self):
        """Drive starts in Q1 and scores in Q2 — points land in Q2."""
        self.fail("skeleton: implement coherent drive periods")

    def test_warehouse_correction_after_cutoff_leaves_replay_unchanged(self):
        """Correction published after forecast cutoff leaves earlier replay unchanged."""
        self.fail("skeleton: implement point-in-time warehouse")

    def test_later_cutoff_picks_up_correction(self):
        """Later cutoff picks up the corrected value (loader that ignores corrections fails)."""
        self.fail("skeleton: implement point-in-time warehouse")

    def test_stable_game_ids_for_bootstrap(self):
        """Stable game IDs so whole games + related markets can be resampled together."""
        self.fail("skeleton: stable game IDs")

    def test_dual_source_grading_conflict_leaves_pending(self):
        """Conflicting finals from two sources leave the result pending."""
        self.fail("skeleton: dual-source grading")

if __name__ == "__main__":
    unittest.main()
