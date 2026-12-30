# CFB injury / opt-out feed: audit, source evaluation and fix (2026-12-30)

PAPER / 0u / NON_COUNTED. Free public sources only. USD 0. No CFBD calls were made.
Base: main fe7286bcd03f9d5dee2aedf1aa6052def822f326. Branch: grok/cfb-injury-feed-20261230.

## 1. Audit of the current path (main)

Path: manual file models/cfb/injuries/<date>.json (schema sportsedge-cfb-injuries-v1)
-> cfb_injury_intake.load_manual_capture (schema validation, SHA-256 receipt)
-> cfb_run_it.main --injuries -> INJ.merge (manual overrides inline lines-intake rows,
role from position, only OUT applied, one QB penalty per team, backup QB listed only)
-> model ctx["injuries"] -> card notes and eligibility().

What works:
- A bad manual file fails closed (schema, status, team not in teams_reviewed, prospective
  offset checks) before any provider access (test_cfb_injury_preflight).
- With a manual file, teams on the card that are not in teams_reviewed are reported:
  note "injury coverage missing: ..." and eligibility INJURY_COVERAGE_PARTIAL.
- Review older than 6 h -> INJURY_REVIEW_STALE (eligibility only; rows still applied).
- Missing/future/unparseable injuries_reviewed_utc with applied rows -> affected games withheld
  (INJURY_VINTAGE_UNVERIFIABLE).
- Bowl runs (--include-postseason) require --injuries; a live bowl review must name teams and
  be timestamped before the run starts.
- PR #852 (merged 2026-12-26): --cfbd-replay re-uses a saved, hash-bound CFBD capture with no
  CFBD call; one QB penalty per team; a QB with "starter": false is listed, not applied.

Gaps:
1. Missing report treated as no flag. If the lines intake carries "injuries": [] (or any list)
   and no manual file is given, the intake has no injury_teams_reviewed, so
   missing_coverage() returns [] and eligibility adds no coverage reason.
   test_cfb_injury_intake.test_no_coverage_list_keeps_legacy_eligibility pins this behaviour.
2. The phone bridge (tools/run_it_bridge_main.py) always passes --allow-no-injury-feed and
   never passes --injuries; tools/run_it_bridge.py writes
   "injuries_note": "no injury feed; owner rule: lines account for injuries". The run proceeds;
   the card says "injuries: none supplied" and eligibility lists INJURY_INTAKE_MISSING, but the
   state stays RESEARCH_ONLY and no game is held for missing injuries.
3. Coverage is team-level only and depends on the operator listing every team checked. There is
   no machine source and no receipt for "checked and healthy".
4. Opt-outs and portal departures have no explicit representation: they must be typed as OUT
   with a free-text source. Nothing distinguishes an opt-out from an injury in the card.
5. Staleness (6 h) is an eligibility reason only; stale rows still move projections on main.
   Open draft PR #868 (claude) tightens this (review older than 24 h covers no team) and
   hardens inline rows. This branch does not edit cfb_injury_intake.py or cfb_run_it.py, so it
   does not conflict with #868.
6. No point-in-time check ties an injury report to each game's kickoff beyond the review clock
   versus the run clock.

## 2. Source evaluation (checked 2026-12-30, about 07:17 CT)

| Source | Result | Verdict |
|---|---|---|
| sportsdataverse-data release espn_cfb_injuries | Assets: injuries_2026.parquet (12,515 bytes, sha256 8f2827709e28717591fed63e1ad43616ec890b867e0cdefbdedb183b4cb0cb12), timestamp.json, timestamp.txt. Last written 2026-12-30 06:13:38 UTC (00:13 CT). 342 rows, 27 columns, 114 daily as_of_date values from 2026-09-03 to 2026-12-30 (missing 10-05, 11-23, 11-30, 12-07, 12-09). Every day has the same 3 rows: Florida WR Kahleil Jackson (Out, injury_date 2020-11-21), Rice WR Braylen Walker (Active, 2022-11-26), Virginia PK Will Bettridge (Active, 2022-11-03). License CC-BY-4.0 (attribution required). | Fresh file, stale content. Not usable as coverage. Usable only as a receipted, listed-only supplement. |
| ESPN league-wide site.api.espn.com/apis/site/v2/sports/football/college-football/injuries | HTTP 200, 28,631 bytes, sha256 68e77e379f0b5d764396c166e9e7a614d4e3bb1060dccaf3550fd91ff88872ef. Same 3 teams and 3 rows. | Same stale content. |
| ESPN team endpoints (site .../teams/333/injuries, core .../teams/333/injuries) | {} and {"count":0,...}. Core league endpoint: 404. | Empty is not "no injuries". Not usable. |
| ESPN teams list (site API) | 763 teams with id, location, displayName. | Useful only for team_id -> school mapping. |
| CFBD | Not called (quota hold until Jan 1). Documented as having no injury endpoint. | Not used. |
| Team releases, beat writers, bowl opt-out reports | Public, free, but unstructured and per team. | Remain the manual source; recorded with a source field. |

Conclusion: no free programmatic CFB injury or opt-out source gives real coverage today. The fix
therefore adds receipted ingestion and explicit coverage states, and keeps the manual file as the
only source that can mark a team COVERED.

## 3. Design implemented

New standalone module models/cfb/cfb_injury_feed.py (not imported by cfb_run_it, so the runner's
code graph and lineage hashes are unchanged) and tests models/cfb/test_cfb_injury_feed.py.

- Inputs: sportsdataverse snapshot (parquet via pyarrow, or a JSON export of the rows), optional
  ESPN league-wide JSON, optional manual file, games list with kickoff_utc.
- Receipt per feed: source URL, downloaded_utc, SHA-256 and bytes of the raw file, format, row
  count, as_of dates present. A local file requires --snapshot-downloaded-utc.
- Point in time: per game, the latest as_of_date strictly before the kickoff UTC date is used.
  Snapshots dated on or after the kickoff date are rejected for that game (LOOKAHEAD_REJECTED),
  because a same-day snapshot's time of day is unknown. Snapshot dates after the download date
  are refused.
- Mapping: ESPN "School Mascot" -> school name by ESPN team_id -> location when --espn-teams is
  given, else longest known-school prefix; ambiguous or unknown -> unmatched, never applied.
- Merge: output manual_merged_injuries.json in sportsedge-cfb-injuries-v1 for
  cfb_run_it.py --injuries. Manual rows are kept and win over feed rows for the same
  team+player. Feed rows are listed in the receipt only, unless --apply-feed-rows; even then
  only OUT rows with a model role, mapped team, injury_date within 21 days of the snapshot,
  and a team without manual review.
- Coverage per team per game: COVERED (fresh manual review), STALE (manual review older than
  6 h or in the future), MISSING (no manual review). STALE and MISSING are listed in "holds".
  Feed rows never create coverage.
- Opt-outs / portal: manual rows may carry availability opt_out or portal and need a source;
  status OPT_OUT is accepted and written as OUT with [opt_out] in the source note.

Real-data check (local, not committed): snapshot + ESPN league JSON, two synthetic games.
Receipt sha256 3732b1784d86aed70955ced521bf12c4b9a0ffa1438e60e7c12b6c1896ce56aa. All four
team-games MISSING (HOLD); the three ESPN rows are listed as leftovers; the game kicking off
2026-12-30T20:00Z rejected the 2026-12-30 snapshot and the ESPN league JSON as lookahead.

## 4. Not changed
No frozen file, no file under research/freezes, no runner, no workflow. models/ is a protected
prefix, so the draft PR carries docs/governance/changes/pr-<n>.json.
