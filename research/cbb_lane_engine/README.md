# CBB lane engine ("Torvik A0", Rocky's lane): frozen logged challenger. PAPER / 0u

Ruling of 2026-12-12 (`docs/MODEL_STANDARD.md`): the repo engine (`models/cbb/cbb_run_it.py`) is the CBB
card of record from 2026-12-13. This engine runs beside it as a **logged challenger only** and never makes a
card pick. PR-CAL-1 continues on its stream. Nothing here is imported by any repo module.

**Source.** `lane_engine_bundle_20261212.zip` from the owner's Drive folder, 137,170 bytes, sha256 `1e289ed9…`.
All 37 inventory rows in `MANIFEST.md` were re-hashed on receipt: every size and sha256 matched, with no file
missing and none unlisted. The files are committed byte-for-byte as received (`FREEZE.json`;
`test_lane_engine_freeze.py` enforces it). `MANIFEST.md` is Rocky's own index of the execution chain, the
parameters, the inline overrides that actually ran (team-total SD 0.60 × sig_t, 1H shares 0.557 / 0.471),
the card rules and the unresolved items.

## What is in the public repo and what is not
The repo is public, and anything carrying DK prices stays private (standard item 6).
- **Committed (10 files):** both parameter files and the seven pricers/tools whose only price-like literals
  are the owner band/cap constants (−179..+199, +200, +250) or an *assumed* −110, plus `MANIFEST.md`.
- **Already in the repo:** `research/crosscheck/hasla_torvik_divergence.py` (commit 104fa90c). It is the
  same sha256 as the bundled copy, but the scripts load it from a workspace path.
- **Hash only (27 files), bytes kept in the private Drive bundle:**
  - every card, summary and run record;
  - `priced_corrected.csv` (the frozen reprice of record, `a697985b…`) and the event-page verification text;
  - **five code files that embed transcribed DK prices inline:**
    - `build_lines.py`;
    - `price_verified.py`;
    - `price_frozen.py`;
    - `price_corrected.py`, the **final reprice that produced the Dec 12 card of record**, with its hardcoded VERIFIED table;
    - `price_illinois_dk.py`.

  So the operative final pricer is pinned by hash in public but readable only from the private bundle.

## Open items (carried from the manifest, not resolved here)
1. The scripts re-implement the A0 `project_game` construction inline. No equivalence test against
   `project_game.py` was run, and that file is not bundled.
2. Dec 11 lineage file (`price_evening.py`) is cited but not bundled.
3. The refit machinery is not bundled, only its output. The parameter hash chain does verify:
   `params_bn.json` = `fcd61cdf…`, which is the `source_sha256` recorded in the installed set.
4. Card rules and the repaired treatment live inline in the scripts. There is no config file.
5. The scripts hard-code workspace paths (`/home/hatch/workspace/...`) and their data inputs are not in the
   repo (hashes in `MANIFEST.md`), so they do not run from this checkout. Reproducing a lane number needs the
   private inputs; until a re-run reproduces `a697985b…` from them, the outputs are frozen-by-hash, not re-verified.
