"""Names the simulation engines tools/run_sim_board.py may use. Research lane only, PAPER / 0u.

To register an engine, write an Engine in its own module and add one line to ENGINES:
    "nfl_drive": "sportsedge.sim.nfl_drive:ENGINE",
Nothing is imported until the engine is asked for by name.

simulate(event, *, n, seed, inputs=None) returns one JointDraws with event["sport"] and
event["event_id"], or raises NoModel. `event` holds sport, event_id, home, away, start_utc, now_utc
and players (names on the board). It never holds a price or a line, and an engine must not go and
fetch one. `inputs` is the path given on the command line. asof_utc on the draws is the time of the
newest input used, not the time of the run.
resolve_player(row) returns the draws' subject id for a board row, or None.
settler is the per-draw settler price_board takes for a sport that settles its own draws.
"""
from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module
from typing import Callable

ENGINES = {
    "demo": "sportsedge.sim.demo_engine:ENGINE",
    "nfl_unified": "research.nfl_unified.adapter:ENGINE",
    "cbb_possession": "research.cbb_possession_sim.adapter:ENGINE",
    "cfb_drive_sim": "research.cfb_drive_sim.adapter:ENGINE",
    "cfb_drive_sim_v2": "research.cfb_drive_sim.adapter:ENGINE_V2",
    "mlb_pa": "research.mlb_pa_sim.adapter:ENGINE",
    "pga_hole": "research.pga_hole_sim.adapter:ENGINE",
    "pga_hole_synthetic": "research.pga_hole_sim.adapter:ENGINE_SYNTHETIC",
}


@dataclass(frozen=True)
class Engine:
    name: str
    sports: tuple
    simulate: Callable
    resolve_player: Callable | None = None
    settler: Callable | None = None
    synthetic: bool = False          # made-up numbers: kept out of every report unless asked for


def load(name, sport):
    if name not in ENGINES:
        raise ValueError("ENGINE_NOT_REGISTERED:" + str(name))
    module, attr = ENGINES[name].split(":")
    engine = getattr(import_module(module), attr)
    if not isinstance(engine, Engine) or engine.name != name:
        raise ValueError("ENGINE_ENTRY_INVALID:" + name)
    if sport not in engine.sports:
        raise ValueError(f"ENGINE_DOES_NOT_COVER_SPORT:{name}:{sport}")
    return engine
