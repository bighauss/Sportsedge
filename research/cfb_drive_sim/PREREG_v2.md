# Prereg: cfb_drive_sim_v2 = v1 plus signed talent. PAPER / 0u

v2 changes one thing: the pregame strength and points maps also read the mean grade of each team's last four
signing classes, offence minus defence, alone and faded over eight weeks (group T, `PREREG_ablations.md`). The
maps and drive tables are refitted on 2018-2024. The simulator, its constants and the player layer are unchanged.

- **2025-2026 is no longer clean for this.** v1 was scored there and group T was confirmed there. The v2 run on
  those games is a third look: it checks that the gain carries through the simulator and is reported, not judged.
- **Forward test, the only one that can pass v2.** Every FBS against FBS game of the 2027 regular season from
  week 1, predictions written before kickoff, tables unchanged. Pass: margin MAE below v1 on the same games with
  the 95% week-block interval below 0, total MAE not worse by more than 0.10, central 80% coverage of margin
  between 0.77 and 0.83. At least 600 games before any reading.
- DraftKings' close is reported beside it. Beating v1 is not a claim of beating the market.
