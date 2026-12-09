import resource
import sys


class MemCap:
    """macOS and Linux have no Windows job object: no memory cap, only the peak resident memory is reported."""

    def __init__(self, limit_gb: float):
        self.limit_gb = float(limit_gb)

    def assign_self(self):
        pass

    def report(self) -> dict:
        unit = 1 if sys.platform == "darwin" else 1024
        peak = max(resource.getrusage(w).ru_maxrss for w in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)) * unit
        return {"mem_cap_gb": self.limit_gb, "peak_job_memory_gb": None, "peak_process_memory_gb": round(peak / 1024 ** 3, 3),
                "mem_cap_hits": 0, "mem_cap_hit": False}
