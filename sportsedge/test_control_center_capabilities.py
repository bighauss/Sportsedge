from http.client import HTTPConnection
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from sportsedge.control_center import SPORTS, RunRegistry
from sportsedge.control_center_api import create_server
from sportsedge.control_center_command import submit_command
from sportsedge.control_center_capabilities import capability_report


def test_five_sports_and_held_reasons_are_not_optimistic():
    statuses=capability_report()["sports"]
    assert tuple(statuses)==SPORTS
    assert statuses["NFL"]["execution"]=="RETAINED_DATA_REPLAY_VERIFIED"
    assert statuses["CBB"]["execution"]=="SYNTHETIC_REPLAY_VERIFIED"
    assert statuses["CFB"]["execution"]=="SYNTHETIC_DOME_REPLAY_VERIFIED"
    assert all(statuses[s]["command_hold"]=="NO_CANONICAL_CARD" for s in ("MLB","PGA"))
    assert not any(r["live_enabled"] for r in statuses.values())
    with TemporaryDirectory() as tmp:
        reg=RunRegistry(Path(tmp))
        assert submit_command(reg,"run all sports")["blocked"]=={
            s:r["command_hold"] for s,r in statuses.items() if r["command_hold"]
        }
        assert reg.list_runs()==[]


def test_capability_get_is_authenticated_and_read_only():
    with TemporaryDirectory() as tmp:
        root=Path(tmp); p=root/"command-api.token"; token="D"*43
        p.write_text(token); p.chmod(0o600)
        with create_server(root,port=0) as srv:
            t=Thread(target=srv.serve_forever); t.start()
            def request(headers):
                c=HTTPConnection("127.0.0.1",srv.server_port,timeout=3)
                try:
                    c.request("GET","/v1/capabilities",headers=headers)
                    r=c.getresponse(); return r.status,json.loads(r.read())
                finally:
                    c.close()
            try:
                assert request({})[0]==401
                assert request({"Authorization":"Bearer "+token,"Origin":"http://other.invalid"})[0]==400
                code,body=request({"Authorization":"Bearer "+token})
                assert code==200 and body==capability_report()
                assert token not in str(body) and "snapshot_sha256" not in str(body)
                assert RunRegistry(root).list_runs()==[]
            finally:
                srv.shutdown(); t.join()
