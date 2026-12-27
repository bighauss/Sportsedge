"""Poison tests: extreme results planted at or after the target game must not move any NFL projection. PAPER / 0u.

R2 (official game model), WL3 and U1 (prop challengers) are run twice on synthetic data: once clean, once with
absurd values on the target day/week and later. Any use of future data changes a number and fails here.
"""
import copy
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for p in (HERE, ROOT, ROOT / "research" / "nfl_usage_props"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import runit_nfl as R                                      # noqa: E402
import usage_props as U                                    # noqa: E402
import cli as UC                                           # noqa: E402
from research.nfl_props_wl3 import model as W3             # noqa: E402

HDR = ["game_id", "season", "game_type", "week", "gameday", "gametime", "away_team", "away_score", "home_team",
       "home_score", "location", "away_rest", "home_rest", "spread_line", "total_line", "roof", "temp", "wind",
       "away_qb_id", "home_qb_id"]
TEAMS = ["BUF", "NYJ", "KC", "LV"]
SLATE = [dict(away="NYJ", home="BUF"), dict(away="LV", home="KC")]
ASOF = "2025-10-05T16:00:00Z"                              # Sunday of week 5, before kickoff


def history(path, poison):
    """Weeks 1-4 finished, week 5 = the target Sunday, week 6 later. poison: target and later rows hold absurd
    results, game-time weather and closing lines, as a file downloaded after the games would."""
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(HDR)
        for wk in range(1, 7):
            pairs = [("NYJ", "BUF"), ("LV", "KC")] if wk == 5 else [(TEAMS[wk % 4], TEAMS[(wk + 1) % 4]),
                                                                    (TEAMS[(wk + 2) % 4], TEAMS[(wk + 3) % 4])]
            for i, (a, h) in enumerate(pairs):
                late = wk >= 5
                sc = ((0, 99) if poison and wk > 5 else ("", "")) if late else (17 + wk + i, 24 - wk)
                wx = (-10, 60) if poison and late else (60, 5) if not late else ("", "")
                line = (40, 99) if poison else (-3, 44)
                w.writerow([f"2025_{wk}_{a}_{h}", 2025, "REG", wk, f"2025-{9 + (wk > 4):02d}-{7 * wk if wk < 5 else 7 * wk - 30:02d}",
                            "13:00", a, sc[0], h, sc[1], "Home", 7, 7, *line, "outdoors", *wx, a + "QB", h + "QB"])
        if poison:                                         # another game of the target day, already final
            w.writerow(["2025_5_KC_NYJ", 2025, "REG", 5, "2025-10-05", "09:30", "KC", 99, "NYJ", 0, "Home", 7, 7,
                        40, 99, "outdoors", -10, 60, "KCQB", "NYJQB"])


class R2(unittest.TestCase):
    def test_results_weather_and_lines_from_the_target_day_on_change_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            got = []
            for poison in (False, True):
                p = Path(d, f"h{poison}.csv")
                history(p, poison)
                base, _ = R.r2_base_projections(str(p), SLATE, ASOF)
                got.append({k: (v["away_pts"], v["home_pts"]) for k, v in base.items()})
        self.assertEqual(set(got[0]), {"NYJ@BUF", "LV@KC"})
        self.assertEqual(got[0], got[1])


class HistoryFreshness(unittest.TestCase):
    """The runner reads whatever games.csv it is given. A file missing last week's finals, or a slate game that has
    already kicked off, must be named in the notes that go to the manifest."""

    def notes(self, asof):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "h.csv")
            history(p, False)
            return " | ".join(R.r2_base_projections(str(p), SLATE, asof)[1])

    def test_fresh_file_before_kickoff_is_quiet(self):
        n = self.notes(ASOF)
        self.assertNotIn("STALE_HISTORY", n)
        self.assertNotIn("ALREADY_KICKED_OFF", n)

    def test_missing_finals_are_named(self):
        self.assertIn("STALE_HISTORY: 2 games before 2025-10-12 have no final score", self.notes("2025-10-12T16:00:00Z"))

    def test_started_game_is_named(self):
        self.assertIn("NYJ@BUF: ALREADY_KICKED_OFF", self.notes("2025-10-05T17:30:00Z"))      # 1:30 PM ET, kickoff 1 PM


def week_rows(wk, boost=1):
    out = []
    for team, opp in (("BUF", "NYJ"), ("NYJ", "BUF")):
        n = 1 if team == "BUF" else 2
        for role, i, att, car, tgt in (("QB", 1, 30 + wk, 3, 0), ("RB", 2, 0, 20, 4), ("WR", 3, 0, 0, 9), ("TE", 4, 0, 1, 6)):
            b = boost
            out.append(dict(team=team, season=2025, week=wk, game_id=f"2025_{wk}_NYJ_BUF-{team}", opp=opp,
                            pid=f"00-00{n}000{i}", name=f"{team} {role}", role=role, snap=.5, tgt=tgt * b, car=car * b, att=att * b,
                            rec=tgt * .6 * b, recyd=tgt * 7.0 * b, rushyd=car * 4.0 * b, comp=att * .6 * b,
                            passyd=att * 7.0 * b, passtd=1.0 * b))
    return out


class WL3(unittest.TestCase):
    def test_target_week_and_later_box_scores_change_nothing(self):
        params = json.loads((ROOT / "research/nfl_props_wl3/params.json").read_text())
        past = [r for wk in range(1, 7) for r in week_rows(wk)]
        clean = W3.Data(past + week_rows(7) + week_rows(8))
        poisoned = W3.Data(past + week_rows(7, 50) + week_rows(8, 50))
        a, b = (W3.project(D, "BUF", (2025, 7), "00-0010001", params=params, opp="NYJ") for D in (clean, poisoned))
        self.assertTrue(a[0])
        self.assertEqual(a, b)


class U1(unittest.TestCase):
    def test_target_week_and_later_games_change_nothing(self):
        params = json.loads((ROOT / "research/nfl_usage_props/params.json").read_text())
        def rows(wk, b=1):
            out = []
            for pid, pos, att, car, tgt in (("q", "QB", 30, 3, 0), ("r", "RB", 0, 18, 4), ("w", "WR", 0, 0, 9)):
                d = {s: 0.0 for s in U.STATS}
                d.update(pid=pid, name=pid, pos=pos, team="BUF", season=2025, week=wk, stype="REG", game_id=f"g{wk}",
                         att=att * b, cmp=att * .6 * b, pyd=att * 7. * b, car=car * b, ryd=car * 4. * b, tgt=tgt * b, rec=tgt * .6 * b, ycd=tgt * 8. * b)
                out.append(d)
            return U.attach(out)
        past = [r for wk in range(1, 7) for r in rows(wk)]
        a, b = (UC.engine_before(copy.deepcopy(past) + rows(7, k) + rows(8, k), 2025, 7, params) for k in (1, 50))
        for pid in "qrw":
            self.assertEqual(a.project(pid), b.project(pid))
        self.assertGreater(a.project("w")[0]["ycd"], 10)


if __name__ == "__main__":
    unittest.main()
