"""Downloaded season files -> the input directory adapter.py reads. PAPER / 0u, research lane. Downloads nothing.

python cbb_refresh.py --raw DIR --out INPUTS --season 2027 [--before 2026-12-07]

Once a season: put the files named in SOURCES.md in --raw and run build.py there; the state the ratings had at
the end of the last season comes from its design.parquet and pbox.parquet (cached as prior_<season>.json).
Every day: replace play_by_play_, mbb_schedule_ and player_box_<season>.parquet in --raw and run this again
(about a minute). The current season is always rebuilt from those files, never from build.py's caches.
--before keeps only games played before that day, to replay a past date.

No score, result or status is written to the directory. The manifest holds the hash of every file read and
written; the adapter refuses a directory whose files do not match it.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from research.cbb_possession_sim.adapter import FILES, M, SCHEMA, sha  # noqa: E402

SOURCES = ("play_by_play", "mbb_schedule", "player_box")
SCHEDULE = ["game_id", "season", "start_date", "home_id", "away_id", "neutral_site",
            *(s + k for s in ("home_", "away_") for k in ("location", "display_name", "short_display_name", "abbreviation"))]
OFF = ("STATUS_CANCELED", "STATUS_POSTPONED")


def prior(raw, season):
    """{rate: state} after the last game of the season before, from build.py's design rows."""
    path, cache = raw / "design.parquet", raw / f"prior_{season - 1}.json"
    if not path.exists() or not (raw / "pbox.parquet").exists():
        raise SystemExit("BLOCKED:RUN_BUILD_PY_ONCE_FOR_THE_SEASONS_BEFORE")
    key = {"design_sha256": sha(path.read_bytes()), "ridge": repr(sorted(M.build.RIDGE.items()))}
    if cache.exists():
        doc = json.loads(cache.read_text())
        if {k: doc.get(k) for k in key} == key:
            return doc
    d = pd.read_parquet(path)
    d, last = d[d.season < season], {}
    if d.season.max() != season - 1:
        raise SystemExit("BLOCKED:NO_ROWS_FOR_THE_SEASON_BEFORE")
    M.build.pregame(d, finals=last)
    doc = {**key, "season": season - 1, "states": {k: v[season - 1] for k, v in last.items()}}
    cache.write_text(json.dumps(doc))
    return doc


def schedule_table(s):
    """Who plays whom, when and where, with teams outside Division I pooled as in ratings.py. No scores."""
    n = pd.concat([s.home_id, s.away_id]).value_counts()
    d1 = set(n[n >= M.ratings.MIN_GAMES].index)
    out = s.loc[~s.status_type_name.isin(OFF), SCHEDULE].rename(columns={"neutral_site": "neutral"})
    out["neutral"], out["date"] = out.neutral.astype(bool), pd.to_datetime(s.game_date).reindex(out.index)
    for side in ("home", "away"):
        out[side] = out[side + "_id"].where(out[side + "_id"].isin(d1), M.ratings.NON_D1)
    return out[(out.home_id > 0) & (out.away_id > 0)].sort_values(["date", "game_id"]).reset_index(drop=True)


def refresh(raw, out, season, before=None):
    raw, out = Path(raw), Path(out)
    src = {k: raw / f"{k}_{season}.parquet" for k in SOURCES}
    for p in src.values():
        if not p.exists():
            raise SystemExit("BLOCKED:MISSING_SOURCE:" + p.name)
    start = prior(raw, season)
    s = pd.read_parquet(src["mbb_schedule"])
    pbp = pd.read_parquet(src["play_by_play"], columns=M.extract.COLUMNS)
    poss = M.extract.possessions(pbp)
    g = M.ratings.games_table(s, poss, M.extract.half_scores(pbp))
    if before:
        g = g[g.date < pd.Timestamp(before)]
    design = M.ratings.design(g, M.ratings.rate_rows(poss[poss.game_id.isin(g.game_id)]))
    g = g[g.game_id.isin(design.game_id)]
    old = pd.read_parquet(raw / "pbox.parquet")
    players = pd.concat([old[old.season == season - 1], M.players.box_rows(pd.read_parquet(src["player_box"]), g)], ignore_index=True)
    out.mkdir(parents=True, exist_ok=True)
    (out / "manifest.json").unlink(missing_ok=True)              # a broken run leaves a directory nobody will read
    tables = (schedule_table(s), g[["game_id", "season", "date", "tip_utc", "home", "away", "neutral"]], design, players)
    for name, t in zip(FILES, tables):
        t.reset_index(drop=True).to_parquet(out / name)
    (out / FILES[4]).write_text(json.dumps(start))
    man = {"schema": SCHEMA, "status": "PAPER_0U_UNVALIDATED", "season": season, "games": len(g), "before": before,
           "last_day": str(g.date.max())[:10], "built_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "source": "SportsDataverse GitHub releases, CC BY 4.0, ESPN-derived",
           "sources": {p.name: sha(p.read_bytes()) for p in src.values()}, "files": {n: sha((out / n).read_bytes()) for n in FILES}}
    (out / "manifest.json").write_text(json.dumps(man, indent=1) + "\n")
    return man


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--raw", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--season", required=True, type=int)
    a.add_argument("--before")
    a = a.parse_args()
    m = refresh(a.raw, a.out, a.season, a.before)
    print(json.dumps({k: m[k] for k in ("season", "games", "last_day", "before")}))
