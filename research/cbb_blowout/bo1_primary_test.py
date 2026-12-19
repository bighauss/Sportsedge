"""CBB-BO1 preregistered primary test (PREREG_bo1.md, frozen 58b5784b + A1 79d8aac7). PAPER / 0u. Implements the
prereg exactly; it changes no constant, window or rule.

  python3 -I bo1_primary_test.py OUT.json LOCAL1.json [LOCAL2.json ...]

- Pools rows from per-date `*.LOCAL_with_market.json` files whose status is FORWARD_SHADOW_PAPER_0U (counted);
  any other status is listed and not pooled. Slate dates must be unique and inside Dec 13-31, 2026.
- Mean log loss (home side of the DK main spread) for BO1, raw and DK no-vig.
- Game-level bootstrap, 10,000 reps, seed 20261216; one-sided p = share of reps with mean(BO1 - X) >= 0, for
  X = raw and X = DK. Each comparison passes only if p < 0.025 (Bonferroni over 2). Both must pass.
OUT holds aggregates only (no per-game probabilities), so it may be committed.
"""
import json, math, random, sys
from pathlib import Path

REPS, SEED, ALPHA = 10_000, 20261216, 0.025
WINDOW = {f"2026-12-{d:02d}" for d in range(13, 32)}


def ll(p, y):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return -(y * math.log(p) + (1 - y) * math.log(1 - p))


def run(paths, reps=REPS, seed=SEED):
    rows, dates, skipped = [], [], []
    for p in paths:
        j = json.loads(Path(p).read_text())
        d = j.get("slate_date_ct")
        if j.get("status") != "FORWARD_SHADOW_PAPER_0U":
            skipped.append([d, j.get("status")]); continue
        if d not in WINDOW:
            raise SystemExit(f"OUT_OF_WINDOW {d}")
        if d in dates:
            raise SystemExit(f"DUPLICATE_DATE {d}")
        dates.append(d)
        for r in j["rows"]:
            rows.append((ll(r["p_bo1"], r["y"]), ll(r["p_raw"], r["y"]), ll(r["p_dk"], r["y"])))
    n = len(rows)
    out = dict(status="FORWARD_SHADOW_PAPER_0U", prereg="research/cbb_blowout/PREREG_bo1.md", dates=sorted(dates),
               not_counted=skipped, n_games=n, reps=reps, seed=seed, alpha_one_sided_each=ALPHA)
    if not n:
        return dict(out, verdict="NO_COUNTED_ROWS")
    mean = lambda k: sum(r[k] for r in rows) / n
    out["log_loss"] = {"bo1": round(mean(0), 5), "raw": round(mean(1), 5), "dk": round(mean(2), 5)}
    rng = random.Random(seed)
    ge = {"raw": 0, "dk": 0}
    for _ in range(reps):
        s = [rows[rng.randrange(n)] for _ in range(n)]
        if sum(r[0] - r[1] for r in s) >= 0:
            ge["raw"] += 1
        if sum(r[0] - r[2] for r in s) >= 0:
            ge["dk"] += 1
    p = {k: v / reps for k, v in ge.items()}
    out["diff"] = {"bo1_minus_raw": round(mean(0) - mean(1), 5), "bo1_minus_dk": round(mean(0) - mean(2), 5)}
    out["p_one_sided"] = p
    beats = {k: p[k] < ALPHA for k in p}
    out["passes"] = beats
    out["verdict"] = ("BEATS_BOTH_PAPER_ONLY_NOT_ADOPTED" if all(beats.values()) else
                      "LOSES_TO_DK_RETIRE_AS_MARKET_CHALLENGER" if out["diff"]["bo1_minus_dk"] >= 0 else
                      "INCONCLUSIVE_CONTINUE_NOV_DEC_2027")
    return out


if __name__ == "__main__":
    res = run(sys.argv[2:])
    Path(sys.argv[1]).write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))
