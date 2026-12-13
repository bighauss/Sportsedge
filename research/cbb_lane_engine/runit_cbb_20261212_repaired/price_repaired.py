#!/usr/bin/env python3
"""Full slate Dec 12 2026 - REPAIRED treatment (owner-ordered re-run).
Same pipeline as runit_cbb_20261212/price_20261212.py with ONLY the four
repairs Claude Code applied to the Illinois game: R1 blowout margin
correction (+4.1, projected-margin 20-25 band only), R2 TT sigma =
0.60 x total sigma, R3 fitted 1H shares (55.7% margin / 47.1% total),
R4 market blend 0.25 model / 0.75 DK no-vig (proportional de-vig).
All EVs / doubt checks / ranking use the BLENDED probability; the HCA
sensitivity hold is judged on the PRE-BLEND model band EVs.
Original docstring of the base run follows:
Full slate Dec 12 2026 - clean-path pricing, generalized from
runit_cbb_20261211_evening/price_evening.py (operative engine).
Frozen params clean_bn_20261207 + challenger HCA scenarios with the
sensitivity-hold rule. A0 multiplicative on Torvik morning vintage.
Torvik-only: no Dec 12 Hasla pull exists (Dec 11 script used Hasla for
print comparison only, never in pricing).

Owner scope (Dec 12 ruling): FG Spread/Total/Team Total, 1H Spread,
1H Total; FG Moneyline only when BOTH prices inside -179..+199, else
the whole ML quote is refused with a named reason. No alts, no props,
no 1H ML, no 1H Team Total (none in capture).
Card rules: ML cap +200, all-market cap +250, +40% doubt hold,
one position per (game, cluster), max 3 ranked per game.
Excluded (owner law): Tennessee (Vols), Hawai'i, Illinois colleges.
Blank-team spread rows read as the home line (amendment A2).
"""
import csv, json, re
from pathlib import Path
from scipy.stats import norm

HERE = Path(__file__).resolve().parent
CAP_CSV = "/home/hatch/workspace/sportsedge/captures_20261212/cbb_lines_20261212_morning.csv"
SCAN = "/home/hatch/workspace/sportsedge/captures_20261212/cbb_scan_20261212.txt"
TORVIK = "/home/hatch/workspace/sportsedge/lane_intakes/torvik_morning/2026-12-12.csv"

P = {"sig_m": 12.630004234064014, "sig_t": 17.385991336933994,
     "sig_tt": 10.744646361332919, "s_m": 0.6784434249063401,
     "s_t": 0.47198177499102045, "sig_1h_m": 9.785780951770223,
     "sig_1h_t": 10.304488216897639, "sig_1h_tt": 7.105349855007338}
# ---- REPAIRS (Dec 12, Claude Code Illinois treatment, applied slate-wide) ----
# R2: TT sigma = 0.60 x total sigma (Dec 12 width audit), replaces flat 10.7446
P["sig_tt"] = 0.60 * P["sig_t"]
# R3: fitted 1H shares (55.7% of margin, 47.1% of total), replaces assumed
P["s_m"] = 0.557
P["s_t"] = 0.471
# R1: blowout margin correction: +4.1 in the favourite's direction, ONLY when
# the projected (frozen-HCA) margin is in the 20-25 band; no extrapolation.
BLOW_BAND = (20.0, 25.0)
BLOW_CORR = 4.1
# R4: market blend: final prob = 0.25*model + 0.75*DK no-vig (proportional)
BLEND_MODEL_W = 0.25
HCA_FROZEN = 2.0818576201182055
SCEN = {"frozen": HCA_FROZEN, "challenger": 2.9, "band_lo": 1.9, "band_hi": 3.9}
EV_BAR = 0.05
ML_BAND = (-179, 199)

EXCLUDED_EXACT = {"Tennessee", "Hawaii"}
ILLINOIS_COLLEGES = {"Illinois", "Northwestern", "DePaul", "Loyola Chicago",
                     "Illinois Chicago", "UIC", "Bradley", "Illinois State",
                     "Southern Illinois", "Northern Illinois",
                     "Western Illinois", "Eastern Illinois", "Chicago State",
                     "SIU Edwardsville"}

# ---------- Torvik ----------
rows = list(csv.DictReader(open(TORVIK)))
league_mean = sum(float(r["adjoe"]) for r in rows) / len(rows)

def norm_name(s):
    return re.sub(r"[^a-z0-9]", "", s.lower().replace("state", "st"))

TV = {}
for r in rows:
    TV[norm_name(r["team"])] = {"adjoe": float(r["adjoe"]),
                                 "adjde": float(r["adjde"]),
                                 "adjt": float(r["adjt"]), "name": r["team"]}
ALIASES = {"prairieview": "prairieviewam", "nccentral": "northcarolinacentral",
           "ucirvine": "ucirvine", "sandiego": "sandiego",
           "sandiegost": "sandiegost", "montanast": "montanast",
           "amcorpuschristi": "texasamcorpuschris", "albanyny": "albany",
           "csun": "calstnorthridge", "etsu": "easttennesseest",
           "olemiss": "mississippi", "selouisiana": "southeasternlouisiana",
           "semissourist": "southeastmissourist",
           "saintbonaventure": "stbonaventure", "saintthomasmn": "stthomas",
           "samhouston": "samhoustonst", "uconn": "connecticut",
           "ulm": "louisianamonroe", "umass": "massachusetts"}

def team(name):
    k = norm_name(name)
    if k in TV:
        return TV[k]
    if k in ALIASES and ALIASES[k] in TV:
        return TV[ALIASES[k]]
    raise KeyError(f"Torvik match failed: {name} -> {k}")

def imp(price):
    return price / (price + 100.0) if price > 0 else (-price) / (-price + 100.0)

def ev_of(p, price):
    payout = price / 100.0 if price > 0 else 100.0 / (-price)
    return p * payout - (1.0 - p)

def novig_pair(pa_, pb_):
    """Proportional (POWER_V1-style) de-vig of a two-way quote.
    Returns (novig prob of side A, novig prob of side B); (None, None)
    when either price is missing (blend then falls back to model prob)."""
    if pa_ is None or pb_ is None:
        return None, None
    ia, ib = imp(pa_), imp(pb_)
    return ia / (ia + ib), ib / (ia + ib)

def means(A, H, hca):
    poss = (A["adjt"] + H["adjt"]) / 2.0
    pa = (A["adjoe"] * H["adjde"] / league_mean) * poss / 100.0 - hca / 2.0
    ph = (H["adjoe"] * A["adjde"] / league_mean) * poss / 100.0 + hca / 2.0
    return pa, ph

# ---------- tips from scan ----------
tips = {}
for line in open(SCAN):
    m = re.match(r"^\d+\s+(.+?)\s+(\d{1,2}:\d{2}\s*[AP]M)\s*$", line.strip())
    if m:
        tips[m.group(1)] = m.group(2)

def tip_key(t):
    m = re.match(r"(\d{1,2}):(\d{2})\s*([AP]M)", t)
    h, mi, ap = int(m.group(1)), int(m.group(2)), m.group(3)
    if ap == "PM" and h != 12:
        h += 12
    if ap == "AM" and h == 12:
        h = 0
    return h * 60 + mi

# ---------- parse capture ----------
cap_rows = list(csv.DictReader(open(CAP_CSV)))
PROP_MARKETS = {"Points", "Rebounds", "Assists", "Threes", "Pts + Reb",
                "Pts + Ast", "Pts + Reb + Ast", "Pts+Reb", "Pts+Ast",
                "Pts+Reb+Ast"}
counts = {"props_rows": 0, "alt_rows": 0, "h1_ml_rows": 0, "bad_rows": 0}
games = {}
for r in cap_rows:
    mk = r["market"]
    if mk in PROP_MARKETS:
        counts["props_rows"] += 1
        continue
    if mk.startswith("Alt"):
        counts["alt_rows"] += 1
        continue
    if mk == "1H Moneyline":
        counts["h1_ml_rows"] += 1
        continue
    g = games.setdefault(r["game"], {})
    try:
        line = float(r["line"]) if r["line"] not in ("", None) else None
        op = int(r["over_price"]) if r["over_price"] not in ("", None) else None
        up = int(r["under_price"]) if r["under_price"] not in ("", None) else None
    except ValueError:
        counts["bad_rows"] += 1
        continue
    if mk in ("Spread", "Moneyline", "Total", "1H Spread", "1H Total"):
        g[mk] = {"line": line, "over": op, "under": up}
    elif mk == "Team Total":
        g.setdefault("Team Total", {})[norm_name(r["team"])] = {
            "line": line, "over": op, "under": up, "team": r["team"]}
    else:
        counts["bad_rows"] += 1

def strip_rank(s):
    return re.sub(r"^\d+\s+", "", s).strip()

OUT = []
problems = []
n_excluded_games = 0
n_ml_refused = 0
for gname in sorted(games, key=lambda x: tip_key(tips.get(x, "11:59 PM"))):
    g = games[gname]
    away_raw, home_raw = gname.split(" @ ")
    away, home = strip_rank(away_raw), strip_rank(home_raw)
    game = f"{away} @ {home}"
    tip = tips.get(gname, "?")
    try:
        A, H = team(away), team(home)
    except KeyError as e:
        problems.append(str(e))
        continue
    excl = (away in EXCLUDED_EXACT or home in EXCLUDED_EXACT
            or away in ILLINOIS_COLLEGES or home in ILLINOIS_COLLEGES)
    if excl:
        n_excluded_games += 1
    m = {}
    for sn, hca in SCEN.items():
        pa, ph = means(A, H, hca)
        m[sn] = {"pa": pa, "ph": ph}
    # R1 blowout correction: band membership + favourite sign read off the
    # frozen-HCA projection; the same +4.1 shift is applied in every HCA
    # scenario (half to each team's points, favourite's favour, total fixed).
    mh0 = m["frozen"]["ph"] - m["frozen"]["pa"]
    blow_game = BLOW_BAND[0] <= abs(mh0) <= BLOW_BAND[1]
    if blow_game:
        sgn = 1.0 if mh0 > 0 else -1.0
        for sn in SCEN:
            m[sn]["ph"] += sgn * BLOW_CORR / 2.0
            m[sn]["pa"] -= sgn * BLOW_CORR / 2.0
    for sn in SCEN:
        pa, ph = m[sn]["pa"], m[sn]["ph"]
        mh = ph - pa
        m[sn].update({"mh": mh, "tot": pa + ph,
                      "m1": mh * P["s_m"], "t1": (pa + ph) * P["s_t"]})
    R = []
    def add(market, sel, line, price, probs, mean_key, cluster, hca_sens,
            force_status=None, force_note="", novig=None):
        rec = {"game": game, "tip": tip, "market": market,
               "selection": sel, "line": line, "dk_price": price,
               "cluster": cluster, "hca_sens": hca_sens,
               "excluded_game": excl, "blowout_game": blow_game,
               "p_novig": novig}
        for sn in SCEN:
            pm = probs[sn]
            # R4 blend: 0.25 model + 0.75 DK no-vig (model-only if no quote)
            pb = (BLEND_MODEL_W * pm + (1.0 - BLEND_MODEL_W) * novig
                  if novig is not None else pm)
            rec[f"p_{sn}"] = pb
            rec[f"ev_{sn}"] = ev_of(pb, price) if price is not None else None
            rec[f"evm_{sn}"] = ev_of(pm, price) if price is not None else None
        rec["p_model_challenger"] = probs["challenger"]
        rec["model_mean_frozen"] = mean_key
        if force_status:
            rec["force_status"], rec["force_note"] = force_status, force_note
        R.append(rec)
    # FG spread (blank-team row = home line, A2)
    if "Spread" in g:
        s = g["Spread"]
        L = s["line"]
        probs = {sn: float(norm.cdf((m[sn]["mh"] + L) / P["sig_m"])) for sn in SCEN}
        nv_h, nv_a = novig_pair(s["over"], s["under"])
        add("FG Spread", f"{home} {L:+g}", L, s["over"], probs, m["frozen"]["mh"], f"side_{home}", True, novig=nv_h)
        add("FG Spread", f"{away} {-L:+g}", -L, s["under"], {sn: 1 - probs[sn] for sn in SCEN}, m["frozen"]["mh"], f"side_{away}", True, novig=nv_a)
    # FG moneyline - band rule on the whole quote
    if "Moneyline" in g:
        ml = g["Moneyline"]
        hp, ap = ml["over"], ml["under"]
        in_band = (hp is not None and ap is not None
                   and ML_BAND[0] <= hp <= ML_BAND[1]
                   and ML_BAND[0] <= ap <= ML_BAND[1])
        probs_h = {sn: float(norm.cdf(m[sn]["mh"] / P["sig_m"])) for sn in SCEN}
        nv_h, nv_a = novig_pair(hp, ap)
        if in_band:
            add("FG Moneyline", home, "", hp, probs_h, m["frozen"]["mh"], f"side_{home}", True, novig=nv_h)
            add("FG Moneyline", away, "", ap, {sn: 1 - probs_h[sn] for sn in SCEN}, m["frozen"]["mh"], f"side_{away}", True, novig=nv_a)
        else:
            n_ml_refused += 1
            if hp is None or ap is None:
                reason = (f"ML quote refused: one-sided quote, missing price "
                          f"(home {hp}, away {ap})")
            else:
                reason = (f"ML quote refused: price outside band "
                          f"{ML_BAND[0]}..+{ML_BAND[1]} (home {hp}, away {ap})")
            add("FG Moneyline", home, "", hp, probs_h, m["frozen"]["mh"], f"side_{home}", True, "refused", reason, novig=nv_h)
            add("FG Moneyline", away, "", ap, {sn: 1 - probs_h[sn] for sn in SCEN}, m["frozen"]["mh"], f"side_{away}", True, "refused", reason, novig=nv_a)
    # FG total
    if "Total" in g:
        t = g["Total"]
        probs = {sn: float(norm.cdf((m[sn]["tot"] - t["line"]) / P["sig_t"])) for sn in SCEN}
        nv_o, nv_u = novig_pair(t["over"], t["under"])
        add("FG Total", f"Over {t['line']:g}", t["line"], t["over"], probs, m["frozen"]["tot"], "total_over", False, novig=nv_o)
        add("FG Total", f"Under {t['line']:g}", t["line"], t["under"], {sn: 1 - probs[sn] for sn in SCEN}, m["frozen"]["tot"], "total_under", False, novig=nv_u)
    # FG team totals
    for tm, pk in ((away, "pa"), (home, "ph")):
        tt = g.get("Team Total", {}).get(norm_name(tm))
        if not tt:
            continue
        probs = {sn: float(norm.cdf((m[sn][pk] - tt["line"]) / P["sig_tt"])) for sn in SCEN}
        nv_o, nv_u = novig_pair(tt["over"], tt["under"])
        add("FG Team Total", f"{tm} Over {tt['line']:g}", tt["line"], tt["over"], probs, m["frozen"][pk], f"tt_{tm}_over", True, novig=nv_o)
        add("FG Team Total", f"{tm} Under {tt['line']:g}", tt["line"], tt["under"], {sn: 1 - probs[sn] for sn in SCEN}, m["frozen"][pk], f"tt_{tm}_under", True, novig=nv_u)
    # 1H spread
    if "1H Spread" in g:
        s = g["1H Spread"]
        L1 = s["line"]
        probs = {sn: float(norm.cdf((m[sn]["m1"] + L1) / P["sig_1h_m"])) for sn in SCEN}
        nv_h, nv_a = novig_pair(s["over"], s["under"])
        add("1H Spread", f"{home} {L1:+g} (1H)", L1, s["over"], probs, m["frozen"]["m1"], f"side_{home}", True, novig=nv_h)
        add("1H Spread", f"{away} {-L1:+g} (1H)", -L1, s["under"], {sn: 1 - probs[sn] for sn in SCEN}, m["frozen"]["m1"], f"side_{away}", True, novig=nv_a)
    # 1H total
    if "1H Total" in g:
        t = g["1H Total"]
        probs = {sn: float(norm.cdf((m[sn]["t1"] - t["line"]) / P["sig_1h_t"])) for sn in SCEN}
        nv_o, nv_u = novig_pair(t["over"], t["under"])
        add("1H Total", f"Over {t['line']:g} (1H)", t["line"], t["over"], probs, m["frozen"]["t1"], "total_over", False, novig=nv_o)
        add("1H Total", f"Under {t['line']:g} (1H)", t["line"], t["under"], {sn: 1 - probs[sn] for sn in SCEN}, m["frozen"]["t1"], "total_under", False, novig=nv_u)
    OUT.extend(R)

# ---------- status assignment (Dec 11 rules) ----------
for r in OUT:
    if "force_status" in r:
        r["status"], r["note"] = r["force_status"], r["force_note"]
        continue
    r["status"], r["note"] = "pass", ""
    if r["excluded_game"]:
        r["status"], r["note"] = "excluded", "excluded team (owner law)"
        continue
    cap_price = 200 if "Moneyline" in r["market"] else 250
    if r["dk_price"] > cap_price:
        r["status"], r["note"] = "held", f"price cap (+{cap_price})"
        continue
    if r["ev_challenger"] >= 0.40:
        r["status"], r["note"] = "held", "MODEL_DOUBTED: EV >= +40%"
        continue
    if r["ev_challenger"] >= EV_BAR:
        # Sensitivity hold judged PRE-BLEND (model-only band EVs), per spec:
        # an edge that dies across the HCA band in the model component is
        # held even if the blended EV clears the bar.
        if r["hca_sens"] and min(r["evm_band_lo"], r["evm_band_hi"]) < EV_BAR:
            r["status"], r["note"] = "held", "sensitivity hold (HCA band)"
        else:
            r["status"] = "candidate"
cands = [r for r in OUT if r["status"] == "candidate"]
best = {}
for r in cands:
    k = (r["game"], r["cluster"])
    if k not in best or r["ev_challenger"] > best[k]["ev_challenger"]:
        best[k] = r
by_game = {}
for r in best.values():
    by_game.setdefault(r["game"], []).append(r)
ranked = []
for game, rs in by_game.items():
    rs.sort(key=lambda x: -x["ev_challenger"])
    ranked.extend(rs[:3])
    for r in rs[3:]:
        r["status"], r["note"] = "held", "outside top-3 per game"
for r in cands:
    if r not in ranked and r["status"] == "candidate":
        r["status"], r["note"] = "held", "correlated duplicate of ranked position"
for r in ranked:
    r["status"] = "ranked"

with open(HERE / "priced_repaired.csv", "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["game", "tip", "market", "selection", "line", "dk_price",
                "model_mean_frozen", "p_challenger", "ev_frozen", "ev_challenger",
                "ev_band_lo", "ev_band_hi", "status", "note",
                "p_novig", "p_model_challenger", "ev_model_challenger",
                "ev_model_band_lo", "ev_model_band_hi", "blowout_band_game"])
    for r in OUT:
        w.writerow([r["game"], r["tip"], r["market"], r["selection"], r["line"],
                    r["dk_price"], round(r["model_mean_frozen"], 2),
                    round(r["p_challenger"], 4),
                    "" if r["ev_frozen"] is None else round(r["ev_frozen"], 4),
                    "" if r["ev_challenger"] is None else round(r["ev_challenger"], 4),
                    "" if r["ev_band_lo"] is None else round(r["ev_band_lo"], 4),
                    "" if r["ev_band_hi"] is None else round(r["ev_band_hi"], 4),
                    r["status"], r["note"],
                    "" if r["p_novig"] is None else round(r["p_novig"], 4),
                    round(r["p_model_challenger"], 4),
                    "" if r["evm_challenger"] is None else round(r["evm_challenger"], 4),
                    "" if r["evm_band_lo"] is None else round(r["evm_band_lo"], 4),
                    "" if r["evm_band_hi"] is None else round(r["evm_band_hi"], 4),
                    int(r["blowout_game"])])

n_blow_games = len(set(r["game"] for r in OUT if r["blowout_game"]))
n_blow_rows = sum(1 for r in OUT if r["blowout_game"] and r["market"] in
                  ("FG Spread", "FG Moneyline", "FG Team Total", "1H Spread"))
n_tt_rows = sum(1 for r in OUT if r["market"] == "FG Team Total")
n_1h_rows = sum(1 for r in OUT if r["market"] in ("1H Spread", "1H Total"))
n_blend_rows = sum(1 for r in OUT if r["p_novig"] is not None)

def fmt_price(p):
    return f"+{p}" if p > 0 else f"{p}"

by_tip = {}
for r in ranked:
    by_tip.setdefault(r["tip"], []).append(r)
lines = ["# CBB Card - Sat Dec 12, 2026 (PAPER / 0u) - REPAIRED treatment", ""]
for tip in sorted(by_tip, key=tip_key):
    lines.append(f"## Tip {tip} CT")
    lines.append("```")
    for r in sorted(by_tip[tip], key=lambda x: -x["ev_challenger"]):
        lines.append(f"{r['game']} - {r['market']}: {r['selection']} ({fmt_price(r['dk_price'])}) EV {r['ev_challenger']:+.1%}")
    lines.append("```")
    lines.append("")
held = [r for r in OUT if r["status"] == "held"]
lines.append("## Held / excluded counts")
lines.append(f"- Held by +40% doubt rule: {sum(1 for r in held if 'MODEL_DOUBTED' in r['note'])}")
lines.append(f"- Held by HCA sensitivity: {sum(1 for r in held if 'sensitivity' in r['note'])}")
lines.append(f"- Held by price cap: {sum(1 for r in held if 'price cap' in r['note'])}")
lines.append(f"- Held (top-3 / correlated): {sum(1 for r in held if 'top-3' in r['note'] or 'correlated' in r['note'])}")
lines.append(f"- ML quotes refused (outside -179..+199 band): {n_ml_refused}")
lines.append(f"- Excluded games (Tennessee / Hawaii / Illinois colleges): {n_excluded_games}")
lines.append(f"- Player prop rows in capture, not priced (scope): {counts['props_rows']}")
lines.append(f"- Alt-line rows in capture, not priced (scope): {counts['alt_rows']}")
lines.append(f"- 1H Moneyline rows in capture, not priced (scope): {counts['h1_ml_rows']}")
lines.append("")
lines.append("## Repairs applied (Dec 12)")
lines.append(f"- R1 blowout margin correction (+4.1, projected margin 20-25 band): {n_blow_games} games, {n_blow_rows} margin/score rows repriced")
lines.append(f"- R2 team-total sigma = 0.60 x total sigma ({P['sig_tt']:.3f}, was 10.745): {n_tt_rows} team-total rows")
lines.append(f"- R3 fitted 1H shares (margin 55.7%, total 47.1%): {n_1h_rows} first-half rows")
lines.append(f"- R4 market blend 0.25 model / 0.75 DK no-vig: {n_blend_rows} rows blended")
(HERE / "CARD.md").write_text("\n".join(lines) + "\n")

summary = {
    "repairs": {"blowout_games": n_blow_games, "blowout_rows": n_blow_rows,
                "tt_rows": n_tt_rows, "h1_rows": n_1h_rows,
                "blend_rows": n_blend_rows,
                "sig_tt_used": round(P["sig_tt"], 4)},
    "games_in_capture": len(games),
    "games_priced": len(set(r["game"] for r in OUT)),
    "rows_priced": len(OUT),
    "ranked": [{"game": r["game"], "tip": r["tip"], "market": r["market"],
                "selection": r["selection"], "line": r["line"],
                "dk_price": r["dk_price"],
                "ev_challenger": round(r["ev_challenger"], 4)}
               for r in sorted(ranked, key=lambda x: (tip_key(x["tip"]), -x["ev_challenger"]))],
    "held_doubt": sum(1 for r in held if "MODEL_DOUBTED" in r["note"]),
    "held_sensitivity": sum(1 for r in held if "sensitivity" in r["note"]),
    "held_cap": sum(1 for r in held if "price cap" in r["note"]),
    "held_top3_corr": sum(1 for r in held if "top-3" in r["note"] or "correlated" in r["note"]),
    "ml_refused_quotes": n_ml_refused,
    "excluded_games": n_excluded_games,
    "counts": counts,
    "problems": problems,
    "league_mean": round(league_mean, 4),
}
(HERE / "summary_repaired.json").write_text(json.dumps(summary, indent=1))
print(json.dumps(summary, indent=1))
