import copy
import hashlib
import tempfile
import unittest

from research.crosscheck.cbb_peer_card import compare


def peer(source, text, clock="2026-12-13T17:00:00Z"):
    raw = text.encode()
    return raw, dict(source=source, sha256=hashlib.sha256(raw).hexdigest(), observed_utc=clock)


class PeerCard(unittest.TestCase):
    def fixture(self):
        game = dict(game_id="91", home_team_id="1", away_team_id="2", neutral=False,
                    tipoff_utc="2026-12-13T19:00:00Z", status="PROJECTED",
                    projection={"margin": 9, "some_private_value": "DO NOT COPY"}, markets=[{"price": -112}])
        card = dict(sport="CBB", freeze_utc="2026-12-13T18:00:00Z",
                    built_utc="2026-12-13T18:01:00Z", rows=[game])
        return (card, peer("torvik", "team,adjoe,adjde,adjt\nAlpha,110,100,70\nBeta,100,100,70\n"),
                peer("haslametrics", "team,adj_oe,adj_de,pace\nAlpha,115,100,70\nBeta,100,100,70\n"),
                peer("cbb_peer_exact_crosswalk", "cbbd_team_id,torvik_team,hasla_team\n1,Alpha,Alpha\n2,Beta,Beta\n"))

    def test_market_blind_comparison_preserves_card_and_neutral_orientation(self):
        card, *inputs = self.fixture()
        original = copy.deepcopy(card)
        r = compare(card, *inputs)["rows"][0]
        self.assertEqual(card, original)
        self.assertEqual(r["status"], "OBSERVED_PREGAME_COMPARISON_ONLY")
        self.assertAlmostEqual(r["torvik_margin"], 9.0819)
        self.assertAlmostEqual(r["hasla_margin"], 12.5819)
        self.assertNotIn("-112", str(r))
        card["rows"][0]["neutral"] = True
        self.assertAlmostEqual(compare(card, *inputs)["rows"][0]["torvik_margin"], 7.0)

    def test_hash_and_observation_missing_or_late_fail_closed(self):
        for changes in ({"observed_utc": None}, {"observed_utc": "2026-12-13T18:00:01Z"},
                        {"sha256": "0" * 64}):
            card, torvik, hasla, mapping = self.fixture()
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                compare(card, torvik, (hasla[0], hasla[1] | changes), mapping)

    def test_nonunique_peer_identity_or_missing_venue_never_compares(self):
        card, torvik, hasla, mapping = self.fixture()
        with self.assertRaises(ValueError):
            compare(card, peer("torvik", torvik[0].decode() + "Alpha,121,100,70\n"), hasla, mapping)
        card["rows"][0]["neutral"] = None
        self.assertEqual(compare(card, torvik, hasla, mapping)["rows"][0]["status"], "NO_VERIFIED_VENUE")

    def test_sidecar_consumes_real_canonical_fixture_output_without_mutation(self):
        from models.cbb.test_cbb_run_it import run

        with tempfile.TemporaryDirectory() as d:
            card, _, _ = run(d)
        before = copy.deepcopy(card)
        fixtures = self.fixture()[1:]
        inputs = [(raw, rec | {"observed_utc": "2026-11-21T14:00:00Z"}) for raw, rec in fixtures]
        report = compare(card, *inputs)
        self.assertEqual(report["rows"][0]["status"], "OBSERVED_PREGAME_COMPARISON_ONLY")
        self.assertEqual(len(report["rows"]), len(card["rows"]))
        self.assertEqual(card, before)
