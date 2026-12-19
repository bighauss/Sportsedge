# MANIFEST — Torvik CBB Lane Engine (Rocky's lane), frozen-challenger bundle

Built: Sat Dec 12, 2026 (America/Chicago), by Rocky's packaging pass.
Purpose: commit to bighauss/Sportsedge as a FROZEN CHALLENGER under the owner
ruling of Dec 12, 2026 (recorded on PR #692, docs/MODEL_STANDARD.md, commit
e2826229). PAPER / 0u throughout. No GitHub write was attempted by the packager;
this bundle travels via Drive and is committed by Claude Code, the same route
as the Dec 12 handover bundle.

## What this engine is / is not

- IS: Rocky's CBB lane pricer — the "Torvik A0" engine. Projections are the A0
  multiplicative construction on Bart Torvik morning-vintage ratings
  (pa = A.adjOE x H.adjDE / league_mean x poss/100 - HCA/2; ph mirrored),
  priced with the clean_bn_20261207 parameter set under normal-distribution
  margin/total/team-total models, blended 0.25 model / 0.75 DK no-vig.
- IS the engine that produced every Rocky CBB card of Dec 12, 2026, including
  the final card of record (CORRECTED_CARD.md; frozen reprice of record =
  runit_cbb_20261212_snapshots/priced_corrected.csv, sha256 a697985b...).
- IS NOT the card of record from Dec 13: by the Dec 12 ruling the REPO CBB
  engine (CBBD ratings) makes card picks from Dec 13. This engine runs beside
  it as a LOGGED CHALLENGER ONLY — it never makes a card pick again.
- PR-CAL-1 (the frozen calibration test) enrolls THIS engine's stream and
  carries on unchanged on it.
- Until this bundle is committed to the repo with these sha256 receipts, this
  engine's numbers are labelled UNVERIFIED (owner ruling, Dec 12).
- Is NOT the repo CBB engine, and does not implement the repo's two-source
  grading or any repo module. The scripts are self-contained (stdlib +
  scipy.stats.norm) apart from the one import noted below.

## How the Dec 12 cards were produced (execution chain)

1. runit_cbb_20261212/price_20261212.py — morning card (original treatment).
   SUPERSEDED the same day by the repaired run; kept for lineage.
2. runit_cbb_20261212_repaired/price_repaired.py — the REPAIRED treatment
   (owner-ordered one-off repairs of Dec 12; this machinery governed every
   later Dec 12 run). delta.py + DELTA.md record the repair deltas.
3. runit_cbb_20261212_recapture/price_refresh.py — midday recapture; the
   refreshed card governing 1:00–5:00 PM CT games.
4. runit_cbb_20261212_snapshots/build_lines.py — parses the owner's 2:42 PM
   DK screenshots/captures into lines_parsed.csv (input preparation).
5. runit_cbb_20261212_snapshots/price_snapshots.py — snapshot pricer; wrote
   priced.csv, whose ranked rows the later reprices carry forward.
6. runit_cbb_20261212_snapshots/price_fg.py — FG-markets pricer; wrote
   priced_fg.csv (also carried forward) and originates the FG-vs-1H-TT
   cross-market correlation rule used downstream.
7. runit_cbb_20261212_snapshots/price_verified.py — variant with the owner-
   ordered Hasla 70/30 blend switched ON (HASLA_W = 0.30). This produced the
   blended card that was WITHDRAWN on governance review; it is the no-stake
   Hasla challenger run (see CHALLENGER_HASLA.md), NOT a card of record.
8. runit_cbb_20261212_snapshots/price_frozen.py — frozen variant (HASLA_W =
   0.0) on the 2:49 PM full-board capture; wrote priced_frozen.csv /
   FROZEN_CARD.md. Superseded by the corrected run when that capture was
   impeached (it had read alternate spreads as mains).
9. runit_cbb_20261212_snapshots/price_corrected.py — FINAL frozen reprice:
   HASLA_W = 0.0 plus the hardcoded VERIFIED table (FG spread/total/TT
   replaced by the event-page verification pass of 3:01–3:04 PM CT,
   verification_eventpages_1501.txt). Wrote priced_corrected.csv (the frozen
   reprice of record) and CORRECTED_CARD.md (the final card of record; the
   owner removed FIU +24.5 from it at delivery under the blowout rule).
10. runit_illinois_tt_20261212/price_illinois_game.py + price_illinois_dk.py —
    owner-ordered one-off single-game drivers (Penn State @ Illinois) that
    copy the frozen engine's code verbatim (same params, same means/EV code).
    The raw run was withdrawn; the repaired re-run returned NO PLAY.

Runtime dependency: scripts 7–9 import sportsedge/crosscheck/
hasla_torvik_divergence.py at runtime via importlib (load_ratings + norm) —
bundled. With HASLA_W = 0.0 the Hasla margins are computed for the run record
only and never enter prices. NOTE: this same file was already committed to the
repo by Claude Code on Dec 12 (commit 104fa90c, handover bundle) — byte-
identical copy here for completeness of the execution chain.

## Frozen parameter values and where they live

Canonical file: unified_projection_engine_20261206/cbb_params_clean_bn_20261207.json
(the installed clean_bn_20261207 set; its source, cbb_clean_refit_20261207/
results/params_bn.json, is bundled and its sha256 fcd61cdf... matches the
source_sha256 recorded inside the installed file — provenance chain verified).
The same values are ALSO embedded inline as the dict P (plus HCA_FROZEN /
BLEND_MODEL_W constants) at the top of every pricer script listed above; the
inline copies are what actually executed on Dec 12.

- HCA (frozen): 2.0818576201182055 — params file key "hca"; inline HCA_FROZEN.
  Challenger HCA scenario 2.9 with sensitivity band 1.9–3.9 (inline SCEN in the
  reprice scripts; a play whose edge dies inside the band is held).
- sig_m (FG margin SD): 12.630004234064014
- sig_t (FG total SD): 17.385991336933994
- sig_tt (FG team-total SD, base): 10.744646361332919 — in the repaired/frozen
  runs this is OVERRIDDEN inline: P["sig_tt"] = 0.60 x sig_t (the CBB-R1a
  team-total factor, challenger treatment adopted for the Dec 12 cards).
- s_m (1H margin share, fitted): raw 0.6784434249063401 in the params file;
  the repaired/frozen runs OVERRIDE inline to 0.557.
- s_t (1H total share, fitted): raw 0.47198177499102045; repaired/frozen runs
  override inline to 0.471.
- sig_1h_m: 9.785780951770223; sig_1h_t: 10.304488216897639;
  sig_1h_tt: 7.105349855007338.
- Market blend: BLEND_MODEL_W = 0.25 (0.25 model / 0.75 DK no-vig), frozen.
- Blowout correction (repaired treatment): +4.1 applied only when the
  projected margin falls in the 20–25 band (BLOW_BAND / BLOW_CORR inline).
- Hasla weight in all frozen runs: HASLA_W = 0.0 (Torvik-only prices).

## Owner card rules applied by the engine (in code, inline in the pricers)

- Scope (CBB): FG + 1H spread, total, team total, and moneylines inside the
  band only; ALL alternates refused; player props out.
- ML band: a moneyline quote is refused whole unless both sides are within
  -179..+199 (ML_BAND). Play caps: ML +200, all other markets +250
  (Anytime-TD exemption is NFL-only, not applicable here).
- Blowout exclusion: FG spreads with |line| > 15 are excluded (frozen rule).
- EV bar +5%; +40% EV doubt hold; HCA-sensitivity hold (band above).
- Max 3 ranked plays per game; one position per (game, cluster), with the
  FG-vs-1H-TT correlation rule from price_fg.py.
- Exclusions: Tennessee (Vols), Hawaii, Illinois colleges (EXCLUDED_EXACT /
  ILLINOIS_COLLEGES inline). Tennessee State / Tennessee Tech are NOT
  excluded (different schools).

## File inventory (sha256 over the bundled bytes; sizes in bytes)

| path | bytes | sha256 | role |
|---|---|---|---|
| unified_projection_engine_20261206/cbb_params_clean_bn_20261207.json | 1781 | 1ba726478aa5284e390ce747e10b0ee75f04cebbb3ecb4a3e0972a7a5b13bf6d | PARAMS — the frozen clean_bn_20261207 set |
| cbb_clean_refit_20261207/results/params_bn.json | 550 | fcd61cdf006cd34ba7c85aba613a318b6ab959bb1d6003f04094bae59fcaecf7 | PARAMS SOURCE — refit output the installed set was copied from (hash chain verified) |
| runit_cbb_20261212/price_20261212.py | 15836 | 5a904aa0b056c74c51b12ad4ea3a793833eb74058d439d1d7cdc75b7c05c82f5 | CODE — morning pricer (superseded) |
| runit_cbb_20261212_repaired/price_repaired.py | 20887 | 8283263b1ff4c07feb800866d0f284db37741764004b04bef09c7da719e61879 | CODE — repaired-treatment pricer (governing machinery) |
| runit_cbb_20261212_repaired/delta.py | 6204 | d6fa9bfb515a37fdb98fa0678e9340cd5e7bde62f3eee35fc70d1ff90873e6af | CODE — repair-delta comparison tool |
| runit_cbb_20261212_recapture/price_refresh.py | 20879 | 48064c4ab24849cfa591f19562b28cb73d0651835b3f7fe9a0662c516ff03ca8 | CODE — midday recapture pricer |
| runit_cbb_20261212_snapshots/build_lines.py | 8970 | 6be8f32c8c956b7cfa70013179f4da6985821af8551097dbfd7a21b614ee9857 | CODE — capture parser (input prep) |
| runit_cbb_20261212_snapshots/price_snapshots.py | 18128 | c35fe816ef7751af56fefac37bd90bf3babb2d933d254808eba35f6e18524fd2 | CODE — snapshot pricer |
| runit_cbb_20261212_snapshots/price_fg.py | 21061 | 7a5a66d25023048c0ef8de0a18453a9c44629326fe85e556315211a06eb7953c | CODE — FG-markets pricer |
| runit_cbb_20261212_snapshots/price_verified.py | 31701 | 030044250ea62c90b6c6bfb2d3673a3c720c13ef10ea0c9bfaf66fe29902895d | CODE — Hasla-blend variant, HASLA_W=0.30 (challenger run, withdrawn card) |
| runit_cbb_20261212_snapshots/price_frozen.py | 31869 | 2fc8ca3bbecdf1f8a4effc80dfd4d16042a1c731e41b5b9c11658b37c212e587 | CODE — frozen variant, HASLA_W=0.0 (superseded) |
| runit_cbb_20261212_snapshots/price_corrected.py | 33517 | 3605a32c6afcc0510d168cd3258ecf862c9c3808382180bdb97f0ff8e7d9e15b | CODE — FINAL frozen reprice (verified lines) |
| sportsedge/crosscheck/hasla_torvik_divergence.py | 10854 | 3c7af7eac43725ddfcdb2e6ef9789dc3812f3443d5a6d9fb627de5ccdc300294 | CODE — runtime dependency of the three reprice variants (already in repo at 104fa90c) |
| runit_illinois_tt_20261212/price_illinois_game.py | 10736 | 0621e67b15e51aa6dea716d9893333da6d860e19c823c351a66746b55e1a30fb | CODE — one-off driver (raw run, withdrawn) |
| runit_illinois_tt_20261212/price_illinois_dk.py | 6597 | f7d65196d479f82b3933680dfad7b3f0da5150844000fd4f8f4501835b80734e | CODE — one-off driver (repaired re-run, NO PLAY) |
| runit_cbb_20261212_snapshots/priced_corrected.csv | 27666 | a697985b165d47e24ddbcafeaff3695f58c165129358839e24094bd9c13c81d2 | RECORD — frozen reprice of record. CONTAINS DK PRICES: private bundle only; public commit should carry this hash, not the file (per the rule applied to the Dec 12 handover bundle) |
| runit_cbb_20261212_snapshots/verification_eventpages_1501.txt | 2686 | d37c42dd302e0d6cedcdf4244e037581a08f5c88b3349ad5c192c55923b44c18 | RECORD — event-page verification pass behind the VERIFIED table. Contains DK prices; same handling as above |
| runit_cbb_20261212_snapshots/RUN_RECORD.md | 12238 | 48a927ed19cd7165c419bdb531645695cb64d6d99adfe06542f3f5e00d78493c | RECORD — snapshot-run record |
| runit_cbb_20261212_snapshots/FROZEN_CARD.md | 3274 | b1ed3af96ddd1c0e7f8f7f2b8954cc8629847b2f1d9d00cbb18adf87a6bf5f47 | RECORD — frozen card (superseded) |
| runit_cbb_20261212_snapshots/CORRECTED_CARD.md | 2196 | 4dc38fd87bbf81eb412f3748f3d9ac3c87e9a300ea6388eba04a557eac4909f0 | RECORD — FINAL card of record |
| runit_cbb_20261212_snapshots/CHALLENGER_HASLA.md | 2589 | f77675e92451687a28a8e2f86cf5e235be2fb9a8f924b3d1b169ce7271c83ae9 | RECORD — Hasla challenger card (withdrawn as card of record) |
| runit_cbb_20261212_snapshots/CARD.md | 3236 | e3c2bc385dae3466c81f9c348557e15bd2aaaa4b0bf490bfee1134b843287d17 | RECORD — last CARD.md written in the snapshots folder (overwritten by successive scripts) |
| runit_cbb_20261212_snapshots/summary.json | 1112 | 1cf8263bba8a60795437e7cd0b7b25ef0777fe757698d7206dc5498a42ae41ed | RECORD — snapshot-run summary |
| runit_cbb_20261212_snapshots/summary_fg.json | 3244 | 25f5bbd0179ee08cab9add2a154d322dae6d3c88aa550a92e92de23dc06ed187 | RECORD — FG-run summary |
| runit_cbb_20261212_snapshots/summary_verified.json | 10014 | e7dfd91705e8469135da2cfb412d060ee3c6c4ea542341bb49affcd0b6e73bb4 | RECORD — Hasla-blend run summary |
| runit_cbb_20261212_snapshots/summary_frozen.json | 9553 | a9b30c489acee8d2c44e35cfb599a7be39ffda7b9d039ccbe475c7a880dd9822 | RECORD — frozen-run summary |
| runit_cbb_20261212_snapshots/summary_corrected.json | 4331 | 43a6048e1a583f219b8e687cdf837404f79c254ffd10b4c6e4bcb18b62fbb217 | RECORD — corrected-run summary |
| runit_cbb_20261212/CARD.md | 11449 | 96e8592d8d6a2bd1980c34dfa84477b0f44a9565049c396dc850edd1d8576c02 | RECORD — morning card |
| runit_cbb_20261212/summary.json | 28830 | ff241bcccabb245fa1037fce6d6ef3bfafbcef5b2e2b54f93f7f39c99db2c7fc | RECORD — morning summary |
| runit_cbb_20261212_repaired/CARD.md | 1796 | eb9c5e960e53e44c35e06fa4f6be3c9370331a89a28b3172a18163b0952b60b6 | RECORD — repaired card |
| runit_cbb_20261212_repaired/DELTA.md | 5092 | 9796e8959ac63c192c265b65839122e812652c0e578df80eb9936825e4c1d444 | RECORD — repair deltas |
| runit_cbb_20261212_repaired/summary_repaired.json | 2613 | c3f8c2af3877dd741bb39239dd831bfda37f64ae3290cfd07df94ce5c4902299 | RECORD — repaired summary |
| runit_cbb_20261212_recapture/CARD.md | 1511 | c0170448e06a61b7d454be23cf8e42fcbd821d78bf0b0caa1355e02d1e40bb5b | RECORD — refreshed card |
| runit_cbb_20261212_recapture/REFRESH_RECORD.md | 3101 | ce8e6a745f72f6b6039d750c96691f6fbec0c3dcaa4a2394863266d0dc7b315e | RECORD — recapture record |
| runit_cbb_20261212_recapture/summary_repaired.json | 2034 | 6060f37b3be99cae570fc2343dbc0c1a2ee180b5307c7d60962008ac42a35e9a | RECORD — recapture summary |
| runit_illinois_tt_20261212/RESULT.md | 2907 | 135187544780df440bdf87d220e78fb736a180db671bb5a3e2f59ec7a6e611cc | RECORD — one-off result (withdrawn run) |
| runit_illinois_tt_20261212/RESULT_DK.md | 6049 | c37fe251aa0cbe7735e490ee8bfc1042a82dc99f0a33de01fac0c11f375ddfe3 | RECORD — one-off result (NO PLAY) |

## Referenced data inputs (NOT bundled — contents stay out; hashes recorded)

| input | sha256 | used by |
|---|---|---|
| sportsedge/lane_intakes/torvik_morning/2026-12-12.csv (Torvik vintage 06:21 CT, 365 teams) | 5259c1b2c6776f9a7e99dd2a1cd9ec7cc6513e5a25942de7599cb722ca3445ca | every pricer |
| sportsedge/lane_intakes/haslametrics_morning/2026-12-12.csv | 2beb71d393268075b240e714b2c0e119c4d7b62bf37b937aeb119c65c4a0bc43 | reprice variants (record-only at HASLA_W=0) |
| sportsedge/captures_20261212/cbb_lines_20261212_morning.csv | 247fde7aa6f987e054972366195b2e35672ce04cb8156fc1041689403ad7a158 | morning + repaired pricers |
| sportsedge/captures_20261212/cbb_scan_20261212.txt | 6bc401fdb9f4375d01c7465e7659d63ef1f50d82863414b5756708a7c2e98429 | morning / repaired / refresh pricers |
| runit_cbb_20261212_snapshots/capture_full_board_1451.txt | 84a1c69395f65d8ebb4afd92818d71ba41d10aaf796e7a775c2641e04ebf18f2 | frozen + corrected reprices (board; partially impeached — see VERIFIED table) |
| runit_cbb_20261212_snapshots/capture_fg_markets_1447.txt | 4baf0d3a81fe392b644d02c2176fd4fc5d68bfa6f1d87e4a13b6779f99227eba | price_fg.py (first FG capture; MLs flipped — superseded) |
| runit_cbb_20261212_snapshots/lines_parsed.csv | da64b22ca46b39d8fe9ef1815845cb1a5900f2cccf261a4d1361f1c0d324f156 | build_lines.py output feeding the snapshot pricer |
| runit_cbb_20261212_recapture/refresh_lines_1220.csv | 0ad5479498bce4757bd21b7672c9065861efd93328193e7ce2d0ce875290aa4f | refresh pricer |

## UNRESOLVED / honest gaps

1. A0 construction reference: the params file states projection means "remain
   the A0 project_game construction" (unified_projection_engine_20261206/
   project_game.py). The Dec 12 scripts do NOT import that file — each
   re-implements the construction inline. The inline formulas were read and
   match the A0 description, but no byte-level equivalence test against
   project_game.py was run for this bundle; project_game.py is therefore NOT
   bundled as operative code. If the freeze requires the canonical
   construction file, that is a separate item to pin down.
2. price_illinois_dk.py cites the 1H-TT code path of
   runit_cbb_20261211_evening/price_evening.py (Dec 11) as its source. That
   Dec 11 file is lineage, not a Dec 12 dependency (the one-off copies the
   code inline); it is not bundled.
3. The fitted-parameter refit machinery (cbb_clean_refit_20261207/src/) is not
   bundled — only its output (params_bn.json) is. The parameters are frozen
   inputs to this engine; refitting is a separate, preregistered process.
4. No standalone config file exists for the owner card rules or the repaired
   treatment: both live inline in the pricer scripts (constants + code). The
   manifest sections above are the index to them; nothing was extracted or
   rewritten for this bundle, so the frozen bytes are exactly what ran.

## Credential scan

All bundled .py and .json files were grepped (case-insensitive) for
api_key / token / secret / password / passwd / bearer / authorization /
credential / .env / private_key patterns before packaging: ZERO hits. No file
was excluded on credential grounds. The two price-bearing records are flagged
in the inventory for private-only handling, as above.
