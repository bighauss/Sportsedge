"""Team returning-minutes / transfer inputs from sportsdataverse-data (MIT; ESPN player box scores + ESPN roster snapshot).
For season S: share of team's S-1 minutes played by players on the S roster (same team) = returning share;
S-1 minutes (at any other team) of S roster players = transfer-in minutes share (relative to the new team's S-1 total).
CAVEAT: the S roster file is a snapshot with no capture timestamp (may include in-season changes). Research only."""
import pandas as pd


def team_inputs(box_prev_path, roster_cur_path):
    b = pd.read_parquet(box_prev_path, columns=["athlete_id", "team_id", "minutes", "season_type"])
    b = b[(b["minutes"].fillna(0) > 0) & b["athlete_id"].notna()]
    b["athlete_id"] = b["athlete_id"].astype("int64").astype(str); b["team_id"] = b["team_id"].astype(str)
    pm = b.groupby(["athlete_id", "team_id"])["minutes"].sum().reset_index()
    tot = pm.groupby("team_id")["minutes"].sum()
    r = pd.read_parquet(roster_cur_path, columns=["athlete_id", "team_id"])
    r["athlete_id"] = r["athlete_id"].astype(str); r["team_id"] = r["team_id"].astype(str)
    j = r.merge(pm, on="athlete_id", how="left", suffixes=("", "_prev"))
    same = j[j["team_id"] == j["team_id_prev"]].groupby("team_id")["minutes"].sum()
    other = j[j["team_id_prev"].notna() & (j["team_id"] != j["team_id_prev"])].groupby("team_id")["minutes"].sum()
    out = {}
    for t in set(r["team_id"]):
        T = tot.get(t)
        if T and T > 0:
            out[t] = dict(ret=float(same.get(t, 0.0) / T), transfer_in=float(other.get(t, 0.0) / T), prev_minutes=float(T))
    return out
