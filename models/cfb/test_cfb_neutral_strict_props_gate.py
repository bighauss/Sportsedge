"""#671 HOLD: raw project_prop means are 8-17% low (Grok, #57), so the strict card must not
price CFB props until a train-period location calibration exists. Fail closed: NO_MODEL."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cfb_neutral_strict as S
from test_cfb_neutral_strict import _row, _game
from test_cfb_neutral_strict_props_market_blind import U, _prop


class StrictCardPropsGate(unittest.TestCase):
    def _run(self):
        with tempfile.TemporaryDirectory() as d:
            data = {"advanced": [_row("Home U"), _row("Away U")],
                    "games": [_game(id=1, neutralSite=False)],
                    "usage": [dict(U)], "props": [_prop(-110, -110, line=50.5)]}
            paths = {}
            for name, v in data.items():
                p = os.path.join(d, name + ".json")
                with open(p, "w") as f:
                    json.dump(v, f)
                paths[name] = p
            return S.run_card_strict(paths, os.path.join(d, "out"))

    def test_no_prop_rows_on_card(self):
        card, projs, withheld = self._run()
        self.assertEqual([p["game"]["id"] for p in projs], [1])
        self.assertFalse([r for r in card if str(r.get("market", "")).startswith("Prop")])

    def test_props_withheld_with_reason(self):
        card, projs, withheld = self._run()
        self.assertIn((1, S.PROPS_WITHHELD_REASON), withheld)
        self.assertTrue(S.PROPS_WITHHELD_REASON.startswith("PROPS_NO_MODEL"))


if __name__ == "__main__":
    unittest.main()
