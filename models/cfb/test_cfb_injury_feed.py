"""Offline tests for the CFB injury/opt-out feed ingester (synthetic fixtures only)."""
import datetime as dt, json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cfb_injury_feed as F
import cfb_injury_intake as INJ

NOW = "2026-12-30T15:00:00+00:00"
DL = "2026-12-30T06:13:38+00:00"

def row(as_of, team, player, pos, status, inj, tid=None):
    return {"as_of_date": as_of, "league": "cfb", "season": 2026, "team_id": tid,
            "team_display_name": team, "athlete_display_name": player, "athlete_position": pos,
            "status": status, "injury_date": inj}

SNAP = [
    row("2026-12-27", "Florida Gators", "Old Receiver", "WR", "Out", "2020-11-21T18:31Z", 57),
    row("2026-12-28", "Florida Gators", "Old Receiver", "WR", "Out", "2020-11-21T18:31Z", 57),
    row("2026-12-28", "Miami Hurricanes", "Fresh Quarterback", "QB", "Out", "2026-12-26T12:00Z", 2390),
    row("2026-12-29", "Florida Gators", "Old Receiver", "WR", "Out", "2020-11-21T18:31Z", 57),
    row("2026-12-29", "Miami Hurricanes", "Fresh Quarterback", "QB", "Out", "2026-12-26T12:00Z", 2390),
    row("2026-12-30", "Miami Hurricanes", "Later Linebacker", "LB", "Out", "2026-12-30T01:00Z", 2390),
]
GAMES = [{"game": "g1", "kickoff_utc": "2026-12-30T20:00:00Z", "away": "Miami", "home": "Florida"},
         {"game": "g2", "kickoff_utc": "2026-12-31T20:00:00Z", "away": "Rice", "home": "Virginia"}]
KNOWN = ["Miami", "Miami (OH)", "Florida", "Rice", "Virginia", "Louisiana", "Louisiana Tech"]

def feed(rows=SNAP, dl=DL, kind="snapshot"):
    return {"name": "sportsdataverse_espn_cfb_injuries" if kind == "snapshot" else "espn_league_cfb_injuries",
            "url": "https://example.invalid/snapshot", "bytes": json.dumps(rows).encode(),
            "downloaded_utc": dl, "kind": kind}

def manual(reviewed="2026-12-30T13:00:00Z", teams=("Florida",), injuries=None):
    doc = {"schema": INJ.SCHEMA, "reviewed_utc": reviewed, "teams_reviewed": list(teams),
           "injuries": injuries if injuries is not None else []}
    f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
    json.dump(doc, f); f.close()
    return F.load_manual(f.name) + (f.name,)

class T(unittest.TestCase):
    def test_lookahead_rejected_same_day_and_later(self):
        merged, rec = F.build(GAMES, [feed()], known_teams=KNOWN, now_utc=NOW)
        g1 = rec["games"][0]["snapshot_selection"][0]
        self.assertEqual(g1["selected_as_of_date"], "2026-12-29")
        self.assertEqual(g1["rejected_lookahead_as_of_dates"], ["2026-12-30"])
        g2 = rec["games"][1]["snapshot_selection"][0]
        self.assertEqual(g2["selected_as_of_date"], "2026-12-30")
        players = {r["player"] for r in rec["games"][0]["rows"]}
        self.assertNotIn("Later Linebacker", players)

    def test_only_future_snapshots_means_lookahead_rejected(self):
        rows = [row("2026-12-30", "Miami Hurricanes", "X", "QB", "Out", "2026-12-29T00:00Z")]
        _, rec = F.build(GAMES[:1], [feed(rows)], known_teams=KNOWN, now_utc=NOW)
        self.assertEqual(rec["games"][0]["snapshot_selection"][0]["state"], "LOOKAHEAD_REJECTED")
        self.assertEqual(rec["games"][0]["rows"], [])

    def test_snapshot_after_download_refused(self):
        rows = [row("2026-12-31", "Miami Hurricanes", "X", "QB", "Out", "2026-12-29T00:00Z")]
        with self.assertRaises(F.FeedError):
            F.build(GAMES, [feed(rows)], known_teams=KNOWN, now_utc="2027-01-02T00:00:00Z")

    def test_missing_never_healthy_and_feed_not_coverage(self):
        merged, rec = F.build(GAMES, [feed()], known_teams=KNOWN, now_utc=NOW)
        for g in rec["games"]:
            for t, c in g["coverage"].items():
                self.assertEqual(c["state"], "MISSING")
                self.assertTrue(c["hold"])
        self.assertEqual(len(rec["holds"]), 4)
        self.assertEqual(merged["teams_reviewed"], [])
        self.assertEqual(merged["injuries"], [])          # feed rows listed only by default
        listed = rec["games"][0]["rows"]
        self.assertTrue(listed and all(r["origin"] == "feed" and r["applied"] is False for r in listed))

    def test_manual_precedence_and_coverage_states(self):
        doc, mrec, path = manual(teams=("Florida", "Miami"), injuries=[
            {"team": "Miami", "player": "Fresh Quarterback", "position": "QB", "status": "PROBABLE",
             "source": "team release"}])
        merged, rec = F.build(GAMES, [feed()], doc, mrec, path, KNOWN, now_utc=NOW, apply_feed_rows=True)
        cov = rec["games"][0]["coverage"]
        self.assertEqual(cov["Florida"]["state"], "COVERED")
        self.assertEqual(cov["Miami"]["state"], "COVERED")
        self.assertEqual(rec["games"][1]["coverage"]["Rice"]["state"], "MISSING")
        miami = [r for r in merged["injuries"] if r["player"] == "Fresh Quarterback"]
        self.assertEqual([r["status"] for r in miami], ["PROBABLE"])   # manual wins, feed OUT not added
        feed_row = [r for r in rec["games"][0]["rows"] if r.get("origin") == "feed" and r["player"] == "Fresh Quarterback"][0]
        self.assertTrue(feed_row["superseded_by_manual"])

    def test_stale_manual_review_is_stale(self):
        doc, mrec, path = manual(reviewed="2026-12-29T13:00:00Z", teams=("Florida",))
        _, rec = F.build(GAMES, [feed()], doc, mrec, path, KNOWN, now_utc=NOW)
        self.assertEqual(rec["games"][0]["coverage"]["Florida"]["state"], "STALE")
        self.assertTrue(rec["games"][0]["coverage"]["Florida"]["hold"])

    def test_apply_feed_rows_skips_leftovers(self):
        merged, rec = F.build(GAMES, [feed()], known_teams=KNOWN, now_utc=NOW, apply_feed_rows=True)
        names = [r["player"] for r in merged["injuries"]]
        self.assertIn("Fresh Quarterback", names)
        self.assertNotIn("Old Receiver", names)       # injury_date 2020: leftover, never applied
        old = [r for r in rec["games"][0]["rows"] if r["player"] == "Old Receiver"][0]
        self.assertTrue(old["leftover_row"])

    def test_team_mapping_longest_and_ambiguous(self):
        res = F.team_mapper(KNOWN)
        self.assertEqual(res("Miami Hurricanes"), "Miami")
        self.assertEqual(res("Miami (OH) RedHawks"), "Miami (OH)")
        self.assertEqual(res("Louisiana Tech Bulldogs"), "Louisiana Tech")
        self.assertIsNone(res("Nowhere State Owls"))
        self.assertEqual(res("Anything", "57"), None)
        self.assertEqual(F.team_mapper(KNOWN, {"57": "Florida"})("Florida Gators", "57"), "Florida")

    def test_receipt_fields(self):
        _, rec = F.build(GAMES, [feed()], known_teams=KNOWN, now_utc=NOW)
        r = rec["feeds"][0]
        for k in ("url", "downloaded_utc", "sha256", "bytes", "as_of_dates"):
            self.assertIn(k, r)
        self.assertEqual(r["sha256"], F.sha256(json.dumps(SNAP).encode()))
        self.assertEqual((r["as_of_min"], r["as_of_max"]), ("2026-12-27", "2026-12-30"))
        self.assertEqual((rec["stake_units"], rec["counted"]), (0, False))

    def test_opt_out_and_portal_manual_entries(self):
        doc, mrec, path = manual(teams=("Florida",), injuries=[
            {"team": "Florida", "player": "Opt Out Star", "position": "WR", "starter": True,
             "status": "OPT_OUT", "source": "bowl opt-out report"},
            {"team": "Florida", "player": "Portal QB", "position": "QB", "status": "OUT",
             "availability": "portal", "source": "portal tracker"}])
        merged, rec = F.build(GAMES, [feed()], doc, mrec, path, KNOWN, now_utc=NOW)
        got = {r["player"]: r for r in merged["injuries"]}
        self.assertEqual(got["Opt Out Star"]["status"], "OUT")
        self.assertIn("[opt_out]", got["Opt Out Star"]["source"])
        self.assertIn("[portal]", got["Portal QB"]["source"])
        out = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump(merged, out); out.close()
        loaded, _ = INJ.load_manual(out.name)          # existing runner loader accepts the merged file
        self.assertEqual(len(loaded["injuries"]), 2)
        with self.assertRaises(F.FeedError):
            manual(injuries=[{"team": "Florida", "player": "P", "status": "OUT", "availability": "portal"}])

    def test_bad_snapshot_fails_closed(self):
        for bad in (b"not data", json.dumps([{"as_of_date": "2026-12-01"}]).encode(),
                    json.dumps([row("2026-12-01", "A B", "P", "QB", "Out", None) | {"league": "nfl"}]).encode()):
            with self.assertRaises(F.FeedError):
                F.parse_snapshot(bad)

    def test_espn_league_rows(self):
        doc = {"timestamp": "2026-12-29T13:00:00Z", "injuries": [
            {"id": "57", "displayName": "Florida Gators", "injuries": [
                {"status": "Out", "date": "2026-12-28T00:00Z",
                 "athlete": {"displayName": "Some QB", "position": {"abbreviation": "QB"}}}]}]}
        f = {"name": "espn_league_cfb_injuries", "url": F.ESPN_LEAGUE_URL, "bytes": json.dumps(doc).encode(),
             "downloaded_utc": "2026-12-29T13:05:00Z", "kind": "espn_league"}
        _, rec = F.build(GAMES[:1], [f], known_teams=KNOWN, now_utc=NOW)
        self.assertEqual(rec["feeds"][0]["provider_timestamp_utc"], "2026-12-29T13:00:00+00:00")
        self.assertEqual(rec["games"][0]["rows"][0]["team"], "Florida")

    def test_cli_local_requires_download_time(self):
        d = tempfile.mkdtemp()
        gp = os.path.join(d, "games.json"); json.dump(GAMES, open(gp, "w"))
        sp = os.path.join(d, "snap.json"); json.dump(SNAP, open(sp, "w"))
        self.assertEqual(F.main(["--games", gp, "--snapshot", sp, "--out", d]), 2)
        rc = F.main(["--games", gp, "--snapshot", sp, "--snapshot-downloaded-utc", DL, "--now", NOW,
                     "--teams", self._teams(d), "--out", d])
        self.assertEqual(rc, 0)
        rec = json.load(open(os.path.join(d, "injury_feed_receipt.json")))
        self.assertEqual(rec["feeds"][0]["sha256"], F.sha256(open(sp, "rb").read()))

    def _teams(self, d):
        p = os.path.join(d, "teams.json"); json.dump(KNOWN, open(p, "w")); return p

if __name__ == "__main__":
    unittest.main()

