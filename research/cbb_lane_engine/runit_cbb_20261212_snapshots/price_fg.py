#!/usr/bin/env python3
"""FG-markets extension of the Dec 12, 2026 snapshot run.
Prices FG Total, FG Team Total, FG Moneyline from Rocky's own DK
capture (capture_fg_markets_1447.txt, 2:46-2:48 PM CT, pre-tip for all
46 games) with the IDENTICAL repaired machinery as price_snapshots.py /
price_repaired.py: frozen HCA 2.0819, challenger 2.9, sensitivity band
1.9-3.9 judged PRE-BLEND, blowout +4.1 in the projected 20-25 margin
band, FG TT sigma = 0.60 x total sigma, blend 0.25 model / 0.75 DK
no-vig, EV bar +5%, +40% doubt hold, ML band -179..+199 (whole quote
refused outside), caps ML +200 / others +250, one position per
(game, cluster), max 3 ranked per game ACROSS BOTH RUNS COMBINED.
Cross-run correlation: an FG total/TT candidate that correlates with an
already-ranked 1H play in the same game (FG TT same team+direction, or
FG Total same direction, vs a ranked 1H Team Total) - the WEAKER of the
pair is held as correlated and reported, never silently dropped.
PAPER / 0u. Tips and display names are taken from the existing run's
priced.csv so the merged card is consistent.
"""
import csv, json, re
from pathlib import Path
from scipy.stats import norm

HERE = Path(__file__).resolve().parent
CAP_TXT = str(HERE / "capture_fg_markets_1447.txt")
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
EXCLUDED_GAMES = {"Northwestern @ Michigan", "DePaul @ Saint Louis",
                  "IU Indianapolis @ Loyola Chicago",
                  "Southern Illinois @ Little Rock", "SE Louisiana @ Hawaii"}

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

def gkey(away, home):
    return (norm_name(away), norm_name(home))

# ---------- existing run: tips, display names, ranked plays ----------
existing = list(csv.DictReader(open(HERE / "priced.csv")))
tip_map = {}
disp_map = {}
for r in existing:
    a, h = r["game"].split(" @ ")
    tip_map[gkey(a, h)] = r["tip"]
    disp_map[gkey(a, h)] = r["game"]
exist_ranked = []
for r in existing:
    if r["status"] != "ranked":
        continue
    a, h = r["game"].split(" @ ")
    sel = r["selection"]
    tm = a if sel.startswith(a) else h
    direction = "under" if " Under " in f" {sel} " else "over"
    exist_ranked.append({"game": r["game"], "tip": r["tip"],
                         "market": r["market"], "selection": sel,
                         "dk_price": int(r["dk_price"]),
                         "ev_challenger": float(r["ev_challenger"]),
                         "team": tm, "direction": direction,
                         "displaced": False})

# ---------- parse Rocky's FG capture ----------
LINE_RE = re.compile(
    r"^(?P<away>.+?) @ (?P<home>.+?) — (?P<tip>\d{1,2}:\d{2} [AP]M) \| "
    r"Total (?P<tot>[\d.]+): O (?P<to>[+-]?\d+) / U (?P<tu>[+-]?\d+) \| "
    r"ML: (?P<ml>.+?) \| TT: (?P<tt>.*)$")
TT_RE = re.compile(
    r"^.+? (?P<l1>[\d.]+) O (?P<o1>[+-]?\d+) / U (?P<u1>[+-]?\d+); "
    r".+? (?P<l2>[\d.]+) O (?P<o2>[+-]?\d+) / U (?P<u2>[+-]?\d+)$")

cap_games = []
parse_problems = []
for raw in open(CAP_TXT):
    line = raw.strip()
    if not line or line.startswith("DraftKings") or line.startswith("Markets") \
            or line.startswith("Format"):
        continue
    m = LINE_RE.match(line)
    if not m:
        parse_problems.append(f"unparsed capture line: {line[:80]}")
        continue
    d = m.groupdict()
    ml_raw = d["ml"]
    if "NOT LISTED" in ml_raw:
        ml_a = int(re.search(r"([+-]?\d+)", ml_raw).group(1))
        ml_h = None
    else:
        pa_, ph_ = [x.strip() for x in ml_raw.split("/")]
        ml_a, ml_h = int(pa_), int(ph_)
    tm = TT_RE.match(d["tt"])
    if not tm:
        parse_problems.append(f"unparsed TT segment: {line[:80]}")
        continue
    t = tm.groupdict()
    cap_games.append({
        "away": d["away"], "home": d["home"], "tip_cap": d["tip"],
        "total": {"line": float(d["tot"]), "over": int(d["to"]),
                  "under": int(d["tu"])},
        "ml": {"away": ml_a, "home": ml_h},
        "tt": {norm_name(d["away"]): {"line": float(t["l1"]),
                                      "over": int(t["o1"]),
                                      "under": int(t["u1"]),
                                      "team": d["away"]},
               norm_name(d["home"]): {"line": float(t["l2"]),
                                      "over": int(t["o2"]),
                                      "under": int(t["u2"]),
                                      "team": d["home"]}}})

# ---------- price FG markets ----------
OUT = []
problems = list(parse_problems)
n_excluded_games = 0
n_ml_refused = 0
for cg in sorted(cap_games,
                 key=lambda x: tip_key(tip_map.get(gkey(x["away"], x["home"]),
                                                   x["tip_cap"]))):
    away, home = cg["away"], cg["home"]
    k = gkey(away, home)
    game = disp_map.get(k, f"{away} @ {home}")
    tip = tip_map.get(k, cg["tip_cap"])
    try:
        A, H = team(away), team(home)
    except KeyError as e:
        problems.append(str(e))
        continue
    excl = (game in EXCLUDED_GAMES or away in EXCLUDED_EXACT
            or home in EXCLUDED_EXACT or away in ILLINOIS_COLLEGES
            or home in ILLINOIS_COLLEGES)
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
        m[sn].update({"mh": ph - pa, "tot": pa + ph})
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
    # FG moneyline - band rule on the whole quote
    ml = cg["ml"]
    hp, ap = ml["home"], ml["away"]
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
    t = cg["total"]
    probs = {sn: float(norm.cdf((m[sn]["tot"] - t["line"]) / P["sig_t"])) for sn in SCEN}
    nv_o, nv_u = novig_pair(t["over"], t["under"])
    add("FG Total", f"Over {t['line']:g}", t["line"], t["over"], probs, m["frozen"]["tot"], "total_over", False, novig=nv_o)
    add("FG Total", f"Under {t['line']:g}", t["line"], t["under"], {sn: 1 - probs[sn] for sn in SCEN}, m["frozen"]["tot"], "total_under", False, novig=nv_u)
    # FG team totals
    for tm, pk in ((away, "pa"), (home, "ph")):
        tt = cg["tt"].get(norm_name(tm))
        if not tt:
            continue
        probs = {sn: float(norm.cdf((m[sn][pk] - tt["line"]) / P["sig_tt"])) for sn in SCEN}
        nv_o, nv_u = novig_pair(tt["over"], tt["under"])
        add("FG Team Total", f"{tm} Over {tt['line']:g}", tt["line"], tt["over"], probs, m["frozen"][pk], f"tt_{tm}_over", True, novig=nv_o)
        add("FG Team Total", f"{tm} Under {tt['line']:g}", tt["line"], tt["under"], {sn: 1 - probs[sn] for sn in SCEN}, m["frozen"][pk], f"tt_{tm}_under", True, novig=nv_u)
    OUT.extend(R)

# ---------- status assignment (same gates as the snapshot run) ----------
for r in OUT:
    if "force_status" in r:
        r["status"], r["note"] = r["force_status"], r["force_note"]
        continue
    r["status"], r["note"] = "pass", ""
    if r["excluded_game"]:
        r["status"], r["note"] = "excluded", "excluded team (owner law)"
        continue
    if r["ev_challenger"] is None:
        r["status"], r["note"] = "pass", "price missing in capture"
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

# one position per (game, cluster) within the FG run
cands = [r for r in OUT if r["status"] == "candidate"]
best = {}
for r in cands:
    kk = (r["game"], r["cluster"])
    if kk not in best or r["ev_challenger"] > best[kk]["ev_challenger"]:
        best[kk] = r
for r in cands:
    if best[(r["game"], r["cluster"])] is not r:
        r["status"], r["note"] = "held", "correlated duplicate of ranked position"

# ---------- cross-run correlation vs already-ranked 1H plays ----------
def fg_family(r):
    """Correlation family of an FG candidate vs a ranked 1H TT play."""
    if r["market"] == "FG Team Total":
        tm = r["selection"].rsplit(" Over ", 1)[0].rsplit(" Under ", 1)[0]
        d = "under" if " Under " in f" {r['selection']} " else "over"
        return ("tt", tm, d)
    if r["market"] == "FG Total":
        d = "under" if r["selection"].startswith("Under") else "over"
        return ("gtotal", None, d)
    return None

def conflicts(fg, er):
    fam = fg_family(fg)
    if fam is None:
        return False
    if fam[0] == "tt":
        return fam[1] == er["team"] and fam[2] == er["direction"]
    return fam[2] == er["direction"]

displacements = []
new_ranked = []
for r in [x for x in OUT if x["status"] == "candidate"]:
    conf = [er for er in exist_ranked
            if er["game"] == r["game"] and not er["displaced"]
            and conflicts(r, er)]
    if not conf:
        new_ranked.append(r)
        continue
    er = conf[0]
    if r["ev_challenger"] <= er["ev_challenger"]:
        r["status"] = "held"
        r["note"] = (f"correlated duplicate of ranked position "
                     f"(ranked 1H play: {er['selection']} EV "
                     f"{er['ev_challenger']:+.1%})")
    else:
        er["displaced"] = True
        displacements.append({"game": r["game"], "fg": r["selection"],
                              "fg_ev": r["ev_challenger"],
                              "h1": er["selection"],
                              "h1_ev": er["ev_challenger"]})
        new_ranked.append(r)

# max 3 ranked per game across BOTH runs combined
by_game = {}
for r in new_ranked:
    by_game.setdefault(r["game"], []).append(r)
final_new = []
for game, rs in by_game.items():
    slots = 3 - sum(1 for er in exist_ranked
                    if er["game"] == game and not er["displaced"])
    rs.sort(key=lambda x: -x["ev_challenger"])
    final_new.extend(rs[:slots])
    for r in rs[slots:]:
        r["status"], r["note"] = "held", "outside top-3 per game"
for r in final_new:
    r["status"] = "ranked"

with open(HERE / "priced_fg.csv", "w", newline="") as fh:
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

# ---------- merged CARD.md ----------
def fmt_price(p):
    return f"+{p}" if p > 0 else f"{p}"

all_ranked = []
for er in exist_ranked:
    if not er["displaced"]:
        all_ranked.append({"game": er["game"], "tip": er["tip"],
                           "market": er["market"], "selection": er["selection"],
                           "dk_price": er["dk_price"],
                           "ev_challenger": er["ev_challenger"]})
for r in final_new:
    all_ranked.append({"game": r["game"], "tip": r["tip"],
                       "market": r["market"], "selection": r["selection"],
                       "dk_price": r["dk_price"],
                       "ev_challenger": r["ev_challenger"]})
by_tip = {}
for r in all_ranked:
    by_tip.setdefault(r["tip"], []).append(r)
lines = ["# CBB Card - Sat Dec 12, 2026 (PAPER / 0u) - rest of slate, FULL card "
         "(2:42 PM snapshots + 2:46 PM FG capture)", ""]
for tip in sorted(by_tip, key=tip_key):
    lines.append(f"## Tip {tip} CT")
    lines.append("```")
    for r in sorted(by_tip[tip], key=lambda x: -x["ev_challenger"]):
        lines.append(f"{r['game']} - {r['market']}: {r['selection']} ({fmt_price(r['dk_price'])}) EV {r['ev_challenger']:+.1%}")
    lines.append("```")
    lines.append("")
held_fg = [r for r in OUT if r["status"] == "held"]
lines.append("## Held / excluded counts (both runs)")
lines.append(f"- Held by +40% doubt rule: {sum(1 for r in held_fg if 'MODEL_DOUBTED' in r['note'])}")
lines.append(f"- Held by HCA sensitivity: {2 + sum(1 for r in held_fg if 'sensitivity' in r['note'])} (2 snapshot run + {sum(1 for r in held_fg if 'sensitivity' in r['note'])} FG run)")
lines.append(f"- Held by price cap: {sum(1 for r in held_fg if 'price cap' in r['note'])}")
lines.append(f"- Held (top-3 / correlated): {sum(1 for r in held_fg if 'top-3' in r['note'] or 'correlated' in r['note']) + len(displacements)}")
for dp in displacements:
    lines.append(f"  - DISPLACED: {dp['game']} - ranked 1H play {dp['h1']} (EV {dp['h1_ev']:+.1%}) held as correlated; stronger FG play {dp['fg']} (EV {dp['fg_ev']:+.1%}) ranked instead")
lines.append(f"- FG ML quotes refused (outside -179..+199 band or one-sided): {n_ml_refused}")
lines.append("- 1H ML quotes refused (snapshot run): 30")
lines.append(f"- Excluded games (Tennessee / Hawaii / Illinois colleges): {n_excluded_games}")
(HERE / "CARD.md").write_text("\n".join(lines) + "\n")

summary = {
    "games_in_capture": len(cap_games),
    "games_priced": len(set(r["game"] for r in OUT)),
    "rows_priced_fg": len(OUT),
    "new_ranked": [{"game": r["game"], "tip": r["tip"], "market": r["market"],
                    "selection": r["selection"], "line": r["line"],
                    "dk_price": r["dk_price"],
                    "ev_challenger": round(r["ev_challenger"], 4)}
                   for r in sorted(final_new, key=lambda x: (tip_key(x["tip"]), -x["ev_challenger"]))],
    "displacements": displacements,
    "held_doubt": sum(1 for r in held_fg if "MODEL_DOUBTED" in r["note"]),
    "held_sensitivity_fg": sum(1 for r in held_fg if "sensitivity" in r["note"]),
    "held_cap": sum(1 for r in held_fg if "price cap" in r["note"]),
    "held_top3_corr_fg": sum(1 for r in held_fg if "top-3" in r["note"] or "correlated" in r["note"]),
    "held_fg_list": [{"game": r["game"], "market": r["market"],
                      "selection": r["selection"], "dk_price": r["dk_price"],
                      "ev_challenger": round(r["ev_challenger"], 4),
                      "note": r["note"]} for r in held_fg],
    "fg_ml_refused_quotes": n_ml_refused,
    "excluded_games": n_excluded_games,
    "total_ranked_card": len(all_ranked),
    "problems": problems,
}
(HERE / "summary_fg.json").write_text(json.dumps(summary, indent=1))
print(json.dumps(summary, indent=1))
