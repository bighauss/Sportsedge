# research/odds_sources - historical odds source audit (PAPER / 0u / NON_COUNTED)

Research tooling only. Nothing here feeds a production model; the frozen
production models and the spent CBB holdout (2026-11-10 .. 2026-12-01) are not
touched (the ESPN CBB loader drops those dates).

## What is here

| file | purpose |
|---|---|
| `REGISTRY.md`, `registry.json` | source registry: access test, licence/ToS, auth, measured coverage, ESPN cross-check, close-trust class, verdicts |
| `registry_sources.py` | hand-recorded access/licence facts per source (tested 2026-12-02 CT) |
| `schema.py` | unified long-format `OddsRow` (one row per priced side) + fail-closed validator |
| `teams.py`, `teams_espn.json` | exact-match team -> ESPN team id mapping (hand alias table, no fuzzy matching) |
| `adapters/*.py` | one loader per source -> `OddsRow`s |
| `build.py` | runs all adapters -> `$ODDS_DATA_ROOT/normalized/*.parquet`, `coverage_all.csv`, `build_summary.json` |
| `crosscheck.py`, `run_crosschecks.py` | ESPN agreement by book/market -> `normalized/crosscheck_all.csv` |
| `polite_fetch.py` | robots.txt-checked, throttled, cached fetcher with sha256 + fetch log |
| `fetch_espn_sample.py` | ESPN scoreboard + core-odds sample windows for NBA/NHL/NFL/MLB/CFB (1 req/s, skips the CBB holdout) |
| `make_fixtures.py` | cuts tiny real excerpts of permissively licensed sources into `$ODDS_DATA_ROOT/fixtures/` (outside the repo) |
| `make_registry.py` | builds `registry.json` + `REGISTRY.md` from measured outputs |

## Key rules encoded

* `sportsbook` is the exact book key. Consensus/aggregator/projection rows use
  `consensus:*` and `is_consensus=True`; the validator rejects any consensus row
  mentioning DraftKings. Unnamed single sources use `unattributed:*`.
* `timestamp_kind` (open / close / snapshot / last_listed) and `close_trust`
  (verified_pregame_timestamp / snapshot_pre_commence / asserted_close_untimed /
  archived_final_untimed / opening / unknown) are separate: an archived "close"
  is never promoted to a verified closing line.
* ESPN live providers (200 "DraftKings - Live Odds", 59 "ESPN Bet - Live Odds")
  are excluded; only 100 (DraftKings) and 58 (ESPN BET) are kept.
* Season label: CBB/NBA/NHL = season end year; NFL/CFB = start year; MLB = calendar year.

## Data root (outside the repo)

Raw odds archives stay OUT of the public repo (repo policy + many sources have
no licence or are non-commercial). Default `ODDS_DATA_ROOT=/workspace/odds_registry/odds_data`:

```
raw/github/<owner>_<repo>/      shallow clones (JDSB123 is 330 MB)
raw/kaggle/<owner>_<slug>/files  anonymous Kaggle public-API downloads
raw/hf/<owner>/<dataset>/        Hugging Face resolve/main downloads
raw/web/<host>/                  polite_fetch cache (*.body + *.meta.json); TheOddsGap CSV is 240 MB
raw/web/robots/                  robots.txt snapshots
raw/espn/<sport>/{sb,odds}       ESPN sample windows
normalized/                      parquet per source, coverage_all.csv, build_summary.json, crosscheck_all.csv
fetch_log.jsonl                  every HTTP fetch (url, status, utc time, bytes, sha256)
```

The ESPN CBB cache is read (never written) from `ESPN_CBB_RAW`
(default `/workspace/cbb_audit_grok/espn_raw`, owned by another worker).

## Reproduce

```
export ODDS_DATA_ROOT=/workspace/odds_registry/odds_data
python -m research.odds_sources.build                 # ~3 min, all adapters
python -m research.odds_sources.run_crosschecks
python -m research.odds_sources.make_registry
python -m research.odds_sources.make_fixtures
python -m pytest research/odds_sources/tests -q
```

Re-downloading the raw data: clone the GitHub repos listed in `REGISTRY.md`;
Kaggle: `curl -L https://www.kaggle.com/api/v1/datasets/download/<owner>/<slug>`;
HF: `https://huggingface.co/datasets/<id>/resolve/main/<file>`; TheOddsGap
sample: `polite_fetch.get("https://theoddsgap.com/api/odds-export.csv")` (once).

## Tests

`tests/test_adapters.py` runs schema/team-mapping guard tests anywhere, and
adapter tests on real excerpts that live OUTSIDE the repo
(`$ODDS_DATA_ROOT/fixtures`, built by `make_fixtures.py`, attribution in
`fixtures/ATTRIBUTION.md`) plus local-cache tests for JDSB123, nflverse and
ESPN. Those skip when the data is absent, so CI without the private data
runs only the guard tests. Expected values are read from the raw file at test
time; no odds values are hard-coded in the repo.

## Licensing caveats

JDSB123 (no licence; upstream paid The Odds API), nflverse nfldata (no licence)
and ESPN data are inspected for research only and are not committed.
TheOddsGap sample is CC BY-NC (attribution to theoddsgap.com), spreadspoke
CC BY-NC-SA, MGM CC BY-SA - non-commercial / share-alike terms apply.
