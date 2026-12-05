"""The operative CBB chain, read-only: Torvik table -> consumer r1 projection -> frozen v5 simulation.

Consumer r1 = Drive file 1_WDaO1qRt4QQ9UQrVYPG5N2ilAvCxV4n (sportsedge_cbb_torvik_consumer_r1.py, Rocky).
Its projection arithmetic is reproduced line-for-line below (additive efficiencies, poss = mean tempo,
lg_off = table mean adjoe, home court V1_OPERATIVE unless neutral). v5 is imported, never edited.
The ONLY difference in arm B is the tempo fed in: (games*adjt + 3*67.5)/(games+3).
PAPER / 0u / NON_COUNTED.
"""
import sys
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
import sportsedge_v5 as V  # noqa: E402 (frozen, read-only)

HC_V1_OPERATIVE = 3.260655725219634
K, LEAGUE_T = 3, 67.5

# capture family -> v5 market (side A = home for sided markets, over for totals)
V5_MARKET = {"SPREAD": "SPREAD", "ALT_SPREAD": "SPREAD", "ML": "ML", "TOTAL": "TOTAL", "ALT_TOTAL": "TOTAL",
             "1H_SPREAD": "1H_SPREAD", "1H_ML": "1H_ML", "1H_TOTAL": "1H_TOTAL"}
TT_FAMILIES = {"TEAM_TOTAL": "", "ALT_TEAM_TOTAL": "", "1H_TEAM_TOTAL": "1H_"}


def league_off(teams):
    return sum(t["adjoe"] for t in teams.values()) / len(teams)


def tempo(t, shrink):
    return (t["games"] * t["adj_t"] + K * LEAGUE_T) / (t["games"] + K) if shrink else t["adj_t"]


def project(h, a, lg_off, neutral, shrink=False):
    """Consumer r1 `project` for one game; returns (home_proj, away_proj)."""
    poss = (tempo(h, shrink) + tempo(a, shrink)) / 2
    raw_h = (h["adjoe"] + a["adjde"] - lg_off) * poss / 100
    raw_a = (a["adjoe"] + h["adjde"] - lg_off) * poss / 100
    total = raw_h + raw_a
    margin = raw_h - raw_a + (0.0 if neutral else HC_V1_OPERATIVE)
    hp, ap = (total + margin) / 2, (total - margin) / 2
    if min(hp, ap) <= 0:
        raise ValueError("UNPHYSICAL_PROJECTION")
    return hp, ap


@lru_cache(maxsize=4096)
def _sim(home, away, hp, ap):
    return V.simulate("CBB", hp, ap, V.seed_of(f"CBB|{home}|{away}"), V.N_SIM)


def prob(home, away, hp, ap, family, line, tt_side=None):
    """v5 conditional win probability for side A (home / over); None if v5 has no such market."""
    if family in V5_MARKET:
        market = V5_MARKET[family]
    elif family in TT_FAMILIES and tt_side in ("home", "away"):
        market = TT_FAMILIES[family] + ("HOME_TT" if tt_side == "home" else "AWAY_TT")
    else:
        return None
    S = _sim(home, away, round(hp, 6), round(ap, 6))
    w, l = V.wl(V.diff(S, "CBB", market, line or 0.0))
    return V.cond(w, l)
