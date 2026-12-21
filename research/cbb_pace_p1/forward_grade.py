"""CBB-P1 forward-window grader (TEST_PLAN.md, "Forward window"). PAPER / 0u, research only.

Reads RUN IT output dirs (frozen `cbb_card.json` + private sidecar `challenger_cbb_p1.json`) and
CBBD final receipts confirmed by ESPN (models/common/second_source.py), and reports the preset
forward reads. It never changes the frozen model, card or ledger, and never makes a pick.

- Each game keeps its FIRST frozen P1 forecast (earliest card freeze that has one; TEST_PLAN A2);
  later runs never replace it.
- A forecast is graded only if the card froze before tip, the CBBD final was captured after tip,
  the team IDs match, and ESPN shows the same score. Anything else stays in the denominator with a
  named reason.
- Preset rule, exactly as TEST_PLAN.md states it: 150 graded games; harm stop at 75 games if P1
  total MAE is worse than frozen by more than 0.5 points. At 150, amendment A1 (owner, Dec 21 2026):
  VALIDATED iff P1 total MAE <= frozen - 0.3, else KILLED; promotion still needs the owner's word.
- Checkpoints use the first k graded games in tip order, and are not read while any earlier game
  is still held (no final, no second source, conflict), so finals arriving late cannot pick the sample.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import urllib.request
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for p in (HERE, ROOT / "models" / "cbb", ROOT / "models" / "common", ROOT):
    sys.path.insert(0, str(p))
import p1 as P1                                    # noqa: E402
import cbbd_paper_card as PC                       # noqa: E402
import cbbd_prospective_capture as CAP             # noqa: E402
from cbbd_frozen_final_join import FINAL_ROW_STATUS, _load, verify_provider_originals  # noqa: E402
import second_source as SS                         # noqa: E402

STATUS = "CHALLENGER_CBB_P1_FORWARD_GRADE_PRIVATE_PAPER_0U"
CARD_SCHEMA = "sportsedge-cbbd-paper-card-v1"
WINDOW_N, HARM_N, HARM_MAE_MARGIN = 150, 75, 0.5
# Owner ruling Dec 21 2026 (TEST_PLAN amendment A1, set before any game was graded): at 150 graded games
# P1 is VALIDATED iff its total MAE is at least 0.3 points below the frozen model's; otherwise KILLED.
PASS_MAE_IMPROVEMENT = 0.3
PERMANENT = ("FORECAST_NOT_BEFORE_TIP", "NO_P1_FORECAST")   # never gradeable; all other holds can clear
ESPN_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard"


class Hold(Exception):
    pass


# Commit 60060cd (p1.py with the fitted SDs) opened the forward window; see TEST_PLAN.md.
WINDOW_OPEN = datetime(2026, 12, 21, 17, 14, 24, tzinfo=timezone.utc)


def _z(s):
    if not isinstance(s, str) or not s.endswith("Z"):
        raise Hold("UTC_Z_REQUIRED")
    return datetime.fromisoformat(s[:-1] + "+00:00")


def load_run(run_dir):
    """One RUN IT output -> {game_id: first-freeze record}. Fails closed on any tampering."""
    card, card_sha = _load(Path(run_dir) / "cbb_card.json")
    side, side_sha = _load(Path(run_dir) / "challenger_cbb_p1.json")
    if card.get("schema") != CARD_SCHEMA or card.get("approved_stake_u") != 0:
        raise Hold("CARD_UNRECOGNIZED_OR_NOT_PAPER")
    if card.get("card_sha256") != PC.card_digest(card):
        raise Hold("CARD_SHA256_MISMATCH")
    if side.get("label") != P1.LABEL or side.get("approved_stake_u") != 0:
        raise Hold("SIDECAR_UNRECOGNIZED_OR_NOT_PAPER")
    if side.get("sd") != [P1.SD_MARGIN, P1.SD_TOTAL, P1.SD_TEAM]:
        raise Hold("SIDECAR_SD_NOT_FROZEN_CONSTANTS")
    freeze = _z(card["freeze_utc"])
    ids = Counter(r.get("game_id") for r in card["rows"])
    if any(n > 1 for n in ids.values()) or None in ids:
        raise Hold("DUPLICATE_OR_MISSING_CARD_GAME_ID")
    proj = {r["game_id"]: r for r in card["rows"] if r.get("projection")}
    rows, keys = defaultdict(list), Counter()
    for r in side["rows"]:
        keys[(r["game_id"], r["market"], r["side"], r["line"])] += 1
        rows[r["game_id"]].append(r)
    if any(n > 1 for n in keys.values()):
        raise Hold("DUPLICATE_SIDECAR_ROW")
    if set(rows) - set(proj):
        raise Hold("SIDECAR_GAME_NOT_PROJECTED_ON_CARD")
    scales = {r["pace_scale"] for rs in rows.values() for r in rs}
    if len(scales) > 1:
        raise Hold("SIDECAR_PACE_SCALE_NOT_ONE_PER_RUN")
    skipped = defaultdict(set)
    for gid, _market, _side, why in side.get("skipped", []):
        if gid not in proj:
            raise Hold("SIDECAR_SKIP_GAME_NOT_PROJECTED_ON_CARD")
        skipped[gid].add(why)
    lp = (card.get("context") or {}).get("league_pace")
    out = {}
    for gid, r in proj.items():
        p = r["projection"]
        rec = {"game_id": gid, "home_team_id": r["home_team_id"], "away_team_id": r["away_team_id"],
               "tipoff_utc": r["tipoff_utc"], "freeze_utc": card["freeze_utc"], "card_sha256": card["card_sha256"],
               "sidecar_file_sha256": side_sha, "frozen_total": p["total"], "frozen_margin": p["margin"],
               "p1_total": None, "p1_margin": None,
               "dk_total_line": next((m["quote"]["line"] for m in r.get("markets", [])
                                      if m.get("market") == "total" and m.get("quote")), None),
               "no_p1_reason": ";".join(sorted(skipped[gid])) or "NO_SIDECAR_ROW"}
        if rows.get(gid):
            vals = {(x["p1_total"], x["p1_margin"], x["pace_scale"]) for x in rows[gid]}
            if len(vals) != 1:
                raise Hold("SIDECAR_GAME_INCONSISTENT")
            t, m, s = vals.pop()
            chk = P1.rescale(p, lp, lp * s)
            if abs(chk["total"] - t) > 1e-6 or abs(chk["margin"] - m) > 1e-6:
                raise Hold("SIDECAR_P1_NOT_FROM_CARD_PROJECTION")
            rec.update(p1_total=t, p1_margin=m, no_p1_reason=None)
        out[gid] = rec
    return freeze, card["card_sha256"], out


def in_window(runs):
    """TEST_PLAN: only cards from the commit that freezes the SDs onward count. -> (eligible, n early)."""
    ok = [r for r in runs if r[0] >= WINDOW_OPEN]
    return ok, len(runs) - len(ok)


def first_freeze(runs):
    """runs: [(freeze_dt, card_sha, games)]. The earliest freeze that holds a P1 forecast owns the game
    (TEST_PLAN amendment A2); with no P1 forecast in any run, the earliest freeze. Later copies are counted."""
    shas = Counter(r[1] for r in runs)
    if any(n > 1 for n in shas.values()):
        raise Hold("DUPLICATE_RUN")
    freezes = Counter(r[0] for r in runs)
    if any(n > 1 for n in freezes.values()):
        raise Hold("AMBIGUOUS_FREEZE_ORDER")
    games, later = {}, 0
    for _f, _s, g in sorted(runs, key=lambda r: r[0]):
        for gid, rec in g.items():
            if gid in games:
                later += 1
                if games[gid]["p1_total"] is None and rec["p1_total"] is not None:
                    games[gid] = rec
            else:
                games[gid] = rec
    return games, later


def load_finals(captures):
    """captures: [(finals_json, raw, manifest)] from cbbd_prospective_capture. -> (finals, conflicts)."""
    finals, conflicts = {}, set()
    for fin_path, raw, man in captures:
        fin, _ = _load(fin_path)
        verify_provider_originals(fin, CAP.safe_path(raw), CAP.safe_path(man))
        for row in fin["rows"]:
            if row.get("status") != FINAL_ROW_STATUS:
                continue
            f = row["final"]
            old = finals.get(f["game_id"])
            if old and (old["home_score"], old["away_score"], old["home_team_id"], old["away_team_id"]) != \
                    (f["home_score"], f["away_score"], f["home_team_id"], f["away_team_id"]):
                conflicts.add(f["game_id"])
            if not old or _z(f["captured_utc"]) < _z(old["captured_utc"]):
                finals[f["game_id"]] = f
    return finals, conflicts


def grade(games, finals, conflicts, espn_events):
    """Per-game status for every first-freeze projected game, in tip order."""
    out = []
    for g in sorted(games.values(), key=lambda x: (_z(x["tipoff_utc"]), x["game_id"])):
        tip, f = _z(g["tipoff_utc"]), finals.get(g["game_id"])
        r = dict(g, status="GRADED", reason=None)
        if _z(g["freeze_utc"]) >= tip:
            r.update(status="UNGRADED", reason="FORECAST_NOT_BEFORE_TIP")
        elif g["p1_total"] is None:
            r.update(status="UNGRADED", reason="NO_P1_FORECAST")
        elif g["game_id"] in conflicts:
            r.update(status="HELD", reason="CBBD_FINAL_CAPTURES_CONFLICT")
        elif f is None:
            r.update(status="HELD", reason="NO_FINAL_YET")
        elif (f["home_team_id"], f["away_team_id"]) != (g["home_team_id"], g["away_team_id"]):
            r.update(status="HELD", reason="FINAL_TEAM_IDS_MISMATCH")
        elif _z(f["captured_utc"]) <= tip:
            r.update(status="HELD", reason="FINAL_NOT_CAPTURED_AFTER_TIP")
        else:
            verdict, _ = SS.confirm(f["home_score"], f["away_score"], tip, espn_events)
            if verdict != "SECOND_SOURCE_AGREES":
                r.update(status="HELD", reason=verdict)
            else:
                r.update(actual_total=f["home_score"] + f["away_score"],
                         actual_margin=f["home_score"] - f["away_score"], final_captured_utc=f["captured_utc"])
        out.append(r)
    return out


def _mean(xs):
    return sum(xs) / len(xs) if xs else None


def aggregate(graded):
    a = {"n": len(graded)}
    for arm in ("frozen", "p1"):
        te = [g["actual_total"] - g[arm + "_total"] for g in graded]
        me = [g["actual_margin"] - g[arm + "_margin"] for g in graded]
        a[arm] = {"total_mae": _mean([abs(e) for e in te]), "total_bias": _mean(te),
                  "margin_mae": _mean([abs(e) for e in me]), "margin_bias": _mean(me)}
    dk = [g for g in graded if g["dk_total_line"] is not None]
    a["dk_total"] = {"n": len(dk), "mae": _mean([abs(g["actual_total"] - g["dk_total_line"]) for g in dk]),
                     "frozen_mae_same_games": _mean([abs(g["actual_total"] - g["frozen_total"]) for g in dk]),
                     "p1_mae_same_games": _mean([abs(g["actual_total"] - g["p1_total"]) for g in dk])}
    a["p1_minus_frozen_total_mae"] = None if not graded else a["p1"]["total_mae"] - a["frozen"]["total_mae"]
    a["possessions"] = "NO_DATA:CBBD_GAMES_FINALS_CARRY_NO_POSSESSIONS"
    a["not_computed_here"] = ["LOG_LOSS_P1_VS_FROZEN_VS_DK_NOVIG", "SIGNAL_SLOPE_READ_4"]
    return a


def checkpoint(rows, k):
    graded = [r for r in rows if r["status"] == "GRADED"]
    if len(graded) < k:
        return {"k": k, "state": "NOT_REACHED", "graded": len(graded)}
    edge = _z(graded[k - 1]["tipoff_utc"])
    held = [r for r in rows if r["status"] == "HELD" and _z(r["tipoff_utc"]) <= edge]
    if held:
        return {"k": k, "state": "BLOCKED_EARLIER_GAMES_HELD", "held": len(held)}
    return {"k": k, "state": "READ", **aggregate(graded[:k])}


def verdict(rows):
    harm, full = checkpoint(rows, HARM_N), checkpoint(rows, WINDOW_N)
    if harm["state"] == "READ" and harm["p1_minus_frozen_total_mae"] > HARM_MAE_MARGIN:
        v = "HARM_STOP"                       # TEST_PLAN: P1 KILLED
    elif harm["state"] == "BLOCKED_EARLIER_GAMES_HELD":
        v = "CONTINUE_HARM_CHECK_BLOCKED"
    elif full["state"] == "READ":
        v = ("VALIDATED" if full["p1_minus_frozen_total_mae"] <= -PASS_MAE_IMPROVEMENT + 1e-9
             else "KILLED")                    # amendment A1; promotion still needs the owner's word
    else:
        v = "CONTINUE"
    return v, harm, full


def report(run_dirs, captures, espn_paths):
    runs, early = in_window([load_run(d) for d in run_dirs])
    games, later = first_freeze(runs)
    finals, conflicts = load_finals(captures)
    espn = SS.espn_events([CAP.safe_path(p).read_bytes() for p in espn_paths])
    rows = grade(games, finals, conflicts, espn)
    v, harm, full = verdict(rows)
    census = Counter(r["status"] if r["status"] == "GRADED" else f'{r["status"]}:{r["reason"]}' for r in rows)
    return {"status": STATUS, "approved_stake_u": 0, "verdict": v,
            "rule": {"window_graded_games": WINDOW_N, "harm_check_games": HARM_N,
                     "harm_if_p1_total_mae_minus_frozen_gt": HARM_MAE_MARGIN,
                     "validated_if_p1_total_mae_minus_frozen_le": -PASS_MAE_IMPROVEMENT},
            "counts": {"runs": len(runs), "runs_before_window": early, "first_freeze_games": len(rows), "later_run_copies_ignored": later,
                       "graded": census.get("GRADED", 0),
                       "held": sum(r["status"] == "HELD" for r in rows),
                       "ungraded_permanent": sum(r["status"] == "UNGRADED" for r in rows),
                       "census": dict(sorted(census.items()))},
            "harm_checkpoint": harm, "window_checkpoint": full,
            "all_graded_to_date": aggregate([r for r in rows if r["status"] == "GRADED"]),
            "inputs": {"card_sha256": sorted(r[1] for r in runs), "cbbd_captures": len(captures),
                       "espn_payloads": len(espn_paths)},
            "games": rows}


def summary_md(rep):
    c = rep["counts"]
    lines = ["# CBB-P1 forward window: counts only. PAPER / 0u", "",
             f"- verdict: `{rep['verdict']}`",
             f"- runs: {c['runs']}; first-freeze projected games: {c['first_freeze_games']}; "
             f"later-run copies ignored: {c['later_run_copies_ignored']}",
             f"- graded: {c['graded']} / {WINDOW_N}; held: {c['held']}; ungraded (permanent): {c['ungraded_permanent']}",
             f"- harm checkpoint ({HARM_N}): {rep['harm_checkpoint']['state']}; "
             f"window ({WINDOW_N}): {rep['window_checkpoint']['state']}", "", "| status | games |", "|---|---:|"]
    lines += [f"| {k} | {n} |" for k, n in c["census"].items()]
    return "\n".join(lines) + "\n"


def fetch(date_ct, private_dir):
    """One CBBD /games GET for the CT day + ESPN for both ET dates; original bytes kept privately."""
    d = date.fromisoformat(date_ct)
    season = d.year + (d.month >= 8)
    day0 = datetime.combine(d, time(0, 0), ZoneInfo("America/Chicago")).astimezone(timezone.utc)
    z = lambda x: x.strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
    priv = CAP._private_directory(private_dir)
    # The agent proxy replaces this placeholder with the real key; a set CBBD_API_KEY is used as is.
    cap = CAP.capture_games(season=season, start_utc=z(day0), end_utc=z(day0 + timedelta(hours=24)),
                            private_dir=priv, key=os.getenv("CBBD_API_KEY") or "proxy-injected")
    tag = Path(cap["raw_path"]).name.removesuffix(".raw.json")
    fin = priv / f"cbbd_finals_{date_ct}_{tag}.json"
    CAP.finals_from_capture(cap["raw_path"], cap["manifest_path"], output_path=fin)
    espn, receipts = [], []
    for day in (d, d + timedelta(days=1)):
        url = f"{ESPN_URL}?dates={day:%Y%m%d}&groups=50&limit=400"
        body = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "sportsedge-paper-research"}),
                                      timeout=60).read()
        obs = z(datetime.now(timezone.utc))
        p = priv / f"espn_scoreboard_{day:%Y%m%d}_{obs.replace(':', '')}.json"
        CAP._private_create(p, body)
        espn.append(str(p))
        receipts.append({"url": url, "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body), "observed_utc": obs})
    CAP._private_create(priv / f"fetch_receipt_{date_ct}_{tag}.json", json.dumps(
        {"cbbd": {k: cap[k] for k in ("sha256", "rows", "observed_utc")}, "espn": receipts}, indent=1).encode())
    return (str(fin), cap["raw_path"], cap["manifest_path"]), espn


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", action="append", required=True, help="RUN IT output dir (repeatable)")
    ap.add_argument("--cbbd", nargs=3, action="append", default=[], metavar=("FINALS_JSON", "RAW", "MANIFEST"))
    ap.add_argument("--espn-scoreboard", action="append", default=[])
    ap.add_argument("--fetch", action="append", default=[], metavar="DATE_CT", help="capture finals for a CT date")
    ap.add_argument("--fetch-dir", help="private dir for fetched original bytes")
    ap.add_argument("--out-dir", required=True, help="private output dir (create-only files)")
    a = ap.parse_args(argv)
    if a.fetch and not a.fetch_dir:
        ap.error("--fetch needs --fetch-dir")
    for d in a.fetch:
        cap, espn = fetch(d, a.fetch_dir)
        a.cbbd.append(cap)
        a.espn_scoreboard += espn
    rep = report(a.run, a.cbbd, a.espn_scoreboard)
    out = CAP._private_directory(a.out_dir)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    CAP._private_create(out / f"p1_forward_grade_{stamp}.json",
                        (json.dumps(rep, indent=1, sort_keys=True, allow_nan=False) + "\n").encode())
    md = summary_md(rep)
    CAP._private_create(out / f"p1_forward_grade_{stamp}.md", md.encode())
    print(md, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
