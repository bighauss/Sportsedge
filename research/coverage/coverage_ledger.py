"""Sport x market coverage ledger + daily dashboard (owner work order #57 c7448396260). MEASUREMENT ONLY, PAPER / 0u.

Built from the capture files actually present (local, private) and the declared model registry below. Writes an
aggregate JSON ledger and a Markdown dashboard: counts, times, medians. Never prices, rows or player names.

Status per cell (sport, market family), in this order:
  NO_DATA     no capture row for the cell
  NO_PRICE    captured, but no row with valid prices
  NO_MODEL    priced, but no model is being forward-scored against DK for the cell (a model that exists but is not
              forward-scored, or is retired, is named in `model` and the cell stays NO_MODEL)
  MONITORING  a model is being forward-scored against DK under a preregistration (evidence may still be zero)
  CANDIDATE   only when the registry names a preregistered validation whose gates have PASSED. None today.

Measurements per cell:
  captures / last capture (UTC) / rows / priced rows / two-sided rows / distinct games;
  overround = sum of no-vig-free implied probabilities - 1, ONLY for two-way markets where one row carries both
    exhaustive sides (spread, total, moneyline, team total and their 1H/alt variants, player over/under props,
    Anytime TD yes/no); never for outrights, top-N or matchups (field completeness / dead heats unknown);
  side markets (spread / moneyline and variants): a row with an explicit `team` is EXPLICIT_TEAM. A blank `team` follows
    the capture owner's documented convention (#57, Muse): over_price = HOME, under_price = AWAY, line from the home
    side. The convention is CHECKED per file by an arbiter, not assumed: for each game with both team totals differing
    by >= ARBITER_MIN_GAP points, the team with the higher team total must be the favourite implied by the moneyline
    (shorter price) and by the spread line sign. A game whose ML/spread disagree with each other or with the arbiter
    has its side rows quarantined; a file where most arbitrated games disagree, or one listed in KNOWN_BAD_SIDE_FILES
    (CBB 2026-12-02 close, a known flipped file), has ALL its blank-team side rows quarantined; a file with no
    arbitrable game is CONVENTION_UNCHECKED and its side rows are not paired. Orientation is never inferred from
    price ordering. Counts per cell: side_orientation = {basis: rows};
  pregame-to-pregame movement: the same identity (date, game, market, player, team) in two captures of the same
    sport and date; same line -> |delta no-vig p| (median, IQR, n); different line -> changed-line census;
    labelled PREGAME_TO_PREGAME. Verified closing-line value is NOT computed: no capture is verified as the close,
    and a first-tip snapshot is not the close for later games.
  time to start: NFL only (nflverse schedule); other sports NO_SCHEDULE_JOIN.

  python3 -I coverage_ledger.py --capture PATH=SPORT:YYYY-MM-DD:LABEL ... [--nfl-games games.csv] \
      --as-of ISO --out-json coverage_ledger.json --out-md DASHBOARD.md
"""
import argparse, collections, csv, datetime as dt, json, math, re, statistics
from pathlib import Path
from zoneinfo import ZoneInfo

CT, ET = ZoneInfo("America/Chicago"), ZoneInfo("America/New_York")
SPORTS = ("CBB", "CFB", "NFL", "MLB", "PGA")
GAME = ["Spread", "Total", "Moneyline", "Team Total", "1H Spread", "1H Total", "1H Moneyline", "1H Team Total",
        "Alt Spread", "Alt Total", "Alt Team Total"]
INVENTORY = {
    "CBB": GAME + ["Alt 1H Team Total", "Points", "Rebounds", "Assists", "Threes", "Pts+Reb+Ast", "Pts+Reb", "Pts+Ast"],
    "CFB": GAME + ["Passing Yards", "Passing TDs", "Pass Attempts", "Completions", "Pass + Rush Yards", "Rushing Yards",
                   "Rush Attempts", "Receiving Yards", "Receptions", "Anytime TD", "First TD", "2+ TD"],
    "NFL": GAME + ["Passing Yards", "Passing TDs", "Pass Attempts", "Completions", "Rushing Yards", "Receiving Yards",
                   "Receptions", "Rush + Rec Yards", "Anytime TD"],
    "MLB": ["Moneyline", "Run Line", "Total", "Team Total", "F5 Moneyline", "F5 Run Line", "F5 Total",
            "Pitcher Strikeouts", "Pitcher Outs", "Batter Hits", "Total Bases", "Home Runs", "RBIs"],
    "PGA": ["Outright", "Top 5", "Top 10", "Top 20", "Make Cut", "Matchup", "3-Ball", "First Round Leader"],
}
ALIAS = {"Alternate Spread": "Alt Spread", "Alternate Total": "Alt Total", "Pts + Reb + Ast": "Pts+Reb+Ast",
         "Pts + Reb": "Pts+Reb", "Pts + Ast": "Pts+Ast", "3-Pointers Made": "Threes",
         "Alternate Team Total": "Alt Team Total", "Alternate 1H Team Total": "Alt 1H Team Total",
         "Pass Yards": "Passing Yards", "Rush Yards": "Rushing Yards", "Pass TDs": "Passing TDs",
         "Pass Touchdowns": "Passing TDs", "Pass Completions": "Completions"}
ARBITER_MIN_GAP = 1.5
KNOWN_BAD_SIDE_FILES = {("CBB", "2026-12-02", "close")}     # capture owner: one-off flipped orientation, quarantined
SIDE = {"Spread", "Moneyline", "1H Spread", "1H Moneyline", "Alt Spread", "Run Line", "F5 Moneyline", "F5 Run Line"}
TWO_WAY_EXCLUDED = {"Outright", "Top 5", "Top 10", "Top 20", "Make Cut", "Matchup", "3-Ball", "First Round Leader"}
CARD = "frozen card model (sportsedge_v5 cards), daily scoring vs card no-vig DK market (PREREG_c1_calibration A1-A2)"
N2 = "N2 frozen d9bb4127, forward enrollment from 2026-12-06 (PREREG_n2_forward, N2-CLV R1)"
L1 = "L1 paper leans frozen 27868628, recorded every NFL window from 2026-12-06 (PREREG_nfl_leans)"
CBBP = "CBB props engine 9ce3e284 (+G1 grader 4804c9ca), forward slates from 2026-12-05 (cbb_props PREREGISTRATION)"
BOARD_ALT = "board prices alt ladders with consumer r1 -> v5 (capture_board), but nothing forward-scores them"
# Declared registry: (sport, market) -> (status, model note). Only what is actually running or recorded.
REGISTRY = {**{("CBB", m): ("MONITORING", CARD) for m in ("Spread", "Total", "Moneyline", "Team Total", "1H Spread",
                                                          "1H Total", "1H Moneyline")},
            **{("CFB", m): ("MONITORING", CARD) for m in ("Spread", "Total", "Moneyline", "Team Total", "1H Spread",
                                                          "1H Total", "1H Moneyline")},
            **{("NFL", m): ("MONITORING", N2) for m in ("Receptions", "Receiving Yards", "Rushing Yards", "Passing Yards")},
            **{("NFL", m): ("MONITORING", L1) for m in ("Spread", "Total", "Moneyline", "Team Total", "Passing TDs",
                                                        "Pass Attempts", "Completions", "Rush + Rec Yards", "Anytime TD")},
            **{("CBB", m): ("MONITORING", CBBP) for m in ("Points", "Rebounds", "Assists", "Threes", "Pts+Reb+Ast",
                                                          "Pts+Reb", "Pts+Ast")},
            **{("CBB", m): ("NO_MODEL", BOARD_ALT) for m in ("Alt Spread", "Alt Total", "Alt Team Total")},
            ("MLB", "Pitcher Strikeouts"): ("NO_MODEL", "K1 lost to DK close (PropLine holdout); not forward-scored"),
            ("MLB", "Batter Hits"): ("NO_MODEL", "H1 lost to DK close; R1 Retrosheet RETIRED; not forward-scored"),
            ("PGA", "Make Cut"): ("NO_MODEL", "make_cut model frozen; not forward-scored (data-rights hold)")}
STOP = {CARD: "600 rows and 60 games, or 2027-01-31", N2: "300 rows / 20 games or week 18; CLV 300 pairs / 30 games",
        L1: "per family: 300 scored rows from 20 games, or after week 18", CBBP: "checkpoint 300 graded rows, 10 slates, 30 games"}


def dec(a):
    x = float(a)
    return 1 + x / 100 if x > 0 else 1 + 100 / -x


def price(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) and x == int(x) and abs(x) >= 100 else None


def cap_time(v, day):
    v = (v or "").strip()
    m = re.fullmatch(r"(?:(\d{4}-\d{2}-\d{2})\s+)?(\d{1,2}):(\d{2})\s*(AM|PM|CT)?", v, re.I)
    if not m:
        return None
    d = dt.date.fromisoformat(m[1]) if m[1] else day
    h, mi, suf = int(m[2]), int(m[3]), (m[4] or "").upper()
    if suf in ("AM", "PM"):
        if not 1 <= h <= 12:
            return None
        h = h % 12 + 12 * (suf == "PM")
    if h > 23 or mi > 59:
        return None
    return dt.datetime(d.year, d.month, d.day, h, mi, tzinfo=CT).astimezone(dt.timezone.utc)


NFL_LABEL = {"NY Jets": "NYJ", "NY Giants": "NYG", "LA Chargers": "LAC", "LA Rams": "LA"}
NFL_ABBR = {"LAR": "LA", "WSH": "WAS", "JAC": "JAX"}


def nfl_team(label):
    label = label.strip()
    return NFL_LABEL.get(label, NFL_ABBR.get(label.split()[0], label.split()[0]))


def nfl_kickoffs(path):
    out = {}
    for r in csv.DictReader(open(path)):
        if r["gametime"]:
            out[(r["gameday"], r["away_team"], r["home_team"])] = dt.datetime.fromisoformat(
                f"{r['gameday']}T{r['gametime']}").replace(tzinfo=ET).astimezone(dt.timezone.utc)
    return out


def qtiles(xs):
    if not xs:
        return None
    xs = sorted(xs)
    q = lambda f: xs[min(len(xs) - 1, int(f * (len(xs) - 1) + 0.5))]
    return dict(n=len(xs), median=round(statistics.median(xs), 4), p25=round(q(0.25), 4), p75=round(q(0.75), 4))


def num(v):
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def arbiter(rows, sport, date, label):
    """Per-file check of the home-first convention. Returns (file_basis, {game: basis}) for blank-team side rows."""
    tt = collections.defaultdict(dict); fav = collections.defaultdict(set)
    for r in rows:
        g, m, team = r.get("game", ""), r["_m"], (r.get("team") or "").strip()
        if " @ " not in g:
            continue
        aw, hm = g.split(" @ ", 1)
        if m == "Team Total" and team in (aw, hm) and num(r.get("line")) is not None:
            tt[g]["home" if team == hm else "away"] = num(r.get("line"))
        elif m == "Moneyline" and not team:
            o, u = price(r.get("over_price")), price(r.get("under_price"))
            if o is not None and u is not None and o != u:
                fav[g].add("home" if dec(o) < dec(u) else "away")       # convention: over = home
        elif m == "Spread" and not team and num(r.get("line")):
            fav[g].add("home" if num(r.get("line")) < 0 else "away")    # convention: line from the home side
    games, agree, disagree = {}, 0, 0
    for g, f in fav.items():
        if len(f) > 1:
            games[g] = "QUARANTINED_ML_SPREAD_INCONSISTENT"; continue
        t = tt.get(g, {})
        if "home" in t and "away" in t and abs(t["home"] - t["away"]) >= ARBITER_MIN_GAP:
            want = "home" if t["home"] > t["away"] else "away"
            if want in f:
                agree += 1; games[g] = "CONVENTION_HOME_FIRST_ARBITER_AGREES"
            else:
                disagree += 1; games[g] = "QUARANTINED_ARBITER_DISAGREES"
    if (sport, date, label) in KNOWN_BAD_SIDE_FILES:
        fb = "QUARANTINED_KNOWN_BAD_FILE"
    elif disagree > agree:
        fb = "QUARANTINED_FILE_ARBITER_MAJORITY_DISAGREES"
    elif agree == 0:
        fb = "CONVENTION_UNCHECKED_NO_ARBITRABLE_GAME"
    else:
        fb = "CONVENTION_HOME_FIRST_FILE_CHECKED"
    return fb, games, dict(agree=agree, disagree=disagree)


def build(captures, nfl_games=None, as_of=None):
    cell = collections.defaultdict(lambda: dict(captures=set(), last=None, rows=0, priced=0, two_sided=0, games=set(),
                                                overround=[], unmapped=0, tts=[]))
    snaps = collections.defaultdict(list)            # (sport, date) -> [(time, label, {identity: (line, p)})]
    unmapped, orient, files = collections.Counter(), collections.Counter(), []
    ko = nfl_kickoffs(nfl_games) if nfl_games else {}
    for spec in captures:
        path, meta = spec.split("=", 1)
        sport, date, label = meta.split(":", 2)
        day = dt.date.fromisoformat(date)
        ident, tmax = {}, None
        with open(path, newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        for r in rows:
            r["_m"] = ALIAS.get((r.get("market") or "").strip(), (r.get("market") or "").strip())
        fbasis, gbasis, tally = arbiter(rows, sport, date, label)
        files.append(dict(sport=sport, date=date, label=label, side_orientation=fbasis, arbiter_games=tally))
        for r in rows:
            m = r["_m"]
            if m not in INVENTORY[sport]:
                unmapped[(sport, m)] += 1; continue
            c = cell[(sport, m)]
            t = cap_time(r.get("capture_time_ct"), day)
            c["captures"].add((date, label)); c["rows"] += 1; c["games"].add((date, r.get("game", "")))
            if t and (c["last"] is None or t > c["last"]):
                c["last"] = t
            tmax = max(tmax, t) if t and tmax else (t or tmax)
            o, u = price(r.get("over_price")), price(r.get("under_price"))
            if o is None:
                continue
            c["priced"] += 1
            if u is None:
                continue
            c["two_sided"] += 1
            io, iu = 1 / dec(o), 1 / dec(u)
            if m not in TWO_WAY_EXCLUDED:
                c["overround"].append(io + iu - 1)
            if sport == "NFL" and ko and t and " @ " in r["game"]:
                aw, hm = (nfl_team(x) for x in r["game"].split(" @ "))
                k = ko.get((date, aw, hm)) or ko.get(((day + dt.timedelta(days=1)).isoformat(), aw, hm))
                if k:
                    c["tts"].append((k - t).total_seconds() / 3600)
            key = (m, r.get("game", ""), r.get("player", "").strip(), r.get("team", "").strip())
            if m in SIDE:
                if key[3]:
                    orient[(sport, m, "EXPLICIT_TEAM")] += 1
                else:
                    b = fbasis if fbasis.startswith(("QUARANTINED", "CONVENTION_UNCHECKED")) else \
                        gbasis.get(r.get("game", ""), fbasis)
                    orient[(sport, m, b)] += 1
                    if not b.startswith("CONVENTION_HOME_FIRST"):
                        continue                      # quarantined or unchecked: never paired
                    key = key[:3] + ("HOME",)
            if key in ident and ident[key] != (r.get("line", ""), io / (io + iu)):
                ident[key] = None                     # conflicting duplicate inside one capture: not paired
            elif key not in ident:
                ident[key] = (r.get("line", ""), io / (io + iu))
        snaps[(sport, date)].append((tmax, label, ident))
    moves = collections.defaultdict(lambda: dict(same=[], changed=0, pairs=0))
    for (sport, date), ss in snaps.items():
        ss = sorted([s for s in ss if s[0]], key=lambda s: s[0])
        for (t0, _, a), (t1, _, b) in zip(ss, ss[1:]):
            for key in set(a) & set(b):
                if a[key] is None or b[key] is None:
                    moves[(sport, key[0])]["conflict"] = moves[(sport, key[0])].get("conflict", 0) + 1; continue
                mv = moves[(sport, key[0])]; mv["pairs"] += 1
                if a[key][0] == b[key][0]:
                    mv["same"].append(abs(b[key][1] - a[key][1]))
                else:
                    mv["changed"] += 1
    out = []
    for sport in SPORTS:
        for m in INVENTORY[sport]:
            c = cell.get((sport, m)); reg = REGISTRY.get((sport, m))
            if not c or not c["rows"]:
                status = "NO_DATA"
            elif not c["priced"]:
                status = "NO_PRICE"
            elif reg and reg[0] == "MONITORING":
                status = "MONITORING"
            else:
                status = "NO_MODEL"
            mv = moves.get((sport, m))
            out.append(dict(
                sport=sport, market=m, status=status, model=reg[1] if reg else None,
                stopping_rule=STOP.get(reg[1]) if reg and reg[0] == "MONITORING" else None,
                forward_evidence="see scorer outputs; none counted in this ledger" if status == "MONITORING" else None,
                captures=len(c["captures"]) if c else 0, last_capture_utc=c["last"].isoformat() if c and c["last"] else None,
                rows=c["rows"] if c else 0, priced_rows=c["priced"] if c else 0, two_sided_rows=c["two_sided"] if c else 0,
                games=len(c["games"]) if c else 0,
                overround=qtiles(c["overround"]) if c and m not in TWO_WAY_EXCLUDED else
                ("NOT_COMPUTED_NOT_TWO_WAY_EXHAUSTIVE" if c else None),
                movement_pregame_to_pregame=dict(pairs=mv["pairs"], same_line=qtiles(mv["same"]), changed_line=mv["changed"],
                                                 conflicting_duplicates=mv.get("conflict", 0)) if mv else None,
                side_orientation={b: n for (s_, m_, b), n in sorted(orient.items()) if (s_, m_) == (sport, m)} or None,
                verified_clv="NO_VERIFIED_CLOSE",
                hours_to_start=qtiles(c["tts"]) if c and c["tts"] else ("NO_SCHEDULE_JOIN" if sport != "NFL" else None)))
    return dict(kind="COVERAGE_LEDGER_MEASUREMENT_ONLY_PAPER_0U", as_of=as_of, cells=out, capture_files=files,
                unmapped_markets=[dict(sport=s, market=m, rows=n) for (s, m), n in sorted(unmapped.items())],
                status_counts={s: dict(collections.Counter(x["status"] for x in out if x["sport"] == s)) for s in SPORTS})


def md(L):
    f = lambda q: "—" if not isinstance(q, dict) else f'{q["median"]:.3f} (n={q["n"]})'
    lines = [f"# Coverage dashboard (as of {L['as_of']}) — measurement only, PAPER / 0u", "",
             "Status order: NO_DATA → NO_PRICE → NO_MODEL → MONITORING → CANDIDATE (none). Movement is "
             "pregame-to-pregame, NOT verified closing-line value.", ""]
    for s in SPORTS:
        lines += [f"## {s}  " + ", ".join(f"{k} {v}" for k, v in L["status_counts"][s].items()), "",
                  "| Market | Status | Captures | Last capture (UTC) | Two-sided rows | Games | Overround median | "
                  "Same-line |Δp| median | Changed-line | Side rows not paired (quarantined/unchecked) |", "|---|---|---|---|---|---|---|---|---|---|"]
        for x in (c for c in L["cells"] if c["sport"] == s):
            mv = x["movement_pregame_to_pregame"] or {}
            orr = x["overround"] if isinstance(x["overround"], dict) else None
            lines.append(f'| {x["market"]} | {x["status"]} | {x["captures"]} | {(x["last_capture_utc"] or "—")[:16]} | '
                         f'{x["two_sided_rows"]} | {x["games"]} | {f(orr) if orr else ("n/a" if x["overround"] else "—")} | '
                         f'{f(mv.get("same_line"))} | {mv.get("changed_line", "—") if mv else "—"} | {sum(v for k, v in (x["side_orientation"] or {}).items() if not k.startswith(("EXPLICIT", "CONVENTION_HOME"))) or "—"} |')
        lines.append("")
    lines += ["## Side-market orientation by capture file", "",
              "Blank-team spread/ML rows follow the home-first convention only where the team-total arbiter checks it.", "",
              "| Sport | Date | Label | Orientation basis | Arbiter agree | Arbiter disagree |", "|---|---|---|---|---|---|"]
    lines += [f'| {f["sport"]} | {f["date"]} | {f["label"]} | {f["side_orientation"]} | {f["arbiter_games"]["agree"]} | '
              f'{f["arbiter_games"]["disagree"]} |' for f in L["capture_files"]] + [""]
    if L["unmapped_markets"]:
        lines += ["## Unmapped market labels (counted, not dropped silently)", ""] + \
                 [f'- {u["sport"]} `{u["market"]}`: {u["rows"]} rows' for u in L["unmapped_markets"]]
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--capture", action="append", required=True); ap.add_argument("--nfl-games")
    ap.add_argument("--as-of", required=True); ap.add_argument("--out-json", required=True); ap.add_argument("--out-md", required=True)
    a = ap.parse_args(argv)
    L = build(a.capture, a.nfl_games, a.as_of)
    Path(a.out_json).write_text(json.dumps(L, indent=1) + "\n"); Path(a.out_md).write_text(md(L))
    print(json.dumps(L["status_counts"], indent=1))


if __name__ == "__main__":
    main()
