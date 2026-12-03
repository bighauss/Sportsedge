"""Run the Hero 2026 research card: frozen simulator + research extension, 200,000 sims.

Usage: python -m research.pga.hero_2026.run_card SNAPSHOT.json RAW_DIR OUT_DIR
Every probability is UNCALIBRATED research output; PAPER / 0u / NON_COUNTED.
"""
import hashlib, itertools, json, math, os, statistics, sys, time
from datetime import datetime, timezone
import numpy as np

from models.pga.tournament_sim import simulate as frozen_simulate
from research.pga.hero_2026 import build_snapshot as B
from research.pga.hero_2026.sim_ext import SG_KEYS, simulate_scores, settle, summarize, matchup

N = 200_000
CHUNK = 20_000
MODEL_VERSION = "pga-hero2026-research-r1 (frozen tournament_sim.py @cffba84b + sim_ext r1)"


def american(p):
    if p <= 0 or p >= 1:
        return None
    return round(-100 * p / (1 - p)) if p >= 0.5 else round(100 * (1 - p) / p)


def woods_row(players, mode):
    others = [p for p in players if p["sg_ott"] is not None]
    if mode == "EXCLUDE":
        return None
    f = min if mode == "FLOOR" else statistics.median
    row = {"player_id": "pgatour:08793", "name": "Tiger Woods",
           "scenario": "WOODS_" + mode + "_ASSUMPTION_NOT_DATA"}
    for k in SG_KEYS:
        row[k] = f([p[k] for p in others])
    row["round_sd"] = (max if mode == "FLOOR" else statistics.median)([p["round_sd"] for p in others])
    return row


def field(snapshot, woods="FLOOR", form_blend=0.0):
    rows = []
    for p in snapshot["players"]:
        if p["sg_ott"] is None:
            continue
        q = {k: p[k] for k in ("player_id", "name", "round_sd") + SG_KEYS}
        if form_blend:
            f = p["recent_form"]["sg_total_per_round"]
            base = sum(p[k] for k in SG_KEYS)
            q["sg_app"] += form_blend * (f - base)   # total shift only; component split unchanged
        rows.append(q)
    w = woods_row(snapshot["players"], woods)
    if w:
        rows.append(w)
    return rows


def run_ext(players, n=N, seed=20261203, **kw):
    tot, rng = simulate_scores(players, n, seed, **kw)
    parts = [settle(tot[i:i + CHUNK], rng) for i in range(0, n, CHUNK)]
    shares = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
    return tot, summarize(players, tot, shares)


def main(snap_path, raw_dir, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    snap = json.load(open(snap_path))
    t0 = time.time()
    base = field(snap, "FLOOR")
    tot, res = run_ext(base)
    ids = [p["player_id"] for p in base]
    names = {p["player_id"]: p["name"] for p in base}
    # pairwise 72-hole matchups for every pair (any captured matchup can be priced from this)
    mu = {}
    for i, j in itertools.combinations(range(len(base)), 2):
        mu[ids[i] + "|" + ids[j]] = matchup(tot, i, j)
    # frozen simulator, same inputs, continuous scores (no ties, no dead heat), no cut
    frozen_rows = [{**p, "source_status": "PREGAME_VERIFIED"} for p in base]
    tf = time.time()
    frozen = frozen_simulate(frozen_rows, n=N, seed=20261203, rounds=4, cut_after=None,
                             course_par=72, common_sd=0.0)
    frozen_secs = time.time() - tf
    # sensitivity scenarios (each 50,000 sims, distinct seeds)
    scen = {
        "seed_2": dict(players=base, seed=2),
        "seed_3": dict(players=base, seed=3),
        "seed_4": dict(players=base, seed=4),
        "k_regulars_pool": dict(players=field({**snap, "players": [
            {**p, **(B.skill_from_snapshot_row(p, raw_dir, B.K_REGULARS))} for p in snap["players"]]}, "FLOOR"), seed=5),
        "sd_x0.9": dict(players=base, seed=6, sd_scale=0.9),
        "sd_x1.1": dict(players=base, seed=7, sd_scale=1.1),
        "skill_x0.8": dict(players=base, seed=8, sg_scale=0.8),
        "skill_x1.2": dict(players=base, seed=9, sg_scale=1.2),
        "recent_form_30pct": dict(players=field(snap, "FLOOR", 0.3), seed=10),
        "course_app_x1.25_putt_x0.75": dict(players=[{**p, "sg_app": p["sg_app"] * 1.25,
                                         "sg_putt": p["sg_putt"] * 0.75} for p in base], seed=11),
        "common_round_sd_1.0": dict(players=base, seed=12, common_sd=1.0),
        "woods_median": dict(players=field(snap, "MEDIAN"), seed=13),
        "woods_excluded": dict(players=field(snap, "EXCLUDE"), seed=14),
    }
    sens = {}
    for name, cfg in scen.items():
        pl = cfg.pop("players")
        _, r = run_ext(pl, n=50_000, **cfg)
        sens[name] = {pid: {k: r[pid][k]["p"] for k in ("win", "top5", "top10")} for pid in r}
    card = []
    for pid in ids:
        r = res[pid]
        row = {"player_id": pid, "name": names[pid],
               "woods_assumption_row": pid == "pgatour:08793"}
        for k in ("win", "top5", "top10"):
            p, se = r[k]["p"], r[k]["mc_se"]
            vals = [sens[s][pid][k] for s in sens if pid in sens[s]]
            row[k] = {"p": round(p, 5), "mc_se": round(se, 5),
                      "mc95": [round(p - 1.96 * se, 5), round(p + 1.96 * se, 5)],
                      "fair_american": american(p),
                      "sens_min": round(min(vals), 5), "sens_max": round(max(vals), 5),
                      "frozen_sim_p": round(frozen["players"][pid]["win_tie_fraction" if k == "win" else k], 5)}
        row["p_tied_lead_after72"] = round(r["p_lead_tie_after72"], 5)
        card.append(row)
    card.sort(key=lambda x: -x["win"]["p"])
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = {"status": "UNCALIBRATED_RESEARCH_PAPER_0U_NON_COUNTED", "model_version": MODEL_VERSION,
           "generated_utc": now, "event_first_tee_utc": snap["event_start_utc"],
           "simulations": N, "seed": 20261203, "frozen_sim_runtime_s": round(frozen_secs, 1),
           "snapshot_sha256": hashlib.sha256(open(snap_path, "rb").read()).hexdigest(),
           "source_manifest_sha256": snap["source_sha256"],
           "gate": snap["gate_result_provider_verified_false"],
           "limitations": ["PROVIDER_NOT_VERIFIED (third-party restatement of PGA TOUR SG)",
                           "WOODS_NO_SG_DATA_SINCE_2017-18: Woods row is a labeled assumption",
                           "NO_COURSE_FIT", "NO_CALIBRATION_HISTORY", "EQUAL_SKILL_PLAYOFF",
                           "SEASON_SG_VS_TOUR_FIELDS_NOT_EVENT_FIELD", "OFFSEASON_LAYOFF_NOT_MODELED"],
           "card": card, "matchups_72h": {k: {"i": names[k.split('|')[0]], "j": names[k.split('|')[1]],
                                              "i_win": round(v["i"]["p"], 5), "tie": round(v["tie"]["p"], 5),
                                              "j_win": round(v["j"]["p"], 5)} for k, v in mu.items()},
           "sensitivity": sens}
    blob = json.dumps(out, indent=1, sort_keys=True).encode()
    fn = os.path.join(out_dir, "hero2026_predictions_%s.json" % now.replace(":", ""))
    open(fn, "wb").write(blob)
    h = hashlib.sha256(blob).hexdigest()
    open(fn + ".sha256", "w").write(h + "  " + os.path.basename(fn) + "\n")
    print(fn, h, "elapsed", round(time.time() - t0, 1))
    return out


if __name__ == "__main__":
    main(*sys.argv[1:4])
