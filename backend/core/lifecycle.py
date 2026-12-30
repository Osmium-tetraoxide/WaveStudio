"""Windows Job Object kernel cleanup & parent-PID watchdog for zero-orphan sidecar exit."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import os
import sys
import threading

_JOB_HANDLE: int | None = None

JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
JobObjectExtendedLimitInformation = 9
SYNCHRONIZE = 0x00100000
INFINITE = 0xFFFFFFFF


class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_uint64),
        ("WriteOperationCount", ctypes.c_uint64),
        ("OtherOperationCount", ctypes.c_uint64),
        ("ReadTransferCount", ctypes.c_uint64),
        ("WriteTransferCount", ctypes.c_uint64),
        ("OtherTransferCount", ctypes.c_uint64),
    ]


class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ("IoInfo", _IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


def attach_kill_on_close_job_object() -> bool:
    """Assign current Python process to a Windows Job Object with KILL_ON_JOB_CLOSE.

    All child processes (Multiwfn.exe, vmd.exe, cubegen.exe) inherit membership and are
    atomically terminated by the Windows kernel when this sidecar exits or dies.
    """
    global _JOB_HANDLE
    if sys.platform != "win32":
        return False
    if _JOB_HANDLE is not None:
        return True

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        wintypes.LPVOID,
        wintypes.DWORD,
    ]
    kernel32.SetInformationJobObject.restype = wintypes.BOOL
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel32.GetCurrentProcess.argtypes = []
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        return False

    info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE

    ok_set = kernel32.SetInformationJobObject(
        job,
        JobObjectExtendedLimitInformation,
        ctypes.byref(info),
        ctypes.sizeof(info),
    )
    if not ok_set:
        kernel32.CloseHandle(job)
        return False

    ok_assign = kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess())
    if not ok_assign:
        # Process might already be inside a non-nested job (e.g. certain test runners)
        kernel32.CloseHandle(job)
        return False

    # Intentionally hold handle open for the entire lifetime of the process
    _JOB_HANDLE = int(job)
    return True


def start_parent_watchdog(parent_pid: int, *, on_exit=None) -> threading.Thread | None:
    """Spawn a daemon thread that exits immediately when `parent_pid` terminates."""
    if sys.platform != "win32" or parent_pid <= 0:
        return None

    def _watch() -> None:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        proc_handle = kernel32.OpenProcess(SYNCHRONIZE, False, int(parent_pid))
        if not proc_handle:
            # Parent already exited before watchdog attached
            if on_exit is not None:
                on_exit()
            else:
                os._exit(0)
            return
        try:
            kernel32.WaitForSingleObject(proc_handle, INFINITE)
        finally:
            kernel32.CloseHandle(proc_handle)

        if on_exit is not None:
            on_exit()
        else:
            os._exit(0)

    t = threading.Thread(target=_watch, name=f"parent-watchdog-{parent_pid}", daemon=True)
    t.start()
    return t
