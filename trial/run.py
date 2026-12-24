"""One trial job: run.py <kind> <seconds>. Children side by side, each to its own file; prints what each found."""
import os, subprocess, sys, time
kind, seconds = sys.argv[1], int(sys.argv[2]); here = os.path.dirname(os.path.abspath(__file__)); copy = os.path.dirname(here)
out = os.path.join(os.environ.get("RUNNER_TEMP") or sys.argv[3], "trial"); os.makedirs(out, exist_ok=True)
TEST = "tests/test_connect_switch.py::test_switching_on_sets_the_watermark_so_an_item_placed_before_is_never_queued"
TOP = "tests/qt/test_connect_switch_without_tk.py tests/qt/test_needs_you.py tests/qt/test_wc_settings.py tests/qt/test_window_sources_skip.py tests/test_actual_graduation.py tests/test_anki_connect.py tests/test_anki_loader.py tests/test_anki_sync_wiring.py tests/test_arrivals_worker.py tests/test_card_chip.py tests/test_child_io.py tests/test_cli_place.py".split()
def meet(n, which, churn): return f"meet{n}", [sys.executable, os.path.join(here, "meet.py"), copy, out, str(seconds), which, str(n), str(churn)]
def test(n, files, repeat): return f"test{n}", [sys.executable, "-m", "pytest", "-p", "canaries", "-p", "watch_reads", "-p", "no:cacheprovider", "-q", f"--basetemp={out}/bt{n}", *files, TEST], repeat
JOBS = {"meet": [meet(1, "shipped", 0), meet(2, "shipped", 2), meet(3, "shipped", 0), meet(4, "own", 1)],
        "test": [test(1, [], 1000), test(2, [], 1000), test(3, [], 1000)],
        "both": [test(1, [], 1000), test(2, [], 1000), meet(3, "shipped", 3)],
        "after": [test(1, TOP, 1000), test(2, TOP, 1000)]}[kind]
running = []
for name, cmd, *rep in JOBS:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SURASURA_", "HOUSEKI_"))}
    env.update(PYTHONPATH=here, CANARY_LOG=os.path.join(out, name + ".canaries.txt"), WATCH_LOG=os.path.join(out, name + ".watch.txt"), PYTHONIOENCODING="utf-8", TRIAL_REPEAT=str(rep[0]) if rep else "1")
    log = open(os.path.join(out, name + ".txt"), "wb"); running.append((name, log, subprocess.Popen(cmd, cwd=copy, env=env, stdout=log, stderr=log)))
until, found = time.time() + seconds + 25, 0
for name, log, p in running:
    try: code = p.wait(max(1, until - time.time()))
    except subprocess.TimeoutExpired:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True); code = "stopped at the time"
    log.close(); text = open(log.name, encoding="utf-8", errors="replace").read()
    print(f"=== {name}: {code}; {text.count('.') if name.startswith('test') else ''}\n{text[-2500:]}")
    for extra in ("canaries", "watch"):
        path = os.path.join(out, f"{name}.{extra}.txt")
        if os.path.exists(path): t = open(path, encoding="utf-8").read(); found += t.count("MALFORMED") + t.count("HANDLE") + t.count("MEMORY"); print(f"--- {extra}\n{t[:14000]}")
    found += text.count("FOUND ")
print(f"FOUND IN ALL: {found}")
