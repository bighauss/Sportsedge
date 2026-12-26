"""D2 edge-reliability audit (Rusty Bill audits: edge auditor, edge-size buckets, calibration). PAPER / 0u.

Walk-forward on the D2 holdout (2025 REG + 2026 REG before 2026-12-13): every game is simulated by an
engine holding only earlier dates, with the frozen params.json (fitted on 2019-2024). Nothing is refit
and no model formula, threshold or rule changes.

Market = the public nflverse schedule spread_line / total_line with their listed odds. That is a
consensus line of unknown timestamp (likely near close), NOT DraftKings and NOT a CLV benchmark.

python research/nfl_drive_sim/edge_audit.py --wh WAREHOUSE --freeze-utc 2026-12-13T16:49:08Z --out audit.json
"""
import argparse
import csv
import json
import io
import math
import statistics as S
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import drive_sim as D  # noqa: E402
import d2_fit_eval as F  # noqa: E402

BUCKETS = [(0.0, 0.03), (0.03, 0.06), (0.06, 0.10), (0.10, 0.15), (0.15, 1.0)]


def dec(a):
    a = float(a)
    if not math.isfinite(a) or not a.is_integer() or abs(a) < 100:
        raise ValueError("INVALID_AMERICAN_PRICE")
    return 1 + (a / 100 if a > 0 else 100 / -a)


def novig(a, b):
    x, y = 1 / dec(a), 1 / dec(b)
    return x / (x + y)


def side_rows(g, sims, mk):
    """Both sides of one market for one game: (side, model_p, market_p, price, won|None for push)."""
    if not sims:
        raise D.NoData("NO_DATA: no simulations")
    hs, as_ = g["final"]
    if mk["market"] == "spread":
        line = mk["line"]  # nflverse: expected home margin (home favoured when positive)
        # nflverse expected margin has the opposite sign from a home handicap.
        prob = D.price(sims, "spread", side="home", period="FG", line=-line)
        p_home, p_push = prob["cover"], prob["push"]
        res = hs - as_
        won_home = None if res == line else res > line
        q_home = novig(mk["price_home"], mk["price_away"])
        return [("home", p_home, q_home, mk["price_home"], won_home, p_push),
                ("away", 1 - p_home - p_push, 1 - q_home, mk["price_away"],
                 None if won_home is None else not won_home, p_push)]
    line = mk["line"]
    prob = D.price(sims, "total", period="FG", line=line)
    p_over, p_push = prob["over"], prob["push"]
    res = hs + as_
    won_over = None if res == line else res > line
    q_over = novig(mk["price_over"], mk["price_under"])
    return [("over", p_over, q_over, mk["price_over"], won_over, p_push),
            ("under", 1 - p_over - p_push, 1 - q_over, mk["price_under"],
             None if won_over is None else not won_over, p_push)]


def binary_rows(g, sims, mk):
    """Condition on non-push outcomes when comparing to two-way no-vig odds."""
    out = []
    for side, p, q, price, won, push in side_rows(g, sims, mk):
        if push == 1:
            return []
        out.append((side, min(1.0, max(0.0, p / (1 - push))), q, price, won, push))
    return out


def load_market(wh, freeze_utc):
    got = D.WH.as_of(wh, "schedules", freeze_utc)
    if got is None:
        raise D.NoData("NO_DATA: schedules consensus")
    out = {}
    seen = set()
    for r in csv.DictReader(io.StringIO(got[1].decode("utf-8-sig"))):
        if r["game_id"] in seen:
            raise D.NoData("DUPLICATE_SCHEDULE_GAME_ID")
        seen.add(r["game_id"])
        try:
            pairs = [
                {"market": "spread", "line": float(r["spread_line"]),
                 "price_home": float(r["home_spread_odds"]), "price_away": float(r["away_spread_odds"])},
                {"market": "total", "line": float(r["total_line"]),
                 "price_over": float(r["over_odds"]), "price_under": float(r["under_odds"])}]
            for pair in pairs:
                if not math.isfinite(pair["line"]):
                    raise ValueError("INVALID_LINE")
                for k, v in pair.items():
                    if k.startswith("price_"):
                        dec(v)
            out[r["game_id"]] = pairs
        except (ValueError, KeyError, TypeError):
            continue
    return out


def summarize(rows):
    """rows: dicts with edge (model_p - market_p of the side), model_p, market_p, price, won."""
    out = []
    for lo, hi in BUCKETS:
        b = [r for r in rows if lo <= r["edge"] < hi and r["won"] is not None]
        if not b:
            out.append({"edge_bucket": f"{lo:.2f}-{hi:.2f}", "n": 0})
            continue
        units = [dec(r["price"]) - 1 if r["won"] else -1.0 for r in b]
        out.append({"edge_bucket": f"{lo:.2f}-{hi:.2f}", "n": len(b),
                    "avg_model_p": round(S.mean(r["model_p"] for r in b), 4),
                    "avg_market_p": round(S.mean(r["market_p"] for r in b), 4),
                    "actual_win_rate": round(sum(r["won"] for r in b) / len(b), 4),
                    "roi_per_bet": round(S.mean(units), 4),
                    "small_sample": len(b) < 100})
    return out


def calibration(rows):
    out = []
    for lo, hi in ((0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1.01)):
        b = [r for r in rows if lo <= r["model_p"] < hi and r["won"] is not None]
        if b:
            out.append({"range": f"{lo:.1f}-{min(hi, 1):.1f}", "n": len(b),
                        "avg_model_p": round(S.mean(r["model_p"] for r in b), 4),
                        "actual": round(sum(r["won"] for r in b) / len(b), 4)})
    return out


def brier(rows, key):
    b = [r for r in rows if r["won"] is not None]
    return round(S.mean((r[key] - r["won"]) ** 2 for r in b), 5) if b else None


def slope(xs, ys):
    if not xs or len(set(xs)) < 2:
        return None
    mx, my = S.mean(xs), S.mean(ys)
    return round(sum((a - mx) * (b - my) for a, b in zip(xs, ys)) / sum((a - mx) ** 2 for a in xs), 4)


def paired_binary_scores(rows, seed, reps=2000):
    """One canonical side per market, equal weight per game; descriptive only."""
    by_game = {}
    seen = set()
    for r in rows:
        if r["side"] not in ("home", "over"):
            continue
        key = (r["game_id"], r["market"])
        if key in seen:
            raise ValueError("DUPLICATE_GAME_MARKET")
        seen.add(key)
        if r["won"] is None:
            continue
        p, q, y = r["model_p"], r["market_p"], r["won"]
        def loss(prob):
            return -math.log(max(1e-6, prob if y else 1 - prob))
        by_game.setdefault(r["game_id"], []).append(
            ((p-y)**2, (q-y)**2, loss(p), loss(q)))
    # Average markets within each game before bootstrapping independent game units.
    per_game = [tuple(S.mean(col) for col in zip(*by_game[g])) for g in sorted(by_game)]
    result = {"games": len(per_game), "n": sum(map(len, by_game.values())),
              "weighting": "equal_game", "brier_diff_ci95": None, "logloss_diff_ci95": None}
    if not per_game:
        return result
    bm, bq, lm, lq = map(S.mean, zip(*per_game))
    result.update(brier_model=bm, brier_market=bq, brier_diff=bm-bq,
                  logloss_model=lm, logloss_market=lq, logloss_diff=lm-lq)
    if len(per_game) >= 30:
        result["brier_diff_ci95"] = F.boot_ci([a-b for a,b,_,_ in per_game], seed, reps)
        result["logloss_diff_ci95"] = F.boot_ci([a-b for _,_,a,b in per_game], seed, reps)
    return result


def run(wh, freeze_utc, sims, seed):
    params = json.loads((HERE / "params.json").read_text())["params"]
    games = [g for g in D.load_games(wh, freeze_utc, range(2019, 2027)) if g.get("final")]
    games.sort(key=lambda g: g["date"])
    market = load_market(wh, freeze_utc)
    rows, proj = [], []
    attempted = {"games": 0, "missing_consensus_games": 0, "all_push_sim_pairs": 0}

    def f(eng, g):
        if g["season"] <= F.TRAIN[1] or g["date"] >= F.HOLDOUT_END:
            return
        attempted["games"] += 1
        if g["game_id"] not in market:
            attempted["missing_consensus_games"] += 1
            return
        ctx = eng.context(g["home"], g["away"], g["neutral"], g["season"])
        sm = D.simulate(ctx, sims, D.game_seed(g["game_id"], seed), D.ot_rule(g["season"]))
        mt = market[g["game_id"]]
        proj.append({"spread_line": mt[0]["line"], "total_line": mt[1]["line"],
                     "model_margin": S.mean(sum(o["pts"][0]) - sum(o["pts"][1]) for o in sm),
                     "model_total": S.mean(sum(o["pts"][0]) + sum(o["pts"][1]) for o in sm),
                     "actual_margin": g["final"][0] - g["final"][1], "actual_total": sum(g["final"])})
        for mk in mt:
            binary = binary_rows(g, sm, mk)
            if not binary:
                attempted["all_push_sim_pairs"] += 1
            for side, p, q, price, won, push in binary:
                rows.append({"game_id": g["game_id"], "season": g["season"], "market": mk["market"],
                             "line": mk["line"], "side": side, "model_p": p, "market_p": q, "model_push": push,
                             "edge": p - q, "price": price, "won": won})
    F.walk(games, params, f)

    rep = {"status": "PAPER_0U_RESEARCH_AUDIT", "market": "nflverse schedule consensus line (not DK, not timestamped)",
           "holdout": f"{F.TRAIN[1] + 1} REG + 2026 REG before {F.HOLDOUT_END}", "games": len(proj),
           "sims_per_game": sims, "schedule_freeze_utc": freeze_utc,
           "binary_probability_basis": "conditional_on_no_push",
           "roi_basis": "decisive_outcomes_only",
           "historical_source_basis": "revised_archive_not_historical_pit",
           "source_authenticated": False, "approved_stake_u": 0,
           "attempted": attempted, "paired_binary_pooled": paired_binary_scores(rows, seed)}
    for mkt in ("spread", "total"):
        r = [x for x in rows if x["market"] == mkt]
        rep[mkt] = {"edge_buckets": summarize(r), "calibration": calibration(r),
                    "brier_model": brier(r, "model_p"), "brier_market": brier(r, "market_p"),
                    "paired_binary": paired_binary_scores(r, seed),
                    "largest_edges": sorted(r, key=lambda x: -x["edge"])[:10]}
        for season in sorted({x["season"] for x in r}):
            rep[mkt][f"edge_buckets_{season}"] = summarize([x for x in r if x["season"] == season])
    rep["compression"] = {
        "slope_model_total_on_line": slope([p["total_line"] for p in proj], [p["model_total"] for p in proj]),
        "slope_actual_total_on_line": slope([p["total_line"] for p in proj], [p["actual_total"] for p in proj]),
        "slope_model_margin_on_line": slope([p["spread_line"] for p in proj], [p["model_margin"] for p in proj]),
        "slope_actual_margin_on_line": slope([p["spread_line"] for p in proj], [p["actual_margin"] for p in proj])}
    return rep


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--wh", required=True)
    a.add_argument("--freeze-utc", required=True)
    a.add_argument("--sims", type=int, default=500)
    a.add_argument("--seed", type=int, default=20261213)
    a.add_argument("--out", required=True)
    x = a.parse_args(argv)
    Path(x.out).write_text(json.dumps(run(x.wh, x.freeze_utc, x.sims, x.seed), indent=1))
    print("wrote", x.out)


if __name__ == "__main__":
    main()
