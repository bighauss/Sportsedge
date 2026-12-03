"""TT1 CBB team totals (pre-registered). PAPER / 0u / NON_COUNTED."""
M_SHRINK = 300.0


def implied_team_totals(total, home_spread):
    """Home spread convention: home -5.5 == -5.5. Returns (home_tt, away_tt)."""
    if total is None or home_spread is None or total != total or home_spread != home_spread or total <= 0:
        raise ValueError("TT_ARGS")
    return (total - home_spread) / 2.0, (total + home_spread) / 2.0


def skew_correction(sum_resid, n, m=M_SHRINK):
    """Shrunk season-to-date mean of (actual total - DK total), toward 0."""
    if n < 0:
        raise ValueError("N")
    return sum_resid / (n + m)
