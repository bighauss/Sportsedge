#!/usr/bin/env python3
"""One-off full-game pricing: Penn State @ Illinois, Sat Dec 12, 2026.
Owner-ordered one-off (for a friend out of state; game not on the
Illinois-facing DK board, not in today's capture).

Reuses runit_cbb_20261212/price_20261212.py EXACTLY: A0 multiplicative
on Torvik morning vintage 2026-12-12, clean_bn_20261207 params,
HCA frozen 2.0818576201182055 + challenger 2.9 + band 1.9/3.9,
same means() and ev_of() code, same sigmas.

Lines used (NOT from our capture):
- Illinois TT 103.5 (Isaac-supplied market line)
- FG Spread Illinois -30.5 (DraftKings via third-party listing, UNVERIFIED)
- FG Spread Illinois -29.5 (FanDuel, third-party listing)
- FG Total 172.5 (FanDuel, third-party listing)
- Penn State TT 69.0 (IMPLIED: 172.5 - 103.5; no direct listing found)
All EV figures at an ASSUMED -110 (this game's DK prices are not
visible from Illinois).
"""
import csv, json, re
from pathlib import Path
from scipy.stats import norm

HERE = Path(__file__).resolve().parent
TORVIK = "/home/hatch/workspace/sportsedge/lane_intakes/torvik_morning/2026-12-12.csv"

P = {"sig_m": 12.630004234064014, "sig_t": 17.385991336933994,
     "sig_tt": 10.744646361332919, "s_m": 0.6784434249063401,
     "s_t": 0.47198177499102045, "sig_1h_m": 9.785780951770223,
     "sig_1h_t": 10.304488216897639, "sig_1h_tt": 7.105349855007338}
HCA_FROZEN = 2.0818576201182055
SCEN = {"frozen": HCA_FROZEN, "challenger": 2.9, "band_lo": 1.9, "band_hi": 3.9}

# ---------- Torvik (verbatim from price_20261212.py) ----------
rows = list(csv.DictReader(open(TORVIK)))
league_mean = sum(float(r["adjoe"]) for r in rows) / len(rows)

def norm_name(s):
    return re.sub(r"[^a-z0-9]", "", s.lower().replace("state", "st"))

TV = {}
for r in rows:
    TV[norm_name(r["team"])] = {"adjoe": float(r["adjoe"]),
                                 "adjde": float(r["adjde"]),
                                 "adjt": float(r["adjt"]), "name": r["team"]}

def team(name):
    k = norm_name(name)
    if k in TV:
        return TV[k]
    raise KeyError(f"Torvik match failed: {name} -> {k}")

def imp(price):
    return price / (price + 100.0) if price > 0 else (-price) / (-price + 100.0)

def ev_of(p, price):
    payout = price / 100.0 if price > 0 else 100.0 / (-price)
    return p * payout - (1.0 - p)

def means(A, H, hca):
    poss = (A["adjt"] + H["adjt"]) / 2.0
    pa = (A["adjoe"] * H["adjde"] / league_mean) * poss / 100.0 - hca / 2.0
    ph = (H["adjoe"] * A["adjde"] / league_mean) * poss / 100.0 + hca / 2.0
    return pa, ph

# ---------- odds helpers ----------
def fair_american(p):
    """Exact fair American price for win prob p (break-even price)."""
    if p >= 0.5:
        return -100.0 * p / (1.0 - p)
    return 100.0 * (1.0 - p) / p

def fmt_price(x):
    return f"+{x:.0f}" if x > 0 else f"{x:.0f}"

def worst_plus_ev_price(p):
    """Worst (lowest-payout) INTEGER American price with EV still > 0.
    Break-even payout b* = (1-p)/p. Scans around the exact break-even."""
    b_star = (1.0 - p) / p
    if b_star >= 1.0:  # plus-money side: need price/100 > b*
        cand = int(100.0 * b_star) + 1
        while ev_of(p, cand) <= 0:
            cand += 1
        while ev_of(p, cand - 1) > 0 and cand - 1 >= 100:
            cand -= 1
        return cand
    # negative side: need 100/|price| > b*  ->  |price| < 100/b*
    mag = int(100.0 / b_star)
    if ev_of(p, -mag) <= 0:
        mag -= 1
    while ev_of(p, -(mag + 1)) > 0:
        mag += 1
    return -mag

def side_block(p_over, line_desc):
    """Full two-sided block at assumed -110 for an over/under-style market."""
    out = {}
    for side, p in (("over", p_over), ("under", 1.0 - p_over)):
        out[side] = {
            "p": p,
            "fair_price_exact": fair_american(p),
            "fair_price": fmt_price(fair_american(p)),
            "ev_at_-110": ev_of(p, -110),
            "worst_price_still_plus_ev": worst_plus_ev_price(p),
        }
    return out

# ---------- teams: Penn State away (A), Illinois home (H) ----------
A = team("Penn State")
H = team("Illinois")
print("Torvik inputs (2026-12-12 morning vintage):")
print(f"  league_mean adjoe = {league_mean:.4f} (card summary: 106.7917)")
for lbl, t in (("Penn State (away)", A), ("Illinois (home)", H)):
    print(f"  {lbl}: {t['name']} adjoe={t['adjoe']:.4f} adjde={t['adjde']:.4f} adjt={t['adjt']:.4f}")
poss = (A["adjt"] + H["adjt"]) / 2.0
print(f"  projected possessions = {poss:.4f}")

M = {}
for sn, hca in SCEN.items():
    pa, ph = means(A, H, hca)
    M[sn] = {"pa": pa, "ph": ph, "mh": ph - pa, "tot": pa + ph}
    print(f"  [{sn} HCA={hca:.4f}] PSU={pa:.2f} ILL={ph:.2f} margin={ph-pa:+.2f} total={pa+ph:.2f}")

F = M["frozen"]
res = {"inputs": {
           "league_mean": league_mean, "possessions": poss,
           "penn_state": A, "illinois": H,
           "hca_frozen": HCA_FROZEN, "hca_challenger": SCEN["challenger"],
           "sig_tt": P["sig_tt"], "sig_m": P["sig_m"], "sig_t": P["sig_t"]},
       "projections": {sn: M[sn] for sn in SCEN}}

# ---------- 1. Illinois Team Total 103.5 (headline) ----------
ILL_TT = 103.5
p_over_ill = {sn: float(norm.cdf((M[sn]["ph"] - ILL_TT) / P["sig_tt"])) for sn in SCEN}
ill_tt = {"line": ILL_TT,
          "p_over_by_scenario": p_over_ill,
          "frozen": side_block(p_over_ill["frozen"], "ILL TT"),
          "challenger": side_block(p_over_ill["challenger"], "ILL TT")}
res["illinois_tt"] = ill_tt

# ---------- 2. FG Spread: Illinois -30.5 (DK, unverified) / -29.5 (FD) ----------
spread = {}
for tag, L in (("ill_-30.5", -30.5), ("ill_-29.5", -29.5)):
    # pricer convention: P(home covers line L) = Phi((mh + L)/sig_m), L = home spread
    p_cov = {sn: float(norm.cdf((M[sn]["mh"] + L) / P["sig_m"])) for sn in SCEN}
    spread[tag] = {"home_line": L, "p_illinois_covers_by_scenario": p_cov,
                   "frozen": side_block(p_cov["frozen"], "spread"),
                   "challenger": side_block(p_cov["challenger"], "spread")}
    # side_block over/under slots map to illinois/penn state here
res["fg_spread"] = spread

# ---------- 3. FG Total 172.5 (FanDuel) ----------
TOT_LINE = 172.5
p_over_tot = {sn: float(norm.cdf((M[sn]["tot"] - TOT_LINE) / P["sig_t"])) for sn in SCEN}
res["fg_total"] = {"line": TOT_LINE, "p_over_by_scenario": p_over_tot,
                   "frozen": side_block(p_over_tot["frozen"], "total"),
                   "challenger": side_block(p_over_tot["challenger"], "total")}

# ---------- 4. Penn State Team Total 69.0 (IMPLIED = 172.5 - 103.5) ----------
PSU_TT = 69.0
p_over_psu = {sn: float(norm.cdf((M[sn]["pa"] - PSU_TT) / P["sig_tt"])) for sn in SCEN}
res["penn_state_tt"] = {"line": PSU_TT, "line_source": "implied (172.5 - 103.5)",
                        "p_over_by_scenario": p_over_psu,
                        "frozen": side_block(p_over_psu["frozen"], "PSU TT"),
                        "challenger": side_block(p_over_psu["challenger"], "PSU TT")}

# ---------- 5. Moneyline (record only) ----------
p_ill_win = {sn: float(norm.cdf(M[sn]["mh"] / P["sig_m"])) for sn in SCEN}
res["moneyline"] = {"p_illinois_win_by_scenario": p_ill_win,
                    "fair_illinois": fmt_price(fair_american(p_ill_win["frozen"])),
                    "fair_penn_state": fmt_price(fair_american(1.0 - p_ill_win["frozen"])),
                    "fair_illinois_exact": fair_american(p_ill_win["frozen"]),
                    "fair_penn_state_exact": fair_american(1.0 - p_ill_win["frozen"])}

# ---------- OT support number: P(regulation ends tied) under margin dist ----------
p_tie = float(norm.cdf((0.5 - F["mh"]) / P["sig_m"]) - norm.cdf((-0.5 - F["mh"]) / P["sig_m"]))
res["p_regulation_tie_ot_proxy"] = p_tie

# ---------- +40% doubt-rule check (card rule: ev_challenger >= 0.40 at the price) ----------
doubt = {}
for mkt, blk in (("illinois_tt", ill_tt), ("fg_spread_-30.5", spread["ill_-30.5"]),
                 ("fg_spread_-29.5", spread["ill_-29.5"]),
                 ("fg_total", res["fg_total"]), ("penn_state_tt", res["penn_state_tt"])):
    doubt[mkt] = {side: {"ev_challenger_at_-110": blk["challenger"][side]["ev_at_-110"],
                         "doubt_hold": blk["challenger"][side]["ev_at_-110"] >= 0.40}
                  for side in ("over", "under")}
res["doubt_rule_check_at_-110"] = doubt

(HERE / "results.json").write_text(json.dumps(res, indent=1, default=str))

def pct(x):
    return f"{x:.2%}"

print("\n================ ILLINOIS TT 103.5 (headline) ================")
print(f"Illinois projected (frozen): {F['ph']:.2f} | PSU: {F['pa']:.2f} | margin {F['mh']:+.2f} | total {F['tot']:.2f}")
for sn in ("frozen", "challenger"):
    print(f"  [{sn}] P(over 103.5) = {pct(p_over_ill[sn])}  P(under) = {pct(1 - p_over_ill[sn])}")
for side in ("over", "under"):
    b = ill_tt["frozen"][side]
    print(f"  {side}: fair {b['fair_price']} (exact {b['fair_price_exact']:.1f}), "
          f"EV@-110 {b['ev_at_-110']:+.2%}, worst price still +EV {fmt_price(b['worst_price_still_plus_ev'])}")
print("\n================ FG SPREAD ================")
for tag, L in (("ill_-30.5", -30.5), ("ill_-29.5", -29.5)):
    s = spread[tag]
    print(f"Illinois {L:+g}: P(covers) frozen {pct(s['p_illinois_covers_by_scenario']['frozen'])}, "
          f"challenger {pct(s['p_illinois_covers_by_scenario']['challenger'])}")
    for side, lbl in (("over", f"Illinois {L:+g}"), ("under", f"Penn State {-L:+g}")):
        b = s["frozen"][side]
        print(f"  {lbl}: fair {b['fair_price']}, EV@-110 {b['ev_at_-110']:+.2%}")
print("\n================ FG TOTAL 172.5 ================")
for side in ("over", "under"):
    b = res["fg_total"]["frozen"][side]
    print(f"  {side}: P {pct(b['p'])}, fair {b['fair_price']}, EV@-110 {b['ev_at_-110']:+.2%}")
print("\n================ PENN STATE TT 69.0 (implied) ================")
for side in ("over", "under"):
    b = res["penn_state_tt"]["frozen"][side]
    print(f"  {side}: P {pct(b['p'])}, fair {b['fair_price']}, EV@-110 {b['ev_at_-110']:+.2%}")
print(f"  P(over) challenger HCA: {pct(p_over_psu['challenger'])}")
print("\n================ MONEYLINE (record only) ================")
print(f"P(Illinois win) frozen {pct(p_ill_win['frozen'])} | fair ILL {res['moneyline']['fair_illinois']} "
      f"(exact {res['moneyline']['fair_illinois_exact']:.0f}), fair PSU {res['moneyline']['fair_penn_state']} "
      f"(exact {res['moneyline']['fair_penn_state_exact']:.0f})")
print(f"\nP(regulation tie / OT proxy, frozen margin dist) = {p_tie:.4%}")
print("\n================ +40% DOUBT RULE (ev_challenger @ -110 >= +40%?) ================")
for mkt, d in doubt.items():
    for side, v in d.items():
        print(f"  {mkt} {side}: EV_challenger {v['ev_challenger_at_-110']:+.2%} -> doubt hold: {v['doubt_hold']}")
