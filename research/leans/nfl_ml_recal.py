"""ML-1 challenger: calibrated NFL full-game margin -> win probability. PAPER / 0u / UNVALIDATED vs DK.

The runner (models/nfl/runit_ledger.py, protected) prices ML as Normal(margin, 13.5). Against nflverse REG
closing spreads that overrates underdogs (+7 dogs: runner 30.2% vs actual 24.2%, n=269). Fit: one SD by
log loss on 2010-2020 (n=2807, ties dropped) -> 11.1; held-out 2021-2025 (n=1355): log loss 0.61211 (13.5)
-> 0.61003 (11.1). Fixed before use on any card. Applied here as a re-pricer; the protected runner is unchanged.
1H ML is NOT repriced (no 1H history on file to fit it): only market "Moneyline" with no period (or a
full-game period) is repriced; a period/half/quarter moneyline row raises instead of taking the full-game SD.
Names are normalised (strip, collapse whitespace, casefold); the pick must name exactly one team of
"Away@Home" (optional trailing " ML"), else ValueError: an unknown or ambiguous pick never defaults to away."""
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


FULL_GAME_PERIODS = {"", "fg", "full", "full game", "game"}
_PERIOD_RE = re.compile(r"\b(1h|2h|[1-4]q|q[1-4]|1st|2nd|3rd|4th|half|quarter|period|inning|ot)\b")


def _norm(x):
    return " ".join(str(x).split()).casefold()


def _game_key(game):
    if str(game).count("@") != 1:
        raise ValueError(f"ML_GAME_NOT_AWAY_AT_HOME {game!r}")
    return "@".join(_norm(x) for x in str(game).split("@"))


def _side_is_home(game, pick):
    away, home = _game_key(game).split("@")
    team = _norm(re.sub(r"\s+ML\s*$", "", str(pick).strip(), flags=re.I))
    if not team or away == home:
        raise ValueError(f"ML_PICK_AMBIGUOUS {pick!r} in {game!r}")
    if team == home:
        return True
    if team == away:
        return False
    raise ValueError(f"ML_PICK_NAMES_NEITHER_TEAM {pick!r} in {game!r}")


def _is_period_ml(r):
    m = _norm(r["market"])
    per = _norm(r.get("period") or "")
    if m == "moneyline":
        return per not in FULL_GAME_PERIODS or bool(_PERIOD_RE.search(_norm(r.get("pick", ""))))
    return ("moneyline" in m or m.endswith(" ml")) and m != "1h ml"   # odd spellings of a period ML: refuse


def reprice(rows, proj, weight):
    """rows: card rows; proj: {game: (away_pts, home_pts)}; weight: the card's model weight for ev_blend."""
    pj = {_game_key(g): v for g, v in proj.items() if str(g).count("@") == 1}
    out = []
    for r in rows:
        if _is_period_ml(r):
            raise ValueError(f"ML1_FULL_GAME_ONLY {r['market']!r} period={r.get('period')!r} pick={r.get('pick')!r}")
        if r["market"] != "Moneyline" or _game_key(r["game"]) not in pj:
            out.append(r); continue
        ap, hp = pj[_game_key(r["game"])]
        ph = p_home_win(hp - ap)
        p = ph if _side_is_home(r["game"], r["pick"]) else 1 - ph
        d = _dec(r["odds"])
        out.append(dict(r, p_model=p, ev_raw=p * d - 1,
                        ev_blend=(weight * p + (1 - weight) * r["p_market"]) * d - 1,
                        pricing="ML1_SD11.1_UNVALIDATED_CHALLENGER"))
    return out
