"""SWAP-WHEN's proof on DevTest (3.0.23): a green flag read at a sync is made with no mine press, and a *Mine the new
words* press that made nothing says so (never run by the suites; by hand, under `with-lock.sh anki`, Anki open — the
drill loads DevTest and puts the profile back at the end).

    python tests/connect/live_swap_when_drill.py --profile DevTest

- **The sync starts Connect for a swap:** a card in the drill's own deck, then Suspend + Green on it; the known-words
  sync's read (`anki_sync.read_known_signal`, the review loop against the real Anki) queues the swap and starts
  Connect (`kick.kick`, recorded: the temp root never starts a real one).
- **Connect makes it with no episode job:** one look of Connect's run (`runner.run`, its steps the suites' fakes for
  the episodes, Swap's Anki the real one at this url) on a ledger with no job open: the queue's entry becomes Swap's
  ask and its job (the line chosen is handed in; the job itself, Anki Miner's card, is the path every swap takes:
  recorded, not run). Before SWAP-WHEN the run never looked: the entry stayed as it was.
- **The press that made nothing:** an episode mined (its card in DevTest), then *Mine the new words* naming that word
  (the press's job, `level.TOP_UP_PRESS`). Its run reads the words carded from DevTest itself (`findNotes`) and ends
  `done`, nothing to make; Connect's record, the feed and the episode's row then say *Nothing new to mine*.

`getActiveProfile == "DevTest"` before anything and before teardown. Teardown: every note with the drill's tag deleted
(holding `anki-writer`), the drill's deck deleted once empty, counted back to 0. The ledger, the library and the
records are in a temp root (`SURASURA_TEST_ROOT`): Sonic's are never opened.
"""
import argparse
import json
import os
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WORD, LINE = "一生懸命", "一生懸命に走った。"      # (a word of the suite's real episodes, tests/connect/fake_steps.py)


def say(*parts):
    print("·", *parts, flush=True)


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
    root = tempfile.mkdtemp(prefix="swap-when-")
    os.environ["SURASURA_TEST_ROOT"] = root
    os.environ.pop("SURASURA_NO_ANKI_SYNC", None)
    os.environ.pop("SURASURA_CONNECT_KICK", None)
    sys.path.insert(0, REPO)
    from app import anki_connect, anki_sync
    from app.connect import feed, kick, level, review_loop, runner, status, swap, swap_queue
    from app.connect import ledger as ledger_mod
    from app.connect.ledger import Ledger
    from app.services import view_rows
    from tests import connect_helpers as c
    from tests.connect.fake_steps import FakeSteps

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
        with anki_connect.writer("SWAP-WHEN drill", wait=60):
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
    deck = f"DevTest::SwapWhen {run}"
    drill_tag = f"surasura::test-swapwhen-{run}"
    settings = {"connect_enabled": True, "junban_scope": "deck", "junban_deck": deck}
    try:
        if ask("getActiveProfile") != "DevTest":
            sys.exit("REFUSED: Anki isn't on DevTest")
        c.library("ja")
        if not os.path.abspath(ledger_mod.path()).startswith(os.path.abspath(root)):
            sys.exit("REFUSED: the ledger isn't in the drill's temp root")
        write("createDeck", deck=deck)
        models = ask("modelNames")
        model = "Basic" if "Basic" in models else models[0]
        front, back = ask("modelFieldNames", modelName=model)[:2]
        note = write("addNotes", notes=[{"deckName": deck, "modelName": model, "options": {"allowDuplicate": True},
                                         "tags": [drill_tag], "fields": {front: WORD, back: LINE}}])[0]
        card = ask("findCards", query=f"nid:{note}")[0]
        anki = swap.AnkiSwap(a.url)

        # --- the sync starts Connect for a swap -------------------------------------------------------------- #
        kicks = []
        real_kick, kick.kick = kick.kick, lambda s, videos=False: kicks.append(dict(s))
        try:
            out["first_read"] = (review_loop.read("ja", a.url, [deck], [front], settings) or {}).get("loop")
            write("suspend", cards=[card])
            with anki_connect.writer("SWAP-WHEN drill", wait=60):
                anki.set_flag([card], review_loop.FLAG_DEFAULTS[review_loop.SWAP])
            got = anki_sync.read_known_signal("ja", a.url, [deck], [front], settings)
        finally:
            kick.kick = real_kick
        out["sync_loop"] = (got or {}).get("loop")
        out["sync_kicks"] = len(kicks)
        out["queue_after_sync"] = [(e["word"], e["state"]) for e in swap_queue.load("ja")]

        # --- Connect makes it with no episode job ------------------------------------------------------------ #
        with c.store("ja") as s:
            items = s.ids("now")[:2]
        ledger = Ledger(ledger_mod.path())
        out["open_jobs_before"] = len(ledger.open_jobs("ja"))
        os.makedirs(os.path.join(root, "steps"))
        os.makedirs(os.path.join(root, "steps2"))
        steps = FakeSteps(os.path.join(root, "steps"), {"line": {"ja": list(items)}, "queue": {"ja": []}})
        steps.url = a.url                       # Swap's Anki: the real one (its old card read from DevTest)
        jobs = []
        real_choose, real_job = swap.choose_line, runner._job
        swap.choose_line = lambda language, word, *a_, **k: (items[1], LINE)
        runner._job = lambda steps_, ledger_, lang, job, *a_, **k: jobs.append((job.get("kind"), job.get("item_id")))
        try:
            out["run"] = runner.run(settings, ["ja"], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)
        finally:
            swap.choose_line, runner._job = real_choose, real_job
        out["swaps_after_run"] = [(r["word"], r["state"], r["job_id"] is not None)
                                  for r in swap._rows(ledger, "language = ?", ("ja",))]
        out["swap_jobs_run"] = jobs

        # --- the press that made nothing ----------------------------------------------------------------------- #
        item = items[0]

        class DevTestCarded(FakeSteps):         # the pick's carded set: the words DevTest holds a card of
            def _carded(self):
                return {WORD} if ask("findNotes", query=f'"deck:{deck}" "{front}:{WORD}"') else set()
        pressed = DevTestCarded(os.path.join(root, "steps2"), {"line": {"ja": [item]}, "queue": {"ja": []}})
        store_now = pressed.store_id("ja")
        with ledger.transaction():
            mined = ledger.queue("ja", item, "user", None, store_id=store_now)
        ledger.end_batch(mined, 1, "done", [{"word": WORD, "reading": "", "outcome": "made", "note_id": note,
                                             "sentence": LINE}], deck=deck)
        ledger.set_state(mined, "done")
        with ledger.transaction():
            top = ledger.queue_level("ja", item, {(WORD, "イッショウケンメイ")}, source=level.TOP_UP_PRESS,
                                     store_id=store_now, asked_at=time.strftime("%Y-%m-%dT%H:%M:%S"))
        real_look = runner._swap_look
        runner._swap_look = lambda *a_, **k: None        # (the swap above is done with)
        try:
            runner.run(settings, ["ja"], steps=pressed, ledger=ledger, sleep=lambda s: None, looks=1)
        finally:
            runner._swap_look = real_look
        ended = ledger.job_by_id(top)
        out["press_job"] = (ended["state"], ended.get("reason"))
        record = status.read(languages=["ja"], path=ledger_mod.path())
        out["record_topped"] = record["languages"]["ja"].get("topped")
        fed = feed.build(record, "ja").items.get(item)
        out["feed_item"] = (fed.kind, fed.source) if fed else None
        in_anki = view_rows.Status("in_anki", "1", "", "ok")
        out["row_says"] = view_rows._connected(in_anki, fed, "video").label if fed else None
        ledger.close()
    finally:
        try:
            if ask("getActiveProfile") == "DevTest":
                with anki_connect.writer("SWAP-WHEN drill teardown", wait=60):
                    left = ask("findNotes", query=f"tag:{drill_tag}")
                    if left:
                        ask("deleteNotes", notes=left)
                    if deck in ask("deckNames") and not ask("findCards", query=f'"deck:{deck}"'):
                        ask("deleteDecks", decks=[deck], cardsToo=True)
                out["teardown_left"] = len(ask("findNotes", query=f"tag:{drill_tag}"))
                out["deck_left"] = deck in ask("deckNames")
        finally:
            if a.back_to and a.back_to != "DevTest":
                write("loadProfile", name=a.back_to)
                on(a.back_to)
                out["profile_back"] = ask("getActiveProfile")
            print(json.dumps(out, ensure_ascii=True, indent=1, default=str))


if __name__ == "__main__":
    main()
