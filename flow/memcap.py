"""Memory cap over a process tree (Windows job object).

job = MemCap(limit_gb)          # makes a job object with a limit on the committed memory of the whole tree
job.assign_self()               # puts this process into the job; every child started afterwards inherits it
job.report()                    # {"mem_cap_gb", "peak_job_memory_gb", "peak_process_memory_gb", "mem_cap_hits", "mem_cap_hit"}
An allocation over the limit fails (MemoryError in Python). The attempts are counted from the completion port
(JOB_OBJECT_MSG_JOB_MEMORY_LIMIT): one large failed allocation does not raise the peak, so the peak alone does not show it.
"""
import ctypes
import ctypes.wintypes as wt
import json
import sys

k32 = ctypes.WinDLL("kernel32", use_last_error=True)

JobObjectExtendedLimitInformation = 9
JobObjectAssociateCompletionPortInformation = 7
JOB_OBJECT_LIMIT_JOB_MEMORY = 0x200
JOB_OBJECT_MSG_JOB_MEMORY_LIMIT = 10
JOB_OBJECT_MSG_PROCESS_MEMORY_LIMIT = 9
INVALID_HANDLE_VALUE = wt.HANDLE(-1).value


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                                                    "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class BASIC(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wt.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wt.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wt.DWORD), ("SchedulingClass", wt.DWORD)]


class EXTENDED(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", BASIC), ("IoInfo", IO_COUNTERS), ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t)]


class PORT(ctypes.Structure):
    _fields_ = [("CompletionKey", ctypes.c_void_p), ("CompletionPort", wt.HANDLE)]


k32.CreateJobObjectW.restype = wt.HANDLE
k32.CreateIoCompletionPort.restype = wt.HANDLE
k32.CreateIoCompletionPort.argtypes = [wt.HANDLE, wt.HANDLE, ctypes.c_void_p, wt.DWORD]
k32.GetCurrentProcess.restype = wt.HANDLE
k32.SetInformationJobObject.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
k32.QueryInformationJobObject.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD, ctypes.c_void_p]
k32.AssignProcessToJobObject.argtypes = [wt.HANDLE, wt.HANDLE]
k32.GetQueuedCompletionStatus.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD), ctypes.POINTER(ctypes.c_void_p),
                                          ctypes.POINTER(ctypes.c_void_p), wt.DWORD]


def _check(ok, what):
    if not ok:
        raise OSError(ctypes.get_last_error(), what)


class MemCap:
    def __init__(self, limit_gb: float):
        self.limit_gb = float(limit_gb)
        self.job = k32.CreateJobObjectW(None, None)
        _check(self.job, "CreateJobObject")
        self.port = k32.CreateIoCompletionPort(INVALID_HANDLE_VALUE, None, None, 1)
        _check(self.port, "CreateIoCompletionPort")
        p = PORT(None, self.port)
        _check(k32.SetInformationJobObject(self.job, JobObjectAssociateCompletionPortInformation, ctypes.byref(p),
                                           ctypes.sizeof(p)), "associate port")
        info = EXTENDED()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_JOB_MEMORY
        info.JobMemoryLimit = int(self.limit_gb * 1024 ** 3)
        _check(k32.SetInformationJobObject(self.job, JobObjectExtendedLimitInformation, ctypes.byref(info),
                                           ctypes.sizeof(info)), "set limit")
        self.hits = 0

    def assign_self(self):
        _check(k32.AssignProcessToJobObject(self.job, k32.GetCurrentProcess()), "AssignProcessToJobObject")

    def _drain(self):
        n, key, ov = wt.DWORD(), ctypes.c_void_p(), ctypes.c_void_p()
        while k32.GetQueuedCompletionStatus(self.port, ctypes.byref(n), ctypes.byref(key), ctypes.byref(ov), 0):
            if n.value in (JOB_OBJECT_MSG_JOB_MEMORY_LIMIT, JOB_OBJECT_MSG_PROCESS_MEMORY_LIMIT):
                self.hits += 1

    def report(self) -> dict:
        self._drain()
        info = EXTENDED()
        _check(k32.QueryInformationJobObject(self.job, JobObjectExtendedLimitInformation, ctypes.byref(info),
                                             ctypes.sizeof(info), None), "query")
        g = 1024 ** 3
        return {"mem_cap_gb": self.limit_gb, "peak_job_memory_gb": round(info.PeakJobMemoryUsed / g, 3),
                "peak_process_memory_gb": round(info.PeakProcessMemoryUsed / g, 3),
                "mem_cap_hits": self.hits, "mem_cap_hit": self.hits > 0}


if __name__ == "__main__":  # self-test: python memcap.py <limit GB> <GB a child allocates>
    import subprocess
    cap = MemCap(float(sys.argv[1]))
    cap.assign_self()
    r = subprocess.run([sys.executable, "-I", "-c",
                        f"import sys\ntry:\n    b = bytearray(int({float(sys.argv[2])} * 1024**3)); print('allocated')\n"
                        f"except MemoryError:\n    print('MemoryError')"], capture_output=True, text=True)
    print(r.stdout.strip(), r.returncode, json.dumps(cap.report()))
