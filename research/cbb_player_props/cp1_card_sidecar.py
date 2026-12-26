"""Private, research-only CP1 sidecar for an existing canonical CBBD card."""
import argparse
from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path

from models.cbb.cbbd_native_score_model import canonical_id, stamp, utc
from models.cbb.cbbd_paper_card import CARD_SCHEMA, _price
from models.cbb.cbb_run_it import main_quote_sanity
from research.cbb_player_props import cbb_props as C

PARAMS = Path(__file__).with_name("params.json")


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _time(value):
    return utc(value, "sidecar_time")


def _line(value, binary):
    if binary:
        if value not in ("", None):
            raise ValueError("BAD_LINE")
        return None
    try:
        n = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("BAD_LINE") from exc
    if not n.is_finite() or not 0 <= n <= 150 or n * 2 != (n * 2).to_integral_value():
        raise ValueError("BAD_LINE")
    return float(n)


def _history(root, freeze, params):
    for raw in (root / "receipts.jsonl").read_text().splitlines():
        rec = json.loads(raw)
        name = rec["file"]
        if not isinstance(name, str) or Path(name).name != name or (root / name).is_symlink():
            raise ValueError("PLAYER_HISTORY_RECEIPT_PATH")
        observed = rec["observed_utc"]
        if stamp(_time(observed)) != observed:
            raise ValueError("PLAYER_HISTORY_RECEIPT_CLOCK")
    # C.load compares text. Require canonical provider spellings above and
    # use fixed microsecond precision so a later fraction in the same
    # second cannot sort before a whole-second freeze.
    rows, census = C.load(root, freeze.strftime("%Y-%m-%dT%H:%M:%S.%fZ"))
    e = C.Engine(params)
    # Stay at the earlier CP1 slate-day boundary, not merely a historical tip.
    prior = [r for r in rows if _time(r["start"]) < freeze and C.slate_day(r["start"]) < C.slate_day(stamp(freeze))]
    for _, day in C.by_day(prior):
        e.update(day)
    return e, census


def run(card_blob, offers_blob, receipt, history):
    card, offers = json.loads(card_blob), json.loads(offers_blob)
    if card.get("schema") != CARD_SCHEMA or card.get("sport") != "CBB" or not isinstance(offers, list):
        raise ValueError("CBB_CARD_AND_OFFER_ARRAY_REQUIRED")
    if receipt.get("source") != "DraftKings" or receipt.get("sha256") != _sha(offers_blob):
        raise ValueError("OFFER_RECEIPT_HASH")
    freeze = _time(card["freeze_utc"])
    built = _time(card["built_utc"])
    obs = _time(receipt.get("observed_utc"))
    if not obs <= freeze <= built:
        raise ValueError("OFFER_RECEIPT_CLOCK")
    params_raw = PARAMS.read_bytes()
    params = json.loads(params_raw)
    model, hist = (None, {}) if not offers else _history(Path(history), freeze, params)
    ids = Counter(row["game_id"] for row in card["rows"])
    slate = {row["game_id"]: row for row in card["rows"] if ids[row["game_id"]] == 1}
    offer_counts = Counter()
    event_games, game_events, player_ids, cb_players = defaultdict(set), defaultdict(set), defaultdict(set), defaultdict(set)
    prepared = []
    for i, offer in enumerate(offers):
        offer = offer if isinstance(offer, dict) else {}
        gid, tid, opponent, pid = (canonical_id(offer.get(k))
                                  for k in ("game_id", "team_id", "opponent_id", "cbbd_player_id"))
        event, bookplayer = (offer.get(k) for k in ("dk_event_id", "dk_player_id"))
        period, market = offer.get("period"), C.market_of(offer.get("market"))
        try:
            line = _line(offer.get("line"), market in C.BINARY)
        except ValueError:
            line, key = None, None
        else:
            key = (gid, pid, period, market, line) if gid and pid and market else None
        if key is not None:
            offer_counts[key] += 1
        if gid and isinstance(event, str) and event.strip():
            event_games[event].add(gid)
            game_events[gid].add(event)
        if gid and pid and isinstance(bookplayer, str) and bookplayer.strip():
            player_ids[(gid, bookplayer)].add(pid)
            cb_players[(gid, pid)].add(bookplayer)
        prepared.append((i, offer, gid, tid, opponent, pid, event, bookplayer, period, market, line, key))
    rows, coverage = [], defaultdict(Counter)
    for i, offer, gid, tid, opponent, pid, event, bookplayer, period, market, line, key in prepared:
        family = f"{period or 'UNKNOWN'}/{market or 'UNKNOWN'}"
        row = dict(input_index=i, game_id=gid, team_id=tid, cbbd_player_id=pid, market=market,
                   period=period, line=line, offer_type=offer.get("offer_type"), dk_event_id=event,
                   dk_player_id=bookplayer, captured_utc=offer.get("captured_utc"),
                   tipoff_utc=offer.get("tipoff_utc"))
        game = slate.get(gid)
        if not game or not all((tid, opponent, pid)) or tid == opponent or {
            tid, opponent} != {game["home_team_id"], game["away_team_id"]}:
            reason = "EVENT_MISMATCH"
        elif not isinstance(event, str) or len(event_games[event]) != 1 or len(game_events[gid]) != 1:
            reason = "EVENT_ID_INCONSISTENT"
        elif (not isinstance(bookplayer, str) or len(player_ids[(gid, bookplayer)]) != 1
              or len(cb_players[(gid, pid)]) != 1):
            reason = "PLAYER_ID_INCONSISTENT"
        elif period != "FG":
            reason = "NO_MODEL_PERIOD"
        elif not market or market in C.NO_MODEL:
            reason = "NO_MODEL_MARKET"
        elif key is None:
            reason = "BAD_LINE"
        elif offer_counts[key] != 1:
            reason = "DUPLICATE_ALL_COPIES"
        elif offer.get("offer_type") != "MAIN":
            reason = "ALT_PARLAY_ONLY" if offer.get("offer_type") == "ALT" else "OFFER_TYPE_UNKNOWN"
        else:
            reason = _project(row, offer, game, model, freeze, built, obs, market, line, pid, tid, opponent)
        row["status"] = reason
        rows.append(row)
        coverage[family][reason] += 1
    return dict(status="CP1_PRIVATE_SHADOW_PAPER_0U_NOT_ENROLLED", approved_stake_u=0,
                card_sha256=_sha(card_blob), offers_sha256=_sha(offers_blob), params_sha256=_sha(params_raw),
                price_coverage="PRIVATE_OFFER_ROWS_SUPPLIED" if offers else "NO_PRICE",
                history_census=hist, coverage=dict(coverage), rows=rows)


def _project(row, offer, game, engine, freeze, built, obs, market, line, pid, tid, opponent):
    try:
        tip, cap = _time(game["tipoff_utc"]), _time(offer.get("captured_utc"))
        if (_time(offer.get("tipoff_utc")) != tip or not cap <= obs <= freeze <= built < tip
                or freeze - cap > timedelta(hours=24)):
            return "OFFER_CLOCK"
    except ValueError:
        return "OFFER_CLOCK"
    try:
        if offer.get("availability") != "CONFIRMED" or not _time(offer.get("availability_observed_utc")) <= obs:
            return "NO_VERIFIED_AVAILABILITY"
    except ValueError:
        return "NO_VERIFIED_AVAILABILITY"
    if not all(isinstance(offer.get(k), str) and offer[k].strip() for k in ("team", "opponent")):
        return "NO_EXACT_TEAM_LABELS"
    a, b = ("YES", "NO") if market in C.BINARY else ("OVER", "UNDER")
    if (offer.get("side_a"), offer.get("side_b")) != (a, b):
        return "NO_TWO_SIDED_PRICE"
    try:
        pa, pb = _price(offer["price_a"]), _price(offer["price_b"])
    except (KeyError, TypeError, ValueError):
        return "NO_TWO_SIDED_PRICE"
    if main_quote_sanity(pa, pb):
        return "NO_TWO_SIDED_PRICE"
    state = engine.pl.get(int(pid))
    if not state or engine.season != int(game["season"]) or state["team_id"] != int(tid) or C.tnorm(state["team"]) != C.tnorm(offer["team"]):
        return "NO_CURRENT_SEASON_TEAM_HISTORY"
    if C.excluded(state.get("team")) or C.excluded(offer.get("team"), offer.get("opponent")):
        return "OWNER_EXCLUDED"
    try:
        p = engine.project(int(pid), int(opponent))
    except C.NoData:
        return "NO_PLAYER_HISTORY"
    if market in C.BINARY:
        dd, td = C.joint_binary(p["mu"], engine.p)
        over = dd if market == "double_double" else td
        under, push = 1 - over, 0
    else:
        over, under, push = C.p_over(line, p["mu"][market], engine.p["r"][market])
        row["cp1_mean"] = p["mu"][market]
    row.update(p_over=over, p_under=under, p_push=push, side_a=a, side_b=b, availability="OPERATOR_DECLARED",
               dk_event_id=offer["dk_event_id"], dk_player_id=offer["dk_player_id"],
               captured_utc=offer["captured_utc"], tipoff_utc=game["tipoff_utc"])
    return "SHADOW_PROJECTED"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("card", "offers", "receipt", "history", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    result = run(args.card.read_bytes(), args.offers.read_bytes(), json.loads(args.receipt.read_bytes()), args.history)
    fd = os.open(args.out, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(result, f, sort_keys=True, allow_nan=False)


if __name__ == "__main__":
    main()
