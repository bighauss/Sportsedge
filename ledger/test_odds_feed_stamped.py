"""Offline tests for the stamped board. All teams and prices here are invented."""
import copy, hashlib, io, json, os, stat, sys, urllib.error, urllib.parse
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import pytest

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
import odds_feed as F

KEY = "test-only-odds-key"


def _recent():
    """A provider time a minute ago, so the fixture stays inside the freshness window whenever the test runs."""
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(timespec="seconds").replace("+00:00", "Z")


def fixture():
    seen = _recent()
    def book(name):
        return {"key": name, "last_update": seen, "markets": [
            {"key": "h2h", "last_update": seen, "outcomes": [
                {"name": "Example Home Hawks", "price": -120}, {"name": "Example Away Owls", "price": 100}]},
            {"key": "spreads", "last_update": seen, "outcomes": [
                {"name": "Example Home Hawks", "price": -110, "point": -3.5},
                {"name": "Example Away Owls", "price": -110, "point": 3.5}]},
            {"key": "totals", "last_update": seen, "outcomes": [
                {"name": "Over", "price": -105, "point": 140.5}, {"name": "Under", "price": -115, "point": 140.5}]}]}
    return [{"id": "abc123", "sport_key": "basketball_ncaab", "commence_time": "2099-01-02T00:00:00Z",
             "home_team": "Example Home Hawks", "away_team": "Example Away Owls",
             "bookmakers": [book(b) for b in ("draftkings", "fanduel", "betmgm", "bovada")]}]


class Response(io.BytesIO):
    def __init__(self, body, headers):
        super().__init__(body)
        self.headers = headers


class HTTP:
    def __init__(self):
        self.doc = fixture()
        self.body = None
        self.calls = []
        self.before = {"x-requests-remaining": "438", "x-requests-used": "62", "x-requests-last": "0"}
        self.after = {"x-requests-remaining": "435", "x-requests-used": "65", "x-requests-last": "3"}
        self.error = None

    def __call__(self, req, timeout=None):
        self.calls.append(req)
        if self.error:
            raise self.error
        if urllib.parse.urlsplit(req.full_url).path == "/v4/sports/":
            return Response(b"[]", self.before)
        body = self.body if self.body is not None else json.dumps(self.doc).encode()
        return Response(body, self.after)


@pytest.fixture
def http(monkeypatch):
    h = HTTP()

    class Opener:
        def open(self, req, timeout=None):
            return h(req, timeout=timeout)

    def build(*handlers):
        assert any(isinstance(x, F._NoRedirect) for x in handlers)
        return Opener()

    def blocked(*a, **k):
        raise AssertionError("real network or unexpected HTTP call")

    monkeypatch.setattr(F.urllib.request, "build_opener", build)
    monkeypatch.setattr(F.urllib.request, "urlopen", blocked)
    monkeypatch.setattr("socket.socket.connect", blocked)
    monkeypatch.setenv("ODDS_API_KEY", KEY)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    return h


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    old = sys.argv
    try:
        sys.argv = ["odds_feed.py", *map(str, argv)]
        with redirect_stdout(out), redirect_stderr(err):
            code = F.cli()
    finally:
        sys.argv = old
    return code, out.getvalue(), err.getvalue()


def pull(folder):
    return F.fetch("CBB", folder, owner_request="run it")


def test_cli_pull_writes_a_private_stamped_board(http, tmp_path):
    folder = tmp_path / "private"
    code, out, err = run_cli(["--fetch", "CBB", folder, "--owner-says", "run it"])
    assert code == 0, err
    receipt = json.loads(out)
    path = Path(receipt["board"])
    b = F.verify_board(path)
    raw = (folder / b["raw_file"]).read_bytes()
    assert raw == json.dumps(http.doc).encode()
    assert b["source"] == "TheOddsAPI" and b["plan"] == "free"
    assert (b["mode"], b["units"], b["auto_wagers"], b["private"]) == ("PAPER", 0, False, True)
    assert b["captured_utc"].endswith("Z") and b["requested_utc"] <= b["captured_utc"]
    assert b["raw_sha256"] == hashlib.sha256(raw).hexdigest()
    assert b["request"] == {"method": "GET", "url": "https://api.the-odds-api.com/v4/sports/basketball_ncaab/odds",
                            "params": {"bookmakers": ",".join(F.BOOKS), "markets": "h2h,spreads,totals",
                                       "oddsFormat": "american", "dateFormat": "iso"}}
    assert b["credits_used"] == 3 and b["quota_after"]["remaining"] == 435
    assert b["row_count"] == len(b["rows"]) == 24
    assert {r["book"] for r in b["rows"]} == {"draftkings", "fanduel", "betmgm", "bovada"}
    for r in b["rows"]:
        assert r["book"] and r["observed_utc"].endswith("Z")
        assert r["captured_utc"] == b["captured_utc"]
        assert r["payload_sha256"] == b["raw_sha256"]
        assert (r["mode"], r["units"], r["source"]) == ("PAPER", 0, "TheOddsAPI")
        assert r["home_team"] == "Example Home Hawks" and r["away_team"] == "Example Away Owls"
        assert r["timing"] == "PREGAME"
    fixture_seen = {m["last_update"] for bk in http.doc[0]["bookmakers"] for m in bk["markets"]}
    assert len(fixture_seen) == 1
    assert {r["observed_utc"] for r in b["rows"]} == {t.replace("Z", ".000000Z") for t in fixture_seen}
    assert all(r["evaluated_utc"] == b["captured_utc"] for r in b["rows"])
    assert b["left_out"] == [] and b["price_of_record"] == "draftkings"
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    for p in folder.iterdir():
        assert stat.S_IMODE(p.stat().st_mode) == 0o600
        assert KEY not in p.read_text()
    assert KEY not in out and "Example Home" not in out and '"price"' not in out
    assert len(http.calls) == 2
    for req in http.calls:
        assert req.get_method() == "GET"
        assert req.full_url.startswith("https://api.the-odds-api.com/v4/sports/")
        assert KEY not in req.full_url and req.get_header("X-api-key") == KEY

    code, verified, err = run_cli([path])
    assert code == 0 and json.loads(verified) == receipt
    assert len(http.calls) == 2


@pytest.mark.parametrize("approval", [None, "", "yes", "Run it"])
def test_no_request_without_owner_run_it(http, tmp_path, approval):
    with pytest.raises(PermissionError, match="OWNER_RUN_IT_REQUIRED"):
        F.fetch("CBB", tmp_path / "p", owner_request=approval)
    assert run_cli(["--fetch", "CBB", tmp_path / "p"])[0] == 1
    assert http.calls == [] and not (tmp_path / "p").exists()


def test_requires_local_key_and_refuses_actions(http, tmp_path, monkeypatch):
    monkeypatch.delenv("ODDS_API_KEY")
    with pytest.raises(ValueError, match="BLOCK_NO_KEY"):
        pull(tmp_path / "p")
    monkeypatch.setenv("ODDS_API_KEY", KEY)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    with pytest.raises(PermissionError, match="LOCAL_PULLS_ONLY"):
        pull(tmp_path / "p")
    assert http.calls == []


@pytest.mark.parametrize("before", [
    {"x-requests-remaining": "102", "x-requests-used": "10"},
    {"x-requests-remaining": "400", "x-requests-used": "398"},
    {"x-requests-used": "10"},
    {"x-requests-remaining": "unknown", "x-requests-used": "10"},
])
def test_budget_stops_before_paid_call(http, tmp_path, before):
    http.before = before
    with pytest.raises(F.QuotaStop):
        pull(tmp_path / "p")
    assert len(http.calls) == 1
    assert list((tmp_path / "p").iterdir()) == []


def test_exact_budget_boundary_is_allowed(http, tmp_path):
    http.before = {"x-requests-remaining": "103", "x-requests-used": "397"}
    http.after = {"x-requests-remaining": "100", "x-requests-used": "400", "x-requests-last": "3"}
    raw, left = pull(tmp_path / "p")
    assert left == 100 and F.verify_board(F.board_path(raw))["row_count"] == 24


@pytest.mark.parametrize("after", [
    {"x-requests-remaining": "429", "x-requests-used": "71", "x-requests-last": "9"},
    {"x-requests-remaining": "435", "x-requests-used": "65"},
    {"x-requests-last": "3"},
    {"x-requests-remaining": "99", "x-requests-used": "401", "x-requests-last": "3"},
])
def test_bad_final_quota_keeps_raw_but_writes_no_board(http, tmp_path, after):
    http.after = after
    with pytest.raises(F.QuotaStop):
        pull(tmp_path / "p")
    files = list((tmp_path / "p").iterdir())
    assert len(files) == 1 and not files[0].name.endswith(".board.json")


@pytest.mark.parametrize("path,params", [
    ("/historical/sports/basketball_ncaab/odds", {"bookmakers": "draftkings", "markets": "h2h", "oddsFormat": "american", "dateFormat": "iso"}),
    ("/sports/basketball_ncaab/scores", None),
    ("https://example.com/", None),
    ("/sports/basketball_ncaab/odds", {"date": "2026-12-01", "apiKey": "x"}),
    ("/sports/basketball_ncaab/events/../odds", None),
])
def test_transport_refuses_other_endpoints(http, path, params):
    with pytest.raises(ValueError):
        F.guarded_http_get(path, params, KEY)
    assert http.calls == []


def test_redirects_are_refused():
    with pytest.raises(ValueError, match="REDIRECT_REFUSED"):
        F._NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://example.com/")


def test_single_game_uses_current_event_endpoint(http, tmp_path):
    http.doc = http.doc[0]
    http.after = {"x-requests-remaining": "431", "x-requests-used": "69", "x-requests-last": "7"}    # 7 markets: no alternates
    raw, _ = F.fetch("CBB", tmp_path / "p", "abc123", owner_request="run it")
    b = F.verify_board(F.board_path(raw))
    assert b["request"]["url"].endswith("/v4/sports/basketball_ncaab/events/abc123/odds")
    assert b["row_count"] == 24
    with pytest.raises(ValueError, match="RESPONSE_NOT_REQUESTED_GAME"):
        F.fetch("CBB", tmp_path / "q", "def456", owner_request="run it")
    assert not list((tmp_path / "q").glob("*.board.json"))


def test_missing_stamps_are_reported_and_not_invented(http, tmp_path):
    ms = http.doc[0]["bookmakers"][0]["markets"]
    ms[0].pop("last_update")
    ms[1]["last_update"] = "2026-12-30T12:01:00"       # no time zone
    ms[2]["outcomes"][0]["price"] = None
    http.doc[0]["bookmakers"][1]["key"] = ""
    raw, _ = pull(tmp_path / "p")
    b = F.verify_board(F.board_path(raw))
    assert b["row_count"] == 12
    assert [x["reason"] for x in b["left_out"]] == ["NO_TIME_SEEN", "NO_TIME_SEEN", "AMERICAN_PRICE_INVALID", "NO_BOOK"]


def test_started_games_are_marked_not_pregame(http, tmp_path):
    http.doc[0]["commence_time"] = "2026-12-30T12:01:30Z"
    raw, _ = pull(tmp_path / "p")
    b = F.verify_board(F.board_path(raw))
    assert {r["timing"] for r in b["rows"]} == {"NOT_PREGAME"}


def test_repeated_pulls_never_overwrite(http, tmp_path):
    folder = tmp_path / "p"
    first, _ = pull(folder)
    original = {p.name: p.read_bytes() for p in folder.iterdir()}
    second, _ = pull(folder)
    assert first != second and len(list(folder.iterdir())) == 4
    for name, body in original.items():
        assert (folder / name).read_bytes() == body


@pytest.mark.parametrize("target", ["board", "raw", "rows"])
def test_tampering_is_detected(http, tmp_path, target):
    raw, _ = pull(tmp_path / "p")
    path = F.board_path(raw)
    if target == "raw":
        raw.write_bytes(raw.read_bytes() + b" ")
    else:
        b = json.loads(path.read_text())
        b["rows"][0]["price"] = -999
        if target == "rows":
            b.pop("board_sha256")
            b["board_sha256"] = F._sha(F._canonical(b))
        path.write_text(json.dumps(b))
    with pytest.raises(ValueError, match="MISMATCH"):
        F.verify_board(path)


@pytest.mark.parametrize("body", [b"not json", b'{"message":"x"}', b"[NaN]", b'[{"id":"a","id":"b"}]'])
def test_invalid_response_writes_no_board(http, tmp_path, body):
    http.body = body
    with pytest.raises(ValueError):
        pull(tmp_path / "p")
    assert not list((tmp_path / "p").glob("*.board.json"))


def test_secret_echo_and_http_errors_do_not_leak(http, tmp_path):
    http.body = json.dumps([{"leak": KEY}]).encode()
    code, out, err = run_cli(["--fetch", "CBB", tmp_path / "p", "--owner-says", "run it"])
    assert code == 1 and "SECRET_ECHO" in err and KEY not in out + err
    assert list((tmp_path / "p").iterdir()) == []
    http.calls.clear()
    http.error = urllib.error.HTTPError("https://api.the-odds-api.com/", 429, KEY, {}, None)
    code, out, err = run_cli(["--fetch", "CBB", tmp_path / "p", "--owner-says", "run it"])
    assert code == 1 and err.strip() == "HTTP_ERROR 429"
    assert len(http.calls) == 1


def test_other_git_checkouts_are_refused(http, tmp_path):
    (tmp_path / "other" / ".git").mkdir(parents=True)
    with pytest.raises(ValueError, match="OUTSIDE_PUBLIC_REPO"):
        pull(tmp_path / "other" / "archive")
    assert http.calls == []


def test_empty_provider_board_stays_empty(http, tmp_path):
    http.doc = []
    http.after = copy.deepcopy(http.before)
    raw, _ = pull(tmp_path / "p")
    b = F.verify_board(F.board_path(raw))
    assert b["rows"] == [] and b["credits_used"] == 0
