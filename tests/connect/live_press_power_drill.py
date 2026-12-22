"""PRESS-POWER's proof on DevTest: a word refused because of a card you suspended gets its new card beside that one,
which stays exactly as it is (never run by the suites; by hand, under `with-lock.sh anki`, Anki open — the drill loads
DevTest and puts the profile back at the end).

    python tests/connect/live_press_power_drill.py --profile DevTest

- Four Lapis cards of the drill's: one suspended (no flag), one suspended with the green flag, one suspended with
  Surasura's own shelf tag, one never touched. For each, Anki Miner's answer `duplicate` is handed in, then Connect's own
  step runs against the real Anki (`runner._beside_suspended`: `suspended_twin`'s search, `swap.add_new_card`); only
  `render`'s answer is handed in, as files in its shape (no Anki Miner runs).
- Read back: only the first word has a new card, in reviews as any new one; every old card's fields, tags, suspend and
  flag as before. The same step again is refused (the new card is in reviews): never a third. The old card's own line:
  refused.

`getActiveProfile == "DevTest"` before anything and before teardown. Teardown: every note with the drill's tag deleted
and the media it stored (holding `anki-writer`), counted back to 0. The ledger is in a temp root (`SURASURA_TEST_ROOT`).
"""
import argparse
import json
import os
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# (the word, its card's line, the other line) — real lines (tests/Test Resources/ja), as live_full_swap_drill.py's
CARDS = {"away": ("約束", "明日の約束を忘れないでね。", "約束は必ず守るよ。"),
         "flagged": ("気配", "誰かの気配がした。", "春の気配を感じる。"),
         "shelf": ("溜め息", "思わず溜め息が出た。", "彼は深い溜め息をついた。"),
         "learning": ("音楽", "音楽を聴くのが好きだ。", "好きな音楽の話")}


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
    root = tempfile.mkdtemp(prefix="press-power-")
    os.environ["SURASURA_TEST_ROOT"] = root
    from app import anki_connect
    from app.cli import verbs
    from app.connect import anki_miner, fields, runner, swap
    from app.connect.ledger import Ledger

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
        with anki_connect.writer("PRESS-POWER drill", wait=60):
            return ask(action, **params)

    found = ask("getActiveProfile")
    if ask("guiReviewActive"):
        sys.exit("REFUSED: someone is reviewing in Anki")
    if found != "DevTest":
        write("loadProfile", name="DevTest")
        on("DevTest")
    run = time.strftime("%Y%m%d%H%M%S")
    drill = f"surasura::test-presspower-{run}"
    out, media = {"root": root, "profile_found": found}, []
    try:
        if ask("getActiveProfile") != "DevTest":
            sys.exit("REFUSED: Anki isn't on DevTest")
        have = ask("modelFieldNames", modelName="Lapis")
        parts = {"word": "Expression", "sentence": "Sentence", "audio": "SentenceAudio", "picture": "Picture",
                 "sentence_furigana": "SentenceFurigana", "source": "MiscInfo"}
        if any(f not in have for f in ("Expression", "Sentence", "SentenceAudio", "Picture")):
            sys.exit(f"REFUSED: DevTest's Lapis has other fields: {have}")
        mapping = fields.Mapping("DevTest", "Lapis", {k: v for k, v in parts.items() if v in have}, "Expression", "Sentence",
                                 "MiscInfo", None, None)
        anki, notes = swap.AnkiSwap(a.url), {}
        for key, (word, line, _other) in CARDS.items():
            # Connect's own tag: a test card is never counted as the learner's
            tags = [drill, f"surasura::connect::drill-{run}"] + (["surasura::shelf"] if key == "shelf" else [])
            notes[key] = write("addNote", note={"deckName": "DevTest", "modelName": "Lapis", "tags": tags,
                                                "fields": {"Expression": word, "Sentence": line},
                                                "options": {"allowDuplicate": True}})
            cards = ask("notesInfo", notes=[notes[key]])[0]["cards"]
            if key != "learning":
                write("suspend", cards=cards)
            if key == "flagged":
                with anki_connect.writer("PRESS-POWER drill", wait=60):
                    anki.set_flag(cards, 3)

        def seen(note):
            info = ask("notesInfo", notes=[note])[0]
            return {"fields": {k: v["value"] for k, v in info["fields"].items()}, "tags": sorted(info["tags"]),
                    "cards": [(c["queue"], c.get("flags"), c["reps"], c["due"])
                              for c in ask("cardsInfo", cards=info["cards"])]}
        before = {k: seen(n) for k, n in notes.items()}

        def render(*args, **_k):                    # `render`'s answer, in its shape
            word = args[5][0]["word"]
            line = args[5][0]["line_text"]
            clip = os.path.join(root, f"presspower-{run}-{list(CARDS).index(key)}.mp3")
            with open(clip, "wb") as f:
                f.write(b"ID3 " + line.encode("utf-8"))
            return {(word, ""): {"fields": {"Expression": word, "Sentence": line.replace(word, f"<b>{word}</b>"),
                                            "SentenceAudio": f"[sound:{os.path.basename(clip)}]"}, "files": [clip]}}
        anki_miner.find, anki_miner.render_line = (lambda loaded: "am.exe"), render
        verbs._anki_miner_setup = lambda *args, **k: ({}, "p1", mapping)
        steps = runner.Steps({"connect_enabled": True})
        steps.url, steps._mapping = a.url, mapping
        steps.run_dir = lambda job: os.path.join(root, "run")
        steps._anki_miner_held = lambda lang: {}
        steps._settings = lambda lang: {}
        steps.source = lambda lang, job: ("Drill", (1, 1))
        steps._media_key = lambda lang, job: f"presspower-{run}"
        ledger = Ledger(os.path.join(root, "ledger.sqlite"))
        job = ledger.job_by_id(ledger.queue("ja", 1, "user", None, store_id="s1"))

        def press(line_of):
            word, text = CARDS[key][0], CARDS[key][line_of]
            words = [{"word": word, "reading": "", "line_start": 1.0, "line_end": 3.0, "line_text": text}]
            got = {"outcomes": [dict(runner._unsure(words[0]), outcome="duplicate")], "doubt": False}
            began = time.perf_counter()
            runner._beside_suspended(steps, ledger, "ja", job, {"video": "a.mkv", "subtitle": "a.ass"}, words, 1, got)
            return got["outcomes"][0], round((time.perf_counter() - began) * 1000)
        out["own_line"] = {}
        for key in CARDS:
            row, _ms = press(1)
            out["own_line"][key] = row["outcome"]
        made = {}
        for key in CARDS:
            row, ms = press(2)
            made[key] = row
            out[key] = {"outcome": row["outcome"], "ms": ms, "old_as_before": seen(notes[key]) == before[key]}
        new = made["away"].get("note_id")
        if new:
            write("addTags", notes=[new], tags=drill)       # the teardown's tag
            out["new_card"] = seen(new)
            from app.connect import sentence_audio
            media.extend(m for v in out["new_card"]["fields"].values() for m in sentence_audio.media_in(v))
            key = "away"
            out["again"] = press(2)[0]["outcome"]
            out["notes_of_word"] = len(ask("findNotes", query=f'"Expression:{CARDS["away"][0]}" tag:{drill}'))
        out["old_as_before_at_the_end"] = {k: seen(n) == before[k] for k, n in notes.items()}
        ledger.close()
    finally:
        try:
            if ask("getActiveProfile") == "DevTest":
                left = ask("findNotes", query=f"tag:{drill}")
                if left:
                    write("deleteNotes", notes=left)
                for name in media:
                    write("deleteMediaFile", filename=name)
                out["teardown_left"] = (len(ask("findNotes", query=f"tag:{drill}")),
                                        sum(len(write("getMediaFilesNames", pattern=name) or ()) for name in media))
        finally:
            if a.back_to and a.back_to != "DevTest":
                write("loadProfile", name=a.back_to)
                on(a.back_to)
                out["profile_back"] = ask("getActiveProfile")
            print(json.dumps(out, ensure_ascii=True, indent=1, default=str))


if __name__ == "__main__":
    main()
