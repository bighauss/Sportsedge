#!/usr/bin/env python3
"""PAPER / 0u. ESPN/Walrus finals census + nflverse schema/metadata; no imputation."""
import argparse
import csv
import hashlib
import io
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen, Request
from zoneinfo import ZoneInfo

COLUMNS = "game_id,season,game_type,week,gameday,weekday,gametime,away_team,away_score,home_team,home_score,location,result,total,overtime,old_game_id,gsis,nfl_detail_id,pfr,pff,espn,ftn,away_rest,home_rest,away_moneyline,home_moneyline,spread_line,away_spread_odds,home_spread_odds,total_line,under_odds,over_odds,div_game,roof,surface,temp,wind,away_qb_id,home_qb_id,away_qb_name,home_qb_name,away_coach,home_coach,referee,stadium_id,stadium".split(",")
REQUIRED = "away_score home_score spread_line total_line away_qb_id home_qb_id away_qb_name home_qb_name away_rest home_rest roof temp wind".split()
BASE = "https://github.com/WalrusQuant/sportsleader-data/releases/download/"
MANIFEST = BASE + "manifest/manifest.json"
NFLVERSE = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
REFERENCE = "https://raw.githubusercontent.com/bighauss/Sportsedge/a01e896757a3639aac47a42a686a4db9d8a238e7/nfl/research/data/nflverse_games_2022_2026_asof_20261129.csv"
CT = ZoneInfo("America/Chicago")
ET = ZoneInfo("America/New_York")
ALIASES = {"LAR":"LA","WSH":"WAS","WFT":"WAS","JAC":"JAX","OAK":"LV","SD":"LAC","STL":"LA"}
def team(x):
    return ALIASES.get(x, x)
def digest(data):
    return hashlib.sha256(data).hexdigest()
def download(url, report, expected=None):
    with urlopen(Request(url, headers={"User-Agent":"SportsEdge-research-history"}), timeout=90) as f:
        data = f.read()
    sha = digest(data)
    report["sources"].append({"url":url,"retrieved_utc":datetime.now(timezone.utc).isoformat(),"sha256":sha,"bytes":len(data)})
    if expected and sha != expected:
        raise ValueError("manifest SHA mismatch: " + url)
    return data
def read_csv(data):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    if reader.fieldnames != COLUMNS:
        raise ValueError("nflverse schema drift: " + repr(reader.fieldnames))
    rows = list(reader)
    if any(None in r or None in r.values() for r in rows):
        raise ValueError("malformed CSV")
    return rows
def unique(rows, key):
    index = {}
    for r in rows:
        k = r[key]
        if not k or k in index:
            raise ValueError("missing/duplicate " + key + ": " + str(k))
        index[k] = r
    return index
def completed_nflverse(rows, asof, last_season):
    # conservative date cutoff: no same-day games, matching original history file.
    return [r for r in rows if 2015 <= int(r["season"]) <= last_season
            and r["game_type"] in {"REG","WC","DIV","CON","SB"}
            and r["gameday"] < asof and r["home_score"] != "" and r["away_score"] != ""]
def numeric_equal(a,b):
    try:
        return float(a) == float(b)
    except (ValueError,TypeError):
        return False
def home_venues(rows):
    """Modal ESPN venue per (home team, season) over completed games; ties are ambiguous (None)."""
    from collections import Counter
    c={}
    for w in rows:
        if w.get("completed") and w.get("venue"):
            c.setdefault((w["home_team_abbr"],w["season"]),Counter())[w["venue"]]+=1
    out={}
    for k,v in c.items():
        top=v.most_common(2)
        out[k]=top[0][0] if len(top)==1 or top[0][1]>top[1][1] else None
    return out
def espn_neutral(w, home_venue):
    """ESPN governs venue (owner ruling relayed Dec 5 2026). ESPN's venue field decides; its neutral_site
    boolean is only used when the venue cannot be resolved (it is wrong for 2021_01_GB_NO and 2024_19_MIN_LA:
    neutralSite=False while the venue is Jacksonville / Glendale)."""
    if w.get("venue") and home_venue:
        return w["venue"]!=home_venue,"ESPN_VENUE"
    if isinstance(w.get("neutral_site"),bool):
        return w["neutral_site"],"ESPN_FLAG"
    return None,"UNRESOLVED"
def compare(r, w, home_venue=None):
    bad = {}
    for side in ("home","away"):
        for k, a, b in [(side+"_score",r[side+"_score"],w[side+"_score"]),
                         (side+"_team",team(r[side+"_team"]),team(w[side+"_team_abbr"]))]:
            same = numeric_equal(a,b) if k.endswith("_score") else a == b
            if not same:
                bad[k] = [a,b]
    for k,a,b in [("season",int(r["season"]),w["season"]),
                  ("gameday",r["gameday"],str(w["game_date"]))]:
        if a != b:
            bad[k] = [a,b]
    neutral,basis = espn_neutral(w, home_venue)
    if neutral is None or neutral != (r["location"] == "Neutral"):
        bad["neutral_site"] = [r["location"], w.get("neutral_site"), w.get("venue"), basis]
    return bad
def run(args, report):
    import pyarrow.parquet as pq
    asof = args.asof
    now = datetime.now(CT).date()
    if datetime.fromisoformat(asof).date() > now:
        raise ValueError("future asof")
    # January/February belong to the preceding NFL season.
    day = datetime.fromisoformat(asof)
    last_season = day.year - (day.month < 8)
    manifest = json.loads(download(MANIFEST, report))
    stamp = datetime.fromisoformat(manifest["generated_at"].replace("Z","+00:00"))
    report["manifest_generated_at"] = stamp.isoformat()
    if day.date() == now and stamp.astimezone(CT).date() != now:
        raise ValueError("stale or future-dated Walrus manifest")
    entries = [e for e in manifest["files"] if e["league"]=="nfl" and e["dataset"]=="games"]
    for e in entries:
        e["season"] = int(e["season"])
    seasons = unique(entries, "season")
    report["walrus_manifest_seasons"] = sorted(seasons)
    report["walrus_unpublished_seasons"] = [y for y in range(2015,last_season+1) if y not in seasons]
    report["nflverse_only_rows"] = []
    nfl = completed_nflverse(read_csv(download(NFLVERSE,report)),asof,last_season)
    by_gid = unique(nfl,"game_id")
    by_espn = unique(nfl,"espn")
    ref = unique(read_csv(Path(args.reference).read_bytes() if args.reference else download(REFERENCE,report)),"game_id")
    if args.reference:
        report["sources"].append({"url":str(args.reference),"sha256":digest(Path(args.reference).read_bytes()),"retrieved_utc":datetime.now(timezone.utc).isoformat()})
    seen=set()
    output=[]
    problems=[]
    report["mismatches"]=problems
    report["walrus_missing_scores"]=[]
    report["espn_neutral_flag_overridden_by_venue"]=[]
    for season in range(2015,last_season+1):
        e=seasons.get(season)
        if not e:
            # Keep explicitly labeled nflverse-only historical rows in the candidate.
            # Missing coverage is not a verified Walrus match and prevents PASS.
            for r in nfl:
                if int(r["season"]) == season:
                    output.append(dict(r))
                    seen.add(r["espn"])
                    report["nflverse_only_rows"].append(r["game_id"])
            continue
        url=BASE+"nfl_games/"+str(season)+".parquet"
        if e["url"] != url or not e.get("sha256"):
            raise ValueError("unexpected manifest asset: "+str(e))
        raw=download(url,report,e["sha256"])
        tab=pq.read_table(io.BytesIO(raw))
        if tab.num_rows != e["rows"]:
            raise ValueError("manifest row count mismatch")
        wrows=tab.to_pylist()
        hv=home_venues(wrows)
        for w in wrows:
            if w["season_type"] not in {"regular","postseason"} or str(w["game_date"]) >= asof:
                continue
            if w["status"] == "final_no_data" or (w["completed"] and (w["home_score"] is None or w["away_score"] is None)):
                report["walrus_missing_scores"].append(str(w["game_id"]))
                continue
            if not w["completed"]:
                continue
            eid=str(w["game_id"])
            if eid in seen:
                raise ValueError("duplicate Walrus ESPN id: "+eid)
            seen.add(eid)
            r=by_espn.get(eid)
            if r is None:
                problems.append({"espn":eid,"error":"Walrus final has no nflverse match"})
                continue
            home_venue=hv.get((w["home_team_abbr"],w["season"]))
            diff=compare(r,w,home_venue)
            neutral,basis=espn_neutral(w,home_venue)
            if basis=="ESPN_VENUE" and isinstance(w.get("neutral_site"),bool) and w["neutral_site"]!=neutral:
                report["espn_neutral_flag_overridden_by_venue"].append({"game_id":r["game_id"],"espn":eid,"espn_flag":w["neutral_site"],"espn_venue":w["venue"],"home_venue":home_venue,"neutral":neutral})
            if diff:
                problems.append({"game_id":r["game_id"],"espn":eid,"fields":diff})
                continue
            # Walrus supplies the independently verified finals census and scores.
            # NFLverse supplies canonical identifiers, lines and remaining fields.
            result=dict(r)
            result["home_score"]=str(w["home_score"])
            result["away_score"]=str(w["away_score"])
            output.append(result)
    for eid,r in by_espn.items():
        if eid not in seen:
            problems.append({"game_id":r["game_id"],"espn":eid,"error":"nflverse final absent from Walrus finals"})
    index=unique(output,"game_id")
    report["duplicate_game_ids"]=0
    report["rows"]=len(output)
    report["seasons"]={str(y):sum(int(r["season"])==y for r in output) for y in range(2015,last_season+1)}
    report["missing_required"]={k:[r["game_id"] for r in output if not r[k].strip()] for k in REQUIRED}
    # Weather is sometimes unavailable for closed/dome games. Record rather than invent.
    report["missing_indoor_weather"]={k:[r["game_id"] for r in output if not r[k] and r["roof"] in {"closed","dome"}] for k in ("temp","wind")}
    overlap=sorted(set(ref)&set(index))
    if len(overlap)<20:
        raise ValueError("fewer than 20 overlapping reference games")
    report["spot_check_seed"]=20261129
    report["spot_checks"]=[]
    for gid in random.Random(20261129).sample(overlap,20):
        changes={k:[ref[gid][k],index[gid][k]] for k in COLUMNS if ref[gid][k]!=index[gid][k]}
        report["spot_checks"].append({"game_id":gid,"mismatches":changes})
    report["spot_check_mismatches"]=sum(bool(s["mismatches"]) for s in report["spot_checks"])
    # Strict requested presence: even indoor missing weather blocks publication;
    # a future explicit policy can permit those nulls, never replace them with zero.
    report["validation_pass"] = not (problems or report["walrus_missing_scores"] or report["walrus_unpublished_seasons"] or any(report["missing_required"].values()) or report["spot_check_mismatches"] or not all(report["seasons"].values()))
    # Never publish a candidate with inconsistent event identity or partial finals.
    if problems or report["walrus_missing_scores"] or len(output)!=len(nfl):
        raise ValueError("finals coverage/conflict; no CSV published; see sidecar")
    output.sort(key=lambda r:(r["gameday"],r["gametime"],r["game_id"]))
    buf=io.StringIO(newline="")
    writer=csv.DictWriter(buf,fieldnames=COLUMNS,lineterminator="\n")
    writer.writeheader()
    writer.writerows(output)
    return buf.getvalue().encode()
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--asof",default=datetime.now(CT).date().isoformat())
    ap.add_argument("--output-dir",type=Path,default=Path("nfl/research/data"))
    ap.add_argument("--reference",help="local immutable reference CSV, for private checkout")
    args=ap.parse_args()
    day=datetime.fromisoformat(args.asof).date().isoformat()
    if day != args.asof:
        ap.error("asof must be YYYY-MM-DD")
    args.output_dir.mkdir(parents=True,exist_ok=True)
    csvpath=args.output_dir/("nfl_games_asof_"+day.replace("-","")+".csv")
    sidecar=csvpath.with_suffix(".json")
    if csvpath.exists() or sidecar.exists():
        ap.error("immutable output exists; choose new directory")
    report={"status":"HOLD","asof":day,"sources":[],"license":{"walrus_software":"MIT","walrus_data":"underlying source terms; ESPN attribution required; no additional license granted","nflverse":"source terms apply"},"source_policy":"Walrus independently matched by ESPN event id; nflverse canonical schema, historical market metadata, QB IDs, rest, roof and weather. No imputation.","mode":"PAPER / 0u / NON_COUNTED"}
    try:
        data=run(args,report)
        report["csv_sha256"]=digest(data)
        with csvpath.open("xb") as f:
            f.write(data)
        report["status"]="PASS" if report["validation_pass"] else "HOLD_CANDIDATE"
        if not report["validation_pass"]:
            report["error"]="Missing source coverage, fields or reference mismatch; research candidate only; not a verified Walrus history."
    except Exception as exc:
        report["error"]=f"{type(exc).__name__}: {exc}"
    with sidecar.open("x",encoding="utf-8") as f:
        json.dump(report,f,indent=2,default=str)
    print(report["status"],sidecar)
    return 0 if report["status"]=="PASS" else 1
if __name__=="__main__":
    sys.exit(main())
