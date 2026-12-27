from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from qb_injury_feed import (game_types, injured_qbs_off_depth, match_official, normalize_name,  # noqa: E402
                            official_status, optional_team_feed, position_group, qb_value,
                            read_source, resolve_qb, team_feed, to_runner_adjustments)

try:
    import bs4  # noqa: F401
    HAVE_BS4 = True
except ImportError:
    HAVE_BS4 = False
try:
    import polars as pl
    HAVE_POLARS = True
except ImportError:
    HAVE_POLARS = False


class Rows(list):
    def iter_rows(self, named):
        return iter(self)


def qb(pid, rank, status="UNREPORTED", roster=True):
    return {"player_id": pid, "rank": rank, "status": status, "roster_match": roster}


class PregameFeedTest(unittest.TestCase):
    def test_receipt_cutoff_and_integrity(self):
        with TemporaryDirectory() as directory:
            path = Path(directory, "data")
            path.write_bytes(b"archive")
            receipt = {"path": "data", "sha256": sha256(b"archive").hexdigest(),
                       "retrieved_at": "2026-11-29T12:00:00Z"}
            with self.assertRaisesRegex(ValueError, "after forecast"):
                read_source(directory, receipt, "2026-11-29T11:59:59Z")
            self.assertEqual(read_source(directory, receipt, receipt["retrieved_at"]), b"archive")
            path.write_bytes(b"revised")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                read_source(directory, receipt, receipt["retrieved_at"])

    def test_prior_only_and_shrinkage(self):
        def row(player, game, attempts, epa):
            return dict(player_id=player, game_id=game, attempts=attempts, passing_epa=epa,
                        sacks_suffered=0, team="H", position="QB")
        stats = Rows([row("starter", "past", 30, 6), row("backup", "past", 1, -1)])
        dates = {"past": "2026-11-20T00:00:00Z", "later": "2026-11-30T00:00:00Z"}
        def estimate():
            return qb_value(stats, "H", "starter", "backup", dates, "2026-11-29T12:00:00Z")
        result = estimate()
        self.assertTrue(-1.2 * 31 < result["replacement_minus_starter_points"] < 0)
        stats.extend([row("backup", "later", 50, 900), row("backup", "unverified", 45, 800)])
        self.assertEqual(result, estimate())
        stats.append(stats[0])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            estimate()

    @unittest.skipUnless(HAVE_BS4, "beautifulsoup4 not installed")
    def test_official_team_and_game_status_column(self):
        html = b"""<div class="d3-o-section-sub-title">Jets</div><table>
        <thead><tr><th>Player</th><th>Practice Status</th><th>Game Status</th></tr></thead>
        <tbody><tr><td>Test QB Jr.</td><td>Full</td><td>Questionable</td></tr></tbody></table>"""
        self.assertEqual(official_status(html, "Jets"), {"Test QB Jr.": "QUESTIONABLE"})
        with self.assertRaises(ValueError):
            official_status(html, "Giants")

    def test_playoff_rows_belong_to_the_postseason_phase(self):
        """nflverse calls playoff games WC, DIV, CON and SB; no schedule row says POST."""
        self.assertEqual([game_types(p) for p in ("reg", "pre")], [["REG"], ["PRE"]])
        self.assertTrue({"WC", "DIV", "CON", "SB"} <= set(game_types("post")))
        self.assertNotIn("REG", game_types("post"))

    def test_optional_failure(self):
        result = optional_team_feed("/absent", team="BUF", nickname="Bills",
                kickoff="2026-11-29T18:00:00Z", cutoff="2026-11-29T18:00:00Z",
                season=2026, week=12)
        self.assertIsNone(result["qb_scenario"])
        self.assertTrue(result["notes"])

    # ---- Track B repairs ----
    def test_normalize_name_suffixes_and_punctuation(self):
        self.assertEqual(normalize_name("D.J. Moore Jr."), "dj moore")
        self.assertEqual(normalize_name("Odell Beckham Jr"), "odell beckham")
        self.assertEqual(normalize_name("Amon-Ra St. Brown"), "amon ra st brown")
        self.assertEqual(normalize_name("Michael Pittman III"), "michael pittman")
        self.assertEqual(normalize_name("José Ramírez"), "jose ramirez")

    def test_match_official_logs_every_miss(self):
        players = [{"player_id": "00-1", "player_name": "D.J. Moore"},
                   {"player_id": "00-2", "player_name": "Josh Allen"},
                   {"player_id": "00-3", "player_name": "Josh Allen"}]
        official = {"DJ Moore Jr.": "OUT", "Josh Allen": "QUESTIONABLE", "Nobody Here": "OUT"}
        matched, unmatched, ambiguous = match_official(players, official)
        self.assertEqual(matched, {"00-1": "OUT"})
        self.assertEqual(unmatched, ["Nobody Here"])
        self.assertEqual(ambiguous, ["Josh Allen"])
        self.assertEqual(len(matched) + len(unmatched) + len(ambiguous), len(official))

    def test_position_coverage(self):
        for pos, grp in [("TE", "TE"), ("SS", "S"), ("FS", "S"), ("MLB", "LB"), ("WLB", "LB"),
                         ("LOLB", "EDGE"), ("ROLB", "EDGE"), ("NB", "SLOT_CB"), ("LCB", "CB"),
                         ("LT", "OL"), ("C", "OL"), ("RB", "RB"), ("WR", "WR"), ("QB", "QB")]:
            self.assertEqual(position_group(pos), grp, pos)
        self.assertIsNone(position_group("K"))

    def test_resolve_qb_healthy(self):
        self.assertEqual(resolve_qb([qb("a", 1), qb("b", 2)]), ("a", "a", "b", "STARTER_EXPECTED"))

    def test_resolve_qb_out_and_doubtful_fall_back(self):
        self.assertEqual(resolve_qb([qb("a", 1, "OUT"), qb("b", 2)]), ("b", "a", "b", "STARTER_OUT"))
        self.assertEqual(resolve_qb([qb("a", 1, "DOUBTFUL"), qb("b", 2)]), ("b", "a", "b", "STARTER_DOUBTFUL"))

    def test_questionable_starter_unresolved(self):
        self.assertEqual(resolve_qb([qb("a", 1, "QUESTIONABLE"), qb("b", 2)]),
                         (None, "a", "b", "QB1_QUESTIONABLE"))

    def test_uncertain_backup_cannot_replace_starter(self):
        for starter in ("OUT", "DOUBTFUL"):
            for backup in ("QUESTIONABLE", "DOUBTFUL", "UNKNOWN"):
                with self.subTest(starter=starter, backup=backup):
                    result = resolve_qb([qb("a", 1, starter), qb("b", 2, backup)])
                    self.assertEqual(result, (None, "a", "b", f"QB1_{starter}_NO_BACKUP"))

    def test_resolve_qb_unresolved_cases(self):
        self.assertEqual(resolve_qb([qb("a", 1, "OUT"), qb("b", 2, "OUT")])[3], "QB1_OUT_NO_BACKUP")
        self.assertEqual(resolve_qb([qb("a", 1, "CONFLICT"), qb("b", 2)])[3], "QB_STATUS_CONFLICT")
        self.assertEqual(resolve_qb([qb("a", 1), qb("b", 1)])[3], "DUPLICATE_QB_RANK")
        self.assertEqual(resolve_qb([qb("a", 1, roster=False), qb("b", 2)])[3], "QB1_NOT_ON_ROSTER")
        self.assertEqual(resolve_qb([])[3], "NO_QB_ON_DEPTH")
        self.assertIsNone(resolve_qb([qb("a", 1, "CONFLICT"), qb("b", 2)])[0])

    def test_runner_adjustments_only_when_backup_starts(self):
        cutoff = "2026-12-13T12:00:00Z"
        scen = {"replacement_minus_starter_points": -3.25, "starter_plays": 160,
                "replacement_plays": 150, "starter_id": "a", "replacement_id": "b",
                "team": "NO", "asof_utc": cutoff}
        feed = {"qb_flag": "STARTER_OUT", "qb_scenario": scen, "expected_qb": "b",
                "team": "NO", "asof_utc": cutoff,
                "players": [dict(qb("a", 1, "OUT"), position="QB"),
                            dict(qb("b", 2), position="QB")],
                "sources": {k: {"sha256": "a"*64, "retrieved_at": cutoff}
                            for k in ("stats", "completed", "schedule", "depth", "rosters", "injuries")}}
        adj, _ = to_runner_adjustments(feed, "CAR@NO", "home", baseline_qb_id="a")
        self.assertEqual(adj, [{"game": "CAR@NO", "side": "home", "points": -3.25,
                                "source": "qb_injury_feed", "reason": "STARTER_OUT: backup b"}])
        # A baseline with no QB anchor, or already anchored to the replacement, must not double count.
        for anchor in (None, "b", "wrong"):
            none, notes = to_runner_adjustments(feed, "CAR@NO", "home", baseline_qb_id=anchor)
            self.assertEqual(none, [])
            self.assertTrue(any("QB_BASELINE" in n for n in notes))
        for mutation in ({"replacement_plays": 29}, {"starter_plays": True},
                         {"replacement_minus_starter_points": float("nan")},
                         {"replacement_id": "wrong"}, {"team": "MIA"}):
            bad = dict(feed, qb_scenario=dict(scen, **mutation))
            self.assertEqual(to_runner_adjustments(bad, "CAR@NO", "home", baseline_qb_id="a")[0], [])
        self.assertEqual(to_runner_adjustments(feed, "CHI@MIA", "home", baseline_qb_id="a")[0], [])
        # MIA-style limited history: synthetic sample, not claims about actual players.
        mia = dict(feed, team="MIA", qb_scenario=dict(scen, team="MIA", replacement_plays=144))
        self.assertEqual(to_runner_adjustments(mia, "CHI@MIA", "home", baseline_qb_id="a")[0], [])
        # Sufficient synthetic MIA scenario may emit the positive delta, independently of NO.
        mia["qb_scenario"] = dict(mia["qb_scenario"], replacement_plays=150,
                                  replacement_minus_starter_points=1.5)
        self.assertEqual(to_runner_adjustments(mia, "CHI@MIA", "home", baseline_qb_id="a")[0][0]["points"], 1.5)
        future = dict(feed, sources=dict(feed["sources"], stats={"sha256": "a"*64,
                                                                "retrieved_at": "2026-12-13T12:00:01Z"}))
        self.assertEqual(to_runner_adjustments(future, "CAR@NO", "home", baseline_qb_id="a")[0], [])
        for flag in ("STARTER_EXPECTED", "INJURED_QB_OFF_DEPTH"):
            none, notes = to_runner_adjustments(dict(feed, qb_flag=flag), "CAR@NO", "home", baseline_qb_id="a")
            self.assertEqual(none, [])
        missing, notes = to_runner_adjustments(dict(feed, qb_scenario=None), "CAR@NO", "home", baseline_qb_id="a")
        self.assertEqual(missing, [])
        self.assertTrue(any("QB value unavailable" in n for n in notes))

    def test_computed_epa_scenario_emits_only_for_anchored_base(self):
        cutoff = "2026-12-13T12:00:00Z"
        stats = Rows()
        finals = {}
        for i in range(10):
            player = "a" if i < 5 else "b"
            game = f"past-{i}"
            stats.append(dict(player_id=player, game_id=game, attempts=30,
                              sacks_suffered=0, passing_epa=6 if i < 5 else -3,
                              team="NO", position="QB"))
            finals[game] = "2026-12-01T00:00:00Z"
        scen = qb_value(stats, "NO", "a", "b", finals, cutoff)
        self.assertAlmostEqual(scen["replacement_minus_starter_points"], -7.5)
        self.assertEqual((scen["starter_plays"], scen["replacement_plays"]), (150, 150))
        feed = {"qb_flag": "STARTER_OUT", "qb_scenario": scen, "expected_qb": "b",
                "team": "NO", "asof_utc": cutoff,
                "players": [dict(qb("a", 1, "OUT"), position="QB"),
                            dict(qb("b", 2), position="QB")],
                "sources": {k: {"sha256": "a"*64, "retrieved_at": cutoff}
                            for k in ("stats", "completed", "schedule", "depth", "rosters", "injuries")}}
        adj, _ = to_runner_adjustments(feed, "CAR@NO", "home", baseline_qb_id="a")
        self.assertEqual(adj[0]["points"], -7.5)
        self.assertEqual(to_runner_adjustments(feed, "CAR@NO", "home", baseline_qb_id="b")[0], [])

    def test_injured_qb_missing_from_depth_is_reported(self):
        reports = [
            {"gsis_id": "shough", "position": "QB", "report_status": "Out"},
            {"gsis_id": "rattler", "position": "QB", "report_status": None},
            {"gsis_id": "wr1", "position": "WR", "report_status": "OUT"},
            {"gsis_id": "qb3", "position": "QB", "report_status": "Questionable"},
            {"gsis_id": "qb4", "position": "QB", "report_status": "Doubtful"},
            {"gsis_id": None, "position": "QB", "report_status": "OUT"},
        ]
        self.assertEqual(injured_qbs_off_depth(reports, {"rattler", "wilson"}), ["qb3", "qb4", "shough"])
        self.assertEqual(injured_qbs_off_depth(reports, {"shough", "rattler", "qb3", "qb4"}), [])
        self.assertEqual(injured_qbs_off_depth([], {"rattler"}), [])

    @unittest.skipUnless(HAVE_POLARS, "polars not installed")
    def test_team_feed_holds_when_injured_starter_dropped_from_depth(self):
        # Depth chart already re-ranked: the OUT starter is gone, backup is rank 1.
        # Resolver alone would call that STARTER_EXPECTED and price an unadjusted game.
        kickoff, cutoff = "2026-12-13T18:00:00+00:00", "2026-12-13T12:00:00+00:00"
        frames = {
            "depth": pl.DataFrame({"team": ["NO", "NO"], "dt": ["2026-12-12T00:00:00+00:00"] * 2,
                                   "pos_abb": ["QB", "QB"], "pos_rank": [1, 2],
                                   "gsis_id": ["rattler", "wilson"], "player_name": ["R", "W"]}),
            "rosters": pl.DataFrame({"team": ["NO"] * 3, "gsis_id": ["shough", "rattler", "wilson"]}),
            "injuries": pl.DataFrame({"team": ["NO"], "week": [15], "season": [2026], "game_type": ["REG"],
                                      "gsis_id": ["shough"], "position": ["QB"], "report_status": ["Out"]}),
            "schedule": pl.DataFrame({"season": [2026], "week": [15], "game_type": ["REG"],
                                      "home_team": ["NO"], "away_team": ["CAR"], "game_id": ["2026_15_CAR_NO"],
                                      "gameday": ["2026-12-13"], "gametime": ["13:00"],
                                      "home_score": [None], "away_score": [None]}),
        }
        with TemporaryDirectory() as tmp:
            sources = {}
            for name, frame in frames.items():
                path = Path(tmp) / (name + ".parquet")
                frame.write_parquet(path)
                sources[name] = {"path": path.name, "retrieved_at": "2026-12-13T11:00:00+00:00",
                                 "sha256": sha256(path.read_bytes()).hexdigest()}
            (Path(tmp) / "manifest.json").write_text(json.dumps(
                {"season": 2026, "week": 15, "phase": "reg", "sources": sources, "notes": []}))
            feed = team_feed(tmp, team="NO", nickname="Saints", cutoff=cutoff, kickoff=kickoff,
                             season=2026, week=15)
            self.assertIsNone(feed["expected_qb"])
            self.assertEqual(feed["qb_flag"], "INJURED_QB_OFF_DEPTH")
            self.assertTrue(any("shough" in n for n in feed["notes"]))
            # Control: the injured QB still on the depth chart resolves normally.
            frames["depth"] = pl.DataFrame({"team": ["NO"] * 3, "dt": ["2026-12-12T00:00:00+00:00"] * 3,
                                            "pos_abb": ["QB"] * 3, "pos_rank": [1, 2, 3],
                                            "gsis_id": ["shough", "rattler", "wilson"], "player_name": list("SRW")})
            path = Path(tmp) / "depth2.parquet"
            frames["depth"].write_parquet(path)
            sources["depth"] = {"path": path.name, "retrieved_at": "2026-12-13T11:00:00+00:00",
                                "sha256": sha256(path.read_bytes()).hexdigest()}
            (Path(tmp) / "manifest.json").write_text(json.dumps(
                {"season": 2026, "week": 15, "phase": "reg", "sources": sources, "notes": []}))
            feed = team_feed(tmp, team="NO", nickname="Saints", cutoff=cutoff, kickoff=kickoff,
                             season=2026, week=15)
            self.assertEqual((feed["expected_qb"], feed["qb_flag"]), ("rattler", "STARTER_OUT"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
