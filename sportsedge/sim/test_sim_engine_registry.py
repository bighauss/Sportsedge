import pytest

from sportsedge.sim import engines

SPORT = {"nfl_unified": "NFL", "cbb_possession": "CBB", "cfb_drive_sim": "CFB", "cfb_drive_sim_v2": "CFB",
         "mlb_pa": "MLB", "pga_hole": "PGA", "pga_hole_synthetic": "PGA"}


def test_every_registered_engine_loads_in_one_process_and_covers_only_its_sport():
    assert set(engines.ENGINES) == set(SPORT) | {"demo"}
    for name, sport in SPORT.items():
        e = engines.load(name, sport)
        assert e.sports == (sport,) and callable(e.simulate)
        assert e.synthetic == name.endswith("_synthetic")
        with pytest.raises(ValueError, match="DOES_NOT_COVER"):
            engines.load(name, "NFL" if sport != "NFL" else "CBB")
