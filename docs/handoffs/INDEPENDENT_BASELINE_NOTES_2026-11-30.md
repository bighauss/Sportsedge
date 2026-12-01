# Independent Baseline Audit Notes — 2026-11-30

PAPER / 0u research. No promotion.

## #616 NFL accuracy benchmark
- Head: 54c0287f3e19939afd9799023b1cde8915ace3e2
- Independent evaluator + bootstrap. Private CSV not committed (correct).
- Reported market advantage vs league baseline; added features not conclusive in exploratory comparison.
- Next: public fixture self-test confirmation + leakage checklist (no closing odds at forecast time, no retrospective QB/weather in train).

## #618 CFB chronological margin baseline
- Head: c07f72dc0269cdeceeee969af883b83ff1dda342
- 8,570 historical finals (2015–24). Margin MAE 13.87 vs home-advantage-only 17.10.
- No current model or DK comparison claimed.
- Next: independent replication on public data, confirm chronological splits.

## #617 CBB independent forecast
- Head: f9e4e17422ac69b7e42e18ce6a008504cb393a14
- Preserves independent forecast; identifies market-conditioned pricing.
- Next: underdog ML bias investigation with evidence only.

All drafts. Independent review required before any merge. No invented metrics.