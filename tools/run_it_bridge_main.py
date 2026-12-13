"""RUN IT bridge driver: durable issue-comment queue -> unmodified runners -> card replies.

Modes (all logic is here so fixes never need a workflow-file change):
  python tools/run_it_bridge_main.py event   # issue_comment trigger: handle that comment
  python tools/run_it_bridge_main.py scan    # schedule trigger: drain the queue

State lives only in the queue issue's own comments, as hidden markers the bot writes:
  <!-- run-it:accepted:<rid>:<attempt> -->   an attempt started
  <!-- run-it:failed:<rid>:<attempt> -->     that attempt failed (retryable)
  <!-- run-it:terminal:<rid> -->             DONE, BLOCKED, EXPIRED or final FAILED
A request with no terminal marker is pending. An attempt that started but never
finished (runner killed, job replaced in the concurrency queue) is retried after
STALL; at most MAX_ATTEMPTS; requests older than EXPIRE end as EXPIRED.
No request text ever reaches a shell: subprocess gets argument lists only.
"""
from __future__ import annotations

import csv
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_it_bridge as B  # noqa: E402

ALLOWED_AUTHORS = {"bighauss"}
BOT = "github-actions[bot]"
MAX_ATTEMPTS = 3
STALL = timedelta(minutes=30)
EXPIRE = timedelta(hours=6)
COMMENT_LIMIT = 60000
MARK = re.compile(r"<!-- run-it:(accepted|failed|terminal):([a-z0-9-]+)(?::(\d+))? -->")
RECEIPT = re.compile(r"<!-- run-it:receipt:c(\d+) -->")


def receipts(comments):
    """Comment IDs the bot has already answered as malformed (terminal per comment)."""
    return {int(m) for c in comments if (c.get("user") or {}).get("login") == BOT
            for m in RECEIPT.findall(c.get("body", ""))}


def malformed_in(comments):
    """Allowlisted comments that hold a request block that fails to parse: (comment, code)."""
    out = []
    for c in comments:
        if (c.get("user") or {}).get("login") not in ALLOWED_AUTHORS:
            continue
        try:
            B.parse_comment(c.get("body", ""))
        except B.BridgeError as e:
            out.append((c, str(e)))
    return out


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


# ---------------------------------------------------------------- queue state
def queue_state(comments):
    """rid -> {"attempts": n, "failed": n, "terminal": bool, "last_accept": dt|None}"""
    st = {}
    for c in comments:
        if (c.get("user") or {}).get("login") != BOT:
            continue
        for kind, rid, n in MARK.findall(c.get("body", "")):
            s = st.setdefault(rid, {"attempts": 0, "failed": 0, "terminal": False, "last_accept": None})
            if kind == "accepted":
                s["attempts"] = max(s["attempts"], int(n or 1))
                s["last_accept"] = ts(c["created_at"])
            elif kind == "failed":
                s["failed"] = max(s["failed"], int(n or 1))
            else:
                s["terminal"] = True
    return st


def requests_in(comments):
    """rid -> list of (comment, parsed part) from allowlisted authors, oldest first."""
    out = {}
    for c in comments:
        if (c.get("user") or {}).get("login") not in ALLOWED_AUTHORS:
            continue
        try:
            p = B.parse_comment(c.get("body", ""))
        except B.BridgeError:
            continue
        if p:
            out.setdefault(p["request_id"], []).append((c, p))
    return out


def next_action(rid, parts, state, now):
    """What to do with one request: None (nothing), or ("expire"|"run"|"wait"|"giveup", attempt)."""
    s = state.get(rid, {"attempts": 0, "failed": 0, "terminal": False, "last_accept": None})
    if s["terminal"]:
        return None
    first_seen = min(ts(c["created_at"]) for c, _ in parts)
    if now - first_seen > EXPIRE:
        return ("expire", s["attempts"])
    in_flight = s["attempts"] > s["failed"] and s["last_accept"] and now - s["last_accept"] < STALL
    if in_flight:
        return None
    if s["attempts"] >= MAX_ATTEMPTS:
        return ("giveup", s["attempts"])
    return ("run", s["attempts"] + 1)


def prepare(parts, now):
    """Assemble + normalize. Returns ("wait", info) | ("blocked", code) | ("ok", accepted)."""
    try:
        full = B.assemble([p for _, p in parts])
        if full is None:
            have = sorted({p.get("part", 1) for _, p in parts})
            return "wait", {"have": have, "parts": parts[0][1].get("parts", 1)}
        raw = json.dumps(full, sort_keys=True)
        if full["sport"] == "CBB":
            text, excl, counts = B.normalize_cbb(full["board_csv"], full["captured_utc"], now)
        elif full["sport"] == "NFL":
            text, excl, counts = B.normalize_nfl(full["games_csv"], full.get("props_csv", ""),
                                                 full["captured_utc"], now, full.get("inactive_players", []))
        else:
            text, excl, counts = B.normalize_cfb(full["lines_json"], full["captured_utc"], now)
    except B.BridgeError as e:
        return "blocked", str(e)
    except Exception:  # fail closed on anything unexpected; never leak a traceback publicly
        return "blocked", "REQUEST_UNPROCESSABLE"
    return "ok", {"request_id": full["request_id"], "sport": full["sport"],
                  "capture_source": full["capture_source"], "captured_utc": full["captured_utc"],
                  "raw_request_sha256": B.capture_sha(raw), "normalized_input_sha256": B.capture_sha(text),
                  "season": B.season_for(full["sport"], full["captured_utc"]),
                  "counts": counts, "input": text, "exclusions": excl,
                  "week": full.get("week"), "hold_teams": full.get("hold_teams", "")}


# ---------------------------------------------------------------- execution
# Runner block reasons are published ONLY if they are fixed codes the runners can emit.
# Free text after "BLOCKED" (exception messages, ledger errors, injury-file text) is never
# echoed: it could carry a token. Anything not on the allowlist becomes RUNNER_EXIT_<rc>.
CFB_STATIC = {"CFBD_API_KEY_ABSENT", "PRIVATE_DIR_REQUIRED_FOR_LIVE_CAPTURE", "DUPLICATE_WEATHER_GAME_ID",
              "FROZEN_MODEL_FILE_SHA_DRIFT", "INJURY_INTAKE_MISSING", "FORECAST_HOUR_MISSING", "SECRET_ECHO"}
CFB_FIXED_TEXT = {"CFBD neutralSite missing or not boolean": "CFBD_NEUTRAL_SITE_INVALID"}
CFBD_ENDPOINTS = {"games", "advanced", "team_stats", "talent", "returning", "ratings", "teams", "venues",
                  "player_rushing", "player_passing", "player_receiving"}
EXC_NAMES = {"HTTPError", "URLError", "TimeoutError", "JSONDecodeError", "ValueError", "OSError",
             "ConnectionError", "ConnectionResetError", "RemoteDisconnected", "SSLError", "IncompleteRead",
             "Fail", "KeyError", "TypeError"}
CBB_EXC = {"Hold", "ValueError", "KeyError", "TypeError", "RuntimeError", "Fail"}
_CODE = re.compile(r"[A-Z][A-Z0-9_]{2,80}")
_cbb_codes = None


def cbb_known_codes(repo):
    """Every upper-snake string literal in the CBB model sources: the finite set of codes it can raise."""
    global _cbb_codes
    if _cbb_codes is None:
        found = set()
        for f in sorted((Path(repo) / "models" / "cbb").glob("*.py")):
            found |= set(re.findall(r"[\"']([A-Z][A-Z0-9_]{2,80})[\"']", f.read_text(errors="ignore")))
        _cbb_codes = frozenset(found)
    return _cbb_codes


def safe_code(line, repo):
    """Map one stderr line to a fixed public code, or None."""
    if line.startswith("LEDGER_BLOCKED "):
        return "LEDGER_BLOCKED"                       # never echo ledger error text
    if not line.startswith("BLOCKED "):
        return None
    rest = line[len("BLOCKED "):].strip()
    if rest in CFB_STATIC:
        return rest
    if rest in CFB_FIXED_TEXT:
        return CFB_FIXED_TEXT[rest]
    m = re.fullmatch(r"HTTP_(\d{3})", rest)
    if m:
        return f"HTTP_{m.group(1)}"
    m = re.fullmatch(r"CFBD_([a-z_]+)_BLOCKED:([A-Za-z]+)(?::([1-5]\d\d))?", rest)
    if m and m.group(1) in CFBD_ENDPOINTS and m.group(2) in EXC_NAMES:
        return rest
    m = re.fullmatch(r"([A-Za-z]+): ([A-Z][A-Z0-9_]{2,80})", rest)   # CBB "BLOCKED Hold: CODE"
    if m and m.group(1) in CBB_EXC and m.group(2) in cbb_known_codes(repo):
        return m.group(2)
    return None


def block_codes(stderr, repo=Path("."), returncode=None):
    codes = []
    for line in stderr.splitlines():
        c = safe_code(line.strip(), repo)
        if c and c not in codes:
            codes.append(c)
    return codes[:5] or ([f"RUNNER_EXIT_{returncode}"] if returncode is not None else [])


CFBD_INFO_URL = "https://api.collegefootballdata.com/info"
CFB_CALLS_PER_RUN = 11          # endpoints capture_cfbd fetches per run
# Provider answers that retrying cannot fix: don't spend the remaining attempts or quota.
FINAL_CODES = re.compile(r"BLOCK_SOURCE_KEY|BLOCK_CFBD_QUOTA_LOW|CFBD_INFO_HTTP_40[13]|"
                         r"CFBD_[a-z_]+_BLOCKED:HTTPError:40[13]")


class _NoRedirect(__import__("urllib.request").request.HTTPRedirectHandler):
    """Never follow a redirect: urllib would forward the Authorization header to the new target."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        import urllib.error
        raise urllib.error.HTTPError(req.full_url, code, "redirect refused", headers, fp)


def _http_get(url, key, timeout=20):
    import urllib.parse
    import urllib.request
    u = urllib.parse.urlsplit(url)
    if (u.scheme, u.netloc) != ("https", "api.collegefootballdata.com"):
        raise ValueError("CFBD_PREFLIGHT_HOST_NOT_PINNED")
    opener = urllib.request.build_opener(_NoRedirect())
    req = urllib.request.Request(url, headers={"Accept": "application/json", "Authorization": f"Bearer {key}"})
    with opener.open(req, timeout=timeout) as r:
        return r.status, r.read()


def cfbd_preflight(key, get=_http_get):
    """Ask CFBD for this key's remaining allowance before spending ~11 calls.

    Publishes only validated integers (remaining calls, patron level) and a numeric HTTP
    status; never the body, headers or key. Returns (block_code | None, public_info)."""
    try:
        status, body = get(CFBD_INFO_URL, key)
    except Exception as e:  # noqa: BLE001 - only the numeric status is kept
        code = getattr(e, "code", None)
        if type(code) is int and 100 <= code <= 599:
            if code in (401, 403, 429):   # authoritative answers about this key / its allowance
                return f"CFBD_INFO_HTTP_{code}", {"http_status": code}
            # 3xx (refused redirect), 404/405, 5xx: the diagnostic is unavailable, not the key.
            return None, {"http_status": code, "note": "INFO_UNAVAILABLE"}
        return None, {"http_status": None, "note": "INFO_UNREACHABLE"}   # don't block on a flaky probe
    info = {"http_status": status}
    try:
        doc = json.loads(body)
    except ValueError:
        return None, dict(info, note="INFO_UNPARSEABLE")
    if not isinstance(doc, dict):
        return None, dict(info, note="INFO_UNPARSEABLE")
    for src, dst in (("remainingCalls", "remaining_calls"), ("patronLevel", "patron_level")):
        v = doc.get(src)
        # Schema: nullable number. Integral values only; null/fractional/bool -> unknown, never 0.
        if type(v) is float and v.is_integer():
            v = int(v)
        if type(v) is int and 0 <= v < 10**9:
            info[dst] = v
    if "remaining_calls" in info and info["remaining_calls"] < CFB_CALLS_PER_RUN:
        return "BLOCK_CFBD_QUOTA_LOW", info
    return None, info


NFL_CODE_ALIAS = {"LAR": "LA", "WSH": "WAS", "JAC": "JAX"}


def nfl_drop_started(games_csv, props_csv, schedule, now, *, season, week):
    """Accept only a unique fixture in the requested season/week before its kickoff."""
    from zoneinfo import ZoneInfo
    import csv as _csv
    import io as _io
    clock = ZoneInfo("America/New_York")
    scope = (str(season), str(week))

    def team(v):
        c = str(v or "").strip().upper()
        return NFL_CODE_ALIAS.get(c, c)

    kickoffs = {}
    for r in schedule:
        if (str(r.get("season")), str(r.get("week"))) != scope or r.get("game_type") == "PRE":
            continue
        key = (team(r.get("home_team")), team(r.get("away_team")))
        if not all(key) or key[0] == key[1]:
            continue
        try:
            t = datetime.strptime(f"{r['gameday']} {r['gametime']}", "%Y-%m-%d %H:%M").replace(tzinfo=clock)
        except (KeyError, ValueError):
            t = None
        kickoffs.setdefault(key, []).append((t, bool(r.get("away_score") or r.get("home_score"))))

    def status(key):
        options = kickoffs.get(key, ())
        if len(options) > 1:
            return "GAME_SCHEDULE_AMBIGUOUS"
        if not options or options[0][0] is None:
            return "GAME_NOT_ON_SCHEDULE"
        ko, score = options[0]
        return "GAME_STARTED" if score or now >= ko else None

    def rows(text):
        out = _io.StringIO()
        reader = _csv.DictReader(_io.StringIO(text))
        writer = _csv.DictWriter(out, fieldnames=reader.fieldnames or [])
        writer.writeheader()
        return out, reader, writer

    excl, accepted = [], set()
    out, gr, gw = rows(games_csv)
    for r in gr:
        key = (team(r.get("home")), team(r.get("away")))
        code = status(key)
        if code or None in r or any(v is None for v in r.values()):
            excl.append({"board": "games_csv", "reason": code or "GAME_IDENTITY"})
            continue
        accepted.add(key)
        gw.writerow(r)

    pout = _io.StringIO()
    if props_csv:
        pout, pr, pw = rows(props_csv)
        for r in pr:
            club = team(r.get("team"))
            claim = str(r.get("game") or "").strip()
            if claim:
                pair = tuple(team(x) for x in claim.split("@")[::-1])  # capture is away @ home
                matches = {pair} if len(pair) == 2 and club in pair else set()
            else:
                matches = {g for g in kickoffs if club and club in g}
            key = next(iter(matches)) if len(matches) == 1 else None
            if key in accepted and None not in r and all(v is not None for v in r.values()):
                pw.writerow(r)
                continue
            code = "PROP_GAME_STARTED" if key is not None and status(key) == "GAME_STARTED" else "PROP_GAME_NOT_BOUND"
            excl.append({"board": "props_csv", "reason": code})
    return out.getvalue(), pout.getvalue(), excl


def run_model(acc, workdir, repo):
    """Run the unmodified runner. Returns (card_markdown | None, block_codes)."""
    env = dict(os.environ)
    run_id = env.get("GITHUB_RUN_ID", "local")
    priv = workdir / "private"
    priv.mkdir(mode=0o700, exist_ok=True)
    if acc["sport"] == "CBB":
        if not env.get("CBBD_API_KEY"):
            return None, ["BLOCK_SOURCE_KEY"]
        board = repo / "models" / "cbb" / "lines" / f"board_bridge_{run_id}.csv"
        board.write_text(acc["input"])
        env["PYTHONPATH"] = f"{repo}:{repo / 'models' / 'cbb'}"
        cmds = [[sys.executable, "models/cbb/cbb_run_it.py", "--board", str(board.relative_to(repo)),
                 "--board-captured-utc", acc["captured_utc"], "--season", str(acc["season"]),
                 "--season-start-utc", f"{acc['season'] - 1}-11-01T00:00:00Z", "--run-id", run_id,
                 "--private-dir", str(priv), "--out", str(workdir / "card"),
                 "--ledger", str(workdir / "bridge_nc_ledger.jsonl"),
                 # Request contract (docs/RUN_IT_BRIDGE.md): TOTAL-type rows carry price_a = Over.
                 "--totals-order-verified"]]
        card_path = workdir / "card" / "cbb_card.md"
    elif acc["sport"] == "NFL":
        boards = json.loads(acc["input"])
        games, props = workdir / "games.csv", workdir / "props.csv"
        wh = Path(env.get("NFL_WH_DIR") or priv / "nflwh")  # workflow caches this between runs
        games.write_text(boards["games_csv"])
        season = str(acc["season"])
        d2, u1, card_path = workdir / "d2.json", workdir / "u1.csv", workdir / "nfl_card.md"
        cmds = [] if (wh / "schedules").is_dir() else [
            [sys.executable, "research/nfl_warehouse/warehouse.py", "--seasons", f"2019-{acc['season'] - 1}",
             "--out", str(wh)]]
        cmds += [[sys.executable, "research/nfl_warehouse/warehouse.py", "--seasons", season, "--out", str(wh)]]
        # Freeze = after the warehouse refresh (point-in-time loaders ignore data captured after the
        # freeze). Still pregame: the bridge refuses started games before launch.
        freeze = "@FREEZE@"
        cmds.append(["@NFL_KICKOFF@", str(wh), str(games), str(props)])
        cmds += [
                [sys.executable, "research/nfl_drive_sim/d2_board.py", "--wh", str(wh), "--board", str(games),
                 "--freeze-utc", freeze, "--season", season, "--sims", "5000", "--out", str(d2)]]
        render = [sys.executable, "research/nfl_experimental_card/render.py", "--d2", str(d2),
                  "--top", "60", "--hold-teams", acc.get("hold_teams") or "", "--out", str(card_path)]
        if boards.get("props_csv"):
            props.write_text(boards["props_csv"])
            cmds.append([sys.executable, "research/nfl_usage_props/cli.py", "--wh", str(wh), "--season", season,
                         "--week", str(acc["week"]), "--freeze-utc", freeze, "--lines", str(props),
                         "--out", str(u1)])
            render[2:2] = ["--u1", str(u1)]
        cmds.append(render)
    else:
        if not env.get("CFBD_API_KEY"):
            return None, ["BLOCK_SOURCE_KEY"]
        block, acc["provider_preflight"] = cfbd_preflight(env["CFBD_API_KEY"])
        if block:
            return None, [block]
        lines = workdir / "lines.json"
        lines.write_text(acc["input"])
        env["PYTHONPATH"] = str(repo)
        out = workdir / "cfb_out"
        cmds = [[sys.executable, "models/cfb/cfb_run_it.py", str(lines), "--season", str(acc["season"]),
                 "--out", str(out), "--private-dir", str(priv), "--allow-no-injury-feed"],
                [sys.executable, "models/cfb/cfb_run_it.py", "--recheck", "--out", str(out)]]
        card_path = out / "cfb_card.md"
    err_all = ""
    nfl_freeze = None
    for cmd in cmds:
        if cmd[0] == "@NFL_KICKOFF@":  # after the warehouse refresh, before any model runs
            from io import StringIO
            if str(repo) not in sys.path:
                sys.path.insert(0, str(repo))
            from research.nfl_warehouse import warehouse
            now = datetime.now(timezone.utc)
            nfl_freeze = now.isoformat().replace("+00:00", "Z")
            try:
                snapshot = warehouse.as_of(Path(cmd[1]), "schedules", nfl_freeze)
                if snapshot is None:
                    return None, ["BLOCK_NFL_SCHEDULE_MISSING"]
                schedule = list(csv.DictReader(StringIO(snapshot[1].decode("utf-8-sig"))))
            except (OSError, ValueError, KeyError, warehouse.Reject):
                return None, ["BLOCK_NFL_SCHEDULE_UNVERIFIED"]
            gp, pp = Path(cmd[2]), Path(cmd[3])
            g2, p2, ex = nfl_drop_started(gp.read_text(), pp.read_text() if pp.exists() else "", schedule, now,
                                          season=acc["season"], week=acc["week"])
            acc["exclusions"].extend(ex)
            if g2.count("\n") <= 1:
                return None, ["BLOCK_NFL_ALL_GAMES_STARTED"]
            gp.write_text(g2)
            if pp.exists():
                pp.write_text(p2)
            continue
        if "@FREEZE@" in cmd:
            stamp = nfl_freeze or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            cmd = [stamp if c == "@FREEZE@" else c for c in cmd]
        try:
            p = subprocess.run(cmd, cwd=repo, env=env, capture_output=True, text=True, timeout=900)
        except subprocess.TimeoutExpired:
            return None, ["BLOCK_RUNNER_TIMEOUT"]
        err_all += p.stderr
        (workdir / "stderr.log").write_text(err_all)  # private: uploaded nowhere
        if p.returncode != 0:
            return None, block_codes(err_all, repo, p.returncode)
    if not card_path.is_file():
        return None, ["BLOCK_CARD_MISSING"]
    return card_path.read_text(), []


def split_comments(text, limit=COMMENT_LIMIT):
    """Split at line boundaries so every chunk fits one connector-readable comment."""
    chunks, cur = [], ""
    for line in text.splitlines(keepends=True):
        while len(line) > limit:
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(line[:limit])
            line = line[limit:]
        if len(cur) + len(line) > limit:
            chunks.append(cur)
            cur = ""
        cur += line
    if cur or not chunks:
        chunks.append(cur)
    return chunks


def result_comments(acc, attempt, card, codes, model_sha, run_id, final):
    rid = acc["request_id"]
    reasons = {}
    for e in acc["exclusions"]:
        reasons[e["reason"]] = reasons.get(e["reason"], 0) + 1
    summary = {"request_id": rid, "sport": acc["sport"], "attempt": attempt, "run_id": run_id,
               "model_sha": model_sha, "raw_request_sha256": acc["raw_request_sha256"],
               "normalized_input_sha256": acc["normalized_input_sha256"], "counts": acc["counts"],
               "exclusion_reasons": reasons, "status": "DONE" if card is not None else "FAILED",
               "block_codes": codes, "label": "PAPER_0U_NON_COUNTED",
               "provider_preflight": acc.get("provider_preflight")}
    head = (f"## RUN IT {acc['sport']} — request `{rid}` — "
            f"{'DONE' if card is not None else ('FAILED' if final else f'FAILED attempt {attempt}, will retry')}\n"
            f"run `{run_id}` · model SHA `{model_sha}` · input `{acc['normalized_input_sha256'][:16]}` · "
            "**PAPER / 0u / NON_COUNTED**\n\n")
    ex = "".join(f"- {k}: {v}\n" for k, v in sorted(reasons.items())) or "- none\n"
    parts = split_comments(card, COMMENT_LIMIT - 6000) if card is not None else []
    if card is not None:
        # Every chunk names its attempt and the terminal comment lists the exact chunk hashes,
        # so a reader can discard chunks left over from an interrupted earlier attempt.
        summary["card_chunks"] = {"attempt": attempt, "count": len(parts),
                                  "sha256": [B.capture_sha(c) for c in parts]}
    tail = ("\n### Excluded input rows / markets (bridge validation)\n" + ex +
            "\n<details><summary>machine-readable</summary>\n\n```json\n" +
            json.dumps(summary, indent=1, sort_keys=True) + "\n```\n</details>\n")
    if card is None:
        body = head + "The model did not produce a card. No picks were invented.\n\n" + \
            "".join(f"- `{c}`\n" for c in codes) + tail
        mark = f"<!-- run-it:terminal:{rid} -->" if final else f"<!-- run-it:failed:{rid}:{attempt} -->"
        return [body + mark], summary
    n = len(parts)
    out = []
    for i, chunk in enumerate(parts, 1):
        if n == 1:
            top = head
        elif i < n:
            # Never say DONE before the terminal manifest exists: a reader that sees only
            # these parts must treat the card as incomplete.
            top = (f"## RUN IT {acc['sport']} — request `{rid}` — PARTIAL card part {i}/{n} · attempt {attempt}\n"
                   "Incomplete until the final part with the `card_chunks` manifest is posted.\n\n")
        else:
            top = head.replace("— DONE\n", f"— DONE (final part {n}/{n} · attempt {attempt})\n", 1)
        body = top + chunk + f"\n<!-- run-it:chunk:{rid}:{attempt}:{i}/{n} -->"
        if i == n:
            body += tail + f"<!-- run-it:terminal:{rid} -->"
        out.append(body)
    return out, summary


# ---------------------------------------------------------------- GitHub I/O
def gh_comments(repo_slug, issue):
    p = subprocess.run(["gh", "api", "--paginate", f"repos/{repo_slug}/issues/{issue}/comments?per_page=100",
                        "--jq", ".[] | {id: .id, created_at: .created_at, user: {login: .user.login}, body: .body}"],
                       capture_output=True, text=True, check=True)
    return [json.loads(line) for line in p.stdout.splitlines() if line.strip()]


def gh_post(repo_slug, issue, body):
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
        f.write(body)
    subprocess.run(["gh", "issue", "comment", str(issue), "--repo", repo_slug, "--body-file", f.name], check=True)
    os.unlink(f.name)


def blocked_receipt(c, code):
    return (f"RUN IT bridge: comment {c['id']} **BLOCKED** `{code}`. Nothing was run. "
            f"Fix it and repost with a new request_id.\n<!-- run-it:receipt:c{c['id']} -->")


def handle(rid, parts, action, post, now, repo, model_sha, run_id, quiet_wait=False, refresh=None):
    if refresh is not None:
        # The scan may have spent minutes on earlier requests: re-read the queue and the clock
        # immediately before acting, so a request finished elsewhere or a game that has since
        # started is never run on a stale snapshot.
        comments = refresh()
        now = B.now_utc()
        parts = requests_in(comments).get(rid, [])
        if not parts:
            return "GONE"
        action = next_action(rid, parts, queue_state(comments), now)
        if action is None:
            return "SKIPPED_FRESH_STATE"
    kind, attempt = action
    if kind == "expire":
        post(f"RUN IT bridge: request `{rid}` **EXPIRED** (no result within {EXPIRE}). Repost with a fresh capture and new request_id.\n<!-- run-it:terminal:{rid} -->")
        return "EXPIRED"
    if kind == "giveup":
        post(f"RUN IT bridge: request `{rid}` **FAILED** after {attempt} attempts. No picks were invented.\n<!-- run-it:terminal:{rid} -->")
        return "FAILED"
    status, info = prepare(parts, now)
    if status == "wait":
        if quiet_wait:
            return "WAITING"
        post(f"RUN IT bridge: request `{rid}` WAITING for parts {info['parts']} (have {info['have']}).")
        return "WAITING"
    if status == "blocked":
        post(f"RUN IT bridge: request `{rid}` **BLOCKED** `{info}`. Nothing was run. Fix it and repost with a new request_id.\n<!-- run-it:terminal:{rid} -->")
        return "BLOCKED"
    acc = info
    c = acc["counts"]
    if acc["counts"]["rows_kept"] == 0:
        post(f"RUN IT bridge: request `{rid}` **BLOCKED** `BLOCK_NO_VALID_ROWS`.\n<!-- run-it:terminal:{rid} -->")
        return "BLOCKED"
    post(f"RUN IT bridge: request `{rid}` ACCEPTED (attempt {attempt}). {acc['sport']} run `{run_id}`; "
         f"rows in {c['rows_in']}, kept {c['rows_kept']}, excluded {c['rows_excluded']}. Card follows here.\n"
         f"<!-- run-it:accepted:{rid}:{attempt} -->")
    # Final freshness gate at the actual launch instant (after the ACCEPTED network post).
    status, fresh = prepare(parts, B.now_utc())
    if status != "ok" or fresh["normalized_input_sha256"] != acc["normalized_input_sha256"]:
        code = fresh if status == "blocked" else "BLOCK_INPUT_CHANGED_AT_LAUNCH"
        post(f"RUN IT bridge: request `{rid}` **BLOCKED** `{code}` at launch. Nothing was run.\n"
             f"<!-- run-it:terminal:{rid} -->")
        return "BLOCKED"
    with tempfile.TemporaryDirectory() as d:
        card, codes = run_model(acc, Path(d), repo)
    final = card is not None or attempt >= MAX_ATTEMPTS or any(FINAL_CODES.fullmatch(c) for c in codes)
    bodies, summary = result_comments(acc, attempt, card, codes, model_sha, run_id, final)
    for b in bodies:
        post(b)
    out = os.environ.get("RUN_IT_SUMMARY_DIR")
    if out:
        Path(out).mkdir(parents=True, exist_ok=True)
        (Path(out) / f"{rid}.json").write_text(json.dumps(summary, indent=1, sort_keys=True))
    return summary["status"]


def main(argv):
    mode = argv[1] if len(argv) > 1 else "event"
    slug = os.environ["GITHUB_REPOSITORY"]
    issue = int(os.environ["RUN_IT_QUEUE_ISSUE"])
    repo = Path.cwd()
    model_sha = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    run_id = os.environ.get("GITHUB_RUN_ID", "local")
    now = B.now_utc()
    comments = gh_comments(slug, issue)
    reqs = requests_in(comments)
    state = queue_state(comments)
    post = lambda body: gh_post(slug, issue, body)  # noqa: E731
    if mode == "event":
        ev = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
        c = ev.get("comment") or {}
        if ev.get("issue", {}).get("number") != issue or (c.get("user") or {}).get("login") not in ALLOWED_AUTHORS:
            print("ignored: not an allowlisted queue comment")
            return
        try:
            p = B.parse_comment(c.get("body", ""))
        except B.BridgeError as e:
            if int(c["id"]) not in receipts(comments):
                post(blocked_receipt(c, str(e)))
            return
        if p is None:
            return
        rids = [p["request_id"]]
    else:
        done = receipts(comments)
        for c, code in malformed_in(comments):
            if int(c["id"]) not in done:
                post(blocked_receipt(c, code if now - ts(c["created_at"]) <= EXPIRE else f"EXPIRED_{code}"))
        rids = sorted(reqs, key=lambda r: min(c["created_at"] for c, _ in reqs[r]))
    for rid in rids:
        parts = reqs.get(rid, [])
        if not parts:
            continue
        action = next_action(rid, parts, state, now)
        if action is None:
            print(f"{rid}: nothing to do")
            continue
        result = handle(rid, parts, action, post, now, repo, model_sha, run_id, mode == "scan",
                        refresh=lambda: gh_comments(slug, issue))
        print(f"{rid}: {action[0]} attempt {action[1]} -> {result}")


if __name__ == "__main__":
    main(sys.argv)
