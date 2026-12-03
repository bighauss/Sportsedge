"""Run every data_sources adapter over the cached samples in $DATA_SOURCES_ROOT/raw and
write aggregate coverage (no raw values) to research/data_sources/reports/coverage.{csv,md}.
PAPER / 0u / NON_COUNTED."""
from __future__ import annotations
import glob, json
from pathlib import Path
import pandas as pd
from .adapters._base import REL, CON, WEB
from .adapters import nflverse, hoopr_mbb, sdv, web_json, golfastr

OUT = Path(__file__).parent / "reports"


def _range(s):
    s = pd.to_datetime(s, utc=True, errors="coerce").dropna()
    return (s.min().strftime("%Y-%m-%d"), s.max().strftime("%Y-%m-%d")) if len(s) else (None, None)


def rec(name, sport, df, time_col, note="", **extra):
    a, b = _range(df[time_col]) if time_col in df else (None, None)
    asof = float(df["available_at_utc"].notna().mean()) if "available_at_utc" in df and len(df) else None
    r = dict(dataset=name, sport=sport, rows=len(df), cols=df.shape[1], first=a, last=b,
             asof_share=None if asof is None else round(asof, 4),
             asof_basis=",".join(sorted(set(df["asof_basis"].astype(str)))) if "asof_basis" in df and len(df) else "",
             note=note)
    r.update({k: v for k, v in df.attrs.items()})
    r.update(extra)
    print(json.dumps(r, default=str))
    return r


def run():
    rows = []
    N = REL / "nflverse_nflverse-data"
    g = nflverse.load_games(part="pregame")
    rows.append(rec("nflverse games (pregame cols)", "NFL", g, "kickoff_utc", "betting/result/temp/wind/actual-QB cols dropped"))
    res = nflverse.load_games(part="results")
    rows.append(rec("nflverse games (results)", "NFL", res, "kickoff_utc", "grading only"))
    inj = nflverse.load_injuries(N / "injuries" / "injuries_2025.parquet", g)
    rows.append(rec("nflverse injuries 2025", "NFL", inj, "kickoff_utc", "no publication timestamp; kickoff assumed",
                    unmatched_game=int(inj.game_id.isna().sum())))
    dc = nflverse.load_depth_charts(N / "depth_charts" / "depth_charts_2025.parquet")
    rows.append(rec("nflverse depth_charts 2025", "NFL", dc, "pulled_utc", "pull timestamps", distinct_pulls=int(dc.pulled_utc.nunique())))
    for f, lab in (("officials/officials.parquet", "nflverse officials"), ("snap_counts/snap_counts_2025.parquet", "nflverse snap_counts 2025 (post-game)"),
                   ("ftn_charting/ftn_charting_2025.parquet", "nflverse ftn_charting 2025 (post-game; date_pulled is a later re-pull, not as-of)"),
                   ("weekly_rosters/roster_weekly_2025.parquet", "nflverse weekly rosters 2025")):
        d = pd.read_parquet(N / f)
        rows.append(rec(lab, "NFL", d.assign(available_at_utc=pd.NaT, asof_basis="none"), "date_pulled" if "date_pulled" in d else "_",
                        seasons=f"{int(d.season.min())}-{int(d.season.max())}"))

    sch = hoopr_mbb.load_schedule()
    rows.append(rec("hoopR mbb schedule 2026 (pregame cols)", "CBB", sch, "tip_utc"))
    tb = hoopr_mbb.load_team_box()
    rows.append(rec("hoopR mbb team_box 2026 (post-game; use prior_rolling)", "CBB", tb, "tip_utc"))

    S = REL / "sportsdataverse_sportsdataverse-data"
    nba = sdv.load_nba_injury_report(S / "nba_stats_injury_report" / "injury_report_2025.parquet")
    rows.append(rec("sdv NBA official injury report 2025", "NBA", nba, "report_utc", "timestamped; post-tip rows dropped",
                    distinct_reports=int(nba.report_utc.nunique())))
    nhl = sdv.load_nhl_pregame_snapshots(S / "nhl_pregame_snapshots" / "nhl_pregame_snapshots_2027.parquet")
    rows.append(rec("sdv NHL pregame snapshots 2027", "NHL", nhl, "start_time_utc", "valid_from timestamps; post-start dropped"))
    portal = sdv.load_cfb_portal(sorted(glob.glob(str(S / "cfb_team_portal" / "*.parquet"))))
    rows.append(rec("sdv CFB team portal", "CFB", portal, "_", seasons=f"{portal.season.min()}-{portal.season.max()}"))
    parks = sdv.load_mlb_parks()
    rows.append(rec("sdv MLB park dimensions", "MLB", parks, "_", seasons=f"{parks.season.min()}-{parks.season.max()}"))
    ms = pd.read_parquet(S / "mlb_schedules" / "mlb_schedule_2025.parquet")
    rows.append(rec("sdv MLB schedule 2025", "MLB", ms.assign(available_at_utc=pd.NaT, asof_basis="none"), "game_datetime"))

    for body in glob.glob(str(WEB / "statsapi.mlb.com" / "*.body")):
        meta = body.replace(".body", ".meta.json")
        fu = pd.to_datetime(json.load(open(meta)).get("fetched_utc"), utc=True)
        d = web_json.mlb_schedule(open(body).read(), fu)
        rows.append(rec("MLB statsapi schedule+probables+weather (one day)", "MLB", d, "start_utc", "historical day -> post_hoc_risk",
                        post_hoc_risk_share=float(d.post_hoc_risk.mean())))
    for body in glob.glob(str(WEB / "api-web.nhle.com" / "*.body")):
        d = web_json.nhl_schedule(open(body).read())
        rows.append(rec("NHL api-web schedule (one week)", "NHL", d.assign(available_at_utc=pd.NaT, asof_basis="none"), "start_utc"))
    for body in glob.glob(str(WEB / "site.api.espn.com" / "*injuries*.body")):
        sp = "NFL" if "football_nfl" in body else "CBB"
        d = web_json.espn_injuries(open(body).read(), sp)
        rows.append(rec(f"ESPN site injuries snapshot ({sp})", sp, d, "news_utc", "current snapshot only"))

    G = REL / "array-carpenter_golfastr"
    h = golfastr.load_holes(G / "holes" / "holes_2025.parquet")
    sched = pd.read_parquet(G / "schedules" / "schedule_2025.parquet") if (G / "schedules" / "schedule_2025.parquet").exists() else None
    rs = golfastr.round_scores(h, sched)
    r1 = golfastr.first_round_table(rs)
    rows.append(rec("golfastr holes 2025 (ESPN cols only)", "PGA", h, "_", events=int(h.tournament_id.nunique()),
                    players=int(h.player_id.nunique())))
    rows.append(rec("golfastr derived complete rounds 2025", "PGA", rs, "start_date" if "start_date" in rs else "_",
                    r1_rows=len(r1), events_with_schedule=int(rs.start_date.notna().groupby(rs.tournament_id).any().sum()) if "start_date" in rs else 0))
    df = pd.DataFrame(rows)
    OUT.mkdir(exist_ok=True)
    df.to_csv(OUT / "coverage.csv", index=False)
    with open(OUT / "coverage.md", "w") as f:
        f.write("# Model-input coverage (measured on cached samples)\n\nGenerated by `python -m research.data_sources.coverage`. "
                "`asof_share` = share of rows with a usable as-of timestamp after leakage filters. PAPER / 0u / NON_COUNTED.\n\n")
        cols = ["dataset", "sport", "rows", "cols", "first", "last", "asof_share", "asof_basis", "note"]
        f.write("| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n")
        for _, r in df.iterrows():
            f.write("| " + " | ".join("" if pd.isna(r[c]) else str(r[c]) for c in cols) + " |\n")
        extra = [c for c in df.columns if c not in cols]
        f.write("\n## Extra counters\n\n")
        for _, r in df.iterrows():
            ex = {c: r[c] for c in extra if not pd.isna(r[c])}
            if ex:
                f.write(f"- **{r['dataset']}**: " + ", ".join(f"{k}={v}" for k, v in ex.items()) + "\n")
    return df


if __name__ == "__main__":
    run()
