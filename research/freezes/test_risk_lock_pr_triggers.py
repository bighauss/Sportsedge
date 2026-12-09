"""GROK-PROJ-D14: every frozen model file must be in risk-lock-research.yml pull_request paths.

#630 changed models/cbb/sportsedge_cbb_model.py without the pin check running on its PR, because the
workflow's pull_request path filter did not list frozen model files; the violation surfaced only on main.
Stdlib only (no PyYAML in CI).
"""
import json, re, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _frozen_files():
    d = json.loads((ROOT / "research/freezes/frozen_baselines_20261115.json").read_text())
    out = set()

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                walk(k)
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, str) and x.startswith("models/") and x.endswith(".py"):
            out.add(x)
    walk(d)
    return out


def _pr_paths():
    text = (ROOT / ".github/workflows/risk-lock-research.yml").read_text()
    m = re.search(r"^  pull_request:\n    paths:\n((?:      (?:- .*|#.*)\n)+)", text, re.M)
    assert m, "pull_request.paths block not found"
    return {l.strip()[2:].strip().strip("'\"") for l in m.group(1).splitlines() if l.strip().startswith("- ")}


class RiskLockPrTriggers(unittest.TestCase):
    def test_frozen_files_found(self):
        self.assertIn("models/cbb/sportsedge_cbb_model.py", _frozen_files())

    def test_every_frozen_model_file_triggers_pr_check(self):
        missing = sorted(_frozen_files() - _pr_paths())
        self.assertEqual(missing, [], f"frozen files not in risk-lock pull_request paths: {missing}")


if __name__ == "__main__":
    unittest.main()
