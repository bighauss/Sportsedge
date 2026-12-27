"""Synthetic output binding: manifest is last, with exact ledger/card bytes."""
import hashlib,json,tempfile,sys,builtins
from pathlib import Path
from unittest.mock import patch
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parent))
import runit_nfl as R
from test_runit_nfl import BOARD,BASE

def test_output_receipt_identifies_exact_probability_ledger_and_card():
    result=R.run(BOARD,BASE)
    with tempfile.TemporaryDirectory() as d:
        out=Path(d)/'run'
        returned=R.write_outputs(out,result,{})
        manifest=json.loads((out/'manifest.json').read_text())
        assert manifest==returned
        assert manifest['outputs_sha256']=={
            name:hashlib.sha256((out/name).read_bytes()).hexdigest()
            for name in ('ledger.jsonl','experimental_card.json')
        }
        assert manifest['ledger_rows']==len((out/'ledger.jsonl').read_text().splitlines())

def test_failed_card_output_never_leaves_completed_manifest():
    result=R.run(BOARD,BASE)
    with tempfile.TemporaryDirectory() as d:
        out=Path(d)/'run'
        old_open=builtins.open
        def failed(path,*args,**kwargs):
            if Path(path).name=='experimental_card.json':
                raise OSError('synthetic output write failure')
            return old_open(path,*args,**kwargs)
        with patch('builtins.open',side_effect=failed):
            with pytest.raises(OSError):
                R.write_outputs(out,result,{})
        assert not (out/'manifest.json').exists()
        assert (out/'ledger.jsonl').exists()
