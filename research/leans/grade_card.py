"""Grade an every-market card against a DK close and two independent final scores. PAPER / 0u / UNVALIDATED.

Closes the loop for track_record.py: each BET line of a card (every_market.build() output plus top-level
placed_utc, the card's as-of time) becomes one history row with the keys track_record.build_table reads
(sport, market_family, placed_utc, settled_utc, odds_placed, odds_close, result) plus audit fields.

Close CSV (repo DK capture format): player, team, game ("Away @ Home"), market, line, over_price, under_price,
capture_time_ct, observed_utc. Conventions as models/cfb/cfb_dk_csv_intake.py: Spread / 1H Spread line = home
spread, over_price = home, under_price = away; Moneyline / 1H Moneyline over = home, under = away; Total /
1H Total over/under; Team Total: team column, over/under. The latest observed_utc per game/market/team is the
close; two different quotes at the same observed_utc -> CONFLICTING_CLOSE (refused).
  * same side at the same line -> odds_close = that price;
  * line moved -> odds_close None, close_reason LINE_MOVED, close_line (in the pick's terms) and
    line_clv_pts (points the bet beat the close by; spreads/totals/team totals only);
  * no row / blank or bad price -> odds_close None with the reason;
  * close captured at or before placed_utc -> the line is PENDING (CLOSE_BEFORE_PLACED), never graded: the card
    may have been made after DK closed (hindsight). Both result maps must give kickoff_utc (else the line is
    PENDING: NO_KICKOFF / KICKOFF_ONE_SOURCE); given values must agree (KICKOFF_DISAGREE) and be after
    placed_utc (PLACED_AFTER_KICKOFF); both raise.
  * a row for Spread/Total/Moneyline/1H with the team column set is refused (CLOSE_TEAM_ROW): its line may be
    that team's, not the home spread (cfb_dk_csv_intake drops such rows too).
No-vig close (primary CLV, see track_record): p_novig_close = multiplicative de-vig of BOTH close prices for the
pick's side at the close line. p_close = that probability at the BET's line: equal when the line did not move
(close_ev_method SAME_LINE); on a moved full-game Spread/Total it is Phi(Phi^-1(p_novig_close) + line_clv_pts/SD)
with the sport's Normal SD in MOVED_SD (close_ev_method NORMAL_SD; a continuous approximation: no key numbers,
no push mass). Otherwise p_close None and close_ev_reason says why (NO_CLOSE, NO_CLOSE_PRICE, BAD_CLOSE_PRICE,
NO_OTHER_SIDE_PRICE, BAD_CLOSE_LINE, LINE_MOVED_NO_SD).

Results: two JSON maps {game: {home_pts, away_pts, h1_home, h1_away, status, source, fetched_utc, sha256}}.
A game graded only when both sources have it, name different sources, both say status FINAL (any case), and
agree on every score field both give; any disagreement -> DISAGREE (pending); missing in one (or a needed 1H
field missing) -> ONE_SOURCE (pending); status missing or not FINAL in either (postponed, cancelled, in
progress) -> NOT_FINAL (pending: no VOID is inferred, DK postponement rules are not encoded). A score that is
not a non-negative int (bool, float, str, negative) raises RESULT_BAD_SCORE. A 1H ML tie is pending
HALF_ML_TIE_RULE_UNVERIFIED (the DK period-ML tie rule is not verified). Pending lines are returned, never
appended (a later run can settle them).

Fail closed: a pick text that does not match its market's exact every_market format, a team not in the
game, or an unsupported BET market (e.g. 1H Team Total) raises UNKNOWN_PICK_FORMAT / UNKNOWN_TEAM /
UNSUPPORTED_MARKET; nothing is guessed. settled_utc = latest of the close observation and both results'
fetched_utc and must be after placed_utc (SETTLED_BEFORE_PLACED). Each ledger row carries line_id (card
identity) and row_sha256 (content hash); appending a line_id already in the ledger, or reading a ledger row
whose hash does not match, raises and writes nothing.

Usage: grade_card.py card.json close.csv results_a.json results_b.json ledger.jsonl
The ledger holds DK prices: keep it private (never commit it). The printed summary has no per-row prices.
"""
import csv
import hashlib
import json
import os
import re
import sys
from datetime import timezone
from statistics import NormalDist

from every_market import _key, _odds, label as em_label
from track_record import _utc, _dec, clv, close_ev

STAKE = 0.25
# Props are refused (UNSUPPORTED_MARKET). Any future prop grading MUST settle a DK no-play (player inactive /
# no action) as this result -- never "L". track_record counts it as V: 0 units, no close EV.
PROP_NO_PLAY_RESULT = "VOID"
# Normal SD (points) for moved-line probability CLV; frozen repo constants, set 2026-12-26 before any graded result:
#   NFL Spread 13.5   models/nfl/key_number_margin.py SD_MARGIN
#   NFL Total  13.76  models/nfl/game_model_r2/dist.json sd_total_fit_2016_2020 (13.7604, rounded)
#   CFB 15.5 / 15.0   models/cfb/sportsedge_cfb_model.py SD_MARGIN, SD_TOTAL
#   CBB 12.5 / 17.0   models/cbb/cbb_pricing.py DEFAULT_CONFIG sd_margin, sd_total (the CBB card runner's constants)
# Other moved families (1H, Team Total) get no p_close: LINE_MOVED_NO_SD.
MOVED_SD = {("NFL", "Spread"): 13.5, ("NFL", "Total"): 13.76, ("CFB", "Spread"): 15.5, ("CFB", "Total"): 15.0,
            ("CBB", "Spread"): 12.5, ("CBB", "Total"): 17.0}
_PERIOD = re.compile(r"\b(1h|2h|1st|2nd|first|second|half|quarter|q[1-4]|[1-4]q|period)\b", re.I)
NUM = r"[+-]?\d+(?:\.\d+)?"
FAMILY = {"Spread": "Spread", "Total": "Total", "Moneyline": "Moneyline", "ML": "Moneyline",
          "1H Spread": "1H Spread", "1H Total": "1H Total", "1H ML": "1H ML", "1H Moneyline": "1H ML"}
CLOSE_MARKET = {"Spread": "Spread", "Total": "Total", "Moneyline": "Moneyline", "Team Total": "Team Total",
                "1H Spread": "1H Spread", "1H Total": "1H Total", "1H ML": "1H Moneyline"}
PATTERNS = {
    "Spread": rf"(?P<team>.+?) (?P<line>{NUM})",
    "1H Spread": rf"1H (?P<team>.+?) (?P<line>{NUM})",
    "Total": rf"(?P<dir>Over|Under) (?P<line>{NUM})",
    "1H Total": rf"1H (?P<dir>Over|Under) (?P<line>{NUM})",
    "Moneyline": r"(?P<team>.+?) ML",
    "1H ML": r"(?:1H (?P<team>.+?) ML|(?P<team2>.+?) 1H ML)",
    "Team Total": rf"(?P<team>.+?) (?:TT|Team Total) (?P<dir>Over|Under) (?P<line>{NUM})",
}
SCORE_FIELDS = ("home_pts", "away_pts", "h1_home", "h1_away")


def game_key(g):
    return re.sub(r"\s*@\s*", " @ ", " ".join(_key(g).split()))


def _teams(game):
    parts = game_key(game).split(" @ ")
    if len(parts) != 2 or not all(parts) or parts[0].strip().casefold() == parts[1].strip().casefold():
        raise ValueError(f"BAD_GAME_LABEL {game!r}")
    return parts   # away, home


def family(market):
    m = " ".join(_key(market).split())
    if "TT" in m.split() or "Team Total" in m:
        # full-game only: any period token anywhere (1H, First Half, TT 1st Half, Q1, 2H) is refused
        if _PERIOD.search(m) or not re.fullmatch(r"(?:.+ )?(?:TT|Team Total)", m):
            raise ValueError(f"UNSUPPORTED_MARKET {market!r}")
        return "Team Total"
    if m not in FAMILY:
        raise ValueError(f"UNSUPPORTED_MARKET {market!r}")
    return FAMILY[m]


def parse_pick(game, line):
    """-> dict(family, side home/away/None, dir over/under/None, line float/None). Raises, never guesses."""
    fam = family(line["market"])
    text = " ".join(_key(line.get("label") or em_label(line["market"], line["pick"])).split())
    m = re.fullmatch(PATTERNS[fam], text)
    if not m:
        raise ValueError(f"UNKNOWN_PICK_FORMAT {fam}: {text!r}")
    d = m.groupdict()
    team = d.get("team") or d.get("team2")
    away, home = _teams(game)
    side = None
    if team is not None:
        side = {away: "away", home: "home"}.get(team.strip())
        if side is None:
            raise ValueError(f"UNKNOWN_TEAM {team!r} not in {game!r}")
    ln = float(d["line"]) if d.get("line") is not None else None
    if ln is not None and ln * 2 != int(ln * 2):
        raise ValueError(f"UNKNOWN_PICK_FORMAT bad line {text!r}")
    return dict(family=fam, side=side, team=team, dir=d["dir"].lower() if d.get("dir") else None, line=ln)


def load_close(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def close_index(rows):
    """(game, market, team or '') -> latest row by observed_utc. Same-time different quotes are refused."""
    idx = {}
    for r in rows:
        if not (r.get("observed_utc") or "").strip():
            raise ValueError("CLOSE_MISSING_OBSERVED_UTC")
        t = _utc(r["observed_utc"].strip())
        mk, team = " ".join(r["market"].split()), " ".join(_key(r.get("team") or "").split())
        if team and mk in _READ_NO_TEAM:
            raise ValueError(f"CLOSE_TEAM_ROW {mk} {team!r} ({r['game']})")
        k = (game_key(r["game"]), mk, team if mk == "Team Total" else "")
        q = (str(r.get("line", "")).strip(), str(r.get("over_price", "")).strip(), str(r.get("under_price", "")).strip())
        if k in idx:
            t0, q0, _ = idx[k]
            if t == t0 and q != q0:
                raise ValueError(f"CONFLICTING_CLOSE {k}")
            if t <= t0:
                continue
        idx[k] = (t, q, r)
    return idx


_READ_NO_TEAM = {v for v in CLOSE_MARKET.values() if v != "Team Total"}


def _price(text):
    """-> (american odds or None, reason or None)."""
    o = _odds(text) if text else None
    if o is None:
        return None, "NO_CLOSE_PRICE"
    try:
        _dec(o)
    except ValueError:
        return None, "BAD_CLOSE_PRICE"
    return o, None


def match_close(sport, game, p, idx, placed):
    """-> dict(odds_close, close_line, line_clv_pts, close_reason, observed, p_novig_close, p_close,
    close_ev_method, close_ev_reason, sd)."""
    out = dict(odds_close=None, close_line=None, line_clv_pts=None, close_reason=None, observed=None,
               p_novig_close=None, p_close=None, close_ev_method=None, close_ev_reason=None, sd=None)
    k = (game_key(game), CLOSE_MARKET[p["family"]], p["team"].strip() if p["family"] == "Team Total" else "")
    if k not in idx:
        return dict(out, close_reason="NO_CLOSE", close_ev_reason="NO_CLOSE")
    t, (ln, over, under), _ = idx[k]
    if t <= placed:
        return dict(out, close_reason="CLOSE_BEFORE_PLACED", close_ev_reason="CLOSE_BEFORE_PLACED")
    out["observed"] = t
    fam = p["family"]
    mine_home = p["side"] == "home" if fam in ("Spread", "1H Spread", "Moneyline", "1H ML") else p["dir"] == "over"
    price, other = (over, under) if mine_home else (under, over)
    if p["line"] is not None:
        try:
            cl = float(ln.replace("\u2212", "-"))
        except ValueError:
            return dict(out, close_reason="BAD_CLOSE_LINE", close_ev_reason="BAD_CLOSE_LINE")
        if fam in ("Spread", "1H Spread"):
            close_line = cl if p["side"] == "home" else -cl
            line_clv = p["line"] - close_line
        else:
            close_line = cl
            line_clv = (close_line - p["line"]) if p["dir"] == "over" else (p["line"] - close_line)
        out.update(close_line=close_line, line_clv_pts=line_clv + 0.0)   # no -0.0
        if abs(close_line - p["line"]) > 1e-9:
            out["close_reason"] = "LINE_MOVED"
    o, why = _price(price)
    if why:
        return dict(out, close_reason=out["close_reason"] or why, close_ev_reason=why)
    if out["close_reason"] is None:
        out["odds_close"] = o
    o2, why2 = _price(other)
    if why2:
        return dict(out, close_ev_reason="NO_OTHER_SIDE_PRICE")
    q, q2 = 1 / _dec(o), 1 / _dec(o2)
    pn = q / (q + q2)
    out["p_novig_close"] = pn
    if out["close_reason"] is None:
        return dict(out, p_close=pn, close_ev_method="SAME_LINE")
    sd = MOVED_SD.get((sport, fam))
    if sd is None:
        return dict(out, close_ev_reason="LINE_MOVED_NO_SD")
    n = NormalDist()
    return dict(out, p_close=n.cdf(n.inv_cdf(pn) + out["line_clv_pts"] / sd), close_ev_method="NORMAL_SD", sd=sd)


def _find(results, game):
    gk = game_key(game)
    hits = [v for g, v in results.items() if game_key(g) == gk]
    if len(hits) > 1:
        raise ValueError(f"DUPLICATE_RESULT_GAME {game!r}")
    return hits[0] if hits else None


def final_score(game, fam, res_a, res_b):
    """-> (score dict, status, [fetched_utc], [sha256]). status None = gradeable."""
    a, b = _find(res_a, game), _find(res_b, game)
    if a is None or b is None:
        return None, "ONE_SOURCE", [], []
    if str(a.get("source", "")).strip().casefold() == str(b.get("source", "")).strip().casefold():
        return None, "ONE_SOURCE", [], []   # the same source twice is not independent
    if str(a.get("sha256", "")).strip().casefold() == str(b.get("sha256", "")).strip().casefold():
        return None, "ONE_SOURCE", [], []   # the same bytes under two labels are not independent
    if any(str(s.get("status") or "").strip().upper() != "FINAL" for s in (a, b)):
        return None, "NOT_FINAL", [], []
    for s in (a, b):
        for f in SCORE_FIELDS:
            v = s.get(f)
            if v is not None and (type(v) is not int or v < 0):
                raise ValueError(f"RESULT_BAD_SCORE {game} {f}")
    for f in SCORE_FIELDS:
        if a.get(f) is not None and b.get(f) is not None and a[f] != b[f]:
            return None, "DISAGREE", [], []
    need = ("h1_home", "h1_away") if fam.startswith("1H") else ("home_pts", "away_pts")
    if any(a.get(f) is None or b.get(f) is None for f in need):
        return None, "ONE_SOURCE", [], []
    for s in (a, b):
        if not re.fullmatch(r"[0-9a-f]{64}", str(s.get("sha256", ""))):
            raise ValueError("RESULT_MISSING_SHA256")
    return {f: a[f] for f in need}, None, [_utc(a["fetched_utc"]), _utc(b["fetched_utc"])], [a["sha256"], b["sha256"]]


def check_kickoff(game, res_a, res_b, placed):
    """kickoff_utc from the result maps: sources must agree and the card must precede kickoff (raises). -> status:
    None when both sources give it; NO_KICKOFF / KICKOFF_ONE_SOURCE (pending) otherwise, since without it nothing
    proves the card preceded the game (a NO_CLOSE line has no close-time check either)."""
    given = [str(v.get("kickoff_utc") or "").strip() for v in (_find(res_a, game), _find(res_b, game)) if v]
    ks = {_utc(k) for k in given if k}
    if len(ks) > 1:
        raise ValueError(f"KICKOFF_DISAGREE {game}")
    if ks and placed >= next(iter(ks)):
        raise ValueError(f"PLACED_AFTER_KICKOFF {game}")
    n = sum(1 for k in given if k)
    return None if n == 2 else "KICKOFF_ONE_SOURCE" if n == 1 else "NO_KICKOFF"


def _wlp(x):
    return "W" if x > 1e-9 else "L" if x < -1e-9 else "P"


def settle(p, score):
    h1 = p["family"].startswith("1H")
    home, away = (score["h1_home"], score["h1_away"]) if h1 else (score["home_pts"], score["away_pts"])
    mine, theirs = (home, away) if p["side"] == "home" else (away, home)
    fam = p["family"]
    if fam in ("Spread", "1H Spread"):
        return _wlp(mine - theirs + p["line"])
    if fam in ("Moneyline", "1H ML"):
        return _wlp(mine - theirs)   # full-game tie is a push; a 1H ML tie never reaches here (pending)
    pts = home + away if fam in ("Total", "1H Total") else mine
    return _wlp(pts - p["line"] if p["dir"] == "over" else p["line"] - pts)


def line_id(sport, game, line, placed_utc):
    ident = [sport, game_key(game), " ".join(_key(line["market"]).split()), " ".join(_key(line["pick"]).split()),
             _utc(placed_utc).astimezone(timezone.utc).isoformat()]   # same instant, any offset -> same id
    return hashlib.sha256(json.dumps(ident, ensure_ascii=False).encode()).hexdigest()


def row_hash(row):
    body = {k: v for k, v in row.items() if k != "row_sha256"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def grade_card(card, close_rows, res_a, res_b):
    """-> (settled rows for the ledger, pending [dict(sport, game, label, status)]). Only BET lines."""
    placed = _utc(card["placed_utc"])
    idx = close_index(close_rows)
    rows, pending = [], []
    for sport, games in card["games"].items():
        for game, lines in games.items():
            for x in lines:
                if not str(x.get("call", "")).startswith("BET"):
                    continue
                p = parse_pick(game, x)
                odds_placed = _odds(x["odds"])
                _dec(odds_placed)
                mc = match_close(sport, game, p, idx, placed)
                ko = check_kickoff(game, res_a, res_b, placed)
                score, status, fetched, shas = final_score(game, p["family"], res_a, res_b)
                status = status or ko
                lab = " ".join(_key(x.get("label") or em_label(x["market"], x["pick"])).split())
                if mc["close_reason"] == "CLOSE_BEFORE_PLACED":
                    status = "CLOSE_BEFORE_PLACED"
                obs = mc["observed"]
                if not status and p["family"] == "1H ML" and score["h1_home"] == score["h1_away"]:
                    status = "HALF_ML_TIE_RULE_UNVERIFIED"
                if status:
                    pending.append(dict(sport=sport, game=game_key(game), label=lab, status=status))
                    continue
                settled = max(fetched + ([obs] if obs else []))
                if min(fetched) <= placed or settled <= placed:
                    raise ValueError(f"SETTLED_BEFORE_PLACED {game} {lab}")
                row = dict(sport=sport, market_family=p["family"], placed_utc=placed.isoformat(),
                           settled_utc=settled.isoformat(), odds_placed=odds_placed, odds_close=mc["odds_close"],
                           result=settle(p, score), game=game_key(game), market=x["market"], pick=x["pick"],
                           label=lab, line=p["line"], close_line=mc["close_line"], line_clv_pts=mc["line_clv_pts"],
                           close_reason=mc["close_reason"], p_novig_close=mc["p_novig_close"], p_close=mc["p_close"],
                           close_ev_method=mc["close_ev_method"], close_ev_reason=mc["close_ev_reason"], sd=mc["sd"],
                           results_sha256=shas, line_id=line_id(sport, game, x, placed))
                row["row_sha256"] = row_hash(row)
                rows.append(row)
    return rows, pending


def read_ledger(path):
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for n, s in enumerate(f, 1):
            if not s.strip():
                continue
            r = json.loads(s)
            if r.get("row_sha256") != row_hash(r):
                raise ValueError(f"LEDGER_HASH_MISMATCH line {n}")
            out.append(r)
    return out


def append_ledger(path, rows):
    """All-or-nothing: refuses (writes nothing) if any line_id is already in the ledger or repeated in rows."""
    seen = {r["line_id"] for r in read_ledger(path)}
    for r in rows:
        if r.get("row_sha256") != row_hash(r):
            raise ValueError("ROW_HASH_MISMATCH")
        if r["line_id"] in seen:
            raise ValueError(f"DUPLICATE_LINE {r['label']} ({r['game']})")
        seen.add(r["line_id"])
    with open(path, "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n")
    return len(rows)


def summary(rows, pending=()):
    """Owner summary: W-L-P, units at 0.25u, mean no-vig close EV (moved lines included; same-line subset),
    exclusions by reason, raw price CLV (secondary), line CLV. No per-row prices."""
    res = [r["result"] for r in rows]
    units = STAKE * sum(_dec(r["odds_placed"]) - 1 if r["result"] == "W" else -1.0 if r["result"] == "L" else 0.0
                        for r in rows)
    ev = [(close_ev(r["odds_placed"], r["p_close"]), r.get("close_reason")) for r in rows
          if r.get("p_close") is not None and r["result"] != PROP_NO_PLAY_RESULT]
    same = [e for e, why in ev if why is None]
    excl = {}
    for r in rows:
        if r.get("p_close") is None or r["result"] == PROP_NO_PLAY_RESULT:
            why = "VOID" if r["result"] == PROP_NO_PLAY_RESULT else r.get("close_ev_reason") or "NO_CLOSE"
            excl[why] = excl.get(why, 0) + 1
    cl = [clv(r["odds_placed"], r["odds_close"]) for r in rows
          if r["odds_close"] is not None and r["result"] != PROP_NO_PLAY_RESULT]
    lc = [r["line_clv_pts"] for r in rows if r.get("line_clv_pts") is not None and r["result"] != PROP_NO_PLAY_RESULT]
    out = [f"SportsEdge graded (paper {STAKE}u, not proven): {res.count('W')}-{res.count('L')}-{res.count('P')}"
           f"{f'-{res.count(PROP_NO_PLAY_RESULT)}V' if PROP_NO_PLAY_RESULT in res else ''}, "
           f"units {units:+.2f}u",
           f"Mean close EV (no-vig): {sum(e for e, _ in ev) / len(ev):+.1%} over {len(ev)} "
           f"({len(ev) - len(same)} moved line{'' if len(ev) - len(same) == 1 else 's'}, Normal SD)" if ev else
           "Mean close EV (no-vig): n/a (no bet has a two-sided DK close)",
           f"Same-line subset: {sum(same) / len(same):+.1%} over {len(same)}" if same else "Same-line subset: n/a",
           "Excluded from close EV: " + (", ".join(f"{k} {v}" for k, v in sorted(excl.items())) or "none"),
           f"Mean price CLV (raw, with vig): {sum(cl) / len(cl):+.1%} over {len(cl)} with a DK close" if cl else
           "Mean price CLV (raw, with vig): n/a (no bet has a same-line DK close)",
           f"Mean line CLV: {sum(lc) / len(lc):+.2f} pts over {len(lc)}" if lc else "Mean line CLV: n/a",
           f"No close: {len(rows) - len(cl) - res.count(PROP_NO_PLAY_RESULT)}"]
    if pending:
        st = {}
        for p in pending:
            st[p["status"]] = st.get(p["status"], 0) + 1
        out.append("Pending (not graded): " + ", ".join(f"{k} {v}" for k, v in sorted(st.items())))
    return "\n".join(out)


if __name__ == "__main__":
    card = json.load(open(sys.argv[1], encoding="utf-8"))
    rows, pending = grade_card(card, load_close(sys.argv[2]), json.load(open(sys.argv[3], encoding="utf-8")),
                               json.load(open(sys.argv[4], encoding="utf-8")))
    append_ledger(sys.argv[5], rows)
    print(summary(rows, pending))
