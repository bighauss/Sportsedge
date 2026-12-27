"""Cut one regular-season week's inputs for `adapter.py` out of local nflverse files. PAPER / 0u.

    python -m research.nfl_unified.build_inputs --data NFLVERSE_DIR --cache CACHE --season 2026 --week 17 \
        --asof-utc 2026-12-26T15:00:00Z --out DIR

CACHE is what build_cache.py wrote. Nothing is downloaded. Everything from the week's first kickoff date on is
removed (plays, scores, starters, weather), and so is every price and line in the schedule file. The folder gets
manifest.json (file hashes, and --asof-utc: when the nflverse files were downloaded) and needs one more file, slate.json, which a person
or an agent writes:

    {"schema": "nfl-unified-slate-v1", "season": 2026, "week": 17, "asof_utc": "2026-12-26T15:00:00Z",
     "source": "where the names come from", "starters": {"KC": "Patrick Mahomes", ...}, "out": {"KC": ["..."]}}

Starters are quarterbacks, by roster name or nflverse id; a team left out is refused by name. `out` is optional:
players ruled Out or Doubtful on the club's injury report are already gone. --slate-from-schedule copies the
schedule's own starter field, which for a past game is the man who did start (hindsight, and says so).
"""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from sportsedge.data import entities as ENT

from . import score_dk as SD

SCHEMA, SLATE_SCHEMA = "nfl-unified-inputs-v1", "nfl-unified-slate-v1"
MARKET = ("away_moneyline", "home_moneyline", "spread_line", "away_spread_odds", "home_spread_odds", "total_line", "under_odds", "over_odds")
RESULT = ("away_score", "home_score", "result", "total", "overtime", "temp", "wind", "away_qb_id", "home_qb_id", "away_qb_name", "home_qb_name")
FILES = ("drives.parquet", "plays.parquet", "offense.parquet", "defense.parquet", "avail.parquet", "names.parquet", "games.csv")


class Refused(ValueError):
    pass


def iso(t):
    return t.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def name_table(rw, week):
    """team, gsis_id, position, key: every rostered man of a week under each spelling of his name."""
    r = rw[(rw.week == week) & rw.gsis_id.notna()].drop_duplicates(["team", "gsis_id"])
    two = [pd.DataFrame({"team": r.team, "gsis_id": r.gsis_id, "position": r.position, "key": [ENT.person(x) for x in v]})
           for v in (r.full_name, r.football_name.fillna("") + " " + r.last_name.fillna(""))]
    return pd.concat(two).drop_duplicates().sort_values(["team", "key", "gsis_id"], ignore_index=True)


def schedule(path, season, week):
    """(schedule as text without prices, first kickoff date, starters named by the file, kickoffs of finished games)."""
    g = pd.read_csv(path, dtype=str, keep_default_na=False)
    g = g[g.season.astype(int) >= season - 4].reset_index(drop=True)
    slate = g[(g.season == str(season)) & (g.week == str(week)) & (g.game_type == "REG")]
    if slate.empty:
        raise Refused("WEEK_NOT_IN_SCHEDULE")
    first = slate.gameday.min()
    named = {getattr(r, f"{s}_team"): getattr(r, f"{s}_qb_id") for r in slate.itertuples() for s in ("home", "away")}
    done = [SD.kickoff(r) for r in g[(g.home_score != "") & (g.gameday >= first)].itertuples()]
    g[list(MARKET)] = ""
    g.loc[g.gameday >= first, list(RESULT)] = ""
    return g, first, named, done


def build(data, cache, out, season, week, asof, slate_from_schedule=False):
    data, cache, out = Path(data), Path(cache), Path(out)
    built = datetime.now(timezone.utc)
    if asof > built:
        raise Refused("ASOF_IN_THE_FUTURE")
    out.mkdir(parents=True)                                       # never writes over an earlier folder
    g, first, named, done = schedule(data / "games.csv", season, week)
    g.to_csv(out / "games.csv", index=False)
    dr = pd.read_parquet(cache / "drives.parquet")
    past = (dr.date < first).to_numpy()
    k = int(np.flatnonzero(past)[-1]) + 1 if past.any() else 0
    if not k or not past[:k].all():
        raise Refused("DRIVES_NOT_IN_DATE_ORDER" if k else "NO_EARLIER_GAMES")
    dr = dr.iloc[:k]
    dr.to_parquet(out / "drives.parquet")
    pd.read_parquet(cache / "plays.parquet").iloc[:int(dr.p0.iat[-1] + dr.n_plays.iat[-1])].to_parquet(out / "plays.parquet")
    for name in ("offense", "defense"):
        t = pd.read_parquet(cache / f"{name}.parquet")
        t[t.date < first].to_parquet(out / f"{name}.parquet")
    a = pd.read_parquet(cache / "avail.parquet")
    a[(a.season == season) & (a.week == week)].drop(columns="played").to_parquet(out / "avail.parquet")
    name_table(pd.read_parquet(data / f"rw_{season}.parquet"), week).to_parquet(out / "names.parquet")
    m = {"schema": SCHEMA, "season": season, "week": week, "first_date": first, "asof_utc": iso(asof), "built_utc": iso(built),
         "replay": any(t > asof for t in done),                   # the source files already know results from after `asof`
         "files": {f: hashlib.sha256((out / f).read_bytes()).hexdigest() for f in FILES}}
    (out / "manifest.json").write_text(json.dumps(m, indent=1) + "\n")
    if slate_from_schedule:
        (out / "slate.json").write_text(json.dumps({
            "schema": SLATE_SCHEMA, "season": season, "week": week, "asof_utc": iso(asof), "out": {},
            "source": "nflverse schedule starter field; for a finished game this is the man who started",
            "starters": {t: q for t, q in sorted(named.items()) if q}}, indent=1) + "\n")
    return m


def main():
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for k in ("data", "cache", "out"):
        a.add_argument("--" + k, required=True)
    a.add_argument("--season", type=int, required=True)
    a.add_argument("--week", type=int, required=True)
    a.add_argument("--asof-utc", required=True, help="when the nflverse files were downloaded; for a past date, the time being replayed")
    a.add_argument("--slate-from-schedule", action="store_true")
    a = a.parse_args()
    asof = datetime.fromisoformat(a.asof_utc.replace("Z", "+00:00"))
    if asof.tzinfo is None:
        raise SystemExit("ASOF_NEEDS_A_TIMEZONE")
    print(json.dumps(build(a.data, a.cache, a.out, a.season, a.week, asof, a.slate_from_schedule), indent=1))


if __name__ == "__main__":
    main()
