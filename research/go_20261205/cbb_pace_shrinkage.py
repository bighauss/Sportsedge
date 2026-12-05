"""CBB pace shrinkage backtest (owner GO Dec 5 2026). PAPER / 0u / NON_COUNTED. Research only.

Follows research/go_20261205/PREREGISTRATION.md item 1. Inputs are free public sportsdataverse ESPN
parquets (path given on the command line, SHA-256 recorded) and DraftKings totals that Rocky posted on
issue #57. No production runner, SD, blend weight or frozen-engine change. The frozen engine is
imported read-only for POWER_V1 de-vig.
"""
import argparse, csv, hashlib, json, math, random, re, sys
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
from sportsedge_v5 import devig_power, implied, payout  # noqa: E402  (frozen, read-only)

K_GRID = (0, 1, 2, 3, 4, 6, 8, 12, 16, 24)
SD_TOTAL = 17.0          # models/cbb/cbb_pricing.py DEFAULTS["sd_total"], unchanged
EARLY_MAX_GAMES = 5
MIN_LEAGUE_GAMES = 100
SEED = 20261205
CT = timezone(timedelta(hours=-6))


# ---------------------------------------------------------------- pure math (unit tested)
def possessions(fga, oreb, tov, fta):
    return fga - oreb + tov + 0.475 * fta


def per40(poss, periods):
    ot = max(0, int(periods) - 2)
    return poss * 40.0 / (40.0 + 5.0 * ot)


def shrink(raw, n, league, k):
    """Weighted toward league by k pseudo-games. k = 0 or n = 0 behave as documented."""
    if n == 0:
        return league
    return (n * raw + k * league) / (n + k)


def project_total(h, a, lg_pace, lg_eff, k):
    """h/a: dict(n, pace, ortg, drtg) strictly-prior means; returns projected total."""
    ph = shrink(h["pace"], h["n"], lg_pace, k)
    pa = shrink(a["pace"], a["n"], lg_pace, k)
    oh = h["ortg"] if h["n"] else lg_eff
    oa = a["ortg"] if a["n"] else lg_eff
    dh = h["drtg"] if h["n"] else lg_eff
    da = a["drtg"] if a["n"] else lg_eff
    pace = ph + pa - lg_pace
    return pace * ((oh + da - lg_eff) + (oa + dh - lg_eff))


def p_over(total, line, sd=SD_TOTAL):
    return 0.5 * math.erfc((line - total) / (sd * math.sqrt(2)))


def cluster_bootstrap(diffs_by_cluster, reps=2000, seed=SEED, level=0.95):
    """Mean of per-row diffs, resampling whole clusters. Refuses fewer than 5 clusters."""
    keys = sorted(diffs_by_cluster)
    if len(keys) < 5:
        raise ValueError("FEWER_THAN_5_CLUSTERS")
    rng = random.Random(seed)
    tot = sum(sum(v) for v in diffs_by_cluster.values())
    cnt = sum(len(v) for v in diffs_by_cluster.values())
    stats = []
    for _ in range(reps):
        s = c = 0
        for _k in keys:
            v = diffs_by_cluster[keys[rng.randrange(len(keys))]]
            s += sum(v); c += len(v)
        stats.append(s / c)
    stats.sort()
    lo = stats[int((1 - level) / 2 * reps)]
    hi = stats[int((1 + level) / 2 * reps) - 1]
    return dict(mean=tot / cnt, lo=lo, hi=hi, level=level, clusters=len(keys), n=cnt)


# ---------------------------------------------------------------- data
def load_games(tb_path, sched_path):
    import pandas as pd
    tb = pd.read_parquet(tb_path)
    sc = pd.read_parquet(sched_path)[["game_id", "status_period", "neutral_site", "status_type_completed"]]
    per = {int(r.game_id): (r.status_period, bool(r.neutral_site), bool(r.status_type_completed))
           for r in sc.itertuples()}
    by = defaultdict(dict)
    for r in tb.itertuples():
        by[int(r.game_id)][r.team_home_away] = r
    games = []
    for gid, sides in by.items():
        if set(sides) != {"home", "away"} or gid not in per:
            continue
        periods, neutral, done = per[gid]
        if not done or periods is None or periods != periods or int(periods) < 2:
            continue
        h, a = sides["home"], sides["away"]
        try:
            vals = [float(x) for x in (h.field_goals_attempted, h.offensive_rebounds, h.total_turnovers,
                                       h.free_throws_attempted, a.field_goals_attempted, a.offensive_rebounds,
                                       a.total_turnovers, a.free_throws_attempted, h.team_score, a.team_score)]
        except (TypeError, ValueError):
            continue
        if any(not math.isfinite(v) for v in vals):
            continue
        ph = possessions(*vals[0:4]); pa = possessions(*vals[4:8])
        gp = (ph + pa) / 2
        if gp <= 40 or vals[8] <= 0 or vals[9] <= 0:
            continue
        tip = h.game_date_time.to_pydatetime().astimezone(timezone.utc)
        games.append(dict(id=gid, tip=tip, day=tip.astimezone(CT).date(), periods=int(periods), neutral=neutral,
                          home=int(h.team_id), away=int(a.team_id), hpts=vals[8], apts=vals[9],
                          pace=per40(gp, periods), hppp=vals[8] / gp, appp=vals[9] / gp,
                          hname=str(h.team_location), aname=str(a.team_location),
                          hdisp=str(h.team_display_name), adisp=str(a.team_display_name)))
    games.sort(key=lambda g: (g["tip"], g["id"]))
    return games


def season_league(games):
    return mean(g["pace"] for g in games), mean((g["hppp"] + g["appp"]) / 2 for g in games)


def walk(games, prior_league, ks=K_GRID):
    """Strictly-prior-DATE as-of projections for every k. Same-day games never see each other."""
    acc = defaultdict(lambda: dict(n=0, pace=0.0, of=0.0, df=0.0))
    lg = dict(n=0, pace=0.0, eff=0.0)
    out = []
    i = 0
    while i < len(games):
        day = games[i]["day"]; j = i
        while j < len(games) and games[j]["day"] == day:
            j += 1
        if lg["n"] >= MIN_LEAGUE_GAMES:
            lgp, lge = lg["pace"] / lg["n"], lg["eff"] / (2 * lg["n"])
        else:
            lgp, lge = prior_league
        for g in games[i:j]:
            snap = {}
            for side in ("home", "away"):
                s = acc[g[side]]
                snap[side] = dict(n=s["n"], pace=s["pace"] / s["n"] if s["n"] else 0.0,
                                  ortg=s["of"] / s["n"] if s["n"] else 0.0, drtg=s["df"] / s["n"] if s["n"] else 0.0)
            proj = {k: project_total(snap["home"], snap["away"], lgp, lge, k) for k in ks}
            out.append(dict(g, nh=snap["home"]["n"], na=snap["away"]["n"], proj=proj, actual=g["hpts"] + g["apts"]))
        for g in games[i:j]:
            for side, of, df in (("home", g["hppp"], g["appp"]), ("away", g["appp"], g["hppp"])):
                s = acc[g[side]]; s["n"] += 1; s["pace"] += g["pace"]; s["of"] += of; s["df"] += df
            lg["n"] += 1; lg["pace"] += g["pace"]; lg["eff"] += g["hppp"] + g["appp"]
        i = j
    return out


def both_seen(rows):
    return [r for r in rows if r["nh"] >= 1 and r["na"] >= 1]


def mae(rows, k):
    return mean(abs(r["proj"][k] - r["actual"]) for r in rows)


def paired(rows, k_new, k_old=0, level=0.95):
    by = defaultdict(list)
    for r in rows:
        by[r["day"].isoformat()].append(abs(r["proj"][k_new] - r["actual"]) - abs(r["proj"][k_old] - r["actual"]))
    return cluster_bootstrap(by, level=level)


# ---------------------------------------------------------------- market (DK totals from #57 captures)
EXCLUDED_COLLEGE = re.compile(r"\b(tennessee volunteers)\b|^tennessee$|\billinois\b|northwestern( wildcats)?$|"
                              r"\bbradley\b|\bdepaul\b|loyola chicago|loyola-chicago|chicago state|\bsiue\b|"
                              r"southern illinois|\buic\b|illinois-chicago", re.I)


# Explicit DK -> ESPN location aliases, reviewed by hand against the ESPN 2027 team list (Dec 5 2026).
ALIASES = {"miami fl": "miami", "queens nc": "queens university", "umkc": "kansas city",
           "se missouri state": "southeast missouri state", "alcorn": "alcorn state", "liu": "long island university",
           "fiu": "florida international", "etsu": "east tennessee state", "appalachian state": "app state",
           "usc upstate": "south carolina upstate", "albany ny": "ualbany", "saint thomas mn": "saint thomas",
           "a and m corpus christi": "texas a and m corpus christi", "illinois chicago": "uic",
           "nicholls state": "nicholls"}


def norm(s):
    s = s.lower().replace("&", " and ").replace("'", "").replace(".", " ")
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    s = re.sub(r"^(st|saint) ", "saint ", s)      # leading St. = Saint (St. Bonaventure, St. Thomas)
    s = re.sub(r" st$", " state", s)              # trailing St. = State (Ohio St.)
    return ALIASES.get(s, s)


def read_dk_totals(paths):
    """Return rows: dict(date, home, away, line, over, under, source). FG Total only."""
    rows = []
    for path in paths:
        name = Path(path).name
        with open(path, newline="", encoding="utf-8-sig") as f:
            rd = csv.DictReader(f)
            for r in rd:
                if "capture_time_ct" in rd.fieldnames:          # Rocky/Muse standard format, HOME perspective
                    if r["market"] != "Total" or r["player"]:
                        continue
                    away, home = [x.strip() for x in r["game"].split(" @ ")]
                    md = re.search(r"_(\d{4})(\d{2})(\d{2})_", name)
                    date = f"{md.group(1)}-{md.group(2)}-{md.group(3)}" if md else None
                    rows.append(dict(date=date, home=home, away=away, line=float(r["line"]),
                                     over=int(r["over_price"]), under=int(r["under_price"]), source=name))
                else:                                           # repo operator transcripts
                    if r.get("market") != "TOTAL" or r.get("period", "FG") not in ("FG", ""):
                        continue
                    if r.get("section", "main") not in ("main", ""):
                        continue
                    tip = r.get("tip_utc") or ""
                    date = (datetime.fromisoformat(tip.replace("Z", "+00:00")).astimezone(CT).date().isoformat()
                            if tip else "2026-11-21")
                    rows.append(dict(date=date, home=r["home"].strip(), away=r["away"].strip(), line=float(r["line"]),
                                     over=int(r["price_a"]), under=int(r["price_b"]), source=name))
    # duplicate identities are dropped entirely, never first-copy-wins
    cnt = defaultdict(int)
    for r in rows:
        cnt[(r["date"], norm(r["home"]), norm(r["away"]))] += 1
    return [r for r in rows if cnt[(r["date"], norm(r["home"]), norm(r["away"]))] == 1], \
        sum(1 for v in cnt.values() if v > 1)


def join_market(dk, rows):
    idx = defaultdict(list)
    for r in rows:
        for hn in {norm(r["hname"]), norm(r["hdisp"])}:
            for an in {norm(r["aname"]), norm(r["adisp"])}:
                idx[(r["day"].isoformat(), hn, an)].append(r)
    joined, unmatched, swapped = [], [], 0
    for q in dk:
        hits = {id(x): x for x in idx.get((q["date"], norm(q["home"]), norm(q["away"])), [])}
        if not hits:   # totals are side-symmetric; accept ESPN listing the pair the other way round, and count it
            hits = {id(x): x for x in idx.get((q["date"], norm(q["away"]), norm(q["home"])), [])}
            swapped += bool(hits)
        if len(hits) != 1:
            unmatched.append(f'{q["date"]} {q["away"]} @ {q["home"]} ({"ambiguous" if hits else "no ESPN match"})')
            continue
        joined.append((q, next(iter(hits.values()))))
    return joined, unmatched, swapped


def market_eval(joined, k_star):
    out = dict(n_games=len(joined))
    arms = {"current_k0": 0, f"shrunk_k{k_star}": k_star}
    brier = defaultdict(list); roi = defaultdict(list); maes = defaultdict(list)
    excluded = 0
    for q, r in joined:
        act = r["actual"]
        maes["market_line"].append(abs(q["line"] - act))
        for name, k in arms.items():
            maes[name].append(abs(r["proj"][k] - act))
        if act == q["line"]:
            continue
        y = 1.0 if act > q["line"] else 0.0
        po, _ = devig_power(implied(q["over"]), implied(q["under"]))
        brier["market_novig"].append((po - y) ** 2)
        bad = bool(EXCLUDED_COLLEGE.search(r["hdisp"]) or EXCLUDED_COLLEGE.search(r["adisp"]))
        excluded += bad
        for name, k in arms.items():
            p = p_over(r["proj"][k], q["line"])
            brier[name].append((p - y) ** 2)
            if bad:
                continue
            ev_o = p * payout(q["over"]) - (1 - p)
            ev_u = (1 - p) * payout(q["under"]) - p
            if max(ev_o, ev_u) > 0:
                win = (y == 1.0) if ev_o >= ev_u else (y == 0.0)
                roi[name].append(payout(q["over"] if ev_o >= ev_u else q["under"]) if win else -1.0)
    out["mae_vs_actual_total"] = {k: round(mean(v), 3) for k, v in maes.items()}
    out["brier_over"] = {k: round(mean(v), 4) for k, v in brier.items()}
    out["n_decided"] = len(brier["market_novig"])
    out["flat_1u_roi_positive_ev_side"] = {k: dict(n=len(v), roi=round(mean(v), 4) if v else None) for k, v in roi.items()}
    out["excluded_from_roi_pricing_exclusions"] = excluded
    return out


def run(dl, dk_paths):
    seasons = {}
    for s in (2024, 2025, 2026, 2027):
        seasons[s] = load_games(Path(dl) / f"mbb_tb_{s}.parquet", Path(dl) / f"mbb_sched_{s}.parquet")
    walked = {}
    for s in (2025, 2026, 2027):
        walked[s] = walk(seasons[s], season_league(seasons[s - 1]))
    train = both_seen(walked[2025])
    grid = {k: round(mae(train, k), 4) for k in K_GRID}
    k_star = min(K_GRID, key=lambda k: (grid[k], k))
    res = dict(status="RESEARCH_ONLY_PAPER_0U_NON_COUNTED", prereg="research/go_20261205/PREREGISTRATION.md",
               sd_total=SD_TOTAL, train_season=2025, k_grid_train_mae=grid, k_frozen=k_star,
               note_current_model=("'current' = same public pace x efficiency projection with k = 0 (no shrinkage). "
                                   "It is NOT the operative Torvik->v5 CBB pipeline; Torvik is not reachable here."))
    for s in (2026, 2027):
        rows = both_seen(walked[s])
        early = [r for r in rows if min(r["nh"], r["na"]) <= EARLY_MAX_GAMES]
        blk = dict(n_games_both_seen=len(rows), n_games_team_unseen=len(walked[s]) - len(rows))
        for label, sub in (("early_min_games_le_5", early), ("full_season", rows)):
            if not sub:
                blk[label] = dict(n=0); continue
            d = dict(n=len(sub), mae_current=round(mae(sub, 0), 3), mae_shrunk=round(mae(sub, k_star), 3),
                     bias_current=round(mean(r["proj"][0] - r["actual"] for r in sub), 3),
                     bias_shrunk=round(mean(r["proj"][k_star] - r["actual"] for r in sub), 3))
            if k_star != 0:
                ci = paired(sub, k_star, 0, level=0.975 if s == 2026 else 0.95)
                d["paired_abs_err_diff_shrunk_minus_current"] = {x: (round(v, 4) if isinstance(v, float) else v)
                                                                 for x, v in ci.items()}
                d["tested"] = s == 2026
                d["improves_on_current"] = (ci["hi"] < 0) if s == 2026 else "NOT_TESTED_REPORTED_ONLY"
            blk[label] = d
        res[f"holdout_{s}"] = blk
    dk, dups = read_dk_totals(dk_paths)
    joined, unmatched, swapped = join_market(dk, walked[2027])
    m = market_eval(joined, k_star)
    m.update(dk_total_rows=len(dk), duplicate_identities_dropped=dups, unmatched=unmatched,
             home_away_swapped_matches=swapped, aliases_used=ALIASES)
    b = m["brier_over"]
    m["beats_market"] = ("NO: market Brier lower" if b["market_novig"] <= min(b["current_k0"], b[f"shrunk_k{k_star}"])
                         else "UNTESTED_SAMPLE_TOO_SMALL")
    res["market_dk_sample_2027"] = m
    res["inputs_sha256"] = {Path(p).name: hashlib.sha256(Path(p).read_bytes()).hexdigest()
                            for p in sorted(list(Path(dl).glob("mbb_*.parquet")) + [Path(x) for x in dk_paths])}
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--dk", nargs="+", required=True)
    ap.add_argument("--out")
    a = ap.parse_args()
    r = run(a.data_dir, a.dk)
    txt = json.dumps(r, indent=2, sort_keys=True, default=str)
    if a.out:
        Path(a.out).write_text(txt + "\n")
    print(txt)
