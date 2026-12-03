"""Run every adapter, write normalized parquet (outside the repo) and coverage tables.

    ODDS_DATA_ROOT=/workspace/odds_registry/odds_data python -m research.odds_sources.build
"""
from __future__ import annotations
import json, sys, time
from .adapters import (jdsb123_oddsapi, theoddsgap_sample, sbro_finned, sbr_beckettrj, nflverse_games,
                       minmaxxxer_consensus, oddsapiio_sample, archangel_kaggle, misc_kaggle, propline_props, espn_core, cfbfastr_lines)
from .adapters._base import DATA_ROOT
from .schema import to_frame

HOLDOUT = ("2026-11-10", "2026-12-01")   # spent CBB holdout: never ingested from ESPN cache

from .adapters._base import RAW

ADAPTERS = {
    "jdsb123_ncaam_oddsapi": jdsb123_oddsapi.load,
    "theoddsgap_sample_week": theoddsgap_sample.load,
    "sbro_via_finned_tech": sbro_finned.load,
    "sbr_via_beckettrj": sbr_beckettrj.load,
    "nflverse_nfldata_games": nflverse_games.load,
    "minmaxxxer_consensus": minmaxxxer_consensus.load,
    "oddsapiio_closing_sample": oddsapiio_sample.load,
    "archangel0x01_kaggle": archangel_kaggle.load,
    "cfbfastr_cfb_line_odds": cfbfastr_lines.load,
    "archangel0x01_line_history": lambda: archangel_kaggle.load(sports=("LH",)),
    "cviaxmiwnptr_nba": misc_kaggle.load_cviax,
    "spreadspoke_nfl": misc_kaggle.load_spreadspoke,
    "mgm_via_yahoo": misc_kaggle.load_mgm,
    "propline_props_kaggle": propline_props.load,
    "espn_core_odds_cbb": lambda: espn_core.load(exclude_dates=HOLDOUT),
    # ESPN samples fetched by fetch_espn_sample.py (non-CBB cross-check reference windows)
    **{f"espn_core_odds_{s.lower()}": (lambda s=s: espn_core.load(raw=RAW / "espn" / s.lower(), sport=s))
       for s in ("NBA", "NHL", "NFL", "MLB", "CFB")},
}


def coverage(df):
    """Game-level coverage per sport/season/source/book/market/period/kind.
    A game counts as priced/lined/timestamped/mapped if ANY of its rows in the
    group is (sources may split one game across files)."""
    import pandas as pd
    df = df.assign(gkey=df["source_event_id"].astype(str),
                   has_price=df["price_american"].notna(), has_line=df["line"].notna(),
                   has_ts=df["timestamp_utc"].notna(), mapped=df["home_team_id"].notna() & df["away_team_id"].notna())
    keys = ["sport", "season", "source", "sportsbook", "market", "period", "timestamp_kind", "close_trust"]
    per_game = df.groupby(keys + ["gkey"], dropna=False).agg(
        has_price=("has_price", "max"), has_line=("has_line", "max"), has_ts=("has_ts", "max"),
        mapped=("mapped", "max"), rows=("gkey", "size"), d=("game_date", "min")).reset_index()
    out = per_game.groupby(keys, dropna=False).agg(
        games=("gkey", "nunique"), rows=("rows", "sum"),
        games_priced=("has_price", "sum"), games_lined=("has_line", "sum"), games_timestamped=("has_ts", "sum"),
        games_team_mapped=("mapped", "sum"), first_date=("d", "min"), last_date=("d", "max")).reset_index()
    for c in ("games_priced", "games_lined", "games_timestamped", "games_team_mapped"):
        out[c] = out[c].astype(int)
    return out


def main(only=None):
    import pandas as pd
    outdir = DATA_ROOT / "normalized"
    outdir.mkdir(parents=True, exist_ok=True)
    summary, covs = {}, []
    for name, fn in ADAPTERS.items():
        if only and name not in only:
            continue
        t = time.time()
        rows, rej = fn()
        df = to_frame(rows)
        df.to_parquet(outdir / f"{name}.parquet", index=False)
        summary[name] = {"rows": len(df), "rejected": rej.counts, "seconds": round(time.time() - t, 1),
                         "sportsbooks": int(df["sportsbook"].nunique()) if len(df) else 0}
        if len(df):
            covs.append(coverage(df))
        print(name, summary[name], flush=True)
    sp = outdir / "build_summary.json"
    if only and sp.exists():                      # partial rebuild: merge into the existing summary, recompute coverage
        merged = json.loads(sp.read_text())
        merged.update(summary)
        sp.write_text(json.dumps(merged, indent=1))
        coverage_only()
        return summary
    if covs:
        pd.concat(covs).to_csv(outdir / "coverage_all.csv", index=False)
    sp.write_text(json.dumps(summary, indent=1))
    return summary


def coverage_only():
    import pandas as pd
    outdir = DATA_ROOT / "normalized"
    covs = [coverage(pd.read_parquet(outdir / f"{n}.parquet")) for n in ADAPTERS if (outdir / f"{n}.parquet").exists()]
    cov = pd.concat(covs)
    cov.to_csv(outdir / "coverage_all.csv", index=False)
    return cov


if __name__ == "__main__":
    if sys.argv[1:] == ["--coverage-only"]:
        coverage_only()
    else:
        main(set(sys.argv[1:]) or None)
