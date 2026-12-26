import csv, importlib.util, math, os

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("cbb_s1", os.path.join(HERE, "cbb_s1.py"))
M = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(M)


def synth(n_days=30, teams=24, seed=1, hca_pts=3.5, start="2026-11-01"):
    """Additive synthetic league: known pace and efficiency effects, fixed HCA."""
    from datetime import date, timedelta
    rng = np.random.default_rng(seed)
    pace = rng.normal(0, 3, teams); off = rng.normal(0, 6, teams); de = rng.normal(0, 6, teams)
    games, k, d0 = [], 0, date.fromisoformat(start)
    for d in range(n_days):
        day = (d0 + timedelta(days=d)).isoformat()
        perm = rng.permutation(teams)
        for i in range(0, teams, 2):
            h, a = int(perm[i]), int(perm[i + 1])
            neutral = bool(rng.random() < 0.2)
            poss = 68 + pace[h] + pace[a] + rng.normal(0, 2)
            hh = 0.0 if neutral else hca_pts / poss * 100
            eh = 105 + off[h] + de[a] + hh / 2; ea = 105 + off[a] + de[h] - hh / 2
            games.append({"id": k, "day": day, "tip": day + "T20:00:00Z", "h": h, "a": a,
                          "hp": round(eh * poss / 100 + rng.normal(0, 4)), "ap": round(ea * poss / 100 + rng.normal(0, 4)),
                          "poss": poss, "neutral": neutral, "dk": None})
            k += 1
    return games, pace


# ---------------------------------------------------------------- hostile inputs fail closed
def test_duplicate_game_id_fails_closed():
    g, _ = synth(3)
    with pytest.raises(M.FailClosed, match="DUPLICATE_GAME_ID"):
        M.validate_games(g + [dict(g[0])])


def test_duplicate_pairing_same_day_fails_closed():
    g, _ = synth(3)
    dup = dict(g[0], id="other", h=g[0]["a"], a=g[0]["h"])
    with pytest.raises(M.FailClosed, match="DUPLICATE_PAIRING"):
        M.validate_games(g + [dup])


@pytest.mark.parametrize("field", ["hp", "ap", "poss"])
def test_nan_or_inf_fails_closed(field):
    g, _ = synth(3)
    for bad in (float("nan"), float("inf")):
        h = [dict(x) for x in g]; h[5][field] = bad
        with pytest.raises(M.FailClosed, match="NON_FINITE"):
            M.validate_games(h)


def test_future_final_in_training_fails_closed():
    g, _ = synth(5)
    with pytest.raises(M.FailClosed, match="FUTURE_FINAL_IN_TRAIN"):
        M.validate_games(g, freeze_iso=g[-1]["day"])          # last day's finals are not before the freeze


def test_windows_never_train_on_or_after_freeze():
    g, _ = synth(12)
    rows = [{"id": x["id"], "freeze": "2026-11-09", "day": x["day"]} for x in g if "2026-11-09" <= x["day"] < "2026-11-13"]
    for fz, train, test in M.windows(g, rows):
        assert max(x["day"] for x in train) < fz <= min(x["day"] for x in test)


def test_row_for_missing_game_fails_closed():
    g, _ = synth(12)
    with pytest.raises(M.FailClosed, match="ROW_GAME_MISSING"):
        list(M.windows(g, [{"id": "ghost", "freeze": "2026-11-09", "day": "2026-11-09"}]))


def test_unrated_team_is_not_projected():
    g, _ = synth(10)
    em = M.fit_eff(g, 3, math.inf, 5.0); pm = M.fit_pace(g, 3)
    assert M.project(em, pm, (68, 105), {"h": 999, "a": g[0]["a"], "neutral": False}) is None


def test_non_finite_projection_fails_closed():
    g, _ = synth(10)
    em = M.fit_eff(g, 3, math.inf, 5.0); pm = M.fit_pace(g, 3)
    with pytest.raises(M.FailClosed, match="NON_FINITE_PROJECTION"):
        M.project(em, pm, (float("nan"), 105), dict(g[0]))


# ---------------------------------------------------------------- structural pieces
def test_fixed_hca_equals_prior_and_shrunk_hca_moves_toward_prior():
    g, _ = synth(30, hca_pts=3.5)
    ix, T, b_inf = M.fit_eff(g, 3, math.inf, 1.0)
    assert b_inf[2 * T + 1] == 1.0
    free = M.fit_eff(g, 3, 0.0, 0.0)[2][2 * T + 1]
    big = M.fit_eff(g, 3, 1e6, 1.0)[2][2 * T + 1]
    mid = M.fit_eff(g, 3, 200.0, 1.0)[2][2 * T + 1]
    assert abs(big - 1.0) < 0.05 and min(free, 1.0) <= mid <= max(free, 1.0)
    assert abs(free - 3.5 / 68 * 100) < 2.0                    # free column recovers the true per-100 HCA


def test_pace_ridge_is_additive_and_recovers_team_pace():
    g, pace = synth(40)
    px, T, b = M.fit_pace(g, 1.0)
    est = np.array([b[px[t]] for t in range(len(pace))])
    assert np.corrcoef(est, pace)[0, 1] > 0.95
    assert abs(b[T] + 2 * est.mean() - 68 - 2 * pace.mean()) < 0.5


def test_recent_levels_use_last_days_and_fall_back_when_thin():
    g, _ = synth(30)
    for x in g:
        x["poss"] = 80.0 if x["day"] < "2026-11-20" else 60.0
    assert M.recent_levels(g, "2026-12-01", 7)[0] == 60.0
    assert 60.0 < M.recent_levels(g, "2026-12-01", None)[0] < 80.0
    assert M.recent_levels(g[:20], "2026-12-01", 7)[0] == M.recent_levels(g[:20], "2026-12-01", None)[0]


def test_choose_is_deterministic_and_refuses_empty():
    s = {"b": {"objective": 1.0}, "a": {"objective": 1.0}, "c": {"objective": 2.0}}
    assert M.choose(s) == "a"
    with pytest.raises(M.FailClosed):
        M.choose({})


def test_spec_key_round_trip():
    k = M.spec_key(3.0, 1.0, None, math.inf)
    assert M.parse_key(k) == {"lam_e": 3.0, "lam_p": 1.0, "recent_days": None, "lam_h": math.inf}


def test_grid_scores_ignore_holdout_rows_and_score_refuses_leaky_params():
    rows = [{"id": 1, "day": "2026-12-05", "act_total": 140, "act_margin": 3, "act_poss": 68, "neutral": False},
            {"id": 2, "day": "2026-12-06", "act_total": 999, "act_margin": 99, "act_poss": 99, "neutral": False}]
    proj = {"k": {1: {"total": 141, "margin": 2, "possessions": 67}}}
    out = M.grid_scores(rows + [dict(rows[0], id=3, day="2026-12-01")],
                        {"k": {**proj["k"], 3: {"total": 141, "margin": 2, "possessions": 67}}})
    assert out["k"]["n"] == 2 and out["k"]["total_mae"] == 1.0
    with pytest.raises(M.FailClosed, match="LEAKAGE"):
        M.score(rows, proj["k"], {"fit_days": ["2026-11-12", "2026-12-06"]})


def test_load_torvik_parses_site_and_drops_d2(tmp_path):
    box = ["11/8/24", 200.0, "Away U", "Home U"] + [1.0] * 14 + [70.0] + [1.0] * 14 + [75.0, 68.5]
    base = ["x"] * 55
    r1 = list(base); r1[0] = "g1"; r1[1] = "11/8/24"; r1[2] = "ASun at SC"; r1[3] = "1 Away U at 2 Home U"; r1[50] = repr(box)
    r2 = list(r1); r2[0] = "g2"; r2[3] = "1 Away U vs. 2 Home U"
    r3 = list(r1); r3[0] = "g3"; r3[2] = "D2 at SC"
    r4 = list(r1); r4[0] = "g4"; r4[50] = repr(box[:34] + [float("nan")])
    p = tmp_path / "s.csv"
    with open(p, "w", newline="") as f:
        csv.writer(f).writerows([r1, r2, r3, r4])
    g = M.load_torvik(str(p))
    assert [x["id"] for x in g] == ["g1", "g2"]
    assert g[0]["h"] == "Home U" and g[0]["hp"] == 75.0 and g[0]["ap"] == 70.0 and g[0]["poss"] == 68.5
    assert g[0]["neutral"] is False and g[1]["neutral"] is True and g[0]["day"] == "2024-11-08"


def test_prereg_params_sha_mismatch_refuses_to_score(tmp_path):
    pr = tmp_path / "PREREG.md"; pr.write_text("params sha256: `" + "0" * 64 + "`\n")
    pa = tmp_path / "p.json"; pa.write_text("{}")
    with pytest.raises(SystemExit, match="PARAMS_NOT_PREREGISTERED"):
        M.main(["score", "--params", str(pa), "--prereg", str(pr), "--out", str(tmp_path / "o.json")])


def test_forward_refuses_to_score_early_and_pre_start_rows():
    rows = [{"id": 1, "day": "2027-01-05", "tip": "2027-01-05T00:00:00Z", "act_total": 140, "proj_total": 141,
             "act_margin": 2, "proj_margin": 3}]
    with pytest.raises(M.FailClosed, match="NOT_DUE"):
        M.score_forward(rows, {1: {"total": 140, "margin": 2}}, "2027-02-01")
    with pytest.raises(M.FailClosed, match="PRE_FORWARD_ROW"):
        M.score_forward([dict(rows[0], day="2026-12-30")], {}, "2027-04-01")


def test_forward_rows_build_baseline_and_s1_end_to_end():
    g, _ = synth(80, start="2026-11-01")
    for x in g:
        x["id"] = str(x["id"])
    rows = M.forward_rows(g, start="2026-12-20")
    assert rows and min(r["day"] for r in rows) >= "2026-12-20"
    assert all(r["max_train_day"] < r["freeze"] <= r["day"] for r in rows)
    grid = {"lam_e": (3.0,), "lam_p": (1.0,), "recent_days": (14,), "lam_h": (math.inf,)}
    proj = M.project_grid(g, rows, 5.1, grid)[M.spec_key(3.0, 1.0, 14, math.inf)]
    out = M.score_forward(rows, proj, "2027-03-09", n_target=10_000, start="2026-12-20")
    assert out["n"] == len(rows) and set(out["primary"]) == {"S1_total", "S1_margin"}
