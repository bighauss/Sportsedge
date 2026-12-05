"""Full-list NFL P1 benchmark, RECONSTRUCTED. PAPER / 0u / NON_COUNTED. Research only.

Why reconstructed: the Nov 29 P1 run published only counts and its 15 top leans
(models/nfl/props_p1/today_20261129_summary.json on claude/nfl-player-props-p1-20261129); the 354 priced rows and
the pricing step that produced them were never committed. Nothing here claims to be that list.

What is rebuilt, from committed code and public data only:
  * Projection: the committed P1 projector (props_model.History.project, tuned HL=8, K=1), prior games only.
    Deviation: nflverse weekly stats carry no snap share, so the QB offense_pct >= 0.5 history filter is replaced by
    attempts >= 15 in each history game (an input, not an outcome, at prediction time).
  * Distribution: #670's frozen empirical-ratio pricer (research/prop_variance/empirical_ratio_pricer.py, pinned by
    blob SHA in the output), table refit here on P1 forecasts for TRAIN seasons 2018-2022 only.
  * Point in time: a row on NFL week W of 2026 uses only player-games with (season, week) < (2026, W).
    The stats file is a later vintage; stat corrections to earlier weeks may differ from what was known then.
  * Scored on EVERY graded two-sided row the market baseline graded (baseline.grade_rows), paired, with the same
    game-clustered bootstrap; rows P1 cannot price are counted by reason, never dropped silently.

  python3 p1_reconstructed.py --stats-dir DIR --games games.csv --graded GRADED.json --p1 props_model.py \
      --pricer empirical_ratio_pricer.py --out OUT.json
"""
import argparse, csv, hashlib, importlib.util, json, sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import baseline as B  # noqa: E402

MARKET = {"Receiving Yards": "receiving_yards", "Receptions": "receptions", "Rushing Yards": "rushing_yards",
          "Passing Yards": "passing_yards", "Passing TDs": "passing_tds", "Pass Attempts": "attempts",
          "Completions": "completions"}
PASSING = {"passing_yards", "passing_tds", "attempts", "completions"}
TRAIN = range(2018, 2023)
ABBR = {"LAR": "LA", "WSH": "WAS", "JAC": "JAX"}
# DK game labels share a city prefix for the two New York and two Los Angeles teams: resolve by full label.
LABEL = {"NY Jets": "NYJ", "NY Giants": "NYG", "LA Chargers": "LAC", "LA Rams": "LA"}


def team_abbr(label):
    return LABEL.get(label.strip(), ABBR.get(label.split()[0], label.split()[0]))


def load_mod(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def blob_sha(path):
    b = Path(path).read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()


def load_stats(stats_dir, stats):
    rows = []
    for p in sorted(Path(stats_dir).glob("stats_player_week_*.csv")):
        for r in csv.DictReader(open(p)):
            if r["season_type"] not in ("REG", "POST"):
                continue
            g = dict(player_id=r["player_id"], player_name=r["player_display_name"] or r["player_name"],
                     team=r["team"], position=r["position"], season=int(r["season"]), week=int(r["week"]))
            for s in stats:
                g[s] = float(r[s]) if r.get(s) not in ("", None) else 0.0
            g["pct"] = 1.0 if (g["position"] != "QB" or g["attempts"] >= 15) else 0.0   # QB proxy, see docstring
            rows.append(g)
    rows.sort(key=lambda g: (g["season"], g["week"]))
    return rows


def train_pairs(P, H, rows):
    """(forecast, outcome) per stat for TRAIN-season player-games with >= 3 prior games (P1's own rule)."""
    out = defaultdict(list)
    pm_cache = {}
    for g in rows:
        if g["season"] not in TRAIN:
            continue
        wk = P.key(g)
        if wk not in pm_cache:                     # (setdefault would evaluate pos_means every call)
            pm_cache[wk] = H.pos_means(wk)
        pm = pm_cache[wk]
        qb = g["position"] == "QB"
        p = H.project(g["player_id"], g["position"], wk, pm, min_pct=0.5 if qb else 0.0)
        if p["n_games"] < 3:
            continue
        for s in MARKET.values():
            if (s in PASSING) != qb:
                continue
            out[s].append((p[s], g[s]))
    return out


def week_of(games_csv, graded):
    """(away, home, capture date) -> 2026 NFL week from the nflverse schedule (gameday within 4 days after capture)."""
    import datetime as dt
    sched = [r for r in csv.DictReader(open(games_csv)) if r["season"] == "2026"]
    out = {}
    for x in graded:
        a, h = (team_abbr(t) for t in x["game"].split(" @ "))
        d = dt.date(int(x["capture"][10:14]), int(x["capture"][14:16]), int(x["capture"][16:18]))
        hit = [r for r in sched if r["away_team"] == a and r["home_team"] == h
               and 0 <= (dt.date.fromisoformat(r["gameday"]) - d).days <= 4]
        out[x["game"]] = int(hit[0]["week"]) if len(hit) == 1 else None
    return out


def price_rows(P, Q, H, rows, table, graded, weeks):
    """Price every graded row P1 can price with `table`. Returns (model rows, census, scored rows)."""
    ids = defaultdict(set)
    for g in rows:
        if g["season"] == 2026:
            ids[(B.pname(g["player_name"]), g["team"])].add((g["player_id"], g["position"]))
    model, census, scored, pm = [], Counter(), [], {}
    for x in graded:
        stat = MARKET.get(x["market"])
        if stat is None:
            census["NO_MODEL:" + x["market"]] += 1; continue
        wk = weeks.get(x["game"])
        if wk is None:
            census["NO_WEEK_MATCH"] += 1; continue
        team = ABBR.get(x["team"], x["team"])
        cand = ids.get((B.pname(x["player"]), team), set())
        if len(cand) != 1:
            census["PLAYER_ID_" + ("UNMATCHED" if not cand else "AMBIGUOUS")] += 1; continue
        pid, pos = next(iter(cand))
        if (stat in PASSING) != (pos == "QB"):
            census["POSITION_MARKET_MISMATCH"] += 1; continue
        before = 2026 * 100 + wk
        if before not in pm:
            pm[before] = H.pos_means(before)
        p = H.project(pid, pos, before, pm[before], min_pct=0.5 if pos == "QB" else 0.0)
        if p["n_games"] < 3:
            census["FEWER_THAN_3_PRIOR_GAMES"] += 1; continue
        pr = Q.price(table, stat, p[stat], float(x["line"]))
        if pr["p_over"] is None:
            census["PRICER_" + pr["flag"]] += 1; continue
        census["PRICED" + ("_EXTRAPOLATED_BIN" if pr["flag"] == "EXTRAPOLATED_BIN" else "")] += 1
        model.append(dict(game=x["game"], player=x["player"], market=x["market"], line=x["line"], p_over=pr["p_over"]))
        scored.append(dict(game=x["game"], player=x["player"], market=x["market"], line=x["line"], proj=round(p[stat], 2),
                           p_p1r=round(pr["p_over"], 4), p_market=x["p_market"], y=x["y"], week=wk))
    return model, census, scored


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--stats-dir", required=True); ap.add_argument("--games", required=True)
    ap.add_argument("--graded", required=True); ap.add_argument("--p1", required=True)
    ap.add_argument("--pricer", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    P = load_mod(a.p1, "p1"); Q = load_mod(a.pricer, "pricer")
    P.HL, P.K = 8.0, 1.0                                   # tuned values recorded in the P1 file header
    rows = load_stats(a.stats_dir, P.STATS)
    H = P.History(rows)
    table = Q.fit_table(train_pairs(P, H, rows), train_seasons=list(TRAIN))
    graded = [x for x in json.loads(Path(a.graded).read_text()) if x["status"] == "GRADED"]
    model, census, scored = price_rows(P, Q, H, rows, table, graded, week_of(a.games, graded))
    rep = B.report(graded, model)
    res = dict(status="RESEARCH_ONLY_PAPER_0U_NON_COUNTED_RECONSTRUCTED_NOT_ORIGINAL_P1",
               graded_rows=len(graded), census=dict(census), model_vs_market=rep.get("model_vs_market"),
               by_market={m: dict(n=len(v), brier_p1r=round(sum((r["p_p1r"] - r["y"]) ** 2 for r in v) / len(v), 4),
                                  brier_market=round(sum((r["p_market"] - r["y"]) ** 2 for r in v) / len(v), 4))
                          for m, v in sorted(_group(scored).items())},
               table_sha256=Q.table_sha256(table), train_seasons=list(TRAIN),
               code=dict(p1_props_model_blob=blob_sha(a.p1), pricer_blob=blob_sha(a.pricer)),
               inputs={p.name: B.sha(p) for p in sorted(Path(a.stats_dir).glob("stats_player_week_*.csv"))}
               | {"games.csv": B.sha(a.games), "graded": B.sha(a.graded)},
               rows=scored)
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps({k: res[k] for k in ("census", "model_vs_market", "by_market")}, indent=1))


def _group(rows):
    g = defaultdict(list)
    for r in rows:
        g[r["market"]].append(r)
    return g


if __name__ == "__main__":
    main()
