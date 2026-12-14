"""Regression (GROK-PROJ-D1): importing test_cbb must not disable sockets for the whole process.

models/cbb/test_cbb.py used to run `socket.socket = None` at import time. Under a whole-folder
`pytest models/cbb` run, every module collected afterwards that imports ssl (e.g. cbb_run_it via
urllib.request) failed with `TypeError: NoneType takes no arguments`. The network block now lives
inside test_cbb.main() and is restored afterwards.
"""
import importlib, os, socket, subprocess, sys, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


class ImportSideEffects(unittest.TestCase):
    def test_import_keeps_socket_class(self):
        before = socket.socket
        mod = importlib.import_module("test_cbb")
        self.assertIs(socket.socket, before)
        self.assertTrue(callable(getattr(mod, "main", None)))

    def test_ssl_importable_after_test_cbb(self):
        code = ("import sys; sys.path.insert(0, %r); import test_cbb, importlib, ssl; "
                "importlib.reload(ssl); print('ok')") % HERE
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])

    def test_network_block_helper_restores(self):
        mod = importlib.import_module("test_cbb")
        before = socket.socket
        with mod.network_off():
            self.assertIsNone(socket.socket)
        self.assertIs(socket.socket, before)


if __name__ == "__main__":
    unittest.main()
