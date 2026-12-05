"""R1: Retrosheet-only MLB challenger, lagged batting order + home-plate umpire (PREREGISTRATION_R1.md). PAPER / 0u.

Data: Retrosheet season CSV zips (retro_acquire.py manifest). Strictly past-only state: every feature for a game on
date D uses only games dated before D. Outcome evaluation only (no DK prices here). The 2026 PropLine window is not
used. Market-relative testing waits for 2027 DK forward capture after the freeze.

K model (starting pitcher strikeouts, Poisson):  mean = BF_hat * p_k,
  p_k = log5(pitcher K/BF, opponent lineup K/PA, league) * umpire factor
  BF_hat    : mean BF over the pitcher's last 10 starts, shrunk to 22 with weight 3 starts
  lineup    : the opposing team's PREVIOUS-game starting lineup, batter K/PA weighted by slot PA share
  umpire    : (K_u + M_U * L) / (BF_u + M_U) / L over the plate umpire's past games (M_U fitted on 2024)
  ablations : K_NO_UMP (factor 1), K_NO_LINEUP (opponent team K/PA instead), K_BASE (pitcher rate only)
Hits model (starting batter, P(H >= 1)):  p_h = log5(batter H/PA, opposing starter H/BF, league) * park,
  PA pmf by lineup slot x home/away (tables from earlier seasons only), mixed over
  H_LAG10 : the batter's slots in his last 10 starts (new),  H_PREV1 : previous start's slot (as H2),
  H_POOLED: one pooled pmf.
Shrinkage constants are fixed a priori (H1 values); only M_U (K) and one hits scalar C_H are fitted, on 2024 with
history from 2023. Dev = 2025, scored once after the fit.

Point in time: Retrosheet records are post-game. The CURRENT game's umpire, lineup and starter are used only as
(a) training/dev simulation of information that must be independently timestamped before the quote in forward use,
or (b) not at all: in forward use the umpire factor is 1 unless a timestamped pre-quote assignment exists.

  run --zip 2023=P --zip 2024=P --zip 2025=P --out R1.json
"""
import argparse, collections, csv, io, json, math, random, zipfile
from pathlib import Path

M_BAT, M_PRIOR, M_PIT = 200, 300, 300           # fixed a priori (H1 constants; M_PIT mirrors M_BAT scale)
M_U_GRID = (500, 1000, 2000, 4000, 8000, 16000)
C_H_GRID = tuple(round(0.80 + 0.01 * i, 2) for i in range(26))     # hits rate scalar, fitted on 2024
BF_PRIOR, BF_W, LAST = 22.0, 3.0, 10
PA_CAP, PARK_REG, SEED, REPS = 7, 0.5, 20261206, 1000


def read(z, suffix):
    n = [x for x in z.namelist() if x.endswith(suffix)]
    return list(csv.DictReader(io.TextIOWrapper(z.open(n[0]), encoding="utf-8")))


def load(zips):
    G, B, P = [], [], []
    for y in sorted(zips):
        with zipfile.ZipFile(zips[y]) as z:
            g = {r["gid"]: r for r in read(z, "gameinfo.csv") if r["gametype"] == "regular"}
            G += [dict(gid=k, season=y, date=r["date"], home=r["hometeam"], vis=r["visteam"], ump=r["umphome"])
                  for k, r in g.items()]
            B += [dict(gid=r["gid"], id=r["id"], team=r["team"], slot=int(r["b_lp"]), pa=int(r["b_pa"] or 0),
                       h=int(r["b_h"] or 0), k=int(r["b_k"] or 0), home=r["vishome"] == "h")
                  for r in read(z, "batting.csv") if r["gid"] in g and r["stattype"] == "value" and r["b_seq"] == "1"
                  and r["b_lp"].isdigit() and 1 <= int(r["b_lp"]) <= 9]
            P += [dict(gid=r["gid"], id=r["id"], team=r["team"], start=r["p_seq"] == "1", bf=int(r["p_bfp"] or 0),
                       k=int(r["p_k"] or 0), h=int(r["p_h"] or 0))
                  for r in read(z, "pitching.csv") if r["gid"] in g and r["stattype"] == "value"]
    return G, B, P


class Rate:
    """per-season cumulative counts; shrunk = current season to (previous season to league)."""
    def __init__(self):
        self.c = collections.defaultdict(lambda: [0, 0])

    def add(self, key, season, num, den):
        x = self.c[(key, season)]; x[0] += num; x[1] += den

    def get(self, key, season, L, m_cur, m_prior=M_PRIOR):
        pn, pd = self.c.get((key, season - 1), (0, 0))
        prior = (pn + m_prior * L) / (pd + m_prior)
        n, d = self.c.get((key, season), (0, 0))
        return (n + m_cur * prior) / (d + m_cur)


def log5(a, b, L):
    num = a * b / L
    return num / (num + (1 - a) * (1 - b) / (1 - L))


def pois_logpmf(k, mu):
    mu = max(mu, 1e-6)
    return k * math.log(mu) - mu - math.lgamma(k + 1)


def pa_tables(rows):
    t = collections.defaultdict(lambda: [0] * (PA_CAP + 1)); pooled = [0] * (PA_CAP + 1)
    for r in rows:
        pa = min(max(r["pa"], 1), PA_CAP)
        t[(r["slot"], r["home"])][pa] += 1; pooled[pa] += 1
    norm = lambda v: [x / max(sum(v), 1) for x in v]
    return {k: norm(v) for k, v in t.items()}, norm(pooled)


def p_any_hit(pmf, p):
    return sum(w * (1 - (1 - p) ** pa) for pa, w in enumerate(pmf) if pa)


def simulate(G, B, P, M_U, seasons_eval, C_H=1.0):
    """Chronological pass; returns per-row predictions for games in seasons_eval."""
    games = sorted(G, key=lambda g: (g["date"], g["gid"]))
    bat_by = collections.defaultdict(list); pit_by = collections.defaultdict(list)
    for r in B:
        bat_by[r["gid"]].append(r)
    for r in P:
        pit_by[r["gid"]].append(r)
    gm = {g["gid"]: g for g in G}
    bk, bh, tk, pk, ph = Rate(), Rate(), Rate(), Rate(), Rate()
    lg = collections.defaultdict(lambda: [0, 0, 0])            # season -> [K, H, PA]
    ump = collections.defaultdict(lambda: [0, 0])               # ump -> [K, BF]
    park = collections.defaultdict(lambda: [0, 0])              # (home, season) -> [H, PA]
    bf_hist, slots = collections.defaultdict(list), collections.defaultdict(list)
    last_lineup = {}
    tables = {}
    out_k, out_h = [], []
    by_date = collections.defaultdict(list)
    for g in games:
        by_date[g["date"]].append(g)
    for date in sorted(by_date):
        s = int(date[:4])
        if s not in tables:
            prev = [r for r in B if gm[r["gid"]]["season"] < s]
            tables[s] = pa_tables(prev) if prev else None
        Lk = (lg[s][0] + lg[s - 1][0] + 1) / (lg[s][2] + lg[s - 1][2] + 4)
        Lh = (lg[s][1] + lg[s - 1][1] + 1) / (lg[s][2] + lg[s - 1][2] + 4)
        if s in seasons_eval and tables[s]:
            tab, pooled = tables[s]
            for g in by_date[date]:
                starters = {r["team"]: r for r in pit_by[g["gid"]] if r["start"]}
                for team in (g["home"], g["vis"]):
                    opp = g["vis"] if team == g["home"] else g["home"]
                    sp = starters.get(team)
                    # ---- K model: this team's starter vs opponent lineup
                    if sp and len(bf_hist[sp["id"]]) >= 3 and opp in last_lineup:
                        h10 = bf_hist[sp["id"]][-LAST:]
                        bfh = (sum(h10) + BF_W * BF_PRIOR) / (len(h10) + BF_W)
                        pkr = pk.get(sp["id"], s, Lk, M_PIT)
                        wts = [sum(i * w for i, w in enumerate(tab.get((sl, opp == g["home"]), pooled))) for _, sl in last_lineup[opp]]
                        lk = sum(w * bk.get(b, s, Lk, M_BAT) for w, (b, _) in zip(wts, last_lineup[opp])) / sum(wts)
                        tkr = tk.get(opp, s, Lk, M_BAT)
                        uk, ubf = ump[g["ump"]]
                        uf = (uk + M_U * Lk) / (ubf + M_U) / Lk
                        full = log5(pkr, lk, Lk)
                        out_k.append(dict(game=g["gid"], k=sp["k"], K_FULL=bfh * full * uf, K_NO_UMP=bfh * full,
                                          K_NO_LINEUP=bfh * log5(pkr, tkr, Lk) * uf, K_BASE=bfh * pkr))
                    # ---- hits model: this team's starting batters vs opposing starter
                    osp = starters.get(opp)
                    if not osp:
                        continue
                    pp = ph.get(osp["id"], s, Lh, M_PIT)
                    pn, pd = park[(g["home"], s - 1)]
                    pf = 1 + PARK_REG * (((pn + 1) / (pd + 4)) / Lh - 1) if pd else 1.0
                    for r in bat_by[g["gid"]]:
                        if r["team"] != team or not slots[r["id"]]:
                            continue
                        p = min(max(log5(bh.get(r["id"], s, Lh, M_BAT), pp, Lh) * pf * C_H, 1e-4), 0.999)
                        hm = team == g["home"]
                        lag = slots[r["id"]][-LAST:]
                        mix = [sum(tab.get((sl, hm), pooled)[i] for sl in lag) / len(lag) for i in range(PA_CAP + 1)]
                        out_h.append(dict(game=g["gid"], y=float(r["h"] > 0),
                                          H_LAG10=p_any_hit(mix, p),
                                          H_PREV1=p_any_hit(tab.get((slots[r["id"]][-1], hm), pooled), p),
                                          H_POOLED=p_any_hit(pooled, p)))
        # ---- update state with this date's results (after all predictions for the date)
        for g in by_date[date]:
            gk = gbf = 0
            for r in pit_by[g["gid"]]:
                pk.add(r["id"], s, r["k"], r["bf"]); ph.add(r["id"], s, r["h"], r["bf"]); gk += r["k"]; gbf += r["bf"]
                if r["start"]:
                    bf_hist[r["id"]].append(r["bf"])
            ump[g["ump"]][0] += gk; ump[g["ump"]][1] += gbf
            lineup = collections.defaultdict(list)
            for r in bat_by[g["gid"]]:
                bk.add(r["id"], s, r["k"], r["pa"]); bh.add(r["id"], s, r["h"], r["pa"]); tk.add(r["team"], s, r["k"], r["pa"])
                lg[s][0] += r["k"]; lg[s][1] += r["h"]; lg[s][2] += r["pa"]
                slots[r["id"]].append(r["slot"]); lineup[r["team"]].append((r["id"], r["slot"]))
                park[(g["home"], s)][0] += r["h"]; park[(g["home"], s)][1] += r["pa"]   # both teams at this park
            for t, v in lineup.items():
                last_lineup[t] = sorted(v, key=lambda x: x[1])
    return out_k, out_h


def k_score(rows, key):
    return sum(pois_logpmf(r["k"], r[key]) for r in rows) / len(rows)


def h_ll(rows, key):
    return -sum(math.log(r[key] if r["y"] else 1 - r[key]) for r in rows) / len(rows)


def boot(rows, f):
    by = collections.defaultdict(list)
    for r in rows:
        by[r["game"]].append(r)
    keys, rng, st = sorted(by), random.Random(SEED), []
    for _ in range(REPS):
        st.append(f([x for k in (rng.choice(keys) for _ in keys) for x in by[k]]))
    st.sort()
    return [round(st[int(REPS * 0.025)], 5), round(st[int(REPS * 0.975) - 1], 5)]


def run(a):
    zips = {int(k): v for k, v in (s.split("=", 1) for s in a.zip)}
    G, B, P = load(zips)
    fitk = []
    for m in M_U_GRID:                                        # fit M_U on 2024 (history from 2023)
        rk, _ = simulate(G, B, P, m, {2024})
        fitk.append((k_score(rk, "K_FULL"), m))
    M_U = max(fitk)[1]
    fith = [(h_ll(simulate(G, B, P, M_U, {2024}, c)[1], "H_LAG10"), c) for c in C_H_GRID]   # hits scalar, 2024
    C_H = min(fith)[1]
    rk, rh = simulate(G, B, P, M_U, {2025}, C_H)              # development season, untouched by the fit
    K = {v: round(k_score(rk, v), 5) for v in ("K_FULL", "K_NO_UMP", "K_NO_LINEUP", "K_BASE")}
    H = {v: round(h_ll(rh, v), 5) for v in ("H_LAG10", "H_PREV1", "H_POOLED")}
    out = dict(status="RESEARCH_ONLY_PAPER_0U_DEV_2025_NOT_A_MARKET_TEST", M_U=M_U, C_H=C_H,
               M_U_fit_2024=[dict(M_U=m, mean_log_score=round(v, 5)) for v, m in sorted(fitk, key=lambda x: x[1])],
               constants=dict(M_BAT=M_BAT, M_PRIOR=M_PRIOR, M_PIT=M_PIT, BF_PRIOR=BF_PRIOR, BF_W=BF_W, LAST=LAST,
                              PA_CAP=PA_CAP, PARK_REG=PARK_REG),
               dev_2025=dict(
                   strikeouts=dict(n=len(rk), games=len({r["game"] for r in rk}), mean_poisson_log_score=K,
                                   umpire_gain=boot(rk, lambda z: k_score(z, "K_FULL") - k_score(z, "K_NO_UMP")),
                                   lineup_gain=boot(rk, lambda z: k_score(z, "K_FULL") - k_score(z, "K_NO_LINEUP")),
                                   full_vs_base=boot(rk, lambda z: k_score(z, "K_FULL") - k_score(z, "K_BASE"))),
                   hits=dict(n=len(rh), games=len({r["game"] for r in rh}), log_loss=H,
                             lag10_minus_prev1=boot(rh, lambda z: h_ll(z, "H_LAG10") - h_ll(z, "H_PREV1")),
                             lag10_minus_pooled=boot(rh, lambda z: h_ll(z, "H_LAG10") - h_ll(z, "H_POOLED")))),
               note="Higher Poisson log score is better (gains > 0 favour the feature); lower log loss is better "
                    "(negative hits deltas favour LAG10). 95% game-clustered CIs, 1,000 reps.")
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run"); r.add_argument("--zip", action="append", required=True); r.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    run(a)


if __name__ == "__main__":
    main()
