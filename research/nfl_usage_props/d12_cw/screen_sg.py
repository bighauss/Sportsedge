"""U1-SG screen per PREREG_d12_sg.md (PAPER / 0u). Reuses screen.py population/metric/bootstrap."""
import json, sys
from collections import defaultdict
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import screen as SC  # noqa: E402
import usage_props as U  # noqa: E402
from fit_eval import eligible  # noqa: E402

CUT, FLOOR = 0.6, 0.25


class EngineSG(U.Engine):
    def __init__(self, params=None):
        super().__init__(params); self.last_snap = {}; self.fired = set()

    def update(self, week_rows):
        super().update(week_rows)
        for r in week_rows:
            self.last_snap[r["pid"]] = r.get("snap")

    def project(self, pid, team=None):
        out = super().project(pid, team)
        if out is None:
            return out
        m, f = out
        sl, se = self.last_snap.get(pid), f.get("snap_share")
        if sl is not None and se and sl < CUT * se:
            k = max(sl / se, FLOOR)
            m = {c: v * k for c, v in m.items()}
            f = dict(f, sg_factor=k)
        return m, f


def main(wh, freeze, outp):
    params = json.load(open(HERE.parent / "params.json"))
    rows = U.load_warehouse(wh, freeze, range(2019, 2027))
    A, C = SC.run(rows, params, U.Engine), SC.run(rows, params, EngineSG)
    pooled, gated, per = [], [], defaultdict(list)
    for kk, (ma, r) in A.items():
        if kk not in C:
            continue
        mc = C[kk][0]; fired = any(abs(mc[c] - ma[c]) > 1e-12 for c in ("tgt", "car", "att"))
        for mk, cols in SC.MKT.items():
            if not eligible(mk, ma, r["pos"]):
                continue
            y = sum(r[c] for c in cols); g = abs(y - sum(ma[c] for c in cols)) - abs(y - sum(mc[c] for c in cols))
            pooled.append((kk[0], g)); per[mk].append((kk[0], g))
            if fired:
                gated.append((kk[0], g))
    res = {"status": U.STATUS, "prereg": "PREREG_d12_sg.md", "load_utc": freeze, "primary_pooled": SC.boot(pooled)}
    res["primary_verdict"] = "PASS" if res["primary_pooled"]["gain"] > 0 and res["primary_pooled"]["ci"][0] > 0 else "REJECTED"
    res["secondary_gated_subset"] = SC.boot(gated) if gated else None
    res["secondary_per_market"] = {k: SC.boot(v) for k, v in per.items()}
    json.dump(res, open(outp, "w"), indent=1); print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:4])
