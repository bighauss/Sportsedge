# CFB bowl run: the same steps for any agent (Claude, ChatGPT, Muse, Grok). PAPER / 0u

The CFB model has no validated edge (see README). Every card is paper tracking only. The repository is public: never commit a lines intake, a capture or a key, and never print a key.

## 0. Setup (once per machine)
- Python 3.12+ and `pip install cryptography==46.0.4` (the evidence tests only).
- **CFBD key**, one of:
  - an environment variable `CFBD_API_KEY=<key>`; or
  - in a sandbox whose proxy injects the key for `api.collegefootballdata.com`, set `CFBD_API_KEY=proxy-injected` (a placeholder; the proxy replaces the header).
  - Check: `curl -s -o /dev/null -w "%{http_code}" -H "Authorization: Bearer $CFBD_API_KEY" "https://api.collegefootballdata.com/games?year=2026&seasonType=postseason"` should print `200`.
- **Network:** `api.collegefootballdata.com`, `api.open-meteo.com` and `api.weather.gov`.
  - open-meteo's free quota is **per IP per day**. On a shared-IP sandbox it can answer `429 Daily API request limit exceeded`.
  - When open-meteo fails, the runner falls back to the **National Weather Service** gridpoint forecast (`api.weather.gov`: public, no key, US venues only). It reads the same wind and precipitation fields, game window and thresholds. Both providers' original bytes are kept with sha256 receipts, and the card's weather column says "NWS fallback".
  - NWS precipitation covers only about the next 3–4 days. A game further out, or one neither provider covers, is withheld (fail closed), never priced as dry. Rerun nearer kickoff.
  - The runner paces requests (1.5 s apart, one retry), so a dedicated IP such as a GitHub Actions runner or a home machine is fine.
- Pick a private working directory outside the repo: `S=$HOME/sportsedge-private` (`mkdir -p -m 700 $S`).

## 1. Self-check (offline, about 10 s)
```
PYTHONPATH=. python -m pytest -q models/cfb models/common
```
Every test must pass before a live run.

## 2. Lines
1. Take the newest meta-muse-ai `cfb_lines_<YYYYMMDD>*.csv` for the bowl date from the SportsEdge Drive folder (`12uMlp8ALLRk_pC2YalTuVJHTidSQULHn`). Its sha256 is posted on #687.
2. Save it under `$S/`, then check that `sha256sum` matches the #687 post. If it doesn't match, stop.
3. Convert it. Only in-scope markets are kept; orientation comes from CFBD, and any row captured at or after kickoff drops its game:
```
python models/cfb/cfb_dk_csv_intake.py $S/cfb_lines_<date>.csv --capture-date <YYYY-MM-DD> \
  --season 2026 --season-type postseason --asof-utc <prediction cutoff, UTC Z> --out $S/intake_<date>.json
```
   Pass `--asof-utc` on every live run. `--out` must be a new file; it is never overwritten.
   The report lists each game as `OK`, `FLIPPED_TO_CFBD`, `NO_CFBD_GAME`, `AMBIGUOUS_CFBD_GAME`, `KICKOFF_TIME_TBD`,
   `ASOF_AT_OR_AFTER_KICKOFF`, `CAPTURED_AFTER_ASOF` or `CAPTURED_AFTER_KICKOFF`. Exit code 2 means the CSV holds
   conflicting duplicates or a bad price (anything between −99 and +99 included); stop.

## 3. Opt-outs (required: the run refuses to start without this file)
Write `$S/injuries_<date>.json` (schema: `models/cfb/injuries/README.md`).
- List every team you actually checked in `teams_reviewed`.
- List each opt-out or transfer-portal departure as `status: OUT`, with `position`, `starter` and `source`.
- Teams not reviewed are shown on the card as "injury coverage missing". If nobody reviewed anything, use `"teams_reviewed": []`. Never claim a review that didn't happen.

## 4. Run, then recheck immediately before publishing
```
PYTHONPATH=. python models/cfb/cfb_run_it.py $S/intake_<date>.json --season 2026 --include-postseason \
  --injuries $S/injuries_<date>.json --private-dir $S/private_<date> --out $S/out_<date>
PYTHONPATH=. python models/cfb/cfb_run_it.py --recheck --out $S/out_<date>
```
Enforced in code, with every refusal listed under **Withheld** and its reason:
- no CFB player props;
- moneylines only from −179 to +199;
- no play longer than +250;
- owner exclusions (Tennessee and all Illinois college teams: `OWNER_EXCLUSION`, projected but not priced);
- weather required for outdoor games;
- kicked-off games removed at recheck.

## 5. Report
- Per game: priced, or withheld with its reason.
- Every row is unvalidated, PAPER / 0u.
- Post **aggregates only** to #687: counts priced and withheld by reason, the line file's sha256, and the code commit. Don't post prices or the card file.
- Keep `$S/out_<date>/` privately. Sandboxes that are wiped lose it.
