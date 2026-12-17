#!/usr/bin/env python3
"""C431-A shadow log for the preregistered CFB totals forward test (RESEARCH ONLY, PAPER / 0u).

Runs the unchanged CFB runner (models/cfb/cfb_run_it.py main) exactly as an operator would, and
while it runs, records for every game the runner projects:

  * the frozen model's projection, as the runner made it (the runner's return values, card,
    pricing and output files are not changed: the observers return the original objects);
  * the C431-A challenger total from research/cfb_bias/c431a.py on the same game and the same
    model context (point-in-time PPG from the runner's own capture, b from a recentring history);
  * the DK full-game total and its two prices exactly as the runner admitted them for pricing;
  * P(Over at the DK line) for the frozen model, C431-A (both with the frozen SD_TOTAL) and the
    DK no-vig price, for the preregistered Brier comparison.

What this log is not:
  * not a card, not a price, not an official play. Nothing here reaches cfb_run_it.json,
    cfb_card.md or any ledger, and the frozen sportsedge_cfb_model.py is never edited;
  * not a backfill. A row only becomes countable if its game kicks off after both the
    preregistration time and the prediction time, it is FBS vs FBS, it has a DK total, the
    challenger computed, and the run was live (no --fixture, no --now). Everything else is
    logged with the reason it does not count;
  * not proof of timing by itself. A countable row still counts only once the log's
    log_sha256 is published somewhere with an outside timestamp (a commit or an issue comment)
    before that game's kickoff. Until then each such row is PENDING_EXTERNAL_FREEZE.

Usage (same runner arguments, after --):
  python research/cfb_bias/c431a_shadow.py --history HISTORY.json --shadow-dir DIR -- \
      INTAKE.json --season 2026 --include-postseason --injuries FILE --private-dir P --out O

HISTORY.json is the recentring history: either cfb_bias_backtest rows (cand_total, act_h, act_a,
season, kickoff_utc, home/away_classification) or rows already in c431a.recentre_offset's shape.
Its sha256 goes into the log. A shadow log file is never overwritten.
"""
import argparse
import contextlib
import datetime as dt
import hashlib
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "models" / "cfb"))
sys.path.insert(0, str(HERE))
import cfb_run_it as R  # noqa: E402  unchanged runner
import c431a as C  # noqa: E402

SCHEMA = "sportsedge-cfb-c431a-shadow-v1"
REGISTRATION_UTC = dt.datetime(2026, 12, 12, 20, 23, 17, tzinfo=dt.timezone.utc)
PREREG_FILE = "research/cfb_bias/PREREG_CFB_TOTALS_FIX.md"


def _canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode()


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def load_history(path):
    raw = Path(path).read_bytes()
    rows = json.loads(raw)
    if isinstance(rows, dict):
        rows = rows.get("rows", [])
    if not isinstance(rows, list):
        raise C.C431ARefused("C431A_HISTORY_NOT_A_LIST")
    shaped = [r for r in rows if isinstance(r, dict) and "c1_total" in r]
    hist = shaped if shaped else C.history_rows_from_backtest([r for r in rows if isinstance(r, dict)])
    return hist, _sha(raw)


class Observer:
    """Wraps R.run for one call. Inside it, M.run_game and M.price_game are observed: each call
    goes to the original function and its own result is returned unchanged."""

    def __init__(self, history):
        self.history = history
        self.games = {}       # game id -> record
        self.prediction_utc = None
        self.ppg = None
        self.ppg_error = None
        self.offset_cache = {}
        self._inside_c1 = False

    def _offset(self, season):
        if season not in self.offset_cache:
            try:
                self.offset_cache[season] = C.recentre_offset(self.history, self.prediction_utc, season)
            except C.C431ARefused as exc:
                self.offset_cache[season] = exc
        return self.offset_cache[season]

    def _challenger(self, game, ctx, frozen):
        if self.ppg_error:
            raise C.C431ARefused(self.ppg_error)
        season = game.get("season")
        if not isinstance(season, int):
            raise C.C431ARefused("C431A_GAME_SEASON_MISSING")
        offset = self._offset(season)
        if isinstance(offset, Exception):
            raise offset
        self._inside_c1 = True
        try:
            c1 = C.c1_project(game, ctx, self.ppg)
        finally:
            self._inside_c1 = False
        return C.apply(frozen, c1, offset)

    @contextlib.contextmanager
    def active(self):
        M = R.M
        orig_run, orig_game, orig_price = R.run, M.run_game, M.price_game

        def run_game(game, ctx):
            pj = orig_game(game, ctx)
            if self._inside_c1:
                return pj
            rec = {"game": game, "proj": pj, "line": None, "challenger": None, "refused": None}
            try:
                rec["challenger"] = self._challenger(game, ctx, pj)
            except C.C431ARefused as exc:
                rec["refused"] = str(exc)
            self.games[game.get("id")] = rec
            return pj

        def price_game(proj, line):
            rec = self.games.get(proj.get("game", {}).get("id"))
            if rec is not None and rec["proj"] is proj:
                rec["line"] = {k: line.get(k) for k in ("overUnder", "overOdds", "underOdds")}
            return orig_price(proj, line)

        def run(intake, cap, now_utc, *a, **kw):
            self.prediction_utc = now_utc
            try:
                self.ppg = C.pit_ppg(cap.get("games", []), now_utc)
            except C.C431ARefused as exc:
                self.ppg_error = str(exc)
            return orig_run(intake, cap, now_utc, *a, **kw)

        R.run, M.run_game, M.price_game = run, run_game, price_game
        try:
            yield self
        finally:
            R.run, M.run_game, M.price_game = orig_run, orig_game, orig_price


def _p_over(mean, line):
    return R.M.pgt(mean, line, R.M.SD_TOTAL)


def shadow_row(rec, prediction_utc, live, runner_ok=True):
    g, pj, ch, line = rec["game"], rec["proj"], rec["challenger"], rec["line"]
    reasons = []
    if not live:
        reasons.append("NOT_LIVE_RUN")
    if not runner_ok:
        # A blocked runner wrote no card, so its projections were never frozen with a capture.
        reasons.append("RUNNER_DID_NOT_COMPLETE")
    try:
        kickoff = C._utc(g["startDate"])
    except (KeyError, TypeError, ValueError, C.C431ARefused):
        kickoff = None
        reasons.append("KICKOFF_TIME_INVALID")
    if kickoff is not None and kickoff <= REGISTRATION_UTC:
        reasons.append("KICKOFF_BEFORE_REGISTRATION")
    if kickoff is not None and kickoff <= prediction_utc:
        reasons.append("KICKOFF_NOT_AFTER_PREDICTION")
    if not (g.get("homeClassification") == "fbs" and g.get("awayClassification") == "fbs"):
        reasons.append("NOT_FBS_VS_FBS")
    priced = bool(line) and all(line.get(k) is not None for k in ("overUnder", "overOdds", "underOdds"))
    if not priced:
        reasons.append("NO_PRICE")
    if rec["refused"]:
        reasons.append(rec["refused"])
    row = {"game_id": g.get("id"), "season": g.get("season"), "season_type": g.get("seasonType"),
           "game": f"{pj['away']} @ {pj['home']}",
           "kickoff_utc": kickoff.isoformat() if kickoff else g.get("startDate"),
           "neutral_site": g.get("neutralSite"),
           "home_classification": g.get("homeClassification"),
           "away_classification": g.get("awayClassification"),
           "input_sha256": pj.get("input_sha256"), "ctx_inputs_sha256": pj.get("ctx_inputs_sha256"),
           "frozen": {"total": pj["total"], "pts_home": pj["pts_home"], "pts_away": pj["pts_away"],
                      "margin": pj["margin"]},
           "c431a": ch, "dk": line if priced else None}
    if priced:
        no, _ = R.M.novig(line["overOdds"], line["underOdds"])
        row["p_over"] = {"frozen": _p_over(pj["total"], line["overUnder"]),
                         "c431a": _p_over(ch["total"], line["overUnder"]) if ch else None,
                         "dk_novig": no, "sd_total": R.M.SD_TOTAL}
    row["status"] = "PENDING_EXTERNAL_FREEZE" if not reasons else "NOT_COUNTED"
    row["not_counted_reasons"] = reasons
    return row


def build_log(obs, history_sha, runner_argv, runner_rc, out_dir, live):
    pred = obs.prediction_utc
    files = {}
    for name in ("cfb_run_it.json", "receipts.json"):
        p = Path(out_dir) / name
        if p.exists():
            files[name] = _sha(p.read_bytes())
    rows = [shadow_row(rec, pred, live, runner_rc == 0) for _, rec in sorted(obs.games.items(), key=lambda kv: str(kv[0]))]
    body = {"schema": SCHEMA, "candidate": C.CANDIDATE_ID, "prereg_commit": C.PREREG_COMMIT,
            "prereg_file": PREREG_FILE, "registration_utc": REGISTRATION_UTC.isoformat(),
            "paper": "PAPER / 0u: research shadow only, never a card or a price",
            "prediction_utc": pred.isoformat() if pred else None,
            "logged_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "live_run": live, "runner_argv": runner_argv, "runner_exit_code": runner_rc,
            "runner_output_sha256": files, "history_sha256": history_sha,
            "pit_ppg": obs.ppg, "pit_ppg_error": obs.ppg_error,
            "model_file_sha256": R.sha256(open(R.M.__file__, "rb").read()),
            "challenger_file_sha256": _sha(Path(C.__file__).read_bytes()),
            "shadow_file_sha256": _sha(Path(__file__).read_bytes()),
            "counting_rule": ("A row counts toward the n=300 forward test only if its status is "
                              "PENDING_EXTERNAL_FREEZE and log_sha256 is published with an outside "
                              "timestamp before that row's kickoff."),
            "rows": rows}
    return {**body, "log_sha256": _sha(_canon(body))}


def _runner_arg_value(argv, flag):
    if flag in argv:
        i = argv.index(flag)
        return argv[i + 1] if i + 1 < len(argv) else None
    for a in argv:
        if a.startswith(flag + "="):
            return a.split("=", 1)[1]
    return None


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--" not in argv:
        print("BLOCKED SHADOW_USAGE: runner arguments go after --", file=sys.stderr)
        return 2
    split = argv.index("--")
    ap = argparse.ArgumentParser()
    ap.add_argument("--history", required=True)
    ap.add_argument("--shadow-dir", required=True)
    x = ap.parse_args(argv[:split])
    runner_argv = argv[split + 1:]
    if any(f in runner_argv for f in ("--recheck", "--freeze-ledger", "--ledger")):
        print("BLOCKED SHADOW_NEEDS_A_PROJECTION_RUN", file=sys.stderr)
        return 2
    try:
        history, history_sha = load_history(x.history)
    except (OSError, ValueError, C.C431ARefused) as exc:
        print(f"BLOCKED SHADOW_HISTORY_UNREADABLE {exc}", file=sys.stderr)
        return 2
    live = (_runner_arg_value(runner_argv, "--fixture") is None
            and _runner_arg_value(runner_argv, "--now") is None)
    obs = Observer(history)
    with obs.active():
        rc = R.main(runner_argv)
    if obs.prediction_utc is None:
        print("shadow: runner stopped before projecting; no shadow log written", file=sys.stderr)
        return rc
    out_dir = _runner_arg_value(runner_argv, "--out") or "cfb_run_it_out"
    log = build_log(obs, history_sha, runner_argv, rc, out_dir, live)
    os.makedirs(x.shadow_dir, exist_ok=True)
    stamp = obs.prediction_utc.astimezone(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = Path(x.shadow_dir) / f"c431a_shadow_{stamp}.json"
    try:
        with open(path, "x") as fh:   # never overwrite an earlier log
            json.dump(log, fh, indent=1, sort_keys=True, default=str)
    except FileExistsError:
        print(f"BLOCKED SHADOW_LOG_EXISTS {path.name}", file=sys.stderr)
        return 2
    pending = sum(r["status"] == "PENDING_EXTERNAL_FREEZE" for r in log["rows"])
    print(f"shadow: {len(log['rows'])} games logged, {pending} pending outside freeze, "
          f"log_sha256 {log['log_sha256']}")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
