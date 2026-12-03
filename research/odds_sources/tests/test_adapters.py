"""Adapter tests on REAL excerpts (tests/fixtures, licensed sources) and on the
local raw cache for unlicensed sources (skipped when the cache is absent).

    python -m pytest research/odds_sources/tests -q
"""
from __future__ import annotations
import csv, json, os, unittest
from pathlib import Path
from research.odds_sources.schema import OddsRow, validate, SchemaError, american_to_dec, dec_to_american
from research.odds_sources.adapters import (theoddsgap_sample, sbro_finned, sbr_beckettrj, minmaxxxer_consensus,
                                            oddsapiio_sample, archangel_kaggle, misc_kaggle, propline_props,
                                            jdsb123_oddsapi, nflverse_games, espn_core)
from research.odds_sources.adapters._base import RAW
from research.odds_sources.teams import team_id

from research.odds_sources.adapters._base import DATA_ROOT
# Real excerpts are kept OUTSIDE the public repo (repo policy: no original odds in git).
# Create them with `python -m research.odds_sources.make_fixtures`.
FX = Path(os.environ.get("ODDS_FIXTURES", DATA_ROOT / "fixtures"))
HAVE_FX = (FX / "ATTRIBUTION.md").exists()
needs_fx = unittest.skipUnless(HAVE_FX, f"fixtures absent at {FX}; run make_fixtures")


def by(rows, **kw):
    return [r for r in rows if all(getattr(r, k) == v for k, v in kw.items())]


class SchemaGuards(unittest.TestCase):
    base = dict(source="t", sport="NBA", season=2026, game_date="2026-01-01", commence_utc=None, home_team_raw="A",
                away_team_raw="B", sportsbook_raw="x", market="spread", period="fg", side="home", line=-3.0,
                price_american=-110.0, timestamp_utc=None, timestamp_kind="close", close_trust="asserted_close_untimed")

    def test_consensus_can_never_be_draftkings(self):
        with self.assertRaises(SchemaError):
            validate(OddsRow(**self.base, sportsbook="draftkings", is_consensus=True))
        with self.assertRaises(SchemaError):
            validate(OddsRow(**self.base, sportsbook="consensus:draftkings", is_consensus=True))

    def test_consensus_key_requires_flag(self):
        with self.assertRaises(SchemaError):
            validate(OddsRow(**self.base, sportsbook="consensus:median", is_consensus=False))

    def test_impossible_price_rejected(self):
        b = dict(self.base, price_american=-50.0)
        with self.assertRaises(SchemaError):
            validate(OddsRow(**b, sportsbook="draftkings", is_consensus=False))

    def test_spread_without_line_rejected(self):
        b = dict(self.base, line=None)
        with self.assertRaises(SchemaError):
            validate(OddsRow(**b, sportsbook="draftkings", is_consensus=False))

    def test_price_in_line_field_rejected(self):
        for mk, ln in (("spread", 105.0), ("spread", 1.833), ("total", -120.0)):
            b = dict(self.base, market=mk, line=ln, side="home" if mk == "spread" else "over")
            with self.assertRaises(SchemaError):
                validate(OddsRow(**b, sportsbook="espn_bet", is_consensus=False))

    def test_price_conversion(self):
        self.assertEqual(american_to_dec(-110), 1.9091)
        self.assertEqual(american_to_dec(150), 2.5)
        self.assertEqual(dec_to_american(2.5), 150)
        self.assertEqual(dec_to_american(1.5), -200)


class Teams(unittest.TestCase):
    def test_exact_and_alias(self):
        self.assertEqual(team_id("CBB", "Loyola (Chi) Ramblers"), team_id("CBB", "Loyola Chicago Ramblers"))
        self.assertEqual(team_id("NFL", "Oakland Raiders"), team_id("NFL", "Las Vegas Raiders"))

    def test_ambiguous_metro_never_mapped(self):
        self.assertIsNone(team_id("NBA", "Los Angeles"))
        self.assertIsNone(team_id("NFL", "New York"))
        self.assertIsNone(team_id("MLB", "Chicago"))
        self.assertIsNone(team_id("CBB", "Hartford Hawks"))   # not in ESPN index: unmapped, not guessed


@needs_fx
class TheOddsGap(unittest.TestCase):
    def test_real_sample(self):
        rows, rej = theoddsgap_sample.load(path=str(FX / "theoddsgap" / "odds-export.csv"))
        self.assertGreater(len(rows), 20)
        dk = by(rows, sportsbook="draftkings")
        self.assertTrue(dk)
        for r in rows:
            self.assertEqual(r.timestamp_kind, "snapshot")
            self.assertIsNotNone(r.timestamp_utc)
            self.assertFalse(r.is_consensus)
        raw = next(r for r in csv.DictReader(open(FX / "theoddsgap" / "odds-export.csv"))
                   if r["book"] == "draftkings" and r["market"] == "ml" and r["side"] == "home")
        first = by(rows, sportsbook="draftkings", market="moneyline", side="home")[0]
        self.assertEqual(first.price_american, float(raw["american_odds"]))
        self.assertEqual(first.home_team_id, team_id("NBA", raw["home"]))
        self.assertEqual(first.close_trust, "snapshot_pre_commence")


@needs_fx
class SBRO(unittest.TestCase):
    def test_real_nfl_nhl(self):
        rows, rej = sbro_finned.load(base=FX / "sbro")
        raw = json.load(open(FX / "sbro" / "nfl_archive_10Y.json"))[0]
        g = by(rows, sport="NFL", market="spread", side="home", timestamp_kind="close")[0]
        d = str(int(raw["date"]))
        self.assertEqual((g.game_date, g.line), (f"{d[:4]}-{d[4:6]}-{d[6:]}", float(raw["home_close_spread"])))
        self.assertEqual(g.sportsbook, "unattributed:sbro")
        self.assertEqual(g.close_trust, "asserted_close_untimed")
        self.assertFalse(by(rows, period="h2"), "mis-parsed SBRO 2H fields must not be ingested")
        nhl_ml = by(rows, sport="NHL", market="moneyline", side="home", timestamp_kind="open")[0]
        self.assertEqual(nhl_ml.price_american, float(json.load(open(FX / "sbro" / "nhl_archive_10Y.json"))[0]["home_open_ml"]))
        self.assertFalse(by(rows, sport="NHL", market="spread", line=0.0), "0.0 puck line placeholder must be dropped")


@needs_fx
class BeckettSBR(unittest.TestCase):
    def test_real_2h_totals(self):
        rows, rej = sbr_beckettrj.load(base=FX / "beckettrj")
        self.assertTrue(rows)
        self.assertTrue(all(r.period == "h2" and r.market == "total" for r in rows))
        dk = by(rows, sportsbook="draftkings")
        self.assertTrue(dk)
        self.assertEqual({r.timestamp_kind for r in dk}, {"open", "last_listed"})
        self.assertTrue(all(r.close_trust != "verified_pregame_timestamp" for r in rows))


@needs_fx
class Minmax(unittest.TestCase):
    def test_consensus_never_dk(self):
        rows, rej = minmaxxxer_consensus.load(base=FX / "minmaxxxer")
        self.assertTrue(rows)
        self.assertTrue(all(r.is_consensus and r.sportsbook.startswith("consensus:") for r in rows))
        self.assertFalse(by(rows, market="moneyline"), "no-vig probabilities are not prices")
        g = by(rows, market="spread", side="home", timestamp_kind="close")[0]
        raw = next(csv.DictReader(open(FX / "minmaxxxer" / "nfl-odds-2026" / "nfl_2026_odds.csv")))
        self.assertEqual((g.home_team_raw, g.line), (raw["home_team"], float(raw["close_spread_home"])))


@needs_fx
class OddsApiIo(unittest.TestCase):
    def test_real_nba(self):
        rows, rej = oddsapiio_sample.load(path=FX / "oddsapiio" / "closing_odds.csv")
        self.assertTrue(rows)
        self.assertTrue(all(r.sport == "NBA" and r.price_american is not None for r in rows))
        self.assertTrue(all(r.timestamp_utc is None and r.close_trust == "asserted_close_untimed" for r in rows))


@needs_fx
class Archangel(unittest.TestCase):
    def test_real_nfl(self):
        rows, rej = archangel_kaggle.load(sports=("NFL",), dirs={"NFL": FX / "archangel_nfl"})
        dk = by(rows, sportsbook="draftkings", timestamp_kind="close")
        self.assertTrue(dk)
        self.assertTrue(all(r.close_trust == "asserted_close_untimed" for r in dk))
        cons = [r for r in rows if r.sportsbook_raw == "Consensus"]
        self.assertTrue(all(r.is_consensus and r.sportsbook == "consensus:espn_listed" for r in cons))
        acc = [r for r in rows if r.sportsbook_raw == "AccuScore"]
        self.assertTrue(acc and all(r.sportsbook == "consensus:accuscore_projection" for r in acc))
        for raw in ("TeamRankings", "numberFire", "AccuScore"):     # aggregators/projections are never books
            self.assertTrue(all(r.is_consensus for r in rows if r.sportsbook_raw == raw))
        self.assertFalse(by(rows, sportsbook="draftkings", is_consensus=True))


@needs_fx
class Cviax(unittest.TestCase):
    def test_provenance_eras(self):
        rows, rej = misc_kaggle.load_cviax(path=FX / "cviax" / "nba_2008-2026.csv")
        books = {r.game_date[:4]: r.sportsbook for r in rows}
        self.assertEqual(books["2007"], "unattributed:sbro")
        self.assertIn("unattributed:espn", set(books.values()))
        sbr = [r for r in rows if r.sportsbook == "consensus:sbr_median"]
        self.assertTrue(sbr and all(r.is_consensus for r in sbr))
        raw = next(csv.DictReader(open(FX / "cviax" / "nba_2008-2026.csv")))
        g = by(rows, game_date=raw["date"], market="spread", side="home")[0]
        sp = float(raw["spread"])                        # unsigned in source; whos_favored gives the sign
        self.assertEqual(g.line, -sp if raw["whos_favored"] == "home" else sp)
        self.assertGreater(rej.counts.get("h2_spread_unsigned_skipped", 0), 0)


@needs_fx
class PropLine(unittest.TestCase):
    def test_real_props(self):
        rows, rej = propline_props.load(base=FX / "propline")
        self.assertGreater(rej.counts.get("non_sportsbook_excluded", 0), 0)  # polymarket/DFS rows dropped
        for r in rows:
            self.assertEqual(r.market, "player_prop")
            self.assertIsNotNone(r.player)
            if r.close_trust == "verified_pregame_timestamp":
                self.assertLess(r.timestamp_utc, r.commence_utc)


LOCAL_JDSB = RAW / "github" / "JDSB123_ncaam-historical-data" / "odds" / "normalized" / "odds_consolidated_canonical.csv"


@unittest.skipUnless(LOCAL_JDSB.exists(), "JDSB123 raw cache absent (unlicensed; not committed)")
class JDSB(unittest.TestCase):
    def test_first_rows(self):
        rows, rej = jdsb123_oddsapi.load(files=["odds_consolidated_canonical.csv"], limit=50)
        raw = next(x for x in csv.DictReader(open(LOCAL_JDSB)) if x["bookmaker"] == "lowvig")
        r = by(rows, sportsbook="lowvig", market="spread", side="home", source_event_id=raw["event_id"])[0]
        self.assertEqual((r.line, r.timestamp_utc), (float(raw["spread"]), raw["timestamp"]))
        self.assertEqual(r.home_team_id, team_id("CBB", raw["home_team"]))
        for x in rows:
            self.assertLess(x.timestamp_utc, x.commence_utc.replace("Z", "") + "Z")
            self.assertEqual(x.close_trust, "snapshot_pre_commence")


LOCAL_NFLV = RAW / "github" / "nflverse_nfldata" / "games.csv"


@unittest.skipUnless(LOCAL_NFLV.exists(), "nflverse games.csv absent")
class NflVerse(unittest.TestCase):
    def test_sign_convention(self):
        rows, rej = nflverse_games.load(limit=3)
        raw = next(x for x in csv.DictReader(open(LOCAL_NFLV)) if x["game_id"] == "1999_01_MIN_ATL")
        r = by(rows, source_event_id="1999_01_MIN_ATL", market="spread", side="home")[0]
        self.assertEqual(r.line, -float(raw["spread_line"]))    # nflverse: + = home favoured; schema: home handicap
        self.assertEqual(r.home_team_id, team_id("NFL", "Atlanta Falcons"))


ESPN_CACHE = Path("/workspace/cbb_audit_grok/espn_raw/odds/401715872.json")


@unittest.skipUnless(ESPN_CACHE.exists(), "ESPN CBB cache absent")
class ESPN(unittest.TestCase):
    def test_live_providers_excluded_and_values(self):
        rows, rej = espn_core.load(event_ids={"401715872", "401700174", "401700175", "401700176"})
        self.assertGreater(rej.counts.get("live_provider_excluded", 0), 0)
        self.assertTrue(all(r.sportsbook in ("draftkings", "espn_bet") for r in rows))
        g = by(rows, source_event_id="401715872", sportsbook="espn_bet", market="spread", side="home")
        k = {r.timestamp_kind: (r.line, r.price_american) for r in g}
        it = next(i for i in json.load(open(ESPN_CACHE))["items"] if i["provider"]["id"] == "58")
        for kind in ("open", "close"):
            b = it["homeTeamOdds"][kind]
            self.assertEqual(k[kind], (float(b["pointSpread"]["american"]), float(b["spread"]["american"])))


if __name__ == "__main__":
    unittest.main()
