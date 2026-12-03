"""Unified long-format schema for historical odds rows (one row per priced side).

Rules enforced here (fail closed):
* ``sportsbook`` is the exact book key the source published, lower-cased and
  space->underscore.  It is NEVER inferred.  Consensus/average/median rows must
  use a ``consensus:*`` key and ``is_consensus=True``; a validator rejects any
  consensus row labelled ``draftkings``.
* ``timestamp_kind`` describes what the source says the price is:
  open | close | snapshot | last_listed | unknown.
* ``close_trust`` is OUR classification of whether a price can be used as a
  pregame closing line:
    verified_pregame_timestamp   – source carries a quote/capture time < commence
    snapshot_pre_commence        – periodic snapshot captured before commence
                                   (not necessarily the final pre-tip price)
    asserted_close_untimed       – source calls it "closing" but has no clock
    archived_final_untimed       – last/current price read after the game; no clock
    opening                      – opening price (not a close)
    unknown
"""
from __future__ import annotations
import math
from dataclasses import dataclass, asdict, field, fields

MARKETS = {"spread", "total", "moneyline", "team_total_home", "team_total_away", "player_prop", "1x2"}
PERIODS = {"fg", "h1", "h2", "q1", "q2", "q3", "q4", "p1", "f5", "reg"}
SIDES = {"home", "away", "over", "under", "draw"}
TS_KINDS = {"open", "close", "snapshot", "last_listed", "unknown"}
CLOSE_TRUST = {"verified_pregame_timestamp", "snapshot_pre_commence", "asserted_close_untimed",
               "archived_final_untimed", "opening", "unknown"}
SPORTS = {"CBB", "CFB", "NFL", "NBA", "MLB", "NHL"}


@dataclass
class OddsRow:
    source: str
    sport: str
    season: int | None          # season END year (2025 = 2024-25); NFL/CFB/MLB = calendar season
    game_date: str | None       # YYYY-MM-DD as published (local/ET where known)
    commence_utc: str | None
    home_team_raw: str
    away_team_raw: str
    sportsbook: str
    sportsbook_raw: str
    is_consensus: bool
    market: str
    period: str
    side: str
    line: float | None
    price_american: float | None
    timestamp_utc: str | None
    timestamp_kind: str
    close_trust: str
    source_event_id: str | None = None
    source_file: str | None = None
    player: str | None = None
    home_team_id: str | None = None   # ESPN team id where mapped
    away_team_id: str | None = None
    price_decimal: float | None = None
    note: str | None = None

    def as_dict(self):
        return asdict(self)


COLUMNS = [f.name for f in fields(OddsRow)]


def book_key(raw: str) -> str:
    return (raw or "").strip().lower().replace(" ", "_").replace("-", "_")


def dec_to_american(d):
    if d is None or (isinstance(d, float) and math.isnan(d)) or d <= 1.0:
        return None
    return round((d - 1) * 100) if d >= 2.0 else round(-100 / (d - 1))


def american_to_dec(a):
    if a is None or (isinstance(a, float) and math.isnan(a)) or a == 0 or -100 < a < 100:
        return None
    return round(1 + a / 100, 4) if a > 0 else round(1 + 100 / -a, 4)


def num(x):
    """float or None (NaN/''/None -> None)."""
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) else v


class SchemaError(ValueError):
    pass


def validate(r: OddsRow) -> OddsRow:
    if r.sport not in SPORTS:
        raise SchemaError(f"sport {r.sport}")
    if r.market not in MARKETS:
        raise SchemaError(f"market {r.market}")
    if r.period not in PERIODS:
        raise SchemaError(f"period {r.period}")
    if r.side not in SIDES:
        raise SchemaError(f"side {r.side}")
    if r.timestamp_kind not in TS_KINDS:
        raise SchemaError(f"timestamp_kind {r.timestamp_kind}")
    if r.close_trust not in CLOSE_TRUST:
        raise SchemaError(f"close_trust {r.close_trust}")
    if r.is_consensus and not r.sportsbook.startswith("consensus"):
        raise SchemaError("consensus row must use a consensus:* sportsbook key")
    if r.is_consensus and "draftkings" in r.sportsbook:
        raise SchemaError("consensus row may never be labelled DraftKings")
    if r.sportsbook.startswith("consensus") and not r.is_consensus:
        raise SchemaError("consensus key without is_consensus flag")
    if r.price_american is not None and -100 < r.price_american < 100:
        raise SchemaError(f"impossible American price {r.price_american}")
    if r.line is None and r.price_american is None:
        raise SchemaError("row carries neither line nor price")
    if r.market in ("spread", "total", "team_total_home", "team_total_away") and r.line is None:
        raise SchemaError(f"{r.market} row without a line")
    if r.market in ("spread", "total", "team_total_home", "team_total_away") and r.line is not None:
        # catches prices / decimal odds written into a line field (seen in ESPN core odds 'close' blocks)
        if r.market == "spread" and abs(r.line) > 60:
            raise SchemaError("implausible spread line (price in line field?)")
        if r.market != "spread" and r.line <= 0:
            raise SchemaError("non-positive total line (price in line field?)")
        if not r.is_consensus and abs(r.line * 4 - round(r.line * 4)) > 1e-9:   # quarter (Asian) lines are legitimate
            raise SchemaError("line not a multiple of 0.25 (decimal price in line field?)")
    if r.price_decimal is None and r.price_american is not None:
        r.price_decimal = american_to_dec(r.price_american)
    return r


STR_COLS = ["source", "sport", "game_date", "commence_utc", "home_team_raw", "away_team_raw", "sportsbook",
            "sportsbook_raw", "market", "period", "side", "timestamp_utc", "timestamp_kind", "close_trust",
            "source_event_id", "source_file", "player", "home_team_id", "away_team_id", "note"]


def to_frame(rows):
    import pandas as pd
    df = pd.DataFrame([r.as_dict() for r in rows], columns=COLUMNS)
    for c in STR_COLS:
        df[c] = df[c].map(lambda v: None if v is None else str(v))
    for c in ("line", "price_american", "price_decimal"):
        df[c] = pd.to_numeric(df[c])
    df["season"] = pd.to_numeric(df["season"]).astype("Int64")
    return df
