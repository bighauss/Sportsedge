"""CBB-P1 forward grader (TEST_PLAN.md forward window). PAPER / 0u.

Synthetic fixtures only: they test identity, time ordering, denominators and the preset rule,
never an edge or a real final.
"""
import hashlib, json, os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import forward_grade as FG  # noqa: E402

T0 = datetime(2026, 12, 22, 0, 0, tzinfo=timezone.utc)


def z(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def game(i, frozen_total=140.0, p1_total=139.5, tip_h=None, freeze_h=-6, dk=None):
    tip = T0 + timedelta(hours=i if tip_h is None else tip_h)
    return {"game_id": str(1000 + i), "home_team_id": "1", "away_team_id": "2", "tipoff_utc": z(tip),
            "freeze_utc": z(tip + timedelta(hours=freeze_h)), "card_sha256": "c", "sidecar_file_sha256": "s",
            "frozen_total": frozen_total, "frozen_margin": 5.0, "p1_total": p1_total, "p1_margin": 5.0,
            "dk_total_line": dk, "no_p1_reason": None}


def final(g, total=150, captured_h=4):
    return {"game_id": g["game_id"], "home_team_id": "1", "away_team_id": "2",
            "home_score": total // 2 + 5, "away_score": total - total // 2 - 5,
            "captured_utc": z(FG._z(g["tipoff_utc"]) + timedelta(hours=captured_h))}


def espn(gs, finals):
    return [{"event_id": "e" + g["game_id"], "start_utc": FG._z(g["tipoff_utc"]), "completed": True,
             "home": finals[g["game_id"]]["home_score"], "away": finals[g["game_id"]]["away_score"]} for g in gs]


def run(gs, finals=None, conflicts=(), events=None):
    games = {g["game_id"]: g for g in gs}
    finals = {g["game_id"]: final(g) for g in gs} if finals is None else finals
    events = espn([g for g in gs if g["game_id"] in finals], finals) if events is None else events
    return FG.grade(games, finals, set(conflicts), events)


class TimeOrdering(unittest.TestCase):
    def test_forecast_at_or_after_tip_rejected(self):
        rows = run([game(0, freeze_h=0), game(1, freeze_h=1), game(2)])
        self.assertEqual([r["reason"] for r in rows], ["FORECAST_NOT_BEFORE_TIP"] * 2 + [None])

    def test_final_captured_before_tip_held(self):
        g = game(0)
        rows = run([g], finals={g["game_id"]: final(g, captured_h=-1)})
        self.assertEqual(rows[0]["reason"], "FINAL_NOT_CAPTURED_AFTER_TIP")

    def test_second_source_required(self):
        g = game(0)
        self.assertEqual(run([g], events=[])[0]["reason"], "SECOND_SOURCE_UNCONFIRMED")
        f = {g["game_id"]: final(g)}
        bad = espn([g], f); bad[0]["home"] += 1
        self.assertEqual(run([g], finals=f, events=bad)[0]["status"], "HELD")

    def test_team_ids_and_conflicts_held(self):
        g = game(0); f = final(g); f["home_team_id"] = "9"
        self.assertEqual(run([g], finals={g["game_id"]: f})[0]["reason"], "FINAL_TEAM_IDS_MISMATCH")
        self.assertEqual(run([g], conflicts=[g["game_id"]])[0]["reason"], "CBBD_FINAL_CAPTURES_CONFLICT")


class FirstFreeze(unittest.TestCase):
    def test_run_without_a_p1_forecast_does_not_own_the_game(self):
        at, none = FG.WINDOW_OPEN, dict(game(0), p1_total=None, p1_margin=None)
        r = [(at + timedelta(hours=i), str(i), {"1000": g}) for i, g in
             enumerate((none, game(0, p1_total=2.0), game(0, p1_total=3.0)))]
        for order in (r, r[::-1]):
            games, later = FG.first_freeze(order)
            self.assertEqual((games["1000"]["p1_total"], later), (2.0, 2))
        self.assertIsNone(FG.first_freeze(r[:1])[0]["1000"]["p1_total"])

    def test_run_before_the_sd_commit_cannot_own_a_game(self):
        at = FG.WINDOW_OPEN
        runs = [(at - timedelta(seconds=1), "early", {"1000": game(0, p1_total=1.0)}),
                (at, "first", {"1000": game(0, p1_total=2.0)})]
        ok, early = FG.in_window(runs)
        self.assertEqual((early, FG.first_freeze(ok)[0]["1000"]["p1_total"]), (1, 2.0))

    def test_earliest_run_wins_regardless_of_input_order(self):
        early, late = game(0, p1_total=130.0), game(0, p1_total=160.0)
        early["freeze_utc"], late["freeze_utc"] = z(T0 - timedelta(hours=8)), z(T0 - timedelta(hours=2))
        runs = [(FG._z(late["freeze_utc"]), "b", {"1000": late}), (FG._z(early["freeze_utc"]), "a", {"1000": early})]
        games, later = FG.first_freeze(runs)
        self.assertEqual(games["1000"]["p1_total"], 130.0)
        self.assertEqual(later, 1)

    def test_duplicate_run_and_ambiguous_order_fail_closed(self):
        f = T0 - timedelta(hours=3)
        with self.assertRaises(FG.Hold):
            FG.first_freeze([(f, "a", {}), (f + timedelta(hours=1), "a", {})])
        with self.assertRaises(FG.Hold):
            FG.first_freeze([(f, "a", {}), (f, "b", {})])


class Denominator(unittest.TestCase):
    def test_missing_finals_kept_and_block_checkpoint(self):
        gs = [game(i) for i in range(80)]
        finals = {g["game_id"]: final(g) for g in gs[1:]}          # earliest game has no final
        rows = run(gs, finals=finals)
        self.assertEqual(len(rows), 80)
        self.assertEqual(rows[0]["reason"], "NO_FINAL_YET")
        v, harm, _ = FG.verdict(rows)
        self.assertEqual((v, harm["state"]), ("CONTINUE_HARM_CHECK_BLOCKED", "BLOCKED_EARLIER_GAMES_HELD"))

    def test_no_p1_forecast_is_permanent_and_does_not_block(self):
        gs = [game(i) for i in range(76)]
        gs[0]["p1_total"] = None
        rows = run(gs)
        self.assertEqual(rows[0]["reason"], "NO_P1_FORECAST")
        _, harm, _ = FG.verdict(rows)
        self.assertEqual((harm["state"], harm["n"]), ("READ", 75))


class PresetRule(unittest.TestCase):
    def test_harm_stop_boundary(self):
        # frozen error 10, P1 error 10.5 on every game: worse by exactly 0.5 -> not "more than 0.5"
        v, harm, _ = FG.verdict(run([game(i) for i in range(75)]))
        self.assertEqual(harm["p1_minus_frozen_total_mae"], 0.5)
        self.assertEqual(v, "CONTINUE")
        gs = [game(i) for i in range(75)]
        gs[74]["p1_total"] = 139.0                                  # one game 0.5 worse -> 0.5067
        self.assertEqual(FG.verdict(run(gs))[0], "HARM_STOP")
        self.assertEqual(FG.verdict(run(gs[:74]))[0], "CONTINUE")   # not checked before 75

    def test_harm_read_on_first_75_only(self):
        gs = [game(i) for i in range(75)] + [game(i, p1_total=100.0) for i in range(75, 149)]
        v, harm, full = FG.verdict(run(gs))
        self.assertEqual((v, harm["n"], full["state"]), ("CONTINUE", 75, "NOT_REACHED"))

    def test_owner_pass_rule_at_150(self):
        # Owner ruling Dec 21 2026 (TEST_PLAN amendment A1): VALIDATED iff P1 total MAE <= frozen - 0.3.
        v, _, full = FG.verdict(run([game(i, p1_total=140.3) for i in range(150)]))   # 9.7 vs 10.0
        self.assertAlmostEqual(full["p1_minus_frozen_total_mae"], -0.3)
        self.assertEqual(v, "VALIDATED")
        v, _, _ = FG.verdict(run([game(i, p1_total=140.29) for i in range(150)]))     # 9.71: -0.29
        self.assertEqual(v, "KILLED")

    def test_window_read_at_150(self):
        v, harm, full = FG.verdict(run([game(i, dk=148.5) for i in range(150)]))
        self.assertEqual((v, full["n"], harm["n"]), ("KILLED", 150, 75))
        self.assertAlmostEqual(full["frozen"]["total_mae"], 10.0)
        self.assertAlmostEqual(full["p1"]["total_bias"], 10.5)
        self.assertEqual(full["dk_total"]["n"], 150)
        self.assertAlmostEqual(full["dk_total"]["mae"], 1.5)
        v2, _, _ = FG.verdict(run([game(i) for i in range(151)]))
        self.assertEqual(v2, "KILLED")


class EndToEnd(unittest.TestCase):
    """Files on disk: card hash, sidecar consistency, and CBBD bytes -> receipts -> grade."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.d = Path(self.tmp.name); os.chmod(self.d, 0o700)

    def tearDown(self):
        self.tmp.cleanup()

    def write_run(self, name, freeze, tips, scale=0.98):
        rows = []
        for gid, tip in tips.items():
            rows.append({"game_id": gid, "home_team_id": "1", "away_team_id": "2", "tipoff_utc": z(tip),
                         "markets": [{"market": "total", "quote": {"line": 145.5}}],
                         "projection": {"home_points": 78.0, "away_points": 70.0, "possessions": 70.0,
                                        "hca_applied": 4.0, "total": 148.0, "margin": 8.0}})
        card = {"schema": FG.CARD_SCHEMA, "approved_stake_u": 0, "freeze_utc": z(freeze),
                "context": {"league_pace": 70.0}, "rows": rows}
        card["card_sha256"] = FG.PC.card_digest(card)
        side_rows = []
        for r in rows:
            p = FG.P1.rescale(r["projection"], 70.0, 70.0 * scale)
            for s in ("over", "under"):
                side_rows.append({"game_id": r["game_id"], "market": "total", "side": s, "line": 145.5,
                                  "p1_total": p["total"], "p1_margin": p["margin"], "pace_scale": scale})
        side = {"label": FG.P1.LABEL, "approved_stake_u": 0, "sd": [FG.P1.SD_MARGIN, FG.P1.SD_TOTAL, FG.P1.SD_TEAM],
                "rows": side_rows, "skipped": []}
        out = self.d / name; out.mkdir(exist_ok=True)
        (out / "cbb_card.json").write_text(json.dumps(card))
        (out / "challenger_cbb_p1.json").write_text(json.dumps(side))
        return out, card, side

    def write_finals(self, games, observed):
        raw = json.dumps([{"id": int(gid), "season": 2027, "homeTeamId": 1, "awayTeamId": 2, "startDate": z(tip),
                           "startTimeTbd": False, "status": "final", "homePoints": 80, "awayPoints": 70}
                          for gid, tip in games.items()]).encode()
        rp, mp, fp = self.d / "raw.json", self.d / "man.json", self.d / "finals.json"
        rp.write_bytes(raw)
        mp.write_text(json.dumps({"format": "CBBD_GAMES_CAPTURE_V1", "provider": "collegebasketballdata",
                                  "documented_endpoint": FG.CAP.BASE, "season": 2027, "local_observed_utc": FG.CAP.iso(observed),
                                  "source_sha256": hashlib.sha256(raw).hexdigest(), "source_bytes": len(raw),
                                  "returned_rows": len(games), "credential_persisted": False}))
        FG.CAP.finals_from_capture(rp, mp, output_path=fp)
        ep = self.d / "espn.json"
        ep.write_text(json.dumps({"events": [{"id": "e" + gid, "date": z(tip), "competitions": [{
            "status": {"type": {"completed": True}},
            "competitors": [{"homeAway": "home", "score": "80"}, {"homeAway": "away", "score": "70"}]}]}
            for gid, tip in games.items()]}))
        return [(str(fp), str(rp), str(mp))], [str(ep)]

    def test_two_runs_graded_first_freeze_and_summary_counts_only(self):
        tips = {"501": T0, "502": T0 + timedelta(hours=1)}
        a, _, _ = self.write_run("a", T0 - timedelta(hours=5), tips, scale=0.98)
        b, _, _ = self.write_run("b", T0 - timedelta(hours=2), tips, scale=0.90)
        caps, esp = self.write_finals(tips, T0 + timedelta(hours=4))
        rep = FG.report([str(b), str(a)], caps, esp)
        self.assertEqual(rep["counts"]["graded"], 2)
        self.assertEqual(rep["counts"]["later_run_copies_ignored"], 2)
        self.assertAlmostEqual(rep["games"][0]["p1_total"], 148.0 * 0.98)
        self.assertAlmostEqual(rep["all_graded_to_date"]["frozen"]["total_mae"], 2.0)
        md = FG.summary_md(rep)
        self.assertNotIn("145.5", md); self.assertNotIn("148", md)

    def test_pending_without_finals(self):
        tips = {"501": T0}
        a, _, _ = self.write_run("a", T0 - timedelta(hours=5), tips)
        rep = FG.report([str(a)], [], [])
        self.assertEqual((rep["counts"]["graded"], rep["counts"]["held"], rep["verdict"]), (0, 1, "CONTINUE"))

    def tamper(self, why, edit):
        a, card, side = self.write_run("t", T0 - timedelta(hours=5), {"501": T0, "502": T0})
        edit(card, side)
        (a / "cbb_card.json").write_text(json.dumps(card)); (a / "challenger_cbb_p1.json").write_text(json.dumps(side))
        with self.assertRaisesRegex(FG.Hold, why):
            FG.load_run(a)

    def test_tampered_inputs_fail_closed(self):
        self.tamper("CARD_SHA256_MISMATCH", lambda c, s: c["rows"][0]["projection"].update(total=1.0))          # card hash broken
        self.tamper("SIDECAR_GAME_NOT_PROJECTED_ON_CARD", lambda c, s: s["rows"][0].update(game_id="999"))                    # sidecar game not on card
        self.tamper("SIDECAR_GAME_INCONSISTENT", lambda c, s: s["rows"][0].update(p1_total=1.0))                     # inconsistent within game
        self.tamper("SIDECAR_P1_NOT_FROM_CARD_PROJECTION", lambda c, s: [r.update(p1_total=r["p1_total"] + 3) for r in s["rows"] if r["game_id"] == "501"])
        self.tamper("SIDECAR_SD_NOT_FROZEN_CONSTANTS", lambda c, s: s.update(sd=[17.0, 12.5, 10.0]))                      # not the frozen SDs
        self.tamper("DUPLICATE_SIDECAR_ROW", lambda c, s: s["rows"].append(dict(s["rows"][0])))                  # duplicate sidecar row

        def dup_card(c, s):
            c["rows"].append(dict(c["rows"][0])); c["card_sha256"] = FG.PC.card_digest(c)
        self.tamper("DUPLICATE_OR_MISSING_CARD_GAME_ID", dup_card)


if __name__ == "__main__":
    unittest.main()
