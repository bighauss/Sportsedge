"""PIT drive intake diagnostic. Bounds are not reconstructed possession truth."""
from collections import Counter, defaultdict
import re

from models.cfb.cfb_pit_training import snapshot
from models.cfb.cfb_sportsdataverse import _hash, _read
from sportsedge.control_center import _utc

_FIELDS = {"game_id", "season", "drive_id", "team_id", "result", "is_score",
           "start_period", "end_period", "start_clock", "end_clock", "offensive_plays"}
_CENSORED = {"END OF HALF", "END OF GAME", "END OF QUARTER", "END OF 4TH QUARTER"}
_SCORE = {"TD": (6, 8), "FG": (3, 3)}
_NOSCORE = {"PUNT", "INT", "FUMBLE", "DOWNS", "MISSED FG"}
# Source labels are leads for scoring-sequence reconciliation, not score
# attribution. Keep them outside the possession-team score allowlist above.
_NON_OFFENSE_LABEL = {
    **dict.fromkeys(("INT TD", "INTERCEPTION RETURN TD"), "DEFENSIVE_TD_CANDIDATE"),
    **dict.fromkeys(("PUNT RETURN TD", "KICKOFF RETURN TD", "MISSED FG RETURN TD",
                    "BLOCKED FG RETURN TD"), "SPECIAL_TEAMS_TD_CANDIDATE"),
    **dict.fromkeys(("SF", "SAFETY"), "SAFETY_DIRECTION_UNVERIFIED"),
    **dict.fromkeys(("FUMBLE TD", "FUMBLE RETURN TD", "PUNT TD", "MISSED FG TD",
                    "DOWNS TD"), "AMBIGUOUS_NON_OFFENSIVE_SCORE"),
}
_CLOCK = re.compile(r"(?:[0-9]|1[0-4]):[0-5][0-9]|15:00")
_POSINT = re.compile(r"[1-9][0-9]{0,11}")



def _seconds(value):
    if not _CLOCK.fullmatch(value):
        return None
    minute, second = map(int, value.split(":"))
    return 60 * minute + second


def _clocks(row):
    start, end = row["start_clock"], row["end_clock"]
    before, after = _seconds(start), _seconds(end)
    recovered = False
    # Only the publisher's elapsed clock may fill one blank endpoint within
    # the same period. Do not guess from neighboring drives or overwrite data.
    if row["start_period"] == row["end_period"] and (start == "") != (end == ""):
        elapsed = _seconds(row.get("time_elapsed", ""))
        if elapsed:
            if start == "" and after is not None and after + elapsed <= 900:
                before, recovered = after + elapsed, True
            elif end == "" and before is not None and before >= elapsed:
                after, recovered = before - elapsed, True
    return before, after, recovered


def _game(rows, f, season, duplicates):
    teams = {f["home_id"][5:]: "home", f["away_id"][5:]: "away"}
    stats = {side: Counter({"drives": 0, "censored": 0, "scoring_drives": 0,
                            "offensive_plays": 0, "score_min": 0, "score_max": 0})
             for side in teams.values()}
    if not rows:
        return None, "NO_DRIVES"
    for r in rows:
        if r["team_id"] not in teams or r["season"] != str(season):
            return None, "DRIVE_TEAM_OR_SEASON_MISMATCH"
        if not _POSINT.fullmatch(r["drive_id"]) or duplicates[r["drive_id"]] != 1:
            return None, "DUPLICATE_DRIVE_ID" if duplicates[r["drive_id"]] > 1 else "INVALID_DRIVE_ID"
        sp, ep = r["start_period"], r["end_period"]
        if sp in {"5", "6", "7", "8", "9"} or ep in {"5", "6", "7", "8", "9"}:
            return None, "OVERTIME_DRIVE"
        result, flag = r["result"], r["is_score"]
        side = stats[teams[r["team_id"]]]
        if result in _CENSORED and flag == "false" and sp in {"1", "2", "3", "4"}:
            # A terminal marker with no clock is not an observed possession.
            side["censored"] += 1
            continue
        periods = {"1", "2", "3", "4"}
        start, end, recovered = _clocks(r)
        if (sp not in periods or ep not in periods or sp > ep
                or start is None or end is None
                or (sp == ep and start < end)):
            return None, "INVALID_DRIVE_CLOCK"
        if not ((result in _SCORE and flag == "true") or (result in _NOSCORE and flag == "false")):
            return None, "UNCLASSIFIED_DRIVE_RESULT"
        plays = r["offensive_plays"]
        if not re.fullmatch(r"[1-9][0-9]?", plays):
            return None, "INVALID_OFFENSIVE_PLAY_COUNT"
        low, high = _SCORE.get(result, (0, 0))
        if recovered:
            side["recovered_clocks"] += 1
        side.update({"drives": 1, "offensive_plays": int(plays),
                     "scoring_drives": int(low > 0), "score_min": low, "score_max": high})
    for side, s in stats.items():
        if not s["drives"]:
            return None, "NO_CLASSIFIED_DRIVES_FOR_BOTH_TEAMS"
        if not s["score_min"] <= f[side + "_points"] <= s["score_max"]:
            return None, "FINAL_OUTSIDE_DRIVE_SCORE_BOUNDS"
    return {"event_id": f["event_id"], **{side: dict(s) for side, s in stats.items()}}, None


def _label_candidates(rows, final, season, duplicates, candidates, holds):
    teams = {final["home_id"][5:], final["away_id"][5:]}
    for row in rows:
        label = row["result"]
        category = _NON_OFFENSE_LABEL.get(label)
        if category is None:
            continue
        drive_id = row["drive_id"]
        if row["team_id"] not in teams or row["season"] != str(season):
            holds["DRIVE_TEAM_OR_SEASON_MISMATCH"] += 1
        elif duplicates[drive_id] != 1:
            holds["DUPLICATE_DRIVE_ID"] += 1
        elif not _POSINT.fullmatch(drive_id):
            holds["INVALID_DRIVE_ID"] += 1
        elif row["is_score"] not in ("true", "false"):
            holds["INVALID_SCORE_FLAG"] += 1
        else:
            candidates.append({
                "event_id": final["event_id"], "drive_id": drive_id,
                "possession_team_id": "espn:" + row["team_id"], "scoring_team_id": None,
                "raw_label": label, "category": category, "source_is_score": row["is_score"],
            })


def audit(manifest, manifest_sha256, payloads, drives, drives_sha256, *,
          season, drives_observed_utc, as_of):
    """Join exact ESPN games/teams, exclude unreconciled games, preserve census."""
    if type(season) is not int or not 2000 <= season <= 2100:
        raise ValueError("INVALID_DRIVE_SEASON")
    known = snapshot(manifest, manifest_sha256, payloads, as_of=as_of)
    rows = _read(drives, drives_sha256, _FIELDS)
    observed = _utc(drives_observed_utc)
    eligible = {r["event_id"][5:]: r for r in known["rows"] if r["season"] == season and
                all(r[k].startswith("espn:") for k in ("event_id", "home_id", "away_id"))}
    by_game = defaultdict(list)
    for r in rows:
        if r["game_id"] in eligible:
            by_game[r["game_id"]].append(r)
    duplicate = Counter(r["drive_id"] for r in rows)
    kept, held = [], Counter()
    candidates, label_holds = [], Counter()
    for gid, final in sorted(eligible.items()):
        if not final["kickoff_utc"] < observed < known["as_of_utc"]:
            held["DRIVES_NOT_PREVIOUSLY_OBSERVED"] += 1
            continue
        _label_candidates(by_game[gid], final, season, duplicate, candidates, label_holds)
        item, reason = _game(by_game[gid], final, season, duplicate)
        if reason:
            held[reason] += 1
        else:
            kept.append(item)
    return {"status": "RETROSPECTIVE_DRIVE_DIAGNOSTIC_ONLY", "source_authenticated": False,
            "drives_sha256": _hash(drives), "drives_observed_utc": observed,
            "results_snapshot_sha256": known["snapshot_sha256"], "as_of_utc": known["as_of_utc"],
            "coverage": {"result_eligible_games": len(eligible), "accepted_games": len(kept),
                         "held": dict(sorted(held.items())), "source_rows": len(rows),
                         "accepted_games_with_recovered_clocks": sum(
                             any(g[s].get("recovered_clocks") for s in ("home", "away")) for g in kept),
                         "unbound_rows": len(rows)-sum(map(len, by_game.values()))},
            "non_offensive_score_evidence": {
                "provenance": "ESPN_SAME_SOURCE_LABEL_ONLY",
                "counts": dict(sorted(Counter(c["category"] for c in candidates).items())),
                "binding_holds": dict(sorted(label_holds.items())),
                "candidates": candidates,
            },
            "games": kept}
