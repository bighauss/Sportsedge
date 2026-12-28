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
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
for p in (HERE, HERE / "game_model_r2", ROOT / "research" / "risk", HERE.parent / "common"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import runit_ledger as L  # noqa: E402
import v22_configs as P   # noqa: E402
import owner_price_scope as OS  # noqa: E402
import extra_markets as XM  # noqa: E402

RUNNER_VERSION = "RUNIT_NFL_20261129_R2"
# Pin the bytes actually parsed; re-reading only when writing a manifest could
# incorrectly bind a newer revision than the one used during this run.
_R2_DIST_FILE = HERE / "game_model_r2" / "dist.json"
_r2_bytes = _R2_DIST_FILE.read_bytes()
R2_DIST = json.loads(_r2_bytes)
_R2_DIST_SHA256 = hashlib.sha256(_r2_bytes).hexdigest()
del _r2_bytes
_OWNER_SCOPE_FILE = Path(OS.__file__)
_OWNER_SCOPE_SHA256 = hashlib.sha256(_OWNER_SCOPE_FILE.read_bytes()).hexdigest()
R2_CFG = {"use_qb": True, "use_rest": True, "use_weather": True, "half_life_days": 120, "ridge": 8}
DEFAULT_CONFIG = {
    "book": "DK",
    "legacy_note_rounding": False,   # full-precision direction filter (not v3 1dp)
    "policies": [P.GENERAL_V22["policy_id"], P.NFL_V22["policy_id"]],
    "game_cap_u": None,
    "approved_stake_u": 0,
    # Owner-approved 2026-11-29 07:39 CT: market-first. Validation (PR #601) chose
    # model weight 0.0, so the validated card ranks at this weight; model-only
    # leans are listed separately as a labelled second opinion.
    "card_model_weight": 0.0,
    # Owner 2026-12-12 "CBB is the standard": an EXPERIMENTAL card beside the validated one, at the CBB
    # blend weight (cbb_pricing blend_weight_model 0.25, itself EXPERIMENTAL) with the CBB owner price
    # scope and lane caps. PR #601 found weight 0 best on 2021-25 holdout, so this card is unvalidated.
    "experimental_card_weight": 0.25,
    "pricing": "R2_KEYWEIGHTED",       # or "V3_NORMAL" (frozen ledger pricing)
}
FAMILY = {"Spread": "SPREAD", "Total": "TOTAL", "Moneyline": "ML",
          "1H Spread": "1H_SPREAD", "1H Total": "1H_TOTAL", "1H ML": "1H_ML",
          # extra_markets (team totals and alternate lines)
          "Team Total": "TEAM_TOTAL", "1H Team Total": "1H_TEAM_TOTAL", "Alt Spread": "ALT_SPREAD",
          "1H Alt Spread": "1H_ALT_SPREAD", "Alt Total": "ALT_TOTAL", "1H Alt Total": "1H_ALT_TOTAL"}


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
    # The wire format drops verified subject, effect and revision IDs. Two rows on
    # a side may be a replay, a revision, or different people. Do not choose a
    # winner or infer player identity from free text. Isolate the affected game.
    grouped = {}
    for a in adj:
        if not validate_adjustment(a) and a["game"] in pts:
            grouped.setdefault((a["game"], a["side"]), []).append(a)
    blocked = {}
    for key, rows in grouped.items():
        if len(rows) < 2:
            continue
        first = rows[0]
        if all(row == first for row in rows[1:]):
            blocked[key] = "unbound_adjustment_repeat"
        elif all({k: v for k, v in row.items() if k != "points"} ==
                 {k: v for k, v in first.items() if k != "points"} for row in rows[1:]):
            blocked[key] = "unbound_adjustment_conflict"
        else:
            blocked[key] = "unbound_adjustment_coeffects"
    held_games = {game for game, _ in blocked}
    for a in adj:
        why = validate_adjustment(a)
        if not why and a["game"] not in pts:
            why = "adjustment_game_not_projected"
        if not why and a["game"] in held_games:
            why = blocked.get((a["game"], a["side"]), "adjustment_event_held")
        if why:
            audit["rejected"].append({"adjustment": a, "reason": why})
            continue
        i = 0 if a["side"] == "away" else 1
        pts[a["game"]][i] = max(0.0, pts[a["game"]][i] + a["points"])
        audit["applied"].append(dict(a))
    audit["held_games"] = sorted(held_games)
    for gm in held_games:
        del pts[gm]
    forecasts = {gm: (v[0], v[1]) for gm, v in pts.items()}
    audit["final"] = {gm: {"away_pts": v[0], "home_pts": v[1], "margin_home": v[1] - v[0],
                           "total": v[0] + v[1]} for gm, v in forecasts.items()}
    return forecasts, audit


# ---------------- 1b. R2 base projections (PR #601 model) ----------------

NFLVERSE_ID = re.compile(r"\d{4}_\d{2}_[A-Z]{2,3}_[A-Z]{2,3}")   # e.g. 2026_17_BUF_NYJ


def slate_inputs_from_history(history_csv, slate, asof_utc, window=8):
    """Fill R2's validated pregame inputs that the board lacks from the upcoming game's own nflverse row:
    rest days, roof, and the QB-change flag (listed starter differs from the team's modal starter over its
    last `window` completed games, at least 3; same rule as nfl_game_model.qb_change_flags). Values on the
    board win. Returns (new slate list, notes). Rows are pre-kickoff schedule facts (point-in-time)."""
    import csv as _csv
    from collections import Counter, deque, defaultdict
    import nfl_game_model as G
    rows = list(_csv.DictReader(open(history_csv)))
    # nflverse gameday is the US Eastern date: compare in Eastern, or an evening game is dropped once UTC rolls over.
    instant = datetime.fromisoformat(asof_utc.replace("Z", "+00:00"))
    if instant.tzinfo is None:
        raise ValueError("asof_utc must include a timezone")
    day = instant.astimezone(ZoneInfo("America/New_York")).date().isoformat()
    done = sorted((r for r in rows if r.get("away_score") not in ("", None) and r.get("home_score") not in ("", None)
                   and r.get("gameday", "") < day), key=lambda r: (r["gameday"], r.get("gametime", "")))
    hist = defaultdict(lambda: deque(maxlen=window))
    for r in done:
        for side in ("home", "away"):
            hist[G.TEAM_ALIAS.get(r[side + "_team"], r[side + "_team"])].append(r.get(side + "_qb_id"))
    upcoming = [r for r in rows if r.get("gameday", "") >= day and r.get("away_score", "") == ""]
    sched_team = lambda r, side: G.TEAM_ALIAS.get(r[side + "_team"], r[side + "_team"])
    out, notes = [], []
    for x in slate:
        g = dict(x)
        a, h = G.TEAM_ALIAS.get(x["away"], x["away"]), G.TEAM_ALIAS.get(x["home"], x["home"])
        # this game's own schedule row: either orientation, then the board's exact id and kickoff, then the
        # nearest date; orientation is compared only on that row (a later rematch must not stand in for it)
        cands = [r for r in upcoming if {sched_team(r, "away"), sched_team(r, "home")} == {a, h} and a != h]
        why = None
        gid, start = x.get("game_id"), x.get("kickoff") or x.get("scheduled_start")
        if cands and isinstance(gid, str) and NFLVERSE_ID.fullmatch(gid):
            cands = [r for r in cands if r.get("game_id") == gid]
            why = None if cands else f"board game_id {gid} is not in the nflverse schedule"
        if cands and start:
            et = datetime.fromisoformat(str(start).replace("Z", "+00:00")).astimezone(ZoneInfo("America/New_York"))
            cands = [r for r in cands if r.get("gameday") == et.date().isoformat()
                     and (not r.get("gametime") or r["gametime"][:5] == et.strftime("%H:%M"))]
            why = None if cands else f"board kickoff {start} matches no nflverse row"
        if cands:
            first = min(r["gameday"] for r in cands)
            cands = [r for r in cands if r["gameday"] == first]
            if len(cands) > 1:
                why = f"{len(cands)} nflverse rows on {first}; supply game_id or kickoff"
        if why:
            g["schedule_identity_mismatch"] = True
            notes.append(f"{x['away']}@{x['home']}: {why}; pregame inputs not filled, not projected")
            out.append(g); continue
        if not cands:
            notes.append(f"{x['away']}@{x['home']}: no upcoming nflverse row; pregame inputs not filled")
            out.append(g); continue
        r, filled = cands[0], []
        if sched_team(r, "away") != a:
            # the schedule says HOME@AWAY: projecting this orientation gives home field to the wrong team
            g["schedule_orientation_reversed"] = True
            notes.append(f"{x['away']}@{x['home']}: nflverse lists {x['home']}@{x['away']}; "
                         "orientation reversed, not projected")
            out.append(g); continue
        for k in ("away_rest", "home_rest"):
            if g.get(k) is None and str(r.get(k, "")).isdigit():
                g[k] = int(r[k]); filled.append(k)
        if g.get("roof") is None and r.get("roof"):
            g["roof"] = r["roof"]; filled.append("roof")
        venue = {"Neutral": True, "Home": False}.get(r.get("location"))   # nflverse location: Home | Neutral
        if g.get("neutral") is None:
            if venue is not None:
                g["neutral"] = venue; filled.append("neutral")
        elif g["neutral"] is not venue and venue is not None:
            # a caller value never overrides the schedule's venue: a disagreement is a hold
            g["schedule_venue_conflict"] = True
            notes.append(f"{x['away']}@{x['home']}: board neutral={g['neutral']!r} but nflverse location "
                         f"{r['location']}; not projected")
        for side, team in (("away", a), ("home", h)):
            key = side + "_qb_new"
            if g.get(key) is None:
                h8 = hist[team]
                modal = Counter(h8).most_common(1)[0][0] if len(h8) >= 3 else None
                qb = r.get(side + "_qb_id")
                g[key] = int(modal is not None and bool(qb) and qb != modal)
                filled.append(key)
        if filled:
            notes.append(f"{x['away']}@{x['home']}: {','.join(filled)} filled; qb_new from nflverse listed starter "
                         f"({r.get('away_qb_id') or '?'} / {r.get('home_qb_id') or '?'})")
        out.append(g)
    return out, notes


def apply_weather_reports(slate, reports, asof_utc):
    """Fill wind (mph) and temp (F) from pregame Open-Meteo receipts (sportsedge/data/open_meteo_pit.py
    report JSON), keyed 'AWAY@HOME'. Point-in-time only: a receipt captured after asof, or after its own
    event start, is refused. Board values win. Only an outdoor/open roof is filled; domes, closed and
    unconfirmed retractable roofs keep the model's indoor/neutral handling. Returns (slate, notes)."""
    def ts(text):
        t = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
        if t.tzinfo is None:
            raise ValueError("weather receipt time must include a timezone")
        return t
    asof = ts(asof_utc)
    out, notes = [], []
    for x in slate:
        g, key = dict(x), f"{x['away']}@{x['home']}"
        rep = (reports or {}).get(key)
        if rep is None:
            out.append(g); continue
        why = None
        try:
            cap, start = ts(rep["source_local_capture_utc"]), ts(rep["event_start_utc"])
            if any(ts(g[k]) != start for k in ("kickoff", "scheduled_start") if k in g):
                why = "event start mismatch"
            elif not re.fullmatch(r"(?:sha256:)?[A-Fa-f0-9]{64}", str(rep.get("source_raw_sha256"))):
                why = "missing or malformed source digest"
            fc = rep["event_hour_forecast"]
            wind, temp = float(fc["wind_speed_10m"]), float(fc["temperature_2m"])
        except (KeyError, TypeError, ValueError):
            why = "malformed receipt"
        if why is None and (cap > asof or asof >= start):
            why = "capture or run outside pregame window"
        if why is None and not (math.isfinite(wind) and math.isfinite(temp) and 0 <= wind <= 80 and -40 <= temp <= 130):
            why = "value out of range"
        if why is None and (rep.get("roof_status_owner_claim") != "OPEN" or g.get("roof") in ("dome", "closed")):
            why = "roof not confirmed open"
        if why:
            notes.append(f"{key}: weather not used ({why})")
            out.append(g); continue
        filled = []
        if g.get("wind") is None:
            g["wind"] = wind; filled.append("wind")
        if g.get("temp") is None:
            g["temp"] = temp; filled.append("temp")
        if filled:
            notes.append(f"{key}: {','.join(filled)} from Open-Meteo receipt captured {rep['source_local_capture_utc']} "
                         f"({rep.get('source_raw_sha256', '?')})")
        out.append(g)
    return out, notes


def r2_base_projections(history_csv, slate, asof_utc):
    """Fit R2 on completed games strictly before asof and project the slate.
    Slate games may carry home_qb_new/away_qb_new, home_rest/away_rest, wind,
    temp, roof, neutral; missing fields default to neutral values (noted)."""
    import datetime as dt
    import nfl_game_model as G
    slate, fill_notes = slate_inputs_from_history(history_csv, slate, asof_utc)
    hist = G.qb_change_flags(G.load(history_csv))
    # nflverse gameday is the US/Eastern date: cut on asof's Eastern date, so an evening run
    # (after 00:00Z) never trains on that same day's games, including the game being projected.
    asof = datetime.fromisoformat(asof_utc.replace("Z", "+00:00"))
    if asof.tzinfo is None:
        raise ValueError("asof_utc must include a timezone")
    cut = asof.astimezone(ZoneInfo("America/New_York")).date().toordinal()
    for g in hist:
        g["day"] = dt.date.fromisoformat(g["gameday"]).toordinal()
    train = [g for g in hist if g["day"] < cut]
    if not train:
        raise ValueError("no history before asof")
    last = max(g["season"] for g in train)
    model = G.Model(R2_CFG).fit([g for g in train if g["season"] >= last - 3], cut)
    base, notes = {}, list(fill_notes)
    for x in slate:
        if x.get("schedule_orientation_reversed") or x.get("schedule_identity_mismatch") or \
                x.get("schedule_venue_conflict"):
            continue   # noted by slate_inputs_from_history; the game is left unprojected (NO_MODEL)
        if not isinstance(x.get("neutral"), bool):
            # home field is the model's largest venue term: an unknown venue is a HOLD, not "not neutral"
            notes.append(f"{x['away']}@{x['home']}: venue unknown (no neutral flag or nflverse location); not projected")
            continue
        a, h = G.TEAM_ALIAS.get(x["away"], x["away"]), G.TEAM_ALIAS.get(x["home"], x["home"])
        g = {"home_team": h, "away_team": a, "neutral": x["neutral"],
             "indoor": x.get("roof") in ("dome", "closed"), "wind": x.get("wind"), "temp": x.get("temp"),
             "home_qb_new": int(x.get("home_qb_new", 0)), "away_qb_new": int(x.get("away_qb_new", 0)),
             "home_rest": x.get("home_rest", 7), "away_rest": x.get("away_rest", 7)}
        missing = [k for k in ("home_rest", "away_rest", "wind", "temp", "roof") if x.get(k) is None]
        if missing:
            notes.append(f"{x['away']}@{x['home']}: defaulted {','.join(missing)}")
        p = model.project(g)
        if p is None:
            notes.append(f"{x['away']}@{x['home']}: team not in history")
            continue
        base[f"{x['away']}@{x['home']}"] = {"away_pts": max(0.0, p["away"]), "home_pts": max(0.0, p["home"]),
                                            "source": "R2_" + asof_utc, "ratings_half_present": True}
    return base, notes


def _keyweighted_pmf(mu, sd, w):
    from statistics import NormalDist
    nd = NormalDist()
    vals = {k: max(0.0, nd.cdf((k + .5 - mu) / sd) - nd.cdf((k - .5 - mu) / sd)) * w.get(abs(k), 1.0)
            for k in range(-70, 71)}
    tot = sum(vals.values())
    return {k: v / tot for k, v in vals.items()}


def _first_half_margin_pmf(mu):
    """Integer 1H margin on the ledger's own SD_1H, with the tie mass set to its own H1_TIE."""
    pm = _keyweighted_pmf(mu, L.SD_1H, {})
    keep = (1 - L.H1_TIE) / (1 - pm[0])
    return {k: L.H1_TIE if k == 0 else v * keep for k, v in pm.items()}


MARGIN_MARKETS = {"Spread": "spread", "Moneyline": None, "1H Spread": "h1_spread", "1H ML": None}


def reprice_r2(rows, games_by_key, forecasts):
    """Spread and moneyline come from ONE margin PMF per period: full game key-number-weighted
    (SD/weights fit 2016-20, PR #601), first half _first_half_margin_pmf. Totals: fitted SD with
    integer push. EV recomputed with push refund."""
    w = {int(k): v for k, v in R2_DIST["key_weights"].items()}
    sd_m, sd_t = R2_DIST["sd_margin_fit_2016_2020"], R2_DIST["sd_total_fit_2016_2020"]
    for r in rows:
        if r.get("model_p") is None or r["market"] not in ("Total", *MARGIN_MARKETS) or r["game"] not in forecasts:
            continue
        g, (ap, hp) = games_by_key[r["game"]], forecasts[r["game"]]
        if r["market"] in MARGIN_MARKETS:
            pm = _first_half_margin_pmf((hp - ap) * .5) if r["market"].startswith("1H") else _keyweighted_pmf(hp - ap, sd_m, w)
            home = r["selection"].startswith(g["home"] + " ")
            line_key = MARGIN_MARKETS[r["market"]]
            need = -g[line_key] if line_key else 0.0   # moneyline = spread of 0; home covers if margin > need; away covers if margin < need
            if home:
                win = sum(v for k, v in pm.items() if k > need + 1e-9)
            else:
                win = sum(v for k, v in pm.items() if k < need - 1e-9)
            push = pm.get(int(need), 0.0) if need == int(need) else 0.0
        else:
            from statistics import NormalDist
            nd, T, line = NormalDist(), ap + hp, g["total"]
            over = "Over" in r["selection"]
            if line == int(line):
                hi, lo = nd.cdf((line + .5 - T) / sd_t), nd.cdf((line - .5 - T) / sd_t)
                push = hi - lo
                win = 1 - hi if over else lo
            else:
                c = nd.cdf((line - T) / sd_t)
                push, win = 0.0, (1 - c if over else c)
        d = L.dec(r["odds"])
        bw = L.BLEND_MODEL * win + (1 - L.BLEND_MODEL) * r["market_p"] * (1 - push)
        r.update(model_p=win, p_push=push, pricing="R2_KEYWEIGHTED",
                 raw_ev=win * (d - 1) - (1 - win - push),
                 blended_ev=bw * (d - 1) - (1 - bw - push))   # audit 2026-12-26: was left stale
        if r["market"] == "Moneyline":
            r["note"] = f"win% {win:.0%}"
        # Legacy qualification was computed before R2 repricing. Rebuild only
        # numerical admission here; hard input/contradiction/provenance holds
        # must never be reclassified. Policy and signal dedup follow in run().
        if r.get("status") in (None, "on_card", "deduped_same_signal",
                               "held_outlier_ev_gt_25pct", "negative_ev",
                               "below_2pct", "nonpositive_blended_ev"):
            eligible = L.EV_MIN <= r["raw_ev"] <= L.EV_MAX and r["blended_ev"] > 0
            r["qualifies"] = eligible
            r["status"] = ("on_card" if eligible else
                           "held_outlier_ev_gt_25pct" if r["raw_ev"] > L.EV_MAX else
                           "negative_ev" if r["raw_ev"] <= 0 else
                           "below_2pct" if r["raw_ev"] < L.EV_MIN else
                           "nonpositive_blended_ev")
    return rows


def rank(rows, weight):
    """EV at the card weight (validated 0.0 = market-first) and model-only EV."""
    for r in rows:
        if r.get("model_p") is None:
            continue
        d, pp = L.dec(r["odds"]), r.get("p_push", 0.0)
        bw = weight * r["model_p"] + (1 - weight) * r["market_p"] * (1 - pp)
        r["card_ev"] = bw * (d - 1) - (1 - bw - pp)
    return rows


QUOTE_FIELDS = {"Spread": ("sp_a", "sp_h"), "Total": ("o", "u"), "Moneyline": ("ml_a", "ml_h"),
                "1H Spread": ("h1_a", "h1_h"), "1H Total": ("h1_o", "h1_u"), "1H ML": ("h1_ml_a", "h1_ml_h")}
EXPERIMENTAL_LABEL = "EXPERIMENTAL_CBB_PARITY_UNVALIDATED"
MAX_PLAYS_PER_GAME = 3      # CBB owner lane cap (Dec 12, #687)
# Owner go Dec 19 2026 (audit D5): v3 prop rows scale the DK-implied mean by the game-total ratio; they carry
# no player-level information, so they are labelled market-scaled and never presented as independent.
PROP_FORECAST_BASIS = "MARKET_SCALED"
PROP_LEAN_LABEL = "MARKET_SCALED_UNVALIDATED"


def _cluster(r):
    """CBB lane cluster: one position per game and side (team), points direction, or prop player."""
    sel = r["selection"]
    if r.get("kind") == "prop":
        m = re.match(r"^(.*) \d+\+ ", sel)
        return r["game"], "PROP|" + (m.group(1) if m else sel)
    if sel.startswith(("Over", "1H Over")):
        return r["game"], "PTS|UP"
    if sel.startswith(("Under", "1H Under")):
        return r["game"], "PTS|DOWN"
    return r["game"], "SIDE|" + sel.split()[0]


def experimental_card(rows, games_by_key, weight):
    """CBB-parity EXPERIMENTAL card (PAPER/0u): blend EV at `weight`; owner price scope on the whole quote
    (ML band -179..+199 on both sides, no price longer than +250); best-first, one per (game, cluster), at
    most 3 per game. Returns (plays, [(row, reason)]). Does not touch card_ev or the validated card."""
    cands = []
    for r in rows:
        if r.get("model_p") is None or r.get("policy_holds") or r.get("status") == "filtered_contradicts_projection":
            continue
        d, pp = L.dec(r["odds"]), r.get("p_push", 0.0)
        bw = weight * r["model_p"] + (1 - weight) * r["market_p"] * (1 - pp)
        ev = bw * (d - 1) - (1 - bw - pp)
        if ev > 0:
            cands.append((ev, r))
    plays, held, seen, per_game = [], [], set(), {}
    for ev, r in sorted(cands, key=lambda t: -t[0]):
        g = games_by_key.get(r["game"], {})
        quote = [g[f] for f in QUOTE_FIELDS.get(r["market"], ()) if g.get(f) is not None] or [r["odds"]]
        why = OS.refusal(quote + [r["odds"]], moneyline=r["market"] in ("Moneyline", "1H ML"))
        c = _cluster(r)
        if why is None and c in seen:
            why = "STACK_CAP_CLUSTER: same game and cluster as a higher-ranked play"
        if why is None and per_game.get(r["game"], 0) >= MAX_PLAYS_PER_GAME:
            why = f"STACK_CAP_GAME: game already has {MAX_PLAYS_PER_GAME} ranked plays"
        x = dict(r, experimental_ev=ev, experimental_label=EXPERIMENTAL_LABEL, approved_stake_u=0)
        x.pop("card_ev", None)
        if why:
            held.append((x, why))
            continue
        seen.add(c); per_game[r["game"]] = per_game.get(r["game"], 0) + 1
        x["experimental_rank"] = len(plays) + 1
        plays.append(x)
    return plays, held


# ---------------- 2. pricing (DK only) ----------------

def split_book(items, book):
    keep, rejected = [], []
    for i, x in enumerate(items):
        b = x.get("book") if isinstance(x, dict) else None
        (keep if b == book else rejected).append((i, x))
    return keep, rejected


# ---------------- 3. policy ----------------

def given_no_push(row):
    """win / (1 - push), or None when the pair is not a possible win/push probability."""
    p, push = row.get("model_p"), row.get("p_push")
    for v in (p, push):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not 0 <= v < 1:
            return None
    return p / (1 - push) if p + push <= 1 + 1e-9 else None


def policy_candidate(row, game, forecast, base_meta, r2=True):
    fam = FAMILY.get(row["market"], "PROP" if row["kind"] == "prop" else row["market"])
    # DK no-vig is a chance of winning given no push; put rows R2 priced on the same basis.
    # A V3_NORMAL run (r2=False) keeps its frozen basis, also for alternate spreads, which carry the R2 tag there too.
    p = given_no_push(row) if r2 and row.get("pricing") == "R2_KEYWEIGHTED" else row.get("model_p")
    c = {"market_family": fam, "p_model": p, "p_market_novig": row.get("market_p"),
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


def apply_policy(rows, games_by_key, forecasts, base_audit, r2=True):
    for r in rows:
        r["approved_stake_u"] = 0
        if r.get("model_p") is None:
            r["policy"] = None
            r["card_eligible"] = False
            if r.get("qualifies") or r.get("status") == "deduped_same_signal":
                # nothing priced it, so it must not claim a signal in rededupe_after_holds
                r["qualifies"], r["status"], r["reject_reason"] = False, "NO_MODEL", "missing model probability"
            continue
        c = policy_candidate(r, games_by_key.get(r["game"]), forecasts.get(r["game"]),
                             base_audit.get(r["game"]), r2)
        res = P.evaluate(c)
        r["policy"] = {"general": res["general"], "nfl": res["nfl"], "cluster_id": res["cluster_id"]}
        holds = res["general"]["holds"] + res["nfl"]["holds"]
        if c["p_model"] is None:
            holds.append("INVALID_WIN_PUSH_P")
        r["policy_holds"] = holds
        r["card_eligible"] = bool(r.get("qualifies")) and not holds
        if r.get("qualifies") and holds:
            r["status"] = "policy_hold"
            r["reject_reason"] = ";".join(holds)
    apply_dependency_holds(rows)
    rededupe_after_holds(rows)
    return rows


def rededupe_after_holds(rows):
    """D15 (owner go Dec 19): the ledger dedupes by signal before policy holds exist, so a held winner
    could suppress an unheld sibling. Re-run the same signal dedup (blended-EV order) over the ledger's
    qualifying pool, letting only unheld rows claim a signal. Stakes are untouched (always 0)."""
    pool = [r for r in rows if r.get("qualifies") or r.get("status") == "deduped_same_signal"]
    taken = set()
    for r in sorted(pool, key=lambda r: -r["blended_ev"]):
        holds = r.get("policy_holds")
        if holds:
            if r["status"] == "deduped_same_signal":
                r["status"], r["reject_reason"] = "policy_hold", ";".join(holds)
            r["card_eligible"] = False
            continue
        k = L._signal(r)
        if k in taken:
            r["qualifies"], r["card_eligible"], r["status"] = False, False, "deduped_same_signal"
            continue
        taken.add(k)
        r["qualifies"], r["card_eligible"], r["status"] = True, True, "on_card"
    return rows


# Derived markets have no points_gap of their own, so a full-game discrepancy
# hold is propagated to them (research-only, conservative; frozen policy unchanged).
DEPENDENTS = {"SPREAD": ("ML", "1H_SPREAD", "1H_ML", "PROP",
                         "ALT_SPREAD", "1H_ALT_SPREAD", "TEAM_TOTAL", "1H_TEAM_TOTAL"),
              "TOTAL": ("1H_TOTAL", "PROP", "ALT_TOTAL", "1H_ALT_TOTAL", "TEAM_TOTAL", "1H_TEAM_TOTAL")}


def apply_dependency_holds(rows):
    held = {}
    for r in rows:
        fam = FAMILY.get(r.get("market"))
        if fam in DEPENDENTS and r.get("policy_holds"):
            held.setdefault(r["game"], set()).add(fam)
    for r in rows:
        if r.get("model_p") is None or r["game"] not in held:
            continue
        fam = FAMILY.get(r["market"], "PROP" if r.get("kind") == "prop" else r["market"])
        add = [f"XMARKET_DEP_HOLD:{src}" for src in sorted(held[r["game"]]) if fam in DEPENDENTS[src]]
        if not add:
            continue
        r["policy_holds"] = list(r.get("policy_holds") or []) + add
        r["card_eligible"] = False
        if r.get("qualifies"):
            r["status"] = "policy_hold"
            r["reject_reason"] = ";".join(r["policy_holds"])
    return rows


# ---------------- 4. run + record ----------------

def _sha(b):
    return hashlib.sha256(b).hexdigest()


def validate_board_clocks(board, asof_utc, abbr=None, allow_undated=False):
    """Enforce supplied clocks. An undated DK row (no captured_at / kickoff / scheduled_start / non-empty
    market_sources) is refused whenever a run cutoff is given, since no started-game check is possible, and
    a strict run (cutoff given, allow_undated False) also refuses a row with only a start or only a capture
    clock; allow_undated=True keeps the legacy undated fixture interface (run(), --allow-undated-board)."""
    def stamp(value):
        t = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if t.tzinfo is None:
            raise ValueError("timezone required on NFL board")
        return t

    now = None
    if "asof_utc" in board:
        now = stamp(asof_utc)
        if stamp(board["asof_utc"]) != now:
            raise ValueError("board and run cutoffs differ")
    events = {}
    ids = set()
    aliases = abbr or board.get("abbr", {})
    for group in ("games", "props", "extra"):
        for row in board.get(group, []):
            if not isinstance(row, dict) or row.get("book") != "DK":
                continue
            # an empty market_sources {} is no clock; strict runs need both a start and a capture clock
            has_start = any(k in row for k in ("scheduled_start", "kickoff"))
            has_capture = "captured_at" in row or bool(row.get("market_sources"))
            if not (has_start or has_capture):
                if "asof_utc" in board:
                    raise ValueError("dated board lacks row timestamps")
                if asof_utc is not None and not allow_undated:
                    raise ValueError("undated NFL board row: no started-game check possible")
                continue
            now = now or stamp(asof_utc)
            for key in ("kickoff", "scheduled_start"):
                if key in row and stamp(row[key]) <= now:
                    raise ValueError("NFL event already started")
            if "captured_at" in row and stamp(row["captured_at"]) > now:
                raise ValueError("NFL capture after cutoff")
            if asof_utc is not None and not allow_undated and not (has_start and has_capture):
                raise ValueError("incomplete NFL board timestamps: a strict run needs a kickoff and a capture time")
            if "asof_utc" in board and ("captured_at" not in row or
                    not any(k in row for k in ("kickoff", "scheduled_start"))):
                raise ValueError("incomplete NFL board timestamps")
            if "asof_utc" in board:
                start = stamp(row.get("kickoff", row.get("scheduled_start")))
                if "scheduled_start" in row and stamp(row["scheduled_start"]) != start:
                    raise ValueError("conflicting NFL event clocks")
                gid = row.get("game_id")
                if group == "games":
                    key = f"{row.get('away')}@{row.get('home')}"
                    if key in events or (gid is not None and gid in ids):
                        raise ValueError("duplicate NFL event")
                    events[key] = (start, gid)
                    if gid is not None:
                        ids.add(gid)
                else:
                    key = row.get("game")
                    if group == "props":
                        if not isinstance(key, (tuple, list)) or len(key) != 2:
                            raise ValueError("invalid NFL prop matchup")
                        key = "@".join(L.team_abbr(t, aliases) or t for t in key)
                        if row.get("under") is not None and not L._american(row["under"]):
                            raise ValueError("invalid NFL paired price")
                    if not isinstance(key, str) or key not in events:
                        raise ValueError("NFL market has no matching event")
                    kickoff, expected_id = events[key]
                    if kickoff != start or (gid is not None and gid != expected_id):
                        raise ValueError("NFL market event mismatch")
            for source in row.get("market_sources", {}).values():
                if not isinstance(source, (tuple, list)) or len(source) != 2 or stamp(source[1]) > now:
                    raise ValueError("invalid NFL market source time")


def run(board, base, adjustments=(), providers=(), abbr=None, config=None, asof_utc=None):
    validate_board_clocks(board, asof_utc, abbr, allow_undated=True)   # library/fixture path; main() is strict
    cfg = dict(DEFAULT_CONFIG, **(config or {}))
    if cfg.get("game_cap_u") is not None:
        raise ValueError("game_cap_u must be None (owner ruling 2026-11-29)")
    forecasts, faudit = build_forecasts(base, adjustments, providers)
    games, bad_games = split_book(board.get("games", []), cfg["book"])
    props, bad_props = split_book(board.get("props", []), cfg["book"])
    rows, summary = L.build_ledger([g for _, g in games], [p for _, p in props], forecasts,
                                   abbr or board.get("abbr", {}), cfg["legacy_note_rounding"])
    native_rows = list(rows)  # preserve the ledger_summary cohort before extensions
    for kind, bad in (("game", bad_games), ("prop", bad_props)):
        for i, x in bad:
            rows.append(dict(game=(f"{x.get('away')}@{x.get('home')}" if kind == "game" and isinstance(x, dict)
                                   else "?"), kind=kind, market="ALL", selection=f"{kind} input #{i}",
                             odds=None, status="rejected_input",
                             reject_reason=f"non_{cfg['book']}_book:{x.get('book') if isinstance(x, dict) else None}",
                             qualifies=False, on_image=False, display_rank=None, model_p=None))
    for r in rows:
        if r.get("kind") == "prop":
            r["forecast_basis"] = PROP_FORECAST_BASIS
    gk = {f"{g['away']}@{g['home']}": g for _, g in games if isinstance(g, dict)}
    extra, bad_extra = split_book(board.get("extra", []), cfg["book"])
    priced = {r["game"] for r in rows if r.get("model_p") is not None and r["market"] in ("Spread", "Total")}
    # Never price quarantined games, but keep their independently identifiable
    # extra offer sides (and no-price placeholders) in the attempted slate.
    held_for_extra = {k: gk[k] for k in faudit["held_games"] if k in gk}
    rows += XM.extra_rows([x for _, x in extra], {k: g for k, g in gk.items() if k in priced},
                          forecasts, adjustment_held_games=held_for_extra)
    for i, x in bad_extra:
        rows.append(dict(game=x.get("game") if isinstance(x, dict) else "?", kind="game", market="ALL",
                         selection=f"extra input #{i}", odds=None, status="rejected_input",
                         reject_reason=f"non_{cfg['book']}_book:{x.get('book') if isinstance(x, dict) else None}",
                         qualifies=False, on_image=False, display_rank=None, model_p=None))
    if cfg["pricing"] == "R2_KEYWEIGHTED":
        reprice_r2(rows, gk, forecasts)
    rank(rows, cfg["card_model_weight"])
    apply_policy(rows, gk, forecasts, faudit["base"], cfg["pricing"] == "R2_KEYWEIGHTED")
    if cfg["pricing"] == "R2_KEYWEIGHTED":
        # The native display and summary were ranked on legacy values. Recount
        # the same native cohort after final pricing, policy and dedup.
        from collections import Counter
        for r in native_rows:
            r["on_image"], r["display_rank"] = False, None
        per_game, rank_index = {}, 0
        for r in sorted((r for r in native_rows if r.get("card_eligible")),
                        key=lambda r: -r["raw_ev"]):
            if rank_index >= L.IMAGE_TOP_N:
                break
            if r["kind"] == "prop":
                if per_game.get(r["game"], 0) >= L.IMAGE_MAX_PROPS_PER_GAME:
                    continue
                per_game[r["game"]] = per_game.get(r["game"], 0) + 1
            rank_index += 1
            r["on_image"], r["display_rank"] = True, rank_index
        summary.update(status_counts=dict(Counter(r["status"] for r in native_rows)),
                       qualifies=sum(bool(r.get("qualifies")) for r in native_rows),
                       card_eligible=sum(bool(r.get("card_eligible")) for r in native_rows),
                       on_image=sum(bool(r.get("on_image")) for r in native_rows))
    # validated card: market-first EV > 0, no policy hold (usually empty at weight 0)
    card = sorted([r for r in rows if r.get("model_p") is not None and r.get("card_ev", -1) > 0
                   and not r.get("policy_holds") and r.get("status") != "filtered_contradicts_projection"],
                  key=lambda r: -r["card_ev"])
    for n, r in enumerate(card, 1):
        r["card_rank"] = n
    # second opinion: model-only EV between 2% and 25%, no policy hold, labelled unvalidated
    leans = sorted([r for r in rows if r.get("model_p") is not None and r.get("status") != "filtered_contradicts_projection"
                    and 0.02 <= r.get("raw_ev", -1) <= 0.25 and not r.get("policy_holds")],
                   key=lambda r: -r["raw_ev"])
    for n, r in enumerate(leans, 1):
        r["second_opinion_rank"] = n
        r["second_opinion_label"] = PROP_LEAN_LABEL if r.get("kind") == "prop" else "MODEL_ONLY_UNVALIDATED"
    exp_card, exp_held = experimental_card(rows, gk, cfg["experimental_card_weight"])
    return {"rows": rows, "card": card, "second_opinion": leans,
            "experimental_card": exp_card, "experimental_withheld": exp_held, "forecast_audit": faudit, "ledger_summary": summary,
            "config": cfg, "asof_utc": asof_utc,
            "clusters": P.cluster_labels([r for r in rows if r.get("card_eligible")])}


def code_hashes():
    out = {}
    import nfl_game_model as G
    for name, mod in (("runit_nfl.py", sys.modules[__name__]), ("runit_ledger.py", L), ("v22_configs.py", P),
                      ("nfl_game_model.py", G), ("extra_markets.py", XM)):
        out[name] = _sha(Path(mod.__file__).read_bytes())
    return out


def pricing_dependency_hashes():
    """Verify the loaded pricing JSON bytes and local price-scope file pin.

    This versioned census supplements (does not redefine) code_sha256.
    Hashes do not authenticate providers or prove point-in-time provenance.
    """
    expected = {
        "game_model_r2/dist.json": _R2_DIST_SHA256,
        "team_totals/ttk_1h_weights.json": XM.TTK_1H_SHA256,
        "owner_price_scope.py": _OWNER_SCOPE_SHA256,
    }
    paths = {
        "game_model_r2/dist.json": _R2_DIST_FILE,
        "team_totals/ttk_1h_weights.json": XM.TTK_1H_FILE,
        "owner_price_scope.py": _OWNER_SCOPE_FILE,
    }
    if XM.R2_DIST_SHA256 != _R2_DIST_SHA256:
        raise ValueError("NFL_PRICING_DEPENDENCY_DRIFT:game_model_r2/dist.json")
    for name, path in paths.items():
        try:
            observed = _sha(path.read_bytes())
        except OSError:
            raise ValueError(f"NFL_PRICING_DEPENDENCY_DRIFT:{name}") from None
        if observed != expected[name]:
            raise ValueError(f"NFL_PRICING_DEPENDENCY_DRIFT:{name}")
    return expected


def write_outputs(out_dir, result, input_files):
    out = Path(out_dir)
    manifest = {
        "runner_version": RUNNER_VERSION, "status": "PAPER / 0u / NON_COUNTED",
        "run_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "asof_utc": result["asof_utc"], "config": result["config"], "code_sha256": code_hashes(),
        "pricing_dependencies_schema": "nfl_pricing_dependency_bytes_v1",
        "pricing_dependencies_sha256": pricing_dependency_hashes(),
        "inputs_sha256": {k: _sha(Path(v).read_bytes()) for k, v in input_files.items() if v},
        "forecast_audit": result["forecast_audit"], "ledger_summary": result["ledger_summary"],
        "card_count": len(result["card"]), "second_opinion_count": len(result["second_opinion"]),
        "experimental_card_count": len(result["experimental_card"]),
        "ledger_rows": len(result["rows"]),
        "independence": {"forecast": "UNVERIFIED_SOURCE_PROVENANCE",
                         "forecast_reason": "this runner does not authenticate forecast inputs or their publication vintage",
                         "props": PROP_FORECAST_BASIS + " (DK-implied mean x game-total ratio; not independent)",
                         "nfl_ranking_policy": P.NFL_V22["label"]},
    }
    out.mkdir(parents=True, exist_ok=False)  # create-only, after dependency checks
    with open(out / "ledger.jsonl", "x") as f:
        for r in result["rows"]:
            f.write(json.dumps(r, sort_keys=True, default=str) + "\n")
    with open(out / "experimental_card.json", "x") as f:   # carries DK prices: private output dir only
        json.dump({"label": EXPERIMENTAL_LABEL, "status": "PAPER / 0u / NON_COUNTED",
                   "weight": result["config"]["experimental_card_weight"], "plays": result["experimental_card"],
                   "withheld": [dict(row=x, reason=w) for x, w in result["experimental_withheld"]]},
                  f, indent=1, sort_keys=True, default=str)
    # The completion receipt binds the actual unrounded probability ledger and
    # card bytes. Publish the manifest only after both outputs are closed.
    manifest["outputs_sha256"] = {
        name: _sha((out / name).read_bytes())
        for name in ("ledger.jsonl", "experimental_card.json")
    }
    pending_manifest = out / ".manifest.pending"
    with open(pending_manifest, "x", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, sort_keys=True, default=str)
        f.flush()
        os.fsync(f.fileno())
    os.replace(pending_manifest, out / "manifest.json")
    return manifest


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--board", required=True, help="JSON {games:[...], props:[...], abbr:{...}} with book per row")
    ap.add_argument("--projections", help="JSON {'AWAY@HOME': {away_pts, home_pts, source}}")
    ap.add_argument("--history", help="nflverse games.csv: build R2 projections instead of --projections")
    ap.add_argument("--adjustments", help="JSON list of adjustments (QB/injury feed output)")
    ap.add_argument("--config", help="JSON config overrides")
    ap.add_argument("--weather", help="JSON {'AWAY@HOME': Open-Meteo pregame receipt} (sportsedge/data/open_meteo_pit.py)")
    ap.add_argument("--asof-utc", required=True)
    ap.add_argument("--out", required=True, help="new directory (must not exist)")
    ap.add_argument("--allow-undated-board", action="store_true",
                    help="legacy synthetic fixtures only: accept DK rows without capture/kickoff times")
    a = ap.parse_args(argv)
    load = lambda p: json.loads(Path(p).read_text()) if p else None
    board = load(a.board)
    validate_board_clocks(board, a.asof_utc, allow_undated=a.allow_undated_board)
    wx_notes = []
    if a.weather:
        board["games"], wx_notes = apply_weather_reports(board.get("games", []), load(a.weather), a.asof_utc)
    if a.history:
        base, notes = r2_base_projections(a.history, board.get("games", []), a.asof_utc)
        notes = wx_notes + notes
    elif a.projections:
        base, notes = load(a.projections), []
        if a.weather:
            notes.append("weather receipts ignored: --projections supplies fixed points (use --history to apply)")
    else:
        ap.error("--projections or --history required")
    res = run(board, base, load(a.adjustments) or [], config=load(a.config), asof_utc=a.asof_utc)
    res["forecast_audit"]["notes"].extend(notes)
    res["forecast_audit"]["input_coverage"] = {
        "projection_mode": "history" if a.history else "fixed",
        "weather_file_supplied": bool(a.weather),
        "weather_receipts_applied": sum(" from Open-Meteo receipt captured " in n for n in wx_notes) if a.history else 0,
        "weather_receipts_refused": sum("weather not used (" in n for n in wx_notes),
        "adjustments_file_supplied": bool(a.adjustments),
        "games_with_defaults": sum(": defaulted " in n for n in notes),
    }
    m = write_outputs(a.out, res, {"board": a.board, "projections": a.projections, "history": a.history,
                                   "weather": a.weather,
                                   "adjustments": a.adjustments, "config": a.config})
    print(json.dumps({"ledger_rows": m["ledger_rows"], "card_count": m["card_count"],
                      "second_opinion_count": m["second_opinion_count"],
                      "status": m["status"]}, indent=2))


if __name__ == "__main__":
    main()
