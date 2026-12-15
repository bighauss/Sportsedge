"""Second, independent final-score source for NFL paper grading.

nflverse ``games.csv`` (public, github.com/nflverse/nfldata) carries the ESPN
event id in its ``espn`` column. A final staged from the ESPN original is
graded only when nflverse shows the same home and away score for that id.
Anything else is held with a named reason; nothing here settles a market.
"""
import csv
from io import StringIO
import re

from sportsedge.validation import paper_ledger as ledger

LABEL = 'NFLVERSE_GAMES_CSV'
NEED = ('espn', 'home_score', 'away_score')
_SCORE = re.compile(r'[0-9]{1,3}')
DUPLICATE, NOT_FINAL, INVALID = 'DUPLICATE', 'NOT_FINAL', 'INVALID'


def games(raw):
    """ESPN event id -> (home, away) score, or a hold marker for that id."""
    try:
        reader = csv.DictReader(StringIO(raw.decode('utf-8-sig'), newline=''), strict=True)
        if (not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames))
                or set(NEED) - set(reader.fieldnames)):
            raise ledger.Blocked('NFLVERSE_GAMES_HEADER_INVALID')
        out = {}
        for row in reader:
            event = (row.get('espn') or '').strip()
            if not event:
                continue
            if event in out:
                out[event] = DUPLICATE
                continue
            home, away = (row.get(k) or '' for k in ('home_score', 'away_score'))
            if home == '' and away == '':
                out[event] = NOT_FINAL
            elif _SCORE.fullmatch(home) and _SCORE.fullmatch(away):
                out[event] = (int(home), int(away))
            else:
                out[event] = INVALID
        return out
    except (UnicodeDecodeError, csv.Error) as exc:
        raise ledger.Blocked('NFLVERSE_GAMES_UNREADABLE') from exc


def confirm(final, table):
    """Verdict for one ESPN-staged candidate final against the nflverse table."""
    periods = final['periods'].values()
    home, away = sum(v[0] for v in periods), sum(v[1] for v in periods)
    seen = table.get(final['event_id'])
    if seen is None:
        return 'SECOND_SOURCE_UNCONFIRMED'
    if seen == DUPLICATE:
        return 'SECOND_SOURCE_DUPLICATE_EVENT'
    if seen == NOT_FINAL:
        return 'SECOND_SOURCE_NOT_FINAL'
    if seen == INVALID:
        return 'SECOND_SOURCE_ROW_INVALID'
    if seen == (home, away):
        return 'SECOND_SOURCE_AGREES'
    if home != away and seen == (away, home):
        return 'SECOND_SOURCE_HOME_AWAY_REVERSED'
    return 'SECOND_SOURCE_SCORE_MISMATCH'


def load(root, spec, asof):
    """Hash-bound private copy -> (table, captured_utc)."""
    raw, captured, _ = ledger.source_bytes(root, spec)
    if captured > asof:
        raise ledger.Blocked('SECOND_SOURCE_AFTER_ASOF')
    return games(raw), captured
