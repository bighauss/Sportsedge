"""Adapter + coverage census for Rocky's DraftKings capture CSVs. PAPER / 0u / NON_COUNTED.

Reads the standard capture format (#57 / Drive):
    player,team,game,market,line,over_price,under_price,capture_time_ct
HOME perspective: Spread line = home spread (over_price = home, under_price = away); Moneyline line blank
(over = home, under = away); Team Total `team` = the team whose total it is; props carry player + team.

What it does, and nothing more:
  * canonicalises market labels through an explicit alias table; an unknown label is kept and reported
    as UNKNOWN_MARKET_LABEL, never dropped;
  * runs a team-total ladder perspective check per game (no eyeballing favourites);
  * inverts DK two-sided prices into market-implied values with POWER_V1 (frozen engine, read-only);
  * flags the card-time pricing exclusions (captures keep everything);
  * emits a per-sport coverage census: posted count per family and the repo runner's status for it.
It prices nothing and changes no model.
"""
import argparse, csv, hashlib, json, math, re, sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
from sportsedge_v5 import devig_power, implied  # noqa: E402  (frozen, read-only)

HEADER = ["player", "team", "game", "market", "line", "over_price", "under_price", "capture_time_ct"]

# Every spelling seen in the Nov 30 - Dec 4 captures, mapped to one canonical family.
ALIASES = {
    "spread": "SPREAD", "moneyline": "ML", "total": "TOTAL", "team total": "TEAM_TOTAL",
    "alt spread": "ALT_SPREAD", "alternate spread": "ALT_SPREAD",
    "alt total": "ALT_TOTAL", "alternate total": "ALT_TOTAL",
    "alt team total": "ALT_TEAM_TOTAL", "alternate team total": "ALT_TEAM_TOTAL",
    "1h spread": "1H_SPREAD", "1h total": "1H_TOTAL", "1h moneyline": "1H_ML", "1h team total": "1H_TEAM_TOTAL",
    "points": "PLAYER_POINTS", "rebounds": "PLAYER_REBOUNDS", "assists": "PLAYER_ASSISTS",
    "3-pointers made": "PLAYER_THREES", "threes": "PLAYER_THREES",
    "pts+reb": "PLAYER_PR", "pts + reb": "PLAYER_PR", "pts+ast": "PLAYER_PA", "pts + ast": "PLAYER_PA",
    "pts+reb+ast": "PLAYER_PRA", "pts + reb + ast": "PLAYER_PRA",
    "anytime td": "PLAYER_ANYTIME_TD", "receiving yards": "PLAYER_REC_YDS", "receptions": "PLAYER_RECEPTIONS",
    "rushing yards": "PLAYER_RUSH_YDS", "passing yards": "PLAYER_PASS_YDS", "passing tds": "PLAYER_PASS_TDS",
    "pass attempts": "PLAYER_PASS_ATT", "completions": "PLAYER_COMPLETIONS", "rush + rec yards": "PLAYER_RUSH_REC_YDS",
    "outright": "GOLF_OUTRIGHT", "top 5": "GOLF_TOP5", "top 10": "GOLF_TOP10", "top 20": "GOLF_TOP20",
    "matchup": "GOLF_MATCHUP", "first round leader": "GOLF_FRL", "make cut": "GOLF_MAKE_CUT",
}

# Repo runner status per sport and family, from reading the runners on main (ccb3c4d), Dec 5 2026.
#   PRICED       the repo model produces an independent probability for it
#   ANCHOR_ONLY  priced only from the market itself (no independent forecast)
#   NO_MODEL     posted, but no repo model path; reason given
#   REJECTED     permanently rejected family (diagnostics only, never selections)
_P, _N = "PRICED", "NO_MODEL"
CAPABILITY = {
    "CBB": {  # models/cbb/cbb_pricing.py + cbb_run_it.py (Torvik -> v5 operative lives in Rocky's workspace)
        "SPREAD": (_P, "cbb_pricing normal margin"), "TOTAL": (_P, "cbb_pricing normal total"),
        "ML": (_P, "cbb_pricing margin -> win prob"),
        "ALT_SPREAD": (_P, "cbb_pricing ladder alt_spread"), "ALT_TOTAL": (_P, "cbb_pricing ladder alt_total"),
        "TEAM_TOTAL": (_P, "cbb_pricing ladder team_total_home/away"),
        "ALT_TEAM_TOTAL": (_P, "cbb_pricing ladder team_total_home/away"),
        "1H_SPREAD": (_N, "1H held (owner go required); cbb_run_it shows H1 expected scores only, no probability"),
        "1H_TOTAL": (_N, "1H held (owner go required)"), "1H_ML": (_N, "1H held (owner go required)"),
        "1H_TEAM_TOTAL": (_N, "1H held (owner go required)"),
        **{f: (_N, "props held (owner go required); no player minutes/participation source in repo")
           for f in ("PLAYER_POINTS", "PLAYER_REBOUNDS", "PLAYER_ASSISTS", "PLAYER_THREES", "PLAYER_PR",
                     "PLAYER_PA", "PLAYER_PRA")},
    },
    "CFB": {  # models/cfb/sportsedge_cfb_model.py via cfb_run_it.py
        "SPREAD": (_P, "cfb model bet('Spread')"), "ML": (_P, "cfb model bet('ML')"),
        "TOTAL": (_P, "cfb model total"), "TEAM_TOTAL": (_P, "cfb model '{team} TT'"),
        "1H_SPREAD": (_P, "cfb model bet('1H Spread')"), "1H_TOTAL": (_P, "cfb model '1H Total'"),
        "ALT_SPREAD": (_N, "no alt ladder path in cfb_run_it"), "ALT_TOTAL": (_N, "no alt ladder path in cfb_run_it"),
        "ALT_TEAM_TOTAL": (_N, "no alt ladder path in cfb_run_it"), "1H_ML": (_N, "no 1H ML path"),
        "PLAYER_RUSH_YDS": (_P, "cfb props via CFBD usage"), "PLAYER_PASS_YDS": (_P, "cfb props via CFBD usage"),
        "PLAYER_REC_YDS": (_P, "cfb props via CFBD usage"), "PLAYER_RECEPTIONS": (_P, "cfb props via CFBD usage"),
        "PLAYER_ANYTIME_TD": (_N, "no CFB TD model"),
    },
    "NFL": {  # models/nfl/runit_nfl.py FAMILY + runit_ledger.py PROP_MARKETS
        "SPREAD": (_P, "runit_nfl R2 key-weighted"), "TOTAL": (_P, "runit_nfl R2 key-weighted"),
        "ML": (_P, "runit_nfl V3"), "1H_SPREAD": (_P, "runit_nfl V3"), "1H_TOTAL": (_P, "runit_nfl V3"),
        "1H_ML": (_P, "runit_nfl V3"),
        "TEAM_TOTAL": (_N, "runit_nfl has no team-total family"),
        "ALT_SPREAD": (_N, "no alt path"), "ALT_TOTAL": (_N, "no alt path"),
        "PLAYER_PASS_YDS": ("ANCHOR_ONLY", "runit_ledger 8.03.30: line-anchored cv/elasticity, no independent mean"),
        "PLAYER_REC_YDS": ("ANCHOR_ONLY", "runit_ledger 8.03.35"), "PLAYER_RUSH_YDS": ("ANCHOR_ONLY", "runit_ledger 8.03.40"),
        "PLAYER_RECEPTIONS": ("ANCHOR_ONLY", "runit_ledger 8.03.46"), "PLAYER_PASS_TDS": ("ANCHOR_ONLY", "runit_ledger 8.03.53"),
        "PLAYER_RUSH_REC_YDS": ("ANCHOR_ONLY", "runit_ledger 8.03.59"),
        "PLAYER_ANYTIME_TD": (_N, "independent TD-share model is research only (nfl/research td_compact); not wired"),
        "PLAYER_PASS_ATT": (_N, "no family in runit_ledger"), "PLAYER_COMPLETIONS": (_N, "no family in runit_ledger"),
    },
    "PGA": {  # models/pga/tournament_sim.py
        "GOLF_OUTRIGHT": (_P, "tournament_sim win_tie_fraction (uncalibrated; dead heat unsettled)"),
        "GOLF_TOP5": (_P, "tournament_sim top5"), "GOLF_TOP10": (_P, "tournament_sim top10"),
        "GOLF_TOP20": (_P, "tournament_sim top20"), "GOLF_MAKE_CUT": (_P, "tournament_sim make_cut"),
        "GOLF_MATCHUP": ("REJECTED", "permanently rejected family: diagnostics only"),
        "GOLF_FRL": (_N, "no single-round leader output"),
    },
    "MLB": {  # models/mlb/sportsedge_mlb_model.py (no live captures until late March 2027)
        "ML": (_P, "mlb model ML"), "SPREAD": (_P, "mlb model RL"), "TOTAL": (_P, "mlb model total"),
    },
}

EXCLUDED = re.compile(r"tennessee volunteers|^tennessee$|\billinois\b|^northwestern\b|bradley|depaul|"
                      r"loyola chicago|chicago state|\bsiue\b|\buic\b|southern illinois", re.I)


def canonical(label):
    return ALIASES.get(re.sub(r"\s+", " ", (label or "").strip().lower()), "UNKNOWN_MARKET_LABEL")


def american(x):
    if x is None or str(x).strip() == "":
        return None
    v = int(str(x).strip().replace("+", ""))
    if abs(v) < 100:
        raise ValueError("AMERICAN_PRICE_INVALID")
    return v


def num(x):
    return None if x is None or str(x).strip() == "" else float(str(x).strip().replace("+", ""))


def parse(path):
    raw = Path(path).read_bytes()
    text = raw.decode("utf-8-sig").replace("\r\n", "\n")
    rd = csv.DictReader(text.splitlines())
    if rd.fieldnames != HEADER:
        raise ValueError("CAPTURE_HEADER_INVALID")
    rows, bad = [], Counter()
    for i, r in enumerate(rd, 2):
        try:
            game = r["game"].strip()
            away, home = [x.strip() for x in game.split(" @ ")] if " @ " in game else ("", "")  # golf events
            row = dict(row=i, game=r["game"].strip(), home=home, away=away, label=r["market"].strip(),
                       family=canonical(r["market"]), player=r["player"].strip(), team=r["team"].strip(),
                       line=num(r["line"]), over=american(r["over_price"]), under=american(r["under_price"]),
                       capture_time_ct=r["capture_time_ct"].strip())
        except (ValueError, AttributeError):
            bad["ROW_UNPARSEABLE"] += 1
            continue
        row["excluded_at_card_time"] = bool(EXCLUDED.search(home) or EXCLUDED.search(away))
        rows.append(row)
    return rows, dict(bad), hashlib.sha256(raw).hexdigest()


def two_sided(r):
    return r["over"] is not None and r["under"] is not None


def arbiter(game_rows, spread_tol=4.0, total_tol=4.0):
    """Team-total ladder check of HOME perspective. Needs Spread, Total and both main Team Totals."""
    g = {r["family"]: r for r in game_rows if r["family"] in ("SPREAD", "TOTAL") and not r["player"]}
    tts = {r["team"]: r for r in game_rows if r["family"] == "TEAM_TOTAL" and r["line"] is not None}
    home, away = game_rows[0]["home"], game_rows[0]["away"]
    if "SPREAD" not in g or "TOTAL" not in g or g["SPREAD"]["line"] is None or g["TOTAL"]["line"] is None:
        return "NO_SPREAD_OR_TOTAL"
    def tt_for(name):   # full name, or the abbreviation the NFL captures use ("KC" for "KC Chiefs")
        return tts.get(name) or tts.get(name.split(" ")[0])
    th, ta = tt_for(home), tt_for(away)
    if th is None or ta is None:
        return "NO_TEAM_TOTAL_PAIR" if tts else "NO_TEAM_TOTALS"
    s, t = g["SPREAD"]["line"], g["TOTAL"]["line"]
    gap = th["line"] - ta["line"]                     # home - away implied by the team totals
    if abs(gap + s) > spread_tol or abs(th["line"] + ta["line"] - t) > total_tol:
        return "PERSPECTIVE_SUSPECT"
    if abs(s) >= 2 and (gap > 0) != (s < 0):
        return "PERSPECTIVE_SUSPECT"
    return "PERSPECTIVE_OK"


SIDED = ("SPREAD", "ML", "ALT_SPREAD", "1H_SPREAD", "1H_ML")   # rows whose over/under = home/away


def normalize(path):
    """Rows annotated with the game's perspective verdict. Home/away-sided game rows from a game that is not
    PERSPECTIVE_OK are marked usable=False (QUARANTINED_PERSPECTIVE). Nothing is flipped or dropped."""
    rows, bad, sha = parse(path)
    games = defaultdict(list)
    for r in rows:
        games[r["game"]].append(r)
    for gr in games.values():
        verdict = arbiter(gr) if gr[0]["home"] else "NOT_A_TWO_TEAM_EVENT"
        for r in gr:
            r["perspective"] = verdict
            r["usable"] = not (r["family"] in SIDED and not r["player"] and verdict == "PERSPECTIVE_SUSPECT")
    return rows, bad, sha


def market_implied(game_rows):
    """Market-implied values only (never mixed with model output)."""
    out = {}
    for r in game_rows:
        if r["player"] or not two_sided(r):
            continue
        f = r["family"]
        if f in ("SPREAD", "TOTAL", "ML") and f not in out:
            p_over, p_under = devig_power(implied(r["over"]), implied(r["under"]))
            out[f] = dict(line=r["line"], p_home_or_over=round(p_over, 4), p_away_or_under=round(p_under, 4))
    if "SPREAD" in out and "TOTAL" in out and out["SPREAD"]["line"] is not None and out["TOTAL"]["line"] is not None:
        s, t = out["SPREAD"]["line"], out["TOTAL"]["line"]
        out["implied"] = dict(margin_home=-s, total=t, team_total_home=(t - s) / 2, team_total_away=(t + s) / 2)
    return out


def census(paths, sport):
    cap = CAPABILITY[sport]
    posted, labels, files, perspective, unknown = Counter(), defaultdict(set), [], Counter(), Counter()
    one_sided = Counter()
    for p in paths:
        rows, bad, sha = parse(p)
        files.append(dict(file=Path(p).name, sha256=sha, rows=len(rows), unparseable=bad))
        games = defaultdict(list)
        for r in rows:
            posted[r["family"]] += 1
            labels[r["family"]].add(r["label"])
            if r["family"] == "UNKNOWN_MARKET_LABEL":
                unknown[r["label"]] += 1
            if not two_sided(r):
                one_sided[r["family"]] += 1
            games[r["game"]].append(r)
        if sport in ("CBB", "CFB", "NFL"):
            for gr in games.values():
                perspective[arbiter(gr)] += 1
    matrix = []
    for fam in sorted(set(posted) | set(cap)):
        n = posted.get(fam, 0)
        status, why = cap.get(fam, (_N, "family not handled by any repo runner"))
        if n == 0:
            status, why = "NO_POSTED_LINE", f"none in these captures (runner status if posted: {cap.get(fam, (_N,))[0]})"
        matrix.append(dict(family=fam, posted_rows=n, one_sided_rows=one_sided.get(fam, 0),
                           labels_seen=sorted(labels.get(fam, ())), status=status, reason=why))
    return dict(sport=sport, files=files, coverage=matrix, perspective_check=dict(perspective),
                unknown_labels=dict(unknown), repo_pipeline_link=(
                    "BLOCKED at parser/identity: no repo runner reads this CSV format (no capture_time_ct reader) and "
                    "CBB/NFL runners require DK event id + tip time, which the capture CSV does not carry."))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sport", required=True, choices=sorted(CAPABILITY))
    ap.add_argument("files", nargs="+")
    a = ap.parse_args()
    print(json.dumps(census(a.files, a.sport), indent=2, sort_keys=True))
