"""Synthetic play-by-play only: no provider rows."""
import os
import sys
import unittest

import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import extract as X  # noqa: E402

H, A = 10, 20


def pbp(events, game=1):
    """events: (period, "m:ss", type, team, text, made, kwargs)"""
    rows, hs, as_ = [], 0, 0
    for i, (per, clk, typ, team, text, made, *kw) in enumerate(events):
        m, s = map(int, clk.split(":"))
        pts = 0
        if made:
            pts = 1 if typ == "MadeFreeThrow" else 3 if "three point" in text.lower() else 2
        hs, as_ = hs + pts * (team == H), as_ + pts * (team == A)
        rows.append({"game_id": game, "order_index": i, "period_number": per, "clock_minutes": m,
                     "clock_seconds": s, "type_text": typ, "text": text, "team_id": team, "scoring_play": made,
                     "home_team_id": H, "away_team_id": A, "home_score": hs, "away_score": as_,
                     "foul_class": None, "ft_trip_kind": None, "athlete_id_1": 5., **(kw[0] if kw else {})})
    return pd.DataFrame(rows)


SHOT_MISS = "P misses 9-foot jumper"
THREE = "P makes 24-foot three point jumper"


class Extract(unittest.TestCase):
    def test_possessions_types_and_clock(self):
        p = X.possessions(pbp([
            (1, "19:40", "JumpShot", H, THREE, True),
            (1, "19:20", "LayUpShot", A, "P misses layup", False),
            (1, "19:18", "Offensive Rebound", A, "P Offensive Rebound.", False),
            (1, "19:17", "TipShot", A, "P makes 0-foot tip in layup", True),
            (1, "19:00", "Lost Ball Turnover", H, "P bad pass turnover", False),
            (1, "18:50", "JumpShot", A, SHOT_MISS, False),
            (1, "18:47", "Defensive Rebound", H, "P Defensive Rebound.", False),
            (1, "18:30", "JumpShot", H, "P Made Three Point Jumper.", True)]))
        self.assertEqual(p.off.tolist(), [H, A, H, A, H])
        self.assertEqual(p.pts.tolist(), [3, 2, 0, 0, 3])
        self.assertEqual(p.sec.tolist(), [20, 23, 17, 10, 20])
        self.assertEqual((p.three_a.sum(), p.rim_a.sum(), p.rim_m.sum(), p.mid_a.sum()), (2, 2, 1, 1))
        self.assertEqual(p.oreb.tolist(), [0, 1, 0, 0, 0])
        self.assertEqual(p.margin.tolist(), [0, -3, 1, -1, 1])

    def test_and_one_stays_one_possession(self):
        p = X.possessions(pbp([
            (1, "19:40", "LayUpShot", H, "P makes layup", True),
            (1, "19:40", "PersonalFoul", A, "Foul on Q.", False),
            (1, "19:40", "MadeFreeThrow", H, "P makes free throw 1 of 1", True),
            (1, "19:20", "JumpShot", A, SHOT_MISS, False)]))
        self.assertEqual((len(p), p.pts[0], p.andone[0], p.dfoul[0], p.ft_a[0]), (2, 3, 1, 1, 1))
        self.assertEqual(p.def_fouls.tolist(), [0, 0])

    def test_same_team_after_make_or_turnover_is_new(self):
        p = X.possessions(pbp([
            (1, "19:40", "LayUpShot", H, "P makes layup", True),
            (1, "19:10", "JumpShot", H, SHOT_MISS, False),
            (1, "19:00", "Lost Ball Turnover", H, "t", False), (1, "18:00", "JumpShot", H, SHOT_MISS, False)]))
        self.assertEqual(len(p), 3)

    def test_fouls_count_to_bonus_and_reset(self):
        ev = [(1, f"{19 - i}:00", "PersonalFoul", A, "Foul on Q.", False) for i in range(6)]
        ev += [(1, "12:00", "JumpShot", H, SHOT_MISS, False), (1, "11:40", "JumpShot", A, SHOT_MISS, False),
               (1, "11:20", "PersonalFoul", A, "Foul on Q.", False),
               (1, "11:20", "MadeFreeThrow", H, "P misses free throw 1 of 1", False),
               (2, "19:30", "JumpShot", H, SHOT_MISS, False),
               (2, "19:00", "PersonalFoul", H, "Foul on P.", False, {"foul_class": "offensive"}),
               (2, "18:50", "JumpShot", A, SHOT_MISS, False),
               (3, "4:50", "JumpShot", H, SHOT_MISS, False), (3, "4:30", "JumpShot", A, SHOT_MISS, False)]
        p = X.possessions(pbp(ev))
        self.assertEqual(p.def_fouls.tolist(), [0, 0, 6, 0, 0, 0, 1])   # overtime keeps the second-half count
        self.assertEqual(X.bonus_state(p.def_fouls[2] + 1), 1)
        self.assertEqual(p.dfoul.tolist()[:3], [6, 0, 1])
        self.assertEqual([int(X.bonus_state(k)) for k in (6, 7, 9, 10)], [0, 1, 1, 2])

    def test_technicals_excluded_and_dead_ball_rebound_ignored(self):
        p = X.possessions(pbp([
            (1, "19:40", "MadeFreeThrow", A, "Q makes free throw 1 of 2", True, {"ft_trip_kind": "technical"}),
            (1, "19:30", "MadeFreeThrow", H, "P missed Free Throw.", False),
            (1, "19:30", "Offensive Rebound", H, "Home Offensive Rebound.", False, {"athlete_id_1": None}),
            (1, "19:30", "MadeFreeThrow", H, "P made Free Throw.", True)]))
        self.assertEqual((len(p), p.oreb[0], p.ft_a[0], p.pts[0]), (1, 0, 2, 1))

    def test_chances_sum_to_possessions(self):
        ev = pbp([(1, "19:40", "JumpShot", H, SHOT_MISS, False),
                  (1, "19:38", "Offensive Rebound", H, "P Offensive Rebound.", False),
                  (1, "19:30", "JumpShot", H, THREE, True), (1, "19:00", "JumpShot", A, SHOT_MISS, False)])
        c, p = X.possessions(ev, chances=True), X.possessions(ev)
        self.assertEqual((len(c), len(p)), (3, 2))
        self.assertEqual(c.groupby("poss_id").pts.sum().tolist(), p.pts.tolist())
        self.assertEqual(c.sec.tolist(), [20, 10, 30])

    def test_half_scores(self):
        h = X.half_scores(pbp([(1, "1:00", "LayUpShot", H, "P makes layup", True),
                               (2, "1:00", "LayUpShot", A, "P makes layup", True),
                               (3, "1:00", "LayUpShot", A, "P makes layup", True)]))
        self.assertEqual(h.iloc[0].tolist(), [1, 2, 0, 2, 2])


if __name__ == "__main__":
    unittest.main()
