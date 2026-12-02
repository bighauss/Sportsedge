"""Convert the three pinned hoopR/ESPN full-season archives for the NBA prop replay."""

import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

import pyarrow.parquet as pq


ARCHIVES = {
    # Season end year: (SHA-256 of original parquet bytes, ESPN NBA Cup final ID)
    2024: ("1e500a538ec45ddbcb58d9789b5494f8db4f25658eafd01d90f2d09600921665", 401607495),
    2025: ("e89f7fbc1124092c715b722e6d72d9dd1b9d28776ca6888b508fd2831cd705e2", 401734908),
    2026: ("29a29dc9efd055a93e069a0382ac830d98a13274bee655beba69d95cff099713", 401809839),
}
COLUMNS = {
    "game_id": "game_id", "game_date": "game_date", "athlete_id": "player_id",
    "did_not_play": "did_not_play", "minutes": "minutes", "points": "pts",
    "rebounds": "trb", "assists": "ast", "field_goals_made": "fgm",
    "field_goals_attempted": "fga", "three_point_field_goals_made": "fg3m",
    "three_point_field_goals_attempted": "fg3a", "free_throws_made": "ftm",
    "free_throws_attempted": "fta",
}


def normalize(year, path):
    expected_hash, cup_final = ARCHIVES[year]
    if sha256(path.read_bytes()).hexdigest() != expected_hash:
        raise ValueError(f"{path}: original archive hash mismatch")
    table = pq.read_table(path, columns=[
        *COLUMNS, "season_type", "team_id", "opponent_team_id",
    ])
    regular = [row for row in table.to_pylist() if row["season_type"] == 2]
    counts = Counter(team for _, team in {(r["game_id"], r["team_id"]) for r in regular})
    nba_teams = {team for team, n in counts.items() if n >= 70}
    games = {
        r["game_id"] for r in regular
        if r["team_id"] in nba_teams and r["opponent_team_id"] in nba_teams
    } - {cup_final}
    if len(nba_teams) != 30 or len(games) != 1230:
        raise ValueError(f"{path}: incomplete regular-season census")
    normalized, missing_box, missing_player_id = [], 0, 0
    members = [row for row in regular if row["game_id"] in games]
    for row in sorted(members, key=lambda r: (r["game_date"], r["game_id"], r["athlete_id"] or 0)):
        if row["athlete_id"] is None:
            missing_player_id += 1
            continue
        if row["did_not_play"] is False and any(row[key] is None for key in (
            "minutes", "points", "rebounds", "assists", "field_goals_made", "field_goals_attempted",
            "three_point_field_goals_made", "three_point_field_goals_attempted",
            "free_throws_made", "free_throws_attempted",
        )):
            missing_box += 1
            continue
        normalized.append({
            **{target: row[source] for source, target in COLUMNS.items()},
            "season_type": "Regular Season",
        })
    print(json.dumps({"year": year, "games": len(games), "missing_box_rows": missing_box,
                      "missing_player_id_rows": missing_player_id,
                      "normalized_rows": len(normalized)}), file=sys.stderr)
    return normalized


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive_dir", type=Path, help="Directory with 2024.parquet, 2025.parquet and 2026.parquet")
    args = parser.parse_args()
    all_rows = [normalize(year, args.archive_dir / f"{year}.parquet") for year in ARCHIVES]
    writer = csv.DictWriter(sys.stdout, fieldnames=[*COLUMNS.values(), "season_type"], lineterminator="\n")
    writer.writeheader()
    for rows in all_rows:
        writer.writerows(rows)


if __name__ == "__main__":
    main()
