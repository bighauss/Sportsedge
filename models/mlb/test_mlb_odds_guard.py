"""Tests for versioned MLB odds-guard wrapper (frozen sportsedge_mlb_model.py untouched). PAPER / 0u."""
from __future__ import annotations

import itertools
import json
import unittest

from models.mlb import mlb_odds_guard as G
from models.mlb import sportsedge_mlb_model as M


def _row(gid="G1", market="RL", book="DK", selection="home", line="-1.5", price=-110):
    return {
        "game_id": gid,
        "market": market,
        "book": book,
        "selection": selection,
        "line": line,
        "price": price,
    }


class TestMlbOddsGuard(unittest.TestCase):
    def test_blank_or_missing_book_fails_closed(self):
        rows = [
            _row(market="ML", book="", selection="home", line="", price=-120),
            _row(market="ML", book="", selection="away", line="", price=100),
            _row(market="ML", book="   ", selection="home", line="", price=-120),
            _row(market="ML", book=None, selection="away", line="", price=100),
        ]
        res = G.audit_pair_game_odds(rows, "G1")
        self.assertEqual(res["pairs"], {})
        self.assertEqual(len(res["rejected"]), 4)
        self.assertTrue(all(r["reason"] == "BLANK_BOOK" for r in res["rejected"]))

    def test_missing_line_on_line_bearing_markets_fails_closed(self):
        for mkt, s1, s2 in (
            ("RL", "home", "away"),
            ("TOTAL", "over", "under"),
            ("TT_AWAY", "over", "under"),
            ("TT_HOME", "over", "under"),
            ("F5_TOTAL", "over", "under"),
        ):
            rows = [
                _row(market=mkt, book="DK", selection=s1, line="", price=-110),
                _row(market=mkt, book="DK", selection=s2, line=None, price=-110),
            ]
            res = G.audit_pair_game_odds(rows, "G1")
            self.assertEqual(res["pairs"], {}, f"Expected empty pairs for {mkt}")
            self.assertEqual(len(res["rejected"]), 2)
            self.assertTrue(all(r["reason"] == "MISSING_OR_INVALID_LINE" for r in res["rejected"]))

    def test_alt_rl_opposite_sign_pairs_disambiguated(self):
        rows = [
            _row(market="RL", book="DK", selection="home", line="-1.5", price=140),
            _row(market="RL", book="DK", selection="away", line="1.5", price=-165),
            _row(market="RL", book="DK", selection="home", line="1.5", price=-180),
            _row(market="RL", book="DK", selection="away", line="-1.5", price=150),
        ]
        # Confirm frozen pairer alone drops both due to abs(line) collision
        self.assertEqual(M._pair_game_odds(rows, "G1"), {})
        # Wrapper disambiguates both signed RL pairs cleanly
        pairs = G.safe_pair_game_odds(rows, "G1")
        self.assertEqual(sorted(pairs.keys()), [("RL", -1.5, "DK"), ("RL", 1.5, "DK")])
        self.assertEqual([r["selection"] for r in pairs[("RL", -1.5, "DK")]], ["away", "home"])
        self.assertEqual([r["price"] for r in pairs[("RL", -1.5, "DK")]], [-165, 140])
        self.assertEqual([r["price"] for r in pairs[("RL", 1.5, "DK")]], [150, -180])

    def test_permutation_determinism(self):
        base = [
            _row(market="TOTAL", book="FD", selection="under", line="8.5", price=-105),
            _row(market="ML", book="DK", selection="home", line="", price=-135),
            _row(market="TOTAL", book="FD", selection="over", line="8.5", price=-115),
            _row(market="ML", book="DK", selection="away", line="", price=115),
            _row(market="RL", book="DK", selection="home", line="-1.5", price=140),
            _row(market="RL", book="DK", selection="away", line="1.5", price=-165),
        ]
        expected = json.dumps(
            [(list(k), v) for k, v in G.safe_pair_game_odds(base, "G1").items()],
            sort_keys=True,
        )
        # Probe multiple reversed / rotated / shuffled permutations
        perms = [
            list(reversed(base)),
            base[2:] + base[:2],
            [base[5], base[0], base[3], base[1], base[4], base[2]],
            [base[3], base[5], base[2], base[0], base[4], base[1]],
        ]
        for perm in perms:
            got = json.dumps(
                [(list(k), v) for k, v in G.safe_pair_game_odds(perm, "G1").items()],
                sort_keys=True,
            )
            self.assertEqual(got, expected)

    def test_adversarial_probes(self):
        # Cross-book pair rejected
        cross = [
            _row(market="ML", book="DK", selection="home", line="", price=-110),
            _row(market="ML", book="FD", selection="away", line="", price=-110),
        ]
        self.assertEqual(G.safe_pair_game_odds(cross, "G1"), {})
        # Duplicate selection in same bucket rejected
        dup = [
            _row(market="ML", book="DK", selection="home", line="", price=-110),
            _row(market="ML", book="DK", selection="home", line="", price=-115),
            _row(market="ML", book="DK", selection="away", line="", price=100),
        ]
        res_dup = G.audit_pair_game_odds(dup, "G1")
        self.assertEqual(res_dup["pairs"], {})
        self.assertTrue(any(r["reason"] == "INCOMPLETE_OR_AMBIGUOUS_PAIR" for r in res_dup["rejected"]))
        # Boolean / NaN / sub-100 prices rejected
        bad_prices = [
            _row(market="ML", book="DK", selection="home", line="", price=True),
            _row(market="ML", book="DK", selection="away", line="", price=float("nan")),
            _row(market="ML", book="DK", selection="home", line="", price=95),
            _row(market="ML", book="DK", selection="away", line="", price=-110.5),
        ]
        res_bad = G.audit_pair_game_odds(bad_prices, "G1")
        self.assertEqual(res_bad["pairs"], {})
        self.assertTrue(all(r["reason"] == "INVALID_PRICE" for r in res_bad["rejected"]))
        # Non-finite line rejected
        bad_line = [
            _row(market="TOTAL", book="DK", selection="over", line="nan", price=-110),
            _row(market="TOTAL", book="DK", selection="under", line="inf", price=-110),
        ]
        res_line = G.audit_pair_game_odds(bad_line, "G1")
        self.assertEqual(res_line["pairs"], {})
        self.assertTrue(all(r["reason"] == "MISSING_OR_INVALID_LINE" for r in res_line["rejected"]))


if __name__ == "__main__":
    unittest.main()
