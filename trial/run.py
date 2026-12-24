"""One trial job: run.py <kind> <seconds> [out]. Children side by side, a new process each round: some files of the shard,
then the failing test 40 times. Prints what each found."""
import os, subprocess, sys, time
kind, seconds = sys.argv[1], int(sys.argv[2]); here = os.path.dirname(os.path.abspath(__file__)); copy = os.path.dirname(here)
out = os.path.join(os.environ.get("RUNNER_TEMP") or sys.argv[3], "trial"); os.makedirs(out, exist_ok=True)
TEST = "tests/test_connect_switch.py::test_switching_on_sets_the_watermark_so_an_item_placed_before_is_never_queued"
TOP = "tests/qt/test_connect_switch_without_tk.py tests/qt/test_needs_you.py tests/qt/test_wc_settings.py tests/qt/test_window_sources_skip.py tests/test_actual_graduation.py tests/test_anki_connect.py tests/test_anki_loader.py tests/test_anki_sync_wiring.py tests/test_arrivals_worker.py tests/test_card_chip.py tests/test_child_io.py tests/test_cli_place.py".split()
CURED = kind.startswith("cured-"); kind = kind.replace("cured-", "").replace("base-", "")
if CURED:
    import shutil; shutil.copyfile(os.path.join(here, "quiet_cured.py"), os.path.join(copy, "tests", "quiet_windows.py"))
print("CURED" if CURED else "BASE", flush=True)
FILES = {"top": TOP, "qt": TOP[:4], "mid": TOP[4:8], "last": TOP[8:]}[kind.rstrip("0123456789")]
began, found, n, running = time.time(), 0, 0, []
def start():
    global n
    n += 1; name = f"{kind}-{n}"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SURASURA_", "HOUSEKI_"))}
    env.update(PYTHONPATH=here, WATCH_LOG=os.path.join(out, name + ".watch.txt"), PYTHONIOENCODING="utf-8", TRIAL_REPEAT="40", QT_QPA_PLATFORM=env.get("QT_QPA_PLATFORM", "offscreen"))
    log = open(os.path.join(out, name + ".txt"), "wb")
    running.append((name, log, subprocess.Popen([sys.executable, "-m", "pytest", "-p", "watch_reads", "-p", "no:cacheprovider", "-q", f"--basetemp={out}/bt{n}", *FILES, TEST], cwd=copy, env=env, stdout=log, stderr=log, creationflags=0x4000)))
def ended(name, log, p, how):
    global found
    if p.returncode not in (0, 1, None) and time.time() - began < 60: print(open(log.name, encoding='utf-8', errors='replace').read()[-3000:]); sys.exit('it never started')
    log.close(); text = open(log.name, encoding="utf-8", errors="replace").read(); bad = text.count("disk image is malformed")
    print(f"=== {name}: {how}, {int(time.time() - began)} s; malformed {bad}; {text.strip().splitlines()[-1:]}", flush=True); found += bad
    path = os.path.join(out, name + ".watch.txt")
    if bad and os.path.exists(path): print(open(path, encoding="utf-8").read(), flush=True)
    if bad or how != 'exit 0': i = text.find('= FAILURES ='); print('FAILURE TEXT\n' + text[max(i, 0):][:9000] + '\n...\n' + text[-1500:], flush=True)
while True:
    while len(running) < 3 and time.time() - began < seconds: start()
    if not running: break
    for r in list(running):
        if r[2].poll() is not None: running.remove(r); ended(*r, f"exit {r[2].returncode}")
        elif time.time() - began > seconds + 200:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(r[2].pid)], capture_output=True); time.sleep(1); running.remove(r); ended(*r, "stopped at the time")
    time.sleep(1)
print(f"FOUND IN ALL: {found}")
