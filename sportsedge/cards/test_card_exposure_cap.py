import json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import card_exposure_cap as X  # noqa: E402
import importlib.util  # noqa: E402

spec = importlib.util.spec_from_file_location("ref_cap", ROOT / "research" / "card_exposure" / "exposure_cap.py")
REF = importlib.util.module_from_spec(spec); spec.loader.exec_module(REF)
DEC4 = [r for r in json.loads((ROOT / "research/card_exposure/dec4_cbb_card_ranked_rows.json").read_text())
        if r["section"] == "ranked"]


def test_matches_verified_reference_on_dec4_card_for_every_cap():
    for cap in (1, 2, 3):                     # 4 was the research recut; production refuses > 3
        rows = sorted((dict(r) for r in DEC4), key=lambda r: r["rank"])
        ranked, demoted = X.cap_ranked(rows, cap)
        rr, rd = REF.apply_cap([dict(r) for r in DEC4], cap)
        assert [r["rank"] for r in ranked] == [r["rank"] for r in rr]
        assert [r["rank"] for r in demoted] == [r["rank"] for r in rd]


def test_default_cap_and_scope():
    assert X.CAP == 3 and X.CAPPED_SPORTS == ("CBB", "CFB", "NFL")


def test_missing_game_key_fails_closed():
    try:
        X.cap_ranked([dict(game="")], 3)
    except ValueError as e:
        assert "GAME_KEY_MISSING" in str(e)
    else:
        raise AssertionError


def test_postprocess_cfb_shape_moves_rows_never_drops():
    rows = [dict(rank=i, game="A" if i % 2 else "B", pick=str(i)) for i in range(1, 11)]
    doc = {"card": {"rows": [dict(r) for r in rows]}}
    X.postprocess(doc, "card.rows", "rank")
    c = doc["card"]
    assert [r["rank"] for r in c["rows"]] == list(range(1, 7))
    assert [r["original_rank"] for r in c["rows"]] == [1, 2, 3, 4, 5, 6]
    assert [r["original_rank"] for r in c["rows_unranked_exposure_cap"]] == [7, 8, 9, 10]
    assert all(r["rank"] is None for r in c["rows_unranked_exposure_cap"])
    assert c["exposure_cap_rule"]["demoted"] == 4
    assert sorted(r["pick"] for r in c["rows"] + c["rows_unranked_exposure_cap"]) == sorted(r["pick"] for r in rows)


def test_cli_refuses_to_overwrite(tmp_path):
    import subprocess
    card = tmp_path / "c.json"; card.write_text(json.dumps({"card": {"rows": [dict(rank=1, game="A")]}}))
    out = tmp_path / "o.json"; out.write_text("prior")
    r = subprocess.run([sys.executable, str(HERE / "card_exposure_cap.py"), str(card), "--rows-path", "card.rows",
                        "--rank", "rank", "--out", str(out)], capture_output=True, text=True)
    assert r.returncode != 0 and out.read_text() == "prior"


def test_two_rankings_of_shared_rows_keep_independent_tags():
    """#57 c7443642933 reproduction: the same row objects ranked in two orders (validated card vs second
    opinion) must not overwrite each other's exposure tags."""
    rows = [dict(game="G", id=i) for i in range(4)]
    card_ranked, card_demoted = X.cap_ranked(rows, 3, tag="card_exposure_cap")
    lean_ranked, lean_demoted = X.cap_ranked(list(reversed(rows)), 3, tag="second_opinion_exposure_cap")
    assert [r["id"] for r in card_demoted] == [3] and [r["id"] for r in lean_demoted] == [0]
    assert all(r["card_exposure_cap"] == "RANKED" for r in card_ranked)
    assert all(r["card_exposure_cap"] == X.DEMOTED for r in card_demoted)
    assert all(r["second_opinion_exposure_cap"] == "RANKED" for r in lean_ranked)
    assert rows[0]["card_exposure_cap"] == "RANKED" and rows[0]["second_opinion_exposure_cap"] == X.DEMOTED


def test_invalid_cap_fails_closed():
    for bad in (None, 0, -1, 2.5, True, "3", 4, 10 ** 6):
        try:
            X.cap_ranked([dict(game="G")], bad)
        except ValueError as e:
            assert "EXPOSURE_CAP_INVALID" in str(e)
        else:
            raise AssertionError(bad)


def test_tighter_caps_allowed_looser_refused():
    rows = [dict(game="G", id=i) for i in range(4)]
    assert [len(X.cap_ranked(rows, c)[0]) for c in (1, 2, 3)] == [1, 2, 3]


def test_variant_spellings_of_one_event_fail_closed():
    """#57 c7443891721: casing / whitespace variants must not evade the per-game cap."""
    for variant in ("ucla @ michigan", "UCLA  @ Michigan", "UCLA@Michigan", " UCLA @ Michigan", "UCLA @ MICHIGAN"):
        rows = [dict(game="UCLA @ Michigan", id=i) for i in range(3)] + [dict(game=variant, id=3)]
        try:
            X.cap_ranked(rows)
        except ValueError as e:
            assert "EXPOSURE_CAP_EVENT_ID_INCONSISTENT" in str(e)
        else:
            raise AssertionError(variant)
    for bad in (None, "", "  ", 7):
        try:
            X.cap_ranked([dict(game=bad)])
        except ValueError as e:
            assert "EXPOSURE_CAP_GAME_KEY_MISSING" in str(e)
        else:
            raise AssertionError(bad)


def test_postprocess_cli_refuses_cap_above_three(tmp_path):
    import subprocess, sys
    card = tmp_path / "card.json"
    card.write_text(json.dumps({"card": {"rows": [dict(game="G", rank=i) for i in range(1, 6)]}}))
    script = Path(X.__file__)
    bad = subprocess.run([sys.executable, str(script), str(card), "--rows-path", "card.rows", "--rank", "rank",
                          "--cap", "4", "--out", str(tmp_path / "o4.json")], capture_output=True, text=True)
    assert bad.returncode != 0 and "EXPOSURE_CAP_INVALID" in bad.stderr and not (tmp_path / "o4.json").exists()
    ok = subprocess.run([sys.executable, str(script), str(card), "--rows-path", "card.rows", "--rank", "rank",
                         "--out", str(tmp_path / "o3.json")], capture_output=True, text=True)
    assert ok.returncode == 0, ok.stderr
    out = json.loads((tmp_path / "o3.json").read_text())["card"]
    assert len(out["rows"]) == 3 and len(out["rows_unranked_exposure_cap"]) == 2
