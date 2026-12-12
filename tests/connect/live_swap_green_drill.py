"""SWAP-GREEN's proof on DevTest (3.0.23, a–d): a green flag on its own is Swap, against a real Anki (never run by the
suites; by hand, under `with-lock.sh anki`, Anki open — the drill loads DevTest and puts the profile back at the end).

    python tests/connect/live_swap_green_drill.py --profile DevTest

- **The loop's reads** (`review_loop.read`, Japanese, the drill's own deck): before the first read, one card green and
  in reviews (a flag put on before the update) and one Suspend + Green (the move before it). The first read queues
  the suspended one and keeps the other as the one-time offer, never a swap; it stays in reviews. Then a card flagged
  green alone is queued and stays in reviews (the reader writes nothing to Anki); a card flagged and taken back
  before the next read drops its entry; *Swap them* (`accept_offer`) and the next read queue the offered card.
- **A new card** (`swap_in_place` off, Chinese): the old card is a note of two cards, the first green alone and the
  second in reviews. After the first look (the job queued) both are still in reviews; once the new card is made both
  are suspended (`took`), the flag left on, the note tagged `surasura::swapped`. *Undo* as *Needs you* presses it
  (`swap.act_undo`): the new card deleted with a backup, both cards back in reviews, the flag off, the tag gone.
  (The in-place case, green alone: `live_full_swap_drill.py --green-alone`.)

`getActiveProfile == "DevTest"` before anything and before teardown. Teardown: every note with the drill's tag deleted
(a test-only delete, holding `anki-writer`), the drill's deck and Tidy's own decks deleted once empty, counted back to
0. The ledger, the library, the records and the backups are in a temp root (`SURASURA_TEST_ROOT`): Sonic's are never
opened.
"""
import argparse
import json
import os
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# (the word, its card's line) — real lines (tests/Test Resources/ja), as the full Swap's drill uses them
LOOP = {"old_green": ("約束", "明日の約束を忘れないでね。"), "old_suspended": ("気配", "誰かの気配がした。"),
        "green_alone": ("溜め息", "思わず溜め息が出た。"), "taken_back": ("説明", "詳しい説明をお願いします。")}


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
    a = ap.parse_args()
    if a.profile != "DevTest":
        sys.exit("REFUSED: the drill runs on the DevTest profile only")
    root = tempfile.mkdtemp(prefix="swap-green-drill-")
    os.environ["SURASURA_TEST_ROOT"] = root
    os.environ.pop("SURASURA_NO_ANKI_SYNC", None)
    sys.path.insert(0, REPO)
    from app import anki_connect
    from app.connect import review_loop, runner, swap, swap_queue
    from app.connect import ledger as ledger_mod
    from app.connect.ledger import Ledger
    from tests.connect.test_j_swap_door import _library
    from tests.connect.test_kantan_sl_swap import CASES, Steps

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
        with anki_connect.writer("SWAP-GREEN drill", wait=60):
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
    deck = f"DevTest::SwapGreen {run}"
    drill_tag = f"surasura::test-swapgreen-{run}"
    settings = {"junban_scope": "deck", "junban_deck": deck}
    try:
        if ask("getActiveProfile") != "DevTest":
            sys.exit("REFUSED: Anki isn't on DevTest")
        write("createDeck", deck=deck)
        models = ask("modelNames")
        model = "Basic (and reversed card)" if "Basic (and reversed card)" in models else "Basic"
        front, back = ask("modelFieldNames", modelName=model)[:2]
        out["model"] = model
        anki = swap.AnkiSwap(a.url)

        def add(word, text, tags=()):
            return write("addNotes", notes=[{"deckName": deck, "modelName": model,
                                             "options": {"allowDuplicate": True}, "tags": [drill_tag, *tags],
                                             "fields": {front: word, back: text}}])[0]

        def cards_of(note):
            return sorted(ask("findCards", query=f"nid:{note}"))

        def flag(cards, n):
            with anki_connect.writer("SWAP-GREEN drill", wait=60):
                anki.set_flag(cards, n)

        def state(cards):
            return [(i["queue"], i.get("flags")) for i in ask("cardsInfo", cards=cards)]

        def tagged(note):
            return swap.SWAP_TAG.lower() in [t.lower() for t in ask("notesInfo", notes=[note])[0].get("tags") or ()]

        def waiting():
            return sorted((e["word"], e["state"], e.get("why")) for e in swap_queue.load("ja"))

        def read():
            got = review_loop.read("ja", a.url, [deck], [front], settings)
            return {"loop": got.get("loop"), "loop_error": got.get("loop_error")}

        # --- the loop's reads (Japanese) ---------------------------------------------------------------------- #
        notes = {k: add(w, t) for k, (w, t) in LOOP.items()}
        first = {k: cards_of(n)[0] for k, n in notes.items()}
        flag([first["old_green"], first["old_suspended"]], review_loop.FLAG_DEFAULTS[review_loop.SWAP])
        write("suspend", cards=[first["old_suspended"]])
        out["read_1"] = read()                                  # the first read after the update
        out["offer_1"] = review_loop.offer("ja")
        out["queue_1"] = waiting()
        out["old_green_after_read_1"] = state([first["old_green"]])
        flag([first["green_alone"], first["taken_back"]], review_loop.FLAG_DEFAULTS[review_loop.SWAP])
        out["read_2"] = read()
        out["queue_2"] = waiting()
        out["green_alone_after_read_2"] = state([first["green_alone"]])
        flag([first["taken_back"]], 0)                          # a mis-tap, taken back before the next sync
        out["read_3"] = read()
        out["queue_3"] = waiting()
        out["accept"] = review_loop.accept_offer("ja")          # *Swap them*, then the sync the window asks
        out["read_4"] = read()
        out["queue_4"] = waiting()
        out["offer_4"] = review_loop.offer("ja")

        # --- A new card (Chinese): the old card's cards taken once it is made; Undo gives them back ---------- #
        zword, zold, zother = CASES["zh"]
        zitem = _library("zh")
        out["ledger_in_temp_root"] = os.path.abspath(ledger_mod.path()).startswith(os.path.abspath(root))
        if not out["ledger_in_temp_root"]:
            sys.exit("REFUSED: the ledger isn't in the drill's temp root")
        old = add(zword, zold)
        cards = cards_of(old)
        flag([cards[0]], review_loop.FLAG_DEFAULTS[review_loop.SWAP])      # green alone, still in reviews
        out["old_before"] = state(cards)
        swap_queue.add("zh", zword, cards[0], old, f"drill-{run}")
        real_choose, real_on = swap.choose_line, swap.in_place_on
        swap.choose_line = lambda language, word, *a_, **k: (zitem, zother)
        swap.in_place_on = lambda settings=None: False
        try:
            with Ledger(ledger_mod.path()) as ledger:
                out["look_1"] = swap.look(Steps(), ledger, "zh", anki=anki, files=5)
                out["old_after_look_1"] = state(cards)
                row = [r for r in swap._rows(ledger, "language = 'zh'")][0]
                out["kind"] = (row["state"], row["kind"], row["by"])
                new = add(zword, zother, [f"surasura::connect::{ledger.tag_id(row['job_id'])}"])
                time.sleep(1.5)
                ledger.end_batch(row["job_id"], 1, "done", [{"word": zword, "reading": "", "outcome": "made",
                                                             "note_id": new}], deck=deck)
                runner._record_made(runner.Steps({}), ledger, "zh", ledger.job_by_id(row["job_id"]), True)
                ledger.set_state(row["job_id"], "done")
                time.sleep(6)               # past the grace: the batch "ended" before any mod could look like an edit
                ledger.conn.execute("UPDATE jobs SET updated_at = ?",
                                    (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),))
                ledger.conn.commit()
                time.sleep(7)
                out["look_2"] = swap.look(Steps(), ledger, "zh", anki=anki, files=5)
                row = swap._rows(ledger, "id = ?", (row["id"],))[0]
                out["made"] = (row["state"], row["new_note"] == new, row["took"], row["tagged"])
        finally:
            swap.choose_line, swap.in_place_on = real_choose, real_on
        out["old_after_made"] = state(cards)
        out["old_tagged_after_made"] = tagged(old)
        out["undo"] = swap.act_undo(settings, "zh", row["id"])
        out["new_left"] = ask("findNotes", query=f"nid:{new}")
        out["old_after_undo"] = state(cards)
        out["old_tagged_after_undo"] = tagged(old)
    finally:
        try:
            if ask("getActiveProfile") == "DevTest":
                with anki_connect.writer("SWAP-GREEN drill teardown", wait=60):
                    left = ask("findNotes", query=f"tag:{drill_tag}")
                    if left:
                        ask("deleteNotes", notes=left)
                    for name in ask("deckNames"):
                        if (name == deck or name.startswith("Surasura Tidy ")) and \
                                not ask("findCards", query=f'"deck:{name}"'):
                            ask("deleteDecks", decks=[name], cardsToo=True)
                out["teardown_left"] = len(ask("findNotes", query=f"tag:{drill_tag}"))
                out["deck_left"] = deck in ask("deckNames")
        finally:
            if a.back_to and a.back_to != "DevTest":
                write("loadProfile", name=a.back_to)
                on(a.back_to)
                out["profile_back"] = ask("getActiveProfile")
            print(json.dumps(out, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
