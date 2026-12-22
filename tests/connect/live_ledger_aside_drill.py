"""LEDGER-ASIDE's proof on DevTest: Connect's ledger damaged as its cards were made, set aside, Connect started again —
no second card in the real Anki (never run by the suites; by hand, under `with-lock.sh anki`, Anki open — the drill
loads DevTest and puts the profile back at the end).

    python tests/connect/live_ledger_aside_drill.py --profile DevTest

- **An episode:** the real loop (`runner.run`) with stand-in steps but Anki's: two of its three cards added to the real
  Anki, then Connect dies before recording them; a page of `outcomes` is overwritten; healed; run again. The two are
  found by the job's tag (the real `Steps.by_tag`), the third is made: three notes, each word once.
- **A swap (⇄):** its new card added beside the old one, its record lost with the jobs. The next look finds the card
  (`swap._made_before`): done with it, the old card out of reviews, no line looked for, nothing made. Another ask of the
  same time with no card goes on as it would. Then *Undo*: refused, both cards as they were (no record that Surasura made
  the new one: *Undo for cards made before today is gone*).

`getActiveProfile == "DevTest"` before anything and before teardown. Teardown: every note with the drill's tag deleted,
counted back to 0. The ledger, the lists and the kept copies are in a temp root (`SURASURA_TEST_ROOT`).
"""
import argparse
import datetime
import json
import os
import sqlite3
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# real lines (tests/Test Resources/ja), as live_press_power_drill.py's
OLD, OTHER = ("約束", "明日の約束を忘れないでね。", "約束は必ず守るよ。"), "音楽"


def smash(path, table):
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    root = conn.execute("SELECT rootpage FROM sqlite_master WHERE name = ?", (table,)).fetchone()[0]
    conn.close()
    with open(path, "r+b") as f:
        f.seek((root - 1) * 4096)
        f.write(b"\x5a" * 4096)


def main():
    sys.path.insert(0, REPO)
    from app.path_utils import refuse_real_profile
    refuse_real_profile()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--profile", required=True)
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    ap.add_argument("--back-to", default="User 1", help="the profile loaded at the end")
    a = ap.parse_args()
    if a.profile != "DevTest":
        sys.exit("REFUSED: the drill runs on the DevTest profile only")
    root = tempfile.mkdtemp(prefix="ledger-aside-")
    os.environ["SURASURA_TEST_ROOT"] = root
    from app import anki_connect
    from app.connect import fields, ledger_aside, runner, swap, tidy
    from app.connect.ledger import Ledger, path
    from tests.connect.fake_steps import TAG, WORDS, FakeSteps, Killed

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
        with anki_connect.writer("LEDGER-ASIDE drill", wait=60):
            return ask(action, **params)

    found = ask("getActiveProfile")
    if ask("guiReviewActive"):
        sys.exit("REFUSED: someone is reviewing in Anki")
    if found != "DevTest":
        write("loadProfile", name="DevTest")
        on("DevTest")
    drill = f"surasura::test-ledgeraside-{time.strftime('%Y%m%d%H%M%S')}"
    out = {"root": root, "profile_found": found}
    try:
        if ask("getActiveProfile") != "DevTest":
            sys.exit("REFUSED: Anki isn't on DevTest")

        def add(word, line, *tags):
            return write("addNote", note={"deckName": "DevTest", "modelName": "Lapis", "tags": [drill, *tags], "fields": {
                "Expression": word, "Sentence": line}, "options": {"allowDuplicate": True}})

        def words():
            return sorted(n["fields"]["Expression"]["value"] for n in ask("notesInfo", notes=ask(
                "findNotes", query=f"tag:{drill}")))
        mapping = fields.Mapping("DevTest", "Lapis", {"word": "Expression", "sentence": "Sentence"}, "Expression",
                                 "Sentence", None, None, None)

        class Steps(FakeSteps):
            dies = True

            def mine(self, lang, job, picked, todo, attempt):
                made = []
                for n, w in enumerate(todo):
                    if self.dies and n == 2:
                        raise Killed()
                    made.append({"word": w["word"], "reading": w["reading"], "outcome": "made", "line_start": 1.0,
                                 "note_id": add(w["word"], w["word"], TAG + job["tag"])})
                return {"outcomes": made, "app": "drill", "doubt": False, "tag_pending": []}

            def by_tag(self, lang, job, picked, todo):
                real = runner.Steps({})
                real.url, real._job_mapping = a.url, lambda job: mapping
                return real.by_tag(lang, job, picked, todo)

        # An episode
        steps = Steps(root, {"line": {"ja": [1]}, "queue": {"ja": [1]}})

        def run():
            return runner.run({}, ["ja"], steps=steps, sleep=lambda s: None, looks=1)
        try:
            run()
        except SystemExit:
            pass
        out["cards_before_the_damage"] = len(words())
        smash(path(), "outcomes")
        out["episode_lost"] = ledger_aside.heal(["ja"])["lost"]
        steps.dies = False
        run()
        with Ledger() as ledger:
            out["episode"] = {"state": ledger.jobs("ja")[0]["state"], "each_word_once": words() == sorted(
                w for w, _r in WORDS[1]), "recorded": sum(o["outcome"] == "made" for o in ledger.outcomes(1))}

        # A swap
        word, line, new_line = OLD
        old = add(word, line, "surasura::connect::drill-old")
        asked = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with Ledger() as ledger:
            swap.ensure(ledger)
            for w, note, state in ((word, old, "queued"), (OTHER, None, "asked")):
                ledger.conn.execute("INSERT INTO swaps (language, word, old_note, by, state, at, updated_at) VALUES ('ja', ?, "
                                    "?, 'journey', ?, ?, ?)", (w, note, state, asked, asked))
        time.sleep(1)
        new = add(word, new_line, "surasura::connect::drill-new")
        smash(path(), "jobs")
        out["swap_lost"] = ledger_aside.heal(["ja"])["lost"]
        looked_for = []
        swap.choose_line = lambda language, w, *args, **more: looked_for.append(w)
        swap.states = lambda language: lambda w, reading: None
        swap.sentences.why_none = lambda *args, **more: "no other line"
        tidy.card_word_of = lambda settings, language: lambda n: n["fields"]["Expression"]["value"]
        anki = swap.AnkiSwap(a.url)

        def cards(note):
            return [c["queue"] for c in ask("cardsInfo", cards=ask("notesInfo", notes=[note])[0]["cards"])]
        with Ledger() as ledger:
            swap.look(steps, ledger, "ja", store_id="s1", anki=anki, files=5)
            row = swap._rows(ledger, "old_note = ?", (old,))[0]
            out["swap"] = {"state": row["state"], "with_its_own_card": row["new_note"] == new, "lines_looked_for": looked_for,
                           "notes_of_word": words().count(word), "old_card": cards(old), "new_card": cards(new),
                           "jobs": len(ledger.jobs("ja"))}
            before = (cards(old), cards(new))
            try:
                swap.undo(anki, ledger, "ja", row["id"], open_store=lambda: None, ours="DevTest")
                said = None
            except tidy.Refused as e:
                said = e.say
            out["undo"] = {"refused": said, "both_cards_as_they_were": (cards(old), cards(new)) == before}
        out["kept_files"] = sorted(os.listdir(os.path.join(os.path.dirname(path()), ".trash")))
    finally:
        try:
            if ask("getActiveProfile") == "DevTest":
                left = ask("findNotes", query=f"tag:{drill}")
                if left:
                    write("deleteNotes", notes=left)
                out["teardown_left"] = len(ask("findNotes", query=f"tag:{drill}"))
        finally:
            if a.back_to and a.back_to != "DevTest":
                write("loadProfile", name=a.back_to)
                on(a.back_to)
                out["profile_back"] = ask("getActiveProfile")
            print(json.dumps(out, ensure_ascii=True, indent=1, default=str))


if __name__ == "__main__":
    main()
