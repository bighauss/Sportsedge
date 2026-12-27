"""Synthetic histories only: made-up prices, not real DraftKings data."""
from datetime import datetime, timedelta, timezone
import pytest
import track_record as tr

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _p(i, close, p):
    """No-vig close probability of the bet's side. Default: the close price with a 4.5% two-way hold removed."""
    if p is not None:
        return p(i) if callable(p) else p
    c = close(i) if callable(close) else close
    return None if c is None else (1 / tr._dec(c)) / 1.045


def hist(n, placed, close, sport="NFL", fam="Spread", result="W", start=T0, p=None, step=timedelta(days=1)):
    """One bet per `step` (default one per day, so each bet is its own slate cluster for non-NFL sports)."""
    return [dict(sport=sport, market_family=fam, placed_utc=(start + step * i).isoformat(),
                 odds_placed=placed, odds_close=close(i) if callable(close) else close, result=result,
                 p_close=_p(i, close, p), close_reason=None if (close(i) if callable(close) else close) is not None
                 else "NO_CLOSE")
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
    t = tr.build_table(hist(60, -105, lambda i: -115 - (i % 5), p=.56))
    r = t[("NFL", "Spread")]
    assert r["n"] == 60 and r["ci"][0] > 0 and r["tag"] == "proven"
    a = tr.adjust(line(0.04), t)
    assert a["ev_adj"] == pytest.approx(0.05) and a["grade"] == 99 and a["icon"] == "🔥"
    # the factor moves the grade only; it never turns a NO BET into a BET
    assert tr.adjust(line(0.018, call="NO BET: too close to DK"), t)["call"] == "NO BET: too close to DK"
    assert tr.adjust(line(0.05, call="NO BET: held by guard"), t)["call"] == "NO BET: held by guard"


def test_negative_clv_retired():
    t = tr.build_table(hist(60, -120, lambda i: -105 + (i % 3), result="L", p=.48))
    r = t[("NFL", "Spread")]
    assert r["ci"][1] < 0 and r["tag"] == "retired" and r["factor"] == 0.0 and r["units"] == -60
    a = tr.adjust(line(0.09), t)
    assert a["call"] == tr.RETIRED_CALL and a["ev_adj"] == 0 and a["grade"] is None


def test_mixed_clv_unproven():
    t = tr.build_table(hist(60, -110, lambda i: -120 if i % 2 else -100, p=lambda i: .58 if i % 2 else .47))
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
    t = tr.build_table(hist(60, -105, -120, p=.56) + hist(60, -120, -105, fam="1H Total", p=.45)
                       + hist(60, -105, -120, sport="CBB", p=.56))
    assert t[("NFL", "Spread")]["tag"] == "proven" and t[("NFL", "1H Total")]["tag"] == "retired"
    assert t[("CBB", "Spread")]["tag"] == "proven"
    assert tr.adjust(line(0.04, fam="Player props"), t)["track_tag"] == "new"
    assert tr.adjust(dict(sport="NFL", market="1H Total", ev_blend=0.05, call="BET"), t)["call"] == tr.RETIRED_CALL


def _settled(bets, after=timedelta(hours=1)):
    return [dict(b, settled_utc=(tr._utc(b["placed_utc"]) + after).isoformat()) for b in bets]


def test_table_asof_no_lookahead():
    good = _settled(hist(60, -105, -120, p=.56))                    # days 0-59: proven
    bad = _settled(hist(200, -125, -105, result="L", start=T0 + timedelta(days=90), p=.45))  # later collapse
    asof = T0 + timedelta(days=70)
    r = tr.table_asof(good + bad, asof)[("NFL", "Spread")]
    assert r["n"] == 60 and r["tag"] == "proven"
    # strict <: a bet placed exactly at asof is excluded
    edge = _settled(hist(1, -105, -120, start=asof, p=.56))
    assert tr.table_asof(good + edge, asof)[("NFL", "Spread")]["n"] == 60
    assert tr.table_asof(good + bad, "2027-01-01T00:00:00Z")[("NFL", "Spread")]["tag"] == "retired"
    assert tr.table_asof(good, T0) == {}
    with pytest.raises(ValueError):
        tr.table_asof(good, datetime(2026, 1, 2))  # naive time refused


def test_nan_close_rejected():
    with pytest.raises(ValueError):
        tr.build_table(hist(60, -110, float("nan")))


def test_family_alias_and_case_cannot_escape_retirement():
    t = tr.build_table(hist(60, -150, -110, sport="CFB", fam="Moneyline", result="L", p=.35))
    assert t[("CFB", "Moneyline")]["tag"] == "retired"
    for m in ("ML", "Moneyline ", "moneyline", " ml"):
        out = tr.adjust(dict(sport="CFB", market=m, ev_blend=.03, call="BET (paper 0.25u)"), t)
        assert out["call"] == tr.RETIRED_CALL, m
    t2 = tr.build_table(hist(30, -150, -110, fam="total", result="L", p=.35)
                        + hist(30, -150, -110, fam="Total ", result="L", p=.35, start=T0 + timedelta(days=30)))
    assert list(t2) == [("NFL", "Total")] and t2[("NFL", "Total")]["tag"] == "retired"


def test_asof_uses_settled_utc_when_present():
    hourly = dict(sport="CBB", result="L", p=.35, step=timedelta(hours=1))   # 60 bets over 3 UTC slate dates
    late = [dict(b, settled_utc="2026-01-05T00:00:00Z") for b in hist(60, -150, -110, **hourly)]
    assert tr.table_asof(late, "2026-01-04T00:00:00Z") == {}
    assert tr.table_asof(late, "2026-01-05T00:00:01Z")[("CBB", "Spread")]["tag"] == "retired"
    # no settled_utc on a graded bet: refused, never a placed_utc fallback (its result may postdate asof)
    for bad in (None, "", "  "):
        rows = [dict(b, settled_utc=bad) for b in hist(60, -150, -110, **hourly)]
        if bad is None:
            rows = hist(60, -150, -110, **hourly)
        with pytest.raises(ValueError, match="MISSING_SETTLED_UTC"):
            tr.table_asof(rows, "2026-01-04T00:00:00Z")
    one_bad = late + [hist(1, -150, -110, **hourly)[0]]
    with pytest.raises(ValueError, match="MISSING_SETTLED_UTC"):
        tr.table_asof(one_bad, "2026-01-05T00:00:01Z")
    # a pending bet (no result yet) needs no settled_utc and is counted as pending only
    pend = hist(1, -150, -110, **dict(hourly, result=None))
    assert tr.table_asof(late + pend, "2026-01-05T00:00:01Z")[("CBB", "Spread")]["pending"] == 1


# --- 2026-12-26 repair: close EV (no-vig), moved lines, slate clusters, Bonferroni looks, VOID ---

def test_close_ev_is_primary_and_removes_vig():
    # -110 against a -120 close "beats the close" on the raw ratio, but a 50/50 no-vig close is -4.5% EV
    t = tr.build_table(hist(60, -110, -120, sport="CBB", p=.5))
    r = t[("CBB", "Spread")]
    assert r["mean_clv"] > 0                                     # raw price ratio kept as secondary
    assert r["mean_close_ev"] == pytest.approx(.5 * tr._dec(-110) - 1)
    assert r["tag"] == "retired"
    assert tr.close_ev(-110, .5) == pytest.approx(.5 * (1 + 100 / 110) - 1) and tr.close_ev(-110, None) is None


def test_moved_lines_stay_in_denominator_and_exclusions_counted():
    same = hist(30, -105, -110, sport="CBB", p=.53)
    moved = [dict(b, odds_close=None, close_reason="LINE_MOVED", p_close=.56)
             for b in hist(30, -105, -110, sport="CBB", start=T0 + timedelta(days=30))]
    nc = hist(5, -105, None, sport="CBB", start=T0 + timedelta(days=60))
    cbp = [dict(b, close_reason="CLOSE_BEFORE_PLACED") for b in hist(3, -105, None, sport="CBB",
                                                                       start=T0 + timedelta(days=70))]
    nosd = [dict(b, odds_close=None, p_close=None, close_reason="LINE_MOVED", close_ev_reason="LINE_MOVED_NO_SD")
            for b in hist(2, -105, -110, sport="CBB", start=T0 + timedelta(days=80))]
    r = tr.build_table(same + moved + nc + cbp + nosd)[("CBB", "Spread")]
    assert r["n"] == 70 and r["n_with_close"] == 60 and r["n_unmoved"] == 30
    assert r["exclusions"] == {"NO_CLOSE": 5, "CLOSE_BEFORE_PLACED": 3, "LINE_MOVED_NO_SD": 2}
    assert r["no_close"] == 10
    assert r["mean_close_ev"] == pytest.approx((30 * tr.close_ev(-105, .53) + 30 * tr.close_ev(-105, .56)) / 60)
    assert r["mean_close_ev_unmoved"] == pytest.approx(tr.close_ev(-105, .53))
    assert r["mean_clv"] == pytest.approx(tr.clv(-105, -110))   # raw ratio: same-line rows only
    assert r["tag"] == "proven"                                   # 60 with close EV >= 50: moved rows count


def test_slate_key_utc_date_and_nfl_week():
    assert tr.slate_key("CBB", "2026-12-20T23:30:00-05:00") == "CBB:2026-12-21"     # UTC date
    thu = tr.slate_key("NFL", "2026-12-25T01:15:00Z")         # Thu Dec 24 ET game, Fri UTC
    assert thu == tr.slate_key("NFL", "2026-12-27T18:00:00Z") == tr.slate_key("NFL", "2026-12-29T01:15:00Z")  # MNF
    assert thu != tr.slate_key("NFL", "2026-12-31T01:15:00Z")  # next Thursday UTC week


def test_bootstrap_clusters_by_slate_not_per_bet():
    # two CBB slates, 30 bets each: one slate +9%, one -2%. Per-bet resampling would call it proven.
    a = hist(30, -105, -110, sport="CBB", p=.56, step=timedelta(minutes=10))
    b = hist(30, -105, -110, sport="CBB", p=.50, step=timedelta(minutes=10), start=T0 + timedelta(days=1))
    xs = [tr.close_ev(-105, x["p_close"]) for x in a + b]
    assert tr.bootstrap_ci(xs)[0] > 0                            # i.i.d. per bet: spuriously "significant"
    lo, hi = tr.bootstrap_ci(xs, clusters=[0] * 30 + [1] * 30)
    assert lo < 0 < hi
    assert tr.bootstrap_ci(xs, clusters=[0] * 60) is None         # one slate: no CI
    r = tr.build_table(a + b)[("CBB", "Spread")]
    assert r["clusters"] == 2 and r["tag"] == "unproven"
    assert tr.bootstrap_ci(xs, clusters=[0] * 30 + [1] * 30) == tr.bootstrap_ci(xs, clusters=[0] * 30 + [1] * 30)


def test_constants_fixed_before_results():
    assert tr.LOOKS == (50, 100, 200, 400, 800) and tr.MIN_N == tr.LOOKS[0] and tr.ALPHA == .05
    assert tr.BOOT_SEED == 20261226


def test_bonferroni_over_cells_and_looks():
    # a marginal family: unadjusted 95% CI excludes 0, the Bonferroni-adjusted one does not
    ps = [.46 if i % 3 == 0 else .56 for i in range(60)]   # 95% lo ~ +0.006, 99% lo ~ -0.004
    h = hist(60, -105, -110, sport="CBB", p=lambda i: ps[i])
    xs = [tr.close_ev(-105, q) for q in ps]
    assert tr.bootstrap_ci(xs, level=.95)[0] > 0
    r = tr.build_table(h)[("CBB", "Spread")]
    assert r["alpha"] == pytest.approx(.05 / (1 * len(tr.LOOKS))) and r["tag"] == "unproven"
    # more evaluated cells -> smaller alpha per cell; cells below MIN_N do not count
    t = tr.build_table(h + hist(60, -105, -110, sport="CBB", fam="Total", p=.56)
                       + hist(10, -105, -110, sport="CBB", fam="1H Total", p=.56))
    assert t[("CBB", "Spread")]["alpha"] == pytest.approx(.05 / (2 * len(tr.LOOKS)))
    assert t[("CBB", "1H Total")]["alpha"] is None and t[("CBB", "1H Total")]["tag"] == "new"
    assert t[("CBB", "Total")]["tag"] == "proven"                 # a strong family still promotes


def test_tag_only_changes_at_preregistered_looks():
    good = hist(50, -105, -110, sport="CBB", p=.56)
    bad = hist(49, -105, -110, sport="CBB", p=.40, result="L", start=T0 + timedelta(days=50))
    r = tr.build_table(good + bad)[("CBB", "Spread")]
    assert r["n_with_close"] == 99 and r["look"] == 50 and r["tag"] == "proven"   # frozen at the n=50 look
    more = hist(1, -105, -110, sport="CBB", p=.40, result="L", start=T0 + timedelta(days=99))
    r = tr.build_table(good + bad + more)[("CBB", "Spread")]
    assert r["look"] == 100 and r["tag"] != "proven"
    assert tr.build_table(good[:49])[("CBB", "Spread")]["look"] is None


def test_void_is_not_a_loss_and_not_in_close_ev():
    h = hist(1, -110, -115, sport="CBB", result="VOID") + hist(1, -110, -115, sport="CBB", result="L",
                                                                 start=T0 + timedelta(days=1))
    r = tr.build_table(h)[("CBB", "Spread")]
    assert (r["W"], r["L"], r["P"], r["V"]) == (0, 1, 0, 1) and r["units"] == -1.0
    assert r["n_with_close"] == 1 and r["exclusions"] == {"VOID": 1}


# --- break-test round 3 (2026-12-26): TR-1 ---

@pytest.mark.parametrize("m,want", [("Marshall TT", "Team Total"), ("Marshall Team Total", "Team Total"),
                                    ("team total", "Team Total"), ("1H Marshall TT", "1H Team Total"),
                                    ("Marshall 1H TT", "1H Team Total"), ("First Half TT", "1H Team Total"),
                                    ("Team Total 1H", "1H Team Total"), ("TT 1st Half", "1H Team Total")])
def test_tr1_team_total_names_map_to_family(m, want):
    assert tr.family(m) == want


def test_tr1_retired_team_total_not_bypassed_by_team_named_market():
    t = tr.build_table(hist(60, -150, -110, sport="CFB", fam="Team Total", result="L", p=.35))
    assert t[("CFB", "Team Total")]["tag"] == "retired"
    for m in ("Marshall TT", "Marshall Team Total", "marshall tt"):
        assert tr.adjust(dict(sport="CFB", market=m, ev_blend=.02, call="BET (paper 0.25u)"), t)["call"] == \
            tr.RETIRED_CALL, m
