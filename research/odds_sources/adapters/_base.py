from __future__ import annotations
import os
from pathlib import Path
from ..schema import OddsRow, validate, num, book_key, american_to_dec, dec_to_american, SchemaError
from ..teams import team_id

DATA_ROOT = Path(os.environ.get("ODDS_DATA_ROOT", "/workspace/odds_registry/odds_data"))
RAW = DATA_ROOT / "raw"


class Rejects:
    """Counts rows refused by validation, by reason (never silently repaired)."""
    def __init__(self):
        self.counts = {}

    def add(self, reason):
        self.counts[reason] = self.counts.get(reason, 0) + 1


def emit(rows: list, rej: Rejects, **kw):
    """Build, map teams, validate, append. Invalid rows are counted, not kept."""
    try:
        r = OddsRow(**kw)
        if r.home_team_id is None:
            r.home_team_id = team_id(r.sport, r.home_team_raw)
        if r.away_team_id is None:
            r.away_team_id = team_id(r.sport, r.away_team_raw)
        rows.append(validate(r))
    except SchemaError as e:
        import re
        rej.add(re.sub(r"[-0-9.]+", "#", str(e)))


def season_end_year(date_str: str, sport: str):
    """Season label convention: CBB/NBA/NHL = end year of the split season,
    NFL/CFB = year the season started, MLB = calendar year."""
    y, m = int(date_str[:4]), int(date_str[5:7])
    if sport in ("CBB", "NBA", "NHL"):
        return y + 1 if m >= 8 else y
    if sport in ("NFL", "CFB"):
        return y if m >= 3 else y - 1
    return y
