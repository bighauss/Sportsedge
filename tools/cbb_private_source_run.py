"""Private CBBD source handoff. Never send the DraftKings board to Actions."""
import argparse
import base64
import csv
import hashlib
import io
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
import urllib.parse
from urllib.request import Request

from models.cbb import cbb_run_it as C
from models.cbb.cbbd_native_score_model import canonical_id
from models.cbb import cbbd_prospective_capture as CAP
from sportsedge.validation import daily_ratings_capture as DR

SCHEMA = "SPORTSEDGE_CBBD_PRIVATE_SOURCE_V1"
NAMES = ("ratings", "season_games", "day_games", "team_boxes", "espn")
MAX_BYTES = 64 * 1024 * 1024

def sha(data):
    return hashlib.sha256(data).hexdigest()

def unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("DUPLICATE_JSON_FIELDS")
        result[k] = v
    return result

def checked_time(raw):
    t = C.parse_z(raw)
    if t.utcoffset() != timedelta(0):
        raise ValueError("NOT_UTC")
    return t

def digest_field(receipt):
    return str(receipt.get("sha256", "")).removeprefix("sha256:")

def pack(season, captured):
    out = {}
    if set(captured) != set(NAMES):
        raise ValueError("SOURCE_SET")
    for name, (data, rec) in captured.items():
        if digest_field(rec) != sha(data):
            raise ValueError("SOURCE_HASH")
        out[name] = {"receipt": rec, "b64": base64.b64encode(data).decode("ascii")}
    return json.dumps({"kind": SCHEMA, "season": season, "sources": out}, sort_keys=True).encode()

def _get_cbbd_raw(url, key):
    """Use the existing bounded, no-redirect CBBD transport for credentialed GETs."""
    if url.split("?", 1)[0] not in (CAP.BASE, C.BOX_URL):
        raise ValueError("CBBD_SOURCE_NOT_APPROVED")
    if not isinstance(key, str) or not key.strip() or "\r" in key or "\n" in key:
        raise ValueError("CBBD_KEY_ABSENT")
    request = Request(url, headers={"Accept": "application/json",
                                    "User-Agent": "SportsEdgeResearchCapture/1.0",
                                    "Authorization": "Bearer " + key}, method="GET")
    raw, content_type, actual_url = CAP._transport(request, CAP.MAX_BODY)
    if actual_url != url or content_type != "application/json" or not 0 < len(raw) <= CAP.MAX_BODY:
        raise ValueError("CBBD_SOURCE_RESPONSE_INVALID")
    if key.encode() in raw:
        raise ValueError("SECRET_ECHO")
    return raw


def capture(root, season):
    now = datetime.now(timezone.utc)
    today = now.astimezone(C.CT).date()
    if season != today.year + (today.month >= 7):
        raise ValueError("SEASON_MISMATCH")
    key = os.environ["CBBD_API_KEY"]
    if not key:
        raise ValueError("CBBD_KEY_ABSENT")
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    rc = DR.capture(root / "ratings", [DR.cbbd_source(season)])
    rec, = rc["receipts"]
    if rec["state"] != "CAPTURED":
        raise ValueError("CBBD_RATINGS_NOT_CAPTURED")
    inputs = {"ratings": ((root / "ratings" / rec["file"]).read_bytes(), rec)}
    start = datetime.combine(today, datetime.min.time(), C.CT).astimezone(timezone.utc)
    dm = CAP.capture_games(season=season, start_utc=C.utcz(start),end_utc=C.utcz(start + timedelta(days=1)),private_dir=root / "today",key=key)
    inputs["day_games"] = (Path(dm["raw_path"]).read_bytes(),
      {"sha256":dm["sha256"],"observed_utc":dm["observed_utc"],"source":"cbbd_games_day"})
    query = {"season":season,"startDateRange":f"{season - 1}-11-01T00:00:00Z"}
    requests = [
      ("season_games", "cbbd_games_season", CAP.BASE, query | {"endDateRange":C.utcz(start)},key),
      ("team_boxes", "cbbd_games_teams", C.BOX_URL, query | {"endDateRange":C.utcz(now)},key),
      ("espn", "espn_scoreboard", C.ESPN_URL, {"dates":today.strftime("%Y%m%d"),"groups":50,"limit":500},None),
    ]
    for name, src, url, params, secret in requests:
        options = {"get": _get_cbbd_raw} if secret is not None else {}
        _, r = C.capture_raw(src, url+"?"+urllib.parse.urlencode(params), root, secret, **options)
        inputs[name] = ((root / f"{src}.raw.json").read_bytes(),r)
    return pack(season,inputs)

def unpack(raw, utc, expected_season):
    if len(raw)>MAX_BYTES:
        raise ValueError("BUNDLE_SIZE")
    doc = json.loads(raw,object_pairs_hook=unique)
    if doc["kind"] != SCHEMA or doc["season"] != expected_season or set(doc["sources"]) != set(NAMES):
        raise ValueError("SOURCE_SET_OR_SEASON")
    out={}
    allowed_src={"ratings":"cbbd_ratings_adjusted","season_games":"cbbd_games_season","day_games":"cbbd_games_day","team_boxes":"cbbd_games_teams","espn":"espn_scoreboard"}
    for name, item in doc["sources"].items():
        rec=item["receipt"]
        if rec["source"]!=allowed_src[name]:
            raise ValueError("SOURCE_IDENTITY")
        observed=checked_time(rec["observed_utc"])
        if not timedelta(0)<=utc-observed<=timedelta(hours=3) or observed.astimezone(C.CT).date()!=utc.astimezone(C.CT).date():
            raise ValueError("SOURCE_CLOCK")
        blob=base64.b64decode(item["b64"],validate=True)
        if digest_field(rec)!=sha(blob) or ("bytes" in rec and rec["bytes"]!=len(blob)):
            raise ValueError("SOURCE_HASH")
        out[name]=(blob,rec)
    return out

def _game_index(raw):
    games = {}
    rows = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(rows, list):
        raise ValueError("CBBD_GAMES_NOT_ARRAY")
    for g in rows:
        gid = canonical_id(g.get("id")) if isinstance(g, dict) else None
        if gid is None:
            raise ValueError("CBBD_GAME_ID_INVALID")
        if gid in games:
            raise ValueError("CBBD_GAME_ID_DUPLICATE")
        games[gid] = g
    return games


def _fixture(g):
    home, away = (canonical_id(g.get(key)) for key in ("homeTeamId", "awayTeamId"))
    if home is None or away is None or home == away:
        return None
    try:
        return home, away, checked_time(g["startDate"])
    except (KeyError, AttributeError, TypeError, ValueError):
        return None


def build_inputs(source):
    """The runner's data arguments from an unpacked bundle (shared with the dispatcher's
    submit path, so both price from identical inputs)."""
    games = _game_index(source["season_games"][0])
    today = _game_index(source["day_games"][0])
    for gid in games.keys() & today.keys():
        historical = _fixture(games[gid])
        if historical is None or historical != _fixture(today[gid]):
            raise ValueError("CBBD_GAME_ID_CONFLICT")
    # Day records take precedence only after proving the same sides and tip.
    games.update(today)
    espn,er=source["espn"]
    ratings,rr=source["ratings"]
    # Finals can use either games response, plus the team-box possessions.
    # The joined history cannot be available before its last input arrives.
    obs = max(checked_time(source[name][1]["observed_utc"])
              for name in ("season_games", "day_games", "team_boxes"))
    return dict(games=list(games.values()), boxes=json.loads(source["team_boxes"][0]),
                observed_utc=C.stamp(obs), ratings_body=ratings, ratings_receipt=rr,
                espn=json.loads(espn), espn_sha=er["sha256"], espn_captured=er["observed_utc"])


def price(raw, work, season, board_path, board_at):
    utc=datetime.now(timezone.utc)
    if checked_time(board_at) > utc:
        raise ValueError("BOARD_CLOCK")
    source=unpack(raw,utc,season)
    with board_path.open(encoding="utf-8-sig",newline="") as f:
        rows=list(csv.DictReader(f))
    card,names,extra=C.build(work=work/"work",season=season,now_utc=utc,**build_inputs(source),
      board_rows=rows,board_captured_utc=board_at,ledger_path=None,totals_order_verified=False)
    return C.render(card,names,extra)

def parse_season(raw):
    """Accept the integer season or the integral decimal emitted by Actions."""
    if not re.fullmatch(r"[1-9][0-9]{3}(?:\.0+)?", raw):
        raise argparse.ArgumentTypeError("season must be a four-digit integer year")
    return int(raw.partition(".")[0])


def main():
    p=argparse.ArgumentParser()
    sub=p.add_subparsers(dest="mode",required=True)
    r=sub.add_parser("capture");r.add_argument("--root",type=Path,required=True);r.add_argument("--out",type=Path,required=True)
    r=sub.add_parser("price")
    for n in ("bundle","board","out"):r.add_argument("--"+n,type=Path,required=True)
    r.add_argument("--board-at",required=True);r.add_argument("--bundle-sha256",required=True)
    for r in sub.choices.values():r.add_argument("--season",type=parse_season,required=True)
    a=p.parse_args()
    os.umask(0o077)
    try:
        if a.mode=="capture":
            with a.out.open("xb") as f:f.write(capture(a.root,a.season))
        else:
            raw=a.bundle.read_bytes()
            if sha(raw)!=a.bundle_sha256:
                raise ValueError("BUNDLE_RECEIPT_HASH")
            a.out.mkdir(mode=0o700,parents=True,exist_ok=False)
            md=price(raw,a.out,a.season,a.board,a.board_at)
            (a.out/"cbb_card.md").write_text(md,encoding="utf-8")
    except Exception as e:
        # Neither provider/error bodies nor board content may enter hosted logs.
        print("BLOCKED",type(e).__name__)
        return 2
    print("CBBD_DATA_CAPTURED" if a.mode=="capture" else "PRIVATE_PAPER_CARD_WRITTEN")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
