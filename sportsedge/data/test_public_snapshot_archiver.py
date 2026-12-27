"""Offline tests for the public snapshot archiver. All payloads are SYNTHETIC fixtures, not provider data."""
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from urllib import error as urlerror

import pytest

from sportsedge.data import public_snapshot_archiver as A


def torvik_csv(n=360, dup=False, header="team,conf,adjoe,adjde,adjt,barthag,extra"):
    rows = [header] + [f"Team {i},C{i % 30},{110 + i % 20},{100 - i % 15},{68 + i % 5},0.{i % 9 + 1},x"
                       for i in range(n)]
    if dup:
        rows.append(rows[1])
    return ("\n".join(rows) + "\n").encode()


def hasla_xml(n=360):
    body = "".join(f'<mr rk="{i + 1}" t="Team {i}" c="C" oe="110.{i % 9}" de="99.1" ou="68" du="70"/>'
                   for i in range(n))
    return f"<root>{body}</root>".encode()


def nfelo_html(n=32):
    head = "<tr><th></th><th>Team</th><th>nfelo</th><th>QB Adj</th><th>Value</th><th>Wins</th></tr>"
    abbr = [chr(65 + i // 26) + chr(65 + i % 26) + "X" for i in range(n)]
    body = "".join(f"<tr><td>{i + 1}</td><td>Team{chr(97 + i % 26)}{i}{abbr[i]}{i % 10}-{9 - i % 10}</td>"
                   f"<td>{1600 - i}</td><td>+{i}</td><td>-1.{i % 9}</td><td>{i % 10}</td></tr>" for i in range(n))
    return f"<html><table><tr><td></td></tr></table><table>{head}{body}</table></html>".encode()


def dratings_html(final_too=True):
    up = ("<table><tr><th>Time</th><th>Teams</th><th>Win</th><th>Best ML</th><th>Points</th></tr>"
          "<tr><td>12/26/2026 09:30 PM</td><td>A (1-0)<br>B (0-1)</td><td>60.0%<br>40.0%</td>"
          "<td>-150</td><td>24.1<br>20.0</td></tr></table>")
    fin = ("<table><tr><th>Time</th><th>Teams</th><th>Win</th><th>Final Points</th></tr>"
           "<tr><td>x</td><td>C D</td><td>50.0% 50.0%</td><td>1 2</td></tr></table>")
    return f"<html>{up}{fin if final_too else ''}</html>".encode()


def savant_csv(n=60):
    rows = ['"last_name, first_name","player_id","year","pa","woba","est_woba"']
    rows += [f'"P, {i}",{1000 + i},2026,{500 + i},0.3{i % 9},0.31' for i in range(n)]
    return ("\n".join(rows) + "\n").encode()


# ---------------------------------------------------------------- parsers ---
def test_torvik_parses_and_fails_closed_on_schema_change_and_duplicates():
    assert len(A.parse_torvik(torvik_csv())) == 360
    with pytest.raises(A.SnapshotError, match="CSV_SCHEMA"):
        A.parse_torvik(torvik_csv(header="team,conf,adj_o,adjde,adjt,barthag,extra"))
    with pytest.raises(A.SnapshotError, match="DUPLICATE"):
        A.parse_torvik(torvik_csv(dup=True))
    with pytest.raises(A.SnapshotError, match="CENSUS"):
        A.parse_torvik(torvik_csv(n=100))
    with pytest.raises(A.SnapshotError, match="HTML_NOT_CSV"):
        A.parse_torvik(b"<html>blocked</html>")


def test_haslametrics_requires_every_attribute():
    assert A.parse_haslametrics(hasla_xml())[0]["pace"] == 69.0
    with pytest.raises(A.SnapshotError, match="XML_SCHEMA"):
        A.parse_haslametrics(hasla_xml().replace(b' du="70"', b"", 1))
    with pytest.raises(A.SnapshotError, match="INVALID_XML"):
        A.parse_haslametrics(b"<root><mr")


def test_nfelo_team_cell_split_and_census():
    rows = A.parse_nfelo(nfelo_html())
    assert len(rows) == 32 and rows[0]["abbrev"] == "AAX" and rows[0]["record"] == "0-9"
    with pytest.raises(A.SnapshotError, match="CENSUS"):
        A.parse_nfelo(nfelo_html(31))
    with pytest.raises(A.SnapshotError, match="NFELO_TABLE_NOT_UNIQUE"):
        A.parse_nfelo(nfelo_html().replace(b"QB Adj", b"QB"))


def test_dratings_reads_only_upcoming_table_and_checks_win_sum():
    rows = A.parse_dratings(dratings_html())
    assert rows == [{"time_as_published": "12/26/2026 09:30 PM", "teams_as_published": "A (1-0) B (0-1)",
                     "win_pct_first": 60.0, "win_pct_second": 40.0, "points_first": "24.1",
                     "points_second": "20.0"}]
    with pytest.raises(A.SnapshotError, match="WIN_PCT_SUM"):
        A.parse_dratings(dratings_html().replace(b"40.0%", b"10.0%"))
    with pytest.raises(A.SnapshotError, match="NOT_UNIQUE"):
        A.parse_dratings(dratings_html().replace(b"</html>", dratings_html(False)[6:]))


def test_savant_requires_columns_and_unique_players():
    assert len(A.parse_savant_expected(savant_csv())) == 60
    with pytest.raises(A.SnapshotError, match="CSV_SCHEMA"):
        A.parse_savant_expected(savant_csv().replace(b'"est_woba"', b'"xwoba"', 1))
    dup = savant_csv() + b'"P, 0",1000,2026,500,0.3,0.31\n'
    with pytest.raises(A.SnapshotError, match="DUPLICATE"):
        A.parse_savant_expected(dup)


def test_nws_points_rejects_other_host_and_hourly_rejects_duplicates():
    good = json.dumps({"properties": {"forecastHourly": "https://api.weather.gov/gridpoints/GRB/1,2/forecast/hourly"}})
    assert A.parse_nws_points(good.encode()).startswith("https://api.weather.gov/")
    bad = good.replace("api.weather.gov", "evil.example")
    with pytest.raises(A.SnapshotError, match="NWS_POINTS_SCHEMA"):
        A.parse_nws_points(bad.encode())
    p = {"startTime": "2026-12-27T12:00:00-06:00", "temperature": 20, "temperatureUnit": "F",
         "windSpeed": "10 to 15 mph", "windDirection": "NW", "probabilityOfPrecipitation": {"value": 30}}
    rows = A.parse_nws_hourly(json.dumps({"properties": {"periods": [p]}}).encode())
    assert rows[0]["valid_start_utc"] == "2026-12-27T18:00:00Z" and rows[0]["wind_mph_high"] == 15
    with pytest.raises(A.SnapshotError, match="DUPLICATE"):
        A.parse_nws_hourly(json.dumps({"properties": {"periods": [p, p]}}).encode())
    with pytest.raises(A.SnapshotError, match="DUPLICATE_JSON_KEY"):
        A.parse_nws_hourly(b'{"properties": {}, "properties": {}}')


# -------------------------------------------------------------- transport ---
class Resp:
    def __init__(self, url, body, status=200, final=None):
        self.status, self._body, self._final = status, body, final or url

    def geturl(self):
        return self._final

    def read(self, n=-1):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Opener:
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def open(self, req, timeout=None):
        url = req.full_url
        self.calls.append(url)
        hit = self.pages.get(url)
        if hit is None:
            raise urlerror.HTTPError(url, 404, "nf", {}, None)
        if isinstance(hit, int):
            raise urlerror.HTTPError(url, hit, "x", {}, None)
        return Resp(url, *hit) if isinstance(hit, tuple) else Resp(url, hit)


def clock():
    t = [datetime(2026, 12, 26, 1, 0, tzinfo=timezone.utc)]

    def tick():
        t[0] += timedelta(seconds=1)
        return t[0]
    return tick


SPEC = {"sport": "CBB", "url": "https://h.test/2027_team_results.csv", "ext": "csv",
        "parse": A.parse_torvik, "license": "X"}


def test_archive_writes_private_originals_and_matching_hashes(tmp_path):
    robots = b"User-agent: *\nDisallow: /db.php\nCrawl-delay: 3\n"
    op = Opener({"https://h.test/robots.txt": robots, SPEC["url"]: torvik_csv()})
    slept = []
    rec = A.archive("torvik_team_results", SPEC, tmp_path / "priv", opener=op, clock=clock(), sleep=slept.append)
    assert rec["state"] == "CAPTURED" and rec["row_count"] == 360 and slept == [3.0]
    assert op.calls == ["https://h.test/robots.txt", SPEC["url"]]
    folder = next((tmp_path / "priv" / "torvik_team_results").iterdir())
    raw = (folder / "page1.original.csv").read_bytes()
    assert rec["pages"][0]["sha256"] == "sha256:" + hashlib.sha256(raw).hexdigest()
    assert rec["robots"]["sha256"] == "sha256:" + hashlib.sha256(robots).hexdigest()
    assert oct(folder.stat().st_mode & 0o777) == "0o700"
    assert all(oct(f.stat().st_mode & 0o777) == "0o600" for f in folder.iterdir())
    assert json.loads((folder / "receipt.json").read_text()) == rec
    assert rec["pages"][0]["observed_utc"] > rec["request_started_utc"]


def test_robots_disallow_blocks_before_any_page_request(tmp_path):
    op = Opener({"https://h.test/robots.txt": b"User-agent: *\nDisallow: /\n"})
    rec = A.archive("x", SPEC, tmp_path, opener=op, clock=clock(), sleep=lambda s: None)
    assert rec["state"] == "BLOCKED_ROBOTS_DISALLOWED" and op.calls == ["https://h.test/robots.txt"]


def test_robots_unreadable_blocks_but_404_allows(tmp_path):
    op = Opener({"https://h.test/robots.txt": 503})
    assert A.archive("x", SPEC, tmp_path, opener=op, clock=clock())["state"] == "BLOCKED_ROBOTS_BLOCKED_ROBOTS_UNREADABLE"
    op = Opener({SPEC["url"]: torvik_csv()})
    assert A.archive("y", SPEC, tmp_path, opener=op, clock=clock())["state"] == "CAPTURED"


def test_redirect_non200_and_schema_change_fail_closed_but_keep_originals(tmp_path):
    op = Opener({SPEC["url"]: (b"x", 200, "https://other.test/x")})
    assert A.archive("a", SPEC, tmp_path, opener=op, clock=clock())["state"] == "BLOCKED_HTTP_REDIRECT"
    op = Opener({SPEC["url"]: 403})
    assert A.archive("b", SPEC, tmp_path, opener=op, clock=clock())["state"] == "BLOCKED_HTTP_403"
    op = Opener({SPEC["url"]: torvik_csv(header="team,conf,adjoe,adjde,tempo,barthag,extra")})
    rec = A.archive("c", SPEC, tmp_path, opener=op, clock=clock())
    assert rec["state"] == "BLOCKED_SCHEMA_CSV_SCHEMA" and "normalized_sha256" not in rec
    folder = next((tmp_path / "c").iterdir())
    assert (folder / "page1.original.csv").exists() and not (folder / "normalized.csv").exists()


def test_nws_two_step_stays_on_host(tmp_path):
    spec = A.nws_source("GB", 44.5013, -88.0622)
    hourly = "https://api.weather.gov/gridpoints/GRB/1,2/forecast/hourly"
    period = {"startTime": "2026-12-27T12:00:00-06:00", "temperature": 20, "temperatureUnit": "F",
              "windSpeed": "5 mph", "windDirection": "N", "probabilityOfPrecipitation": {"value": None}}
    op = Opener({spec["url"]: json.dumps({"properties": {"forecastHourly": hourly}}).encode(),
                 hourly: json.dumps({"properties": {"periods": [period]}}).encode()})
    rec = A.archive("nws_GB", spec, tmp_path, opener=op, clock=clock())
    assert rec["state"] == "CAPTURED" and len(rec["pages"]) == 2 and rec["row_count"] == 1
    with pytest.raises(A.SnapshotError):
        A.nws_source("GB", 10.0, -88.0)


def test_reparse_checks_original_hash_and_never_touches_receipt(tmp_path):
    spec = dict(SPEC, url=A.sources()["torvik_team_results"]["url"])
    op = Opener({spec["url"]: torvik_csv(header="team,conf,adjoe,adjde,tempo,barthag,extra")})
    A.archive("torvik_team_results", spec, tmp_path, opener=op, clock=clock())
    folder = next((tmp_path / "torvik_team_results").iterdir())
    before = (folder / "receipt.json").read_bytes()
    raw = folder / "page1.original.csv"
    os.chmod(raw, 0o600)
    raw.write_bytes(torvik_csv())  # tampered: bytes no longer match the receipt hash
    with pytest.raises(A.SnapshotError, match="HASH_MISMATCH"):
        A.reparse(folder)
    assert (folder / "receipt.json").read_bytes() == before


def test_reparse_write_is_create_only(tmp_path):
    spec = dict(SPEC, url=A.sources()["haslametrics_ratings"]["url"], parse=A.parse_haslametrics, ext="xml")
    op = Opener({spec["url"]: hasla_xml()})
    A.archive("haslametrics_ratings", spec, tmp_path, opener=op, clock=clock())
    folder = next((tmp_path / "haslametrics_ratings").iterdir())
    assert len(A.reparse(folder, write=True)) == 360
    assert json.loads((folder / "reparse.json").read_text())["original_state"] == "CAPTURED"
    with pytest.raises(FileExistsError):
        A.reparse(folder, write=True)


def test_public_repository_output_forbidden():
    with pytest.raises(A.SnapshotError, match="PUBLIC_REPOSITORY"):
        A.archive("x", SPEC, A.ROOT / "outputs" / "nope", opener=Opener({}), clock=clock())


def test_cli_dry_run_makes_no_request(capsys, tmp_path):
    assert A.main(["archive", "all", "--out", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert out.count("DRY_RUN") == sum(not v.get("manual_only") for v in A.sources().values()) and not any(tmp_path.iterdir())


def test_registry_hosts_are_the_allowed_free_hosts_only():
    hosts = {A.urlsplit(s["url"]).netloc for s in A.sources().values()}
    assert hosts == {"barttorvik.com", "haslametrics.com", "www.nfeloapp.com", "www.dratings.com",
                     "baseballsavant.mlb.com"}


import tempfile, unittest
from pathlib import Path


class ManualOnlyRuling(unittest.TestCase):
    """Owner ruling 2026-12-26: Torvik and Haslametrics are never fetched automatically."""

    def test_archive_refuses_before_any_request(self):
        reg = A.sources()
        for name in ("torvik_team_results", "haslametrics_ratings"):
            def opener_fail(*a, **k):
                raise AssertionError("no request may be made")
            with self.assertRaises(PermissionError):
                A.archive(name, reg[name], Path(tempfile.mkdtemp()), opener=type("O", (), {"open": opener_fail})())

    def test_cli_all_skips_and_direct_refuses(self):
        import contextlib, io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(A.main(["archive", "all", "--out", tempfile.mkdtemp()]), 0)
        self.assertNotIn("barttorvik", buf.getvalue())
        self.assertNotIn("haslametrics", buf.getvalue())
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(A.main(["archive", "torvik_team_results", "--out", tempfile.mkdtemp(), "--execute"]), 2)

    def test_every_other_repo_fetcher_refuses_too(self):
        import contextlib, importlib.util, io, urllib.request
        from unittest import mock
        from sportsedge.data import loaders
        spec = importlib.util.spec_from_file_location("pull_hasla", A.ROOT / "research/crosscheck/pull_haslametrics.py")
        pull = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pull)
        err = io.StringIO()
        with mock.patch.object(urllib.request, "urlopen", side_effect=AssertionError("no request may be made")) as u, \
                contextlib.redirect_stderr(err), mock.patch("sys.argv", ["x"]):
            with mock.patch.dict("sys.modules", {"pandas": mock.MagicMock()}):
                data, meta = loaders.barttorvik_teams(2027)
            self.assertEqual(pull.main(), 2)
        self.assertEqual(u.call_count, 0)
        self.assertIsNone(data)
        self.assertIn("MANUAL_ONLY_OWNER_RULING", meta["error"])
        self.assertIn("MANUAL_ONLY_OWNER_RULING", err.getvalue())

    def test_reparse_still_works_after_the_season_in_the_url_rolls_over(self):
        from datetime import date
        from unittest import mock
        out = Path(tempfile.mkdtemp())
        for name, body, parse in (("savant_expected_batter", savant_csv(), A.parse_savant_expected),
                                  ("torvik_team_results", torvik_csv(), A.parse_torvik)):
            url = A.sources(date(2026, 11, 10))[name]["url"]
            A.archive(name, dict(SPEC, url=url, parse=parse), out, opener=Opener({url: body}), clock=clock())
            folder = next((out / name).iterdir())
            real = A.sources
            with mock.patch.object(A, "sources", lambda today=None: real(today or date(2027, 11, 10))):
                self.assertGreater(len(A.reparse(folder)), 50, name)
