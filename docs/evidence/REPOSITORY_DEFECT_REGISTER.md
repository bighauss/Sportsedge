# SportsEdge defect register

Initial closeout audited against `main` at `cffba84b6aea142da05970b10f46241980a30c58`.
`PATCHED` means a draft contains a tested repair for the stated scope. Closure requires independent
review and verification after integration. `BLOCKED` identifies missing evidence or a dependency.
All model and wagering output remains **PAPER / 0u / NON_COUNTED**.

| ID | Prior ID | Severity | Component and observed failure | Repair and verification | State |
|---|---|---|---|---|---|
| SE-D001 | CLAUDE-D1 | P1 | CBB direct board accepts competing full-game spread/total quotes with differing timestamps. | #636 on #631 quarantines competing eligible quotes per slot. Tests cover absent and explicit FG period, both market families, and H1 isolation. Archived series and legitimate bridge updates retain their snapshot behavior. A single upstream falsely labeled FG quote still requires original market identity evidence. | PATCHED |
| SE-D002 | CLAUDE-D2 | P3 | CBB operator price parser raises on `+-150`, ending the whole quote-selection run. | #635 reproduces the parser failure and preserves a valid sibling quote. | PATCHED |
| SE-D003 | CLAUDE-D3 | P1 | CBB report field `independent_ev` contains anchored moneyline EV. | #637 on #617 reports priced and independent EV separately, withholding old independent values when their lineage is missing. | PATCHED |
| SE-D004 | CLAUDE-D4 | P1 | CBB experimental weights blend an already anchored moneyline probability with the same market again. | #637 uses the preserved model probability once and checks the configured weight plus every grid value. | PATCHED |
| SE-D005 | CLAUDE-D5 | P3 | CBB moneyline logit distance uses a fixed scale while the margin SD is configurable. | #637 scales the conversion with the margin SD and retains the default mapping. | PATCHED |
| SE-D006 | CLAUDE-D6 | P1 | CFB paper ledger treats an ungraded row as final. | #633 retries with later stats, preserves the original record and evaluates one current result per row. | PATCHED |
| SE-D007 | CLAUDE-D7 | P1 | CFB zero-stat omission might skew how player markets settle. The claimed source behavior is unverified. | #633 distinguishes explicit zero, absent stats and nonfinite values. Need authorized CFBD payload plus confirmed participation and matching DraftKings rule before interpreting an omitted stat. | BLOCKED |
| SE-D008 | CLAUDE-D8 | P2 | CFB unsupported prop is reported as missing a stat. | #633 emits an explicit unsupported-market reason. Unimplemented touchdown and other prop settlement remains a coverage gap. | PATCHED |
| SE-D009 | CLAUDE-D9 | P2 | CFB pick text and frozen line can disagree at settlement. | #633 rejects inconsistent O/U and spread lines, and rejects unmatched moneyline teams. | PATCHED |
| SE-D010 | CLAUDE-D10 | P3 | Malformed CFB pick or odds aborts subsequent grades. | #633 logs an ungraded disposition for the malformed row. The missing-final identity guard from #634 keeps later games grading and permits retry after correction. | PATCHED |
| SE-D011 | CFB-633-FINAL-IDENTITY | P1 | Missing or malformed CFB final-team identity raises during grading or can wrongly settle a total. | #634 reproduced eight cases. #633 integrates the guard and test without modifying #634. | PATCHED |
| SE-D012 | #455 and #565 | P0 | One-sided CFB props reach the game finalizer and can affect the selected slate. | #638 persists priced and blocked offers separately and asserts that finalizer inputs and selected rows are invariant to those prop offers. Independent prequote universe, strict two-sided pricing, and empirical calibration remain separate requirements. | PATCHED |
| SE-D013 | #628 | P1 | Malformed optional closing price removes a valid row from primary score and ROI samples. | #628 retains paired entry rows and isolates the bad close in CLV diagnostics. | PATCHED |
| SE-D014 | #574 and #577 | P1 | Conflicted shared settlement stack contains an obsolete CFB patch, omits sport in ledger grading, and voids postponed games in the old ledger expectation. | #639 ports the reviewed core to main. #640 passes sport, keeps postponements retryable, maps CBB alternate markets and team totals, and keeps labeled anchored rows out of independent export. CFB and NFL adapters and authenticated replay remain open. | PATCHED |

## Cross-cutting open items

- SE-D007 requires real CFBD participation and stat payloads for an actual offered player, with original receipt and applicable rules.
- Reconcile unresolved independent CFB forecast coverage and strict quote admission across #558/#562/#565/#566. Validate CBB and NFL on untouched chronological cohorts with authentic pregame inputs and paired DraftKings quotes.
- Reconcile the current root risk policy with the owner’s no-per-event-cap ruling through the separate reviewed #598 policy work. Preserve the historical 2u records and the existing daily and theme limits.
- The wider model, dependency, workflow and source inventory still requires coverage in subsequent audit passes.

Source reviews and reproduction leads are logged on [issue #57](https://github.com/bighauss/Sportsedge/issues/57).
