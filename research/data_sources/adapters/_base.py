from __future__ import annotations
import os
from pathlib import Path
import pandas as pd

DATA_ROOT = Path(os.environ.get("DATA_SOURCES_ROOT", "/workspace/data_sources"))
RAW = DATA_ROOT / "raw"
REL = RAW / "gh_release"
CON = RAW / "gh_contents"
WEB = RAW / "web"


def utc(s, tz=None):
    """Parse to tz-aware UTC.  Naive values are localised to ``tz`` (required, never guessed)."""
    s = pd.to_datetime(s, errors="coerce", format="mixed") if not pd.api.types.is_datetime64_any_dtype(s) else s
    if getattr(s.dt, "tz", None) is None:
        if tz is None:
            raise ValueError("naive timestamps need an explicit source timezone")
        s = s.dt.tz_localize(tz, ambiguous="NaT", nonexistent="NaT")
    return s.dt.tz_convert("UTC")


def finish(df, source, sport, available_at=None, basis="none"):
    df = df.copy()
    if "source" in df:
        df = df.rename(columns={"source": "source_upstream"})
    df.insert(0, "source", source)
    df.insert(1, "sport", sport)
    df["available_at_utc"] = available_at if available_at is not None else pd.NaT
    df["asof_basis"] = basis
    return df.reset_index(drop=True)


def pregame_only(df, start_col, avail_col="available_at_utc"):
    """Keep rows knowable strictly before the scheduled start.  Returns (kept, n_dropped)."""
    m = df[avail_col].notna() & df[start_col].notna() & (df[avail_col] < df[start_col])
    return df[m].reset_index(drop=True), int((~m).sum())
