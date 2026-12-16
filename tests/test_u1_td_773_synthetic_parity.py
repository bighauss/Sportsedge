"""#773 evidence: synthetic pricing-mean parity. PAPER / 0u. Not a card.

Proves only that, on the 8-week synthetic league from
research/nfl_usage_props/test_usage_props.py (test_td_skill_off_by_default /
_td_league), the projected mean dicts are identical in usage_props.py at
4dc5ff47^ and at HEAD when params have no td_skill. The pinned sha256 is that
canonical JSON. The params are the frozen research/nfl_usage_props/params.json,
not Engine defaults. It is not a warehouse holdout, not a rerun of
td_skill_report.json, and not a promotion.

The public repo has research/nfl_warehouse/warehouse.py and no receipts or
table bytes. load_warehouse on an empty directory must fail closed.
"""
import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PARENT_REV = "4dc5ff47^"
HEAD_REV = "HEAD"
FREEZE_UTC = "2026-12-14T01:03:43Z"
# json.dumps({pid: mean_dict}, sort_keys=True, separators=(",", ":"), allow_nan=False)
# after folding the 8-week synthetic league with frozen params.json, not Engine.DEFAULT.
PINNED_PRICING_MEAN_SHA256 = (
    "d0e5c655b3a977db2e1e97c59bf5feaa05983cee6f9d2611f21747962fff2036"
)
PINNED_PARAMS_JSON_SHA256 = (
    "422e5ff051c9d41f97946295c8e9980ea442d52120ae5bb0a5bfc86135dc3ee6"
)
NODATA_2019 = (
    "NO_DATA: stats_player_week_2019 has no capture before 2026-12-14T01:03:43Z"
)


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _sha256(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _load_usage_props(rev, root):
    """git-show one revision into research/nfl_usage_props/ plus a warehouse symlink.

    usage_props.py imports warehouse from parents[1]/nfl_warehouse.
    """
    raw = subprocess.check_output(
        ["git", "-C", str(REPO), "show", f"{rev}:research/nfl_usage_props/usage_props.py"],
    )
    dest = root / "research" / "nfl_usage_props"
    dest.mkdir(parents=True)
    (dest / "usage_props.py").write_bytes(raw)
    link = root / "research" / "nfl_warehouse"
    link.symlink_to(REPO / "research" / "nfl_warehouse")
    name = "usage_props_" + hashlib.sha256(rev.encode()).hexdigest()[:12]
    spec = importlib.util.spec_from_file_location(name, dest / "usage_props.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    saved = list(sys.path)
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path[:] = saved
    return module


def _row(module, pid, season, week, team="AAA", pos="WR", **stats):
    # Same shape as test_usage_props.row. Helpers are not imported: that module
    # requires pytest, which this evidence run does not.
    record = {
        "pid": pid, "name": pid, "pos": pos, "team": team, "season": season,
        "week": week, "stype": "REG", "game_id": f"{season}_{week:02d}_{team}",
    }
    for stat in module.STATS:
        record[stat] = float(stats.get(stat, 0))
    return record


def _td_league(module, weeks=8):
    """Match test_usage_props._td_league(lambda w: 1): QB scores every week, RB never."""
    rows = []
    for week in range(1, weeks + 1):
        rows += [
            _row(module, "qb", 2024, week, pos="QB", att=35, cmp=22, pyd=250, ptd=2,
                 car=6, ryd=30, rtd=1),
            _row(module, "rb", 2024, week, pos="RB", car=20, ryd=85, rtd=0, tgt=3,
                 rec=2, ycd=15),
        ]
    return module.attach(
        rows,
        {(record["game_id"], pid): (2, 0) for record in rows for pid in ("qb", "rb")},
        {(record["game_id"], "AAA"): (4, 4) for record in rows},
    )


def _pricing_means(module, rows, params):
    """Projected mean dicts only. Excludes feats, including the td_ew feature."""
    engine = module.Engine(copy.deepcopy(params))
    for week_rows in module.by_week(rows):
        engine.update(week_rows)
    means = {}
    for pid in sorted(engine.meta):
        projected = engine.project(pid)
        if projected is None:
            raise AssertionError(pid)
        player_means, feats = projected
        if "td_ew" in player_means:
            raise AssertionError("td_ew is a feature, not a pricing mean")
        means[pid] = player_means
    return means


class U1TdSyntheticParityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        cls.before = _load_usage_props(PARENT_REV, root / "before")
        cls.after = _load_usage_props(HEAD_REV, root / "after")
        raw = (REPO / "research" / "nfl_usage_props" / "params.json").read_bytes()
        cls.params = json.loads(raw)
        cls.params_sha = hashlib.sha256(raw).hexdigest()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_params_json_has_no_td_skill_and_pinned_sha(self):
        path = REPO / "research" / "nfl_usage_props" / "params.json"
        raw = path.read_bytes()
        loaded = json.loads(raw)
        self.assertEqual(hashlib.sha256(raw).hexdigest(), PINNED_PARAMS_JSON_SHA256)
        self.assertEqual(self.params_sha, PINNED_PARAMS_JSON_SHA256)
        self.assertEqual(self.params, loaded)
        self.assertIsNot(self.params, self.before.DEFAULT)
        self.assertIsNot(self.params, self.after.DEFAULT)
        self.assertNotIn("td_skill", loaded)
        self.assertNotIn("td_skill", self.params)

    def test_pricing_means_match_across_challenger_without_td_skill(self):
        self.assertNotIn("td_skill", self.params)
        before_means = _pricing_means(self.before, _td_league(self.before), self.params)
        after_means = _pricing_means(self.after, _td_league(self.after), self.params)
        before_json = _canonical(before_means)
        after_json = _canonical(after_means)
        self.assertEqual(before_json, after_json)
        digest = _sha256(before_json)
        self.assertEqual(digest, PINNED_PRICING_MEAN_SHA256)
        self.assertEqual(_sha256(after_json), PINNED_PRICING_MEAN_SHA256)
        # td_ew may exist on HEAD features. It is not part of the pinned means.
        engine = self.after.Engine(copy.deepcopy(self.params))
        for week_rows in self.after.by_week(_td_league(self.after)):
            engine.update(week_rows)
        means, feats = engine.project("qb")
        self.assertIn("td_ew", feats)
        self.assertNotIn("td_ew", means)
        self.assertEqual(set(before_means), {"qb", "rb"})

    def test_td_skill_on_head_only_moves_a_mean(self):
        base = _pricing_means(self.after, _td_league(self.after), self.params)
        skilled = copy.deepcopy(self.params)
        skilled["td_skill"] = {"k_r": 3, "k_c": 5}
        moved = _pricing_means(self.after, _td_league(self.after), skilled)
        self.assertNotEqual(base, moved)
        self.assertNotEqual(_sha256(_canonical(base)), _sha256(_canonical(moved)))
        # Difference on this fixture only. Not a holdout log loss.
        changed = [
            pid for pid in base
            if base[pid] != moved[pid]
        ]
        self.assertTrue(changed)

    def test_empty_warehouse_raises_nodata_for_2019(self):
        empty = Path(self._tmp.name) / "empty_wh"
        empty.mkdir()
        with self.assertRaises(self.after.NoData) as caught:
            self.after.load_warehouse(str(empty), FREEZE_UTC, [2019])
        message = str(caught.exception)
        self.assertIn("stats_player_week_2019", message)
        self.assertEqual(message, NODATA_2019)


if __name__ == "__main__":
    unittest.main()
