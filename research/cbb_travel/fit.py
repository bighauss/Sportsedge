import json, sys, math, statistics as st
sys.path.insert(0, sys.argv[1]); import travel_features as T
import numpy as np
d = json.load(open("espn_2026.json")); P = {k: tuple(v) for k, v in json.load(open("places.json")).items()}
sched = [(g["gid"], g["date"], g["home"], g["away"], g["place"], g["neutral"]) for g in d["games"]]
F = T.features(sched, d["home_place"], P)
J = json.load(open("joined.json"))
def x_of(f):
    keys = ["home_trip_miles","away_trip_miles","home_tz_shift","away_tz_shift","home_altitude_gain_m","away_altitude_gain_m","home_rest_days","away_rest_days"]
    if any(f[k] is None for k in keys): return None
    return [(f["away_trip_miles"]-f["home_trip_miles"])/1000, abs(f["away_tz_shift"])-abs(f["home_tz_shift"]),
            (f["away_altitude_gain_m"]-f["home_altitude_gain_m"])/1000, min(f["home_rest_days"],7)-min(f["away_rest_days"],7)]
NAMES = ["trip_diff_kmi","abs_tz_diff","alt_gain_diff_km","rest_diff_cap7"]
rows = [(g["date"], x_of(F[g["gid"]]), g["hs"]-g["as_"]-g["proj_home_margin"]) for g in J]
rows = [r for r in rows if r[1] is not None]
tr = [r for r in rows if r[0] < "2026-02-01"]; te = [r for r in rows if r[0] >= "2026-02-01"]
print("rows with full features", len(rows), "train", len(tr), "test", len(te))
X = np.array([r[1] for r in tr]); y = np.array([r[2] for r in tr])
b, *_ = np.linalg.lstsq(X, y, rcond=None)   # no intercept: baseline already centred
res = y - X@b; s2 = res@res/(len(y)-X.shape[1]); se = np.sqrt(np.diag(s2*np.linalg.inv(X.T@X)))
for n, c, e in zip(NAMES, b, se): print(f"{n:18s} coef {c:+.3f}  se {e:.3f}  t {c/e:+.2f}")
Xt = np.array([r[1] for r in te]); yt = np.array([r[2] for r in te])
print("test MSE baseline %.3f  with travel %.3f  (diff %.3f)" % (yt@yt/len(yt), ((yt-Xt@b)@(yt-Xt@b))/len(yt), (yt@yt-(yt-Xt@b)@(yt-Xt@b))/len(yt)))
for drop in range(4):
    keep=[i for i in range(4) if i!=drop]; bb,*_=np.linalg.lstsq(X[:,keep],y,rcond=None); r=yt-Xt[:,keep]@bb
    print(f"  without {NAMES[drop]:16s} test MSE gain %.3f" % ((yt@yt-r@r)/len(yt)))
print("feature sd (train):", dict(zip(NAMES, np.round(X.std(0),3))))
