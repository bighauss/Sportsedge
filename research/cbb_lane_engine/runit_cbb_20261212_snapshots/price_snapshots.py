#!/usr/bin/env python3
"""Snapshot run Dec 12 2026 (2:42 PM CT DK screenshots) - REST of slate.
Adapted from runit_cbb_20261212_repaired/price_repaired.py: identical
parameters and repaired treatment (R1 blowout +4.1 in the projected
20-25 margin band, R2 FG TT sigma = 0.60 x total sigma, R3 fitted 1H
shares 55.7% margin / 47.1% total, R4 blend 0.25 model / 0.75 DK no-vig,
frozen HCA 2.0819, challenger 2.9, sensitivity band 1.9-3.9 judged on
PRE-BLEND model EVs, EV bar +5%, +40% doubt hold, ML band -179..+199,
caps ML +200 / others +250, one position per (game, cluster), max 3
ranked per game, exclusions per owner law).
Extensions vs the repaired run (snapshot scope): prices 1H Moneyline
(band rule, same as FG ML) and 1H Team Total (team 1H points mean =
team FG points x 0.471 fitted total share; sigma = frozen sig_1h_tt
7.1053 from the repaired run's parameter dict, unchanged). FG totals
and FG team totals were not readably captured and are not priced.
"""
import csv, json, re
from pathlib import Path
from scipy.stats import norm

HERE = Path(__file__).resolve().parent
CAP_CSV = str(HERE / "lines_parsed.csv")
TORVIK = "/home/hatch/workspace/sportsedge/lane_intakes/torvik_morning/2026-12-12.csv"

P = {"sig_m": 12.630004234064014, "sig_t": 17.385991336933994,
     "sig_tt": 10.744646361332919, "s_m": 0.6784434249063401,
     "s_t": 0.47198177499102045, "sig_1h_m": 9.785780951770223,
     "sig_1h_t": 10.304488216897639, "sig_1h_tt": 7.105349855007338}
P["sig_tt"] = 0.60 * P["sig_t"]
P["s_m"] = 0.557
P["s_t"] = 0.471
BLOW_BAND = (20.0, 25.0)
BLOW_CORR = 4.1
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
           "ulm": "louisianamonroe", "umass": "massachusetts",
           "iuindianapolis": "iuindy", "saintmarys": "saintmarys"}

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
    if pa_ is None or pb_ is None:
        return None, None
    ia, ib = imp(pa_), imp(pb_)
    return ia / (ia + ib), ib / (ia + ib)

def means(A, H, hca):
    poss = (A["adjt"] + H["adjt"]) / 2.0
    pa = (A["adjoe"] * H["adjde"] / league_mean) * poss / 100.0 - hca / 2.0
    ph = (H["adjoe"] * A["adjde"] / league_mean) * poss / 100.0 + hca / 2.0
    return pa, ph

def tip_key(t):
    m = re.match(r"(\d{1,2}):(\d{2})\s*([AP]M)", t)
    h, mi, ap = int(m.group(1)), int(m.group(2)), m.group(3)
    if ap == "PM" and h != 12:
        h += 12
    if ap == "AM" and h == 12:
        h = 0
    return h * 60 + mi

cap_rows = list(csv.DictReader(open(CAP_CSV)))
tips = {}
games = {}
counts = {"props_rows": 0, "alt_rows": 0, "bad_rows": 0}
for r in cap_rows:
    tips[r["game"]] = r["tip"]
    mk = r["market"]
    g = games.setdefault(r["game"], {})
    try:
        line = float(r["line"]) if r["line"] not in ("", None) else None
        op = int(r["over_price"]) if r["over_price"] not in ("", None) else None
        up = int(r["under_price"]) if r["under_price"] not in ("", None) else None
    except ValueError:
        counts["bad_rows"] += 1
        continue
    if mk in ("Spread", "Moneyline", "1H Spread", "1H Total", "1H Moneyline"):
        g[mk] = {"line": line, "over": op, "under": up}
    elif mk in ("Team Total", "1H Team Total"):
        g.setdefault(mk, {})[norm_name(r["team"])] = {
            "line": line, "over": op, "under": up, "team": r["team"]}
    else:
        counts["bad_rows"] += 1

def strip_rank(s):
    return re.sub(r"^\d+\s+", "", s).strip()

OUT = []
problems = []
n_excluded_games = 0
n_ml_refused = 0
n_h1ml_refused = 0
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
                      "m1": mh * P["s_m"], "t1": (pa + ph) * P["s_t"],
                      "pa1": pa * P["s_t"], "ph1": ph * P["s_t"]})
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
    # FG spread (line stored as home line)
    if "Spread" in g:
        s = g["Spread"]
        L = s["line"]
        probs = {sn: float(norm.cdf((m[sn]["mh"] + L) / P["sig_m"])) for sn in SCEN}
        nv_h, nv_a = novig_pair(s["over"], s["under"])
        add("FG Spread", f"{home} {L:+g}", L, s["over"], probs, m["frozen"]["mh"], f"side_{home}", True, novig=nv_h)
        add("FG Spread", f"{away} {-L:+g}", -L, s["under"], {sn: 1 - probs[sn] for sn in SCEN}, m["frozen"]["mh"], f"side_{away}", True, novig=nv_a)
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
    # 1H moneyline - band rule on the whole quote (same as FG ML)
    if "1H Moneyline" in g:
        ml = g["1H Moneyline"]
        hp, ap = ml["over"], ml["under"]
        in_band = (hp is not None and ap is not None
                   and ML_BAND[0] <= hp <= ML_BAND[1]
                   and ML_BAND[0] <= ap <= ML_BAND[1])
        probs_h = {sn: float(norm.cdf(m[sn]["m1"] / P["sig_1h_m"])) for sn in SCEN}
        nv_h, nv_a = novig_pair(hp, ap)
        if in_band:
            add("1H Moneyline", f"{home} (1H)", "", hp, probs_h, m["frozen"]["m1"], f"side_{home}", True, novig=nv_h)
            add("1H Moneyline", f"{away} (1H)", "", ap, {sn: 1 - probs_h[sn] for sn in SCEN}, m["frozen"]["m1"], f"side_{away}", True, novig=nv_a)
        else:
            n_h1ml_refused += 1
            if hp is None or ap is None:
                reason = (f"1H ML quote refused: one-sided quote, missing price "
                          f"(home {hp}, away {ap})")
            else:
                reason = (f"1H ML quote refused: price outside band "
                          f"{ML_BAND[0]}..+{ML_BAND[1]} (home {hp}, away {ap})")
            add("1H Moneyline", f"{home} (1H)", "", hp, probs_h, m["frozen"]["m1"], f"side_{home}", True, "refused", reason, novig=nv_h)
            add("1H Moneyline", f"{away} (1H)", "", ap, {sn: 1 - probs_h[sn] for sn in SCEN}, m["frozen"]["m1"], f"side_{away}", True, "refused", reason, novig=nv_a)
    # 1H team totals
    for tm, pk in ((away, "pa1"), (home, "ph1")):
        tt = g.get("1H Team Total", {}).get(norm_name(tm))
        if not tt:
            continue
        probs = {sn: float(norm.cdf((m[sn][pk] - tt["line"]) / P["sig_1h_tt"])) for sn in SCEN}
        nv_o, nv_u = novig_pair(tt["over"], tt["under"])
        add("1H Team Total", f"{tm} Over {tt['line']:g} (1H)", tt["line"], tt["over"], probs, m["frozen"][pk], f"1h_tt_{tm}_over", True, novig=nv_o)
        add("1H Team Total", f"{tm} Under {tt['line']:g} (1H)", tt["line"], tt["under"], {sn: 1 - probs[sn] for sn in SCEN}, m["frozen"][pk], f"1h_tt_{tm}_under", True, novig=nv_u)
    OUT.extend(R)

for r in OUT:
    if "force_status" in r:
        r["status"], r["note"] = r["force_status"], r["force_note"]
        continue
    r["status"], r["note"] = "pass", ""
    if r["excluded_game"]:
        r["status"], r["note"] = "excluded", "excluded team (owner law)"
        continue
    if r["ev_challenger"] is None:
        r["status"], r["note"] = "pass", "price missing in snapshot"
        continue
    cap_price = 200 if "Moneyline" in r["market"] else 250
    if r["dk_price"] > cap_price:
        r["status"], r["note"] = "held", f"price cap (+{cap_price})"
        continue
    if r["ev_challenger"] >= 0.40:
        r["status"], r["note"] = "held", "MODEL_DOUBTED: EV >= +40%"
        continue
    if r["ev_challenger"] >= EV_BAR:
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

with open(HERE / "priced.csv", "w", newline="") as fh:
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
n_1htt_rows = sum(1 for r in OUT if r["market"] == "1H Team Total")
n_1hml_rows = sum(1 for r in OUT if r["market"] == "1H Moneyline")

def fmt_price(p):
    return f"+{p}" if p > 0 else f"{p}"

by_tip = {}
for r in ranked:
    by_tip.setdefault(r["tip"], []).append(r)
lines = ["# CBB Card - Sat Dec 12, 2026 (PAPER / 0u) - 2:42 PM snapshot run, rest of slate", ""]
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
lines.append(f"- 1H ML quotes refused (outside -179..+199 band): {n_h1ml_refused}")
lines.append(f"- Excluded games (Tennessee / Hawaii / Illinois colleges): {n_excluded_games}")
(HERE / "CARD.md").write_text("\n".join(lines) + "\n")

summary = {
    "games_in_snapshot": len(games),
    "games_priced": len(set(r["game"] for r in OUT)),
    "rows_priced": len(OUT),
    "blowout_games": n_blow_games,
    "h1_tt_rows": n_1htt_rows,
    "h1_ml_rows": n_1hml_rows,
    "ranked": [{"game": r["game"], "tip": r["tip"], "market": r["market"],
                "selection": r["selection"], "line": r["line"],
                "dk_price": r["dk_price"],
                "ev_challenger": round(r["ev_challenger"], 4)}
               for r in sorted(ranked, key=lambda x: (tip_key(x["tip"]), -x["ev_challenger"]))],
    "held_doubt": sum(1 for r in held if "MODEL_DOUBTED" in r["note"]),
    "held_sensitivity": sum(1 for r in held if "sensitivity" in r["note"]),
    "held_cap": sum(1 for r in held if "price cap" in r["note"]),
    "held_top3_corr": sum(1 for r in held if "top-3" in r["note"] or "correlated" in r["note"]),
    "held_corr_list": [{"game": r["game"], "market": r["market"], "selection": r["selection"],
                        "dk_price": r["dk_price"], "ev_challenger": round(r["ev_challenger"], 4),
                        "note": r["note"]}
                       for r in held if "top-3" in r["note"] or "correlated" in r["note"]],
    "held_sens_list": [{"game": r["game"], "market": r["market"], "selection": r["selection"],
                        "dk_price": r["dk_price"], "ev_challenger": round(r["ev_challenger"], 4)}
                       for r in held if "sensitivity" in r["note"]],
    "held_doubt_list": [{"game": r["game"], "market": r["market"], "selection": r["selection"],
                         "dk_price": r["dk_price"], "ev_challenger": round(r["ev_challenger"], 4)}
                        for r in held if "MODEL_DOUBTED" in r["note"]],
    "held_cap_list": [{"game": r["game"], "market": r["market"], "selection": r["selection"],
                       "dk_price": r["dk_price"], "ev_challenger": round(r["ev_challenger"], 4)}
                      for r in held if "price cap" in r["note"]],
    "h1ml_refused_quotes": n_h1ml_refused,
    "excluded_games": n_excluded_games,
    "problems": problems,
}
(HERE / "summary.json").write_text(json.dumps(summary, indent=1))
print(json.dumps(summary, indent=1))
