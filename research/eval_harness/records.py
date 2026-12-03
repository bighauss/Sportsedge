"""Standard evaluation record + provenance validation. One record = one game x one market x one book.

Required keys: sport, season, game_id, date, market, book, is_consensus, close_trust, actual, phase.
  market: 'spread' | 'total' | 'moneyline' (or 'h1_spread', 'h1_total', ...).
  line:   market expectation on the 'a' side scale: spread -> expected home margin (= -spread_home); total -> total line;
          moneyline -> None.
  actual: home margin (spread), total points (total), home win 1/0 (moneyline).
  price_a / price_b: American prices of side a (home / over) and b (away / under); None if unpriced.
Optional: point {arm: predicted margin/total}, prob {arm: P(side a)}, pit {arm: PIT of actual}, fav_a / fav_b (market favourite flags),
          bet_price_a / bet_price_b (price actually available when the model would bet, for CLV vs the close)."""

CLOSE_TRUST = ("verified_pregame_timestamp", "snapshot_pre_commence", "asserted_close_untimed", "archived_final_untimed", "opening", "unknown")
DEV_GRADE = ("verified_pregame_timestamp", "snapshot_pre_commence")
REQUIRED = ("sport", "season", "game_id", "date", "market", "book", "is_consensus", "close_trust", "actual", "phase")


class ProvenanceError(ValueError):
    pass


def validate(rec):
    for k in REQUIRED:
        if k not in rec: raise ProvenanceError(f"missing {k}")
    if rec["close_trust"] not in CLOSE_TRUST: raise ProvenanceError(f"bad close_trust {rec['close_trust']}")
    b = str(rec["book"]).lower()
    if rec["is_consensus"] and "draftkings" in b.replace(" ", ""):
        raise ProvenanceError("consensus line labelled DraftKings")
    if rec["is_consensus"] and not b.startswith("consensus"):
        raise ProvenanceError("consensus rows must use a consensus:* book key")
    if not rec["is_consensus"] and b.startswith("consensus"):
        raise ProvenanceError("consensus:* book key on a non-consensus row")
    return rec


def provenance_summary(records):
    from collections import Counter
    c = Counter((r["book"], r["is_consensus"], r["close_trust"]) for r in records)
    out = [dict(book=b, is_consensus=ic, close_trust=ct, n=n, development_grade=ct in DEV_GRADE) for (b, ic, ct), n in sorted(c.items(), key=str)]
    return out
