"""A DraftKings-style golf board as rows for tools/run_sim_board.py. PAPER / 0u, offline; written for made-up boards.

    python -m research.pga_hole_sim.golf_board --board board.json --inputs INPUTS --out PRIVATE/board.csv

No real DraftKings golf board has been captured, so the market names below are the ones this file expects and not a
record of the site. Board file:
  {"book", "captured_utc", "event_id", "start_utc", "markets": [{"name", "outcomes": [{"name", "odds", "line"}]}]}
A market of matchups or three-balls has one entry per group. Over/under markets are "Round 1 Score - Golfer" with
outcomes Over and Under.

Names become the player ids of INPUTS/event.json by exact match. A name that fits no golfer, or two, keeps its row
without an id and ends as NO_MODEL, so the number of lines offered stays honest. A market this file does not know,
"(Inc. Ties)" places and groups with a separate tie option keep their own label and are never priced, because the
settlement modules here do not cover them (NO_MODEL, or NO_PRICE:LINE_INVALID when the board quotes no line). "To Miss The Cut" is the other side of "To Make The Cut".
"""
from __future__ import annotations

import argparse
import csv
import io
import json
from pathlib import Path
import re

from research.pga_hole_sim.adapter import golfer_ids, load_event
from sportsedge.data.entities import person

HEAD = ("sport", "away", "home", "market", "line", "price_a", "price_b", "period", "player", "player_id", "opponents",
        "dk_event_id", "tip_utc", "captured_utc", "book")
SINGLE = {"winner": "outright", "tournament winner": "outright", "outright winner": "outright",
          "1st round leader": "first_round_leader", "first round leader": "first_round_leader", "to make the cut": "make_cut",
          **{f"top {k}{x}": f"top_{k}" for k in (5, 10, 20, 30, 40) for x in ("", " finish")}}
MISS = "to miss the cut"
COUNTS = {"score": "round_strokes", "birdies or better": "birdies_or_better", "bogeys or worse": "bogeys_or_worse"}
GROUP = re.compile(r"(?:(tournament)|round ([1-4])) (matchup|3-ball)s?")
COUNT = re.compile(rf"round ([1-4]) ({'|'.join(COUNTS)}) - (.+)")


def _odds(x):
    return str(x).strip().replace("\u2212", "-") if x is not None else ""


def rows(board, ids):
    """Runner rows in board order. ids: adapter.golfer_ids(event)."""
    for k in ("book", "captured_utc", "event_id", "start_utc"):
        if not isinstance(board.get(k), str) or not board[k].strip():
            raise ValueError("BOARD_NEEDS_" + k.upper())
    base = {"sport": "PGA", "away": "", "home": "", "dk_event_id": board["event_id"], "tip_utc": board["start_utc"],
            "captured_utc": board["captured_utc"], "book": board["book"]}
    pid = lambda name: ids.get(person(name), "")
    out, make = [], {}

    def add(market, name, a, b="", line="", period="FG", others=()):
        known = [pid(x) for x in others]
        out.append({**base, "market": market, "line": line, "price_a": a, "price_b": b, "period": period, "player": name,
                    "player_id": pid(name) if all(known) else "", "opponents": "|".join(known) if all(known) else ""})

    for m in board["markets"]:
        label = " ".join(m["name"].split())
        low, outs = label.lower(), m["outcomes"]
        g, c = GROUP.fullmatch(low), COUNT.fullmatch(low)
        if g:
            period, size = "FG" if g[1] else "R" + g[2], 2 if g[3] == "matchup" else 3
            names = [o["name"] for o in outs]
            if len(outs) != size or any(n.strip().lower() in ("tie", "draw") for n in names):
                for o in outs:
                    add(label, o["name"], _odds(o["odds"]), period=period)
            elif size == 2:
                add("matchup", names[0], _odds(outs[0]["odds"]), _odds(outs[1]["odds"]), period=period, others=names[1:])
            else:
                for i, o in enumerate(outs):
                    add("three_ball", o["name"], _odds(o["odds"]), period=period, others=names[:i] + names[i + 1:])
        elif c:
            who = label.split(" - ", 1)[1]
            by = {o["name"].strip().lower(): o for o in outs}
            if set(by) != {"over", "under"} or len(outs) != 2 or by["over"].get("line") != by["under"].get("line"):
                raise ValueError("OVER_UNDER_INCOMPLETE:" + label)
            add(COUNTS[c[2]], who, _odds(by["over"]["odds"]), _odds(by["under"]["odds"]), by["over"].get("line"), "R" + c[1])
        else:
            for o in outs:
                if low == MISS:
                    make.setdefault(person(o["name"]), ([], []))[1].append(o)
                    continue
                add(SINGLE.get(low, label), o["name"], _odds(o["odds"]), line=o.get("line") if o.get("line") is not None else "")
                if low == "to make the cut":
                    make.setdefault(person(o["name"]), ([], []))[0].append(out[-1])
    for yes, no in make.values():
        if len(yes) == 1 and len({_odds(o["odds"]) for o in no}) == 1:
            yes[0]["price_b"] = _odds(no[0]["odds"])
        else:                                       # nothing to pair, or no telling with which: a NO side alone ends as NO_PRICE
            for o in no:
                add("make_cut", o["name"], "", _odds(o["odds"]))
    return out


def to_csv(rs):
    f = io.StringIO()
    w = csv.DictWriter(f, HEAD, lineterminator="\n")
    w.writeheader()
    w.writerows(rs)
    return f.getvalue()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for k in ("board", "inputs", "out"):
        ap.add_argument("--" + k, required=True, type=Path)
    a = ap.parse_args()
    if "PRIVATE" not in str(a.out):
        raise SystemExit("PRIVATE_PATH_REQUIRED")
    rs = rows(json.loads(a.board.read_text(encoding="utf-8")), golfer_ids(load_event(a.inputs)))
    a.out.write_text(to_csv(rs), encoding="utf-8")
    print(json.dumps({"rows": len(rs), "without_a_golfer": sum(not r["player_id"] for r in rs)}))


if __name__ == "__main__":
    main()
