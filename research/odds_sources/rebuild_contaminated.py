"""Rebuild the normalized parquets touched by GROK-PROJ-D7/D8/D11/D12 into a NEW data root and audit them.

    python -m research.odds_sources.rebuild_contaminated --old /workspace/odds_registry/odds_data \
        --new /workspace/odds_registry/odds_data_rebuild_20261203

The old root is only read. Raw inputs are symlinked from the old root; nothing raw or normalized is committed.
Checks per file (old vs new): rows; CBB rows whose commence is inside the spent holdout by US/Eastern date;
PropLine rows whose sport disagrees with the source file; rows marked pregame-verified whose timestamp is not
strictly before commence (parsed datetimes); rows whose game_date != Eastern date of commence.
PAPER / 0u / NON_COUNTED.
"""
from __future__ import annotations
import argparse, json, os
from pathlib import Path

AFFECTED = ["propline_props_kaggle", "theoddsgap_sample_week", "oddsapiio_closing_sample", "sbr_via_beckettrj",
            "espn_core_odds_cbb", "espn_core_odds_nba", "espn_core_odds_nhl", "espn_core_odds_nfl",
            "espn_core_odds_mlb", "espn_core_odds_cfb"]
HOLDOUT = ("2026-11-10", "2026-12-01")
PREGAME_TRUST = ("verified_pregame_timestamp", "snapshot_pre_commence")


def audit(path):
    import pandas as pd
    d = pd.read_parquet(path)
    out = {"rows": int(len(d))}
    if not len(d):
        return out
    c = pd.to_datetime(d["commence_utc"], utc=True, errors="coerce", format="mixed")
    et = c.dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
    cbb = d["sport"] == "CBB"
    hold = cbb & et.between(*HOLDOUT)
    out["cbb_rows_in_spent_holdout_by_ET"] = int(hold.sum())
    out["cbb_events_in_spent_holdout_by_ET"] = int(d.loc[hold, "source_event_id"].astype(str).str.split(":").str[0].nunique())
    has_c = c.notna()
    out["game_date_not_ET_commence_date"] = int((has_c & (d["game_date"].astype(str) != et)).sum())
    ts = pd.to_datetime(d["timestamp_utc"], utc=True, errors="coerce", format="mixed")
    trusted = d["close_trust"].isin(PREGAME_TRUST)
    out["pregame_trusted_but_not_before_commence"] = int((trusted & has_c & ~(ts < c)).sum())
    if "source_file" in d and d["source_file"].astype(str).str.contains("graded_props").any():
        sf = d["source_file"].astype(str).str.lower()
        exp = sf.str.extract(r"^(mlb|nfl|nba|nhl)")[0].str.upper()
        out["propline_sport_mislabelled"] = int((exp.notna() & (exp != d["sport"].astype(str).str.upper())).sum())
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--old", required=True); ap.add_argument("--new", required=True)
    ap.add_argument("--only", nargs="*", default=AFFECTED)
    a = ap.parse_args(argv)
    old, new = Path(a.old), Path(a.new)
    if old.resolve() == new.resolve():
        raise SystemExit("REFUSE: new root must differ from old root")
    new.mkdir(parents=True, exist_ok=True)
    for sub in ("raw", "fixtures"):
        if (old / sub).exists() and not (new / sub).exists():
            os.symlink((old / sub).resolve(), new / sub)
    os.environ["ODDS_DATA_ROOT"] = str(new)
    import importlib
    from . import build
    from .adapters import _base
    importlib.reload(_base); importlib.reload(build)
    if build.DATA_ROOT.resolve() != new.resolve():
        raise SystemExit("REFUSE: build would not write to the new root")
    build.main(only=set(a.only))
    report = {}
    for name in a.only:
        o, n = old / "normalized" / f"{name}.parquet", new / "normalized" / f"{name}.parquet"
        report[name] = {"old": audit(o) if o.exists() else None, "new": audit(n) if n.exists() else None}
    (new / "normalized" / "rebuild_audit.json").write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
