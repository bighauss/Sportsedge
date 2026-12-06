"""Where does NFL receiving-yards projection error come from: team volume, target share, or efficiency?

PAPER / 0u. Descriptive diagnostic, isolated: no locked model (P1, P1R-B, N2, v5) is imported or changed,
and nothing here is a projection for a card. Point-in-time: every "predicted" quantity uses only that
player's/team's earlier weeks of the same season.

Decomposition (WR/TE/RB who played: offense_snaps > 0, as props settle; inactive players void):
  yards = team_targets x share x yards_per_target
  BASE   : trailing team targets x trailing share x trailing YPT (simple PIT reference, not P1)
  ORACLE : replace one factor at a time with its realized value
           VOL   actual team targets          SHARE  actual share
           OPP   actual player targets (VOL+SHARE)  SNAP actual snap share x trailing targets per snap
  The fall in squared error when a factor is made perfect is that factor's share of the error.
"""
import argparse, csv, json, math, statistics, sys
from collections import defaultdict

LAG = 4          # trailing window (games with the team)
MIN_PRIOR = 3
POS = {"WR", "TE", "RB"}


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def load(stats_path, snaps_path, players_path, season):
    pfr = {}
    with open(players_path, newline="") as fh:
        for r in csv.DictReader(fh):
            if r.get("pfr_id") and r.get("gsis_id"):
                pfr[r["pfr_id"]] = r["gsis_id"]
    snaps = {}
    with open(snaps_path, newline="") as fh:
        for r in csv.DictReader(fh):
            if r["game_type"] != "REG" or r["pfr_player_id"] not in pfr:
                continue
            snaps[(pfr[r["pfr_player_id"]], int(r["week"]))] = (f(r["offense_snaps"]), f(r["offense_pct"]), r["team"])
    stats = {}
    with open(stats_path, newline="") as fh:
        for r in csv.DictReader(fh):
            if r["season_type"] != "REG" or str(r["season"]) != str(season):
                continue
            stats[(r["player_id"], int(r["week"]))] = r
    # team targets per week (all players' targets on that team)
    team_t = defaultdict(float)
    for (pid, wk), r in stats.items():
        team_t[(r["team"], wk)] += f(r["targets"])
    return stats, snaps, team_t


def rows(stats, snaps, team_t):
    """Player-weeks with point-in-time trailing factors. Played = offense snaps > 0."""
    games = defaultdict(list)                   # (player, team) -> [(week, targets, yards, snaps, pct)]
    pos = {}
    for (pid, wk), (sn, pct, team) in snaps.items():
        if sn <= 0:
            continue
        r = stats.get((pid, wk))
        t, y = (f(r["targets"]), f(r["receiving_yards"])) if r else (0.0, 0.0)
        if r:
            pos[pid] = r["position"]
        games[(pid, team)].append((wk, t, y, sn, pct))
    out = []
    for (pid, team), gs in games.items():
        if pos.get(pid) not in POS:
            continue
        gs.sort()
        for i, (wk, t, y, sn, pct) in enumerate(gs):
            prior = gs[max(0, i - LAG):i]
            if len(prior) < MIN_PRIOR or team_t[(team, wk)] <= 0:
                continue
            pt = sum(p[1] for p in prior)
            py = sum(p[2] for p in prior)
            ptt = sum(team_t[(team, p[0])] for p in prior)
            if ptt <= 0:
                continue
            share = pt / ptt
            vol = ptt / len(prior)
            ypt = py / pt if pt > 0 else 0.0
            tps = pt / sum(p[3] for p in prior)               # targets per snap
            psn = sum(p[3] for p in prior) / len(prior)
            ppct = sum(p[4] for p in prior) / len(prior)
            out.append(dict(pid=pid, pos=pos[pid], week=wk, y=y, t=t, team_t=team_t[(team, wk)], snaps=sn,
                            pct=pct, share=share, vol=vol, ypt=ypt, tps=tps, psn=psn, ppct=ppct))
    return out


def evaluate(rs):
    preds = {
        "BASE": lambda r: r["vol"] * r["share"] * r["ypt"],
        "ORACLE_VOL": lambda r: r["team_t"] * r["share"] * r["ypt"],
        "ORACLE_SHARE": lambda r: r["vol"] * (r["t"] / r["team_t"]) * r["ypt"],
        "ORACLE_OPP": lambda r: r["t"] * r["ypt"],
        "ORACLE_SNAP": lambda r: r["snaps"] * r["tps"] * r["ypt"],
        "ORACLE_YPT_ONLY": lambda r: r["vol"] * r["share"] * (r["y"] / r["t"] if r["t"] else 0.0),
    }
    def block(sub):
        if not sub:
            return {"n": 0}
        base = sum((r["y"] - preds["BASE"](r)) ** 2 for r in sub) / len(sub)
        res = {"n": len(sub), "base_rmse": round(math.sqrt(base), 2)}
        for k, p in preds.items():
            mse = sum((r["y"] - p(r)) ** 2 for r in sub) / len(sub)
            res[k] = {"rmse": round(math.sqrt(mse), 2), "share_of_base_mse_removed": round(1 - mse / base, 3)}
        return res
    out = {"all": block(rs)}
    for pos in sorted(POS):
        out[pos] = block([r for r in rs if r["pos"] == pos])
    for lo, hi, lab in ((0, .1, "share<10%"), (.1, .2, "share10-20%"), (.2, 1.1, "share>=20%")):
        out[lab] = block([r for r in rs if lo <= r["share"] < hi])
    # opportunity forecast accuracy itself
    out["opportunity_accuracy"] = {
        "target_share_abs_err_pp": summ([100 * abs(r["t"] / r["team_t"] - r["share"]) for r in rs]),
        "team_targets_abs_err": summ([abs(r["team_t"] - r["vol"]) for r in rs]),
        "snap_pct_abs_err_pp": summ([100 * abs(r["pct"] - r["ppct"]) for r in rs]),
        "targets_abs_err": summ([abs(r["t"] - r["vol"] * r["share"]) for r in rs]),
    }
    return out


def summ(xs):
    xs = sorted(xs)
    return {"n": len(xs), "median": round(statistics.median(xs), 2), "p90": round(xs[int(.9 * (len(xs) - 1))], 2)} if xs else {"n": 0}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--stats", required=True)
    ap.add_argument("--snaps", required=True)
    ap.add_argument("--players", required=True)
    ap.add_argument("--season", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    rs = rows(*load(a.stats, a.snaps, a.players, a.season))
    res = {"schema": "nfl-opportunity-error-v1", "status": "DESCRIPTIVE_DIAGNOSTIC_NOT_A_MODEL", "paper_only": True,
           "season": a.season, "lag": LAG, "min_prior": MIN_PRIOR, "result": evaluate(rs)}
    with open(a.out, "w") as fh:
        json.dump(res, fh, indent=1)


if __name__ == "__main__":
    sys.exit(main())
