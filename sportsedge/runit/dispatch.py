"""One Run it command for every agent. PAPER / 0u.

Private odds bytes are checked against the caller's snapshot hash and then
dropped. Priced rows are written under the service root in offers/, mode 0600,
and are not copied into the receipt. A missing byte string, a hash mismatch, a bad pin, or a missing
receipt key is not written to the registry, so a later valid call can run.

Keys are not committed. Deliver them only on the private path:
SPORTSEDGE_RECEIPT_KEY is the HMAC key. SPORTSEDGE_AGENT_TOKENS is a JSON
map of agent id to a token. A name by itself is not accepted. Two agents
with the same token are refused. key_id is
the first 16 hex characters of the key hash. A different key does not
replay or discard an older receipt.

The service owns the clock and the freshness window. An agent cannot pass
now_utc, max_age_seconds, or replay_authorized. A capture older than
FRESHNESS_MAX_AGE_SECONDS against the service clock is STALE_CAPTURE and is
not stored. SPORTSEDGE_REPLAY=1 is a service environment setting, same class
as the receipt key, and command.py never sets it. A missing or invalid
captured_utc is not treated as fresh.
A STORED audit line whose receipt file is gone is held, not executed again.
The audit head is outside the log, so cutting the end of the log off does
not make the chain look whole. The registry and the anchor are
<passwd home>/.local/share/sportsedge/runit/registry and
<passwd home>/.local/share/sportsedge/runit/anchor. The home directory
comes from the password database, not from HOME, a service.json file,
or an environment variable. dispatch does not take a registry argument
and it does not create these directories. If either one is missing, the
call is ANCHOR_UNAVAILABLE and does not execute. A caller who passes
registry_dir, or sets SPORTSEDGE_ANCHOR_DIR, is CALLER_PATH_REJECTED.
The anchor is not inside the registry. Deleting a checkout, or deleting
sportsedge/runit/service-var, does not delete this store.
The anchor is written before the receipt. A crash in
between is a hold, not a second execution.
The receipt MAC covers the request key, so a
file moved onto another request is rejected.
A relative import is part of that sport's code pin. An unresolved
relative import is CODE_PIN_UNRESOLVED. A pinned file that differs
from HEAD is DIRTY_PINNED_TREE and is not executed.
"""
from __future__ import annotations

import ast
import base64
import fcntl
import hashlib
import hmac
import json
import os
import pwd
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from sportsedge.runit import acceptance

SCHEMA = "sportsedge-runit-receipt-v1"
FRESHNESS_MAX_AGE_SECONDS = 3600
WIRED = {
    "NFL": "models/nfl/game_model_r2/dist.json",
    "CBB": "models/cbb/sportsedge_cbb_model.py",
    "CFB": "models/cfb/sportsedge_cfb_model.py",
    "MLB": "models/mlb/sportsedge_mlb_model.py",
    "PGA": "models/pga/tournament_sim.py",
}
AUTHORIZED = frozenset({"grok-build", "muse", "chatgpt", "grok-bot", "rocky",
                        "claude", "dot"})   # owner, Dec 17: Claude and Dot run the cross-agent test
AUDIT_AGENTS = frozenset({"chatgpt", "dot", "claude", "grok-engineering", "grok-build"})
CBB_FIELDS = ("season", "now_utc", "games", "boxes", "observed_utc", "ratings_body",
              "ratings_receipt", "espn", "espn_sha", "espn_captured", "board_rows",
              "board_captured_utc")
ROOT = Path(__file__).resolve().parents[2]
METADATA = {
    "agent_id", "executed_at", "code_sha256", "commit_sha", "receipt_mac", "receipt_sha256",
    "result_sha256", "duplicate", "recovered_from", "persisted", "private_bytes_retained",
    "request_key", "key_id", "reader_agent_id",
    "acceptance",   # holds receipt_id and code pins; the MAC still covers it
}
ENTRY_FILES = {
    "NFL": ("models/nfl/runit_nfl.py", "sportsedge/runit/dispatch.py", "sportsedge/runit/acceptance.py"),
    "CBB": ("models/cbb/cbb_run_it.py", "models/cbb/board_convert_cbb.py", "sportsedge/runit/dispatch.py",
            "sportsedge/runit/acceptance.py"),
    "CFB": ("models/cfb/cfb_run_it.py", "sportsedge/runit/dispatch.py", "sportsedge/runit/acceptance.py"),
    "MLB": ("models/mlb/sportsedge_mlb_model.py", "sportsedge/runit/dispatch.py", "sportsedge/runit/acceptance.py"),
    "PGA": ("models/pga/snapshot_gate.py", "models/pga/tournament_sim.py", "sportsedge/runit/dispatch.py",
            "sportsedge/runit/acceptance.py"),
}
IMPORT_ROOTS = (
    "models/nfl", "models/nfl/game_model_r2", "models/common", "models/cbb", "models/cfb",
    "models/mlb", "models/pga", "research/risk", "sportsedge", "sportsedge/runit", "tools",
)


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode()


def _pin(raw) -> bool:
    return isinstance(raw, str) and len(raw) == 64 and all(c in "0123456789abcdef" for c in raw)


def _inside(path: Path) -> bool:
    return path == ROOT or ROOT in path.parents


def _real_inside(path: Path) -> bool:
    try:
        real = path.resolve()
        root = ROOT.resolve()
    except OSError:
        return False
    return real == root or root in real.parents


def _accept(cand: Path, pending, seen) -> bool:
    """Queue a real file inside this checkout. Symlinks are not pinned."""
    if not cand.is_file() or cand.is_symlink() or not _real_inside(cand):
        return False
    if cand not in seen:
        pending.append(cand)
    return True


_LOCAL_TOPS = {"research", "models", "sportsedge", "tools"}


def _resolve_relative(path: Path, node, pending, seen, unresolved) -> None:
    """Follow one relative import from the file that contains it."""
    base = path.parent
    for _ in range(node.level - 1):
        parent = base.parent
        if parent == base:
            unresolved.append(path.relative_to(ROOT).as_posix() + ":RELATIVE_ESCAPES_ROOT")
            return
        base = parent
    if not _inside(base) or not _real_inside(base):
        unresolved.append(path.relative_to(ROOT).as_posix() + ":RELATIVE_ESCAPES_ROOT")
        return
    modules = [node.module] if node.module else [alias.name for alias in node.names]
    for module in modules:
        if not isinstance(module, str) or not module or module.startswith("."):
            unresolved.append(path.relative_to(ROOT).as_posix() + ":RELATIVE_UNRESOLVED")
            continue
        rel = Path(*module.split("."))
        found = False
        for cand in (base / rel.with_suffix(".py"), base / rel / "__init__.py"):
            if cand.is_symlink() or (cand.is_file() and not _real_inside(cand)):
                unresolved.append(path.relative_to(ROOT).as_posix() + ":OUTSIDE_CHECKOUT")
                found = True
                break
            if _accept(cand, pending, seen):
                found = True
                break
        if not found:
            unresolved.append(f"{path.relative_to(ROOT).as_posix()}:{node.level}:{module}")


def _resolve_absolute(path: Path, node, pending, seen, unresolved) -> None:
    """Follow `from package import module` to package/module.py, not only __init__.py."""
    module = node.module
    if not isinstance(module, str) or not module:
        return
    parts = module.split(".")
    local = parts[0] in _LOCAL_TOPS
    bases = [path.parent, *(ROOT / rel for rel in IMPORT_ROOTS), ROOT]
    found_module = False
    for base in bases:
        rel = Path(*parts)
        for cand in (base / rel.with_suffix(".py"), base / rel / "__init__.py"):
            if _accept(cand, pending, seen):
                found_module = True
                break
        if found_module:
            break
    found_alias = False
    for alias in node.names:
        name = alias.name
        if not isinstance(name, str) or not name or name == "*":
            continue
        for base in bases:
            pkg = base / Path(*parts)
            hit = False
            for cand in (pkg / f"{name}.py", pkg / name / "__init__.py"):
                if _accept(cand, pending, seen):
                    found_alias = True
                    hit = True
                    break
            if hit:
                break
    if local and not found_module and not found_alias:
        unresolved.append(f"{path.relative_to(ROOT).as_posix()}:0:{module}")


class PinUnresolved(Exception):
    def __init__(self, missing):
        self.missing = tuple(missing)
        super().__init__(",".join(self.missing))


def _closure_files(sport: str):
    """Files that define one sport's entry. dispatch.py is hashed, not walked.

    Walking dispatch.py would put every sport into every pin.
    Relative imports are resolved from the importing file. A relative
    import that does not land on a file inside this checkout raises
    PinUnresolved instead of hashing a partial closure.
    """
    pending = []
    seen = set()
    unresolved = []
    for rel in ENTRY_FILES[sport]:
        path = ROOT / rel
        if rel == "sportsedge/runit/dispatch.py":
            if path.is_file():
                seen.add(path)
            else:
                unresolved.append(rel)
            continue
        pending.append(path)
    while pending:
        path = pending.pop()
        if path in seen or not path.is_file():
            if not path.is_file() and path not in seen:
                unresolved.append(str(path))
            continue
        if path.is_symlink() or not _inside(path) or not _real_inside(path):
            seen.add(path)
            label = path.relative_to(ROOT).as_posix() if _inside(path) else str(path)
            unresolved.append(label + ":OUTSIDE_CHECKOUT")
            continue
        seen.add(path)
        if path.suffix != ".py":
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, ValueError):
            unresolved.append(path.relative_to(ROOT).as_posix() + ":SYNTAX")
            continue
        names = []
        literals = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level and node.level > 0:
                _resolve_relative(path, node, pending, seen, unresolved)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                _resolve_absolute(path, node, pending, seen, unresolved)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.endswith(".json"):
                literals.append(node.value)
        bases = [path.parent, *(ROOT / rel for rel in IMPORT_ROOTS), ROOT]
        for name in names:
            rel = Path(*name.split(".")).with_suffix(".py")
            pkg = Path(*name.split(".")) / "__init__.py"
            for base in bases:
                for cand in (base / rel, base / pkg):
                    _accept(cand, pending, seen)
        for literal in literals:
            for base in (path.parent, path.parent / "game_model_r2"):
                cand = base / Path(literal).name
                _accept(cand, pending, seen)
    if unresolved:
        raise PinUnresolved(sorted(set(unresolved)))
    return tuple(sorted(path.relative_to(ROOT).as_posix() for path in seen))


def _code_pin(sport: str) -> str:
    chunks = []
    for rel in _closure_files(sport):
        path = ROOT / rel
        if path.is_symlink() or not _real_inside(path):
            raise PinUnresolved((rel + ":OUTSIDE_CHECKOUT",))
        chunks.append(path.read_bytes())
    return _sha256(b"\0".join(chunks))


def _dirty_pinned(rels) -> bool:
    """True when worktree bytes differ from HEAD, or git cannot say.

    Compares blob hashes. git status hides skip-worktree, assume-unchanged,
    and a symlink whose target changed.
    """
    if not rels:
        return True
    try:
        work = subprocess.run(
            ["git", "-C", str(ROOT), "hash-object", "--", *rels],
            check=False, capture_output=True, text=True,
        )
        committed = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", *[f"HEAD:{rel}" for rel in rels]],
            check=False, capture_output=True, text=True,
        )
    except OSError:
        return True
    if work.returncode != 0 or committed.returncode != 0:
        return True
    return work.stdout.split() != committed.stdout.split()


def _head_commit() -> str:
    try:
        out = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                             check=True, capture_output=True, text=True)
    except (OSError, subprocess.CalledProcessError):
        return ""
    sha = out.stdout.strip()
    if len(sha) == 40 and all(c in "0123456789abcdef" for c in sha):
        return sha
    return ""


def _key_id() -> str:
    return _sha256(_key_bytes())[:16]


def _token_table(env_name):
    raw = os.environ.get(env_name, "")
    if not raw:
        return None
    try:
        table = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(table, dict):
        return None
    return table


def _tables_share_a_token(left, right):
    if not isinstance(left, dict) or not isinstance(right, dict):
        return False
    right_tokens = [value for value in right.values() if isinstance(value, str)]
    for item in left.values():
        if not isinstance(item, str):
            continue
        for other in right_tokens:
            if len(item) == len(other) and hmac.compare_digest(item, other):
                return True
    return False


def _audit_configuration_failure(execution):
    """A shared token across the two maps refuses every call, not only the audit."""
    raw = os.environ.get("SPORTSEDGE_AUDIT_TOKENS", "")
    if not raw:
        return ""
    audit = _token_table("SPORTSEDGE_AUDIT_TOKENS")
    if not isinstance(audit, dict):
        return "AUDIT_AUTH_UNAVAILABLE"
    if isinstance(execution, dict) and _tables_share_a_token(execution, audit):
        return "AUDIT_TOKEN_REUSED"
    return ""


def _audit_failure(agent_id, token):
    """An audit credential is not an execution token. Muse is not an auditor."""
    if agent_id not in AUDIT_AGENTS:
        return "UNAUTHORIZED_AUDIT_AGENT"
    execution = _token_table("SPORTSEDGE_AGENT_TOKENS")
    why = _audit_configuration_failure(execution)
    if why:
        return why
    if isinstance(token, str) and isinstance(execution, dict):
        for item in execution.values():
            if isinstance(item, str) and len(item) == len(token) and hmac.compare_digest(token, item):
                return "AUDIT_TOKEN_REUSED"
    table = _token_table("SPORTSEDGE_AUDIT_TOKENS")
    if table is None:
        return "AUDIT_AUTH_UNAVAILABLE"
    tokens = [value for value in table.values() if isinstance(value, str)]
    if len(tokens) != len(set(tokens)):
        return "AUDIT_TOKEN_NOT_UNIQUE"
    expected = table.get(agent_id)
    if (not isinstance(expected, str) or len(expected) < 16
            or not isinstance(token, str) or len(token) != len(expected)):
        return "UNAUTHORIZED_AUDIT_AGENT"
    if not hmac.compare_digest(token, expected):
        return "UNAUTHORIZED_AUDIT_AGENT"
    return ""


def _agent_failure(agent_id, token):
    raw = os.environ.get("SPORTSEDGE_AGENT_TOKENS", "")
    if not raw:
        return "AGENT_AUTH_UNAVAILABLE"
    try:
        table = json.loads(raw)
    except json.JSONDecodeError:
        return "AGENT_AUTH_UNAVAILABLE"
    expected = table.get(agent_id) if isinstance(table, dict) else None
    tokens = [value for value in table.values() if isinstance(value, str)] if isinstance(table, dict) else []
    if len(tokens) != len(set(tokens)):
        return "AGENT_TOKEN_NOT_UNIQUE"
    if not isinstance(expected, str) or len(expected) < 16 or not isinstance(token, str) or len(token) != len(expected):
        return "UNAUTHORIZED_AGENT"
    if not hmac.compare_digest(token, expected):
        return "UNAUTHORIZED_AGENT"
    return _audit_configuration_failure(table)


def _key_bytes():
    raw = os.environ.get("SPORTSEDGE_RECEIPT_KEY", "")
    if len(raw) < 16:
        return None
    return raw.encode()


def _result_sha(body: dict) -> str:
    payload = {key: value for key, value in body.items() if key not in METADATA}
    payload["official_counted"] = 0
    payload["approved_stake_u"] = 0
    return _sha256(_canonical(payload))


def _mac(body: dict) -> str:
    payload = {key: value for key, value in body.items() if key not in ("receipt_mac", "duplicate", "recovered_from")}
    return hmac.new(_key_bytes(), _canonical(payload), hashlib.sha256).hexdigest()


def _finish(body: dict, *, persist: bool) -> dict:
    body = dict(body)
    retained = body.get("private_bytes_retained") is True
    body["schema"] = SCHEMA
    body["official_counted"] = 0
    body["approved_stake_u"] = 0
    body["private_bytes_retained"] = retained
    body["persisted"] = persist
    body["result_sha256"] = _result_sha(body)
    if persist:
        body["receipt_mac"] = _mac(body)
    return body


def _hold(reason, *, persist=False, **fields):
    reasons = list(fields.pop("hold_reasons", []))
    if reason not in reasons:
        reasons.append(reason)
    fields.setdefault("projections", None)
    fields.setdefault("probabilities", None)
    fields.setdefault("ranking", [])
    fields.setdefault("card", None)
    fields.update(status="HOLD", hold_reasons=reasons)
    return _finish(fields, persist=persist)


def _request_key(base: dict) -> str:
    return _sha256(_canonical({
        "sport": base["sport"],
        "model_sha256": base["model_sha256"],
        "odds_snapshot_sha256": base["odds_snapshot_sha256"],
        "inputs_sha256": base["inputs_sha256"],
        "seed": base["seed"],
        "code_sha256": base["code_sha256"],
        "commit_sha": base["commit_sha"],
    }))


def _verified_model(sport: str, claimed: str):
    digest = _sha256((ROOT / WIRED[sport]).read_bytes())
    return digest == claimed, digest


def _on_path(directory: Path):
    text = str(directory)
    if text not in sys.path:
        sys.path.insert(0, text)


def _parse(inputs_bytes: bytes):
    doc = json.loads(inputs_bytes.decode())
    if not isinstance(doc, dict):
        raise ValueError("inputs_shape")
    return doc


def _when(raw):
    if not isinstance(raw, str):
        raise ValueError("clock")
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


def _nfl_projections(inputs_bytes: bytes):
    _on_path(ROOT / "models" / "nfl")
    import runit_nfl as runner
    doc = _parse(inputs_bytes)
    if not isinstance(doc.get("base"), dict):
        raise ValueError("inputs_shape")
    forecasts, _audit = runner.build_forecasts(doc["base"], doc.get("adjustments") or ())
    return {game: [pts[0], pts[1]] for game, pts in sorted(forecasts.items())}


def _execute_nfl(doc, inputs_bytes):
    _on_path(ROOT / "models" / "nfl")
    import runit_nfl as runner
    if not isinstance(doc.get("base"), dict):
        raise ValueError("inputs_shape")
    if "board" not in doc:
        return {
            "runner": "runit_nfl.build_forecasts",
            "hold": "PRICING_NOT_WIRED",
            "projections": _nfl_projections(inputs_bytes),
            "probabilities": None,
            "ranking": [],
            "card": None,
        }
    try:
        result = runner.run(doc["board"], doc["base"], doc.get("adjustments") or ())
    except Exception as exc:
        return {"runner": "runit_nfl.run", "hold": "NFL_RUNNER_REFUSED",
                "runner_error": type(exc).__name__, "card": None}
    base = result["forecast_audit"]["base"]
    projections = {game: [row["away_pts"], row["home_pts"]] for game, row in sorted(base.items())}
    probabilities = []
    for row in result["rows"]:
        if row.get("model_p") is None:
            continue
        probabilities.append({
            "game": row.get("game"),
            "market": row.get("market"),
            "model_p": round(float(row["model_p"]), 6),
            "status": row.get("status"),
        })
    paper = []
    offers = []
    for row in result["rows"]:
        if not isinstance(row, dict):
            continue
        item = {}
        for key in ("game", "market", "selection", "status"):
            value = row.get(key)
            if isinstance(value, str) and value:
                item[key] = value
        if all(item.get(key) for key in ("game", "market", "selection")):
            paper.append(item)
            odds = row.get("odds")
            if isinstance(odds, bool) or not isinstance(odds, (int, float)):
                continue
            if isinstance(odds, float) and not odds.is_integer():
                continue
            offers.append({
                "game": item["game"],
                "market": item["market"],
                "selection": item["selection"],
                "odds": int(odds),
            })
    return {
        "runner": "runit_nfl.run",
        "hold": "PAPER_NOT_CERTIFIED",
        "projections": projections,
        "probabilities": probabilities,
        "ranking": [],
        "card": None,
        "paper_rows": paper,
        "offer_rows": offers,
        "validated_count": len(result["card"]),
        "experimental_count": len(result["experimental_card"]),
    }


def _cbb_priced(price_a, price_b):
    ok = (isinstance(price_a, int) and not isinstance(price_a, bool) and abs(price_a) >= 100
          and isinstance(price_b, int) and not isinstance(price_b, bool) and abs(price_b) >= 100)
    return ok


def _cbb_add(paper, offers, *, game_id, market, status, line=None, season=None, tipoff=None,
             home_team_id=None, away_team_id=None, price_a=None, price_b=None):
    item = {"game_id": game_id, "market": market, "status": status}
    if season is not None:
        item["season"] = season
    if tipoff is not None:
        item["tipoff_utc"] = tipoff
    if (isinstance(home_team_id, str) and home_team_id and isinstance(away_team_id, str)
            and away_team_id and home_team_id != away_team_id):
        item["home_team_id"] = home_team_id
        item["away_team_id"] = away_team_id
    if isinstance(line, (int, float)) and not isinstance(line, bool):
        item["line"] = line
    paper.append(item)
    if _cbb_priced(price_a, price_b):
        offers.append({"game_id": game_id, "market": market, "line": item.get("line"),
                       "price_a": price_a, "price_b": price_b})


def _cbb_paper(card, extra=None):
    """Redacted CBB rows plus a private two-price offer. Prices stay off the receipt."""
    paper, offers, teams = [], [], {}
    if not isinstance(card, dict):
        return paper, offers
    for row in card.get("rows") or []:
        if not isinstance(row, dict):
            continue
        game_id = row.get("game_id")
        if not isinstance(game_id, str) or not game_id:
            continue
        home_id, away_id = row.get("home_team_id"), row.get("away_team_id")
        if isinstance(home_id, str) and isinstance(away_id, str) and home_id and away_id and home_id != away_id:
            teams[game_id] = (home_id, away_id)
        for market in row.get("markets") or []:
            if not isinstance(market, dict) or not isinstance(market.get("market"), str):
                continue
            quote = market.get("quote") if isinstance(market.get("quote"), dict) else {}
            _cbb_add(paper, offers, game_id=game_id, market=market["market"],
                     status=market.get("status") or row.get("status"), line=quote.get("line"),
                     season=row.get("season"), tipoff=row.get("tipoff_utc"),
                     home_team_id=home_id, away_team_id=away_id,
                     price_a=quote.get("price_a"), price_b=quote.get("price_b"))
    if not isinstance(extra, dict):
        return paper, offers
    for rung in extra.get("ladders") or []:
        if not isinstance(rung, dict):
            continue
        kind, game_id = rung.get("kind"), rung.get("game_id")
        if kind not in {"alt_spread", "alt_total", "team_total_home", "team_total_away"}:
            continue
        if not isinstance(game_id, str) or not game_id:
            continue
        prices = rung.get("price") if isinstance(rung.get("price"), (tuple, list)) else (None, None)
        if len(prices) != 2:
            prices = (None, None)
        home_id, away_id = teams.get(game_id, (None, None))
        _cbb_add(paper, offers, game_id=game_id, market=kind, status="LADDER_PAPER",
                 line=rung.get("line"), home_team_id=home_id, away_team_id=away_id,
                 price_a=prices[0], price_b=prices[1])
    shadow = extra.get("c1h_shadow") if isinstance(extra.get("c1h_shadow"), dict) else {}
    names = {"SPREAD": "1h_spread", "TOTAL": "1h_total", "ML": "1h_ml",
             "TT_HOME": "1h_team_total_home", "TT_AWAY": "1h_team_total_away"}
    for row in shadow.get("rows") or []:
        if not isinstance(row, dict):
            continue
        market = names.get(row.get("market"))
        game_id = row.get("game_id")
        if market is None or not isinstance(game_id, str) or not game_id:
            continue
        sides = row.get("sides")
        if sides in (("home", "away"), ["home", "away"]):
            price_a, price_b = row.get("price_home"), row.get("price_away")
        elif sides in (("over", "under"), ["over", "under"]):
            price_a, price_b = row.get("price_over"), row.get("price_under")
        else:
            price_a = price_b = None
        home_id, away_id = teams.get(game_id, (None, None))
        _cbb_add(paper, offers, game_id=game_id, market=market,
                 status=row.get("status"), line=row.get("line"),
                 home_team_id=home_id, away_team_id=away_id,
                 price_a=price_a, price_b=price_b)
    for item in extra.get("quotes_unmatched") or []:
        if not isinstance(item, (tuple, list)) or len(item) < 3:
            continue
        label, market, reason = item[0], item[1], item[2]
        if not isinstance(market, str) or not isinstance(reason, str) or not reason:
            continue
        if any(ch.isdigit() for ch in reason):
            reason = "HELD_DETAIL_REDACTED"
        paper.append({"game": label if isinstance(label, str) else None, "market": market,
                      "status": "HELD", "held_reason": reason})
    for row in extra.get("second_half_projections") or []:
        if not isinstance(row, dict) or not isinstance(row.get("game_id"), str) or not row.get("game_id"):
            continue
        home_id, away_id = teams.get(row["game_id"], (None, None))
        reason = row.get("reason") or row.get("status") or "H2_NOT_A_PRICED_MARKET"
        if not isinstance(reason, str) or any(ch.isdigit() for ch in reason):
            reason = "H2_NOT_A_PRICED_MARKET"
        item = {"game_id": row["game_id"], "market": "2h", "status": "HELD", "held_reason": reason}
        if isinstance(home_id, str) and isinstance(away_id, str) and home_id and away_id and home_id != away_id:
            item["home_team_id"] = home_id
            item["away_team_id"] = away_id
        paper.append(item)
    return paper, offers


def _store_screenshot(doc):
    """Keep a verified image private. This does not read markets out of it."""
    if not isinstance(doc, dict) or ("screenshot_sha256" not in doc and "screenshot_b64" not in doc):
        return None
    sha, blob = doc.get("screenshot_sha256"), doc.get("screenshot_b64")
    if not isinstance(sha, str) or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
        return {"hold": "SCREENSHOT_REJECTED"}
    if not isinstance(blob, str) or not blob:
        return {"hold": "SCREENSHOT_BYTES_REQUIRED", "screenshot_sha256": sha}
    try:
        raw = base64.b64decode(blob, validate=True)
    except ValueError:
        return {"hold": "SCREENSHOT_REJECTED"}
    if not (raw.startswith(b"\x89PNG\r\n\x1a\n") or raw.startswith(b"\xff\xd8\xff")):
        return {"hold": "SCREENSHOT_REJECTED"}
    if not raw or len(raw) > 15_000_000 or hashlib.sha256(raw).hexdigest() != sha:
        return {"hold": "SCREENSHOT_REJECTED"}
    layout = _service_layout()
    if not isinstance(layout, tuple):
        return {"hold": "SCREENSHOT_REJECTED"}
    directory = layout[0].parent / "screenshots"
    directory.mkdir(mode=0o700, exist_ok=True)
    os.chmod(directory, 0o700)
    path = directory / sha
    if path.exists():
        if path.read_bytes() != raw:
            return {"hold": "SCREENSHOT_REJECTED"}
    else:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            os.write(fd, raw)
        finally:
            os.close(fd)
    return {"screenshot_sha256": sha, "screenshot_bytes": len(raw), "screenshot_stored": True}



def _cbb_board_from_lane(lane):
    """Canonicalize a transcribed DraftKings lane capture with the staged board converter.

    `board_lane` = {"lane_csv": str, "scan": str, "date": "YYYY-MM-DD",
    "keying": {"spread": "home"|"away", "moneyline": "home"|"away"}}. Every agent that
    sends the same transcription gets the same board: the converter runs in-process on the
    exact bytes, with the keying declaration bound to them by SHA-256, and its row `status`
    (PRICED / HELD_ORIENTATION_UNVERIFIED) rides into the runner. A refusal holds by name.
    Returns (board_rows, receipt) or (None, hold)."""
    if not isinstance(lane, dict) or not all(isinstance(lane.get(k), str) for k in ("lane_csv", "scan", "date")) \
            or not isinstance(lane.get("keying"), dict):
        return None, {"hold": "CBB_BOARD_LANE_INVALID"}
    _on_path(ROOT / "models" / "cbb")
    import contextlib
    import io
    import board_convert_cbb as converter
    raw = lane["lane_csv"].encode()
    with tempfile.TemporaryDirectory() as work:
        w = Path(work)
        (w / "lane.csv").write_bytes(raw)
        (w / "scan.txt").write_text(lane["scan"])
        (w / "lane.csv.keying.json").write_text(json.dumps(
            {"spread": lane["keying"].get("spread"), "moneyline": lane["keying"].get("moneyline"),
             "capture_sha256": _sha256(raw)}))
        sink = io.StringIO()
        with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
            try:
                code = converter.main(["--in", str(w / "lane.csv"), "--scan", str(w / "scan.txt"),
                                       "--date", lane["date"], "--out", str(w / "board.csv")])
            except (SystemExit, ValueError, KeyError, OSError):
                code = -1
        if code != 0:
            return None, {"hold": "CBB_BOARD_CONVERTER_REFUSED", "converter_exit": code}
        try:
            priced, held = converter.check_board(str(w / "board.csv"))
        except converter.BoardContractError:
            return None, {"hold": "CBB_BOARD_CONVERTER_REFUSED", "converter_exit": 6}
        board_bytes = (w / "board.csv").read_bytes()
    rows = priced + held
    return rows, {"converter_version": converter.CONVERTER_VERSION, "lane_sha256": _sha256(raw),
                  "board_sha256": _sha256(board_bytes), "rows": len(rows), "held_rows": len(held)}


def _execute_cbb(doc):
    shot = _store_screenshot(doc)
    if isinstance(shot, dict) and shot.get("hold"):
        return {"runner": "cbb_run_it.build", "hold": shot["hold"], "card": None,
                "screenshot_sha256": shot.get("screenshot_sha256")}
    board_receipt = None
    if "board_lane_check" in doc and "board_lane" not in doc:
        return {"runner": "cbb_run_it.build", "hold": "CBB_BOARD_AMBIGUOUS", "card": None}
    if "board_lane" in doc:
        if "board_rows" in doc:
            return {"runner": "cbb_run_it.build", "hold": "CBB_BOARD_AMBIGUOUS", "card": None}
        rows, board_receipt = _cbb_board_from_lane(doc["board_lane"])
        if rows is None:
            return {"runner": "cbb_run_it.build", "card": None, **board_receipt}
        if "board_lane_check" in doc:
            # Optional independent second transcription: both must canonicalize to the same
            # board bytes before anything prices. Only hashes are reported, never lines or odds.
            check_rows, check = _cbb_board_from_lane(doc["board_lane_check"])
            if check_rows is None:
                return {"runner": "cbb_run_it.build", "card": None, **check}
            board_receipt = dict(board_receipt, check_lane_sha256=check["lane_sha256"],
                                 check_board_sha256=check["board_sha256"],
                                 transcriptions_agree=check["board_sha256"] == board_receipt["board_sha256"])
            if not board_receipt["transcriptions_agree"]:
                return {"runner": "cbb_run_it.build", "hold": "CBB_TRANSCRIPTIONS_DISAGREE", "card": None,
                        "board_conversion": board_receipt}
        doc = dict(doc, board_rows=rows)
        doc.pop("board_lane_check", None)
    missing = [name for name in CBB_FIELDS if name not in doc]
    if missing:
        out = {"runner": "cbb_run_it.build", "hold": "SCREENSHOT_NOT_TRANSCRIBED" if shot else "CBB_PRIVATE_CAPTURE_REQUIRED",
               "missing": missing, "card": None}
        if shot:
            out.update(shot)
        return out
    _on_path(ROOT / "models" / "cbb")
    import cbb_run_it as runner
    args = dict(doc)
    args["now_utc"] = _when(args["now_utc"])
    if isinstance(args.get("ratings_body"), dict):
        # JSON cannot carry bytes: the ratings capture rides as {"b64": ...} and its receipt
        # hash is checked against the decoded bytes inside the runner.
        args["ratings_body"] = base64.b64decode(args["ratings_body"].get("b64") or "", validate=True)
    with tempfile.TemporaryDirectory() as work:
        args["work"] = work
        card, _names, _extra = runner.build(**{key: args[key] for key in CBB_FIELDS}, work=work)
    paper, offers = _cbb_paper(card, _extra)
    out = {
        "runner": "cbb_run_it.build",
        "hold": "PAPER_NOT_CERTIFIED",
        "projections": None,
        "probabilities": None,
        "ranking": [],
        "card": None,
        "paper_rows": paper,
        "offer_rows": offers,
        "card_sha256": card.get("card_sha256"),
        "official_counted_seen": card.get("official_counted"),
        "acceptance_card": acceptance.card_sections("CBB", card, _extra),
    }
    if shot:
        out.update(shot)
    if board_receipt:
        out["board_conversion"] = board_receipt
    return out


def _no_network(*_args, **_kwargs):
    raise RuntimeError("WEATHER_NOT_IN_INPUTS")


def _execute_cfb(doc):
    if not isinstance(doc.get("intake"), dict) or not isinstance(doc.get("cap"), dict) or "now_utc" not in doc:
        return {"runner": "cfb_run_it.run", "hold": "CFB_INTAKE_REQUIRED", "card": None}
    _on_path(ROOT / "models" / "cfb")
    import cfb_injury_intake as availability
    import cfb_run_it as runner
    # Availability (the owner's reviewed injury/opt-out file) rides inside the hash-pinned
    # inputs document and is checked by the CFB lane's own prospective loader and bowl review
    # check (#790): offset-bearing review time, named teams, review not after this run began.
    # Until those exist on this checkout the run holds by name; there is no weaker fallback.
    # Without a file, or inline intake injuries, the run holds instead of failing in the runner.
    injury_file, receipt = None, None
    if "availability" in doc:
        loader = getattr(availability, "load_manual_capture", None)
        review = getattr(runner, "_prospective_postseason_review", None)
        if loader is None or review is None:
            return {"runner": "cfb_run_it.run", "hold": "CFB_AVAILABILITY_LOADER_UNAVAILABLE", "card": None}
        if not isinstance(doc["availability"], dict):
            return {"runner": "cfb_run_it.run", "hold": "CFB_AVAILABILITY_INVALID",
                    "availability_error": "INJURY_FILE_NOT_OBJECT", "card": None}
        raw = json.dumps(doc["availability"], sort_keys=True, separators=(",", ":")).encode()
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "availability.json"
            path.write_bytes(raw)
            try:
                loaded, _, _ = loader(str(path), prospective=True)
                run_start = min(_when(doc["now_utc"]), _service_now())
                review(loaded, run_start)
            except (availability.InjuryFileError, runner.Fail) as exc:
                return {"runner": "cfb_run_it.run", "hold": "CFB_AVAILABILITY_INVALID",
                        "availability_error": str(exc).split(":")[0], "card": None}
        injury_file = (loaded, "dispatch:inputs.availability")
        receipt = {"sha256": _sha256(raw), "reviewed_utc": loaded["reviewed_utc"],
                   "teams_reviewed": len(loaded["teams_reviewed"])}
    elif "injuries" not in doc["intake"]:
        return {"runner": "cfb_run_it.run", "hold": "CFB_AVAILABILITY_REQUIRED", "card": None}
    try:
        runner.run(doc["intake"], doc["cap"], _when(doc["now_utc"]), weather_fetch=_no_network,
                   allow_no_injury_feed=False, injury_file=injury_file)
    except Exception as exc:
        return {"runner": "cfb_run_it.run", "hold": "CFB_RUNNER_REFUSED",
                "runner_error": type(exc).__name__, "card": None}
    out = {"runner": "cfb_run_it.run", "hold": "PAPER_NOT_CERTIFIED", "card": None}
    if receipt:
        out["availability"] = receipt
    return out


def _execute_mlb(doc):
    if "games" not in doc:
        return {"runner": "sportsedge_mlb_model.run_card", "hold": "MLB_INPUT_REQUIRED", "card": None}
    _on_path(ROOT / "models" / "mlb")
    import sportsedge_mlb_model as runner
    with tempfile.TemporaryDirectory() as work:
        try:
            kept, _markdown = runner.run_card(doc, out_dir=work)
        except Exception as exc:
            return {"runner": "sportsedge_mlb_model.run_card", "hold": "MLB_RUNNER_REFUSED",
                    "runner_error": type(exc).__name__, "card": None}
    return {
        "runner": "sportsedge_mlb_model.run_card",
        "hold": "PAPER_NOT_CERTIFIED" if kept else "MLB_UNPRICED",
        "ranking": [],
        "card": None,
        "row_count": len(kept),
    }


def _execute_pga(doc, odds_bytes: bytes):
    if not isinstance(doc.get("snapshot"), dict):
        return {"runner": "snapshot_gate.validate_snapshot", "hold": "PGA_SNAPSHOT_REQUIRED", "card": None}
    _on_path(ROOT / "models" / "pga")
    import snapshot_gate as gate
    # The caller cannot self-attest the provider. Verification stays false.
    result = gate.validate_snapshot(doc["snapshot"], odds_bytes, provider_verified=False)
    return {
        "runner": "snapshot_gate.validate_snapshot",
        "hold": "PGA_PROVIDER_NOT_VERIFIED",
        "gate_status": result.get("status"),
        "gate_reasons": result.get("reasons"),
        "card": None,
    }


SCREENSHOT_KEYS = frozenset({"screenshot_sha256", "screenshot_b64"})


# One official execution path per sport (owner rule, Dec 17 2026). Challengers stay
# research-only; changing an entry here is a production promotion and needs the owner.
CANONICAL_ENGINE = {
    "NFL": "runit_nfl",
    "CBB": "cbb_run_it",
    "CFB": "cfb_run_it",
    "MLB": "sportsedge_mlb_model",
    "PGA": "snapshot_gate",
}


def _execute(sport, doc, odds_bytes, inputs_bytes):
    canonical = CANONICAL_ENGINE[sport]
    named = doc.get("engine") if isinstance(doc, dict) else None
    if named is not None and named != canonical:
        # Never reroute to another engine: hold and say which engine is official.
        return {"hold": "ENGINE_NOT_CANONICAL", "card": None, "canonical_engine": canonical}
    if isinstance(doc, dict) and "engine" in doc:
        doc = {k: v for k, v in doc.items() if k != "engine"}
    return {**_execute_engine(sport, doc, odds_bytes, inputs_bytes), "canonical_engine": canonical}


def _execute_engine(sport, doc, odds_bytes, inputs_bytes):
    if sport == "CBB":
        return _execute_cbb(doc)        # CBB stores its screenshot itself (and canonicalizes a lane)
    # Shared screenshot intake: every sport keeps the verified image private under the same
    # rules, and a screenshot with no transcription holds by the same name as CBB.
    shot = _store_screenshot(doc)
    if isinstance(shot, dict) and shot.get("hold"):
        return {"runner": "screenshot_intake", "hold": shot["hold"], "card": None,
                "screenshot_sha256": shot.get("screenshot_sha256")}
    if shot and isinstance(doc, dict) and set(doc) <= SCREENSHOT_KEYS:
        return {"runner": "screenshot_intake", "hold": "SCREENSHOT_NOT_TRANSCRIBED", "card": None, **shot}
    if sport == "NFL":
        out = _execute_nfl(doc, inputs_bytes)
    elif sport == "CFB":
        out = _execute_cfb(doc)
    elif sport == "MLB":
        out = _execute_mlb(doc)
    else:
        out = _execute_pga(doc, odds_bytes)
    return {**out, **shot} if shot else out


def _service_now():
    """Clock the service owns. Tests may replace this. Agents cannot pass one."""
    return datetime.now(timezone.utc)


def _replay_owned_by_service() -> bool:
    """True only for the service environment. Not a request field."""
    return os.environ.get("SPORTSEDGE_REPLAY") == "1"


def dispatch(sport, *, model_sha256, odds_snapshot_sha256, inputs_sha256, seed,
             odds_bytes=None, inputs_bytes=None, registry_dir=None, agent_id=None,
             agent_token=None, code_sha256=None, commit_sha=None):
    """Return the canonical receipt. A second call with the same pins reads
    the registry and does not execute again. registry_dir is not a service
    path. Passing one is a hold."""
    sport = sport.upper() if isinstance(sport, str) else ""
    base = {
        "sport": sport,
        "model_sha256": model_sha256,
        "odds_snapshot_sha256": odds_snapshot_sha256,
        "inputs_sha256": inputs_sha256,
        "seed": seed,
        "rng": "DETERMINISTIC_NO_RNG",
        "model_verified": False,
        "agent_id": agent_id,
    }
    if agent_id not in AUTHORIZED:
        return _hold("UNAUTHORIZED_AGENT", **base)
    why = _agent_failure(agent_id, agent_token)
    if why:
        return _hold(why, **base)
    if registry_dir is not None or (os.environ.get("SPORTSEDGE_ANCHOR_DIR") or "").strip():
        return _hold("CALLER_PATH_REJECTED", **base)
    layout = _service_layout()
    if layout == "unavailable":
        return _hold("ANCHOR_UNAVAILABLE", **base)
    if layout == "rejected":
        return _hold("ANCHOR_NOT_INDEPENDENT", **base)
    registry, anchor_dir = layout
    if sport not in WIRED:
        return _hold("UNKNOWN_SPORT", **base)
    if not all(_pin(x) for x in (model_sha256, odds_snapshot_sha256, inputs_sha256)):
        return _hold("MISSING_PIN", **base)
    if type(seed) is not int:
        return _hold("MISSING_SEED", **base)
    if seed != 0:
        return _hold("SEED_UNUSED", **base)
    # Failures below are not written. A later call with the real bytes must
    # still be able to execute under the same claimed pins.
    if odds_bytes is None:
        return _hold("MISSING_ODDS_BYTES", **base)
    if not isinstance(odds_bytes, (bytes, bytearray)) or _sha256(bytes(odds_bytes)) != odds_snapshot_sha256:
        return _hold("ODDS_SNAPSHOT_MISMATCH", **base)
    ok, actual = _verified_model(sport, model_sha256)
    base["model_sha256_actual"] = actual
    if not ok:
        base["model_verified"] = False
        return _hold("MODEL_PIN_MISMATCH", **base)
    if inputs_bytes is None or _sha256(bytes(inputs_bytes)) != inputs_sha256:
        return _hold("INPUTS_MISMATCH", **base)
    if _key_bytes() is None:
        return _hold("RECEIPT_KEY_UNAVAILABLE", **base)
    try:
        pinned_files = _closure_files(sport)
    except PinUnresolved:
        base["model_verified"] = False
        return _hold("CODE_PIN_UNRESOLVED", **base)
    if _dirty_pinned(pinned_files):
        base["model_verified"] = False
        return _hold("DIRTY_PINNED_TREE", **base)
    actual_code = _code_pin(sport)
    if not _pin(code_sha256) or code_sha256 != actual_code:
        base["model_verified"] = False
        base["code_sha256_actual"] = actual_code
        return _hold("CODE_PIN_MISMATCH", **base)
    actual_commit = _head_commit()
    if not (isinstance(commit_sha, str) and len(commit_sha) == 40 and commit_sha == actual_commit):
        base["model_verified"] = False
        base["commit_sha_actual"] = actual_commit
        return _hold("COMMIT_PIN_MISMATCH", **base)
    base["model_verified"] = True
    base["code_sha256"] = actual_code
    base["commit_sha"] = actual_commit
    base["key_id"] = _key_id()
    base["request_key"] = _request_key(base)
    try:
        doc = _parse(bytes(inputs_bytes))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
        doc = None
    lock = _lock(registry)
    anchor_handle = None
    try:
        try:
            anchor_handle = _lock_anchor(anchor_dir)
        except OSError:
            return _hold("ANCHOR_UNAVAILABLE", **base)
        chain = _audit_ok(registry)
        if chain == "key":
            return _hold("KEY_ID_MISMATCH", **base)
        if not chain:
            return _hold("AUDIT_CHAIN_BROKEN", **base)
        anchor = _anchor_agrees(anchor_dir, registry)
        if anchor == "key":
            return _hold("KEY_ID_MISMATCH", **base)
        if not anchor:
            return _hold("AUDIT_ANCHOR_BROKEN", **base)
        why = _freshness_failure(doc if isinstance(doc, dict) else None)
        if why:
            return _hold(why, **base)
        if _missing_stored_receipt(registry, base):
            return _hold("RECEIPT_MISSING", **base)
        if _anchor_blocks(anchor_dir, registry, base["request_key"]):
            return _hold("AUDIT_ANCHOR_BROKEN", **base)
        prior = _prior(registry, base)
        if prior is not None:
            return prior
        if _offer_blocked(registry.parent, base["request_key"]):
            return _hold("OFFER_ORPHAN", **base)
        if not _claim_pending(registry.parent, base["request_key"]):
            return _hold("OFFER_ORPHAN", **base)
        base["executed_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        def _commit(receipt):
            stored = _store(registry, anchor_dir, base, receipt)
            if isinstance(stored, dict) and stored.get("persisted"):
                _clear_pending(registry.parent, base["request_key"])
            return stored

        if doc is None:
            return _commit(_hold("INPUTS_SHAPE", persist=True, **base))
        try:
            produced = _execute(sport, doc, bytes(odds_bytes), bytes(inputs_bytes))
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            return _commit(_hold("INPUTS_SHAPE", persist=True, **base))
        offers = produced.pop("offer_rows", None)
        body = dict(base)
        body.update(produced)
        raw_offers = _offer_bytes(offers)
        key = _key_bytes()
        if raw_offers is not None and key is not None and _write_offers(registry.parent, base["request_key"], raw_offers):
            body["private_bytes_retained"] = True
            body["offers_mac"] = hmac.new(key, raw_offers, hashlib.sha256).hexdigest()
        else:
            body["private_bytes_retained"] = False
        if produced.get("hold") == "PAPER_NOT_CERTIFIED":
            reasons = ["PAPER_NOT_CERTIFIED"]
        else:
            reasons = [produced.get("hold") or "HOLD"]
        body.pop("hold", None)
        # Cross-agent acceptance block: section hashes only, for every sport (NOT_PRODUCED
        # where an engine has no card extractor yet). See sportsedge/runit/acceptance.py.
        body["acceptance"] = acceptance.fingerprint(sport, body)
        body.pop("acceptance_card", None)
        return _commit(_hold(reasons[0], persist=True, hold_reasons=reasons, **body))
    finally:
        if anchor_handle is not None:
            fcntl.flock(anchor_handle.fileno(), fcntl.LOCK_UN)
            anchor_handle.close()
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        lock.close()


def _offers_bound(path: Path, key: str) -> bool:
    """True when the private file matches the receipt MAC. The price is not returned."""
    try:
        doc = json.loads(path.read_bytes().decode())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    if not isinstance(doc, dict):
        return False
    mac = doc.get("offers_mac")
    retained = doc.get("private_bytes_retained") is True
    offer = path.parent.parent / "offers" / key
    exists = offer.is_file()
    if not isinstance(mac, str):
        return not retained and not exists
    key_bytes = _key_bytes()
    if key_bytes is None or not exists:
        return False
    try:
        raw = offer.read_bytes()
    except OSError:
        return False
    expected = hmac.new(key_bytes, raw, hashlib.sha256).hexdigest()
    return len(mac) == len(expected) and hmac.compare_digest(mac, expected)


def _receipt_signature_ok(path: Path, request_key: str, executor) -> bool:
    """True when the file is the signed receipt for this stored request. No body is returned."""
    try:
        got = json.loads(path.read_bytes().decode())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    if not isinstance(got, dict) or got.get("key_id") != _key_id():
        return False
    mac = got.get("receipt_mac")
    if _key_bytes() is None or not isinstance(mac, str):
        return False
    expected = _mac(got)
    if len(mac) != len(expected) or not hmac.compare_digest(mac, expected):
        return False
    if path.name != request_key or got.get("request_key") != request_key:
        return False
    if got.get("agent_id") != executor or executor not in AUTHORIZED:
        return False
    try:
        bound = _request_key(got)
    except (KeyError, TypeError):
        return False
    return bound == request_key


def _audit_hold(reason):
    return {
        "status": "HOLD",
        "hold_reasons": [reason],
        "official_counted": 0,
        "approved_stake_u": 0,
        "card": None,
        "persisted": False,
        "certified": False,
    }


def _shared_lock(directory: Path):
    path = directory / ".lock"
    if not path.is_file():
        return None
    fd = os.open(path, os.O_RDWR)
    fcntl.flock(fd, fcntl.LOCK_SH)
    return os.fdopen(fd, "a+")


def audit_registry(agent_id=None, agent_token=None):
    """Read the service audit. Do not execute, write, or return a receipt body.

    A clean report requires an authorized caller, a receipt key, a valid audit
    chain, an anchor that lists every stored request, and a signature on every
    stored receipt. Anything short of that is a hold, not a verdict.
    """
    if agent_id not in AUDIT_AGENTS:
        return _audit_hold("UNAUTHORIZED_AUDIT_AGENT")
    why = _audit_failure(agent_id, agent_token)
    if why:
        return _audit_hold(why)
    if _key_bytes() is None:
        return _audit_hold("RECEIPT_KEY_UNAVAILABLE")
    layout = _service_layout()
    if layout == "unavailable":
        return _audit_hold("AUDIT_STORE_UNAVAILABLE")
    if layout == "rejected":
        return _audit_hold("ANCHOR_NOT_INDEPENDENT")
    registry, anchor = layout
    registry_lock = anchor_lock = None
    try:
        try:
            registry_lock = _shared_lock(registry)
            anchor_lock = _shared_lock(anchor)
        except OSError:
            return _audit_hold("AUDIT_STORE_UNAVAILABLE")
        chain = _audit_ok(registry)
        if chain == "key":
            return _audit_hold("KEY_ID_MISMATCH")
        if not chain:
            return _audit_hold("AUDIT_CHAIN_BROKEN")
        agreed = _anchor_agrees(anchor, registry)
        if agreed == "key":
            return _audit_hold("KEY_ID_MISMATCH")
        if not agreed:
            return _audit_hold("AUDIT_ANCHOR_BROKEN")
        loaded = _load_anchor(anchor)
        stored_keys = _stored_request_keys(registry)
        if isinstance(loaded, list) and loaded and not stored_keys:
            return _audit_hold("AUDIT_ANCHOR_ORPHAN")
        stored = {}
        for line in _audit_lines(registry):
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                return _audit_hold("AUDIT_CHAIN_BROKEN")
            if event.get("kind") != "STORED" or not isinstance(event.get("request_key"), str):
                continue
            key = event["request_key"]
            agent = event.get("agent_id")
            if key in stored and stored[key] != agent:
                return _audit_hold("AUDIT_EVIDENCE_CORRUPT")
            stored.setdefault(key, agent)
        allowed = {".lock", "audit.jsonl", "audit.head"}
        for item in registry.iterdir():
            if not item.is_file() or item.name in allowed:
                continue
            if item.name not in stored:
                return _audit_hold("AUDIT_EVIDENCE_CORRUPT")
        for key, executor in stored.items():
            path = registry / key
            if not path.is_file():
                return _audit_hold("AUDIT_RECEIPT_MISSING")
            if not _receipt_signature_ok(path, key, executor):
                return _audit_hold("AUDIT_EVIDENCE_CORRUPT")
            if not _offers_bound(path, key):
                return _audit_hold("AUDIT_OFFER_MISMATCH")
        offers = registry.parent / "offers"
        if offers.is_dir():
            for item in offers.iterdir():
                if not item.is_file():
                    continue
                name = item.name[:-8] if item.name.endswith(".pending") else item.name
                if item.name.endswith(".pending"):
                    return _audit_hold("AUDIT_OFFER_ORPHAN" if name not in stored else "AUDIT_OFFER_PENDING")
                if name not in stored:
                    return _audit_hold("AUDIT_OFFER_ORPHAN")
        return {
            "status": "REPORT",
            "hold_reasons": [],
            "official_counted": 0,
            "approved_stake_u": 0,
            "card": None,
            "persisted": False,
            "certified": False,
            "self_certification": False,
            "evidence": "CLEAN",
            "stored_receipts": len(stored),
            "verified_receipts": len(stored),
        }
    finally:
        for handle in (anchor_lock, registry_lock):
            if handle is not None:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                handle.close()


def _freshness_failure(doc):
    """Return a hold reason, or None when the service allows the call.

    The window and the clock are not request fields. SPORTSEDGE_REPLAY=1 is
    the only skip, and only the service process may set it.
    """
    if _replay_owned_by_service():
        return None
    now = _service_now()
    if not isinstance(now, datetime) or now.tzinfo is None:
        return "FRESHNESS_EVIDENCE_MISSING"
    if not isinstance(doc, dict) or "captured_utc" not in doc:
        return "FRESHNESS_EVIDENCE_MISSING"
    try:
        captured = _when(doc["captured_utc"])
    except (ValueError, TypeError, OSError):
        return "FRESHNESS_EVIDENCE_MISSING"
    if captured.tzinfo is None:
        return "FRESHNESS_EVIDENCE_MISSING"
    age = (now - captured).total_seconds()
    if age < 0 or age > FRESHNESS_MAX_AGE_SECONDS:
        if age < 0:
            return "FRESHNESS_EVIDENCE_MISSING"
        return "STALE_CAPTURE"
    return None


def _lock(registry: Path):
    handle = open(registry / ".lock", "a+")
    fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
    return handle


def _quarantine(registry: Path, path: Path, base: dict, kind: str):
    dest_dir = registry / "quarantine"
    dest_dir.mkdir(mode=0o700, exist_ok=True)
    dest = dest_dir / (path.name + "." + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    os.replace(path, dest)
    os.chmod(dest, 0o600)
    _audit(registry, {"kind": kind, "sport": base.get("sport"), "agent_id": base.get("agent_id"),
                      "request_key": base.get("request_key")})


def _stored_executor(registry: Path, request_key: str):
    """Agent on the first STORED audit line. None when it is missing or repeated differently."""
    executor = None
    for line in _audit_lines(registry):
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            return None
        if event.get("kind") != "STORED" or event.get("request_key") != request_key:
            continue
        agent = event.get("agent_id")
        if executor is None:
            executor = agent
        elif agent != executor:
            return None
    return executor


def _as_duplicate(loaded: dict, base: dict, registry: Path):
    """Return the stored receipt and record who read it. Do not change who executed it."""
    executor = loaded.get("agent_id")
    reader = base.get("agent_id")
    recorded = _stored_executor(registry, base.get("request_key"))
    if executor not in AUTHORIZED or reader not in AUTHORIZED or recorded != executor:
        _audit(registry, {
            "kind": "IDENTITY_MISMATCH",
            "sport": base.get("sport"),
            "agent_id": reader if isinstance(reader, str) else None,
            "executor_agent_id": executor if isinstance(executor, str) else None,
            "reader_agent_id": reader if isinstance(reader, str) else None,
            "request_key": base.get("request_key"),
        })
        return _hold("RECEIPT_IDENTITY_MISMATCH", **base)
    out = dict(loaded)
    out["duplicate"] = True
    out["reader_agent_id"] = reader
    out["official_counted"] = 0
    out["approved_stake_u"] = 0
    _audit(registry, {
        "kind": "DUPLICATE",
        "sport": base.get("sport"),
        "agent_id": executor,
        "executor_agent_id": executor,
        "reader_agent_id": reader,
        "request_key": base.get("request_key"),
    })
    return out


def _prior(registry: Path, base: dict):
    path = registry / base["request_key"]
    if not path.exists():
        return None
    loaded = _load_authenticated(path, base)
    if loaded == "KEY":
        return _hold("KEY_ID_MISMATCH", **base)
    if loaded is None:
        _quarantine(registry, path, base, "REGISTRY_TAMPER")
        return None
    return _as_duplicate(loaded, base, registry)


def _offer_paths(root: Path, request_key: str):
    directory = root / "offers"
    return directory / (request_key + ".pending"), directory / request_key


def _offer_blocked(root: Path, request_key: str) -> bool:
    """True when a sidecar already exists and must not be rewritten or ignored."""
    if not isinstance(request_key, str) or "/" in request_key or request_key.startswith("."):
        return True
    pending, priced = _offer_paths(root, request_key)
    return pending.exists() or priced.exists()


def _claim_pending(root: Path, request_key: str) -> bool:
    """Durable claim before the worker runs. No prices are written here."""
    if not isinstance(request_key, str) or "/" in request_key or request_key.startswith("."):
        return False
    directory = root / "offers"
    try:
        directory.mkdir(mode=0o700, exist_ok=True)
        os.chmod(directory, 0o700)
        fd = os.open(directory / (request_key + ".pending"), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            os.write(fd, b"pending\n")
        finally:
            os.close(fd)
    except OSError:
        return False
    return True


def _clear_pending(root: Path, request_key: str) -> None:
    pending, _priced = _offer_paths(root, request_key)
    try:
        pending.unlink()
    except OSError:
        return


def _offer_bytes(offers):
    """Canonical priced rows, or None. This is not written into the receipt."""
    if not isinstance(offers, list) or not offers:
        return None
    clean = []
    for row in offers:
        if not isinstance(row, dict):
            return None
        if "price_a" in row or "price_b" in row:
            game_id, market = row.get("game_id"), row.get("market")
            price_a, price_b = row.get("price_a"), row.get("price_b")
            if not isinstance(game_id, str) or not game_id or not isinstance(market, str) or not market:
                return None
            if (isinstance(price_a, bool) or not isinstance(price_a, int) or abs(price_a) < 100
                    or isinstance(price_b, bool) or not isinstance(price_b, int) or abs(price_b) < 100):
                return None
            line = row.get("line")
            if line is not None and (isinstance(line, bool) or not isinstance(line, (int, float)) or line != line):
                return None
            # The line is part of the key: two alternate lines of one market are two offers.
            clean.append({"game_id": game_id, "market": market, "line": line,
                          "price_a": price_a, "price_b": price_b})
            continue
        odds = row.get("odds")
        if isinstance(odds, bool) or not isinstance(odds, int):
            return None
        item = {"odds": odds}
        for key in ("game", "market", "selection"):
            value = row.get(key)
            if not isinstance(value, str) or not value:
                return None
            item[key] = value
        clean.append(item)
    return _canonical(clean)


def _write_offers(root: Path, request_key: str, raw: bytes) -> bool:
    """Keep priced rows off the receipt. The file is not returned to the caller."""
    if not isinstance(raw, bytes) or not isinstance(request_key, str) or "/" in request_key or request_key.startswith("."):
        return False
    directory = root / "offers"
    try:
        directory.mkdir(mode=0o700, exist_ok=True)
        os.chmod(directory, 0o700)
        fd = os.open(directory / request_key, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            os.write(fd, raw)
        finally:
            os.close(fd)
    except OSError:
        return False
    return True


def _store(registry: Path, anchor_dir: Path, base: dict, receipt: dict) -> dict:
    noted = _anchor_note(anchor_dir, base["request_key"])
    if noted == "key":
        return _hold("KEY_ID_MISMATCH", **base)
    if not noted:
        return _hold("AUDIT_ANCHOR_BROKEN", **base)
    path = registry / base["request_key"]
    raw = _canonical(receipt)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        loaded = _load_authenticated(path, base)
        if loaded == "KEY":
            return _hold("KEY_ID_MISMATCH", **base)
        if loaded is None:
            _quarantine(registry, path, base, "REGISTRY_TAMPER")
            return _store(registry, anchor_dir, base, receipt)
        return _as_duplicate(loaded, base, registry)
    try:
        os.write(fd, raw)
    finally:
        os.close(fd)
    _audit(registry, {
        "kind": "STORED",
        "sport": base.get("sport"),
        "agent_id": base.get("agent_id"),
        "result_sha256": receipt.get("result_sha256"),
        "code_sha256": base.get("code_sha256"),
        "commit_sha": base.get("commit_sha"),
        "request_key": base.get("request_key"),
        "executed_at": receipt.get("executed_at"),
    })
    stored = dict(receipt)
    stored["duplicate"] = False
    return stored


def _bound(got: dict, base: dict) -> bool:
    for field in ("sport", "model_sha256", "odds_snapshot_sha256", "inputs_sha256", "seed",
                  "code_sha256", "commit_sha", "request_key"):
        if got.get(field) != base.get(field):
            return False
    return got.get("request_key") == base.get("request_key")


def _load_authenticated(path: Path, base: dict):
    try:
        got = json.loads(path.read_bytes().decode())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(got, dict) or got.get("key_id") != _key_id():
        return "KEY"
    mac = got.get("receipt_mac")
    if _key_bytes() is None or not isinstance(mac, str):
        return None
    expected = _mac(got)
    if len(mac) != len(expected) or not hmac.compare_digest(mac, expected):
        return None
    if path.name != base.get("request_key") or not _bound(got, base):
        return None
    return got


def _missing_stored_receipt(registry: Path, base: dict) -> bool:
    """True when the audit says this request was stored and the file is gone.

    That is not a license to execute again. The hold stays until the original
    receipt is present and verifies, or a separately authorized recovery is
    recorded outside this path.
    """
    path = registry / base["request_key"]
    if path.exists() or not _audit_has(registry, "STORED", base["request_key"]):
        return False
    _audit(registry, {"kind": "RECEIPT_MISSING", "sport": base.get("sport"),
                      "agent_id": base.get("agent_id"), "request_key": base.get("request_key")})
    return True


def _audit_has(registry: Path, kind: str, request_key: str) -> bool:
    path = registry / "audit.jsonl"
    if not path.exists():
        return False
    for line in path.read_bytes().splitlines():
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            return False
        if event.get("kind") == kind and event.get("request_key") == request_key:
            return True
    return False


def _audit_lines(registry: Path) -> list:
    path = registry / "audit.jsonl"
    if not path.exists():
        return []
    return [line for line in path.read_bytes().splitlines() if line]


def _write_audit_head(registry: Path, lines: list):
    last = lines[-1] if lines else b""
    body = {"n": len(lines), "last": _sha256(last), "key_id": _key_id()}
    body["mac"] = hmac.new(_key_bytes(), _canonical(body), hashlib.sha256).hexdigest()
    path = registry / "audit.head"
    fd = os.open(path, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    try:
        os.write(fd, _canonical(body))
    finally:
        os.close(fd)


def _audit_ok(registry: Path) -> bool:
    lines = _audit_lines(registry)
    head_path = registry / "audit.head"
    if not lines and not head_path.exists():
        return True
    if not lines or not head_path.exists():
        return False
    previous = b""
    for line in lines:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            return False
        kid = event.get("key_id")
        if isinstance(kid, str) and kid and kid != _key_id():
            return "key"
        if kid != _key_id():
            return False
        if event.get("prev") != _sha256(previous):
            return False
        mac = event.get("mac")
        payload = {key: value for key, value in event.items() if key != "mac"}
        expected = hmac.new(_key_bytes(), _canonical(payload), hashlib.sha256).hexdigest()
        if not isinstance(mac, str) or len(mac) != len(expected) or not hmac.compare_digest(mac, expected):
            return False
        previous = line
    try:
        head = json.loads(head_path.read_bytes().decode())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    if not isinstance(head, dict):
        return False
    kid = head.get("key_id")
    if isinstance(kid, str) and kid and kid != _key_id():
        return "key"
    if kid != _key_id():
        return False
    mac = head.get("mac")
    payload = {key: value for key, value in head.items() if key != "mac"}
    expected = hmac.new(_key_bytes(), _canonical(payload), hashlib.sha256).hexdigest()
    if not isinstance(mac, str) or len(mac) != len(expected) or not hmac.compare_digest(mac, expected):
        return False
    if head.get("n") != len(lines) or head.get("last") != _sha256(lines[-1]):
        return False
    return True


def _audit(registry: Path, event: dict):
    path = registry / "audit.jsonl"
    lines = _audit_lines(registry)
    previous = lines[-1] if lines else b""
    event = dict(event)
    event["at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    event["prev"] = _sha256(previous)
    event["key_id"] = _key_id()
    event["mac"] = hmac.new(_key_bytes(), _canonical(event), hashlib.sha256).hexdigest()
    fd = os.open(path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
    try:
        os.write(fd, _canonical(event) + b"\n")
    finally:
        os.close(fd)
    _write_audit_head(registry, _audit_lines(registry))


def _service_root() -> Path:
    """One store for this user, outside every checkout. Not HOME."""
    return Path(pwd.getpwuid(os.getuid()).pw_dir) / ".local" / "share" / "sportsedge" / "runit"


def _anchor_rejected(registry: Path, anchor: Path) -> bool:
    registry = registry.resolve()
    anchor = anchor.resolve()
    return anchor == registry or registry in anchor.parents or anchor in registry.parents


def _service_layout():
    """Use the operator's store. Never create it."""
    root = _service_root()
    registry = root / "registry"
    anchor = root / "anchor"
    try:
        if not registry.is_dir() or not anchor.is_dir():
            return "unavailable"
        if _anchor_rejected(registry, anchor):
            return "rejected"
        if registry.stat().st_mode & 0o077 or anchor.stat().st_mode & 0o077:
            return "rejected"
    except OSError:
        return "unavailable"
    return registry.resolve(), anchor.resolve()


def _lock_anchor(directory: Path):
    fd = os.open(directory / ".lock", os.O_CREAT | os.O_RDWR, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    return os.fdopen(fd, "a+")


def _anchor_file(directory: Path) -> Path:
    return directory / "requests.anchor"


def _stored_request_keys(registry: Path):
    keys = []
    for line in _audit_lines(registry):
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            return None
        if event.get("kind") == "STORED" and isinstance(event.get("request_key"), str):
            keys.append(event["request_key"])
    return keys


def _load_anchor(directory: Path):
    path = _anchor_file(directory)
    if not path.exists():
        return None
    try:
        doc = json.loads(path.read_bytes().decode())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    if not isinstance(doc, dict):
        return False
    kid = doc.get("key_id")
    if isinstance(kid, str) and kid and kid != _key_id():
        return "key"
    if kid != _key_id():
        return False
    mac = doc.get("mac")
    payload = {key: value for key, value in doc.items() if key != "mac"}
    expected = hmac.new(_key_bytes(), _canonical(payload), hashlib.sha256).hexdigest()
    if not isinstance(mac, str) or len(mac) != len(expected) or not hmac.compare_digest(mac, expected):
        return False
    keys = doc.get("request_keys")
    if not isinstance(keys, list) or any(type(key) is not str for key in keys):
        return False
    return keys


def _write_anchor(directory: Path, keys: list):
    body = {"request_keys": list(keys), "key_id": _key_id()}
    body["mac"] = hmac.new(_key_bytes(), _canonical(body), hashlib.sha256).hexdigest()
    path = _anchor_file(directory)
    temporary = path.with_name(path.name + ".tmp")
    fd = os.open(temporary, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    try:
        os.write(fd, _canonical(body))
    finally:
        os.close(fd)
    os.replace(temporary, path)
    os.chmod(path, 0o600)


def _anchor_agrees(directory: Path, registry: Path):
    """True when every local STORED key is in the operator anchor.

    The anchor may also list requests from other registries. A local key that
    the anchor does not list is a broken record.
    """
    loaded = _load_anchor(directory)
    if loaded == "key" or loaded is False:
        return loaded
    stored = _stored_request_keys(registry)
    if stored is None:
        return False
    if loaded is None:
        return not stored
    return all(key in loaded for key in stored)


def _anchor_blocks(directory: Path, registry: Path, request_key: str) -> bool:
    """True when this request was anchored and its receipt is not here."""
    loaded = _load_anchor(directory)
    if not isinstance(loaded, list) or request_key not in loaded:
        return False
    return not (registry / request_key).exists()


def _anchor_note(directory: Path, request_key: str):
    loaded = _load_anchor(directory)
    if loaded == "key" or loaded is False:
        return loaded
    keys = list(loaded or [])
    if request_key not in keys:
        keys.append(request_key)
    _write_anchor(directory, keys)
    return True
