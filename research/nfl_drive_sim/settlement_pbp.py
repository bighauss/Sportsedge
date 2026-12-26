"""Strict PBP settlement-stat census; not an authenticated settlement oracle."""
import csv
import io
from collections import defaultdict
from decimal import Decimal, InvalidOperation

FIELDS=("passing_yards","receiving_yards","rushing_yards")
IDS=("passer_player_id","receiver_player_id","rusher_player_id")

def _integer(text):
    try:
        n=Decimal(text)
        if not n.is_finite() or n != n.to_integral_value():
            raise ValueError
        return int(n)
    except (InvalidOperation,ValueError,TypeError):
        raise ValueError("SETTLEMENT_STAT_INVALID") from None

def census(raw, *, eligible_games):
    """Return per-player signed PBP field sums; unknown/lateral identities hold."""
    reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig")),strict=True)
    need={"game_id","play_id","posteam","play_type",*FIELDS,*IDS}
    if not need <= set(reader.fieldnames or ()) or len(set(reader.fieldnames or ())) != len(reader.fieldnames or ()):
        raise ValueError("SETTLEMENT_SCHEMA_MISSING")
    out=defaultdict(int)
    seen=set()
    for row in reader:
        if None in row or None in row.values():
            raise ValueError("SETTLEMENT_SCHEMA_INVALID")
        gid=row["game_id"]
        if gid not in eligible_games:
            continue
        play=(gid,row["play_id"])
        if not row["play_id"] or play in seen:
            raise ValueError("SETTLEMENT_DUPLICATE_PLAY")
        seen.add(play)
        if row["play_type"] in ("no_play","", "NA"):
            continue
        for stat,id_col in zip(FIELDS,IDS):
            value=row[stat].strip()
            if value in ("","NA"):
                continue
            n=_integer(value)
            if not n:
                continue
            if not row[id_col].strip() or not row["posteam"].strip():
                raise ValueError("SETTLEMENT_PLAYER_UNBOUND")
            out[(gid,row["posteam"],row[id_col],stat)]+=n
    return dict(out)

def reconcile(pbp, official):
    """Exact per-player comparison with complete independently supplied stat map."""
    if not official:
        raise ValueError("SETTLEMENT_REFERENCE_MISSING")
    if any(type(x) is not int for x in official.values()):
        raise ValueError("SETTLEMENT_REFERENCE_INVALID")
    keys=set(pbp)|set(official)
    return {"matched":sum(pbp.get(k,0)==official.get(k,0) for k in keys),
            "mismatched":sum(pbp.get(k,0)!=official.get(k,0) for k in keys),
            "exact":all(pbp.get(k,0)==official.get(k,0) for k in keys),
            "source_authenticated":False}
