"""Owner pricing scope for delivered CBB/CFB cards (relayed owner ruling, Dec 12 2026). PAPER / 0u.

* Moneylines are priced only inside the band -179..+199: a price of -180 or shorter, or +200 or
  longer, is out of band.
* No priced play in any market may be longer than +250.
A two-sided quote is refused whole when either side breaks a rule, because the no-vig
probability needs both sides. This fails closed: the in-band side of that quote is not priced
either. Refused quotes are returned with a named reason, never dropped silently. Captures stay
full-board; this filters only what is priced.
"""
ML_BAND = (-179, 199)        # inclusive American-odds band for priced moneylines
MAX_PLAY_PRICE = 250         # no play longer than +250 in any market
ML_REASON = "OWNER_ML_BAND: moneyline price outside -179..+199 is not priced"
MAX_REASON = "OWNER_MAX_PRICE: a price longer than +250 is not priced"


def _int(v):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None          # unparseable prices are left to the runner's own validators


def refusal(prices, *, moneyline):
    """Reason code if this quote's prices break the owner scope, else None."""
    ps = [p for p in map(_int, prices) if p is not None]
    if moneyline and any(not ML_BAND[0] <= p <= ML_BAND[1] for p in ps):
        return ML_REASON
    if any(p > MAX_PLAY_PRICE for p in ps):
        return MAX_REASON
    return None
