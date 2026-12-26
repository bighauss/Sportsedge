"""Tests for frozen_inputs.py (synthetic files only; no provider data). PAPER / 0u."""
import json, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import frozen_inputs as FI  # noqa: E402

D = "2026-12-19"


def ev(eid, home, away, day="2026-12-19T17:00Z", final=False):
    st = {"state": "post", "completed": True} if final else {"state": "pre", "completed": False}
    return {"id": eid, "date": day, "competitions": [{"status": {"type": st}, "competitors": [
        {"homeAway": "home", "team": {"id": home}}, {"homeAway": "away", "team": {"id": away}}]}]}


def setup(tmp, pre_tip=True, fetched="2026-12-19T10:25:00+00:00"):
    repo = tmp / "repo"; repo.mkdir()
    run = lambda *c: subprocess.run(["git", "-C", str(repo), *c], check=True, capture_output=True)
    run("init", "-q"); run("config", "user.email", "t@t"); run("config", "user.name", "t")
    csv = tmp / "t.csv"; csv.write_bytes(b"team,adjoe\nA,110\n")
    slate = tmp / "s.json"; slate.write_text(json.dumps({"events": [ev("1", "10", "20"), ev("2", "30", "40")]}))
    rec = dict(url="u", fetched_utc=fetched, sha256=FI.sha(csv.read_bytes()), bytes=csv.stat().st_size,
               slate_date_ct=D, first_tip_utc="2026-12-19T17:00Z", n_slate_games=2, pre_tip=pre_tip)
    r = tmp / "r.json"; r.write_text(json.dumps(rec, indent=1) + "\n")
    (repo / "receipts").mkdir(); (repo / "receipts" / "r.json").write_bytes(r.read_bytes())
    (repo / "receipts" / "m.json").write_text(json.dumps(FI.manifest(D, csv, slate, r)))
    run("add", "-A"); run("commit", "-qm", "x")
    commit = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    argv = ["verify-snapshot", "--date", D, "--csv", str(csv), "--slate", str(slate), "--receipt", str(r),
            "--repo-dir", str(repo), "--commit", commit, "--receipt-path", "receipts/r.json",
            "--manifest-path", "receipts/m.json", "--repo", "o/n", "--branch", "b"]
    gh = lambda repo_, br: [{"after": commit, "ref": "refs/heads/b", "timestamp": "2026-12-19T10:26:00Z"}]
    return argv, gh, csv, slate, r


def test_clean_snapshot_verifies(tmp_path):
    argv, gh, *_ = setup(tmp_path)
    assert FI.main(argv, gh) == 0


def test_tampered_csv_fails(tmp_path):
    argv, gh, csv, _, _ = setup(tmp_path)
    csv.write_bytes(b"team,adjoe\nA,111\n")
    assert FI.main(argv, gh) == 1


def test_receipt_edited_after_commit_fails(tmp_path):
    argv, gh, _, _, r = setup(tmp_path)
    j = json.loads(r.read_text()); j["fetched_utc"] = "2026-12-19T09:00:00+00:00"; r.write_text(json.dumps(j))
    a = FI.argparse.Namespace(**{k.lstrip("-").replace("-", "_"): v for k, v in zip(argv[1::2], argv[2::2])})
    out = FI.verify_snapshot(a, gh)
    assert "RECEIPT_DIFFERS_FROM_COMMITTED_COPY" in out["fails"]


def test_post_tip_snapshot_fails(tmp_path):
    argv, gh, *_ = setup(tmp_path, pre_tip=False, fetched="2026-12-19T18:00:00+00:00")
    assert FI.main(argv, gh) == 1


def test_tampered_slate_fails_and_late_push_is_reported(tmp_path):
    argv, gh, _, slate, _ = setup(tmp_path)
    slate.write_text(json.dumps({"events": [ev("1", "10", "20"), ev("9", "30", "40")]}))
    a = FI.argparse.Namespace(**{k.lstrip("-").replace("-", "_"): v for k, v in zip(argv[1::2], argv[2::2])})
    late = lambda r_, b_: [{"after": a.commit, "ref": "refs/heads/b", "timestamp": "2026-12-19T18:00:00Z"}]
    out = FI.verify_snapshot(a, late)
    assert "ESPN_SLATE_HASH_MISMATCH" in out["fails"] and "RECEIPT_PUSHED_AFTER_FIRST_TIP" in out["notes"]


def test_fixture_identity(tmp_path):
    s = tmp_path / "s.json"; f = tmp_path / "f.json"
    s.write_text(json.dumps({"events": [ev("1", "10", "20"), ev("2", "30", "40"), ev("3", "50", "60")]}))
    f.write_text(json.dumps({"events": [ev("1", "10", "20", final=True), ev("2", "40", "30", final=True),
                                        ev("4", "70", "80", final=True)]}))
    out = FI.verify_fixtures(s, f)
    assert out["status"] == "VERIFIED" and out["swapped_event_ids"] == ["2"]
    assert out["census"] == {"MATCHED": 1, "HOME_AWAY_SWAPPED": 1, "MISSING_IN_FINAL": 1}
    assert out["finals_not_in_slate"] == 1
    f.write_text(json.dumps({"events": [ev("1", "10", "21", final=True), ev("3", "50", "60", "2026-12-20T01:00Z")]}))
    out = FI.verify_fixtures(s, f)
    assert out["status"] == "FAIL" and out["changed_event_ids"] == ["1", "3"]


def test_torvik_aggregate_has_no_prices(tmp_path):
    rows = [dict(espn_id="1", home="a", away="b", line=140.5, over=-110, under=-110, actual=150, y=1,
                 proj_A=141, p_A=0.6, proj_B=142, p_B=0.5, p_M=0.5)]
    p = tmp_path / "g.json"
    p.write_text(json.dumps(dict(status="S", slate_date_ct=D, receipt={"sha256": "r"}, morning_sha256="m",
                                 espn_sha256="e", n_graded=1, excluded={}, rows=rows)))
    out = FI.torvik_aggregate(p, "n")
    assert out["brier"] == {"arm_A": 0.16, "arm_B": 0.25, "market_M": 0.25}
    assert not {"rows", "over", "under", "line"} & set(out) and "-110" not in json.dumps(out)


def _neutral(e, flag=True):
    e["competitions"][0]["neutralSite"] = flag
    for x, pts in zip(e["competitions"][0]["competitors"], ("70", "60")):
        x["score"] = pts
    return e


def test_reorient_finals_only_neutral_swaps(tmp_path):
    s = tmp_path / "s.json"; f = tmp_path / "f.json"; o = tmp_path / "o.json"
    s.write_text(json.dumps({"events": [_neutral(ev("1", "10", "20")), _neutral(ev("2", "30", "40"), False),
                                        _neutral(ev("3", "50", "60"))]}))
    f.write_text(json.dumps({"events": [_neutral(ev("1", "20", "10", final=True)),
                                        _neutral(ev("2", "40", "30", final=True), False),
                                        _neutral(ev("3", "50", "60", final=True))]}))
    doc, out = FI.reorient_finals(s, f)
    assert out["reoriented_event_ids"] == ["1"] and out["swapped_not_neutral_left_as_is"] == ["2"]
    c = {x["homeAway"]: x for x in doc["events"][0]["competitions"][0]["competitors"]}
    assert (c["home"]["team"]["id"], c["home"]["score"]) == ("10", "60")   # team 10 keeps its own score
    assert (c["away"]["team"]["id"], c["away"]["score"]) == ("20", "70")
    o.write_text(json.dumps(doc))
    assert FI.verify_fixtures(s, o)["census"] == {"MATCHED": 2, "HOME_AWAY_SWAPPED": 1}
