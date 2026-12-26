"""Proposed helper: Torvik super_sked pre-game projection + final score (0-based columns, 55-col layout 2022-2027)."""
import ast
NCOL = 55


class LayoutError(ValueError):
    """Layout or id check failed. Callers that skip bad rows on ValueError must re-raise this one."""


def pregame(r):
    """Return (team_a, team_b, proj_a, proj_b, tempo, score_a, score_b) for a PLAYED row from the frozen
    pre-game list in the last column (list[3]=proj A, [4]=proj B, [5]/[6]=final A/B, [9]=tempo).
    Cols 13/19/20 are recomputed from CURRENT ratings and are never used. Unplayed/empty list -> None (fail closed)."""
    if len(r) != NCOL:
        raise LayoutError(f"SUPER_SKED_LAYOUT_CHANGED ncol={len(r)}")
    if not r[-1].strip():
        return None
    L = ast.literal_eval(r[-1])
    if L[0] != r[0] or L[1] != r[1]:
        raise LayoutError("PREGAME_LIST_ID_MISMATCH")
    return r[8], r[14], float(L[3]), float(L[4]), float(L[9]), float(L[5]), float(L[6])
