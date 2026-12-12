"""N2-R: shadow challenger to frozen N2 for Receiving Yards only (PREREG_n2r_recyds.md). PAPER / 0u / SHADOW.

Identical to frozen N2 (same projection, m1, m2, data, gating), except that the empirical-ratio table for
receiving_yards is fitted with finer forecast bins (REC_YDS_EDGES), on the same TRAIN seasons 2018-22.
Every other stat's table is byte-identical to N2's. Frozen N2 code and files are not modified.

  forward --enrolled N2_LOCAL.json --capture CSV --receipt RECEIPT.json (+ N2 data args)
          --out-local LOCAL.json --out-public PUBLIC.json
Only rows that frozen N2 enrolled (status != NOT_ENROLLED, market Receiving Yards) are paired and recorded.
"""
import argparse, datetime as dt, hashlib, json, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import n2_depth as N2  # noqa: E402
import p1r_b as RB  # noqa: E402
import p1_reconstructed as R  # noqa: E402

REC_YDS_EDGES = (0, 2.5, 5, 7.5, 10, 15, 25, 50, 100, 200, 1e9)   # fixed in PREREG_n2r_recyds.md
_frozen_table_b = RB.table_b


def table_n2r(Q, pairs, base):
    t = _frozen_table_b(Q, pairs, base)
    ry = Q.fit_table({"receiving_yards": pairs["receiving_yards"]}, edges=REC_YDS_EDGES, train_seasons=list(R.TRAIN))
    stored = ry["stats"]["receiving_yards"]
    # The new bins below 25 must all be fitted. Bins from 25 up use N2's own edges; like N2, any with < MIN_BIN
    # rows is absent and priced from the nearest fitted bin (EXTRAPOLATED_BIN), exactly as in the holdout check.
    if any(str(i) not in stored for i in range(REC_YDS_EDGES.index(25))):
        raise SystemExit(f"PREREG_STOP: a receiving_yards bin has < {Q.MIN_BIN} training rows ({sorted(stored)})")
    t["edges_by_stat"]["receiving_yards"] = ry["edges_by_stat"]["receiving_yards"]
    t["stats"]["receiving_yards"] = stored
    return t


def sha256(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def key(r):
    return (r["game"], r["player"], r["market"], str(r["line"]))


def forward(a):
    pred_utc = dt.datetime.now(dt.timezone.utc)
    receipt = json.loads(Path(a.receipt).read_text())
    if sha256(a.capture) != receipt.get("capture_file_sha256"):
        raise SystemExit("CAPTURE_SHA256_MISMATCH")
    enr = json.loads(Path(a.enrolled).read_text())
    enr = enr["rows"] if isinstance(enr, dict) else enr
    want = {key(r): r for r in enr if r["market"] == "Receiving Yards" and r.get("status") != "NOT_ENROLLED"
            and r.get("p_n2") is not None}
    RB.table_b = table_n2r
    try:
        with tempfile.TemporaryDirectory() as td:
            b = argparse.Namespace(**vars(a)); b.capture_date = receipt["capture_date"]; b.out = str(Path(td) / "p.json")
            N2.price(b)
            priced = json.loads(Path(b.out).read_text())["rows"]
    finally:
        RB.table_b = _frozen_table_b
    pk = {key(p): p for p in priced}
    rows, cen = [], {"PAIRED": 0, "N2R_DID_NOT_PRICE": 0}
    for k, r in want.items():
        p = pk.get(k)
        if p is None:
            cen["N2R_DID_NOT_PRICE"] += 1; continue
        cen["PAIRED"] += 1
        rows.append(dict(game=r["game"], game_id=r.get("game_id"), player=r["player"], market=r["market"], line=r["line"],
                         kickoff_utc=r.get("kickoff_utc"), capture_utc=r.get("capture_utc"), p_n2=r["p_n2"],
                         p_n2r=p["p_n2"], p_market=r.get("p_market"), low_line=float(r["line"]) < 15))
    late = [r for r in rows if r["kickoff_utc"] and dt.datetime.fromisoformat(r["kickoff_utc"]) <= pred_utc]
    if late:
        raise SystemExit(f"PREDICTION_AFTER_KICKOFF: {len(late)} rows")
    local = dict(status="PAPER_0U_SHADOW_NOT_ADOPTED", challenger="N2-R", prediction_utc=pred_utc.isoformat(),
                 receipt=receipt, enrolled_sha256=sha256(a.enrolled), capture_sha256=sha256(a.capture),
                 code_sha256=sha256(__file__), census=cen, rows=rows)
    Path(a.out_local).write_text(json.dumps(local, indent=1) + "\n")
    pub = dict(local, rows=[{k: v for k, v in r.items() if k != "p_market"} for r in rows],
               local_record_sha256=sha256(a.out_local))
    Path(a.out_public).write_text(json.dumps(pub, indent=1) + "\n")
    print(json.dumps(dict(census=cen, low_line=sum(r["low_line"] for r in rows)), indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("forward")
    for k in ("--stats-dir", "--games", "--inj-dir", "--p1", "--pricer", "--depth", "--params-n1", "--params", "--players",
              "--enrolled", "--capture", "--receipt", "--out-local", "--out-public"):
        s.add_argument(k, required=True)
    forward(ap.parse_args(argv))


if __name__ == "__main__":
    main()
