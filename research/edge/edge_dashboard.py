"""SportsEdge EDGE DASHBOARD builder. PAPER / 0u / NON_COUNTED. Research only.

Two kinds of rows, never mixed:
  COMPUTED  — reproduced here from versioned inputs (sportsdataverse ESPN finals + Rocky's DK captures),
              with input SHA-256 in the JSON output.
  REPORTED  — another lane's #57 numbers, carried with the exact comment id; NOT reproduced here.

Computed blocks:
  1. CBB full-game totals, public pace x efficiency model (k=0 current, k=3 shrunk): Brier vs POWER_V1
     no-vig market, calibration error (ECE, 5 bins), flat-1u ROI on the +EV side, and CLV — the model's
     morning-capture pick against the same game's closing capture.
  2. CBB full-game team-total Overs by role, graded on Rocky's closing captures vs ESPN finals. Role
     (away/home, underdog/favourite) is stamped from the closing TEAM-TOTAL LADDER, not the spread row,
     so the Dec 2 close spread/ML perspective defect cannot contaminate it.
"""
import argparse, hashlib, json, math, re, sys
from collections import defaultdict
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "research" / "go_20261205"))
sys.path.insert(0, str(ROOT))
from sportsedge_v5 import devig_power, implied, payout  # noqa: E402  (frozen, read-only)
import cbb_pace_shrinkage as P  # noqa: E402
from sportsedge.odds import dk_capture as C  # noqa: E402

K_SHRUNK = 3  # frozen in research/go_20261205/results/cbb_pace_shrinkage_20261205.json


def wilson(k, n, z=1.96):
    if n == 0:
        return None
    p = k / n; d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(c - h, 4), round(c + h, 4)]


def ece(pairs, bins=5):
    if not pairs:
        return None
    b = defaultdict(list)
    for p, y in pairs:
        b[min(bins - 1, int(p * bins))].append((p, y))
    return round(sum(len(v) * abs(mean(p for p, _ in v) - mean(y for _, y in v)) for v in b.values()) / len(pairs), 4)


def capture_date(path):
    m = re.search(r"_(\d{4})(\d{2})(\d{2})_", Path(path).name)
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"


def espn_index(rows):
    idx = defaultdict(list)
    for r in rows:
        for hn in {P.norm(r["hname"]), P.norm(r["hdisp"])}:
            for an in {P.norm(r["aname"]), P.norm(r["adisp"])}:
                idx[(r["day"].isoformat(), hn, an)].append(r)
    return idx


def find(idx, date, home, away):
    hits = {id(x): (x, False) for x in idx.get((date, P.norm(home), P.norm(away)), [])}
    if not hits:
        hits = {id(x): (x, True) for x in idx.get((date, P.norm(away), P.norm(home)), [])}
    return next(iter(hits.values())) if len(hits) == 1 else (None, None)


def totals_block(walked, mornings, closes):
    idx = espn_index(walked)
    close_tot = {}
    for p in closes:
        rows, _, _ = C.normalize(p)
        for r in rows:
            if r["family"] == "TOTAL" and not r["player"] and C.two_sided(r):
                close_tot[(capture_date(p), P.norm(r["home"]), P.norm(r["away"]))] = r
    out = {}
    for name, k in (("current_k0", 0), (f"shrunk_k{K_SHRUNK}", K_SHRUNK)):
        brier_m, brier_k, calib, roi, clv_pts, clv_beat = [], [], [], [], [], []
        for p in mornings + closes:
            rows, _, _ = C.normalize(p)
            is_close = p in closes
            for r in rows:
                if r["family"] != "TOTAL" or r["player"] or not C.two_sided(r) or r["line"] is None:
                    continue
                g, _sw = find(idx, capture_date(p), r["home"], r["away"])
                if g is None or g["actual"] == r["line"]:
                    continue
                y = 1.0 if g["actual"] > r["line"] else 0.0
                po, _ = devig_power(implied(r["over"]), implied(r["under"]))
                pm = P.p_over(g["proj"][k], r["line"])
                if is_close:
                    brier_m.append((po - y) ** 2); brier_k.append((pm - y) ** 2); calib.append((pm, y))
                    if not r["excluded_at_card_time"]:
                        ev_o = pm * payout(r["over"]) - (1 - pm); ev_u = (1 - pm) * payout(r["under"]) - pm
                        if max(ev_o, ev_u) > 0:
                            over = ev_o >= ev_u
                            roi.append(payout(r["over"] if over else r["under"]) if (y == 1.0) == over else -1.0)
                else:  # morning pick vs same-day close
                    c = close_tot.get((capture_date(p), P.norm(r["home"]), P.norm(r["away"])))
                    if c is None or r["excluded_at_card_time"]:
                        continue
                    ev_o = pm * payout(r["over"]) - (1 - pm); ev_u = (1 - pm) * payout(r["under"]) - pm
                    if max(ev_o, ev_u) <= 0:
                        continue
                    over = ev_o >= ev_u
                    pts = (c["line"] - r["line"]) if over else (r["line"] - c["line"])
                    clv_pts.append(pts); clv_beat.append(pts > 0)
        out[name] = dict(n_close_rows=len(brier_k), brier_model=round(mean(brier_k), 4) if brier_k else None,
                         brier_market_novig=round(mean(brier_m), 4) if brier_m else None, ece_model=ece(calib),
                         roi_pos_ev=dict(n=len(roi), roi=round(mean(roi), 4) if roi else None),
                         clv_morning_to_close=dict(n=len(clv_pts), mean_pts=round(mean(clv_pts), 3) if clv_pts else None,
                                                   beat_close=round(mean(clv_beat), 4) if clv_beat else None,
                                                   beat_close_ci95=wilson(sum(clv_beat), len(clv_beat))))
    return out


def tt_role_block(walked, closes):
    idx = espn_index(walked)
    cells = defaultdict(list)
    skipped = defaultdict(int)
    for p in closes:
        rows, _, _ = C.normalize(p)
        games = defaultdict(list)
        for r in rows:
            games[r["game"]].append(r)
        for gr in games.values():
            tts = {r["team"]: r for r in gr if r["family"] == "TEAM_TOTAL" and r["line"] is not None and C.two_sided(r)}
            home, away = gr[0]["home"], gr[0]["away"]
            if home not in tts or away not in tts:
                skipped["no_tt_pair"] += 1; continue
            if tts[home]["line"] == tts[away]["line"]:
                skipped["tt_ladder_tie_no_role"] += 1; continue
            if gr[0]["excluded_at_card_time"]:
                skipped["pricing_exclusion"] += 1; continue
            g, swapped = find(idx, capture_date(p), home, away)
            if g is None:
                skipped["no_espn_final"] += 1; continue
            pts = {home: g["apts"] if swapped else g["hpts"], away: g["hpts"] if swapped else g["apts"]}
            dog = home if tts[home]["line"] < tts[away]["line"] else away
            for team, side in ((home, "home"), (away, "away")):
                r = tts[team]
                if pts[team] == r["line"]:
                    continue
                role = "underdog" if team == dog else "favourite"
                won = pts[team] > r["line"]
                over_ret = payout(r["over"]) if won else -1.0
                under_ret = payout(r["under"]) if not won else -1.0
                for key in (f"over_{side}_{role}", f"over_{side}", f"over_{role}", "over_all"):
                    cells[key].append((over_ret, won))
                cells["under_all"].append((under_ret, not won))
    res = {}
    for k, v in sorted(cells.items()):
        w = sum(1 for _, x in v if x)
        res[k] = dict(n=len(v), wins=w, win_rate=round(w / len(v), 4), win_rate_ci95=wilson(w, len(v)),
                      roi=round(mean(r for r, _ in v), 4))
    res["skipped"] = dict(skipped)
    return res


REPORTED = [  # (sport, market, metric text, status, next test, kill/keep, #57 comment id)
    ("CBB", "All graded card rows", "n=1,205, ROI -3.27% [CI -13.3, +6.6]; sides beat close 42.1%", "NO EDGE",
     "keep grading", "KEEP MEASURING", "7431218320"),
    ("CBB", "FG team-total Overs, away underdog", "n=74, 52-22, ROI +45.5% [CI +17.5, +74.0] (exploratory, in-pool)",
     "HYPOTHESIS (prereg #669)", "forward from Dec 5: first 75 rows", "KILL if ROI <= +5% or win <= 56%", "7431226715"),
    ("CBB", "Operative probabilities (Torvik->v5)", "Brier 0.2483 vs market 0.2438; Platt halves ECE 0.102->0.052",
     "MARKET BETTER", "report Platt on cards", "KEEP (reporting only)", "7394495628"),
    ("CBB", "v2.4 challenger", "holdout Brier 0.2540 vs operative+Platt 0.2512 vs market 0.2472", "NOT VALIDATED",
     "none (do not retest same window)", "RETIRED", "7394729217"),
    ("CBB", "Dec 4 card disagreement buckets", "n=71, ROI -4.13% [-37.7, +33.7]; model/market Brier .2704/.2533",
     "NO EDGE", "keep grading", "KEEP MEASURING", "7431213465"),
    ("CFB", "Blend vs close (542 games, 344 lined)", "Brier gaps ML +.0035, spread +.0071, total +.0073 (CIs incl 0); "
     "total MAE gap +.32 [.03,.62] favours book", "MARKET BETTER", "ML mid-favourites n=74 collect", "KEEP MEASURING",
     "7431226715"),
    ("CFB", "Team totals", "Over-leans 49.7% hit; Brier worse than coin flip", "NO EDGE", "-", "KILL", "7431226715"),
    ("NFL", "Projection layer (2024-26 walk-forward)", "market beats layer on every metric every season; win ECE "
     "0.063-0.086 vs 0.051-0.065", "MARKET BETTER", "props need DK history (none)", "RESEARCH ONLY", "7396540503"),
    ("ALL", "CLV ledger (Rocky)", "2,472 pairs: 40.7% beat close, mean -0.07pp; NFL 1,136 / CBB 1,094 / PGA 40 / CFB 0",
     "DRIFT ONLY (not card CLV)", "re-check 40 Dec 2 CBB close pairs (away perspective)", "KEEP", "7431226715"),
    ("PGA", "All markets", "no free historical market; matchups permanently rejected", "NO EVIDENCE",
     "build SG history source", "-", "7431218320"),
    ("MLB", "All markets", "no captures until late March 2027", "NOT STARTED", "pipeline backtest", "-", "-"),
]


def render(comp):
    t, tt = comp["cbb_totals"], comp["cbb_tt_roles"]
    L = ["## EDGE DASHBOARD — SportsEdge (PAPER / 0u / NON_COUNTED) — built " + comp["built_utc"], "",
         "COMPUTED = reproduced in this run from versioned inputs (SHA-256 in the JSON). REPORTED = another lane's "
         "#57 number, carried with its comment id, not reproduced here.", "",
         "| Sport | Market | n | ROI | CLV | Brier model / market | Calib. ECE | Status | Next test | Kill/keep | Source |",
         "|---|---|---:|---|---|---|---|---|---|---|---|"]
    for name, lab in (("current_k0", "FG totals, public pace model (k=0)"),
                      (f"shrunk_k{K_SHRUNK}", f"FG totals, pace shrinkage k={K_SHRUNK}")):
        b = t[name]; c = b["clv_morning_to_close"]
        L.append(f"| CBB | {lab} | {b['n_close_rows']} | {b['roi_pos_ev']['roi']:+.1%} (n={b['roi_pos_ev']['n']}) | "
                 f"{c['mean_pts']:+.2f} pts, beat {c['beat_close']:.0%} {c['beat_close_ci95']} (n={c['n']}) | "
                 f"{b['brier_model']:.4f} / {b['brier_market_novig']:.4f} | {b['ece_model']} | MARKET BETTER | "
                 f"none on totals until Brier gap closes | KILL as pricing input; keep shrinkage as component | COMPUTED |")
    for key, lab in (("over_away_underdog", "FG TT Over, away underdog (Dec 2-4 closes)"),
                     ("over_away", "FG TT Over, away"), ("over_underdog", "FG TT Over, underdog"),
                     ("over_all", "FG TT Over, all"), ("under_all", "FG TT Under, all")):
        b = tt.get(key)
        if not b:
            continue
        L.append(f"| CBB | {lab} | {b['n']} | {b['roi']:+.1%} | n/a | n/a | n/a | "
                 f"win {b['win_rate']:.1%} {b['win_rate_ci95']} | #669 forward from Dec 5 | "
                 f"{'see #669 kill rule' if 'underdog' in key and 'away' in key else 'measure'} | COMPUTED |")
    for s, m, metric, status, nxt, kk, cid in REPORTED:
        L.append(f"| {s} | {m} | {metric} |  |  |  |  | {status} | {nxt} | {kk} | REPORTED {cid} |")
    return "\n".join(L)


def run(data_dir, mornings, closes):
    from datetime import datetime, timezone
    walked = P.walk(P.load_games(Path(data_dir) / "mbb_tb_2027.parquet", Path(data_dir) / "mbb_sched_2027.parquet"),
                    P.season_league(P.load_games(Path(data_dir) / "mbb_tb_2026.parquet",
                                                 Path(data_dir) / "mbb_sched_2026.parquet")), ks=(0, K_SHRUNK))
    comp = dict(status="RESEARCH_ONLY_PAPER_0U_NON_COUNTED", built_utc=datetime.now(timezone.utc).isoformat()[:16] + "Z",
                cbb_totals=totals_block(walked, mornings, closes), cbb_tt_roles=tt_role_block(walked, closes),
                inputs_sha256={Path(p).name: hashlib.sha256(Path(p).read_bytes()).hexdigest()
                               for p in mornings + closes + [str(Path(data_dir) / f"mbb_{x}_{s}.parquet")
                                                            for x in ("tb", "sched") for s in (2026, 2027)]})
    comp["markdown"] = render(comp)
    return comp


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--morning", nargs="+", required=True)
    ap.add_argument("--close", nargs="+", required=True)
    ap.add_argument("--out")
    a = ap.parse_args()
    r = run(a.data_dir, a.morning, a.close)
    if a.out:
        Path(a.out).write_text(json.dumps(r, indent=2, sort_keys=True) + "\n")
    print(r["markdown"])
