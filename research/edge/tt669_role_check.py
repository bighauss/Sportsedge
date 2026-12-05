"""#669 Dec 2 role check: rebuild the away-underdog FG TT Over cell with roles stamped from an independent source.

PAPER / 0u. Role source: ESPN game summary `pickcenter[0]` (DraftKings, home-perspective spread + favourite flags),
not the Dec 2 DK close capture whose spread/ML rows are away-perspective. Pool rows are Rocky's graded_pool.csv
(Drive 1ikHW0T7CuP2D6MMvDM5cuzPIHs8Z1ywU); pool data is NOT committed (public repo).
Usage: python research/edge/tt669_role_check.py POOL.csv ESPN_CACHE_DIR
ESPN_CACHE_DIR holds sb_<date>.json scoreboards and sum_<event>.json summaries (fetched by this script if absent).
"""
import datetime as dt, json, os, sys, urllib.request
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research" / "torvik_pace_forward")); sys.path.insert(0, str(ROOT / "research" / "edge"))
import forward as F  # noqa: E402
import segment_hunt_cbb_pool as H  # noqa: E402

BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/"
EXTRA = {"mississippi": "ole miss", "southeastern louisiana": "se louisiana", "mississippi valley": "mississippi valley state"}


def _get(url, path):
    if not os.path.exists(path):
        Path(path).write_bytes(urllib.request.urlopen(url, timeout=30).read())
    return json.loads(Path(path).read_text())


def _key(s):
    n = F.norm(s); return EXTRA.get(n, n).replace(" ", "")


def event_id(cache, date, game):
    a, h = game.split(" @ ")
    for d in (date, (dt.date.fromisoformat(date) + dt.timedelta(days=1)).isoformat()):
        hits = set()
        for e in _get(BASE + f"scoreboard?dates={d.replace('-', '')}&groups=50&limit=500", f"{cache}/sb_{d}.json")["events"]:
            c = {x["homeAway"]: x for x in e["competitions"][0]["competitors"]}
            nm = lambda x: {F.norm(x["team"].get(k, "")).replace(" ", "") for k in ("location", "shortDisplayName", "displayName", "abbreviation")}
            ok = lambda n, x: any(n == m or (len(n) > 4 and (n in m or m in n)) for m in nm(x))
            if ok(_key(h), c["home"]) and ok(_key(a), c["away"]):
                hits.add(e["id"])
        if len(hits) == 1:
            return hits.pop()
    return None


def run(pool, cache):
    df, nba, sha = H.load(pool)
    tt = df[df.family.isin(["TEAM_TOTAL", "AWAY_TT", "HOME_TT"]) & df.pick.str.contains(" Over ")]
    cell, unresolved = [], 0
    for r in tt.itertuples(index=False):
        eid = event_id(cache, r.date, r.game)
        if eid is None:
            unresolved += 1; continue
        pc = _get(BASE + f"summary?event={eid}", f"{cache}/sum_{eid}.json").get("pickcenter") or []
        if not pc or pc[0]["homeTeamOdds"].get("favorite") == pc[0]["awayTeamOdds"].get("favorite"):
            unresolved += 1; continue
        venue = H.parse(r)["venue"]
        if venue == "away" and pc[0]["homeTeamOdds"].get("favorite"):
            cell.append(r)
    summ = lambda xs: dict(n=len(xs), record=f"{sum(x.outcome == 'WIN' for x in xs)}-{sum(x.outcome == 'LOSS' for x in xs)}",
                           roi=round(mean(x.units for x in xs), 4) if xs else None)
    return dict(status="RESEARCH_ONLY_PAPER_0U", pool_sha256=sha, nba_rows_excluded=nba, fg_tt_over_rows=len(tt),
                role_unresolved=unresolved, all=summ(cell), excl_dec2=summ([x for x in cell if x.date != "2026-12-02"]),
                dec2_only=summ([x for x in cell if x.date == "2026-12-02"]),
                gate_d=summ([x for x in cell if x.date <= "2026-11-18"]), from_nov30=summ([x for x in cell if x.date >= "2026-11-30"]))


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1], sys.argv[2]), indent=1))
