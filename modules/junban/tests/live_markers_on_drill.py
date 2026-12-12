# SPDX-License-Identifier: GPL-3.0-or-later
"""MARKERS-ON's proof on DevTest: every listed card wears the journey's ✦ ⚖ 📖 marks after a re-order, a card already
in place included, and a mark that no longer applies comes off (never run by the suites; by hand, under
`with-lock.sh anki`, Anki open — the drill loads DevTest and puts the profile back).

    python modules/junban/tests/live_markers_on_drill.py --profile DevTest

- A scratch root (`SURASURA_TEST_ROOT`): a priority list of the live library's measured rows (`test_markers.REAL_ROWS`:
  アルマ ✦, タニ ⚖, 本書 ✦ 📖, 指差す 📖, フェルト none); 須藤 is not on it.
- A drill deck `DevTest::Markers-On <run>`: one Lapis note a word, added in reverse list order (so the first run moves
  them), each tagged with the drill's own tag; 須藤 also carries an old `Surasura::☆`, タニ a tag of the learner's own.
- Step 1, the 順 window's run (`reposition.run`), the marks off: the order only — no mark on any note.
- Step 2, the window's run again, the marks on (the default): nothing moves, and every listed card gets its marks;
  須藤's old ✦ comes off; タニ's own tag stays. Read back from Anki.
- Step 3, the list moves on (タニ now ✦, 本書 no longer a reading word) and the automatic re-order runs with its actions
  off (positions only, the default): タニ's ⚖ and 本書's 文 come off, タニ's ✦ goes on. Read back.
- Step 4, the automatic re-order again: no tag request (the steady state).

`getActiveProfile == "DevTest"` before every write and at teardown. Teardown: every note with the drill's tag deleted,
the drill deck deleted once empty, counted back to 0, then the profile `--back-to` (Sonic's 'User 1').
"""
import argparse
import csv
import json
import os
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def say(*parts):
    print(time.strftime("%H:%M:%S"), *parts, flush=True)


def write_list(root, rows):
    path = os.path.join(root, "results", "priority_learning_list.csv")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["Word", "Orth", "Reading", "Count (High)", "Count (Low)", "Occurrences", "Modality"])
        for word, orth, high, low, total, modality in rows:
            writer.writerow([word, orth, "", high, low, total, modality])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--profile", required=True)
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    ap.add_argument("--back-to", default="User 1", help="the profile loaded at the end (lane rules: Sonic's own)")
    a = ap.parse_args()
    if a.profile != "DevTest":
        sys.exit("REFUSED: the drill runs on the DevTest profile only")
    root = tempfile.mkdtemp(prefix="markers-on-drill-")
    os.environ["SURASURA_TEST_ROOT"] = root
    os.environ.pop("SURASURA_NO_ANKI_SYNC", None)
    sys.path.insert(0, REPO)
    from app import anki_connect
    from modules.junban import auto, reposition
    from modules.junban.tests.test_markers import REAL_ROWS
    from modules.junban.tests.test_reposition import _settings

    def ask(action, **params):
        return anki_connect.invoke(action, a.url, timeout=120, **params)

    def on(profile):
        for _ in range(60):
            try:
                if ask("getActiveProfile") == profile:
                    return True
            except anki_connect.AnkiError:
                pass
            time.sleep(1)
        return False

    def write(action, **params):
        with anki_connect.writer("MARKERS-ON drill", wait=60):
            return ask(action, **params)

    found = ask("getActiveProfile")
    if ask("guiReviewActive"):
        sys.exit("REFUSED: someone is reviewing in Anki")
    if found != "DevTest":
        say("loading DevTest (found", found, ")")
        write("loadProfile", name="DevTest")
        on("DevTest")
    out = {"root": root, "profile_found": found}
    run = time.strftime("%Y%m%d%H%M%S")
    deck = f"DevTest::Markers-On {run}"
    tag = f"markers_on_drill::{run}"
    own = "first-met::Drill_show::s01e01"
    words = [row[0] for row in REAL_ROWS] + ["須藤"]
    checks = {}
    try:
        if ask("getActiveProfile") != "DevTest":
            sys.exit("REFUSED: Anki isn't on DevTest")
        write_list(root, REAL_ROWS)
        models = ask("modelNames")
        model = "Lapis" if "Lapis" in models else ("Basic" if "Basic" in models else models[0])
        names = ask("modelFieldNames", modelName=model)
        front, back = ("Expression", "Sentence") if model == "Lapis" else tuple(names[:2])
        extra = {"須藤": ["Surasura::☆"], "タニ": [own]}
        with anki_connect.writer("MARKERS-ON drill", wait=60):
            ask("createDeck", deck=deck)
            ids = {}
            for word in reversed(words):                    # the list's last word first: the first run moves them
                ids[word] = ask("addNote", note={"deckName": deck, "modelName": model,
                                                 "options": {"allowDuplicate": True},
                                                 "tags": [tag, *extra.get(word, [])],
                                                 "fields": {front: word, back: f"{word}が出てくる場面。"}})
        out["model"] = model
        base = dict(anki_connect_url=a.url, junban_deck=deck, junban_word_fields={model: front}, enable_junban=True)

        def marks():
            info = {n["noteId"]: n for n in ask("notesInfo", notes=list(ids.values()))}
            return {w: sorted(t for t in info[ids[w]]["tags"] if t.startswith("Surasura::")) for w in words}

        def own_kept():
            return own in ask("notesInfo", notes=[ids["タニ"]])[0]["tags"]

        def guard():
            if ask("getActiveProfile") != "DevTest":
                sys.exit("REFUSED: Anki left DevTest")

        guard()
        r1 = reposition.run(_settings(junban_tag_markers=False, **base), refresh=False)
        out["step1"] = {"ok": r1.get("ok"), "written": len(r1.get("written") or []), "marks": marks()}
        checks["step1_moved"] = bool(r1.get("written"))
        checks["step1_no_new_mark"] = all(v == [] for w, v in out["step1"]["marks"].items() if w != "須藤")
        checks["step1_off_leaves_old_mark"] = out["step1"]["marks"]["須藤"] == ["Surasura::☆"]

        guard()
        r2 = reposition.run(_settings(**base), refresh=False)
        out["step2"] = {"ok": r2.get("ok"), "written": len(r2.get("written") or []), "message": r2.get("message"),
                        "marks": marks()}
        m2 = out["step2"]["marks"]
        checks["step2_nothing_moved"] = r2.get("ok") and not r2.get("written")
        checks["step2_marks_on_cards_in_place"] = (m2["アルマ"] == ["Surasura::☆"] and m2["タニ"] == ["Surasura::⚖"]
                                                   and m2["本書"] == ["Surasura::☆", "Surasura::文"]
                                                   and m2["指差す"] == ["Surasura::文"] and m2["フェルト"] == [])
        checks["step2_old_mark_off_the_list_removed"] = m2["須藤"] == []
        checks["step2_own_tag_kept"] = own_kept()

        changed = list(REAL_ROWS)
        changed[1] = ("タニ", "タニ", 1, 181, 182, "")
        changed[2] = ("本書", "本書", 1, 57, 78, "")
        write_list(root, changed)
        guard()
        auto_settings = _settings(junban_auto_reorder=True, junban_auto_actions=False, **base)
        r3 = auto.reorder(auto_settings, list_current=True)
        out["step3"] = {"outcome": r3.get("outcome"), "message": (r3.get("report") or {}).get("message"),
                        "marks": marks()}
        m3 = out["step3"]["marks"]
        checks["step3_automatic_ran"] = r3.get("outcome") == "ran"
        checks["step3_stale_marks_off_new_on"] = m3["タニ"] == ["Surasura::☆"] and m3["本書"] == ["Surasura::☆"]
        checks["step3_others_unchanged"] = all(m3[w] == m2[w] for w in ("アルマ", "指差す", "フェルト", "須藤"))
        checks["step3_own_tag_kept"] = own_kept()

        guard()
        before = {n["noteId"]: n["mod"] for n in ask("notesInfo", notes=list(ids.values()))}
        r4 = auto.reorder(_settings(junban_auto_reorder=True, junban_auto_actions=False, **base), list_current=True)
        after = {n["noteId"]: n["mod"] for n in ask("notesInfo", notes=list(ids.values()))}
        out["step4"] = {"outcome": r4.get("outcome"), "message": (r4.get("report") or {}).get("message")}
        checks["step4_steady_state_no_note_changed"] = before == after
        out["checks"] = checks
        out["passed"] = f"{sum(bool(v) for v in checks.values())}/{len(checks)}"
    finally:
        if ask("getActiveProfile") == "DevTest":
            with anki_connect.writer("MARKERS-ON drill teardown", wait=60):
                left = ask("findNotes", query=f'"tag:{tag}"')
                if left:
                    ask("deleteNotes", notes=left)
                if deck in ask("deckNames") and not ask("findCards", query=f'"deck:{deck}"'):
                    ask("deleteDecks", decks=[deck], cardsToo=True)
            out["teardown_left"] = len(ask("findNotes", query=f'"tag:{tag}"'))
            out["drill_deck_left"] = deck in ask("deckNames")
        if a.back_to and a.back_to != "DevTest":
            write("loadProfile", name=a.back_to)
            on(a.back_to)
            out["profile_back"] = ask("getActiveProfile")
        print(json.dumps(out, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
