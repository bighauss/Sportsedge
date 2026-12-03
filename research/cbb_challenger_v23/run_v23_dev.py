"""Dev-only evaluation of the market-residual challenger. Uses v2.2 frozen predictions; 2026-27 is NOT used."""
import sys, os, json, collections
from datetime import date
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
import market_residual as mr
sys.path.insert(0, os.path.join(H, "..", "cbb_challenger_v22"))
import evaluate_v22 as e22, challenger_v22 as v
import challenger_v2 as c2

data = sys.argv[1]; outp = sys.argv[2]
rows = [r for r in c2.load(data) if r["season"] in (2025, 2026)]
tab = e22.build_table(rows, v.Cfg22(), {2025: date(2024, 12, 15), 2026: date(2025, 11, 17)})
res = {}
# pre-registered: lam_team in {50, 200}; variants; ATS threshold 1.5 pts, total threshold 2.0 pts (fixed a priori)
for kind, thr in (("margin", 1.5), ("total", 2.0)):
    R = mr.market_rows(tab, kind)
    for name, kw in (("intercepts_only", dict(use_model=False, use_team=False)), ("model_disagreement", dict(use_model=True, use_team=False)),
                     ("team_offsets_lam50", dict(use_model=False, use_team=True, lam_team=50)), ("team_offsets_lam200", dict(use_model=False, use_team=True, lam_team=200)),
                     ("full_lam200", dict(use_model=True, use_team=True, lam_team=200))):
        lam = kw.pop("lam_team", 200)
        out = mr.walk(R, kind, lam, date(2025, 1, 1), **kw)
        segs = {"2024-25_Jan1+_ESPNBET": [o for o in out if o["g"]["season"] == 2025],
                "2025-26_Dec15+_DK": [o for o in out if o["g"]["season"] == 2026 and o["g"]["d"] >= date(2025, 12, 15) and o["book"] == "DraftKings"],
                "2025-26_early_DK": [o for o in out if o["g"]["season"] == 2026 and o["g"]["d"] < date(2025, 12, 15) and o["book"] == "DraftKings"]}
        res[f"{kind}/{name}"] = {k: mr.score(s, thr) for k, s in segs.items()}
        print(kind, name, {k: (s.get("n"), round(s["market_mae"], 3), round(s["challenger_mae"], 3), s["paper_bets"], None if s["paper_roi"] is None else round(s["paper_roi"], 3)) for k, s in res[f"{kind}/{name}"].items() if s})
json.dump(res, open(outp, "w"), indent=1)
