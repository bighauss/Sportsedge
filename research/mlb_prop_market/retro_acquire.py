"""Retrosheet + Chadwick acquisition, ID crosswalk and coverage audit (owner GO, #57 c7447635474). DATA ONLY.

No model is changed or scored here. Raw Retrosheet/Chadwick files stay local; only this code and an aggregate
manifest (hashes, licences, counts) are committed.

Attribution (required): "The information used here was obtained free of charge from and is copyrighted by
Retrosheet. Interested parties may contact Retrosheet at www.retrosheet.org." Chadwick Baseball Bureau register,
Open Data Commons Attribution License v1.0 (github.com/chadwickbureau/register).

Point-in-time caveat: Retrosheet lineups/umpires are recorded AFTER the game. They are not evidence of what was
announced when DK opened a market. Use them only (a) as lagged history (games strictly before the prediction
date) or (b) for current-game features when an independently timestamped pre-quote announcement exists.

Crosswalk: Retrosheet id -> MLBAM id from the register, exact keys only. A retro id with >1 MLBAM id, or an MLBAM
id claimed by >1 retro id, is QUARANTINED (never joined). Unmapped ids are counted, never guessed by name.
Cross-check: per (date, MLBAM batter), Retrosheet PA vs Statcast plate appearances (rows with an event),
regular season, doubleheaders summed by date.

  python3 -I retro_acquire.py --zip Y=PATH ... --register DIR --register-commit SHA --statcast Y=PATH ... --out M.json
"""
import argparse, collections, csv, datetime as dt, glob, hashlib, io, json, zipfile
from pathlib import Path

ATTRIBUTION = ("The information used here was obtained free of charge from and is copyrighted by Retrosheet. "
               "Interested parties may contact Retrosheet at www.retrosheet.org.")
NO_UMP = {"", "(none)"}


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def read_member(z, suffix):
    names = [n for n in z.namelist() if n.endswith(suffix)]
    if len(names) != 1:
        raise ValueError(f"expected one *{suffix} in zip, found {names}")
    return list(csv.DictReader(io.TextIOWrapper(z.open(names[0]), encoding="utf-8", errors="strict")))


def crosswalk(register_dir):
    """retro -> mlbam for exact, unambiguous pairs; plus quarantine counts."""
    r2m, m2r = collections.defaultdict(set), collections.defaultdict(set)
    files = sorted(glob.glob(str(Path(register_dir) / "data" / "people-*.csv")))
    if not files:
        raise ValueError("no register people-*.csv files")
    for f in files:
        with open(f, encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                k, m = (r.get("key_retro") or "").strip(), (r.get("key_mlbam") or "").strip()
                if k and m:
                    r2m[k].add(int(m)); m2r[int(m)].add(k)
    good = {k: next(iter(v)) for k, v in r2m.items() if len(v) == 1 and len(m2r[next(iter(v))]) == 1}
    quarantine = {k for k in r2m if k not in good}
    hashes = {Path(f).name: sha256(f) for f in files}
    return good, quarantine, dict(register_files=len(files), retro_ids_with_mlbam=len(r2m),
                                  exact_unambiguous=len(good), quarantined=len(quarantine), file_sha256=hashes,
                                  combined_sha256=hashlib.sha256("".join(hashes[k] for k in sorted(hashes)).encode()).hexdigest())


def umpires(register_dir):
    """Retrosheet ids of people with an MLB umpiring record in the register (umpire-id sanity join)."""
    out = set()
    for f in sorted(glob.glob(str(Path(register_dir) / "data" / "people-*.csv"))):
        with open(f, encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if (r.get("key_retro") or "").strip() and (r.get("mlb_umpired_first") or "").strip():
                    out.add(r["key_retro"].strip())
    return out


def statcast_pa(path):
    import pandas as pd
    d = pd.read_parquet(path, columns=["game_date", "batter", "events", "game_type"])
    d = d[(d.game_type == "R") & d.events.notna() & (d.events != "")]
    d["date"] = pd.to_datetime(d.game_date).dt.strftime("%Y%m%d")
    return {(a, int(b)): int(n) for (a, b), n in d.groupby(["date", "batter"]).size().items()}


def season(zpath, xw, quarantine, sc_path, ump_ids=frozenset()):
    with zipfile.ZipFile(zpath) as z:
        games = read_member(z, "gameinfo.csv")
        bat = read_member(z, "batting.csv")
        pit = read_member(z, "pitching.csv")
        fld = read_member(z, "fielding.csv")
    reg = {g["gid"] for g in games if g.get("gametype") == "regular"}
    c = collections.Counter()
    for g in games:
        if g["gid"] not in reg:
            continue
        c["games_regular"] += 1
        u = (g.get("umphome") or "").strip()
        c["games_umphome_present"] += u not in NO_UMP
        c["games_umphome_in_register"] += u in ump_ids
        c["games_lineups_flag_y"] += g.get("lineups") == "y"
        c["games_box_flag_y"] += g.get("box") == "y"
    ids, pa = set(), collections.Counter()
    starters_per_side = collections.defaultdict(list)
    for b in bat:
        if b["gid"] not in reg or b.get("stattype") != "value":
            continue
        c["batter_game_rows"] += 1
        ids.add(b["id"])
        lp, seq = b.get("b_lp") or "", b.get("b_seq") or ""
        if seq == "1":
            c["starter_rows"] += 1
            if lp.isdigit() and 1 <= int(lp) <= 9:
                c["starter_rows_slot_1_9"] += 1
            starters_per_side[(b["gid"], b["team"])].append(lp)
        if b["id"] in quarantine:
            c["rows_quarantined_id"] += 1; continue
        m = xw.get(b["id"])
        if m is None:
            c["rows_unmapped_id"] += 1; continue
        c["rows_mapped"] += 1
        pa[(b["date"], m)] += int(b.get("b_pa") or 0)
    want = [str(i) for i in range(1, 10)]
    c["sides_slots_exactly_1_to_9"] = sum(sorted(v, key=lambda x: (len(x), x)) == want for v in starters_per_side.values())
    c["sides_total"] = len(starters_per_side)
    # starting pitcher (p_seq 1) and starting catcher (fielding d_pos 2, d_gs 1 = game start) per side, mapped exactly
    for name, rows, ok in (("starting_pitcher", pit, lambda r: r.get("p_seq") == "1"),
                           ("starting_catcher", fld, lambda r: r.get("d_pos") == "2" and r.get("d_gs") == "1")):
        side = collections.defaultdict(set)
        for r in rows:
            if r["gid"] in reg and r.get("stattype") == "value" and ok(r):
                side[(r["gid"], r["team"])].add(r["id"])
        c[f"sides_{name}_exactly_one"] = sum(len(v) == 1 for v in side.values())
        c[f"sides_{name}_mapped"] = sum(len(v) == 1 and next(iter(v)) in xw for v in side.values())
    c["distinct_batters"] = len(ids)
    c["distinct_batters_mapped"] = sum(i in xw for i in ids)
    c["distinct_batters_quarantined"] = sum(i in quarantine for i in ids)
    out = dict(counts=dict(c), _ids=ids)
    if sc_path:
        sc = statcast_pa(sc_path)
        rk = {k for k, v in pa.items() if v > 0}; sk = set(sc)
        both = rk & sk
        out["statcast_crosscheck"] = dict(
            retro_date_batter_with_pa=len(rk), statcast_date_batter=len(sk), in_both=len(both),
            retro_found_in_statcast=round(len(both) / len(rk), 5) if rk else None,
            statcast_found_in_retro=round(len(both) / len(sk), 5) if sk else None,
            pa_exact_match_share=round(sum(pa[k] == sc[k] for k in both) / len(both), 5) if both else None,
            pa_abs_diff_le_1_share=round(sum(abs(pa[k] - sc[k]) <= 1 for k in both) / len(both), 5) if both else None)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", action="append", required=True, help="YEAR=path to Retrosheet YEARcsvs.zip")
    ap.add_argument("--statcast", action="append", default=[], help="YEAR=path to Statcast parquet (cross-check)")
    ap.add_argument("--register", required=True); ap.add_argument("--register-commit", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    xw, quarantine, xstats = crosswalk(a.register)
    ump_ids = umpires(a.register)
    sc = dict(s.split("=", 1) for s in a.statcast)
    res = dict(status="DATA_ONLY_NO_MODEL_CHANGE", generated_utc=dt.datetime.now(dt.timezone.utc).isoformat(),
               attribution=dict(retrosheet=ATTRIBUTION, chadwick="Chadwick Baseball Bureau register, ODC-BY 1.0"),
               point_in_time="post-game records; lagged history only unless an independent pre-quote timestamp exists",
               register=dict(repo="https://github.com/chadwickbureau/register", commit=a.register_commit, **xstats),
               seasons={})
    for spec in a.zip:
        y, p = spec.split("=", 1)
        res["seasons"][y] = dict(source=f"https://www.retrosheet.org/downloads/{y}/{y}csvs.zip",
                                 sha256=sha256(p), bytes=Path(p).stat().st_size,
                                 **season(p, xw, quarantine, sc.get(y), ump_ids))
    allids = set().union(*(v.pop("_ids") for v in res["seasons"].values()))
    res["distinct_batters_all_seasons_deduplicated"] = dict(n=len(allids), mapped=sum(i in xw for i in allids),
                                                           quarantined=sum(i in quarantine for i in allids))
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
