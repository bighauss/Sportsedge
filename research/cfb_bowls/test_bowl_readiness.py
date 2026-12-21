"""Bowl-season readiness checks on the unchanged CFB runner (synthetic fixture, PAPER / 0u).

These run the runner end to end on a synthetic bowl slate. They check behaviour that bowl runs
depend on and that no other test covers end to end:
  * identical inputs give identical outputs (card, receipts and run JSON; only the runner's own
    random run_id differs), so any agent running the same inputs gets the same card;
  * a neutral-site bowl gets no home-field edge, while the same game at a home venue does, and
    the projected total is the same either way;
  * a bowl Over lean is withheld as BIAS_SUSPECT_431 and never ranked, while other bowl rows are
    not withheld by that rule.
Fake teams and fake prices: this is not predictive validation.
"""
import contextlib
import copy
import datetime as dt
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

CFB = Path(__file__).resolve().parents[2] / "models" / "cfb"
sys.path.insert(0, str(CFB))
import cfb_run_it as R  # noqa: E402  unchanged runner
import test_cfb_run_it as TR  # noqa: E402  existing synthetic fixture

NOW = "2026-12-18T15:00:00+00:00"


def bowl_fixture(neutral=True):
    fx = TR.fixture()
    for g in fx["games"][:2]:
        g.update(seasonType="postseason", week=16, cfbd_week=1, neutralSite=neutral)
    fx["games"][0]["startDate"] = "2026-12-19T20:30:00Z"
    fx["games"][1]["startDate"] = "2026-12-19T16:00:00Z"
    return fx


INTAKE = {"captured": "fixture", "injuries": [], "lines": [dict(TR.INTAKE["lines"][0])], "props": []}


def run(fx, intake=INTAKE):
    return R.run(intake, copy.deepcopy(fx), dt.datetime.fromisoformat(NOW), lambda *_: fx["_weather"])


def strip_run_id(o):
    if isinstance(o, dict):
        return {k: strip_run_id(v) for k, v in o.items() if k != "run_id"}
    if isinstance(o, list):
        return [strip_run_id(v) for v in o]
    return o


class IdenticalInputsIdenticalCard(unittest.TestCase):
    def test_two_runs_on_the_same_bowl_inputs_match(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "i.json").write_text(json.dumps(INTAKE))
            (d / "fx.json").write_text(json.dumps(bowl_fixture()))
            for out in ("a", "b"):
                with contextlib.redirect_stdout(io.StringIO()):
                    rc = R.main([str(d / "i.json"), "--season", "2026", "--out", str(d / out),
                                 "--fixture", str(d / "fx.json"), "--now", NOW])
                self.assertEqual(rc, 0)
            for name in ("cfb_card.md", "receipts.json"):
                self.assertEqual((d / "a" / name).read_bytes(), (d / "b" / name).read_bytes(), name)
            a, b = (json.loads((d / o / "cfb_run_it.json").read_text()) for o in ("a", "b"))
            self.assertEqual(strip_run_id(a), strip_run_id(b))
            self.assertIn("UCLA @ Michigan", (d / "a" / "cfb_card.md").read_text())   # the bowl was projected


class NeutralSiteBowl(unittest.TestCase):
    def test_neutral_bowl_has_no_home_edge_and_the_same_total(self):
        _, neutral, _, _ = run(bowl_fixture(neutral=True))
        _, home, _, _ = run(bowl_fixture(neutral=False))
        n, h = neutral[0], home[0]
        self.assertEqual(n["game"]["id"], h["game"]["id"])
        self.assertEqual(n["hfa"], 0.0)
        self.assertGreater(h["hfa"], 0.0)
        self.assertAlmostEqual(n["total"], h["total"])
        self.assertLess(n["margin"], h["margin"])     # home team loses its venue edge

    def test_missing_neutral_flag_is_withheld_not_guessed(self):
        fx = bowl_fixture()
        del fx["games"][0]["neutralSite"]
        _, projs, withheld, _ = run(fx)
        self.assertEqual(projs, [])
        self.assertTrue(any("neutral" in why.lower() for _, why in withheld))


class BowlOverLeans(unittest.TestCase):
    def test_bowl_over_leans_are_withheld_and_never_ranked(self):
        intake = copy.deepcopy(INTAKE)
        intake["lines"][0]["overUnder"] = 20.5          # far below the projection: an Over lean
        card, projs, withheld, _ = run(bowl_fixture(), intake)
        self.assertGreater(projs[0]["total"], 20.5)
        self.assertFalse(any(r["direction"] == "over" and r["market"] == "Total" for r in card))
        self.assertTrue(any("BIAS_SUSPECT_431" in why for _, why in withheld))

    def test_the_same_lean_in_a_regular_season_game_is_not_withheld_by_that_rule(self):
        fx = bowl_fixture()
        for g in fx["games"][:2]:
            g["seasonType"] = "regular"
        intake = copy.deepcopy(INTAKE)
        intake["lines"][0]["overUnder"] = 20.5
        _, _, withheld, _ = run(fx, intake)
        self.assertFalse(any("BIAS_SUSPECT_431" in why for _, why in withheld))


if __name__ == "__main__":
    unittest.main()
