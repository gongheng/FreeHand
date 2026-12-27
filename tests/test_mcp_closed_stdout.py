"""A live MCP process can close stdout before exiting; report it as a transport error."""
from __future__ import annotations

import sys
import time

import pytest

from freehand import mcp

# A virtual environment's python.exe on Windows is a launcher that keeps its own copy of the pipe open, so the
# output would not read as closed: the interpreter itself is started instead.
PYTHON = getattr(sys, "_base_executable", None) or sys.executable


def test_a_server_that_closes_stdout_without_exiting_reports_an_mcp_error():
    transport = mcp.Stdio({"command": PYTHON, "args": ["-c", "import os,time; os.close(1); time.sleep(15)"]})
    try:
        with pytest.raises(mcp.McpError, match="closed.*output"):
            transport.receive(1)
        assert transport.proc.poll() is None
    finally:
        transport.proc.terminate()
        transport.close()


def test_a_server_that_closes_stdout_fails_subsequent_receives_immediately():
    transport = mcp.Stdio({"command": PYTHON, "args": ["-c", "import os,time; os.close(1); time.sleep(15)"]})
    try:
        with pytest.raises(mcp.McpError, match="closed.*output"):
            transport.receive(5)
        started = time.monotonic()
        with pytest.raises(mcp.McpError, match="closed.*output"):
            transport.receive(5)
        assert time.monotonic() - started < 1.0
        transport.proc.terminate()
        transport.proc.wait(3)
        with pytest.raises(mcp.McpError, match="stopped"):
            transport.receive(1)
    finally:
        transport.proc.terminate()
        transport.close()
