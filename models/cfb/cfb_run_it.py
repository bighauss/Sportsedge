#!/usr/bin/env python3
"""CFB RUN IT: capture -> SportsEdge CFB model -> ranked card.

Runs the existing, unmodified model in models/cfb/sportsedge_cfb_model.py on
live CFBD season data plus a user-supplied DraftKings line intake JSON.

Fail-closed rules (a game or market is WITHHELD with a reason, never estimated):
  * CFBD_API_KEY missing                  -> whole run exits 2 before any request
  * team not in CFBD advanced stats       -> game withheld
  * game already kicked off at run time   -> game withheld (stale line)
  * no live forecast for an outdoor venue -> game withheld
  * injury intake missing                 -> run exits 2 unless --allow-no-injury-feed,
                                             and then every game says "injuries: none supplied"
  * prop player not uniquely matched to CFBD season stats for that game -> prop withheld
DraftKings milestone props are one-sided (over only). The offer and any
model forecast are retained in prop_coverage. The quoted implied probability
includes vig, and these rows are ineligible for ranking and grading.
Keys are never printed; raw captures are written only to --private-dir.
"""
from __future__ import annotations
import argparse, ast, datetime as dt, email.utils, hashlib, json, math, os, re, subprocess, sys, unicodedata, urllib.request, urllib.parse, uuid
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sportsedge_cfb_model as M  # production model, imported unchanged
import cfb_injury_intake as INJ
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
import owner_price_scope as OS  # noqa: E402
import cfb_alt_lines as ALT  # noqa: E402  alt spreads/totals (owner approval Dec 17 2026)

# Owner scope (relayed Dec 12 2026): CFB player props are not priced; MLs only -179..+199;
# no play longer than +250. Only the prop-mechanics tests opt back in to props.
PRICE_CFB_PROPS = False
APPLY_OWNER_PRICE_SCOPE = True   # only the paper-card parity tests turn this off
NO_PROPS_REASON = "OWNER_RULE_NO_CFB_PROPS: player props are not priced"


# Main-quote admission, same rules as CBB main_quote_sanity (models/cbb/cbb_run_it.py): an intake
# price that is not valid American odds, or a pair with an impossible no-vig sum, is withheld with
# a named reason before the frozen pricer sees it (a 0 used to crash the whole run, -50 was priced).
MAX_ABS_PRICE = 5000
OVERROUND_RANGE = (-0.005, 0.25)
QUOTE_PAIRS = (("ML", "homeMoneyline", "awayMoneyline"), ("Spread", "spreadHomeOdds", "spreadAwayOdds"),
               ("Total", "overOdds", "underOdds"), ("{H} TT", "homeTTOver", "homeTTUnder"),
               ("{A} TT", "awayTTOver", "awayTTUnder"), ("1H Total", "h1Over", "h1Under"),
               ("1H Spread", "h1HomeOdds", "h1AwayOdds"))


def _american(v):
    if isinstance(v, bool) or v is None:
        raise ValueError
    if isinstance(v, float):
        if v != int(v):
            raise ValueError
        v = int(v)
    a = int(str(v).strip())
    if abs(a) < 100:
        raise ValueError
    return a


def quote_sanity(pa, pb):
    """Reason code if this two-sided quote must not be priced, else None. Never looks at the model."""
    try:
        a, b = _american(pa), _american(pb)
    except (TypeError, ValueError, OverflowError):     # OverflowError: JSON Infinity price
        return "INVALID_PRICE: quote price not valid American odds"
    if abs(a) > MAX_ABS_PRICE or abs(b) > MAX_ABS_PRICE:
        return "IMPLAUSIBLE_PRICE_MAGNITUDE: implausible quote price magnitude"
    over = M.imp(a) + M.imp(b) - 1
    if not OVERROUND_RANGE[0] <= over <= OVERROUND_RANGE[1]:
        return f"NOVIG_SUM_OUT_OF_RANGE: quote overround {over:.3f}"
    return None


QUOTE_LINE = {"spreadHomeOdds": "spread", "h1HomeOdds": "h1Spread", "overOdds": "overUnder", "h1Over": "h1Total",
              "homeTTOver": "homeTT", "awayTTOver": "awayTT"}


def _line_number(v, signed):
    """The line as a number on DK's half-point grid (a total must be positive), else ValueError."""
    if isinstance(v, bool):
        raise ValueError
    x = float(v)
    if not math.isfinite(x) or x * 2 != int(x * 2) or (x <= 0 and not signed):
        raise ValueError
    return x if isinstance(v, str) else v


# DK is compared with DK here, never with the model. The probability bound is the ladder's (ALT.MAX_OFF_MAIN);
# in 2,192 archived games with both markets it is crossed twice.
SIDE_MIN_PTS, SIDE_MIN_P, MAX_TT_OFF_SPREAD = 1.5, 0.05, 6.0


def side_conflicts(q):
    """{market: reason} for admitted markets of one game that cannot all be listed from the same side."""
    have = lambda *ks: all(q.get(k) is not None for k in ks)
    out = {}
    p = M.novig(q["homeMoneyline"], q["awayMoneyline"])[0] if have("homeMoneyline", "awayMoneyline") else None
    s = q["spread"] if have("spread", "spreadHomeOdds", "spreadAwayOdds") else None
    h = q["h1Spread"] if have("h1Spread", "h1HomeOdds", "h1AwayOdds") else None
    against_ml = lambda x: abs(x) >= SIDE_MIN_PTS and abs(p - 0.5) >= SIDE_MIN_P and (x > 0) == (p > 0.5)
    if s is not None and p is not None and (against_ml(s) or abs(M.pgt(-s, 0, M.SD_MARGIN) - p) > ALT.MAX_OFF_MAIN):
        why = "MARKETS_DISAGREE: the spread and the moneyline do not name the same favorite at a similar strength"
        return {"Spread": why, "ML": why, **({"1H Spread": why} if h is not None else {})}
    if h is not None and (against_ml(h) if p is not None else
                          s is not None and min(abs(h), abs(s)) >= SIDE_MIN_PTS and (h > 0) != (s > 0)):
        out["1H Spread"] = "MARKETS_DISAGREE: the first-half spread favors the other team"
    if s is not None and have("homeTT", "awayTT", "homeTTOver", "homeTTUnder", "awayTTOver", "awayTTUnder") \
            and abs(q["homeTT"] - q["awayTT"] + s) > MAX_TT_OFF_SPREAD:
        out["{H} TT"] = out["{A} TT"] = "MARKETS_DISAGREE: the two team totals do not fit the spread"
    return out


def admit_quotes(line, label):
    """Copy of line with refused quotes blanked (the pricer skips them), plus named withholds. Numbers
    written as text ("-110", "+3.5") are admitted as numbers, so the card holds what it renders."""
    out, refused = dict(line), []
    for market, ka, kb in QUOTE_PAIRS:
        kl = QUOTE_LINE.get(ka)
        have = [line.get(k) is not None for k in (ka, kb, kl) if k]
        if not any(have):
            continue
        why = quote_sanity(line[ka], line[kb]) if all(have) else "INCOMPLETE_QUOTE: a price or the line is missing"
        if not why:
            out[ka], out[kb] = _american(line[ka]), _american(line[kb])
            if kl and line.get(kl) is not None:
                try:
                    out[kl] = _line_number(line[kl], kl in ("spread", "h1Spread"))
                except (TypeError, ValueError, OverflowError):
                    why = "INVALID_LINE: line is not a usable number"
        if why:
            out[ka] = out[kb] = None
            refused.append((label, f"{market.format(H=line['homeTeam'], A=line['awayTeam'])}: {why}"))
    conflicts = side_conflicts(out)
    for market, ka, kb in QUOTE_PAIRS:
        if market in conflicts:
            out[ka] = out[kb] = None
            refused.append((label, f"{market.format(H=line['homeTeam'], A=line['awayTeam'])}: {conflicts[market]}"))
    return out, refused


# Owner rulings Dec 12 2026 (#687). Lane caps: at most 3 ranked plays per game and one position per
# (game, cluster); the cluster is the frozen model's own correlation signal. Bowl Overs: every Over
# lean in a postseason game is BIAS_SUSPECT_431 (#431 totals bias; model +7.75 pts vs DK on the
# Dec 12 bowl slate) and is not shipped as a ranked edge until a preregistered fix earns its way in.
MAX_PLAYS_PER_GAME = 3
BIAS_431_REASON = ("BIAS_SUSPECT_431: bowl Over lean; the model's totals run high vs DK (#431), "
                   "so this is not an edge")


def bowl_over_bias(card, bowl_ids):
    kept, refused = [], []
    for r in card:
        if r.get("gameId") in bowl_ids and r.get("direction") == "over":
            refused.append((r["game"], f"{r['market']} {r['pick']}: {BIAS_431_REASON}"))
        else:
            kept.append(r)
    return kept, refused


# RISK_POLICY.md: a model/market disagreement over 12 percentage points, raw or after the blend, is HOLD.
# The raw gap is always the larger one, so testing it covers both.
MAX_MODEL_MARKET_GAP = 0.12


def gap_hold(card):
    kept, refused = [], []
    for r in card:
        push = r.get("p_push") or 0.0
        if r.get("p_model") is None or r.get("p_market") is None or not 0 <= push < 1:
            refused.append((r["game"], f"{r['market']} {r['pick']}: HOLD_GAP_UNKNOWN: row has no probabilities"))
            continue
        gap = abs(r["p_model"] / (1 - push) - r["p_market"])     # the no-vig price is a chance given no push
        if gap <= MAX_MODEL_MARKET_GAP + 1e-9:
            kept.append(r)
        else:
            refused.append((r["game"], f"{r['market']} {r['pick']}: HOLD_GAP_OVER_12: raw model p {r['p_model']:.3f} "
                                       f"vs no-vig {r['p_market']:.3f}"))
    return kept, refused


# Owner, Dec 21 and Dec 26 2026: every moneyline is priced and graded, but a moneyline is shown as a play
# only inside -179..+199 ("I'm never really gonna be +300 Moneyline dog or a -200 favorite"). This is a
# card hold on the play's own price; pricing and grading are unchanged (Ruling B keeps moneyline=False there).
ML_BAND_CARD_REASON = ("OWNER_ML_BAND_CARD: moneyline outside -179..+199 is priced and graded, "
                       "but not shown as a play")


def ml_band_hold(card):
    kept, refused = [], []
    for r in card:
        if r.get("market") == "ML" and OS.refusal([r.get("odds")], moneyline=True) == OS.ML_REASON:
            refused.append((r["game"], f"{r['market']} {r['pick']} {r.get('odds')}: {ML_BAND_CARD_REASON}"))
        else:
            kept.append(r)
    return kept, refused


def is_alt(r):
    return str(r.get("market") or "").startswith("Alt ")


def _alt_group(r):
    """(game, SIDE|PTS) without the side, so opposite sides of one market share it."""
    return r.get("gameId"), str(r.get("signal") or "").split("|")[1:2]


def lane_caps(card):
    """card is ranked best-first. Re-ranks the kept rows; refused rows carry a named reason."""
    kept, refused, seen, per_game = [], [], set(), {}
    for r in card:
        cluster = (r.get("gameId"), r.get("signal"))
        if cluster in seen:
            refused.append((r["game"], f"{r['market']} {r['pick']}: STACK_CAP_CLUSTER: same game and cluster "
                                       "as a higher-ranked play")); continue
        if any(_alt_group(k) == _alt_group(r) and (is_alt(k) or is_alt(r)) for k in kept):
            refused.append((r["game"], f"{r['market']} {r['pick']}: STACK_CAP_ALT: an alternate line cannot share "
                                       "a game's side or points group with another play")); continue
        if per_game.get(r.get("gameId"), 0) >= MAX_PLAYS_PER_GAME:
            refused.append((r["game"], f"{r['market']} {r['pick']}: STACK_CAP_GAME: game already has "
                                       f"{MAX_PLAYS_PER_GAME} ranked plays")); continue
        seen.add(cluster); per_game[r.get("gameId")] = per_game.get(r.get("gameId"), 0) + 1
        kept.append(r)
    for i, r in enumerate(kept, 1):
        r["rank"] = i; r["stack_flag"] = ""      # one position per cluster: no stacks remain
    return kept, refused


def apply_owner_price_scope(rows):
    """Refuse whole two-sided quotes (grouped by game and market) that break the owner scope.

    Ruling B (Dec 15 2026, INTEGRATION_ORDER.md SS4): the Dec 12 ML band
    (-179..+199) was a pricing-scope rule and fell with the Dec 13/14
    all-markets restoration, so the ML_BAND refusal is no longer applied
    here (moneyline=False). Only the +250 cap survives, checked inside
    OS.refusal for every market; the delivered-card +250 presentation cap
    is a separate, still-standing rule and is untouched.
    RECONSTRUCTED locally; not the original reviewed commit.
    """
    groups = {}
    for r in rows:
        groups.setdefault((r.get("gameId"), r.get("market")), []).append(r)
    kept, refused = [], []
    for (_, market), rs in groups.items():
        why = OS.refusal([r.get("odds") for r in rs], moneyline=False)
        if why:
            refused.append((rs[0].get("game"), f"{market}: {why}"))
        else:
            kept += rs
    return kept, refused

CT = ZoneInfo("America/Chicago")
MODEL_SHA256_PIN = "1f24cf1a925147a1601d0ba2f04ada30c4cf25173ab6df73bcb16016cff735be"  # exact file bytes (owner: keep)

LEGACY_INPUT_STAMP = "LEGACY_INPUTS_POINT_IN_TIME_GUARDS_BYPASSED"

# ---------------------------------------------------------------- lineage (audit F2)
RUNNER_ID = "cfb_run_it"
RUNNER_VERSION = "1"
LINEAGE_FIELDS = ("runner_id", "runner_version", "git_sha", "run_id", "forecast_created_at",
                  "forecast_cutoff_utc", "cutoff_source", "model_file_sha256", "input_sha256",
                  "ctx_inputs_sha256", "runner_sha256", "picks_adapter_sha256",
                  "challenger_sha256", "injury_intake_sha256", "code_sha256", "code_graph_sha256")
RUNNER_FILE = os.path.abspath(__file__)
_SELF_FILE = RUNNER_FILE
PICKS_ADAPTER_FILE = os.path.join(os.path.dirname(RUNNER_FILE), "cfb_run_it_picks.py")
CHALLENGER_FILE = os.path.join(os.path.dirname(RUNNER_FILE), "cfb_push_challenger.py")
INJURY_INTAKE_FILE = os.path.join(os.path.dirname(RUNNER_FILE), "cfb_injury_intake.py")

def _git_sha():
    """Commit identity comes from the repository itself. An environment claim
    (SPORTSEDGE_GIT_SHA) is corroboration only: it must agree with the
    checked-out HEAD, and it never suffices on its own -- otherwise any
    caller could stamp any reviewed identity onto unreviewed code.
    GITHUB_SHA is deliberately NOT a claim: it is the Actions platform's
    workflow-run SHA (for pull_request events, the synthetic merge commit),
    while this repo's workflows check out the PR head -- the two legitimately
    differ, and treating it as a claim fails lineage closed in every CI run."""
    claimed = {os.environ.get(v, "").strip() for v in ("SPORTSEDGE_GIT_SHA",)}
    claimed.discard("")
    try:
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        r = subprocess.run(["git", "-C", root, "rev-parse", "HEAD"],
                           capture_output=True, text=True, timeout=5)
        head = r.stdout.strip() or None
    except Exception:
        head = None
    if claimed and (head is None or claimed != {head}):
        return None
    return head

def _sha256_file(path):
    return sha256(open(path, "rb").read())

# ---------------------------------------------------------------- code graph (audit C2)
def _resolve_local_module(name, base_dir, root):
    """The file backing a dotted module name, searching the importing file's
    directory then the repo root; None when no local file backs the name.

    RECONSTRUCTED merge glue: main loads owner_price_scope by inserting
    models/common on sys.path (`import owner_price_scope`). The PR lineage
    walk only searched the importer directory and the repo root, so that
    local module raised LINEAGE_CODE_GRAPH_UNRESOLVED. Search models/common
    last so the same file the runtime imports is bound in the code graph.
    """
    parts = name.split(".")
    bases = (base_dir, root, os.path.normpath(os.path.join(base_dir, "..", "common")))
    for base in bases:
        p = os.path.join(base, *parts) + ".py"
        if os.path.isfile(p):
            return p
        p = os.path.join(base, *parts, "__init__.py")
        if os.path.isfile(p):
            return p
    return None

def _is_package_dir(name, base_dir, root):
    parts = name.split(".")
    return any(os.path.isdir(os.path.join(base, *parts)) for base in (base_dir, root))

def _module_imports(path):
    """Every module name a source file imports: top-level and function-level
    import statements (including from-imports, expanded to submodule names)
    and string-literal __import__ calls."""
    tree = ast.parse(open(path, "rb").read())
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                names.add(node.module)
                names.update(f"{node.module}.{a.name}" for a in node.names)
            else:
                names.update(a.name for a in node.names)
        elif isinstance(node, ast.Call) and getattr(node.func, "id", None) == "__import__" \
                and node.args and isinstance(node.args[0], ast.Constant) \
                and isinstance(node.args[0].value, str):
            names.add(node.args[0].value)
    return names

def _closure_paths():
    """{path: sha256} for every local module in the emission path's import
    closure. The set is DERIVED, not hand-listed: an AST walk over the actual
    import statements of the runner and the picks adapter, followed
    transitively (the walk reaches the model, the injury intake, the
    challenger, and -- through the runner's ledger path -- the ledger and the
    capture store). Completeness: any non-stdlib import in the closure must
    resolve to a local file or the lineage refuses (LINEAGE_CODE_GRAPH_
    UNRESOLVED), so a future local import joins the bound set automatically
    or blocks emission; the graph files contain no dynamic local imports
    beyond the string-literal __import__ the walk also reads."""
    here = os.path.dirname(_SELF_FILE)
    root = os.path.dirname(os.path.dirname(here))
    by_path, queue = {}, [_SELF_FILE, PICKS_ADAPTER_FILE]
    while queue:
        path = queue.pop()
        if path in by_path:
            continue
        by_path[path] = _sha256_file(path)
        for name in _module_imports(path):
            target = _resolve_local_module(name, os.path.dirname(path), root)
            if target is not None:
                if target not in by_path:
                    queue.append(target)
            elif name.split(".")[0] in sys.stdlib_module_names \
                    or _is_package_dir(name, os.path.dirname(path), root):
                continue
            else:
                raise Fail(f"LINEAGE_CODE_GRAPH_UNRESOLVED:{name}")
    return by_path

def _code_graph():
    """{module stem: sha256} over the _closure_paths set. The named path
    constants (RUNNER_FILE, PICKS_ADAPTER_FILE, CHALLENGER_FILE,
    INJURY_INTAKE_FILE) are authoritative for their module's bytes, so code
    bound through a constant changes the graph rather than slipping past
    it; their stems are (re)bound from the constants after the walk."""
    graph = {}
    for path, h in _closure_paths().items():
        stem = os.path.splitext(os.path.basename(path))[0]
        if stem in graph and graph[stem] != h:
            raise Fail(f"LINEAGE_CODE_GRAPH_AMBIGUOUS:{stem}")
        graph[stem] = h
    for stem, path in (("cfb_run_it", RUNNER_FILE), ("cfb_run_it_picks", PICKS_ADAPTER_FILE),
                       ("cfb_push_challenger", CHALLENGER_FILE),
                       ("cfb_injury_intake", INJURY_INTAKE_FILE)):
        graph[stem] = _sha256_file(path)
    return graph

def _tree_dirty(by_path):
    """Whether the code that is running differs from the commit git_sha names
    (audit C2 round 5). The closure hashes bind the exact bytes on disk, but
    round 4 carried no indicator that those bytes were NOT the stamped
    commit's: appending a line to cfb_push_challenger.py left git_sha at the
    reviewed head with nothing saying so. Each closure file's git blob hash
    (sha1 of 'blob <len>\\0' + bytes) is compared against git ls-tree at
    HEAD; any mismatch -- edited, untracked at HEAD, outside the repo, or git
    itself unavailable -- reports dirty (the record is marked, in the lineage
    idiom; emission is not refused, because the code hashes already bind what
    ran and the eligibility reasons surface the state)."""
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    try:
        r = subprocess.run(["git", "-C", root, "ls-tree", "-r", "-z", "HEAD"],
                           capture_output=True, timeout=10)
        if r.returncode != 0:
            return True
        head_blobs = {}
        for item in r.stdout.decode("utf-8", "replace").split("\0"):
            if "\t" not in item:
                continue
            meta, path = item.split("\t", 1)
            head_blobs[path] = meta.split()[2]
    except Exception:
        return True
    for path in by_path:
        rel = os.path.relpath(path, root).replace(os.sep, "/")
        blob = head_blobs.get(rel)
        if blob is None:
            return True
        try:
            data = open(path, "rb").read()
        except OSError:
            return True
        if hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() != blob:
            return True
    return False

# Round 5 (C2-2): receipts are appended while a run executes -- weather
# fetches land after the run's start clock -- so an input observation may
# legitimately postdate the caller's clock by the fetch window, never by
# days. Beyond this bound the receipt's clock is not this run's clock.
CREATION_OBSERVED_SKEW_MAX = dt.timedelta(hours=1)

def run_lineage(now_utc, observed_max=None):
    """Identity of this emission. Fail closed: without a commit stamp the output
    cannot be tied to reviewed code, so nothing emits.

    forecast_cutoff_utc is the programme's data cutoff for the run: the latest
    input observation time available to it (capture/fetch receipt times, intake
    capture time, aggregate stamp maxima) -- the moment after which no input
    the run consumed was observed. When a run carries no observation times at
    all, the cutoff falls back to the creation time and cutoff_source says so
    (CREATED_FALLBACK); a fallback cutoff is a label, not evidence.

    forecast_created_at is taken at EMISSION time: the latest of the caller's
    clock and every input observation the run consumed. Receipts are still
    appended while a run executes (weather fetches land after the run's start
    clock), so a start-time creation stamp can precede inputs it claims to
    follow and let the cutoff exceed it; emission-time creation makes
    cutoff <= created hold by construction, and require_lineage enforces the
    ordering on every record regardless.

    git_sha names the reviewed commit, but an uncommitted edit to any module
    on the emission path would still stamp it -- so the lineage also carries
    per-module code hashes: runner_sha256 / picks_adapter_sha256 /
    challenger_sha256 / injury_intake_sha256 for the direct dependencies, and
    code_sha256 (the whole local import closure, see _code_graph) sealed by
    code_graph_sha256. Round 5 adds the indicator the hashes alone did not
    provide: tree_dirty / code_matches_head, from comparing the closure's
    blob hashes to git at HEAD (see _tree_dirty) -- a record can now say,
    in so many words, that the code that ran is not the stamped commit.

    Creation is capped at the caller's clock plus the bounded fetch skew:
    round 4 took created = max(now_utc, observed_max) unbounded, so a
    receipt observed 40 days after the run dragged forecast_created_at 40
    days past the caller's clock and cutoff <= created held only because
    creation moved. An observation beyond CREATION_OBSERVED_SKEW_MAX is
    refused (LINEAGE_OBSERVED_BEYOND_CREATION_WINDOW), not absorbed."""
    sha = _git_sha()
    if not sha:
        raise Fail("LINEAGE_GIT_SHA_UNAVAILABLE")
    try:
        graph = _code_graph()
        # The tree check covers the closure paths plus the named constants'
        # paths (the bytes the graph actually binds, constants included).
        by_path = _closure_paths()
        for path in (RUNNER_FILE, PICKS_ADAPTER_FILE, CHALLENGER_FILE, INJURY_INTAKE_FILE):
            by_path[path] = _sha256_file(path)
    except OSError:
        raise Fail("LINEAGE_CODE_HASH_UNAVAILABLE")
    dirty = _tree_dirty(by_path)
    if observed_max is not None:
        if observed_max - now_utc > CREATION_OBSERVED_SKEW_MAX:
            raise Fail(f"LINEAGE_OBSERVED_BEYOND_CREATION_WINDOW: latest input observation "
                       f"{observed_max.isoformat()} is more than {CREATION_OBSERVED_SKEW_MAX} "
                       f"after the run clock {now_utc.isoformat()}")
        cutoff, cutoff_source = observed_max, "OBSERVED_MAX"
        created = max(now_utc, observed_max)
    else:
        cutoff, cutoff_source = now_utc, "CREATED_FALLBACK"
        created = now_utc
    return {"runner_id": RUNNER_ID, "runner_version": RUNNER_VERSION, "git_sha": sha,
            "tree_dirty": dirty, "code_matches_head": not dirty,
            "run_id": uuid.uuid4().hex, "forecast_created_at": created.isoformat(),
            "forecast_cutoff_utc": cutoff.isoformat(), "cutoff_source": cutoff_source,
            "runner_sha256": graph["cfb_run_it"], "picks_adapter_sha256": graph["cfb_run_it_picks"],
            "challenger_sha256": graph["cfb_push_challenger"],
            "injury_intake_sha256": graph["cfb_injury_intake"],
            "code_sha256": graph, "code_graph_sha256": _input_sha256(graph),
            "model_file_sha256": sha256(open(M.__file__, "rb").read())}

def require_lineage(rec):
    missing = [k for k in LINEAGE_FIELDS if not rec.get(k)]
    if missing:
        raise Fail("LINEAGE_MISSING:" + ",".join(missing))
    created = _parse_vintage_ts(rec.get("forecast_created_at"))
    cutoff = _parse_vintage_ts(rec.get("forecast_cutoff_utc"))
    if created is None or cutoff is None:
        raise Fail("LINEAGE_TIMESTAMPS_UNPARSEABLE")
    if cutoff > created:
        raise Fail("LINEAGE_CUTOFF_AFTER_CREATION")
    graph = rec.get("code_sha256")
    if not isinstance(graph, dict) or not graph:
        raise Fail("LINEAGE_CODE_GRAPH_MISSING")
    for stem in ("cfb_run_it", "cfb_run_it_picks", "sportsedge_cfb_model",
                 "cfb_push_challenger", "cfb_injury_intake"):
        if stem not in graph:
            raise Fail(f"LINEAGE_CODE_GRAPH_INCOMPLETE:{stem}")
    if rec.get("code_graph_sha256") != _input_sha256(graph):
        raise Fail("LINEAGE_CODE_GRAPH_MISMATCH")
    for field, stem in (("runner_sha256", "cfb_run_it"), ("picks_adapter_sha256", "cfb_run_it_picks"),
                        ("challenger_sha256", "cfb_push_challenger"),
                        ("injury_intake_sha256", "cfb_injury_intake")):
        if rec.get(field) != graph.get(stem):
            raise Fail(f"LINEAGE_CODE_HASH_MISMATCH:{field}")
    # Tree state (round 5, C2-1): the fields are booleans, so the truthiness
    # sweep over LINEAGE_FIELDS cannot carry them (a clean tree's
    # tree_dirty=False would read as missing); presence and mutual
    # consistency are enforced here instead.
    if "tree_dirty" not in rec or "code_matches_head" not in rec:
        raise Fail("LINEAGE_TREE_STATE_MISSING")
    if bool(rec["tree_dirty"]) == bool(rec["code_matches_head"]):
        raise Fail("LINEAGE_TREE_STATE_INCONSISTENT")
    return rec

# ---------------------------------------------------------------- aggregate vintage (audit F1)
AGGREGATE_VINTAGE_TOLERANCE_GAMES = 0

def refuse_post_cutoff_completions(games, now_utc):
    """A capture whose content postdates its clock is not a point-in-time capture:
    a game marked completed whose kickoff is at/after run time could only be known
    after the fact. Refuse the whole capture, in every mode (fixture included)."""
    for g in games:
        if not g.get("completed"): continue
        try:
            ko = dt.datetime.fromisoformat(str(g.get("startDate")).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            ko = None
        if ko is None or ko.tzinfo is None:
            raise Fail(f"CAPTURE_VINTAGE_UNVERIFIABLE: completed game {g.get('id')} has no parseable kickoff")
        if ko >= now_utc:
            raise Fail(f"CAPTURE_VINTAGE_POST_CUTOFF: completed game {g.get('id')} kicked off "
                       f"{ko.isoformat()} at/after run time {now_utc.isoformat()}")

AGGREGATE_VINTAGE_TIMESTAMP_FIELDS = ("captured_at", "capturedAt", "retrieved_at", "fetched_at",
                                      "observed_utc", "observed_at", "as_of", "asOf", "as_of_utc",
                                      "updated_at", "updatedAt", "timestamp", "vintage_utc")

# Stamp detection went through two open-world designs before this one:
# round 4 recognised a value as stamp evidence only when it parsed as AWARE
# ISO, so every other shape under an unrecognised key (lastSync, ts,
# fetch_epoch) sailed past and the row was stamped CAPTURE_VERIFIED from
# the capture time; round 5 inverted that to shape-first detection (any
# datelike VALUE is evidence, whatever its key), and the round-5 re-audit
# still found six more shapes under lastSync (epoch microseconds, an epoch
# float string, a compact date, a US date, a month-name date, an ISO week
# date) -- and, inversely, a plain 1,500,000,000 stat under bigstat was READ
# as epoch evidence. Shape enumeration cannot close an open set: there is
# always a seventh encoding, and magnitude is not meaning.
#
# Round 6 therefore closes the SCHEMA, not the shape list. Every key in a
# scanned row, at any nesting depth, must classify as exactly one of:
#   1. a STAMP key -- the named allowlist
#      (AGGREGATE_VINTAGE_TIMESTAMP_FIELDS) or a name whose normalized
#      WHOLE tokens name a timestamp (STAMP_TOKENS / STAMP_SQUASHED; a key
#      is split into word tokens -- camelCase and acronym boundaries, then
#      non-alphanumerics, lowercased -- and whole-token anchoring is what
#      keeps ordinary stat keys out: pass_attempts -> [pass, attempts] has
#      no stamp token, while fetchedDate -> [fetched, date] does). A stamp
#      key's value is temporal provenance and is evidence ONLY when it
#      parses under a recognised format (see _parse_vintage_ts); any other
#      shape under a stamp key is unparseable and fails closed. A stamp
#      key's own value is taken as-is and never recursed into;
#   2. a SCHEMA key (ROW_SCHEMA_KEYS) -- the field vocabulary of the rows
#      this runner consumes. Its value is data: never evidence, never
#      parsed, whatever its magnitude or wording (a stat of 1,500,000,000
#      is a stat; numbers are evidence only under stamp keys, so bare
#      epoch-range integers verify nothing);
#   3. anything else FAILS CLOSED: a field the schema does not know
#      withholds the row whatever it carries, because temporal provenance
#      hiding under it cannot be ruled out.
# A seventh encoding cannot defeat this: detection never inspects values
# under unrecognised keys, so there is no shape left to miss -- the key
# itself is the failure. A future payload field outside the vocabulary
# withholds its row -- surfaced, fail-closed -- until the vocabulary is
# deliberately extended. The scan is recursive over nested dicts and lists
# (a stamp nested under a schema key, e.g. meta.captured_at with meta in
# the vocabulary, is evidence exactly like a top-level captured_at).
#
# Round 7: the round-6 re-audit showed the closure holding against every
# attack but failing the legitimate-rows prong -- the vocabulary was
# hand-written and did not cover CFBD's documented payload fields
# (totalPPA / frontSeven / secondOrderWins / alternateNames / ...), so a
# full-field live row was withheld on every channel. The vocabulary is now
# the union of two sets, each maintained where its truth lives:
# RUNNER_SCHEMA_KEYS -- the runner's operative schema: fields this runner,
# the frozen model and the capture/intake builders read or write (kept by
# hand; it includes fields the runner itself reconciles that CFBD's
# published schema does not list, e.g. the advanced rows' games claim);
# CFBD_SCHEMA_KEYS -- DERIVED at import from cfbd_api_schemas.json, the
# vendored snapshot of CFBD's published OpenAPI schemas for exactly the
# endpoints capture_cfbd() fetches (see vendor_cfbd_schemas.py), so the
# payload vocabulary is ground truth, not recollection. The closure
# semantics are unchanged: a key in neither set still fails the row closed,
# and the completeness test in test_cfb_run_it_audit_fixes.py fails CI if
# the snapshot and the derived vocabulary ever disagree.
STAMP_TOKENS = frozenset({
    "at", "utc", "date", "time", "timestamp", "updated", "update",
    "fetched", "retrieved", "generated", "modified", "created", "published",
    "refreshed", "snapshot", "vintage", "observed", "captured", "capture"})
STAMP_SQUASHED = frozenset({"asof"})
RUNNER_SCHEMA_KEYS = frozenset({
    # advanced / ratings rows (CFBD season aggregates and SP+ style ratings)
    "team", "conference", "season", "games", "offense", "defense", "plays",
    "drives", "ppa", "successRate", "explosiveness", "pointsPerOpportunity",
    "fieldPosition", "averageStart", "havoc", "total", "rushingPlays",
    "passingPlays", "rate", "rating", "talent", "percentPPA", "specialTeams",
    "year",
    # team_stats and player tables
    "statName", "statValue", "player", "playerId", "category", "stat",
    "statType",
    # teams / venues reference rows
    "school", "location", "timezone", "elevation", "venue", "hfa",
    "elevation_ft", "id", "dome", "latitude", "longitude", "x", "y",
    # injury rows (incl. the intake merge's own fields)
    "position", "role", "status", "source", "starter", "applied",
    "unmatched_team", "impact",
    # lines rows (intake; "lines" is the nested quote list some intakes carry)
    "awayTeam", "homeTeam", "kickoff_ct", "cfbd_game_id", "spread",
    "spreadHomeOdds", "spreadAwayOdds", "overUnder", "overOdds", "underOdds",
    "homeMoneyline", "awayMoneyline", "h1Spread", "h1HomeOdds", "h1AwayOdds",
    "h1Total", "h1Over", "h1Under", "homeTT", "homeTTOver", "homeTTUnder",
    "awayTT", "awayTTOver", "awayTTUnder", "lines",
    "altSpreads", "altTotals",
    # prop offers
    "away", "home", "market", "line", "gameId"})


def _cfbd_schema_keys():
    """CFBD_SCHEMA_KEYS, derived from the vendored OpenAPI snapshot
    (cfbd_api_schemas.json, next to this file): every property name at any
    depth of the response schemas of the endpoints capture_cfbd() fetches,
    nested objects (offense/defense sub-objects included) resolved through
    the snapshot's component schemas. A missing or unreadable snapshot
    fails the import loudly rather than silently narrowing the vocabulary."""
    path = os.path.join(os.path.dirname(_SELF_FILE), "cfbd_api_schemas.json")
    with open(path, encoding="utf-8") as fh:
        snap = json.load(fh)
    components = snap["components"]
    keys = set()

    def walk(node, ancestors=()):
        if not isinstance(node, dict):
            return
        ref = node.get("$ref")
        if isinstance(ref, str):
            name = ref.rsplit("/", 1)[-1]
            if name not in ancestors:
                walk(components[name], ancestors + (name,))
            return
        for comb in ("allOf", "anyOf", "oneOf"):
            for sub in node.get(comb) or []:
                walk(sub, ancestors)
        for k, sub in (node.get("properties") or {}).items():
            keys.add(k)
            walk(sub, ancestors)
        items = node.get("items")
        if isinstance(items, dict):
            walk(items, ancestors)
        add = node.get("additionalProperties")
        if isinstance(add, dict):
            walk(add, ancestors)

    for ep in snap["endpoints"].values():
        walk(ep["response_schema"])
    return frozenset(keys)


CFBD_SCHEMA_KEYS = _cfbd_schema_keys()
ROW_SCHEMA_KEYS = RUNNER_SCHEMA_KEYS | CFBD_SCHEMA_KEYS
_EPOCH_STR_SHAPE = re.compile(r"^\d{10,13}$")
_EPOCH_S_MIN, _EPOCH_S_MAX = 946684800, 4102444800  # 2000-01-01 .. 2100-01-01 UTC

def _epoch_to_dt(value):
    """An epoch-seconds / epoch-milliseconds number as an aware datetime, or
    None when the value is not a plausible epoch in either unit."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if _EPOCH_S_MIN <= value < _EPOCH_S_MAX:
        return dt.datetime.fromtimestamp(value, dt.timezone.utc)
    if _EPOCH_S_MIN * 1000 <= value < _EPOCH_S_MAX * 1000:
        return dt.datetime.fromtimestamp(value / 1000, dt.timezone.utc)
    return None

def _key_tokens(key):
    """Normalized word tokens of a field name: 'fetchedDate' -> ['fetched',
    'date']; 'observed_utc' -> ['observed', 'utc']; 'pass_attempts' ->
    ['pass', 'attempts']."""
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", str(key))
    s = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", "_", s)
    return [t for t in re.split(r"[^a-z0-9]+", s.lower()) if t]

def _is_stamp_key(key):
    toks = _key_tokens(key)
    return bool(toks) and (any(t in STAMP_TOKENS for t in toks)
                           or "".join(toks) in STAMP_SQUASHED)

def _is_stamp_key_name(key):
    return key in AGGREGATE_VINTAGE_TIMESTAMP_FIELDS or _is_stamp_key(key)

def _stamp_fields(row):
    """Every (path, raw) vintage/timestamp claim a row carries, found
    recursively: values under recognised stamp keys only (round 6 schema
    closure -- see the STAMP_TOKENS block above). Values under schema keys
    are data and are never collected, whatever their shape or magnitude."""
    out = []

    def walk(obj, path):
        if isinstance(obj, dict):
            for k, v in obj.items():
                p = f"{path}.{k}" if path else str(k)
                if _is_stamp_key_name(k):
                    if v is not None:
                        out.append((p, v))
                    continue
                walk(v, p)
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                walk(v, f"{path}[{i}]")

    walk(row, "")
    return out

def _unrecognized_fields(row):
    """Paths of every key in the row, at any depth, that is neither a
    recognised stamp key nor part of the row schema vocabulary
    (ROW_SCHEMA_KEYS). Under round 6 schema closure each such key fails the
    row closed (see _row_vintage_state): its value is never inspected, so
    no timestamp encoding can hide under it."""
    out = []

    def walk(obj, path):
        if isinstance(obj, dict):
            for k, v in obj.items():
                p = f"{path}.{k}" if path else str(k)
                if _is_stamp_key_name(k):
                    continue
                if k not in ROW_SCHEMA_KEYS:
                    out.append(p)
                    continue
                walk(v, p)
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                walk(v, f"{path}[{i}]")

    walk(row, "")
    return out

def _vintage_timestamp(row):
    """(field, raw) for the first vintage/timestamp field the row carries, else (None, None)."""
    stamps = _stamp_fields(row)
    return stamps[0] if stamps else (None, None)

def _parse_vintage_ts(raw):
    """Parse a stamp key's value under a recognised format to an aware
    datetime, or None. The recognised formats are a closed list: ISO 8601
    (the canonical form), RFC 2822, and epoch seconds / milliseconds (as a
    number or a bare digit string). Any other encoding -- epoch
    microseconds, compact or US or month-name dates, ISO week dates -- is
    not recognised and returns None here, and every caller fails closed on
    None. A value that parses only as a NAIVE datetime also returns None:
    it cannot be ordered against the cutoff."""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return _epoch_to_dt(raw)
    s = str(raw).strip()
    t = None
    try:
        t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        pass
    if t is None:
        try:
            t = email.utils.parsedate_to_datetime(s)
        except (TypeError, ValueError):
            t = None
    if t is None and _EPOCH_STR_SHAPE.match(s):
        return _epoch_to_dt(int(s))
    return t if t is not None and t.tzinfo else None

def _row_vintage_state(row, now_utc):
    """Classify one input row's vintage evidence against the forecast cutoff:
    ("VERIFIED", latest, None) -- stamps are present, every one parses, and
    the LATEST precedes the cutoff; ("BAD", None, reason) -- the row
    carries a field outside the recognised schema (round 6 closure), or a
    stamp is unparseable, or the latest is at/after the cutoff; ("NONE",
    None, None) -- the row's keys are all recognised and it carries no
    stamp evidence at all, so its provenance rests on the capture-level
    rule, never on a verified label of its own."""
    unknown = _unrecognized_fields(row)
    if unknown:
        return "BAD", None, (f"row carries field(s) outside the recognised schema: "
                             f"{', '.join(sorted(unknown))} -- temporal provenance under "
                             f"an unrecognised key cannot be ruled out")
    stamps = _stamp_fields(row)
    if not stamps:
        return "NONE", None, None
    parsed = []
    for f, raw in stamps:
        t = _parse_vintage_ts(raw)
        if t is None:
            return "BAD", None, f"vintage field {f}={raw!r} is not a parseable aware timestamp"
        parsed.append((f, raw, t))
    f, raw, t = max(parsed, key=lambda x: x[2])
    if t >= now_utc:
        return "BAD", None, (f"vintage field {f}={raw!r} at/after forecast cutoff "
                             f"{now_utc.isoformat()}")
    return "VERIFIED", t, None

def aggregate_vintage_withheld(adv, gp, now_utc=None):
    """Reconcile each advanced row's own games claim against the point-in-time count
    derived from the schedule. Tolerance is zero games: both counts describe the same
    CFBD snapshot, so any divergence means the aggregate's vintage is not the
    schedule's vintage and its content cannot be shown to precede the forecast
    cutoff. The count is only a proxy, so EVERY vintage/timestamp field a row
    carries is also checked directly against the forecast cutoff, and the
    LATEST stamp governs: one future stamp among past ones still means the
    row's content may postdate the cutoff. A stamp that cannot be parsed and
    ordered withholds the row. Rows carrying no claim and no stamp have
    nothing to reconcile; the computed count governs them (and a team with no
    countable games is withheld as unknown), but they are stamped
    UNVERIFIED_VINTAGE (see aggregate_vintage_unverified)."""
    bad = {}
    for r in adv:
        team = r.get("team")
        unknown = _unrecognized_fields(r)
        if unknown:
            bad[team] = (f"aggregate row carries field(s) outside the recognised schema: "
                         f"{', '.join(sorted(unknown))} -- temporal provenance under an "
                         f"unrecognised key cannot be ruled out")
            continue
        if now_utc is not None:
            stamps = _stamp_fields(r)
            if stamps:
                parsed, unparseable = [], None
                for f, raw in stamps:
                    t = _parse_vintage_ts(raw)
                    if t is None:
                        unparseable = (f, raw)
                        break
                    parsed.append((f, raw, t))
                if unparseable is not None:
                    f, raw = unparseable
                    bad[team] = f"aggregate vintage field {f}={raw!r} is not a parseable aware timestamp"
                    continue
                f, raw, t = max(parsed, key=lambda x: x[2])
                if t >= now_utc:
                    bad[team] = (f"aggregate vintage field {f}={raw!r} at/after forecast cutoff "
                                 f"{now_utc.isoformat()}")
                    continue
        claimed = r.get("games")
        if claimed is None: continue
        if type(claimed) is bool or not isinstance(claimed, (int, float)) \
                or not float(claimed).is_integer() or claimed < 0:
            bad[team] = f"aggregate games claim {claimed!r} is not a non-negative integer"
        elif team not in gp:
            bad[team] = f"aggregate claims {int(claimed)} games but no completed game is countable before run time"
        elif abs(int(claimed) - gp[team]) > AGGREGATE_VINTAGE_TOLERANCE_GAMES:
            bad[team] = f"aggregate claims {int(claimed)} games vs {gp[team]} completed before run time"
    return bad

def aggregate_vintage_unverified(adv, bad):
    """Teams whose aggregate rows carry NO vintage evidence at all: no games claim
    to reconcile and no timestamp to check against the cutoff. The schedule-derived
    count still governs their games figure, but the row is stamped
    UNVERIFIED_VINTAGE and the team is surfaced on the card, so the substitution
    is never silent."""
    out = {}
    for r in adv:
        team = r.get("team")
        if team in bad or team in out: continue
        if r.get("games") is None and not _stamp_fields(r):
            out[team] = "no games claim and no vintage timestamp on the aggregate row"
    return out

# ---------------------------------------------------------------- uniform input gate (audit C1)
# The vintage gate is uniform over EVERY channel the model reads, not just
# the advanced table (which additionally reconciles its games claim, above).
# Statistical channels: advanced (above), ratings, talent, returning,
# team_stats, player_passing / player_rushing / player_receiving, injuries,
# lines and prop offers (the last three are gated at their use sites in
# run()). Derived channels -- team volume, the player table, usage shares --
# are computed inside run() from the gated team_stats / player rows, so they
# are gated transitively and bound by ctx_inputs_sha256. rest and cross have
# NO source channel in this runner (the model's standalone loader reads
# schedule_rest / crosscheck files; the runner supplies neither and hardcodes
# empty maps, which the ctx hash binds as-is) -- there is no row to stamp,
# and any future population must pass this gate first. Weather carries no
# per-row stamps: its provenance is the per-game fetch receipts, which feed
# the lineage cutoff/creation ordering. The games table is NOT stamp-scanned
# (its date fields are event data, not provenance); it is gated by
# refuse_post_cutoff_completions and the kickoff checks. teams / venues are
# identity/reference tables: they carry no verified label to protect, but a
# row carrying BAD stamp evidence is still dropped (below).
TEAM_INPUT_TABLES = ("ratings", "talent", "returning", "team_stats")
PLAYER_INPUT_TABLES = ("player_passing", "player_rushing", "player_receiving")

def _gate_verdict(row, now_utc, capture_state, capture_when):
    """(verdict, when, why) for one statistical-channel row: KEEP (own stamp
    evidence verified; when is its latest stamp), KEEP_CAPTURE (no own
    evidence; the capture fetch precedes the cutoff), KEEP_UNVERIFIED (no own
    evidence and no capture time to rest on), or BAD (why)."""
    state, when, why = _row_vintage_state(row, now_utc)
    if state == "BAD":
        return "BAD", None, why
    if state == "VERIFIED":
        return "KEEP", when, None
    if capture_state == "POST_CUTOFF":
        return "BAD", None, (f"capture fetch time {capture_when.isoformat()} at/after forecast "
                             f"cutoff {now_utc.isoformat()} and the row carries no vintage "
                             f"evidence of its own")
    if capture_state is None:
        return "KEEP_UNVERIFIED", None, None
    return "KEEP_CAPTURE", None, None

def gate_input_tables(cap, now_utc, capture_state, capture_when):
    """Apply the stamp scan + capture-time rule to every non-advanced channel
    of the capture. Returns {"cap": gated shallow copy of cap (bad rows
    removed), "bad": {team: reason}, "unverified": {team: reason},
    "obs": [verified stamp times from kept rows], "dropped": [(table, key,
    reason)]}. The consequence is uniform: a BAD row in any per-team
    statistical table (player tables included) marks its team vintage-bad,
    and run() withholds that team's games -- no forecast may rest on
    post-cutoff evidence through any channel."""
    out = dict(cap)
    bad, unverified, obs, dropped = {}, {}, [], []

    def scan(rows, table, keyf, teamf):
        kept = []
        for r in rows:
            verdict, when, why = _gate_verdict(r, now_utc, capture_state, capture_when)
            if verdict == "BAD":
                reason = f"{table}: {why}"
                dropped.append((table, keyf(r), reason))
                team = teamf(r)
                if team is not None:
                    bad.setdefault(team, reason)
                continue
            if verdict == "KEEP":
                obs.append(when)
            elif verdict == "KEEP_UNVERIFIED":
                team = teamf(r)
                if team is not None:
                    unverified.setdefault(team, f"{table}: no vintage timestamp on the row")
            kept.append(r)
        return kept

    for name in TEAM_INPUT_TABLES + PLAYER_INPUT_TABLES:
        out[name] = scan(cap.get(name, []), name,
                         lambda r: r.get("team"), lambda r: r.get("team"))
    # Reference tables: no capture-time rule and no unverified label (they
    # make no vintage claim), but BAD stamp evidence still drops the row.
    kept = []
    for r in cap.get("teams", []):
        state, _, why = _row_vintage_state(r, now_utc)
        if state == "BAD":
            reason = f"teams: {why}"
            dropped.append(("teams", r.get("school"), reason))
            bad.setdefault(r.get("school"), reason)
            continue
        kept.append(r)
    out["teams"] = kept
    kept = []
    for r in cap.get("venues", []):
        state, _, why = _row_vintage_state(r, now_utc)
        if state == "BAD":
            dropped.append(("venues", r.get("id"), f"venues: {why}"))
            continue
        kept.append(r)
    out["venues"] = kept
    return {"cap": out, "bad": bad, "unverified": unverified, "obs": obs, "dropped": dropped}

def gate_injury_rows(intake, now_utc):
    """The injury channel under the same stamp rule: an applied or listed
    injury row carrying post-cutoff or unparseable stamp evidence is dropped
    and its team is vintage-bad. Stamp-less rows are the schema's norm (the
    manual file's rows carry no timestamp field); their provenance is the
    channel's own clocks -- the intake capture time and injuries_reviewed_utc,
    receipted for the manual file and surfaced by eligibility() -- so there
    is no per-row verified label to protect. The review clock additionally
    GATES each team's rows (see _injury_review_blocks): unverifiable review
    time excludes the rows and withholds affected games. Returns
    ({team: reason}, [verified stamp times]). The intake dict is only
    rebound when a row was actually dropped."""
    bad, obs = {}, []

    def scan(rows):
        kept = []
        for r in rows:
            state, when, why = _row_vintage_state(r, now_utc)
            if state == "BAD":
                bad.setdefault(r.get("team"), f"injuries: {why}")
                continue
            if state == "VERIFIED":
                obs.append(when)
            kept.append(r)
        return kept

    for key in ("injuries", "injuries_listed"):
        rows = intake.get(key)
        if isinstance(rows, list):
            kept = scan(rows)
            if len(kept) != len(rows):
                intake[key] = kept
    return bad, obs

def _injury_review_blocks(intake, now_utc):
    """The injury channel's own vintage clock (audit C1 round 5), per team. Injury rows
    carry no per-row timestamps (the schema's norm), so a row's provenance is the
    moment its feed was reviewed: injuries_reviewed_utc, or injury_row_clocks when a
    manual file was merged with inline rows (each keeps its own review time). When a
    clock is future, missing, or unparseable, the row cannot be shown to precede the
    forecast cutoff. Round 4 only added a card eligibility reason in those states and
    the rows still moved the forecast (one OUT QB row: margin -2.31 -> -7.81, total
    55.13 -> 49.63, identically in all three states). Returns {team: block reason};
    a team without a row is never blocked: there is nothing to exclude. A review older
    than INJURY_ROW_MAX_AGE_H is no review of today's availability and blocks the same way;
    between INJURY_MAX_AGE_H and that it is only an eligibility reason."""
    clocks, out = intake.get("injury_row_clocks"), {}
    for team in sorted({str(r.get("team")) for r in intake.get("injuries") or [] if isinstance(r, dict)}):
        for raw in (clocks.get(team, [None]) if clocks is not None else [intake.get("injuries_reviewed_utc")]):
            why = _review_clock_problem(raw, now_utc)
            if why:
                out[team] = why
                break
    return out

INJURY_ROW_MAX_AGE_H = 24

def _review_clock_problem(raw, now_utc):
    if raw is None:
        return ("injuries_reviewed_utc missing: the injury rows cannot be shown "
                "to precede the forecast cutoff")
    t = _parse_vintage_ts(raw)
    if t is None:
        return (f"injuries_reviewed_utc {raw!r} is not a parseable aware timestamp: "
                f"the injury rows cannot be ordered against the forecast cutoff")
    if t > now_utc:
        return (f"injuries_reviewed_utc {raw!r} is after the forecast cutoff "
                f"{now_utc.isoformat()}")
    if now_utc - t > dt.timedelta(hours=INJURY_ROW_MAX_AGE_H):
        return f"injuries_reviewed_utc {raw!r} is older than {INJURY_ROW_MAX_AGE_H} h: availability must be checked again"
    return None

def _injury_coverage_gap(intake, teams, now_utc):
    """Teams nobody has reviewed. A review without a usable clock (see _review_clock_problem) covers no team."""
    if _review_clock_problem(intake.get("injuries_reviewed_utc"), now_utc):
        return sorted(set(teams))
    return INJ.missing_coverage(intake, teams)

def _intake_clock_gate(intake, now_utc):
    """The lines channel's own clock: an intake whose stated capture time is
    at/after the forecast cutoff is post-cutoff evidence as a whole, the same
    impossibility refuse_post_cutoff_completions rejects in a capture. An
    unparseable label (e.g. a fixture tag) is not evidence either way; live
    intakes are bound by their byte receipts in main()."""
    if "asof_utc" in intake:
        cutoff = _parse_vintage_ts(intake["asof_utc"])
        if cutoff is None or cutoff > now_utc:
            raise Fail("INVALID_OR_FUTURE_INTAKE_ASOF")
    raw = intake.get("captured")
    if raw is None:
        return
    t = _parse_vintage_ts(raw)
    if t is not None and t >= now_utc:
        raise Fail(f"INTAKE_CAPTURE_POST_CUTOFF: lines captured {raw!r} at/after "
                   f"forecast cutoff {now_utc.isoformat()}")

def no_fitted_support(game, teams, fbs):
    return any(str(game.get(side + "Classification", "")).lower() == "fcs"
               for side in ("home", "away")) or any(t not in fbs and str(game.get(side + "Classification", "")).lower() != "fbs"
                             for side, t in zip(("away", "home"), teams))

def home_market_ml_band(line):
    prices = [line.get(k) for k in ("homeMoneyline", "awayMoneyline")]
    if not all(type(p) in (int, float) and abs(p) >= 100 for p in prices):
        return None, False
    p, _ = M.novig(*prices)
    return p, 0.60 <= round(p, 12) <= 0.80

CFBD = "https://api.collegefootballdata.com"
ALIASES = {"miamifl": ["miami"], "ulm": ["ulmonroe", "louisianamonroe"],
           "fiu": ["floridainternational"], "uconn": ["connecticut"]}

def norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())

class Fail(Exception):
    pass


def kickoff_ct_gap(text, ko):
    """Seconds between DK's "2:30 PM" / "14:30" (CT) and the CFBD kickoff on the nearest day; ValueError if unreadable.
    "2:30" alone could be either half of the day and is not guessed."""
    t = re.sub(r"\s*CT$", "", str(text).strip(), flags=re.I)
    clock = dt.datetime.strptime(t, "%I:%M %p" if re.search(r"[AP]M$", t, re.I) else "%H:%M").time()
    if re.fullmatch(r"\d:\d\d", t):
        raise ValueError
    day = ko.astimezone(CT).date()
    return min(abs((ko - dt.datetime.combine(day + dt.timedelta(days=d), clock, CT)).total_seconds()) for d in (-1, 0, 1))


def kickoff_tbd(game):
    """Withhold reason when CFBD has no confirmed kickoff, else None.
    CFBD's /games schema types startTimeTBD as a non-null boolean; True means startDate is a
    placeholder, and any other non-boolean value is unreadable, so both fail closed."""
    if "startTimeTBD" not in game:
        return None
    v = game["startTimeTBD"]
    if v is True:
        return "KICKOFF_TIME_TBD: CFBD has no confirmed kickoff time"
    if type(v) is not bool:
        return "KICKOFF_TIME_TBD: CFBD startTimeTBD is not a boolean"
    return None

def require_cfbd_neutral_flag(game):
    """Fail closed before the unchanged frozen model can coerce unknown -> home.

    This protects the CFB RUN IT entrypoint; it does not rewrite or certify the
    separately SHA-pinned legacy model's direct-call behavior.
    """
    if type(game.get("neutralSite")) is not bool:
        raise Fail("CFBD neutralSite missing or not boolean")
    return game["neutralSite"]

# ---------------------------------------------------------------- fetch
def http_bytes(url, key=None, timeout=60):
    req = urllib.request.Request(url, headers={"Accept": "application/json",
                                               **({"Authorization": f"Bearer {key}"} if key else {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if r.status != 200:
            raise Fail(f"HTTP_{r.status}")
        body = r.read()
    if key and key.encode() in body:
        raise Fail("SECRET_ECHO")
    return body

def http_json(url, key=None, timeout=60):
    return json.loads(http_bytes(url, key, timeout))

def sha256(b):
    return hashlib.sha256(b).hexdigest()

def _input_sha256(obj):
    """Per-row lineage: hash of the exact inputs a record was derived from."""
    return sha256(json.dumps(obj, sort_keys=True, default=str).encode())

# Season-wide CFBD aggregates can take well over 60 s to build server-side (live #583 run
# 46183758048: /stats/season/advanced TimeoutError with 786 calls of quota left). Slow
# endpoints get a longer read timeout, and every endpoint gets ONE bounded retry on a
# timeout or 5xx/429 only. Auth and other 4xx errors are never retried.
SLOW_ENDPOINTS = {"advanced", "team_stats", "player_rushing", "player_passing", "player_receiving"}
SLOW_TIMEOUT, DEFAULT_TIMEOUT, RETRY_SLEEP = 240, 60, 5


def _retryable(e):
    code = getattr(e, "code", None)
    if type(code) is int:
        return code == 429 or 500 <= code <= 599
    return isinstance(e, (TimeoutError, OSError)) and not isinstance(e, Fail)


def _fetch_patient(fetch, url, key, name, sleep=None):
    timeout = SLOW_TIMEOUT if name in SLOW_ENDPOINTS else DEFAULT_TIMEOUT
    call = (lambda: fetch(url, key)) if fetch is not http_bytes else (lambda: fetch(url, key, timeout))
    try:
        return call()
    except Exception as e:
        if not _retryable(e):
            raise
        (sleep or __import__("time").sleep)(RETRY_SLEEP)
        return call()


# CFBD conference abbreviations covering every FBS team (incl. independents).
FBS_CONFERENCES = ("ACC", "B12", "B1G", "SEC", "PAC", "AAC", "CUSA", "MAC", "MWC", "SBC", "Ind")


def _advanced_by_conference(fetch, q, season, key, raw, receipts):
    merged, seen = [], {}
    for conf in FBS_CONFERENCES:
        url = q("/stats/season/advanced", year=season, excludeGarbageTime="true", conference=conf)
        try:
            b = _fetch_patient(fetch, url, key, "advanced")
            rows = json.loads(b)
        except Exception as e:  # numeric status only
            code = getattr(e, "code", None)
            status = f":{code}" if type(code) is int and 100 <= code <= 599 else ""
            raise Fail(f"CFBD_advanced_BLOCKED:{type(e).__name__}{status}")
        if not isinstance(rows, list):
            raise Fail("CFBD_advanced_BLOCKED:ValueError")
        src = f"advanced__{conf}"
        raw[src] = b
        receipts.append({"source": src, "provider": "collegefootballdata.com", "bytes": len(b),
                         "sha256": sha256(b), "observed_utc": dt.datetime.now(dt.timezone.utc).isoformat()})
        for r in rows:
            t = r.get("team") if isinstance(r, dict) else None
            if not isinstance(t, str):
                raise Fail("CFBD_advanced_BLOCKED:ValueError")
            if t in seen:
                if seen[t] != r:
                    raise Fail("CFBD_advanced_BLOCKED:ValueError")   # conflicting duplicate team
                continue
            seen[t] = r
            merged.append(r)
    if not merged:
        raise Fail("CFBD_advanced_BLOCKED:ValueError")
    return merged


def merge_postseason(regular, post):
    """Regular + postseason game lists for a bowl-season run.

    CFBD numbers postseason games week 1, and the frozen model fades its preseason talent/returning
    prior by week (gone by week 6), so a bowl passed through as week 1 would reapply most of that prior.
    Each postseason game is passed on as week = last regular week + 1 (prior fully faded); CFBD's own
    week is kept as cfbd_week. A postseason id that is also a regular-season id fails closed.
    """
    if not isinstance(post, list) or any(not isinstance(g, dict) for g in post):
        raise Fail("CFBD_games_postseason_BLOCKED:ValueError")
    last = max((int(g.get("week") or 0) for g in regular), default=0)
    ids = {g.get("id") for g in regular}
    out = list(regular)
    for g in post:
        if g.get("id") in ids:
            raise Fail("CFBD_POSTSEASON_ID_COLLIDES_WITH_REGULAR")
        out.append(dict(g, cfbd_week=g.get("week"), week=last + 1))
    return out


CFBD_SOURCES = ("games", "advanced", "team_stats", "talent", "returning", "ratings", "teams", "venues",
                "player_rushing", "player_passing", "player_receiving")


def replay_cfbd(replay_dir, receipts_path, season, include_postseason=False, postseason=None):
    """Re-use a saved, receipted CFBD capture instead of calling CFBD (no network).

    For CFBD quota holds. Every source file in replay_dir must hash to the sha256 its original
    receipt (receipts.json of the run that captured it) records, and keeps that receipt's observed
    time, so the card shows the true vintage. postseason=(path, observed_utc, sha256): a fresher saved
    /games?seasonType=postseason response that replaces the replayed one, checked the same way.
    Any missing file, hash mismatch, wrong season or missing receipt fails closed."""
    try:
        recs = json.load(open(receipts_path))
    except (OSError, ValueError):
        raise Fail("CFBD_REPLAY_RECEIPTS_UNREADABLE") from None
    recs = recs.get("receipts", recs) if isinstance(recs, dict) else recs
    by_src = {}
    for r in recs if isinstance(recs, list) else []:
        if isinstance(r, dict) and r.get("provider") == "collegefootballdata.com":
            if r.get("source") in by_src:
                raise Fail(f"CFBD_REPLAY_DUPLICATE_RECEIPT:{r.get('source')}")
            by_src[r.get("source")] = r
    names = list(CFBD_SOURCES) + (["games_postseason"] if include_postseason else [])
    out, raw, receipts = {}, {}, []

    def take(name, path, observed, digest):
        try:
            b = open(path, "rb").read()
        except OSError:
            raise Fail(f"CFBD_REPLAY_MISSING:{name}") from None
        if not digest or sha256(b) != digest:
            raise Fail(f"CFBD_REPLAY_HASH_MISMATCH:{name}")
        if _parse_vintage_ts(observed) is None:
            raise Fail(f"CFBD_REPLAY_BAD_OBSERVED_TIME:{name}")
        out[name], raw[name] = json.loads(b), b
        receipts.append({"source": name, "provider": "collegefootballdata.com", "bytes": len(b),
                         "sha256": digest, "observed_utc": observed, "replayed": True})

    for name in names:
        if name == "games_postseason" and postseason:
            path, observed, digest = postseason
            take(name, path, observed, digest)
            continue
        r = by_src.get(name)
        if r is None:
            raise Fail(f"CFBD_REPLAY_NO_RECEIPT:{name}")
        take(name, os.path.join(replay_dir, name + ".json"), r.get("observed_utc"), r.get("sha256"))
    seasons = {g.get("season") for g in out["games"] if isinstance(g, dict)}
    if seasons != {season}:
        raise Fail("CFBD_REPLAY_WRONG_SEASON")
    if include_postseason:
        out["games"] = merge_postseason(out["games"], out.pop("games_postseason"))
    return out, raw, receipts


def capture_cfbd(season, key, fetch=http_bytes, include_postseason=False):
    """Returns (parsed capture, raw bytes by source, receipts). Raw bytes are kept for the
    private archive; receipts (sha256, bytes, observed time) are public."""
    # include_postseason (opt-in, bowl season): also fetch seasonType=postseason games; the default
    # regular-season request is unchanged. Merged by merge_postseason().
    q = lambda p, **kw: f"{CFBD}{p}?" + urllib.parse.urlencode(kw)
    eps = {
        "games": q("/games", year=season, seasonType="regular", classification="fbs"),
        **({"games_postseason": q("/games", year=season, seasonType="postseason", classification="fbs")}
           if include_postseason else {}),
        "advanced": q("/stats/season/advanced", year=season, excludeGarbageTime="true"),
        "team_stats": q("/stats/season", year=season),
        "talent": q("/talent", year=season),
        "returning": q("/player/returning", year=season),
        "ratings": q("/ratings/sp", year=season),
        "teams": q("/teams/fbs", year=season),
        "venues": q("/venues"),
        "player_rushing": q("/stats/player/season", year=season, category="rushing"),
        "player_passing": q("/stats/player/season", year=season, category="passing"),
        "player_receiving": q("/stats/player/season", year=season, category="receiving"),
    }
    out, raw, receipts = {}, {}, []
    for name, url in eps.items():
        if name == "advanced":
            try:
                b = _fetch_patient(fetch, url, key, name)
                out[name] = json.loads(b)
            except Exception as e:
                if not _retryable(e):
                    code = getattr(e, "code", None)
                    status = f":{code}" if type(code) is int and 100 <= code <= 599 else ""
                    raise Fail(f"CFBD_{name}_BLOCKED:{type(e).__name__}{status}")
                # Live #583 run 46186400685: the one-shot season aggregate 504s server-side.
                # Same endpoint, same parameters, split by FBS conference; every part must
                # succeed and every team must appear once, else fail closed (no partial league).
                out[name] = _advanced_by_conference(fetch, q, season, key, raw, receipts)
                continue
            raw[name] = b
            receipts.append({"source": name, "provider": "collegefootballdata.com", "bytes": len(b),
                             "sha256": sha256(b), "observed_utc": dt.datetime.now(dt.timezone.utc).isoformat()})
            continue
        try:
            b = _fetch_patient(fetch, url, key, name)
            out[name] = json.loads(b)
        except Exception as e:  # never echo the key; url has no key
            # Numeric HTTP status only (e.g. 401/403/429/5xx), never the body or headers.
            code = getattr(e, "code", None)
            status = f":{code}" if type(code) is int and 100 <= code <= 599 else ""
            raise Fail(f"CFBD_{name}_BLOCKED:{type(e).__name__}{status}")
        raw[name] = b
        receipts.append({"source": name, "provider": "collegefootballdata.com", "bytes": len(b),
                         "sha256": sha256(b), "observed_utc": dt.datetime.now(dt.timezone.utc).isoformat()})
    if include_postseason:
        out["games"] = merge_postseason(out["games"], out.pop("games_postseason"))
    if "advanced__ACC" in raw:
        # Split capture must cover the whole FBS league CFBD itself lists, or league means
        # would silently come from a partial league (e.g. an unrecognized conference code).
        fbs = {t.get("school") for t in out.get("teams", []) if isinstance(t, dict)}
        have = {r["team"] for r in out["advanced"]}
        if not fbs or not fbs <= have:
            raise Fail("CFBD_advanced_BLOCKED:ValueError")
    return out, raw, receipts

# Open-meteo's maximum range. Long-lead forecasts are weak, so each priced game's card note
# states the forecast lead time; a rerun nearer kickoff replaces it.
WEATHER_FORECAST_DAYS = 16
# Requests were sent back to back and open-meteo answered 429 / connection reset (Dec 12 bowl
# run: 27 of 37 games withheld). Space them, and retry ONCE on 429/5xx/timeout/reset only.
WEATHER_MIN_GAP_S, WEATHER_RETRY_SLEEP_S = 1.5, 10
_weather_last = [None]


def weather_url(lat, lon):
    return "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
        "latitude": lat, "longitude": lon, "hourly": "wind_speed_10m,precipitation,snowfall",
        "wind_speed_unit": "mph", "timezone": "UTC", "forecast_days": WEATHER_FORECAST_DAYS})


def weather_bytes(url, fetch=None, sleep=None, clock=None):
    """Paced weather GET. A second failure raises, and the caller withholds the game."""
    import time
    fetch, sleep, clock = fetch or http_bytes, sleep or time.sleep, clock or time.monotonic

    def call():
        if _weather_last[0] is not None:
            wait = WEATHER_MIN_GAP_S - (clock() - _weather_last[0])
            if wait > 0:
                sleep(wait)
        try:
            return fetch(url)
        finally:
            _weather_last[0] = clock()
    try:
        return call()
    except Exception as e:
        if not _retryable(e):
            raise
        sleep(WEATHER_RETRY_SLEEP_S)
        return call()

def _nonneg_finite(v, label):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
        raise Fail(f"WEATHER_VALUE_INVALID:{label}")
    return float(v)


def weather_values(d, kickoff_utc):
    """Translate only captured forecast fields; original response bytes are archived by main."""
    if not isinstance(d, dict) or not isinstance(d.get("hourly"), dict):
        raise Fail("WEATHER_PAYLOAD_MALFORMED")
    hourly = d["hourly"]
    hrs = hourly.get("time")
    if not isinstance(hrs, list):
        raise Fail("WEATHER_PAYLOAD_MALFORMED")
    tgt = kickoff_utc.strftime("%Y-%m-%dT%H:00")
    if tgt not in hrs:
        raise Fail("FORECAST_HOUR_MISSING")
    i = hrs.index(tgt)
    if i + 3 >= len(hrs):
        raise Fail("FORECAST_HOUR_MISSING")
    rows = [i + k for k in range(4)]  # strict 4-hour game window; never duplicate last hour
    for key in ("wind_speed_10m", "precipitation", "snowfall"):
        arr = hourly.get(key)
        if not isinstance(arr, list) or len(arr) <= rows[-1]:
            raise Fail(f"WEATHER_SERIES_SHORT:{key}")
    wind = max(_nonneg_finite(hourly["wind_speed_10m"][j], "wind_speed_10m") for j in rows)
    rain = sum(_nonneg_finite(hourly["precipitation"][j], "precipitation") for j in rows)
    snow = sum(_nonneg_finite(hourly["snowfall"][j], "snowfall") for j in rows)
    ptype = "snow" if snow >= 0.5 else "heavy_rain" if rain >= 6 else "light" if rain >= 0.5 else "none"
    return {"windSpeed": round(wind, 1), "precipitation_type": ptype, "isForecast": True}

# NWS fallback (api.weather.gov: public, no key, US venues). open-meteo's free quota is per IP and
# shared cloud egress IPs exhaust it. The gridpoint series is read into the SAME fields, window and
# thresholds as weather_values: wind = max at the 4 kickoff-window hours; precipitation/snowfall =
# the 4 hours ending at kickoff+3h (open-meteo hourly sums cover the preceding hour), prorated from
# NWS multi-hour blocks. Any window hour not covered by a series fails closed.
NWS_HOST = "https://api.weather.gov/"
NWS_UA = "sportsedge-paper-research (github.com/bighauss/Sportsedge)"
KMH_PER_MPH = 1.609344


def nws_points_url(lat, lon):
    return f"{NWS_HOST}points/{float(lat):.4f},{float(lon):.4f}"


def nws_bytes(url, timeout=60):
    req = urllib.request.Request(url, headers={"Accept": "application/geo+json", "User-Agent": NWS_UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if r.status != 200:
            raise Fail(f"HTTP_{r.status}")
        return r.read()


def _iso_dur_h(d):
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?)?", d)
    if not m or d in ("P", "PT"):
        raise Fail("NWS_DURATION_UNPARSABLE:" + d)
    return int(m.group(1) or 0) * 24 + int(m.group(2) or 0)


def _nws_series(props, key, uom):
    if not isinstance(props, dict):
        raise Fail("WEATHER_PAYLOAD_MALFORMED")
    s = props.get(key) or {}
    if not isinstance(s, dict) or s.get("uom") != uom:
        raise Fail(f"NWS_UNIT_UNEXPECTED:{key}:{s.get('uom') if isinstance(s, dict) else None}")
    out = []
    for v in s.get("values", []):
        start, dur = v["validTime"].split("/")
        t0 = dt.datetime.fromisoformat(start).astimezone(dt.timezone.utc)
        h = _iso_dur_h(dur)
        val = v.get("value")
        if val is None or h <= 0:
            continue
        out.append((t0, t0 + dt.timedelta(hours=h), _nonneg_finite(val, f"nws.{key}")))
    return out


def nws_values(d, kickoff_utc):
    """NWS gridpoint JSON -> {windSpeed, precipitation_type, isForecast}, as weather_values."""
    if not isinstance(d, dict) or not isinstance(d.get("properties"), dict):
        raise Fail("WEATHER_PAYLOAD_MALFORMED")
    p = d["properties"]
    k0 = kickoff_utc.astimezone(dt.timezone.utc).replace(minute=0, second=0, microsecond=0)
    H = dt.timedelta(hours=1)
    wind = _nws_series(p, "windSpeed", "wmoUnit:km_h-1")
    winds = []
    for k in range(4):
        t = k0 + k * H
        hit = [v for a, b, v in wind if a <= t < b]
        if not hit:
            raise Fail("FORECAST_HOUR_MISSING")
        winds.append(hit[0] / KMH_PER_MPH)
    lo, hi = k0 - H, k0 + 3 * H

    def window_sum(key):
        series, total, intervals = _nws_series(p, key, "wmoUnit:mm"), 0.0, []
        for a, b, v in series:
            ca, cb = max(a, lo), min(b, hi)
            if cb > ca:
                intervals.append((ca, cb))
                total += v * ((cb - ca) / (b - a))
        # Merge intervals so overlapping blocks cannot mask an uncovered gap in [lo, hi]
        intervals.sort()
        covered = dt.timedelta(0)
        cur_a, cur_b = None, None
        for a, b in intervals:
            if cur_a is None:
                cur_a, cur_b = a, b
            elif a <= cur_b:
                cur_b = max(cur_b, b)
            else:
                covered += cur_b - cur_a
                cur_a, cur_b = a, b
        if cur_a is not None:
            covered += cur_b - cur_a
        if covered < hi - lo:
            raise Fail("FORECAST_HOUR_MISSING")
        return total
    rain, snow_cm = window_sum("quantitativePrecipitation"), window_sum("snowfallAmount") / 10
    ptype = "snow" if snow_cm >= 0.5 else "heavy_rain" if rain >= 6 else "light" if rain >= 0.5 else "none"
    return {"windSpeed": round(max(winds), 1), "precipitation_type": ptype, "isForecast": True}


def live_weather(lat, lon, kickoff_utc, game_id, raw, receipts, om_get=None, nws_get=None):
    """open-meteo first, NWS on failure. Original bytes and sha256 receipts are kept for every
    response used; returns the weather fields plus "source". Raises Fail -> the game is withheld."""
    om_get, nws_get = om_get or weather_bytes, nws_get or (lambda u: weather_bytes(u, fetch=nws_bytes))
    source = f"weather_game_{game_id}"
    if source in raw or source + "_nws_grid" in raw:
        raise Fail("DUPLICATE_WEATHER_GAME_ID")

    def keep(name, provider, body):
        raw[name] = body
        receipts.append({"source": name, "provider": provider, "game_id": game_id, "bytes": len(body),
                         "sha256": sha256(body), "observed_utc": dt.datetime.now(dt.timezone.utc).isoformat()})
    try:
        body = om_get(weather_url(lat, lon))
        keep(source, "open-meteo.com", body)       # stored before parsing: a bad source still has a receipt
        return {**weather_values(json.loads(body), kickoff_utc), "source": "open-meteo.com"}
    except Exception as om_err:
        om_why = f"{type(om_err).__name__}: {om_err}"
    try:
        pts = nws_get(nws_points_url(lat, lon)); keep(source + "_nws_points", "api.weather.gov", pts)
        url = json.loads(pts)["properties"]["forecastGridData"]
        if not (isinstance(url, str) and url.startswith(NWS_HOST + "gridpoints/")):
            raise Fail("NWS_GRID_URL_UNEXPECTED")
        grid_b = nws_get(url); keep(source + "_nws_grid", "api.weather.gov", grid_b)
        return {**nws_values(json.loads(grid_b), kickoff_utc), "source": "api.weather.gov"}
    except Fail as e:
        raise Fail(f"{e} (open-meteo: {om_why})") from None
    except Exception as e:
        raise Fail(f"NWS {type(e).__name__}: {e} (open-meteo: {om_why})") from None


def fetch_weather(lat, lon, kickoff_utc, game_id=None, fetch=http_json):
    """Standalone weather helper; live runner wraps this with original-byte receipts."""
    return weather_values(fetch(weather_url(lat, lon)), kickoff_utc)

# ---------------------------------------------------------------- model input shaping (no estimates)
REQUIRED_ADV = ["offense.plays", "offense.drives", "offense.ppa", "offense.successRate",
                "offense.explosiveness", "offense.pointsPerOpportunity", "offense.fieldPosition.averageStart",
                "offense.rushingPlays.ppa", "offense.passingPlays.ppa", "offense.passingPlays.rate",
                "defense.ppa", "defense.successRate", "defense.explosiveness",
                "defense.pointsPerOpportunity", "defense.havoc.total",
                "defense.rushingPlays.ppa", "defense.passingPlays.ppa"]

def missing_adv(row):
    return [k for k in REQUIRED_ADV if M.g(row, k) is None]

DUP_GAME_WINDOW_S = 6 * 3600


def duplicate_matchup_teams(games, now_utc):
    """Teams in a completed pre-run game that also appears under another id (same two teams,
    kickoffs within DUP_GAME_WINDOW_S). Used by run() only; games_played itself is unchanged
    because the registered C431-A history build calls it."""
    kick, out = {}, set()
    for g in games:
        if not g.get("completed") or g.get("id") in (None, "", 0):
            continue
        try:
            ko = dt.datetime.fromisoformat(g["startDate"].replace("Z", "+00:00"))
        except (KeyError, AttributeError, TypeError, ValueError):
            continue
        if ko >= now_utc:
            continue
        pair = frozenset((g.get("homeTeam"), g.get("awayTeam")))
        for other_id, other in kick.get(pair, ()):
            if other_id != str(g["id"]) and abs((other - ko).total_seconds()) < DUP_GAME_WINDOW_S:
                out.update(pair)
        kick.setdefault(pair, []).append((str(g["id"]), ko))
    return out


def games_played(games, now_utc):
    """Count only unique, previously completed game IDs observed in the live snapshot.

    A missing or duplicate event ID makes every involved team's denominator
    unknown; the caller withholds that team rather than silently undercounting
    or inflating its per-game production.
    """
    seen, ambiguous = {}, set()
    for g in games:
        sides = {g.get("homeTeam"), g.get("awayTeam")}
        game_id = g.get("id")
        if game_id in (None, "", 0):
            ambiguous.update(sides)
            continue
        key = str(game_id)
        if key in seen:
            ambiguous.update(sides)
            ambiguous.update((seen[key].get("homeTeam"), seen[key].get("awayTeam")))
            continue
        seen[key] = g
    n = {}
    for g in seen.values():
        if not g.get("completed"):
            continue
        try:
            ko = dt.datetime.fromisoformat(g["startDate"].replace("Z", "+00:00"))
            past = ko < now_utc
        except (KeyError, AttributeError, TypeError, ValueError):
            ambiguous.update((g.get("homeTeam"), g.get("awayTeam")))    # count unknown: withhold, never crash
            continue
        if past:
            for t in (g["homeTeam"], g["awayTeam"]):
                n[t] = n.get(t, 0) + 1
    for t in ambiguous:
        n.pop(t, None)
    return n

def with_games(adv, gp, status=None):
    """Copies of advanced rows with an explicit `games` count; rows lacking a count are left
    without one and flagged by the caller (no estimate is inserted). When the caller
    supplies the per-team vintage status map, each copy is stamped with it, so a
    schedule-derived count substituted for an evidence-free row is labelled
    UNVERIFIED_VINTAGE rather than masquerading as the row's own verified claim."""
    out = []
    for r in adv:
        r2 = dict(r)
        if gp.get(r["team"]):
            r2["games"] = gp[r["team"]]
        if status is not None:
            r2["vintage_status"] = status.get(r["team"], "VERIFIED")
        out.append(r2)
    return out

def sp_relative(ratings):
    """CFBD SP+ offense/defense are absolute; the model expects points vs average team."""
    ro = [g for g in ratings if g.get("team") and g.get("team") != "nationalAverages"
          and M.g(g, "offense.rating") is not None and M.g(g, "defense.rating") is not None]
    if not ro:
        return {}
    mo = sum(M.g(r, "offense.rating") for r in ro) / len(ro)
    md = sum(M.g(r, "defense.rating") for r in ro) / len(ro)
    return {r["team"]: {"team": r["team"], "rating": r.get("rating"),
                        "offense": {"rating": M.g(r, "offense.rating") - mo},
                        "defense": {"rating": M.g(r, "defense.rating") - md}} for r in ro}

def team_volume(team_stats):
    v = {}
    for r in team_stats:
        v.setdefault(r["team"], {})[r.get("statName")] = float(r.get("statValue") or 0)
    return v

def player_table(cap):
    """Keyed by (team, CFBD playerId). Rows without a provider ID are dropped (never name-keyed).
    A playerId seen on two teams or under two names is quarantined."""
    p, names, teams = {}, {}, {}
    for cat in ("rushing", "passing", "receiving"):
        for r in cap["player_" + cat]:
            pid = r.get("playerId")
            if pid in (None, "", 0):
                continue
            pid = str(pid)
            names.setdefault(pid, set()).add(r["player"]); teams.setdefault(pid, set()).add(r["team"])
            p.setdefault((r["team"], pid), {"name": r["player"]})[f"{cat}.{r['statType']}"] = float(r["stat"] or 0)
    bad = {pid for pid in names if len(names[pid]) > 1 or len(teams[pid]) > 1}
    return {k: v for k, v in p.items() if k[1] not in bad}

def usage_row(player, team, market, stats, vol):
    tv = vol.get(team, {})
    ra, pa = tv.get("rushingAttempts"), tv.get("passAttempts")
    s = stats
    if market == "rush_yds":
        car = s.get("rushing.CAR")
        if not car or not ra: return None
        return {"share": car / ra, "eff": s.get("rushing.YDS", 0) / car}
    if market == "pass_yds":
        att = s.get("passing.ATT")
        if not att or not pa: return None
        return {"share": att / pa, "eff": s.get("passing.YDS", 0) / att}
    if market in ("rec_yds", "receptions"):
        rec = s.get("receiving.REC")
        if not rec or not pa: return None
        return {"share": rec / pa, "eff": (s.get("receiving.YDS", 0) / rec) if market == "rec_yds" else 1.0}
    return None

def match_player(name, teams, ptable, truncated=False):
    """Exact normalized name within the game's two teams -> exactly one provider ID.
    Prefix match only for names DraftKings truncated with an ellipsis. Otherwise None."""
    n = norm(name)
    hits = [k for k, v in ptable.items() if k[0] in teams and
            (norm(v["name"]) == n or (truncated and norm(v["name"]).startswith(n)))]
    return hits[0] if len(hits) == 1 else None

# ---------------------------------------------------------------- run
def _capture_vintage(capture_observed_utc, now_utc):
    """Classify the capture-level fetch time as vintage evidence.

    Live CFBD advanced payloads carry no per-row timestamp, so the capture's
    own fetch time (the advanced receipts' observed_utc, threaded in by main)
    is the only vintage evidence most live rows have. Returns (state, when):
    state is "OK" (fetch precedes the cutoff: stamp-less rows may be stamped
    CAPTURE_VERIFIED from it), "POST_CUTOFF" (fetch at/after the cutoff: rows
    with no evidence of their own cannot be shown point-in-time and are
    withheld), or None (no usable capture time: rows stay UNVERIFIED_VINTAGE)."""
    if capture_observed_utc is None:
        return None, None
    if isinstance(capture_observed_utc, dt.datetime):
        t = capture_observed_utc if capture_observed_utc.tzinfo else None
    else:
        t = _parse_vintage_ts(capture_observed_utc)
    if t is None:
        return None, None
    return ("POST_CUTOFF", t) if t >= now_utc else ("OK", t)

EVALUATED_FIELDS = ("gameId", "game", "market", "pick", "line", "odds", "direction", "proj", "p_model", "p_market", "p_blend",
                    "p_push", "ev_raw", "ev_blend", "vintage_status", "input_sha256", "ctx_inputs_sha256")


def row_reasons(r, bowl_ids, on_card):
    """Every reason one priced row is off the card ([] = on it). The model's own filter drops a row without
    naming it, so a reader of the holds alone could bring a contradicted row back as a pick."""
    out = [] if r["ev_blend"] > 0 else ["NO_POSITIVE_BLENDED_EV"]
    if M.contradicts(r):
        out.append("CONTRADICTS_PROJECTION")
    for refused in (bowl_over_bias([r], bowl_ids)[1], gap_hold([r])[1], ml_band_hold([r])[1]):
        out += [w.split(": ")[1].split(" ")[0] for _, w in refused]
    return out if out or id(r) in on_card else ["STACK_CAP"]


def verify_pricing_blend(rows):
    """Check frozen pricing arithmetic before ranking. This confers no approval."""
    w = M.P_BLEND_MODEL
    for row in rows:
        market = row["p_market"] * (1 - row.get("p_push", 0.0))
        expected = w * row["p_model"] + (1 - w) * market
        if not abs(expected - row["p_blend"]) <= 1e-10:
            raise Fail("CFB_PRICING_BLEND_MISMATCH")


def run(intake, cap, now_utc, weather_fetch=fetch_weather, allow_no_injury_feed=False, legacy_inputs=False,
        injury_file=None, quarantine_unsupported=True, capture_observed_utc=None,
        weather_unverified=False):
    if sha256(open(M.__file__, "rb").read()) != MODEL_SHA256_PIN:
        raise Fail("FROZEN_MODEL_FILE_SHA_DRIFT")
    refuse_post_cutoff_completions(cap["games"], now_utc)
    capture_state, capture_when = _capture_vintage(capture_observed_utc, now_utc)
    if legacy_inputs:
        adv, vintage_bad, unverified = cap["advanced"], {}, {}
        gated_cap, obs, input_unverified = cap, [], {}
    else:
        _intake_clock_gate(intake, now_utc)
        gp = games_played(cap["games"], now_utc)
        for t in duplicate_matchup_teams(cap["games"], now_utc):   # one game under two ids: count unknown
            gp.pop(t, None)
        adv_bad = aggregate_vintage_withheld(cap["advanced"], gp, now_utc)
        unverified = aggregate_vintage_unverified(cap["advanced"], adv_bad)
        if capture_state == "POST_CUTOFF":
            for t in list(unverified):
                adv_bad[t] = (f"capture fetch time {capture_when.isoformat()} at/after forecast "
                              f"cutoff {now_utc.isoformat()} and the aggregate row carries no "
                              f"vintage evidence of its own")
            unverified = {}
        # The uniform gate over every other channel. adv_bad stays the
        # advanced-only set (it alone drives the advanced rows' vintage
        # labels and the league-means exclusion -- the means are a function
        # of advanced rows only); vintage_bad is the combined team set whose
        # games are withheld, whatever channel the taint came through.
        gated = gate_input_tables(cap, now_utc, capture_state, capture_when)
        gated_cap = gated["cap"]
        vintage_bad = {**adv_bad, **gated["bad"]}
        # The advanced rows' vintage labels describe the advanced rows' own
        # evidence, so status is computed from the advanced-only unverified
        # set; the other channels' unverified teams are surfaced separately
        # (ctx["input_vintage_unverified"] -> eligibility), never merged into
        # the advanced map whose meaning round 3 fixed.
        status = {r["team"]: ("WITHHELD" if r["team"] in adv_bad else
                              "CAPTURE_VERIFIED" if r["team"] in unverified and capture_state == "OK" else
                              "UNVERIFIED_VINTAGE" if r["team"] in unverified else "VERIFIED")
                  for r in cap["advanced"]}
        input_unverified = {t: w for t, w in gated["unverified"].items()
                            if t not in vintage_bad and t not in unverified}
        if capture_state == "OK":
            unverified = {}
        adv = with_games(cap["advanced"], gp, status)
        obs = [t for r in cap["advanced"] if r["team"] not in adv_bad
               for _, raw in _stamp_fields(r) for t in [_parse_vintage_ts(raw)] if t is not None]
        obs += gated["obs"]
        if capture_state == "OK":
            obs.append(capture_when)
    teamkey = {norm(r["team"]): r["team"] for r in adv}
    def resolve(name):
        if not isinstance(name, str):
            return None
        n = norm(name.replace("…", ""))
        for c in [n] + ALIASES.get(n, []):
            if c in teamkey: return teamkey[c]
        c = [v for k, v in teamkey.items() if k.startswith(n)] if name.endswith("…") else []
        return c[0] if len(c) == 1 else None
    try:
        if injury_file is not None:   # (doc, path): manual phone file overrides inline intake rows
            merged = INJ.merge(intake.copy(), injury_file[0], injury_file[1], resolve)
        else:
            merged = INJ.clean_inline(intake, resolve) if "injuries" in intake and not legacy_inputs else dict(intake)
    except INJ.InjuryFileError as e:
        raise Fail(str(e)) from None
    intake.clear(); intake.update(merged)
    if "injuries" not in intake and not allow_no_injury_feed:
        raise Fail("INJURY_INTAKE_MISSING")
    if not legacy_inputs:
        inj_bad, inj_obs = gate_injury_rows(intake, now_utc)
        vintage_bad = {**vintage_bad, **inj_bad}
        obs += inj_obs
    observed_max = max(obs) if obs else None
    # Injury review-clock gate (C1 round 5): with an unverifiable review
    # clock a team's injury rows are excluded from the projection inputs entirely
    # (so the ctx digest binds the exclusion), and the lines loop withholds
    # every game of that team.
    inj_blocked = {} if legacy_inputs else _injury_review_blocks(intake, now_utc)
    inj = [r for r in intake.get("injuries", []) if not inj_blocked or r.get("team") not in inj_blocked]
    venues = {v.get("id"): v for v in gated_cap["venues"]}
    ctx = {"adv": M.by(adv, "team"),
           "lm": M.league_means([r for r in adv if r["team"] not in adv_bad]) if not legacy_inputs
                 else M.league_means(adv),
           "aggregate_vintage_withheld": vintage_bad,
           "aggregate_vintage_unverified": unverified,
           "input_vintage_unverified": input_unverified,
           "input_vintage_dropped": [] if legacy_inputs else gated["dropped"],
           "talent": M.by(gated_cap["talent"], "team"), "ret": M.by(gated_cap["returning"], "team"),
           "ratings": sp_relative(gated_cap["ratings"]), "teams": M.by(gated_cap["teams"], "school"),
           "venues": {}, "injuries": inj, "weather": {}, "rest": {}, "cross": {}, "usage": [],
           # Fixture/replay weather carries no per-game receipt and no vintage
           # validation (C1 round 5): the run is marked, every weather entry
           # is stamped UNVERIFIED_WEATHER below, and the doc-level marker
           # blocks ledger freezing (see freeze_ledger).
           "weather_vintage": "UNVERIFIED_WEATHER" if weather_unverified else None}
    ctx["observed_max_utc"] = observed_max.isoformat() if observed_max is not None else None
    # ctx_inputs_sha256 (audit C2): input_sha256 binds only the game, the line
    # and the two teams' aggregate rows, but the model also reads the league
    # means (a function of EVERY team's row), talent/returning, ratings,
    # injuries, rest, cross and usage -- and prop forecasts derive from the
    # team-volume and player tables. The base digest covers all of those;
    # each game's hash folds in its own weather entry on top of the base.
    ptable_all, vol_all = player_table(gated_cap), team_volume(gated_cap["team_stats"])
    ctx_base_digest = _input_sha256({
        "adv": ctx["adv"], "lm": ctx["lm"], "talent": ctx["talent"], "ret": ctx["ret"],
        "ratings": ctx["ratings"], "teams": ctx["teams"], "venues": ctx["venues"],
        "injuries": ctx["injuries"], "rest": ctx["rest"], "cross": ctx["cross"],
        "usage": ctx["usage"], "team_volume": vol_all,
        "player_table": sorted([[t, pid, row] for (t, pid), row in ptable_all.items()])})
    ctx["ctx_inputs_base_sha256"] = ctx_base_digest
    base_ctx_hash = _input_sha256({"ctx_inputs_base": ctx_base_digest, "weather": None})
    games_by_pair = {}
    for g in cap["games"]:
        if g.get("completed"): continue
        k = (g["awayTeam"], g["homeTeam"])
        games_by_pair[k] = None if k in games_by_pair else g     # duplicate pair -> unusable
    games_by_pair = {k: v for k, v in games_by_pair.items() if v is not None}
    ptable, vol = ptable_all, vol_all
    rows, projs, withheld, meta, bowl_ids = [], [], list(intake.get("injuries_not_applied", ())), {}, set()
    fbs = {t["school"] for t in gated_cap["teams"] if t.get("school")}
    if legacy_inputs:
        print(LEGACY_INPUT_STAMP, file=sys.stderr)
    props = intake.get("props", [])
    coverage = [{**p, "reason": "NO_ELIGIBLE_GAME", "selection_eligible": False} for p in props]
    for p, record in zip(props, coverage):
        record["input_sha256"] = _input_sha256(p)  # the offer this record derives from
        record["ctx_inputs_sha256"] = base_ctx_hash  # refined to the game's hash when matched below
        if not legacy_inputs:
            pstate, _, pwhy = _row_vintage_state(p, now_utc)
            if pstate == "BAD":
                record["reason"] = "VINTAGE_UNVERIFIABLE"
                record["vintage_blocked"] = pwhy
                withheld.append((f"{p.get('away')} @ {p.get('home')}",
                                 f"prop {p.get('player')} {p.get('market')}: "
                                 f"VINTAGE_UNVERIFIABLE -> {pwhy}"))
    ctx["prop_coverage"] = coverage
    for record in coverage:
        if not quarantine_unsupported:
            record["support_quarantine"] = "DISABLED_RESEARCH_ONLY"
        if legacy_inputs:
            record["input_integrity"] = LEGACY_INPUT_STAMP
    # a game listed twice in the intake (same or conflicting quotes) is withheld whole, never priced twice
    pair = lambda L: (resolve(L["awayTeam"]) or L["awayTeam"], resolve(L["homeTeam"]) or L["homeTeam"])
    n_lines, named = {}, []
    for L in intake["lines"]:
        if not isinstance(L, dict) or not all(isinstance(L.get(k), str) and L[k].strip() for k in ("awayTeam", "homeTeam")):
            withheld.append(("unnamed game", "LINE_NEEDS_TWO_TEAM_NAMES: the record is not priced")); continue
        named.append(L)
        n_lines[pair(L)] = n_lines.get(pair(L), 0) + 1
    for L in named:
        label = f"{L['awayTeam']} @ {L['homeTeam']}"
        if n_lines[pair(L)] > 1:
            withheld.append((label, f"DUPLICATE_INTAKE_GAME: {n_lines[pair(L)]} intake lines for one game")); continue
        A, H = resolve(L["awayTeam"]), resolve(L["homeTeam"])
        if not A or not H:
            withheld.append((label, "team not in CFBD FBS advanced stats (FCS or unmatched name); NO_FITTED_SUPPORT")); continue
        if not legacy_inputs:
            bad = [f"{t}: {', '.join(missing_adv(ctx['adv'][t]))}" for t in (A, H) if missing_adv(ctx["adv"][t])]
            bad += [f"{t}: games played unknown" for t in (A, H) if not ctx["adv"][t].get("games")]
            if bad:
                withheld.append((label, "required input missing -> " + "; ".join(bad))); continue
            vint = [f"{t}: {vintage_bad[t]}" for t in (A, H) if t in vintage_bad]
            if vint:
                withheld.append((label, "AGGREGATE_VINTAGE_UNVERIFIABLE -> " + "; ".join(vint))); continue
            if any(t in inj_blocked for t in (A, H)):
                withheld.append((label, "INJURY_VINTAGE_UNVERIFIABLE -> "
                                 + "; ".join(f"{t}: {inj_blocked[t]}" for t in (A, H) if t in inj_blocked))); continue
            lstate, line_time, lwhy = _row_vintage_state(L, now_utc)
            if "asof_utc" in intake and (line_time is None or line_time > _parse_vintage_ts(intake["asof_utc"])):
                withheld.append((label, "LINE_VINTAGE_UNVERIFIABLE: missing or after intake cutoff"))
                continue
            if lstate == "BAD":
                withheld.append((label, "LINE_VINTAGE_UNVERIFIABLE -> " + lwhy)); continue
        g = games_by_pair.get((A, H))
        if not g:
            why = "home/away orientation mismatch with CFBD" if games_by_pair.get((H, A)) else "no CFBD game record"
            withheld.append((label, why)); continue
        if quarantine_unsupported and no_fitted_support(g, (A, H), fbs):
            withheld.append((label, "NO_FITTED_SUPPORT: school outside FBS rating population")); continue
        if L.get("cfbd_game_id") is not None and str(L["cfbd_game_id"]) != str(g["id"]):
            withheld.append((label, f"intake game id {L['cfbd_game_id']} != CFBD {g['id']}")); continue
        if g.get("seasonType") == "postseason":
            bowl_ids.add(g["id"])
        # CFBD marks an unscheduled kickoff with startTimeTBD and a placeholder startDate.
        # That placeholder must not drive the kickoff, line-vintage or forecast-window checks.
        why = kickoff_tbd(g)
        if why:
            withheld.append((label, why)); continue
        try:
            ko = dt.datetime.fromisoformat(g["startDate"].replace("Z", "+00:00"))
        except (KeyError, AttributeError, TypeError, ValueError):
            ko = None
        if ko is None or ko.tzinfo is None:
            withheld.append((label, "KICKOFF_TIME_INVALID: CFBD start date is missing or unreadable")); continue
        if L.get("kickoff_ct"):
            try:
                gap_s = kickoff_ct_gap(L["kickoff_ct"], ko)
            except ValueError:
                withheld.append((label, f"KICKOFF_CT_UNREADABLE: {L['kickoff_ct']!r}")); continue
            if gap_s > 20 * 60:
                withheld.append((label, f"kickoff mismatch: DK {L['kickoff_ct']} CT vs CFBD {ko.astimezone(CT):%-I:%M %p} CT")); continue
        if g.get("completed") or ko <= now_utc:
            withheld.append((label, f"kicked off {ko.astimezone(CT):%-I:%M %p} CT before run")); continue
        # Unknown venue status is not an eligible home game; quarantine before
        # weather/adjustments/projection rather than bool(None) -> False.
        try:
            require_cfbd_neutral_flag(g)
        except Fail as exc:
            withheld.append((label, str(exc))); continue
        ven = venues.get(g.get("venueId"), {})
        dome = bool(ven.get("dome"))
        if not dome:
            lat = next((v for v in (ven.get("latitude"), M.g(ven, "location.x"), M.g(ven, "location.latitude")) if v is not None), None)
            lon = next((v for v in (ven.get("longitude"), M.g(ven, "location.y"), M.g(ven, "location.longitude")) if v is not None), None)
            if lat is None:
                withheld.append((label, "venue coordinates missing -> no forecast")); continue
            try:
                w = weather_fetch(lat, lon, ko.astimezone(dt.timezone.utc), g["id"])
            except Exception as e:
                withheld.append((label, f"weather forecast unavailable ({e})")); continue
            w = dict(w); weather_source = w.pop("source", None)
            ctx["weather"][g["id"]] = {**w, "gameId": g["id"], "roof": "open",
                                       **({"vintage_status": "UNVERIFIED_WEATHER"}
                                          if weather_unverified else {})}
            weather_lead_d = (ko - now_utc).total_seconds() / 86400
        line = dict(L, homeTeam=H, awayTeam=A)
        try:
            pj = M.run_game(g, ctx)
        except Exception as e:
            withheld.append((label, f"model error: {e}")); continue
        if not dome:   # kept out of notes: notes must equal the frozen model's (parity test)
            pj["weather_lead_d"] = round(weather_lead_d, 1)
            if weather_source:
                pj["weather_source"] = weather_source
        if "injuries" not in intake:
            pj["notes"].append("injuries: none supplied")
        else:
            gap = [] if legacy_inputs else _injury_coverage_gap(intake, (A, H), now_utc)
            if gap: pj["notes"].append("injury coverage missing: " + ", ".join(gap))
            for r in intake.get("injuries_listed", []):
                if r["team"] in (A, H):
                    pj["notes"].append(f"injury {r['team']} {r['player']} {r['status']} "
                                       f"{'applied ' + r['role'] if r['applied'] else 'listed only'} [{r['source']}]")
        pj["kickoff_ct"] = f"{ko.astimezone(CT):%-I:%M %p} CT"; pj["kickoff_utc"] = ko.isoformat()
        if not quarantine_unsupported:
            pj["notes"].append("NO_FITTED_SUPPORT_QUARANTINE_DISABLED")
        if legacy_inputs:
            pj["notes"].append(LEGACY_INPUT_STAMP)
        pj["market_home_ml_p"], pj["mid_favourite_ml_band"] = home_market_ml_band(line)
        # Per-row lineage: hash the exact forecast inputs (game record, both
        # teams' shaped aggregate rows -- vintage_status included, so the
        # hash changes if a row's vintage classification changes -- and the
        # priced line). The game's card rows carry the same hash, the same
        # ctx-wide hash, and the same vintage statuses.
        pj["input_sha256"] = _input_sha256({
            "game": g, "line": line,
            "adv": [ctx["adv"][t] for t in (A, H)]})
        pj["ctx_inputs_sha256"] = _input_sha256({
            "ctx_inputs_base": ctx_base_digest, "weather": ctx["weather"].get(g["id"])})
        pj["vintage_status"] = ({t: ctx["adv"][t].get("vintage_status") for t in (A, H)}
                                if not legacy_inputs else {})
        projs.append(pj)
        if any(OS.excluded(t) for t in (L["awayTeam"], L["homeTeam"], A, H)):
            # owner rule is "not priced": the game is projected but no row is priced
            withheld.append((label, OS.EXCLUSION_REASON)); continue
        line, bad_quotes = admit_quotes(line, label)
        withheld += bad_quotes
        game_rows, scope_refused = (apply_owner_price_scope(M.price_game(pj, line)) if APPLY_OWNER_PRICE_SCOPE
                                    else (M.price_game(pj, line), []))
        for row in game_rows:
            row["input_sha256"] = pj["input_sha256"]
            row["ctx_inputs_sha256"] = pj["ctx_inputs_sha256"]
            row["vintage_status"] = pj["vintage_status"]
            if row["market"] == "ML":
                row["market_home_ml_p"] = pj["market_home_ml_p"]
                row["mid_favourite_ml_band"] = pj["mid_favourite_ml_band"]
        rows += game_rows; withheld += scope_refused
        alt_rows, alt_refused = ALT.price_alts(pj, line, quote_sanity)
        for row in alt_rows:
            row["input_sha256"] = pj["input_sha256"]
            row["ctx_inputs_sha256"] = pj["ctx_inputs_sha256"]
            row["vintage_status"] = pj["vintage_status"]
        rows += alt_rows; withheld += [(label, why) for why in alt_refused]
        for mk, need in (("homeTT", f"{H} team total"), ("awayTT", f"{A} team total")):
            if line.get(mk) is None: withheld.append((label, f"{need}: no line in intake"))
        # One-sided milestones have no no-vig pair, so keep them out of the ranker.
        for p, record in zip(props, coverage):
            if record.get("vintage_blocked"): continue
            if resolve(p["away"]) != A or resolve(p["home"]) != H: continue
            record["cfbd_game_id"] = g["id"]
            record["ctx_inputs_sha256"] = pj["ctx_inputs_sha256"]
            record["vintage_status"] = pj["vintage_status"]
            try:
                prop_line, prop_odds = float(p["line"]), float(p["overOdds"])
                valid_quote = (math.isfinite(prop_line) and prop_line >= 0
                               and math.isfinite(prop_odds) and abs(prop_odds) >= 100
                               and prop_odds.is_integer()
                               and type(p["line"]) is not bool and type(p["overOdds"]) is not bool)
            except (KeyError, TypeError, ValueError, OverflowError):
                valid_quote = False
            if not valid_quote:
                record["reason"] = "INVALID_ONE_SIDED_QUOTE"
                withheld.append((label, "one-sided prop: invalid line or American odds")); continue
            hit = match_player(p["player"], (A, H), ptable, p.get("truncated", False))
            if not hit:
                record["reason"] = "PLAYER_IDENTITY_UNRESOLVED"
                withheld.append((label, f"prop {p['player']} {p['market']}: player identity not unique in CFBD")); continue
            team, pid = hit; player = ptable[hit]["name"]
            record["player_id"] = pid
            u = usage_row(player, team, p["market"], ptable[hit], vol)
            if not u:
                record["reason"] = "NO_SEASON_USAGE"
                withheld.append((label, f"prop {player} {p['market']}: no season usage")); continue
            mm, why = M.project_prop({"team": team, "market": p["market"], **u}, pj, ctx)
            if not math.isfinite(mm) or mm < 0:
                record["reason"] = "INVALID_MODEL_MEAN"
                withheld.append((label, f"prop {player} {p['market']}: invalid model mean")); continue
            sd_f = M.PROP_SD_FRAC.get(p["market"], 0.45)
            p_imp = M.imp(prop_odds)
            sd_line = max(1.0, sd_f * prop_line)
            mkt_mean = prop_line + sd_line * M.N.inv_cdf(min(max(p_imp, 1e-4), 1 - 1e-4))
            # P0 independent projections (#57): the forecast mean is the model's own projection.
            # The DK-implied mean is kept only as a comparison diagnostic, never as an input.
            po = M.pgt(mm, prop_line, max(1.0, sd_f * mm))
            record.update(reason="ONE_SIDED_PROP_NO_NOVIG_PAIR", model_mean=mm, model_p_at_line=po,
                          market_implied_p_with_vig=p_imp, market_implied_mean_diagnostic=mkt_mean,
                          projection_reason=why)
            # One-sided quotes have no opposite price, so they never become card
            # rows. PRICE_CFB_PROPS remains the default-off owner switch and does
            # not override that. Diagnostics stay on the coverage record only.
    verify_pricing_blend(rows)
    card, bias_refused = bowl_over_bias(M.finalize(rows), bowl_ids)
    card, gap_refused = gap_hold(card)
    card, band_refused = ml_band_hold(card)
    card, capped = lane_caps(card)
    withheld += bias_refused + gap_refused + band_refused + capped
    # Every priced market is saved, not only the card's plays: these rows are the only pregame record
    # that shows what the model was offered and passed on, so the denominator is whole.
    ctx["evaluated"] = [{k: r.get(k) for k in EVALUATED_FIELDS} | {"admitted": not why, "reasons": why}
                        for r, why in ((r, row_reasons(r, bowl_ids, {id(x) for x in card})) for r in rows)]
    for row in card:
        row["pricing_model_weight"] = M.P_BLEND_MODEL
        row.pop("stars", None)
        row.pop("flames", None)
        if not quarantine_unsupported:
            row["support_quarantine"] = "DISABLED_RESEARCH_ONLY"
        if legacy_inputs:
            row["input_integrity"] = LEGACY_INPUT_STAMP
    if legacy_inputs:
        withheld = [(lab, why + "; " + LEGACY_INPUT_STAMP) for lab, why in withheld]
    return card, projs, withheld, ctx

INJURY_MAX_AGE_H = 6

def eligibility(intake, now_utc, teams=(), aggregate_vintage_unverified=(),
                input_vintage_unverified=(), weather_vintage=None, tree_dirty=False):
    """Card-level eligibility. This runner never emits official wagers: the model is unvalidated.
    Reasons are listed so a missing input is never mistaken for a model finding."""
    reasons = ["MODEL_UNVALIDATED_PAPER_0U"]
    if weather_vintage == "UNVERIFIED_WEATHER":
        reasons.append("UNVERIFIED_WEATHER: fixture/replay weather carries no "
                       "per-game receipt or vintage validation")
    if tree_dirty:
        reasons.append("CODE_TREE_DIRTY: the code that ran differs from the stamped commit")
    if aggregate_vintage_unverified:
        reasons.append("AGGREGATE_VINTAGE_UNVERIFIED: " + ", ".join(sorted(aggregate_vintage_unverified)))
    if input_vintage_unverified:
        reasons.append("INPUT_VINTAGE_UNVERIFIED: " + ", ".join(sorted(input_vintage_unverified)))
    if "injuries" not in intake:
        reasons.append("INJURY_INTAKE_MISSING")
    else:
        rv = intake.get("injuries_reviewed_utc")
        if not rv:
            reasons.append("INJURY_REVIEW_TIME_MISSING")
        else:
            try:
                reviewed = dt.datetime.fromisoformat(rv.replace("Z", "+00:00"))
                delta = (now_utc - reviewed).total_seconds()
            except (ValueError, TypeError):
                reasons.append("INJURY_REVIEW_TIME_INVALID")
            else:
                if delta < 0:
                    reasons.append("INJURY_REVIEW_FUTURE")
                elif delta > INJURY_MAX_AGE_H * 3600:
                    reasons.append("INJURY_REVIEW_STALE")
        gap = _injury_coverage_gap(intake, teams, now_utc)
        if gap: reasons.append("INJURY_COVERAGE_PARTIAL: " + ", ".join(gap))
    return {"state": "RESEARCH_ONLY", "official_counted": 0, "approved_stake_u": 0, "reasons": reasons}

def _observed_max(receipts, intake, extra):
    """Latest input observation time available to the run, or None: capture /
    fetch receipt times, the intake's own capture time when it is a parseable
    aware timestamp, and the run's aggregate stamp maximum (extra)."""
    cands = []
    for r in receipts or ():
        if isinstance(r, dict):
            t = _parse_vintage_ts(r.get("observed_utc"))
            if t is not None:
                cands.append(t)
    if isinstance(intake, dict):
        t = _parse_vintage_ts(intake.get("captured"))
        if t is not None:
            cands.append(t)
    if extra is not None:
        t = extra if isinstance(extra, dt.datetime) else _parse_vintage_ts(extra)
        if t is not None and t.tzinfo:
            cands.append(t)
    return max(cands) if cands else None

def to_doc(card, projs, withheld, intake, now_utc, receipts, *, prop_coverage=(), evaluated=(),
           aggregate_vintage_unverified=(), input_vintage_unverified=(), observed_max_utc=None,
           weather_vintage=None):
    """Two separate records: raw model projections and the market-adjusted card."""
    lineage = run_lineage(now_utc, _observed_max(receipts, intake, observed_max_utc))
    raw = []
    for p in projs:
        rec = {"game": f"{p['away']} @ {p['home']}", "cfbd_game_id": p["game"]["id"], "kickoff_utc": p["kickoff_utc"],
               "kickoff_ct": p["kickoff_ct"], "pts_home": p["pts_home"], "pts_away": p["pts_away"],
               "margin": p["margin"], "total": p["total"], "plays": p["plays"], "ratings_pts": p["ratings_pts"],
               "matchup_pts": p["matchup_pts"], "hfa": p["hfa"], "weather": p["weather"],
               "weather_lead_d": p.get("weather_lead_d"), "weather_source": p.get("weather_source"),
               "notes": p["notes"],
               "market_home_ml_p": p.get("market_home_ml_p"), "mid_favourite_ml_band": p.get("mid_favourite_ml_band", False),
               "vintage_status": p.get("vintage_status"),
               "input_sha256": p["input_sha256"], "ctx_inputs_sha256": p["ctx_inputs_sha256"]}
        rec.update(lineage)
        raw.append(require_lineage(rec))
    ko = {r["game"]: r["kickoff_utc"] for r in raw}
    rows = []
    import cfb_push_challenger as CH
    for r in card:
        r = {k: v for k, v in r.items() if k not in ("p_blend", "ev_blend", "stars", "flames")} | {
            "p_blend": r["p_blend"], "ev_blend": r["ev_blend"], "kickoff_utc": ko.get(r["game"])}
        # Nov 29 2026: show the push-aware / market-anchored challenger beside the frozen row.
        # Frozen p/EV/rank are untouched; unvalidated tiers are not serialized.
        c = CH.reprice(r)
        r.update({k: c[k] for k in c if k.startswith("challenger_")})
        r.update(lineage)
        rows.append(require_lineage(r))
    coverage = []
    for rec in prop_coverage:
        rec = {**rec, **lineage}
        coverage.append(require_lineage(rec))
    from collections import Counter
    source_summary = {
        "receipt_counts": dict(Counter(r.get("provider") or "unspecified" for r in receipts)),
        "projected_games_by_weather_source": dict(Counter(
            g.get("weather_source") or "no_named_source" for g in raw)),
    }
    return {"model_projections": {"schema": "sportsedge-cfb-run-it-raw-v1",
                                  "model_file_sha256": sha256(open(M.__file__, "rb").read()),
                                  "run_utc": now_utc.isoformat(), "lineage": lineage,
                                  "weather_vintage": weather_vintage, "games": raw},
            "card": {"schema": "sportsedge-cfb-run-it-card-v1", "run_utc": now_utc.isoformat(),
                     "lineage": lineage, "weather_vintage": weather_vintage,
                     "pricing_model_weight": M.P_BLEND_MODEL, "lines_captured": intake.get("captured"), "eligibility": eligibility(intake, now_utc, [t for p in projs for t in (p["away"], p["home"])], aggregate_vintage_unverified, input_vintage_unverified, weather_vintage=weather_vintage, tree_dirty=bool(lineage["tree_dirty"])),
                     "input_coverage": source_summary, "receipts": receipts, "rows": rows,
                     "evaluated": [dict(r, kickoff_utc=ko.get(r["game"])) for r in evaluated], "withheld": [list(w) for w in withheld],
                     "prop_coverage": coverage}}

def recheck(doc, now_utc):
    """Immediately before publication: anything that has kicked off, or is over the 12-point hold (a card
    written before that rule), moves to withheld."""
    c = doc["card"]; keep = []
    c["rows"], over = gap_hold(c["rows"])
    c["withheld"] += [list(x) for x in over]
    started = {g["game"] for g in doc["model_projections"]["games"]
               if dt.datetime.fromisoformat(g["kickoff_utc"]) <= now_utc}
    for r in c["rows"]:
        if r["game"] in started:
            c["withheld"].append([r["game"], f"{r['market']} {r['pick']}: kicked off before publication"])
        else:
            keep.append(r)
    for i, r in enumerate(keep, 1):
        r["rank"] = i
    c["evaluated"] = [r for r in c.get("evaluated", []) if r["game"] not in started]
    c["rows"] = keep; c["rechecked_utc"] = now_utc.isoformat()
    doc["model_projections"]["games"] = [g for g in doc["model_projections"]["games"] if g["game"] not in started]
    return doc

def _chal(r):
    v = r.get("challenger_ev_blend")
    return "-" if v is None else f"{v*100:+.1f}%"

def _lead(g):
    if g.get("weather_lead_d") is None:
        return ""
    src = ", NWS fallback" if g.get("weather_source") == "api.weather.gov" else ""
    return " (forecast lead %.1f d%s)" % (g["weather_lead_d"], src)


def render(doc):
    c, raw = doc["card"], doc["model_projections"]
    run = dt.datetime.fromisoformat(c["run_utc"]).astimezone(CT)
    o = ["# SportsEdge CFB RUN IT card", "",
         f"**{c['eligibility']['state']}** — 0u · reasons: {', '.join(c['eligibility']['reasons'])}", "",
         f"Run {run:%Y-%m-%d %-I:%M %p} CT" + (f" · rechecked {dt.datetime.fromisoformat(c['rechecked_utc']).astimezone(CT):%-I:%M %p} CT" if c.get("rechecked_utc") else "")
         + f" · lines: {c.get('lines_captured')} · model sha256 {raw['model_file_sha256'][:12]}", "",
         f"_Paper pricing uses {c.get('pricing_model_weight', M.P_BLEND_MODEL):.0%} model and {1-c.get('pricing_model_weight', M.P_BLEND_MODEL):.0%} market. Unvalidated, 0u._", "",
         "## Raw model projections", "", "| Game | Kickoff | Home | Away | Margin (H) | Total | Plays/team | Weather | Inputs |",
         "|---|---|---|---|---|---|---|---|---|"]
    for g in raw["games"]:
        o.append(f"| {g['game']} | {g['kickoff_ct']} | {g['pts_home']:.1f} | {g['pts_away']:.1f} | {g['margin']:+.1f} | "
                 f"{g['total']:.1f} | {g['plays']:.1f} | {g['weather']}{_lead(g)} | {'; '.join(g['notes']) or 'none'} |")
    o += ["", "## Ranked by blended EV", "",
          "_Confidence tiers (stars / FIRE) are suppressed because the EV-blend thresholds are untested._", "",
          "| # | Tier | Game | Market | Pick | Odds | Proj | p model | p mkt | p blend | EV raw | EV blend | Challenger EV blend | EV basis |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in c["rows"]:
        mk = r["market"].startswith("Prop")
        proj = "-" if r["proj"] is None else f"{r['proj']:.1f}"
        o.append(f"| {r['rank']} | unvalidated | {r['game']} | {r['market']} | {r['pick']} | "
                 f"{r['odds']:+d} | {proj} | {r['p_model']:.3f} | "
                 f"{r['p_market']:.3f}{'*' if mk else ''} | {r['p_blend']:.3f} | {r['ev_raw']*100:+.1f}% | {r['ev_blend']*100:+.1f}% | "
                 f"{_chal(r)} | {r.get('challenger_ev_basis', 'MODEL_INDEPENDENT')} |")
    o += ["", "\\* one-sided milestone price: market probability includes vig.",
          "Challenger EV blend: whole-number spreads/totals count pushes as refunds; moneylines are "
          "MARKET_ANCHORED (start from the no-vig price, move by the model-vs-market margin gap). "
          "Frozen rank is unchanged; tier fields are excluded from new card JSON.", "", "## Withheld", ""]
    o += [f"- {g}: {w}" for g, w in c["withheld"]] or ["- none"]
    if c.get("prop_coverage"):
        o += ["", f"One-sided prop coverage: {len(c['prop_coverage'])} offers, all excluded from ranking."]
    o += ["", "## Source receipts", ""] + [f"- {r['source']}: {r['bytes']} bytes, sha256 {r['sha256'][:16]}…" for r in c["receipts"]]
    return "\n".join(o) + "\n"

def _repo_on_path():
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if root not in sys.path:
        sys.path.insert(0, root)

def freeze_ledger(doc, ledger_path, now_utc=None):
    """Append one PAPER CARD_FROZEN entry (card hash + post-recheck rows) to the CFB hash chain.

    Requires the freeze recheck to have run. Refuses a tampered chain (cfb_ledger.verify) and any
    game ID already frozen in an earlier CARD_FROZEN entry. official_counted / approved_stake_u stay 0.
    """
    _repo_on_path()
    from models.cfb import cfb_ledger as ledger
    from models.cfb import cfb_capture_store as store
    c = doc["card"]
    if c.get("weather_vintage") == "UNVERIFIED_WEATHER":
        raise ledger.LedgerRefused("LEDGER_FREEZE_BLOCKED_UNVERIFIED_WEATHER: fixture/replay "
                                   "runs never freeze to the ledger")
    if not c.get("rechecked_utc"):
        raise ledger.LedgerRefused("CARD_NOT_RECHECKED_BEFORE_FREEZE")
    if c.get("eligibility", {}).get("official_counted", 0) != 0 or c.get("eligibility", {}).get("approved_stake_u", 0) != 0:
        raise ledger.LedgerRefused("CARD_NON_PAPER")
    ids = {g["game"]: str(g["cfbd_game_id"]) for g in doc["model_projections"]["games"]}
    recorded = c["rows"] + c.get("evaluated", [])
    game_ids = sorted({ids[r["game"]] for r in recorded if r["game"] in ids})
    if any(r["game"] not in ids for r in recorded):
        raise ledger.LedgerRefused("CARD_ROW_WITHOUT_GAME_ID")
    prior = ledger.verify(ledger_path)
    seen = {str(g) for e in prior if e.get("type") == "CARD_FROZEN" for g in e.get("game_ids", [])}
    dup = sorted(seen.intersection(game_ids))
    if dup:
        raise ledger.LedgerRefused("GAME_ALREADY_FROZEN:" + ",".join(dup))
    now = now_utc.astimezone(dt.timezone.utc) if now_utc else store.now_utc()
    started = sorted({ids[r["game"]] for r in recorded if dt.datetime.fromisoformat(r["kickoff_utc"]) <= now})
    if started:     # the recheck may be hours old: the ledger is pregame evidence, so check the clock again
        raise ledger.LedgerRefused("GAME_ALREADY_KICKED_OFF:" + ",".join(started) + ": run --recheck first")
    card_sha = sha256(json.dumps(c, sort_keys=True, separators=(",", ":"), allow_nan=False, default=str).encode())
    rows, evaluated = ([r | {"cfbd_game_id": ids[r["game"]]} for r in c.get(k, [])] for k in ("rows", "evaluated"))
    return ledger.append(ledger_path, {
        "type": "CARD_FROZEN", "source": "cfb_run_it", "card_schema": c.get("schema"),
        "card_sha256": card_sha, "card_run_utc": c["run_utc"], "card_rechecked_utc": c["rechecked_utc"],
        "model_file_sha256": doc["model_projections"].get("model_file_sha256"),
        "game_ids": game_ids, "rows": json.loads(json.dumps(rows, default=str)),
        "evaluated": json.loads(json.dumps(evaluated, default=str))}, now=now)

def _service_start_utc():
    """Actual wall-clock start of this run; --now never moves it."""
    return dt.datetime.now(dt.timezone.utc)

def _prospective_postseason_review(doc, service_start):
    """A live bowl run needs a completed review that covers at least one team."""
    if not doc["teams_reviewed"]:
        raise Fail("INJURY_FILE_TEAMS_REVIEWED_EMPTY: a bowl availability review must name the teams it covered")
    reviewed = dt.datetime.fromisoformat(doc["reviewed_utc"].replace("Z", "+00:00"))
    if reviewed > service_start:
        raise Fail("INJURY_FILE_REVIEWED_AFTER_RUN_START: availability review is timestamped after this run began")
    if service_start - reviewed > dt.timedelta(hours=INJURY_ROW_MAX_AGE_H):
        raise Fail(f"INJURY_FILE_REVIEW_STALE: availability review is older than {INJURY_ROW_MAX_AGE_H} h; check again before a bowl run")

def main(argv=None):
    service_start = _service_start_utc()
    a = argparse.ArgumentParser()
    a.add_argument("intake", nargs="?"); a.add_argument("--season", type=int)
    a.add_argument("--out", default="cfb_run_it_out"); a.add_argument("--private-dir", default=None)
    a.add_argument("--allow-no-injury-feed", action="store_true")
    a.add_argument("--no-quarantine-unsupported", action="store_true", help="research-only diagnostic override for unsupported ratings")
    a.add_argument("--injuries", help="manual injury file models/cfb/injuries/<date>.json (overrides intake rows)")
    a.add_argument("--recheck", action="store_true", help="re-gate an existing --out card against the clock and re-render")
    a.add_argument("--freeze-ledger", metavar="PATH", help="append the rechecked --out card to the PAPER hash-chained ledger")
    a.add_argument("--ledger", metavar="PATH", help="alias of --freeze-ledger (run after --recheck)")
    a.add_argument("--fixture", help="offline CFBD capture JSON (tests only)")
    a.add_argument("--now", help="ISO UTC override (tests only)")
    a.add_argument("--cfbd-replay", metavar="DIR",
                   help="re-use a saved CFBD capture (private dir of a past live run) instead of calling CFBD")
    a.add_argument("--cfbd-replay-receipts", metavar="PATH", help="receipts.json of the run that captured --cfbd-replay")
    a.add_argument("--cfbd-postseason", nargs=3, metavar=("PATH", "OBSERVED_UTC", "SHA256"),
                   help="with --cfbd-replay: a fresher saved postseason /games response, its capture time and sha256")
    a.add_argument("--include-postseason", action="store_true",
                   help="bowl season: also fetch CFBD postseason games (default: regular season only)")
    x = a.parse_args(argv)
    now = dt.datetime.fromisoformat(x.now) if x.now else dt.datetime.now(dt.timezone.utc)
    lp = x.freeze_ledger or x.ledger
    if lp and not x.recheck:
        _repo_on_path()
        from models.cfb import cfb_ledger as ledger
        from models.cfb import cfb_capture_store as store
        try:
            e = freeze_ledger(json.load(open(os.path.join(x.out, "cfb_run_it.json"))), lp,
                              now if x.now else None)
        except (ledger.LedgerRefused, store.CaptureRefused) as err:
            print(f"LEDGER_BLOCKED {err}", file=sys.stderr); return 2
        print(f"ledger: CARD_FROZEN seq {e['seq']} games {len(e['game_ids'])} rows {len(e['rows'])} PAPER 0u"); return 0
    if x.recheck:
        f = os.path.join(x.out, "cfb_run_it.json")
        doc = recheck(json.load(open(f)), now)
        json.dump(doc, open(f, "w"), indent=1, default=str)
        open(os.path.join(x.out, "cfb_card.md"), "w").write(render(doc))
        print(f"rechecked: {len(doc['card']['rows'])} rows remain"); return 0
    with open(x.intake, "rb") as intake_source:
        intake_raw = intake_source.read()
    intake = json.loads(intake_raw)
    capture_observed = None  # live captures set this from the advanced receipts below
    try:
        if x.include_postseason and not x.injuries:
            # Bowl opt-outs move lines and no free injury feed exists (cfb_injury_intake): fail closed.
            raise Fail("BOWL_OPT_OUT_FILE_REQUIRED: --include-postseason needs --injuries with opt-outs as OUT")
        injf = None
        if x.injuries:
            try:
                doc_i, rec_i, original_injuries = INJ.load_manual_capture(x.injuries, prospective=not x.fixture)
            except INJ.InjuryFileError as e:
                raise Fail(str(e)) from None
            if x.include_postseason and not x.fixture:
                _prospective_postseason_review(doc_i, service_start)
            injf = (doc_i, x.injuries)
        if x.fixture:
            cap = json.load(open(x.fixture)); wf = lambda *_: cap["_weather"]
            raw = {"fixture": open(x.fixture, "rb").read()}
            receipts = [{"source": "fixture", "bytes": len(raw["fixture"]), "sha256": sha256(raw["fixture"]),
                         "observed_utc": now.isoformat()}]
        else:
            if x.cfbd_replay:
                if x.private_dir is None: raise Fail("PRIVATE_DIR_REQUIRED_FOR_LIVE_CAPTURE")
                if not x.cfbd_replay_receipts: raise Fail("CFBD_REPLAY_RECEIPTS_REQUIRED")
                post = x.cfbd_postseason
                if post:  # receipts store bare hex digests
                    post = (post[0], post[1], post[2].removeprefix("sha256:"))
                cap, raw, receipts = replay_cfbd(x.cfbd_replay, x.cfbd_replay_receipts, x.season,
                                                 include_postseason=x.include_postseason, postseason=post)
            elif x.cfbd_postseason:
                raise Fail("CFBD_POSTSEASON_NEEDS_REPLAY")
            else:
                key = os.environ.get("CFBD_API_KEY")
                if not key: raise Fail("CFBD_API_KEY_ABSENT")
                if x.private_dir is None: raise Fail("PRIVATE_DIR_REQUIRED_FOR_LIVE_CAPTURE")
                cap, raw, receipts = capture_cfbd(x.season, key, include_postseason=x.include_postseason)
            # The advanced aggregate's own fetch time is the capture-level
            # vintage evidence for its (timestamp-less) rows.
            adv_obs = [_parse_vintage_ts(r.get("observed_utc")) for r in receipts
                       if r.get("source", "").startswith("advanced")]
            adv_obs = [t for t in adv_obs if t is not None]
            capture_observed = max(adv_obs) if adv_obs else None
            # The exact operator intake is part of the evidence, not merely a displayed timestamp.
            raw["operator_lines"] = intake_raw
            receipts.append({"source": "operator_lines", "provider": "operator_supplied",
                             "bytes": len(intake_raw), "sha256": sha256(intake_raw),
                             "observed_utc": dt.datetime.now(dt.timezone.utc).isoformat()})
            def wf(lat, lon, kickoff_utc, game_id):
                return live_weather(lat, lon, kickoff_utc, game_id, raw, receipts)
        if not x.fixture:
            now = dt.datetime.now(dt.timezone.utc)  # actual provider observation is after the pre-fetch clock
        if injf is not None:
            raw["manual_injuries"] = original_injuries
            receipts.append(rec_i)
        card, projs, withheld, ctx = run(intake, cap, now, wf,
                                         x.allow_no_injury_feed, injury_file=injf,
                                         quarantine_unsupported=not x.no_quarantine_unsupported,
                                         capture_observed_utc=capture_observed,
                                         weather_unverified=bool(x.fixture))
        if x.private_dir:
            os.makedirs(x.private_dir, mode=0o700, exist_ok=True)
            for name, b in raw.items():
                with open(os.path.join(x.private_dir, f"{name}.json"), "wb") as capture:
                    capture.write(b)
    except Fail as e:
        print(f"BLOCKED {e}", file=sys.stderr); return 2
    os.makedirs(x.out, exist_ok=True)
    doc = to_doc(card, projs, withheld, intake, now, receipts, prop_coverage=ctx["prop_coverage"], evaluated=ctx.get("evaluated", ()),
                 aggregate_vintage_unverified=ctx["aggregate_vintage_unverified"],
                 input_vintage_unverified=ctx["input_vintage_unverified"],
                 observed_max_utc=ctx.get("observed_max_utc"),
                 weather_vintage=ctx.get("weather_vintage"))
    with open(os.path.join(x.out, "cfb_run_it.json"), "w") as output:
        json.dump(doc, output, indent=1, default=str)
    with open(os.path.join(x.out, "receipts.json"), "w") as output:
        json.dump(receipts, output, indent=1)
    with open(os.path.join(x.out, "cfb_card.md"), "w") as output:
        output.write(render(doc))
    print(f"{len(projs)} games projected, {len(card)} +EV rows, {len(withheld)} withheld")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
