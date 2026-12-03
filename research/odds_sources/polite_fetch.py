"""Polite, cached, robots-aware HTTP GET for the odds source investigation.

* Checks robots.txt (urllib.robotparser) for our User-Agent before every URL;
  a disallowed URL is never requested and is logged as ROBOTS_DISALLOWED.
* Throttles per host (default 3 s between requests).
* Caches the verbatim response bytes plus a JSON sidecar (status, headers,
  sha256, local fetch time UTC) under $ODDS_DATA_ROOT/raw/web/<host>/.
* Sends no cookies, credentials or API keys; follows at most normal redirects.
* Every request (including refusals) is appended to fetch_log.jsonl so the
  registry's "tested access" field is evidence-backed.
"""
from __future__ import annotations
import hashlib, json, os, time, urllib.error, urllib.parse, urllib.request, urllib.robotparser
from datetime import datetime, timezone
from pathlib import Path

UA = "SportsEdgeResearch/0.1 (historical odds source audit; low-rate; github.com/bighauss/Sportsedge)"
ROOT = Path(os.environ.get("ODDS_DATA_ROOT", "/workspace/odds_registry/odds_data"))
_last: dict[str, float] = {}
_robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}


def _robots_for(scheme_host: str):
    if scheme_host not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            req = urllib.request.Request(scheme_host + "/robots.txt", headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=20) as r:
                rp.parse(r.read().decode("utf-8", "replace").splitlines())
        except urllib.error.HTTPError as e:
            # 4xx robots => allowed per RFC 9309; 5xx => treat as disallowed
            if 400 <= e.code < 500:
                rp.parse([])
            else:
                rp = None
        except Exception:
            rp = None
        _robots[scheme_host] = rp
    return _robots[scheme_host]


def cache_path(url: str) -> Path:
    p = urllib.parse.urlsplit(url)
    h = hashlib.sha256(url.encode()).hexdigest()[:16]
    tail = (p.path.strip("/").replace("/", "_").replace(".", "-") or "index")[:80]
    return ROOT / "raw" / "web" / p.netloc / f"{tail}__{h}"


def log(entry: dict):
    ROOT.mkdir(parents=True, exist_ok=True)
    with open(ROOT / "fetch_log.jsonl", "a") as f:
        f.write(json.dumps(entry) + "\n")


def get(url: str, delay: float = 3.0, use_cache: bool = True, timeout: int = 30, accept: str | None = None) -> dict:
    """Return dict(status, url, body(bytes|None), path, note)."""
    base = cache_path(url)
    meta_p = base.with_suffix(".meta.json")
    if use_cache and meta_p.exists():
        meta = json.loads(meta_p.read_text())
        body = base.with_suffix(".body").read_bytes() if base.with_suffix(".body").exists() else None
        return {**meta, "body": body, "cached": True}
    p = urllib.parse.urlsplit(url)
    sh = f"{p.scheme}://{p.netloc}"
    rp = _robots_for(sh)
    now = datetime.now(timezone.utc).isoformat()
    if rp is None or not rp.can_fetch(UA, url):
        entry = {"url": url, "status": "ROBOTS_DISALLOWED" if rp else "ROBOTS_UNREADABLE", "fetched_utc": now}
        log(entry)
        return {**entry, "body": None}
    wait = delay - (time.time() - _last.get(p.netloc, 0))
    if wait > 0:
        time.sleep(wait)
    hdr = {"User-Agent": UA}
    if accept:
        hdr["Accept"] = accept
    req = urllib.request.Request(url, headers=hdr)
    status, body, headers = None, None, {}
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            status, body, headers = r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        status, headers = e.code, dict(e.headers or {})
        try:
            body = e.read()
        except Exception:
            body = None
    except Exception as e:  # network error
        status = f"ERROR:{type(e).__name__}:{e}"[:200]
    _last[p.netloc] = time.time()
    base.parent.mkdir(parents=True, exist_ok=True)
    meta = {"url": url, "status": status, "fetched_utc": now,
            "content_type": headers.get("Content-Type"), "bytes": len(body or b""),
            "sha256": hashlib.sha256(body).hexdigest() if body else None,
            "path": str(base.with_suffix(".body"))}
    if body is not None:
        base.with_suffix(".body").write_bytes(body)
    meta_p.write_text(json.dumps(meta, indent=1))
    log({k: meta[k] for k in ("url", "status", "fetched_utc", "bytes", "sha256")})
    return {**meta, "body": body, "cached": False}


if __name__ == "__main__":
    import sys
    for u in sys.argv[1:]:
        r = get(u)
        print(r["status"], r.get("bytes"), r.get("content_type"), u)
