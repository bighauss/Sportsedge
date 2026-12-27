"""SportsEdge pre-game prediction log + calibration audit.

Logging/audit only. Does NOT change any model formula, weight, threshold or rule.

Every "run it" should call log_run(rows) BEFORE games start: one row per priced side.
Row fields: ts_utc, sport, game, start_utc, market, pick, price_american, model_p, market_p_novig
Later: grade(game, pick, result, start_utc=...) with result in {W, L, P}; recorded grades are final.
Audit: python ledger/prediction_log.py audit   (uses only rows logged before start_utc)
CLV is intentionally not used (Isaac removed it).
"""
import csv, math, os, re, sys
from datetime import datetime, timezone

PATH = os.path.join(os.path.dirname(__file__), "prediction_log.csv")
FIELDS = ["ts_utc", "sport", "game", "start_utc", "market", "pick",
          "price_american", "model_p", "market_p_novig", "result"]


def _read():
    if not os.path.exists(PATH):
        return []
    with open(PATH, newline="") as f:
        return list(csv.DictReader(f))


def _write(rows):
    with open(PATH, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)


_AMERICAN = re.compile(r"[+-]?[0-9]{3,6}(?:\.0+)?")


def _american(price):
    """Strict American price: |price| >= 100, finite, ASCII digits; refuses bool/None/0/+-50/NaN (GROK-PROJ-D2)."""
    if isinstance(price, bool) or price is None:
        raise ValueError("AMERICAN_PRICE_INVALID")
    if isinstance(price, (int, float)):
        p = float(price)
    else:
        t = str(price).strip()
        if not _AMERICAN.fullmatch(t):
            raise ValueError("AMERICAN_PRICE_INVALID")
        p = float(t)
    if not math.isfinite(p) or abs(p) < 100 or abs(p) > 100000:
        raise ValueError("AMERICAN_PRICE_INVALID")
    return p


def novig_two_way(price_a, price_b):
    """No-vig probability of side A from two American prices."""
    def imp(p):
        p = _american(p)
        return 100 / (p + 100) if p > 0 else -p / (-p + 100)
    a, b = imp(price_a), imp(price_b)
    return a / (a + b)


def _utc(value):
    """Timezone-aware ISO-8601 -> aware datetime; None if naive/unparseable (GROK-PROJ-D3)."""
    try:
        t = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo is not None else None


def _pregame(r):
    ts, start = _utc(r.get("ts_utc")), _utc(r.get("start_utc"))
    return ts is not None and start is not None and ts < start


def log_run(new_rows):
    rows = _read()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for r in new_rows:
        r = {k: r.get(k, "") for k in FIELDS}
        r["ts_utc"] = r["ts_utc"] or now
        r["result"] = ""
        rows.append(r)
    _write(rows)


def grade(game, pick, result, market=None, start_utc=None):
    """Grade the matching ungraded rows; returns how many. A recorded grade is never changed, and a
    game text that matches two start times (a rematch) needs start_utc."""
    if result not in ("W", "L", "P"):
        raise ValueError("RESULT_INVALID")
    rows = _read()
    hit = [r for r in rows if r["game"] == game and r["pick"] == pick and (market is None or r["market"] == market)
           and (start_utc is None or r["start_utc"] == start_utc)]
    if len({r["start_utc"] for r in hit}) > 1:
        raise ValueError("AMBIGUOUS_GAME: several start times match; pass start_utc")
    if any(r["result"] not in ("", result) for r in hit):
        raise ValueError("ALREADY_GRADED: a recorded grade is not changed")
    todo = [r for r in hit if not r["result"]]
    for r in todo:
        r["result"] = result
    if todo:
        _write(rows)
    return len(todo)


def _profit(price, res):
    p = _american(price)
    if res == "P":
        return 0.0
    if res == "L":
        return -1.0
    return p / 100 if p > 0 else 100 / -p


def audit(rows=None, edges=(0.0, 0.02, 0.05, 0.10, 1.0)):
    rows = rows if rows is not None else _read()
    clean = [r for r in rows if r["result"] in ("W", "L")
             and _pregame(r)]  # pre-game only, compared as aware datetimes
    print(f"graded pre-game rows: {len(clean)}")
    for lo, hi in zip(edges, edges[1:]):
        b = [r for r in clean if lo <= float(r["model_p"]) - float(r["market_p_novig"]) < hi]
        if not b:
            continue
        n = len(b)
        y = [1.0 if r["result"] == "W" else 0.0 for r in b]
        mp = [float(r["model_p"]) for r in b]
        kp = [float(r["market_p_novig"]) for r in b]
        brier_m = sum((p - o) ** 2 for p, o in zip(mp, y)) / n
        brier_k = sum((p - o) ** 2 for p, o in zip(kp, y)) / n
        ll = lambda ps: -sum(o * math.log(max(p, 1e-6)) + (1 - o) * math.log(max(1 - p, 1e-6))
                             for p, o in zip(ps, y)) / n
        roi = sum(_profit(r["price_american"], r["result"]) for r in b) / n
        flag = "  SMALL SAMPLE" if n < 50 else ""
        print(f"edge {lo:.0%}-{hi:.0%}: n={n} model={sum(mp)/n:.3f} actual={sum(y)/n:.3f} "
              f"mkt={sum(kp)/n:.3f} ROI={roi:+.1%} Brier m/k={brier_m:.4f}/{brier_k:.4f} "
              f"LL m/k={ll(mp):.4f}/{ll(kp):.4f}{flag}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "audit":
        audit()
    else:
        print(__doc__)
