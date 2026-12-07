# JDSB123/ncaam-historical-data - measured usable coverage

Source: The Odds API historical snapshots, re-published without a licence (research inspection only).

## Raw wide files

| file | rows | events | books | snapshots_per_event_book_max | distinct_snapshot_times | bookmaker_last_update_present |
|---|---|---|---|---|---|---|
| odds_consolidated_canonical.csv | 217151 | 27623 | 25 | 2 | 7967 | 0.9363 |
| odds_h1_archive_matchups.csv | 131049 | 17068 | 22 | 1 | 5128 | 0.9569 |

The 2.33M figure is the NORMALIZED long-format row count (one row per priced side across both files), not a raw file; the raw files hold 217,151 + 131,049 game-book rows.

## DraftKings subset by season / market / period

Each game+book has 1 snapshot (max 2 in the consolidated file); there is no opening line and no line history. `lead_min` = commence - snapshot time.

| season | market | period | games | games_with_price | lead_min_median | lead_min_p90 | share_lead_le_15 | team_mapped | all_games_any_book |
|---|---|---|---|---|---|---|---|---|---|
| 2021 | moneyline | fg | 2798 | 2798 | 5 | 5 | 0.995 | 0.993 | 3267 |
| 2021 | spread | fg | 2921 | 2921 | 5 | 5 | 0.995 | 0.993 | 3267 |
| 2021 | total | fg | 2919 | 2919 | 5 | 5 | 0.995 | 0.993 | 3267 |
| 2022 | moneyline | fg | 4436 | 4436 | 5 | 5 | 1 | 0.997 | 5011 |
| 2022 | spread | fg | 4455 | 4455 | 5 | 5 | 1 | 0.997 | 5011 |
| 2022 | total | fg | 4451 | 4451 | 5 | 5 | 1 | 0.997 | 5011 |
| 2023 | moneyline | fg | 5081 | 5081 | 4.367 | 4.367 | 0.999 | 0.994 | 5541 |
| 2023 | spread | fg | 5211 | 5211 | 4.367 | 4.367 | 0.999 | 0.994 | 5541 |
| 2023 | total | fg | 5162 | 5162 | 4.367 | 4.367 | 0.999 | 0.994 | 5541 |
| 2024 | moneyline | fg | 5102 | 5102 | 4.35 | 4.367 | 0.999 | 0.998 | 5682 |
| 2024 | spread | fg | 5359 | 5359 | 4.35 | 4.367 | 0.999 | 0.998 | 5682 |
| 2024 | spread | h1 | 5249 | 5249 | 4.35 | 4.367 | 0.999 | 0.998 | 5682 |
| 2024 | total | fg | 5356 | 5356 | 4.35 | 4.367 | 0.999 | 0.998 | 5682 |
| 2024 | total | h1 | 5250 | 5250 | 4.35 | 4.367 | 0.999 | 0.998 | 5682 |
| 2025 | moneyline | fg | 5630 | 5630 | 4.367 | 4.367 | 0.999 | 0.998 | 5738 |
| 2025 | spread | fg | 5712 | 5712 | 4.367 | 4.367 | 1 | 0.998 | 5738 |
| 2025 | spread | h1 | 5564 | 5564 | 4.367 | 4.367 | 1 | 0.998 | 5738 |
| 2025 | total | fg | 5709 | 5709 | 4.367 | 4.367 | 1 | 0.998 | 5738 |
| 2025 | total | h1 | 5564 | 5564 | 4.367 | 4.367 | 1 | 0.998 | 5738 |
| 2026 | spread | fg | 2376 | 0 | 4.383 | 4.383 | 0.988 | 0.998 | 2384 |
| 2026 | spread | h1 | 2290 | 0 | 4.383 | 4.383 | 0.987 | 0.998 | 2384 |
| 2026 | total | fg | 2376 | 0 | 4.383 | 4.383 | 0.988 | 0.998 | 2384 |
| 2026 | total | h1 | 2290 | 0 | 4.383 | 4.383 | 0.987 | 0.998 | 2384 |

## All books (games with any market)

| sportsbook | games | first | last |
|---|---|---|---|
| draftkings | 26043 | 2020-11-25 | 2026-01-07 |
| williamhill_us | 23781 | 2020-11-25 | 2025-04-04 |
| betrivers | 23678 | 2020-11-25 | 2025-04-08 |
| fanduel | 23175 | 2020-11-25 | 2025-11-04 |
| betmgm | 22073 | 2020-11-25 | 2025-04-08 |
| bovada | 21424 | 2020-11-25 | 2025-04-08 |
| lowvig | 20250 | 2020-11-25 | 2025-04-08 |
| betus | 18006 | 2021-11-10 | 2025-04-08 |
| betonlineag | 17275 | 2021-02-08 | 2025-04-08 |
| pointsbetus | 16745 | 2020-11-25 | 2024-04-09 |
| mybookieag | 15882 | 2020-11-25 | 2025-04-08 |
| wynnbet | 14149 | 2021-11-09 | 2024-04-09 |
| sugarhouse | 12355 | 2020-11-25 | 2023-04-04 |
| twinspires | 11524 | 2021-11-09 | 2023-12-13 |
| unibet_us | 10626 | 2022-11-07 | 2024-04-09 |
| barstool | 10314 | 2021-11-09 | 2023-11-14 |
| superbook | 9503 | 2022-12-09 | 2024-04-09 |
| gtbets | 8174 | 2020-11-25 | 2023-01-04 |
| unibet | 8167 | 2020-11-25 | 2022-04-05 |
| foxbet | 6097 | 2021-02-13 | 2023-04-04 |
| circasports | 5061 | 2022-11-07 | 2023-04-04 |
| betfair | 2156 | 2020-11-25 | 2023-01-15 |
| bookmaker | 1833 | 2020-11-25 | 2021-04-06 |
| caesars | 1205 | 2020-12-18 | 2021-04-06 |
| fanatics | 1107 | 2025-02-11 | 2025-04-08 |
| intertops | 506 | 2021-03-18 | 2023-01-08 |

## Not present

- opening lines / line movement: none (1-2 snapshots per game+book, all within minutes of tip)
- team totals, player props, 2H: none in any file
- verified closing line: none (snapshot time varies; median ~4-5 min pre-tip, tail hours earlier)
- DK prices for season 2026 (2025-11..2026-01): absent (lines only)
