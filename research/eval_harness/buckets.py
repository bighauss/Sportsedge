"""Standard breakdown keys (shared by all sports)."""
from datetime import date
from .guard import _as_date


def ev_bucket(e):
    return "0-5%" if e < .05 else "5-10%" if e < .10 else "10-20%" if e < .20 else "20%+"


EV_BUCKETS = ("0-5%", "5-10%", "10-20%", "20%+")


def odds_bucket(price):
    return ("<=-300" if price <= -300 else "-299..-150" if price <= -150 else "-149..+149" if price < 150 else
            "+150..+299" if price < 300 else "+300..+599" if price < 600 else "+600+")


ODDS_BUCKETS = ("<=-300", "-299..-150", "-149..+149", "+150..+299", "+300..+599", "+600+")


def prob_bucket(p):
    b = int(min(p, .999) * 10) * 10
    return f"{b}-{b + 10}%"


def fav_dog(market_p):
    return "favorite" if market_p >= 0.5 else "underdog"


def cbb_phase(d, season):
    d = _as_date(d)
    if d < date(season - 1, 12, 15): return "early(<Dec15)"
    if d < date(season, 2, 1): return "mid(Dec15-Jan31)"
    return "late(Feb1+)"


def month_phase(d, season=None):
    return _as_date(d).strftime("%Y-%m")
