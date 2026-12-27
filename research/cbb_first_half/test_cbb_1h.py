"""Synthetic end-to-end check of the CBB 1H grader (no live provider data). TORVIK_FORWARD_DIR may name the
real Torvik forward module (research/torvik_pace_forward, branch claude/torvik-pace-forward-20261205)."""
import csv, io, json, os, subprocess, sys, tempfile
from pathlib import Path
import pytest

HERE = Path(__file__).resolve().parent
FDIR = os.environ.get("TORVIK_FORWARD_DIR", "")
_STUB = None
if not (Path(FDIR) / "forward.py").is_file():
    # The real module lives on another branch, so these tests never ran in CI. They use only its name join.
    _STUB = tempfile.TemporaryDirectory()
    FDIR = _STUB.name
    (Path(FDIR) / "forward.py").write_text("def norm(x):\n    return ''.join(c for c in x.lower() if c.isalnum())\n")


def team(loc, score, h1):
    return {"team": {"location": loc, "shortDisplayName": loc, "displayName": loc}, "score": str(score),
            "linescores": [{"value": h1}, {"value": score - h1}]}


def run(tmp, rows, h1h, h1a, receipt=None, d="20990101", dates=None, events=None):
    cap = tmp / "receipts" / "files" / "x"; cap.mkdir(parents=True)
    with open(cap / f"cbb_lines_{d}_morning.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["player", "team", "game", "market", "line", "over_price", "under_price", "capture_time_ct"])
        w.writerows(rows)
    (tmp / "espn").mkdir()
    ev = {"id": "1", "competitions": [{"status": {"type": {"state": "post", "completed": True}},
          "competitors": [dict(team("Alpha", 80, h1h), homeAway="home"), dict(team("Beta", 70, h1a), homeAway="away")]}]}
    ev = events if events is not None else [ev]
    (tmp / "espn" / f"cbb_{d[:4]}-{d[4:6]}-{d[6:]}_final.json").write_text(json.dumps({"events": ev}))
    fit = tmp / "fit.json"; fit.write_text(json.dumps({"s_m": 0.5, "s_t": 0.5, "train": {"sd_m1": 10, "sd_t1": 10, "sd_tt1": 7}}))
    args = [sys.executable, "-I", str(HERE / "cbb_1h.py"), str(fit), str(tmp), FDIR, str(tmp / "o.json"), dates or d]
    if receipt is not None:
        (tmp / "log").write_text(receipt); args.append(str(tmp / "log"))
    subprocess.run(args, check=True, capture_output=True)
    return json.loads((tmp / "o.json").read_text())


MAIN = [["", "Alpha", "Beta @ Alpha", "Spread", "-10", "-110", "-110", "09:00 AM"],
        ["", "", "Beta @ Alpha", "Total", "150", "-110", "-110", "09:00 AM"]]


def test_spread_sign_and_total(tmp_path):
    rows = MAIN + [["", "Alpha", "Beta @ Alpha", "1H Spread", "-4.5", "-110", "-110", "09:00 AM"],
                   ["", "", "Beta @ Alpha", "1H Total", "70.5", "-110", "-110", "09:00 AM"]]
    o = run(tmp_path, rows, 40, 33)        # Alpha leads 1H by 7: covers -4.5; 1H total 73 > 70.5
    assert o["census"]["GRADED"] == 2
    assert o["by_market"]["1H Spread"]["ll_model"] < o["by_market"]["1H Spread"]["ll_market"]  # model p(cover) > 0.5
    assert o["status"] == "EXPLORATORY_NOT_COUNTED_PAPER_0U"   # no receipt log: never counted


def test_receipt_filter(tmp_path):
    rows = MAIN + [["", "", "Beta @ Alpha", "1H Total", "70.5", "-110", "-110", "09:00 AM"]]
    o = run(tmp_path, rows, 40, 33, receipt="cbb_lines_20990101_morning.csv\t1\tPOSTED_NOT_BEFORE_CUTOFF\n")
    assert o["census"] == {"NO_COMMENT_RECEIPT_BEFORE_CUTOFF": 1} and o["status"] == "FORWARD_SHADOW_PAPER_0U"


def test_blank_team_spread_is_home_line(tmp_path):
    """A2: DK captures on some days leave `team` blank on Spread/1H Spread; the line is the HOME line."""
    rows = [["", "", "Beta @ Alpha", "Spread", "-10", "-110", "-110", "09:00 AM"],
            ["", "", "Beta @ Alpha", "Total", "150", "-110", "-110", "09:00 AM"],
            ["", "", "Beta @ Alpha", "1H Spread", "-4.5", "-110", "-110", "09:00 AM"]]
    o = run(tmp_path, rows, 40, 33)
    assert o["census"].get("NO_FG_ANCHOR", 0) == 0 and o["census"]["GRADED"] == 1
    assert o["by_market"]["1H Spread"]["ll_model"] < o["by_market"]["1H Spread"]["ll_market"]  # home -4.5 cover favoured


def test_two_captures_with_one_name_are_held_not_first_wins(tmp_path):
    """Rocky's Dec 26 audit: glob()[0] picked whichever copy the filesystem listed first."""
    other = tmp_path / "receipts" / "files" / "y"; other.mkdir(parents=True)
    with open(other / "cbb_lines_20990101_morning.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["player", "team", "game", "market", "line", "over_price", "under_price", "capture_time_ct"])
        w.writerows([["", "Alpha", "Beta @ Alpha", "Spread", "-3", "-110", "-110", "09:00 AM"]])
    o = run(tmp_path, MAIN + [["", "", "Beta @ Alpha", "1H Total", "70.5", "-110", "-110", "09:00 AM"]], 40, 33)
    assert o["census"] == {"AMBIGUOUS_MORNING_CAPTURE": 1}


def test_conflicting_full_game_anchor_is_held(tmp_path):
    rows = MAIN + [["", "Alpha", "Beta @ Alpha", "Spread", "-7", "-110", "-110", "09:05 AM"],
                   ["", "", "Beta @ Alpha", "1H Total", "70.5", "-110", "-110", "09:00 AM"]]
    o = run(tmp_path, rows, 40, 33)
    assert o["census"].get("GRADED", 0) == 0 and o["census"]["CONFLICTING_FG_ANCHOR"] == 1


def test_identical_duplicate_anchor_still_grades(tmp_path):
    rows = MAIN + [MAIN[1], ["", "", "Beta @ Alpha", "1H Total", "70.5", "-110", "-110", "09:00 AM"]]
    o = run(tmp_path, rows, 40, 33)
    assert o["census"]["GRADED"] == 1 and "CONFLICTING_FG_ANCHOR" not in o["census"]


def ml_games(home_spread, n=5):
    """n synthetic games with a blank-team (home) Spread and a home-favourite Moneyline (-260/+210)."""
    return [r for i in range(n) for r in (["", "", f"Away{i} @ Home{i}", "Spread", str(home_spread), "-110", "-110", "09:00 AM"],
                                          ["", "", f"Away{i} @ Home{i}", "Moneyline", "", "-260", "+210", "09:00 AM"])]


ALPHA_1H = MAIN + [["", "", "Beta @ Alpha", "Moneyline", "", "-500", "+380", "09:00 AM"],
                   ["", "", "Beta @ Alpha", "1H Total", "70.5", "-110", "-110", "09:00 AM"]]


def test_flipped_spread_sign_capture_is_refused_not_priced(tmp_path):
    """Spread signed against the Moneyline favourite in >= 5 games: the whole capture is held, never priced."""
    o = run(tmp_path, ALPHA_1H + ml_games(+6.5), 40, 33)
    assert o["census"] == {"SPREAD_SIGN_CONVENTION_MISMATCH": 1}


def test_convention_capture_still_grades_under_guard(tmp_path):
    o = run(tmp_path, ALPHA_1H + ml_games(-6.5), 40, 33)
    assert o["census"] == {"GRADED": 1}


def test_unreadable_sign_capture_is_held(tmp_path):
    """>= 5 Spread games with no two-priced Moneyline to check: refused as SPREAD_SIGN_UNCHECKED."""
    rows = MAIN + [["", "", "Beta @ Alpha", "1H Total", "70.5", "-110", "-110", "09:00 AM"]]
    rows += [r for r in ml_games(-6.5) if r[3] == "Spread"]
    assert run(tmp_path, rows, 40, 33)["census"] == {"SPREAD_SIGN_UNCHECKED": 1}


def test_sign_guard_is_prospective_only(tmp_path):
    """A4 is prospective: slates before GUARD_FROM keep their original (unguarded) grading."""
    o = run(tmp_path, ALPHA_1H + ml_games(+6.5), 40, 33, d="20261220")
    assert o["census"].get("SPREAD_SIGN_CONVENTION_MISMATCH", 0) == 0 and o["census"]["GRADED"] == 1


TOTAL_1H = ["", "", "Beta @ Alpha", "1H Total", "70.5", "-110", "-110", "09:00 AM"]


def final(eid, h1h, h1a):
    return {"id": eid, "competitions": [{"status": {"type": {"state": "post", "completed": True}},
            "competitors": [dict(team("Alpha", 80, h1h), homeAway="home"), dict(team("Beta", 70, h1a), homeAway="away")]}]}


def test_identical_duplicate_quote_counts_once(tmp_path):
    """#687 hostile test: an identical repeated 1H quote row was graded twice (false multiplicity)."""
    o = run(tmp_path, MAIN + [TOTAL_1H, TOTAL_1H], 40, 33)
    assert o["census"]["GRADED"] == 1 and o["census"]["DUPLICATE_QUOTE"] == 1 and o["all"]["n"] == 1


def test_conflicting_duplicate_quote_is_held(tmp_path):
    o = run(tmp_path, MAIN + [TOTAL_1H, TOTAL_1H[:5] + ["-120", "+100", "09:05 AM"]], 40, 33)
    assert o["census"].get("GRADED", 0) == 0 and o["census"]["CONFLICTING_QUOTE"] == 2


def test_repeated_date_counts_once(tmp_path):
    o = run(tmp_path, MAIN + [TOTAL_1H], 40, 33, dates="20990101,20990101")
    assert o["census"]["GRADED"] == 1 and o["census"]["REPEATED_DATE"] == 1


def test_duplicate_final_event_counts_once(tmp_path):
    o = run(tmp_path, MAIN + [TOTAL_1H], 40, 33, events=[final("1", 40, 33), final("1", 40, 33)])
    assert o["census"]["GRADED"] == 1 and o["census"]["DUPLICATE_EVENT"] == 1


def test_conflicting_final_event_is_held(tmp_path):
    o = run(tmp_path, MAIN + [TOTAL_1H], 40, 33, events=[final("1", 40, 33), final("1", 30, 33)])
    assert o["census"].get("GRADED", 0) == 0 and o["census"]["CONFLICTING_FINAL"] == 2


def test_multiplicity_holds_are_prospective_only(tmp_path):
    o = run(tmp_path, MAIN + [TOTAL_1H, TOTAL_1H], 40, 33, d="20261220")
    assert o["census"]["GRADED"] == 2 and "DUPLICATE_QUOTE" not in o["census"]


def run_multi(tmp, per_date, dates, receipt=None, raw=None):
    """per_date: {YYYYMMDD: (capture rows or None, finals events or None)}; same frozen fit as run()."""
    for i, (d, (rows, events)) in enumerate(per_date.items()):
        if rows is not None:
            cap = tmp / "receipts" / "files" / f"r{i}"; cap.mkdir(parents=True)
            with open(cap / f"cbb_lines_{d}_morning.csv", "w", newline="") as f:
                w = csv.writer(f); w.writerow(["player", "team", "game", "market", "line", "over_price", "under_price", "capture_time_ct"])
                w.writerows(rows)
        if events is not None:
            (tmp / "espn").mkdir(exist_ok=True)
            (tmp / "espn" / f"cbb_{d[:4]}-{d[4:6]}-{d[6:]}_final.json").write_text(json.dumps({"events": events}))
    for d, text in (raw or {}).items():   # raw (possibly malformed) finals bytes
        (tmp / "espn").mkdir(exist_ok=True)
        (tmp / "espn" / f"cbb_{d[:4]}-{d[4:6]}-{d[6:]}_final.json").write_text(text)
    fit = tmp / "fit.json"; fit.write_text(json.dumps({"s_m": 0.5, "s_t": 0.5, "train": {"sd_m1": 10, "sd_t1": 10, "sd_tt1": 7}}))
    args = [sys.executable, "-I", str(HERE / "cbb_1h.py"), str(fit), str(tmp), FDIR, str(tmp / "o.json"), dates]
    if receipt is not None:
        (tmp / "log").write_text(receipt); args.append(str(tmp / "log"))
    subprocess.run(args, check=True, capture_output=True)
    return json.loads((tmp / "o.json").read_text())


CAP = MAIN + [TOTAL_1H]


@pytest.mark.parametrize("dates", ["20990101,20990102", "20990102,20990101"])
def test_conflicting_final_across_dates_is_held_in_any_order(tmp_path, dates):
    """#687 review (1): contradictory half scores for one event id in two date files were first-wins."""
    o = run_multi(tmp_path, {"20990101": (CAP, [final("1", 40, 33)]), "20990102": (CAP, [final("1", 30, 33)])}, dates)
    assert o["census"].get("GRADED", 0) == 0 and o["census"]["CONFLICTING_FINAL"] == 2


def test_event_graded_before_cutoff_is_not_graded_again_after(tmp_path):
    """#687 review (2): keep the original pre-cutoff grade; refuse the prospective duplicate, no regrade."""
    o = run_multi(tmp_path, {"20261220": (CAP, [final("1", 40, 33)]), "20990101": (CAP, [final("1", 40, 33)])},
                  "20261220,20990101")
    assert o["census"]["GRADED"] == 1 and o["census"]["DUPLICATE_EVENT"] == 1 and o["all"]["games"] == 1


def test_identical_event_matched_on_two_prospective_dates_is_held(tmp_path):
    """Which capture was pregame is ambiguous: hold the event on both dates, independent of order."""
    o = run_multi(tmp_path, {"20990101": (CAP, [final("1", 40, 33)]), "20990102": (CAP, [final("1", 40, 33)])},
                  "20990102,20990101")
    assert o["census"].get("GRADED", 0) == 0 and o["census"]["EVENT_ON_MULTIPLE_DATES"] == 1


def test_unmatched_earlier_final_does_not_suppress_later_fixture(tmp_path):
    """#687 worker: an event id seen (but not matched to any capture game) on an earlier date blocked the later one."""
    other = [["", "Gamma", "Delta @ Gamma", "Spread", "-3", "-110", "-110", "09:00 AM"]]
    o = run_multi(tmp_path, {"20990101": (other, [final("1", 40, 33)]), "20990102": (CAP, [final("1", 40, 33)])},
                  "20990101,20990102")
    assert o["census"]["GRADED"] == 1 and "DUPLICATE_EVENT" not in o["census"]


def test_total_quote_with_redundant_team_counts_once(tmp_path):
    """#687 review (3): a 1H Total listed with a blank and a redundant team field is one quote."""
    o = run(tmp_path, MAIN + [TOTAL_1H, ["", "Alpha"] + TOTAL_1H[2:]], 40, 33)
    assert o["census"]["GRADED"] == 1 and o["census"]["DUPLICATE_QUOTE"] == 1


def test_equivalent_numeric_odds_text_is_not_a_conflict(tmp_path):
    o = run(tmp_path, MAIN + [TOTAL_1H, TOTAL_1H[:5] + ["-110.0", "-110", "09:05 AM"]], 40, 33)
    assert o["census"]["GRADED"] == 1 and o["census"]["DUPLICATE_QUOTE"] == 1


@pytest.mark.parametrize("other_capture,receipt", [(None, None), (CAP, "cbb_lines_20990101_morning.csv\t1\tCOMMENT_RECEIPT_BEFORE_CUTOFF\n")])
def test_conflicting_final_on_unadmitted_date_does_not_hold_valid_date(tmp_path, other_capture, receipt):
    """#687 review of cb16a40: the A4 preflight read finals of dates with no capture / no receipt."""
    o = run_multi(tmp_path, {"20990101": (CAP, [final("1", 40, 33)]), "20990102": (other_capture, [final("1", 30, 33)])},
                  "20990101,20990102", receipt=receipt)
    assert o["census"]["GRADED"] == 1 and "CONFLICTING_FINAL" not in o["census"]


def test_malformed_final_on_unadmitted_date_does_not_crash(tmp_path):
    o = run_multi(tmp_path, {"20990101": (CAP, [final("1", 40, 33)])}, "20990101,20990102", raw={"20990102": "{not json"})
    assert o["census"]["GRADED"] == 1


def test_malformed_final_on_admitted_prospective_date_is_reported_not_crash(tmp_path):
    o = run_multi(tmp_path, {"20990101": (CAP, [final("1", 40, 33)]), "20990102": (CAP, None)}, "20990101,20990102",
                  raw={"20990102": "{not json"})
    assert o["census"]["GRADED"] == 1 and o["census"]["UNREADABLE_FINALS"] == 1


def test_finals_file_is_read_once_so_an_inter_read_change_cannot_pick_a_score(tmp_path, monkeypatch):
    """#687 review of 4bf85f9: preflight and grading read the same finals file twice; a second read with
    contradictory copies of one event id was graded first-wins. One read must serve both."""
    import builtins, runpy
    run_multi(tmp_path, {"20990101": (CAP, [final("1", 40, 33)])}, "20990101")   # lay out files
    path = str(tmp_path / "espn" / "cbb_2099-01-01_final.json")
    bad = json.dumps({"events": [final("1", 30, 33), final("1", 40, 33)]})
    real_open, reads = builtins.open, []

    def spy(f, *a, **k):
        if str(f) == path:
            reads.append(1)
            if len(reads) > 1:
                return io.StringIO(bad)
        return real_open(f, *a, **k)
    monkeypatch.setattr(builtins, "open", spy)
    monkeypatch.setattr(sys, "argv", ["cbb_1h.py", str(tmp_path / "fit.json"), str(tmp_path), FDIR, str(tmp_path / "o2.json"), "20990101"])
    monkeypatch.setattr(sys, "path", list(sys.path))
    runpy.run_path(str(HERE / "cbb_1h.py"), run_name="__main__")
    monkeypatch.setattr(builtins, "open", real_open)
    o = json.loads((tmp_path / "o2.json").read_text())
    assert len(reads) == 1 and o["census"]["GRADED"] == 1
    assert len(o["finals_sha256"]["20990101"]) == 64   # exact bytes graded are identified in the output


def test_finals_path_that_is_a_directory_is_reported_not_crash(tmp_path):
    (tmp_path / "espn" / "cbb_2099-01-02_final.json").mkdir(parents=True)
    o = run_multi(tmp_path, {"20990101": (CAP, [final("1", 40, 33)]), "20990102": (CAP, None)}, "20990101,20990102")
    assert o["census"]["GRADED"] == 1 and o["census"]["UNREADABLE_FINALS"] == 1
