"""n2_wq_audit point-in-time tests. Synthetic inputs only; no real rows."""
import csv, datetime as dt, json, tempfile, unittest
from pathlib import Path

import pandas as pd

import n2_wq_audit as A

T = pd.Timestamp("2026-12-06T17:00:00Z")
H = pd.Timedelta(hours=1)


def inj(pid, status, vf, vt=None, ls=T):
    return dict(source="espn", player_id=float(pid), status=status, valid_from=vf, valid_to=vt, last_seen=ls)


def dep(team, pid, pos, depth, vf, vt=None, formation="3WR 1TE", slot=None, ls=T):
    return dict(team_abbr=team, formation=formation, slot=slot or pos.lower(), player_id=pid, position=pos, depth=depth, valid_from=vf,
                valid_to=vt, last_seen=ls)


def utc(df):
    for c in ("valid_from", "valid_to", "last_seen"):
        df[c] = pd.to_datetime(df[c], utc=True)
    return df


class WQAudit(unittest.TestCase):
    def make(self, inj_rows, dep_rows, players=(("G1", "11"), ("G2", "22"), ("G3", "")), cover=True):
        td = Path(tempfile.mkdtemp())
        inj_rows = list(inj_rows or [inj(99, "Active", T - 9 * H)])
        if cover:                                   # a complete feed: 28 teams seen in the prior 7 days
            inj_rows += [dict(inj(1000 + k, "Active", T - 2 * H), team_abbr=f"T{k}") for k in range(28)]
        inj_rows = [dict(dict(team_abbr="KC"), **r) for r in inj_rows]
        pd.DataFrame(inj_rows).pipe(utc).to_parquet(td / "i.parquet")
        pd.DataFrame(dep_rows or [dep("KC", 99, "WR", 1, T - 9 * H)]).pipe(utc).to_parquet(td / "d.parquet")
        with open(td / "p.csv", "w", newline="") as f:
            w = csv.writer(f); w.writerow(["gsis_id", "espn_id"]); w.writerows(players)
        self.td = td
        return A.WQ(td / "i.parquet", td / "d.parquet", td / "p.csv")

    def test_status_matches_at_capture(self):
        w = self.make([inj(11, "Questionable", T - 5 * H)], [dep("KC", 11, "WR", 1, T - 5 * H)])
        r = w.audit("G1", "KC", T, "Questionable", 1)
        self.assertEqual(r["flags"], [])

    def test_status_published_after_capture_is_lookahead(self):
        w = self.make([inj(11, "Active", T - 5 * H, T + H), inj(11, "Out", T + H)], [dep("KC", 11, "WR", 1, T - 5 * H)])
        r = w.audit("G1", "KC", T, "Out", 1)
        self.assertIn("WQ_INJURY_STATUS_DIFFERS", r["flags"])
        self.assertIn("NFLVERSE_STATUS_NOT_VISIBLE_AT_CAPTURE", r["flags"])
        self.assertEqual(r["wq_status_at_capture"], "")

    def test_equal_valid_from_counts_as_visible_and_valid_to_equal_is_gone(self):
        w = self.make([inj(11, "Questionable", T - 5 * H, T), inj(11, "Out", T)], [dep("KC", 11, "WR", 1, T - H)])
        self.assertEqual(w.audit("G1", "KC", T, "Out", 1)["flags"], [])

    def test_ir_and_suspension_map_to_out(self):
        w = self.make([inj(11, "Injured Reserve", T - H)], [dep("KC", 11, "WR", 1, T - H)])
        self.assertEqual(w.audit("G1", "KC", T, "Out", 1)["flags"], [])

    def test_depth_rank_differs_and_not_on_chart(self):
        w = self.make(None, [dep("KC", 11, "WR", 2, T - H), dep("KC", 11, "KR", 1, T - H, formation="Special Teams")])
        r = w.audit("G1", "KC", T, "", 1)
        self.assertIn("WQ_DEPTH_RANK_DIFFERS", r["flags"]); self.assertEqual(r["wq_depth_rank"], 2)   # KR rank ignored
        r = w.audit("G2", "KC", T, "", None)          # not on WQ chart, N2 also None -> agree
        self.assertNotIn("WQ_DEPTH_RANK_DIFFERS", r["flags"])

    def test_wr_slot_rank_flattened_like_nflverse(self):
        w = self.make(None, [dep("KC", 11, "WR", 1, T - H, slot="wr3"), dep("KC", 22, "WR", 2, T - H, slot="wr1")])
        self.assertEqual(w.audit("G1", "KC", T, "", 3)["flags"], [])      # wr3 depth 1 -> rank 3
        self.assertEqual(w.audit("G2", "KC", T, "", 4)["flags"], [])      # wr1 depth 2 -> rank 4

    def test_depth_after_capture_not_used(self):
        w = self.make(None, [dep("KC", 11, "WR", 3, T - 5 * H, T + H), dep("KC", 11, "WR", 1, T + H)])
        r = w.audit("G1", "KC", T, "", 1)
        self.assertEqual(r["wq_depth_rank"], 3); self.assertIn("WQ_DEPTH_RANK_DIFFERS", r["flags"])

    def test_team_alias_and_unobserved_team(self):
        w = self.make(None, [dep("WSH", 11, "WR", 1, T - H)])
        self.assertEqual(w.audit("G1", "WAS", T, "", 1)["flags"], [])
        self.assertIn("WQ_TEAM_DEPTH_NOT_OBSERVED", w.audit("G1", "KC", T, "", 1)["flags"])

    def test_missing_espn_id_and_stale(self):
        w = self.make(None, None)
        self.assertIn("WQ_NO_ESPN_ID", w.audit("G3", "KC", T, "", 1)["flags"])
        f = w.audit("G1", "KC", T + 48 * H, "", 1)["flags"]
        self.assertIn("WQ_INJURY_FEED_STALE", f)

    def test_fresh_injury_row_does_not_mask_stale_depth(self):
        # owner reproduction (#57 c7447635474): KC chart 10 days old + injury row 1 h old -> depth must be unavailable
        D = 24 * H
        w = self.make([inj(11, "Active", T - H)],
                      [dep("KC", 11, "WR", 1, T - 10 * D, ls=T - 10 * D)])
        r = w.audit("G1", "KC", T, "", 1)
        self.assertIn("WQ_DEPTH_STALE_AT_CAPTURE", r["flags"])
        self.assertIsNone(r["wq_depth_rank"])
        self.assertNotIn("WQ_INJURY_FEED_STALE", r["flags"])
        r = w.audit("G1", "KC", T, "", 2)               # stale chart must not produce a rank comparison either way
        self.assertNotIn("WQ_DEPTH_RANK_DIFFERS", r["flags"])

    def test_depth_freshness_is_per_team(self):
        D = 24 * H
        w = self.make(None, [dep("KC", 11, "WR", 1, T - 2 * H), dep("BUF", 22, "WR", 1, T - 10 * D, ls=T - 10 * D)])
        self.assertNotIn("WQ_DEPTH_STALE_AT_CAPTURE", w.audit("G1", "KC", T, "", 1)["flags"])
        self.assertIn("WQ_DEPTH_STALE_AT_CAPTURE", w.audit("G2", "BUF", T, "", 1)["flags"])

    def test_unknown_last_seen_is_unavailable(self):
        w = self.make(None, [dep("KC", 11, "WR", 1, T - 2 * H, ls=pd.NaT)])
        self.assertIn("WQ_DEPTH_STALE_AT_CAPTURE", w.audit("G1", "KC", T, "", 1)["flags"])

    def test_row_seen_across_capture_is_fresh(self):
        D = 24 * H
        w = self.make(None, [dep("KC", 11, "WR", 1, T - 10 * D, ls=T + D)])   # still current after capture
        self.assertEqual(w.audit("G1", "KC", T, "", 1)["flags"], [])

    def test_teammate_status_lookahead(self):
        w = self.make([inj(22, "Out", T + H)], [dep("KC", 11, "WR", 1, T - H)])
        r = w.audit("G1", "KC", T, "", 1, {"G2": "Out"})
        self.assertIn("WQ_TEAMMATE_STATUS_DIFFERS", r["flags"])
        self.assertIn("NFLVERSE_TEAMMATE_NOT_VISIBLE_AT_CAPTURE", r["flags"])
        self.assertEqual(r["teammates_status_differs"], ["G2"])

    def test_incomplete_feed_fails_closed(self):
        w = self.make([inj(11, "Active", T - 5 * H), inj(22, "Active", T - 5 * H)], [dep("KC", 11, "WR", 1, T - H)],
                      cover=False)
        r = w.audit("G1", "KC", T, "Out", 1, {"G2": "Out"})
        self.assertEqual(r["flags"], ["WQ_INJURY_FEED_INCOMPLETE"])   # no status/teammate flags; depth still audited
        self.assertNotIn("wq_status_at_capture", r)
        r = w.audit("G1", "KC", T, "Out", 2)
        self.assertEqual(r["flags"], ["WQ_INJURY_FEED_INCOMPLETE", "WQ_DEPTH_RANK_DIFFERS"])

    def test_coverage_window_excludes_after_capture(self):
        w = self.make([inj(11, "Active", T - 5 * H)], [dep("KC", 11, "WR", 1, T - H)], cover=False)
        self.assertEqual(w.injury_teams(T), 1)
        w2 = self.make([inj(11, "Active", T - 5 * H)], [dep("KC", 11, "WR", 1, T - H)])
        self.assertEqual(w2.injury_teams(T - 3 * H), 1)      # filler first seen at T-2h is not visible at T-3h

    def test_manifest_sha(self):
        self.make(None, None)
        m = self.td / "m.json"
        m.write_text(json.dumps(dict(generated_at="x", files=[
            dict(path="nfl/injuries/2026.parquet", sha256=A.sha256(self.td / "i.parquet")),
            dict(path="nfl/depth_charts/2026.parquet", sha256="0" * 64)])))
        r = A.manifest_check(m, 2026, {"injuries": self.td / "i.parquet", "depth_charts": self.td / "d.parquet"})
        self.assertTrue(r["injuries"]["match"]); self.assertFalse(r["depth_charts"]["match"])


if __name__ == "__main__":
    unittest.main()
