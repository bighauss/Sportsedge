"""GROK-PROJ-D15: prospective.grade() must look up finals on the US/Eastern scoreboard date.

ESPN's scoreboard `dates=` is an Eastern date. A 22:30 ET tip has a tip_utc on the next UTC day. The old grader
queried only the UTC date, so a final game was reported as ungraded. Confirmed live on 2026-12-03 for event
401921879 (tip 2026-12-03T03:30Z, final on the 20261202 scoreboard): grade() returned n_graded=0.
Offline test: ESPN is faked."""
import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import prospective as P


def _sb(events):
    return {"events": [{"id": i, "competitions": [{"status": {"type": {"completed": True}},
            "competitors": [{"homeAway": "home", "score": str(h)}, {"homeAway": "away", "score": str(a)}]}]}
            for i, h, a in events]}


class GradeEtDate(unittest.TestCase):
    def test_late_tip_graded_from_eastern_scoreboard(self):
        calls = []

        def fake_get(u):
            calls.append(u)
            return _sb([("1", 70, 60)]) if "dates=20261202" in u else {"events": []}
        rec = dict(id="1", tip_utc="2026-12-03T03:30Z", model_margin_home=5.0, model_total=130.0, p_home_win=0.6,
                   dk_at_capture=None)
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "c.jsonl"); open(f, "w").write(json.dumps(rec) + "\n")
            out = os.path.join(d, "g.json")
            orig = P.get
            P.get = fake_get
            try:
                P.grade([f], out)
            finally:
                P.get = orig
            res = json.load(open(out))
        self.assertEqual(res["n_graded"], 1, calls)


if __name__ == "__main__":
    unittest.main()
