"""n2_clv pairing/regression tests. Synthetic rows only."""
import json, random, tempfile, unittest
from pathlib import Path

import n2_clv as C


def rec(gid, player, line, cap, p, n2, status="PASSED_GATE_PENDING_RECEIPT", ko="2026-12-06T21:05:00+00:00"):
    return dict(game_id=gid, player=player, market="Receptions", line=line, capture_utc=cap, kickoff_utc=ko,
                status=status, p_market=p, p_n2=n2, p_b=0.5)


class CLV(unittest.TestCase):
    def files(self, early, late):
        d = Path(tempfile.mkdtemp()); out = []
        for i, rows in enumerate((early, late)):
            f = d / f"w{i}.json"; f.write_text(json.dumps(dict(rows=rows))); out.append(str(f))
        return out

    def test_pairing_rules(self):
        e = [rec("G1", "A", "4.5", "2026-12-06T16:40:00+00:00", 0.5, 0.6),
             rec("G1", "B", "4.5", "2026-12-06T16:40:00+00:00", 0.5, 0.6),
             rec("G1", "C", "4.5", "2026-12-06T16:40:00+00:00", 0.5, 0.6, status="NOT_ENROLLED")]
        l = [rec("G1", "A", "4.5", "2026-12-06T20:20:00+00:00", 0.55, 0.6),
             rec("G1", "B", "5.5", "2026-12-06T20:20:00+00:00", 0.5, 0.6),
             rec("G1", "C", "4.5", "2026-12-06T20:20:00+00:00", 0.5, 0.6)]
        rows, cen = C.pairs(self.files(e, l))
        self.assertEqual(dict(cen), {"PAIRED": 1, "LINE_CHANGED": 1})
        self.assertAlmostEqual(rows[0]["p1"] - rows[0]["p0"], 0.05)

    def test_capture_after_kickoff_not_paired(self):
        e = [rec("G1", "A", "4.5", "2026-12-06T16:40:00+00:00", 0.5, 0.6)]
        l = [rec("G1", "A", "4.5", "2026-12-06T21:10:00+00:00", 0.55, 0.6)]
        self.assertEqual(dict(C.pairs(self.files(e, l))[1]), {"NOT_ORDERED_PREKICK": 1})

    def test_recovers_signal(self):
        rng, rows = random.Random(3), []
        for g in range(40):
            for i in range(10):
                p0 = rng.uniform(0.35, 0.65); n2 = p0 + rng.gauss(0, 0.05)
                rows.append(dict(game=f"G{g}", p0=p0, p1=p0 + 0.3 * (n2 - p0) + rng.gauss(0, 0.01), n2=n2, pb=0.5))
        self.assertAlmostEqual(float(C.ols(rows, "n2")[2]), 0.3, delta=0.05)
        self.assertGreater(C.boot(rows, "n2")["one_sided_lower_95"], 0)


if __name__ == "__main__":
    unittest.main()
