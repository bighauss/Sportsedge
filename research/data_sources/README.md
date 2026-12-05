# research/data_sources — free model-input sources (PAPER / 0u / NON_COUNTED)

This is the sibling of `research/odds_sources`. It covers non-odds inputs: ratings
inputs, box scores, PBP, schedules, injuries, rosters/transfers, weather, venues,
officials, and results for grading.

- `REGISTRY.md` / `registry.json`: one entry per candidate, with licence, freshness,
  coverage, timestamps, leakage, ToS/robots and a verdict (`registry_sources.py`).
- `reports/coverage.md|csv`: coverage measured on the cached samples, after the
  adapters' leakage filters (`python -m research.data_sources.coverage`).
- `RECOMMENDATIONS.md`: a prioritized per-sport list of inputs that could add
  information versus DK. It is unverified until backtested.
- `adapters/`: small loaders (nflverse, hoopR mbb, sportsdataverse-data releases,
  MLB statsapi / NHL api-web / ESPN injuries JSON, golfastr ESPN-only).
  - Every loader exposes `available_at_utc` and `asof_basis`.
  - Every loader drops post-game or excluded columns.
  - The loaders enforce a strict before-start filter where timestamps exist.
- `probe_github.py`: GitHub metadata via `gh api`.
- `fetch_samples.py`: downloads samples via `gh` releases/contents and the
  robots-checked, throttled `polite_fetch` into `$DATA_SOURCES_ROOT/raw`.
- `make_fixtures.py`: cuts real excerpts into `$DATA_SOURCES_ROOT/fixtures`, outside
  the repo.
- `tests/`: synthetic leakage tests plus real-excerpt tests, which skip when the
  fixtures are absent.

Raw and fixture data never enter the repo (repo policy). The default
`DATA_SOURCES_ROOT` is `/workspace/data_sources`.

```
python -m research.data_sources.fetch_samples
python -m research.data_sources.make_fixtures
python -m research.data_sources.coverage
python -m research.data_sources.make_registry
python -m pytest -q research/data_sources/tests
```
