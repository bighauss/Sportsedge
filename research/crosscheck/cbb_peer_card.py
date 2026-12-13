"""Observe Torvik/Haslametrics next to a canonical CBB card; never reprice or enroll it."""
import argparse
import csv
import hashlib
import io
import json
import math
from collections import Counter
from datetime import timedelta
from pathlib import Path

from models.cbb.cbbd_native_score_model import canonical_id, utc
from research.crosscheck.hasla_torvik_divergence import HCA, FLAG_AT, implied_margin


def _load(bundle, source, freeze):
    raw, receipt = bundle
    if receipt.get("source") != source or receipt.get("sha256") != hashlib.sha256(raw).hexdigest():
        raise ValueError("SOURCE_RECEIPT_MISMATCH")
    clock = utc(receipt.get("observed_utc", receipt.get("pulled_at_utc")), "source_clock")
    if not timedelta(0) <= freeze - clock <= timedelta(hours=24):
        raise ValueError("SOURCE_CLOCK_NOT_PREGAME")
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    try:
        names = reader.fieldnames or []
        if len(names) != len(set(names)) or any(not name for name in names):
            raise ValueError("INVALID_SOURCE_CSV")
        rows = list(reader)
    except csv.Error as exc:
        raise ValueError("INVALID_SOURCE_CSV") from exc
    if any(None in row or None in row.values() for row in rows):
        raise ValueError("INVALID_SOURCE_CSV")
    if not rows:
        raise ValueError("SOURCE_ROWS_REQUIRED")
    return rows


def _ratings(rows, fields):
    result = {}
    for row in rows:
        team = row["team"]
        values = tuple(float(row[k]) for k in fields)
        if not team or team in result or not all(math.isfinite(x) and x > 0 for x in values):
            raise ValueError("INVALID_OR_DUPLICATE_RATING")
        result[team] = (*values, team)
    return result


def compare(card, torvik, hasla, crosswalk):
    if card.get("sport") != "CBB" or not card.get("rows"):
        raise ValueError("CBB_CARD_REQUIRED")
    freeze = utc(card.get("freeze_utc"), "card_freeze")
    built = utc(card.get("built_utc"), "card_built")
    first_card_tip = min(utc(r.get("tipoff_utc"), "game_tip") for r in card["rows"])
    if not freeze <= built < first_card_tip:
        raise ValueError("CARD_NOT_PREGAME")
    t = _ratings(_load(torvik, "torvik", freeze), ("adjoe", "adjde", "adjt"))
    h = _ratings(_load(hasla, "haslametrics", freeze), ("adj_oe", "adj_de", "pace"))
    ids = {}
    names_seen = (set(), set())
    for row in _load(crosswalk, "cbb_peer_exact_crosswalk", freeze):
        tid = canonical_id(row["cbbd_team_id"])
        names = (row["torvik_team"], row["hasla_team"])
        if not tid or tid in ids or any(not name or name in seen for name, seen in zip(names, names_seen)):
            raise ValueError("INVALID_OR_AMBIGUOUS_TEAM_CROSSWALK")
        ids[tid] = names
        for name, seen in zip(names, names_seen):
            seen.add(name)
    rows = []
    counts = Counter(canonical_id(r.get("game_id")) for r in card["rows"])
    for game in card["rows"]:
        gid = canonical_id(game.get("game_id"))
        r = {"game_id": gid, "status": "NO_EXACT_PEER_COVERAGE"}
        rows.append(r)
        if not gid or counts[gid] != 1:
            r["status"] = "AMBIGUOUS_GAME_ID"
            continue
        if type(game.get("neutral")) is not bool:
            r["status"] = "NO_VERIFIED_VENUE"
            continue
        if game.get("status") != "PROJECTED":
            r["status"] = "NO_CANONICAL_PROJECTION"
            continue
        home = ids.get(canonical_id(game.get("home_team_id")))
        away = ids.get(canonical_id(game.get("away_team_id")))
        if not home or not away or home == away:
            continue
        mt = implied_margin(t, away[0], home[0])
        mh = implied_margin(h, away[1], home[1])
        if mt is None or mh is None:
            continue
        if game["neutral"]:
            mt -= HCA
            mh -= HCA
        delta = abs(mt - mh)
        r.update(status="OBSERVED_PREGAME_COMPARISON_ONLY", neutral=game["neutral"],
                 canonical_margin=game["projection"]["margin"], torvik_margin=mt, hasla_margin=mh,
                 divergence=delta, diagnostic_flag=delta >= FLAG_AT)
    return {"status": "SHADOW_ONLY_PAPER_0U_NOT_ENROLLED", "approved_stake_u": 0,
            "source_sha256": {b[1]["source"]: b[1]["sha256"] for b in (torvik, hasla, crosswalk)},
            "card_freeze_utc": card["freeze_utc"], "rows": rows,
            "coverage": dict(Counter(r["status"] for r in rows))}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--card", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    for name in ("torvik", "hasla", "crosswalk"):
        cli.add_argument("--" + name, type=Path, required=True)
        cli.add_argument("--" + name + "-receipt", type=Path, required=True)
    args = cli.parse_args()
    def bundle(name):
        return getattr(args, name).read_bytes(), json.loads(getattr(args, name + "_receipt").read_bytes())
    raw_card = args.card.read_bytes()
    report = compare(json.loads(raw_card), *(bundle(n) for n in ("torvik", "hasla", "crosswalk")))
    report["card_sha256"] = hashlib.sha256(raw_card).hexdigest()
    with args.out.open("x", encoding="utf-8") as f:
        json.dump(report, f, allow_nan=False, sort_keys=True)


if __name__ == "__main__":
    main()
