"""Importing the CFB model script must not disable sockets for the rest of the process.

test_cfb_model used to assign socket.socket = None at import time. A whole-folder
run then failed later modules that import ssl.
"""
import importlib
import os
import socket
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


class ImportSideEffects(unittest.TestCase):
    def test_import_keeps_socket_class(self):
        before = socket.socket
        mod = importlib.import_module("test_cfb_model")
        self.assertIs(socket.socket, before)
        self.assertTrue(callable(mod.main))

    def test_main_restores_the_socket_class(self):
        mod = importlib.import_module("test_cfb_model")
        before = socket.socket
        try:
            mod.main()
        except FileNotFoundError:
            pass
        self.assertIs(socket.socket, before)

    def test_ssl_importable_after_the_module(self):
        code = ("import sys; sys.path.insert(0, %r); import test_cfb_model, importlib, ssl; "
                "importlib.reload(ssl); print('ok')") % HERE
        got = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
        self.assertEqual(got.returncode, 0, got.stderr[-800:])


if __name__ == "__main__":
    unittest.main()
