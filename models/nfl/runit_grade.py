"""Grade runit_nfl cards with the repo's two-source NFL grader (ESPN summary + nflverse games.csv). PAPER / 0u.

Streams: experimental (experimental_card.json), validated (card_rank), leans (second_opinion_rank),
and d2 (private d2.json; all priced sides, not a ranked card).
`prepare` exports one stream to the frozen-CSV format that sportsedge.validation.nfl_frozen_csv grades,
copies the original ESPN summaries and games.csv into a private folder (0700/0600) with sha256 and capture
times, and writes plan.json. Grade it with `python -m sportsedge.validation.espn_paper_grade_bridge plan.json`
(or bridge.dry_run). The card CSV carries DK prices: the output folder must stay private.

ids_reviewed is set True only when the automated crosswalk holds: the nflverse row for the card's
AWAY@HOME names the ESPN event, and that ESPN summary's home/away abbreviations equal the card codes.
"""
import argparse
import csv
import hashlib
import io
import json
import os
import shutil
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from sportsedge.validation import nfl_frozen_csv as F   # noqa: E402

STREAMS = ("experimental", "validated", "leans", "d2")
ESPN_TO_CARD = {"WSH": "WAS", "LAR": "LA"}
ET = ZoneInfo("America/New_York")


def _rows(run_dir, stream):
    run_dir = Path(run_dir)
    if stream == "d2":
        return d2_rows(json.loads((run_dir / "d2.json").read_text()))
    if stream == "experimental":
        plays = json.loads((run_dir / "experimental_card.json").read_text())["plays"]
        return sorted(plays, key=lambda r: r["experimental_rank"])
    if stream not in STREAMS:
        raise ValueError("UNKNOWN_STREAM:" + str(stream))
    key = "card_rank" if stream == "validated" else "second_opinion_rank"
    rows = [json.loads(l) for l in (run_dir / "ledger.jsonl").read_text().splitlines() if l.strip()]
    return sorted((r for r in rows if r.get(key) is not None), key=lambda r: r[key])


# Capture labels remain distinct from the canonical simulation family.
D2_MARKETS = {"Spread": "spread", "Alt Spread": "spread", "Total": "total",
              "Alt Total": "total", "Moneyline": "moneyline", "Team Total": "team_total",
              "Alt Team Total": "team_total", "Anytime TD": "defensive_touchdowns"}


def d2_rows(doc):
    """All priced D2 sides, not a singles card. Unmapped labels remain ungradable."""
    out = []
    for r in doc["rows"]:
        game = f"{r['away']}@{r['home']}"
        captured_label = r.get("original_market")
        original = captured_label or "UNKNOWN_ORIGINAL_MARKET"
        kind = D2_MARKETS.get(original)
        side = r.get("side")
        line = r.get("line")
        if kind != r.get("market") or r.get("period") != "FG":
            original = "UNKNOWN_ORIGINAL_MARKET"
            kind = None
        team = r.get(side) if side in ("home", "away") else None
        opponent = r["away"] if side == "home" else r["home"]
        selections = None
        if kind == "spread" and team:
            selections = (f"{team} {line}", f"{opponent} {format(-Decimal(str(line)), 'f')}")
        elif kind == "moneyline" and team:
            selections = (f"{team} ML", f"{opponent} ML")
        elif kind == "total":
            selections = (f"Over {line}", f"Under {line}")
        elif kind == "team_total" and team:
            selections = (f"{team} Over {line}", f"{team} Under {line}")
        elif kind == "defensive_touchdowns" and team:
            selections = (f"{team} D/ST Anytime TD", "")
        else:
            selections = ("", "")
        for i, k in enumerate(("a", "b")):
            if r.get(f"price_{k}") in ("", None) or r.get(f"ev_{k}") is None:
                continue
            out.append(dict(game=game, market=original, selection=selections[i],
                            odds=int(Decimal(str(r[f"price_{k}"]))), model_p=r[f"p_{k}"],
                            raw_ev=r[f"ev_{k}"], blended_ev=None,
                            note="D2 PAPER/0u; " + ("PARLAY/SGP ONLY" if original.startswith("Alt ") else "experimental")
                            + (f"; original label: {captured_label}" if original == "UNKNOWN_ORIGINAL_MARKET" else "")))
    return out


def export_csv(run_dir, stream):
    rows = _rows(run_dir, stream)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(F.HEADER)
    for r in rows:
        w.writerow([r["game"], r["market"], r["selection"], r["odds"], r.get("model_p"), r.get("raw_ev"),
                    r.get("blended_ev"), r.get("note", ""), "on_card"])
    return buf.getvalue().encode(), rows


def _private(out, name, raw, captured):
    p = out / name
    p.write_bytes(raw)
    p.chmod(0o600)
    return {"path": name, "sha256": hashlib.sha256(raw).hexdigest(), "captured_at_utc": captured}


def _kickoff_nflverse(row):
    if not row.get("gameday") or not row.get("gametime"):
        return None
    t = datetime.fromisoformat(f"{row['gameday']}T{row['gametime']}").replace(tzinfo=ET)
    return t.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")


def _within_days(gameday, asof, days):
    """The card's game is played on its card date or within `days` after it."""
    try:
        d = datetime.fromisoformat(gameday).date()
        stamp = datetime.fromisoformat(asof.replace("Z","+00:00"))
        if stamp.utcoffset() is None:
            return False
    except (AttributeError, TypeError, ValueError):
        return False
    # nflverse gameday is the Eastern civil date, not the UTC date of kickoff.
    return 0 <= (d - stamp.astimezone(ET).date()).days <= days


def prepare(run_dir, stream, games_csv, espn_summaries, out_dir):
    """games_csv: (path, captured_utc); espn_summaries: [(path, captured_utc)]. Returns plan path."""
    run_dir, out = Path(run_dir), Path(out_dir)
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    os.chmod(out, 0o700)
    asof = (json.loads((run_dir / "d2.json").read_text())["freeze_utc"] if stream == "d2"
            else json.loads((run_dir / "manifest.json").read_text())["asof_utc"])
    raw, rows = export_csv(run_dir, stream)
    plan = {"schema": F.SCHEMA, "csv": _private(out, f"card_{stream}.csv", raw, asof)}
    graw = Path(games_csv[0]).read_bytes()
    plan["nflverse_games"] = _private(out, "games.csv", graw, games_csv[1])
    table = list(csv.DictReader(io.StringIO(graw.decode("utf-8-sig"))))
    summaries, duplicate_events = {}, set()
    for path, captured in espn_summaries:
        b = Path(path).read_bytes()
        doc = json.loads(b)
        eid = str(doc["header"]["id"])
        # Do not select a final by file order when multiple receipts claim the
        # same event. Keep unrelated games eligible; quarantine all copies.
        if eid in summaries or eid in duplicate_events:
            duplicate_events.add(eid)
            summaries.pop(eid, None)
            continue
        summaries[eid] = (b, captured, doc)
    games = {}
    for game in dict.fromkeys(r["game"] for r in rows):
        away, home = game.split("@")
        hits = [t for t in table if t.get("away_team") == away and t.get("home_team") == home
                and t.get("espn") and _within_days(t.get("gameday"), asof, 7)]
        if len(hits) != 1 or hits[0]["espn"] not in summaries:
            continue                        # no unique event or no summary: the grader blocks the row, named
        eid = hits[0]["espn"]
        b, captured, doc = summaries[eid]
        comp = doc["header"]["competitions"][0]
        side = {c["homeAway"]: c for c in comp["competitors"]}
        codes = [ESPN_TO_CARD.get(side[k]["team"].get("abbreviation"), side[k]["team"].get("abbreviation"))
                 for k in ("away", "home")]
        final = (comp.get("status") or {}).get("type", {}).get("completed") is True
        # When the independent schedule has a kickoff, freeze that clock.
        # The ESPN verifier then checks its header against nflverse rather
        # than against a clock already copied from the same ESPN header.
        try:
            schedule_kickoff = _kickoff_nflverse(hits[0])
        except (ValueError, OverflowError):
            continue
        games[game] = {"event_id": eid, "home_id": str(side["home"]["team"]["id"]),
                       "away_id": str(side["away"]["team"]["id"]),
                       "kickoff_utc": schedule_kickoff or comp.get("date"),
                       "ids_reviewed": codes == [away, home],
                       "espn_original": _private(out, f"espn_{eid}.json", b, captured) if final else None}
    plan["games"] = games
    p = out / "plan.json"
    p.write_text(json.dumps(plan, indent=1, sort_keys=True))
    p.chmod(0o600)
    return p


def summarize(report, rows):
    """Paper record of one stream at the card's own DK prices, 1u flat. Ungraded rows keep their reason."""
    status = {r["csv_row"]: r["status"] for r in report["csv_rows"]}
    out = {"W": 0, "L": 0, "P": 0, "ungraded": 0, "paper_units_1u": 0.0, "reasons": {}}
    for i, r in enumerate(rows, 1):
        s = status.get(i, "NOT_IN_REPORT")
        if s in ("W", "L", "P"):
            out[s] += 1
            o = r["odds"]
            out["paper_units_1u"] += (o / 100 if o > 0 else 100 / -o) if s == "W" else (-1.0 if s == "L" else 0.0)
        else:
            out["ungraded"] += 1
            out["reasons"][s] = out["reasons"].get(s, 0) + 1
    out["paper_units_1u"] = round(out["paper_units_1u"], 6)
    return out


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--run", required=True); a.add_argument("--stream", choices=STREAMS, required=True)
    a.add_argument("--games-csv", required=True, help="PATH@CAPTURED_UTC")
    a.add_argument("--espn", action="append", default=[], help="PATH@CAPTURED_UTC (repeat)")
    a.add_argument("--out", required=True, help="new private folder")
    x = a.parse_args(argv)
    split = lambda s: tuple(s.rsplit("@", 1))
    print(prepare(x.run, x.stream, split(x.games_csv), [split(e) for e in x.espn], x.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
