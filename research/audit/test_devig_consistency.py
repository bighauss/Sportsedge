"""D13 regression: every non-frozen two-way no-vig implementation equals proportional (owner ruling Dec 19 2026).
Frozen engines (engine/sportsedge_v5.py, engine/sportsedge_v2.py, research/r5) keep POWER_V1 and are excluded on purpose."""
import importlib.util, itertools, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
TARGETS = [  # (file, function, how to read side-A probability from the result)
    ("ledger/prediction_log.py", "novig_two_way", lambda r: r if isinstance(r, float) else r[0]),
    ("models/cbb/cbbd_native_score_model.py", "no_vig", lambda r: r[0]),
    ("models/cbb/sportsedge_cbb_model.py", "novig", lambda r: r),
    ("models/cbb/sportsedge_cbb_quote_challenger.py", "novig", lambda r: r),
    ("models/cfb/cfb_paper_card.py", "novig", lambda r: r[0]),
    ("models/cfb/sportsedge_cfb_model.py", "novig", lambda r: r[0]),
    ("models/nfl_dfs/book_ev.py", "devig", lambda r: r[0]),
    ("research/backtest_harness/harness.py", "novig", lambda r: r),
    ("research/nfl_drive_sim/edge_audit.py", "novig", lambda r: r),
    ("research/proj_challengers/common/evalkit.py", "novig_pair", lambda r: r[0]),
    ("models/nfl/runit_ledger.py", "nv", lambda r: r[0]),
]
PRICES = [-1000, -400, -250, -180, -120, -110, -105, 100, 105, 110, 150, 300, 700]
def imp(a): return 100 / (a + 100) if a > 0 else -a / (-a + 100)
def load(rel):
    p = ROOT / rel
    for d in (str(p.parent), str(ROOT)):
        if d not in sys.path: sys.path.insert(0, d)
    spec = importlib.util.spec_from_file_location(p.stem + "_d13", p); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
class DevigConsistency(unittest.TestCase):
    def test_all_non_frozen_are_proportional(self):
        for rel, fn, pick in TARGETS:
            with self.subTest(impl=rel):
                f = getattr(load(rel), fn)
                for a, b in itertools.product(PRICES, PRICES):
                    if imp(a) + imp(b) < 1: continue  # negative-vig pairs are rejected by some intakes
                    want = imp(a) / (imp(a) + imp(b))
                    self.assertAlmostEqual(pick(f(a, b)), want, places=9, msg=f"{rel}::{fn}({a},{b})")
if __name__ == "__main__": unittest.main()


class FrozenEngineStaysPower(unittest.TestCase):
    def test_v5_power_differs_from_proportional_on_longshots(self):
        v5 = load("engine/sportsedge_v5.py")
        pa, pb = imp(-400), imp(300)
        self.assertGreater(abs(v5.devig_power(pa, pb)[0] - pa / (pa + pb)), 0.005)  # the documented, frozen difference
