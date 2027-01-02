"""Chronological data loader for CBB v2 (schedules, team boxes, player boxes, odds, prior-season Torvik)."""
from __future__ import annotations

import ast
import gzip
import json
import os
import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd

BT_DATA_DIR = Path("/workspace/cbb_bt_data")
CACHE_DIR = Path("/workspace/cbb-pro-model-cache")
TORVIK_DIR = CACHE_DIR / "torvik"

# Approximate US state centroids (lat, lon) for zero-cost travel distance calculation
STATE_CENTROIDS: Dict[str, Tuple[float, float]] = {
    "AL": (32.8, -86.8), "AK": (64.2, -152.5), "AZ": (34.0, -111.1), "AR": (34.8, -92.2),
    "CA": (36.8, -119.4), "CO": (39.5, -105.8), "CT": (41.6, -72.7), "DE": (39.0, -75.5),
    "DC": (38.9, -77.0), "FL": (27.8, -81.8), "GA": (32.7, -83.4), "HI": (21.3, -157.8),
    "ID": (44.1, -114.7), "IL": (40.6, -89.4), "IN": (40.3, -86.1), "IA": (41.9, -93.1),
    "KS": (38.5, -98.8), "KY": (37.8, -84.3), "LA": (30.9, -91.9), "ME": (45.3, -69.4),
    "MD": (39.0, -76.6), "MA": (42.4, -71.4), "MI": (44.3, -85.6), "MN": (46.7, -94.7),
    "MS": (32.4, -89.4), "MO": (38.6, -92.6), "MT": (46.9, -110.4), "NE": (41.5, -99.9),
    "NV": (38.8, -116.4), "NH": (43.2, -71.6), "NJ": (40.1, -74.4), "NM": (34.5, -105.9),
    "NY": (43.0, -75.0), "NC": (35.8, -79.0), "ND": (47.5, -100.5), "OH": (40.4, -82.9),
    "OK": (35.0, -97.1), "OR": (43.8, -120.6), "PA": (41.2, -77.2), "RI": (41.6, -71.5),
    "SC": (33.8, -81.2), "SD": (43.9, -99.9), "TN": (35.5, -86.6), "TX": (31.9, -99.9),
    "UT": (39.3, -111.1), "VT": (44.6, -72.6), "VA": (37.4, -78.7), "WA": (47.8, -120.7),
    "WV": (38.6, -80.5), "WI": (43.8, -89.5), "WY": (43.1, -107.6),
}

# Approximate timezone offset (hours from ET) by state
STATE_TZ: Dict[str, int] = {
    "ME": 0, "NH": 0, "VT": 0, "MA": 0, "RI": 0, "CT": 0, "NY": 0, "NJ": 0, "PA": 0,
    "DE": 0, "MD": 0, "DC": 0, "VA": 0, "WV": 0, "NC": 0, "SC": 0, "GA": 0, "FL": 0,
    "OH": 0, "MI": 0, "IN": 0, "KY": 0,
    "TN": -1, "AL": -1, "MS": -1, "LA": -1, "AR": -1, "MO": -1, "IL": -1, "WI": -1,
    "MN": -1, "IA": -1, "ND": -1, "SD": -1, "NE": -1, "KS": -1, "OK": -1, "TX": -1,
    "MT": -2, "WY": -2, "CO": -2, "NM": -2, "ID": -2, "UT": -2, "AZ": -2,
    "WA": -3, "OR": -3, "CA": -3, "NV": -3, "AK": -4, "HI": -5,
}

# High-altitude D1 venues (elevation >= ~4,500 ft)
ALTITUDE_TEAM_PATTERNS = (
    "air force", "wyoming", "byu", "brigham young", "utah", "colorado",
    "new mexico", "denver", "weber state", "northern arizona", "utep",
    "montana state", "idaho state", "nevada", "northern colorado",
)


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 3958.8
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp = np.radians(lat2 - lat1)
    dl = np.radians(lon2 - lon1)
    a = np.sin(dp / 2.0) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2.0) ** 2
    return float(2.0 * r * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0))))


def parse_linescore_halves(raw) -> Tuple[float, float, int]:
    """Parse hoopR linescore string into (h1_pts, h2_pts, n_ot). Returns (nan, nan, 0) if missing."""
    if raw is None or (isinstance(raw, float) and np.isnan(raw)):
        return np.nan, np.nan, 0
    s = str(raw).strip()
    if not s or s == "nan" or s == "None":
        return np.nan, np.nan, 0
    # hoopR stores numpy-printed list of dicts separated by newlines/spaces
    vals = re.findall(r"'period':\s*([0-9.]+).*?'value':\s*([0-9.]+)", s)
    if not vals:
        vals = re.findall(r"'value':\s*([0-9.]+).*?'period':\s*([0-9.]+)", s)
        vals = [(p, v) for v, p in vals]
    if not vals:
        return np.nan, np.nan, 0
    by_p: Dict[int, float] = {}
    for p_str, v_str in vals:
        try:
            by_p[int(float(p_str))] = float(v_str)
        except ValueError:
            continue
    if 1 not in by_p or 2 not in by_p:
        return np.nan, np.nan, 0
    n_ot = sum(1 for p in by_p if p >= 3)
    return by_p[1], by_p[2], n_ot


def norm_team_name(name: str) -> str:
    s = str(name or "").lower().strip()
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = re.sub(r"st", "state", s)
    s = re.sub(r"s+", " ", s).strip()
    return s


def american_to_implied(odds: float) -> float:
    if not np.isfinite(odds) or abs(odds) < 100:
        return np.nan
    return (-odds / (-odds + 100.0)) if odds < 0 else (100.0 / (odds + 100.0))


def load_espn_odds(path: Path = BT_DATA_DIR / "espn_odds_all.jsonl.gz") -> pd.DataFrame:
    """Load historical ESPN closing lines from disk (no network/API calls)."""
    if not path.exists():
        return pd.DataFrame(columns=[
            "game_id", "market_spread_home", "market_total",
            "market_ml_home", "market_ml_away", "market_home_win_prob",
            "odds_provider",
        ])
    # Preferred provider priority for consistency
    pref = {"consensus": 0, "draftkings": 1, "espn bet": 2, "caesar's": 3, "caesars": 3, "william hill": 4}
    rows = []
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            d = json.loads(line)
            items = d.get("items") or []
            if not items:
                continue
            # Pick best provider that has spread or total
            best = None
            best_rank = 999
            for it in items:
                sp = it.get("current_spread_home")
                tot = it.get("current_total")
                if sp is None and tot is None:
                    continue
                prov = str(it.get("provider") or "").lower()
                rank = 50
                for k, r in pref.items():
                    if k in prov:
                        rank = r
                        break
                # Slight bonus if both spread and total present
                if sp is None or tot is None:
                    rank += 20
                if rank < best_rank:
                    best_rank = rank
                    best = it
            if best is None:
                continue
            ml_h = best.get("current_ml_home")
            ml_a = best.get("current_ml_away")
            p_h = american_to_implied(float(ml_h)) if ml_h is not None else np.nan
            p_a = american_to_implied(float(ml_a)) if ml_a is not None else np.nan
            nv_h = p_h / (p_h + p_a) if (np.isfinite(p_h) and np.isfinite(p_a) and (p_h + p_a) > 0) else np.nan
            rows.append({
                "game_id": int(d["game_id"]),
                "market_spread_home": float(best["current_spread_home"]) if best.get("current_spread_home") is not None else np.nan,
                "market_total": float(best["current_total"]) if best.get("current_total") is not None else np.nan,
                "market_ml_home": float(ml_h) if ml_h is not None else np.nan,
                "market_ml_away": float(ml_a) if ml_a is not None else np.nan,
                "market_home_win_prob": nv_h,
                "odds_provider": str(best.get("provider") or ""),
            })
    df = pd.DataFrame(rows)
    if len(df):
        df = df.drop_duplicates(subset=["game_id"], keep="first")
    return df


def load_prior_torvik(seasons: Iterable[int]) -> Dict[Tuple[int, str], Dict[str, float]]:
    """Load prior-season (t-1) Torvik team_results.csv as strictly point-in-time preseason priors for season t.

    Keyed by (target_season, normalized_team_name). Never loads season t's own CSV for season t!
    """
    out: Dict[Tuple[int, str], Dict[str, float]] = {}
    for target_season in seasons:
        prior_yr = target_season - 1
        p = TORVIK_DIR / f"{prior_yr}_team_results.csv"
        if not p.exists():
            continue
        df = pd.read_csv(p)
        cols_low = {c.lower().strip(): c for c in df.columns}
        team_col = cols_low.get("team")
        if not team_col:
            continue
        for _, r in df.iterrows():
            nm = norm_team_name(r[team_col])
            if not nm:
                continue
            adjoe = float(r[cols_low["adjoe"]]) if "adjoe" in cols_low and pd.notna(r[cols_low["adjoe"]]) else np.nan
            adjde = float(r[cols_low["adjde"]]) if "adjde" in cols_low and pd.notna(r[cols_low["adjde"]]) else np.nan
            barthag = float(r[cols_low["barthag"]]) if "barthag" in cols_low and pd.notna(r[cols_low["barthag"]]) else np.nan
            adjt = float(r[cols_low["adjt"]]) if "adjt" in cols_low and pd.notna(r[cols_low["adjt"]]) else np.nan
            sos = float(r[cols_low["sos"]]) if "sos" in cols_low and pd.notna(r[cols_low["sos"]]) else np.nan
            out[(target_season, nm)] = {
                "pre_adjoe": adjoe,
                "pre_adjde": adjde,
                "pre_adjem": adjoe - adjde if (np.isfinite(adjoe) and np.isfinite(adjde)) else np.nan,
                "pre_barthag": barthag,
                "pre_adjt": adjt,
                "pre_sos": sos,
            }
    return out


def validate_external_ratings_no_leakage(ext_df: pd.DataFrame, games_df: pd.DataFrame) -> pd.DataFrame:
    """Hard leakage guard: raises ValueError if any external rating has as_of_utc >= tipoff_utc."""
    if ext_df is None or len(ext_df) == 0:
        return pd.DataFrame()
    if "as_of_utc" not in ext_df.columns or "game_id" not in ext_df.columns:
        raise ValueError("External ratings must include 'game_id' and 'as_of_utc'")
    m = ext_df.merge(games_df[["game_id", "tipoff_utc"]], on="game_id", how="inner")
    as_of = pd.to_datetime(m["as_of_utc"], utc=True)
    tip = pd.to_datetime(m["tipoff_utc"], utc=True)
    leaks = m[as_of >= tip]
    if len(leaks) > 0:
        raise ValueError(
            f"EXTERNAL_RATINGS_LEAKAGE: {len(leaks)} rows have as_of_utc >= tipoff_utc "
            f"(first game_id={leaks.iloc[0]['game_id']})"
        )
    return m


def _sched_path(season: int) -> Path:
    p1 = BT_DATA_DIR / f"mbb_schedule_{season}.parquet"
    if p1.exists():
        return p1
    p2 = CACHE_DIR / f"mbb_schedule_{season}.parquet"
    if p2.exists():
        return p2
    raise FileNotFoundError(f"Missing mbb_schedule_{season}.parquet")


def _box_path(season: int) -> Path:
    p1 = BT_DATA_DIR / f"team_box_{season}.parquet"
    if p1.exists():
        return p1
    p2 = CACHE_DIR / f"team_box_{season}.parquet"
    if p2.exists():
        return p2
    raise FileNotFoundError(f"Missing team_box_{season}.parquet")



D1_MIN_PRIOR_SEASON_GAMES = 12


def assign_d1_membership_asof(df: pd.DataFrame, min_games: int = D1_MIN_PRIOR_SEASON_GAMES) -> pd.DataFrame:
    """Point-in-time D1 membership (correction to 3592a176 whole-season count).

    A team is D1 for season s only if it completed >= min_games games in season s-1.
    Season s-1 ends before season s tips off, so membership for any game is fixed
    before that game and appending later games (in season s) can never change an
    earlier game's flag. Teams with no loaded prior season fail closed (not D1);
    basis is recorded per game in d1_membership_basis.
    """
    out = df.copy()
    counts = pd.concat([
        out[["season", "home_id"]].rename(columns={"home_id": "tid"}),
        out[["season", "away_id"]].rename(columns={"away_id": "tid"}),
    ]).groupby(["season", "tid"]).size()
    loaded = set(int(s) for s in out["season"].unique())
    qualified = set((int(s) + 1, int(t)) for (s, t), n in counts.items() if n >= min_games)
    out["home_is_d1"] = [(int(s), int(t)) in qualified for s, t in zip(out["season"], out["home_id"])]
    out["away_is_d1"] = [(int(s), int(t)) in qualified for s, t in zip(out["season"], out["away_id"])]
    out["is_d1_game"] = out["home_is_d1"] & out["away_is_d1"]
    out["d1_membership_basis"] = [
        "prior_season_count" if (int(s) - 1) in loaded else "no_prior_season_fail_closed"
        for s in out["season"]
    ]
    return out

def load_games_and_boxes(seasons: Iterable[int] = range(2018, 2028)) -> pd.DataFrame:
    """Load completed MBB games joined with both teams' box scores, 1H/2H splits, and historical odds."""
    sched_frames = []
    box_frames = []
    for yr in seasons:
        s = pd.read_parquet(_sched_path(yr))
        s = s[s["status_type_completed"] == True].copy()
        s["season"] = int(yr)
        sched_frames.append(s)

        b = pd.read_parquet(_box_path(yr))
        b["season"] = int(yr)
        box_frames.append(b)

    sched = pd.concat(sched_frames, ignore_index=True)
    boxes = pd.concat(box_frames, ignore_index=True)

    # Deduplicate games by game_id
    sched["game_id"] = sched["game_id"].astype(np.int64)
    sched = sched.drop_duplicates(subset=["game_id"], keep="first").copy()

    # Parse UTC tipoff
    sched["tipoff_utc"] = pd.to_datetime(sched["game_date_time"], utc=True, errors="coerce")
    mask_na = sched["tipoff_utc"].isna()
    if mask_na.any():
        sched.loc[mask_na, "tipoff_utc"] = pd.to_datetime(sched.loc[mask_na, "game_date"], utc=True, errors="coerce")
    sched = sched.dropna(subset=["tipoff_utc", "home_score", "away_score", "home_id", "away_id"]).copy()

    # Parse 1H/2H/OT from linescores
    h_parsed = [parse_linescore_halves(v) for v in sched["home_linescores"]]
    a_parsed = [parse_linescore_halves(v) for v in sched["away_linescores"]]
    sched["home_h1"] = [x[0] for x in h_parsed]
    sched["home_h2"] = [x[1] for x in h_parsed]
    sched["away_h1"] = [x[0] for x in a_parsed]
    sched["away_h2"] = [x[1] for x in a_parsed]
    sched["n_ot"] = [max(x[2], y[2]) for x, y in zip(h_parsed, a_parsed)]

    # Prepare team box scores for home & away merge
    boxes["game_id"] = boxes["game_id"].astype(np.int64)
    boxes["team_id"] = boxes["team_id"].astype(np.int64)
    num_cols = [
        "field_goals_made", "field_goals_attempted",
        "three_point_field_goals_made", "three_point_field_goals_attempted",
        "free_throws_made", "free_throws_attempted",
        "offensive_rebounds", "defensive_rebounds", "total_rebounds",
        "assists", "steals", "blocks", "turnovers", "total_turnovers", "fouls",
        "points_in_paint", "fast_break_points", "turnover_points",
    ]
    for c in num_cols:
        if c in boxes.columns:
            boxes[c] = pd.to_numeric(boxes[c], errors="coerce")
        else:
            boxes[c] = np.nan
    boxes["tov_used"] = boxes["total_turnovers"].fillna(boxes["turnovers"])
    keep_box = ["game_id", "team_id"] + num_cols + ["tov_used"]
    boxes = boxes[keep_box].drop_duplicates(subset=["game_id", "team_id"], keep="first")

    sched["home_id"] = sched["home_id"].astype(np.int64)
    sched["away_id"] = sched["away_id"].astype(np.int64)

    hb = boxes.rename(columns={c: f"h_{c}" for c in num_cols + ["tov_used"]}).rename(columns={"team_id": "home_id"})
    ab = boxes.rename(columns={c: f"a_{c}" for c in num_cols + ["tov_used"]}).rename(columns={"team_id": "away_id"})

    df = sched.merge(hb, on=["game_id", "home_id"], how="left").merge(ab, on=["game_id", "away_id"], how="left")

    # Join historical ESPN odds (2019-2026)
    odds = load_espn_odds()
    df = df.merge(odds, on="game_id", how="left")

    # Core targets
    df["home_score"] = pd.to_numeric(df["home_score"], errors="coerce")
    df["away_score"] = pd.to_numeric(df["away_score"], errors="coerce")
    df["actual_margin"] = df["home_score"] - df["away_score"]
    df["actual_total"] = df["home_score"] + df["away_score"]
    df["home_win"] = (df["actual_margin"] > 0).astype(float)
    df["actual_h1_margin"] = df["home_h1"] - df["away_h1"]
    df["actual_h1_total"] = df["home_h1"] + df["away_h1"]
    df["neutral_site"] = df["neutral_site"].fillna(False).astype(bool)
    df["conference_competition"] = df["conference_competition"].fillna(False).astype(bool)

    df = assign_d1_membership_asof(df)

    # Strict chronological sort
    df = df.sort_values(["tipoff_utc", "game_id"]).reset_index(drop=True)
    return df


def load_player_boxes(seasons: Iterable[int] = range(2022, 2028)) -> pd.DataFrame:
    """Load hoopR player box scores (2022-2027) for strictly point-in-time player/roster modeling."""
    frames = []
    cols = [
        "game_id", "season", "game_date_time", "athlete_id", "athlete_display_name",
        "team_id", "minutes", "points", "rebounds", "offensive_rebounds", "defensive_rebounds",
        "assists", "steals", "blocks", "turnovers", "fouls",
        "field_goals_made", "field_goals_attempted",
        "three_point_field_goals_made", "three_point_field_goals_attempted",
        "free_throws_made", "free_throws_attempted", "starter", "did_not_play",
    ]
    for yr in seasons:
        p = CACHE_DIR / f"player_box_{yr}.parquet"
        if not p.exists():
            continue
        pb = pd.read_parquet(p)
        keep = [c for c in cols if c in pb.columns]
        pb = pb[keep].copy()
        pb["season"] = int(yr)
        frames.append(pb)
    if not frames:
        return pd.DataFrame(columns=cols)
    df = pd.concat(frames, ignore_index=True)
    df["game_id"] = pd.to_numeric(df["game_id"], errors="coerce").astype("Int64")
    df["athlete_id"] = pd.to_numeric(df["athlete_id"], errors="coerce").astype("Int64")
    df["team_id"] = pd.to_numeric(df["team_id"], errors="coerce").astype("Int64")
    for c in ["minutes", "points", "rebounds", "assists", "steals", "blocks", "turnovers",
              "fouls", "field_goals_made", "field_goals_attempted", "free_throws_made", "free_throws_attempted"]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)
    df["tipoff_utc"] = pd.to_datetime(df["game_date_time"], utc=True, errors="coerce")
    df = df.dropna(subset=["game_id", "athlete_id", "team_id", "tipoff_utc"])
    df = df.sort_values(["tipoff_utc", "game_id"]).reset_index(drop=True)
    return df
