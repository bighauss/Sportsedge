"""Audit ESPN core odds archive (research only). Reports what is and is NOT verifiable.
Usage: python3 espn_odds_audit.py RAW_DIR GAMES_JSONL OUT_JSON"""
import json, glob, os, sys, collections
import numpy as np

def am(x):
    try: return float(str(x).replace('+', ''))
    except Exception: return None

def ip(a):
    return 100 / (a + 100) if a > 0 else -a / (-a + 100)

def audit(raw, games_path):
    games = {json.loads(l)["id"]: json.loads(l) for l in open(games_path)}
    R = collections.defaultdict(collections.Counter); num = collections.defaultdict(list)
    item_keys = collections.Counter(); has_ts = 0
    for gid, g in games.items():
        p = f"{raw}/odds/{gid}.json"
        s = g["season"]
        if not os.path.exists(p):
            R[s]["no_odds_file"] += 1; continue
        d = json.load(open(p)); items = d.get("items", [])
        if not items: R[s]["empty_items"] += 1
        pre = [it for it in items if it["provider"]["id"] in ("100", "58")]
        if not pre: R[s]["no_pregame_provider"] += 1
        for it in items:
            pid, name = it["provider"]["id"], it["provider"]["name"]
            R[s][f"provider {pid} {name}"] += 1
            item_keys.update(it.keys())
            if any(k in it for k in ("lastModified", "date", "timestamp", "updated")): has_ts += 1
            if pid not in ("100", "58"): continue
            tag = f"{pid}"
            h, a = it.get("homeTeamOdds", {}), it.get("awayTeamOdds", {})
            hc, ac, tc = h.get("close", {}), a.get("close", {}), it.get("close", {})
            if "close" not in h: R[s][f"{tag} close block missing"] += 1; continue
            sp = am(hc.get("pointSpread", {}).get("american")); tot = am(tc.get("total", {}).get("american"))
            mh, ma = am(hc.get("moneyLine", {}).get("american")), am(ac.get("moneyLine", {}).get("american"))
            sh, sa = am(hc.get("spread", {}).get("american")), am(ac.get("spread", {}).get("american"))
            ov, un = am(tc.get("over", {}).get("american")), am(tc.get("under", {}).get("american"))
            for k, v in (("spread", sp), ("total", tot), ("ml_home", mh), ("ml_away", ma), ("spread_price_home", sh), ("spread_price_away", sa), ("over_price", ov), ("under_price", un)):
                if v is None: R[s][f"{tag} close missing {k}"] += 1
            # current vs close identity (ESPN 'current' after the game == close => archive frozen at close)
            hcu = h.get("current", {})
            if hcu.get("pointSpread") == hc.get("pointSpread") and hcu.get("moneyLine") == hc.get("moneyLine"): R[s][f"{tag} current==close"] += 1
            else: R[s][f"{tag} current!=close"] += 1
            if mh is not None and ma is not None:
                over = ip(mh) + ip(ma); num[(s, tag, "ml_overround")].append(over)
                if sp is not None and sp != 0 and ((sp < 0) != (mh < ma)): R[s][f"{tag} spread/ML favourite CONFLICT"] += 1
                if max(abs(mh), abs(ma)) >= 5000: R[s][f"{tag} ML >= 5000 (extreme)"] += 1
            if sh is not None and sa is not None: num[(s, tag, "spread_overround")].append(ip(sh) + ip(sa))
            if ov is not None and un is not None: num[(s, tag, "total_overround")].append(ip(ov) + ip(un))
            ho = h.get("open", {}); osp = am(ho.get("pointSpread", {}).get("american")); otot = am(it.get("open", {}).get("total", {}).get("american"))
            am_ = g["hs"] - g["as_"]; at = g["hs"] + g["as_"]
            if sp is not None and osp is not None:
                num[(s, tag, "open_spread_abs_err")].append(abs(-osp - am_)); num[(s, tag, "close_spread_abs_err")].append(abs(-sp - am_))
                num[(s, tag, "abs_line_move")].append(abs(sp - osp))
                if abs(sp - osp) >= 10: R[s][f"{tag} |close-open spread|>=10 (suspicious)"] += 1
            if tot is not None and otot is not None:
                num[(s, tag, "open_total_abs_err")].append(abs(otot - at)); num[(s, tag, "close_total_abs_err")].append(abs(tot - at))
            if "spreadWinner" in it or "moneylineWinner" in it: R[s][f"{tag} carries post-game settlement fields"] += 1
    stats = {f"{k[0]} {k[1]} {k[2]}": dict(n=len(v), mean=float(np.mean(v)), p01=float(np.percentile(v, 1)), p99=float(np.percentile(v, 99))) for k, v in num.items()}
    games_by_season = collections.Counter(g["season"] for g in games.values())
    return dict(games_by_season=games_by_season, counts={s: dict(c) for s, c in R.items()}, stats=stats,
                items_with_any_timestamp_field=has_ts, item_keys=dict(item_keys))

if __name__ == "__main__":
    r = audit(sys.argv[1], sys.argv[2]); json.dump(r, open(sys.argv[3], "w"), indent=1, default=str)
    print(json.dumps(r, indent=1, default=str))
