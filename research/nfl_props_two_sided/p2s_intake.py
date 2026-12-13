"""P2S-1 intake (TEST_PLAN.md). PAPER / 0u. The frozen runner is not edited.

Reads Muse's two-sided capture file (player,team,game,market,line,over_price,under_price,capture_time_ct,book)
and returns:
  board_props: the Over side as frozen-runner props (Over X.5 -> rung "X+1+" at the over price);
  paired:      rows with the frozen one-sided anchor and the two-sided no-vig anchor, for P2S-1 scoring;
  rejected:    (row index, reason) for every row that does not enter, never dropped silently;
  no_model:    counts of captured families the frozen runner has no model for.
The file carries DK prices: read and write it only on a private path.
"""
import csv
import io
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "models" / "nfl"))
import runit_ledger as L  # noqa: E402

COLUMNS = ["player", "team", "game", "market", "line", "over_price", "under_price", "capture_time_ct", "book"]
CT = ZoneInfo("America/Chicago")
MARKET_FILE = {  # capture names -> frozen runner file code
    "Pass Yds": "8.03.30", "Passing Yards": "8.03.30",
    "Rec Yds": "8.03.35", "Receiving Yards": "8.03.35",
    "Rush Yds": "8.03.40", "Rushing Yards": "8.03.40",
    "Receptions": "8.03.46",
    "Pass TDs": "8.03.53", "Passing TDs": "8.03.53", "Passing Touchdowns": "8.03.53",
    "Rush+Rec Yds": "8.03.59", "Rushing + Receiving Yards": "8.03.59", "Rush + Rec Yds": "8.03.59",
}
NO_MODEL = {"Pass Attempts", "Passing Attempts", "Pass Completions", "Passing Completions",
            "Anytime TD", "Anytime Touchdown", "Anytime TD Scorer"}
NV_SUM = (1.00, 1.15)        # imp(over)+imp(under) must lie in (1.00, 1.15]


class Blocked(ValueError):
    pass


def _price(v):
    try:
        p = int(str(v).strip())
    except ValueError:
        return None
    return p if (p <= -100 or p >= 100) else None


def _utc(text):
    t = str(text).strip()
    try:
        d = datetime.fromisoformat(t)
    except ValueError:
        return None
    d = d.replace(tzinfo=CT) if d.tzinfo is None else d
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def intake(raw, kickoffs_utc):
    """kickoffs_utc: {'AWAY@HOME': 'YYYY-MM-DDTHH:MM:SSZ'} from the verified slate."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError as exc:
        raise Blocked("P2S_FILE_NOT_UTF8") from exc
    rd = csv.reader(io.StringIO(text))
    if next(rd, None) != COLUMNS:
        raise Blocked("P2S_HEADER_INVALID")
    rejected, no_model, cand = [], Counter(), []
    for i, r in enumerate(rd, 1):
        if not r:
            continue
        if len(r) != len(COLUMNS):
            rejected.append((i, "ROW_SHAPE")); continue
        x = dict(zip(COLUMNS, (c.strip() for c in r)))
        if x["book"] != "DK":
            rejected.append((i, "BOOK_NOT_DK")); continue
        if x["market"] in NO_MODEL:
            no_model[x["market"]] += 1; rejected.append((i, "NO_MODEL:" + x["market"])); continue
        if x["market"] not in MARKET_FILE:
            rejected.append((i, "UNKNOWN_MARKET:" + x["market"])); continue
        o, u = _price(x["over_price"]), _price(x["under_price"])
        if o is None or u is None:
            rejected.append((i, "INVALID_PRICE")); continue
        s = L.imp(o) + L.imp(u)
        if not NV_SUM[0] < s <= NV_SUM[1]:
            rejected.append((i, "QUOTE_INSANE")); continue
        try:
            line = float(x["line"])
        except ValueError:
            line = float("nan")
        if not math.isfinite(line) or line <= 0 or line - math.floor(line) != 0.5:
            rejected.append((i, "LINE_NOT_HALF_POINT")); continue
        away, _, home = (t.strip() for t in x["game"].partition("@"))
        gm = f"{away}@{home}"
        if gm not in kickoffs_utc:
            rejected.append((i, "GAME_NOT_ON_SLATE")); continue
        cap = _utc(x["capture_time_ct"])
        if cap is None:
            rejected.append((i, "INVALID_CAPTURE_TIME")); continue
        if cap >= kickoffs_utc[gm]:
            rejected.append((i, "POST_KICKOFF")); continue
        cand.append((i, (gm, x["player"], MARKET_FILE[x["market"]], line, cap), (o, u), x))
    groups = {}
    for c in cand:
        groups.setdefault(c[1], []).append(c)
    board, paired = [], []
    for key, cs in groups.items():
        if len({c[2] for c in cs}) > 1:
            rejected += [(c[0], "CONFLICTING_DUPLICATE") for c in cs]; continue
        rejected += [(c[0], "DUPLICATE_IDENTICAL") for c in cs[1:]]
        i, (gm, player, f, line, cap), (o, u), x = cs[0]
        away, home = gm.split("@")
        board.append({"book": "DK", "file": f, "game": [away, home], "player": player,
                      "line": int(line + 0.5), "odds": o})
        paired.append({"row": i, "game": gm, "player": player, "file": f, "line": line, "rung": int(line + 0.5),
                       "over_price": o, "under_price": u, "capture_utc": cap,
                       "pm_1sided": min(.97, L.imp(o) / L.ONE_SIDED_VIG), "pm_2sided": L.nv(o, u)[0]})
    rejected.sort()
    return {"board_props": board, "paired": paired, "rejected": rejected, "no_model": dict(no_model)}


def scoring_window(paired, kickoffs_utc):
    """TEST_PLAN: per game, the last capture strictly before kickoff (fixed before any data)."""
    last = {}
    for p in paired:
        if p["capture_utc"] < kickoffs_utc[p["game"]]:
            last[p["game"]] = max(last.get(p["game"], ""), p["capture_utc"])
    return [p for p in paired if p["capture_utc"] == last.get(p["game"])]


def p2s_prop_row(x, gm, proj, market_total, pm):
    """Frozen runit_ledger.prop_row with the market probability `pm` supplied (P2S-1's one substitution).
    With pm = min(.97, imp/ONE_SIDED_VIG) it reproduces the frozen row exactly (tested)."""
    name, cv, el, kind = L.PROP_MARKETS[x["file"]]
    ap, hp = proj
    k = x["line"]
    lo, hi = 0.01, 600
    for _ in range(80):
        m = (lo + hi) / 2
        q = L.pois_ge(m, k) if kind == "p" else 1 - L.N.cdf((k - 0.5 - m) / (cv * m))
        lo, hi = (m, hi) if q < pm else (lo, m)
    r_ = (ap + hp) / market_total
    mm = m * (1 + el * (r_ - 1))
    pmod = L.pois_ge(mm, k) if kind == "p" else 1 - L.N.cdf((k - 0.5 - mm) / (cv * mm))
    d = L.dec(x["odds"])
    row = L._row(gm, name, f"{x['player']} {k}+ {name}", x["odds"], pmod, 0, pm,
                 f"proj {mm:.1f}", kind="prop", model_mean=mm, market_mean=m, line=k,
                 scaling="whole_game_total_ratio", vig_basis="P2S1_two_sided_no_vig")
    row["raw_ev"] = pmod * d - 1
    row["blended_ev"] = (L.BLEND_MODEL * pmod + (1 - L.BLEND_MODEL) * pm) * d - 1
    if mm < k - 0.5:
        row["status"] = "filtered_contradicts_projection"
        row["reject_reason"] = f"model mean {mm:.3f} below line-0.5 {k - 0.5}"
    return row
