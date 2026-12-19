"""HCA-J Stage 1 design screen, exactly as preregistered in PREREG_hca_j.md (PAPER / 0u).

Usage: python3 research/cbb_hca_j/screen.py GAMES_SEASON.json BOXES.json RATINGS.json FREEZE_UTC OBSERVED_UTC
Inputs are private captures; only aggregates are printed."""
import json, random, statistics as st, sys
from collections import defaultdict
sys.path.insert(0, "."); sys.path.insert(0, "models/cbb")
import cbb_run_it as R, cbbd_native_score_model as N

CUTS = ("2026-12-01", "2026-12-08", "2026-12-15")


def rows_for(games, boxes, ratings_raw, freeze, observed):
    pg, census = R.prior_games(games, boxes, observed, 2027)
    ctx = N.fit_context(ratings_raw, pg, season=2027, freeze_utc=freeze)
    gs, _ = N.eligible_prior_games(pg, season=2027, freeze=N.utc(freeze, "freeze"))
    out = []
    for g in gs:
        if g["home"] not in ctx["ratings"] or g["away"] not in ctx["ratings"]:
            continue
        eh, ea = N._effs(ctx, g["home"], g["away"])
        out.append((g["tip"].isoformat()[:10], g["neutral"] is False, (eh - ea) * g["possessions"] / 100,
                    g["home_points"] - g["away_points"]))
    return out, census, ctx


def fit(tr):
    h0 = st.mean(m - x for _, h, x, m in tr if h)
    sxx = sum(x * x for _, _, x, _ in tr); shh = sum(1 for r in tr if r[1]); sxh = sum(x for _, h, x, _ in tr if h)
    sxm = sum(x * m for _, _, x, m in tr); shm = sum(m for _, h, _, m in tr if h)
    det = sxx * shh - sxh * sxh
    return h0, (sxm * shh - sxh * shm) / det, (sxx * shm - sxh * sxm) / det


def main(a):
    games, boxes = json.load(open(a[0])), json.load(open(a[1]))
    rows, census, ctx = rows_for(games, boxes, open(a[2], "rb").read(), a[3], a[4])
    print("prior-game census", census, "| rows with ratings", len(rows), "| current-model HCA %.3f (n %d)" % (ctx["hca"]["value"], ctx["hca"]["n"]))
    pairs = []
    for i, c in enumerate(CUTS):
        nxt = CUTS[i + 1] if i + 1 < len(CUTS) else "9999"
        tr = [r for r in rows if r[0] < c]; te = [r for r in rows if c <= r[0] < nxt]
        h0, b, h1 = fit(tr)
        A = lambda h, x: x + (h0 if h else 0); B = lambda h, x: b * x + (h1 if h else 0)
        print(f"fold {c}: train {len(tr)} test {len(te)} | A HCA {h0:.2f} | HCA-J b {b:.3f} h {h1:.2f} | "
              f"MAE A {st.mean(abs(m - A(h, x)) for _, h, x, m in te):.3f} B {st.mean(abs(m - B(h, x)) for _, h, x, m in te):.3f} | "
              f"RMSE A {st.mean((m - A(h, x)) ** 2 for _, h, x, m in te) ** .5:.3f} B {st.mean((m - B(h, x)) ** 2 for _, h, x, m in te) ** .5:.3f} | "
              f"signed err home A {st.mean(m - A(h, x) for _, h, x, m in te if h):+.2f} B {st.mean(m - B(h, x) for _, h, x, m in te if h):+.2f} | "
              f"neutral A {st.mean(m - A(h, x) for _, h, x, m in te if not h):+.2f} B {st.mean(m - B(h, x) for _, h, x, m in te if not h):+.2f}")
        pairs += [(d, abs(m - A(h, x)) - abs(m - B(h, x))) for d, h, x, m in te]
    by = defaultdict(list)
    for d, v in pairs: by[d].append(v)
    days = sorted(by); rnd = random.Random(20261219); boots = []
    for _ in range(2000):
        s = [v for d in rnd.choices(days, k=len(days)) for v in by[d]]; boots.append(st.mean(s))
    boots.sort(); g = st.mean(v for _, v in pairs)
    lo, hi = boots[49], boots[1949]
    print(f"POOLED paired MAE gain (A - HCA-J) {g:.3f} over {len(pairs)} games / {len(days)} dates; 95% date-clustered CI [{lo:.3f}, {hi:.3f}]")
    print("SCREEN", "PASS" if g > 0 and lo > 0 else "FAIL -> HCA-J REJECTED for this season")


if __name__ == "__main__":
    main(sys.argv[1:])
