"""Track record: a market family's grade must EARN its score from closing-line results.

PAPER / 0u / UNVALIDATED. This only rescales the EV of card lines from
research/leans/every_market.py; it never proves a market wins.

PRIMARY metric (tags): close EV = p_close * decimal(odds_placed) - 1, where p_close is the no-vig
(multiplicative de-vig of BOTH DK close prices) probability of the bet's side at the bet's line
(grade_card.py stores it; on a moved spread/total it is shifted with a Normal margin/total SD).
This is "close-implied EV" as in the Betfair-CLV-Harness METHODOLOGY 3.2 (read, not copied).
SECONDARY: raw price ratio clv = decimal(placed)/decimal(close) - 1 (keeps DK's vig), same line only.

Denominators: n counts every bet of a (sport, market_family). n_with_close counts bets with a close EV
(moved lines included); n_unmoved is the same-line subset, reported separately. Every bet without a
close EV is counted in exclusions by reason (close_ev_reason, else close_reason, else NO_CLOSE; VOID).
Results W/L/P/VOID; VOID (no action, e.g. a DK prop no-play) is never a loss: 0 units, no close EV.

Inference: bootstrap resamples whole SLATES (UTC date of placed_utc; NFL: the Wednesday-anchored UTC
week of placed_utc - 12h, so Thu..Mon of one NFL week is one cluster), not single bets, because bets on
one slate share news and line moves. Tags are evaluated only at preregistered looks LOOKS, on the first
`look` bets with a close EV (in placed order), with a Bonferroni-adjusted two-sided level
ALPHA / (cells * len(LOOKS)); cells = the (sport, family) cells of the same table with >= MIN_N.
Between looks a family keeps the tag of its last look. market_family is normalised (whitespace, case;
"ML" = "Moneyline"; "<team> TT"/"<team> Team Total" = "Team Total", first-half variants "1H Team Total").
"""
from datetime import datetime, timedelta, timezone
import math
import random
import re

# --- Fixed constants. Set 2026-12-26 BEFORE any graded result existed (ledger empty); do not tune on outcomes. ---
LOOKS = (50, 100, 200, 400, 800)  # preregistered looks: a tag can change only when n_with_close reaches one
MIN_N = LOOKS[0]        # bets WITH a close EV; below this a family is "new" (PREREG_LEAN3: n >= 50 with closes)
ALPHA = 0.05            # family-wise, Bonferroni-split over evaluated cells x len(LOOKS)
FACTOR_PROVEN = 1.25    # adjusted CI lower bound of mean close EV > 0
FACTOR_RETIRED = 0.0    # adjusted CI upper bound of mean close EV < 0 -> no bet
FACTOR_NEUTRAL = 1.0    # "new" and "unproven"
BOOT_SEED = 20261226
BOOT_RESAMPLES = 10000  # enough resamples for Bonferroni tails (alpha/2 per tail ~ 0.0005-0.005)
CI_LEVEL = 0.95         # default level of bootstrap_ci only; tags use the adjusted level
RETIRED_CALL = "NO BET: market retired by track record"


def _dec(a):
    a = float(a)
    if not math.isfinite(a) or -100 < a < 100:
        raise ValueError("BAD_AMERICAN_ODDS")
    return 1 + (a / 100 if a > 0 else 100 / -a)


def _utc(t):
    if isinstance(t, str):
        t = datetime.fromisoformat(t.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("NAIVE_TIMESTAMP")
    return t


def clv(odds_placed, odds_close):
    """decimal(placed)/decimal(close) - 1; None when NO_CLOSE."""
    if odds_close is None:
        return None
    return _dec(odds_placed) / _dec(odds_close) - 1


def close_ev(odds_placed, p_close):
    """p_close * decimal(placed) - 1 (no-vig close-implied EV); None without a no-vig close probability."""
    if p_close is None:
        return None
    p = float(p_close)
    if not 0 < p < 1:
        raise ValueError("BAD_P_CLOSE")
    return p * _dec(odds_placed) - 1


def slate_key(sport, placed_utc):
    """Bootstrap cluster: UTC date of placed_utc; NFL: Wednesday-anchored UTC week of (placed_utc - 12h)."""
    t = _utc(placed_utc).astimezone(timezone.utc)
    if sport == "NFL":
        d = (t - timedelta(hours=12)).date()
        return f"NFL:wk{d - timedelta(days=(d.weekday() - 2) % 7)}"
    return f"{sport}:{t.date()}"


from every_market import INVENTORY, grade  # same grade as the card (30/70 blended EV)

_CANON = {f.casefold(): f for fams in INVENTORY.values() for f in fams}
_CANON.update({"ml": "Moneyline", "moneyline": "Moneyline", "1h moneyline": "1H ML"})
_TT = re.compile(r"\b(tt|team total)\b", re.I)
_FIRST_HALF = re.compile(r"\b(1h|1st half|first half)\b", re.I)


def family(f):
    """Canonical market family: whitespace collapsed; inventory names matched case-insensitively; ML = Moneyline;
    any '<team> TT' / 'Team Total' name is 'Team Total', with a first-half token '1H Team Total'."""
    f = " ".join(str(f).split())
    if f.casefold() not in _CANON and _TT.search(f):
        return "1H Team Total" if _FIRST_HALF.search(f) else "Team Total"
    return _CANON.get(f.casefold(), f)


def bootstrap_ci(xs, seed=BOOT_SEED, b=BOOT_RESAMPLES, level=CI_LEVEL, clusters=None):
    """Percentile bootstrap CI of the mean. Deterministic for a fixed seed.
    clusters (parallel to xs): resample whole clusters with replacement; mean = sum / count of the drawn values.
    Without clusters each value is its own cluster. None if < 2 clusters."""
    keys = list(range(len(xs))) if clusters is None else list(clusters)
    if len(keys) != len(xs):
        raise ValueError("CLUSTERS_LENGTH")
    grp = {}
    for k, x in zip(keys, xs):
        s, c = grp.get(k, (0.0, 0))
        grp[k] = (s + x, c + 1)
    cells = [grp[k] for k in sorted(grp, key=str)]
    if len(cells) < 2:
        return None
    rng, g = random.Random(seed), len(cells)
    means = []
    for _ in range(b):
        s = c = 0
        for _ in range(g):
            cs, cc = cells[rng.randrange(g)]
            s, c = s + cs, c + cc
        means.append(s / c)
    means.sort()
    a = (1 - level) / 2
    return means[int(a * b)], means[min(b - 1, int((1 - a) * b))]


def _look(n):
    return max((k for k in LOOKS if k <= n), default=None)


def _tag(n, ci):
    if n < MIN_N:
        return FACTOR_NEUTRAL, "new"
    if ci is not None and ci[0] > 0:
        return FACTOR_PROVEN, "proven"
    if ci is not None and ci[1] < 0:
        return FACTOR_RETIRED, "retired"
    return FACTOR_NEUTRAL, "unproven"


def _mean(xs):
    return sum(xs) / len(xs) if xs else None


def build_table(history):
    """Per (sport, market_family): n, n_with_close (close EV), n_unmoved, no_close, exclusions{reason: count},
    mean_close_ev, mean_close_ev_unmoved, mean_clv (raw ratio, same line), look, alpha, ci (adjusted, at look),
    clusters, W/L/P/V, pending, units, factor, tag."""
    groups = {}
    for b in history:
        if b.get("result") not in ("W", "L", "P", "VOID", None):
            raise ValueError("BAD_RESULT")
        groups.setdefault((b["sport"], family(b["market_family"])), []).append(b)
    stats = {}
    for key, bets in groups.items():
        ev, unmoved, excl = [], [], {}
        for b in bets:
            e = None if b.get("result") == "VOID" else close_ev(b["odds_placed"], b.get("p_close"))
            if e is None:
                why = "VOID" if b.get("result") == "VOID" else (
                    b.get("close_ev_reason") or b.get("close_reason") or "NO_CLOSE")
                excl[why] = excl.get(why, 0) + 1
                continue
            ev.append((_utc(b["placed_utc"]), str(b.get("line_id", "")), e, slate_key(key[0], b["placed_utc"])))
            if b.get("close_reason") is None:
                unmoved.append(e)
        ev.sort(key=lambda t: (t[0], t[1]))
        cl = [c for c in (clv(b["odds_placed"], b.get("odds_close")) for b in bets if b.get("result") != "VOID")
              if c is not None]
        stats[key] = (bets, ev, unmoved, excl, cl)
    cells = sum(1 for _, ev, *_ in stats.values() if len(ev) >= MIN_N)
    table = {}
    for key, (bets, ev, unmoved, excl, cl) in stats.items():
        look = _look(len(ev))
        alpha = ALPHA / (cells * len(LOOKS)) if look else None
        used = ev[:look] if look else ev
        ci = bootstrap_ci([t[2] for t in used], level=1 - alpha, clusters=[t[3] for t in used]) if look else None
        factor, tag = _tag(len(ev), ci)
        res = [b.get("result") for b in bets]
        units = sum(_dec(b["odds_placed"]) - 1 if b["result"] == "W" else -1.0 if b["result"] == "L" else 0.0
                    for b in bets if b.get("result") is not None)
        table[key] = dict(n=len(bets), n_with_close=len(ev), n_unmoved=len(unmoved), no_close=len(bets) - len(ev),
                          exclusions=excl, mean_close_ev=_mean([t[2] for t in ev]),
                          mean_close_ev_unmoved=_mean(unmoved), mean_clv=_mean(cl), look=look, alpha=alpha, ci=ci,
                          clusters=len({t[3] for t in used}),
                          W=res.count("W"), L=res.count("L"), P=res.count("P"), V=res.count("VOID"),
                          pending=res.count(None), units=units, factor=factor, tag=tag)
    return table


def table_asof(history, asof_utc):
    """No look-ahead: only bets whose close/result were known strictly before asof_utc.
    A graded bet (result set) counts only if its settled_utc (when its close and result were known) < asof;
    a graded bet without settled_utc raises MISSING_SETTLED_UTC (no placed_utc fallback: its result may have
    been learned after asof). A pending bet (result None) needs no settled_utc and counts as pending."""
    asof = _utc(asof_utc)
    for b in history:
        if b.get("result") is not None and not str(b.get("settled_utc") or "").strip():
            raise ValueError(f"MISSING_SETTLED_UTC {b.get('line_id', '')}")
    return build_table([b for b in history if _utc(b["placed_utc"]) < asof
                        and (b.get("settled_utc") is None or _utc(b["settled_utc"]) < asof)])


def adjust(card_line, table):
    """card_line needs sport, ev_blend (the card's 30/70 blended EV) and market_family (falls back to market).
    Returns a new dict. The factor scales the GRADE only; BET/NO BET stays the runners' rule, except that
    a retired family is no bet. A family absent from the table is "new" (factor 1.0)."""
    fam = family(card_line.get("market_family") or card_line["market"])
    row = table.get((card_line["sport"], fam)) or next(
        (v for (s, f), v in table.items() if s == card_line["sport"] and family(f).casefold() == fam.casefold()), None)
    factor, tag = (row["factor"], row["tag"]) if row else (FACTOR_NEUTRAL, "new")
    out = dict(card_line, track_tag=tag, track_factor=factor, ev_adj=card_line["ev_blend"] * factor)
    if tag == "retired":
        out.update(call=RETIRED_CALL, grade=None, icon=None)
        return out
    out["grade"], out["icon"] = grade(out["ev_adj"])
    return out
