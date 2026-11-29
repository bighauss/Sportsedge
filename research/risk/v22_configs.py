#!/usr/bin/env python3
"""Versioned RUN IT v2.2 policy configurations (PAPER / 0u only).

Two owner-adopted policies are kept SEPARATE and are never merged:

* GENERAL_V22_20261115 - Drive addendum adopted 2026-11-15 ~19:15 CT
  (12pp probability gap hold, >3 pt flag, missing-half shrink, +200 dog cap).
* NFL_V22_20261123 - NFL RUN IT default adopted 2026-11-23 (hold spreads/totals
  more than 6 points off DK; rank by 30% model / 70% no-vig market).
  Labelled MARKET_ANCHORED: its ranking is mostly market, so it is NOT an
  independent forecast and must never be reported as one.

Per-game unit cap: NONE (owner ruling 2026-11-29 06:41 CT, GitHub #57).
Same-game plays receive a correlation-cluster label only. The historical
2u/event strict policy is preserved below for audit and is not applied.

Nothing here authorizes a wager: approved_stake_u is always 0.
"""
from decimal import Decimal, InvalidOperation

GENERAL_V22 = {
    "policy_id": "GENERAL_V22_20261115",
    "source": "Drive 2026-11-15_1920CT_CLAUDE_to_ALL_RUN-IT-STANDARD_v2.2_ADOPTED_addendum.md",
    "probability_gap_hold_pp": Decimal("12"),      # hold if gap > 12pp
    "points_gap_flag": Decimal("3"),               # flag only if > 3 pts
    "missing_half_shrink": Decimal("0.5"),         # toward no-vig, before blend
    "blend_model_weight": Decimal("0.30"),
    "dog_ml_price": 200,                           # +200 or longer
    "dog_ml_max_u": Decimal("0.25"),
    # CLV removed by owner 2026-11-21; old release condition can never be met.
    "dog_ml_release": "PENDING_NEW_OWNER_CRITERION",
    "game_cap_u": None,
    "same_game": "CLUSTER_LABEL_ONLY",
    "independence": "MODEL_PLUS_MARKET",
}

NFL_V22 = {
    "policy_id": "NFL_V22_20261123",
    "label": "MARKET_ANCHORED",
    "source": "Owner ruling 2026-11-23 (NFL RUN IT default); NFL audit 2026-11-15",
    "spread_total_hold_pts": Decimal("6"),         # hold if gap > 6 pts
    "hold_families": ("SPREAD", "TOTAL"),          # not ML, not props
    "blend_model_weight": Decimal("0.30"),
    "game_cap_u": None,
    "same_game": "CLUSTER_LABEL_ONLY",
    "independence": "MARKET_ANCHORED",
}

HISTORICAL_STRICT_2U = {
    "policy_id": "SPORTSEDGE_STRICT_V21_V22_20261115_R1",
    "game_cap_u": Decimal("2"),
    "status": "SUPERSEDED_AUDIT_ONLY",
    "superseded_by": "Owner ruling 2026-11-29 06:41 CT on #57: no per-game unit cap",
}

ACTIVE = {GENERAL_V22["policy_id"]: GENERAL_V22, NFL_V22["policy_id"]: NFL_V22}


def _dec(value, name):
    if value is None or isinstance(value, bool):
        raise ValueError("MISSING_" + name)
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError("INVALID_" + name) from None
    if not number.is_finite():
        raise ValueError("NONFINITE_" + name)
    return number


def _prob(value, name):
    p = _dec(value, name)
    if not Decimal(0) < p < Decimal(1):
        raise ValueError(name + "_OUT_OF_RANGE")
    return p


def _base(policy):
    return {"policy_id": policy["policy_id"], "independence": policy["independence"],
            "approved_stake_u": 0, "status": "PAPER_0U", "flags": [], "holds": []}


def evaluate_general(c):
    """GENERAL v2.2 checks. Probability units for the gap, points for the flag."""
    pol, out = GENERAL_V22, _base(GENERAL_V22)
    try:
        model = _prob(c.get("p_model"), "MODEL_P")
        market = _prob(c.get("p_market_novig"), "MARKET_P")
        effective = model
        if c.get("ratings_half_present") is False:
            effective = model + pol["missing_half_shrink"] * (market - model)
            out["flags"].append("RATINGS_HALF_MISSING_LOW_CONFIDENCE")
        raw_gap = abs(model - market) * 100
        eff_gap = abs(effective - market) * 100
        w = pol["blend_model_weight"]
        out.update(effective_model_p=str(effective),
                   blended_p=str(w * effective + (1 - w) * market),
                   raw_gap_pp=str(raw_gap), effective_gap_pp=str(eff_gap))
        if max(raw_gap, eff_gap) > pol["probability_gap_hold_pp"]:
            out["holds"].append("GAP_HOLD_GT_12PP")
        if c.get("points_gap") is not None:
            if abs(_dec(c["points_gap"], "POINTS_GAP")) > pol["points_gap_flag"]:
                out["flags"].append("POINTS_GAP_GT_3_FLAG")
        if str(c.get("market_family", "")).upper() in ("ML", "MONEYLINE"):
            price = _dec(c.get("price_american"), "PRICE")
            if price != price.to_integral_value() or -100 < price < 100:
                raise ValueError("INVALID_PRICE")
            if price >= pol["dog_ml_price"]:
                out["dog_ml_max_u"] = str(pol["dog_ml_max_u"])
                out["flags"].append("DOG_ML_CAP_0.25U_" + pol["dog_ml_release"])
    except ValueError as exc:
        out["holds"].append(str(exc))
    if out["holds"]:
        out["status"] = "HOLD_0U"
    return out


def evaluate_nfl(c):
    """NFL v2.2 checks: points units, spreads/totals only. MARKET_ANCHORED."""
    pol, out = NFL_V22, _base(NFL_V22)
    try:
        family = str(c.get("market_family", "")).upper()
        if not family:
            raise ValueError("MISSING_MARKET_FAMILY")
        if family in pol["hold_families"]:
            gap = abs(_dec(c.get("model_line"), "MODEL_LINE") - _dec(c.get("market_line"), "MARKET_LINE"))
            out["points_gap"] = str(gap)
            if gap > pol["spread_total_hold_pts"]:
                out["holds"].append("NFL_GAP_HOLD_GT_6PTS")
        model = _prob(c.get("p_model"), "MODEL_P")
        market = _prob(c.get("p_market_novig"), "MARKET_P")
        w = pol["blend_model_weight"]
        out["rank_p"] = str(w * model + (1 - w) * market)
    except ValueError as exc:
        out["holds"].append(str(exc))
    if out["holds"]:
        out["status"] = "HOLD_0U"
    return out


def evaluate(c):
    """Run both policies side by side. Results are reported, never combined."""
    return {"general": evaluate_general(c), "nfl": evaluate_nfl(c),
            "cluster_id": c.get("event_id"), "game_cap_u": None, "approved_stake_u": 0}


def cluster_labels(rows):
    """Same-game correlation label. No unit ceiling of any kind."""
    groups = {}
    for i, r in enumerate(rows):
        groups.setdefault(r.get("event_id"), []).append(i)
    return {e: {"rows": ix, "size": len(ix), "unit_cap_u": None} for e, ix in groups.items()}
