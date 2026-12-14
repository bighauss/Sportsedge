from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from sportsedge.control_center import RunRegistry
from sportsedge.control_center_api import create_server
from sportsedge.test_control_center_command import activate

TOKEN = "A" * 43


def test_http_requires_token_and_shared_backend_deduplicates():
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        activate(root)
        p=root/"command-api.token"
        p.write_text(TOKEN)
        p.chmod(0o600)
        with create_server(root, port=0) as server:
            t=Thread(target=server.serve_forever)
            t.start()

            def request(body, token=TOKEN, path="/v1/commands"):
                c=HTTPConnection("127.0.0.1",server.server_port,timeout=3)
                headers={"Content-Type":"application/json"}
                if token:
                    headers["Authorization"]="Bearer "+token
                try:
                    c.request("POST",path,body,headers)
                    r=c.getresponse()
                    return r.status,json.loads(r.read())
                finally:
                    c.close()

            try:
                assert request(b'{"command":"Run it NFL"}',None)[0]==401
                assert request(b'{"command":"Run it NFL"}',"B"*43)[0]==401
                assert request(b'{"command":"Run it NFL","model":"fake"}')[0]==400
                assert request(b'{"command":"Run it NFL","command":"Run it CBB"}')[0]==400
                assert request(b"x"*2049)[0]==413
                assert request(b'{}',path="/v1/files")[0]==404
                assert RunRegistry(root).list_runs()==[]
                with ThreadPoolExecutor(max_workers=6) as pool:
                    results=list(pool.map(request,[b'{"command":"Run it NFL"}',
                                                   b'{"command":"SportsEdge run NFL"}']*3))
                assert {status for status,_ in results}=={200}
                assert len({r["runs"][0]["run_id"] for _,r in results})==1
                assert len(RunRegistry(root).list_runs())==1
                assert TOKEN not in str(results) and "snapshot_sha256" not in str(results)
            finally:
                server.shutdown()
                t.join()


def test_api_refuses_world_readable_token():
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        p=root/"command-api.token"
        p.write_text(TOKEN)
        p.chmod(0o644)
        try:
            create_server(root,port=0)
        except ValueError:
            pass
        else:
            raise AssertionError("an insecure token file must prevent startup")


def test_local_api_rejects_expect_and_masks_backend_failure():
    from unittest.mock import patch
    import sqlite3
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        activate(root)
        p = root / "command-api.token"
        p.write_text(TOKEN)
        p.chmod(0o600)
        with create_server(root, port=0) as server:
            t = Thread(target=server.serve_forever)
            t.start()
            def request(extra):
                c = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                try:
                    c.request("POST", "/v1/commands", b'{"command":"Run it NFL"}',
                              {"Authorization": "Bearer " + TOKEN,
                               "Content-Type": "application/json", **extra})
                    response = c.getresponse()
                    return response.status, json.loads(response.read())
                finally:
                    c.close()
            try:
                assert request({"Expect": "100-continue"})[0] == 417
                assert request({"Authorization": "Bearer " + "\u00e9" * 43})[0] == 401
                with patch("sportsedge.control_center_api.submit_command",
                           side_effect=sqlite3.OperationalError("private path")):
                    assert request({}) == (503, {"status": "COMMAND_SERVICE_UNAVAILABLE"})
                assert RunRegistry(root).list_runs() == []
            finally:
                server.shutdown()
                t.join()
