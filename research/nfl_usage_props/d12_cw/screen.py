"""U1-CW screen per PREREG_d12_cw.md. PAPER / 0u. Aggregates only.
python research/nfl_usage_props/d12_cw/screen.py WAREHOUSE_DIR FREEZE_UTC OUT_JSON
"""
import json, random, sys
from collections import defaultdict
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import usage_props as U  # noqa: E402
from fit_eval import eligible  # noqa: E402

SEED, B = 20261219, 10000
MKT = {"rec_yds": ("ycd",), "rush_yds": ("ryd",), "receptions": ("rec",)}


class EngineCW(U.Engine):
    """U1 + absence decay + team-change decay (frozen params)."""
    def update(self, week_rows):
        if not week_rows:
            return
        lp = self.p["lam_player"]
        played_teams = {r["team"] for r in week_rows}
        present = {r["pid"] for r in week_rows}
        for pid, m in self.meta.items():
            if m["team"] in played_teams and pid not in present:
                s = self.pl[pid]
                for c in self.PSUM:
                    s[c] *= lp
        for r in week_rows:
            m = self.meta.get(r["pid"])
            if m and m["team"] != r["team"]:
                s = self.pl[r["pid"]]
                for c in self.PSUM:
                    s[c] *= lp ** 4
        super().update(week_rows)


def run(rows, params, cls):
    out, absn, lastteam = {}, defaultdict(list), {}

    def on_week(wk, e):
        k = U.key(wk[0]["season"], wk[0]["week"])
        if wk[0]["stype"] != "REG" or not (2025 <= wk[0]["season"] and (wk[0]["season"] < 2026 or wk[0]["week"] <= 14)):
            return
        for r in wk:
            pr = e.project(r["pid"], r["team"])
            if pr is not None:
                out[(k, r["pid"])] = (pr[0], r)
    U.walk(rows, params, on_week) if cls is U.Engine else _walk(rows, params, on_week, cls)
    return out


def _walk(rows, params, on_week, cls):
    e = cls(params)
    for wk in U.by_week(rows):
        on_week(wk, e)
        e.update(wk)


def d12_flags(rows):
    """(key,pid) -> True if absent in >=1 of team's previous 4 games or team changed since last game."""
    tw = defaultdict(list); pp = defaultdict(set); last = {}
    for r in rows:
        if r["stype"] == "REG":
            k = U.key(r["season"], r["week"]); tw[r["team"]].append(k); pp[r["pid"]].add(k)
    tw = {t: sorted(set(v)) for t, v in tw.items()}
    flags = {}
    for wk in U.by_week([r for r in rows if r["stype"] == "REG"]):
        for r in wk:
            k = U.key(r["season"], r["week"]); prev = [x for x in tw[r["team"]] if x < k][-4:]
            miss = any(x not in pp[r["pid"]] for x in prev)
            flags[(k, r["pid"])] = miss or (r["pid"] in last and last[r["pid"]] != r["team"])
        for r in wk:
            last[r["pid"]] = r["team"]
    return flags


def boot(pairs):
    wks = sorted({w for w, _ in pairs}); byw = defaultdict(list)
    for w, g in pairs:
        byw[w].append(g)
    rng = random.Random(SEED); bs = []
    for _ in range(B):
        s = n = 0
        for w in (rng.choice(wks) for _ in wks):
            s += sum(byw[w]); n += len(byw[w])
        bs.append(s / n)
    bs.sort(); m = sum(g for _, g in pairs) / len(pairs)
    return dict(n=len(pairs), weeks=len(wks), gain=round(m, 4), ci=[round(bs[int(.025 * B)], 4), round(bs[int(.975 * B)], 4)])


def main(wh, freeze, outp):
    params = json.load(open(HERE.parent / "params.json"))
    rows = U.load_warehouse(wh, freeze, range(2019, 2027))
    A, C, F = run(rows, params, U.Engine), run(rows, params, EngineCW), d12_flags(rows)
    res = {"status": U.STATUS, "prereg": "PREREG_d12_cw.md", "freeze_utc": freeze}
    pooled, sub, per = [], [], defaultdict(list)
    extra = defaultdict(list)
    for kk, (ma, r) in A.items():
        if kk not in C:
            continue
        mc = C[kk][0]
        for mk, cols in MKT.items():
            if not eligible(mk, ma, r["pos"]):
                continue
            y = sum(r[c] for c in cols); g = abs(y - sum(ma[c] for c in cols)) - abs(y - sum(mc[c] for c in cols))
            pooled.append((kk[0], g)); per[mk].append((kk[0], g))
            if F.get(kk):
                sub.append((kk[0], g))
        for c in ("tgt", "car"):
            extra[c].append((kk[0], abs(r[c] - ma[c]) - abs(r[c] - mc[c])))
    res["primary_pooled"] = boot(pooled)
    res["primary_verdict"] = "PASS" if res["primary_pooled"]["gain"] > 0 and res["primary_pooled"]["ci"][0] > 0 else "REJECTED"
    res["secondary_d12_subset"] = boot(sub)
    res["secondary_per_market"] = {k: boot(v) for k, v in per.items()}
    res["secondary_usage"] = {k: boot(v) for k, v in extra.items()}
    json.dump(res, open(outp, "w"), indent=1); print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:4])
