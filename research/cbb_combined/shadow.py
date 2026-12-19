"""Forward shadow per PREREG_combined_forward.md (PAPER/0u). Writes a PRIVATE json (it holds DK prices).
Usage: shadow.py RUN_DIR OUT_JSON   (RUN_DIR has priv/games, priv/ratings, out/cbb_card.json, out/gid_names.json,
board_LOCAL_with_prices.csv). Uses only the run's frozen inputs."""
import csv, json, math, os, statistics as st, sys
from collections import defaultdict
sys.path.insert(0, "."); sys.path.insert(0, "models/cbb")
import cbb_run_it as R, cbbd_native_score_model as N
BETA, SDM, SDT = 2.1, 12.5, 17.0
run, outp = sys.argv[1], sys.argv[2]
card = json.load(open(f"{run}/out/cbb_card.json")); F = card["freeze_utc"]
games = json.load(open(f"{run}/priv/games/cbbd_games_season.raw.json")); boxes = json.load(open(f"{run}/priv/games/cbbd_games_teams.raw.json"))
rat = open(f"{run}/priv/ratings/cbbd_ratings_adjusted.json", "rb").read()
import glob
OBS = json.load(open(sorted(glob.glob(f"{run}/priv/games/cbbd_games_*.manifest.json"))[0]))["local_observed_utc"]
pg, _ = R.prior_games(games, boxes, OBS, card["season"])
ctx = N.fit_context(rat, pg, season=card["season"], freeze_utc=F)
gs, _ = N.eligible_prior_games(pg, season=card["season"], freeze=N.utc(F, "freeze"))
gs = sorted(gs, key=lambda g: g["tip"])
# T1: point-in-time possession error, each game predicted from paces of games strictly before it
hist = defaultdict(list); allp = []; perr = []
for g in gs:
    h, a = hist[g["home"]], hist[g["away"]]
    if len(h) >= 3 and len(a) >= 3 and len(allp) >= 50:
        perr.append(st.mean(h) * st.mean(a) / st.mean(allp) - g["possessions"])
    hist[g["home"]].append(g["possessions"]); hist[g["away"]].append(g["possessions"]); allp.append(g["possessions"])
t1 = BETA * st.mean(perr)
# H: HCA-J OLS margin = b*x + h*home on prior finals (freeze ratings), and R: residual correlation
X = []; hr, ar = [], []
for g in gs:
    if g["home"] not in ctx["ratings"] or g["away"] not in ctx["ratings"]: continue
    eh, ea = N._effs(ctx, g["home"], g["away"]); home = 1 if g["neutral"] is False else 0
    X.append(((eh - ea) * g["possessions"] / 100, home, g["home_points"] - g["away_points"]))
    try:
        p = N.project(ctx, g["home"], g["away"], neutral=g["neutral"], _need_sd=False)
        hr.append(g["home_points"] - p["home_points"]); ar.append(g["away_points"] - p["away_points"])
    except N.Pass: pass
sxx = sum(x * x for x, _, _ in X); shh = sum(h for _, h, _ in X); sxh = sum(x * h for x, h, _ in X)
sxm = sum(x * m for x, _, m in X); shm = sum(h * m for _, h, m in X); det = sxx * shh - sxh * sxh
b, hj = (sxm * shh - sxh * shm) / det, (sxx * shm - sxh * sxm) / det
rho = st.correlation(hr, ar); tt_sd_R = SDT / math.sqrt(2 * (1 + rho)); tt_sd_A = SDT / math.sqrt(2)
def arms(pA, neutral):
    x = pA["margin"] - pA["hca_applied"]  # rating-implied margin at projected possessions
    mH = b * x + (0 if neutral else hj)
    base = dict(margin=pA["margin"], total=pA["total"], hp=pA["home_points"], ap=pA["away_points"], tt_sd=tt_sd_A)
    T = dict(base, total=base["total"] - t1, hp=base["hp"] - t1 / 2, ap=base["ap"] - t1 / 2)
    H = dict(base, margin=mH, hp=base["total"] / 2 + mH / 2, ap=base["total"] / 2 - mH / 2)
    Rr = dict(base, tt_sd=tt_sd_R)
    C = dict(margin=mH, total=base["total"] - t1, hp=(base["total"] - t1) / 2 + mH / 2, ap=(base["total"] - t1) / 2 - mH / 2, tt_sd=tt_sd_R)
    return dict(A=base, T1=T, H=H, R=Rr, C=C)
def prob(a, market, line):
    if market == "moneyline": return N._cdf(a["margin"] / SDM), 0.0
    if market == "spread": o = N._line_probs(a["margin"], SDM, -line); return o[0], o[1]
    if market == "total": o = N._line_probs(a["total"], SDT, line); return o[0], o[1]
    if market == "tt_home": o = N._line_probs(a["hp"], a["tt_sd"], line); return o[0], o[1]
    if market == "tt_away": o = N._line_probs(a["ap"], a["tt_sd"], line); return o[0], o[1]
names = json.load(open(f"{run}/out/gid_names.json")); byname = {v: k for k, v in names.items()}
tt = defaultdict(list)
for r in csv.DictReader(open(f"{run}/board_LOCAL_with_prices.csv")):
    if r["period"] == "FG" and r["market"] in ("TT_HOME", "TT_AWAY"):
        gid = byname.get(f"{r['away']} @ {r['home']}")
        tt[gid].append(("tt_home" if r["market"] == "TT_HOME" else "tt_away", float(r["line"]), int(r["price_a"]), int(r["price_b"])))
out = []; skipped_tt_unmatched = sum(len(v) for k, v in tt.items() if k is None)
for row in card["rows"]:
    pA = row.get("projection")
    if not pA: continue
    A = arms(pA, row["neutral"]); qs = [(m["market"], m["quote"]["line"], m["quote"]["price_a"], m["quote"]["price_b"]) for m in row["markets"] if m.get("quote")]
    qs += tt.get(row["game_id"], [])
    for mk, line, pa, pb in qs:
        pr = {k: prob(v, mk, line) for k, v in A.items()}
        out.append(dict(game_id=row["game_id"], tipoff_utc=row["tipoff_utc"], market=mk, line=line, price_a=pa, price_b=pb,
                        dk_novig_a=N.no_vig(pa, pb)[0], arms={k: dict(p_a=v[0], push=v[1]) for k, v in pr.items()}))
meta = dict(freeze_utc=F, games_observed_utc=OBS, prior_finals=len(gs), card_sha256=card.get("card_sha256"), t1_correction_pts=t1, t1_n=len(perr), hcaj_b=b, hcaj_h=hj, hcaj_n=len(X),
            rho=rho, rho_n=len(hr), tt_sd_A=tt_sd_A, tt_sd_R=tt_sd_R, rows=len(out), skipped_tt_unmatched=skipped_tt_unmatched,
            first_tip=min(r["tipoff_utc"] for r in out))
fd = os.open(outp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "w") as f: json.dump(dict(meta=meta, rows=out), f, sort_keys=True)
print(json.dumps(meta, indent=1))
