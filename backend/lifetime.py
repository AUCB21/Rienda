"""Every process Rienda starts dies with Rienda, by any route (clean exit, Ctrl+C, taskkill /F, a crash): bind() puts this process in a Job Object that kills its members when its handle closes,
and children inherit the job (no BREAKAWAY_OK: Git Bash would use it to move native children out). Docker owns the SearXNG container, which no job can reach, so a waiter outside the job stops it."""

import ctypes, os, subprocess, sys
from ctypes import wintypes
import config as C

K = ctypes.WinDLL("kernel32", use_last_error=True)
JOB = None  # the handle, kept for the life of the process: closing it (the process dying) kills the job's members


class Basic(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64), ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD), ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]


class Extended(ctypes.Structure):
    _fields_ = [("Basic", Basic), ("IoInfo", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


def bind():  # call once, first thing in the process
    global JOB
    C.SEARX_FLAG.unlink(missing_ok=True)  # a flag from an earlier session belongs to its own waiter
    subprocess.Popen([sys.executable, str(C.HOME / "backend" / "waiter.py"), str(os.getpid()), str(C.ETC), str(C.HOME)], creationflags=subprocess.CREATE_NO_WINDOW)  # before joining the job: it must outlive us
    K.CreateJobObjectW.restype = wintypes.HANDLE
    K.GetCurrentProcess.restype = wintypes.HANDLE
    K.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    K.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    JOB = K.CreateJobObjectW(None, None)
    assert JOB, f"CreateJobObject failed: {ctypes.get_last_error()}"
    info = Extended()
    info.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    assert K.SetInformationJobObject(JOB, 9, ctypes.byref(info), ctypes.sizeof(info)), f"SetInformationJobObject failed: {ctypes.get_last_error()}"  # 9: JobObjectExtendedLimitInformation
    assert K.AssignProcessToJobObject(JOB, K.GetCurrentProcess()), f"AssignProcessToJobObject failed: {ctypes.get_last_error()}"
