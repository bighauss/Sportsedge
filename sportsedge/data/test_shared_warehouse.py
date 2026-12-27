"""Synthetic bytes only; no network."""
from datetime import datetime, timezone
import io

import pytest

from sportsedge.data import warehouse as DW

CSV1 = b"game_id,home\n2026_01_A_B,B\n2026_01_C_D,D\n"
CSV2 = CSV1 + b"2026_02_A_D,D\n"
S = "0" * 64


def test_registry_is_free_attributed_and_covers_four_sports():
    assert {s.sport for s in DW.SOURCES.values()} == {"NFL", "CBB", "CFB", "MLB"}
    for s in DW.SOURCES.values():
        assert s.base.startswith("https://github.com/") and s.licence.startswith("CC BY") and s.attribution
    assert DW.SOURCES["cbb_schedule"].url(2027).endswith("espn_mens_college_basketball_schedules/mbb_schedule_2027.parquet")
    with pytest.raises(DW.Reject):
        DW.SOURCES["cbb_schedule"].url()
    with pytest.raises(DW.Reject):
        DW.SOURCES["nfl_schedules"].url(2026)


def test_as_of_never_returns_a_later_capture(tmp_path):
    r = DW.store(tmp_path, "nfl_schedules", CSV1, "2026-12-01T00:00:00Z")
    assert r["licence"] == "CC BY 4.0" and (tmp_path / "provenance.jsonl").read_text().count("\n") == 1
    DW.store(tmp_path, "nfl_schedules", CSV2, "2026-12-08T00:00:00Z")
    assert DW.as_of(tmp_path, "nfl_schedules", "2026-12-08T00:00:00Z")[1] == CSV1     # strictly before
    assert DW.as_of(tmp_path, "nfl_schedules", "2026-12-08T00:00:01Z")[1] == CSV2
    with pytest.raises(DW.Reject, match="NO_CAPTURE_BEFORE_CUTOFF"):
        DW.as_of(tmp_path, "nfl_schedules", "2026-11-01T00:00:00Z")
    (tmp_path / r["file"]).write_bytes(b"tampered")
    with pytest.raises(DW.Reject, match="HASH_MISMATCH"):
        DW.as_of(tmp_path, "nfl_schedules", "2026-12-02T00:00:00Z")
    with pytest.raises(DW.Reject, match="NOT_REGISTERED"):
        DW.store(tmp_path, "paid_feed", CSV1, "2026-12-01T00:00:00Z")


def test_fetch_requests_only_the_registry_url(tmp_path):
    seen = []

    def opener(req, timeout):
        seen.append(req.full_url)
        return io.BytesIO(CSV1)
    DW.fetch(tmp_path, "nfl_schedules", opener=opener, now=datetime(2026, 12, 1, tzinfo=timezone.utc))
    assert seen == [DW.NFLVERSE + "schedules/games.csv"]


def test_check_reports_duplicates_columns_and_age():
    pd = pytest.importorskip("pandas")
    f = DW.read_table(CSV1, "x.csv")
    t = dict(observed_utc="2026-12-01T00:00:00Z")
    assert DW.check(f, "nfl_schedules", now_utc="2026-12-01T05:00:00Z", **t)["freshness"] == "FRESH"
    assert DW.check(f, "nfl_schedules", now_utc="2026-12-09T05:00:00Z", **t)["freshness"] == "STALE"
    assert not DW.check(pd.concat([f, f]), "nfl_schedules")["ok"]
    assert DW.check(f.drop(columns="game_id"), "nfl_schedules")["missing_columns"] == ["game_id"]
    with pytest.raises(DW.Reject):
        DW.check(f, "nfl_schedules", now_utc="2026-11-01T00:00:00Z", **t)


def feat(value, when, basis=DW.CAPTURED, name="off_epa", **kw):
    return DW.Feature("NFL", "NFL:team:KC", name, value, when, basis, S, "v1", **kw)


def test_feature_store_is_point_in_time_and_append_only(tmp_path):
    p = tmp_path / "f.jsonl"
    s = DW.Features(p)
    assert s.add([feat(.1, "2026-12-01T00:00:00Z"), feat(.2, "2026-12-08T00:00:00Z")]) == 2
    assert s.add([feat(.1, "2026-12-01T00:00:00Z")]) == 0
    s = DW.Features(p)
    assert s.get("NFL", "NFL:team:KC", "off_epa", "2026-12-08T00:00:00Z").value == .1
    with pytest.raises(DW.Reject, match="ONLY_LATER_VALUES"):
        s.get("NFL", "NFL:team:KC", "off_epa", "2026-12-01T00:00:00Z")
    with pytest.raises(DW.Reject, match="CONFLICT"):
        s.add([feat(9, "2026-12-09T00:00:00Z"), feat(.3, "2026-12-08T00:00:00Z")])
    assert s.get("NFL", "NFL:team:KC", "off_epa", "2026-12-20T00:00:00Z").value == .2   # nothing from the bad batch
    for bad in (feat(float("nan"), "2026-12-10T00:00:00Z"), feat(.1, "2026-12-10T00:00:00"), feat(.1, "2026-12-10T00:00:00Z", "GUESS")):
        with pytest.raises((DW.Reject, ValueError)):
            s.add([bad])


def test_reconstructed_history_needs_an_explicit_opt_in(tmp_path):
    s = DW.Features(tmp_path / "f.jsonl")
    s.add([feat(.4, "2024-10-01T00:00:00Z", DW.RECONSTRUCTED)])
    q = [("NFL:team:KC", "off_epa")]
    with pytest.raises(DW.Reject, match="ONLY_RECONSTRUCTED"):
        s.vector("NFL", q, "2024-10-08T00:00:00Z")
    v = s.vector("NFL", q, "2024-10-08T00:00:00Z", allow_reconstructed=True)
    assert v["basis"] == ["RECONSTRUCTED"] and len(v["inputs_sha256"]) == 64
