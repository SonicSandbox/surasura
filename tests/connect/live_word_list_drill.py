"""WL-3's proof run: Connect's pick mines by *Your word list*, then real cards on the DevTest profile — every one
deleted and counted back to zero. Never run by the suites; run by hand, holding Anki's machine lock:

    locks/with-lock.sh anki "WL-3" "<Anki: DevTest>" "WL-3 drill" -- \\
        python tests/connect/live_word_list_drill.py --profile DevTest --deck DevTest --anki-miner <anki-miner.exe> \\
            --am-home <a test copy's home> --episode "<the episode's video, without .mkv>" [--url http://127.0.0.1:8765]

Surasura's side runs in a scratch test root (no library, known words or settings of anyone's). There the episode's
own words make the last Generate's library map (`results/library_frequency.json`); the plan (Connect's `listed`)
holds three rows, ROW 1, ROW 2 and REMOVED; the learner's list (`word_list.add`) holds ROW 1, ROW 2 and ADDED — a word
of the map with no row yet — but no longer REMOVED; settings.json chooses *Word list* for Japanese, *Cards for every
new word* on (the list beats it). `verbs.pick`, as Connect's runner calls it (`words` None), must send exactly ROW 1,
ROW 2 and ADDED; those three are then mined by the real Anki Miner into deck DevTest (`anki_miner.mine_batch`, as
`live_drill.py` mines), each note tagged `surasura::connect::test-<run id>`, found again, then deleted and counted.

It refuses any Anki profile but DevTest (`getActiveProfile`, before any write) and the user's own Anki Miner home:
the installed Anki Miner runs on a test home (`ANKI_MINER_HOME`), as every drill since AM-UP (2026-11-24). Anki Miner's selected profile is read before and after: the drill changes none of its settings.
"""
import argparse
import datetime
import json
import os
import sys
from types import SimpleNamespace

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _args():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--profile", required=True)
    ap.add_argument("--deck", required=True)
    ap.add_argument("--anki-miner", required=True, help="Anki Miner's program (the installed one, AM-UP's am_pin)")
    ap.add_argument("--am-home", required=True, help="a test copy's home (ANKI_MINER_HOME)")
    ap.add_argument("--episode", required=True, help="the episode's video without .mkv (its .ja.ass beside it)")
    ap.add_argument("--am-profile", default="Surasura")
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    ap.add_argument("--root", default=os.path.join(REPO, ".wl3-drill"), help="Surasura's scratch root")
    ap.add_argument("--pick-only", action="store_true", help="Surasura's side and the pick only: no Anki, no cards")
    return ap.parse_args()


def refuse(why):
    sys.exit(f"REFUSED: {why}")


def main():
    sys.path.insert(0, REPO)
    from app.path_utils import refuse_real_profile
    refuse_real_profile()           # a lane copy's drill never runs on the real profile (TOOLS-1205)
    a = _args()
    if a.profile != "DevTest" or a.deck != "DevTest":
        refuse("the drill runs on the DevTest profile and deck only")
    video, subtitle = a.episode + ".mkv", a.episode + ".ja.ass"
    if not (os.path.isfile(video) and os.path.isfile(subtitle)):
        refuse("--episode needs its .mkv and .ja.ass")
    home = os.path.realpath(a.am_home)
    if home == os.path.realpath(os.path.join(os.path.expanduser("~"), ".anki_miner")):
        refuse("that is the user's own Anki Miner home")
    os.environ["ANKI_MINER_HOME"] = home
    root = os.path.abspath(a.root)
    os.makedirs(root, exist_ok=True)
    os.environ["SURASURA_TEST_ROOT"] = root
    sys.path.insert(0, REPO)

    from app import analyzer, anki_connect, anki_match, cues, path_utils, word_list
    from app.cli import verbs
    from app.connect import anki_miner, fields, pick, runfile

    active = None if a.pick_only else anki_connect.invoke("getActiveProfile", a.url, timeout=10)
    if not a.pick_only and active != a.profile:
        refuse(f'Anki is open on profile "{active}", not {a.profile}')

    # --- Surasura's side: the map, the plan, the list, the settings ------------------------------------------------ #
    analyzer.SANITIZE_JA = True
    read = cues.read(subtitle, "ja")
    tokens = cues.tokens(read, "ja")
    every = pick.pick(read, tokens, "ja", lambda key: False, mode="unknown")["words"]
    plain = [w for w in every if w["predicted_class"] is None and not w.get("name")
             and any("一" <= c <= "鿿" for c in w["word"])]
    if len(plain) < 4:
        refuse("the episode gave fewer than four plain words")
    row1, row2, removed, added = [(w["word"], w["reading"]) for w in plain[:4]]
    words_map = {f"{w['word']}|{w['reading']}": [3, 3, 0, 0, n + 1, 30, w["word"]] for n, w in enumerate(every)}
    library = word_list.library_path()
    os.makedirs(os.path.dirname(library), exist_ok=True)
    with open(library, "w", encoding="utf-8") as f:
        json.dump({"settings": {"min_count": 3, "language": "ja"}, "words": words_map}, f, ensure_ascii=False)
    src = os.path.join(root, "drill-list.txt")
    with open(src, "w", encoding="utf-8") as f:
        f.write(f"# WL-3 drill\n{row1[0]}\n{row2[0]}\n{added[0]}\n")
    word_list.add(src, "ja")
    with open(path_utils.get_user_file("settings.json"), "w", encoding="utf-8") as f:
        json.dump({"target_language": "ja", "strategy_by_language": {"ja": "list"}, "connect_every_word": True}, f)
    listed = {row1: 0, row2: 1, removed: 2}
    print(f"rows {row1[0]}, {row2[0]}, {removed[0]} · the list {row1[0]}, {row2[0]}, {added[0]} "
          f"(added {added[0]}, removed {removed[0]})")

    # --- the pick, as Connect's runner calls it ------------------------------------------------------------------ #
    verbs.require_set_up = lambda lang: None
    verbs._anki_miner_setup = lambda *a_, **k: None          # the pick alone here; the mine below is the real one
    chosen = verbs.pick(SimpleNamespace(lang="ja", file=subtitle, video=None, words=None, job="wl3-drill", wait=5.0,
                                        made=set(), listed=listed, reading=None))
    got = [(w["word"], w["reading"]) for w in chosen["words"]]
    print(f"pick: mode {chosen['mode']} · words {', '.join(w for w, _r in got)}")
    failed = []
    if chosen["mode"] != "word_list":
        failed.append(f"mode {chosen['mode']}")
    if set(got) != {row1, row2, added}:
        failed.append(f"picked {got}, wanted {[row1, row2, added]}")
    if removed in got:
        failed.append(f"the removed {removed[0]} was picked")
    if failed:
        print("FAILED: " + "; ".join(failed))
        return 1
    words = chosen["words"]
    if a.pick_only:
        print("PICK PASSED (no cards: --pick-only)")
        return 0

    # --- the mine: real cards on DevTest (as live_drill.py mines) ------------------------------------------------ #
    run_id = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    job = f"test-{run_id}"
    tag = runfile.job_tag(job)
    run_dir = os.path.join(root, "runs", job)
    os.makedirs(run_dir, exist_ok=True)
    miner = a.anki_miner
    info = anki_miner.version(miner)
    profiles = anki_miner.profiles(miner)
    selected = [p.get("id") for p in profiles if p.get("active")]
    try:
        profile = anki_miner.choose_profile(info, profiles, a.am_profile)
    except anki_miner.AnkiMinerError as e:
        refuse(e.message)
    export = os.path.join(run_dir, "export.json")
    try:
        mapping = fields.from_export(anki_miner.settings_export(miner, "ja", export, profile))
    finally:
        if os.path.exists(export):
            os.remove(export)
    mapping = mapping._replace(deck=a.deck)
    fields.check_note_type(mapping, anki_connect.invoke("modelFieldNames", a.url, modelName=mapping.note_type))
    ready = anki_miner.check(miner, "ja", profile)
    skip = anki_miner.SETTINGS_ITEMS | anki_miner.NOT_FOR_MINE
    items = {i.get("name"): i for i in ready.get("items") or () if i.get("name") not in skip}
    missing = list(anki_miner.unfinished(items, ready.get("ready")))
    if missing:
        refuse(f"Anki Miner isn't ready: {', '.join(missing)}")
    anki_miner.preflight = lambda path, language, name, known=None: (info, profile)
    print(f"Anki Miner {info.get('app')} · Anki {active} · deck {mapping.deck} · note type {mapping.note_type} · {tag}")
    done = anki_miner.mine_batch(miner, "ja", job, video, subtitle, words, mapping, "Surasura", run_dir, a.url,
                                 timeout=30 * 60)
    for o in done["outcomes"]:
        print(f"  {o['outcome']:13} {o['word']:10} note {o['note_id']}  line {o['line_start']} -> "
              f"{o['returned_start']}")
    made = [o for o in done["outcomes"] if o["outcome"] == "made"]
    query = anki_miner.tag_query(tag)
    tagged = anki_connect.notes_info(a.url, anki_connect.find_notes(a.url, query))
    fronts = sorted(anki_match.card_word(((n.get("fields") or {}).get(mapping.word) or {}).get("value") or "")
                    for n in tagged)
    print(f"notes with the tag {len(tagged)}: {', '.join(fronts)}")

    # --- teardown, counted --------------------------------------------------------------------------------------- #
    with anki_connect.writer("WL-3 drill teardown", wait=60):
        ids = anki_connect.find_notes(a.url, query)
        if ids:
            anki_connect.invoke("deleteNotes", a.url, notes=ids)
    left = anki_connect.find_notes(a.url, query)
    after = [p.get("id") for p in anki_miner.profiles(miner) if p.get("active")]
    print(f"made {len(made)} of {len(words)}; deleted {len(ids)}; left with the tag: {len(left)}; "
          f"Anki Miner's selected profile {'unchanged' if after == selected else f'CHANGED {selected} -> {after}'}")
    if left:
        failed.append(f"notes left with {tag}: {left}")
    if after != selected:
        failed.append("the selected profile changed")
    if {o["word"] for o in made} != {row1[0], row2[0], added[0]}:
        failed.append(f"made {[o['word'] for o in made]}, wanted {[row1[0], row2[0], added[0]]}")
    if removed[0] in fronts:
        failed.append(f"a card for the removed {removed[0]}")
    if failed:
        print("FAILED: " + "; ".join(failed))
        return 1
    print("DRILL PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
