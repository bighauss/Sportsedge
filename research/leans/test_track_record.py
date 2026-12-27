"""Synthetic histories only: made-up prices, not real DraftKings data."""
from datetime import datetime, timedelta, timezone
import pytest
import track_record as tr

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


def hist(n, placed, close, sport="NFL", fam="Spread", result="W", start=T0):
    return [dict(sport=sport, market_family=fam, placed_utc=(start + timedelta(hours=i)).isoformat(),
                 odds_placed=placed, odds_close=close(i) if callable(close) else close, result=result)
            for i in range(n)]


def line(ev, sport="NFL", fam="Spread", call="BET (paper 0.25u)"):
    return dict(sport=sport, market="Spread", market_family=fam, ev_blend=ev, call=call, odds="-110")


def test_clv_sign():
    assert tr.clv(-105, -115) > 0 and tr.clv(-115, -105) < 0 and tr.clv(-110, None) is None


def test_under_50_stays_new_and_unadjusted():
    t = tr.build_table(hist(49, -105, -125))  # strongly positive CLV, but n < 50
    r = t[("NFL", "Spread")]
    assert r["tag"] == "new" and r["factor"] == 1.0
    a = tr.adjust(line(0.04), t)
    assert a["ev_adj"] == 0.04 and a["grade"] == 90 and a["track_tag"] == "new"


def test_gate_counts_only_bets_with_a_close():
    t = tr.build_table(hist(40, -105, -120) + hist(20, -105, None))
    assert t[("NFL", "Spread")]["n"] == 60 and t[("NFL", "Spread")]["tag"] == "new"


def test_positive_clv_n60_proven_and_boosted():
    t = tr.build_table(hist(60, -105, lambda i: -115 - (i % 5)))
    r = t[("NFL", "Spread")]
    assert r["n"] == 60 and r["ci"][0] > 0 and r["tag"] == "proven"
    a = tr.adjust(line(0.04), t)
    assert a["ev_adj"] == pytest.approx(0.05) and a["grade"] == 99 and a["icon"] == "🔥"
    # the factor moves the grade only; it never turns a NO BET into a BET
    assert tr.adjust(line(0.018, call="NO BET: too close to DK"), t)["call"] == "NO BET: too close to DK"
    assert tr.adjust(line(0.05, call="NO BET: held by guard"), t)["call"] == "NO BET: held by guard"


def test_negative_clv_retired():
    t = tr.build_table(hist(60, -120, lambda i: -105 + (i % 3), result="L"))
    r = t[("NFL", "Spread")]
    assert r["ci"][1] < 0 and r["tag"] == "retired" and r["factor"] == 0.0 and r["units"] == -60
    a = tr.adjust(line(0.09), t)
    assert a["call"] == tr.RETIRED_CALL and a["ev_adj"] == 0 and a["grade"] is None


def test_mixed_clv_unproven():
    t = tr.build_table(hist(60, -110, lambda i: -120 if i % 2 else -100))
    assert t[("NFL", "Spread")]["tag"] == "unproven"


def test_no_close_counts_in_n_not_mean():
    h = hist(40, -105, -115) + hist(15, -105, None, start=T0 + timedelta(days=10))
    r = tr.build_table(h)[("NFL", "Spread")]
    assert r["n"] == 55 and r["n_with_close"] == 40 and r["no_close"] == 15
    assert r["mean_clv"] == pytest.approx(tr.clv(-105, -115))
    assert r["tag"] == "new"  # gate counts only bets with a DK close (40 < 50)
    allnc = tr.build_table(hist(60, -105, None))[("NFL", "Spread")]
    assert allnc["mean_clv"] is None and allnc["ci"] is None and allnc["tag"] == "new"


def test_wlp_units_pending():
    h = hist(1, 150, None, result="W") + hist(1, -110, None, result="L") + hist(1, -110, None, result="P") \
        + hist(1, -110, None, result=None)
    r = tr.build_table(h)[("NFL", "Spread")]
    assert (r["W"], r["L"], r["P"], r["pending"]) == (1, 1, 1, 1) and r["units"] == pytest.approx(0.5)
    with pytest.raises(ValueError):
        tr.build_table(hist(1, -110, None, result="X"))


def test_bootstrap_deterministic():
    xs = [((i * 37) % 11 - 5) / 100 for i in range(80)]
    assert tr.bootstrap_ci(xs) == tr.bootstrap_ci(xs)
    assert tr.bootstrap_ci(xs, seed=1) != tr.bootstrap_ci(xs)
    assert tr.bootstrap_ci([0.1]) is None


def test_families_and_sports_separate_unknown_is_new():
    t = tr.build_table(hist(60, -105, -120) + hist(60, -120, -105, fam="1H Total") + hist(60, -105, -120, sport="CBB"))
    assert t[("NFL", "Spread")]["tag"] == "proven" and t[("NFL", "1H Total")]["tag"] == "retired"
    assert t[("CBB", "Spread")]["tag"] == "proven"
    assert tr.adjust(line(0.04, fam="Player props"), t)["track_tag"] == "new"
    assert tr.adjust(dict(sport="NFL", market="1H Total", ev_blend=0.05, call="BET"), t)["call"] == tr.RETIRED_CALL


def test_table_asof_no_lookahead():
    good = hist(60, -105, -120)                                     # Jan 1-3: proven
    bad = hist(200, -125, -105, result="L", start=T0 + timedelta(days=30))  # later collapse
    asof = T0 + timedelta(days=20)
    r = tr.table_asof(good + bad, asof)[("NFL", "Spread")]
    assert r["n"] == 60 and r["tag"] == "proven"
    # strict <: a bet placed exactly at asof is excluded
    edge = hist(1, -105, -120, start=asof)
    assert tr.table_asof(good + edge, asof)[("NFL", "Spread")]["n"] == 60
    assert tr.table_asof(good + bad, "2027-01-01T00:00:00Z")[("NFL", "Spread")]["tag"] == "retired"
    assert tr.table_asof(good, T0) == {}
    with pytest.raises(ValueError):
        tr.table_asof(good, datetime(2026, 1, 2))  # naive time refused


def test_nan_close_rejected():
    with pytest.raises(ValueError):
        tr.build_table(hist(60, -110, float("nan")))


def test_family_alias_and_case_cannot_escape_retirement():
    t = tr.build_table(hist(60, -150, -110, sport="CFB", fam="Moneyline", result="L"))
    assert t[("CFB", "Moneyline")]["tag"] == "retired"
    for m in ("ML", "Moneyline ", "moneyline", " ml"):
        out = tr.adjust(dict(sport="CFB", market=m, ev_blend=.03, call="BET (paper 0.25u)"), t)
        assert out["call"] == tr.RETIRED_CALL, m
    t2 = tr.build_table(hist(30, -150, -110, fam="total", result="L") + hist(30, -150, -110, fam="Total ", result="L"))
    assert list(t2) == [("NFL", "Total")] and t2[("NFL", "Total")]["tag"] == "retired"


def test_asof_uses_settled_utc_when_present():
    late = [dict(b, settled_utc="2026-01-05T00:00:00Z") for b in hist(60, -150, -110, result="L")]
    assert tr.table_asof(late, "2026-01-04T00:00:00Z") == {}
    assert tr.table_asof(late, "2026-01-05T00:00:01Z")[("NFL", "Spread")]["tag"] == "retired"
    # no settled_utc: documented fallback to placed_utc
    assert tr.table_asof(hist(60, -150, -110, result="L"), "2026-01-04T00:00:00Z")[("NFL", "Spread")]["tag"] == "retired"
