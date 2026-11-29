#!/usr/bin/env python3
"""Canonical NFL RUN IT runner (Track C of the NFL rebuild). PAPER / 0u / NON_COUNTED.

Pipeline, in strict order:
  1. FORECAST  - independent projection per game: base points (from a named,
                 hashed projection file) plus explicit, logged adjustments
                 (QB/injury feed plugs in here). Never reads market prices.
  2. PRICING   - DraftKings quotes only. Every offer becomes exactly one ledger
                 row via runit_ledger.build_ledger (complete denominator).
  3. POLICY    - research/risk/v22_configs: GENERAL_V22_20261115 and
                 NFL_V22_20261123 (MARKET_ANCHORED) evaluated side by side and
                 recorded separately. No per-game unit cap.
  4. RECORD    - create-only output dir: manifest.json (input + code hashes,
                 config, clocks) and ledger.jsonl (every evaluated market,
                 selected or rejected with reason).

approved_stake_u is always 0. Nothing here is a validated model.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
for p in (HERE, ROOT / "research" / "risk"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import runit_ledger as L  # noqa: E402
import v22_configs as P   # noqa: E402

RUNNER_VERSION = "RUNIT_NFL_20261129_R1"
DEFAULT_CONFIG = {
    "book": "DK",
    "legacy_note_rounding": False,   # full-precision direction filter (not v3 1dp)
    "policies": [P.GENERAL_V22["policy_id"], P.NFL_V22["policy_id"]],
    "game_cap_u": None,
    "approved_stake_u": 0,
}
FAMILY = {"Spread": "SPREAD", "Total": "TOTAL", "Moneyline": "ML",
          "1H Spread": "1H_SPREAD", "1H Total": "1H_TOTAL", "1H ML": "1H_ML"}


# ---------------- 1. forecast (independent of market) ----------------

class Adjustment(dict):
    """One logged projection change: game 'AWAY@HOME', side 'home'|'away',
    points (+ adds to that team's projected score), source, reason."""


def validate_adjustment(a):
    if not isinstance(a, dict):
        return "invalid_adjustment:not_a_mapping"
    if a.get("side") not in ("home", "away"):
        return "invalid_adjustment:side"
    pts = a.get("points")
    if isinstance(pts, bool) or not isinstance(pts, (int, float)) or not math.isfinite(pts):
        return "invalid_adjustment:points"
    if abs(pts) > 21:
        return "invalid_adjustment:points_out_of_range"
    for f in ("game", "source", "reason"):
        if not isinstance(a.get(f), str) or not a[f].strip():
            return "invalid_adjustment:" + f
    return ""


def build_forecasts(base, adjustments=(), providers=()):
    """base: {'AWAY@HOME': {'away_pts', 'home_pts', 'source', ...}}.
    adjustments: explicit Adjustment rows. providers: callables(games) -> list of
    Adjustment; a provider that raises contributes zero and a note (never blocks).
    Returns (forecasts {'AWAY@HOME': (away, home)}, audit)."""
    audit = {"base": {}, "applied": [], "rejected": [], "notes": []}
    pts = {}
    for gm, b in base.items():
        a, h = b.get("away_pts"), b.get("home_pts")
        if L._bad_proj((a, h)):
            audit["rejected"].append({"game": gm, "reason": "invalid_base_projection"})
            continue
        pts[gm] = [float(a), float(h)]
        audit["base"][gm] = {"away_pts": float(a), "home_pts": float(h),
                             "source": b.get("source", "UNSPECIFIED"),
                             "ratings_half_present": b.get("ratings_half_present")}
    adj = list(adjustments)
    for prov in providers:
        name = getattr(prov, "__name__", repr(prov))
        try:
            got = list(prov(sorted(pts)))
            adj.extend(got)
            audit["notes"].append(f"provider {name}: {len(got)} adjustments")
        except Exception as exc:  # feed failure never blocks RUN IT
            audit["notes"].append(f"provider {name} unavailable ({type(exc).__name__}); zero adjustment")
    for a in adj:
        why = validate_adjustment(a)
        if not why and a["game"] not in pts:
            why = "adjustment_game_not_projected"
        if why:
            audit["rejected"].append({"adjustment": a, "reason": why})
            continue
        i = 0 if a["side"] == "away" else 1
        pts[a["game"]][i] = max(0.0, pts[a["game"]][i] + a["points"])
        audit["applied"].append(dict(a))
    forecasts = {gm: (v[0], v[1]) for gm, v in pts.items()}
    audit["final"] = {gm: {"away_pts": v[0], "home_pts": v[1], "margin_home": v[1] - v[0],
                           "total": v[0] + v[1]} for gm, v in forecasts.items()}
    return forecasts, audit


# ---------------- 2. pricing (DK only) ----------------

def split_book(items, book):
    keep, rejected = [], []
    for i, x in enumerate(items):
        b = x.get("book") if isinstance(x, dict) else None
        (keep if b == book else rejected).append((i, x))
    return keep, rejected


# ---------------- 3. policy ----------------

def policy_candidate(row, game, forecast, base_meta):
    fam = FAMILY.get(row["market"], "PROP" if row["kind"] == "prop" else row["market"])
    c = {"market_family": fam, "p_model": row.get("model_p"), "p_market_novig": row.get("market_p"),
         "price_american": row.get("odds"), "event_id": row["game"],
         "ratings_half_present": (base_meta or {}).get("ratings_half_present")}
    if game and forecast and fam in ("SPREAD", "TOTAL"):
        ap, hp = forecast
        if fam == "SPREAD":
            home = row["selection"].startswith(game["home"] + " ")
            c["market_line"] = game["spread"] if home else -game["spread"]
            c["model_line"] = -(hp - ap) if home else (hp - ap)
        else:
            c["market_line"], c["model_line"] = game["total"], ap + hp
        c["points_gap"] = c["model_line"] - c["market_line"]
    return c


def apply_policy(rows, games_by_key, forecasts, base_audit):
    for r in rows:
        r["approved_stake_u"] = 0
        if r.get("model_p") is None:
            r["policy"] = None
            r["card_eligible"] = False
            continue
        c = policy_candidate(r, games_by_key.get(r["game"]), forecasts.get(r["game"]),
                             base_audit.get(r["game"]))
        res = P.evaluate(c)
        r["policy"] = {"general": res["general"], "nfl": res["nfl"], "cluster_id": res["cluster_id"]}
        holds = res["general"]["holds"] + res["nfl"]["holds"]
        r["policy_holds"] = holds
        r["card_eligible"] = bool(r.get("qualifies")) and not holds
        if r.get("qualifies") and holds:
            r["status"] = "policy_hold"
            r["reject_reason"] = ";".join(holds)
    return rows


# ---------------- 4. run + record ----------------

def _sha(b):
    return hashlib.sha256(b).hexdigest()


def run(board, base, adjustments=(), providers=(), abbr=None, config=None, asof_utc=None):
    cfg = dict(DEFAULT_CONFIG, **(config or {}))
    if cfg.get("game_cap_u") is not None:
        raise ValueError("game_cap_u must be None (owner ruling 2026-11-29)")
    forecasts, faudit = build_forecasts(base, adjustments, providers)
    games, bad_games = split_book(board.get("games", []), cfg["book"])
    props, bad_props = split_book(board.get("props", []), cfg["book"])
    rows, summary = L.build_ledger([g for _, g in games], [p for _, p in props], forecasts,
                                   abbr or board.get("abbr", {}), cfg["legacy_note_rounding"])
    for kind, bad in (("game", bad_games), ("prop", bad_props)):
        for i, x in bad:
            rows.append(dict(game=(f"{x.get('away')}@{x.get('home')}" if kind == "game" and isinstance(x, dict)
                                   else "?"), kind=kind, market="ALL", selection=f"{kind} input #{i}",
                             odds=None, status="rejected_input",
                             reject_reason=f"non_{cfg['book']}_book:{x.get('book') if isinstance(x, dict) else None}",
                             qualifies=False, on_image=False, display_rank=None, model_p=None))
    gk = {f"{g['away']}@{g['home']}": g for _, g in games if isinstance(g, dict)}
    apply_policy(rows, gk, forecasts, faudit["base"])
    card = sorted([r for r in rows if r.get("card_eligible")], key=lambda r: -r["blended_ev"])
    for n, r in enumerate(card, 1):
        r["card_rank"] = n
    return {"rows": rows, "card": card, "forecast_audit": faudit, "ledger_summary": summary,
            "config": cfg, "asof_utc": asof_utc,
            "clusters": P.cluster_labels([r for r in rows if r.get("card_eligible")])}


def code_hashes():
    out = {}
    for name, mod in (("runit_nfl.py", sys.modules[__name__]), ("runit_ledger.py", L), ("v22_configs.py", P)):
        out[name] = _sha(Path(mod.__file__).read_bytes())
    return out


def write_outputs(out_dir, result, input_files):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=False)  # create-only: never overwrite a prior run
    manifest = {
        "runner_version": RUNNER_VERSION, "status": "PAPER / 0u / NON_COUNTED",
        "run_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "asof_utc": result["asof_utc"], "config": result["config"], "code_sha256": code_hashes(),
        "inputs_sha256": {k: _sha(Path(v).read_bytes()) for k, v in input_files.items() if v},
        "forecast_audit": result["forecast_audit"], "ledger_summary": result["ledger_summary"],
        "card_count": len(result["card"]), "ledger_rows": len(result["rows"]),
        "independence": {"forecast": "INDEPENDENT_OF_MARKET_INPUTS",
                         "nfl_ranking_policy": P.NFL_V22["label"]},
    }
    with open(out / "ledger.jsonl", "x") as f:
        for r in result["rows"]:
            f.write(json.dumps(r, sort_keys=True, default=str) + "\n")
    with open(out / "manifest.json", "x") as f:
        json.dump(manifest, f, indent=2, sort_keys=True, default=str)
    return manifest


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--board", required=True, help="JSON {games:[...], props:[...], abbr:{...}} with book per row")
    ap.add_argument("--projections", required=True, help="JSON {'AWAY@HOME': {away_pts, home_pts, source}}")
    ap.add_argument("--adjustments", help="JSON list of adjustments (QB/injury feed output)")
    ap.add_argument("--config", help="JSON config overrides")
    ap.add_argument("--asof-utc", required=True)
    ap.add_argument("--out", required=True, help="new directory (must not exist)")
    a = ap.parse_args(argv)
    load = lambda p: json.loads(Path(p).read_text()) if p else None
    res = run(load(a.board), load(a.projections), load(a.adjustments) or [],
              config=load(a.config), asof_utc=a.asof_utc)
    m = write_outputs(a.out, res, {"board": a.board, "projections": a.projections,
                                   "adjustments": a.adjustments, "config": a.config})
    print(json.dumps({"ledger_rows": m["ledger_rows"], "card_count": m["card_count"],
                      "status": m["status"]}, indent=2))


if __name__ == "__main__":
    main()
