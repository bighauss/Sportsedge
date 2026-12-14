"""Offline Muse receipt and private checkout preflight for NFL/CBB.

No capture collection, publication, market normalization, model execution or
certification. A byte match is not source authentication or owner approval.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import io
import os
from pathlib import Path
import re
import subprocess

from sportsedge.control_center import _utc
from sportsedge.control_center_pipeline import PIPELINES

_REQUIRED = {"game", "market", "team", "player", "line", "over_price", "under_price"}
_SPORTS = {"NFL", "CBB"}
_MAIN = {
    "Spread": "Spread", "Game Spread": "Spread", "Total": "Total", "Game Total": "Total",
    "Moneyline": "Moneyline", "Game Moneyline": "Moneyline", "Team Total": "Team Total",
    "1H Spread": "1H Spread", "1H Total": "1H Total", "1H Moneyline": "1H Moneyline",
    "1H Team Total": "1H Team Total",
}
_NUMERIC = (set(_MAIN) - {"Moneyline", "Game Moneyline", "1H Moneyline"}) | {
    "Alt Spread", "Alt Total", "Alt Team Total",
}


class CaptureError(ValueError):
    """Only fixed codes; never expose raw capture, source path or Git output."""


def _require(condition, code):
    if not condition:
        raise CaptureError(code)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _digest(value, width=64):
    return isinstance(value, str) and re.fullmatch(f"[0-9a-f]{{{width}}}", value) is not None


def _clock(value):
    try:
        return _utc(value)
    except (ValueError, TypeError, OverflowError):
        raise CaptureError("UTC_CLOCK_INVALID") from None


@dataclass(frozen=True)
class CaptureReceipt:
    sport: str
    book: str
    sha256: str
    byte_count: int
    row_count: int
    capture_start_utc: str
    capture_end_utc: str
    posted_utc: str
    orientation: str

    def __post_init__(self):
        _require(isinstance(self.sport,str) and self.sport in _SPORTS and self.book == "DK",
                 "CAPTURE_SOURCE_UNSUPPORTED")
        _require(self.orientation=="HOME_SPREAD_HOME_FIRST_TOTAL_OVER_FIRST",
                 "CAPTURE_ORIENTATION_UNVERIFIED")
        _require(_digest(self.sha256) and type(self.byte_count) is int and self.byte_count > 0
                 and type(self.row_count) is int and self.row_count >= 0, "RECEIPT_INVALID")
        for k in ("capture_start_utc", "capture_end_utc", "posted_utc"):
            object.__setattr__(self, k, _clock(getattr(self,k)))
        _require(self.capture_start_utc <= self.capture_end_utc <= self.posted_utc,
                 "RECEIPT_CLOCK_ORDER_INVALID")


@dataclass(frozen=True)
class EventBinding:
    """Caller-supplied exact capture label crosswalk to an independently verified schedule."""
    event_id: str
    away: str
    home: str
    kickoff_utc: str

    def __post_init__(self):
        _require(all(isinstance(v,str) and v and v==v.strip() for v in
                     (self.event_id,self.away,self.home)) and self.home!=self.away
                 and "@" not in self.away and "@" not in self.home, "SCHEDULE_BINDING_INVALID")
        object.__setattr__(self,"kickoff_utc",_clock(self.kickoff_utc))


def _rows(raw):
    _require(b"\x00" not in raw,"CAPTURE_CSV_INVALID")
    try:
        reader=csv.reader(io.StringIO(raw.decode("utf-8-sig"),newline=""),strict=True)
        header=next(reader,[])
        _require(len(header)==len(set(header)) and set(header)>=_REQUIRED
                 and all(h and h==h.strip() for h in header), "CAPTURE_HEADER_INVALID")
        rows=[]
        for fields in reader:
            _require(len(fields)==len(header), "CAPTURE_ROW_WIDTH_INVALID")
            rows.append(dict(zip(header,fields)))
        return rows
    except (UnicodeError,csv.Error):
        raise CaptureError("CAPTURE_CSV_INVALID") from None


def _price(value):
    # A missing quote is distinct from malformed odds; don't coerce floats or unicode digits.
    if not value:
        return True
    return bool(re.fullmatch(r"[+-]?[0-9]{1,9}",value)) and abs(int(value))>=100


def _pair(game):
    parts=game.split("@")
    if len(parts)!=2:
        return None
    a,h=(p.strip() for p in parts)
    return (a,h) if a and h and a!=h else None


def _family_is_half(label):
    return _MAIN[label].startswith("1H ")


def _slot(event,row):
    label=row["market"].strip()
    family=_MAIN.get(label,label)
    line=row["line"].strip()
    # Only primary game/period markets share a slot across moved lines. Unknown
    # or ladder markets retain their line; do not silently choose a "main" rung.
    if label in _MAIN:
        team=row["team"].strip() if "Team Total" in family else ""
        return (event.event_id,family,team,"","","")
    elif re.fullmatch(r"[+-]?[0-9]{1,9}(?:\.[0-9]{1,6})?",line):
        line=str(Decimal(line).normalize()) if Decimal(line) else "0"
    return (event.event_id,family,row["team"].strip(),row["player"].strip(),
            line,row.get("period","").strip())


def preflight(raw: bytes, receipt: CaptureReceipt, events: list[EventBinding], asof_utc: str):
    """Return hashes/counts/row dispositions only; do not emit a native board.

    The caller must independently verify the receipt author, publication clock
    and schedule/crosswalk. This only checks their supplied evidence for
    consistency. No new capture or pregame publication after kickoff.
    """
    _require(isinstance(raw,bytes) and len(raw)==receipt.byte_count
             and _sha(raw)==receipt.sha256,"CAPTURE_BYTES_MISMATCH")
    cutoff=_clock(asof_utc)
    _require(receipt.posted_utc<=cutoff,"RECEIPT_NOT_YET_OBSERVED")
    rows=_rows(raw)
    _require(len(rows)==receipt.row_count,"CAPTURE_ROW_COUNT_MISMATCH")
    by_pair=defaultdict(list)
    by_id=Counter(e.event_id for e in events)
    for e in events:
        by_pair[(e.away,e.home)].append(e)
    decisions=[]
    slots=defaultdict(list)
    upper_bound_only=0

    for index,row in enumerate(rows):
        stamps=row.get("captured_utc","").strip()
        if not stamps:
            upper_bound_only+=1
        event_hits=by_pair.get(_pair(row["game"]),[])
        event=(event_hits[0] if len(event_hits)==1 and by_id[event_hits[0].event_id]==1 else None)
        # Include structurally recognizable invalid quotes in duplicate census:
        # malformed/partial duplicate must not let another copy win by default.
        if event is not None and row["market"].strip():
            slots[_slot(event,row)].append(index)
        if row.get("book","").strip() not in ("","DK","DraftKings"):
            status="BOOK_MISMATCH"
        elif event is None:
            status="EVENT_IDENTITY_UNVERIFIED"
        elif receipt.posted_utc>=event.kickoff_utc:
            status="RECEIPT_NOT_PREGAME"
        elif cutoff>=event.kickoff_utc:
            status="EVENT_STARTED"
        else:
            stamp_error=False
            if stamps:
                try:
                    stamp=_clock(stamps)
                    stamp_error=not receipt.capture_start_utc<=stamp<=receipt.capture_end_utc
                except CaptureError:
                    stamp_error=True
            o,u=row["over_price"].strip(),row["under_price"].strip()
            label=row["market"].strip()
            line=row["line"].strip()
            if stamp_error:
                status="ROW_CLOCK_OUTSIDE_RECEIPT"
            elif not label:
                status="MARKET_IDENTITY_MISSING"
            elif label in _MAIN and row.get("period","").strip() not in (
                    "", "1H" if _family_is_half(label) else "FG"):
                status="PERIOD_IDENTITY_CONFLICT"
            elif label in _MAIN and "Team Total" in label and not row["team"].strip():
                status="TEAM_IDENTITY_MISSING"
            elif receipt.sport=="CBB" and label in ("Alt Spread","Alt Total"):
                status="CBB_ALT_OWNER_SCOPE"
            elif not _price(o) or not _price(u):
                status="PRICE_INVALID"
            elif not o and not u:
                status="NO_PRICE"
            elif label in _NUMERIC and not re.fullmatch(r"[+-]?[0-9]{1,9}(?:\.[0-9]{1,6})?",line):
                status="LINE_INVALID"
            elif not o or not u:
                status="ONE_SIDED_NATIVE_REVIEW"
            else:
                status="READY_FOR_NATIVE_CHECKS"
        decisions.append(status)
    for indices in slots.values():
        if len(indices)>1:
            for i in indices:
                if decisions[i] in ("READY_FOR_NATIVE_CHECKS","ONE_SIDED_NATIVE_REVIEW"):
                    decisions[i]="DUPLICATE_MARKET_SLOT"
    return {"schema":1,"sport":receipt.sport,"raw_sha256":receipt.sha256,
            "raw_bytes":receipt.byte_count,"rows":len(rows),"asof_utc":cutoff,
            "receipt_posted_utc":receipt.posted_utc,"orientation":receipt.orientation,
            "capture_start_utc":receipt.capture_start_utc,
            "capture_end_utc":receipt.capture_end_utc,"row_clock_upper_bound_only":upper_bound_only,
            "counts":dict(Counter(decisions)),
            "row_dispositions":[{"row":i,"status":s} for i,s in enumerate(decisions,1)],
            "status":"BYTE_VERIFIED_SOURCE_UNATTESTED","approval":"PAPER_ONLY_NOT_CERTIFIED"}


def check_checkout(root: Path, sport: str, approved_commit: str, approved_model_sha256: str):
    """Match explicit caller approval pins to a local clean repository; no network.

    This does not discover which commit is approved, authenticate the caller,
    execute a runner, or assert that a future run occurred on these bytes.
    """
    _require(sport in (_SPORTS | {"CFB", "MLB", "PGA"}) and _digest(approved_commit,40)
             and _digest(approved_model_sha256),"APPROVAL_PINS_REQUIRED")
    pipe=PIPELINES[sport]
    try:
        root=Path(root).resolve(strict=True)
        env={"PATH":os.defpath,"LANG":"C","GIT_CONFIG_NOSYSTEM":"1",
             "GIT_CONFIG_GLOBAL":os.devnull,"GIT_OPTIONAL_LOCKS":"0","GIT_TERMINAL_PROMPT":"0"}
        def git(*args):
            return subprocess.run(["git","--no-replace-objects","-c","core.fsmonitor=false",
                                   "-C",str(root),*args],env=env,check=True,
                                  stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30).stdout
        _require(Path(os.fsdecode(git("rev-parse","--show-toplevel").rstrip(b"\n")))==root,
                 "CHECKOUT_ROOT_MISMATCH")
        _require(git("rev-parse","HEAD").strip().decode()==approved_commit,"CHECKOUT_COMMIT_MISMATCH")
        _require(not git("status","--porcelain","--untracked-files=all","--ignore-submodules=none"),
                 "CHECKOUT_DIRTY")
        hashes={}
        for kind,name in (("model",pipe.model),("runner",pipe.runner)):
            p=root/name
            _require(p.resolve(strict=True)==p and p.is_file(),"CHECKOUT_FILE_INVALID")
            current=p.read_bytes()
            _require(current==git("cat-file","blob",approved_commit+":"+name),
                     "CHECKOUT_FILE_DRIFT")
            hashes[kind+"_sha256"]=_sha(current)
        _require(hashes["model_sha256"]==approved_model_sha256,"APPROVED_MODEL_MISMATCH")
    except CaptureError:
        raise
    except (OSError,subprocess.SubprocessError,UnicodeError,ValueError,RuntimeError):
        raise CaptureError("CHECKOUT_UNREADABLE") from None
    return {"sport":sport,"commit_sha":approved_commit,**hashes,
            "status":"MATCHED_CALLER_APPROVAL_PINS","approval":"NOT_INDEPENDENTLY_ATTESTED"}
