# Selection Bias Repair Notes — 2026-11-30

PAPER / 0u.

Perplexity identified leakage: player-projection backtests excluded games based on realized in-game opportunities, introducing selection bias.

Owner repairs:
- **PR #625** (NFL, head 1630754d91d12ade9f52670941183aa3d3f8a088): prior-game EWMA eligibility, retain low/zero usage, regression tests. Stacked on #571. Clean.
- **PR #626** (CFB, head 13b28516217da0cdeb44bc02ecc6c899cbaf159e): identical repair. Stacked on #573. Clean.

Prior biased results explicitly superseded. Pending: exact-head tests, fresh historical reruns, paired accuracy metrics, independent review.

No production promotion.