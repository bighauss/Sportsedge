"""Score the unified draw against DraftKings no-vig prices on private pregame captures. PAPER / 0u.

    python -m research.nfl_unified.score_dk --data DIR --cache DIR --harvest harvest_LOCAL.jsonl.gz --out DIR

One row per (game, market, period, player, line): the last two-sided DraftKings quote captured before
kickoff, except main lines, which keep only their last line. Row files hold prices: private, never committed.
"""
import argparse
import gzip
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from sportsedge.data import entities as ENT

from . import anchor as A
from . import game as G
from . import inputs as IN
from . import pricing as PR
from . import summary as S

MAIN = {"Spread": "SPREAD", "Total": "TOTAL", "Moneyline": "ML", "Team Total": "TT"}
ALT = {"Alt Spread": "ALT_SPREAD", "Alt Total": "ALT_TOTAL", "Alt Team Total": "ALT_TT"}
STAT = {"Passing Yards": ("PASS_YDS",), "Rushing Yards": ("RUSH_YDS",), "Receiving Yards": ("REC_YDS",), "Receptions": ("RECEPTIONS",),
        "Rush + Rec Yards": ("RUSH_YDS", "REC_YDS"), "Passing TDs": ("PASS_TDS",), "Pass Attempts": ("PASS_ATT",),
        "Completions": ("COMPLETIONS",), "Rushing Attempts": ("RUSH_ATT",), "Interceptions": ("INTERCEPTIONS",), "Anytime TD": ("TDS",),
        "Longest Reception": ("LONGEST_RECEPTION",), "Longest Completion": ("LONGEST_COMPLETION",), "Tackles+Assists": ("TACKLES_ASSISTS",),
        "Field Goals Made": ("FG_MADE",), "Kicking Points": ("KICKING_POINTS",)}
# spellings in the captures that nflverse team names do not cover
SHORT = {"JAC": "JAX", "WSH": "WAS", "LAR": "LA", "LVR": "LV"}


def kickoff(row):
    return datetime.fromisoformat(f"{row.gameday}T{row.gametime}").replace(tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)


def team_code(ents, s):
    s = str(s).strip()
    try:
        return SHORT.get(s, None) or ents.resolve("team", s).split(":")[-1]
    except ENT.Unresolved:                                 # the caller counts it
        return None


def load(harvest, games, names):
    """-> (board rows, reason counts)."""
    ents, why, keep = ENT.nfl_teams(), Counter(), {}
    codes = {}
    for x in map(json.loads, gzip.open(harvest, "rt", encoding="utf8")):
        if x["sport"] != "NFL" or x["market"] not in (MAIN | ALT | STAT):
            continue
        why["nfl_rows"] += 1
        if x["book"] != "DK" or not x["two_sided"] or x["pair_check"] != "OK":
            why["not_two_sided_dk"] += 1
            continue
        if not x["capture_utc"] or x["capture_utc_basis"] == "file_mtime":
            why["untimed"] += 1
            continue
        t = datetime.fromisoformat(x["capture_utc"].replace("Z", "+00:00"))
        a, _, h = x["game"].partition(" @ ")
        for n in (a, h):
            codes.setdefault(n, team_code(ents, n))
        g = [r for r in games.get((codes[a], codes[h]), []) if timedelta(0) < kickoff(r) - t < timedelta(days=7)]
        if len(g) != 1:
            why["no_unique_game_after_capture"] += 1
            continue
        g, m, per = g[0], x["market"], x["period"]
        r = dict(gid=g.game_id, season=g.season, week=g.week, home=codes[h], away=codes[a], sport="NFL", period=per, line=x["line"], price_a=x["price_a"],
                 price_b=x["price_b"], player="", player_id="", tip_utc=kickoff(g).isoformat(), captured_utc=t.isoformat(), raw=m, t=t)
        if m in STAT:
            pid = names.get((g.game_id, ENT.person(x["player"])))
            if pid is None:
                why["player_not_resolved"] += 1
                continue
            r.update(player=x["player"], player_id=pid, market=m)
            if m == "Anytime TD":
                r["line"] = ""
        else:
            name = {**MAIN, **ALT}[m]
            if name.endswith("TT"):
                c = team_code(ents, x["team"])
                if c not in (r["home"], r["away"]):
                    why["team_of_total_unknown"] += 1
                    continue
                name += "_HOME" if c == r["home"] else "_AWAY"
            r["market"] = name
        key = (r["gid"], r["market"], per, r["player_id"], str(r["line"]) if m in ALT else "")
        if key not in keep or keep[key]["t"] <= t:
            why["superseded"] += key in keep
            keep[key] = r
    why["kept"] = len(keep)
    return list(keep.values()), why


PTS = {"FG": ("1Q", "2Q", "3Q", "4Q", "OT"), "1H": ("1Q", "2Q"), "2H": ("3Q", "4Q", "OT")}


def result(r, tg, tp):
    """+1 over/home/yes, -1 other side, 0 push, None void or unknown."""
    if r["player_id"]:
        x = tp.get((r["gid"], r["player_id"]))
        if x is None:
            return None
        c = STAT[r["raw"]]
        if r["raw"] == "Anytime TD":
            return 1 if x["TDS"] >= 1 else -1
        if r["period"] == "1H":
            c = tuple(k + "_1H" for k in c)
        if any(k not in x for k in c) or r["period"] not in ("FG", "1H"):
            return None
        return int(np.sign(sum(x[k] for k in c) - float(r["line"])))
    t = tg.loc[r["gid"]]
    q = PTS.get(r["period"], (r["period"],))
    h, a = (sum(t[f"{s}_{x}"] for x in q) for s in ("HOME", "AWAY"))
    m = r["market"].removeprefix("ALT_")
    if m == "ML":
        return int(np.sign(h - a))
    v = {"SPREAD": h - a + float(r["line"] or 0), "TOTAL": h + a - float(r["line"] or 0), "TT_HOME": h - float(r["line"] or 0), "TT_AWAY": a - float(r["line"] or 0)}[m]
    return int(np.sign(v))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("data", "cache", "harvest", "out"):
        p.add_argument("--" + k, required=True)
    p.add_argument("--sims", type=int, default=6000)
    p.add_argument("--params", default="")
    a = p.parse_args()
    c = Path(a.cache)
    sch = pd.read_csv(Path(a.data) / "games.csv")
    sch = sch[(sch.season == 2026) & (sch.game_type == "REG")]
    games = {}
    for r in sch.itertuples():
        games.setdefault((r.away_team, r.home_team), []).append(r)
    rw = pd.read_parquet(Path(a.data) / "rw_2026.parquet", columns=["week", "team", "gsis_id", "full_name", "football_name", "last_name"]).dropna(subset=["gsis_id"])
    sides = pd.concat([sch[["game_id", "week", f"{s}_team"]].rename(columns={f"{s}_team": "team"}) for s in ("home", "away")])
    names, seen = {}, Counter()
    for r in rw.merge(sides, on=["week", "team"]).itertuples():
        for n in {ENT.person(r.full_name), ENT.person(f"{r.football_name} {r.last_name}")}:
            k = (r.game_id, n)
            if names.setdefault(k, r.gsis_id) != r.gsis_id:
                seen[k] += 1
    names = {k: v for k, v in names.items() if not seen[k]}          # two men with one name: refuse
    rows, why = load(a.harvest, games, names)
    d = G.Data.load(c)
    an = pd.read_parquet(c / "anchor.parquet").set_index("game_id", drop=False)
    av = pd.read_parquet(c / "avail.parquet")
    ro = IN.Rosters(av[av.season == 2026], G.PARAMS["play"])
    tg, tp = pd.read_parquet(c / "truth_games.parquet").set_index("game_id"), pd.read_parquet(c / "truth_players.parquet")
    tp = tp[tp.season == 2026].set_index(["game_id", "player_id"]).to_dict("index")
    draws, out = {}, []
    want = sorted({r["gid"] for r in rows if r["gid"] in an.index and r["gid"] in tg.index})
    for w, gs in an.loc[want].groupby("week"):
        date = an[(an.season == 2026) & (an.week == w)].date.min()
        wk = G.Week(d, date, 2026, json.loads(a.params) if a.params else None)
        for r in gs.itertuples():
            draws[f"{r.away}@{r.home}"] = j = wk.simulate(IN.game_of(r, ro, A.expected_points(r.mu_home, r.mu_away, wk.p["anchor"])), a.sims)
            mine = [x for x in rows if x["gid"] == r.game_id]
            res = PR.board({f"{r.away}@{r.home}": j}, mine, owner_scope=False)
            for x, y in zip(mine, res["rows"]):
                why[y["state"]] += 1
                if y["state"] != "PRICED":
                    why[f"{x['raw']}: {y['reason'].split('|')[0]}"] += 1
                    continue
                o = result(x, tg, tp)
                why["void_or_push" if not o else "graded"] += 1
                if o:
                    s = y["sides"][0]
                    out.append(dict(game_id=x["gid"], week=x["week"], market=x["raw"], period=x["period"], player_id=x["player_id"], line=x["line"], p=s["p_win_no_push"],
                                    p_dk=s["p_market"], dec_a=dec(x["price_a"]), dec_b=dec(x["price_b"]), won=o > 0, captured=x["captured_utc"]))
    t = pd.DataFrame(out)
    Path(a.out).mkdir(parents=True, exist_ok=True)
    t.to_parquet(Path(a.out) / "nfl_unified_dk_rows_PRIVATE.parquet")
    print(json.dumps(why, indent=0))
    print(table(t).to_string())


def dec(price):
    x = float(price)
    return 1 + (x / 100 if x > 0 else 100 / -x)


def table(t, reps=2000):
    """Model against DraftKings no-vig, per market; differences are model minus DraftKings, by game."""
    groups = [(f"{m} {p}", x) for (m, p), x in t.groupby(["market", "period"])]
    pl = t[t.player_id != ""]
    groups += [("ALL PLAYER FG (no TD)", pl[(pl.period == "FG") & (pl.market != "Anytime TD")]), ("ALL MAIN GAME LINES FG", t[t.market.isin(["Spread", "Total", "Moneyline"]) & (t.period == "FG")])]
    rows = []
    for name, x in groups:
        a, b = S._ll(x.p.to_numpy(float), x.won.to_numpy()), S._ll(x.p_dk.to_numpy(float), x.won.to_numpy())
        r = S.diff(x, a - b, reps=reps)
        ci = r["ci95"] or [np.nan, np.nan]
        rows.append(dict(market=name, n=len(x), games=x.game_id.nunique(), p=x.p.mean(), p_dk=x.p_dk.mean(), won=x.won.mean(), ll=a.mean(), ll_dk=b.mean(), diff=r["mean"], lo=ci[0], hi=ci[1]))
    return pd.DataFrame(rows)


if __name__ == "__main__":
    main()
