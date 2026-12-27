"""CBB second-half (2H) and half-combination challenger (C2H) constants, 2025-26 (PAPER / 0u, research only).

Same construction as the frozen C1H fit (research/cbb_first_half/fit_1h.py), extended to the second half and
to the 1H-2H dependence. Inputs (local, free/public, NOT committed):
  * Torvik super_sked 2025-26 CSV; pre-game projections and final A/B scores come from the frozen last-column
    list via research/cbb_blowout/tvk_pregame.pregame (v2, 2026-12-26; D2 rows dropped as in fit_1h.py).
    The v1 fit read cols 20/19 (tempo and a current-rating projection: leak) and is kept unchanged;
  * ESPN scoreboards with half linescores (sb_YYYYMMDD.json).
Join: the frozen fit joins on normalised names via a Torvik forward module that is not present here, so this
fit joins on (ESPN UTC date or the day before, final-score pair), and keeps only unique matches. The join
deviation is recorded in the output.
TRAIN = games before 2026-01-15; HOLD = from 2026-01-15 (calibration check only).

2H settlement scope: DK lists CBB 2H markets as including overtime; that rule is not verified in this repo,
so the priced 2H is final minus 1H (2H + OT) and is labelled OT_INCLUDED_ASSUMED. Regulation-only 2H
shares/SDs are reported alongside for reference.

Fitted on TRAIN, for k in {1H, 2H_OT, 2H_REG}:
  s_t[k] = sum(k total)/sum(FG total);  s_m[k] = sum(k margin * p)/sum(FG margin * p)   (p = Torvik proj margin)
  sd of margin / total / team points around s[k] * calibrated FG expectation (same calibration as fit_1h.py)
  rho_m, rho_t: Pearson correlation of the 1H and 2H_OT residuals (margin, total).

  python3 -I fit_2h.py SUPER_SKED.csv SCOREBOARD_DIR OUT.json
"""
import csv, glob, hashlib, json, math, statistics as st, sys
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cbb_blowout"))
from tvk_pregame import LayoutError, pregame  # noqa: E402

SPLIT = date(2026, 1, 15)
Z = (0.674, 1.0, 1.645)


def torvik(path):
    out = defaultdict(list)
    for r in csv.reader(open(path)):
        try:
            if r[2].startswith("D2"):
                continue
            g = pregame(r)
            if g is None:
                continue
            m, d, y = (int(x) for x in r[1].split("/"))
            out[(date(2000 + y, m, d), g[5], g[6])].append((g[2], g[3]))
        except LayoutError:
            raise
        except (ValueError, IndexError):
            continue
    return out


def halves(sb_dir):
    seen = set()
    for p in sorted(glob.glob(f"{sb_dir}/sb_*.json")):
        for e in json.load(open(p))["events"]:
            c = e["competitions"][0]
            if e["id"] in seen or not (c["status"]["type"]["state"] == "post" and c["status"]["type"].get("completed")):
                continue
            side = {x["homeAway"]: x for x in c["competitors"]}
            ls = {k: [float(l["value"]) for l in v.get("linescores", [])] for k, v in side.items()}
            if any(len(v) < 2 for v in ls.values()) or len(ls["home"]) != len(ls["away"]):
                continue
            fh, fa = float(side["home"]["score"]), float(side["away"]["score"])
            if sum(ls["home"]) != fh or sum(ls["away"]) != fa:
                continue
            seen.add(e["id"])
            yield dict(id=e["id"], d=date.fromisoformat(e["date"][:10]), h1h=ls["home"][0], h1a=ls["away"][0],
                       h2h=ls["home"][1], h2a=ls["away"][1], fh=fh, fa=fa, ot=len(ls["home"]) > 2)


def join(T, G):
    rows, miss = [], 0
    for g in G:
        hit = set()
        for dd in (g["d"], date.fromordinal(g["d"].toordinal() - 1)):    # ESPN UTC date vs Torvik local date
            for pa, pb in T.get((dd, g["fh"], g["fa"]), []):              # Torvik A is ESPN home
                hit.add((pa, pb))
            for pa, pb in T.get((dd, g["fa"], g["fh"]), []):              # Torvik A is ESPN away
                hit.add((pb, pa))
        if len(hit) != 1:
            miss += 1; continue
        ph, pa = hit.pop()
        rows.append(dict(g, ph=ph, pa=pa))
    return rows, miss


def ols(x, y):
    mx, my = st.fmean(x), st.fmean(y)
    b = sum((a - mx) * (c - my) for a, c in zip(x, y)) / sum((a - mx) ** 2 for a in x)
    return my - b * mx, b


def part(r, k):
    if k == "1H":
        return r["h1h"], r["h1a"]
    if k == "2H_REG":
        return r["h2h"], r["h2a"]
    return r["fh"] - r["h1h"], r["fa"] - r["h1a"]            # 2H_OT: everything after halftime


def calib(rows):
    pm = [r["ph"] - r["pa"] for r in rows]; fm = [r["fh"] - r["fa"] for r in rows]
    bm = sum(f * p for f, p in zip(fm, pm)) / sum(p * p for p in pm)
    at, bt = ols([r["ph"] + r["pa"] for r in rows], [r["fh"] + r["fa"] for r in rows])
    a_tt, b_tt = ols([r["ph"] for r in rows] + [r["pa"] for r in rows], [r["fh"] for r in rows] + [r["fa"] for r in rows])
    return dict(cal_margin_b=bm, cal_total=(at, bt), cal_team=(a_tt, b_tt))


def shares(rows, k):
    pm = [r["ph"] - r["pa"] for r in rows]; fm = [r["fh"] - r["fa"] for r in rows]
    km = [part(r, k)[0] - part(r, k)[1] for r in rows]
    s_t = sum(sum(part(r, k)) for r in rows) / sum(r["fh"] + r["fa"] for r in rows)
    s_m = sum(h * p for h, p in zip(km, pm)) / sum(f * p for f, p in zip(fm, pm))
    return s_m, s_t


def resid(cal, sm, stt, rows, k):
    rm, rt, rtt = [], [], []
    for r in rows:
        h, a = part(r, k)
        rm.append(h - a - sm * cal["cal_margin_b"] * (r["ph"] - r["pa"]))
        rt.append(h + a - stt * (cal["cal_total"][0] + cal["cal_total"][1] * (r["ph"] + r["pa"])))
        for pts, pr in ((h, r["ph"]), (a, r["pa"])):
            rtt.append(pts - stt * (cal["cal_team"][0] + cal["cal_team"][1] * pr))
    return rm, rt, rtt


def corr(x, y):
    mx, my = st.fmean(x), st.fmean(y)
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / math.sqrt(sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y))


def summ(rm, rt, rtt):
    return dict(n=len(rm), sd_m=round(st.pstdev(rm), 3), sd_t=round(st.pstdev(rt), 3), sd_tt=round(st.pstdev(rtt), 3),
                mean_m=round(st.fmean(rm), 3), mean_t=round(st.fmean(rt), 3), mean_tt=round(st.fmean(rtt), 3))


def cover(res, sd):
    return {str(z): round(sum(abs(x) <= z * sd for x in res) / len(res), 4) for z in Z}


def main():
    rows, miss = join(torvik(sys.argv[1]), halves(sys.argv[2]))
    tr = [r for r in rows if r["d"] < SPLIT]; ho = [r for r in rows if r["d"] >= SPLIT]
    cal = calib(tr)
    sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()
    sb = sorted(glob.glob(f"{sys.argv[2]}/sb_*.json"))
    pins = dict(super_sked_sha256=sha(sys.argv[1]), scoreboards_n=len(sb), scoreboards_manifest_sha256=hashlib.sha256(
        "".join(f"{sha(p)}  {Path(p).name}\n" for p in sb).encode()).hexdigest())
    out = dict(status="RESEARCH_ONLY_PAPER_0U", model="C2H", torvik_loader="tvk_pregame.pregame (last-column pre-game list)",
               inputs=pins, ot_scope="OT_INCLUDED_ASSUMED",
               join="ESPN_UTC_DATE_OR_PRIOR_DAY_PLUS_FINAL_SCORE_PAIR_UNIQUE_ONLY", joined=len(rows), unmatched=miss,
               train_n=len(tr), hold_n=len(ho), train_ot_rate=round(st.fmean(r["ot"] for r in tr), 4),
               hold_ot_rate=round(st.fmean(r["ot"] for r in ho), 4), split=SPLIT.isoformat(),
               cal_margin_b=round(cal["cal_margin_b"], 4), cal_total=[round(x, 4) for x in cal["cal_total"]],
               cal_team=[round(x, 4) for x in cal["cal_team"]], halves={})
    res = {}
    for k in ("1H", "2H_OT", "2H_REG"):
        sm, stt = shares(tr, k)
        s_tr = summ(*resid(cal, sm, stt, tr, k)); r_ho = resid(cal, sm, stt, ho, k)
        res[k] = (resid(cal, sm, stt, tr, k), r_ho)
        out["halves"][k] = dict(s_m=round(sm, 4), s_t=round(stt, 4), train=s_tr, holdout=summ(*r_ho),
                                holdout_coverage_at_train_sd=dict(margin=cover(r_ho[0], s_tr["sd_m"]),
                                                                  total=cover(r_ho[1], s_tr["sd_t"]),
                                                                  team=cover(r_ho[2], s_tr["sd_tt"])))
    (tr1, ho1), (tr2, ho2) = res["1H"], res["2H_OT"]
    out["rho_m"] = round(corr(tr1[0], tr2[0]), 4); out["rho_t"] = round(corr(tr1[1], tr2[1]), 4)
    out["holdout_rho_m"] = round(corr(ho1[0], ho2[0]), 4); out["holdout_rho_t"] = round(corr(ho1[1], ho2[1]), 4)
    # Derived checks on HOLD: FG margin (1H + 2H_OT) and highest-half difference (2H_OT - 1H total).
    h1, h2 = out["halves"]["1H"]["train"], out["halves"]["2H_OT"]["train"]
    sd_fg = math.sqrt(h1["sd_m"] ** 2 + h2["sd_m"] ** 2 + 2 * out["rho_m"] * h1["sd_m"] * h2["sd_m"])
    sd_d = math.sqrt(h1["sd_t"] ** 2 + h2["sd_t"] ** 2 - 2 * out["rho_t"] * h1["sd_t"] * h2["sd_t"])
    out["derived_holdout_coverage"] = dict(
        fg_margin=dict(sd=round(sd_fg, 3), coverage=cover([a + b for a, b in zip(ho1[0], ho2[0])], sd_fg)),
        half_total_diff=dict(sd=round(sd_d, 3), coverage=cover([b - a for a, b in zip(ho1[1], ho2[1])], sd_d)))
    out["normal_reference"] = {"0.674": 0.5, "1.0": 0.6827, "1.645": 0.9}
    json.dump(out, open(sys.argv[3], "w"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
