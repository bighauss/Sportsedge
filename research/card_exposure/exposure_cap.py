"""Per-game exposure cap for the RANKED section of delivered cards. PAPER / 0u / NON_COUNTED.

Owner-approved rule (#57 c7438799503); this file is the spec's reference implementation and the evidence
re-cut. It binds no delivered card until Rocky verifies the spec (research/card_exposure/SPEC.md).

  * Correlated = rows on the same game (every family and period: FG/1H spread, ML, total, team totals),
    because every such row on a card is priced off the same game projection.
  * In each game keep the `cap` best card-ranked rows in RANKED. The rest become UNRANKED_EXPOSURE_CAP:
    they stay in the full priced record, are graded and CLV-tracked, and are listed below the ranked
    section. Nothing is dropped: every input row appears in the output exactly once.
  * The cap changes only which rows are ranked; it never changes a probability, price or row order inside RANKED.
"""
import argparse, json, re, sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
from sportsedge_v5 import payout  # noqa: E402 (frozen, read-only)

DEMOTED = "UNRANKED_EXPOSURE_CAP"
# Same NBA screen as research/edge/segment_hunt_cbb_pool.py (unmerged branch); NBA is out of scope.
NBA = re.compile(r"\b(?:Bucks|Bulls|Lakers|Celtics|Knicks|Nets|Heat|Warriors|Suns|Nuggets|Clippers|Mavericks|Rockets|"
                 r"Spurs|Thunder|Jazz|Kings|Pelicans|Grizzlies|Timberwolves|Trail Blazers|Hawks|Hornets|Magic|"
                 r"Wizards|Pistons|Cavaliers|Pacers|Raptors|76ers)\b")


def apply_cap(rows, cap, rank_key="rank"):
    """Return rows (same objects' data, new dicts) each tagged section RANKED or UNRANKED_EXPOSURE_CAP.

    `rank_key`: smaller = better. Ties break on input order. cap=None = uncapped."""
    by_game = defaultdict(list)
    for i, r in enumerate(rows):
        by_game[r["game"]].append((r[rank_key], i))
    keep = set()
    for lst in by_game.values():
        keep.update(i for _, i in sorted(lst)[: (len(lst) if cap is None else cap)])
    out = [dict(r, cap_section="RANKED" if i in keep else DEMOTED) for i, r in enumerate(rows)]
    ranked = sorted((r for r in out if r["cap_section"] == "RANKED"), key=lambda r: r[rank_key])
    demoted = sorted((r for r in out if r["cap_section"] == DEMOTED), key=lambda r: r[rank_key])
    assert len(ranked) + len(demoted) == len(rows)
    return ranked, demoted


def record(rows):
    w = sum(r["units"] > 0 for r in rows); l = sum(r["units"] < 0 for r in rows)
    u = round(sum(r["units"] for r in rows), 2)
    by = defaultdict(float)
    for r in rows:
        by[r["game"]] += r["units"]
    worst = min(by.items(), key=lambda kv: kv[1]) if by else (None, 0.0)
    return dict(n=len(rows), record=f"{w}-{l}-{len(rows) - w - l}", units=u,
                roi=round(u / len(rows), 4) if rows else None, games=len(by),
                worst_game=worst[0], worst_game_units=round(worst[1], 2))


def recut(rows, caps=(None, 2, 3, 4), rank_key="rank"):
    out = {}
    for c in caps:
        ranked, demoted = apply_cap(rows, c, rank_key)
        out["uncapped" if c is None else f"cap_{c}"] = dict(ranked=record(ranked), unranked_exposure_cap=record(demoted),
                                                           full_record=record(ranked + demoted))
    return out


def pool_proxy(path, caps=(None, 2, 3, 4)):
    """Rocky's graded pool: per card (date, source), rank proxy = model EV at the graded price (higher = better).
    A PROXY: original card ranks are not in the pool. NBA rows and model-doubted rows are excluded."""
    import pandas as pd
    d = pd.read_csv(path)
    d = d[~d.game.str.contains(NBA) & d.bucket.isin(["card", "ranked"])]
    totals = {k: [] for k in ["uncapped"] + [f"cap_{c}" for c in caps if c]}
    for (_, _), g in d.groupby(["date", "source"]):
        rows = [dict(game=f"{r.date}|{r.game}", units=float(r.units),
                     neg_ev=-(r.model_p * payout(r.price) - (1 - r.model_p))) for r in g.itertuples()]
        for c in caps:
            ranked, _ = apply_cap(rows, c, "neg_ev")
            totals["uncapped" if c is None else f"cap_{c}"] += ranked
    return {k: record(v) for k, v in totals.items()}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--card", required=True, help="JSON list of graded ranked card rows (rank, game, units)")
    ap.add_argument("--pool", help="optional graded_pool.csv for the EV-rank proxy check")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rows = [r for r in json.loads(Path(a.card).read_text()) if r["section"] == "ranked"]
    res = dict(status="RESEARCH_ONLY_PAPER_0U_NON_COUNTED", card=Path(a.card).name, card_recut=recut(rows))
    if a.pool:
        import hashlib
        res["pool_proxy"] = dict(pool_sha256=hashlib.sha256(Path(a.pool).read_bytes()).hexdigest(), rank="model EV proxy",
                                 result=pool_proxy(a.pool))
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))
