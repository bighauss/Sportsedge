import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from roster_gate import IdentityHold, RosterGate  # noqa: E402

A, B = "00-0000001", "00-0000002"
FIX = {"game_id": "2026_14_CHI_MIA", "season": "2026", "week": "14",
       "game_type": "REG", "away_team": "CHI", "home_team": "MIA",
       "away_score": "", "home_score": "", "gameday": "2026-12-13", "gametime": "13:00"}
FREEZE = "2026-12-13T17:15:45Z"


def member(**kw):
    return {"season": "2026", "week": "14", "game_type": "REG", "team": "CHI",
            "full_name": "Example Player Jr.", "gsis_id": A, "status": "ACT"} | kw


def prop(**kw):
    return {"game": "CHI @ MIA", "team": "CHI", "player": "Example Player"} | kw


def make(roster=None, schedule=None, freeze=FREEZE):
    return RosterGate.build([FIX] if schedule is None else schedule,
                            [member()] if roster is None else roster,
                            season=2026, week=14, freeze_utc=freeze)


def test_stable_id_suffix_alias_is_bound_to_fixture():
    gate = make()
    assert gate.resolve(prop(), {A: {"team": "CHI"}}) == ("2026_14_CHI_MIA", "CHI", A)


@pytest.mark.parametrize(("row", "reason"), [
    (prop(team=""), "QUOTE_TEAM_MISSING"),
    (prop(team="MIA"), "CURRENT_ROSTER_NO_MATCH"),
    (prop(team="NYJ"), "QUOTE_TEAM_NOT_IN_FIXTURE"),
    (prop(game="MIA @ CHI"), "SCHEDULE_FIXTURE_UNVERIFIED"),
    (prop(game="CHI @ MIA @ NYJ"), "SCHEDULE_FIXTURE_UNVERIFIED"),
])
def test_never_rebind_or_guess_quote_identity(row, reason):
    with pytest.raises(IdentityHold, match=reason):
        make().resolve(row, {A: {"team": "CHI"}})


def test_conflicting_current_identity_and_status_fail_closed():
    hist = {A: {"team": "CHI"}, B: {"team": "CHI"}}
    with pytest.raises(IdentityHold, match="CURRENT_ROSTER_AMBIGUOUS"):
        make(roster=[member(), member(gsis_id=B)]).resolve(prop(), hist)
    with pytest.raises(IdentityHold, match="CURRENT_ROSTER_AMBIGUOUS"):
        make(roster=[member(), member(status="INA")]).resolve(prop(), hist)
    with pytest.raises(IdentityHold, match="CURRENT_ROSTER_NOT_ACTIVE"):
        make(roster=[member(status="INA")]).resolve(prop(), hist)


def test_game_started_and_historical_team_mismatch_cannot_pass():
    with pytest.raises(IdentityHold, match="SCHEDULE_FIXTURE_UNVERIFIED"):
        make(freeze="2026-12-13T18:00:00Z").resolve(prop(), {A:{"team":"CHI"}})
    with pytest.raises(IdentityHold, match="U1_HISTORY_CLUB_UNVERIFIED"):
        make().resolve(prop(), {A: {"team": "MIA"}})
    with pytest.raises(IdentityHold, match="U1_HISTORY_CLUB_UNVERIFIED"):
        make().resolve(prop(), {})


def test_warehouse_requires_both_receipts_strictly_before_freeze(tmp_path):
    import csv
    import io
    from roster_gate import WH

    def payload(row):
        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)
        return out.getvalue().encode()

    schedule = WH.capture("schedules", payload(FIX), "2026-12-13T17:00:00Z",
                          "https://example.invalid/schedule.csv", tmp_path)
    roster = WH.capture("rosters_weekly_2026", payload(member()), FREEZE,
                        "https://example.invalid/roster.csv", tmp_path)
    with pytest.raises(IdentityHold, match="NO_PREGAME_ROSTER_RECEIPT"):
        RosterGate.from_warehouse(tmp_path, season=2026, week=14, freeze_utc=FREEZE)
    gate = RosterGate.from_warehouse(tmp_path, season=2026, week=14,
                                     freeze_utc="2026-12-13T17:15:46Z")
    assert gate.evidence == {"schedules": schedule["sha256"], "rosters_weekly_2026": roster["sha256"]}
    assert gate.resolve(prop(), {A: {"team": "CHI"}})[-1] == A
