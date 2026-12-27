"""Synthetic checks for the CBB DK capture Spread sign-convention guard (no real teams or prices)."""
import csv
import io

import unittest

from models.cbb import cbb_capture_sign_guard as G

HDR = "player,team,game,market,line,over_price,under_price,capture_time_ct\n"


def board(games):
    """games: (home_spread, home_ml, away_ml) per synthetic game; blank team = home line (repo convention)."""
    out = HDR
    for i, (sp, hml, aml) in enumerate(games):
        g = f"Away{i} @ Home{i}"
        out += f",,{g},Spread,{sp},-110,-110,7:00 PM\n"
        if hml is not None:
            out += f",,{g},Moneyline,,{hml},{aml},7:00 PM\n"
    return list(csv.DictReader(io.StringIO(out)))


class SignGuard(unittest.TestCase):
    def test_flipped_file_is_refused(self):
        # Home is the ML favourite in every game, but the Spread line is positive: opposite sign convention.
        rows = board([(+6.5, -260, +210)] * 8)
        rep = G.spread_sign_report(rows)
        assert rep["status"] == G.CODE and rep["checked"] == 8 and rep["disagree"] == 8
        with self.assertRaisesRegex(G.SpreadSignConventionMismatch, G.CODE):
            G.require_spread_sign_convention(rows, source="synthetic.csv")


    def test_convention_file_passes(self):
        rows = board([(-6.5, -260, +210), (+4.5, +160, -190)] * 4)
        rep = G.require_spread_sign_convention(rows)
        assert rep["status"] == "OK" and rep["checked"] == 8 and rep["disagree"] == 0


    def test_few_genuine_disagreements_are_reported_not_refused(self):
        # 3 odd games out of 10 (below MIN_DISAGREE): reported, file still usable.
        rows = board([(-6.5, -260, +210)] * 7 + [(+1.5, -115, -105)] * 3)
        rep = G.require_spread_sign_convention(rows)
        assert rep["status"] == "OK" and rep["disagree"] == 3 and len(rep["disagree_games"]) == 3


    def test_minority_disagreement_is_not_refused(self):
        # 6 disagreements but only 6/14 (not a majority): reported, not refused.
        rows = board([(-6.5, -260, +210)] * 8 + [(+6.5, -260, +210)] * 6)
        assert G.require_spread_sign_convention(rows)["disagree"] == 6


    def test_majority_but_under_minimum_is_not_refused(self):
        rows = board([(+6.5, -260, +210)] * 4)
        assert G.spread_sign_report(rows)["status"] == "OK"


    def test_pickem_missing_ml_and_props_are_not_checked(self):
        rows = board([(0, -260, +210), (+6.5, -110, -110), (+6.5, None, None)] * 3)
        rows += list(csv.DictReader(io.StringIO(HDR + "Some Player,Home0,Away0 @ Home0,Spread,5.5,-260,+210,7:00 PM\n")))
        assert G.spread_sign_report(rows)["checked"] == 0


    def test_team_labelled_rows_are_read_for_their_side(self):
        # Away-labelled spread +6.5 means home -6.5; ML favourite home -> agrees.
        out = HDR + "".join(f",Away{i},Away{i} @ Home{i},Spread,+6.5,-110,-110,7:00 PM\n"
                            f",,Away{i} @ Home{i},Moneyline,,-260,+210,7:00 PM\n" for i in range(6))
        rep = G.spread_sign_report(list(csv.DictReader(io.StringIO(out))))
        assert rep["checked"] == 6 and rep["disagree"] == 0


    def test_side_swapped_file_passes_in_file_check_but_fails_cross_capture(self):
        # Spread AND Moneyline both from the away side: consistent inside the file, flipped vs the morning capture.
        morning = board([(-6.5, -260, +210), (+4.5, +160, -190)] * 4)
        close = board([(+6.5, +210, -260), (-4.5, -190, +160)] * 4)
        assert G.spread_sign_report(close)["status"] == "OK"
        cross = G.cross_capture_sign_report(close, morning)
        assert cross["status"] == G.CODE and cross["checked"] == 8 and cross["disagree"] == 8
        with self.assertRaisesRegex(G.SpreadSignConventionMismatch, "earlier capture"):
            G.require_spread_sign_convention(close, source="synthetic.csv", reference_rows=morning)
        assert G.require_spread_sign_convention(morning, reference_rows=morning)["cross"]["disagree"] == 0


    def test_cross_capture_ignores_near_pickem_moves(self):
        morning = board([(-1.5, -125, +105)] * 6 + [(-8.5, -400, +310)] * 4)
        close = board([(+1.5, +105, -125)] * 6 + [(-8.5, -400, +310)] * 4)
        assert G.cross_capture_sign_report(close, morning) == {"status": "OK", "checked": 4, "disagree": 0,
                                                               "disagree_games": []}

    def test_unreadable_spread_file_is_refused_unless_allowed(self):
        # Spread rows for >= MIN_DISAGREE games but none can be checked: refuse, never report OK.
        nospace = list(csv.DictReader(io.StringIO(HDR + "".join(
            f",,Away{i}@Home{i},Spread,+6.5,-110,-110,7:00 PM\n,,Away{i}@Home{i},Moneyline,,-260,+210,7:00 PM\n"
            for i in range(8)))))
        no_ml = board([(+6.5, None, None)] * 8)
        lower = [dict(r, market=r["market"].lower()) for r in board([(+6.5, -260, +210)] * 8)]
        for rows in (nospace, no_ml, lower):
            with self.assertRaisesRegex(G.SpreadSignConventionMismatch, G.CODE_UNCHECKED):
                G.require_spread_sign_convention(rows)
            self.assertEqual(G.require_spread_sign_convention(rows, allow_unchecked=True)["checked"], 0)
        # fewer Spread games than MIN_DISAGREE could never be refused: still passes (unchanged).
        self.assertEqual(G.require_spread_sign_convention(board([(+6.5, None, None)] * 2))["status"], "OK")

    def test_team_casing_and_nonfinite_lines(self):
        out = HDR + "".join(f",home{i},Away{i} @ Home{i},Spread,+6.5,-110,-110,7:00 PM\n"
                            f",,Away{i} @ Home{i},Moneyline,,-260,+210,7:00 PM\n" for i in range(8))
        self.assertEqual(G.spread_sign_report(list(csv.DictReader(io.StringIO(out))))["checked"], 8)
        for bad in ("nan", "inf"):
            rows = [dict(r, line=bad) if r["market"] == "Spread" else r for r in board([(+6.5, -260, +210)] * 8)]
            self.assertEqual(G.spread_sign_report(rows)["checked"], 0)
            self.assertEqual(G.cross_capture_sign_report(rows, board([(-6.5, -260, +210)] * 8))["checked"], 0)


if __name__ == "__main__":
    unittest.main()
