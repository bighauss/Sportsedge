"""CBB first-half (1H) challenger constants, fitted on 2025-26 (PAPER / 0u, research only).

Inputs (local, not committed):
  * Torvik super_sked 2025-26 CSV; pre-game projections come from the frozen last-column list via
    research/cbb_blowout/tvk_pregame.pregame (v2, 2026-12-26). The v1 fit read cols 20/19, which are
    tempo and a current-rating projection (leak); fit_2025_26.json is that v1 output and is kept unchanged;
  * ESPN scoreboards with half linescores (every 3rd day, 2025-11-04 .. 2026-03-07).
TRAIN = games before 2026-01-15; HOLD = from 2026-01-15 (calibration check only).

Fitted (TRAIN only):
  s_t  = sum(1H total) / sum(FG total)                      1H share of the full-game total
  s_m  = sum(h1_margin * p) / sum(fg_margin * p)            1H share of the full-game margin (p = Torvik proj margin)
  sd_m1, sd_t1, sd_tt1: SD of 1H margin / total / team points around s * (calibrated full-game expectation),
  where the full-game expectation is the TRAIN OLS calibration of Torvik's projection to the realized FG result.
The live challenger anchors on DraftKings' own full-game lines instead of Torvik, so these SDs (relative to a
noisier projection) are conservative (too wide), not tight.

  python3 -I fit_1h.py SUPER_SKED.csv SCOREBOARD_DIR TORVIK_FORWARD_DIR OUT.json
"""
import ast, csv, glob, hashlib, io, json, math, statistics as st, sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cbb_blowout"))
from tvk_pregame import LayoutError, pregame  # noqa: E402
F = None  # Torvik forward module (shared ESPN/Torvik name norm), imported in main() from argv[3]
SPLIT = date(2026, 1, 15)


def read_inputs(super_sked, sb_dir):
    """Read every input exactly once; parsing and input_pins both use these bytes (no re-read, no re-glob)."""
    sbs = [(Path(p).name, open(p, "rb").read()) for p in sorted(glob.glob(f"{sb_dir}/sb_*.json"))]
    return open(super_sked, "rb").read(), sbs


def torvik(sked):
    """{(date, norm A, norm B): (proj A, proj B)} from super_sked bytes. A key seen with different projections
    maps to None (HOLD) whatever the row order; exact duplicates collapse."""
    out = {}
    for r in csv.reader(io.StringIO(sked.decode("utf-8"))):
        try:
            if r[2].startswith("D2"):
                continue
            g = pregame(r)
            if g is None:
                continue
            m, d, y = (int(x) for x in r[1].split("/"))
            k, v = (date(2000 + y, m, d), F.norm(g[0]), F.norm(g[1])), (g[2], g[3])
            out[k] = v if out.get(k, v) == v else None
        except LayoutError:
            raise
        except (ValueError, IndexError):
            continue
    return out


def half(e):
    c = e["competitions"][0]
    if not (c["status"]["type"]["state"] == "post" and c["status"]["type"].get("completed")):
        return None
    side = {x["homeAway"]: x for x in c["competitors"]}
    ls = {k: [float(l["value"]) for l in v.get("linescores", [])] for k, v in side.items()}
    if any(len(v) < 2 for v in ls.values()):
        return None
    names = lambda x: {F.norm(x["team"].get(k, "")) for k in ("location", "shortDisplayName", "displayName")} - {""}
    d = date.fromisoformat(e["date"][:10])
    return dict(id=e["id"], d=d, hn=names(side["home"]), an=names(side["away"]), h1h=ls["home"][0], h1a=ls["away"][0],
                fh=float(side["home"]["score"]), fa=float(side["away"]["score"]), ot=len(ls["home"]) > 2)


def halves(sbs):
    """One record per ESPN event id over all (name, bytes) scoreboards; copies that differ are refused."""
    ev = {}
    for name, b in sbs:
        for e in json.loads(b)["events"]:
            g = half(e)
            if ev.setdefault(e["id"], g) != g:
                raise ValueError(f"SCOREBOARD_EVENT_CONFLICT id={e['id']} file={name}")
    return [g for g in ev.values() if g is not None]


def join(T, G):
    rows, miss = [], 0
    for g in G:
        hit = []
        for dd in (g["d"], date.fromordinal(g["d"].toordinal() - 1)):    # ESPN UTC date vs Torvik local date
            for x in g["hn"]:
                for y in g["an"]:
                    if (dd, x, y) in T:
                        hit.append(("h_is_A",) + T[(dd, x, y)] if T[(dd, x, y)] else None)
                    if (dd, y, x) in T:
                        hit.append(("a_is_A",) + T[(dd, y, x)] if T[(dd, y, x)] else None)
        u = set(hit)
        if len(u) != 1 or None in u:                                         # ambiguous, unmatched or HELD
            miss += 1; continue
        k, pa, pb = u.pop()
        ph, pa_ = (pa, pb) if k == "h_is_A" else (pb, pa)
        rows.append(dict(g, ph=ph, pa=pa_))
    return rows, miss


def ols(x, y):
    mx, my = st.fmean(x), st.fmean(y)
    b = sum((a - mx) * (c - my) for a, c in zip(x, y)) / sum((a - mx) ** 2 for a in x)
    return my - b * mx, b


def fit(rows):
    pm = [r["ph"] - r["pa"] for r in rows]; fm = [r["fh"] - r["fa"] for r in rows]; hm = [r["h1h"] - r["h1a"] for r in rows]
    pt = [r["ph"] + r["pa"] for r in rows]; ft = [r["fh"] + r["fa"] for r in rows]; ht = [r["h1h"] + r["h1a"] for r in rows]
    s_t = sum(ht) / sum(ft)
    s_m = sum(h * p for h, p in zip(hm, pm)) / sum(f * p for f, p in zip(fm, pm))
    bm = sum(f * p for f, p in zip(fm, pm)) / sum(p * p for p in pm)          # margin calibration through origin
    at, bt = ols(pt, ft)
    tp = [r["ph"] for r in rows] + [r["pa"] for r in rows]; tf = [r["fh"] for r in rows] + [r["fa"] for r in rows]
    a_tt, b_tt = ols(tp, tf)
    return dict(s_t=s_t, s_m=s_m, cal_margin_b=bm, cal_total=(at, bt), cal_team=(a_tt, b_tt))


def resid(c, rows):
    em = [c["s_m"] * c["cal_margin_b"] * (r["ph"] - r["pa"]) for r in rows]
    et = [c["s_t"] * (c["cal_total"][0] + c["cal_total"][1] * (r["ph"] + r["pa"])) for r in rows]
    rm = [r["h1h"] - r["h1a"] - e for r, e in zip(rows, em)]
    rt = [r["h1h"] + r["h1a"] - e for r, e in zip(rows, et)]
    rtt = []
    for r in rows:
        for pts, pr in ((r["h1h"], r["ph"]), (r["h1a"], r["pa"])):
            rtt.append(pts - c["s_t"] * (c["cal_team"][0] + c["cal_team"][1] * pr))
    return rm, rt, rtt


def summarize(rm, rt, rtt):
    return dict(n=len(rm), sd_m1=round(st.pstdev(rm), 3), sd_t1=round(st.pstdev(rt), 3), sd_tt1=round(st.pstdev(rtt), 3),
                mean_m1=round(st.fmean(rm), 3), mean_t1=round(st.fmean(rt), 3), mean_tt1=round(st.fmean(rtt), 3))


def input_pins(sked, sbs):
    """Pins of the exact bytes returned by read_inputs (the bytes parsed), not of the files as they are now."""
    sha = lambda b: hashlib.sha256(b).hexdigest()
    manifest = "".join(f"{sha(b)}  {name}\n" for name, b in sbs)
    return dict(super_sked_sha256=sha(sked), scoreboards_n=len(sbs),
                scoreboards_manifest_sha256=hashlib.sha256(manifest.encode()).hexdigest())


def main():
    global F
    sys.path.insert(0, sys.argv[3]); import forward as F  # noqa: E402
    sked, sbs = read_inputs(sys.argv[1], sys.argv[2])
    T = torvik(sked); rows, miss = join(T, halves(sbs))
    tr = [r for r in rows if r["d"] < SPLIT]; ho = [r for r in rows if r["d"] >= SPLIT]
    c = fit(tr); s_tr = summarize(*resid(c, tr)); s_ho = summarize(*resid(c, ho))
    cover = {}
    rm, rt, _ = resid(c, ho)
    for name, r, sd in (("margin", rm, s_tr["sd_m1"]), ("total", rt, s_tr["sd_t1"])):
        cover[name] = {str(z): round(sum(abs(x) <= z * sd for x in r) / len(r), 4) for z in (0.674, 1.0, 1.645)}
    out = dict(status="RESEARCH_ONLY_PAPER_0U", torvik_loader="tvk_pregame.pregame (last-column pre-game list)",
               inputs=input_pins(sked, sbs), joined=len(rows), unmatched=miss, train_n=len(tr), hold_n=len(ho),
               s_t=round(c["s_t"], 4), s_m=round(c["s_m"], 4), cal_margin_b=round(c["cal_margin_b"], 4),
               cal_total=[round(x, 4) for x in c["cal_total"]], cal_team=[round(x, 4) for x in c["cal_team"]],
               train=s_tr, holdout=s_ho, holdout_coverage_at_train_sd=cover,
               normal_reference={"0.674": 0.5, "1.0": 0.6827, "1.645": 0.9})
    json.dump(out, open(sys.argv[4], "w"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
