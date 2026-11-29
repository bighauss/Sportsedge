#!/usr/bin/env python3
"""Split the immutable committed weekly player export. No network, no modeling."""
import argparse
import csv
from decimal import Decimal
import hashlib
import io
import json
from pathlib import Path
from collections import Counter

SOURCE_SHA="b7a7845336a497599becaf4cd31bc477e309c8b228d02ca9ce790c894c9d016a"
SOURCE_COMMIT="0a5d68014300d1a5bb2b464cc8c6476138afb4bd"
FIELDS="player_id player_name team position season week opponent_team offense_snaps offense_pct targets receptions receiving_yards carries rushing_yards attempts completions passing_yards passing_tds rushing_tds receiving_tds".split()
TEXT=set("player_id player_name team position opponent_team".split())
POSITIONS={"QB","RB","WR","TE"}
LIMIT=790000

def sha(data):
    return hashlib.sha256(data).hexdigest()

def line(values):
    b=io.StringIO(newline="")
    csv.writer(b,lineterminator="\n").writerow(values)
    return b.getvalue().encode("utf-8")

def numeric(value, field):
    if value is None or not value.strip():
        return ""
    d=Decimal(value)
    if not d.is_finite():
        raise ValueError(f"non-finite {field}")
    if field=="offense_pct":
        if not 0<=d<=1:
            raise ValueError("invalid offense_pct")
        return format(d,".3f")
    if d!=d.to_integral_value():
        raise ValueError(f"non-integer {field}: {value}")
    return str(int(d))

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--source",type=Path,required=True)
    ap.add_argument("--out",type=Path,required=True)
    args=ap.parse_args()
    raw=args.source.read_bytes()
    if sha(raw)!=SOURCE_SHA:
        raise ValueError("committed source SHA mismatch")
    reader=csv.DictReader(io.StringIO(raw.decode("utf-8"),newline=""))
    absent=[k for k in FIELDS if k not in reader.fieldnames]
    if set(absent)!={"rushing_tds","receiving_tds"}:
        raise ValueError(f"unexpected schema: absent={absent}")
    args.out.mkdir(parents=True,exist_ok=False)
    header=line(FIELDS)
    buf=bytearray(header)
    parts=[]
    part_rows=0
    counts=Counter()
    season_counts=Counter()
    pos_counts=Counter()
    null_counts=Counter()
    expected=[]
    def flush():
        nonlocal buf,part_rows
        if not part_rows:
            return
        name=f"part_{len(parts)+1:02d}.csv"
        data=bytes(buf)
        if len(data)>=800000:
            raise ValueError("part too large")
        (args.out/name).write_bytes(data)
        parts.append({"path":"nfl/research/data/player_compact/"+name,"rows":part_rows,"bytes":len(data),"sha256":sha(data)})
        buf=bytearray(header)
        part_rows=0
    for row in reader:
        counts["source_rows"]+=1
        if row["position"] not in POSITIONS or int(row["season"]) not in range(2023,2027):
            counts["excluded_position_or_season"]+=1
            continue
        if not row["offense_snaps"] or Decimal(row["offense_snaps"])<1:
            counts["excluded_no_positive_offense_snaps"]+=1
            continue
        values=[(row.get(k) or "") if k in TEXT else numeric(row.get(k),k) for k in FIELDS]
        for k,v in zip(FIELDS,values):
            if not v: null_counts[k]+=1
        if not row["player_id"]: counts["unresolved_player_id_retained"]+=1
        encoded=line(values)
        if len(encoded)+len(header)>=LIMIT:
            raise ValueError("single row exceeds limit")
        if len(buf)+len(encoded)>=LIMIT:
            flush()
        buf.extend(encoded)
        part_rows+=1
        counts["included"]+=1
        season_counts[row["season"]]+=1
        pos_counts[row["position"]]+=1
        expected.append(tuple(values))
    flush()
    if counts["source_rows"]!=95536 or not parts:
        raise ValueError("source count or empty output")
    # Read back every part, check exact ordered rows, size, schema, and hashes.
    readback=[]
    for p in parts:
        path=args.out/Path(p["path"]).name
        data=path.read_bytes()
        assert len(data)==p["bytes"] and len(data)<800000 and sha(data)==p["sha256"]
        rd=csv.reader(io.StringIO(data.decode("utf-8"),newline=""))
        assert next(rd)==FIELDS
        rows=list(map(tuple,rd))
        assert len(rows)==p["rows"]
        readback.extend(rows)
    assert readback==expected
    assert sum(p["rows"] for p in parts)==counts["included"]
    assert counts["source_rows"]==counts["included"]+counts["excluded_position_or_season"]+counts["excluded_no_positive_offense_snaps"]
    manifest={"status":"RESEARCH_EXPORT_VERIFIED_WITH_MISSING_SOURCE_COLUMNS",
        "source_commit":SOURCE_COMMIT,"source_path":"nfl/research/data/nflverse_weekly_player_stats_2023_2026.csv",
        "source_sha256":SOURCE_SHA,"source_rows":counts["source_rows"],"total_rows":counts["included"],
        "columns":FIELDS,"parts":parts,"counts":dict(counts),"season_rows":dict(season_counts),
        "position_rows":dict(pos_counts),"null_counts":dict(null_counts),"missing_source_columns":absent,
        "policy":"No download or imputation. Missing touchdown columns blank; snap-only source observations remain blank. Unresolved GSIS IDs retained as blank; exclude from GSIS-based training. Exact source positions QB/RB/WR/TE and offense_snaps >= 1.",
        "format":"UTF-8 CSV; integer counts/yardage, offense_pct fraction with three decimals; blank means unavailable. Each part <800000 bytes including header.",
        "mode":"PAPER / 0u / NON_COUNTED"}
    path=args.out/"manifest.json"
    path.write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(manifest,indent=2))
    print("MANIFEST SHA256",sha(path.read_bytes()))
if __name__=="__main__":
    main()
