"""Capture file -> priced board, no manual steps. PAPER / 0u / NON_COUNTED; nothing here is a play.

  python -m sportsedge.odds.capture_board --sport cbb CAPTURE.csv --torvik SNAPSHOT.csv [--espn SLATE.json] --out DIR
  python -m sportsedge.odds.capture_board --sport nfl CAPTURE.csv --out DIR

Every captured row lands on the board with exactly one status:
  PRICED       independent model probability (operative consumer r1 -> frozen v5 on a pre-tip Torvik snapshot)
  ANCHOR_ONLY  two-sided market, no-vig probability only; `reason` names the missing model input
  NO_PRICE     one side missing (cannot de-vig) and no model probability
  MODEL_ONE_SIDED  one-sided capture with a model probability; compared only with the VIG-INCLUDED raw price
               (p_market_raw), never de-vigged
  QUARANTINED  adapter perspective check failed (e.g. Dec 2 CBB close spread/ML/1H)
  EXCLUDED     owner pricing exclusion (captured, never carded)
Market baseline is always reported beside the model; card ranks PRICED rows by model EV for review only.

--model-rows FILE (repeatable) joins probabilities that a frozen model already wrote for THIS capture (read-only):
  nfl-leans-record-v1 (research/nfl_leans L1 local record): joined by capture row number.
  CBB props engine priced file (research/cbb_props): joined by (player, market, line, over_price), unique only.
The file's capture_sha256 must equal this capture's sha256, else the run stops (MODEL_ROWS_CAPTURE_MISMATCH).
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
            "PLAYER": "no props-engine output joined (pass --model-rows research/cbb_props priced file)"},
    "cfb": {"*": "no frozen CFB pricing model takes captures; CFBD SP+ needs owner CFBD key; Elo-center research only",
            "PLAYER": "no CFB player projection engine (CFB prop challenger #565 is held)"},
    "nfl": {"*": "no frozen-model output joined (pass --model-rows L1 leans record and/or N2 record)",
            "PLAYER": "no frozen-model output joined (pass --model-rows L1 leans record and/or N2 record)"},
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


def external_model(paths, capture_sha):
    """Model probabilities already written by frozen models for this exact capture -> lookup(row) -> (p, reason)."""
    by_row, by_key, notes = {}, defaultdict(list), []
    for path in paths:
        d = json.loads(Path(path).read_text())
        n2 = "freeze_utc" in d and "input_sha256" in d
        got = d.get("input_sha256", {}).get("capture") if n2 else d.get("capture_sha256")
        if got != capture_sha:
            raise SystemExit(f"MODEL_ROWS_CAPTURE_MISMATCH {Path(path).name}")
        fsha = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        key = lambda x: (x["game"].strip(), x["player"].strip(), x["market"].strip(), str(x["line"] or "").strip(),
                         str(x["over_price"] or "").strip())
        if d.get("schema") == "nfl-leans-record-v1":
            for x in d["rows"]:
                by_row[x["row"]] = (x["market"].strip(), x["player"].strip(), x.get("model_p_over"), "L1:" + x["status"])
            notes.append(f"L1 leans {Path(path).name} sha256 {fsha}")
        elif n2:
            for x in d["rows"]:
                by_key[key(x)].append((x.get("p_n2"), "N2:" + (x["status"] if x.get("p_n2") is not None
                                                                else "|".join(x["reasons"]) or x["status"])))
            notes.append(f"N2 {Path(path).name} sha256 {fsha}")
        elif "slate_date_ct" in d and all("status" in x for x in d["rows"]):
            for x in d["rows"]:
                by_key[key(x)].append((x.get("p_model"), "CBB_PROPS:" + (x.get("reason") or x["status"])))
            notes.append(f"CBB props {Path(path).name} sha256 {fsha}")
        else:
            raise SystemExit(f"MODEL_ROWS_UNKNOWN_SCHEMA {Path(path).name}")

    def lookup(r, raw):
        cands = []
        if r["row"] in by_row:
            mk, pl, p, why = by_row[r["row"]]
            cands.append((p, why) if (mk, pl) == (r["label"], r["player"]) else (None, "MODEL_ROW_MISMATCH"))
        hits = by_key.get((raw["game"], raw["player"], raw["market"], raw["line"], raw["over_price"]), [])
        cands += hits if len(hits) <= 1 else [(None, "MODEL_ROW_AMBIGUOUS")]
        priced = [c for c in cands if c[0] is not None]
        if len(priced) > 1:
            return None, "MODEL_ROWS_CONFLICT"          # two frozen models price the same row: never pick one
        return priced[0] if priced else (cands[0] if cands else (None, None))
    return lookup, "; ".join(notes)


def _raw_rows(capture):
    rd = csv.DictReader(Path(capture).read_bytes().decode("utf-8-sig").replace("\r\n", "\n").splitlines())
    return {i: {k: (v or "").strip() for k, v in r.items()} for i, r in enumerate(rd, 2)}


def board(capture, sport, model=None, ext=None):
    rows, bad, sha = C.normalize(capture)
    raw = _raw_rows(capture) if ext else {}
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
            p, why = ext(r, raw[r["row"]]) if ext else (None, None)
            if p is not None and r["over"] is not None:
                pr = implied(r["over"])
                b.update(status="MODEL_ONE_SIDED", reason="one-sided capture; vig-included raw price, not de-vigged",
                         p_model=round(p, 4), p_market_raw=round(pr, 4), edge_vs_raw=round(p - pr, 4),
                         ev_over=round(p * payout(r["over"]) - (1 - p), 4))
            elif why:
                b["reason"] = f"one-sided capture; {why}"
        if b["status"] is None:
            pm, _ = devig_power(implied(r["over"]), implied(r["under"]))
            b["p_market"] = round(pm, 4)
            p, why = model(r) if model else (None, _reason(sport, r["family"]))
            if p is None and ext:
                p2, why2 = ext(r, raw[r["row"]])
                if p2 is not None or why2:
                    p, why = p2, why2 or why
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
            "perspective", "status", "reason", "p_market", "p_model", "edge", "ev_over", "ev_under",
            "p_market_raw", "edge_vs_raw"]
    with open(out_dir / f"board_{stem}.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
    priced = [r for r in rows if r["status"] == "PRICED"]
    card = sorted(priced, key=lambda r: -max(r["ev_over"], r["ev_under"]))  # two-sided PRICED rows only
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
    ap.add_argument("--model-rows", action="append", default=[])
    a = ap.parse_args(argv)
    model, note = (None, "no native model path for this sport")
    if a.sport == "cbb":
        if not a.torvik:
            note = "NO_TORVIK_SNAPSHOT: all rows ANCHOR_ONLY"
        else:
            model, note = cbb_model(a.torvik, a.espn)
            note += f"; torvik sha256 {hashlib.sha256(Path(a.torvik).read_bytes()).hexdigest()}"
    ext = None
    if a.model_rows:
        ext, ext_note = external_model(a.model_rows, C.parse(a.capture)[2])
        note += "; " + ext_note
    rows, sha = board(a.capture, a.sport, model, ext)
    s = write(rows, sha, a.sport, a.capture, a.out, note)
    print(json.dumps({k: s[k] for k in ("sport", "capture", "rows", "by_status", "model_note")}))


if __name__ == "__main__":
    main()
