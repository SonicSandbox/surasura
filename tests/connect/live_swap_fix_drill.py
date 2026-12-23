"""SWAP-FIX's proof on DevTest: ⇄ on a known word's card and on a set phrase's card each get a new sentence (never run
by the suites; by hand, under `with-lock.sh anki`, Anki open — the drill loads DevTest and puts the profile back at
the end).

    python tests/connect/live_swap_fix_drill.py --profile DevTest

- A real library of two subtitle episodes (the old cards' lines, then the library's other lines), the learner's known
  words (固まり among them), a real Generate at level 2 (its plan is format 5, the sentence table beside it), the token
  store indexed. *Same card, new sentence* on (Sonic's ruling: ⇄ swaps known or not).
- Two cards Connect didn't make, in DevTest: 塊 (known as 固まり) and フリをする (a set phrase, 振りを為る), each with its
  old sentence. The learner's ⇄ (Suspend + Green) is recorded as the review loop records it (`swap_queue.add`).
- Connect's look (`swap.look`, the real picker, the old sentence read from Anki through Swap's Anki): each ask resolves
  to its key, is kept though known, and is queued with another line of the library — never the old card's. The job
  "mines" its card in DevTest (the job's tag, the new line), the next look marks it made: the old card tagged
  `surasura::swapped`. *Undo* as *Needs you* presses it: the new card deleted with a backup.

`getActiveProfile == "DevTest"` before anything and before teardown. Teardown: every note with the drill's tag deleted
(a test-only delete, holding `anki-writer`), Tidy's own decks deleted once empty, counted back to 0. The ledger, the
library, the settings and the backups are in a temp root (`SURASURA_TEST_ROOT`): Sonic's are never opened.
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GREEN = 3
CARDS = ("塊", "フリをする")
EXPECTED = {"塊": ("固まり", "カタマリ"), "フリをする": ("振りを為る", "フリヲスル")}


def say(*parts):
    print(time.strftime("%H:%M:%S"), *parts, flush=True)


def _srt(lines):
    out = []
    for n, text in enumerate(lines):
        out += [str(n + 1), f"00:00:{n * 3:02d},000 --> 00:00:{n * 3 + 2:02d},500", text, ""]
    return "\n".join(out)


def main():
    sys.path.insert(0, REPO)
    from app.path_utils import refuse_real_profile
    refuse_real_profile()           # a lane copy's drill never runs on the real profile (TOOLS-1205)
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--profile", required=True)
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    ap.add_argument("--back-to", default="User 1", help="the profile loaded at the end (lane rules: Sonic's own)")
    a = ap.parse_args()
    if a.profile != "DevTest":
        sys.exit("REFUSED: the drill runs on the DevTest profile only")
    root = tempfile.mkdtemp(prefix="swap-fix-drill-")
    os.environ["SURASURA_TEST_ROOT"] = root
    os.environ.pop("SURASURA_NO_ANKI_SYNC", None)
    sys.path.insert(0, REPO)
    from app import analyzer, anki_connect, library_store, sentence_corpus as sc
    from app.connect import runner, sentences, swap, swap_queue
    from app.connect import ledger as ledger_mod
    from app.connect.ledger import Ledger
    from tests import cli_helpers as h
    from tests import connect_helpers as c
    from tests.connect.test_kantan_sl_swap import Steps
    from tests.connect.test_swap_fix import JA_KNOWN, JA_OLD, JA_OTHER
    from tests.test_sentence_table import _generate_at

    # --- the library, the known words, a real Generate (format 5) — all in the temp root
    lang = "ja"
    folder = os.path.join(root, "data", lang, "HighPriority")
    os.makedirs(folder, exist_ok=True)
    for name, lines in (("第01話.ja.srt", list(JA_OLD.values())), ("第02話.ja.srt", JA_OTHER)):
        with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
            f.write(_srt(lines))
    user_files = os.path.join(root, "User Files", lang)
    os.makedirs(user_files, exist_ok=True)
    with open(os.path.join(user_files, "KnownWord.json"), "w", encoding="utf-8") as f:
        json.dump({"words": [{"dictForm": w, "knownStatus": "KNOWN"} for w in JA_KNOWN]}, f, ensure_ascii=False)
    os.makedirs(os.path.join(root, "results"), exist_ok=True)
    shutil.copytree(os.path.join(REPO, "templates"), os.path.join(root, "templates"))   # (the Generate's report)
    # Anki stays a closed port for the Generate (it never reads DevTest's cards as known): Swap's Anki is handed in
    h.write_settings(target_language=lang, connect_enabled=True, swap_in_place=True, swap_in_place_chosen=True)
    data_dir, _uf = c.dirs(lang)
    assert library_store.maintain(lang, data_dir, user_files, from_folders=True) == library_store.EXIT_DONE
    _generate_at(lang, 2)
    analyzer.SANITIZE_JA = True
    sc.build(lang, os.path.join(root, "corpus.zip"), progress=lambda message: None)
    out = {"root": root, "ledger_in_temp_root": os.path.abspath(ledger_mod.path()).startswith(os.path.abspath(root))}
    if not out["ledger_in_temp_root"]:
        sys.exit("REFUSED: the ledger isn't in the drill's temp root")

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
        with anki_connect.writer("SWAP-FIX drill", wait=60):
            return ask(action, **params)

    found = ask("getActiveProfile")
    if ask("guiReviewActive"):
        sys.exit("REFUSED: someone is reviewing in Anki")
    if found != "DevTest":
        say("loading DevTest (found", found, ")")
        write("loadProfile", name="DevTest")
        on("DevTest")
    out["profile_found"] = found
    run = time.strftime("%Y%m%d%H%M%S")
    drill_tag = f"surasura::test-swapfix-{run}"
    try:
        if ask("getActiveProfile") != "DevTest":
            sys.exit("REFUSED: Anki isn't on DevTest")
        model = word_field = sentence_field = None
        for name in ask("modelNames"):      # a note type with a word field and a Sentence field (Lapis, as mined)
            fields = ask("modelFieldNames", modelName=name)
            plain = [f for f in fields if "sentence" in f.lower()
                     and not any(x in f.lower() for x in ("audio", "furigana", "translat", "hint"))]
            if plain and fields[0] not in plain:
                model, word_field, sentence_field = name, fields[0], plain[0]
                if "lapis" in name.lower():
                    break
        if model is None:
            sys.exit("REFUSED: DevTest has no note type with a Sentence field")
        out["model"] = (model, word_field, sentence_field)
        anki = swap.AnkiSwap(a.url)

        def add(word, text, tags):
            return write("addNotes", notes=[{"deckName": "DevTest", "modelName": model,
                                             "options": {"allowDuplicate": True}, "tags": [drill_tag] + tags,
                                             "fields": {word_field: word, sentence_field: text}}])[0]

        def tagged(note):
            return swap.SWAP_TAG.lower() in [t.lower() for t in ask("notesInfo", notes=[note])[0].get("tags") or ()]

        def mined(ledger, row, text):
            """Connect's job for the ask "mines" its card in DevTest and ends as the runner ends it; past the grace."""
            note = add(row["word"], text, [f"surasura::connect::{ledger.tag_id(row['job_id'])}"])
            time.sleep(1.5)
            ledger.end_batch(row["job_id"], 1, "done", [{"word": row["word"], "reading": row.get("reading") or "",
                                                         "outcome": "made", "note_id": note}], deck="DevTest")
            runner._record_made(runner.Steps({}), ledger, lang, ledger.job_by_id(row["job_id"]), True)
            ledger.set_state(row["job_id"], "done")
            time.sleep(6)
            ledger.conn.execute("UPDATE jobs SET updated_at = ?", (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),))
            ledger.conn.commit()
            time.sleep(7)
            return note

        # --- the learner's ⇄ on each card (Suspend + Green), recorded as the review loop records it
        olds, refs = {}, {}
        for word in CARDS:
            olds[word] = add(word, JA_OLD[word], [])
            card = sorted(ask("findCards", query=f"nid:{olds[word]}"))[0]
            write("suspend", cards=[card])
            with anki_connect.writer("SWAP-FIX drill", wait=60):
                anki.set_flag([card], GREEN)
            refs[word] = swap_queue.add(lang, word, card, olds[word], f"sync-drill-{run}")["id"]
        news, rows = {}, {}
        with Ledger(ledger_mod.path()) as ledger:
            for n in range(1, 5):           # Connect runs one swap job at a time: a look, its card mined, the next
                out[f"look_{n}"] = swap.look(Steps(), ledger, lang, anki=anki, files=2)
                rows = {r["card_word"] or r["word"]: r for r in swap._rows(ledger, "language = ?", (lang,))}
                for word in CARDS:
                    row = rows.get(word) or {}
                    if row.get("state") != swap.QUEUED or word in news:
                        continue
                    line = row.get("line") or ""
                    out[f"{word}_asked"] = {"look": n, "key": (row.get("word"), row.get("reading")),
                                            "key_ok": (row.get("word"), row.get("reading")) == EXPECTED[word],
                                            "line": line, "line_is_another": bool(line) and line in JA_OTHER
                                            and not sentences.same_line(line, [JA_OLD[word]]),
                                            "known_kept": (swap.spec_of(row["job_id"], lang) or {}).get("known")}
                    news[word] = mined(ledger, row, line)
                if all((rows.get(w) or {}).get("state") == swap.MADE for w in CARDS):
                    break
            for word in CARDS:
                row = rows.get(word)
                if not row:
                    out[f"{word}_made"] = None
                    continue
                out[f"{word}_made"] = {"state": row["state"], "new_note_ok": row["new_note"] == news.get(word),
                                       "old_tagged": tagged(olds[word]),
                                       "queue_entry_made": [e.get("made") for e in swap_queue.load(lang)
                                                            if e["id"] == refs[word]]}
        undo_word = CARDS[0]
        undo_id = rows[undo_word]["id"] if undo_word in rows else None
        if undo_id is not None and undo_word in news:
            out["undo"] = swap.act_undo({}, lang, undo_id)
            out["undo_new_left"] = ask("findNotes", query=f"nid:{news[undo_word]}")
    finally:
        try:
            if ask("getActiveProfile") == "DevTest":
                with anki_connect.writer("SWAP-FIX drill teardown", wait=60):
                    left = ask("findNotes", query=f"tag:{drill_tag}")
                    if left:
                        ask("deleteNotes", notes=left)
                    for deck in ask("deckNames"):
                        if deck.startswith("Surasura Tidy ") and not ask("findCards", query=f'"deck:{deck}"'):
                            ask("deleteDecks", decks=[deck], cardsToo=True)
                out["teardown_left"] = len(ask("findNotes", query=f"tag:{drill_tag}"))
        finally:
            if a.back_to and a.back_to != "DevTest":
                write("loadProfile", name=a.back_to)
                on(a.back_to)
                out["profile_back"] = ask("getActiveProfile")
            print(json.dumps(out, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
