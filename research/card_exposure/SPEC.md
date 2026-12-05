# Per-game exposure cap — spec (PAPER / 0u / NON_COUNTED)

Approval: owner, #57 comment 7438799503. **Status: proposed. It binds no delivered card until Rocky verifies this spec.**
It is a card-construction rule, not a model change. It changes no probability, price, threshold, frozen file or historical record.

## Rule
1. **Correlated rows** = all rows on the same game: every family and period (FG/1H spread, ML, total, both team totals).
   Every such row on a card is priced off the same game projection (CBB: consumer r1 → frozen v5 sim of that game).
2. **Cap = 3 ranked rows per game.** Keep the 3 best card-ranked rows of each game in the RANKED section. Tie-break: input order.
3. Rows past the cap are labelled `UNRANKED_EXPOSURE_CAP`. They stay in the full priced record, are graded and CLV-tracked,
   and are listed in a clearly separated section below RANKED. **No row is dropped.** Every input row appears exactly once.
4. The order inside RANKED does not change. The graphic shows RANKED only.
5. It applies to every sport's card once that sport's card has a game key. For CBB, CFB and NFL the key is the `game` string;
   PGA rows are keyed by tournament, so the cap there needs its own definition before it binds (none proposed here).

Reference implementation: `research/card_exposure/exposure_cap.py` (`apply_cap`), tests in `test_exposure_cap.py`.

## Evidence: Dec 4 CBB card re-cut
Rows are from the graded ranked table on #57 (c7431032313). The 14 rows pending there are settled as losses per c7438627741.
The uncapped result reproduces Rocky's final record exactly: 36-48, −15.96u.

| Cap | RANKED record | RANKED units | ROI | Worst single game | Rows moved to UNRANKED (their record) |
|---|---|---|---|---|---|
| none | 36-48 | −15.96 | −19.0% | −8.00 (Marist) | 0 |
| 2 | 16-15 | −1.29 | −4.2% | −2.00 | 53 (20-33, −14.67u) |
| **3** | **23-23** | **−3.12** | **−6.8%** | **−3.00** | **38 (13-25, −12.84u)** |
| 4 | 29-30 | −5.41 | −9.2% | −4.00 | 25 (7-18, −10.55u) |

The full record (ranked plus unranked) stays 36-48, −15.96u under every cap.

## Proxy check on Rocky's graded pool
Pool: Drive 1ikHW0T7…, 1,140 CBB card rows, 11 cards. NBA and model-doubted rows are excluded. The original ranks are not in
the pool, so rank is approximated by model EV at the graded price. This is a proxy. CIs are game-clustered (2000 reps, seed 20261205).

| Cap | n | Units | ROI | 95% CI | Worst game |
|---|---|---|---|---|---|
| none | 1140 | −33.75 | −3.0% | [−12.5%, +6.9%] | −16 |
| 2 | 410 | −10.03 | −2.5% | [−14.8%, +10.5%] | −4 |
| 3 | 594 | +10.03 | +1.7% | [−10.3%, +13.9%] | −6 |
| 4 | 753 | −5.67 | −0.8% | [−11.8%, +10.4%] | −8 |

## Recommendation: 3
- **What it is for:** it limits how much one game can sink a night. It is not an edge claim. Every ROI interval above includes 0.
  The Dec 4 card motivated the rule, so its re-cut is in-sample.
- **Diminishing value of extra rows:** same-game ICC is 0.253 (from earlier work). The effective independent bets per game for m
  rows are m / (1 + (m−1)·0.253): 1.00, 1.60, 1.99, 2.27, 2.65 (m=6), 2.89 (m=8). The third row still adds about 0.4 of an
  independent bet. The fourth adds 0.3. Past that, rows add mostly the same bet again.
- **Trade-off:** cap 2 did best on Dec 4 units, but it cuts the ranked card to 31 rows, under the pool proxy as well.
  Cap 3 keeps 46 ranked rows, cuts the worst game from −8 to −3, and is not worse than 2 or 4 on the proxy.
  The differences between caps are noise, so the choice rests on exposure, not on ROI.

## Checks
- `python3 -m pytest research/card_exposure` (5 tests: no row dropped, per-game top-k, identity when uncapped,
  full record unchanged, Dec 4 card reproduces 36-48 −15.96u).
- `results/exposure_cap_recut_20261205.json` holds both re-cuts and the pool sha256. The pool itself is Drive-only (not committed).
