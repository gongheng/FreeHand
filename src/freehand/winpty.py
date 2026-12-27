"""A Windows pseudo console (ConPTY) with a program attached: what os.openpty and Popen are together on POSIX.

ctypes and the standard library only. Windows 10 1809 or later; before that CreatePseudoConsole does not exist and
ConPty raises OSError, which the integrated terminal reports as it reports any terminal that could not start.
"""
from __future__ import annotations

import ctypes
import subprocess
import threading
import time
from ctypes import wintypes
from typing import Any

_PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE = 0x00020016
_EXTENDED_STARTUPINFO_PRESENT = 0x00080000
_CREATE_UNICODE_ENVIRONMENT = 0x00000400
_STARTF_USESTDHANDLES = 0x00000100
_PIPE_NOWAIT = 1
_WAIT_OBJECT_0 = 0
_INFINITE = 0xFFFFFFFF


class _Coord(ctypes.Structure):
    _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]


class _StartupInfo(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
                ("lpTitle", wintypes.LPWSTR), ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
                ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD), ("dwXCountChars", wintypes.DWORD),
                ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD), ("lpReserved2", ctypes.c_void_p),
                ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE)]


class _StartupInfoEx(ctypes.Structure):
    _fields_ = [("StartupInfo", _StartupInfo), ("lpAttributeList", ctypes.c_void_p)]


class _ProcessInformation(ctypes.Structure):
    _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE), ("dwProcessId", wintypes.DWORD),
                ("dwThreadId", wintypes.DWORD)]


_k32: Any = None


def _kernel32() -> Any:
    global _k32
    if _k32 is not None:
        return _k32
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    void, handle, dword, size = ctypes.c_void_p, wintypes.HANDLE, wintypes.DWORD, ctypes.c_size_t
    for name, result, arguments in (
        ("CreatePipe", wintypes.BOOL, [ctypes.POINTER(handle), ctypes.POINTER(handle), void, dword]),
        ("SetNamedPipeHandleState", wintypes.BOOL, [handle, ctypes.POINTER(dword), void, void]),
        ("CreatePseudoConsole", ctypes.c_long, [_Coord, handle, handle, dword, ctypes.POINTER(void)]),
        ("ResizePseudoConsole", ctypes.c_long, [void, _Coord]),
        ("ClosePseudoConsole", None, [void]),
        ("InitializeProcThreadAttributeList", wintypes.BOOL, [void, dword, dword, ctypes.POINTER(size)]),
        ("UpdateProcThreadAttribute", wintypes.BOOL, [void, dword, size, void, size, void, void]),
        ("DeleteProcThreadAttributeList", None, [void]),
        ("CreateProcessW", wintypes.BOOL, [wintypes.LPCWSTR, wintypes.LPWSTR, void, void, wintypes.BOOL, dword, void,
                                           wintypes.LPCWSTR, void, ctypes.POINTER(_ProcessInformation)]),
        ("ReadFile", wintypes.BOOL, [handle, void, dword, ctypes.POINTER(dword), void]),
        ("WriteFile", wintypes.BOOL, [handle, void, dword, ctypes.POINTER(dword), void]),
        ("WaitForSingleObject", dword, [handle, dword]),
        ("GetExitCodeProcess", wintypes.BOOL, [handle, ctypes.POINTER(dword)]),
        ("TerminateProcess", wintypes.BOOL, [handle, wintypes.UINT]),
        ("CloseHandle", wintypes.BOOL, [handle]),
    ):
        function = getattr(k32, name, None)
        if function is None:            # CreatePseudoConsole and its siblings: Windows older than 10 1809
            raise OSError("This version of Windows has no pseudo console; the terminal needs Windows 10 1809 or later.")
        function.restype, function.argtypes = result, arguments
    _k32 = k32
    return k32


def _failed(what: str) -> OSError:
    error = ctypes.get_last_error()  # type: ignore[attr-defined]
    return OSError(f"{what}: {ctypes.FormatError(error).strip()} (Windows error {error})")  # type: ignore[attr-defined]


def _size(rows: int, cols: int) -> _Coord:
    return _Coord(max(10, min(cols, 500)), max(2, min(rows, 200)))


class ConPty:
    """A program running in a pseudo console. read() gives what it prints (bytes, UTF-8, with terminal escapes) and
    b"" once it has ended and everything was read; write() types into it. poll(), wait() and pid are as on Popen."""

    def __init__(self, argv: list[str], cwd: str, env: dict[str, str], rows: int = 30, cols: int = 100) -> None:
        k32 = _kernel32()
        self._lock = threading.Lock()
        self._console: Any = None
        self._exit: int | None = None
        self._disposed = False
        in_read, in_write = wintypes.HANDLE(), wintypes.HANDLE()
        out_read, out_write = wintypes.HANDLE(), wintypes.HANDLE()
        if not k32.CreatePipe(ctypes.byref(in_read), ctypes.byref(in_write), None, 65536):
            raise _failed("could not create the terminal's input pipe")
        # Anonymous pipes are byte-mode named pipes on Windows. Do not hold the lifecycle lock waiting
        # for a child to drain stdin: the reader, resize and close all need that lock too.
        mode = wintypes.DWORD(_PIPE_NOWAIT)
        if not k32.SetNamedPipeHandleState(in_write, ctypes.byref(mode), None, None):
            error = _failed("could not configure the terminal's input pipe")
            k32.CloseHandle(in_read), k32.CloseHandle(in_write)
            raise error
        if not k32.CreatePipe(ctypes.byref(out_read), ctypes.byref(out_write), None, 0):
            error = _failed("could not create the terminal's output pipe")
            k32.CloseHandle(in_read), k32.CloseHandle(in_write)
            raise error
        console = ctypes.c_void_p()
        result = k32.CreatePseudoConsole(_size(rows, cols), in_read, out_write, 0, ctypes.byref(console))
        # The console holds its own copies of these two ends; ours would keep the pipes open after it has gone.
        k32.CloseHandle(in_read), k32.CloseHandle(out_write)
        self._in, self._out = in_write, out_read
        if result != 0:
            k32.CloseHandle(in_write), k32.CloseHandle(out_read)
            raise OSError(f"could not create a pseudo console (HRESULT {result & 0xFFFFFFFF:#010x})")
        self._console = console
        try:
            self._process, self.pid = self._start(k32, argv, cwd, env)
        except BaseException:
            k32.ClosePseudoConsole(console)
            k32.CloseHandle(in_write), k32.CloseHandle(out_read)
            raise
        # The output pipe does not end when the program does, only when the console is closed; and the console is
        # closed while read() still drains it, as older builds of Windows 10 wait in ClosePseudoConsole for that.
        self._watcher = threading.Thread(target=self._watch, daemon=True, name="freehand-conpty")
        self._watcher.start()

    def _start(self, k32: Any, argv: list[str], cwd: str, env: dict[str, str]) -> tuple[Any, int]:
        needed = ctypes.c_size_t()
        k32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(needed))
        attributes = ctypes.create_string_buffer(needed.value)
        if not k32.InitializeProcThreadAttributeList(attributes, 1, 0, ctypes.byref(needed)):
            raise _failed("could not prepare the terminal's process")
        try:
            if not k32.UpdateProcThreadAttribute(attributes, 0, _PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE, self._console,
                                                 ctypes.sizeof(ctypes.c_void_p), None, None):
                raise _failed("could not attach the terminal's process to its console")
            startup = _StartupInfoEx()
            startup.StartupInfo.cb = ctypes.sizeof(_StartupInfoEx)
            # With no handles named, the program would take over those of the server when they are redirected (the
            # background server writes to a log file) instead of the console's.
            startup.StartupInfo.dwFlags = _STARTF_USESTDHANDLES
            startup.lpAttributeList = ctypes.cast(attributes, ctypes.c_void_p)
            block = "".join(f"{key}={value}\0" for key, value in sorted(env.items(), key=lambda kv: kv[0].upper()))
            # As bytes: a buffer of characters would stop at the first of the separators inside the block.
            environment = ctypes.create_string_buffer((block + "\0").encode("utf-16-le"))
            command = ctypes.create_unicode_buffer(subprocess.list2cmdline(argv))
            info = _ProcessInformation()
            if not k32.CreateProcessW(None, command, None, None, False,
                                      _EXTENDED_STARTUPINFO_PRESENT | _CREATE_UNICODE_ENVIRONMENT,
                                      environment, cwd, ctypes.byref(startup), ctypes.byref(info)):
                raise _failed(f"could not start {argv[0]}")
            k32.CloseHandle(info.hThread)
            return info.hProcess, int(info.dwProcessId)
        finally:
            k32.DeleteProcThreadAttributeList(attributes)

    def _watch(self) -> None:
        _kernel32().WaitForSingleObject(self._process, _INFINITE)
        self.poll()
        self._close_console()

    def _close_console(self) -> None:
        with self._lock:
            console, self._console = self._console, None
        if console is not None:
            _kernel32().ClosePseudoConsole(console)

    def read(self, size: int = 16384) -> bytes:
        buffer = ctypes.create_string_buffer(size)
        count = wintypes.DWORD()
        if self._disposed or not _kernel32().ReadFile(self._out, buffer, size, ctypes.byref(count), None):
            return b""                  # the pipe is broken: the console was closed
        return buffer.raw[:count.value]

    def write(self, data: bytes) -> int:
        count = wintypes.DWORD()
        with self._lock:
            if self._disposed or self._console is None:
                raise OSError("the terminal has closed")
            # A nonblocking write can accept nothing even when a smaller prefix would fit.
            size = min(len(data), 4096)
            while size:
                if not _kernel32().WriteFile(self._in, data, size, ctypes.byref(count), None):
                    raise _failed("could not write to the terminal")
                if count.value:
                    break
                size //= 2
        return int(count.value)

    def resize(self, rows: int, cols: int) -> None:
        with self._lock:
            if self._console is not None:
                _kernel32().ResizePseudoConsole(self._console, _size(rows, cols))

    def poll(self) -> int | None:
        with self._lock:
            if self._exit is None and not self._disposed:
                k32 = _kernel32()
                if k32.WaitForSingleObject(self._process, 0) == _WAIT_OBJECT_0:
                    code = wintypes.DWORD()
                    k32.GetExitCodeProcess(self._process, ctypes.byref(code))
                    self._exit = int(code.value)
            return self._exit

    def wait(self, timeout: float | None = None) -> int:
        end = None if timeout is None else time.monotonic() + timeout
        while True:
            code = self.poll()
            if code is not None:
                return code
            if end is not None and time.monotonic() >= end:
                raise subprocess.TimeoutExpired("terminal", timeout or 0)
            time.sleep(0.02)

    def close(self) -> None:
        """Close the console, which ends the programs attached to it; what is still there after two seconds is
        terminated."""
        self._close_console()
        try:
            self.wait(2)
        except subprocess.TimeoutExpired:
            with self._lock:
                if not self._disposed:
                    _kernel32().TerminateProcess(self._process, 1)
            self.wait(2)

    def dispose(self) -> None:
        """Release the handles, once the program has ended and its output was read to the end."""
        self.poll()
        self._close_console()
        # Observing exit does not mean the watcher's handle wait has returned. It also needs _lock.
        self._watcher.join()
        with self._lock:
            if self._disposed:
                return
            self._disposed = True
            if self._exit is None:
                self._exit = 1
            k32 = _kernel32()
            k32.CloseHandle(self._in), k32.CloseHandle(self._out), k32.CloseHandle(self._process)
