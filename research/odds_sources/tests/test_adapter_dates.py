"""Regression (GROK-PROJ-D11/D12): adapter game dates and pregame ordering.

D11: theoddsgap pregame check compared ISO strings; a snapshot stamped 0.5 s after commence
("...23:00:00.5Z" < "...23:00:00Z") was marked snapshot_pre_commence.
D12: game_date was the UTC date of commence (schema says local/ET), so an evening US game got the next day's date,
and the ESPN spent-holdout exclusion (Nov 10 - Dec 1 2026) let Dec 1 evening games (Dec 2 UTC) through."""
import csv, json, tempfile, unittest
from pathlib import Path

from research.odds_sources.adapters import espn_core, theoddsgap_sample
from research.odds_sources.adapters import _base

GAP_COLS = ["sport", "market", "snapshot_ts", "commence_time", "home", "away", "book", "side", "line", "american_odds", "game_id"]


def gap_rows(tmp, rows):
    p = Path(tmp) / "gap.csv"
    with open(p, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=GAP_COLS); w.writeheader(); w.writerows(rows)
    return str(p)


def gap(**kw):
    r = dict(sport="basketball_ncaab", market="total", snapshot_ts="2026-11-20T23:00:00+00:00",
             commence_time="2026-11-21T01:00:00Z", home="Duke Blue Devils", away="Army Black Knights", book="DraftKings",
             side="over", line="150.5", american_odds="-110", game_id="g1")
    r.update(kw)
    return r


class AdapterDates(unittest.TestCase):
    def test_et_date(self):
        self.assertEqual(_base.et_date("2026-12-02T01:00:00Z"), "2026-12-01")
        self.assertEqual(_base.et_date("2026-12-01T17:00:00+00:00"), "2026-12-01")
        self.assertEqual(_base.et_date("2026-07-02T03:30:00.123+00:00"), "2026-07-01")
        with self.assertRaises(ValueError):
            _base.et_date("2026-12-01T20:00:00")  # naive timestamps are refused

    def test_theoddsgap_subsecond_after_commence_not_pregame(self):
        with tempfile.TemporaryDirectory() as t:
            rows, _ = theoddsgap_sample.load(path=gap_rows(t, [gap(snapshot_ts="2026-11-21T01:00:00.5+00:00")]))
        self.assertTrue(rows)
        self.assertTrue(all(r.close_trust != "snapshot_pre_commence" for r in rows))

    def test_theoddsgap_game_date_is_eastern(self):
        with tempfile.TemporaryDirectory() as t:
            rows, _ = theoddsgap_sample.load(path=gap_rows(t, [gap()]))
        self.assertEqual({r.game_date for r in rows}, {"2026-11-20"})
        self.assertTrue(all(r.close_trust == "snapshot_pre_commence" for r in rows))

    def test_espn_holdout_exclusion_uses_local_date(self):
        with tempfile.TemporaryDirectory() as t:
            raw = Path(t); (raw / "sb").mkdir(); (raw / "odds").mkdir()
            comp = {"competitors": [{"homeAway": "home", "team": {"id": "1", "displayName": "Duke Blue Devils"}},
                                    {"homeAway": "away", "team": {"id": "2", "displayName": "Army Black Knights"}}]}
            json.dump({"events": [{"id": "e1", "date": "2026-12-02T01:00Z", "competitions": [comp]}]}, open(raw / "sb" / "a.json", "w"))
            item = {"provider": {"id": "100", "name": "DraftKings"},
                    "homeTeamOdds": {"close": {"moneyLine": {"american": "-150"}}},
                    "awayTeamOdds": {"close": {"moneyLine": {"american": "+130"}}}}
            json.dump({"items": [item]}, open(raw / "odds" / "e1.json", "w"))
            rows, rej = espn_core.load(raw=raw, exclude_dates=("2026-11-10", "2026-12-01"))
        self.assertEqual(rows, [])


if __name__ == "__main__":
    unittest.main()
