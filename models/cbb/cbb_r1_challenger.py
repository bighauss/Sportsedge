"""CBB-R1a challenger (research/cbb_r1/PREREG_CBB_R1.md). PAPER / 0u. Never the card of record.

Reprices the team-total rows the frozen path already admitted with team SD = sd_total * 0.60
(Dec 12 dispersion audit: realized 0.597 vs DK lines, 0.584 vs Torvik; frozen uses 1/sqrt(2)).
Same rows, same projected means, same push rule: only the team-total SD differs.
"""
import cbbd_native_score_model as NM

TEAM_TOTAL_SD_FACTOR = 0.60
LABEL = "CHALLENGER_CBB_R1A_PAPER_0U_NOT_CARD"
KINDS = ("team_total_home", "team_total_away")


def reprice(card, ladders, cfg):
    proj = {r["game_id"]: r["projection"] for r in card["rows"] if r.get("status") == "PROJECTED"}
    out = []
    for r in ladders:
        p = proj.get(r["game_id"])
        if r["kind"] not in KINDS or p is None:
            continue
        mu = p["home_points"] if r["kind"] == "team_total_home" else p["away_points"]
        fa, _, fb = NM._line_probs(mu, cfg["sd_total"] * cfg["team_total_sd_factor"], r["line"])
        a, push, b = NM._line_probs(mu, cfg["sd_total"] * TEAM_TOTAL_SD_FACTOR, r["line"])
        pa, pb = r["price"]
        out.append({"game_id": r["game_id"], "kind": r["kind"], "line": r["line"], "sides": tuple(r["sides"]),
                    "price": (pa, pb), "captured_utc": r.get("captured_utc"), "market_novig": tuple(r["market_novig"]),
                    "push": push, "frozen_prob": (fa, fb), "r1_prob": (a, b),
                    "r1_ev": (NM.ev_per_unit(a, push, pa), NM.ev_per_unit(b, push, pb)),
                    "label": LABEL, "approved_stake_u": 0})
    return out
