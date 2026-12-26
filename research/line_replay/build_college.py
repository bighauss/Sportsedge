"""College replay rows (moneyline; the only DK market in the archives with both prices). PAPER / 0u.

CBB: frozen-method replica rows of research/college_recal (venue-blind ridge, 4-day refits on finals
strictly before each window; built by `cbb_recal.py rows`). p_model = Phi(proj_margin / 12.5), the
frozen card's fixed margin SD. Spread/total prices are absent from the archive: NO_PRICE.

CFB: no frozen-method replica exists (college_recal: NO_DATA, point-in-time advanced stats missing).
CFB-R below is a DISCLOSED REPLICA, not the frozen CFB model: weighted ridge margin ratings with a
fitted home-field column, refit before every (season, week) on finals that kicked off strictly before
that week's first kickoff (365-day window, half-life 120 days, margins capped at +-35, ridge 5,
>= 3 prior games per team). p_model = Phi(proj_margin / SD), SD = margin RMSE on the earlier half.
Totals are not modelled here (C431-A governs CFB totals).

Lines come from provider archives (CBBD / CFBD 'Draft Kings'/'DraftKings'). They carry no capture time:
timing = UNTIMED_ARCHIVE (provider's last pregame line; observation time unverified). Rows hold DK
prices -> *_LOCAL* only.
"""
import argparse
import json
import math
import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from research.line_replay import core as C

CBB_SD = 12.5
CFB = dict(window_days=365, half_life=120.0, cap=35.0, ridge=5.0, min_games=3)


def phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def _bucket(a):
    return "lt5" if a < 5 else "5_12" if a < 12 else "ge12"


def cbb_rows(recal_rows):
    out = []
    for r in recal_rows:
        if not r.get("ml") or r["dk_margin"] is None:
            continue
        if r["act_margin"] == 0:
            continue
        p_dk = C.novig2(r["ml"][0], r["ml"][1])
        fav = r["dk_margin"] > 0
        out.append({
            "sport": "CBB_ARCHIVE_ML", "market": "ML", "gid": str(r["id"]), "date": r["day"], "kickoff_utc": r["tip"],
            "capture_utc": None, "timing": "UNTIMED_ARCHIVE", "key": f"{r['id']}|ML", "line": r["dk_margin"],
            "p_dk": p_dk, "p_model": phi(r["proj_margin"] / CBB_SD), "y": 1.0 if r["act_margin"] > 0 else 0.0,
            "proj_margin": r["proj_margin"], "dk_margin": r["dk_margin"], "act_margin": r["act_margin"],
            "open_p_dk": None,
            "x": {"neutral": 1.0 * bool(r["neutral"]), "early": 1.0 / max(1, r["team_games_min"]),
                  "abs_dk": abs(r["dk_margin"]), "poss": r["proj_poss"]},
            "seg": {"venue": "neutral" if r["neutral"] else "home_court",
                    "home_role": ("home_fav" if fav else "home_dog") if not r["neutral"] else "neutral",
                    "line_size": _bucket(abs(r["dk_margin"])), "early_season": "lt6_games" if r["team_games_min"] < 6 else "ge6_games",
                    "model_vs_dk": "model_higher_home" if phi(r["proj_margin"] / CBB_SD) > p_dk else "model_lower_home"},
        })
    _terciles(out, "poss", "pace")
    return out


def _terciles(rows, xk, name):
    v = sorted(r["x"][xk] for r in rows)
    lo, hi = v[len(v) // 3], v[2 * len(v) // 3]
    for r in rows:
        r["seg"][name] = "slow" if r["x"][xk] < lo else "fast" if r["x"][xk] >= hi else "mid"


# ------------------------------------------------------------------ CBB timed DK captures (harvest)
CBB_SD_TOTAL = 17.0          # frozen card constant (models/cbb/cbb_pricing.py), not fitted
CBB_MARKETS = {"Spread": "Spread", "SPREAD": "Spread", "Total": "Total", "TOTAL": "Total", "Moneyline": "ML", "ML": "ML"}
_ALIAS = {"uconn": "connecticut", "ole miss": "mississippi", "unc": "north carolina", "usc": "southern california",
          "lsu": "louisiana state", "smu": "southern methodist", "tcu": "texas christian", "ucf": "central florida",
          "byu": "brigham young", "vcu": "virginia commonwealth", "unlv": "nevada las vegas", "utep": "texas el paso",
          "pitt": "pittsburgh", "umass": "massachusetts", "fiu": "florida international", "fau": "florida atlantic",
          "uic": "illinois chicago", "siue": "siu edwardsville", "app state": "appalachian state", "miami fl": "miami",
          "st johns": "st johns", "saint marys": "saint marys", "uab": "alabama birmingham", "utsa": "texas san antonio"}


def norm(name):
    n = name.lower().replace("&", " and ").replace("'", "").replace(".", "")
    n = re.sub(r"\(.*?\)", "", n)
    n = re.sub(r"[^a-z0-9 ]", " ", n)
    n = re.sub(r"\bst\b$", "state", n.strip())
    n = re.sub(r"\s+", " ", n).strip()
    n = re.sub(r"^saint ", "st ", n)
    return _ALIAS.get(n, n)


def cbb_timed_rows(harvest_path, cbbd_lines, recal_rows):
    """Timed DK FG Spread/Total/ML quotes matched to CBBD games (both normalised names, tip within 0-3 days
    after capture). Orientation per source file from the CBBD DK home-spread sign (data QA only).
    Projection = the replica row for that game; it must have been trained only on days before the capture."""
    games = []
    for g in cbbd_lines:
        games.append({"id": g["gameId"], "h": norm(g["homeTeam"]), "a": norm(g["awayTeam"]), "tip": g["startDate"],
                      "dk": next((l for l in g.get("lines") or [] if l.get("provider") == "Draft Kings"), None)})
    idx = defaultdict(list)
    for g in games:
        idx[frozenset((g["h"], g["a"]))].append(g)
    proj = {r["id"]: r for r in recal_rows}
    counts, raw = defaultdict(int), []
    for i, line in enumerate(open(harvest_path, encoding="utf8")):
        x = json.loads(line)
        if not (x["sport"] == "CBB" and not x["is_player_prop"] and x["period"] == "FG" and x["market"] in CBB_MARKETS
                and x["two_sided"] and x["pair_check"] == "OK" and x["book"] == "DK" and x["capture_utc"] and x["capture_utc_basis"] != "file_mtime"):
            continue
        aw, hm = [norm(t) for t in x["game"].split("@")]
        cap = _t(x["capture_utc"])
        hits = [g for g in idx.get(frozenset((aw, hm)), []) if timedelta(0) < _t(g["tip"]) - cap <= timedelta(days=3)]
        if len(hits) != 1:
            counts["NO_GAME" if not hits else "AMBIGUOUS_GAME"] += 1
            continue
        raw.append((x, hits[0], i))
    votes = defaultdict(lambda: [0, 0])
    for x, g, _ in raw:
        if CBB_MARKETS[x["market"]] == "Spread" and g["dk"] and g["dk"].get("spread") is not None and abs(g["dk"]["spread"]) >= 2.5:
            votes[x["source_file"]][0 if (float(x["line"]) > 0) == (g["dk"]["spread"] > 0) else 1] += 1
    side_a_home = {src for src, (same, opp) in votes.items() if same > opp}
    counts["orientation_files_side_a_home"] = len(side_a_home)
    counts["orientation_files_side_a_away"] = len(votes) - len(side_a_home)
    pre = []
    for x, g, i in raw:
        mk = CBB_MARKETS[x["market"]]
        if mk != "Total" and x["source_file"] not in votes:
            counts["NO_ORIENTATION_VOTE"] += 1
            continue
        home_a = x["source_file"] in side_a_home
        if mk == "Total":
            line, p_dk = float(x["line"]), C.novig2(x["price_a"], x["price_b"])
        else:
            line = (float(x["line"]) if home_a else -float(x["line"])) if mk == "Spread" else None
            p_dk = C.novig2(x["price_a"], x["price_b"]) if home_a else C.novig2(x["price_b"], x["price_a"])
        pre.append({"key": f"{g['id']}|{mk}", "gid": str(g["id"]), "date": g["tip"][:10],
                    "kickoff_utc": _t(g["tip"]).isoformat(), "capture_utc": _t(x["capture_utc"]).isoformat(),
                    "timing": "TIMED_PREGAME", "order": i, "p_dk": p_dk, "line": line, "market": mk,
                    "src": x["source_file"], "ts_basis": x["capture_utc_basis"], "_id": g["id"]})
    sel, c2 = C.pregame_last(pre)
    counts.update(c2)
    out = []
    for r in sel:
        p = proj.get(r.pop("_id"))
        if not p:
            counts["NOT_PROJECTED"] += 1
            continue
        if p["max_train_day"] >= r["capture_utc"][:10]:
            counts["PROJECTION_TRAINED_ON_OR_AFTER_CAPTURE_DAY_DROPPED"] += 1
            continue
        mk, L = r["market"], r["line"]
        if mk == "Spread" and p["dk_margin"] is not None and abs(L) >= 2.5 and abs(p["dk_margin"]) >= 2.5 \
                and (L < 0) != (p["dk_margin"] > 0):
            counts["ORIENTATION_QA_MISMATCH_DROPPED"] += 1     # side swap vs the CBBD archive line
            continue
        if mk == "ML" and p.get("ml") and abs(r["p_dk"] - C.novig2(p["ml"][0], p["ml"][1])) > 0.3:
            counts["ORIENTATION_QA_MISMATCH_DROPPED"] += 1
            continue
        if mk == "ML":
            v, pm = p["act_margin"], phi(p["proj_margin"] / CBB_SD)
        elif mk == "Spread":
            v, pm = p["act_margin"] + L, phi((p["proj_margin"] + L) / CBB_SD)
        else:
            v, pm = p["act_total"] - L, phi((p["proj_total"] - L) / CBB_SD_TOTAL)
        if v == 0:
            counts["PUSH_EXCLUDED"] += 1
            continue
        dkm = p["dk_margin"] if p["dk_margin"] is not None else (-L if mk == "Spread" else 0.0)
        r.update({"sport": "CBB", "p_model": pm, "y": 1.0 if v > 0 else 0.0, "proj_margin": p["proj_margin"],
                  "proj_total": p["proj_total"],
                  "x": {"neutral": 1.0 * bool(p["neutral"]), "early": 1.0 / max(1, p["team_games_min"]),
                        "abs_dk": abs(dkm), "poss": p["proj_poss"], "is_total": 1.0 * (mk == "Total")},
                  "seg": {"market": mk, "venue": "neutral" if p["neutral"] else "home_court",
                          "home_role": "total" if mk == "Total" else ("neutral" if p["neutral"] else ("home_fav" if dkm > 0 else "home_dog")),
                          "line_size": _bucket(abs(dkm)), "early_season": "lt6_games" if p["team_games_min"] < 6 else "ge6_games",
                          "model_vs_dk": "model_higher" if pm > r["p_dk"] else "model_lower"}})
        out.append(r)
    _terciles(out, "poss", "pace")
    return out, dict(counts)


# ------------------------------------------------------------------ CFB-R replica
def _dk(g):
    for l in g.get("lines") or []:
        if l.get("provider") in ("DraftKings", "Draft Kings"):
            return l
    return None


def cfb_games(games_files, lines_files):
    lines = {}
    for f in lines_files:
        for x in json.loads(Path(f).read_text()):
            lines[x["id"]] = x
    out = []
    for f in games_files:
        for g in json.loads(Path(f).read_text()):
            if not g.get("completed") or g.get("homePoints") is None or g.get("awayPoints") is None:
                continue
            out.append({"id": g["id"], "season": g["season"], "week": g["week"], "stype": g["seasonType"],
                        "ko": g["startDate"], "h": g["homeTeam"], "a": g["awayTeam"], "neutral": bool(g["neutralSite"]),
                        "conf": bool(g.get("conferenceGame")), "hcls": g.get("homeClassification"),
                        "acls": g.get("awayClassification"), "hp": g["homePoints"], "ap": g["awayPoints"],
                        "dk": _dk(lines.get(g["id"], {}))})
    return sorted(out, key=lambda g: (g["ko"], g["id"]))


def _t(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def fit_ratings(train, freeze):
    """Weighted ridge: margin_capped = hfa*(not neutral) + r_home - r_away."""
    teams = sorted({g["h"] for g in train} | {g["a"] for g in train})
    ix = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    X = np.zeros((len(train), n + 1)); y = np.zeros(len(train)); w = np.zeros(len(train))
    for k, g in enumerate(train):
        X[k, ix[g["h"]]] = 1; X[k, ix[g["a"]]] = -1; X[k, n] = 0 if g["neutral"] else 1
        y[k] = max(-CFB["cap"], min(CFB["cap"], g["hp"] - g["ap"]))
        w[k] = 0.5 ** ((freeze - _t(g["ko"])).total_seconds() / 86400 / CFB["half_life"])
    P = np.eye(n + 1) * CFB["ridge"]; P[n, n] = 0
    b = np.linalg.solve((X * w[:, None]).T @ X + P, (X * w[:, None]).T @ y)
    return ix, b


def cfb_project(games):
    """Point-in-time projections per (season, week, seasonType) freeze = first kickoff of that week."""
    weeks = defaultdict(list)
    for g in games:
        weeks[(g["season"], g["stype"], g["week"])].append(g)
    out = []
    for key, wk in sorted(weeks.items(), key=lambda kv: min(g["ko"] for g in kv[1])):
        freeze = min(_t(g["ko"]) for g in wk)
        lo = freeze - timedelta(days=CFB["window_days"])
        train = [g for g in games if lo <= _t(g["ko"]) < freeze]
        if len(train) < 200:
            continue
        cnt = defaultdict(int)
        last = {}
        for g in train:
            cnt[g["h"]] += 1; cnt[g["a"]] += 1
            last[g["h"]] = last[g["a"]] = None
        for g in sorted(train, key=lambda g: g["ko"]):
            last[g["h"]] = last[g["a"]] = _t(g["ko"])
        ix, b = fit_ratings(train, freeze)
        for g in wk:
            if min(cnt[g["h"]], cnt[g["a"]]) < CFB["min_games"]:
                continue
            m = b[ix[g["h"]]] - b[ix[g["a"]]] + (0 if g["neutral"] else b[-1])
            rest = lambda t: min(21.0, (_t(g["ko"]) - last[t]).total_seconds() / 86400) if last.get(t) else 14.0
            out.append((g, {"proj_margin": float(m), "freeze": freeze.isoformat(),
                            "max_train_ko": max(x["ko"] for x in train), "hfa": float(b[-1]),
                            "rest_diff": rest(g["h"]) - rest(g["a"]), "team_games_min": min(cnt[g["h"]], cnt[g["a"]])}))
    return out


def cfb_rows(projected, sd):
    out = []
    for g, p in projected:
        dk = g["dk"]
        if not dk or dk.get("homeMoneyline") is None or dk.get("awayMoneyline") is None or dk.get("spread") is None:
            continue
        if g["hp"] == g["ap"]:
            continue
        p_dk = C.novig2(dk["homeMoneyline"], dk["awayMoneyline"])
        dkm = -float(dk["spread"])
        pm = phi(p["proj_margin"] / sd)
        fbs = g["hcls"] == "fbs" and g["acls"] == "fbs"
        out.append({
            "sport": "CFB", "market": "ML", "gid": str(g["id"]), "date": g["ko"][:10], "kickoff_utc": g["ko"],
            "capture_utc": None, "timing": "UNTIMED_ARCHIVE", "key": f"{g['id']}|ML", "line": dkm,
            "p_dk": p_dk, "p_model": pm, "y": 1.0 if g["hp"] > g["ap"] else 0.0, "season": g["season"],
            "proj_margin": p["proj_margin"], "dk_margin": dkm, "act_margin": g["hp"] - g["ap"],
            "dk_open_margin": -float(dk["spreadOpen"]) if dk.get("spreadOpen") is not None else None,
            "freeze": p["freeze"], "max_train_ko": p["max_train_ko"], "open_p_dk": None,
            "x": {"neutral": 1.0 * g["neutral"], "conf": 1.0 * g["conf"], "abs_dk": abs(dkm),
                  "post": 1.0 * (g["stype"] == "postseason"), "rest_diff": p["rest_diff"],
                  "early": 1.0 / max(1, p["team_games_min"])},
            "seg": {"venue": "neutral" if g["neutral"] else "home",
                    "home_role": ("home_fav" if dkm > 0 else "home_dog") if not g["neutral"] else "neutral",
                    "line_size": "lt7" if abs(dkm) < 7 else "7_14" if abs(dkm) < 14 else "ge14",
                    "season_part": "post" if g["stype"] == "postseason" else ("wk1_4" if g["week"] <= 4 else "wk5_9" if g["week"] <= 9 else "wk10p"),
                    "conference": "conf" if g["conf"] else "nonconf", "fbs_vs_fbs": "yes" if fbs else "no",
                    "rest": "home_more" if p["rest_diff"] >= 3 else "away_more" if p["rest_diff"] <= -3 else "even",
                    "season": str(g["season"]),
                    "model_vs_dk": "model_higher_home" if pm > p_dk else "model_lower_home"},
        })
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cbb-rows"); ap.add_argument("--cbb-harvest"); ap.add_argument("--cbb-lines")
    ap.add_argument("--cfb-games", nargs="*", default=[])
    ap.add_argument("--cfb-lines", nargs="*", default=[]); ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if "_LOCAL" not in Path(a.out).name:
        sys.exit("--out must be a *_LOCAL* file (it holds prices)")
    res = {}
    if a.cbb_rows:
        recal = json.loads(Path(a.cbb_rows).read_text())
        res["CBB_ARCHIVE_ML"] = cbb_rows(recal)
        if a.cbb_harvest:
            res["CBB"], res["CBB_counts"] = cbb_timed_rows(a.cbb_harvest, json.loads(Path(a.cbb_lines).read_text()), recal)
    if a.cfb_games:
        proj = cfb_project(cfb_games(a.cfb_games, a.cfb_lines))
        tmp = cfb_rows(proj, 1.0)
        cut = C.chrono_cut(tmp)
        early = [r for r in tmp if r["date"] < cut]
        sd = float(np.sqrt(np.mean([(r["act_margin"] - r["proj_margin"]) ** 2 for r in early])))
        res["CFB"] = cfb_rows(proj, sd)
        res["CFB_meta"] = {"sd_margin_earlier_half": sd, "cut": cut, "replica": CFB}
    Path(a.out).write_text(json.dumps(res))
    print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in res.items()}, indent=1))


if __name__ == "__main__":
    main()
