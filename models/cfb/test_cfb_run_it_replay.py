"""cfb_run_it --cfbd-replay: re-use a saved, receipted CFBD capture without calling CFBD."""
import hashlib, json, os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cfb_run_it as R  # noqa: E402

T0 = "2026-12-19T13:01:00+00:00"


def build(d, season=2026, include_post=True):
    recs = []
    for name in R.CFBD_SOURCES + (("games_postseason",) if include_post else ()):
        body = [{"id": 1, "season": season, "week": 14}] if name == "games" else \
               [{"id": 9, "season": season, "week": 1}] if name == "games_postseason" else [{"x": name}]
        b = json.dumps(body).encode()
        open(os.path.join(d, name + ".json"), "wb").write(b)
        recs.append({"source": name, "provider": "collegefootballdata.com", "bytes": len(b),
                     "sha256": hashlib.sha256(b).hexdigest(), "observed_utc": T0})
    recs.append({"source": "operator_lines", "provider": "operator_supplied", "sha256": "x", "observed_utc": T0})
    p = os.path.join(d, "receipts.json")
    json.dump(recs, open(p, "w"))
    return p


class Replay(unittest.TestCase):
    def test_replays_with_original_vintage_and_no_network(self):
        with tempfile.TemporaryDirectory() as d:
            rp = build(d)
            cap, raw, receipts = R.replay_cfbd(d, rp, 2026, include_postseason=True)
            self.assertEqual({r["source"] for r in receipts}, set(R.CFBD_SOURCES) | {"games_postseason"})
            self.assertTrue(all(r["observed_utc"] == T0 and r["replayed"] for r in receipts))
            self.assertEqual([g["week"] for g in cap["games"]], [14, 15])  # postseason merged as last week + 1
            self.assertNotIn("games_postseason", cap)

    def test_fresher_postseason_file_replaces_the_replayed_one(self):
        with tempfile.TemporaryDirectory() as d:
            rp = build(d)
            b = json.dumps([{"id": 7, "season": 2026, "week": 1}]).encode()
            p = os.path.join(d, "fresh.json"); open(p, "wb").write(b)
            cap, _, receipts = R.replay_cfbd(d, rp, 2026, True, (p, "2026-12-26T00:38:00Z", hashlib.sha256(b).hexdigest()))
            self.assertEqual([g["id"] for g in cap["games"]], [1, 7])
            post = [r for r in receipts if r["source"] == "games_postseason"][0]
            self.assertEqual(post["observed_utc"], "2026-12-26T00:38:00Z")
            with self.assertRaises(R.Fail):  # wrong digest for the fresher file
                R.replay_cfbd(d, rp, 2026, True, (p, "2026-12-26T00:38:00Z", "0" * 64))

    def test_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            rp = build(d)
            open(os.path.join(d, "talent.json"), "ab").write(b" ")  # tampered bytes
            with self.assertRaisesRegex(R.Fail, "HASH_MISMATCH:talent"):
                R.replay_cfbd(d, rp, 2026, True)
        with tempfile.TemporaryDirectory() as d:
            rp = build(d)
            os.remove(os.path.join(d, "venues.json"))
            with self.assertRaisesRegex(R.Fail, "MISSING:venues"):
                R.replay_cfbd(d, rp, 2026, True)
        with tempfile.TemporaryDirectory() as d:
            rp = build(d)
            recs = [r for r in json.load(open(rp)) if r["source"] != "ratings"]
            json.dump(recs, open(rp, "w"))
            with self.assertRaisesRegex(R.Fail, "NO_RECEIPT:ratings"):
                R.replay_cfbd(d, rp, 2026, True)
        with tempfile.TemporaryDirectory() as d:
            rp = build(d)
            recs = json.load(open(rp)); recs.append(dict(recs[0]))
            json.dump(recs, open(rp, "w"))
            with self.assertRaisesRegex(R.Fail, "DUPLICATE_RECEIPT:games"):
                R.replay_cfbd(d, rp, 2026, True)
        with tempfile.TemporaryDirectory() as d:
            rp = build(d, season=2025)
            with self.assertRaisesRegex(R.Fail, "WRONG_SEASON"):
                R.replay_cfbd(d, rp, 2026, True)

    def test_cli_needs_receipts_and_postseason_needs_replay(self):
        with tempfile.TemporaryDirectory() as d:
            intake = os.path.join(d, "i.json"); json.dump({"lines": []}, open(intake, "w"))
            inj = os.path.join(d, "inj.json")
            json.dump({"schema": "sportsedge-cfb-injuries-v1", "reviewed_utc": "2026-12-26T14:00:00Z",
                       "teams_reviewed": ["Pittsburgh"], "injuries": []}, open(inj, "w"))
            base = [intake, "--season", "2026", "--injuries", inj, "--private-dir", os.path.join(d, "p"),
                    "--out", os.path.join(d, "o")]
            env = os.environ.pop("CFBD_API_KEY", None)
            try:
                self.assertEqual(R.main(base + ["--cfbd-replay", d]), 2)
                self.assertEqual(R.main(base + ["--cfbd-postseason", intake, "2026-12-26T00:38:00Z", "0" * 64]), 2)
            finally:
                if env is not None:
                    os.environ["CFBD_API_KEY"] = env


if __name__ == "__main__":
    unittest.main()
