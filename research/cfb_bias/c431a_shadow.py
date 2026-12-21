#!/usr/bin/env python3
"""C431-A shadow log for the preregistered CFB totals forward test (RESEARCH ONLY, PAPER / 0u).

Runs the unchanged CFB runner (models/cfb/cfb_run_it.py main) exactly as an operator would, and
while it runs, records one row for every not-yet-completed FBS-vs-FBS game in the runner's CFBD
capture. A game with no DK total, or one the runner withheld, is logged with that reason. Each row has:

  * the frozen model's projection, as the runner made it (the runner's return values, card,
    pricing and output files are not changed: the observers return the original objects);
  * the C431-A challenger total from research/cfb_bias/c431a.py on the same game and the same
    model context (point-in-time PPG from the runner's own capture, b from a recentring history);
  * the DK full-game total and its two prices from the captured intake, checked with the runner's
    own quote rules (an owner-excluded team is still a test game: that rule is about plays);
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

HISTORY.json comes from c431a_history.py. The window itself is taken from the runner's own CFBD
capture, so a stale or partial history file refuses instead of moving the window. Its sha256 goes into the log. A shadow log file is never overwritten.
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
    doc = json.loads(raw)
    if not isinstance(doc, dict) or not isinstance(doc.get("rows"), list) or not isinstance(doc.get("games"), list):
        raise C.C431ARefused("C431A_HISTORY_FORMAT: build it with c431a_history.py")
    return doc, _sha(raw)


def _why(exc):
    return str(exc) if isinstance(exc, C.C431ARefused) else f"C431A_ERROR: {type(exc).__name__}: {exc}"


class Observer:
    """Wraps R.run for one call and observes M.run_game inside it. The original functions' own
    results are returned unchanged, and no challenger failure of any kind reaches the runner."""

    def __init__(self, history):
        self.history = history
        self.games = {}       # game id -> record of a projected game
        self.cap_games, self.lines, self.withheld = [], [], []
        self.prediction_utc = None
        self.ppg = None
        self.ppg_error = None
        self.offset_cache = {}
        self._inside_c1 = False

    def _offset(self, season):
        if season not in self.offset_cache:
            try:
                older = [g for g in self.history["games"] if g.get("season") != season]
                self.offset_cache[season] = C.recentre_offset(
                    self.history["rows"], self.cap_games + older, self.prediction_utc, season,
                    self.history.get("built_through_utc"))
            except Exception as exc:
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
        orig_run, orig_game = R.run, M.run_game

        def run_game(game, ctx):
            pj = orig_game(game, ctx)
            if self._inside_c1:
                return pj
            rec = {"proj": pj, "challenger": None, "refused": None}
            try:
                rec["challenger"] = self._challenger(game, ctx, pj)
            except Exception as exc:    # a challenger fault must never cost the card a game
                rec["refused"] = _why(exc)
            self.games[game.get("id")] = rec
            return pj

        def run(intake, cap, now_utc, *a, **kw):
            self.prediction_utc = now_utc
            self.cap_games, self.lines = list(cap.get("games", [])), list(intake.get("lines", []))
            try:
                self.ppg = C.pit_ppg(self.cap_games, now_utc)
            except Exception as exc:
                self.ppg_error = _why(exc)
            result = orig_run(intake, cap, now_utc, *a, **kw)
            self.withheld = list(result[2])
            return result

        R.run, M.run_game = run, run_game
        try:
            yield self
        finally:
            R.run, M.run_game = orig_run, orig_game


def match_lines(lines, games):
    """{game id: [intake lines]} and the lines that match no game. An intake id decides; otherwise
    both team names must resolve (runner's norm and aliases) to exactly one listed game."""
    schools = {R.norm(t): t for g in games for t in (g["homeTeam"], g["awayTeam"])}
    by_id = {str(g["id"]): g["id"] for g in games}
    by_pair = {}
    for g in games:
        by_pair.setdefault((g["awayTeam"], g["homeTeam"]), []).append(g["id"])

    def school(name):
        n = R.norm(str(name).replace("…", ""))
        hits = {schools[c] for c in [n] + R.ALIASES.get(n, []) if c in schools}
        if not hits and str(name).endswith("…"):
            hits = {v for k, v in schools.items() if k.startswith(n)}
        return hits.pop() if len(hits) == 1 else None

    out, unmatched = {}, []
    for L in lines:
        gid = by_id.get(str(L.get("cfbd_game_id")))
        if gid is None:
            ids = by_pair.get((school(L.get("awayTeam")), school(L.get("homeTeam"))), [])
            gid = ids[0] if len(ids) == 1 else None
        if gid is None:
            unmatched.append(f"{L.get('awayTeam')} @ {L.get('homeTeam')}")
        else:
            out.setdefault(gid, []).append(L)
    return out, unmatched


def dk_total(lines):
    """(DK total quote, None) or (None, why there is none), straight from the captured intake."""
    if len(lines) > 1:
        return None, "DUPLICATE_INTAKE_GAME"
    q = {k: lines[0].get(k) for k in ("overUnder", "overOdds", "underOdds")} if lines else {}
    if not q or any(v is None for v in q.values()):
        return None, "NO_PRICE"
    try:
        q["overUnder"] = float(q["overUnder"])
        q["overOdds"], q["underOdds"] = R._american(q["overOdds"]), R._american(q["underOdds"])
    except (TypeError, ValueError):
        return None, "INVALID_PRICE"
    bad = R.quote_sanity(q["overOdds"], q["underOdds"])
    if bad or not (C._finite(q["overUnder"]) and q["overUnder"] > 0):
        return None, bad or "INVALID_PRICE"
    return q, None


def _p_over(mean, line):
    return R.M.pgt(mean, line, R.M.SD_TOTAL)


def shadow_row(g, rec, lines, withheld, prediction_utc, live, runner_ok=True):
    """One row for one FBS-vs-FBS game of the capture, whether or not the runner projected it."""
    pj, ch = (rec["proj"], rec["challenger"]) if rec else (None, None)
    line, no_line = dk_total(lines)
    reasons = []
    if not live:
        reasons.append("NOT_LIVE_RUN")
    if not runner_ok:
        # A blocked runner wrote no card, so its projections were never frozen with a capture.
        reasons.append("RUNNER_DID_NOT_COMPLETE")
    kickoff = None
    if R.kickoff_tbd(g):
        reasons.append("KICKOFF_TIME_TBD")
    else:
        try:
            kickoff = C._utc(g["startDate"])
        except (KeyError, TypeError, ValueError):
            reasons.append("KICKOFF_TIME_INVALID")
    if kickoff is not None and kickoff <= REGISTRATION_UTC:
        reasons.append("KICKOFF_BEFORE_REGISTRATION")
    if kickoff is not None and kickoff <= prediction_utc:
        reasons.append("KICKOFF_NOT_AFTER_PREDICTION")
    if no_line:
        reasons.append(no_line)
    if rec is None:
        labels = {f"{L.get('awayTeam')} @ {L.get('homeTeam')}" for L in lines}
        whys = [why for label, why in withheld if label in labels]
        reasons.append("NOT_PROJECTED" + (f": {whys[0]}" if whys else ""))
    elif rec["refused"]:
        reasons.append(rec["refused"])
    row = {"game_id": g.get("id"), "season": g.get("season"), "season_type": g.get("seasonType"),
           "game": f"{g.get('awayTeam')} @ {g.get('homeTeam')}",
           "kickoff_utc": kickoff.isoformat() if kickoff else g.get("startDate"),
           "neutral_site": g.get("neutralSite"),
           "frozen": {"total": pj["total"], "pts_home": pj["pts_home"], "pts_away": pj["pts_away"],
                      "margin": pj["margin"], "input_sha256": pj.get("input_sha256"),
                      "ctx_inputs_sha256": pj.get("ctx_inputs_sha256")} if pj else None,
           "c431a": ch, "dk": line}
    if line and pj:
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
    try:
        universe, universe_error = [g for g in C.fbs_games(obs.cap_games).values() if not g.get("completed")], None
    except C.C431ARefused as exc:       # nothing can count, but the log still says why
        universe, universe_error = [], str(exc)
    lines, unmatched = match_lines(obs.lines, universe)
    rows = [shadow_row(g, obs.games.get(g["id"]), lines.get(g["id"], []), obs.withheld, pred, live, runner_rc == 0)
            for g in sorted(universe, key=lambda g: (str(g.get("startDate")), str(g["id"])))]
    body = {"schema": SCHEMA, "candidate": C.CANDIDATE_ID, "prereg_commit": C.PREREG_COMMIT,
            "prereg_file": PREREG_FILE, "registration_utc": REGISTRATION_UTC.isoformat(),
            "paper": "PAPER / 0u: research shadow only, never a card or a price",
            "prediction_utc": pred.isoformat() if pred else None,
            "logged_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "live_run": live, "runner_argv": runner_argv, "runner_exit_code": runner_rc,
            "runner_output_sha256": files, "history_sha256": history_sha, "intake_lines_matching_no_game": unmatched,
            "capture_error": universe_error,
            "pit_ppg": obs.ppg, "pit_ppg_error": obs.ppg_error,
            "model_file_sha256": R.sha256(open(R.M.__file__, "rb").read()),
            "challenger_file_sha256": _sha(Path(C.__file__).read_bytes()),
            "shadow_file_sha256": _sha(Path(__file__).read_bytes()),
            "counting_rule": ("A row counts toward the n=300 forward test only if its status is "
                              "PENDING_EXTERNAL_FREEZE and log_sha256 is published with an outside "
                              "timestamp before that row's kickoff. If a game is pending in several "
                              "published logs, the one published FIRST is the only one that counts."),
            "rows": rows}
    return {**body, "log_sha256": _sha(_canon(body))}


ALLOWED_RUNNER_FLAGS = {"--season", "--out", "--private-dir", "--injuries", "--include-postseason",
                        "--allow-no-injury-feed", "--fixture", "--now"}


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
    ap = argparse.ArgumentParser(allow_abbrev=False)
    ap.add_argument("--history", required=True)
    ap.add_argument("--shadow-dir", required=True)
    x = ap.parse_args(argv[:split])
    runner_argv = argv[split + 1:]
    # Exact flags only: argparse would accept "--fixt", which the live-run check below would miss.
    bad = [f for f in (a.split("=", 1)[0] for a in runner_argv if a.startswith("-")) if f not in ALLOWED_RUNNER_FLAGS]
    if bad:
        print(f"BLOCKED SHADOW_RUNNER_FLAG_NOT_ALLOWED {' '.join(bad)}", file=sys.stderr)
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
