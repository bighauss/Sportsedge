"""CBB-H1 challenger (TEST_PLAN.md). PAPER / 0u.

Synthetic fixtures only: they test arithmetic, time ordering (no game may use itself, a same-day
game or a later game) and the screen's verdict rule, never an edge.
"""
import importlib.util, os, random, sys, unittest
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import h1 as H  # noqa: E402

_spec = importlib.util.spec_from_file_location("cbb_hca_h1_screen", os.path.join(HERE, "screen.py"))
S = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(S)

ANCHOR = date(2025, 11, 24)


def season(n_teams=40, days=90, hca=3.5, buy=True, seed=7):
    """Synthetic season: true team strength (pts/100), home edge `hca` points, early buy games
    (strong team at home vs weak) when `buy`."""
    rnd = random.Random(seed)
    s = {t: rnd.gauss(0, 8) for t in range(n_teams)}
    ranked = sorted(s, key=s.get)
    start, out, gid = date(2025, 11, 3), [], 0
    for k in range(days):
        day = (start + timedelta(days=k)).isoformat()
        teams = list(s); rnd.shuffle(teams)
        for i in range(0, n_teams - 1, 2):
            h, a = teams[i], teams[i + 1]
            if buy and k < 30 and i < n_teams // 2:
                h, a = ranked[-1 - (i // 2) % 10], ranked[(i // 2) % 10]
            if h == a:
                continue
            neutral = rnd.random() < 0.1
            poss = rnd.uniform(64, 74)
            m = (s[h] - s[a]) * poss / 100 + (0 if neutral else hca) + rnd.gauss(0, 10)
            tot = 140 + rnd.gauss(0, 12)
            hp, ap = int(round((tot + m) / 2)), int(round((tot - m) / 2))
            gid += 1
            exp = (s[h] - s[a]) * 0.69 + (0 if neutral else hca)
            spread = -round(2 * (exp + rnd.gauss(0, 1))) / 2
            out.append({"id": gid, "tip": day + "T23:00:00Z", "day": day, "h": h, "a": a, "hp": hp, "ap": ap,
                        "poss": poss, "neutral": neutral, "dk": (spread, 140.5)})
    return out


class Snapshot(unittest.TestCase):
    def test_grid(self):
        self.assertEqual(H.snapshot_day("2025-11-24", ANCHOR), ANCHOR)
        self.assertEqual(H.snapshot_day("2025-11-27", ANCHOR), ANCHOR)
        self.assertEqual(H.snapshot_day("2025-11-28", ANCHOR), date(2025, 11, 28))
        self.assertEqual(H.snapshot_day("2025-11-23", ANCHOR), date(2025, 11, 20))   # before anchor
        self.assertEqual(H.snapshot_day(date(2025, 11, 3), ANCHOR), date(2025, 10, 31))


class TimeOrdering(unittest.TestCase):
    def setUp(self):
        self.g = season()

    def test_fit_never_sees_own_same_day_or_later_game(self):
        def fit(train):
            return S.fit_venue_blind(train), max(x["day"] for x in train), {x["id"] for x in train}

        checked = []

        def nm(model, g, poss):
            m, maxday, ids = model
            self.assertLess(maxday, g["day"])
            self.assertNotIn(g["id"], ids)
            checked.append(g["id"])
            return S.neutral_margin(m, g, poss)
        res = H.oos_residuals(self.g, fit, nm, anchor=ANCHOR)
        self.assertGreater(len(res), 500)
        self.assertEqual(len(checked), len(res))
        for r in res:
            self.assertLessEqual(r["snapshot"], r["day"])

    def test_tampering_own_and_later_games_leaves_residual_unchanged(self):
        base = {r["id"]: r["r"] for r in H.oos_residuals(self.g, S.fit_venue_blind, S.neutral_margin, anchor=ANCHOR)}
        target = next(r for r in sorted(base) if r > 600)
        tg = next(x for x in self.g if x["id"] == target)
        tampered = []
        for x in self.g:
            y = dict(x)
            if x["day"] >= tg["day"] and x["id"] != target:      # same-day and later games: wild scores
                y["hp"], y["ap"] = x["hp"] + 60, max(0, x["ap"] - 40)
            tampered.append(y)
        res2 = {r["id"]: r["r"] for r in H.oos_residuals(tampered, S.fit_venue_blind, S.neutral_margin, anchor=ANCHOR)}
        self.assertAlmostEqual(base[target], res2[target], places=9)
        # the game's own score moves only its own residual, one for one
        own = [dict(x, hp=x["hp"] + 10) if x["id"] == target else x for x in self.g]
        res3 = {r["id"]: r["r"] for r in H.oos_residuals(own, S.fit_venue_blind, S.neutral_margin, anchor=ANCHOR)}
        self.assertAlmostEqual(res3[target] - base[target], 10.0, places=9)
        snap = H.snapshot_day(tg["day"], ANCHOR)
        day_of = {x["id"]: x["day"] for x in self.g}
        for i in base:
            if i != target and H.snapshot_day(day_of[i], ANCHOR) <= snap:
                self.assertAlmostEqual(base[i], res3[i], places=9)

    def test_hca_at_freeze_ignores_games_on_or_after_freeze(self):
        F = date(2025, 12, 20)
        res = H.oos_residuals(self.g, S.fit_venue_blind, S.neutral_margin, anchor=ANCHOR)
        h = H.hca_h1(res, F)
        later = [dict(x, hp=x["hp"] + 50) if x["day"] >= F.isoformat() else x for x in self.g]
        h2 = H.hca_h1(H.oos_residuals(later, S.fit_venue_blind, S.neutral_margin, anchor=ANCHOR), F)
        self.assertAlmostEqual(h, h2, places=9)

    def test_neutral_excluded_and_thin_is_none(self):
        res = H.oos_residuals(self.g, S.fit_venue_blind, S.neutral_margin, anchor=ANCHOR)
        neutral = {x["id"] for x in self.g if x["neutral"]}
        self.assertFalse(neutral & {r["id"] for r in res})
        self.assertIsNone(H.hca_h1(res[:49], "2026-06-01"))
        self.assertIsNotNone(H.hca_h1(res[:50], "2026-06-01"))
        self.assertIsNone(H.hca_h1(res, res[0]["day"]))            # nothing strictly before day 1

    def test_unflagged_neutral_never_counts(self):
        g = [dict(x, neutral=None) for x in self.g]
        self.assertEqual(H.oos_residuals(g, S.fit_venue_blind, S.neutral_margin, anchor=ANCHOR), [])


class Screen(unittest.TestCase):
    def test_arms_differ_only_by_hca_and_split_is_by_day(self):
        g = season(hca=3.5, buy=True)
        hs = date(2025, 12, 20)
        mls = {x["id"]: (-150, 130) for x in g if x["id"] % 3 == 0}
        fit, hold, hcas, thin, n = S.run(g, ANCHOR, hs, date.fromisoformat(g[-1]["day"]), mls)
        self.assertTrue(fit and hold)
        self.assertTrue(all(r["g"]["day"] < hs.isoformat() for r in fit))
        self.assertTrue(all(r["g"]["day"] >= hs.isoformat() for r in hold))
        by_freeze = {h["freeze"]: h for h in hcas}
        for r in fit + hold:
            if r["g"]["neutral"]:
                self.assertEqual(r["h1"], r["base"])
            else:
                f = H.snapshot_day(r["g"]["day"], ANCHOR).isoformat()
                self.assertAlmostEqual(r["h1"] - r["base"], by_freeze[f]["h1"] - by_freeze[f]["base"], places=9)
        rd = S.reads(hold)
        self.assertEqual(rd["n_non_neutral"], sum(1 for r in hold if not r["g"]["neutral"]))
        self.assertGreater(rd["moneyline"]["n"], 0)
        self.assertEqual(rd["cover"]["dk_logloss"], 0.6931)
        self.assertEqual(S.verdict(rd), S.verdict({"h1": rd["h1"], "base": rd["base"]}))

    def test_verdict_rule_boundaries(self):
        mk = lambda hb, hm, bm: {"h1": {"home_margin_bias": hb, "margin_mae": hm}, "base": {"home_margin_bias": -3.0, "margin_mae": bm}}
        self.assertEqual(S.verdict(mk(0.5, 9.0, 9.0)), "SURVIVES_TO_FORWARD_WINDOW")
        self.assertEqual(S.verdict(mk(-0.5, 8.9, 9.0)), "SURVIVES_TO_FORWARD_WINDOW")
        self.assertEqual(S.verdict(mk(0.51, 8.0, 9.0)), "KILLED")
        self.assertEqual(S.verdict(mk(0.0, 9.01, 9.0)), "KILLED")

    def test_implied_odds(self):
        self.assertAlmostEqual(S.implied(-110), 110 / 210)
        self.assertAlmostEqual(S.implied(150), 0.4)
        with self.assertRaises(ValueError):
            S.implied(-99)


if __name__ == "__main__":
    unittest.main()
