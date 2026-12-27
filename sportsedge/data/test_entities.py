import pytest

from sportsedge.data import entities as E


def row(hid, h, aid, a, **kw):
    f = lambda s, i, n: {s + "id": i, s + "location": n[0], s + "display_name": n[1], s + "short_display_name": n[0],
                         s + "abbreviation": n[2]}
    return {**f("home_", hid, h), **f("away_", aid, a), **kw}


MIA, MOH = ("Miami", "Miami Hurricanes", "MIA"), ("Miami (OH)", "Miami (OH) RedHawks", "M-OH")
ILL, UCONN = ("Illinois", "Illinois Fighting Illini", "ILL"), ("UConn", "UConn Huskies", "CONN")


def cbb():
    return E.college_teams("CBB", [row(1, MIA, 2, MOH), row(3, ILL, 4, UCONN), row(-1, ("TBD",) * 3, 1, MIA)])


def test_nfl_spellings_and_old_codes():
    e = E.nfl_teams()
    assert len(e.names) == 32
    for s, want in (("NY Giants", "NYG"), ("LA Rams", "LA"), ("LAR", "LA"), ("OAK", "LV"), ("Kansas City Chiefs", "KC"),
                    ("KC Chiefs", "KC"), ("49ers", "SF")):
        assert e.resolve("team", s) == "NFL:team:" + want
    with pytest.raises(E.Unresolved, match="^UNKNOWN"):
        e.resolve("team", "New York")                     # two teams: never guessed


def test_college_aliases_come_from_the_repo_tables_and_ranks_are_dropped():
    e = cbb()
    assert e.resolve("team", "Connecticut") == e.resolve("team", "16 UConn") == "CBB:team:4"
    assert e.resolve("team", "Miami FL") == "CBB:team:1" and e.resolve("team", "Miami OH") == "CBB:team:2"
    assert "CBB:team:-1" not in e.names


def test_ambiguous_is_refused_not_guessed():
    e = cbb()
    e.alias("team", "CBB:team:1", "Canes or Hawks", "t")
    e.alias("team", "CBB:team:2", "Canes or Hawks", "t")
    with pytest.raises(E.Unresolved, match="^AMBIGUOUS"):
        e.resolve("team", "Canes or Hawks")
    assert e.link(("Canes or Hawks", "New Name"), "t") is None
    with pytest.raises(E.Unresolved):
        e.resolve("team", "New Name")


def test_players_by_name_team_and_provider_id():
    e = E.nfl_teams()
    base = {"last_season": 2026, "football_name": None, "last_name": None}
    E.nfl_players(e, [{**base, "gsis_id": "00-1", "display_name": "Josh Allen", "latest_team": "BUF", "espn_id": "77"},
                      {**base, "gsis_id": "00-2", "display_name": "Josh Allen", "latest_team": "JAX", "espn_id": "88"},
                      {**base, "gsis_id": "00-3", "display_name": "Chris Godwin", "latest_team": "TB"},
                      {**base, "gsis_id": "00-4", "display_name": "Chris Godwin", "latest_team": "TB", "last_season": 2001}], 2026)
    with pytest.raises(E.Unresolved, match="AMBIGUOUS"):
        e.resolve("player", "Josh Allen")
    assert e.resolve("player", "Josh Allen", team="NFL:team:JAX") == "NFL:player:00-2"
    assert e.resolve("player", "77", provider="espn") == "NFL:player:00-1"
    assert e.resolve("player", "Chris Godwin Jr.") == "NFL:player:00-3"


def test_event_matching_refuses_reversed_and_double_headers():
    e = cbb()
    a, b = "CBB:team:4", "CBB:team:3"
    ident = e.add_event(900, a, b, "2026-12-26T18:00:00Z", "t")
    assert e.resolve_event("UConn", "Illinois", "2026-12-26T18:30:00Z") == ident
    with pytest.raises(E.Unresolved, match="REVERSED"):
        e.resolve_event("Illinois", "UConn", "2026-12-26T18:00:00Z")
    assert e.resolve_event("Illinois", "UConn", "2026-12-26T18:00:00Z", neutral=True) == ident
    with pytest.raises(E.Unresolved, match="UNKNOWN_EVENT"):
        e.resolve_event("UConn", "Illinois", "2026-12-28T18:00:00Z")
    e.add_event(901, a, b, "2026-12-26T22:00:00Z", "t")
    with pytest.raises(E.Unresolved, match="AMBIGUOUS_EVENT"):
        e.resolve_event("UConn", "Illinois", "2026-12-26T18:00:00Z")


def test_market_id_is_shared_by_spellings_and_rungs():
    m = lambda *a, **k: E.market_id("CBB", "e1", *a, **k)
    assert m("SPREAD", "H1", line="-3.50") == m("ALT_SPREAD", "1H", line=-3.5)
    assert m("Pts + Reb + Ast", player="p", line=20.5) == m("PRA", player="p", line="20.5")
    assert m("ML") != m("ML", "1H")
    with pytest.raises(ValueError):
        m("TOTAL", line=140.25)
