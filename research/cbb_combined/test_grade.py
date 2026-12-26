"""grade.py must settle moneyline rows (line None) next to lined rows. PAPER / 0u."""
import json, os, subprocess, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))


class GradeMoneylineNoLine(unittest.TestCase):
    def test_moneyline_with_null_line_and_spread(self):
        d = tempfile.mkdtemp()
        sh = dict(meta={}, rows=[dict(game_id="1", market="moneyline", line=None, side="home"),
                                 dict(game_id="1", market="spread", line=-3.5, side="home"),
                                 dict(game_id="1", market="total", line=140.5, side="over")])
        fin = [dict(id=1, status="final", homePoints=80, awayPoints=70)]
        json.dump(sh, open(f"{d}/s.json", "w")); json.dump(fin, open(f"{d}/f.json", "w"))
        r = subprocess.run([sys.executable, f"{HERE}/grade.py", f"{d}/s.json", f"{d}/f.json", f"{d}/g.json"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        g = json.load(open(f"{d}/g.json"))
        self.assertEqual([x["y"] for x in g["rows"]], [1, 1, 1])
        self.assertEqual(g["census"], {"graded": 3, "push": 0, "no_final": 0})


if __name__ == "__main__":
    unittest.main()
