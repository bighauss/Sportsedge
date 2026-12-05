#!/usr/bin/env python3
"""Default-off empirical-ratio re-pricing of NFL RUN IT ledger prop rows (PAPER research only).

``models/nfl/runit_ledger.prop_row`` prices "k+" props with a symmetric normal,
sd = cv * mean. #571/#670 showed NFL prop outcomes are right-skewed, so that normal
overstates P(over). This module does NOT change the ledger (a protected, frozen-v3 copy).
It adds side-by-side columns to already-built ledger rows:

* ``p_model_empirical`` - P(Y >= k) from the frozen #670 empirical-ratio table at the
  row's ``model_mean``; the original ``model_p`` is left untouched;
* ``empirical_flag`` - OK / EXTRAPOLATED_BIN / NO_TABLE (market not fitted, e.g. Pass TDs,
  Rush+Rec Yds) / BAD_INPUT. Rows are never dropped;
* ``mean_source = "MARKET_DERIVED"`` - the ledger's model_mean is inverted from the
  sportsbook price and scaled by a team-total ratio, so it is NOT an independent
  projection. This is labelled, not fixed, here (P0 independent-projections item).

Nothing calls this module from a delivered card. Selection, EV and ranking are unchanged.
NFL only; never apply the NFL table to CFB.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import empirical_ratio_pricer as P  # noqa: E402

# ledger market name -> empirical table stat. Unlisted markets get NO_TABLE.
MARKET_TO_STAT = {"Pass Yds": "pass_yds", "Rush Yds": "rush_yds",
                  "Rec Yds": "rec_yds", "Receptions": "receptions"}
# ledger cv per market (copied read-only from models/nfl/runit_ledger.PROP_MARKETS for the
# comparison below; test_ledger_reprice asserts they still match).
LEDGER_CV = {"Pass Yds": .28, "Rec Yds": .65, "Rush Yds": .5, "Receptions": .45}


def p_at_least(table, stat, mean, k):
    """P(Y >= k) for an integer-valued outcome. For integer k this is P(Y > k - 0.5)."""
    if k is None or not math.isfinite(k):
        return None, "BAD_INPUT"
    thr = k - 0.5 if float(k).is_integer() else k
    r = P.price(table, stat, mean, thr)
    return r["p_over"], r["flag"]


def reprice_rows(rows, table, enabled=False):
    """Return new row dicts with empirical columns added. ``enabled=False`` (default)
    returns copies unchanged, so wiring this in is a no-op until explicitly switched on."""
    out = []
    for r in rows:
        r2 = dict(r)
        if enabled and r.get("kind") == "prop":
            stat = MARKET_TO_STAT.get(r.get("market"))
            r2["mean_source"] = "MARKET_DERIVED"
            if stat is None or stat not in table.get("stats", {}):
                r2["p_model_empirical"], r2["empirical_flag"] = None, "NO_TABLE"
            else:
                p, flag = p_at_least(table, stat, r.get("model_mean"), r.get("line"))
                r2["p_model_empirical"], r2["empirical_flag"] = p, flag
        out.append(r2)
    return out


def ledger_normal_p_at_least(cv, mean, k):
    """The ledger's own formula: 1 - Phi((k - 0.5 - m) / (cv m))."""
    from statistics import NormalDist
    return 1 - NormalDist().cdf((k - 0.5 - mean) / (cv * mean))


def compare_holdout(files, train=range(2018, 2023), holdout=range(2023, 2026)):
    """Brier / log loss of ledger-normal vs empirical P(Y >= k) on holdout proxy lines."""
    import fit_nfl_prop_variance as fv
    fc = fv.forecasts(fv.load(files))
    tr = {st: [(f, y) for s, x, f, y in fc if x == st and s in train] for st in fv.STATS}
    table = P.fit_table(tr, train_seasons=list(train))
    rep = {"schema": "sportsedge-nfl-ledger-reprice-compare-v1",
           "table_sha256": P.table_sha256(table), "train_seasons": list(train),
           "holdout_seasons": list(holdout), "line_source": "PROXY_LINES_NOT_SPORTSBOOK",
           "status": "PAPER_RESEARCH_ONLY", "markets": {}}
    for mkt, st in MARKET_TO_STAT.items():
        a, b = [], []
        for s, x, f, y in fc:
            if x != st or s not in holdout:
                continue
            for d in fv.DELTAS:
                k = math.floor(f * (1 + d)) + 1  # "k+" equivalent of half-line k - 0.5
                if k < 1:
                    continue
                o = 1 if y >= k else 0
                clip = lambda p: min(max(p, 1e-6), 1 - 1e-6)  # noqa: E731
                a.append((clip(ledger_normal_p_at_least(LEDGER_CV[mkt], f, k)), o))
                b.append((clip(p_at_least(table, st, f, k)[0]), o))
        rep["markets"][mkt] = {"n_lines": len(a), "ledger_normal": fv.score(a),
                               "empirical": fv.score(b),
                               "mean_p_normal": round(sum(p for p, _ in a) / len(a), 4),
                               "mean_p_empirical": round(sum(p for p, _ in b) / len(b), 4),
                               "obs_rate": round(sum(o for _, o in a) / len(a), 4)}
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--report-out")
    a = ap.parse_args(argv)
    js = json.dumps(compare_holdout(a.files), separators=(",", ":"))
    if a.report_out:
        open(a.report_out, "w").write(js)
    print(js)


if __name__ == "__main__":
    sys.exit(main())
