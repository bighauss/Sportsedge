import pathlib, sys
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from qbt1 import decide, slope


def test_slope_recovers_known_value_and_noise():
    r = np.random.default_rng(1)
    x = r.normal(0, 3, 4000)
    wk = [i // 14 for i in range(4000)]
    hit = slope(x, 0.5 * x + r.normal(0, 13, 4000), wk)
    assert hit["ci95"][0] < 0.5 < hit["ci95"][1] and hit["ci95"][0] > 0
    assert abs(slope(x, r.normal(0, 13, 4000), wk)["slope"]) < 0.25


def test_decision_table():
    assert decide([0.01, 0.9]) == "FORWARD_TEST"
    assert decide([-0.2, 0.29]) == "CLOSED"
    assert decide([-0.5, -0.1]) == "CLOSED"
    assert decide([-0.1, 0.30]) == "INCONCLUSIVE"
    assert decide([0.0, 0.5]) == "INCONCLUSIVE"
