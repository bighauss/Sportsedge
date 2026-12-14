"""Opt-in D2 team opportunity traces, not a card, fitted model, or SGP pricer.

Bind pass attempts, named targets and carries from the very same prior
PBP drive record sampled by D2. Counting uses no extra random draws.
Use only retained pregame source bytes and earlier completed games.
"""
import csv
import io
import random
from collections import Counter, defaultdict
from datetime import date

from . import drive_sim as D

FIELDS = ("att", "tgt", "car")
GROSS_FIELDS = ("attempts", "completions", "pass_tds", "yards")
GROSS_SOURCE = ("complete_pass", "pass_touchdown", "passing_yards")
NEED = ("game_id", "home_team", "away_team", "season_type", "game_date", "qtr",
        "posteam", "fixed_drive", "fixed_drive_result", "game_seconds_remaining",
        "total_home_score", "total_away_score", "play_type", "yards_gained",
        "first_down", "kick_distance", "field_goal_result", "play_id",
        "pass_attempt", "rush_attempt", "sack", "receiver_player_id")


def load_prior_drives(raw, *, target_date, eligible_game_ids, gross_pass=False):
    """Use exact final schedule IDs prefiltered by the caller; no target-day rows."""
    cutoff = date.fromisoformat(target_date)
    r = csv.reader(io.StringIO(raw.decode("utf-8-sig")))
    head = next(r, [])
    if len(set(head)) != len(head) or not set(NEED) <= set(head):
        raise D.NoData("D2_OPPORTUNITY_PBP_SCHEMA")
    ix = {col: i for i, col in enumerate(head)}
    has_gross = gross_pass
    if has_gross and not set(GROSS_SOURCE) <= set(head):
        raise D.NoData("D2_GROSS_PASS_SCHEMA")
    groups = defaultdict(list)
    games = set(eligible_game_ids)
    for row in r:
        if len(row) != len(head):
            raise D.NoData("D2_OPPORTUNITY_PBP_ROW_WIDTH")
        if row[ix["game_id"]] not in games or row[ix["season_type"]] != "REG":
            continue
        if date.fromisoformat(row[ix["game_date"]]) >= cutoff:
            continue
        groups[row[ix["game_id"]]].append(row)
    out = []
    for gid, rows in groups.items():
        home, away, day = (rows[0][ix[col]] for col in ("home_team", "away_team", "game_date"))
        if not home or not away or home == away or any(
            (row[ix["home_team"]], row[ix["away_team"]], row[ix["game_date"]]) != (home, away, day)
            for row in rows
        ):
            raise D.NoData("D2_OPPORTUNITY_FIXTURE_MISMATCH")
        ids = [row[ix["play_id"]] for row in rows]
        if any(not x.isascii() or not x.isdigit() for x in ids) or len(set(ids)) != len(ids):
            raise D.NoData("D2_OPPORTUNITY_PLAY_ID")
        drives = defaultdict(list)
        for row in rows:
            if row[ix["fixed_drive"]]:
                drives[row[ix["fixed_drive"]]].append(row)
        game = D._game_from_rows(gid, home, away, day, rows, ix)
        joined = []
        for dr in drives.values():
            first = dr[0]
            positions = Counter(row[ix["posteam"]] for row in dr if row[ix["posteam"]])
            cat = D.RESULT_MAP.get(first[ix["fixed_drive_result"]])
            if not cat or not positions:
                continue
            off = positions.most_common(1)[0][0]
            if off not in (home, away):
                raise D.NoData("D2_OPPORTUNITY_DRIVE_TEAM")
            att = tgt = car = 0
            cmp = ptd = yards = 0
            for row in dr:
                if row[ix["posteam"]] != off or row[ix["play_type"]] not in {
                    "pass", "run", "qb_spike", "qb_kneel"
                }:
                    continue
                a, c, sack = (row[ix[x]] for x in ("pass_attempt", "rush_attempt", "sack"))
                if {a, c, sack} - {"0", "1"} or ((a == c == "1") or (sack == "1" and a != "1")):
                    raise D.NoData("D2_OPPORTUNITY_PLAY_FLAGS")
                official_att = a == "1" and sack == "0"
                att += official_att
                tgt += official_att and bool(row[ix["receiver_player_id"]].strip())
                car += c == "1"
                if has_gross and official_att:
                    from .settlement_pbp import _integer
                    try:
                        complete, td = (_integer(row[ix[k]]) for k in GROSS_SOURCE[:2])
                        gross = _integer(row[ix["passing_yards"]]) if complete else 0
                    except ValueError as exc:
                        raise D.NoData("D2_GROSS_PASS_INVALID") from exc
                    if complete not in (0,1) or td not in (0,1) or td > complete:
                        raise D.NoData("D2_GROSS_PASS_INVALID")
                    cmp += complete
                    ptd += td
                    yards += gross
            identity = (off, cat, D._num(first[ix["game_seconds_remaining"]]),
                        int(D._num(first[ix["qtr"]])))
            joined.append((identity, (att, tgt, car), (att, cmp, ptd, yards) if has_gross else None))
        if len(joined) != len(game["drives"]):
            raise D.NoData("D2_OPPORTUNITY_DRIVE_JOIN")
        for d, (key, counts, gross) in zip(game["drives"], joined):
            if key != (d["off"], d["cat"], d["gsr"], d["q_start"]):
                raise D.NoData("D2_OPPORTUNITY_DRIVE_JOIN")
            d["opportunity_counts"] = counts
            if gross is not None:
                d["gross_pass_counts"] = gross
        out.append(game)
    return sorted(out, key=lambda g: (g["date"], g["game_id"]))


class _CountedPool:
    """Count the record selected by D2 without modifying the record or RNG."""
    def __init__(self, records, counts, i, gross=None):
        self.records, self.counts, self.i = records, counts, i
        self.gross = gross

    def __len__(self):
        return len(self.records)

    def __getitem__(self, index):
        rec = self.records[index]
        values = rec.get("opportunity_counts")
        if (not isinstance(values, tuple) or len(values) != 3 or
                any(type(x) is not int or x < 0 for x in values) or values[1] > values[0]):
            raise D.NoData("D2_OPPORTUNITY_SAMPLED_DRIVE_UNBOUND")
        for k, n in zip(FIELDS, values):
            self.counts[k][self.i] += n
        if self.gross is not None:
            g = rec.get("gross_pass_counts")
            if (not isinstance(g, tuple) or len(g)!=4 or any(type(n) is not int for n in g)
                    or not 0 <= g[2] <= g[1] <= g[0] or g[0]!=values[0]
                    or (not g[1] and g[3])):
                raise D.NoData("D2_GROSS_PASS_UNBOUND")
            for k,n in zip(GROSS_FIELDS,g):
                self.gross[k][self.i] += n
        return rec


def simulate(ctx, n, seed, rule, *, gross_pass=False):
    """Return original D2 outcomes plus (home, away) counts for each draw."""
    if type(n) is not int or n < 1:
        raise ValueError("INVALID_DRAW_COUNT")
    rng = random.Random(seed)
    counts = {k: [0, 0] for k in FIELDS}
    gross = {k:[0,0] for k in GROSS_FIELDS} if gross_pass else None
    teams = (ctx["home"], ctx["away"])
    pools = {}
    for key, (tp, lp, weight) in ctx["pools"].items():
        if not lp and (not tp or weight < 1):
            raise D.NoData("D2_OPPORTUNITY_EMPTY_FALLBACK_POOL")
        i = teams.index(key[0])
        pools[key] = (_CountedPool(tp, counts, i, gross), _CountedPool(lp, counts, i, gross), weight)
    tagged = dict(ctx, pools=pools)
    out = []
    for _ in range(n):
        for pair in counts.values():
            pair[:] = [0, 0]
        if gross is not None:
            for pair in gross.values():
                pair[:] = [0,0]
        o = D._sim_one(tagged, rng, rule)
        o["opportunities"] = {k: tuple(v) for k, v in counts.items()}
        if gross is not None:
            o["gross_pass"] = {k:tuple(v) for k,v in gross.items()}
        out.append(o)
    return out


def prepare_fixture(wh, *, freeze_utc, game_id, gross_pass=False):
    """Read only hash-checked warehouse inputs, from the target season only."""
    from datetime import datetime
    import hashlib
    import json
    from pathlib import Path
    from zoneinfo import ZoneInfo

    freeze = D.WH._utc(freeze_utc)
    schedule = D.WH.as_of(wh, "schedules", freeze_utc)
    if schedule is None:
        raise D.NoData("D2_OPPORTUNITY_SCHEDULE_MISSING")
    sch_rec, sch_raw = schedule
    rows = list(csv.DictReader(io.StringIO(sch_raw.decode("utf-8-sig"))))
    target = [r for r in rows if r["game_id"] == game_id and r["game_type"] == "REG"]
    if len(target) != 1:
        raise D.NoData("D2_OPPORTUNITY_FIXTURE_MISMATCH")
    game = target[0]
    kickoff = datetime.fromisoformat(f"{game['gameday']}T{game['gametime']}").replace(
        tzinfo=ZoneInfo("America/New_York"))
    if freeze >= kickoff:
        raise D.NoData("D2_OPPORTUNITY_FREEZE_NOT_PREGAME")
    if sch_rec["url"] != D.WH.catalog([])["schedules"]:
        raise D.NoData("D2_OPPORTUNITY_SCHEDULE_SOURCE")
    season = int(game["season"])
    pbp = D.WH.as_of(wh, f"pbp_{season}", freeze_utc)
    if pbp is None or pbp[0]["url"] != D.WH.catalog([season])[f"pbp_{season}"]:
        raise D.NoData("D2_OPPORTUNITY_PBP_MISSING")
    pb_rec, pb_raw = pbp
    eligible = {}
    for r in rows:
        if (r["season"] == game["season"] and r["game_type"] == "REG"
                and r["gameday"] < game["gameday"] and r["home_score"] and r["away_score"]):
            if r["game_id"] in eligible:
                raise D.NoData("D2_OPPORTUNITY_DUPLICATE_SCHEDULE")
            eligible[r["game_id"]] = r
    games = load_prior_drives(pb_raw, target_date=game["gameday"], eligible_game_ids=eligible, gross_pass=gross_pass)
    if len(games) != len(eligible):
        raise D.NoData("D2_OPPORTUNITY_PRIOR_FINALS_COVERAGE")
    params = Path(__file__).with_name("params.json").read_bytes()
    engine = D.Engine(json.loads(params)["params"])
    for g in games:
        source = eligible[g["game_id"]]
        if (g["home"], g["away"], g["date"]) != (
            source["home_team"], source["away_team"], source["gameday"]
        ):
            raise D.NoData("D2_OPPORTUNITY_FIXTURE_MISMATCH")
        g["neutral"] = source["location"] == "Neutral"
        engine.add_game(g)
    ctx = engine.context(game["home_team"], game["away_team"], game["location"] == "Neutral", season)
    receipt = {"game_id":game_id, "season":season, "week":int(game["week"]),
               "fixture":{"game_id":game_id,"home":game["home_team"],"away":game["away_team"]},
               "fixture_kickoff":kickoff.isoformat(), "freeze_utc":freeze_utc,
               "prior_games":len(games), "prior_drives":sum(len(g["drives"]) for g in games),
               "schedule_sha256":sch_rec["sha256"], "pbp_sha256":pb_rec["sha256"],
               "d2_params_sha256":hashlib.sha256(params).hexdigest()}
    return ctx, receipt, eligible


def rehearse(wh, *, freeze_utc, game_id, draws, seed):
    from research.nfl_usage_props.shared_shadow import d2_team_means
    ctx, receipt, _ = prepare_fixture(wh, freeze_utc=freeze_utc, game_id=game_id)
    seed = D.game_seed(game_id, seed)
    rule = D.ot_rule(receipt["season"])
    original = D.simulate(ctx, draws, seed, rule)
    traced = simulate(ctx, draws, seed, rule)
    if original != [{k: v for k, v in x.items() if k != "opportunities"} for x in traced]:
        raise D.NoData("D2_OPPORTUNITY_CHANGED_BASELINE")
    return {
        "status": "PAPER_0U_SINGLE_SEASON_TRACE_NOT_A_CARD",
        "game_id": game_id, "opportunity_means": {
            side: d2_team_means(traced, side=side) for side in ("home", "away")
        },
        **receipt, "unchanged_d2_draws": draws, "frozen_prices_changed": False, "enrolled": 0,
    }


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wh", required=True)
    parser.add_argument("--freeze-utc", required=True)
    parser.add_argument("--game-id", required=True)
    parser.add_argument("--draws", type=int, default=5000)
    parser.add_argument("--seed", type=int, default=20261213)
    args = parser.parse_args()
    if not 1 <= args.draws <= 50000:
        raise SystemExit("INVALID_DRAW_COUNT")
    print(json.dumps(rehearse(args.wh, freeze_utc=args.freeze_utc, game_id=args.game_id,
                             draws=args.draws, seed=args.seed), sort_keys=True))
