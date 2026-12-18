#!/usr/bin/env python3
"""Lane CBB capture CSV -> repo board CSV converter (PAPER / 0u).

REPAIRED v2 (2026-12-14). Supersedes the v1 converter whose hard-coded
AWAY-keyed assumption flipped every spread and every distinct-priced
moneyline on the Dec 14, 2026 board.

FILE CONTRACT (binding):
  * Lane `game` is "Away @ Home" (DK names; a leading AP-rank number is a
    display artifact, stripped and counted).
  * KEYING IS DECLARED, NEVER INFERRED. The capture's keying semantics are
    declared PER MARKET FAMILY -- spread and moneyline declarations are
    independent and may differ:
      --spread-keying home|away     --ml-keying home|away
    or a sidecar JSON next to the capture: <capture>.keying.json with
    {"spread": "home"|"away", "moneyline": "home"|"away",
     "capture_sha256": "<sha256 hex of the capture file's bytes>"}.
    ADOPTED (gate 5, owner ruling Dec 14, 2026): the sidecar is BOUND
    to the capture file by that SHA-256. The converter verifies the
    binding before trusting the declaration: a sidecar whose
    capture_sha256 is missing (stale/unbound format) or does not match
    the capture bytes on disk makes the declaration UNVERIFIED --
    conversion proceeds on the declared values for decoding only, and
    EVERY Spread/Moneyline row is stamped
    HELD_ORIENTATION_UNVERIFIED (totals / team totals, which do not
    depend on keying, still price). A missing sidecar with no CLI
    declaration remains a hard refusal (KEYING_UNDECLARED, exit 3):
    with no declared values at all there is nothing to decode against.
    CLI flags remain the documented fallback for ad-hoc conversions;
    the binding state is recorded in the conversion log either way
    (keying_binding).
    "home" means: the lane spread `line` IS the home spread, and
    over_price is the HOME price (spread and moneyline alike).
    "away" means: the lane spread `line` is the AWAY spread, and
    over_price is the AWAY price. No declaration -> fail closed (exit 3).
  * Totals: over_price = Over, under_price = Under (totals_order
    over_under). Team Total rows are keyed by the explicit `team` column.

VERIFICATION (all fail closed; nothing is silently normalized):
  * IDENTITY: the morning scan file is the authoritative fixture. Every
    capture game must appear in it exactly (post rank-strip); duplicate or
    conflicting scan identifiers fail the run; a capture game missing from
    the scan is REFUSED (all its rows).
  * ORIENTATION, PER GAME AND PER MARKET: spread orientation is checked
    against the team-total-implied margin (team totals are a CHECK, never
    an arbiter: a decisive contradiction refuses the game, it never causes
    a silent re-keying). Moneyline orientation is checked independently:
    the decoded ML favorite must agree with every decisive comparator
    (team-total favorite, spread favorite). A decisive contradiction
    REFUSES THE GAME (strict mode: no board is written at all;
    --quarantine-refused exists for tests/diagnostics only).
    Where no decisive evidence exists (pick'em, tied prices, missing or
    near-even moneyline), orientation is UNVERIFIABLE: rows convert under
    the declaration and are named in the log as orientation_unverified.
  * PRICES: structural validation only -- integer American format,
    |price| >= 100, no overflow/malformed values, both sides present.
    Magnitude is NOT plausibility: |price| > 5000 passes through and is
    logged as EXTREME_PRICE (card caps live downstream). v1 dropped
    such prices as "implausible magnitude"; that gate is removed.
  * TIMESTAMPS: capture_time_ct must parse on --date, must not be after
    the game's scanned tip, and must not be >36h in the future (batch
    clock-skew tolerance; garbage timestamps still fail); batch span
    > 6h is logged as a warning.
  * COMPLETENESS: every input row is accounted for exactly once in the
    log reconciliation (converted / dropped with reason / deduped /
    out-of-scope prop / refused-game). If in-scope drops exceed the
    drop-rate gate (default 5%), no board is written.

Outputs: the board CSV and a JSON conversion log. Exit codes:
  0 board written; 3 contract failure (declaration/scan/timestamp-future);
  4 orientation/identity refusal (strict); 5 drop-rate gate.
On any nonzero exit NO board file is written (the log still is).

REPAIRED v2.1 (2026-12-14) -- board schema 2.1. Mistral's adversarial
review of v2 found that the UNVERIFIED orientation flag lived only in
the conversion log: any consumer reading the bare board CSV (challenger
pipelines, grading, a human copy-pasting under deadline) could price a
held row undetectably. Verdict on v2: SAFE ONLY WITH THIS FIX. In v2.1
the hold is a property of the data, not of downstream discipline:

  * STATUS COLUMN: every board row carries `status`, written at emit
    time from the orientation evidence: PRICED, or
    HELD_ORIENTATION_UNVERIFIED. A SPREAD/ML row is PRICED only when
    its family's orientation verdict for the game is CONFIRMED;
    UNVERIFIED -- or ABSENT evidence (e.g. a 1H-only market with no FG
    evidence) -- is HELD. An unresolved orientation causes rejection
    from pricing, never an inferred default (ChatGPT acceptance
    criterion). Totals / team totals are orientation-safe families
    and are always PRICED.
  * QUARANTINE FILE: held rows are ALSO written to <board>.held.csv
    (same columns), so the priced file's held rows are visibly flagged
    AND a clean copy of the held set exists for audit / grading
    coverage. The held file is always written (header-only if empty).
  * CONSUMER CONTRACT (binding on every reader): price ONLY rows with
    status == PRICED; a board whose status column is missing entirely
    (pre-2.1 schema, or stripped) is UNPRICEABLE AS A WHOLE -- fail
    closed, never treat it as all-priced; an unknown status value
    likewise fails the whole file. The reference checker is
    check_board() in this module (`--check <board>` CLI, exit 6 on
    contract violation). Schema bump: board_schema_version "2.1" is
    recorded in the conversion log, and the mandatory status column is
    the in-file marker -- a reader that does not know the column is
    not a conforming reader.
"""
from __future__ import annotations
import argparse, csv, hashlib, json, re, sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

CONVERTER_VERSION = "2.1.1-adopted-20261214"
BOARD_SCHEMA_VERSION = "2.1"
STATUS_PRICED = "PRICED"
STATUS_HELD = "HELD_ORIENTATION_UNVERIFIED"
CT = ZoneInfo("America/Chicago")
BOARD_COLUMNS = ["sport", "home", "away", "period", "market", "line", "price_a",
                 "price_b", "tip_utc", "dk_event_id", "captured_utc", "totals_order",
                 "status"]
OVERROUND_RANGE = (-0.005, 0.25)
EXTREME_PRICE = 5000
TT_BOUNDS = (30.0, 130.0)
MONO_TOL = 0.02
DECISIVE = 4.0        # |margin| at/above which TT / spread evidence is decisive
TT_TOL = 6.0          # max |spread-implied - TT-implied| home margin when decisive
FAV_GAP = 0.005       # min implied-prob gap for an ML favorite to exist
DROP_GATE = 0.05
BATCH_SPAN_WARN_H = 6.0
RANK_RE = re.compile(r"^\d+\s+")
SCAN_RE = re.compile(r"^(\d+)\s+(.+?)\s+(\d{1,2}:\d{2}\s[AP]M)\s*$")
PRICE_RE = re.compile(r"^[+-]?\d+$")

FG_MAP = {"Spread": "SPREAD", "Total": "TOTAL", "Moneyline": "ML"}
H1_MAP = {"1H Spread": "SPREAD", "1H Total": "TOTAL", "1H Moneyline": "ML"}
IN_SCOPE = set(FG_MAP) | set(H1_MAP) | {"Team Total"}


class Refusal(Exception):
    """Fail-closed refusal. Carries the partial log for evidence."""
    def __init__(self, code, exit_code, message, log=None):
        super().__init__(message)
        self.code, self.exit_code, self.message, self.log = code, exit_code, message, log


def strip_rank(name):
    return RANK_RE.sub("", str(name).strip())


def implied(p):
    return (-p) / (-p + 100) if p < 0 else 100 / (p + 100)


def novig_over_prob(pa, pb):
    a, b = implied(pa), implied(pb)
    return a / (a + b)


def overround(pa, pb):
    return implied(pa) + implied(pb) - 1.0


def parse_price(v):
    """Structural validation ONLY. (int price, None) or (None, reason).

    Magnitude beyond EXTREME_PRICE is not a rejection reason (see module
    docstring); the caller logs it. |p| < 100 or a non-integer / overflow
    representation is malformed American odds and is rejected.
    """
    if v is None or str(v).strip() == "":
        return None, "NOT_POSTED_TWO_SIDED: missing price"
    s = str(v).strip()
    if not PRICE_RE.match(s):
        return None, "INVALID_PRICE_FORMAT: not an integer American price"
    p = int(s)
    if abs(p) >= 10 ** 7:
        return None, "INVALID_PRICE_FORMAT: overflow / malformed magnitude"
    if abs(p) < 100:
        return None, "INVALID_PRICE_FORMAT: |price| < 100 is not valid American odds"
    return p, None


def ct_dt(date_iso, clock):
    d = datetime.strptime(f"{date_iso} {clock.strip()}", "%Y-%m-%d %I:%M %p")
    return d.replace(tzinfo=CT)


def ct_to_utc(date_iso, clock):
    return ct_dt(date_iso, clock).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fmt_line(v):
    if v is None:
        return ""
    return f"{v:g}"


def parse_scan(path):
    """Morning scan -> ({game: (event_id, tip clock)}, [conflicts])."""
    out, conflicts = {}, []
    if not path:
        return out, conflicts
    id_owner = {}
    for line in Path(path).read_text().splitlines():
        m = SCAN_RE.match(line.strip())
        if not m:
            continue
        ev, game, tip = m.groups()
        away, home = (strip_rank(s) for s in game.split(" @ "))
        key = f"{away} @ {home}"
        if key in out and out[key][0] != ev:
            conflicts.append(f"scan game '{key}' has conflicting event ids {out[key][0]} / {ev}")
        if ev in id_owner and id_owner[ev] != key:
            conflicts.append(f"scan event id {ev} claimed by both '{id_owner[ev]}' and '{key}'")
        out[key] = (ev, tip)
        id_owner[ev] = key
    return out, conflicts


def load_declaration(x, lane_csv):
    """Keying declaration: CLI flags win; else sidecar <csv>.keying.json.

    Returns (decl, source, binding). `binding` records the gate-5
    hash-binding state of a sidecar declaration:
      VERIFIED -- sidecar capture_sha256 matches the capture bytes.
      FAILED   -- sidecar present but capture_sha256 missing (stale /
                  unbound format) or mismatched: the declaration is
                  UNTRUSTED; convert() forces every SPREAD/ML row HELD.
      CLI      -- operator-declared via flags (documented fallback).
    A missing sidecar with no CLI flags is still KEYING_UNDECLARED:
    with no declared values at all there is nothing to decode against.
    """
    decl, source = {}, None
    binding = {"status": "NONE"}
    if x.spread_keying or x.ml_keying:
        decl = {"spread": x.spread_keying, "moneyline": x.ml_keying}
        source = "cli"
        binding = {"status": "CLI",
                   "note": "operator-declared via CLI flags (documented "
                           "fallback); no file binding applies"}
    else:
        sidecar = Path(str(lane_csv) + ".keying.json")
        if sidecar.exists():
            try:
                decl = json.loads(sidecar.read_text())
            except (OSError, ValueError) as e:
                raise Refusal("KEYING_DECLARATION_UNREADABLE", 3,
                              f"sidecar declaration {sidecar} unreadable: {e}")
            source = f"sidecar:{sidecar.name}"
            actual = hashlib.sha256(Path(lane_csv).read_bytes()).hexdigest()
            declared = decl.get("capture_sha256")
            if declared is None:
                binding = {"status": "FAILED", "code": "SIDECAR_UNBOUND",
                           "capture_sha256_actual": actual,
                           "note": "sidecar carries no capture_sha256; "
                                   "declaration unverified -- all SPREAD/ML "
                                   "rows held"}
            elif str(declared).strip().lower() != actual:
                binding = {"status": "FAILED", "code": "KEYING_BINDING_MISMATCH",
                           "capture_sha256_declared": str(declared),
                           "capture_sha256_actual": actual,
                           "note": "sidecar capture_sha256 does not match "
                                   "the capture bytes; declaration unverified "
                                   "-- all SPREAD/ML rows held"}
            else:
                binding = {"status": "VERIFIED", "capture_sha256": actual}
    for fam in ("spread", "moneyline"):
        if decl.get(fam) not in ("home", "away"):
            raise Refusal("KEYING_UNDECLARED", 3,
                          f"keying for '{fam}' is not declared as home|away "
                          f"(declaration source: {source}); failing closed")
    return {"spread": decl["spread"], "moneyline": decl["moneyline"]}, source, binding


def split_game(game_raw):
    parts = str(game_raw).split(" @ ")
    if len(parts) != 2:
        return None
    return strip_rank(parts[0]), strip_rank(parts[1])


def gather_evidence(rows_in):
    """Per game: FG spread / ML raw values and FG team-total lines."""
    ev = defaultdict(dict)
    for r in rows_in:
        if r.get("player"):
            continue
        sp = split_game(r["game"])
        if sp is None:
            continue
        away, home = sp
        game = f"{away} @ {home}"
        m = r["market"]
        if m == "Spread":
            ev[game].setdefault("spread", r)
        elif m == "Moneyline":
            ev[game].setdefault("ml", r)
        elif m == "Total":
            ev[game].setdefault("total", r)
        elif m == "Team Total":
            team = strip_rank(r.get("team") or "")
            side = "tt_home" if team == home else "tt_away" if team == away else None
            if side:
                ev[game].setdefault(side, r)
    return ev


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _fav(margin, thresh):
    if margin is None:
        return None
    return "home" if margin > thresh else "away" if margin < -thresh else None


def orientation_verdicts(game, ev, decl):
    """Per-market orientation verdict for one game.

    Returns {"SPREAD": v, "ML": v, "evidence": [str]} with v in
    CONFIRMED / UNVERIFIED / CONTRADICTED / ABSENT. Team totals are used
    only as a consistency check; a contradiction refuses the game, it
    never re-keys anything.
    """
    notes = []
    tt_margin = None
    if "tt_home" in ev and "tt_away" in ev:
        th, ta = _num(ev["tt_home"]["line"]), _num(ev["tt_away"]["line"])
        if th is not None and ta is not None:
            tt_margin = th - ta
    tt_fav = _fav(tt_margin, 1.0)
    tt_decisive = tt_margin is not None and abs(tt_margin) >= DECISIVE

    spread_v, margin_home = "ABSENT", None
    if "spread" in ev:
        line = _num(ev["spread"]["line"])
        if line is None:
            spread_v = "UNVERIFIED"
            notes.append("spread line unparseable; orientation unverifiable")
        else:
            margin_home = -line if decl["spread"] == "home" else line
            if tt_decisive and abs(line) >= DECISIVE:
                if (margin_home > 0) != (tt_margin > 0) or abs(margin_home - tt_margin) > TT_TOL:
                    spread_v = "CONTRADICTED"
                    notes.append(
                        f"spread under declared '{decl['spread']}' keying implies home margin "
                        f"{margin_home:+.1f} but team totals imply {tt_margin:+.1f}")
                else:
                    spread_v = "CONFIRMED"
                    notes.append(
                        f"spread home margin {margin_home:+.1f} agrees with team-total "
                        f"margin {tt_margin:+.1f}")
            else:
                spread_v = "UNVERIFIED"
                notes.append("no decisive team-total evidence for spread orientation")
    spread_fav = _fav(margin_home, 0.5)
    spread_decisive = "spread" in ev and _num(ev["spread"]["line"]) is not None \
        and abs(_num(ev["spread"]["line"])) >= DECISIVE

    ml_v = "ABSENT"
    if "ml" in ev:
        over_raw, under_raw = ev["ml"].get("over_price"), ev["ml"].get("under_price")
        home_raw = over_raw if decl["moneyline"] == "home" else under_raw
        away_raw = under_raw if decl["moneyline"] == "home" else over_raw
        hp, _ = parse_price(home_raw)
        ap, _ = parse_price(away_raw)
        fav = None
        if hp is not None and ap is not None:
            gap = implied(hp) - implied(ap)
            if abs(gap) > FAV_GAP:
                fav = "home" if gap > 0 else "away"
        elif hp is not None or ap is not None:
            posted, posted_side = (hp, "home") if hp is not None else (ap, "away")
            if abs(posted) >= 300:      # a lone big-plus price marks the dog
                fav = "away" if posted_side == "home" else "home"
        if fav is None:
            ml_v = "UNVERIFIED"
            notes.append("moneyline prices tied / missing / near-even; no favorite "
                         "can be established")
        else:
            comparators = []
            if tt_decisive:
                comparators.append(("team-total", tt_fav))
            if spread_decisive:
                comparators.append(("spread", spread_fav))
            comparators = [(n, f) for n, f in comparators if f is not None]
            bad = [n for n, f in comparators if f != fav]
            if bad:
                ml_v = "CONTRADICTED"
                notes.append(
                    f"moneyline favorite '{fav}' under declared '{decl['moneyline']}' "
                    f"keying contradicts {bad} favorite(s) {comparators}")
            elif comparators:
                ml_v = "CONFIRMED"
                notes.append(f"moneyline favorite '{fav}' agrees with {comparators}")
            else:
                ml_v = "UNVERIFIED"
                notes.append("moneyline favorite has no decisive comparator")
    return {"SPREAD": spread_v, "ML": ml_v, "evidence": notes}


def convert(lane_csv, scan_path, date_iso, decl, decl_source, quarantine=False,
            binding=None):
    rows_in = list(csv.DictReader(open(lane_csv, newline="")))
    log = {"converter_version": CONVERTER_VERSION,
           "keying_declaration": {**decl, "source": decl_source},
           "keying_binding": binding or {"status": "NONE"},
           "input_rows": len(rows_in),
           "input_markets": dict(Counter(r["market"] for r in rows_in)),
           "rank_strips": 0, "dropped": [], "deduped": [], "props_dropped": {},
           "extreme_prices": [], "refused_games": [], "orientation": {},
           "orientation_unverified": [], "warnings": []}

    def drop(game, market, reason):
        log["dropped"].append({"game": game, "market": market, "reason": reason})

    # --- scan fixture: required, conflicts fail the run -------------------
    if not scan_path:
        raise Refusal("SCAN_REQUIRED", 3,
                      "no --scan fixture supplied; participant identity cannot "
                      "be verified, failing closed", log)
    scan, scan_conflicts = parse_scan(scan_path)
    if scan_conflicts:
        raise Refusal("SCAN_CONFLICT", 3,
                      "authoritative scan fixture is internally conflicting: "
                      + "; ".join(scan_conflicts), log)
    log["scan_games"] = len(scan)

    # --- timestamp batch sanity -------------------------------------------
    cap_dts = []
    for r in rows_in:
        try:
            cap_dts.append(ct_dt(date_iso, r["capture_time_ct"]))
        except (ValueError, KeyError):
            pass        # the row itself is dropped in the main loop
    if cap_dts:
        now = datetime.now(timezone.utc)
        from datetime import timedelta
        future = [d for d in cap_dts
                  if d.astimezone(timezone.utc) > now + timedelta(hours=36)]
        if future:
            raise Refusal("TIMESTAMP_IN_FUTURE", 3,
                          f"{len(future)} capture timestamps are >36h in the "
                          "future (beyond batch clock-skew tolerance)", log)
        span_h = (max(cap_dts) - min(cap_dts)).total_seconds() / 3600.0
        if span_h > BATCH_SPAN_WARN_H:
            log["warnings"].append(
                f"capture batch spans {span_h:.1f}h (> {BATCH_SPAN_WARN_H}h); "
                "timestamps may mix capture waves")

    # --- identity + orientation: refuse games, never normalize ------------
    evidence = gather_evidence(rows_in)
    refused = {}
    games_seen = set()
    for r in rows_in:
        sp = split_game(r["game"])
        if sp is not None:
            games_seen.add(f"{sp[0]} @ {sp[1]}")
    for game in sorted(games_seen):
        if game not in scan:
            refused[game] = ("IDENTITY_NOT_IN_SCAN: game absent from the "
                             "authoritative scan fixture")
    binding_failed = bool(binding) and binding.get("status") == "FAILED"
    for game in sorted(games_seen):
        if game in refused:
            continue
        v = orientation_verdicts(game, evidence.get(game, {}), decl)
        if binding_failed:
            # Gate 5: an unbound / mismatched sidecar makes the keying
            # declaration itself untrusted, so no orientation verdict
            # computed from it can CONFIRM anything. Force UNVERIFIED
            # for both families: every SPREAD/ML row is held, and no
            # orientation-contradiction refusal is raised on evidence
            # derived from an untrusted declaration (identity refusals
            # above still apply).
            v = {"SPREAD": "UNVERIFIED", "ML": "UNVERIFIED",
                 "evidence": v["evidence"] + [
                     f"keying declaration binding FAILED "
                     f"({binding.get('code')}): declaration untrusted; "
                     f"verdicts forced UNVERIFIED, all SPREAD/ML rows held"]}
        log["orientation"][game] = v
        for fam in ("SPREAD", "ML"):
            if v[fam] == "CONTRADICTED":
                refused[game] = (f"ORIENTATION_CONTRADICTED[{fam}]: "
                                 + "; ".join(v["evidence"]))
            elif v[fam] == "UNVERIFIED":
                log["orientation_unverified"].append({"game": game, "market": fam})
    for game, reason in sorted(refused.items()):
        log["refused_games"].append({"game": game, "reason": reason})
    if refused and not quarantine:
        raise Refusal("GAME_REFUSED", 4,
                      f"{len(refused)} game(s) refused (identity/orientation): "
                      + "; ".join(f"{g} -> {r}" for g, r in sorted(refused.items())), log)

    # --- main conversion loop ----------------------------------------------
    out = []
    in_scope_in = 0
    refused_rows = 0
    refused_in_scope = 0
    for r in rows_in:
        market_in = r["market"]
        if market_in in IN_SCOPE:
            in_scope_in += 1
        game_raw = r["game"]
        sp = split_game(game_raw)
        if sp is None:
            drop(game_raw, market_in, "GAME_STRING_UNPARSEABLE: not 'Away @ Home'")
            continue
        away, home = sp
        if away != str(game_raw).split(" @ ")[0] or home != str(game_raw).split(" @ ")[1]:
            log["rank_strips"] += 1
        game = f"{away} @ {home}"
        if game in refused:
            refused_rows += 1
            if market_in in IN_SCOPE:
                refused_in_scope += 1
            continue
        if market_in in FG_MAP:
            period, market = "FG", FG_MAP[market_in]
        elif market_in in H1_MAP:
            period, market = "1H", H1_MAP[market_in]
        elif market_in == "Team Total":
            period, market = "FG", "TT"
        else:
            log["props_dropped"][market_in] = log["props_dropped"].get(market_in, 0) + 1
            continue
        try:
            captured_dt = ct_dt(date_iso, r["capture_time_ct"])
            captured = captured_dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except (ValueError, KeyError):
            drop(game, market_in, "CAPTURE_TIME_INVALID: capture_time_ct unparseable")
            continue
        ev_id, tip_clock = scan[game]
        if captured_dt > ct_dt(date_iso, tip_clock):
            drop(game, market_in, "TIMESTAMP_AFTER_TIP: capture_time_ct is after the scanned tip")
            continue
        pa_raw, pb_raw = r["over_price"], r["under_price"]

        def prices(first_raw, second_raw, fam_label):
            """Parse a board (price_a, price_b) pair from two lane columns,
            logging extreme magnitudes for any structurally valid price."""
            p1, w1 = parse_price(first_raw)
            p2, w2 = parse_price(second_raw)
            for p in (p1, p2):
                if p is not None and abs(p) > EXTREME_PRICE:
                    log["extreme_prices"].append(
                        {"game": game, "market": fam_label, "price": p,
                         "note": "EXTREME_PRICE_PASSED: magnitude is not a rejection reason"})
            return (p1, p2), (w1 or w2)

        if market == "TT":
            team = strip_rank(r.get("team") or "")
            if team == home:
                market = "TT_HOME"
            elif team == away:
                market = "TT_AWAY"
            else:
                drop(game, market_in, f"TT_TEAM_UNMATCHED: team '{team}' is neither side of {game}")
                continue
            (pa, pb), why = prices(pa_raw, pb_raw, market)
            if why: drop(game, market, why); continue
            line = _num(r["line"])
            if line is None:
                drop(game, market, "INVALID_PRICE_OR_LINE: line not numeric"); continue
            lo, hi = TT_BOUNDS
            if not lo <= line <= hi or (line * 2) % 1:
                drop(game, market, "LINE_OUT_OF_RANGE_OR_OFF_GRID: TT line outside [30,130] or off half-point grid")
                continue
            row = {"sport": "CBB", "home": home, "away": away, "period": period, "market": market,
                   "line": fmt_line(line), "price_a": pa, "price_b": pb,
                   "totals_order": "over_under", "_cap": captured, "_line": line}
        elif market == "SPREAD":
            if decl["spread"] == "home":
                (pa, pb), why = prices(pa_raw, pb_raw, market)   # a=home=over, b=away=under
                line = _num(r["line"])                            # line IS the home spread
            else:
                (pa, pb), why = prices(pb_raw, pa_raw, market)   # a=home=under, b=away=over
                raw_line = _num(r["line"])
                line = -raw_line if raw_line is not None else None
            if why: drop(game, market, why); continue
            if line is None:
                drop(game, market, "INVALID_PRICE_OR_LINE: line not numeric"); continue
            row = {"sport": "CBB", "home": home, "away": away, "period": period, "market": market,
                   "line": fmt_line(line), "price_a": pa, "price_b": pb,
                   "totals_order": "", "_cap": captured, "_line": line}
        elif market == "ML":
            if decl["moneyline"] == "home":
                (pa, pb), why = prices(pa_raw, pb_raw, market)
            else:
                (pa, pb), why = prices(pb_raw, pa_raw, market)
            if why: drop(game, market, why); continue
            row = {"sport": "CBB", "home": home, "away": away, "period": period, "market": market,
                   "line": "", "price_a": pa, "price_b": pb,
                   "totals_order": "", "_cap": captured, "_line": None}
        else:  # TOTAL
            (pa, pb), why = prices(pa_raw, pb_raw, market)
            if why: drop(game, market, why); continue
            line = _num(r["line"])
            if line is None:
                drop(game, market, "INVALID_PRICE_OR_LINE: line not numeric"); continue
            row = {"sport": "CBB", "home": home, "away": away, "period": period, "market": market,
                   "line": fmt_line(line), "price_a": pa, "price_b": pb,
                   "totals_order": "over_under", "_cap": captured, "_line": line}
        ov = overround(row["price_a"], row["price_b"])
        if not OVERROUND_RANGE[0] <= ov <= OVERROUND_RANGE[1]:
            drop(game, market, f"NOVIG_SUM_OUT_OF_RANGE: overround {ov:.3f}")
            continue
        row["dk_event_id"] = ev_id
        row["tip_utc"] = ct_to_utc(date_iso, tip_clock)
        row["captured_utc"] = captured
        out.append(row)

    # --- dedupe: one read per (game, period, market, line) ------------------
    by_key = {}
    for row in out:
        key = (row["away"], row["home"], row["period"], row["market"], row["line"])
        prev = by_key.get(key)
        if prev is None:
            by_key[key] = row
            continue
        same = (prev["price_a"], prev["price_b"]) == (row["price_a"], row["price_b"])
        keep, drop_row = (prev, row) if (same or prev["_cap"] >= row["_cap"]) else (row, prev)
        by_key[key] = keep
        log["deduped"].append({"game": f"{row['away']} @ {row['home']}", "market": row["market"],
                                "line": row["line"], "kind": "EXACT_COPY" if same else "CONFLICT_KEPT_LATEST",
                                "kept_captured_utc": keep["_cap"], "dropped_captured_utc": drop_row["_cap"]})
    out = list(by_key.values())

    # --- team-total ladder monotonicity --------------------------------------
    tt_groups = {}
    for row in out:
        if row["market"] in ("TT_HOME", "TT_AWAY"):
            tt_groups.setdefault((row["away"], row["home"], row["market"]), []).append(row)
    bad_ids = set()
    for (away, home, market), rungs in tt_groups.items():
        pts = sorted((r["_line"], novig_over_prob(r["price_a"], r["price_b"]), id(r)) for r in rungs)
        for i in range(len(pts)):
            for j in range(i + 1, len(pts)):
                if pts[j][1] - pts[i][1] > MONO_TOL:
                    bad_ids.update((pts[i][2], pts[j][2]))
                    log["dropped"].append({"game": f"{away} @ {home}", "market": market,
                                            "reason": f"ORIENTATION_INCONSISTENT: lines {pts[i][0]:g}/{pts[j][0]:g} "
                                                      "no-vig Over prob rises with the line"})
    out = [r for r in out if id(r) not in bad_ids]

    out.sort(key=lambda r: (r["tip_utc"], r["away"], r["period"], r["market"], r["_line"] or 0))

    # --- v2.1: per-row orientation status, carried IN the board ---------
    # A SPREAD/ML row is PRICED only when its family's orientation
    # verdict for the game is CONFIRMED. UNVERIFIED -- or ABSENT
    # evidence (a market whose family has no verdict at all, e.g. a
    # 1H-only spread with no FG evidence row) -- is HELD, never
    # defaulted to priced: an unresolved orientation causes rejection
    # from pricing, never an inferred default. Totals / team totals
    # are orientation-safe families and are always PRICED.
    held_n = 0
    for row in out:
        status = STATUS_PRICED
        if row["market"] in ("SPREAD", "ML"):
            game = f"{row['away']} @ {row['home']}"
            verdict = log["orientation"].get(game, {}).get(row["market"])
            if verdict != "CONFIRMED":
                status = STATUS_HELD
        row["status"] = status
        if status == STATUS_HELD:
            held_n += 1
    log["held_rows"] = held_n
    log["board_schema_version"] = BOARD_SCHEMA_VERSION
    log["consumer_contract"] = (
        "price only rows with status == PRICED; a board missing the "
        "status column is unpriceable as a whole (fail closed)")

    log["output_rows"] = len(out)
    log["output_families"] = {f"{p}|{m}": n for (p, m), n in
                              Counter((r["period"], r["market"]) for r in out).items()}
    log["games_out"] = len({(r["away"], r["home"]) for r in out})

    # --- completeness reconciliation + drop-rate gate ------------------------
    props_n = sum(log["props_dropped"].values())
    accounted = len(out) + len(log["dropped"]) + len(log["deduped"]) + props_n + refused_rows
    log["reconciliation"] = {
        "input_rows": len(rows_in), "converted_rows": len(out),
        "dropped_rows": len(log["dropped"]), "deduped_rows": len(log["deduped"]),
        "out_of_scope_prop_rows": props_n, "refused_game_rows": refused_rows,
        "accounted_rows": accounted, "balanced": accounted == len(rows_in),
        "in_scope_input_rows": in_scope_in,
        # the drop-rate gate covers conversion drops; refused games are
        # gated separately by the refusal itself (they are never silent)
        "in_scope_dropped_rows": len(log["dropped"]),
        "refused_in_scope_rows": refused_in_scope,
    }
    if accounted != len(rows_in):
        raise Refusal("RECONCILIATION_IMBALANCE", 5,
                      f"row accounting imbalance: {accounted} accounted vs "
                      f"{len(rows_in)} input rows", log)
    if in_scope_in:
        frac = log["reconciliation"]["in_scope_dropped_rows"] / in_scope_in
        log["reconciliation"]["in_scope_drop_fraction"] = round(frac, 4)
        if frac > DROP_GATE:
            raise Refusal("DROP_RATE_GATE", 5,
                          f"in-scope drop fraction {frac:.3f} exceeds gate "
                          f"{DROP_GATE}; board gated, not written", log)
    for r in out:
        r.pop("_cap"); r.pop("_line")
    return out, log


class BoardContractError(Exception):
    """A board file violates the v2.1 consumer contract."""


def check_board(path):
    """Reference consumer check for the v2.1 board contract.

    Returns (priced_rows, held_rows). FAILS CLOSED: a board with no
    status column (pre-2.1 schema or stripped), an unknown status
    value, or a missing file raises BoardContractError -- the whole
    file is unpriceable, never silently all-priced.
    """
    try:
        f = open(path, newline="")
    except OSError as e:
        raise BoardContractError(f"BOARD_UNREADABLE: {e}")
    with f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None or "status" not in reader.fieldnames:
            raise BoardContractError(
                "STATUS_COLUMN_MISSING: board predates schema 2.1 or the "
                "status column was stripped; treat the whole file as "
                "unpriceable, never as all-priced")
        priced, held = [], []
        for i, row in enumerate(reader, start=2):
            st = (row.get("status") or "").strip()
            if st == STATUS_PRICED:
                priced.append(row)
            elif st == STATUS_HELD:
                held.append(row)
            else:
                raise BoardContractError(
                    f"STATUS_VALUE_UNKNOWN at line {i}: {st!r}; failing closed")
    return priced, held


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--check", metavar="BOARD",
                   help="consumer-contract check on an existing board: "
                        "exit 0 if the contract holds, 6 if it is violated")
    a.add_argument("--in", dest="lane_csv")
    a.add_argument("--scan",
                   help="morning scan txt (authoritative identity fixture)")
    a.add_argument("--date", help="capture date YYYY-MM-DD (America/Chicago)")
    a.add_argument("--out")
    a.add_argument("--log", help="conversion log JSON path (default: <out>.log.json)")
    a.add_argument("--spread-keying", choices=("home", "away"),
                   help="declared spread keying (or sidecar <csv>.keying.json)")
    a.add_argument("--ml-keying", choices=("home", "away"),
                   help="declared moneyline keying (or sidecar <csv>.keying.json)")
    a.add_argument("--quarantine-refused", action="store_true",
                   help="TESTS/DIAGNOSTICS ONLY: write a board excluding refused "
                        "games instead of failing closed")
    x = a.parse_args(argv)
    if x.check:
        try:
            priced, held = check_board(x.check)
        except BoardContractError as e:
            print(f"BOARD CONTRACT VIOLATION: {e}", file=sys.stderr)
            return 6
        print(f"contract OK: {len(priced)} priced rows, "
              f"{len(held)} held rows in {x.check}")
        return 0
    if not (x.lane_csv and x.scan and x.date and x.out):
        a.error("--in, --scan, --date and --out are required for conversion")
    log_path = x.log or (x.out + ".log.json")
    try:
        decl, decl_source, binding = load_declaration(x, x.lane_csv)
        rows, log = convert(x.lane_csv, x.scan, x.date, decl, decl_source,
                            quarantine=x.quarantine_refused, binding=binding)
    except Refusal as r:
        if r.log is not None:
            Path(log_path).write_text(json.dumps(r.log, indent=1, sort_keys=True))
        print(f"REFUSED [{r.code}]: {r.message}", file=sys.stderr)
        print(f"no board written; evidence log -> {log_path}", file=sys.stderr)
        return r.exit_code
    with open(x.out, "w", newline="") as f:
        w = csv.DictWriter(f, BOARD_COLUMNS, lineterminator="\n")
        w.writeheader(); w.writerows(rows)
    held_rows = [r for r in rows if r["status"] == STATUS_HELD]
    held_path = x.out + ".held.csv"
    with open(held_path, "w", newline="") as f:
        w = csv.DictWriter(f, BOARD_COLUMNS, lineterminator="\n")
        w.writeheader(); w.writerows(held_rows)
    log["held_file"] = Path(held_path).name
    Path(log_path).write_text(json.dumps(log, indent=1, sort_keys=True))
    print(f"keying binding: {binding.get('status')}"
          + (f" ({binding.get('code')})" if binding.get("code") else ""))
    print(f"board rows: {len(rows)} -> {x.out}; log -> {log_path}")
    print(f"held rows: {len(held_rows)} -> {held_path}")
    print(f"families: {log['output_families']}")
    print(f"dropped: {len(log['dropped'])}; deduped: {len(log['deduped'])}; "
          f"props dropped: {sum(log['props_dropped'].values())}; "
          f"extreme prices passed: {len(log['extreme_prices'])}; "
          f"orientation unverified: {len(log['orientation_unverified'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
