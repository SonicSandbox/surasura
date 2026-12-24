"""The window files alone (no Tk test), base and cured quiet_windows.py turn about on one machine, 3 at once: does the
repaint test's red follow the change? alternate.py <seconds>"""
import os, shutil, subprocess, sys, time
here = os.path.dirname(os.path.abspath(__file__)); copy = os.path.dirname(here); out = os.path.join(os.environ.get("RUNNER_TEMP") or sys.argv[2], "alt"); os.makedirs(out, exist_ok=True)
FILES = ["tests/qt/test_connect_switch_without_tk.py", "tests/qt/test_needs_you.py", "tests/qt/test_wc_settings.py"]
began = time.time(); n = 0; tally = {"base": [0, 0], "cured": [0, 0]}
while time.time() - began < int(sys.argv[1]):
    arm = ("base", "cured")[n % 2]; n += 1
    shutil.copyfile(os.path.join(here, f"quiet_{arm}.py"), os.path.join(copy, "tests", "quiet_windows.py"))
    run = []
    for i in range(3):
        log = open(os.path.join(out, f"{n}-{i}.txt"), "wb")
        env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONIOENCODING": "utf-8"}
        run.append((log, subprocess.Popen([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", f"--basetemp={out}/b{n}{i}", *FILES], cwd=copy, env=env, stdout=log, stderr=log)))
    for log, p in run:
        try: code = p.wait(180)
        except subprocess.TimeoutExpired: p.kill(); code = "too long"
        log.close(); t = open(log.name, encoding="utf-8", errors="replace").read(); tally[arm][0] += 1; tally[arm][1] += code != 0
        if code != 0: print(f"RED {arm} round {n} exit {code}: " + " | ".join(l[:170] for l in t.splitlines() if l.startswith(("FAILED", "ERROR"))), flush=True)
print("TALLY", tally)
