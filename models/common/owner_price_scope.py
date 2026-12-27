"""Owner pricing scope for delivered CBB/CFB cards (relayed owner ruling, Dec 12 2026). PAPER / 0u.

* Moneylines are priced only inside the band -179..+199: a price of -180 or shorter, or +200 or
  longer, is out of band.
* No priced play in any market may be longer than +250.
A two-sided quote is refused whole when either side breaks a rule, because the no-vig
probability needs both sides. This fails closed: the in-band side of that quote is not priced
either. Refused quotes are returned with a named reason, never dropped silently. Captures stay
full-board; this filters only what is priced.

* Owner exclusions: games involving any college team located in Illinois are not priced.
  Withheld with a named reason. Tennessee was removed on Dec 19 2026 by direct owner ruling
  ("It's not on my do not price list"); the frozen CBB C1H / BO1 research copies keep their
  original lists unchanged as historical records.
"""
import re
import unicodedata

ML_BAND = (-179, 199)        # inclusive American-odds band for priced moneylines
MAX_PLAY_PRICE = 250         # no play longer than +250 in any market
ML_REASON = "OWNER_ML_BAND: moneyline price outside -179..+199 is not priced"
MAX_REASON = "OWNER_MAX_PRICE: a price longer than +250 is not priced"


def _price(v):
    """The number any downstream pricer would read ("-200.0", -200.0, U+2212 minus included), or None."""
    try:
        p = float(str(v).strip().replace("\u2212", "-"))
    except (TypeError, ValueError):
        return None          # unparseable prices are left to the runner's own validators
    return None if p != p else p


def refusal(prices, *, moneyline):
    """Reason code if this quote's prices break the owner scope, else None."""
    ps = [p for p in map(_price, prices) if p is not None]
    if moneyline and any(not ML_BAND[0] <= p <= ML_BAND[1] for p in ps):
        return ML_REASON
    if any(p > MAX_PLAY_PRICE for p in ps):
        return MAX_REASON
    return None


EXCLUSION_REASON = "OWNER_EXCLUSION: Illinois college teams are not priced"
_EXCLUDED_NAMES = ("Illinois", "Illinois Fighting Illini", "Illinois State",
                   "Northern Illinois", "Southern Illinois", "SIU Edwardsville", "SIUE", "Eastern Illinois",
                   "Western Illinois", "UIC", "Illinois Chicago", "Loyola Chicago", "Bradley", "DePaul",
                   "Northwestern", "Chicago State")


def _norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


_EXCLUDED = {_norm(x) for x in _EXCLUDED_NAMES}


def excluded(team):
    """True when the team name is an owner exclusion (exact normalized match, no fuzzy)."""
    return bool(team) and _norm(team) in _EXCLUDED
