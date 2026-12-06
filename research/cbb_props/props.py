"""Price a DK CBB prop capture with the participation engine, then grade it. PAPER / 0u / NON_COUNTED.

  price --capture CSV --box PARQUET --slate-date YYYY-MM-DD [--torvik CSV --receipt JSON] --out JSON
  grade --priced JSON --box PARQUET --out JSON
  summary GRADED_JSON...

Every captured prop row gets exactly one status: PRICED, NO_PRICE or NO_MODEL (with a reason). Nothing is dropped.
Arm U = unreconciled engine; arm R = reconciled to the consumer r1 team projection + pace (only with a pre-tip
Torvik snapshot whose receipt says pre_tip). Market baseline on one-sided ladders = vig-included implied
probability (no de-vig possible): it is a biased-high baseline and is labelled so on every row.
"""
import argparse, csv, json, math, sys
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for p in (HERE, ROOT / "research" / "torvik_pace_forward"):
    sys.path.insert(0, str(p))
import engine as E  # noqa: E402

PHI_FILE = HERE / "results" / "walkforward_phi_20261129.json"


def load_phi():
    """Frozen dispersion per stat key ('+'.join of engine.BASE names), from the November walk-forward."""
    return json.loads(PHI_FILE.read_text())["phi"]


def team_ids(box, norm):
    ids = {}
    for r in box.drop_duplicates("team_id").itertuples():
        for n in (r.team_location, r.team_short_display_name, r.team_display_name):
            if isinstance(n, str) and n:
                ids.setdefault(norm(n), set()).add(int(r.team_id))
    return {k: next(iter(v)) for k, v in ids.items() if len(v) == 1}


def price(capture, box_path, slate, torvik=None, receipt=None, espn=None):
    import forward as F
    import operative as O
    box = pd.read_parquet(box_path)
    h = E.history(box, slate)
    lg = E.league_rates(h)
    names = team_ids(box, F.norm)
    phi = load_phi()
    rows = [r for r in csv.DictReader(open(capture, encoding="utf-8-sig")) if r.get("player", "").strip()]
    tv, arm_r_note = None, "NOT_AVAILABLE_NO_PIT_SNAPSHOT"
    if torvik and receipt:
        rec = json.loads(Path(receipt).read_text())
        if rec.get("pre_tip") and rec.get("sha256") == E.file_sha(torvik) and rec.get("slate_date_ct") == str(slate):
            tv, arm_r_note = F.load_torvik(torvik), None
        else:
            arm_r_note = "NOT_AVAILABLE_SNAPSHOT_NOT_PRE_TIP_OR_HASH_MISMATCH"
    neutral = {}
    if espn:
        for g in F.espn_games(espn):
            for x in g["hn"]:
                for y in g["an"]:
                    neutral[(x, y)] = g["neutral"]
    players, recon, game_teams, out = {}, {}, {}, []
    for g in sorted({r["game"] for r in rows}):
        away, home = (x.strip() for x in (g.split(" @ ") + [""])[:2])
        ha = (names.get(F.norm(home)), names.get(F.norm(away)))
        game_teams[g] = [t for t in ha if t is not None]
        for tid in game_teams[g]:
            if tid not in players:
                st, why = E.team_state(h, tid, lg)
                players[tid] = st or {}
        if tv is not None and None not in ha and players.get(ha[0]) and players.get(ha[1]):
            th, ta = tv.get(F.norm(home)), tv.get(F.norm(away))
            if th and ta:
                nk = (F.norm(home), F.norm(away))
                if nk not in neutral:
                    continue  # arm R needs ESPN's neutral flag; never assumed
                hp, ap = O.project(th, ta, O.league_off(tv), neutral[nk])
                poss = (th["adj_t"] + ta["adj_t"]) / 2
                recon[ha[0]] = round(E.reconcile(players[ha[0]], hp, poss / th["adj_t"]), 4)
                recon[ha[1]] = round(E.reconcile(players[ha[1]], ap, poss / ta["adj_t"]), 4)
    for r in rows:
        if not game_teams.get(r["game"]) or len(game_teams[r["game"]]) != 2:
            out.append(dict(player=r["player"], game=r["game"], market=r["market"], line=r["line"],
                            over_price=r["over_price"], status="NO_MODEL", reason="GAME_TEAMS_NOT_RESOLVED"))
            continue
        x = E.price_row(r, players, game_teams[r["game"]], phi, recon)
        if arm_r_note and x.get("status") == "PRICED":
            x["arm_r"] = arm_r_note
        out.append(x)
    return dict(status="RESEARCH_ONLY_PAPER_0U_NON_COUNTED", slate_date_ct=str(slate), capture=Path(capture).name,
                capture_sha256=E.file_sha(capture), box_sha256=E.file_sha(box_path),
                box_max_date_used=str(h.game_date.max()), phi_file_sha256=E.file_sha(PHI_FILE),
                torvik_sha256=E.file_sha(torvik) if torvik else None, arm_r=arm_r_note or "AVAILABLE",
                priced_utc=datetime.now(timezone.utc).isoformat(),
                counts={s: sum(x["status"] == s for x in out) for s in ("PRICED", "NO_PRICE", "NO_MODEL")}, rows=out)


def grade(priced, box_path):
    d = json.loads(Path(priced).read_text())
    slate = date.fromisoformat(d["slate_date_ct"])
    box = pd.read_parquet(box_path)
    day = box[(box.game_date >= slate) & (box.game_date <= slate.fromordinal(slate.toordinal() + 1))]
    for x in d["rows"]:
        if x["status"] != "PRICED":
            continue
        g = day[(day.athlete_id == x["athlete_id"]) & (day.team_id == x["espn_team_id"])]
        if g.empty:
            x["outcome"], x["grade"] = None, "NO_FINAL_BOX_YET"; continue
        # G1: grade only the game that tipped on the slate's Central date; a next-day game is never graded instead
        g = g[pd.to_datetime(g.game_date_time, utc=True).dt.tz_convert("America/Chicago").dt.date == slate]
        if g.empty:
            x["outcome"], x["grade"] = None, "NO_FINAL_BOX_YET"; continue
        if g.game_id.nunique() != 1:
            x["outcome"], x["grade"] = None, "AMBIGUOUS_GAME_NOT_GRADED"; continue
        g = g.sort_values("game_date_time").iloc[0]
        if bool(g.did_not_play) or not (g.minutes > 0):
            x["outcome"], x["grade"] = None, "VOID_DID_NOT_PLAY"; continue
        val = sum(float(g[s]) for s in E.market_key(x["market"]))
        x.update(actual=val, outcome=1.0 if val >= x["milestone"] else 0.0, grade="GRADED")
    d["box_sha256_grading"] = E.file_sha(box_path)
    d["graded_utc"] = datetime.now(timezone.utc).isoformat()
    return d


def summary(paths):
    rows = [x for p in paths for x in json.loads(Path(p).read_text())["rows"] if x.get("grade") == "GRADED"]
    if not rows:
        return dict(n=0)
    br = lambda k: sum((x[k] - x["outcome"]) ** 2 for x in rows) / len(rows)
    ll = lambda k: -sum(math.log(min(max(x[k] if x["outcome"] else 1 - x[k], 1e-6), 1)) for x in rows) / len(rows)
    out = dict(n=len(rows), players=len({x["athlete_id"] for x in rows}), games=len({x["game"] for x in rows}),
               hit_rate=round(sum(x["outcome"] for x in rows) / len(rows), 4),
               mean_p_model=round(sum(x["p_model"] for x in rows) / len(rows), 4),
               mean_p_market_vig=round(sum(x["p_market_vig"] for x in rows) / len(rows), 4),
               brier=dict(model_U=round(br("p_model"), 5), market_vig=round(br("p_market_vig"), 5)),
               logloss=dict(model_U=round(ll("p_model"), 5), market_vig=round(ll("p_market_vig"), 5)),
               market_basis=sorted({x["market_basis"] for x in rows}))
    r = [x for x in rows if x.get("p_model_r") is not None]
    if r:
        out["arm_R"] = dict(n=len(r), brier=round(sum((x["p_model_r"] - x["outcome"]) ** 2 for x in r) / len(r), 5))
    pos = [x for x in rows if x["ev_model"] > 0]
    out["model_ev_positive"] = dict(n=len(pos), units=round(sum(E.payout(float(x["over_price"])) if x["outcome"] else -1.0
                                                               for x in pos), 3))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("price")
    for k in ("capture", "box", "slate-date", "out"):
        s.add_argument("--" + k, required=True)
    s.add_argument("--torvik"); s.add_argument("--receipt"); s.add_argument("--espn")
    g = sub.add_parser("grade"); g.add_argument("--priced", required=True); g.add_argument("--box", required=True)
    g.add_argument("--out", required=True)
    m = sub.add_parser("summary"); m.add_argument("graded", nargs="+")
    a = ap.parse_args()
    if a.cmd == "price":
        r = price(a.capture, a.box, date.fromisoformat(a.slate_date), a.torvik, a.receipt, a.espn)
        Path(a.out).write_text(json.dumps(r, indent=1, default=str) + "\n"); print(json.dumps(r["counts"]))
    elif a.cmd == "grade":
        r = grade(a.priced, a.box)
        Path(a.out).write_text(json.dumps(r, indent=1, default=str) + "\n")
        print(json.dumps({k: sum(x.get("grade") == k for x in r["rows"]) for k in
                          ("GRADED", "VOID_DID_NOT_PLAY", "NO_FINAL_BOX_YET")}))
    else:
        print(json.dumps(summary(a.graded), indent=1))
