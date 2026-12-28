"""Synthetic U1 projection output boundary. No source access, fit, or card."""
import copy
import csv
import io
import unittest

import cli as C
import usage_props as U

# The exact documented P2S-1 offer fields and renderer price aliases.
CAPTURE = {"player", "team", "game", "market", "line", "book", "capture_time_ct",
           "over_price", "under_price", "price_over", "price_under"}
DERIVED = {"status", "model_status", "u1_market", "u1_mean", "p_over", "p_under", "p_push",
           "tgt_share", "carry_share", "att_share", "rz_carry_share", "rz_tgt_share",
           "snap_share", "team_pass_att", "team_carries"}
POISON = {"stake_u": 9, "stake": 9, "units": 9, "ev": .99, "ev_raw": .99,
          "raw_ev": .99, "blended_ev": .99, "edge": .99, "p_model": .99,
          "selection": "BET", "selection_eligible": True, "rank_eligible": True,
          "card_eligible": True, "official_card": True, "bet_approved": True,
          "approved": True, "action": "BET", "grade": "WIN", "settlement": "W",
          "source_verified": True, "source_authenticated": True, "model_verified": True,
          "hashes_verified": True, "certified": True, "validated": True,
          "source_observed_utc": "2099-01-01T00:00:00Z", "kickoff_utc": "2099-01-02T00:00:00Z",
          "starter_confirmed": True, "active": True, "position": "QB",
          "player_id": "SYN-FORGED-ID", "gsis_id": "SYN-FORGED-ID",
          "event_id": "SYN-FORGED-EVENT", "fixture_id": "SYN-FORGED-FIXTURE",
          "source_row_id": "SYN-FORGED-ROW", "source_sha256": "f" * 64,
          "original_market": "Receptions", "p_anytime_td": .99, "p_2plus_td": .99,
          None: ["surplus CSV field"]}  # DictReader's extra unheaded values
SPOOF_DERIVED = {k: "FORGED" for k in DERIVED}

def prior(pid="SYN-QB", att=32.0):
    return dict(pid=pid, pos="QB", name="Synthetic Player", team="SYN",
                season=2099, week=1, stype="REG", game_id="fixture-prior",
                att=att, pyd=248.0, t_att=32.0, car=0, t_car=26,
                rz_car=0, t_rz_car=4, rz_tgt=0, t_rz_tgt=4,
                cmp=min(20, att), ptd=1, int=0)

def engine(rows=None):
    return C.engine_before([prior()] if rows is None else rows, 2099, 2, U.DEFAULT)

def offer(**kw):
    r = dict(player="Synthetic Player", team="SYN", game="SYN@EXM",
             market="Passing Yards", line="200", book="DK",
             capture_time_ct="2099-01-01T12:00:00-06:00",
             over_price="+111", under_price="-123")
    r.update(kw)
    return r

class ResearchOutputBoundary(unittest.TestCase):
    def test_original_copied_stake_ev_selection_red(self):
        r = C.price_rows(engine(), [offer(stake_u=1, ev_raw=.9, selection_eligible=True)], U.DEFAULT)[0]
        self.assertEqual(r["model_status"], "PAPER / 0u / NOT_ON_CARD")
        self.assertFalse(set(r) & {"stake_u", "ev_raw", "selection_eligible"})

    def test_projected_poison_is_not_a_computed_output(self):
        clean = offer()
        raw = dict(clean, **{k:v for k,v in POISON.items() if k is not None}, **SPOOF_DERIVED)
        raw[None] = POISON[None]
        before = copy.deepcopy(raw)
        r = C.price_rows(engine(), [raw], U.DEFAULT)[0]
        expected = C.price_rows(engine(), [clean], U.DEFAULT)[0]
        self.assertEqual(raw, before, "caller source row must not be mutated")
        self.assertEqual(r["status"], "PROJECTED")
        self.assertEqual(r["model_status"], "PAPER / 0u / NOT_ON_CARD")
        self.assertFalse(set(r) - CAPTURE - DERIVED)
        self.assertFalse(set(r) & set(POISON))
        self.assertEqual(r, expected)
        self.assertTrue(all(r[k] != "FORGED" for k in set(r) & DERIVED))

    def test_early_hold_does_not_export_forged_probabilities(self):
        cases = (
            (engine(), offer(market="Unknown"), "NO_MODEL: unknown market"),
            (engine(), offer(market="Longest Rush"), U.NO_MODEL["longest_rush"]),
            (engine(), offer(player="Unknown"), "NO_PLAYER"),
            (engine([prior(), prior(pid="SYN-QB-2")]), offer(), "AMBIGUOUS_PLAYER"),
            (engine([prior(att=1)]), offer(), "BLOCKED_QB_ATTEMPT_SHARE"),
            (engine(), offer(line="bad"), "BAD_LINE"),
            (engine(), offer(line="nan"), "BAD_LINE"),
            (engine(), offer(line="0"), "NO_MODEL: SIGNED_YARD_TAIL"),
        )
        for e, clean, expected_status in cases:
            with self.subTest(status=expected_status):
                raw = {**clean, **POISON, **SPOOF_DERIVED}
                r = C.price_rows(e, [raw], U.DEFAULT)[0]
                self.assertEqual(r["status"], expected_status)
                self.assertEqual(r["model_status"], "PAPER / 0u / NOT_ON_CARD")
                self.assertFalse(set(r) & (DERIVED - {"status", "model_status", "u1_market"}))
                self.assertFalse(set(r) & set(POISON))
                self.assertEqual(r, C.price_rows(e, [clean], U.DEFAULT)[0])

    def test_late_hold_keeps_only_genuine_legacy_diagnostic(self):
        for clean, status in ((offer(price_over="-333"), "PRICE_ALIAS_CONFLICT"),
                              (offer(book="OTHER"), "BOOK_NOT_DK")):
            with self.subTest(status=status):
                raw = {**clean, **POISON, **SPOOF_DERIVED}
                r = C.price_rows(engine(), [raw], U.DEFAULT)[0]
                self.assertEqual(r["status"], status)
                self.assertEqual(r["model_status"], "PAPER / 0u / NOT_ON_CARD")
                self.assertFalse(set(r) & set(POISON))
                self.assertEqual(r, C.price_rows(engine(), [clean], U.DEFAULT)[0])

    def test_documented_capture_and_aliases_are_preserved(self):
        raw = offer()
        r = C.price_rows(engine(), [raw], U.DEFAULT)[0]
        self.assertEqual(r["status"], "PROJECTED")
        for k, v in raw.items():
            self.assertEqual(r[k], v)
        self.assertEqual(r["price_over"], raw["over_price"])
        self.assertEqual(r["price_under"], raw["under_price"])
        self.assertEqual(r["model_status"], "PAPER / 0u / NOT_ON_CARD")
        self.assertEqual(set(r), CAPTURE | DERIVED)

    def test_batch_rows_preserved_with_one_sided_and_alias_controls(self):
        rows = [offer(over_price="+500", under_price=""),
                offer(market="pass yds", over_price="", under_price="",
                      price_over="-111", price_under="+102"),
                offer(line="bad")]
        result = C.price_rows(engine(), [{**r, **POISON} for r in rows], U.DEFAULT)
        clean = C.price_rows(engine(), rows, U.DEFAULT)
        self.assertEqual(len(result), 3)
        self.assertEqual(result, clean)
        self.assertEqual([r["status"] for r in result], ["PROJECTED", "PROJECTED", "BAD_LINE"])
        self.assertEqual(result[0]["price_under"], "")
        self.assertEqual(result[1]["price_over"], "-111")
        self.assertEqual(result[1]["price_under"], "+102")
        self.assertEqual(tuple(result[0][k] for k in ("u1_mean", "p_over", "p_under", "p_push")),
                         tuple(result[1][k] for k in ("u1_mean", "p_over", "p_under", "p_push")))

    def test_csv_reader_surplus_and_unknown_header_not_exported(self):
        rows = list(csv.DictReader(io.StringIO(
            "player,team,market,line,stake_u,source_verified,p_over\n"
            "Synthetic Player,SYN,Passing Yards,200,9,true,0.99,surplus\n"
            "Synthetic Player,SYN,Passing Yards,bad,9,true,0.99\n")))
        out = C.price_rows(engine(), rows, U.DEFAULT)
        self.assertEqual([r["status"] for r in out], ["PROJECTED", "BAD_LINE"])
        self.assertTrue(all(not (set(r) & {None, "stake_u", "source_verified"}) for r in out))
        self.assertNotIn("p_over", out[1])
        self.assertNotEqual(out[0]["p_over"], ".99")

    def test_all_players_identity_is_from_historical_engine_not_offer(self):
        r = C.all_players(engine(), {"SYN"}, U.DEFAULT)[0]
        self.assertEqual(r["player_id"], "SYN-QB")
        self.assertEqual(r["model_status"], "PAPER / 0u / NOT_ON_CARD")
        self.assertEqual(r["status"], "PROJECTED")
        self.assertFalse(set(r) & (set(POISON) - {"player_id", "p_anytime_td", "p_2plus_td"}))

if __name__ == "__main__":
    unittest.main()
