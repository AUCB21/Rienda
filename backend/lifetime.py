"""Every process Rienda starts dies with Rienda, by any route (clean exit, Ctrl+C, taskkill /F, a crash): bind() puts this process in a Job Object that kills its members when its handle closes,
and children inherit the job (no BREAKAWAY_OK: Git Bash would use it to move native children out). Docker owns the SearXNG container, which no job can reach, so a waiter outside the job stops it, and starts Docker Desktop, which stays open."""

import ctypes, json, subprocess, sys
from ctypes import wintypes
import config as C

K = ctypes.WinDLL("kernel32", use_last_error=True)
K.CreateJobObjectW.restype = wintypes.HANDLE
K.GetCurrentProcess.restype = wintypes.HANDLE
K.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
K.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
K.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
K.CloseHandle.argtypes = [wintypes.HANDLE]
N = ctypes.WinDLL("ntdll", use_last_error=True)
N.NtResumeProcess.argtypes = [wintypes.HANDLE]
WAITER = None  # waiter.py's Popen
JOB = None  # the handle, kept for the life of the process: closing it (the process dying) kills the job's members


class Basic(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64), ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD), ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]


class Extended(ctypes.Structure):
    _fields_ = [("Basic", Basic), ("IoInfo", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


def bind():  # call once, first thing in the process
    global JOB, WAITER
    C.SEARX_FLAG.unlink(missing_ok=True)  # a flag from an earlier session belongs to its own waiter
    WAITER = subprocess.Popen([sys.executable, str(C.HOME / "backend" / "waiter.py"), str(C.HOME), str(C.SEARX_FLAG), str(C.SEARX_SECRET), str(C.ETC / "agent.log")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, creationflags=subprocess.CREATE_NO_WINDOW)  # before joining the job: it must outlive us
    JOB = K.CreateJobObjectW(None, None)
    assert JOB, f"CreateJobObject failed: {ctypes.get_last_error()}"
    info = Extended()
    info.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    assert K.SetInformationJobObject(JOB, 9, ctypes.byref(info), ctypes.sizeof(info)), f"SetInformationJobObject failed: {ctypes.get_last_error()}"  # 9: JobObjectExtendedLimitInformation
    assert K.AssignProcessToJobObject(JOB, K.GetCurrentProcess()), f"AssignProcessToJobObject failed: {ctypes.get_last_error()}"


def docker_desktop():  # starts it if it's closed and waits for its engine; through the waiter, or the job would kill it (and the user's other containers) with Rienda
    WAITER.stdin.write("start\n")
    WAITER.stdin.flush()
    code, out = json.loads(WAITER.stdout.readline())
    assert code == 0, out or f"docker desktop exit code {code}"
    return out


def spawn(args, **kw):  # Popen in a job of its own (nested in Rienda's): kill(job) ends the whole tree, even grandchildren whose parent already exited, which taskkill /T can't see. -> (proc, job)
    p = subprocess.Popen(args, creationflags=kw.pop("creationflags", 0) | 0x4, **kw)  # 0x4 CREATE_SUSPENDED: in the job before it can start anything
    job = K.CreateJobObjectW(None, None)
    assert job, f"CreateJobObject failed: {ctypes.get_last_error()}"
    assert K.AssignProcessToJobObject(job, int(p._handle)), f"AssignProcessToJobObject failed: {ctypes.get_last_error()}"
    assert N.NtResumeProcess(int(p._handle)) == 0, "NtResumeProcess failed"  # Popen closed the thread handle
    return p, job


def kill(job):  # ends every process in the job, then frees the handle
    assert K.TerminateJobObject(job, 1), f"TerminateJobObject failed: {ctypes.get_last_error()}"
    assert K.CloseHandle(job), f"CloseHandle failed: {ctypes.get_last_error()}"
