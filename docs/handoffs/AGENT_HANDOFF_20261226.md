# SportsEdge: handoff for any agent (Claude, ChatGPT, Grok, Muse). As of 2026-12-26

This file is for an agent picking up the work, so it gets the same results from the same inputs. It holds no keys,
no prices and no personal data. The repository (`bighauss/Sportsedge`) is **public**.

## 1. Rules that come before everything
1. **PAPER / 0u.** Nothing is staked or promoted. No card is a validated edge until `RISK_POLICY.md` gates A–E pass
   with independent evidence ([Issue #10](https://github.com/bighauss/Sportsedge/issues/10)). Read `CLAUDE.md` (applies to every agent).
2. **$0.** Use free plans, the standard `ubuntu-latest` runner and public-repo Actions only. Never change GitHub billing, plans,
   spending limits or payment settings. Never re-enable scheduled workflows. If a step's cost can't be shown to be zero, skip it.
3. **DraftKings (DK) is the only card price.** The price comes from:
   - the owner's capture (screenshots or Muse), which wins; and
   - EndzoneAPI's DK lines, which fill gaps (owner ruling 2026-12-26, see §4).

   Other books are a private check only.
4. **Frozen files.** Never edit:
   - `research/r5/nfl/sportsedge_v5.py` (sha256 `72ccaad75b066315f31137f40556321b7057a28119760a6a0b1c2e28da78e02f`);
   - any `PREREG*.md` or frozen `card.py` after its first forward slate;
   - historical bets, boards, predictions and grades.

   A change after that point is a new preregistration filed before new data.
5. **Weights.**
   - NFL card weight is unchanged through Week 18.
   - CBB and CFB card model weight is 0, meaning the DK no-vig price only.
   - Weather is an input, never a weight.
6. **Point in time.** Every input must be published or captured before the prediction time and before kickoff. Never
   use closing lines, later injuries or game stats in a fit.
7. **Never publish:**
   - keys;
   - private odds/capture files, or per-row grade files;
   - the personal wager sheet (never open it);
   - the owner's email.

   This applies to commits, Actions logs, issues and fixtures.
8. **Sources.**
   - Allowed: free data only; no fabricated data.
   - No automated scraping of DraftKings or ESPN.
   - Not allowed: Kalshi/Polymarket or prediction-market feeds, and OddsPortal. Covers is a manual reference only.
   - Torvik and Haslametrics are pulled only by the owner's own daily job. An agent never fetches them.
9. **Merging.** Merge only on the owner's explicit go.
   - Check every CI run on the exact PR head **by name**, including any that skipped.
   - The governance check `trusted-high-risk-manifest` must actually run and pass.
   - Then verify the result on `main`.
10. **Reporting.** Report zero rather than force plays. Record results on [issue #687](https://github.com/bighauss/Sportsedge/issues/687) as DONE / STATE / NEXT / BLOCKED.

## 2. Where things are
| What | Where |
|---|---|
| Run the cards (CBB, NFL, grading) | [`docs/RUN_IT_AGENT.md`](../RUN_IT_AGENT.md) |
| CBB daily job | [`research/cbb_daily/RUNBOOK.md`](../../research/cbb_daily/RUNBOOK.md) |
| CFB bowls (written for any agent) | [`research/cfb_bowls/RUNBOOK.md`](../../research/cfb_bowls/RUNBOOK.md) |
| NFL runner | `models/nfl/runit_nfl.py` (`--board --history games.csv --weather --asof-utc --out`) |
| NFL weather receipts (Open-Meteo, open roofs only) | `tools/nfl_weather_receipts.py`, `sportsedge/data/open_meteo_pit.py` |
| NFL-RYO1 Receiving Yards Overs challenger | `research/experimental_card/` (`PREREG.md`, frozen `card.py`) |
| Private API pull (GitHub) | `.github/workflows/private-api-pull.yml`, `tools/private_api/pull.py` |
| EndzoneAPI DK lines → card inputs | `tools/private_api/endzone_dk_rows.py` |
| Source rulings | `docs/roadmap/DATA_SOURCES_20261226.md` |
| Governance gate | `tools/agent_change_governance.py`, `docs/governance/changes/pr-N.json` |

Owner's private Google Drive folders (names only; share deliberately):
- **SportsEdge vault key (private, do not share)**: the private key that opens the `vault` branch.
- **SportsEdge preregistrations (private)**: filed preregistrations with sha256 (NFL-RYO1 filed 2026-12-26T11:49Z).
- **SportsEdge ratings snapshots (private)**: the owner's daily Torvik and Haslametrics files go here, each with its manifest.
- The screenshots and captures archive.

## 3. API keys: how they are used
Keys live in **GitHub repository secrets** (Settings → Secrets and variables → Actions). An agent never sees a key
value, and never asks for one in chat.

| Secret | Status |
|---|---|
| `ENDZONE_API_KEY` | **In use.** Free plan, 500 credits/month, no card. NFL only on the free plan (no CFB odds or stats). |
| `FASTBALL_API_KEY`, `BIRDIE_API_KEY` | Wired, parked (MLB maintenance, PGA on hold). Same company and terms as EndzoneAPI. |
| `ODDS_API_KEY` | The Odds API free plan. Pulls only when the owner asks. |
| `ODDS_API_KEY_BACKUP` | **Do not use.** A second free account to raise the quota breaks its terms. |
| `CFBD_API_KEY`, `CBBD_API_KEY` | Zero calls until the 2027-01-01 quota reset. |
| `API_SPORTS_KEY` | **Wired** as service `apisports_football` (NFL + NCAAF, GET). A dashboard.api-football.com key, confirmed by the owner 2026-12-26: it stops at the daily quota, no billing. See §6. |
| `SPORTSEDGE_ARCHIVE_FERNET_KEY` | Archive encryption key, not an API key. |

**How a pull runs (no key leaves GitHub):**
1. Start the workflow: repo **Actions → "Private API pull" → Run workflow**.
   - `service`: `endzone`.
   - `calls`: a JSON list of at most 20 calls, e.g. `[{"tool":"get_player_props","params":{"game_id":"2026_16_CIN_IND","market":"player_reception_yds","bookmaker":"draftkings"}}]`.
   - With the GitHub CLI: `gh api -X POST repos/bighauss/Sportsedge/actions/workflows/private-api-pull.yml/dispatches -f ref=main -f 'inputs[service]=endzone' -f 'inputs[calls]=[...]'`.
   - PR #842 fixed long inline call lists. Keep the 20-call maximum.
2. The runner calls the API with that service's secret. It seals each response (X25519 + ChaCha20-Poly1305) before
   writing it, and commits only the sealed files and a data-free manifest to the `vault` branch, under `endzone/<UTC stamp>/`.
3. To read a response:
   - Fetch the `vault` branch.
   - Get the private key from the Drive folder above.
   - Run `python tools/private_api/pull.py open --in FILE.sealed --key-file KEY --out FILE.json`, in a private directory.
   - Check its sha256 against `plaintext_sha256` in the manifest.
   - Delete your copy of the key when done.

   **Anyone holding the key can open every vault file:** share the folder only with agents the owner trusts.

EndzoneAPI REST: `POST https://mcp.endzoneapi.com/v1/<tool>`, header `x-api-key`. Credit cost per call:
- `get_data_status` 1;
- `get_schedule` 2;
- `get_odds` 10 (DK opening/closing/latest game lines from 2020);
- `get_player_props` 10 per game before kickoff, 20 after (DK props with `captured_at`, from 2023);
- `get_line_movement` 25.

An empty answer is refunded. Pass `"league":"ncaaf"` only to tools that list it; on the free plan that is rankings only.

## 4. EndzoneAPI DK lines as a price input (owner ruling 2026-12-26)
Run from the repository root using a new private output directory outside the repository.
Set CAPTURED_UTC to the verified screenshot or Muse capture time and ASOF_UTC to the prediction cutoff.
Use UTC timestamps with a Z suffix. For example, 2:40 PM Chicago time on December 26, 2026 is
2026-12-26T20:40:00Z. That cutoff does not establish when a screenshot was taken.

```bash
python tools/private_api/endzone_dk_rows.py \
  --endzone "$PRIVATE/PROPS.json" --endzone-odds "$PRIVATE/ODDS.json" \
  --capture "$PRIVATE/CAPTURE_ROWS.json" --capture-board "$PRIVATE/CAPTURE_BOARD.json" \
  --captured-utc "$CAPTURED_UTC" --asof-utc "$ASOF_UTC" \
  --out "$OUT/rows.json" --board-out "$OUT/board.json" --compare-out "$OUT/diff.json"
```

- Set PRIVATE and OUT to absolute private input and output directories. Use fresh filenames on every run.
- Remove unused input flags. Repeat Endzone flags for multiple files. The converter accepts normalized JSON.
- The single --captured-utc value fills missing captured_at fields across both owner inputs.
  Existing row times take precedence. For multiple screenshot times, record the true UTC time on each row.
  Never use upload time as a substitute. If all rows have timestamps, omit --captured-utc.
- Require an unambiguous event match before borrowing kickoff or game ID. On #843, verify this manually
  before conversion. For capture-only runs supply scheduled_start on props, kickoff on games and game_id
  on both for runner joins. Existing board props need scheduled_start and book DK.
- Verify captured_at <= as-of < kickoff. Keep refusals and skipped_props with the private outputs.
  Compare runs using the same revision, input hashes, configuration, weather, timestamps and runtime.
  Compare logical rows and decisions separately from creation-time metadata.
- **Rows are refused** unless all of these hold:
  - the book is DraftKings;
  - both sides are priced;
  - the values are finite;
  - captured strictly before the scheduled start and at or before `--asof-utc`.
- **Selection:** the latest pre-start capture is kept per game, player and market.
- **The owner's capture wins** for the same player and market, or the same game. `diff.json` lists every line or price
  where the capture and EndzoneAPI differ: investigate those before use.
- **Outputs:**
  - `rows.json` feeds `research/experimental_card/card.py --props rows.json --out ryo1.json` unchanged.
  - `board.json` feeds `models/nfl/runit_nfl.py --board board.json --history games.csv --asof-utc T --out DIR`.
- 1H lines are not served by EndzoneAPI, so the runner shows them as `NO_PRICE`.

## 5. Getting the same results
- **Inputs:** use the same input files, checked by sha256, and the same `--asof-utc`. The runners write a manifest with every input hash.
- **NFL history:** nflverse `schedules/games.csv`, captured fresh before the slate. Record its sha256.
- **NFL-RYO1:** `SHIFT 0.03, MIN_EV 0.02, MAX_PLAYS 3, STAKE 0u`, market `reception_yds`.
  - Scoring: once at n = 300 eligible rows or at the end of Week 18 (under 150 is INSUFFICIENT_N).
  - Bootstrap: game-clustered, 10,000 resamples, `numpy.random.default_rng(20261226)`.
  - First slate: CIN@IND 2026-12-26T21:30Z.
- **Self-check before any live run:** `PYTHONPATH=. python -m pytest -q -p no:cacheprovider <models|research|tools|sportsedge>`.
  As of 2026-12-26 every directory passes: models 1782, research 1646, tools 378, sportsedge 1356.
- **A run that refuses inputs is correct behaviour.** Report the refusals; never loosen a guard to get plays.

## 6. API-Sports terms (read 2026-12-26, last updated 2025-05-21)
- **Allowed:** personal projects are allowed; the ban is on **reselling** the data.
- **Accounts:** individual; multiple accounts to raise the free limit are forbidden.
- **No publication licence:** none is granted. Store anything pulled only as sealed or private, never in the public repo.
- **Betting-platform use** "may require additional licences from rights holders". Private research is not a platform,
  but nothing is published.
- **Which key:** use a key from **dashboard.api-football.com**, which cannot exceed its quota (the account pauses for
  the day). Do **not** use a RapidAPI subscription, which can bill overage fees.
- **Not yet checked:** whether it carries DK odds for the NFL. Start with one `status` call, then one `odds` call, before any regular use.

## 7. Open items as of 2026-12-26
- PRs #842 and #843 merged. The latter adds capture timestamps.
- CIN@IND today: pre-kickoff pull and run at 20:40Z. RYO1 output is filed to the preregistrations folder before kickoff.
- Torvik/Haslametrics: the importer `models/cbb/cbb_ratings_snapshots.py` uses guessed manifest field names. Match
  them to the owner job's real manifest when the first files land in the ratings folder.
- OddsPapi (free, 250 requests/month; over the quota returns 429, blocked not billed): **wired** as service `oddspapi` (secret `ODDSPAPI_KEY`, key in the `apiKey` query parameter, never in the sealed envelope). `historical-odds` does not count against the quota but works only on settled fixtures on the free plan; DK slug `draftkings`. Terms: no resale or redistribution. Calls are spaced 1 s apart. **Owner ruling 2026-12-26 ("anything can fill what's missing"):** OddsPapi DK lines fill gaps like EndzoneAPI's; the owner/Muse capture stays the price of record. Convert with `tools/private_api/oddspapi_dk_csv.py --markets <markets env> --fixtures <fixtures env> --odds <odds envs...> --out PRIVATE/dk.csv` (needs one `markets` call, `sportId=14`, and one `fixtures` call), then feed the CSV to `models/cfb/cfb_dk_csv_intake.py` as a capture. No player props on the free plan.
- CFBD/CBBD resume 2027-01-01. `api.collegebasketballdata.com` still needs adding to a cloud session's allowlist.
