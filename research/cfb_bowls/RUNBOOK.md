# CFB bowl run: steps for a session that has `CFBD_API_KEY`. PAPER / 0u

The CFB model has no validated edge (see README). Every card is paper tracking only. Never print the key.

1. **Key check.** Run `[ -n "$CFBD_API_KEY" ] && echo set`. If it isn't set, stop and tell the owner it must be an environment variable named `CFBD_API_KEY`, and that a new session picks it up.
2. **Lines.**
   - Use the newest `cfb_lines_<YYYYMMDD>*.csv` capture for the bowl date. It's in Drive folder `12uMlp8ALLRk_pC2YalTuVJHTidSQULHn`, written by meta-muse-ai.
   - Download it to `$S/receipts/files/<drive_id>/` and record its sha256.
   - Convert only the in-scope markets to the intake schema of `models/cfb/lines/2026-11-21_dk.json`: `spread`/`overUnder`/moneylines, `h1Spread`/`h1Total`, `homeTT`/`awayTT`, with their prices.
   - Home and away come from ESPN, because CFBD `neutralSite` drives home field. Never commit the intake; it holds prices.
   - Never use a capture taken after kickoff.
3. **Opt-outs.** Write `$S/cfb/injuries/<date>.json` (schema: `models/cfb/injuries/README.md`).
   - List every bowl team you checked in `teams_reviewed`.
   - List each opt-out or transfer-portal departure as `status: OUT` with `position`, `starter` and `source`.
   - Teams not reviewed are reported as coverage missing. The run refuses to start without this file.
4. **Run.**
   ```
   python3 models/cfb/cfb_run_it.py <intake.json> --season 2026 --include-postseason \
     --injuries $S/cfb/injuries/<date>.json --private-dir $S/cfb/private --out $S/cfb/out_<date>
   ```
   - The owner scope is applied in code: no props; moneylines only from −179 to +199; max play price +250.
   - Owner exclusions: Tennessee; all Illinois college teams (this year that means Illinois and Northwestern bowls).
5. **Report.**
   - Report per game: priced, withheld with reason, or refused by scope.
   - List every row as unvalidated.
   - Commit nothing with prices. Post aggregates only to #687.
