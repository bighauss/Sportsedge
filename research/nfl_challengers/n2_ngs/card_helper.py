#!/usr/bin/env python3
"""Card helper — prints the NGS season-to-date lines next to card rows.
DESCRIPTIVE ONLY / NOT IN PROBABILITY. NGS never changes a price, a probability,
or a card. Missing player = NGS_NOT_QUALIFIED (never imputed).
Usage: python card_helper.py <picks_csv> [season]
"""
import csv, sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent


def std_block(parquet, weight_col, cols, season):
    df = pd.read_parquet(parquet)
    df = df[(df["season"] == season) & (df["week"] > 0) & (df["season_type"] == "REG")]
    out = {}
    for name, g in df.groupby("player_display_name"):
        w = g[weight_col].fillna(0)
        tw = w.sum()
        if tw <= 0:
            continue
        out[name] = (len(g), {c: float((w * g[c].fillna(0)).sum() / tw) for c in cols})
    return out


def main():
    picks_csv = Path(sys.argv[1])
    season = int(sys.argv[2]) if len(sys.argv) > 2 else 2026
    rec = std_block(HERE / "ngs_receiving.parquet", "targets",
                    ["avg_separation", "avg_yac_above_expectation", "avg_intended_air_yards", "catch_percentage"], season)
    rush = std_block(HERE / "ngs_rushing.parquet", "rush_attempts",
                     ["rush_yards_over_expected_per_att", "percent_attempts_gte_eight_defenders"], season)
    pas = std_block(HERE / "ngs_passing.parquet", "attempts",
                    ["avg_time_to_throw", "completion_percentage_above_expectation", "aggressiveness"], season)
    rows = list(csv.DictReader(open(picks_csv)))
    print(f"NGS season-to-date (2026 through the latest published week) — DESCRIPTIVE / NOT IN PROBABILITY")
    print(f"Source: nflverse NGS release, pulled 2026-12-06 (manifest ngs_manifest.jsonl).")
    for r in rows:
        name = (r.get("player") or "").strip()
        print(f"\n{r['pick']} ({r['game']})")
        if not name:
            print("  team row — no player NGS line")
            continue
        got = False
        if name in rec:
            n, f = rec[name]
            print(f"  receiving ({n} qualified weeks): separation {f['avg_separation']:.2f} yd, "
                  f"YAC above expectation {f['avg_yac_above_expectation']:+.2f}, "
                  f"intended air yards {f['avg_intended_air_yards']:.1f}, catch rate {f['catch_percentage']:.0f}%")
            got = True
        if name in rush:
            n, f = rush[name]
            print(f"  rushing ({n} qualified weeks): rush yards over expected/att {f['rush_yards_over_expected_per_att']:+.2f}, "
                  f"8+ in box {f['percent_attempts_gte_eight_defenders']:.0f}% of carries")
            got = True
        if name in pas:
            n, f = pas[name]
            print(f"  passing ({n} qualified weeks): time to throw {f['avg_time_to_throw']:.2f}s, "
                  f"completion % above expectation {f['completion_percentage_above_expectation']:+.1f}, "
                  f"aggressiveness {f['aggressiveness']:.1f}%")
            got = True
        if not got:
            print("  NGS_NOT_QUALIFIED — no qualifying NGS weeks this season; nothing imputed")


if __name__ == "__main__":
    main()
