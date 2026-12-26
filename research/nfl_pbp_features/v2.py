#!/usr/bin/env python3
"""V2 of the PBP-feature study (research, PAPER / 0u): diagnosis on 2019-2025 and the
preregistered fresh 2026 holdout. See DIAGNOSIS.md and PREREG_V2.md.

usage:
  python3 v2.py diagnose DATA_DIR OUT.json            # 2019-2025 only
  python3 v2.py holdout  DATA_DIR OUT.json            # 2026 weeks 1-15, run once after PREREG_V2
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import evaluate as E  # noqa: E402
import features as F  # noqa: E402

G = E.G
FAMILY_STATS = {"EDSR": ["ed_sr"], "PROE": ["proe"], "EXPL": ["expl_rush", "expl_pass"], "RZ": ["rz_td"],
                "EDSR_YDS": ["ed_sr_yds"], "NPR": ["npr"]}
PROE_LIKE = {"proe", "npr"}  # offense tendency: matchup partner is the rate opponents' offenses show vs that D


def terms_for(families, form):
    """Covariate terms; each term is a list of (stat, side, whose) whose z-scores are summed.
    form "level": V1 layout (separate off/def terms). form "matchup": one term per stat,
    z(team offense) + z(opponent defense allowed)."""
    out = []
    for fam in families:
        for st in FAMILY_STATS[fam]:
            if form == "level":
                if st in PROE_LIKE:
                    out.append([(st, "off", "team")])
                else:
                    out += [[(st, "off", "team")], [(st, "def", "opp")]]
            else:
                out.append([(st, "off", "team"), (st, "def", "opp")])
    return out


class TermModel(E.PBPModel):
    """R2 + z-scored PBP terms. z mean/sd per component from each fit's training rows."""

    def __init__(self, cfg, feats, terms, term_ridge=1.0):
        G.Model.__init__(self, cfg)
        self.pbp, self.terms = feats, terms
        # Scaling a column by 1/sqrt(r) under R2's ridge_cov = 1 is exactly a ridge penalty r on that
        # term, so R2's own covariate penalties stay untouched.
        self.term_scale = 1.0 / np.sqrt(term_ridge)
        self.comps = [c for t in terms for c in t]

    def _raw(self, g, side):
        opp = "away" if side == "home" else "home"
        tm, op = g[side + "_team"], g[opp + "_team"]
        out = []
        for stat, sd, whose in self.comps:
            f = self.pbp.get((g["game_id"], tm if whose == "team" else op))
            out.append(None if f is None else f[sd][stat])
        return out

    def _feats(self, g, side, teams):
        base = G.Model._feats(self, g, side, teams)
        z = [0.0 if v is None else (v - m) / s for v, m, s in zip(self._raw(g, side), self.zm, self.zs)]
        vals, i = [], 0
        for t in self.terms:
            vals.append(self.term_scale * sum(z[i:i + len(t)]))
            i += len(t)
        return np.concatenate([base, np.array(vals)])


def load_games(data_dir, last_season, last_week_of_last=None):
    games = G.qb_change_flags(G.load(Path(data_dir) / "games.csv"))
    out = [g for g in games if 2019 <= g["season"] <= last_season]
    if last_week_of_last is not None:
        out = [g for g in out if g["season"] < last_season or (g["game_type"] == "REG" and g["week"] <= last_week_of_last)]
    return out


def build_feats(data_dir, seasons, window=F.WINDOW, k_scale=1.0):
    plays = F.load_plays([Path(data_dir) / f"play_by_play_{s}.parquet" for s in seasons])
    tg = F.team_game_counts(plays)
    return tg, F.rolling_features(tg, window=window, k_scale=k_scale, stats=F.ALL_STATS)


def r2_rows(games, lo, hi):
    """Walk-forward R2 returning per team-score row: error and R2's own team ratings."""
    for g in games:
        g["day"] = dt.date.fromisoformat(g["gameday"]).toordinal()
    rows = []
    for (s, wk) in sorted({(g["season"], g["week"]) for g in games if lo <= g["season"] <= hi}):
        slate = [g for g in games if g["season"] == s and g["week"] == wk]
        first = min(g["day"] for g in slate)
        m = G.Model(E.R2_CFG).fit([g for g in games if g["day"] < first and g["season"] >= s - 3], first)
        n = len(m.teams)
        for g in slate:
            p = m.project(g)
            if not p:
                continue
            for side, opp in (("home", "away"), ("away", "home")):
                t, o = g[side + "_team"], g[opp + "_team"]
                rows.append({"game_id": g["game_id"], "season": s, "team": t, "opp": o,
                             "err": g[side + "_score"] - p[side],
                             "off_rating": float(m.beta[m.teams[t]]), "def_rating": float(m.beta[n + m.teams[o]])})
    return rows


def clustered_corr_ci(x, y, gids, b=1000, seed=E.SEED):
    x, y = np.asarray(x, float), np.asarray(y, float)
    uniq = sorted(set(gids))
    pos = {g: [] for g in uniq}
    for i, g in enumerate(gids):
        pos[g].append(i)
    groups = [np.array(pos[g]) for g in uniq]
    r0 = float(np.corrcoef(x, y)[0, 1])
    rng = np.random.default_rng(seed)
    bs = []
    for _ in range(b):
        idx = np.concatenate([groups[j] for j in rng.integers(0, len(groups), len(groups))])
        bs.append(np.corrcoef(x[idx], y[idx])[0, 1])
    return {"r": r0, "ci95": [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))], "n_rows": len(x)}


def redundancy(rows, feats, stats):
    """(a) raw and R2-rating-residualized correlation of each feature with R2's score error."""
    out = {}
    gids = [r["game_id"] for r in rows]
    err = [r["err"] for r in rows]
    R = np.column_stack([np.ones(len(rows)), [r["off_rating"] for r in rows], [r["def_rating"] for r in rows]])
    for st in stats:
        for sd, whose in (("off", "team"), ("def", "opp")):
            v = [feats[(r["game_id"], r[whose])][sd][st] for r in rows]
            keep = [i for i, x in enumerate(v) if x is not None]
            x = np.array([v[i] for i in keep])
            Rk = R[keep]
            coef, *_ = np.linalg.lstsq(Rk, x, rcond=None)
            resid = x - Rk @ coef
            r2 = 1 - resid.var() / x.var()
            out[f"{st}_{sd}"] = {"r2_explained_by_R2_ratings": float(r2),
                                 "corr_raw_with_err": clustered_corr_ci(x, [err[i] for i in keep], [gids[i] for i in keep]),
                                 "corr_resid_with_err": clustered_corr_ci(resid, [err[i] for i in keep], [gids[i] for i in keep])}
    return out


OFFENSE_TERMS = {  # offense-only layouts (diagnosis (a): only offense features keep residual signal)
    "OFF3_sep": [[("ed_sr_yds", "off", "team")], [("expl_pass", "off", "team")], [("rz_td", "off", "team")]],
    "OFF3_composite": [[("ed_sr_yds", "off", "team"), ("expl_pass", "off", "team"), ("rz_td", "off", "team")]],
    "EDSR_YDS_off": [[("ed_sr_yds", "off", "team")]],
    "EXPL_PASS_off": [[("expl_pass", "off", "team")]],
}


def evaluate_spec(games, feats, families, form, lo, hi, base=None, term_ridge=1.0, terms=None):
    if base is None:
        base = E.errors(E.walk_forward(games, lambda: G.Model(E.R2_CFG), lo, hi))
    terms = terms if terms is not None else terms_for(families, form)
    cand = E.errors(E.walk_forward(games, lambda: TermModel(E.R2_CFG, feats, terms, term_ridge), lo, hi))
    return E.compare(base, cand)


def summarize(c):
    return {k: {"delta": round(c[k]["delta"], 4), "ci95": [round(v, 4) for v in c[k]["ci95"]]}
            for k in ("team_score", "margin", "total")} | {"n_games": c["n_games"]}


def diagnose(data_dir):
    F.verify_manifest(data_dir)
    games = load_games(data_dir, 2025)
    seasons = range(2019, 2026)
    tg, feats = build_feats(data_dir, seasons)
    res = {"started_utc": dt.datetime.now(dt.timezone.utc).isoformat()}
    stats = list(F.ALL_STATS)
    res["a_redundancy"] = {}
    for name, (lo, hi) in (("dev_2022_2024", (2022, 2024)), ("holdout_2025_burned", (2025, 2025))):
        res["a_redundancy"][name] = redundancy(r2_rows(games, lo, hi), feats, stats)
    dev_base = E.errors(E.walk_forward(games, lambda: G.Model(E.R2_CFG), 2022, 2024))
    fams = ["EDSR", "PROE", "EXPL", "RZ"]
    # (b) window / shrinkage grid on DEV only, level and matchup forms (c), all families together and each
    res["b_c_grid_dev"] = []
    for window in (4, 6, 10, 16, 32):
        for k_scale in (0.25, 1.0, 4.0):
            fg = feats if (window, k_scale) == (10, 1.0) else F.rolling_features(tg, window, k_scale, F.ALL_STATS)
            for form in ("level", "matchup"):
                for spec in [[f] for f in fams] + [fams]:
                    c = evaluate_spec(games, fg, spec, form, 2022, 2024, dev_base)
                    res["b_c_grid_dev"].append({"window": window, "k_scale": k_scale, "form": form,
                                                "families": spec, **summarize(c)})
    # (e) model-free variants at the V1 window/shrinkage, both forms, dev
    res["e_model_free_dev"] = {}
    for form in ("level", "matchup"):
        for spec in (["EDSR"], ["EDSR_YDS"], ["PROE"], ["NPR"]):
            res["e_model_free_dev"][f"{form}:{'+'.join(spec)}"] = summarize(
                evaluate_spec(games, feats, spec, form, 2022, 2024, dev_base))
    res["finished_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
    return res


def diagnose_extra(data_dir):
    """Follow-up dev-only grid: offense-only layouts x window x term ridge (2022-2024)."""
    F.verify_manifest(data_dir)
    games = load_games(data_dir, 2025)
    tg, _ = build_feats(data_dir, range(2019, 2026))
    dev_base = E.errors(E.walk_forward(games, lambda: G.Model(E.R2_CFG), 2022, 2024))
    res = {"started_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "grid_dev": []}
    for window in (10, 32):
        fg = F.rolling_features(tg, window, 1.0, F.ALL_STATS)
        for name, terms in OFFENSE_TERMS.items():
            for tr in (1.0, 10.0, 100.0):
                c = evaluate_spec(games, fg, None, None, 2022, 2024, dev_base, tr, terms)
                res["grid_dev"].append({"window": window, "layout": name, "term_ridge": tr, **summarize(c)})
        for spec in (["EDSR"], ["RZ"], ["EDSR", "PROE", "EXPL", "RZ"]):  # V1 level layout, stronger ridge
            for tr in (10.0, 100.0):
                c = evaluate_spec(games, fg, spec, "level", 2022, 2024, dev_base, tr)
                res["grid_dev"].append({"window": window, "layout": "level:" + "+".join(spec),
                                        "term_ridge": tr, **summarize(c)})
    res["finished_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
    return res


if __name__ == "__main__":
    mode, data_dir, out = sys.argv[1:4]
    if mode == "diagnose":
        r = diagnose(data_dir)
    elif mode == "diagnose_extra":
        r = diagnose_extra(data_dir)
    else:
        import holdout_v2  # noqa: F401  (created only after PREREG_V2 is committed)
        r = holdout_v2.run(data_dir)
    Path(out).write_text(json.dumps(r, indent=2) + "\n")
    print(json.dumps({k: v for k, v in r.items() if k not in ("b_c_grid_dev", "a_redundancy")}, indent=1)[:3000])
