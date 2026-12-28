"""Owner-delivered Torvik/Haslametrics snapshot importer + runner cross-check. SYNTHETIC fixtures only."""
import csv, hashlib, json, sys, tempfile, unittest
from datetime import datetime
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1]))
import cbb_ratings_snapshots as RS
import cbb_run_it as R
import cbbd_paper_synthetic as S
import test_cbb_run_it as T

TIP = datetime.fromisoformat("2026-11-21T23:00:00+00:00")   # 17:00 CT on 2026-11-21
TEAMS = [f"Synthetic {i}" for i in range(1, 361)]


def torvik_bytes(shift=0.0):
    lines = ["team,conf,adjoe,adjde,adjt,barthag"]
    lines += [f"{t},SYN,{100 + (i % 17) + shift:.1f},{100 - (i % 11):.1f},{66 + i % 5},0.5" for i, t in enumerate(TEAMS)]
    return ("\n".join(lines) + "\n").encode()


def hasla_bytes(md="November 21, 2026"):
    mr = "".join(f'<mr rk="{i + 1}" t="{t}" c="SYN" oe="{101 + i % 13}" de="{99 - i % 7}" ou="67" du="68"/>'
                 for i, t in enumerate(TEAMS))
    return f'<mydata>{mr}<dt md="{md}"/></mydata>'.encode()


def deliver(root, name, source, vintage, capture, *, state="CAPTURED", late=False, body=None, sha=None):
    d = Path(root) / source / name
    d.mkdir(parents=True)
    m = {"source": source, "vintage_date": vintage, "capture_utc": capture, "state": state, "late_pull": late}
    if state == "CAPTURED":
        body = body if body is not None else (torvik_bytes() if source.startswith("torvik") else
                                              hasla_bytes(datetime.fromisoformat(vintage).strftime("%B %d, %Y")))
        raw = "raw.csv" if source.startswith("torvik") else "raw.xml"
        (d / raw).write_bytes(body)
        m.update(raw_file=raw, raw_sha256=sha or "sha256:" + hashlib.sha256(body).hexdigest())
    (d / "manifest.json").write_text(json.dumps(m))


TV, HS = "torvik_team_results", "haslametrics_ratings"


def deliver_daily(root, kind, day, pulled, *, body=None, **over):
    """The owner's real daily-job layout: flat <kind>_<day>.json beside <kind>_<day>.csv/.xml."""
    md = over.get("file_as_of", datetime.fromisoformat(day).strftime("%B %d, %Y"))
    body = body if body is not None else (torvik_bytes() if kind == "torvik" else hasla_bytes(md))
    ext, url = (".csv", "https://barttorvik.com/2027_team_results.csv") if kind == "torvik" else \
               (".xml", "https://haslametrics.com/ratings.xml")
    (Path(root) / f"{kind}_{day}{ext}").write_bytes(body)
    m = {"url": url, "pulled_at_utc": pulled, "as_of_local_date": day, "as_of_timezone": "America/Chicago",
         "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest(), "team_rows": len(TEAMS),
         "evidence_state": "verified-by-pull", "route": "synthetic", "last_modified": "x"}
    if kind == "haslametrics":
        m["file_as_of"] = md
    m.update(over)
    (Path(root) / f"{kind}_{day}.json").write_text(json.dumps(m))


class Importer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def pick(self, source=TV, tip=TIP):
        return RS.select(RS.load(self.root), source, tip)

    def test_owner_daily_layout_imports_and_checks(self):
        deliver_daily(self.root, "torvik", "2026-11-21", "2026-11-21T12:22:24Z")
        deliver_daily(self.root, "haslametrics", "2026-11-21", "2026-11-21T12:26:39Z", file_as_of="November 19, 2026")
        recs = {r["source"]: r for r in RS.load(self.root)}
        self.assertEqual((recs[TV]["status"], recs[HS]["status"]), ("CAPTURED", "CAPTURED"))
        self.assertEqual(len(recs[TV]["rows"]), len(TEAMS))
        self.assertIn("FILE_AS_OF_2026-11-19", recs[HS]["flags"])  # the data inside is two days old
        self.assertEqual(self.pick(TV)["status"], "USED_SAME_DAY")

    def test_owner_daily_layout_fails_closed(self):
        cases = {"RAW_SHA256_MISMATCH": dict(sha256="0" * 64), "TEAM_ROWS_MISMATCH": dict(team_rows=5),
                 "URL_HOST_NOT_SOURCE": dict(url="https://example.com/2027_team_results.csv"),
                 "AS_OF_DATE_NOT_FILE_DATE": dict(as_of_local_date="2026-11-20")}
        for code, over in cases.items():
            with tempfile.TemporaryDirectory() as d:
                deliver_daily(d, "torvik", "2026-11-21", "2026-11-21T12:22:24Z", **over)
                self.assertEqual(RS.load(d)[0]["status"], "REFUSED_" + code)
        with tempfile.TemporaryDirectory() as d:  # wrong byte count is a mismatch too
            deliver_daily(d, "torvik", "2026-11-21", "2026-11-21T12:22:24Z", bytes=1)
            self.assertEqual(RS.load(d)[0]["status"], "REFUSED_RAW_SHA256_MISMATCH")
        with tempfile.TemporaryDirectory() as d:
            deliver_daily(d, "torvik", "2026-11-21", "2026-11-21T12:22:24Z", evidence_state="pull-failed")
            self.assertEqual(RS.load(d)[0]["status"], "REFUSED_MANIFEST")
        with tempfile.TemporaryDirectory() as d:  # pulled after 10:00 CT: counts from the next day only
            deliver_daily(d, "torvik", "2026-11-21", "2026-11-21T17:00:00Z")
            self.assertEqual(RS.load(d)[0]["status"], "CAPTURED_LATE_PULL")

    def test_freeze_boundary_and_prior_fallback(self):
        for src in (TV, HS):
            deliver(self.root, src, src, "2026-11-21", "2026-11-21T12:26:00Z")
        card = {"freeze_utc":"2026-11-21T12:25:59Z", "rows":[{"game_id":"1","neutral":True}]}
        names = {"1":("Synthetic 1","Synthetic 2","2026-11-21T23:00:00Z")}
        def sources():
            return RS.cross_check(card,names,RS.load(self.root))["rows"][0]["sources"]
        for result in sources().values():
            self.assertEqual(result["status"],"NO_DATA")
            self.assertNotIn("margin",result)
        deliver(self.root, "prior", TV, "2026-11-20", "2026-11-20T12:26:00Z")
        self.assertEqual(sources()[TV]["status"],"USED_PRIOR_DAY_VINTAGE")
        card["freeze_utc"]="2026-11-21T12:26:00Z"
        self.assertEqual(sources()[HS]["status"],"USED_SAME_DAY")

    def test_same_day_pregame_used(self):
        deliver(self.root, "a", TV, "2026-11-21", "2026-11-21T12:21:00Z")
        p = self.pick()
        self.assertEqual(p["status"], "USED_SAME_DAY")
        self.assertEqual(len(p["vintage"]["rows"]), 360)

    def test_hash_mismatch_refused(self):
        deliver(self.root, "a", TV, "2026-11-21", "2026-11-21T12:21:00Z", sha="0" * 64)
        rec = RS.load(self.root)[0]
        self.assertEqual(rec["status"], "REFUSED_RAW_SHA256_MISMATCH")
        self.assertIsNone(rec["rows"])
        self.assertEqual(self.pick(), {"status": "NO_DATA", "note": "SAME_DAY_REFUSED_RAW_SHA256_MISMATCH"})

    def test_capture_after_tip_refused(self):
        deliver(self.root, "a", TV, "2026-11-21", "2026-11-21T15:00:00Z")   # 09:00 CT, not late
        early_tip = datetime.fromisoformat("2026-11-21T14:00:00+00:00")
        self.assertEqual(self.pick(tip=early_tip), {"status": "NO_DATA", "note": "SAME_DAY_CAPTURE_NOT_BEFORE_TIP"})

    def test_late_pull_same_day_refused_next_day_allowed(self):
        deliver(self.root, "a", TV, "2026-11-21", "2026-11-21T17:00:00Z", late=True)   # 11:00 CT
        self.assertEqual(self.pick(), {"status": "NO_DATA", "note": "SAME_DAY_LATE_PULL_SAME_DAY"})
        nxt = self.pick(tip=datetime.fromisoformat("2026-11-22T23:00:00+00:00"))
        self.assertEqual((nxt["status"], nxt["note"]), ("USED_PRIOR_DAY_VINTAGE", "SAME_DAY_NO_MANIFEST"))
        self.assertTrue(nxt["vintage"]["late_pull"])
        # two days later: nothing older than the prior day is used
        self.assertEqual(self.pick(tip=datetime.fromisoformat("2026-11-23T23:00:00+00:00"))["status"], "NO_DATA")

    def test_unlabelled_late_capture_is_late_by_clock(self):
        deliver(self.root, "a", TV, "2026-11-21", "2026-11-21T17:00:00Z", late=False)
        rec = RS.load(self.root)[0]
        self.assertEqual(rec["status"], "CAPTURED_LATE_PULL")
        self.assertIn("LATE_BY_CLOCK_UNLABELLED", rec["flags"])

    def test_refusal_manifest_no_data_and_noted_prior_vintage(self):
        deliver(self.root, "r", TV, "2026-11-21", "2026-11-21T12:21:00Z", state="BLOCKED_HTTP_403")
        self.assertEqual(self.pick(), {"status": "NO_DATA", "note": "SAME_DAY_REFUSED_MANIFEST"})
        deliver(self.root, "p", TV, "2026-11-20", "2026-11-20T12:21:00Z")
        p = self.pick()
        self.assertEqual((p["status"], p["note"]), ("USED_PRIOR_DAY_VINTAGE", "SAME_DAY_REFUSED_MANIFEST"))

    def test_duplicate_vintage_keeps_earliest_pregame_and_flags(self):
        deliver(self.root, "b", TV, "2026-11-21", "2026-11-21T13:00:00Z", body=torvik_bytes(shift=1.0))
        deliver(self.root, "a", TV, "2026-11-21", "2026-11-21T12:21:00Z")
        recs = RS.load(self.root)
        self.assertEqual([r["status"] for r in recs], ["CAPTURED", "SUPERSEDED_DUPLICATE_LATER_CAPTURE"])
        self.assertIn("KEPT_EARLIEST_PREGAME_CAPTURE", recs[0]["flags"])
        self.assertTrue(all("DUPLICATE_VINTAGE_2" in r["flags"] for r in recs))
        self.assertEqual(RS.select(recs, TV, TIP)["vintage"]["capture_utc"], "2026-11-21T12:21:00Z")

    def test_vintage_date_must_match_capture_ct_date(self):
        deliver(self.root, "a", TV, "2026-11-22", "2026-11-21T12:21:00Z")
        self.assertEqual(RS.load(self.root)[0]["status"], "REFUSED_VINTAGE_DATE_NOT_CAPTURE_CT_DATE")

    def test_table_written_privately_outside_repo(self):
        deliver(self.root, "a", TV, "2026-11-21", "2026-11-21T12:21:00Z")
        deliver(self.root, "r", HS, "2026-11-21", "2026-11-21T12:26:00Z", state="REFUSED")
        out = RS.write_table(RS.load(self.root), self.root / "pit")
        rows = list(csv.DictReader((out / "ratings_pit.csv").open()))
        self.assertEqual(len(rows), 361)   # 360 teams + one refusal row kept in the denominator
        self.assertEqual([r["status"] for r in rows if r["source"] == HS], ["REFUSED_MANIFEST"])
        with self.assertRaises(Exception):
            RS.write_table([], HERE / "pit_forbidden")


class RunnerCrossCheck(unittest.TestCase):
    def _main(self, d, tag, snaps=None):
        fx = Path(d) / "fx"
        if not fx.exists():
            fx.mkdir(); games, boxes = T.provider(); body = S.ratings_body()
            (fx / "ratings.json").write_bytes(body); (fx / "receipt.json").write_text(json.dumps(S.receipt(body)))
            (fx / "games.json").write_text(json.dumps(games)); (fx / "boxes.json").write_text(json.dumps(boxes))
            (fx / "espn.json").write_text(json.dumps(T.espn()))
            with open(Path(d) / "board.csv", "w", newline="") as f:
                w = csv.DictWriter(f, ["sport", "home", "away", "market", "line", "price_a", "price_b"])
                w.writeheader(); w.writerows(T.BOARD)
        argv = ["--board", str(Path(d) / "board.csv"), "--board-captured-utc", "2026-11-21T14:30:00Z",
                "--season", str(S.SEASON), "--private-dir", str(Path(d) / f"priv_{tag}"), "--out", str(Path(d) / f"out_{tag}"),
                "--ledger", str(Path(d) / f"priv_{tag}" / "ledger.jsonl"), "--fixture-dir", str(fx),
                "--now", "2026-11-21T15:00:00+00:00"] + (["--ratings-snapshots", str(snaps)] if snaps else [])
        self.assertEqual(R.main(argv), 0)
        return Path(d) / f"out_{tag}"

    def test_card_byte_identical_except_cross_check_block(self):
        with tempfile.TemporaryDirectory() as d:
            snaps = Path(d) / "snaps"
            deliver(snaps, "a", TV, "2026-11-21", "2026-11-21T12:21:00Z")
            deliver(snaps, "b", HS, "2026-11-21", "2026-11-21T12:26:00Z")
            plain, wired = self._main(d, "plain"), self._main(d, "wired", snaps)
            files = sorted(p.name for p in plain.iterdir() if p.is_file())
            self.assertEqual(sorted(p.name for p in wired.iterdir() if p.is_file()),
                             sorted(files + ["ratings_crosscheck.json"]))
            for name in files:
                a, b = (plain / name).read_bytes(), (wired / name).read_bytes()
                if name == "cbb_card.md":
                    self.assertTrue(b.startswith(a))
                    self.assertIn(b"## Ratings snapshot cross-check (paper, 0u, NOT the card)", b[len(a):])
                else:
                    self.assertEqual(a, b, name)
            block = json.loads((wired / "ratings_crosscheck.json").read_text())
            self.assertEqual((block["approved_stake_u"], block["card_weight_model"], block["changes_card"]), (0, 0, False))
            g = next(r for r in block["rows"] if r["game_id"] == "9001")
            self.assertEqual(g["dk"]["margin"], 3.5)
            for src in (TV, HS):
                s = g["sources"][src]
                self.assertEqual(s["status"], "USED_SAME_DAY")
                self.assertAlmostEqual(s["margin_minus_dk"], s["margin"] - 3.5, places=1)
                self.assertIn("margin_minus_runner", s)
            self.assertIsInstance(g["disagreement_flag"], bool)

    def test_missing_snapshots_never_block_card(self):
        with tempfile.TemporaryDirectory() as d:
            out = self._main(d, "empty", Path(d) / "nothing_here")
            block = json.loads((out / "ratings_crosscheck.json").read_text())
            self.assertTrue(all(s["status"] == "NO_DATA" for r in block["rows"] for s in r["sources"].values()))


if __name__ == "__main__":
    unittest.main()
