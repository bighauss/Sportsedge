import csv
from io import StringIO
import unittest

from models.nba import prop_opportunity_replay as nba


def reader(rows, fields):
    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=sorted(fields))
    writer.writeheader()
    writer.writerows(rows)
    buffer.seek(0)
    return csv.DictReader(buffer)


def boxes(*, tracking=False):
    for day in range(1, 8):
        made = 2 if day <= 5 else 10 if day == 6 else 5
        row = {
            "game_id": str(day), "game_date": f"2025-11-{day:02d}", "season_type": "Regular Season",
            "player_id": "p1", "did_not_play": "false", "minutes": 24,
            "pts": 2 * made, "trb": 4, "ast": 3, "fgm": made, "fga": 10,
            "fg3m": 0, "fg3a": 0, "ftm": 0, "fta": 0,
        }
        if tracking and day <= 5:
            row.update(rebound_chances=8, potential_assists=6)
        yield row


def quote(stat, line, **updates):
    return {
        "game_id": "7", "player_id": "p1", "stat": stat, "line": line, "book": "DraftKings",
        "over_price": -120, "under_price": 100,
        "snapshot_utc": "2025-11-07T19:00:00Z", "tipoff_utc": "2025-11-08T00:00:00Z",
        **updates,
    }


class OpportunityReplayTests(unittest.TestCase):
    def test_target_and_previous_day_excluded_from_forecast(self):
        report = nba.replay(reader(reversed(list(boxes())), nba.BOX_COLUMNS))
        rows = {r["stat"]: r for r in report["results"]}
        self.assertEqual(rows["PTS"]["appearances"], 7)
        self.assertEqual(rows["PTS"]["paired_rows"], 1)
        self.assertEqual(rows["PTS"]["forecast_scores"]["opportunity"]["bias"], -6.0)
        self.assertEqual(rows["PTS"]["forecast_scores"]["boxscore_rate"]["bias"], -6.0)
        self.assertEqual(rows["3PM"]["paired_rows"], 1)
        self.assertEqual(rows["AST"]["status"], "NO_PAIRED_FORECASTS")
        self.assertEqual(rows["PRA"]["status"], "NO_PAIRED_FORECASTS")
        self.assertEqual(rows["PTS"]["market_status"], "NO_DK_INPUT")

    def test_tracking_forecast_can_score_when_target_tracking_is_absent(self):
        rows = {r["stat"]: r for r in nba.replay(reader(
            boxes(tracking=True), nba.BOX_COLUMNS | set(nba.TRACKING.values())
        ))["results"]}
        for stat in ("REB", "AST", "PRA"):
            with self.subTest(stat=stat):
                self.assertEqual(rows[stat]["paired_rows"], 1)
                self.assertEqual(rows[stat]["forecast_scores"]["opportunity"]["n"], 1)
        self.assertEqual(rows["PRA"]["forecast_scores"]["opportunity"]["bias"], -6.0)

    def test_paired_prices_are_no_vig_and_integer_pushes_excluded(self):
        report = nba.replay(reader(boxes(), nba.BOX_COLUMNS), reader([
            quote("PTS", 10), quote("3PM", 0.5),
            quote("3PM", 0.5, game_id="6", snapshot_utc="2025-11-06T19:00:00Z",
                  tipoff_utc="2025-11-07T00:00:00Z"),
        ], nba.QUOTE_COLUMNS))
        rows = {r["stat"]: r for r in report["results"]}
        self.assertEqual(rows["PTS"]["market_pairs"], 1)
        self.assertEqual(rows["PTS"]["pushes_excluded_from_probability_scores"], 1)
        self.assertEqual(rows["PTS"]["market_scores"], {})
        self.assertEqual(report["quote_pairs_without_paired_forecasts"], 1)
        self.assertAlmostEqual(rows["3PM"]["market_scores"]["draftkings_no_vig"]["brier"], (12 / 23)**2, places=6)

    def test_reject_duplicate_identity_and_non_pregame_quotes(self):
        row = next(boxes())
        with self.assertRaisesRegex(ValueError, "duplicate player-game"):
            nba.replay(reader([row, row], nba.BOX_COLUMNS))
        valid = quote("PTS", 9.5)
        for invalid in ([valid, valid], [quote("PTS", 9.5, snapshot_utc=valid["tipoff_utc"])]):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "DraftKings paired quote"):
                nba.replay(reader(boxes(), nba.BOX_COLUMNS), reader(invalid, nba.QUOTE_COLUMNS))


if __name__ == "__main__":
    unittest.main()
