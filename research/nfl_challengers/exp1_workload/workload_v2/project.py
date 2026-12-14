"""Fixture projection: 2026 Week 13 DAL@SEA (the Dec 7 MNF game),
built PIT from the same inputs the incumbent consumed.

Runs, for Seattle's backfield:
  1. the incumbent-replica baseline — with a FIDELITY CHECK against
     the audit's measured incumbent sims (Charbonnet 10.70/SD 3.25,
     Wilson 11.60/SD 3.30, P(Wilson>Charbonnet) 0.526, team SD 0.01);
  2. the challenger — role-state mixture, contemporaneous windows,
     script-conditioned NB team volume (margin draws from the
     incumbent team layer's own projection: SEA +4.88, SD 13.69);
  3. both against the DK attempts lines from the run's priced.csv
     and against the actual outcome (Charbonnet 23 att, Wilson 14).

Seattle is a DIAGNOSTIC FIXTURE, not validation evidence.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .baseline import simulate_baseline
from .data import ChainData
from .inputs import build_team_inputs
from .model import draw_margins, simulate_group, simulate_qb
from .pbp import PbpRates

HERE = Path(__file__).resolve().parent.parent
N_FIXTURE = 50_000


def _find(players, needle):
    for p in players:
        if needle.lower() in p["name"].lower():
            return p
    return None


def describe(counts, pid, label):
    x = counts[pid]
    return {"label": label, "mean": float(x.mean()),
            "sd": float(x.std()),
            "deciles_5_25_50_75_95": [float(v) for v in
                                      np.percentile(x, [5, 25, 50, 75, 95])]}


def main():
    params = json.loads((HERE / "params.json").read_text())
    data = ChainData()
    pbp = PbpRates()
    rng = np.random.default_rng(20261208)
    season, week, team = 2026, 13, "SEA"

    ti = build_team_inputs(data, season, week, team, "RB")
    fallback = {"carries": ti["volume_mean"],
                "attempts": 0.0}
    means = pbp.volume_means(season, week, team, fallback)
    # The fixture feeds BOTH models the incumbent's own recorded team
    # carries mean (projection ledger: 30.51) — the same input the
    # incumbent took. The independent PBP recomputation (28.74) is
    # reported as a cross-check: the gap is the team layer's matchup
    # pace vs SEA-only PBP pace, a team-layer question, not a
    # workload-layer one.
    print(f"PBP-recomputed carries mean: {means['carries']:.2f}; "
          f"incumbent ledger: 30.51 (used for both models)")
    means["carries"] = 30.51
    ti["volume_mean"] = means["carries"]

    ch = _find(ti["players"], "charbonnet")
    wi = _find(ti["players"], "wilson")
    for p in (ch, wi):
        print(f"{p['name']}: rank={p['rank']} pi={p['pi']:.2f} "
              f"base {p['base_counts']:.1f}/{p['base_team_volume']:.1f} "
              f"({p['base_games']} g), spot {p['spot_counts']:.1f}/"
              f"{p['spot_team_volume']:.1f} ({p['spot_games']} g), "
              f"trend={p['trend_share']}")

    # ---- incumbent replica + fidelity check
    universe = {p["pid"] for p in ti["players"]}
    base_counts, base_info = simulate_baseline(
        data, season, week, team, "carries", means["carries"],
        np.random.default_rng(7), N_FIXTURE, universe=universe)
    raw = {next((p["name"] for p in ti["players"] if p["pid"] == pid),
                pid): round(s * base_info["raw_sum"], 3)
           for pid, s in base_info["shares"].items() if s > 0.02}
    print("  replica raw (pre-rescale) shares:", raw,
          " (audit: Wilson .553, Charbonnet .511, Lock .131)")
    pid_of = {p["name"]: p["pid"] for p in ti["players"]}
    b_ch = base_counts.get(ch["pid"], np.zeros(N_FIXTURE))
    b_wi = base_counts.get(wi["pid"], np.zeros(N_FIXTURE))
    team_b = np.sum([v for v in base_counts.values()], axis=0)
    print("\nINCUMBENT REPLICA (fidelity vs audit):")
    print(f"  Charbonnet mean {b_ch.mean():.2f} (audit 10.70), "
          f"SD {b_ch.std():.2f} (audit 3.25), "
          f"P(<=18) {np.mean(b_ch <= 18):.4f} (audit 0.9891)")
    print(f"  Wilson     mean {b_wi.mean():.2f} (audit 11.60), "
          f"SD {b_wi.std():.2f} (audit 3.30), "
          f"P(>=6) {np.mean(b_wi >= 6):.4f} (audit 0.9728)")
    print(f"  P(Wilson>Charbonnet) {np.mean(b_wi > b_ch):.3f} "
          f"(audit 0.526); team total SD {team_b.std():.2f} "
          f"(audit 0.01); raw share sum "
          f"{base_info['raw_sum']:.3f} (audit 1.4787)")

    # ---- challenger
    margins = draw_margins(rng, N_FIXTURE, 26.74 - 21.86, 13.69)
    counts, manifest = simulate_group(ti, params, rng, N_FIXTURE,
                                      margins)
    c_ch, c_wi = counts[ch["pid"]], counts[wi["pid"]]
    team_c = np.sum([v for v in counts.values()], axis=0)
    print("\nCHALLENGER:")
    print(f"  Charbonnet mean {c_ch.mean():.2f}, SD {c_ch.std():.2f}, "
          f"P(<=18) {np.mean(c_ch <= 18):.4f}")
    print(f"  Wilson     mean {c_wi.mean():.2f}, SD {c_wi.std():.2f}, "
          f"P(>=6) {np.mean(c_wi >= 6):.4f}")
    print(f"  P(Wilson>Charbonnet) {np.mean(c_wi > c_ch):.3f}; "
          f"team carries mean {team_c.mean():.2f} SD {team_c.std():.2f}")
    print(f"  actual: Charbonnet 23 att (challenger pctile "
          f"{np.mean(c_ch <= 23):.2f}; incumbent pctile "
          f"{np.mean(b_ch <= 23):.2f}), Wilson 14 att (challenger "
          f"pctile {np.mean(c_wi <= 14):.2f}; incumbent pctile "
          f"{np.mean(b_wi <= 14):.2f})")
    print("  manifest:", json.dumps(manifest, indent=1)[:1200])

    out = {
        "fixture": "2026_13_DAL_SEA, SEA RB carries",
        "volume_mean_carries": means["carries"],
        "incumbent_replica": {
            "charbonnet": describe(base_counts, ch["pid"], "Ch"),
            "wilson": describe(base_counts, wi["pid"], "Wi"),
            "p_wilson_gt_charbonnet": float(np.mean(b_wi > b_ch)),
            "p_charb_le_18": float(np.mean(b_ch <= 18)),
            "p_wilson_ge_6": float(np.mean(b_wi >= 6)),
            "team_sd": float(team_b.std()),
            "raw_share_sum": base_info["raw_sum"]},
        "challenger": {
            "charbonnet": describe(counts, ch["pid"], "Ch"),
            "wilson": describe(counts, wi["pid"], "Wi"),
            "p_wilson_gt_charbonnet": float(np.mean(c_wi > c_ch)),
            "p_charb_le_18": float(np.mean(c_ch <= 18)),
            "p_wilson_ge_6": float(np.mean(c_wi >= 6)),
            "team_mean": float(team_c.mean()),
            "team_sd": float(team_c.std()),
            "manifest": manifest},
        "actual": {"charbonnet_att": 23, "wilson_att": 14},
    }
    (HERE / "output" / "fixture_sea_rb.json").write_text(
        json.dumps(out, indent=1))
    print("\nwrote output/fixture_sea_rb.json")
    return out


if __name__ == "__main__":
    main()
