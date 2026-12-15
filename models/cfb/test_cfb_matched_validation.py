"""Synthetic full-board matching and chronology tests."""
from copy import deepcopy
from hashlib import sha256
import json
import math

import pytest

from models.cfb import cfb_matched_validation as V


def final(h,a,seen):
    return {"home":h,"away":a,"observed_utc":seen}


def archive():
    rows = [
        {"game_id":"train","kickoff_utc":"2026-08-29T17:00:00Z",
         "final":final(23,20,"2026-08-29T21:00:00Z")},
        {"game_id":"late_train","kickoff_utc":"2026-08-29T19:00:00Z",
         "final":final(99,0,"2026-09-06T03:00:00Z")},
    ]
    for n in (5,12):
        day=f"2026-09-{n:02}"
        freeze=day+"T16:00:00Z"
        pair={"market":"total","line":"55","book":"DraftKings","captured_utc":freeze,
              "price_main":-120,"price_complement":110,"selected":False}
        b=[pair,{**pair,"market":"spread","line":"-7.5","selected":True},
           {**pair,"market":"1h_total","line":"25.5"},
           {**pair,"market":"away_total","line":"23.5","price_complement":None}]
        rows.append({"game_id":day,"kickoff_utc":day+"T17:00:00Z","freeze_utc":freeze,
                     "forecast":{"home":30,"away":24,"observed_utc":freeze,"model_sha256":V.FROZEN_SHA},
                     "final":final(31,24,day+"T21:00:00Z"),
                     "board":{"complete":True,"expected_pairs":len(b),"pairs":b}})
    return {"schema":1,"holdout_utc":"2026-09-01T00:00:00Z","games":rows}


def run(doc):
    raw=json.dumps(doc).encode()
    return V.evaluate(raw,sha256(raw).hexdigest(),min_prior=1,draws=400)


def test_full_denominator_real_paired_vig_and_push():
    r=run(archive())
    assert r["coverage"]=={"attempted_pairs":8,"scored_pairs":4,"held_pairs":4,"attempted_games":2,"score_games":2}
    assert r["reason_counts"]=={"UNSUPPORTED_MARKET":2,"MALFORMED_OR_ONE_SIDED_QUOTE":2}
    assert r["markets"]["total"]["pushes"] == 2
    assert r["markets"]["total"]["models"]["draftkings"] is None
    assert r["markets"]["total"]["models"]["shared"]["push_brier"] < 1
    shared = r["markets"]["total"]["models"]["shared"]
    assert shared["game_balanced"] == {"decision_games":0,"push_games":2,
                                       "push_brier":shared["push_brier"]}
    assert r["markets"]["spread"]["models"]["draftkings"]["brier"] > 0.25
    assert r["scores"]["baseline"]["home"]["mae"] == 8


def test_late_inputs_held_and_holdout_never_trains_baseline():
    doc=archive()
    old=run(doc)
    doc["games"][0]["final"]["observed_utc"]="2026-09-06T03:00:00Z"
    r=run(doc)
    assert old["coverage"]["score_games"]==2 and r["coverage"]["score_games"]==0
    assert r["reason_counts"]=={"INSUFFICIENT_PRIOR_FINALS":8}
    doc=archive()
    doc["games"][2]["forecast"]["observed_utc"]="2026-09-05T16:00:00.000001Z"
    r=run(doc)
    assert r["reason_counts"]["FORECAST_NOT_PRE_FREEZE"]==4


def test_duplicate_normalized_line_and_incomplete_board_remain_counted():
    doc=archive(); b=doc["games"][2]["board"]
    b["pairs"].append({**b["pairs"][0],"line":55.0,"selected":True})
    b["expected_pairs"]+=1
    doc["games"][3]["board"]["complete"]=False
    r=run(doc)
    assert r["coverage"]["attempted_pairs"]==9
    assert r["reason_counts"]["DUPLICATE_MARKET_PAIR"]==2
    assert r["reason_counts"]["BOARD_NOT_COMPLETE"]==4


def test_bundle_pin_and_duplicate_event_are_not_silent():
    with pytest.raises(ValueError,match="BUNDLE_HASH_MISMATCH"):
        V.evaluate(b"{}", "0"*64)
    doc=archive();doc["games"].append(deepcopy(doc["games"][2]))
    with pytest.raises(ValueError,match="DUPLICATE_GAME_ID"):
        run(doc)


def test_historical_benchmark_not_assumed_from_postfreeze_or_invalid_odds():
    doc=archive()
    doc["games"][2]["board"]["pairs"][0]["captured_utc"]="2026-09-05T16:00:01Z"
    doc["games"][2]["board"]["pairs"][1]["price_complement"]=True
    r=run(doc)
    assert r["reason_counts"]["QUOTE_NOT_PRE_FREEZE"]==1
    assert r["reason_counts"]["MALFORMED_OR_ONE_SIDED_QUOTE"]==3


def test_negative_expected_pair_count_does_not_certify_board():
    doc = archive()
    board = doc["games"][2]["board"]
    board["pairs"] = board["pairs"][:1]
    board["expected_pairs"] = -1
    report = run(doc)
    assert report["reason_counts"]["BOARD_NOT_COMPLETE"] == 1
    assert report["coverage"] == {"attempted_pairs": 5, "scored_pairs": 2, "held_pairs": 3,
                                  "attempted_games": 2, "score_games": 2}


def test_alternate_line_depth_does_not_overweight_games_in_game_balanced_scores():
    doc = archive()
    first, second = doc["games"][2:]
    for game, lines in ((first, ("40.5", "41.5", "42.5")), (second, ("60.5",))):
        template = game["board"]["pairs"][0]
        game["board"]["pairs"] = [
            {**template, "line": line, "price_main": -300, "price_complement": 300}
            for line in lines
        ]
        game["board"]["expected_pairs"] = len(lines)
    total = run(doc)["markets"]["total"]
    dk = total["models"]["draftkings"]
    assert total["pairs"] == 4
    assert dk["brier"] == pytest.approx((3 * .25**2 + .75**2) / 4)
    assert dk["game_balanced"]["brier"] == pytest.approx((.25**2 + .75**2) / 2)
    assert dk["game_balanced"]["log_loss"] == pytest.approx(-math.log(.75 * .25) / 2)
    assert dk["game_balanced"]["decision_games"] == 2
    assert dk["game_balanced"]["push_games"] == 0
    assert "push_brier" not in dk["game_balanced"]


def test_family_coverage_reconciles_held_only_and_unknown_slots():
    doc = archive()
    board = doc["games"][3]["board"]
    board["expected_pairs"] += 1
    result = run(doc)
    family = result["family_coverage"]
    assert family["total"] == {"attempted_pairs":2,"scored_pairs":1,"held_pairs":1}
    assert family["away_total"] == {"attempted_pairs":2,"scored_pairs":0,"held_pairs":2}
    assert family["moneyline"] == {"attempted_pairs":0,"scored_pairs":0,"held_pairs":0}
    # Two unsupported periods plus the extra slot with no supplied row.
    assert family["unattributed"] == {"attempted_pairs":3,"scored_pairs":0,"held_pairs":3}
    for key in ("attempted_pairs","scored_pairs","held_pairs"):
        assert sum(counts[key] for counts in family.values()) == result["coverage"][key]


@pytest.mark.parametrize("padding", [" {}","{} ","\t{}\n","\u00a0{}"])
def test_padded_canonical_game_id_cannot_inflate_evaluation(padding):
    doc = archive()
    duplicate = deepcopy(doc["games"][2])
    duplicate["game_id"] = padding.format(duplicate["game_id"])
    doc["games"].append(duplicate)
    with pytest.raises(ValueError,match="INVALID_GAME_ID"):
        run(doc)


def test_padded_training_id_cannot_satisfy_minimum_prior_finals():
    doc = archive()
    duplicate = deepcopy(doc["games"][0])
    duplicate["game_id"] += " "
    doc["games"].insert(1,duplicate)
    raw = json.dumps(doc).encode()
    with pytest.raises(ValueError,match="INVALID_GAME_ID"):
        V.evaluate(raw,sha256(raw).hexdigest(),min_prior=2,draws=400)


def test_replay_as_of_holds_future_final_at_microsecond_precision():
    doc = archive()
    as_of = "2026-09-05T21:00:00Z"
    doc["games"][2]["final"]["observed_utc"] = as_of
    raw = json.dumps(doc).encode()
    report = V.evaluate(raw,sha256(raw).hexdigest(),min_prior=1,draws=400,as_of_utc=as_of)
    assert report["coverage"]["score_games"] == 1
    assert report["score_holds"] == {}
    assert report["future_freeze_games"] == 1
    doc["games"][2]["final"]["observed_utc"] = "2026-09-05T21:00:00.000001Z"
    raw = json.dumps(doc).encode()
    report = V.evaluate(raw,sha256(raw).hexdigest(),min_prior=1,draws=400,as_of_utc=as_of)
    assert report["coverage"]["score_games"] == 0
    assert report["score_holds"] == {"FINAL_AFTER_REPLAY_AS_OF":1}
    assert report["reason_counts"] == {"FINAL_AFTER_REPLAY_AS_OF":4}


def test_later_frozen_boards_do_not_change_earlier_coverage():
    as_of = "2026-09-05T16:00:00Z"
    doc = archive()
    future = doc["games"].pop()

    def as_at_freeze():
        raw = json.dumps(doc).encode()
        return V.evaluate(raw, sha256(raw).hexdigest(), min_prior=1, draws=400, as_of_utc=as_of)

    before = as_at_freeze()
    future["board"]["pairs"] *= 20
    future["board"]["expected_pairs"] = len(future["board"]["pairs"])
    doc["games"].append(future)
    after = as_at_freeze()
    for key in ("coverage", "family_coverage", "markets", "score_holds", "reason_counts"):
        assert before[key] == after[key]
    assert after["coverage"]["attempted_pairs"] == 4
    assert after["reason_counts"] == {"FINAL_AFTER_REPLAY_AS_OF": 4}
    assert after["future_freeze_games"] == 1
