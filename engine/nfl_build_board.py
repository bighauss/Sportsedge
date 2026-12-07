"""Build a v5 board.csv for NFL from team projections + a lines CSV (canonical step 2 of 3).
Usage: python engine/nfl_build_board.py projections.csv lines.csv board.csv [--cutoff ISO_TS]
projections.csv: home,away,home_proj,away_proj,game_date,asof_ts,producer,model
  (one row per game; game_date = YYYY-MM-DD; asof_ts = ISO 8601 timestamp of when
   the projections were produced; producer/model identify the step-1 builder)
lines.csv:       home,away,market,line,price_a,price_b[,player,team,proj,sgp,side]
                 + game_start (ISO 8601 kickoff), capture_time_ct (ISO 8601), book
  props: player filled and team = home or away exactly (v5 needs it), else the row is rejected.
Forecast cutoff (point-in-time discipline): every input must be provably
available before BOTH the forecast cutoff (--cutoff, default: build time) and
the game's kickoff. Unstamped, unparseable, post-cutoff or post-kickoff inputs
are rejected with the reason printed and recorded in the manifest; a board is
never silently built from them. Timestamps without an offset are read as
America/Chicago.
Outputs: board.csv (the v5 columns + lineage columns), board.picks.csv (the
same rows in the Phase 0 close-joiner's picks vocabulary) and
board.manifest.json (run identity, input/output SHA-256s, the cutoff used,
per-game provenance and every rejection).
Sanity checks (rejected rows are printed, never silently passed):
  - games whose home/away projections are missing or nonfinite (NaN/inf/text)
  - projections or lines rows missing provenance stamps (see above)
  - lines missing or nonfinite, and prices that are missing, malformed or not
    valid American odds (>= +100 or <= -100) on any two-sided row
  - yardage prop lines < 1.5
  - two-sided prop pairs whose de-vigged probability is outside 3%..97% (implied mean implausibly far from line)
  - props whose team is not the game's home/away, or whose own projection is nonfinite
  - market strings outside the known vocabulary (markets are normalized to the
    v5 board vocabulary at ingestion; anything unrecognized is rejected, never
    passed through)
Does not touch sportsedge_v5.py or run_nfl.py."""
import csv, hashlib, json, math, os, re, subprocess, sys, uuid
from datetime import datetime
try:
    from zoneinfo import ZoneInfo
    CT = ZoneInfo("America/Chicago")
except Exception:  # no tzdata: fall back to UTC (timestamps stay offset-aware)
    from datetime import timezone
    CT = timezone.utc
RUNNER_ID, RUNNER_VERSION, SCHEMA_VERSION = "nfl_build_board", "2.0.0", "2"
COLS = ["sport","home","away","home_proj","away_proj","player","team","proj","market","line","price_a","price_b","sgp","side"]
LINEAGE = ["event_id","game_date","player_id","forecast_created_at","runner_id","runner_version","git_sha","model_pin","feature_snapshot_id","feature_asof_timestamp","line_capture_time_ct","schema_version","run_id"]
OUT_COLS = COLS + LINEAGE
PICKS_COLS = ["sport","game","pick","price","model_p","player"] + LINEAGE
YARD = ("YDS", "YARDS")
PERIODS = ("1Q", "2Q", "3Q", "4Q", "1H", "2H")
GAME_BASE = {"ML", "SPREAD", "TOTAL", "HOME_TT", "AWAY_TT"}
PROP_BASE = {"PASS_YDS", "RUSH_YDS", "REC_YDS", "PASS_RUSH_YDS", "RUSH_REC_YDS",
             "RECEPTIONS", "COMPLETIONS", "PASS_ATT", "RUSH_ATT", "PASS_TDS",
             "INTS", "KICKING_PTS", "FG_MADE", "TACKLES_AST", "SACKS",
             "ATD", "TD2", "FTD"}
MARKET_ALIASES = {
    "MONEYLINE": "ML",
    "PASS YDS": "PASS_YDS", "PASSING YDS": "PASS_YDS", "PASSING YARDS": "PASS_YDS",
    "RUSH YDS": "RUSH_YDS", "RUSHING YDS": "RUSH_YDS", "RUSHING YARDS": "RUSH_YDS",
    "REC YDS": "REC_YDS", "RECEIVING YDS": "REC_YDS", "RECEIVING YARDS": "REC_YDS",
    "RUSH REC YDS": "RUSH_REC_YDS", "RUSH + REC YDS": "RUSH_REC_YDS", "RUSH+REC YDS": "RUSH_REC_YDS",
    "PASS RUSH YDS": "PASS_RUSH_YDS", "PASS + RUSH YDS": "PASS_RUSH_YDS",
    "PASS TD": "PASS_TDS", "PASS TDS": "PASS_TDS", "PASSING TDS": "PASS_TDS",
    "PASS ATT": "PASS_ATT", "PASS ATTEMPTS": "PASS_ATT", "PASSING ATTEMPTS": "PASS_ATT",
    "RUSH ATT": "RUSH_ATT", "RUSH ATTEMPTS": "RUSH_ATT", "RUSHING ATTEMPTS": "RUSH_ATT",
    "ANYTIME TD": "ATD", "ANYTIME TOUCHDOWN": "ATD", "INTERCEPTIONS": "INTS",
}
# v5 board market -> the market words the Phase 0 close-joiner parses in pick
# strings (capture vocabulary: "Passing Yards" etc.). Markets absent here have
# no picks representation; their board rows still emit and the gap is printed.
PICK_WORDS = {"PASS_YDS": "Pass Yds", "RUSH_YDS": "Rush Yds", "REC_YDS": "Rec Yds",
              "RUSH_REC_YDS": "Rush Rec Yds", "RECEPTIONS": "Receptions",
              "COMPLETIONS": "Completions", "PASS_ATT": "Pass Att",
              "PASS_TDS": "Pass Tds"}

def num(x):
    try: return float(x)
    except (TypeError, ValueError): return None
def imp(o):
    o = num(o); return None if o is None or o == 0 else (100/(o+100) if o > 0 else -o/(-o+100))
def fin(x):
    v = num(x); return v if v is not None and math.isfinite(v) else None
def odds_ok(x):
    v = fin(x); return v is not None and (v >= 100 or v <= -100)
def parse_ts(s):
    s = (s or "").strip()
    if not s: return None
    if s.endswith(("Z", "z")): s = s[:-1] + "+00:00"
    try: dt = datetime.fromisoformat(s)
    except ValueError: return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=CT)
def valid_date(s):
    try: datetime.strptime((s or "").strip(), "%Y-%m-%d"); return True
    except ValueError: return False
def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")
def file_sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()
def repo_sha():
    try:
        r = subprocess.run(["git", "-C", os.path.dirname(os.path.abspath(__file__)),
                            "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5)
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""
def norm_market(raw, team, home, away):
    """Normalize a lines-file market string to the v5 board vocabulary.
    Returns the canonical market, or None when the string is unrecognized."""
    mk = re.sub(r"\s+", " ", (raw or "").strip().upper().replace("_", " "))
    pre, head, tail = "", mk.partition(" ")[0], mk.partition(" ")[2]
    if tail and head in PERIODS: pre, mk = head + "_", tail
    if mk == "TEAM TOTAL":
        if team == home: return pre + "HOME_TT"
        if team == away: return pre + "AWAY_TT"
        return None
    base = MARKET_ALIASES.get(mk, mk)
    if base in GAME_BASE or base in PROP_BASE: return pre + base
    if base == "SGP" and not pre: return "SGP"
    return None

def picks_for(o):
    """Adapt one stamped board row to Phase 0 picks-vocabulary rows.
    Returns a list (empty when the market has no picks representation)."""
    home, away, mk = o["home"], o["away"], o["market"]
    pre, base = "", mk
    head, sep, tail = mk.partition("_")
    if sep and head in PERIODS: pre, base = head, tail
    out = []
    def add(pick, price, player=""):
        if price == "": return
        r = {c: o[c] for c in LINEAGE}
        r.update(sport="NFL", game=f"{away} @ {home}", game_date=o["game_date"],
                 pick=pick, price="%g" % float(price), model_p="", player=player)
        out.append(r)
    prefix = "1H " if pre == "1H" else ""
    if o["player"]:
        if base == "ATD" and not pre:
            add(f"{o['player']} Anytime TD", o["price_a"], o["player"])
        elif base in PICK_WORDS:
            w = PICK_WORDS[base]
            add(f"{prefix}{o['player']} Over {'%g' % float(o['line'])} {w}", o["price_a"], o["player"])
            add(f"{prefix}{o['player']} Under {'%g' % float(o['line'])} {w}", o["price_b"], o["player"])
        return out
    if pre not in ("", "1H"): return out
    ln = float(o["line"])
    if base == "SPREAD":
        add(f"{prefix}{home} {ln:+g}", o["price_a"]); add(f"{prefix}{away} {-ln:+g}", o["price_b"])
    elif base == "ML":
        add(f"{prefix}{home} ML", o["price_a"]); add(f"{prefix}{away} ML", o["price_b"])
    elif base == "TOTAL":
        add(f"{prefix}Over {'%g' % ln}", o["price_a"]); add(f"{prefix}Under {'%g' % ln}", o["price_b"])
    elif base in ("HOME_TT", "AWAY_TT"):
        team = home if base == "HOME_TT" else away
        add(f"{prefix}{team} Over {'%g' % ln}", o["price_a"]); add(f"{prefix}{team} Under {'%g' % ln}", o["price_b"])
    return out

def main(pp, lp, out, cutoff_arg=None):
    built_at = datetime.now(CT)
    cutoff = parse_ts(cutoff_arg) if cutoff_arg else built_at
    if cutoff is None:
        print(f"FATAL: unparseable --cutoff {cutoff_arg!r}", file=sys.stderr); return 2
    run_id, git_sha = uuid.uuid4().hex, repo_sha()
    proj_sha, lines_sha = file_sha(pp), file_sha(lp)
    snapshot_id = "proj-" + proj_sha[:16]
    proj = {(r["home"].strip(), r["away"].strip()): r for r in csv.DictReader(open(pp))}
    lines = list(csv.DictReader(open(lp)))
    # Per-game kickoff: every lines row must carry the same parseable game_start.
    starts, start_bad = {}, set()
    for r in lines:
        key = (r["home"].strip(), r["away"].strip()); k = parse_ts(r.get("game_start"))
        if k is None: start_bad.add(key)
        elif key in starts and starts[key] != k: start_bad.add(key)
        else: starts[key] = k
    def game_gate(key):
        """None when the game's inputs are provably pre-cutoff, else the reason."""
        if key not in proj: return "no projection for game"
        p = proj[key]
        miss = [f for f in ("game_date", "asof_ts", "producer", "model") if not (p.get(f) or "").strip()]
        if miss: return "projections missing provenance: " + ", ".join(miss)
        asof = parse_ts(p["asof_ts"])
        if asof is None: return "projections asof_ts unparseable"
        if not valid_date(p["game_date"]): return "projections game_date invalid"
        if fin(p["home_proj"]) is None or fin(p["away_proj"]) is None:
            return "nonfinite projection for game"
        if key in start_bad or key not in starts:
            return "game_start missing, unparseable or conflicting"
        kick = starts[key]
        if kick.astimezone(CT).strftime("%Y-%m-%d") != p["game_date"].strip():
            return "game_start date does not match projections game_date"
        if kick <= cutoff: return "kickoff at or before forecast cutoff"
        if asof >= kick: return "projections as-of at or after kickoff"
        if asof > cutoff: return "projections as-of after forecast cutoff"
        return None
    gates = {key: game_gate(key) for key in {(r["home"].strip(), r["away"].strip()) for r in lines}}
    rows, bad, picks, no_picks = [], [], [], []
    for r in lines:
        key = (r["home"].strip(), r["away"].strip())
        if gates[key]: bad.append((r, gates[key])); continue
        p, player = proj[key], (r.get("player") or "").strip()
        cap = parse_ts(r.get("capture_time_ct"))
        if cap is None: bad.append((r, "line capture_time_ct missing or unparseable")); continue
        if cap >= starts[key]: bad.append((r, "line captured at or after kickoff")); continue
        if cap > cutoff: bad.append((r, "line captured after forecast cutoff")); continue
        mk = norm_market(r["market"], (r.get("team") or "").strip(), key[0], key[1])
        if mk is None: bad.append((r, f"unknown market {r['market']!r}")); continue
        o = {c: (r.get(c) or "").strip() for c in COLS}
        o.update(sport="NFL", market=mk, home=key[0], away=key[1],
                 home_proj=p["home_proj"], away_proj=p["away_proj"])
        ln = fin(o["line"])
        if ln is None: bad.append((r, "line missing or nonfinite")); continue
        if not (odds_ok(o["price_a"]) and odds_ok(o["price_b"])):
            bad.append((r, "price missing, malformed or invalid American odds")); continue
        if player:
            if o["team"] not in key: bad.append((r, "prop team must equal home or away")); continue
            if o["proj"] and fin(o["proj"]) is None: bad.append((r, "nonfinite prop projection")); continue
            if any(y in mk for y in YARD) and ln < 1.5: bad.append((r, "yardage line < 1.5")); continue
            a, b = imp(o["price_a"]), imp(o["price_b"])
            if a and b:
                pa = a/(a+b)
                if not 0.03 <= pa <= 0.97: bad.append((r, f"implausible pair (over prob {pa:.2f})")); continue
        gd = p["game_date"].strip()
        o.update(event_id=f"NFL_{gd.replace('-', '')}_{slug(key[1])}_at_{slug(key[0])}",
                 game_date=gd, player_id=slug(player), forecast_created_at=cutoff.isoformat(),
                 runner_id=RUNNER_ID, runner_version=RUNNER_VERSION, git_sha=git_sha,
                 model_pin=f"{p['producer'].strip()}/{p['model'].strip()}",
                 feature_snapshot_id=snapshot_id,
                 feature_asof_timestamp=parse_ts(p["asof_ts"]).isoformat(),
                 line_capture_time_ct=cap.isoformat(),
                 schema_version=SCHEMA_VERSION, run_id=run_id)
        missing = [f for f in LINEAGE if f not in ("git_sha", "player_id") and not o[f]]
        if missing: bad.append((r, "lineage incomplete: " + ", ".join(missing))); continue
        rows.append(o)
        pr = picks_for(o)
        if not pr: no_picks.append(o)
        picks.extend(pr)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, OUT_COLS); w.writeheader(); w.writerows(rows)
    picks_path = out[:-4] + ".picks.csv" if out.endswith(".csv") else out + ".picks.csv"
    with open(picks_path, "w", newline="") as f:
        w = csv.DictWriter(f, PICKS_COLS); w.writeheader(); w.writerows(picks)
    manifest = {
        "schema_version": SCHEMA_VERSION, "runner_id": RUNNER_ID,
        "runner_version": RUNNER_VERSION, "runner_file": "engine/nfl_build_board.py",
        "runner_sha256": file_sha(os.path.abspath(__file__)),
        "git_sha": git_sha or None, "run_id": run_id,
        "built_at": built_at.isoformat(), "forecast_created_at": cutoff.isoformat(),
        "cutoff_ts": cutoff.isoformat(),
        "inputs": {"projections": {"path": pp, "sha256": proj_sha},
                   "lines": {"path": lp, "sha256": lines_sha}},
        "outputs": {"board": {"path": out, "sha256": file_sha(out), "rows": len(rows)},
                    "picks": {"path": picks_path, "sha256": file_sha(picks_path), "rows": len(picks)}},
        "games": [{"event_id": f"NFL_{proj[k]['game_date'].strip().replace('-', '')}_{slug(k[1])}_at_{slug(k[0])}",
                   "home": k[0], "away": k[1], "game_date": proj[k]["game_date"].strip(),
                   "model_pin": f"{proj[k]['producer'].strip()}/{proj[k]['model'].strip()}",
                   "projections_asof_ts": parse_ts(proj[k]["asof_ts"]).isoformat(),
                   "kickoff_ts": starts[k].isoformat()}
                  for k in sorted(starts) if k in proj and not gates.get(k)],
        "rejected": [{"home": (r.get("home") or ""), "away": (r.get("away") or ""),
                      "player": (r.get("player") or ""), "market": (r.get("market") or ""),
                      "line": (r.get("line") or ""), "reason": why} for r, why in bad],
        "counts": {"lines_rows": len(lines), "emitted": len(rows),
                   "picks_rows": len(picks), "rejected": len(bad),
                   "no_picks_representation": len(no_picks)},
    }
    manifest_path = out[:-4] + ".manifest.json" if out.endswith(".csv") else out + ".manifest.json"
    with open(manifest_path, "w") as f: json.dump(manifest, f, indent=1)
    print(f"wrote {len(rows)} rows to {out}; rejected {len(bad)}")
    print(f"wrote {len(picks)} picks rows to {picks_path}; manifest {manifest_path}")
    for o in no_picks:
        print("  NO_PICKS", o["player"] or "", o["market"], o["line"],
              "-> no picks-vocabulary representation (board row kept)")
    for r, why in bad: print("  REJECT", r.get("player") or "", r.get("market"), r.get("line"), "->", why)
    return 0

if __name__ == "__main__":
    args = sys.argv[1:]
    cutoff_arg = None
    if "--cutoff" in args:
        i = args.index("--cutoff"); cutoff_arg = args[i + 1]; del args[i:i + 2]
    elif any(a.startswith("--cutoff=") for a in args):
        cutoff_arg = next(a.split("=", 1)[1] for a in args if a.startswith("--cutoff="))
        args = [a for a in args if not a.startswith("--cutoff=")]
    sys.exit(main(args[0], args[1], args[2], cutoff_arg))
