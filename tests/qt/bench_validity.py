"""Can a timed cell be believed, and what does it say? (HIER-MEASURE, the interaction hierarchy's K2.) Not a bench and
not collected by pytest (no `test_` prefix), and no Qt here: `bench_gestures.py` gathers the evidence and this judges
it; `test_bench_validity.py` breaks each rule once.

    python tests/qt/bench_validity.py CELLS.json [MORE.json ...]      # one table over a booked set's parts

**A cell** is one gesture in one child run: `plan` (what the parent asked for and pinned), `got` (what the child read
back), `load` (the background job, by process), and the gesture's `windows` (the counters at the start and end of each
repetition) and `acts` (each input: when it went in, when its right answer was painted, when its save landed).

**Four outcomes** (`judge`): INVALID (evidence missing or wrong: the figure says nothing), SUSPECT (another program had
over `FOREIGN` of the cores), VALID-BUT-SLOW (believed, over its budget), PASSING. Only a PASSING cell clears a budget,
and a pair (`pair`: the same gesture idle and busy) says "none" only when both its cells can be believed.

The rules, by their names in the hierarchy's spec: V1 the right tree, settings and a clean end · V2 each repetition
once, answered by the right picture and saved · V3 the cores and priority by role · V4 the load alive and working
*inside* the measured windows · V5 windows long enough to count · V6 counters that add up, and no other program · V7 an
answer timed from its own input, whatever it waited for · V8 the window warm, one generation throughout · V9 the whole
matrix, and a baseline with no probe timer.
"""
import json
import os
import sys

INVALID, SUSPECT, SLOW, PASSING = "INVALID", "SUSPECT", "VALID-BUT-SLOW", "PASSING"
RANK = (PASSING, SLOW, SUSPECT, INVALID)        # the worse of a pair's two
AWAKE_MS = 1.0                                  # Python's lock hand-over with the window awake


def save_ms(mask):
    """... and inside a save: no spin on two cores (`window_idle.save_switch`)."""
    return 1.0 if bin(mask or 0).count("1") <= 2 else 0.25


FOREIGN = 0.10                                  # another program's share of the measured cores
FLOOR_CORES = 0.5                               # a stand-in's CPU, at least (`cores`: a load that is only CPU)
ROUNDS_IN = 0.8                                 # a load inside the window: its rounds, one after another, fill the windows
COUNTED_MS = 320                                # Windows counts CPU in 15.6 ms ticks: 20 of them read within 5 %
FIRST_MS, SAVED_MS, FRAME_MS = 100.0, 1000.0, 1000.0 / 60    # the budgets: the first answer, the save, a frame
# the booked set: libraries, cores, jobs, gestures (each with and without the probe's timer)
BOOKED = (("lib2k", "lib20k"), ("all cores", "2 cores"), ("none", "mining", "landing"),
          ("tab-current", "tab-finished", "tab-settings", "settings-search-key", "current-scroll", "move-key"))
RATIO, STEP_MS = 1.25, 4.0                      # busy against idle; a difference under one step (4 ms) is no finding


def p95(values):
    s = sorted(values)
    return round(s[min(len(s) - 1, int(round(0.95 * (len(s) - 1))))], 1) if s else None


def grouped(windows):
    """The windows summed, neighbours together, until each group is long enough to count (a short tail joins the last
    one): a burst stays in its own group, never lost in the whole run's average."""
    out = []
    for w in windows:
        if out and out[-1]["ms"] < COUNTED_MS:
            out[-1] = {k: out[-1][k] + w[k] for k in out[-1]}
        else:
            out.append(dict(w))
    if len(out) > 1 and out[-1]["ms"] < COUNTED_MS:
        last = out.pop()
        out[-1] = {k: out[-1][k] + last[k] for k in out[-1]}
    return out


def _pins(plan, got):
    """V1, V3, V8 and the no-ticker half of V9: what ran is what was asked for."""
    for k in ("nonce", "settings", "size"):
        if plan.get(k) is None or plan[k] != got.get(k):
            yield f"V1: {k} asked {plan.get(k)}, ran {got.get(k)}"
    if not got.get("app") or os.path.normcase(got["app"]) != os.path.normcase(os.path.join(plan["tree"], "app")):
        yield f"V1: the app came from {got.get('app')}"
    if plan.get("dirty") is not False:
        yield "V1: the tree isn't a clean commit"
    if plan.get("missing_base") != []:
        yield f"V1: the tree doesn't hold {plan.get('missing_base')}"
    if got.get("exit") != 0 or got.get("timed_out") is not False or got.get("errors"):
        yield (f"V1: the run didn't end well (exit {got.get('exit')}, timed out {got.get('timed_out')}, "
               f"{got.get('errors')})")
    if got.get("awake_ms") != AWAKE_MS:
        yield f"V1: the window awake hands Python's lock over at {got.get('awake_ms')} ms, not {AWAKE_MS}"
    if plan.get("saves") and got.get("save_ms") != [save_ms(plan.get("mask"))]:
        yield f"V1: a save holds it at {got.get('save_ms')} ms, not {save_ms(plan.get('mask'))}"
    if plan.get("mask") is None or (plan["mask"], plan["priority"]) != (got.get("mask"), got.get("priority")):
        yield f"V3: the window ran on cores {got.get('mask')} at {got.get('priority')}"
    if not got.get("warm"):
        yield "V8: the window was still building its first view"
    if plan.get("compiled") is not True:
        yield "V9: the tree isn't compiled"
    if not plan.get("ticker") and (got.get("ticker") is not False or got.get("forced_resolution") is not False):
        yield "V9: a baseline ran with the probe's timer"


def _windows(plan, load, windows):
    """V3 to V6: -> (what is wrong, the foreign share, whether the load was starved)."""
    if len(windows) != plan["windows"]:
        return [f"V5: {len(windows)} windows measured, {plan['windows']} asked for"], 0.0, False
    keys = ("ms", "busy", "ours") + (("load_ms", "work") if plan["job"] != "none" else ())
    for w in windows:
        if any(w.get(k) is None for k in keys):
            return ["V6: a counter is missing"], 0.0, False
        room = w["ms"] * plan["cores"] + 32 * plan["cores"]             # (two ticks a core)
        if any(w[k] < 0 for k in keys) or w["ms"] <= 0 or max(w["busy"], w["ours"]) > room:
            return ["V6: the counters don't add up"], 0.0, False
    measured, windows = windows, [{k: w[k] for k in keys} for w in windows]
    total = {k: sum(w[k] for w in windows) for k in keys}
    if total["ms"] < COUNTED_MS:
        return [f"V5: only {total['ms']:.0f} ms measured, too short to count"], 0.0, False
    wrong, starved = [], False
    if plan["job"] != "none":
        if not load or load.get("kind") != plan["job"]:
            return ["V4: the load asked for never ran"], 0.0, False
        if not load["procs"] and not load.get("inside"):
            wrong.append("V4: the load has no process to watch")        # (one of the window's own threads has none)
        if load.get("inside"):                      # its threads do the window's own work too: its rounds say it ran
            spans = [(w["at"], w["at"] + w["ms"] / 1000) for w in measured]
            met = [(sum(max(0.0, min(b, to) - max(a, at)) for at, to in spans), whole)
                   for a, b, whole in load.get("rounds") or ()]
            if 1000 * sum(m for m, _whole in met) < ROUNDS_IN * total["ms"]:
                wrong.append("V4: the load's rounds weren't running while the gestures were measured")
            if any(m > 0 and not whole for m, whole in met):
                wrong.append("V4: a round of the load took its short path, or never ended")
        for p in load["procs"]:
            if p["born"] is None or p["born"] != p["born_after"]:
                wrong.append(f"V4: the load's process {p['pid']} went, or is another one's now")
            if (p["mask"], p["priority"]) != (plan["mask"], load["priority"]):
                wrong.append(f"V3: the load ran on cores {p['mask']} at {p['priority']}")
        if total["work"] <= 0:
            wrong.append("V4: the load did nothing while the gestures ran")
        if load.get("cpu_only") and total["load_ms"] < FLOOR_CORES * total["ms"]:
            # its cores full of the window's own work: held back, not stalled — a true answer, and said
            starved = total["busy"] >= 0.9 * total["ms"] * plan["cores"]
            if not starved:
                wrong.append(f"V4: the load took {total['load_ms'] / total['ms']:.2f} of a core, under {FLOOR_CORES}")
    foreign = max((g["busy"] - g["ours"]) / (g["ms"] * plan["cores"]) for g in grouped(windows))
    return wrong, max(0.0, foreign), starved


def _acts(plan, acts):
    """V2 and V7: -> (what is wrong, the first answers' ms, the saves' ms, how many never came)."""
    wrong, first, saved, never = [], [], [], 0
    ids = [a["id"] for a in acts]
    if len(set(ids)) != len(ids) or len(ids) != plan["acts"]:
        wrong.append(f"V2: {len(set(ids))} different inputs of {len(ids)}, {plan['acts']} asked for")
    for a in acts:
        if a.get("asked") is None or a.get("until") is None or a["until"] < a["asked"]:
            wrong.append(f"V7: {a['id']} has no clock of its own")
            continue
        wait = (a["until"] - a["asked"]) * 1000
        if a.get("seen") is None:
            never += 1                              # it pays the whole wait, and never passes
        elif a["seen"] < a["asked"]:
            wrong.append(f"V2: {a['id']} was timed to a picture painted before it")
        first.append(wait if a.get("seen") is None else (a["seen"] - a["asked"]) * 1000)
        if a.get("saves"):
            if a.get("refused"):
                wrong.append(f"V2: {a['id']} was shown, then refused")
            elif a.get("saved") is None:
                never += 1
                saved.append(wait)
            elif not (a.get("version_after") or 0) > (a.get("version") or 0):
                wrong.append(f"V2: {a['id']} saved nothing")
            else:
                saved.append((a["saved"] - a["asked"]) * 1000)
    return wrong, first, saved, never


def judge(cell):
    """One cell -> {"outcome", "why": [...], "first_ms", "saved_ms" (p95), "gap_ms", "foreign", "starved"}."""
    plan, got = cell["plan"], cell.get("got") or {}
    wrong = list(_pins(plan, got))
    more, foreign, starved = _windows(plan, cell.get("load"), cell.get("windows") or [])
    acts_wrong, first, saved, never = _acts(plan, cell.get("acts") or [])
    wrong += more + acts_wrong
    out = {"first_ms": p95(first), "saved_ms": p95(saved), "gap_ms": cell.get("gap_ms"), "foreign": round(foreign, 3),
           "starved": starved, "threads": cell.get("threads") or {}}
    slow = [f"{never} never answered"] if never else []
    slow += [f"{name} {out[key]} ms > {limit:.4g}" for name, key, limit in
             (("first answer", "first_ms", FIRST_MS), ("saved", "saved_ms", SAVED_MS))
             if out[key] is not None and out[key] > limit]
    if plan.get("motion"):                          # a gesture that moves: no frame lost (read by the probe's timer)
        if out["gap_ms"] is None and plan.get("ticker"):
            wrong.append("V9: the timer's run read no gaps")
        elif out["gap_ms"] is not None and out["gap_ms"] >= FRAME_MS:
            slow.append(f"a frame lost: {out['gap_ms']} ms away")
    if wrong:
        out.update(outcome=INVALID, why=wrong)
    elif foreign > FOREIGN:
        out.update(outcome=SUSPECT, why=[f"V6: another program had {foreign:.0%} of the cores"])
    else:
        out.update(outcome=SLOW if slow else PASSING, why=slow)
    return out


def settle(runs):
    """One cell's runs, in order, to one: a first SUSPECT is measured once more and that run stands (V6); twice is no
    verdict, whatever came after. Any other second run never hides a worse one: the worst stands."""
    rest = runs[1:] if len(runs) > 1 and runs[0]["outcome"] == SUSPECT else runs
    if rest is not runs and rest[0]["outcome"] == SUSPECT:
        return dict(rest[0], why=rest[0]["why"] + ["twice: no verdict"])
    return max(rest, key=lambda j: RANK.index(j["outcome"]))


def pair(idle, busy):
    """The same gesture idle and busy (both judged): -> {"outcome", "why", "blames": True when the load costs it}. A
    pair with a cell that can't be believed blames nobody and clears nobody (None)."""
    outcome = max((idle["outcome"], busy["outcome"]), key=RANK.index)
    if outcome in (INVALID, SUSPECT):
        return {"outcome": outcome, "why": idle["why"] + busy["why"], "blames": None}
    why = []
    for key in ("first_ms", "saved_ms", "gap_ms"):
        a, b = idle[key], busy[key]
        if a is not None and b is not None and b > a * RATIO and b - a >= STEP_MS:
            why.append(f"{key} {a} -> {b}")
    return {"outcome": SLOW if why else outcome, "why": why or busy["why"], "blames": bool(why)}


def missing(cells, sizes, shares, jobs, gestures):
    """V9: the matrix' cells that aren't there, or ran on another tree or library than the rest -> their names."""
    have, trees = set(), {}
    for c in cells:
        p = c["plan"]
        have.add((p["library"], p["share"], p["job"], p["gesture"], bool(p["ticker"])))
        trees.setdefault((p["commit"], p.get("private")), []).append(p["gesture"])
    out = [" · ".join(map(str, want[:4])) + (" · timer" if want[4] else " · no timer")
           for want in ((z, s, j, g, t) for z in sizes for s in shares for j in jobs for g in gestures
                        for t in (False, True)) if want not in have]
    if len(trees) > 1:
        out.append(f"{len(trees)} different trees in one set")
    return out


def holders(records, shortest_ms=1.0):
    """The lock timing's records (`app/lock_times.py`) -> each wait of `shortest_ms` or more with who held the store
    meanwhile: [{"db", "waiter", "ms", "busy", "owners": [(who, ms of the wait it held)]}], the longest first. Nobody
    recorded is "unknown", never "none": a process that was killed kept its records to itself."""
    out, then, last = [], {}, {}
    for r in sorted(records, key=lambda r: r["asked"]):
        key = (r["db"], r["pid"], r["thread"])
        before = last.get(key)
        if before is not None and before["gave_up"] is not None and 0 <= r["asked"] - before["gave_up"] < 0.005:
            then[id(before)] = r
        last[key] = r
    retried = {id(r) for r in then.values()}
    for w in records:
        end = w["got"] if w["got"] is not None else w["gave_up"]
        if end is None or id(w) in retried:
            continue
        busy = w["got"] is None
        if id(w) in then:                           # a save's long wait asks twice (`Store._writing`): one wait
            end, busy = then[id(w)]["got"] or then[id(w)]["gave_up"], then[id(w)]["got"] is None
        if (end - w["asked"]) * 1000 < shortest_ms:
            continue
        owners = []
        for o in records:
            if o is w or o["db"] != w["db"] or o["got"] is None or (o["pid"], o["thread"]) == (w["pid"], w["thread"]):
                continue
            held = min(end, end if o["freed"] is None else o["freed"]) - max(w["asked"], o["got"])
            if held > 0:
                owners.append((f"{o['who']} ({o['thread']}, {o['pid']})", round(held * 1000, 1)))
        out.append({"db": w["db"], "waiter": f"{w['who']} ({w['thread']}, {w['pid']})",
                    "ms": round((end - w["asked"]) * 1000, 1), "busy": busy,
                    "owners": sorted(owners, key=lambda o: -o[1]) or [("unknown", None)]})
    return sorted(out, key=lambda r: -r["ms"])


def table(cells):
    """Each gesture idle and busy, its outcome, and the job that costs it, by name, or "none" -> markdown."""
    runs = {}
    for c in cells:
        p = c["plan"]
        key = (f"{p['library']} ({p['size']})", p["share"], p["gesture"], bool(p["ticker"]), p["job"])
        runs.setdefault(key, []).append(judge(c))
    judged = {key: settle(js) for key, js in runs.items()}
    lines = ["| library | cores | gesture | timer | job | first p95 | saved p95 | gap max | outcome | costs it | why | threads' CPU, ms |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for key in sorted(judged, key=lambda k: (k[:4], k[4] != "none", k[4])):
        j, job = judged[key], key[4]
        busiest = ", ".join(f"{k} {v:g}" for k, v in list(j["threads"].items())[:4])
        idle = judged.get(key[:4] + ("none",))
        if job == "none":
            outcome, why, blame = j["outcome"], j["why"], "-"
        elif idle is None:
            outcome, why, blame = INVALID, ["V9: no idle run beside it"], "unknown"
        else:
            both = pair(idle, j)
            outcome, why = both["outcome"], both["why"]
            blame = {None: "unknown", False: "none: it was held back" if j["starved"] else "none", True: job}[
                both["blames"]]
        lines.append(f"| {key[0]} | {key[1]} | {key[2]} | {'yes' if key[3] else 'no'} | {job} | {j['first_ms']} | "
                     f"{j['saved_ms']} | {j['gap_ms']} | {outcome} | {blame} | "
                     f"{'; '.join(why)[:240]} | "
                     f"{busiest} |")
    return "\n".join(lines)


def main(argv=None):
    cells = []
    for path in sys.argv[1:] if argv is None else argv:
        with open(path, encoding="utf-8") as f:
            cells += json.load(f)["cells"]
    print(table(cells))
    for line in missing(cells, *BOOKED):            # (the whole set's axes, never the ones that happened to run)
        print("MISSING:", line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
