"""Synthetic end-to-end check of the CBB 1H grader (no live provider data). TORVIK_FORWARD_DIR may name the
real Torvik forward module (research/torvik_pace_forward, branch claude/torvik-pace-forward-20261205)."""
import csv, json, os, subprocess, sys, tempfile
from pathlib import Path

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


def run(tmp, rows, h1h, h1a, receipt=None):
    cap = tmp / "receipts" / "files" / "x"; cap.mkdir(parents=True)
    with open(cap / "cbb_lines_20990101_morning.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["player", "team", "game", "market", "line", "over_price", "under_price", "capture_time_ct"])
        w.writerows(rows)
    (tmp / "espn").mkdir()
    ev = {"id": "1", "competitions": [{"status": {"type": {"state": "post", "completed": True}},
          "competitors": [dict(team("Alpha", 80, h1h), homeAway="home"), dict(team("Beta", 70, h1a), homeAway="away")]}]}
    (tmp / "espn" / "cbb_2099-01-01_final.json").write_text(json.dumps({"events": [ev]}))
    fit = tmp / "fit.json"; fit.write_text(json.dumps({"s_m": 0.5, "s_t": 0.5, "train": {"sd_m1": 10, "sd_t1": 10, "sd_tt1": 7}}))
    args = [sys.executable, "-I", str(HERE / "cbb_1h.py"), str(fit), str(tmp), FDIR, str(tmp / "o.json"), "20990101"]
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
