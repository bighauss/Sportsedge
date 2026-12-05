"""Per-game exposure cap for the RANKED section of delivered cards. PAPER / 0u / NON_COUNTED.

Owner-approved (#57 c7438799503), spec verified by Rocky (#57 c7439278409): research/card_exposure/SPEC.md,
reference implementation research/card_exposure/exposure_cap.py (commit 7892caf8). Binds CBB, CFB and NFL cards.
PGA stays uncapped until its own correlation key is specced.

  * Correlated = every row on the same game (all families and periods).
  * Keep the CAP best-ranked rows of each game in RANKED; the rest are tagged UNRANKED_EXPOSURE_CAP and listed
    below RANKED. They stay in the full record and are graded and CLV-tracked. No row is dropped.
  * Order inside RANKED is unchanged. No probability, price or threshold changes.
  * Each ranked list gets its own tag key (rows can sit in more than one list); an invalid cap fails closed.
  * Hard maximum: the cap may be tightened (1 or 2) but never raised above the approved 3 (#57 c7443891721).
  * Event identity: rows are grouped by the event key the runner supplies. Keys that differ only in case,
    whitespace or spacing around '@' are the same event spelled two ways; that fails closed
    (EXPOSURE_CAP_EVENT_ID_INCONSISTENT) instead of letting a variant spelling escape the cap.

Also a post-processor for runner JSON that this lane does not edit (CFB/CBB runners have open PRs):
  python3 sportsedge/cards/card_exposure_cap.py CARD.json --rows-path card.rows --rank rank --out CAPPED.json
"""
import argparse, json
from collections import defaultdict
from pathlib import Path

CAP = 3
MAX_CAP = 3   # owner-approved ceiling (#57 c7438799503); raising it needs a new owner approval
DEMOTED = "UNRANKED_EXPOSURE_CAP"
CAPPED_SPORTS = ("CBB", "CFB", "NFL")


def check_cap(cap):
    """The verified rule is an integer row count in 1..MAX_CAP. None / 0 / negative / non-int / above MAX_CAP fail closed."""
    if type(cap) is not int or not 1 <= cap <= MAX_CAP:
        raise ValueError(f"EXPOSURE_CAP_INVALID: {cap!r} (ranked rows per game must be an int in 1..{MAX_CAP})")
    return cap


def canonical_event(k):
    """Identity used for grouping: case-folded, whitespace collapsed, no spaces around '@'."""
    if not isinstance(k, str) or not k.strip():
        raise ValueError(f"EXPOSURE_CAP_GAME_KEY_MISSING: {k!r}")
    return "@".join(" ".join(part.split()) for part in k.casefold().split("@"))


def cap_ranked(rows, cap=CAP, game=lambda r: r["game"], tag=None):
    """`rows` must already be in ranked order (best first). Returns (ranked, demoted), both in that order.

    Does not mutate rows unless `tag` is given; then it writes only r[tag] = "RANKED" or UNRANKED_EXPOSURE_CAP.
    A row object that appears in two ranked lists (e.g. the validated card and the second opinion) must be
    tagged under a different `tag` per list, so one list's result never overwrites the other's (#57 c7443642933)."""
    check_cap(cap)
    seen, spelled = defaultdict(int), {}
    ranked, demoted = [], []
    for r in rows:
        raw = game(r)
        k = canonical_event(raw)
        if spelled.setdefault(k, raw) != raw:
            raise ValueError(f"EXPOSURE_CAP_EVENT_ID_INCONSISTENT: {spelled[k]!r} vs {raw!r}")
        seen[k] += 1
        (ranked if seen[k] <= cap else demoted).append(r)
    if tag:
        for r in ranked:
            r[tag] = "RANKED"
        for r in demoted:
            r[tag] = DEMOTED
    assert len(ranked) + len(demoted) == len(rows)
    return ranked, demoted


def _walk(doc, path):
    *head, last = path.split(".")
    for p in head:
        doc = doc[p]
    return doc, last


def postprocess(doc, rows_path, rank_key, cap=CAP, game_key="game"):
    """Cap a runner's ranked list in place: RANKED rows keep their list (renumbered 1..n in `rank_key`);
    demoted rows move to `<list>_unranked_exposure_cap` with their original rank kept as `original_<rank_key>`."""
    parent, last = _walk(doc, rows_path)
    rows = sorted(parent[last], key=lambda r: r[rank_key])
    ranked, demoted = cap_ranked(rows, cap, lambda r: r[game_key], tag="exposure_cap")
    for r in rows:
        r["original_" + rank_key] = r[rank_key]
    for i, r in enumerate(ranked, 1):
        r[rank_key] = i
    for r in demoted:
        r[rank_key] = None
    parent[last] = ranked
    parent[last + "_unranked_exposure_cap"] = demoted
    parent["exposure_cap_rule"] = dict(ranked_rows_per_game=cap, spec="research/card_exposure/SPEC.md",
                                       verified="#57 c7439278409", demoted=len(demoted))
    return doc


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("card"); ap.add_argument("--rows-path", required=True, help="dotted path to the ranked list")
    ap.add_argument("--rank", required=True, help="rank field, smaller = better"); ap.add_argument("--game", default="game")
    ap.add_argument("--cap", type=int, default=CAP); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    if out.exists():
        raise SystemExit("OUT_EXISTS: never overwrite a delivered card")
    d = postprocess(json.loads(Path(a.card).read_text()), a.rows_path, a.rank, a.cap, a.game)
    out.write_text(json.dumps(d, indent=1, default=str) + "\n")
    print(json.dumps(_walk(d, a.rows_path)[0]["exposure_cap_rule"]))
