"""ML-1 challenger: calibrated NFL full-game margin -> win probability. PAPER / 0u / UNVALIDATED vs DK.

The runner (models/nfl/runit_ledger.py, protected) prices ML as Normal(margin, 13.5). Against nflverse REG
closing spreads that overrates underdogs (+7 dogs: runner 30.2% vs actual 24.2%, n=269). Fit: one SD by
log loss on 2010-2020 (n=2807, ties dropped) -> 11.1; held-out 2021-2025 (n=1355): log loss 0.61211 (13.5)
-> 0.61003 (11.1). Fixed before use on any card. Applied here as a re-pricer; the protected runner is unchanged.
1H ML is NOT repriced (no 1H history on file to fit it).
The pick must name one team of "Away@Home" exactly (case-insensitive, optional trailing " ML"); else ValueError."""
import re
from statistics import NormalDist

SD_ML = 11.1
_N = NormalDist()


def p_home_win(home_margin):
    return _N.cdf(home_margin / SD_ML)


def _dec(a):
    a = float(a)
    if -100 < a < 100:
        raise ValueError("BAD_AMERICAN_ODDS")
    return 1 + (a / 100 if a > 0 else 100 / -a)


def _side_is_home(game, pick):
    away, home = (x.strip().casefold() for x in game.split("@", 1))
    team = re.sub(r"\s+ML$", "", str(pick).strip(), flags=re.I).strip().casefold()
    if team == home:
        return True
    if team == away:
        return False
    raise ValueError(f"ML_PICK_NAMES_NEITHER_TEAM {pick!r} in {game!r}")


def reprice(rows, proj, weight):
    """rows: card rows; proj: {game: (away_pts, home_pts)}; weight: the card's model weight for ev_blend."""
    out = []
    for r in rows:
        if r["market"] != "Moneyline" or r["game"] not in proj:
            out.append(r); continue
        ap, hp = proj[r["game"]]
        ph = p_home_win(hp - ap)
        p = ph if _side_is_home(r["game"], r["pick"]) else 1 - ph
        d = _dec(r["odds"])
        out.append(dict(r, p_model=p, ev_raw=p * d - 1,
                        ev_blend=(weight * p + (1 - weight) * r["p_market"]) * d - 1,
                        pricing="ML1_SD11.1_UNVALIDATED_CHALLENGER"))
    return out
