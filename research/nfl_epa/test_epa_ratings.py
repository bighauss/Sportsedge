import unittest

import pandas as pd

import epa_ratings as E


def tg_rows():
    # A strong offense, B average, C weak; all games before 2026-10-01 except one future game
    rows = []
    for d, o, de, epa in [("2026-09-10", "A", "B", 0.3), ("2026-09-10", "B", "A", 0.0),
                          ("2026-09-17", "A", "C", 0.4), ("2026-09-17", "C", "A", -0.2),
                          ("2026-09-24", "B", "C", 0.1), ("2026-09-24", "C", "B", -0.1),
                          ("2026-10-08", "C", "A", 5.0), ("2026-10-08", "A", "C", -5.0)]:
        rows.append(dict(game_id=d + o + de, season=2026, game_date=d, posteam=o, defteam=de, epa=epa, n=60))
    return pd.DataFrame(rows)


class T(unittest.TestCase):
    def test_point_in_time_excludes_same_day_and_later(self):
        tg = tg_rows()
        O1, _, _ = E.fit_ratings(tg, 2026, "2026-10-08", 1.0, 0.0)
        O2, _, _ = E.fit_ratings(tg[tg.game_date < "2026-10-08"], 2026, "2026-10-08", 1.0, 0.0)
        self.assertEqual({k: round(v, 9) for k, v in O1.items()}, {k: round(v, 9) for k, v in O2.items()})

    def test_ordering(self):
        O, D, _ = E.fit_ratings(tg_rows(), 2026, "2026-10-01", 1.0, 0.0)
        self.assertGreater(O["A"], O["B"]); self.assertGreater(O["B"], O["C"])

    def test_no_history_is_zero(self):
        O, D, mu = E.fit_ratings(tg_rows(), 2026, "2026-09-01", 1.0, 0.0)
        self.assertEqual((O, D, mu), ({}, {}, 0.0))

    def test_neutral_drops_hfa(self):
        P = dict(hfa=2.0, b=10.0, a=40.0, c=10.0)
        F = pd.DataFrame([dict(neutral=True, xm=0.0, xt=0.0), dict(neutral=False, xm=0.0, xt=0.0)])
        m, t = E.predict(F, P)
        self.assertEqual(list(m), [0.0, 2.0]); self.assertEqual(list(t), [40.0, 40.0])


if __name__ == "__main__":
    unittest.main()
