import io

import pytest

from tools.cbb_capture_actions_reader import read_verified_capture
from tools.test_cbb_capture_action_metadata import data
from tools.test_cbb_capture_artifact import evidence, make_zip

_ROOT = "/repos/bighauss/Sportsedge/actions"


def scenario():
    raw = make_zip()
    _, observed, _ = evidence(raw)
    pin, run, jobs, artifacts = data()
    artifacts["artifacts"][0].update(size_in_bytes=observed.archive_size, digest=observed.archive_digest)
    paths = [
        _ROOT + "/runs/10/attempts/2",
        _ROOT + "/runs/10/attempts/2/jobs?per_page=2",
        _ROOT + "/runs/10/artifacts?name=cbb-source-sealed-10-2&per_page=2",
    ]
    return raw, pin, dict(zip(paths, (run, jobs, artifacts)))


def test_reads_pinned_resources_and_capped_archive_by_id():
    raw, pin, replies = scenario()
    called = []

    def get_json(path):
        called.append(path)
        return replies[path]

    def open_archive(path):
        assert path == _ROOT + "/artifacts/11/zip"
        called.append(path)
        return io.BytesIO(raw)

    proof = read_verified_capture(pin, get_json=get_json, open_archive=open_archive)
    assert proof.ciphertext == b"synthetic ciphertext"
    assert called == [*replies, _ROOT + "/artifacts/11/zip"]


def test_no_archive_download_for_wrong_attempt_or_oversized_metadata():
    raw, pin, replies = scenario()
    with pytest.raises(ValueError, match="^CBB_ACTION_METADATA$"):
        replies[next(iter(replies))]["run_attempt"] = 1
        read_verified_capture(pin, get_json=replies.__getitem__, open_archive=lambda _: pytest.fail("downloaded"))
    _, pin, replies = scenario()
    replies[next(reversed(replies))]["artifacts"][0]["size_in_bytes"] = 999_999_999
    with pytest.raises(ValueError, match="^CBB_ARTIFACT_ARCHIVE_SIZE$"):
        read_verified_capture(pin, get_json=replies.__getitem__, open_archive=lambda _: pytest.fail("downloaded"))


def test_refuses_truncated_oversize_and_changed_bytes():
    raw, pin, replies = scenario()
    for actual, reason in [(raw[:-1], "SIZE"), (raw + b"x", "SIZE"), (b"x" + raw[1:], "DIGEST")]:
        opened = io.BytesIO(actual)
        with pytest.raises(ValueError, match="CBB_ARTIFACT_ARCHIVE_" + reason):
            read_verified_capture(pin, get_json=replies.__getitem__, open_archive=lambda _: opened)
        assert opened.closed


def test_reader_errors_never_surface_underlying_provider_details():
    _, pin, _ = scenario()

    def failed(_path):
        raise OSError("FAKE_TOKEN_AND_SIGNED_REDIRECT")

    with pytest.raises(ValueError, match="^CBB_ACTION_METADATA_READ$") as captured:
        read_verified_capture(pin, get_json=failed, open_archive=failed)
    assert captured.value.__suppress_context__


def test_credentialed_raw_cbb_uses_direct_read_transport_and_holds_redirect():
    from unittest.mock import MagicMock, patch
    from urllib.error import HTTPError
    from tools import cbb_private_source_run as src

    url = src.CAP.BASE + "?season=2027"
    opener = MagicMock()
    response = opener.open.return_value.__enter__.return_value
    response.status = 200
    response.geturl.return_value = url
    response.headers = {"Content-Type": "application/json"}
    response.read.return_value = b"[]"

    with patch.object(src.CAP, "build_opener", return_value=opener) as build:
        assert src._get_cbbd_raw(url, "fake-key") == b"[]"
        assert build.call_args.args[0] is src.CAP._NoRedirect
        assert opener.open.call_args.args[0].get_header("Authorization") == "Bearer fake-key"
        opener.open.side_effect = HTTPError(url, 302, "synthetic", {}, None)
        with pytest.raises(ValueError, match="PROVIDER_HTTP_STATUS_302"):
            src._get_cbbd_raw(url, "fake-key")
        assert opener.open.call_count == 2
