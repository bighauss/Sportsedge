"""Forward-only capture of DraftKings' public betting splits (DK Network page). PAPER / 0u.

Reads the public, server-rendered page only (no hidden endpoints). Original page bytes are kept
privately (0600) with a sha256 receipt; parsed rows carry DK odds, so they are private too.
Nothing here changes a price, a pick or a ledger. Usage:
  python dk_splits.py capture --out PRIVATE_DIR [--league 92483] [--date today]
"""
import argparse, hashlib, html, json, os, re, sys, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path

URL = "https://dknetwork.draftkings.com/draftkings-sportsbook-betting-splits/"
UA = "sportsedge-paper-research (github.com/bighauss/Sportsedge)"
LEAGUES = {"CBB": "92483", "CFB": "87637", "NFL": "88808", "NBA": "42648", "NHL": "42133"}
MAX_PAGES = 20


def sha(b):
    return hashlib.sha256(b).hexdigest()


def _text(fragment):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def _odds(t):
    t = t.replace("−", "-").replace("+", "")
    return int(t) if re.fullmatch(r"-?\d{3,6}", t) and abs(int(t)) >= 100 else None


def money_vs_tickets(handle_pct, bets_pct):
    return handle_pct - bets_pct


def parse(page_bytes):
    s = page_bytes.decode("utf-8", "replace")
    rows, bad = [], []
    for ev in re.split(r'<div class="tb-se[ "]', s)[1:]:
        title = re.search(r"<h5[^>]*>(.*?)</h5>", ev, re.S)
        when = re.search(r'<span class="shrink-0[^"]*">(.*?)</span>', ev, re.S)
        event, start = _text(title.group(1)) if title else None, _text(when.group(1)) if when else None
        for mk in re.split(r'<div class="mb-1 [^"]*text-brand-orange[^"]*">', ev)[1:]:
            market = _text(mk[:mk.find("</div>")])
            pairs = []
            for sd in re.split(r'<div class="tb-sodd[ "]', mk)[1:]:
                sel = re.search(r'tb-slipline[^"]*">(.*?)</div>', sd, re.S)
                cells = re.findall(r"<div>(.*?)(?:<div class=\"tb-progress|</div>)", sd, re.S)
                vals = [_text(c) for c in cells]
                pct = [v for v in vals if re.fullmatch(r"\d{1,3}%", v)]
                odds = next((o for o in map(_odds, vals) if o is not None), None)
                if not (sel and event and odds is not None and len(pct) == 2):
                    bad.append({"event": event, "market": market, "reason": "SPLITS_SIDE_UNPARSED"}); continue
                pairs.append({"event": event, "start_text": start, "market": market, "selection": _text(sel.group(1)),
                              "odds": odds, "handle_pct": int(pct[0][:-1]), "bets_pct": int(pct[1][:-1]), "flags": []})
            if len(pairs) == 2:
                for k, f in (("handle_pct", "HANDLE_PCT_PAIR_NOT_100"), ("bets_pct", "BETS_PCT_PAIR_NOT_100")):
                    if abs(pairs[0][k] + pairs[1][k] - 100) > 1:
                        for p in pairs: p["flags"].append(f)
            rows += pairs
    return rows, bad


def archive(out_dir, pages, *, captured_utc):
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True); os.chmod(out, 0o700)
    rec = {"label": "DK_SPLITS_PRIVATE_PAPER_0U", "captured_utc": captured_utc, "source": URL, "pages": []}
    for i, (url, body) in enumerate(pages, 1):
        name = f"page_{i:02d}.html"
        fd = os.open(out / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(body)
        rec["pages"].append({"file": name, "url": url, "sha256": sha(body), "bytes": len(body)})
    return rec


def capture(out_dir, league="92483", date="today"):
    pages, seen = [], set()
    for n in range(1, MAX_PAGES + 1):
        url = f"{URL}?tb_eg={league}&tb_edate={date}&tb_page={n}"
        body = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60).read()
        rows, _ = parse(body)
        events = {r["event"] for r in rows}
        if not events or events <= seen:
            break
        seen |= events; pages.append((url, body)); time.sleep(1.0)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rec = archive(out_dir, pages, captured_utc=now)
    rows, bad = [], []
    for _, body in pages:
        r, b = parse(body); rows += r; bad += b
    rec.update(league=league, date=date, events=len(seen), rows=len(rows), unparsed=bad)
    for name, obj in (("splits.json", rows), ("receipt.json", rec)):
        fd = os.open(Path(out_dir) / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump(obj, fh, indent=1, sort_keys=True)
    return rec


def main(argv=None):
    a = argparse.ArgumentParser(); sub = a.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("capture"); c.add_argument("--out", required=True)
    c.add_argument("--league", default=LEAGUES["CBB"]); c.add_argument("--date", default="today")
    x = a.parse_args(argv)
    rec = capture(x.out, x.league, x.date)
    print(json.dumps({k: rec[k] for k in ("captured_utc", "league", "date", "events", "rows")} | {"unparsed": len(rec["unparsed"])}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
