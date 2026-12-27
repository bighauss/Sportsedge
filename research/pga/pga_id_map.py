"""Golfer/event/course ID map over the ESPN PGA capture. Research only; PAPER / 0u.

Builds an identity map from the normalized rows produced by
research/pga_data/capture.py (player_rounds / calendar): ESPN athlete ids,
event ids and labels. Course identity stays UNKNOWN_COURSE: the scoreboard
route carries no course name, par or yardage (docs/PGA_DATA_SOURCES.md), so
nothing is inferred. Fail-closed: missing ids raise, course fields arriving
in a row raise COURSE_FIELD_UNEXPECTED, label lookup is exact only (no
fuzzy matching).
"""
from __future__ import annotations
from dataclasses import dataclass, field

UNKNOWN_COURSE = "UNKNOWN_COURSE"   # scoreboard route has no course fields
UNKNOWN_PAR = "UNKNOWN_PAR"
UNKNOWN_YARDAGE = "UNKNOWN_YARDAGE"


@dataclass(frozen=True)
class GolferIdentity:
    player_id: str
    names: tuple[str, ...]
    events: tuple[str, ...]  # event_ids seen


@dataclass(frozen=True)
class EventIdentity:
    event_id: str
    labels: tuple[str, ...]
    seasons: tuple[int, ...]
    course: str = UNKNOWN_COURSE
    course_par: object = UNKNOWN_PAR
    course_yardage: object = UNKNOWN_YARDAGE


@dataclass
class IdMap:
    golfers: dict[str, GolferIdentity] = field(default_factory=dict)
    events: dict[str, EventIdentity] = field(default_factory=dict)
    by_label: dict[tuple[int, str], set[str]] = field(default_factory=dict)


def _add_name(names: list[str], value) -> list[str]:
    if isinstance(value, str) and value.strip():
        n = value.strip()
        if n not in names:
            names.append(n)
    return names


def build(rows, *, calendar=()) -> IdMap:
    """Fold capture rows into the identity map. Raises on contradictions."""
    golfers: dict[str, tuple[list[str], set[str]]] = {}
    events: dict[str, tuple[list[str], set[int]]] = {}
    labels = {}
    for item in calendar:
        eid = str(item.get("event_id") or "").strip()
        year = item.get("season")
        if not eid or type(year) is not int:
            raise ValueError("INVALID_CALENDAR_ID_OR_SEASON")
        labels.setdefault(eid, {}).setdefault(year, set())
        label = item.get("label")
        if isinstance(label, str) and label.strip():
            labels[eid][year].add(label.strip())
    index = {}
    for r in rows:
        pid = r.get("player_id")
        eid = r.get("event_id")
        if any(type(v) not in (str, int) or not v or not str(v).strip() for v in (pid, eid)):
            raise ValueError("ROW_MISSING_ID")
        pid, eid = str(pid).strip(), str(eid).strip()
        g = golfers.setdefault(pid, ([], set()))
        _add_name(g[0], r.get("player_name"))
        g[1].add(eid)
        e = events.setdefault(eid, ([], set()))
        _add_name(e[0], r.get("event_name"))
        season = r.get("season")
        years = labels.get(eid, {})
        if season is None and len(years) == 1:
            season = next(iter(years))
        if type(season) is int:
            e[1].add(season)
            for label in _add_name(sorted(years.get(season, ())), r.get("event_name")):
                _add_name(e[0], label)
                index.setdefault((season, label), set()).add(eid)
        for k in ("course", "course_par", "course_yardage"):
            if k in r and r[k] not in (None, "NO_DATA"):
                raise ValueError(f"COURSE_FIELD_UNEXPECTED:{k}")
    return IdMap(
        by_label=index,
        golfers={p: GolferIdentity(p, tuple(ns), tuple(sorted(es))) for p, (ns, es) in golfers.items()},
        events={e: EventIdentity(e, tuple(ns), tuple(sorted(ss))) for e, (ns, ss) in events.items()},
    )


def lookup_player(m: IdMap, player_id: str) -> GolferIdentity | None:
    return m.golfers.get(str(player_id))


def lookup_event(m: IdMap, event_id: str) -> EventIdentity | None:
    return m.events.get(str(event_id))


def event_id_for_label(m: IdMap, label: str, *, season: int) -> str | None:
    """Only resolve a unique label observed in the requested season."""
    ids = m.by_label.get((season, label), ())
    return next(iter(ids)) if len(ids) == 1 else None
