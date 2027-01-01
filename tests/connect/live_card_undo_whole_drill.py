"""CARD-UNDO-TRUE's proof on DevTest for what writes a learner's own card (never run by the suites; by hand, under
`with-lock.sh anki`, Anki open on DevTest):

    python tests/connect/live_card_undo_whole_drill.py --profile DevTest

A Japanese and a Chinese Lapis note, made for the drill and deleted at the end, their media too. The swap's real write
and Undo through Anki (`swap.write_in_place`, `swap.undo`); `render`'s answer is handed in, no Anki Miner runs.
1. a whole swap, Backfill's reading filled after it, then its Undo: every field, tag and old file as before, byte for
   byte · 2. a reading corrected by hand: the Undo is refused and the card untouched; taken off again, the Undo works ·
3. a sentence saved while the swap's clip is stored, a recording saved while clips are stored: both stay.
`getActiveProfile == "DevTest"` is asked before anything; ledger, lists and kept copies are in a temp root.
"""
import argparse
import os
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CASES = {"ja": ("約束", "明日の約束を忘れないでね。", "約束は必ず守るよ。", "約束[やくそく]は 必[かなら]ず 守[まも]るよ。",
                "約束[やくそく]は 必[かなら]ず 守[まも]る よ。"),
         "zh": ("明天", "我们明天再来吧。", "明天你有空吗？", "明天[míngtiān]你有空[yǒukòng]吗？", "明天[míngtiān]你有空[yǒukōng]吗？")}
TAG = "surasura::drill-card-undo"


def main():
    sys.path.insert(0, REPO)
    from app.path_utils import refuse_real_profile
    refuse_real_profile()           # a lane copy's drill never runs on the real profile (TOOLS-1205)
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--profile", required=True)
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    a = ap.parse_args()
    root = os.environ["SURASURA_TEST_ROOT"] = tempfile.mkdtemp(prefix="card-undo-whole-")
    from app import anki_connect
    from app.connect import fields, sentence_audio as sa, swap, tidy
    from app.connect import ledger as ledger_mod
    from app.connect.ledger import Ledger
    from modules.junban import first_touch

    def ask(action, **params):
        return anki_connect.invoke(action, a.url, timeout=60, **params)

    def write(action, **params):
        with anki_connect.writer("CARD-UNDO drill", wait=60):
            return ask(action, **params)

    def note(n):
        got = ask("notesInfo", notes=[n])[0]
        return {k: v["value"] for k, v in got["fields"].items()}, sorted(got["tags"])

    def put(n, **values):
        ask("updateNoteFields", note={"id": n, "fields": values})
    if a.profile != "DevTest" or ask("getActiveProfile") != "DevTest" or ask("guiReviewActive"):
        sys.exit("REFUSED: the drill runs on the DevTest profile only, and never in a review")
    if not os.path.abspath(ledger_mod.path()).startswith(os.path.abspath(root)):
        sys.exit("REFUSED: the ledger isn't in the drill's temp root")
    names = set(ask("modelFieldNames", modelName="Lapis"))
    mapping = fields.Mapping("DevTest", "Lapis", {
        "word": "Expression", "sentence": "Sentence", "audio": "SentenceAudio", "picture": "Picture",
        "sentence_furigana": "SentenceFurigana", "source": "MiscInfo"}, "Expression", "Sentence", "MiscInfo", None, None)
    made, stored, bad = [], set(), []

    def check(what, ok):
        print("ok  " if ok else "BAD ", what, flush=True)
        if not ok:
            bad.append(what)

    def file(name, text):
        path = os.path.join(root, name)
        with open(path, "wb") as f:
            f.write(text.encode("utf-8"))
        stored.add(name)
        return path

    def saves(after, n, **values):
        """The learner saves `values` of note `n` once, right after the field writer's first stored clip."""
        real = sa.AnkiConnectNotes.store

        def store(self, name, data):
            sa.AnkiConnectNotes.store = real
            got = real(self, name, data)
            put(n, **values)
            return got
        sa.AnkiConnectNotes.store = store
    try:
        for lang, (word, old, new, reading, mine) in CASES.items():
            clip, picture = f"cu-drill-{lang}-old.mp3", f"cu-drill-{lang}-old.webp"
            for name in (clip, picture):
                with open(file(name, "old " + old + name), "rb") as f:
                    write("storeMediaFile", filename=name, data=sa.base64.b64encode(f.read()).decode("ascii"))
            values = {f: "" for f in names}
            values.update(Expression=word, Sentence=old.replace(word, f"<b>{word}</b>"), SentenceAudio=f"[sound:{clip}]",
                          Picture=f'<img src="{picture}">', SentenceFurigana="", Hint="the old line's",
                          MiscInfo="Drill - 01 @ 00:01:00")
            n = write("addNote", note={"deckName": "DevTest", "modelName": "Lapis", "fields": values,
                                       "tags": [TAG, "my_own"], "options": {"allowDuplicate": True}})
            made.append(n)
            write("updateNoteFields", note={"id": n, "fields": values})         # as written (another add-on may fill)
            card = ask("findCards", query=f"nid:{n}")[0]
            new_clip, new_picture = f"cu-drill-{lang}-new.mp3", f"cu-drill-{lang}-new.webp"
            rendered = {"fields": {"Sentence": new.replace(word, f"<b>{word}</b>"), "SentenceAudio": f"[sound:{new_clip}]",
                                   "Picture": f'<img src="{new_picture}">', "MiscInfo": "Drill - 02 @ 00:02:00"},
                        "files": [file(new_clip, "new " + new), file(new_picture, "picture " + new)]}
            with Ledger(ledger_mod.path()) as ledger:
                anki, writer = swap.AnkiSwap(a.url), sa.AnkiConnectNotes(a.url)
                first = ledger.queue(lang, 3, "user", None, store_id="drill")
                ledger.end_batch(first, 1, "done", [{"word": word, "reading": "", "outcome": "made", "note_id": n,
                                                     "sentence": old}], deck="DevTest")
                ledger.set_state(first, "done")

                def asked(item):
                    sid = swap.make_card(lang, word, old_note=n, old_card=card, by=swap.BY_JOURNEY, ledger=ledger,
                                         wake=False, state_of=lambda w, r: None)["id"]
                    job = ledger.queue_swap(lang, item, word, "", "2026-12-31T00:00:00Z", store_id="drill")
                    swap._set(ledger, sid, state=swap.QUEUED, job_id=job, item_id=item, line=new, kind=swap.IN_PLACE)
                    return swap._rows(ledger, "id = ?", (sid,))[0]

                def swapped(item):
                    row = asked(item)
                    got = swap.write_in_place(anki, ledger, row, rendered, mapping, swap.kept_folder())
                    ledger.end_batch(row["job_id"], 1, "done", [{"word": word, "reading": "", "outcome": "made",
                                                                 "note_id": n, "sentence": new}], deck="DevTest")
                    ledger.set_state(row["job_id"], "done")
                    swap._set(ledger, row["id"], state=swap.MADE, new_note=n)
                    return row["id"], got == (swap.IN_PLACE, n)
                before = note(n)
                media = {m: write("retrieveMediaFile", filename=m) for m in (clip, picture)}

                def as_before():
                    return note(n) == before and media == {m: write("retrieveMediaFile", filename=m) for m in media} and \
                        not any(write("retrieveMediaFile", filename=m) for m in (new_clip, new_picture))
                # 1 · the whole swap, Backfill's reading, the Undo
                sid, ok = swapped(7)
                check(f"{lang} 1 swapped in place, the old files gone", ok and note(n)[0]["Sentence"] == rendered["fields"][
                    "Sentence"] and not write("retrieveMediaFile", filename=clip))
                first_touch.note(lang, "backfill", "DevTest", "DevTest", fields={
                    n: {"SentenceFurigana": {"before": "", "after": reading}}})
                write("updateNoteFields", note={"id": n, "fields": {"SentenceFurigana": reading}})
                swap.undo(anki, ledger, lang, sid)
                check(f"{lang} 1 Undo: fields, tags and files byte for byte", as_before())
                # 2 · a reading corrected by hand
                sid, ok = swapped(8)
                write("updateNoteFields", note={"id": n, "fields": {"SentenceFurigana": mine}})
                held = note(n)
                try:
                    swap.undo(anki, ledger, lang, sid)
                    said = None
                except tidy.Refused as e:
                    said = e.say
                check(f"{lang} 2 the Undo is refused, the card untouched", ok and said == swap.CHANGED and note(n) == held)
                write("updateNoteFields", note={"id": n, "fields": {"SentenceFurigana": ""}})
                swap.undo(anki, ledger, lang, sid)
                check(f"{lang} 2 the reading off again: the Undo works, byte for byte", as_before())
                # 3 · saved meanwhile: a sentence during a swap, a recording during a fill
                row, edit = asked(9), old + "（" + mine + "）"
                saves("store", n, Sentence=edit)
                got = swap.write_in_place(anki, ledger, row, rendered, mapping, swap.kept_folder())
                now = note(n)
                check(f"{lang} 3 a sentence saved meanwhile stays, nothing else written", got == (
                    swap.NEW_CARD, swap.HAND_EDITED) and now == ({**before[0], "Sentence": edit}, before[1])
                    and not write("retrieveMediaFile", filename=new_clip))
                write("updateNoteFields", note={"id": n, "fields": {"SentenceAudio": ""}})
                own = f"[sound:{clip}]"
                saves("store", n, SentenceAudio=own)
                got = sa.fill(writer, ledger, {n: os.path.join(root, new_clip)}, tag="surasura::audio-added")
                check(f"{lang} 3 a recording saved meanwhile stays", got["skipped"] == {n: sa.HAS_AUDIO}
                      and note(n)[0]["SentenceAudio"] == own and note(n)[1] == before[1])
    finally:
        write("deleteNotes", notes=made)
        names = stored | {sa.clip_name(os.path.join(root, m))[0] for m in stored if m.endswith("-new.mp3")}
        for name in names:
            write("deleteMediaFile", filename=name)
        print("left: notes", ask("findNotes", query=f"tag:{TAG}"), "· media",
              [m for m in names if write("retrieveMediaFile", filename=m)], flush=True)
    print("DRILL", "RED: " + " · ".join(bad) if bad else "GREEN", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
