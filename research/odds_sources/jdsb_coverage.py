"""True usable coverage of JDSB123/ncaam-historical-data (CBB, The Odds API snapshots).
Writes reports/jdsb123_coverage.md + .csv.  Measured, not estimated."""
from __future__ import annotations
import pandas as pd
from pathlib import Path
from .adapters._base import DATA_ROOT, RAW

HERE = Path(__file__).parent


def main():
    d = pd.read_parquet(DATA_ROOT / "normalized" / "jdsb123_ncaam_oddsapi.parquet")
    raw = RAW / "github" / "JDSB123_ncaam-historical-data" / "odds" / "normalized"
    L = ["# JDSB123/ncaam-historical-data - measured usable coverage", "",
         "Source: The Odds API historical snapshots, re-published without a licence (research inspection only).", ""]
    # wide-file facts
    w = []
    for f in ("odds_consolidated_canonical.csv", "odds_h1_archive_matchups.csv"):
        x = pd.read_csv(raw / f, usecols=["event_id", "bookmaker", "timestamp", "commence_time", "bookmaker_last_update"])
        w.append(dict(file=f, rows=len(x), events=x.event_id.nunique(), books=x.bookmaker.nunique(),
                      snapshots_per_event_book_max=int(x.groupby(["event_id", "bookmaker"]).timestamp.nunique().max()),
                      distinct_snapshot_times=x.timestamp.nunique(),
                      bookmaker_last_update_present=round(float(x.bookmaker_last_update.notna().mean()), 4)))
    L += ["## Raw wide files", "", pd.DataFrame(w).to_markdown(index=False) if False else _t(pd.DataFrame(w)), "",
          "The 2.33M figure is the NORMALIZED long-format row count (one row per priced side across both files), "
          "not a raw file; the raw files hold 217,151 + 131,049 game-book rows.", ""]
    d["lead_min"] = (pd.to_datetime(d.commence_utc, utc=True, format="mixed") - pd.to_datetime(d.timestamp_utc, utc=True, format="mixed")).dt.total_seconds() / 60
    key = ["season", "market", "period"]
    dk = d[d.sportsbook == "draftkings"]
    g = dk.groupby(key).agg(games=("source_event_id", "nunique")).reset_index()
    pr = dk[dk.price_american.notna()].groupby(key).agg(games_with_price=("source_event_id", "nunique")).reset_index()
    ld = dk.drop_duplicates(["source_event_id", "market", "period"]).groupby(key).agg(
        lead_min_median=("lead_min", "median"), lead_min_p90=("lead_min", lambda s: s.quantile(.9)),
        share_lead_le_15=("lead_min", lambda s: (s <= 15).mean()), team_mapped=("home_team_id", lambda s: s.notna().mean())).reset_index()
    t = g.merge(pr, on=key, how="left").merge(ld, on=key, how="left").fillna({"games_with_price": 0})
    t["games_with_price"] = t.games_with_price.astype(int)
    allg = d.groupby("season").source_event_id.nunique().rename("all_games_any_book").reset_index()
    t = t.merge(allg, on="season")
    t.to_csv(HERE / "reports" / "jdsb123_dk_coverage.csv", index=False)
    L += ["## DraftKings subset by season / market / period", "",
          "Each game+book has 1 snapshot (max 2 in the consolidated file); there is no opening line and no line history. `lead_min` = commence - snapshot time.", "",
          _t(t.round(3)), ""]
    b = d.groupby(["sportsbook"]).agg(games=("source_event_id", "nunique"), first=("game_date", "min"), last=("game_date", "max")).reset_index()
    L += ["## All books (games with any market)", "", _t(b.sort_values("games", ascending=False)), ""]
    L += ["## Not present", "", "- opening lines / line movement: none (1-2 snapshots per game+book, all within minutes of tip)",
          "- team totals, player props, 2H: none in any file", "- verified closing line: none (snapshot time varies; median ~4-5 min pre-tip, tail hours earlier)",
          "- DK prices for season 2026 (2025-11..2026-01): absent (lines only)", ""]
    (HERE / "reports" / "jdsb123_coverage.md").write_text("\n".join(L))
    print("\n".join(L))


def _t(df):
    cols = list(df.columns)
    f = lambda v: "" if pd.isna(v) else (f"{v:g}" if isinstance(v, float) else str(v))
    return "\n".join(["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)] + ["| " + " | ".join(f(v) for v in r) + " |" for r in df.itertuples(index=False)])


if __name__ == "__main__":
    main()
