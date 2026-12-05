"""Candidate enrollment feed for #669 (CBB FG team-total Overs). PAPER / 0u / NON_COUNTED.

Support only: #669 belongs to another lane and stays BLOCKED_PRE_ENROLLMENT until its own receipt is complete.
This writes, from one captured DK close + a pre-tip Torvik snapshot, every FG TEAM_TOTAL Over row that the
operative raw path (consumer r1 -> frozen v5) would price at +EV, with every field #669 requires recorded
before the final is known. It does NOT certify selection-policy identity with the original card path.
Role comes from the closing FG spread on the same capture; rows whose spread is quarantined (perspective check
failed), missing, or pick'em are logged with a reason, never assigned a role.
"""
import argparse, csv, hashlib, json, math, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "engine", ROOT / "research" / "torvik_pace_forward", ROOT):
    sys.path.insert(0, str(p))
from sportsedge_v5 import devig_power, implied, payout  # noqa: E402 (frozen, read-only)
from sportsedge.odds import dk_capture as C  # noqa: E402

PLATT_A, PLATT_B = -0.0066, 0.4914  # frozen Dec 3 (#669 text); reported sidecar only, never used to select
RECEIPT = ROOT / "research" / "edge" / "tt669_freeze_receipt.json"
# Every field must be non-null in the freeze receipt before any row can be enrolled (#669 prereg, #57 c7431407003).
RECEIPT_REQUIRED = ("platt_a", "platt_b", "platt_source_comment", "platt_fit_train_window", "platt_fit_test_window",
                    "platt_fit_dataset_sha256", "platt_fit_row_mapping_sha256", "designated_close_feed",
                    "designated_close_operator_receipt")


def enrollment_gate(receipt=RECEIPT):
    """BLOCKED_PRE_ENROLLMENT unless the freeze receipt names every required field and its Platt constants equal
    the frozen ones. Historical rows never count, whatever the receipt says."""
    r = json.loads(Path(receipt).read_text()) if Path(receipt).exists() else {}
    missing = [k for k in RECEIPT_REQUIRED if r.get(k) in (None, "", [])]
    if (r.get("platt_a"), r.get("platt_b")) != (PLATT_A, PLATT_B):
        missing.append("platt_constants_match_frozen")
    return dict(state="RECEIPT_COMPLETE" if not missing else "BLOCKED_PRE_ENROLLMENT", missing=sorted(set(missing)))


def platt(p):
    p = min(max(p, 1e-9), 1 - 1e-9)
    return 1 / (1 + math.exp(-(PLATT_A + PLATT_B * math.log(p / (1 - p)))))


def _utc(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def feed(capture, torvik_csv, espn_json=None, receipt=RECEIPT):
    import forward as F
    import operative as O
    rows, bad, cap_sha = C.normalize(capture)
    teams = F.load_torvik(torvik_csv)
    lg = O.league_off(teams)
    neutral, tip = {}, {}
    if espn_json:
        for g in F.espn_games(espn_json):
            for h in g["hn"]:
                for a in g["an"]:
                    neutral[(h, a)] = g["neutral"]
                    tip[(h, a)] = g["tip"]
    games = {}
    for r in rows:
        games.setdefault(r["game"], []).append(r)
    made = datetime.now(timezone.utc).isoformat()
    enrolled, census = [], []
    for game, gr in games.items():
        tts = [r for r in gr if r["family"] == "TEAM_TOTAL" and not r["player"]]
        if not tts:
            continue
        spread = next((r for r in gr if r["family"] == "SPREAD" and not r["player"]), None)
        base = dict(game=game, capture=Path(capture).name, capture_sha256=cap_sha)
        h, a = teams.get(F.norm(gr[0]["home"])), teams.get(F.norm(gr[0]["away"]))
        for r in tts:
            rec = dict(base, team=r["team"], line=r["line"], over_price=r["over"], under_price=r["under"],
                       capture_time_ct=r["capture_time_ct"])
            why = None
            if r["excluded_at_card_time"]:
                why = "OWNER_PRICING_EXCLUSION"
            elif not C.two_sided(r) or r["line"] is None:
                why = "NOT_TWO_SIDED"
            elif h is None or a is None:
                why = "TEAM_NOT_IN_TORVIK"
            elif spread is None or not spread["usable"] or spread["line"] is None:
                why = "ROLE_UNVERIFIED_SPREAD_" + ("MISSING" if spread is None else spread["perspective"])
            elif spread["line"] == 0:
                why = "PICKEM_NO_ROLE"
            t = F.norm(r["team"])
            side = "home" if t == F.norm(r["home"]) else "away" if t == F.norm(r["away"]) else None
            if why is None and side is None:
                why = "TEAM_UNMATCHED"
            t_tip = tip.get((F.norm(r["home"]), F.norm(r["away"])))
            if why is None and t_tip is None:
                why = "TIP_TIME_UNKNOWN"                     # pregame status cannot be shown: never enrolled
            elif why is None and _utc(t_tip) <= _utc(made):
                why = "TIPPED_BEFORE_PREDICTION"             # no backfill after tip
            if why:
                census.append(dict(rec, status="NOT_ENROLLED", reason=why)); continue
            hp, ap = O.project(h, a, lg, neutral.get((F.norm(r["home"]), F.norm(r["away"])), False))
            p = O.prob(h["team"], a["team"], hp, ap, "TEAM_TOTAL", r["line"], side)
            ev = p * payout(r["over"]) - (1 - p)
            home_fav = spread["line"] < 0  # capture spread line is the home spread
            role = ("away_" if side == "away" else "home_") + ("underdog" if (side == "home") != home_fav else "favourite")
            pm, _ = devig_power(implied(r["over"]), implied(r["under"]))
            proj = hp if side == "home" else ap
            rec.update(side=side, role=role, closing_home_spread=spread["line"], p_raw=round(p, 5),
                       p_platt_sidecar=round(platt(p), 5), p_market_novig=round(pm, 5), ev_raw=round(ev, 5),
                       team_projection=round(proj, 3), gap=round(proj - r["line"], 3), game_total_proj=round(hp + ap, 3),
                       neutral_from_espn=bool(espn_json), predicted_utc=made, tip_utc=t_tip)
            if ev > 0:
                enrolled.append(dict(rec, status="CANDIDATE_OVER_SELECTION", h1_cell=(role == "away_underdog")))
            else:
                census.append(dict(rec, status="NOT_SELECTED_RAW_EV_LE_0", reason="raw EV <= 0"))
    gate = enrollment_gate(receipt)
    return dict(status="SUPPORT_FEED_FOR_669_PAPER_0U_NOT_ENROLLMENT", note=__doc__.splitlines()[0],
                enrollment=gate, counted_rows=0, selection_identity_certified=False, torvik_sha256=hashlib.sha256(Path(torvik_csv).read_bytes()).hexdigest(),
                capture_sha256=cap_sha, unparseable=bad, candidates=enrolled, census=census)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("capture"); ap.add_argument("--torvik", required=True); ap.add_argument("--espn")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    r = feed(a.capture, a.torvik, a.espn)
    Path(a.out).write_text(json.dumps(r, indent=1) + "\n")
    print(json.dumps(dict(candidates=len(r["candidates"]), h1_cell=sum(c["h1_cell"] for c in r["candidates"]),
                          census=len(r["census"]))))
