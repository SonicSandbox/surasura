"""SWAP-ASK's proof on DevTest: a flagged card Surasura didn't make waits for the learner's answer — *Same card, new
sentence* rewrites it IN PLACE with its reviews, interval and due kept (and Undo puts every field back); *A new card*
makes the simple Swap's job beside it; a card of another note type is offered *A new card* alone; the answer's
*Use this every time* is the learner's default, read back from settings.json (never run by the suites; by hand, under
`with-lock.sh anki`, Anki open — the drill loads DevTest and puts the profile back at the end).

    python tests/connect/live_swap_ask_drill.py --profile DevTest [--out <read-back.json>]

- Four cards on DevTest, each with the drill's tag. O: a Lapis card as Connect makes it (recorded made by a job in a
  scratch ledger: the note type Connect's cards are made in). A and B: Lapis cards made by hand (no record), A
  studied twice. D: a card of another note type with a sentence field (the first DevTest has; none: the drill's own
  type, made once and kept). A, B and D: Suspend + Green as the review loop leaves them, queued for Swap.
- `swap_in_place` on (*Swap gives* = *Same card*), *Cards Surasura didn't make* = *Ask* (settings.json in the temp
  root). Connect's look: A, B and D held — no job, no pick; *Needs you*'s card (`services.needs`) lists the three,
  *A new card* first, D's line *only a new card*; a second look reads Anki for none of them.
- The answers as *Needs you* presses them (`swap.act_answer`, the window's worker call): B *A new card* (unticked),
  D *A new card* (its card has no tick), A *Same card* with *Use this every time* (the settings service writes it).
  Then the look: A in place, B and D new cards (`NOT_CONNECTS`). A's write is the real one (`swap.write_in_place`:
  the field writer's replace mode, the media named by the line; `render`'s answer handed in as files in its shape —
  no Anki Miner runs); B's and D's new cards are the simple Swap's own job, made by Anki Miner's `mine` as before
  (drilled by `live_swap_green_drill.py`, `live_full_swap_drill.py --miner`): read here as their jobs, their old
  cards untouched.
- Read back: A's reps, interval, due, lapses and review log unchanged, only its sentence side changed; B's and D's
  notes unchanged; settings.json's `swap_not_ours` = `same` and Connect's reader (`swap.not_ours`) says so. Then
  *Undo* on A: every field back.

`getActiveProfile == "DevTest"` before anything and before teardown. Teardown: the drill's notes and the media it
stored deleted (holding `anki-writer`), counted back to 0. The ledger, the library and settings.json are in a temp
root (`SURASURA_TEST_ROOT`): Sonic's are never opened.
"""
import argparse
import base64
import json
import os
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# (the word, its card's line, the other line its new sentence is from) — real lines (tests/Test Resources/ja)
CARDS = {"O": ("約束", "明日の約束を忘れないでね。", "約束は必ず守るよ。"),
         "A": ("気配", "誰かの気配がした。", "春の気配を感じる。"),
         "B": ("溜め息", "思わず溜め息が出た。", "彼は深い溜め息をついた。"),
         "D": ("景色", "窓からの景色がきれいだ。", "山の上の景色は最高だった。")}
SIDE = ("Sentence", "SentenceFurigana", "SentenceAudio", "Picture", "MiscInfo", "Hint")
OTHER_TYPE = "Surasura drill: another note type"       # made once on DevTest when it has no other sentence type


def say(*parts):
    print(time.strftime("%H:%M:%S"), *parts, flush=True)


def main():
    sys.path.insert(0, REPO)
    from app.path_utils import refuse_real_profile
    refuse_real_profile()           # a lane copy's drill never runs on the real profile (TOOLS-1205)
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--profile", required=True)
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    ap.add_argument("--back-to", default="User 1", help="the profile loaded at the end (lane rules: Sonic's own)")
    ap.add_argument("--out", help="the read-back's JSON, written there too (UTF-8)")
    a = ap.parse_args()
    if a.profile != "DevTest":
        sys.exit("REFUSED: the drill runs on the DevTest profile only")
    root = tempfile.mkdtemp(prefix="swap-ask-drill-")
    os.environ["SURASURA_TEST_ROOT"] = root
    os.environ.pop("SURASURA_NO_ANKI_SYNC", None)
    from app import anki_connect, path_utils, settings_manager
    from app.connect import fields, library, media_names, sentence_audio, swap, swap_queue
    from app.connect import ledger as ledger_mod
    from app.connect.ledger import SWAP, Ledger
    from app.services import needs as service
    from app.services.settings import SettingsService
    from tests import cli_helpers as h
    from tests import connect_helpers as c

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
        with anki_connect.writer("SWAP-ASK drill", wait=60):
            return ask(action, **params)

    class Steps:                        # Connect's steps the look asks: the episode's video is there
        url = a.url

        def subtitle(self, lang, job):
            return None

        def video(self, lang, job):
            return "episode.mkv"

        def reading(self, lang, job):
            return None

    found = ask("getActiveProfile")
    if ask("guiReviewActive"):
        sys.exit("REFUSED: someone is reviewing in Anki")
    if found != "DevTest":
        say("loading DevTest (found", found, ")")
        write("loadProfile", name="DevTest")
        on("DevTest")
    out = {"root": root, "profile_found": found}
    run = time.strftime("%Y%m%d%H%M%S")
    drill_tag = f"surasura::test-swapask-{run}"
    stored = set()
    notes = {}
    try:
        if ask("getActiveProfile") != "DevTest":
            sys.exit("REFUSED: Anki isn't on DevTest")
        if "Lapis" not in ask("modelNames"):
            sys.exit("STOP: DevTest has no Lapis note type")
        have = ask("modelFieldNames", modelName="Lapis")
        missing = [f for f in ("Expression", "ExpressionReading") + SIDE if f not in have]
        if missing:
            sys.exit(f"STOP: DevTest's Lapis has no {missing}")
        # D's note type: another one with a sentence field, as `swap._sentence_of` reads one
        other = None
        for model in ask("modelNames"):
            if model == "Lapis":
                continue
            names = ask("modelFieldNames", modelName=model)
            if swap._sentence_of({"fields": {n: {"value": "x"} for n in names}}) is not None and len(names) >= 2:
                other = (model, names)
                break
        if other is None:
            write("createModel", modelName=OTHER_TYPE, inOrderFields=["Word", "Sentence", "Meaning"],
                  cardTemplates=[{"Name": "Card 1", "Front": "{{Word}}<br>{{Sentence}}", "Back": "{{Meaning}}"}])
            other = (OTHER_TYPE, ["Word", "Sentence", "Meaning"])
            out["other_type_made"] = OTHER_TYPE
        out["other_type"] = other[0]
        c.library("ja")
        folder = os.path.join(h.root(), "User Files", "ja")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "KnownWord.json"), "w", encoding="utf-8") as f:
            json.dump({"words": []}, f)
        with open(os.path.join(folder, "IgnoreList.txt"), "w", encoding="utf-8") as f:
            f.write("")
        for p in (ledger_mod.path(), path_utils.get_settings_path()):
            if not os.path.abspath(p).startswith(os.path.abspath(root)):
                sys.exit(f"REFUSED: {p} isn't in the drill's temp root")
        settings_manager.save_settings(dict(settings_manager.load_settings(), swap_in_place=True,
                                            swap_in_place_chosen=True, swap_not_ours="ask"))
        out["setting_before"] = swap.not_ours()
        ledger = Ledger(ledger_mod.path())
        anki = swap.AnkiSwap(a.url)
        mapping = fields.Mapping("DevTest", "Lapis", {
            "word": "Expression", "sentence": "Sentence", "audio": "SentenceAudio", "picture": "Picture",
            "sentence_furigana": "SentenceFurigana", "source": "MiscInfo", "pitch_position": "PitchPosition"},
            "Expression", "Sentence", "MiscInfo", None, None)
        media_dir = os.path.join(root, "media")
        os.makedirs(media_dir)
        try:
            with c.store("ja") as s:
                items = s.ids("now")[:4]
            # --- the four cards: O as Connect makes it; A, B by hand; D of another note type ----------------- #
            for n, (key, (word, line, _other)) in enumerate(CARDS.items()):
                tags = [drill_tag, "my_own"]
                job = None
                if key == "O":
                    job = ledger.queue("ja", items[n], "user", None, store_id="drill")
                    tags.append(f"surasura::connect::{ledger.tag_id(job)}")
                if key == "D":
                    model, names = other
                    sent = next(x for x in names if swap._sentence_of({"fields": {x: {"value": "x"}}}) is not None)
                    values = {x: "" for x in names}
                    values.update({names[0] if names[0] != sent else names[1]: word,
                                   sent: line.replace(word, f"<b>{word}</b>")})
                else:
                    model = "Lapis"
                    old_clip, old_pic = f"sl-swapaskdrill{run}{key.lower()}.mp3", f"sl-swapaskdrill{run}{key.lower()}.webp"
                    write("storeMediaFile", filename=old_clip,
                          data=base64.b64encode(b"ID3 old " + line.encode()).decode())
                    write("storeMediaFile", filename=old_pic, data=base64.b64encode(b"RIFF old " + key.encode()).decode())
                    stored |= {old_clip, old_pic}
                    values = {x: "" for x in have}
                    values.update({"Expression": word, "Sentence": line.replace(word, f"<b>{word}</b>"),
                                   "SentenceAudio": f"[sound:{old_clip}]", "Picture": f'<img src="{old_pic}">',
                                   "SentenceFurigana": "AJT[いろ]の 古[ふる]い 行[ぎょう]", "Hint": "the old line's",
                                   "MiscInfo": f"Drill - 0{n + 1} @ 00:01:0{n}"})
                with anki_connect.writer("SWAP-ASK drill", wait=60):
                    nid = ask("addNote", note={"deckName": "DevTest", "modelName": model, "fields": values,
                                               "options": {"allowDuplicate": True}, "tags": tags})
                    ask("updateNoteFields", note={"id": nid, "fields": values})    # as written (AJT fills on add)
                if job is not None:
                    ledger.end_batch(job, 1, "done", [{"word": word, "reading": "", "outcome": "made", "note_id": nid,
                                                       "sentence": line}], deck="DevTest")
                    ledger.set_state(job, "done")
                notes[key] = nid
            cards = {k: ask("findCards", query=f"nid:{v}")[0] for k, v in notes.items()}
            try:
                answered = write("answerCards", answers=[{"cardId": cards["A"], "ease": 3}])
                time.sleep(1.1)
                answered += write("answerCards", answers=[{"cardId": cards["A"], "ease": 3}])
            except anki_connect.AnkiError as e:
                answered = f"answerCards: {e}"
            out["studied_A"] = answered
            for key in ("A", "B", "D"):
                write("suspend", cards=[cards[key]])
                with anki_connect.writer("SWAP-ASK drill", wait=60):
                    anki.set_flag([cards[key]], swap.GREEN)
                swap_queue.add("ja", CARDS[key][0], cards[key], notes[key], f"drill-{run}-{key}")
            before_cards = {i["cardId"]: i for i in ask("cardsInfo", cards=list(cards.values()))}
            before_log = {str(k): len(v) for k, v in
                          (write("getReviewsOfCards", cards=[str(x) for x in cards.values()]) or {}).items()}
            before_notes = {n["noteId"]: n for n in ask("notesInfo", notes=list(notes.values()))}
            # --- look 1: the three held for the answer --------------------------------------------------------- #
            picks = {CARDS[k][0]: (items[(i + 1) % 4], CARDS[k][2]) for i, k in enumerate(CARDS)}
            real_choose = swap.choose_line
            swap.choose_line = lambda language, word, *a_, **k: picks[word]
            reads = []
            real_notes = anki.notes
            anki.notes = lambda ids, *a_, **k: (reads.append(list(ids)), real_notes(ids, *a_, **k))[1]
            try:
                out["look_1"] = swap.look(Steps(), ledger, "ja", anki=anki, files=5)
                rows = {r["word"]: r for r in swap._rows(ledger, "language = 'ja'")}
                out["held"] = {k: (rows[CARDS[k][0]]["state"], rows[CARDS[k][0]]["answer"], rows[CARDS[k][0]]["job_id"])
                               for k in ("A", "B", "D")}
                out["swap_jobs_after_look_1"] = ledger.conn.execute("SELECT COUNT(*) FROM jobs WHERE kind = ?",
                                                                    (SWAP,)).fetchone()[0]
                asks = swap.status_of(ledger.conn, "ja")["asks"]
                out["asks"] = asks
                [card] = service._swap_ask_entries({"asks": asks}, frozenset())
                out["needs_you"] = {"title": card.title, "actions": list(card.actions),
                                    "lines": [ln.text for ln in card.lines], "say": card.say}
                reads.clear()
                out["look_2"] = swap.look(Steps(), ledger, "ja", anki=anki, files=6)
                out["anki_reads_while_held"] = len(reads)
                # --- the answers, as *Needs you* presses them ------------------------------------------------- #
                ids = {k: rows[CARDS[k][0]]["id"] for k in ("A", "B", "D")}
                out["answer_B_new"] = swap.act_answer("ja", [ids["B"]], swap.NEW)
                out["answer_D_new"] = swap.act_answer("ja", [ids["D"]], swap.NEW)
                out["answer_A_same"] = swap.act_answer("ja", [ids["A"]], swap.SAME)
                SettingsService(delay=0).set({swap.NOT_OURS: swap.SAME}, now=True)      # *Use this every time*
                out["answer_again"] = swap.act_answer("ja", [ids["A"]], swap.NEW)      # pressed twice: nothing
                with open(path_utils.get_settings_path(), encoding="utf-8") as f:
                    out["setting_saved"] = json.load(f).get(swap.NOT_OURS)
                out["setting_read"] = swap.not_ours()
                out["look_3"] = swap.look(Steps(), ledger, "ja", anki=anki, files=6)
            finally:
                swap.choose_line = real_choose
                anki.notes = real_notes
            rows = {r["word"]: r for r in swap._rows(ledger, "language = 'ja'")}
            out["kinds"] = {k: (rows[CARDS[k][0]]["state"], rows[CARDS[k][0]]["kind"], rows[CARDS[k][0]]["kind_why"],
                                bool(rows[CARDS[k][0]]["job_id"])) for k in ("A", "B", "D")}
            # --- A's in-place write (render's answer handed in), its batch's end, the next look ------------------ #
            word, _line, other_line = CARDS["A"]
            row = swap.in_place_row(ledger, rows[word]["job_id"])
            if row is None:
                out["write_A"] = "not in place"
            else:
                clip, pic = os.path.join(media_dir, f"{word}_1_1.mp3"), os.path.join(media_dir, f"{word}_1_1.webp")
                with open(clip, "wb") as f:
                    f.write(b"ID3 new " + other_line.encode())
                with open(pic, "wb") as f:
                    f.write(b"RIFF new A")
                rendered = {"Expression": word + "（別）", "Sentence": other_line.replace(word, f"<b>{word}</b>"),
                            "SentenceAudio": f"[sound:{os.path.basename(clip)}]",
                            "Picture": f'<img src="{os.path.basename(pic)}">', "SentenceFurigana": "",
                            "MiscInfo": "Drill - 05 @ 00:03:10", "Hint": ""}
                values, named = media_names.by_line(rendered, {os.path.basename(p): p for p in (clip, pic)},
                                                    f"drill-{run}-A", 190.0, 192.5, other_line, "SentenceAudio",
                                                    "Picture")
                stored |= set(named)
                learned = swap.first_met_tag(ledger, notes["A"], lambda: library.open_store("ja"))
                for tries in range(1, 41):  # Anki's media sync after the profile loads refuses media: the job waits
                    try:
                        kind, said = swap.write_in_place(anki, ledger, row, {"fields": values, "files": [clip, pic],
                                                                             "named": named},
                                                         mapping, swap.kept_folder(), learned=learned)
                        break
                    except anki_connect.AnkiError as e:
                        if "syncing" not in str(e) or tries == 40:
                            raise
                        time.sleep(5)
                        row = swap.in_place_row(ledger, rows[word]["job_id"])
                out["write_A"] = (kind, said == notes["A"])
                job = ledger.job_by_id(row["job_id"])
                ledger.end_batch(job["id"], 1, "done", [{"word": word, "reading": "", "outcome": "made",
                                                         "note_id": notes["A"], "sentence": other_line}], deck="DevTest")
                from app.connect import runner
                runner._record_made(runner.Steps({}), ledger, "ja", job, True)
                ledger.set_state(job["id"], "done")
            time.sleep(1.5)
            out["look_4"] = swap.look(Steps(), ledger, "ja", anki=anki, files=6)
            rows = {r["word"]: r for r in swap._rows(ledger, "language = 'ja'")}
            # --- read back ------------------------------------------------------------------------------------ #
            after_cards = {i["cardId"]: i for i in ask("cardsInfo", cards=list(cards.values()))}
            after_log = {str(k): len(v) for k, v in
                         (write("getReviewsOfCards", cards=[str(x) for x in cards.values()]) or {}).items()}
            after_notes = {n["noteId"]: n for n in ask("notesInfo", notes=list(notes.values()))}
            keep = ("reps", "interval", "due", "lapses", "type", "factor")
            cid, nid = cards["A"], notes["A"]
            old_v = {f: v["value"] for f, v in before_notes[nid]["fields"].items()}
            new_v = {f: v["value"] for f, v in after_notes[nid]["fields"].items()}
            out["A"] = {"schedule_kept": {k: before_cards[cid].get(k) == after_cards[cid].get(k) for k in keep},
                        "reps": after_cards[cid].get("reps"),
                        "review_log_kept": before_log.get(str(cid)) == after_log.get(str(cid)),
                        "queue": after_cards[cid]["queue"], "flag": after_cards[cid].get("flags"),
                        "changed": sorted(f for f in new_v if new_v[f] != old_v[f]),
                        "sentence": new_v.get("Sentence"), "row": rows[word]["state"]}
            for key in ("B", "D"):
                n = notes[key]
                out[f"{key}_note_unchanged"] = {f: v["value"] for f, v in after_notes[n]["fields"].items()} == \
                    {f: v["value"] for f, v in before_notes[n]["fields"].items()}
            # --- Undo on A, as *Needs you* presses it --------------------------------------------------------- #
            try:
                out["undo_A"] = swap.undo(anki, ledger, "ja", rows[word]["id"],
                                          open_store=lambda: library.open_store("ja"))
            except Exception as e:          # a refusal says why
                out["undo_A"] = f"{type(e).__name__}: {getattr(e, 'say', e)}"
            undone = ask("notesInfo", notes=[nid])[0]
            now_v = {f: v["value"] for f, v in undone["fields"].items()}
            out["after_undo_A"] = {"every_field_back": now_v == old_v,
                                   "differs": {f: (old_v[f], now_v[f]) for f in sorted(now_v) if now_v[f] != old_v[f]},
                                   "old_media_back": [bool(write("retrieveMediaFile", filename=m)) for m in
                                                      sentence_audio.media_in(old_v["SentenceAudio"] +
                                                                              old_v["Picture"])]}
        finally:
            ledger.close()
    finally:
        try:
            if ask("getActiveProfile") == "DevTest":
                with anki_connect.writer("SWAP-ASK drill teardown", wait=60):
                    left = ask("findNotes", query="tag:surasura::test-swapask-*")   # this run's and any earlier one's
                    if left:
                        ask("deleteNotes", notes=left)
                    for tries in range(40):
                        try:
                            for name in sorted(stored | set(ask("getMediaFilesNames", pattern="sl-swapaskdrill*"))):
                                ask("deleteMediaFile", filename=name)
                            break
                        except anki_connect.AnkiError as e:
                            if "syncing" not in str(e):
                                raise
                            time.sleep(5)
                    out["media_left"] = [m for m in sorted(stored) if ask("retrieveMediaFile", filename=m)] + \
                        ask("getMediaFilesNames", pattern="sl-swapaskdrill*")
                out["teardown_left"] = len(ask("findNotes", query="tag:surasura::test-swapask-*"))
        finally:
            if a.back_to and a.back_to != "DevTest":
                write("loadProfile", name=a.back_to)
                on(a.back_to)
                out["profile_back"] = ask("getActiveProfile")
            text = json.dumps(out, ensure_ascii=False, indent=1, default=str)
            if a.out:
                with open(a.out, "w", encoding="utf-8") as f:
                    f.write(text)
            print(text.encode(sys.stdout.encoding or "utf-8", "backslashreplace").decode(sys.stdout.encoding or "utf-8"))


if __name__ == "__main__":
    main()
