#!/usr/bin/env python3
"""PIT regression tests for sportsedge_ratings_v0_2.fit (F1).

Run: python3 test_ratings_pit.py  -> prints ALL TESTS PASSED.
Covers: future games cannot move ratings; fit fails closed with no
as-of; output on pre-cutoff-only games is unchanged vs the legacy
wall-clock call shape (positional `today` alias, same values).
"""
import datetime as dt, os, sys

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import sportsedge_ratings_v0_2 as m


def game(d, home, away, hp, ap):
    return dict(date=d, home=home, away=away, hp=hp, ap=ap, neutral=False, poss=None)


def main():
    board = dt.date(2026, 1, 15)
    games = []
    for i in range(6):
        d = board - dt.timedelta(days=30 - 5 * i)
        games.append(game(d, "Alpha", "Beta", 70 + i, 65 + i))
        games.append(game(d, "Gamma", "Delta", 60 + i, 62 + i))
    future = game(board + dt.timedelta(days=3), "Alpha", "Gamma", 80, 70)
    changed = dict(future, hp=120)

    base = m.fit("NFL", games, {}, as_of=board)
    assert m.fit("NFL", games + [future], {}, as_of=board) == base, "future game entered the fit"
    assert m.fit("NFL", games + [changed], {}, as_of=board) == base, "future result moved ratings"
    # a game ON the as-of date is also excluded: its result is not known pregame
    same_day = game(board, "Alpha", "Beta", 99, 3)
    assert m.fit("NFL", games + [same_day], {}, as_of=board) == base, "same-day game entered the fit"
    # legacy positional alias: same cutoff, same numbers
    assert m.fit("NFL", games, {}, board) == base, "positional today alias changed output"
    # fail closed with no cutoff at all
    try:
        m.fit("NFL", games, {})
        raise AssertionError("fit() without an as-of must refuse")
    except ValueError as e:
        assert "AS_OF_REQUIRED" in str(e), e
    print("ALL TESTS PASSED")


if __name__ == "__main__":
    main()
