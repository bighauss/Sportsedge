"""Chronological walk-forward splits. Training data is always strictly before the refit date; tests never precede training."""
from datetime import date, timedelta
from .guard import _as_date


def refit_dates(days, freq="weekly", start=None):
    days = sorted({_as_date(d) for d in days})
    out = []; last = None
    for d in days:
        if start is not None and d < _as_date(start): continue
        if last is None: due = True
        elif freq == "weekly": due = (d - last).days >= 7
        elif freq == "monthly": due = (d.year, d.month) != (last.year, last.month)
        elif freq == "daily": due = True
        else: raise ValueError(freq)
        if due:
            out.append(d); last = d
    return out


def walk_forward(days, freq="weekly", start=None, min_train=0):
    """Yield (refit_day, train_idx, test_idx) over row indices of `days` (row dates). train = rows dated < refit_day;
    test = rows dated in [refit_day, next_refit_day). Blocks with fewer than `min_train` training rows are skipped."""
    D = [_as_date(d) for d in days]
    R = refit_dates(D, freq, start)
    for i, r in enumerate(R):
        nxt = R[i + 1] if i + 1 < len(R) else date.max
        train = [j for j, d in enumerate(D) if d < r]
        test = [j for j, d in enumerate(D) if r <= d < nxt]
        if len(train) < min_train or not test: continue
        yield r, train, test


def check_chronological(splits, days):
    D = [_as_date(d) for d in days]
    for r, tr, te in splits:
        assert all(D[j] < r for j in tr) and all(D[j] >= r for j in te), "lookahead in split"
        assert max((D[j] for j in tr), default=date.min) < min(D[j] for j in te)
    return True
