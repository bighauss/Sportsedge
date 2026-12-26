"""CBB-BO1 forward scorer (PAPER / 0u, research only; nothing here is a play).

Per slate date D, from point-in-time inputs only:
  * Torvik team ratings snapshot + receipt taken before the first tip (research/torvik_pace_forward snapshot);
  * DK morning capture cbb_lines_<D>_morning.csv (Spread rows; blank team = home line);
  * ESPN finals for D (results, neutralSite, conferenceCompetition).
Projection = incumbent arm A (operative.project, no pace shrink). BO1 adds DELTA points to the favourite's
projected margin in non-conference games played in Nov or Dec with |projected margin| >= CUT. P(cover) is
Normal(margin, SD_MARGIN) as in models/cbb/cbb_pricing (sd_margin 12.5). Pushes are dropped.
Owner pricing exclusions (Tennessee; Illinois college teams) are enforced as in C1H.

  python3 -I bo1_forward.py TORVIK_FORWARD_DIR SNAPSHOT_CSV RECEIPT_JSON MORNING_CSV ESPN_JSON OUT.json [RECEIPT_LOG]
"""
import csv, hashlib, json, math, sys
from pathlib import Path

sys.path.insert(0, sys.argv[1]); import forward as F  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from models.cbb.cbb_capture_sign_guard import require_spread_sign_convention  # noqa: E402
O = F.O
DELTA, CUT, SD_MARGIN = 6.294, 15.0, 12.5          # DELTA: TRAIN 2022-25 fit (results/bo1_fit_train2022_25_hold2026.json)
EXCLUDED = {F.norm(x) for x in ("Tennessee", "Illinois", "Illinois State", "Northern Illinois", "Southern Illinois", "SIUE",
            "SIU Edwardsville", "Eastern Illinois", "Western Illinois", "UIC", "Illinois Chicago", "Loyola Chicago",
            "Bradley", "DePaul", "Northwestern", "Chicago State")}
Phi = lambda z: 0.5 * (1 + math.erf(z / math.sqrt(2)))


def imp(o):
    o = float(o)
    return 100 / (o + 100) if o > 0 else -o / (-o + 100)


def bo1_margin(m, month, conf):
    """Home-perspective projected margin after BO1."""
    if month in (11, 12) and not conf and abs(m) >= CUT:
        return m + DELTA * (1 if m > 0 else -1)
    return m


def dk_spreads(path):
    out = {}
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    require_spread_sign_convention(rows, source=Path(path).name)   # flipped-sign file: refuse, never price
    for r in rows:
        if r["market"].strip() != "Spread" or (r.get("player") or "").strip() or " @ " not in r["game"]:
            continue
        aw, hm = (F.norm(x.strip()) for x in r["game"].split(" @ ", 1))
        team = F.norm(r.get("team") or "") or hm           # blank team = home line (C1H A2)
        try:
            line, p1, p2 = float(r["line"]), imp(r["over_price"]), imp(r["under_price"])
        except ValueError:
            continue
        if team not in (hm, aw):
            continue
        h_line = line if team == hm else -line
        p_home = p1 / (p1 + p2) if team == hm else p2 / (p1 + p2)
        out.setdefault((hm, aw), dict(h_line=h_line, p_home=p_home))
    return out


def run(snapshot, receipt, morning, espn, receipt_log=None):
    rec = json.loads(Path(receipt).read_text())
    if hashlib.sha256(Path(snapshot).read_bytes()).hexdigest() != rec["sha256"]:
        raise SystemExit("SNAPSHOT_HASH_MISMATCH")
    T = F.load_torvik(snapshot); lg = O.league_off(T); mk = dk_spreads(morning)
    name = Path(morning).name
    counted = receipt_log is not None and any(ln.startswith(name + "\t") and "\tCOMMENT_RECEIPT_BEFORE_CUTOFF" in ln
                                              for ln in open(receipt_log))
    ev = json.loads(Path(espn).read_text())["events"]
    rows, cen = [], {}
    bump = lambda k: cen.__setitem__(k, cen.get(k, 0) + 1)
    for e, g in zip(ev, F.espn_games(espn)):
        if not rec["pre_tip"]:
            bump("SNAPSHOT_AFTER_TIP"); continue
        if (g["hn"] | g["an"]) & EXCLUDED:
            bump("OWNER_PRICING_EXCLUSION"); continue
        h, a = F._pick(T, g["hn"]), F._pick(T, g["an"])
        if h is None or a is None or "AMBIGUOUS" in (h, a):
            bump("TEAM_NOT_MATCHED"); continue
        ks = {k for k in ((x, y) for x in g["hn"] for y in g["an"]) if k in mk}
        if len(ks) != 1:
            bump("NO_DK_SPREAD" if not ks else "DK_SPREAD_AMBIGUOUS"); continue
        q = mk[ks.pop()]
        if not g["final"]:
            bump("NOT_FINAL"); continue
        cover = g["hpts"] - g["apts"] + q["h_line"]
        if cover == 0:
            bump("PUSH"); continue
        hp, ap = O.project(h, a, lg, g["neutral"], False)
        conf = bool(e["competitions"][0].get("conferenceCompetition"))
        month = int(g["tip"][5:7])
        m0 = hp - ap; m1 = bo1_margin(m0, month, conf)
        if m1 == m0:
            bump("NOT_BO1_QUALIFYING"); continue
        rows.append(dict(espn_id=g["id"], p_raw=Phi((m0 + q["h_line"]) / SD_MARGIN), p_bo1=Phi((m1 + q["h_line"]) / SD_MARGIN),
                         p_dk=q["p_home"], y=1.0 if cover > 0 else 0.0))
        bump("SCORED")
    ll = lambda p, y: -(y * math.log(min(max(p, 1e-6), 1 - 1e-6)) + (1 - y) * math.log(min(max(1 - p, 1e-6), 1 - 1e-6)))
    agg = {k: round(sum(ll(r[f"p_{k}"], r["y"]) for r in rows) / len(rows), 5) for k in ("raw", "bo1", "dk")} if rows else None
    # 2026-12-26 audit: DELTA 6.294 was fit on Torvik super_sked cols 13/19/20 (current ratings, tempo) with
    # swapped scores (tvk_pregame.py). On the true pre-game list DELTA ~1.4 and BO1 worsens the holdout, so no
    # BO1 forward row may count until the owner re-preregisters a refit.
    return dict(status="INVALIDATED_TRAINING_LEAK_NOT_COUNTED_PAPER_0U", receipt_before_cutoff=counted,
                slate_date_ct=rec["slate_date_ct"], torvik_sha256=rec["sha256"],
                morning_sha256=hashlib.sha256(Path(morning).read_bytes()).hexdigest(),
                espn_sha256=hashlib.sha256(Path(espn).read_bytes()).hexdigest(),
                constants=dict(delta=DELTA, cut=CUT, sd_margin=SD_MARGIN), census=cen, n=len(rows), log_loss=agg,
                rows=[{k: (round(v, 5) if isinstance(v, float) else v) for k, v in r.items() if k != "p_dk"} for r in rows],
                _rows_local=rows)


if __name__ == "__main__":
    out = run(*sys.argv[2:6], sys.argv[7] if len(sys.argv) > 7 else None)
    rows_local = out.pop("_rows_local")
    Path(sys.argv[6]).write_text(json.dumps(out, indent=1) + "\n")
    # LOCAL ONLY (never commit): per-row DK no-vig probabilities for the preregistered bootstrap
    local = dict(out, rows=rows_local)
    Path(sys.argv[6]).with_suffix(".LOCAL_with_market.json").write_text(json.dumps(local, indent=1) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1))
