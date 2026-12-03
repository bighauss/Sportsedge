"""Dump per-game predictions of frozen v2.1 (dev + spent holdout) and v2.2 (dev only) to CSV."""
import sys, os, csv
from datetime import date
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(H, "..", "cbb_calibration_audit")); sys.path.insert(0, os.path.join(H, "..", "cbb_challenger_v22"))
import challenger_v2 as c, evaluate_v2 as ev, challenger_v22 as v

def v21(rows, starts):
    out = c.walk_forward(rows, ev.FG, starts)
    mm = ev.linear_recal(out, kind="margin"); tm = ev.linear_recal(out, kind="total")
    sh = [(g, (mm[g["id"]] + tm[g["id"]]) / 2, (tm[g["id"]] - mm[g["id"]]) / 2, md) for g, hp, ap, md in out]
    return ev.table(sh, sig=ev.rolling_sigma(sh))

def write(tab, path, keep):
    with open(path, "w", newline="") as f:
        w = csv.writer(f); w.writerow(["id", "day", "season", "neutral", "home", "away", "pred_margin_home", "pred_total", "p_home_win", "actual_margin", "actual_total"])
        for x in tab:
            g = x["g"]
            if keep(g):
                w.writerow([g["id"], g["day"], g["season"], g["neutral"], g["home"], g["away"], round(x["m"], 4), round(x["t"], 4), round(x["p"], 6), x["am"], x["at"]])

if __name__ == "__main__":
    data, data22 = sys.argv[1], sys.argv[2]
    allr = c.load(data)
    dev = [r for r in allr if r["season"] in (2025, 2026)]
    write(v21(dev, {2025: date(2024, 12, 15), 2026: date(2025, 11, 17)}), f"{H}/v2.1/predictions_dev.csv", lambda g: True)
    write(v21(allr, {2026: date(2025, 11, 17), 2027: date(2026, 11, 10)}), f"{H}/v2.1/predictions_spent_holdout_2026_27.csv", lambda g: g["season"] == 2027)
    rows22 = [r for r in c.load(data22) if r["season"] in (2025, 2026)]
    out = v.walk_forward(rows22, v.Cfg22(), {2025: date(2024, 12, 15), 2026: date(2025, 11, 17)})
    rc = v.recalibrated(out, v.Cfg22())
    write(ev.table(rc, sig=ev.rolling_sigma(rc)), f"{H}/v2.2/predictions_dev.csv", lambda g: True)
