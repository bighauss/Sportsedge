"""Build registry.json + REGISTRY.md from registry_sources.py (hand-recorded
access/licence facts) and MEASURED numbers (build_summary.json,
coverage_all.csv, crosscheck_all.csv, raw file row counts)."""
from __future__ import annotations
import json
from pathlib import Path
import pandas as pd
from .adapters._base import DATA_ROOT, RAW
from .registry_sources import S, TESTED

HERE = Path(__file__).parent
N = DATA_ROOT / "normalized"


def rawcount(rel):
    p = RAW / rel
    if p.is_dir():
        fs = [f for f in p.rglob("*") if f.is_file() and f.suffix in (".csv", ".json")]
    elif p.exists():
        fs = [p]
    else:
        return None
    out = {}
    for f in fs:
        if f.suffix == ".json":
            try:
                d = json.load(open(f))
                out[str(f.relative_to(RAW))] = len(d) if isinstance(d, list) else None
            except Exception:
                out[str(f.relative_to(RAW))] = None
        else:
            with open(f, "rb") as h:
                out[str(f.relative_to(RAW))] = max(sum(1 for _ in h) - 1, 0)   # data lines (minus header; quoted newlines not handled)
    return out


def main():
    summ = json.load(open(N / "build_summary.json"))
    cov = pd.read_csv(N / "coverage_all.csv")
    xc = pd.read_csv(N / "crosscheck_all.csv") if (N / "crosscheck_all.csv").exists() else pd.DataFrame()
    reg = []
    for s in S:
        e = dict(s)
        keys = [k for k in summ if k == s.get("build_key")]
        if s["id"] == "espn_core_odds":
            keys = [k for k in summ if k.startswith("espn_core_odds")]
        if keys:
            e["normalized_rows"] = {k: summ[k]["rows"] for k in keys}
            e["rejected"] = {k: summ[k]["rejected"] for k in keys}
            srcs = cov[cov.source.str.startswith(tuple(k.replace("_cbb", "") for k in keys))] if s["id"] != "espn_core_odds" else cov[cov.source.str.startswith("espn_core_odds")]
            if s["id"] == "archangel0x01_kaggle":
                srcs = cov[cov.source.isin(["archangel0x01_kaggle_nfl", "archangel0x01_kaggle_mlb"])]
            elif s["id"] == "archangel0x01_cbb":
                srcs = cov[cov.source == "archangel0x01_kaggle_cbb"]
            elif s["id"] == "archangel0x01_line_history":
                srcs = cov[cov.source.str.endswith("_line_history")]
            fg = srcs[srcs.market.isin(["spread", "total", "moneyline", "player_prop"])]
            e["coverage"] = (fg.groupby(["sport", "season", "sportsbook", "market", "period", "timestamp_kind", "close_trust"])
                             .agg(games=("games", "max"), games_priced=("games_priced", "max"), games_timestamped=("games_timestamped", "max"),
                                  games_team_mapped=("games_team_mapped", "max"), first_date=("first_date", "min"), last_date=("last_date", "max"))
                             .reset_index().to_dict("records"))
            e["sportsbooks"] = sorted(srcs.sportsbook.unique().tolist())
        if s.get("raw_files"):
            e["raw_row_counts"] = {k: v for rf in s["raw_files"] for k, v in (rawcount(rf) or {rf: "absent"}).items()}
        if len(xc):
            sub = xc[xc.cand_source.isin(keys + ([s.get("build_key")] if s.get("build_key") else []))]
            if s["id"] == "espn_core_odds":
                sub = xc.iloc[0:0]
            e["espn_crosscheck"] = sub.drop(columns=["cand_source"]).to_dict("records")
        reg.append(e)
    meta = {"generated_from": "research/odds_sources/make_registry.py", "tested_date_america_chicago": TESTED,
            "close_trust_classes": {
                "verified_pregame_timestamp": "price carries its own quote timestamp and it is before the commence time",
                "snapshot_pre_commence": "timestamped snapshot taken before commence; NOT necessarily the final pre-game price",
                "asserted_close_untimed": "publisher calls it 'close' but there is no timestamp to verify",
                "archived_final_untimed": "last value shown on an archive page; could be post-close / stale",
                "opening": "publisher's opening line (untimed)", "unknown": "cannot classify"},
            "holdout_excluded": ["CBB 2026-11-10..2026-12-01 (ESPN loader drops these dates)"],
            "sources": reg}
    (HERE / "registry.json").write_text(json.dumps(meta, separators=(",", ":"), default=str))
    # derived counts / agreement stats only (no raw odds) - safe to commit
    import shutil
    (HERE / "reports").mkdir(exist_ok=True)
    for f in ("coverage_all.csv", "crosscheck_all.csv", "build_summary.json"):
        if (N / f).exists():
            shutil.copy(N / f, HERE / "reports" / f)
    md(meta, xc, cov)
    print("registry entries:", len(reg))


def _mdt(df):
    """DataFrame -> markdown table (no tabulate dependency)."""
    cols = list(df.columns)
    f = lambda v: "" if pd.isna(v) else (f"{v:g}" if isinstance(v, float) else str(v)).replace("|", "/")
    return "\n".join(["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)] +
                     ["| " + " | ".join(f(v) for v in r) + " |" for r in df.itertuples(index=False)])


def md(meta, xc, cov):
    L = ["# Historical odds source registry", "",
         f"Tested {meta['tested_date_america_chicago']} (America/Chicago). Generated by `make_registry.py`; machine-readable copy: `registry.json`.",
         "Numbers below are measured from the normalized build (`build.py`) - nothing is estimated.", "",
         "## Close-trust classes", ""]
    L += [f"- **{k}**: {v}" for k, v in meta["close_trust_classes"].items()]
    L += ["", "## Sources", "", "| id | access result | licence | auth | sports | close trust | dev verdict | eval verdict |", "|---|---|---|---|---|---|---|---|"]
    for s in meta["sources"]:
        L.append("| {id} | {r} | {l} | {a} | {sp} | {ct} | {vd} | {ve} |".format(
            id=s["id"], r=s["tested_result"].replace("|", "/"), l=s["license"].replace("|", "/"), a=s["auth"], sp=", ".join(s["sports"]),
            ct=s["close_trust"], vd=s["verdict_dev"], ve=s["verdict_eval"]))
    L += ["", "## DraftKings full-game coverage (games per season, spread|total|moneyline max)", ""]
    dk = cov[(cov.sportsbook == "draftkings") & (cov.period == "fg") & cov.market.isin(["spread", "total", "moneyline"])]
    t = dk.groupby(["sport", "source", "season", "timestamp_kind", "close_trust"]).agg(
        games=("games", "max"), priced=("games_priced", "max"), timestamped=("games_timestamped", "max"),
        first=("first_date", "min"), last=("last_date", "max")).reset_index()
    L.append(_mdt(t))
    L += ["", "## DraftKings first-half / props coverage", ""]
    dk2 = cov[(cov.sportsbook == "draftkings") & ((cov.period != "fg") | (cov.market == "player_prop"))]
    if len(dk2):
        L.append(_mdt(dk2.groupby(["sport", "source", "season", "market", "period", "timestamp_kind"]).agg(
            games=("games", "max"), priced=("games_priced", "max")).reset_index()))
    L += ["", "## Non-DK named books and consensus (games per sport, any season)", ""]
    o = cov[(cov.sportsbook != "draftkings") & (cov.period == "fg")]
    L.append(_mdt(o.groupby(["sport", "source", "sportsbook"]).agg(games=("games", "max"), first=("first_date", "min"), last=("last_date", "max"))
             .reset_index().sort_values(["sport", "games"], ascending=[True, False])))
    if len(xc):
        L += ["", "## ESPN cross-check (reference = ESPN core odds; not ground truth)", ""]
        cols = [c for c in ["check", "market", "matched_games", "swapped_orientation", "line_exact", "line_within_0_5", "line_mad", "line_max_abs_diff",
                            "prices_compared", "price_exact", "implied_prob_within_1pt", "cand_lead_min_median", "line_exact_if_lead_le_15min",
                            "n_lead_le_15min", "line_exact_if_lead_gt_15min", "n_lead_gt_15min", "ref_dates"] if c in xc]
        L.append(_mdt(xc[cols]))
    L += ["", "## Blockers", ""]
    L += [f"- **{s['id']}**: {s['blocker']}" for s in meta["sources"] if s.get("blocker")]
    L += ["", "## Defects found", ""]
    for s in meta["sources"]:
        for d in s.get("defects", []):
            L.append(f"- {s['id']}: {d}")
    (HERE / "REGISTRY.md").write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
