"""Settle a runit_nfl output directory against ESPN results (PAPER / 0u, notional 1u per row).

Reads only local files: the runner's out dir (experimental_card.json, ledger.jsonl), an ESPN NFL
scoreboard JSON, and optional ESPN game-summary JSONs for player props. Writes nothing itself.

Settlement (fail closed: anything not settleable is NO_RESULT with a reason, never guessed):
  * Full game includes OT (ESPN final score). 1H = Q1+Q2 linescores; needs >= 2 periods.
  * Spread / Alt Spread / 1H:  "<TEAM> [1H ]<line:+g>"  -> team margin + line vs 0.
  * Total / Alt Total / 1H:    "[1H ]Over|Under <L>".   Team totals: "<TEAM> [1H ]TT Over|Under <L>".
  * Moneyline / 1H ML:         "<TEAM> [1H ]ML"; a tie settles PUSH (2-way market).
  * Props "<player> <k>+ <market>": over iff stat >= k, from the ESPN box score of that game.
    A display name cut with "…" matches by prefix; zero or several matches -> NO_RESULT.
  * Game missing, duplicated or not STATUS_FINAL -> NO_RESULT.
"""
import json
import re
from pathlib import Path

ESPN_ALIAS = {"WSH": "WAS", "LAR": "LA"}
PROP_STAT = {  # market: [(box category, label), ...] summed
    "Pass Yds": [("passing", "YDS")], "Pass TDs": [("passing", "TD")],
    "Rush Yds": [("rushing", "YDS")], "Rec Yds": [("receiving", "YDS")],
    "Receptions": [("receiving", "REC")],
    "Rush+Rec Yds": [("rushing", "YDS"), ("receiving", "YDS")],
}


def _abbr(t, alias):
    a = t["team"]["abbreviation"]
    return alias.get(a, a)


def finals(scoreboard, alias=ESPN_ALIAS):
    """{"AWAY@HOME": {...}} from an ESPN scoreboard dict. Duplicate keys are marked DUPLICATE."""
    out = {}
    for e in scoreboard.get("events", []):
        c = e["competitions"][0]
        side = {x["homeAway"]: x for x in c["competitors"]}
        key = f"{_abbr(side['away'], alias)}@{_abbr(side['home'], alias)}"
        if key in out:
            out[key] = {"status": "DUPLICATE"}
            continue
        ls = {k: [float(q["value"]) for q in side[k].get("linescores", [])] for k in ("away", "home")}
        n = min(len(ls["away"]), len(ls["home"]))
        out[key] = dict(event_id=e.get("id"), status=e["status"]["type"]["name"],
                        a=float(side["away"]["score"]), h=float(side["home"]["score"]),
                        a1=sum(ls["away"][:2]) if n >= 2 else None, h1=sum(ls["home"][:2]) if n >= 2 else None,
                        periods=n)
    return out


def box_stats(summary):
    """{display name: {(category, label): float}} from an ESPN game summary dict."""
    out = {}
    for t in summary.get("boxscore", {}).get("players", []):
        for st in t.get("statistics", []):
            for a in st.get("athletes", []):
                d = out.setdefault(a["athlete"]["displayName"], {})
                for lab, v in zip(st.get("labels", []), a.get("stats", [])):
                    try:
                        d[(st["name"], lab)] = float(v)
                    except ValueError:
                        pass
    return out


def _wl(d):
    return "WIN" if d > 0 else ("LOSS" if d < 0 else "PUSH")


def settle(row, fin, boxes=None):
    """(result, reason). result in WIN/LOSS/PUSH/NO_RESULT."""
    g = fin.get(row["game"])
    if g is None:
        return "NO_RESULT", "GAME_NOT_FOUND"
    if g["status"] == "DUPLICATE":
        return "NO_RESULT", "DUPLICATE_GAME"
    if g["status"] != "STATUS_FINAL":
        return "NO_RESULT", f"NOT_FINAL:{g['status']}"
    away, home = row["game"].split("@")
    sel, mkt = row["selection"], row["market"]
    if row.get("kind") == "prop":
        return _settle_prop(row, g, boxes or {})
    h1 = mkt.startswith("1H")
    if h1 and g["a1"] is None:
        return "NO_RESULT", "NO_1H_SCORES"
    sa, sh = (g["a1"], g["h1"]) if h1 else (g["a"], g["h"])
    w = sel.replace("1H ", "").split()
    if "Team Total" in mkt:
        m = re.fullmatch(r"(\S+) TT (Over|Under) ([\d.]+)", " ".join(w))
        if not m or m.group(1) not in (away, home):
            return "NO_RESULT", "UNPARSED_SELECTION"
        pts = sa if m.group(1) == away else sh
        L = float(m.group(3))
        return _wl(pts - L if m.group(2) == "Over" else L - pts), ""
    if "Total" in mkt:
        m = re.fullmatch(r"(Over|Under) ([\d.]+)", " ".join(w))
        if not m:
            return "NO_RESULT", "UNPARSED_SELECTION"
        t, L = sa + sh, float(m.group(2))
        return _wl(t - L if m.group(1) == "Over" else L - t), ""
    if len(w) < 2 or w[0] not in (away, home):
        return "NO_RESULT", "UNPARSED_SELECTION"
    margin = (sa - sh) if w[0] == away else (sh - sa)
    if mkt in ("Moneyline", "1H ML") and w[1:] == ["ML"]:
        return _wl(margin), ""
    if "Spread" in mkt and len(w) == 2 and re.fullmatch(r"[+-][\d.]+", w[1]):
        return _wl(margin + float(w[1])), ""
    return "NO_RESULT", "UNPARSED_SELECTION"


def _settle_prop(row, g, boxes):
    m = re.fullmatch(r"(.+?) (\d+)\+ (.+)", row["selection"])
    if not m or m.group(3) not in PROP_STAT:
        return "NO_RESULT", "UNSUPPORTED_PROP"
    box = boxes.get(g.get("event_id"))
    if box is None:
        return "NO_RESULT", "NO_BOX_SCORE"
    name = m.group(1)
    hits = ([n for n in box if n.startswith(name.rstrip("…").rstrip())] if name.endswith("…")
            else [n for n in box if n == name])
    if len(hits) != 1:
        return "NO_RESULT", "PLAYER_NOT_FOUND" if not hits else "PLAYER_AMBIGUOUS"
    stats = box[hits[0]]
    keys = PROP_STAT[m.group(3)]
    if not any(k in stats for k in keys):
        return "NO_RESULT", "STAT_MISSING"
    v = sum(stats.get(k, 0.0) for k in keys)
    return ("WIN" if v >= int(m.group(2)) else "LOSS"), ""


def units(odds, result):
    if result == "WIN":
        return odds / 100 if odds > 0 else 100 / -odds
    return -1.0 if result == "LOSS" else 0.0


def tally(rows):
    t = {k: 0 for k in ("W", "L", "P", "NO_RESULT")}
    u = 0.0
    for r in rows:
        t[{"WIN": "W", "LOSS": "L", "PUSH": "P"}.get(r["result"], "NO_RESULT")] += 1
        u += r["units"]
    return dict(t, n=len(rows), units=round(u, 3))


def grade_dir(out_dir, scoreboard, summaries=(), alias=ESPN_ALIAS):
    """Grade experimental plays, withheld rows and second-opinion leans of one runner output dir."""
    out_dir = Path(out_dir)
    fin = finals(scoreboard, alias)
    boxes = {}
    for s in summaries:
        eid = s.get("header", {}).get("id")
        if eid is not None:
            boxes[eid] = box_stats(s)
    card = json.loads((out_dir / "experimental_card.json").read_text())
    ledger = [json.loads(x) for x in (out_dir / "ledger.jsonl").read_text().splitlines() if x.strip()]

    def g(r, **extra):
        res, why = settle(r, fin, boxes)
        return dict(game=r["game"], market=r["market"], selection=r["selection"], odds=r["odds"],
                    result=res, reason=why, units=round(units(r["odds"], res), 4), **extra)

    plays = [g(r, experimental_rank=r.get("experimental_rank")) for r in card.get("plays", [])]
    held = [g(w["row"], withheld_reason=w["reason"].split(":")[0]) for w in card.get("withheld", [])]
    leans = [g(r, second_opinion_rank=r["second_opinion_rank"], status=r.get("status"))
             for r in sorted((r for r in ledger if r.get("second_opinion_rank") and r.get("odds") is not None),
                             key=lambda r: r["second_opinion_rank"])]
    return dict(label="PAPER_0U_NOTIONAL_1U", experimental_plays=plays, withheld=held, second_opinion=leans,
                summary=dict(experimental=tally(plays), withheld=tally(held),
                             second_opinion_top10=tally(leans[:10]), second_opinion_all=tally(leans)))


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out_dir")
    ap.add_argument("scoreboard")
    ap.add_argument("--summary", action="append", default=[])
    ap.add_argument("--write")
    a = ap.parse_args()
    res = grade_dir(a.out_dir, json.loads(Path(a.scoreboard).read_text()),
                    [json.loads(Path(p).read_text()) for p in a.summary])
    if a.write:
        Path(a.write).write_text(json.dumps(res, indent=1))
    print(json.dumps(res["summary"], indent=1))
