"""Spent-holdout guard. Any loader that can see these dates must call `assert_no_spent_holdout` (or `drop_...` is NOT offered:
the harness refuses to load rather than silently filtering, so a leak is loud)."""
from datetime import date, datetime

SPENT_HOLDOUTS = {"CBB": [(date(2026, 11, 10), date(2026, 12, 1))]}


class SpentHoldoutError(RuntimeError):
    pass


def _as_date(d):
    if isinstance(d, datetime): return d.date()
    if isinstance(d, date): return d
    s = str(d)
    return date(int(s[0:4]), int(s[5:7]), int(s[8:10]))


def in_spent_holdout(sport, d):
    d = _as_date(d)
    return any(lo <= d <= hi for lo, hi in SPENT_HOLDOUTS.get(sport.upper(), []))


def assert_no_spent_holdout(sport, dates, where=""):
    """Raise SpentHoldoutError if ANY date falls in a spent holdout window for `sport`. Returns count checked."""
    n = 0
    for d in dates:
        n += 1
        if in_spent_holdout(sport, d):
            raise SpentHoldoutError(f"{sport}: refusing to load spent-holdout date {_as_date(d)} {where}".strip())
    return n


def assert_window_clear(sport, start, end, where=""):
    """Refuse a requested load window [start, end] that overlaps a spent holdout (checked before any I/O)."""
    s, e = _as_date(start), _as_date(end)
    for lo, hi in SPENT_HOLDOUTS.get(sport.upper(), []):
        if s <= hi and e >= lo:
            raise SpentHoldoutError(f"{sport}: requested window {s}..{e} overlaps spent holdout {lo}..{hi} {where}".strip())
