"""REMAKE-KEEP's proof on DevTest (3.0.22): *Make my new cards again…* with its second tick — *Also flagged cards and
ones you asked for* — against a real Anki (never run by the suites; by hand, under `with-lock.sh anki`, Anki open —
the drill loads DevTest and puts the profile back at the end).

    python tests/connect/live_remake_keep_drill.py --profile DevTest --lang ja

- Every card is in the drill's own top-level deck (`Surasura Remake Keep Drill <run>`), never DevTest's own (the
  settings name no deck of Surasura's: the remake reads only the decks its made notes were put in). A scratch ledger,
  library and word lists (a temp `SURASURA_TEST_ROOT`): one finished job made the notes.
- The cases (real words of the language), made by Surasura: plain · Ignore (Suspend + red) · Swap (Suspend + green,
  and a swap queued for it) · Junban's set aside (purple + `Surasura::later`) · the learner's own blue flag · asked
  for (a swap's new card: Swap's record, read through `swap.new_cards`) — these go with both ticks; Known (Suspend +
  Mark) with a red flag too · answered then reset to new, flagged — these stay. From before: plain (goes with the first
  tick) · purple-flagged (goes only with both).
- `tidy.remake_plan` (the counts by colour, asked, kept), then `tidy.remake(before=True, wide=True)` with the
  known-words sync's decks set to the drill's deck, so the review loop's real read runs: the Ignore word must be on the
  Ignore list and the Swap card's swap queued **before** the delete (its time and the cards still in Anki are taken
  at the read), and the queued swap dropped after; then `tidy.restore` puts every note back.

`getActiveProfile == "DevTest"` before anything and before teardown. Teardown: every note with the drill's tag
deleted, the drill's deck and Tidy's own deck removed (holding `anki-writer`), counted back to 0.
"""
import argparse
import json
import os
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WORDS = {"ja": ["上層部", "一生懸命", "走り出す", "気配", "溜め息", "約束", "雰囲気", "手作り", "眼差し", "仰ぐ"],
         "zh": ["遗憾", "漂亮", "哎呀", "约定", "叹气", "气氛", "学习", "眼神", "仰望", "希望"]}
MADE = ["plain", "ignore", "swap", "later", "own", "asked", "known", "reset"]
BEFORE = ["before_new", "before_flagged"]
GO = {"plain", "ignore", "swap", "later", "own", "asked", "before_new", "before_flagged"}


def say(*parts):
    print(time.strftime("%H:%M:%S"), *parts, flush=True)


def main():
    sys.path.insert(0, REPO)
    from app.path_utils import refuse_real_profile
    refuse_real_profile()           # a lane copy's drill never runs on the real profile (TOOLS-1205)
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--profile", required=True)
    ap.add_argument("--lang", choices=["ja", "zh"], required=True)
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    ap.add_argument("--back-to", default="User 1", help="the profile loaded at the end (lane rules: Sonic's own)")
    a = ap.parse_args()
    if a.profile != "DevTest":
        sys.exit("REFUSED: the drill runs on the DevTest profile only")
    root = tempfile.mkdtemp(prefix="remake-keep-drill-")
    os.environ["SURASURA_TEST_ROOT"] = root
    os.environ.pop("SURASURA_NO_ANKI_SYNC", None)
    sys.path.insert(0, REPO)
    from app import anki_connect, anki_sync
    from app.connect import library, swap, swap_queue, tidy
    from app.connect.ledger import Ledger
    from app.services import word_marks
    from tests import connect_helpers as c
    lang = a.lang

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
        with anki_connect.writer("REMAKE-KEEP drill", wait=60):
            return ask(action, **params)

    found = ask("getActiveProfile")
    if ask("guiReviewActive"):
        sys.exit("REFUSED: someone is reviewing in Anki")
    if found != "DevTest":
        say("loading DevTest (found", found, ")")
        write("loadProfile", name="DevTest")
        on("DevTest")
    out = {"root": root, "lang": lang, "profile_found": found}
    open_store = lambda: library.open_store(lang)      # noqa: E731
    run = time.strftime("%Y%m%d%H%M%S")
    deck = f"Surasura Remake Keep Drill {run}"
    drill_tag = f"surasura::test-remake-keep-{run}"
    try:
        if ask("getActiveProfile") != "DevTest":
            sys.exit("REFUSED: Anki isn't on DevTest")
        c.library(lang)
        ledger = Ledger(os.path.join(root, "connect", "ledger.sqlite"))
        try:
            with c.store(lang) as s:
                item = s.ids("now")[0]
            job_id = ledger.queue(lang, item, "user", None, store_id="drill")
            job_tag = f"surasura::connect::{ledger.tag_id(job_id)}"
            models = ask("modelNames")
            model = "Basic" if "Basic" in models else models[0]
            front, back = ask("modelFieldNames", modelName=model)[:2]
            write("createDeck", deck=deck)
            cases = MADE + BEFORE
            words = dict(zip(cases, WORDS[lang]))

            def note_of(case):
                tags = [drill_tag] + ([job_tag] if case in MADE else ["anki_miner"])
                return {"deckName": deck, "modelName": model, "options": {"allowDuplicate": True}, "tags": tags,
                        "fields": {front: words[case], back: f"Remake keep {case}"}}
            ids = write("addNotes", notes=[note_of(cs) for cs in cases])
            note = dict(zip(cases, ids))
            by_note = {v: k for k, v in note.items()}
            ledger.end_batch(job_id, 1, "done", [{"word": words[cs], "reading": "", "outcome": "made",
                                                  "note_id": note[cs]} for cs in MADE], deck=deck)
            ledger.set_state(job_id, "done")
            with c.store(lang) as s:
                library.record_batch(s, item, {words[cs]: [note[cs]] for cs in MADE},
                                     time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), batch="drill")
            card = {cs: ask("findCards", query=f"nid:{n}")[0] for cs, n in note.items()}
            write("suspend", cards=[card["ignore"], card["swap"], card["known"]])
            for cs, flag in (("ignore", 1), ("swap", 3), ("later", 7), ("own", 4), ("known", 4), ("reset", 5),
                             ("before_flagged", 7)):
                write("setSpecificValueOfCard", card=card[cs], keys=["flags"], newValues=[flag])
            write("addTags", notes=[note["later"]], tags="Surasura::later")
            write("addTags", notes=[note["known"]], tags="marked")
            write("answerCards", answers=[{"cardId": card["reset"], "ease": 3}])
            write("forgetCards", cards=[card["reset"]])
            write("setSpecificValueOfCard", card=card["reset"], keys=["reps", "lapses"], newValues=[0, 0],
                  warning_check=True)
            # asked for: Swap's record says this note is a swap's new card (the record itself is Swap's lanes')
            plain_new_cards = swap.new_cards
            swap.new_cards = lambda ledger_, language, ids_: frozenset(int(n) for n in ids_
                                                                       if int(n) == note["asked"])
            settings = {"connect_enabled": True, "anki_sync_decks": {lang: [deck]},
                        "anki_sync_fields": {lang: [front]}}
            anki = tidy.AnkiConnectTidy(a.url)
            with anki_connect.writer("REMAKE-KEEP drill: the count", wait=60):    # the review log is read under it
                plan = tidy.remake_plan(anki, ledger, lang, settings, open_store)
            out["plan"] = {"made": sorted(by_note[n] for n in plan["made"]),
                           "before": sorted(by_note[n] for n in plan["before"]), "flagged": plan["flagged"],
                           "asked": plan["asked"], "kept": plan["kept"]}
            from app.qt import remake_sheet
            out["sheet_says"] = {f"{b}/{w}": remake_sheet.going(plan, b, w) for b in (False, True)
                                 for w in (False, True)}
            # the loop's read, watched: when it runs, which drill cards Anki still has and what it recorded
            plain_read, seen = anki_sync.read_known_signal, {}

            def watched(*args, **kw):
                got = plain_read(*args, **kw)
                seen["still_in_anki"] = sorted(by_note[n] for n in ask("findNotes", query=f"tag:{drill_tag}"))
                seen["ignore_word"] = word_marks.states(lang, [words["ignore"]]).get(words["ignore"])
                seen["swap_waiting"] = [s_["card"] for s_ in swap_queue.waiting(lang)]
                seen["loop"] = (got or {}).get("loop")
                seen["loop_error"] = (got or {}).get("loop_error")
                return got
            anki_sync.read_known_signal = watched
            try:
                done = tidy.remake(anki, ledger, lang, settings, open_store, before=True, wide=True)
            finally:
                anki_sync.read_known_signal = plain_read
                swap.new_cards = plain_new_cards
            out["at_the_loops_read"] = seen
            out["read_before_the_delete"] = set(seen.get("still_in_anki") or ()) >= GO
            out["ignore_on_the_list"] = seen.get("ignore_word") == "ignore"
            out["swap_queued_at_the_read"] = card["swap"] in (seen.get("swap_waiting") or ())
            out["deleted"] = sorted(by_note[n] for n in done["deleted"])
            out["kept"] = {by_note[n]: why for n, why in done["kept"]}
            out["deleted_is_the_planned_set"] = set(out["deleted"]) == GO
            out["sheet_matches"] = len(done["deleted"]) == out["sheet_says"]["True/True"]
            out["swaps_dropped"] = done.get("swaps")
            out["swap_entry"] = [{"card": s_["card"], "state": s_["state"], "why": s_.get("why")}
                                 for s_ in swap_queue.load(lang)]
            out["still_in_anki"] = sorted(by_note[n] for n in ask("findNotes", query=f"tag:{drill_tag}"))
            back_ = tidy.restore(anki, ledger, done["id"], open_store, word_of=tidy.card_word_of({}, lang))
            out["restore"] = {"back": back_["back"], "skipped": back_["skipped"], "missing": back_["missing"]}
            flags_now = {by_note[int(cd["note"])]: cd["flags"]
                         for cd in ask("cardsInfo", cards=ask("findCards", query=f"tag:{drill_tag}"))}
            out["flags_after_undo"] = flags_now
        finally:
            ledger.close()
            if ask("getActiveProfile") == "DevTest":
                with anki_connect.writer("REMAKE-KEEP drill teardown", wait=60):
                    left = ask("findNotes", query=f"tag:{drill_tag}")
                    if left:
                        ask("deleteNotes", notes=left)
                    for d in ask("deckNames"):
                        if (d == deck or d.startswith(deck + "::") or d.startswith("Surasura Tidy ")) and not ask(
                                "findCards", query=f'"deck:{d}"'):
                            ask("deleteDecks", decks=[d], cardsToo=True)
                out["teardown_left"] = len(ask("findNotes", query=f"tag:{drill_tag}"))
                out["decks_left"] = [d for d in ask("deckNames") if d.startswith(deck)]
    finally:
        if a.back_to and a.back_to != "DevTest":
            write("loadProfile", name=a.back_to)
            on(a.back_to)
            out["profile_back"] = ask("getActiveProfile")
        print(json.dumps(out, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
