"""Offline private integration for the role hold. No fetch, odds exports or public queue.

A trusted private intake must provide the retained bytes and expected SHA-256
from its own receipts; digests prove byte identity, not source authentication.
The caller processes one scheduled fixture at a time.
"""
import csv
import hashlib
import re
from collections import defaultdict
from datetime import datetime, timezone
from html import unescape
from io import StringIO
from zoneinfo import ZoneInfo

from nfl_muse_to_bridge import TEAMS, code
from run_it_bridge import normalize_nfl, player_key

HEADINGS = {team: name.rsplit(' ', 1)[-1].upper() for name, team in TEAMS.items()}


def utc(s):
    t = datetime.fromisoformat(s.replace('Z', '+00:00'))
    if t.utcoffset() != timezone.utc.utcoffset(t):
        raise ValueError('EXPECTED_UTC')
    return t


def verified(raw, claimed, tag):
    if not isinstance(raw, bytes) or not isinstance(claimed, str) or (
            hashlib.sha256(raw).hexdigest() != claimed):
        raise ValueError(tag + '_DIGEST_MISMATCH')
    return raw.decode('utf-8-sig')


def inputs(schedule_raw, schedule_receipt, official_raw, official_receipt, game_id, asof_utc):
    t = utc(asof_utc)
    schedule = verified(schedule_raw, schedule_receipt['sha256'], 'SCHEDULE')
    official = verified(official_raw, official_receipt['sha256'], 'OFFICIAL')
    s_seen, observed = (utc(r['observed_utc']) for r in (schedule_receipt, official_receipt))
    selected = [r for r in csv.DictReader(StringIO(schedule)) if r['game_id'] == game_id]
    if len(selected) != 1:
        raise ValueError('SCHEDULE_GAME_NOT_UNIQUE')
    row = selected[0]
    away, home = (row[k] for k in ('away_team', 'home_team'))
    if not {away, home} <= HEADINGS.keys() or home == away or row['game_type'] not in {'REG', 'POST'}:
        raise ValueError('SCHEDULE_TEAM_IDENTITY')
    yr, wk = int(row['season']), int(row['week'])
    kickoff = datetime.fromisoformat(f"{row['gameday']}T{row['gametime']}").replace(
        tzinfo=ZoneInfo('America/New_York')).astimezone(timezone.utc)
    if not (max(observed, s_seen) <= t < kickoff and
            kickoff.timestamp() - observed.timestamp() < 86400):
        raise ValueError('INACTIVE_OR_FIXTURE_CLOCK')
    url = official_receipt['url']
    if not re.fullmatch(r'https://(?:www|amp)\.nfl\.com/news/nfl-week-'
                        + str(wk) + r'-inactives-players-ruled-out-[a-z-]+-' +
                        str(yr) + r'-season', url):
        raise ValueError('OFFICIAL_SOURCE_NOT_ADMITTED')
    found = defaultdict(set)
    names = {}
    for team in (away, home):
        heading = re.escape(HEADINGS[team])
        # NFL AMP wraps a team's heading and its adjacent list in separate
        # body-part divs; the standard page places them next to each other.
        adjacent = r'(?:</div>\s*<div class="nfl-c-body-part nfl-c-body-part--text">)?'
        hit = re.findall(r'<h3>\s*' + heading + r'\s*</h3>\s*' + adjacent +
                         r'\s*<ul>(.*?)</ul>', official,
                         flags=re.DOTALL | re.IGNORECASE)
        if len(hit) != 1:
            raise ValueError('OFFICIAL_TEAM_SECTION_NOT_UNIQUE')
        all_rows = re.findall(r'<li>(.*?)</li>', hit[0], flags=re.DOTALL)
        if not all_rows:
            raise ValueError('OFFICIAL_TEAM_LIST_EMPTY')
        for item in all_rows:
            value = unescape(re.sub(r'<[^>]*>', '', item)).strip()
            role, sep, name = value.partition(' ')
            key = team, player_key(name)
            if not (sep and re.fullmatch(r'[A-Z]{1,4}', role) and key[1] and '|' not in name):
                raise ValueError('OFFICIAL_TEAM_LIST_INVALID')
            found[key].add(role)
            names.setdefault(key, name)
    if any(len(roles) != 1 for roles in found.values()):
        raise ValueError('OFFICIAL_POSITION_CONFLICT')
    inactive = [f'{names[key]}|{key[0]}' for key in sorted(found)]
    positions = [(names[key], key[0], next(iter(found[key]))) for key in sorted(found)]
    return (away, home, kickoff), inactive, positions


def normalize_verified_fixture(games_csv, props_csv, captured_utc, asof_utc, *,
                               game_id, schedule_raw, schedule_receipt, official_raw, official_receipt):
    (away, home, kickoff), inactive, positions = inputs(
        schedule_raw, schedule_receipt, official_raw, official_receipt, game_id, asof_utc)
    asof = utc(asof_utc)
    if not utc(captured_utc) <= asof < kickoff:
        raise ValueError('CAPTURE_OR_FIXTURE_CLOCK')
    game_rows = list(csv.reader(StringIO(games_csv)))
    prop_rows = list(csv.reader(StringIO(props_csv or '')))
    for data, fields in ((game_rows, ('away', 'home')), (prop_rows, ('team',))):
        if not data:
            continue
        hdr = [x.strip() for x in data[0]]
        if any(hdr.count(k) != 1 for k in fields):
            raise ValueError('BOARD_FIXTURE_FIELDS')
        for cells in data[1:]:
            if not any(x.strip() for x in cells):
                continue
            d = dict(zip(hdr, cells))
            if (fields == ('team',) and code(d.get('team')) not in (away, home)) or (
                    fields == ('away', 'home') and tuple(code(d.get(k)) for k in fields) != (away, home)):
                raise ValueError('BOARD_FIXTURE_MISMATCH')
    return normalize_nfl(games_csv, props_csv, captured_utc, asof, inactive,
                         official_inactive_positions=positions)


def u1_availability(projected, *, game_id, asof_utc, schedule_raw, schedule_receipt,
                    official_raw, official_receipt, roster_raw, roster_receipt, target_week=None):
    """Join existing no-lines U1 player IDs to a held/unchanged research census.

    This does not certify starters, redistribute usage, or permit pricing.
    Roster and official source receipts must come from the trusted intake.
    """
    (away, home, _), _, inactive = inputs(schedule_raw, schedule_receipt,
                                           official_raw, official_receipt, game_id, asof_utc)
    teams = {away, home}
    roster = verified(roster_raw, roster_receipt['sha256'], 'ROSTER')
    if utc(roster_receipt['observed_utc']) > utc(asof_utc):
        raise ValueError('ROSTER_CLOCK')
    fixture = next(r for r in csv.DictReader(StringIO(schedule_raw.decode('utf-8-sig')))
                   if r['game_id'] == game_id)
    if target_week is not None and (int(fixture['season']), int(fixture['week'])) != target_week:
        raise ValueError('U1_FIXTURE_WEEK_MISMATCH')
    ids, by_name = {}, defaultdict(list)
    for row in csv.DictReader(StringIO(roster)):
        if (row['season'], row['week']) != (fixture['season'], fixture['week']):
            continue
        pid, team = row['gsis_id'], row['team']
        if team not in teams:
            continue
        if not re.fullmatch(r'[0-9]{2}-[0-9]{7}', pid or '') or pid in ids:
            raise ValueError('ROSTER_ID_NOT_UNIQUE')
        ids[pid] = team
        by_name[(team, player_key(row['full_name']), row['position'])].append(pid)
    if set(ids.values()) != teams:
        raise ValueError('ROSTER_FIXTURE_TEAMS_MISSING')

    held, unavailable = defaultdict(set), set()
    for name, team, role in inactive:
        matches = by_name[(team, player_key(name), role)]
        if role in {'QB', 'RB', 'FB', 'WR', 'TE'}:
            if len(matches) != 1:
                raise ValueError('OFFICIAL_SKILL_ID_NOT_UNIQUE')
            held[team].add(role)
        unavailable.update(matches)

    rows, seen, counts = [], set(), defaultdict(int)
    for row in projected:
        pid, team = row['player_id'], row['team']
        if pid in seen:
            raise ValueError('U1_PLAYER_ID_NOT_UNIQUE')
        seen.add(pid)
        if team not in teams:
            status = 'OUTSIDE_FIXTURE'
        elif ids.get(pid) != team:
            status = 'ROSTER_TEAM_UNBOUND'
        elif pid in unavailable:
            status = 'PLAYER_INACTIVE'
        elif 'QB' in held[team]:
            status = 'TEAM_QB_USAGE_HELD'
        elif held[team] & {'RB', 'FB'}:
            status = 'TEAM_RUSH_AND_PASS_USAGE_HELD'
        elif held[team] & {'WR', 'TE'}:
            status = 'TEAM_PASS_USAGE_HELD'
        else:
            status = 'UNADJUSTED_RESEARCH_ONLY'
        counts[status] += 1
        if status != 'OUTSIDE_FIXTURE':
            rows.append({'player_id': pid, 'team': team, 'status': status})
    return {'game_id': game_id, 'asof_utc': asof_utc, 'status': 'PAPER_0U_HOLD_AUDIT_ONLY',
            'source_sha256': {'schedule': schedule_receipt['sha256'], 'official': official_receipt['sha256'],
                              'roster': roster_receipt['sha256']},
            'counts': dict(counts), 'players': rows}
