"""soak.py <minutes> <-k words> [burners]: tests/qt/test_single_instance.py's tests over and over; a run whose output
stands still for 45 s is a hang: pytest's own dump (30 s) has every Python stack, cdb adds the native ones."""
import collections
import glob
import os
import subprocess
import sys
import tempfile
import time

minutes, words, burners = float(sys.argv[1]), sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 0
root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
env = dict(os.environ, PYTHONPATH=os.path.join(root, "tests", "probe"), PYTHONIOENCODING="utf-8")
cdb = glob.glob(r"C:\Program Files*\Windows Kits\10\Debuggers\x64\cdb.exe")
print("cdb:", cdb, "cpus:", os.cpu_count(), sys.getwindowsversion(), flush=True)
burn = [subprocess.Popen([sys.executable, "-c", f"import time\ne=time.time()+{minutes * 60}\nwhile time.time()<e: pass"])
        for _ in range(burners)]
said = collections.Counter()
end, hangs, passed, rounds = time.time() + minutes * 60, 0, 0, 0
while time.time() < end and hangs < 4:
    rounds += 1
    path = os.path.join(tempfile.gettempdir(), f"soak-{rounds}.log")
    with open(path, "wb") as out:
        proc = subprocess.Popen([sys.executable, "-u", "-m", "pytest", os.environ.get("SUITE", "tests/qt/test_single_instance.py"), "-v", *(["-s"] if os.environ.get("NO_HANDLER") else []), "-p",
                                 "repeat_plugin", "-p", "no:cacheprovider", "-k", words, "-o", "faulthandler_timeout=30"],
                                cwd=root, env=env, stdout=out, stderr=subprocess.STDOUT)
        size, moved, hung = 0, time.time(), False
        while proc.poll() is None:
            time.sleep(1)
            now = os.path.getsize(path)
            if now != size:
                size, moved = now, time.time()
            if b"Timeout (0:00:30)" in open(path, "rb").read()[-60000:]:
                time.sleep(3)
                hung = True
            if hung or time.time() - moved > 60:
                hung = True
                if cdb and hangs < 1:
                    child = subprocess.run([cdb[0], "-pv", "-p", str(proc.pid), "-c", ".symfix; .reload; ~*kn 40; qd"],
                                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=240)
                    print(child.stdout.decode("utf-8", "replace")[-40000:], flush=True)
                proc.kill()
                proc.wait()
            elif time.time() > end + 60:
                proc.kill()
                proc.wait()
    text = open(path, encoding="utf-8", errors="replace").read()
    passed += text.count(" PASSED")
    for line in text.splitlines():
        for mark in ("QT-SAID", "QWindowsPipeWriter:"):
            if mark in line:
                said[line[line.index(mark):]] += 1
                break
    if hung:
        hangs += 1
        print(f"=== HANG {hangs} in round {rounds}\n" + text[-9000:], flush=True)
    elif proc.returncode:
        print(f"=== round {rounds} ended {proc.returncode}\n" + text[-3000:], flush=True)
for b in burn:
    b.kill()
for line, n in said.most_common(8):
    print(f"=== said {n}: {line}")
print(f"=== {words!r}, {burners} burners: {passed} passed, {hangs} hangs, {rounds} rounds", flush=True)
