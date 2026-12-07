"""Regression (GROK-PROJ-D7/D8): PropLine adapter sport label and close-timestamp ordering.

D7: sport was chosen with `"nfl" in fn` on the FULL path; the Kaggle folder name contains "mlb-nfl", so every
MLB row was labelled NFL. D8: closes were marked verified pregame by comparing ISO strings, so a close stamped
a fraction of a second after commence ("...22:40:00.5+00:00" < "...22:40:00Z") passed."""
import csv, tempfile, unittest
from pathlib import Path

from research.odds_sources.adapters import propline_props

COLS = ["event_id", "outcome_id", "commence_time", "home_team", "away_team", "bookmaker", "dfs_odds_type",
        "outcome_name", "player_name", "market", "opening_point", "opening_price", "opening_at",
        "closing_point", "closing_price", "closing_at"]


def write(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS); w.writeheader(); w.writerows(rows)


def row(**kw):
    r = dict(event_id="1", outcome_id="2", commence_time="2026-09-15T22:40:00Z", home_team="Cincinnati Reds",
             away_team="Los Angeles Dodgers", bookmaker="draftkings", dfs_odds_type="", outcome_name="Over",
             player_name="A B", market="batter_hits", opening_point="0.5", opening_price="-125",
             opening_at="2026-09-15T00:50:49+00:00", closing_point="0.5", closing_price="-140",
             closing_at="2026-09-15T22:39:38+00:00")
    r.update(kw); return r


class SportLabel(unittest.TestCase):
    def test_mlb_file_in_mlb_nfl_folder_is_mlb(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "andyt338_graded-player-props-mlb-nfl-23-sportsbooks" / "files"
            base.mkdir(parents=True)
            write(base / "mlb_graded_props_14d_part1.csv", [row()])
            write(base / "nfl_graded_props_14d.csv", [row(home_team="Buffalo Bills", away_team="Miami Dolphins",
                                                          market="player_rush_yds")])
            rows, _ = propline_props.load(base=base)
            by_file = {(r.source_file, r.sport) for r in rows}
            self.assertIn(("mlb_graded_props_14d_part1.csv", "MLB"), by_file)
            self.assertIn(("nfl_graded_props_14d.csv", "NFL"), by_file)
            self.assertNotIn(("mlb_graded_props_14d_part1.csv", "NFL"), by_file)

    def test_close_after_commence_by_fraction_not_verified(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "files"; base.mkdir()
            write(base / "mlb_graded_props_14d_part1.csv",
                  [row(closing_at="2026-09-15T22:40:00.500000+00:00"), row(outcome_id="3", closing_at="2026-09-15T17:39:00-05:00")])
            rows, _ = propline_props.load(base=base)
            closes = {r.source_event_id: r.close_trust for r in rows if r.timestamp_kind == "close"}
            self.assertEqual(closes["1:2"], "unknown")
            self.assertEqual(closes["1:3"], "verified_pregame_timestamp")  # 22:39Z, offset form


if __name__ == "__main__":
    unittest.main()
