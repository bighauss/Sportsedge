"""Versioned strict neutral-site entry point for the pinned CFB model (issue #432).

sportsedge_cfb_model.py is NOT modified (git blob a07f4cd429e344e8ee0d131bdfa8e1ef7a91da20).
Its run_game() uses bool(game.get("neutralSite")): missing/null become False (home field
applied) and any non-empty string, including "false", becomes True (home field removed).
This module validates the flag first, then delegates to the unchanged model, so
coefficients, weights and pricing are identical for every admitted game.

Venue HFA safeguard: the pinned model computes float(ven.get("hfa") or HFA_DEFAULT), so an
explicit 0 silently becomes 2.5. For NON-neutral games this module therefore withholds
an explicit zero, and any malformed, negative or nonfinite venue hfa, with a named reason.
A missing key or None means 'no venue hfa configured' and the documented default applies.
Neutral games skip the venue hfa check because the pinned model sets hfa to 0.0 for them.
A versioned challenger that preserves legitimate zero-HFA venues is a separate follow-up.

Identity transition: pinned model blob unchanged; new entry point STRICT_VERSION.
v2 (#57 P0 independent projections): props are priced by price_props_market_blind, whose
mean is the model projection only (the pinned price_props blends 30% DK-implied mean).
Game-line pricing is unchanged.
PAPER / 0u / NON_COUNTED. Not a validation claim.
"""
import csv
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sportsedge_cfb_model as M

STRICT_VERSION = "cfb-neutral-strict-v2-props-market-blind"

# #671 HOLD (fail closed): raw project_prop means were found 8-17% low (Grok, #57) and
# no train-period location calibration exists yet, so the strict card prices NO props.
# price_props_market_blind stays available for research; flip only with a calibration.
PROPS_ENABLED = False
PROPS_WITHHELD_REASON = "PROPS_NO_MODEL:uncalibrated_project_prop_means"
BASE_MODEL_BLOB_SHA = "a07f4cd429e344e8ee0d131bdfa8e1ef7a91da20"
WITHHOLD_REASON = "CFBD neutralSite missing or not boolean"
HFA_ZERO_REASON = "VENUE_HFA_ZERO_UNSUPPORTED_BY_PINNED_MODEL"
HFA_INVALID_REASON = "VENUE_HFA_INVALID"
WEEK_REASON = "CFBD_WEEK_MISSING_OR_INVALID"
INJURY_STATUS_REASON = "CFB_INJURY_STATUS_MISSING"


class NeutralSiteError(ValueError):
    pass


class VenueHfaError(ValueError):
    pass


class WeekError(ValueError):
    pass


class InjuryStatusError(ValueError):
    pass


def require_neutral_flag(game):
    v = game.get("neutralSite") if isinstance(game, dict) else None
    if not isinstance(v, bool):
        gid = game.get("id") if isinstance(game, dict) else None
        raise NeutralSiteError(f"{WITHHOLD_REASON} (game {gid!r}: {v!r})")
    return v


def check_venue_hfa(game, ctx, neutral):
    """Only for non-neutral games. Missing key or None -> pinned default applies (allowed)."""
    if neutral:
        return
    ven = (ctx.get("venues") or {}).get(game.get("venue"))
    if not isinstance(ven, dict) or "hfa" not in ven or ven["hfa"] is None:
        return
    v = ven["hfa"]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
        raise VenueHfaError(f"{HFA_INVALID_REASON} (game {game.get('id')!r}: {v!r})")
    if v == 0:
        raise VenueHfaError(f"{HFA_ZERO_REASON} (game {game.get('id')!r})")


def require_week(game):
    """Fail closed on missing/invalid week (issue #334); pinned model defaults missing week to 10."""
    w = game.get("week") if isinstance(game, dict) else None
    if isinstance(w, bool) or type(w) is not int or not (1 <= w <= 25):
        gid = game.get("id") if isinstance(game, dict) else None
        raise WeekError(f"{WEEK_REASON} (game {gid!r}: {w!r})")
    return w


def check_injury_statuses(game, ctx):
    """Fail closed on missing/blank injury status for either team (issue #334); pinned model defaults missing status to OUT."""
    teams = {game.get("homeTeam"), game.get("awayTeam")}
    for i in (ctx.get("injuries") or []):
        if not isinstance(i, dict) or i.get("team") not in teams:
            continue
        s = i.get("status")
        if not isinstance(s, str) or not s.strip():
            raise InjuryStatusError(
                f"{INJURY_STATUS_REASON} (game {game.get('id')!r}, team {i.get('team')!r}, player {i.get('player')!r}: {s!r})"
            )


def run_game_strict(game, ctx):
    neutral = require_neutral_flag(game)
    week = require_week(game)
    check_venue_hfa(game, ctx, neutral)
    check_injury_statuses(game, ctx)
    admitted = dict(game)
    admitted["neutralSite"] = neutral
    admitted["week"] = week
    proj = M.run_game(admitted, ctx)
    if neutral and proj["hfa"] != 0.0:
        raise AssertionError("neutral game produced nonzero home-field advantage")
    proj["model_path"] = STRICT_VERSION
    return proj


def run_card_strict(inputs, out_dir="."):
    """Same flow as the pinned run_card, but every game passes run_game_strict.
    Returns (card_rows, projections, withheld). Withheld games are written to cfb_withheld.csv."""
    if isinstance(inputs, str):
        base = os.path.dirname(os.path.abspath(inputs))
        with open(inputs) as f:
            inputs = json.load(f)
        inputs = {k: (os.path.join(base, v) if isinstance(v, str) and not os.path.isabs(v) else v)
                  for k, v in inputs.items()}
    ctx = M.build_ctx(inputs)
    lines = {}
    for r in M.load(inputs.get("lines")) + M.load(inputs.get("lines_extra")):
        L = M.normalize_line(r)
        lines[(L["homeTeam"], L["awayTeam"])] = L
    props = M.load(inputs.get("props"))
    rows, projs, withheld = [], [], []
    for game in M.load(inputs.get("games")):
        try:
            pj = run_game_strict(game, ctx)
        except (NeutralSiteError, VenueHfaError, WeekError, InjuryStatusError) as e:
            withheld.append((game.get("id"), str(e)))
            continue
        projs.append(pj)
        L = lines.get((pj["home"], pj["away"]))
        if L:
            rows += M.price_game(pj, L)
        game_props = [p for p in props if p.get("gameId") == pj["game"]["id"]]
        if game_props and not PROPS_ENABLED:
            withheld.append((pj["game"]["id"], PROPS_WITHHELD_REASON))
        elif game_props:
            rows += price_props_market_blind(pj, ctx, props)
    card = M.finalize(rows)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "cfb_card.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=M.CARD_COLS, extrasaction="ignore")
        w.writeheader()
        for r in card:
            w.writerow({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()})
    with open(os.path.join(out_dir, "cfb_card.md"), "w") as f:
        f.write(M.render_md(card, projs, ctx))
    with open(os.path.join(out_dir, "cfb_withheld.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["gameId", "reason"])
        w.writerows(withheld)
    return card, projs, withheld


def price_props_market_blind(proj, ctx, prop_rows):
    """P0 independent projections (#57). Same as the pinned M.price_props EXCEPT the
    forecast mean is the model's own projection; the pinned pricer blends 30% of the
    DK no-vig implied mean into it (PROP_MODEL_W). The market mean is kept only as a
    comparison diagnostic in 'why'; p_market is still recorded for EV/comparison."""
    rows = []
    usage = {(u["player"], u["market"]): u for u in ctx["usage"]}
    for p in prop_rows:
        if p.get("gameId") != proj["game"]["id"]: continue
        u = usage.get((p["player"], p["market"]))
        if not u: continue
        mm, why = M.project_prop(u, proj, ctx)
        sd_f = M.PROP_SD_FRAC.get(p["market"], 0.45)
        no, nu = M.novig(p["overOdds"], p["underOdds"])
        sd_line = max(1.0, sd_f * float(p["line"]))
        mkt_mean = float(p["line"]) + sd_line * M.N.inv_cdf(min(max(no, 1e-4), 1 - 1e-4))
        mean = mm
        po = M.pgt(mean, float(p["line"]), max(1.0, sd_f * mean))
        M.bet(rows, proj, f"Prop {p['market']}", f"{p['player']} Over {p['line']}", p["line"], p["overOdds"],
              po, no, "over", f"{proj['game']['id']}|PTS|UP", mean)
        M.bet(rows, proj, f"Prop {p['market']}", f"{p['player']} Under {p['line']}", p["line"], p["underOdds"],
              1 - po, nu, "under", f"{proj['game']['id']}|PTS|DOWN", mean)
        rows[-1]["why"] = rows[-2]["why"] = (f"{u['team']}: {why}; model {mm:.1f} (market-blind mean) / "
                                             f"mkt-implied {mkt_mean:.1f} diagnostic only")
    return rows


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: python cfb_neutral_strict.py inputs.json [out_dir]")
        sys.exit(1)
    c, p, w = run_card_strict(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else ".")
    print(f"{len(p)} games projected, {len(w)} withheld, {len(c)} card rows ({STRICT_VERSION})")
