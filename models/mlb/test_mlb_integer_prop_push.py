"""Integer-line props must separate the push mass (synthetic sample inputs; PAPER / 0u)."""
import copy, sys, tempfile, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sportsedge_mlb_model as m

SAMPLE = HERE / "sample_inputs"


class IntegerLinePush(unittest.TestCase):
    def rows_for(self, line):
        inp = m.load_inputs(SAMPLE)
        po = copy.deepcopy(inp["prop_odds"][0]); po["line"] = line
        inp["prop_odds"] = [po]
        rows, _ = m.run_card(inp, out_dir=tempfile.mkdtemp(), min_ev=-10)
        return [r for r in rows if r.get("type") == "prop"]

    def test_whole_line_push_is_not_counted_as_an_under_win(self):
        rows = self.rows_for("6")   # the card keeps the ranked side(s) only
        self.assertTrue(rows)
        for r in rows:
            self.assertGreater(r["p_push"], 0)
            self.assertLess(r["model_p"] + r["p_push"], 1)
            loss = 1 - r["model_p"] - r["p_push"]
            self.assertAlmostEqual(r["ev_raw"], r["model_p"] * (r["dec"] - 1) - loss, places=12)

    def test_half_line_has_no_push(self):
        rows = self.rows_for("5.5")
        self.assertTrue(rows and all(r["p_push"] == 0 for r in rows))


if __name__ == "__main__":
    unittest.main()
