"""H2: MLB batter hits with opportunity, opposing starter and park (PREREGISTRATION_H2.md). PAPER / 0u / NON_COUNTED.

H2 = H1's batter hit rate, plus
  opportunity : PA pmf from the batter's lineup slot in his PREVIOUS appearance (1-9 or bench) x home/away,
                an empirical table (training seasons only);
  starter     : the opposing DK-listed probable starter (pitcher_strikeouts quote opened before the hits quote's
                close); his H/PA allowed shrunk (M_P) to his previous season, shrunk to league; p = w*log5 + (1-w)*p_bat;
  park        : home-park H/PA over league, regressed 50% (training seasons only).
Fitting uses 2023-2025 Statcast only (grid for M_P, w on 2025 with tables from 2023-2024). The 2026 PropLine window
(Sep 15-27) is never used for fitting.

  fit   --statcast-dir DIR --out PARAMS.json
  score --params PARAMS.json --cohort H1_COHORT.json --propline A.gz B.gz --statcast-dir DIR --out RESULT.json
"""
import argparse, collections, csv, datetime as dt, gzip, json, math, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "prop_clv"))
import h1_hits as H1  # noqa: E402
from k1_vs_reversion import TEAM  # noqa: E402

PARK_REG, PA_CAP, M_P_GRID, W_GRID = 0.5, 7, (100, 200, 400, 800, 1600), (0.0, 0.3, 0.45, 0.6, 0.75)
TRAIN, FIT_SEASON = (2023, 2024, 2025), 2025


def load(statcast_dir):
    import pandas as pd
    cols = ["game_pk", "game_date", "game_type", "batter", "pitcher", "events", "inning_topbot", "home_team",
            "away_team", "at_bat_number"]
    tabs = []
    for y in (2023, 2024, 2025, 2026):
        d = pd.read_parquet(Path(statcast_dir) / f"mlb_statcast_{y}.parquet", columns=cols)
        d = d[(d.game_type == "R") & d.events.notna() & (d.events != "truncated_pa")].copy()
        d["season"] = y; tabs.append(d)
    d = pd.concat(tabs)
    d["game_date"] = pd.to_datetime(d.game_date).dt.date
    top = d.inning_topbot == "Top"
    d["bat_team"] = d.away_team.where(top, d.home_team); d["fld_team"] = d.home_team.where(top, d.away_team)
    d["h"] = d.events.isin(H1.HIT_EVENTS).astype(int)
    b = d.groupby(["game_pk", "game_date", "season", "bat_team", "home_team", "batter"]).agg(
        pa=("h", "size"), h=("h", "sum"), first_ab=("at_bat_number", "min")).reset_index()
    b["order"] = b.groupby(["game_pk", "bat_team"]).first_ab.rank(method="first")
    b["slot"] = b.order.where(b.order <= 9, 0).astype(int)
    b["is_home"] = (b.bat_team == b.home_team).astype(int)
    p = d.groupby(["game_pk", "game_date", "season", "fld_team", "pitcher"]).agg(
        pa=("h", "size"), h=("h", "sum"), first_ab=("at_bat_number", "min")).reset_index()
    p["is_start"] = p.groupby(["game_pk", "fld_team"]).first_ab.rank(method="first") == 1
    return b.sort_values(["game_date", "game_pk"]), p.sort_values(["game_date", "game_pk"])


def pa_table(b, seasons):
    """(prev_slot, is_home) -> pmf over PA 1..PA_CAP, from batter-games whose previous appearance is in `seasons`."""
    b = b.sort_values(["batter", "game_date", "game_pk"]).copy()
    b["prev_slot"] = b.groupby("batter").slot.shift(1)
    b = b[b.season.isin(seasons) & b.prev_slot.notna()]
    cnt = collections.defaultdict(lambda: [0] * (PA_CAP + 1))
    for s, hm, pa in zip(b.prev_slot.astype(int), b.is_home, b.pa.clip(upper=PA_CAP)):
        cnt[f"{s}|{hm}"][pa] += 1
    pooled = [sum(v[n] for v in cnt.values()) for n in range(PA_CAP + 1)]
    cnt["pooled"] = pooled
    return {k: [c / sum(v) for c in v] for k, v in cnt.items()}


def park_table(b, seasons):
    t = b[b.season.isin(seasons)]
    L = t.h.sum() / t.pa.sum(); g = t.groupby("home_team").agg(h=("h", "sum"), pa=("pa", "sum"))
    return {k: 1 + PARK_REG * ((r.h / r.pa) / L - 1) for k, r in g.iterrows()}


def log5(pb, pp, L):
    a = pb * pp / L; c = (1 - pb) * (1 - pp) / (1 - L)
    return a / (a + c)


def pmf_hits(pa_pmf, p):
    out = [0.0] * (PA_CAP + 1)
    for n, wn in enumerate(pa_pmf):
        if wn:
            for k, pk in enumerate(H1.binom(n, p)):
                out[k] += wn * pk
    return out


class State:
    def __init__(self):
        self.lg_h = self.lg_pa = 0
        self.bat = collections.defaultdict(lambda: [0, 0]); self.pit = collections.defaultdict(lambda: [0, 0])
        self.last_slot = {}; self.last_team = {}; self.pit_team = {}

    def add(self, bday, pday):
        for r in bday.itertuples(index=False):
            k = (int(r.season), int(r.batter)); self.bat[k][0] += int(r.h); self.bat[k][1] += int(r.pa)
            self.last_slot[int(r.batter)] = (int(r.slot), r.bat_team); self.lg_h += int(r.h); self.lg_pa += int(r.pa)
        for r in pday.itertuples(index=False):
            k = (int(r.season), int(r.pitcher)); self.pit[k][0] += int(r.h); self.pit[k][1] += int(r.pa)
            self.pit_team[int(r.pitcher)] = r.fld_team

    def p_bat(self, batter, season):
        L = self.lg_h / self.lg_pa
        ph, ppa = self.bat[(season - 1, batter)]
        prior = (ph + H1.M_PRIOR * L) / (ppa + H1.M_PRIOR) if ppa else L
        ch, cpa = self.bat[(season, batter)]
        return (ch + H1.M_BAT * prior) / (cpa + H1.M_BAT)

    def p_pit_parts(self, pitcher, season):
        """returns (current h, current pa, prior rate) so M_P can be applied later."""
        L = self.lg_h / self.lg_pa
        ph, ppa = self.pit[(season - 1, pitcher)]
        prior = (ph + H1.M_PRIOR * L) / (ppa + H1.M_PRIOR) if ppa else L
        ch, cpa = self.pit[(season, pitcher)]
        return ch, cpa, prior


def h2_prob(pb, pit_parts, L, M_P, w, park_f, pa_pmf, line):
    p = pb
    if pit_parts is not None:
        ch, cpa, prior = pit_parts
        p = w * log5(pb, (ch + M_P * prior) / (cpa + M_P), L) + (1 - w) * pb
    p = min(max(p * park_f, 1e-4), 0.999)
    return H1.p_over(pmf_hits(pa_pmf, p), line)


def fit(a):
    b, p = load(a.statcast_dir)
    pat = pa_table(b, (2023, 2024)); park = park_table(b, (2023, 2024))
    starters = {(int(r.game_pk), r.fld_team): int(r.pitcher) for r in p[p.is_start].itertuples(index=False)}
    gteams = b.groupby("game_pk").bat_team.agg(lambda s: tuple(sorted(set(s)))).to_dict()
    st, feats = State(), []
    bdays = dict(tuple(b.groupby("game_date"))); pdays = dict(tuple(p.groupby("game_date")))
    for day in sorted(bdays):
        g = bdays[day]
        if st.lg_pa and day.year == FIT_SEASON:
            L = st.lg_h / st.lg_pa
            for r in g.itertuples(index=False):
                ls = st.last_slot.get(int(r.batter))
                if ls is None or f"{ls[0]}|{int(r.is_home)}" not in pat:
                    continue
                fld = [t for t in gteams.get(int(r.game_pk), ()) if t != r.bat_team]
                sp = starters.get((int(r.game_pk), fld[0])) if len(fld) == 1 else None
                feats.append((st.p_bat(int(r.batter), day.year), st.p_pit_parts(sp, day.year) if sp else None, L,
                              park.get(r.home_team, 1.0), pat[f"{ls[0]}|{int(r.is_home)}"], int(r.h)))
        st.add(g, pdays.get(day, p.iloc[:0]))
    grid = {}
    for M_P in M_P_GRID:
        for w in W_GRID:
            ll = 0.0
            for pb, pp, L, pf, pmf, h in feats:
                q = min(max(h2_prob(pb, pp, L, M_P, w, pf, pmf, 0.5), 1e-6), 1 - 1e-6)
                ll -= math.log(q if h >= 1 else 1 - q)
            grid[f"{M_P}|{w}"] = round(ll / len(feats), 6)
    best = min(grid, key=grid.get); M_P, w = best.split("|")
    out = dict(fit_rows=len(feats), fit_season=FIT_SEASON, grid_logloss=grid, M_P=float(M_P), w=float(w),
               pa_table=pa_table(b, TRAIN), park=park_table(b, TRAIN), park_reg=PARK_REG)
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: out[k] for k in ("fit_rows", "M_P", "w")}), json.dumps(grid))


def listed_pitchers(paths):
    """event_id -> [(pitcher_id, earliest opening_at)] from DK pitcher_strikeouts quotes (outcome columns dropped)."""
    ev = collections.defaultdict(dict)
    for pth in paths:
        for r in csv.DictReader(gzip.open(pth, "rt")):
            if r["bookmaker"] == "draftkings" and r["market"] == "pitcher_strikeouts" and r["player_id"].startswith("mlb:"):
                t = r["opening_at"] or r["closing_at"]
                if t:
                    pid = int(r["player_id"][4:]); t = H1.ts(t)
                    ev[r["event_id"]][pid] = min(t, ev[r["event_id"]].get(pid, t))
    return ev


def score(a):
    prm = json.loads(Path(a.params).read_text())
    coh = json.loads(Path(a.cohort).read_text())
    b, p = load(a.statcast_dir)
    lp = listed_pitchers(a.propline)
    reqs = []
    for kind, rows in (("c", coh["close"]), ("o", coh["open"])):
        for i, x in enumerate(rows):
            gd = dt.date.fromisoformat(x["game_date"])
            t = H1.ts(x["key"].split("|", 3)[3]) if kind == "c" else H1.ts(x["opening_at"])
            cut = H1.known_cutoff(t)
            if kind == "c":
                cut = min(cut, gd - dt.timedelta(days=1))
            reqs.append((cut, kind, i, x, t))
    reqs.sort(key=lambda r: r[0])
    st, P, census, j, ABL = State(), {}, collections.Counter(), 0, {}
    bdays = dict(tuple(b.groupby("game_date"))); pdays = dict(tuple(p.groupby("game_date")))

    def serve(before):
        nonlocal j
        while j < len(reqs) and reqs[j][0] < before:
            cut, kind, i, x, t = reqs[j]; j += 1
            season = dt.date.fromisoformat(x["game_date"]).year
            home, away = TEAM.get(x["home"]), TEAM.get(x["away"])
            ls = st.last_slot.get(x["batter"])
            team = ls[1] if ls else None
            if home is None or away is None or team not in (home, away):
                census[f"{kind}_TEAM_UNRESOLVED_POOLED_PA_NO_STARTER_NO_PARK"] += 1
                P[(kind, i)] = h2_prob(st.p_bat(x["batter"], season), None, st.lg_h / st.lg_pa, prm["M_P"], prm["w"], 1.0,
                                       prm["pa_table"]["pooled"], x["line"])
                continue
            is_home = int(team == home); opp = away if is_home else home
            sps = [pid for pid, t0 in lp.get(x["event_id"], {}).items() if t0 < t and st.pit_team.get(pid) == opp]
            if len(sps) != 1:
                census[f"{kind}_NO_UNIQUE_OPPOSING_LISTED_STARTER"] += 1
            pmf = prm["pa_table"].get(f"{ls[0]}|{is_home}") or prm["pa_table"]["pooled"]
            pb, L = st.p_bat(x["batter"], season), st.lg_h / st.lg_pa
            pp = st.p_pit_parts(sps[0], season) if len(sps) == 1 else None
            pf = prm["park"].get(home, 1.0)
            P[(kind, i)] = h2_prob(pb, pp, L, prm["M_P"], prm["w"], pf, pmf, x["line"])
            ABL[(kind, i)] = dict(no_slot=h2_prob(pb, pp, L, prm["M_P"], prm["w"], pf, prm["pa_table"]["pooled"], x["line"]),
                                  no_starter=h2_prob(pb, None, L, prm["M_P"], prm["w"], pf, pmf, x["line"]),
                                  no_park=h2_prob(pb, pp, L, prm["M_P"], prm["w"], 1.0, pmf, x["line"]))
            census[f"{kind}_PRICED"] += 1

    for day in sorted(bdays):
        if st.lg_pa:
            serve(day)
        st.add(bdays[day], pdays.get(day, p.iloc[:0]))
    serve(dt.date.max)
    return P, ABL, census


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fit"); f.add_argument("--statcast-dir", required=True); f.add_argument("--out", required=True)
    s = sub.add_parser("score"); s.add_argument("--propline", nargs="+", required=True)
    for k in ("--params", "--cohort", "--statcast-dir", "--out", "--h1-rows"):
        s.add_argument(k, required=True)
    a = ap.parse_args(argv)
    if a.cmd == "fit":
        fit(a)
    else:
        run(a)


def run(a):
    """Tests (k = 3, alpha = 0.05/3): B1 H2 vs DK close, B2 H2 vs H1, B3 H2 open-to-close beyond reversion."""
    H1.ALPHA = 0.05 / 3
    P, ABL, census = score(a)
    coh = json.loads(Path(a.cohort).read_text())
    idx = {x["key"]: i for i, x in enumerate(coh["close"])}
    rows = json.loads(Path(a.h1_rows).read_text())
    for r in rows:
        i = idx[r["key"]]; r["p_h2"] = P[("c", i)]
        for k, v in ABL.get(("c", i), {}).items():
            r["p_" + k] = v
    abl_rows = [r for r in rows if "p_no_slot" in r]
    orows = [dict(x, p_h1=P[("o", i)], p_close=x["p_market"]) for i, x in enumerate(coh["open"])]
    sig = lambda rs: [(1 if x["p_h1"] > x["p_open"] else -1) * (x["p_close"] - x["p_open"]) for x in rs if abs(x["p_h1"] - x["p_open"]) >= 0.05]
    dis = [x for x in orows if abs(x["p_h1"] - x["p_open"]) >= 0.05 and (x["p_h1"] - x["p_open"]) * (0.5 - x["p_open"]) < 0]
    sh = sig(orows)
    res = dict(status="RESEARCH_ONLY_PAPER_0U_NON_COUNTED", prereg="PREREGISTRATION_H2.md", alpha_each=H1.ALPHA,
               census=dict(census), n=len(rows), events=len({r["event_id"] for r in rows}),
               brier={k: round(H1.brier(rows, k), 5) for k in ("p_h2", "p_h1", "p_market")},
               logloss={k: round(H1.logloss(rows, k), 5) for k in ("p_h2", "p_h1", "p_market")},
               B1_h2_minus_dk=H1.boot(rows, lambda rs: H1.brier(rs, "p_h2") - H1.brier(rs, "p_market")),
               B2_h2_minus_h1=H1.boot(rows, lambda rs: H1.brier(rs, "p_h2") - H1.brier(rs, "p_h1")),
               mean=dict(p_h2=round(sum(r["p_h2"] for r in rows) / len(rows), 4), over_rate=round(sum(r["y"] for r in rows) / len(rows), 4)),
               ablation_descriptive=dict(n=len(abl_rows), **{k: round(H1.brier(abl_rows, k), 5) for k in ("p_h2", "p_no_slot", "p_no_starter", "p_no_park", "p_market")}),
               open_close=dict(n=len(orows), b_h2=round(H1.b_model(orows), 4), B3_b_h2=H1.boot(orows, H1.b_model),
                               H2_signed=dict(acted=len(sh), mean_pp=round(100 * sum(sh) / len(sh), 3) if sh else None),
                               disagreement=dict(n=len(dis), mean_move_toward_H2_pp=round(100 * sum(
                                   (1 if x["p_h1"] > x["p_open"] else -1) * (x["p_close"] - x["p_open"]) for x in dis) / len(dis), 3) if dis else None)))
    res["B1_pass"] = res["B1_h2_minus_dk"]["ci"][1] < 0
    res["B2_pass"] = res["B2_h2_minus_h1"]["ci"][1] < 0
    res["B3_pass"] = res["open_close"]["B3_b_h2"]["ci"][0] > 0
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
