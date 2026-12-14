"""Shared whole-block resampling for PAPER research. No CI below five blocks."""
from __future__ import annotations

import math
import random

MIN_BLOCKS = 5


def block_bootstrap(by_block, statistic, *, reps=2000, seed=7, block_unit):
    """Resample nonempty blocks with replacement and calculate a scalar statistic.

    The callback accepts a list of blocks (not individual rows). The same
    callback computes the original point estimate and every replicate.
    """
    if type(reps) is not int or reps < 2:
        raise ValueError("INVALID_BOOTSTRAP_REPS")
    if type(seed) is not int or not isinstance(block_unit, str) or not block_unit.strip():
        raise ValueError("INVALID_BOOTSTRAP_PROVENANCE")
    blocks = [by_block[k] for k in sorted(by_block, key=repr) if by_block[k]]
    result = {"mean": None, "ci95": None, "blocks": len(blocks),
              "block_unit": block_unit, "seed": seed, "reps": reps,
              "state": "INSUFFICIENT_BLOCKS"}
    if not blocks:
        return result

    def evaluate(sample):
        value = float(statistic(sample))
        if not math.isfinite(value):
            raise ValueError("NONFINITE_BOOTSTRAP_STAT")
        return value

    result["mean"] = evaluate(blocks)
    if len(blocks) < MIN_BLOCKS:
        return result

    rng = random.Random(seed)
    values = sorted(evaluate([blocks[rng.randrange(len(blocks))] for _ in blocks])
                    for _ in range(reps))
    result["ci95"] = [values[int(.025 * (reps - 1))],
                      values[math.ceil(.975 * (reps - 1))]]
    result["state"] = "EXPLORATORY_FEW_BLOCKS" if len(blocks) < 30 else "RESEARCH_ONLY"
    return result


def mean_difference(by_block, *, reps=2000, seed=7, block_unit):
    """Row-weighted paired mean difference while preserving block dependence."""
    if any(not math.isfinite(v) for b in by_block.values() for v in b):
        raise ValueError("NONFINITE_BOOTSTRAP_DIFF")
    cells = {k: (sum(v), len(v)) for k, v in by_block.items() if v}
    return block_bootstrap(cells, lambda sample: sum(s for s, _ in sample) / sum(n for _, n in sample),
                           reps=reps, seed=seed, block_unit=block_unit)
