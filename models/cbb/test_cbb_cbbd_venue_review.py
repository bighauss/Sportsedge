"""Synthetic end-to-end challenges for the CBBD venue registry. Offline only. PAPER/0u."""
import copy
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import test_cbb_cbbd_venue_registry as B
from sportsedge.validation.cbb_venue_registry import verify_cbb_venue

R = B.R
MISSING = object()


def game(gid=1, home=11, away=22, **over):
    g = {"id": gid, "season": 2027, "startDate": "2026-12-30T23:00:00Z",
         "startTimeTbd": False, "neutralSite": False, "status": "scheduled",
         "homeTeamId": home, "awayTeamId": away,
         "homeTeam": f"Synthetic Home {gid}", "awayTeam": f"Synthetic Away {gid}",
         "venue": "Synthetic Arena"}
    for k, v in over.items():
        if v is MISSING:
            g.pop(k, None)
        else:
            g[k] = v
    return g


def chain(games, source_games=None, slate_change=None, captured=B.OBS):
    """slate -> CBBD registry -> CSV -> actual venue verifier."""
    misses = []
    slate = R.slate_cbbd(games, B.NOW.astimezone(R.CT).date(), B.NOW, 2027, misses)
    if slate_change:
        for row in slate:
            if row["game_id"] == "1":
                for k, v in slate_change.items():
                    if v is MISSING:
                        row.pop(k, None)
                    else:
                        row[k] = v
    reg, reg_miss = R.registry_cbbd(slate, games if source_games is None else source_games,
                                    "a" * 64, captured)
    return verify(slate, reg), slate, reg, misses + reg_miss


def registry_header(reg):
    cols = ["game_id", "neutral", "source", "source_sha256", "published_utc", "captured_utc", "tipoff_utc"]
    if any("publication_status" in r for r in reg):
        cols += ["publication_status", "local_observed_utc"]
    return cols


def verify(slate, reg, header=None, asof=B.NOW, probes=("1", "2")):
    result = {}
    with tempfile.TemporaryDirectory() as d:
        sp, rp = Path(d) / "slate.csv", Path(d) / "registry.csv"
        R.write_csv(sp, list(R.PC.SLATE_COLUMNS), slate)
        R.write_csv(rp, header or registry_header(reg), reg)
        for gid in probes:
            try:
                result[gid] = ("verified", verify_cbb_venue(str(sp), str(rp), gid, asof))
            except ValueError as e:
                result[gid] = ("held", str(e))
    return result


def sibling():
    return game(2, 33, 44)


class Controls(unittest.TestCase):
    def test_home_and_neutral_controls_verify(self):
        for first, neutral in ((game(), False), (game(neutralSite=True), True),
                               (game(neutralSite=True, venue=None), True),
                               (game(neutralSite=True, venue=MISSING), True)):
            with self.subTest(first=first):
                result, _, _, misses = chain([first, sibling()])
                self.assertEqual(result, {"1": ("verified", neutral), "2": ("verified", False)})
                self.assertEqual(misses, [])


class VenueChallenges(unittest.TestCase):
    def assert_only_sibling(self, games, **kw):
        result, _, reg, misses = chain(games, **kw)
        self.assertEqual(result["1"][0], "held")
        self.assertEqual(result["2"][0], "verified")
        self.assertNotIn("1", [r["game_id"] for r in reg])
        self.assertTrue(misses)

    def test_malformed_venue_types_fail_closed(self):
        bad_values = [{"name": "Synthetic Arena"}, ["Synthetic Arena"], 123, 1.5, True, False,
                      {}, [], "", "   ", None, MISSING, "\x00Arena", "Arena\nOther"]
        for neutral in (False, True):
            for value in bad_values:
                if neutral and (value is MISSING or value is None or
                                (type(value) is str and not value.strip() and "\n" not in value)):
                    continue
                with self.subTest(neutral=neutral, venue=repr(value)):
                    self.assert_only_sibling([game(neutralSite=neutral, venue=value), sibling()])


class IdentityChallenges(unittest.TestCase):
    assert_only_sibling = VenueChallenges.assert_only_sibling

    def test_missing_or_malformed_source_ids_fail_closed(self):
        for field in ("id", "homeTeamId", "awayTeamId"):
            for value in (MISSING, None, "", 0, -1, True, 11.0, [11], {"id": 11}):
                with self.subTest(field=field, value=value):
                    self.assert_only_sibling([game(**{field: value}), sibling()])

    def test_string_source_ids_are_not_coerced(self):
        for field in ("id", "homeTeamId", "awayTeamId"):
            base = game()
            with self.subTest(field=field):
                changed = dict(base, **{field: str(base[field])})
                self.assert_only_sibling([changed, sibling()])
                # Also hold it when the slate itself was built from a valid copy.
                self.assert_only_sibling([base, sibling()], source_games=[changed, sibling()])

    def test_missing_ids_on_both_sides_do_not_match_each_other(self):
        # Start from a valid slate, then remove the identity from slate and source together.
        for source_field, slate_field in (("homeTeamId", "home_team_id"),
                                          ("awayTeamId", "away_team_id")):
            for value in (None, MISSING, "", "None"):
                with self.subTest(field=source_field, value=value):
                    bad = game(**{source_field: value if value != "None" else None})
                    self.assert_only_sibling([game(), sibling()], source_games=[bad, sibling()],
                                             slate_change={slate_field: value})

    def test_invalid_or_inconsistent_slate_ids_fail_closed(self):
        for field in ("home_team_id", "away_team_id"):
            for value in (MISSING, None, "", "0", "None", 11, "011", "999"):
                with self.subTest(field=field, value=value):
                    self.assert_only_sibling([game(), sibling()], slate_change={field: value})
        with self.subTest(field="game_id"):
            r, _, reg, _ = chain([game(), sibling()], slate_change={"game_id": None})
            self.assertEqual(r["1"][0], "held")
            self.assertEqual(r["2"][0], "verified")

    def test_malformed_team_names_and_same_team_fail_closed(self):
        cases = [
            {"homeTeam": MISSING}, {"awayTeam": None}, {"homeTeam": ["Synthetic Home 1"]},
            {"awayTeam": {"name": "Synthetic Away 1"}}, {"homeTeam": 123},
            {"awayTeam": "Synthetic Home 1"}, {"awayTeamId": 11},
        ]
        for change in cases:
            with self.subTest(change=change):
                self.assert_only_sibling([game(**change), sibling()])
                self.assert_only_sibling([game(), sibling()], source_games=[game(**change), sibling()])
        self.assert_only_sibling([game(), sibling()], slate_change={"_home": None})


class ClockChallenges(unittest.TestCase):
    def test_capture_is_recorded_only_as_local_observation(self):
        result, _, reg, _ = chain([game(), sibling()])
        self.assertEqual(result["1"], ("verified", False))
        for row in reg:
            self.assertEqual(row["published_utc"], "")
            self.assertEqual(row["captured_utc"], B.OBS)
            self.assertEqual(row["local_observed_utc"], B.OBS)
            self.assertEqual(row["publication_status"], R.CBBD_LOCAL_CLOCK)

    def test_substituted_or_incomplete_clock_evidence_is_rejected(self):
        _, slate, reg, _ = chain([game(), sibling()])
        mutations = [
            {"published_utc": B.OBS},
            {"published_utc": "2026-12-30T13:00:00Z"},
            {"publication_status": "SUPPLIER_PUBLICATION_VERIFIED"},
            {"publication_status": ""},
            {"local_observed_utc": ""},
            {"local_observed_utc": "2026-12-30T13:29:00Z"},
            {"captured_utc": "bad", "local_observed_utc": "bad"},
            {"captured_utc": "2026-12-30T14:00:01Z", "local_observed_utc": "2026-12-30T14:00:01Z"},
            {"tipoff_utc": "2026-12-30T23:30:00Z"},
        ]
        for change in mutations:
            with self.subTest(change=change):
                rows = copy.deepcopy(reg)
                rows[0].update(change)
                result = verify(slate, rows)
                self.assertEqual(result["1"][0], "held")
                self.assertEqual(result["2"][0], "verified")

    def test_legacy_cbbd_row_claiming_publication_is_rejected(self):
        _, slate, reg, _ = chain([game(), sibling()])
        legacy = [dict(r, published_utc=B.OBS) for r in reg]
        header = registry_header(reg)[:7]
        result = verify(slate, legacy, header=header)
        self.assertEqual(result["1"], ("held", "CBB_VENUE_CBBD_SOURCE_CLOCK_INVALID"))
        empty = [dict(r, published_utc="") for r in reg]
        self.assertEqual(verify(slate, empty, header=header)["1"][0], "held")

    def test_capture_at_or_after_tip_is_rejected(self):
        _, slate, reg, _ = chain([game(), sibling()])
        at_tip = datetime.fromisoformat("2026-12-30T23:00:00+00:00")
        self.assertEqual(verify(slate, reg, asof=at_tip)["1"],
                         ("held", "CBB_VENUE_NOT_FROZEN_BEFORE_TIP"))

    def test_other_sources_cannot_use_cbbd_clock_exception(self):
        _, slate, reg, _ = chain([game(), sibling()])
        for source in ("ESPN", "CFBD"):
            with self.subTest(source=source):
                rows = copy.deepcopy(reg)
                rows[0]["source"] = source
                self.assertEqual(verify(slate, rows)["1"][0], "held")

    def test_build_records_clock_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            _, _, extra = B.run(d)
            self.assertEqual(extra["venue_source_clock"], {
                "source": "CBBD",
                "source_sha256": B.sha(B.enc(B.load()[0] + B.load()[1])),
                "supplier_published_utc": None,
                "local_observed_utc": B.OBS,
                "publication_status": R.CBBD_LOCAL_CLOCK,
                "verification_basis": "LOCAL_CAPTURE_BEFORE_FREEZE_AND_TIP",
            })
            _, _, default = B.run(Path(d) / "espn", source="default")
            self.assertNotIn("venue_source_clock", default)


class SlateChallenges(unittest.TestCase):
    def check(self, bad):
        for games in ([bad, sibling()], [sibling(), bad]):
            result, slate, reg, misses = chain(games)
            self.assertEqual([r["game_id"] for r in slate], ["2"])
            self.assertEqual([r["game_id"] for r in reg], ["2"])
            self.assertEqual(result["1"][0], "held")
            self.assertEqual(result["2"], ("verified", False))
            self.assertEqual(len(misses), 1)

    def test_wrong_or_malformed_season_is_rejected(self):
        for season in (2026, 2028, MISSING, None, "2027", 2027.0, True, [2027]):
            with self.subTest(season=season):
                self.check(game(season=season))

    def test_postponed_cancelled_or_unknown_status_is_rejected(self):
        for status in ("postponed", "cancelled", "canceled", "final", "in_progress",
                       MISSING, None, "", "unknown", ["scheduled"], {"status": "scheduled"}):
            with self.subTest(status=status):
                self.check(game(status=status))

    def test_tip_outside_declared_season_is_rejected(self):
        g = game(startDate="2026-07-30T23:00:00Z")
        now = datetime.fromisoformat("2026-07-30T14:00:00+00:00")
        misses = []
        self.assertEqual(R.slate_cbbd([g], now.astimezone(R.CT).date(), now, 2027, misses), [])
        self.assertIn("does not belong", misses[0][1])

    def test_malformed_tip_fails_alone(self):
        for tip in (MISSING, None, "", "not-a-time", "2026-02-30T23:00:00Z",
                    "2026-12-30T23:00:00", 123, True, [], {"date": "2026-12-30"}):
            with self.subTest(tip=tip):
                self.check(game(startDate=tip))
                self.check(game(startDate=tip, status="final"))

    def test_non_object_row_fails_alone(self):
        for bad in (None, [], "game", 7):
            with self.subTest(bad=bad):
                self.check(bad)

    def test_separate_registry_capture_with_bad_season_or_status_is_held(self):
        for change in ({"season": 2026}, {"season": MISSING}, {"status": "postponed"},
                       {"status": MISSING}):
            with self.subTest(change=change):
                result, slate, _, misses = chain([game(), sibling()],
                                                 source_games=[game(**change), sibling()])
                self.assertEqual(len(slate), 2)
                self.assertEqual(result["1"][0], "held")
                self.assertEqual(result["2"][0], "verified")
                self.assertTrue(misses)

    def test_rejected_duplicate_does_not_admit_another_copy(self):
        today, _, _ = B.load()
        first = dict(today[0])
        with tempfile.TemporaryDirectory() as d:
            card, _, extra = B.run(d, today=today + [dict(first, status="postponed")])
            self.assertNotIn(str(first["id"]), [r["game_id"] for r in card["rows"]])
            self.assertEqual(len(B.read_csv(Path(d) / "registry.csv")), 50)
            self.assertIn(str(first["id"]), [gid for gid, _ in extra["registry_unmatched"]])

    def test_full_build_isolates_each_bad_row(self):
        today, _, _ = B.load()
        first = today[0]
        gid = str(first["id"])
        cases = [{"startDate": "bad"}, {"startDate": None}, {"startDate": MISSING},
                 {"startDate": "bad", "status": "final"},
                 {"season": 2026}, {"status": "postponed"},
                 {"venue": {"name": "Arena"}}, {"homeTeamId": None}]
        with tempfile.TemporaryDirectory() as d:
            for i, change in enumerate(cases):
                with self.subTest(change=repr(change)):
                    rows = copy.deepcopy(today)
                    for k, v in change.items():
                        if v is MISSING:
                            rows[0].pop(k, None)
                        else:
                            rows[0][k] = v
                    work = Path(d) / str(i)
                    card, _, extra = B.run(work, today=rows)
                    reg = B.read_csv(work / "registry.csv")
                    self.assertEqual(len(reg), 50)
                    self.assertNotIn(gid, [r["game_id"] for r in reg])
                    self.assertFalse(any(r["game_id"] == gid and r["status"] == "PROJECTED"
                                         for r in card["rows"]))
                    self.assertIn(gid, [x[0] for x in extra["registry_unmatched"]])
            work = Path(d) / "nondict"
            B.run(work, today=today + [None])
            self.assertEqual(len(B.read_csv(work / "registry.csv")), 51)

    def test_schedule_merge_preserves_non_object_rows_for_rejection(self):
        merged = R._merge_cbbd_schedule([game(), None], [game(venue="Updated Arena"), sibling()])
        self.assertEqual(len(merged), 3)
        result, _, _, misses = chain(merged)
        self.assertEqual(result, {"1": ("verified", False), "2": ("verified", False)})
        self.assertEqual(len(misses), 1)


if __name__ == "__main__":
    unittest.main()
