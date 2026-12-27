"""Child process accounting for the Generate benchmark. No system-wide CPU sampling."""
import os
import subprocess
import time


class _WindowsJob:
    """Count the analyzer and its short-lived helpers even if they finish between samples."""

    def __init__(self):
        import ctypes as c
        from ctypes import wintypes as w

        self.c = c
        dll = c.WinDLL("kernel32", use_last_error=True)

        def api(name, result, *args):
            f = getattr(dll, name)
            f.restype, f.argtypes = result, args
            return f

        self.attach = api("AssignProcessToJobObject", w.BOOL, w.HANDLE, w.HANDLE)
        self.query = api("QueryInformationJobObject", w.BOOL, w.HANDLE, c.c_int, c.c_void_p, w.DWORD, c.c_void_p)
        self.close = api("CloseHandle", w.BOOL, w.HANDLE)
        self.handle = api("CreateJobObjectW", w.HANDLE, c.c_void_p, w.LPCWSTR)(None, None)
        if not self.handle:
            raise c.WinError(c.get_last_error())

    def info(self, kind, size):
        buf = self.c.create_string_buffer(size)
        if not self.query(self.handle, kind, buf, size, None):
            raise self.c.WinError(self.c.get_last_error())
        return buf.raw

    def sample(self):
        import struct

        # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION, CPU in 100 ns ticks.
        user, kernel, _, _, _, started, active, _ = struct.unpack("<4q4I", self.info(1, 48))
        return (user + kernel) / 10_000_000, started, active

    def peak(self):
        import struct

        # PeakJobMemoryUsed is the final SIZE_T of JOBOBJECT_EXTENDED_LIMIT_INFORMATION.
        size = 144 if struct.calcsize("P") == 8 else 112
        return struct.unpack_from("@P", self.info(9, size), size - struct.calcsize("P"))[0] / 2**20


def measure(cmd, cwd, env, out):
    win = os.name == "nt"
    if win:
        job = _WindowsJob()
    else:
        import resource

        before = resource.getrusage(resource.RUSAGE_CHILDREN)
    flags = 0x08004000 if win else 0  # hidden, below normal on Windows
    started = time.perf_counter()
    try:
        with subprocess.Popen(
            cmd, cwd=cwd, env=env, stdout=out, stderr=subprocess.STDOUT, creationflags=flags
        ) as proc:
            if win:
                if not job.attach(job.handle, int(proc._handle)):
                    raise job.c.WinError(job.c.get_last_error())
                prev, prev_cpu, peak_cores = started, 0, 0
                while proc.poll() is None:
                    try:
                        proc.wait(timeout=0.05)
                        break
                    except subprocess.TimeoutExpired:
                        pass
                    now = time.perf_counter()
                    cpu, _, _ = job.sample()
                    peak_cores = max(peak_cores, (cpu - prev_cpu) / (now - prev))
                    prev, prev_cpu = now, cpu
            proc.wait()
            wall = time.perf_counter() - started
            if win:
                cpu, processes, _ = job.sample()
                extra = dict(
                    processes=processes, peak_job_mib=round(job.peak(), 1), peak_cores_50ms=round(peak_cores, 2)
                )
            else:
                after = resource.getrusage(resource.RUSAGE_CHILDREN)
                cpu = (after.ru_utime - before.ru_utime) + (after.ru_stime - before.ru_stime)
                extra = {}
            return proc.returncode, dict(
                wall_s=round(wall, 4), cpu_s=round(cpu, 4), avg_cores=round(cpu / wall, 3), **extra
            )
    finally:
        if win:
            job.close(job.handle)
