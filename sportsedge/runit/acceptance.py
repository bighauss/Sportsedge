"""Cross-agent acceptance comparison (owner spec, Dec 17 2026).

Two independently authenticated agents run the same DraftKings screenshots through the
canonical service. Each run yields an acceptance fingerprint: one sha256 per section of the
owner's list, computed from the private card. Comparing two fingerprints says EQUAL or
DIFFERENT per section and never shows a line, price or probability, so the report is safe
to publish. A section a sport's engine does not produce is NOT_PRODUCED by name; it is
never silently left out.

The same comparison serves all five sports. Card-level extractors exist for CBB; the other
engines get theirs as each one's card shape is pinned, and until then those sections read
NOT_PRODUCED (which fails acceptance, as it should).

    python3 -m sportsedge.runit.acceptance A.json B.json

A.json and B.json are each agent's receipt with its "acceptance" block."""
import hashlib
import json
import sys

# Owner's list, in order. Every section must be EQUAL for a PASS.
SECTIONS = (
    "extracted_markets",          # markets, lines and odds the service admitted
    "canonical_capture",          # canonical board hash + screenshot hash
    "event_team_mapping",
    "data_snapshots",
    "model_policy_versions",
    "simulation_config",
    "projected_scores",
    "projected_spreads_totals",
    "market_probabilities",
    "fair_odds",
    "expected_value",
    "rankings",
    "approved_units",
    "held_excluded",
    "final_card_hash",
    "receipt_id",
)


def _h(obj):
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode()
    return hashlib.sha256(raw).hexdigest()


def _fair(p):
    if not isinstance(p, (int, float)) or not 0 < p < 1:
        return None
    return round(-100 * p / (1 - p), 2) if p >= 0.5 else round(100 * (1 - p) / p, 2)


def _cbb_sections(card, extra):
    rows = [r for r in card.get("rows") or [] if isinstance(r, dict)]
    markets = [(r.get("game_id"), m) for r in rows for m in r.get("markets") or [] if isinstance(m, dict)]
    ladders = [x for x in (extra.get("ladders") or []) if isinstance(x, dict)]

    def probs(m):
        return {"model": m.get("model_prob"), "blend": (m.get("blend") or {}).get("prob")}

    def fair(m):
        out = {}
        for name, pr in probs(m).items():
            if isinstance(pr, dict):
                out[name] = {side: _fair(p) for side, p in sorted(pr.items()) if side != "push"}
        return out

    return {
        "extracted_markets": _h({"board": extra.get("board_rows"),
                                 "quotes": [(g, m.get("market"), m.get("quote")) for g, m in markets],
                                 "ladders": [(x.get("game_id"), x.get("kind"), x.get("line"), x.get("price"))
                                             for x in ladders]}),
        "event_team_mapping": _h([(r.get("game_id"), r.get("home_team_id"), r.get("away_team_id"),
                                   r.get("neutral"), r.get("tipoff_utc")) for r in rows]
                                 + [extra.get("screenshot_bindings")]),
        "data_snapshots": _h({"input": card.get("input_sha256"), "ratings": card.get("ratings_receipt"),
                              "prior": extra.get("prior_census")}),
        "model_policy_versions": _h({k: card.get(k) for k in ("model_version", "model_code_sha256",
                                                               "card_builder_sha256", "schema")}),
        "simulation_config": _h(extra.get("config")),
        "projected_scores": _h([(r.get("game_id"), (r.get("projection") or {}).get("home_points"),
                                 (r.get("projection") or {}).get("away_points")) for r in rows]),
        "projected_spreads_totals": _h([(r.get("game_id"), (r.get("projection") or {}).get("margin"),
                                         (r.get("projection") or {}).get("total")) for r in rows]),
        "market_probabilities": _h([(g, m.get("market"), probs(m), m.get("market_novig_prob")) for g, m in markets]
                                   + [(x.get("game_id"), x.get("kind"), x.get("line"), x.get("model_prob"), x.get("push"),
                                       x.get("market_novig")) for x in ladders]),
        "fair_odds": _h([(g, m.get("market"), fair(m)) for g, m in markets]
                        + [(x.get("game_id"), x.get("kind"), x.get("line"),
                            [_fair(p) for p in (x.get("model_prob") or ())]) for x in ladders]),
        "expected_value": _h([(g, m.get("market"), m.get("paper_ev_per_1u_at_price"),
                               (m.get("blend") or {}).get("paper_ev_per_1u_at_price")) for g, m in markets]
                             + [(x.get("game_id"), x.get("kind"), x.get("line"), x.get("paper_ev"), x.get("blend_ev"))
                                for x in ladders]),
        "approved_units": _h({"card": card.get("approved_stake_u"),
                              "rows": [(r.get("game_id"), r.get("approved_stake_u"), r.get("stake_u")) for r in rows],
                              "markets": [(g, m.get("market"), m.get("approved_stake_u"), m.get("stake_u"))
                                          for g, m in markets]}),
        "held_excluded": _h({"rows": [(r.get("game_id"), r.get("status"), r.get("pass_reason")) for r in rows],
                             "markets": [(g, m.get("market"), m.get("status"), m.get("pass_reason"),
                                          m.get("blowout_excluded")) for g, m in markets],
                             "unmatched": extra.get("quotes_unmatched"),
                             "missing": extra.get("missing_families")}),
        "final_card_hash": card.get("card_sha256"),
    }


CARD_SECTIONS = {"CBB": _cbb_sections}


def card_sections(sport, card, extra=None):
    """Hashes of the engine's private card, by section. Values never leave this function."""
    maker = CARD_SECTIONS.get(sport)
    if not maker or not isinstance(card, dict):
        return {}
    return maker(card, extra if isinstance(extra, dict) else {})


def fingerprint(sport, receipt):
    """The acceptance block for one receipt: card-section hashes the engine attached as
    `acceptance_card`, plus receipt-level hashes. Hashes only."""
    receipt = receipt if isinstance(receipt, dict) else {}
    out = dict.fromkeys(SECTIONS)
    out.update({k: v for k, v in (receipt.get("acceptance_card") or {}).items() if k in out})
    conv = receipt.get("board_conversion") or {}
    capture = {"board": conv.get("board_sha256"), "screenshot": receipt.get("screenshot_sha256"),
               "odds_snapshot": receipt.get("odds_snapshot_sha256")}
    out["canonical_capture"] = _h(capture) if any(capture.values()) else None
    out["rankings"] = _h(receipt.get("ranking")) if "ranking" in receipt else out["rankings"]
    versions = {k: receipt.get(k) for k in ("canonical_engine", "model_sha256", "code_sha256", "commit_sha")}
    if out["model_policy_versions"] is not None or any(versions.values()):
        out["model_policy_versions"] = _h([out["model_policy_versions"], versions])
    out["receipt_id"] = receipt.get("request_key")
    return {"sport": sport, "sections": out}


def compare(a, b):
    """EQUAL / DIFFERENT / NOT_PRODUCED per section; PASS only when every section is EQUAL."""
    sa, sb = (a or {}).get("sections") or {}, (b or {}).get("sections") or {}
    report = {}
    for name in SECTIONS:
        x, y = sa.get(name), sb.get(name)
        if x is None or y is None:
            report[name] = "NOT_PRODUCED"
        else:
            report[name] = "EQUAL" if x == y else "DIFFERENT"
    same_sport = (a or {}).get("sport") == (b or {}).get("sport")
    verdict = "PASS" if same_sport and all(v == "EQUAL" for v in report.values()) else "FAIL"
    return {"verdict": verdict, "same_sport": same_sport, "sections": report}


def compare_all(docs):
    """Every agent against the first: PASS only when each pairing passes, so more agents can join."""
    pairs = [compare(docs[0], other) for other in docs[1:]]
    verdict = "PASS" if pairs and all(p["verdict"] == "PASS" for p in pairs) else "FAIL"
    return {"verdict": verdict, "agents": len(docs), "against_first": pairs}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) < 2:
        print("usage: python3 -m sportsedge.runit.acceptance A.json B.json [C.json ...]", file=sys.stderr)
        return 2
    docs = []
    for path in argv:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        docs.append(doc.get("acceptance") if isinstance(doc, dict) and "acceptance" in doc else doc)
    result = compare(*docs) if len(docs) == 2 else compare_all(docs)
    print(json.dumps(result, indent=2))
    return 0 if result["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
