"""Isolate every test from the real desktop, home folder, keyring and network."""
import os
import socket
import sys
from pathlib import Path

os.environ["GSETTINGS_BACKEND"] = "memory"  # must be set before Gio is imported
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for var in ("CONFIG", "CACHE", "STATE", "DATA"):
        monkeypatch.setenv(f"XDG_{var}_HOME", str(tmp_path / var.lower()))
    real = socket.socket.connect

    def local_only(self, addr):
        if self.family in (socket.AF_INET, socket.AF_INET6) and addr[0] != "127.0.0.1":
            raise AssertionError("tests must not use the network")
        return real(self, addr)
    monkeypatch.setattr(socket.socket, "connect", local_only)
