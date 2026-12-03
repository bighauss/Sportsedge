"""Standard report for all CBB experiments re-scored through the harness."""
import os, sys
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(os.path.dirname(H)))
from research.eval_harness.experiments_cbb import run_all
from research.eval_harness import report

if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(H, "reports")
    cfg = dict(sport="CBB", experiments=["E1-E5 (b5bc84a/dfe9c6d prereg)", "T1/T1b/T2", "T3", "T4"], seasons=[2025, 2026],
               bootstrap=dict(kind="day_block", reps=2000, seed=20261202), holdout_refused="2026-11-10..2026-12-01")
    print(report.write(out, "cbb_experiments_rescored", cfg, run_all())[:2])
