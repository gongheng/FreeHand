"""Windows integrated terminal: input backpressure and process handle lifetime."""
import ctypes
import sys
import threading
from ctypes import wintypes
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from freehand import terminals, winpty


def input_terminal(handle):
    # Exercise the real paste loop and ConPty.write without starting a shell.
    pty = winpty.ConPty.__new__(winpty.ConPty)
    pty._lock, pty._in = threading.Lock(), handle
    pty._disposed, pty._console = False, object()
    pty.poll = lambda: None
    term = terminals.Terminal.__new__(terminals.Terminal)
    term.console, term.process = True, pty
    return term


@pytest.mark.parametrize("capacity, partial", [(0, False), (1500, False), (1500, True)])
def test_paste_handles_backpressure_and_times_out_only_when_full(monkeypatch, capacity, partial):
    received = bytearray()
    clock = Mock()
    clock.monotonic.side_effect = lambda: clock.sleep.call_count * 0.01
    monkeypatch.setattr(terminals, "time", clock)

    def write(handle, data, size, count, overlapped):
        # With the same free space each time, an oversized write may return either a short count or zero.
        n = min(size, capacity) if partial or size <= capacity else 0
        count._obj.value = n
        received.extend(data[:n])
        return True

    monkeypatch.setattr(winpty, "_k32", SimpleNamespace(WriteFile=write))
    term = input_terminal(42)
    text = "".join(f"{i:05d}终" for i in range(8192))  # 64 KiB, with distinguishable chunks
    if capacity:
        term.write(text)
        assert received == text.encode()
    else:
        with pytest.raises(ValueError, match="Terminal input is blocked"):
            term.write(text)
        assert not received


def test_dispose_waits_for_a_late_watcher_before_releasing_the_process(monkeypatch):
    # The reader can observe exit before the watcher even gets scheduled. Run that thread at join.
    kernel, thread = Mock(), Mock()
    kernel.CreatePseudoConsole.return_value = 0
    kernel.WaitForSingleObject.return_value = winpty._WAIT_OBJECT_0
    monkeypatch.setattr(winpty, "_k32", kernel)
    monkeypatch.setattr(winpty.ConPty, "_start", lambda *args: (42, 123))
    monkeypatch.setattr(winpty, "threading", SimpleNamespace(Lock=threading.Lock, Thread=thread))
    pty = winpty.ConPty([], "", {})
    events = []

    def run_watcher():
        assert not pty._lock.locked()
        thread.call_args.kwargs["target"]()
        events.append("watcher returned")

    thread.return_value.join.side_effect = run_watcher
    kernel.CloseHandle.side_effect = lambda handle: events.append("closed") if handle == 42 else None
    pty.close()
    pty.dispose()
    assert events == ["watcher returned", "closed"]


@pytest.mark.skipif(sys.platform != "win32", reason="needs Windows pipes")
def test_windows_nonempty_input_pipe_accepts_part_of_a_full_size_paste():
    kernel = winpty._kernel32()
    reader, writer = wintypes.HANDLE(), wintypes.HANDLE()
    assert kernel.CreatePipe(ctypes.byref(reader), ctypes.byref(writer), None, 65536)
    try:
        mode = wintypes.DWORD(winpty._PIPE_NOWAIT)
        assert kernel.SetNamedPipeHandleState(writer, ctypes.byref(mode), None, None)
        pty = input_terminal(writer).process
        assert pty.write(b"x") == 1
        assert pty.write(b"y" * 65536) > 0
    finally:
        kernel.CloseHandle(writer)
        kernel.CloseHandle(reader)
