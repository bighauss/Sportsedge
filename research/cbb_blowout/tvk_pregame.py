"""Proposed helper: Torvik super_sked pre-game projection + final score (0-based columns, 55-col layout 2022-2027)."""
import ast
import math
NCOL = 55
NLIST = 10   # pre-game list items read: [0] id, [1] date, [3]/[4] proj A/B, [5]/[6] final A/B, [9] tempo


class LayoutError(ValueError):
    """Layout or id check failed. Callers that skip bad rows on ValueError must re-raise this one."""


class FinalConflict(ValueError):
    """Row-level hold: list finals and cols 27/28 disagree. Not a LayoutError, so consumers skip the row.
    On-disk 2022-2027 files hold 3-10 such rows per season (finals off by a point or two, or swapped)."""


def _num(x, what):
    """Finite float from an int/float or numeric string (on-disk lists store numbers as str in some seasons)."""
    if isinstance(x, (int, float, str)) and not isinstance(x, bool):
        try:
            v = float(x)
        except ValueError:
            v = math.nan
        if math.isfinite(v):
            return v
    raise LayoutError(f"PREGAME_VALUE_INVALID {what}={x!r}")


def pregame(r):
    """Return (team_a, team_b, proj_a, proj_b, tempo, score_a, score_b) for a PLAYED row from the frozen
    pre-game list in the last column (list[3]=proj A, [4]=proj B, [5]/[6]=final A/B, [9]=tempo).
    Cols 13/19/20 are recomputed from CURRENT ratings and are never used. Unplayed/empty list -> None (fail closed).
    A 0-0 list final is not a played game -> None (on disk, unplayed = empty list + blank cols 27/28; 0-0 never
    occurs). List finals must equal cols 27/28 (blank cols included) or FinalConflict holds the row."""
    if len(r) != NCOL:
        raise LayoutError(f"SUPER_SKED_LAYOUT_CHANGED ncol={len(r)}")
    if not r[-1].strip():
        return None
    try:
        L = ast.literal_eval(r[-1])
    except Exception as e:   # SyntaxError, ValueError, MemoryError/RecursionError on hostile input
        raise LayoutError(f"PREGAME_LIST_UNPARSEABLE {type(e).__name__}") from None
    if not isinstance(L, (list, tuple)) or len(L) < NLIST:
        raise LayoutError(f"PREGAME_LIST_SHORT {type(L).__name__} len={len(L) if hasattr(L, '__len__') else None}")
    if L[0] != r[0] or L[1] != r[1]:
        raise LayoutError("PREGAME_LIST_ID_MISMATCH")
    pa, pb, sa, sb, tempo = (_num(L[i], f"list[{i}]") for i in (3, 4, 5, 6, 9))
    if sa == 0 and sb == 0:
        return None
    cols = tuple(_num(r[i], f"col{i}") if r[i].strip() else None for i in (27, 28))
    if cols != (sa, sb):
        raise FinalConflict(f"PREGAME_FINAL_CONFLICT list={sa:g}-{sb:g} cols={cols}")
    return r[8], r[14], pa, pb, tempo, sa, sb
