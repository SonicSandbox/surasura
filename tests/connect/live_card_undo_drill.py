"""CARD-UNDO-TRUE's proof on DevTest: what Anki does with an Undo and a fill while the note is open in its editor (never
run by the suites; by hand, under `with-lock.sh anki`, Anki open on DevTest).

    python tests/connect/live_card_undo_drill.py --profile DevTest

Two notes of the *Basic* type, a real Japanese and a real Chinese line, tagged for the drill and deleted at the end. With
the note closed, then shown in Anki's Browser: the line written over by the field writer, the note opened, then its Undo
— the answer, and what Anki holds at once, 2 s on, and once the editor shows another note. Close the Browser before the
notes go (Anki asks for *Check Database* about a deleted note it still shows).

2026-12-31, Anki 26.9.2: a note merely shown in the Browser takes the write, and keeps it. Not driven: a field with the
cursor in it and typing not saved yet, and the *Edit* window (AnkiConnect's `guiEditNote` fails on this Anki).
`getActiveProfile == "DevTest"` is asked before anything; the ledger is in a temp root.
"""
import argparse
import os
import sys
import tempfile
import time

LINES = {"ja": ("図書館でまんがを借りてきた。", "本を借りてもいいですか。"),
         "zh": ("我们先点一碗牛肉面。", "我们明天再来吧。")}
TAG = "surasura::drill-card-undo"


def main():
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    from app.path_utils import refuse_real_profile
    refuse_real_profile()           # a lane copy's drill never runs on the real profile (TOOLS-1205)
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--profile", required=True)
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    a = ap.parse_args()
    os.environ["SURASURA_TEST_ROOT"] = tempfile.mkdtemp(prefix="card-undo-")
    from app import anki_connect
    from app.connect import sentence_audio as sa
    from app.connect.ledger import Ledger

    def ask(action, **params):
        return anki_connect.invoke(action, a.url, timeout=60, **params)

    def write(action, **params):
        with anki_connect.writer("CARD-UNDO drill", wait=30):
            return ask(action, **params)

    def front(n):
        return ask("notesInfo", notes=[n])[0]["fields"]["Front"]["value"]
    if a.profile != "DevTest" or ask("getActiveProfile") != "DevTest":
        sys.exit("REFUSED: the drill runs on the DevTest profile only")
    anki, ids = sa.AnkiConnectNotes(a.url), {}
    try:
        for lang, (old, _new) in LINES.items():
            ids[lang] = write("addNote", note={"deckName": "DevTest", "modelName": "Basic", "tags": [TAG],
                                               "fields": {"Front": old, "Back": ""}, "options": {"allowDuplicate": True}})
        with Ledger(os.path.join(os.environ["SURASURA_TEST_ROOT"], "ledger.sqlite")) as ledger:
            for how in ("closed", "browser"):
                for lang, n in ids.items():
                    old, new = LINES[lang]
                    other = next(i for i in ids.values() if i != n)
                    rid = sa.replace(anki, ledger, n, {"Front": new}, {"Front": old}, tag="t")["id"]
                    show = (lambda i: ask("guiBrowse", query=f"nid:{i}")) if how == "browser" else (lambda i: None)
                    show(n)
                    time.sleep(3)
                    filled = sa.fill(anki, ledger, None, field="Back", tag="t", texts={n: old})
                    got = sa.undo(anki, ledger, rid)
                    seen = [front(n) == old]
                    time.sleep(2)
                    seen.append(front(n) == old)
                    show(other)
                    time.sleep(2)
                    seen.append(front(n) == old)
                    print(how, lang, "| fill", filled["filled"] == [n], "| undo", got["emptied"] == [n], got["kept"],
                          "| old line back: at once, 2 s on, editor moved on:", seen, flush=True)
                    if filled["id"]:
                        sa.undo(anki, ledger, filled["id"])
                    if front(n) != old:
                        write("updateNoteFields", note={"id": n, "fields": {"Front": old}})
    finally:
        ask("guiBrowse", query="nid:0")                 # nothing shown
        time.sleep(1)
        write("deleteNotes", notes=[n for n in ids.values() if n])
        print("left", ask("findNotes", query=f"tag:{TAG}"))


if __name__ == "__main__":
    main()
