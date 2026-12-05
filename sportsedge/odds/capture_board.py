"""Capture file -> priced board, no manual steps. PAPER / 0u / NON_COUNTED; nothing here is a play.

  python -m sportsedge.odds.capture_board --sport cbb CAPTURE.csv --torvik SNAPSHOT.csv [--espn SLATE.json] --out DIR
  python -m sportsedge.odds.capture_board --sport nfl CAPTURE.csv --out DIR

Every captured row lands on the board with exactly one status:
  PRICED       independent model probability (operative consumer r1 -> frozen v5 on a pre-tip Torvik snapshot)
  ANCHOR_ONLY  two-sided market, no-vig probability only; `reason` names the missing model input
  NO_PRICE     one side missing (cannot de-vig)
  QUARANTINED  adapter perspective check failed (e.g. Dec 2 CBB close spread/ML/1H)
  EXCLUDED     owner pricing exclusion (captured, never carded)
Market baseline is always reported beside the model; card ranks PRICED rows by model EV for review only.
"""
import argparse, csv, hashlib, json, sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "engine", ROOT / "research" / "torvik_pace_forward", ROOT):
    sys.path.insert(0, str(p))
from sportsedge_v5 import devig_power, implied, payout  # noqa: E402 (frozen, read-only)
from sportsedge.odds import dk_capture as C  # noqa: E402

NO_MODEL_REASON = {
    "cbb": {"*": "frozen v5 has no path for this family",
            "PLAYER": "CBB props held by owner; needs point-in-time minutes source (Stream 2 spec)"},
    "cfb": {"*": "no frozen CFB pricing model takes captures; CFBD SP+ needs owner CFBD key; Elo-center research only",
            "PLAYER": "no CFB player projection engine (Stream 2)"},
    "nfl": {"*": "NFL projection layer is research-only and lost to market (#57 c7396540503)",
            "PLAYER": "no NFL player projection engine; prop market baseline from captured closes is the first step"},
    "pga": {"*": "tournament_sim_v2 needs PREGAME_VERIFIED SG inputs; no free point-in-time SG source"},
    "mlb": {"*": "no MLB captures until March 2027"},
}


def _reason(sport, family):
    table = NO_MODEL_REASON.get(sport, {})
    if family.startswith("PLAYER"):
        return table.get("PLAYER", table.get("*", "no model path"))
    return table.get(family, table.get("*", "no model path"))


def cbb_model(torvik_csv, espn_json=None):
    """Operative chain: Torvik snapshot -> consumer r1 projection -> frozen v5 simulation."""
    import forward as F
    import operative as O
    teams = F.load_torvik(torvik_csv)
    lg_off = O.league_off(teams)
    neutral = {}
    if espn_json:
        for g in F.espn_games(espn_json):
            for h in g["hn"]:
                for a in g["an"]:
                    neutral[(h, a)] = g["neutral"]

    def price(r):
        if r["player"]:
            return None, _reason("cbb", "PLAYER")
        hk, ak = F.norm(r["home"]), F.norm(r["away"])
        h, a = teams.get(hk), teams.get(ak)
        if h is None or a is None:
            return None, "TEAM_NOT_IN_TORVIK"
        try:
            hp, ap = O.project(h, a, lg_off, neutral.get((hk, ak), False))
        except ValueError as e:
            return None, str(e)
        side = None
        if r["team"]:
            t = F.norm(r["team"])
            side = "home" if t == hk else "away" if t == ak else None
        p = O.prob(h["team"], a["team"], hp, ap, r["family"], r["line"], side)
        if p is None:
            return None, "TEAM_TOTAL_TEAM_UNMATCHED" if r["family"].endswith("TEAM_TOTAL") else _reason("cbb", r["family"])
        return p, None

    return price, ("consumer r1 -> v5; neutral from ESPN" if espn_json
                   else "consumer r1 -> v5; NEUTRAL_UNKNOWN_ASSUMED_HOME_COURT")


def board(capture, sport, model=None):
    rows, bad, sha = C.normalize(capture)
    out = []
    for r in rows:
        b = dict(game=r["game"], family=r["family"], label=r["label"], player=r["player"], team=r["team"],
                 line=r["line"], over_price=r["over"], under_price=r["under"], capture_time_ct=r["capture_time_ct"],
                 perspective=r["perspective"], p_market=None, p_model=None, edge=None, ev_over=None, ev_under=None,
                 status=None, reason="")
        if r["excluded_at_card_time"]:
            b["status"], b["reason"] = "EXCLUDED", "owner pricing exclusion"
        elif not r["usable"]:
            b["status"], b["reason"] = "QUARANTINED", r["perspective"]
        elif not C.two_sided(r):
            b["status"], b["reason"] = "NO_PRICE", "one-sided capture"
        if b["status"] is None:
            pm, _ = devig_power(implied(r["over"]), implied(r["under"]))
            b["p_market"] = round(pm, 4)
            p, why = model(r) if model else (None, _reason(sport, r["family"]))
            if p is None:
                b["status"], b["reason"] = "ANCHOR_ONLY", why
            else:
                b["status"] = "PRICED"
                b["p_model"], b["edge"] = round(p, 4), round(p - pm, 4)
                b["ev_over"] = round(p * payout(r["over"]) - (1 - p), 4)
                b["ev_under"] = round((1 - p) * payout(r["under"]) - p, 4)
        out.append(b)
    for why, n in bad.items():  # adapter tallies unparseable rows; each still lands on the board
        out.extend(dict(game="", family="UNPARSEABLE", status="NO_PRICE", reason=why) for _ in range(n))
    return out, sha


def summarize(rows):
    m = defaultdict(Counter)
    for r in rows:
        m[r["family"]][r["status"]] += 1
    return {f: dict(c) for f, c in sorted(m.items())}


def write(rows, sha, sport, capture, out_dir, model_note):
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(capture).stem
    cols = ["game", "family", "label", "player", "team", "line", "over_price", "under_price", "capture_time_ct",
            "perspective", "status", "reason", "p_market", "p_model", "edge", "ev_over", "ev_under"]
    with open(out_dir / f"board_{stem}.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
    priced = [r for r in rows if r["status"] == "PRICED"]
    card = sorted(priced, key=lambda r: -max(r["ev_over"], r["ev_under"]))
    summary = dict(status="RESEARCH_ONLY_PAPER_0U_NON_COUNTED", sport=sport, capture=Path(capture).name,
                   capture_sha256=sha, rows=len(rows), by_status=dict(Counter(r["status"] for r in rows)),
                   coverage=summarize(rows), model_note=model_note,
                   card_top=[{k: r[k] for k in ("game", "family", "team", "line", "p_model", "p_market", "ev_over", "ev_under")}
                             for r in card[:15]])
    (out_dir / f"board_{stem}.json").write_text(json.dumps(summary, indent=1) + "\n")
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("capture"); ap.add_argument("--sport", required=True, choices=sorted(NO_MODEL_REASON))
    ap.add_argument("--torvik"); ap.add_argument("--espn"); ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    model, note = (None, "no model path for this sport")
    if a.sport == "cbb":
        if not a.torvik:
            note = "NO_TORVIK_SNAPSHOT: all rows ANCHOR_ONLY"
        else:
            model, note = cbb_model(a.torvik, a.espn)
            note += f"; torvik sha256 {hashlib.sha256(Path(a.torvik).read_bytes()).hexdigest()}"
    rows, sha = board(a.capture, a.sport, model)
    s = write(rows, sha, a.sport, a.capture, a.out, note)
    print(json.dumps({k: s[k] for k in ("sport", "capture", "rows", "by_status", "model_note")}))


if __name__ == "__main__":
    main()
