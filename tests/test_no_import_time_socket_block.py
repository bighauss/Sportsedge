"""No active-sport test file may switch the network off at import: pytest imports every file first, so
one `socket.socket = None` at the top level breaks each later test that needs a socket."""
import ast, pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
FILES = sorted(p for d in ("models", "tools", "research", "tests", "ledger", "integrations")
               for p in (ROOT / d).rglob("test_*.py") if "nhl" not in p.parts and "nba" not in p.parts)


def blocks_at_import(source):
    return any(isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "socket"
               and isinstance(n.value, ast.Constant) and n.value.value is None
               for n in ast.parse(source).body if isinstance(n, ast.Assign) for t in n.targets)


def test_the_check_sees_the_fault():
    assert blocks_at_import("import socket\nsocket.socket = None\n")
    assert not blocks_at_import("import socket\ndef f():\n    socket.socket = None\n")


@pytest.mark.parametrize("sport", ["cbb", "cfb", "mlb", "nfl", "pga", None])
def test_no_file_blocks_sockets_at_import(sport):
    files = [p for p in FILES if (p.is_relative_to(ROOT / "models" / sport) if sport else True)]
    assert files
    assert [str(p.relative_to(ROOT)) for p in files if blocks_at_import(p.read_text(encoding="utf-8"))] == []
