"""Metadata-only integration status (not operational health or model validation)."""
from sportsedge.control_center import SPORTS

# Explicit maturity declarations, changed only with checked evidence.
_CAPABILITIES = {
    "NFL": ("RETAINED_DATA_REPLAY_VERIFIED", "RETAINED_GAME_REPLAY_VERIFIED", None),
    "CBB": ("SYNTHETIC_REPLAY_VERIFIED", "SYNTHETIC_FULL_GAME_VERIFIED", "AUTHORIZED_CBBD_REPLAY_REQUIRED"),
    "CFB": ("SYNTHETIC_DOME_REPLAY_VERIFIED", "SYNTHETIC_TWO_SOURCE_REPLAY_VERIFIED", "AUTHORIZED_CFBD_REPLAY_REQUIRED"),
    "MLB": ("SYNTHETIC_REGISTRY_RESEARCH_VERIFIED", "SYNTHETIC_GAME_MARKETS_ONLY", "NO_CANONICAL_CARD"),
    "PGA": ("SYNTHETIC_REGISTRY_RESEARCH_VERIFIED", "SYNTHETIC_NORMALIZED_CANDIDATE_ONLY", "NO_CANONICAL_CARD"),
}


def command_holds(sports):
    return {s: _CAPABILITIES[s][2] for s in sports if _CAPABILITIES[s][2] is not None}


def capability_report():
    return {"schema":1,"status":"DECLARED_INTEGRATION_CAPABILITIES","mode":"PAPER_REPLAY_ONLY",
            "sports":{s: {"execution":_CAPABILITIES[s][0],"settlement":_CAPABILITIES[s][1],
                          "command_hold":_CAPABILITIES[s][2],"live_enabled":False}
                      for s in SPORTS}}
