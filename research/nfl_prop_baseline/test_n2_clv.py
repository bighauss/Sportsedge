"""n2_clv pairing/regression tests (amendment R1). Synthetic rows only."""
import hashlib, json, random, tempfile, unittest
from pathlib import Path

import n2_clv as C

KO = "2026-12-06T21:05:00+00:00"


def rec(player, line, cap, p, n2=0.6, gsis="00-1", gid="G1", ko=KO, status="PASSED_GATE_PENDING_RECEIPT"):
    return dict(game_id=gid, player=player, gsis_id=gsis, market="Receptions", line=line, capture_utc=cap,
                kickoff_utc=ko, status=status, p_market=p, p_n2=n2, p_b=0.5)


class CLV(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp()); self.n = 0

    def win(self, rows, pred, push, enrolled=None, tamper=False):
        """Write LOCAL/PUBLIC/VERIFY like n2_enroll enroll+verify; enrolled=None means every row."""
        self.n += 1
        lp, pp, vp = (self.d / f"{x}{self.n}.json" for x in ("L", "P", "V"))
        lp.write_text(json.dumps(dict(prediction_utc=pred, rows=rows)))
        sha = hashlib.sha256(lp.read_bytes()).hexdigest()
        pp.write_text(json.dumps(dict(local_record_sha256=("0" * 64 if tamper else sha), rows=[])))
        b = pp.read_bytes(); blob = hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()
        en = rows if enrolled is None else enrolled
        vp.write_text(json.dumps(dict(blob=blob, push_utc=push, enrolled=[dict(game_id=r["game_id"], player=r["player"],
                                                                             market=r["market"], line=r["line"]) for r in en])))
        return f"{lp}:{pp}:{vp}"

    def test_owner_repro_pending_and_post_kickoff_prediction_rejected(self):
        # owner c7447929433: PENDING rows, prediction 22:00Z after 21:05Z kickoff -> old pairs() said PAIRED=1
        e = self.win([rec("A", "4.5", "2026-12-06T16:40:00+00:00", 0.5)], "2026-12-06T22:00:00+00:00", None, enrolled=[])
        l = self.win([rec("A", "4.5", "2026-12-06T20:20:00+00:00", 0.55)], "2026-12-06T22:00:00+00:00", None, enrolled=[])
        rows, cen = C.pairs([e, l])
        self.assertEqual(rows, []); self.assertNotIn("PAIRED", cen)

    def test_valid_pair_and_receipt_order(self):
        e = self.win([rec("A", "4.5", "2026-12-06T16:40:00+00:00", 0.5)], "2026-12-06T17:05:00+00:00", "2026-12-06T17:20:00+00:00")
        l = self.win([rec("A", "4.5", "2026-12-06T20:20:00+00:00", 0.55)], "2026-12-06T20:40:00+00:00", "2026-12-06T20:50:00+00:00")
        rows, cen = C.pairs([e, l])
        self.assertEqual(cen["PAIRED"], 1); self.assertAlmostEqual(rows[0]["p1"] - rows[0]["p0"], 0.05)
        # early push AFTER the later capture: not paired
        e2 = self.win([rec("A", "4.5", "2026-12-06T16:40:00+00:00", 0.5)], "2026-12-06T17:05:00+00:00", "2026-12-06T20:30:00+00:00")
        self.assertEqual(dict(C.pairs([e2, l])[1]), {"NOT_EARLY_RECEIPT_BEFORE_LATER_CAPTURE_PREKICK": 1})

    def test_duplicate_file_conflict_line_change_tamper(self):
        e = self.win([rec("A", "4.5", "2026-12-06T16:40:00+00:00", 0.5),
                      rec("B", "3.5", "2026-12-06T16:40:00+00:00", 0.5, gsis="00-2"),
                      rec("C", "2.5", "2026-12-06T16:40:00+00:00", 0.5, gsis="00-3"),
                      rec("C", "2.5", "2026-12-06T16:40:00+00:00", 0.6, gsis="00-3")],
                     "2026-12-06T17:05:00+00:00", "2026-12-06T17:20:00+00:00")
        l = self.win([rec("A", "4.5", "2026-12-06T20:20:00+00:00", 0.55),
                      rec("B", "4.5", "2026-12-06T20:20:00+00:00", 0.5, gsis="00-2"),
                      rec("C", "2.5", "2026-12-06T20:20:00+00:00", 0.5, gsis="00-3")],
                     "2026-12-06T20:40:00+00:00", "2026-12-06T20:50:00+00:00")
        rows, cen = C.pairs([e, e, l])                # e supplied twice: counted once
        self.assertEqual(cen["PAIRED"], 1); self.assertEqual(cen["LINE_CHANGED"], 1)
        self.assertEqual(cen["WINDOW_DUPLICATE_FILE_DROPPED"], 1); self.assertEqual(cen["ROW_CONFLICT_IN_WINDOW"], 1)
        t = self.win([rec("A", "4.5", "2026-12-06T16:40:00+00:00", 0.5)], "2026-12-06T17:05:00+00:00",
                     "2026-12-06T17:20:00+00:00", tamper=True)
        self.assertEqual(C.pairs([t, l])[1]["WINDOW_LOCAL_PUBLIC_HASH_MISMATCH"], 1)

    def test_missing_gsis_rejected(self):
        e = self.win([rec("A", "4.5", "2026-12-06T16:40:00+00:00", 0.5, gsis=None)], "2026-12-06T17:05:00+00:00",
                     "2026-12-06T17:20:00+00:00")
        self.assertEqual(dict(C.pairs([e])[1]), {"ROW_NO_GSIS": 1})

    def test_recovers_signal(self):
        rng, rows = random.Random(3), []
        for g in range(40):
            for i in range(10):
                p0 = rng.uniform(0.35, 0.65); n2 = p0 + rng.gauss(0, 0.05)
                rows.append(dict(game=f"G{g}", p0=p0, p1=p0 + 0.3 * (n2 - p0) + rng.gauss(0, 0.01), n2=n2, pb=0.5))
        self.assertAlmostEqual(float(C.ols(rows, "n2")[2]), 0.3, delta=0.05)
        b = C.boot(rows, "n2")
        self.assertGreater(b["one_sided_lower_95"], 0)
        self.assertEqual(C.boot(rows, "pb")["status"], "WITHHELD_RANK_DEFICIENT_DRAWS")   # pb constant: singular


if __name__ == "__main__":
    unittest.main()
