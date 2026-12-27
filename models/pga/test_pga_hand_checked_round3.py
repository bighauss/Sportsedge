"""Hand-worked golf numbers and exact guard edges. Each case failed to notice a deliberate break of its module
before it was written (mutation round 3). Synthetic data only; the frozen simulator is tested, not changed."""
import hashlib, json, math, os, sys
from datetime import datetime, timedelta, timezone

import pytest

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import datagolf_receipt_guard as RG
import forward_eval as FE
import live_odds_capture as LC
import market_preflight as MP
import odds_provider_adapter as OA
import snapshot_gate as SG
import tournament_sim as TS
from test_datagolf_receipt_guard import receipt
from test_forward_eval import row as frow
from test_live_odds_capture import NOW, opener
from test_market_preflight import row as mrow
from test_odds_provider_adapter import data, run as parse
from test_snapshot_gate import RAW, SG as STATS, field, snap


# -- forward evaluation: the score a golf model would be judged by ------------------------------------
def test_scores_worked_by_hand():
    rows = [frow(player_id="a", probability=0.8, outcome=1), frow(player_id="b", probability=0.5, outcome=0),
            frow(player_id="c", probability=0.1, outcome=0), frow(event_id="e2", probability=0.25, outcome=1)]
    m = FE.evaluate(rows)["metrics"]["make_cut"]
    assert (m["n"], m["events"]) == (4, 2)
    assert m["brier"] == pytest.approx((0.04 + 0.25 + 0.01 + 0.5625) / 4)
    assert m["log_loss"] == pytest.approx(-(math.log(0.8) + math.log(0.5) + math.log(0.9) + math.log(0.25)) / 4)
    assert (m["mean_predicted"], m["observed"]) == (pytest.approx(0.4125), 0.5)


def test_certain_and_wrong_is_finite_and_very_expensive():
    for p, y in ((0, 1), (1, 0)):
        assert FE.evaluate([frow(probability=p, outcome=y)])["metrics"]["make_cut"]["log_loss"] == pytest.approx(-math.log(1e-12))
        assert FE.evaluate([frow(probability=p, outcome=1 - y)])["metrics"]["make_cut"]["log_loss"] == pytest.approx(0, abs=1e-9)


def test_small_sample_flag_ends_at_30_events():
    flag = lambda n: FE.evaluate([frow(event_id=f"e{i}") for i in range(n)])["metrics"]["make_cut"]["small_sample"]  # noqa: E731
    assert (flag(29), flag(30)) == (True, False)


@pytest.mark.parametrize("bad,why", [
    (dict(asof_utc="2026-11-15T12:00:00Z"), "NOT_PREGAME"), (dict(asof_utc="2026-11-14T12:00:00"), "INVALID_CLOCK"),
    (dict(asof_utc=1), "INVALID_CLOCK"), (dict(probability=True), "INVALID_PROBABILITY"), (dict(probability=1.5), "INVALID_PROBABILITY"),
    (dict(probability=-0.1), "INVALID_PROBABILITY"), (dict(source_sha256="g" * 64), "INVALID_SOURCE_SHA256"), (dict(event_id=" "), "INVALID_EVENT"),
    (dict(market=3), "INVALID_MARKET"), (dict(player_id=3), "INVALID_PLAYER_ID"), (dict(probability=None), "MISSING_PROBABILITY")])
def test_unusable_forecast_rows_are_not_scored(bad, why):
    r = FE.evaluate([frow(**bad)])
    assert r["accepted"] == 0 and why in r["blocked"][0]["reasons"]


# -- provider odds ------------------------------------------------------------------------------------
def test_implied_probability_and_only_outrights():
    r = parse(data(4.0))["rows"][0]
    assert (r["decimal_odds"], r["implied_probability"]) == (4.0, 0.25)
    d = data()
    d[0]["bookmakers"][0]["markets"][0]["key"] = "h2h"
    assert parse(d) == {"rows": [], "blocked": [], "status": "PAPER_0U_NO_MODEL_EDGE"}
    assert len(parse(data(1.5))["rows"]) == 1


def test_provider_clock_edges():
    at = "2026-11-15T10:00:00Z"
    assert len(parse(data(updated=at))["rows"]) == 1                                         # quoted at the capture instant
    assert parse(captured_utc="2026-11-16T12:00:00Z", asof_utc="2026-11-16T12:00:00Z")["blocked"] == [{"event": "evt1", "reason": "POST_START"}]
    assert parse(data(updated="2026-11-14T10:00:00"))["blocked"][0]["reason"] == "INVALID_PROVIDER_STRUCTURE"
    assert parse(data(updated="2026-11-15T11:00:00Z"))["blocked"] == [{"event": "evt1", "reason": "QUOTE_AFTER_CAPTURE"}]


@pytest.mark.parametrize("name", [None, 3, " "])
def test_provider_row_without_a_golfer(name):
    d = data()
    d[0]["bookmakers"][0]["markets"][0]["outcomes"].insert(0, dict(name=name, price=5.0))
    r = parse(d)
    assert [x["golfer_name_unmapped"] for x in r["rows"]] == ["Golfer A"] and [x["reason"] for x in r["blocked"]] == ["MISSING_GOLFER"]


def test_provider_text_price_and_junk_event():
    r = parse([None, *data("3.5")])
    assert r["rows"] == [] and [x["reason"] for x in r["blocked"]] == ["INVALID_EVENT", "INVALID_DECIMAL_ODDS"]


def grab(sport="golf_masters_tournament_winner", **kw):
    return LC.capture(sport, **{**dict(api_key="secret", opener=opener, clock=lambda: NOW), **kw})


def test_capture_refuses_before_and_after_the_request():
    never = lambda *a, **k: pytest.fail("no request may be made")  # noqa: E731
    with pytest.raises(ValueError, match="UNSUPPORTED_GOLF_MARKET"):
        grab("golf_regular_tour", opener=never)
    for t in (0, 60.5, "9"):
        with pytest.raises(ValueError, match="INVALID_TIMEOUT"):
            grab(timeout=t, opener=never)
    for t in (0.5, 60):
        assert grab(timeout=t)["captured_utc"] == "2026-11-15T10:00:00Z"
    with pytest.raises(ValueError, match="ODDS_API_KEY_REQUIRED"):
        grab(api_key=7, opener=never)
    for clock in (NOW.replace(tzinfo=None), NOW.astimezone(timezone(timedelta(hours=-6)))):
        with pytest.raises(ValueError, match="UTC_CLOCK_REQUIRED"):
            grab(clock=lambda: clock)


def test_capture_size_limit():
    class Reply:
        def __init__(self, n): self.raw, self.asked = b"[" + b" " * (n - 2) + b"]", None
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self, n): self.asked = n; return self.raw[:n]
    ok, big = Reply(8_000_000), Reply(8_000_001)
    assert grab(opener=lambda r, timeout: ok)["parsed"]["rows"] == [] and ok.asked == 8_000_001
    with pytest.raises(ValueError, match="RESPONSE_TOO_LARGE"):
        grab(opener=lambda r, timeout: big)


# -- market rows --------------------------------------------------------------------------------------
@pytest.mark.parametrize("odds", [100, -100, "+100", 100000, -100000, "-110"])
def test_price_edges_accepted(odds):
    assert len(MP.preflight([mrow(odds_american=odds)])["accepted"]) == 1


@pytest.mark.parametrize("odds", [0, 1, 99, -99, 100001, -100001, True, " 110", "110 ", "1e3", "١١٠", 110.0])
def test_price_edges_refused(odds):
    assert MP.preflight([mrow(odds_american=odds)])["blocked"][0]["reasons"] == ["INVALID_ODDS"]


@pytest.mark.parametrize("bad,why", [
    (dict(captured_utc="2026-11-16T12:00:00Z"), ["NOT_PRESTART"]), (dict(captured_utc="2026-11-15T12:00:00"), ["INVALID_CLOCK"]),
    (dict(captured_utc=5), ["INVALID_CLOCK"]), (dict(source_hash="g" * 64), ["INVALID_SOURCE_HASH"]), (dict(player_id=7), ["INVALID_PLAYER_ID"]),
    (dict(side="  "), ["INVALID_SIDE"]), (dict(round=None), ["MISSING_ROUND"]), (dict(round=""), ["INVALID_ROUND", "MISSING_ROUND"])])
def test_market_row_refusals(bad, why):
    assert MP.preflight([mrow(**bad)])["blocked"][0]["reasons"] == why


# -- snapshot gate ------------------------------------------------------------------------------------
def gate(raw=RAW, **kw):
    s = snap(**{**dict(source_sha256=hashlib.sha256(raw).hexdigest()), **kw})
    return SG.validate_snapshot(s, raw, provider_verified=True)


def test_snapshot_refusals_by_name():
    assert SG.validate_snapshot([], RAW, provider_verified=True) == {"status": "BLOCKED", "reasons": ["INVALID_SNAPSHOT"]}
    s = snap(); del s["event_id"]
    assert SG.validate_snapshot(s, RAW, provider_verified=True)["reasons"] == ["MISSING_EVENT_ID"]
    for kw, why in ((dict(provider=""), "MISSING_PROVIDER"), (dict(event_id=None), "MISSING_EVENT_ID"),
                    (dict(captured_utc="2026-11-16T12:00:00Z"), "POST_START_CAPTURE"), (dict(captured_utc="2026-11-15T12:00:00"), "INVALID_CLOCK"),
                    (dict(captured_utc=3), "INVALID_CLOCK"), (dict(players=field()[:1]), "FIELD_REQUIRED"), (dict(players="ab"), "FIELD_REQUIRED")):
        assert gate(**kw)["reasons"] == [why], kw
    for change, why in ((dict(player_id=" "), "PLAYER_ID_REQUIRED"), (dict(player_id=4), "PLAYER_ID_REQUIRED"), (dict(round_sd=0), "INVALID_ROUND_SD"),
                        (dict(sg_app=True), "INVALID_SG_APP"), (dict(sg_app="0.2"), "INVALID_SG_APP")):
        assert gate(players=[{**field()[0], **change}, field()[1]])["reasons"] == [why], change
    assert gate(players=[None, *field()])["reasons"] == ["INVALID_PLAYER_ROW"]


def test_snapshot_small_but_real_spread_and_rounding():
    tight = [{**p, "round_sd": 0.5} for p in field()]
    assert gate(players=tight)["status"] == "PREGAME_EVIDENCE_ONLY_UNCALIBRATED"
    for off, status in ((5e-10, "PREGAME_EVIDENCE_ONLY_UNCALIBRATED"), (2e-9, "BLOCKED")):
        assert gate(players=[{**p, "sg_ott": STATS["sg_ott"] + off} for p in field()])["status"] == status


def test_snapshot_refuses_a_number_the_source_does_not_hold():
    raw = json.dumps([{"player_id": x, **STATS, "round_sd": 2.8} for x in "ab"]).encode()
    assert gate(raw)["not_in_source"] == []
    assert gate(raw, players=[{**p, "round_sd": 2.9} for p in field()])["reasons"] == ["STATS_NOT_IN_SOURCE"]


# -- receipts -----------------------------------------------------------------------------------------
def test_receipt_edges():
    ok = lambda r, age=300, now="2026-11-15T19:01:00Z": RG.validate_receipt(  # noqa: E731
        r, decision_utc=now, event_start_utc="2026-11-15T19:20:00Z", max_age_seconds=age)["status"]
    seen, cap = "2026-11-15T18:59:00Z", "2026-11-15T19:00:00Z"
    assert ok(receipt(), 120) == ok(receipt(provider_observed_utc=cap), 60) == ok(receipt(), now=cap) == "PAPER_0U_UNAUTHENTICATED"
    assert ok(receipt(provider_observed_utc="2026-11-15T19:00:59Z", captured_utc="2026-11-15T19:01:00Z"), 1) == "PAPER_0U_UNAUTHENTICATED"
    with pytest.raises(ValueError, match="STALE_SOURCE"):
        ok(receipt(), 119)
    late = dict(provider_observed_utc=seen, captured_utc=cap)
    with pytest.raises(ValueError, match="STALE_SOURCE"):
        RG.validate_receipt(receipt(**late), decision_utc="2026-11-15T19:04:01Z", event_start_utc="2026-11-15T19:20:00Z")
    for bad, why in ((None, "RECEIPT_REQUIRED"), (receipt(raw_bytes="text"), "RAW_BYTES_REQUIRED"), (receipt(source_sha256=1), "INVALID_SHA256")):
        with pytest.raises(ValueError, match=why):
            ok(bad)


# -- the frozen simulator, on fields where the answer is known ----------------------------------------
def golfers(*sg, sd=1e-300):
    return [dict(player_id=f"g{i:02d}", source_status="PREGAME_VERIFIED", sg_ott=x, sg_app=0.0, sg_arg=0.0, sg_putt=0.0, round_sd=sd)
            for i, x in enumerate(sg)]


def play(field, **kw):
    return TS.simulate(field, **{**dict(n=1, cut_size=100), **kw})["players"]


def test_finish_places_with_no_luck():
    r = play(golfers(*range(25, 0, -1)))                             # g00 is best, g24 worst
    for name, last in (("top5", 4), ("top10", 9), ("top20", 19)):
        assert [i for i in range(25) if r[f"g{i:02d}"][name] == 1] == list(range(last + 1)), name
    assert [p for p in sorted(r) if r[p]["win_tie_fraction"]] == ["g00"]


def test_tied_winners_share_one_win():
    r = play(golfers(2, 2, 2, 1))
    assert [round(r[p]["win_tie_fraction"], 9) for p in sorted(r)] == [round(1 / 3, 9)] * 3 + [0]


def test_cut_keeps_ties_and_a_missed_cut_finishes_nowhere():
    r = play(golfers(3, 2, 2, 1), rounds=2, cut_after=1, cut_size=2)
    assert [r[p]["make_cut"] for p in sorted(r)] == [1, 1, 1, 0]
    assert [r[p]["top5"] for p in sorted(r)] == [1, 1, 1, 0]
    r = play(golfers(3, 2, 1), rounds=4, cut_after=3, cut_size=1)
    assert [r[p]["make_cut"] for p in sorted(r)] == [1, 0, 0]


@pytest.mark.parametrize("kw,why", [
    (dict(rounds=5), "ROUNDS"), (dict(rounds=0), "ROUNDS"), (dict(n=0), "SIM_COUNT"), (dict(n=200001), "SIM_COUNT"), (dict(n=1.0), "SIM_COUNT"),
    (dict(n=True), "SIM_COUNT"), (dict(seed="x"), "SEED"), (dict(course_par=float("nan")), "PAR"), (dict(course_par="72"), "PAR"),
    (dict(common_sd=-1), "COMMON_SD"), (dict(common_sd=float("inf")), "COMMON_SD"), (dict(common_sd="1"), "COMMON_SD"),
    (dict(cut_after=0), "CUT_ROUND"), (dict(cut_after=4), "CUT_ROUND"), (dict(cut_after=1.5), "CUT_ROUND"), (dict(cut_size=0), "CUT_SIZE"),
    (dict(cut_size=1.5), "CUT_SIZE")])
def test_simulator_refuses_bad_settings(kw, why):
    with pytest.raises(ValueError, match=why):
        play(golfers(2, 1), **kw)


@pytest.mark.parametrize("rounds", [1, 2, 3, 4])
def test_every_event_length_plays(rounds):
    assert play(golfers(2, 1), rounds=rounds, cut_after=None)["g00"]["win_tie_fraction"] == 1


@pytest.mark.parametrize("bad", [None, {}, dict(player_id=3), dict(player_id=" "), dict(golfers(1)[0], sg_ott=True)])
def test_simulator_refuses_bad_golfers(bad):
    with pytest.raises(ValueError):
        play([*golfers(2, 1), bad])
    with pytest.raises(ValueError, match="FIELD"):
        play(tuple(golfers(2, 1)))
