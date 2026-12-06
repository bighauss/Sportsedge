# DESIGN (not a preregistration): DraftKings main-market vs side-market consistency

Status: **design review only.** Owner work order #57 c7448396260. PAPER / 0u. No predictive logic is implemented. No
arbitrage or edge is claimed. A higher margin or slower updates do not by themselves establish an edge. A
preregistration is written only after the owner reviews this design.

## Hypothesis (to be tested, not assumed)
DK prices some side markets (team totals, 1H totals) partly from its main lines. When the main line moves, the
side price may move later or less. If so, the gap between a side price and the side price implied by the main line,
measured at an early capture, predicts the side market's own later move (pregame-to-pregame). Only after that, and
against a verified close, could it predict closing-line value.

## First relations: orientation-safe only
The coverage ledger's first run found that spread and moneyline rows mostly have a blank `team`. Which side
`over_price` prices is not recorded, and it flipped between captures. Relations involving spreads or moneylines are
therefore **blocked** until captures record the side. The first candidates use totals only:
1. **Team totals vs game total** (CBB, CFB, NFL): TT_home + TT_away vs the full-game total line, compared on no-vig
   over probabilities at matched lines.
2. **1H total vs full-game total** (CBB, CFB): ratio of the 1H line to the full-game line, by sport.

## Known threats, to be fixed in the preregistration
- **Selection bias:** DK lists side markets only for some games (e.g. team totals for about half the CBB games). The
  result applies to listed games only. The census reports the listing rate.
- **Distribution assumptions:** mapping a total to team totals or a 1H line needs a split model (home share,
  pace, 1H fraction). Its parameters are fitted on a training window before the holdout, never on the holdout.
  Normal versus empirical tails is reported as a sensitivity.
- **Settlement:** overtime counts in full-game totals and team totals (DK rules to be quoted); 1H excludes OT. Pushes
  on integer lines are counted, not dropped.
- **Margin:** compare no-vig probabilities, and report the size of the side-market overround (first ledger run:
  CBB team totals about 6.9%, main totals about 4.7%). Any apparent gap must exceed the round-trip margin before it
  could matter for betting. The first target is movement, not profit.
- **Timing:** both legs must come from the same capture, within minutes. Captures more than 30 minutes apart are
  excluded.
- **Holdout:** the train window is the captures before the preregistration commit. The holdout is forward captures
  only, with SHA-256 receipts pushed before tip. Stopping rule and α are fixed in the preregistration.
- **Movement vs closing-line value:** the primary target is the side market's own later pregame move (same line). A
  first-tip snapshot is not the close for later games, and verified closing-line value needs a capture verified as
  the close.

## Data needed
- Two or more captures per day of the same games, with team totals and totals in each (owner's paired CBB capture
  plan).
- A `team` / side field on spread and moneyline rows, before any spread or moneyline relation can be studied.
