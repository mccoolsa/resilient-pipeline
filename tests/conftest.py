"""Shared pytest fixtures.

The ``base_url`` fixture starts the mock server in a background thread on
a real, OS-assigned port and tears it down afterward. Tests therefore run
against genuine HTTP over a real socket — closer to reality than mocking
``requests`` — but stay fully self-contained and offline.
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path

import pytest

# Make ``src`` and the repo root importable without installation.
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from mockserver.server import FlakyState, make_server  # noqa: E402


@pytest.fixture
def base_url():
    server = make_server()
    host, port = server.server_address
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    FlakyState.reset()  # ensure /flaky starts fresh each test
    try:
        yield f"http://{host}:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
