"""Build local parquet caches of drives, plays and R2 anchors from downloaded nflverse files (never committed)."""
import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "models" / "nfl" / "game_model_r2")]
from research.nfl_unified import drives as D  # noqa: E402
from research.nfl_unified import inputs as IN  # noqa: E402
from research.nfl_unified import truth as TR  # noqa: E402

R2_CFG = {"half_life_days": 120, "ridge": 8, "use_qb": True, "use_rest": True, "use_weather": True}  # as runit_nfl.R2_CFG


def r2_anchor(games_csv, first, last):
    """R2 projected team points, refit weekly on earlier games. Weather of the target game is NOT used."""
    import nfl_game_model as R2  # frozen, read-only import
    games = R2.qb_change_flags(R2.load(games_csv))
    games = [g for g in games if g["season"] >= first - 3]
    out = []
    import datetime as dt
    for g in games:
        g["day"] = dt.date.fromisoformat(g["gameday"]).toordinal()
    for s, w in sorted({(g["season"], g["week"]) for g in games if first <= g["season"] <= last and g["game_type"] == "REG"}):
        slate = [g for g in games if (g["season"], g["week"]) == (s, w) and g["game_type"] == "REG"]
        start = min(g["day"] for g in slate)
        m = R2.Model(R2_CFG).fit([g for g in games if g["day"] < start and g["season"] >= s - 3], start)
        for g in slate:
            p = m.project(dict(g, temp=None, wind=None))
            if p:
                out.append(dict(game_id=g["game_id"], season=s, week=w, date=g["gameday"], home=g["home_team"],
                                away=g["away_team"], mu_home=p["home"], mu_away=p["away"], home_score=g["home_score"],
                                away_score=g["away_score"], home_qb=g["home_qb_id"], away_qb=g["away_qb_id"],
                                neutral=g["neutral"], spread_line=g["spread_line"], total_line=g["total_line"]))
    return pd.DataFrame(out)


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--data", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--first", type=int, default=2018)
    a.add_argument("--last", type=int, default=2026)
    a = a.parse_args()
    data, out = Path(a.data), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pl = pd.read_parquet(data / "players.parquet", columns=["gsis_id", "position"])
    qb = frozenset(pl[pl.position == "QB"].gsis_id.dropna())
    dr, ps, n = [], [], 0
    for y in range(a.first, a.last + 1):
        d, p = D.parse(pd.read_parquet(data / f"pbp_{y}.parquet", columns=D.COLS), qb)
        d["idx"] += n
        p["drive"] += n
        d["p0"] += sum(map(len, ps))
        n += len(d)
        dr.append(d)
        ps.append(p)
    dr, ps = pd.concat(dr, ignore_index=True), pd.concat(ps, ignore_index=True)
    dr.to_parquet(out / "drives.parquet")
    ps.to_parquet(out / "plays.parquet")
    for name, t in zip(("offense", "defense"), IN.tables(data, dr, ps, a.first, a.last)):
        t.to_parquet(out / f"{name}.parquet")
    for name, t in zip(("truth_games", "truth_players"), TR.build(data, a.first + 1, a.last)):
        t.to_parquet(out / f"{name}.parquet")
    IN.available(data, a.first, a.last).to_parquet(out / "avail.parquet")
    r2_anchor(data / "games.csv", a.first + 1, a.last).to_parquet(out / "anchor.parquet")


if __name__ == "__main__":
    main()
