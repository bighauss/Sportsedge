# Cross-check sources (built Dec 12, 2026, owner order)

Cross-checks ONLY. Nothing in this folder feeds a pricer, model, or card.
A divergence flags a game for review; it never creates or prices a play.
DraftKings remains the only benchmark. PAPER/0u.

## Sources, admission, and pullers

| Source | Lane | Data | Endpoint the puller uses | Admission |
|---|---|---|---|---|
| Haslametrics | CBB | Adj OE / DE / pace, 365 D1 teams | `https://haslametrics.com/ratings.xml` — the public XML the ratings page itself loads (updated daily; Last-Modified checked). The dated `ratings26.xml`/`ratings27.xml` files are stale preseason copies — do not use. | ADMITTED. robots.txt empty; no terms prohibition found on the about page. One fetch/day. |
| nfelo | NFL | Team Elo + record, 32 teams | `https://www.nfeloapp.com/nfl-power-ratings/` (server-rendered table) | ADMITTED. Open-source model on nflverse data; code public on GitHub. |
| DRatings | CBB/CFB/NFL | Per-game win % + predicted scores | `https://www.dratings.com/predictor/{ncaa-basketball,ncaa-football,nfl-football}-predictions/` | ADMITTED. Public predictor pages; times as published appear to be UTC — the snapshot keeps the raw string, do not treat as local tip times. |
| Baseball Savant | MLB | Statcast pitch-level CSV | `statcast_search/csv` endpoint | ADMITTED, DORMANT. Structure test only (fixed window 2025-09-28); no live pulls until the March 2027 MLB build. robots.txt allows all. |

Every puller mirrors the Torvik morning discipline: dated CSV snapshot in
`lane_intakes/<source>/` plus a JSON receipt (source URL, pull time
America/Chicago, bytes, sha256, row count). Haslametrics also saves the raw
XML beside the extracted CSV.

## Scripts

- `pull_haslametrics.py [YYYY-MM-DD]` → `lane_intakes/haslametrics_morning/`
- `pull_nfelo.py [YYYY-MM-DD]` → `lane_intakes/nfelo/`
- `pull_dratings.py [YYYY-MM-DD]` → `lane_intakes/dratings/` (one CSV per sport)
- `pull_baseballsavant.py [YYYY-MM-DD]` → `lane_intakes/baseballsavant/` (structure test)
- `hasla_torvik_divergence.py YYYY-MM-DD` → flags slate games where the
  Torvik-implied and Hasla-implied home margins differ by >= 5.0 pts
  (frozen HCA 2.0819 added identically to both). Full table saved to
  `lane_intakes/haslametrics_morning/<date>_divergence.csv`.

Run all with the pinned venv: `~/workspace/tmp/venv-ci/bin/python`.

## Integration commands (for the scheduled jobs — not yet wired)

CBB morning job, after the Torvik pull:
```
~/workspace/tmp/venv-ci/bin/python ~/workspace/sportsedge/crosscheck/pull_haslametrics.py
~/workspace/tmp/venv-ci/bin/python ~/workspace/sportsedge/crosscheck/pull_dratings.py
~/workspace/tmp/venv-ci/bin/python ~/workspace/sportsedge/crosscheck/hasla_torvik_divergence.py $(TZ=America/Chicago date +%F)
```
NFL window jobs (before the first Sunday window):
```
~/workspace/tmp/venv-ci/bin/python ~/workspace/sportsedge/crosscheck/pull_nfelo.py
```

## Provenance in this repo (added Dec 12 2026, PAPER/0u)

- Brought in unchanged from Rocky's handover bundle `handover_20261212.zip` (2,607,122 bytes, sha256 `ff14edbcfe55c46eceb0083a2351497073c59aed172e98bdc9645613a793f15a`). Every file was checked against the bundle's MANIFEST hashes.
- `receipts_2026-12-12/` holds the Dec 12 pull receipts: hashes and counts, no data. The pulled CSVs and the Haslametrics raw XML are third-party data and are **not** committed. Pullers write to `research/lane_intakes/`, which is gitignored.
- Paths in "Integration commands" above are workspace paths. In the repo the scripts are under `research/crosscheck/`; `pull_nfelo.py` and `pull_dratings.py` need `beautifulsoup4` and `lxml`.
- **Known defect, not yet fixed:** in `hasla_torvik_divergence.py` the aliases `siu edwardsville`→`siue` and `siue`→`siu edwardsville` point opposite ways, so SIU Edwardsville never matches across the two systems. The script lists it as unmatched (visible, not silent). Nothing prices from this file.
- **Dec 26 2026 owner ruling:** Haslametrics is manual only. `pull_haslametrics.py` now refuses before any request, so its bytes no longer match the bundle hash; the original is in git history.
- This puller is the shared Haslametrics puller named in `research/cbb_hasla/PREREG_CBB_HASLA_BLEND.md`. Committing it is that test plan's start condition.

### Offline peer comparison next to the canonical CBB card

After a CBB run, feed its private `cbb_card.json` into
`python -m research.crosscheck.cbb_peer_card --card ... --torvik ... --torvik-receipt ... --hasla ... --hasla-receipt ... --crosswalk ... --crosswalk-receipt ... --out ...`.
The explicitly reviewed local crosswalk uses `cbbd_team_id,torvik_team,hasla_team`
with exact source names (no fuzzy joins). The source/receipt pairs require
`source` of `torvik`, `haslametrics`, or `cbb_peer_exact_crosswalk`, respectively,
a SHA-256 of the supplied CSV bytes, and UTC `observed_utc` (or existing
Haslametrics `pulled_at_utc`), no later than the card freeze and at most 24 hours
old. These receipts bind bytes and the declared observation, not provider
publication time or authenticity. Do not fabricate them.

The sidecar uses the existing margin comparison, with zero HCA on a confirmed
neutral venue. It shows missing/ambiguous coverage and never reads quotes,
changes the card, blends a forecast, sizes a stake, or enrolls H1. The first
card tip is not proof of the first full slate tip required for H1. Use only
privately and do not run a late refresh as pregame evidence.
