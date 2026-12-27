"""DraftKings rows joined to games, for scoring only. PAPER / 0u. Never an input to the model.

Input: a private harvest file (JSON lines: game "AWAY @ HOME", market, period, line, price_a, price_b,
capture_utc). Side A is the home team or the Over, except in files whose spreads run against DraftKings' own
team totals: those list the away team first and are turned round (`away_first_files`). The output holds prices and stays out of git.
Kept: rows of a game with both teams resolved, captured before tip and at most 30 hours before it; the
last capture per game x market x period x subject x line.
"""
from __future__ import annotations

import gzip
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from sportsedge.data.entities import Unresolved, college_teams, norm  # noqa: E402

MAX_LEAD = pd.Timedelta(hours=30)
MAINS = ("Spread", "Total", "Moneyline", "Team Total")


def implied(price):
    p = np.asarray(price, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(p < 0, -p / (100 - p), 100 / (100 + p))


def decimal(price):
    p = np.asarray(price, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(p < 0, 1 - 100 / p, 1 + p / 100)


def read(path):
    with gzip.open(path, "rt") as f:
        r = pd.DataFrame([json.loads(x) for x in f])
    r = r[(r.sport == "CBB") & (r.book == "DK")]
    r = r[~r.source_file.str.contains("discarded")]
    return r[~r.market.str.contains("TD|Pass|Rush|Receiv|Reception|Completion")].reset_index(drop=True)


def _split(game):
    a, h = game.split(" @ ")
    strip = lambda s: " ".join(w for i, w in enumerate(s.split()) if not (i == 0 and w.isdigit()))   # drop a poll rank
    return strip(a), strip(h)


def away_first_files(rows):
    """Capture files whose spread side A is the away team, by DraftKings' own home and away team totals."""
    f = rows[rows.period.eq("FG")].copy()
    f["line"] = pd.to_numeric(f.line, errors="coerce")
    key = ["source_file", "game"]
    s = f[f.market.eq("Spread")].groupby(key).line.last()
    t = f[f.market.eq("Team Total")]
    home = [norm(_split(g)[1]) == norm(x) for g, x in zip(t.game, t.team)]
    tt = t.assign(side=np.where(home, "H", "A")).groupby(key + ["side"]).line.last().unstack()
    if not len(tt) or not {"H", "A"} <= set(tt):
        return set()
    m = (tt.H - tt.A).reindex(s.index)
    use = (m.abs() >= 2) & (s.abs() >= 2)
    away = (np.sign(m) == np.sign(s))[use].groupby("source_file").mean()
    return set(away[away > .5].index)


def join(rows, schedule):
    """rows + game_id, tip, subject ("HOME"/"AWAY" of the schedule for team rows), side A oriented to HOME."""
    e = college_teams("CBB", schedule.to_dict("records"))

    def team(name):
        try:
            return int(e.resolve("team", name).split(":")[-1])
        except Unresolved:
            return -1

    s = schedule[["game_id", "home_id", "away_id", "start_date"]].copy()
    s["tip"] = pd.to_datetime(s.start_date, utc=True)
    by = {}
    for g in s.itertuples():
        by.setdefault(frozenset((int(g.home_id), int(g.away_id))), []).append(g)
    pairs = {g: tuple(map(team, _split(g))) for g in rows.game.unique()}
    out, why = [], {}
    for r in rows.itertuples():
        a, h = pairs[r.game]
        cap = pd.Timestamp(r.capture_utc)
        hit = [g for g in by.get(frozenset((a, h)), ()) if pd.Timedelta(0) < g.tip - cap <= MAX_LEAD] if a > 0 and h > 0 else []
        if len(hit) != 1:
            k = "TEAM_UNRESOLVED" if min(a, h) < 0 else "NO_SINGLE_GAME_AFTER_CAPTURE"
            why.setdefault(k, set()).add(r.game)
            continue
        g = hit[0]
        out.append((r.Index, g.game_id, g.tip, int(g.home_id) == h, team(r.team) if r.team else -1, int(g.home_id), int(g.away_id)))
    o = pd.DataFrame(out, columns=["i", "game_id", "tip", "same_side", "team_id", "home_id", "away_id"]).set_index("i")
    d = rows.join(o, how="inner")
    d["subject"] = np.where(d.team_id == d.home_id, "HOME", np.where(d.team_id == d.away_id, "AWAY", ""))
    flip = d.market.isin(["Spread", "Alt Spread", "Moneyline"]) & (d.same_side == d.source_file.isin(away_first_files(rows)))
    for c in ("line", "price_a", "price_b"):
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d.loc[flip, "line"] = -d.loc[flip, "line"]
    d.loc[flip, ["price_a", "price_b"]] = d.loc[flip, ["price_b", "price_a"]].to_numpy()
    d["capture"] = pd.to_datetime(d.capture_utc, utc=True)
    bad = d.market.eq("Total") & d.period.eq("FG") & (d.line < 100)               # football rows labelled CBB
    d = d[~d.game_id.isin(d[bad].game_id)]
    d = d.sort_values(["capture", "headed"], kind="stable")
    d["player_key"] = d.player.where(~d.market.str.contains("Spread|Total|Moneyline"), "").fillna("").map(norm)
    subj = d.subject.where(d.market.str.contains("Team Total"), "")
    key = [d.game_id, d.market, d.period, subj, d.player_key]
    main = d.market.isin(MAINS)
    last = ~d[["line"]].assign(**{f"k{i}": k.to_numpy() for i, k in enumerate(key)}, l2=d.line.where(~main, 0)).duplicated(
        [f"k{i}" for i in range(5)] + ["l2"], keep="last")
    return d[last].reset_index(drop=True), {k: sorted(v) for k, v in why.items()}


def no_vig(d):
    a, b = implied(d.price_a), implied(d.price_b)
    return a / (a + b)


if __name__ == "__main__":
    harvest, data = sys.argv[1:3]
    d, why = join(read(harvest), pd.read_parquet(os.path.join(data, "mbb_schedule_2027.parquet")))
    d["p_dk"] = no_vig(d)
    d.to_parquet(os.path.join(data, "dk_rows_PRIVATE.parquet"))
    print(d.groupby(["market", "period"]).agg(rows=("line", "size"), games=("game_id", "nunique")).to_string())
    print({k: len(v) for k, v in why.items()}, [g for g in why.get("TEAM_UNRESOLVED", [])][:60])
