"""CONNECT-KEYS' proof on DevTest: a card the learner edited to another word in Anki, pressed on through the journey's
two routes, against a real Anki (never run by the suites; by hand, under `with-lock.sh anki`, Anki open — the drill
loads DevTest and puts the profile back at the end).

    python tests/connect/live_connect_keys_drill.py --profile DevTest

- **A — after a sync** (Japanese): Connect's card for 借りる, its front edited to 本 in Anki, the sync's read saying so
  (the backlog). *Add now* on 借りる is a new card (never a ⇄ of the edited one): made, the edited card untouched. ⇄ on
  本 swaps the edited card: made, it is out of reviews and tagged; Undo puts it back.
- **B — before the next sync** (Chinese, *Same card* on): 我们's card edited to 夜市, the backlog still saying 我们.
  The door asks a ⇄ of it (it can't know); Swap's read at its start shows another word: the ask is *Add now*, made,
  the edited card never suspended, tagged or rewritten.
- **C — in neither record, *A new card*** (Japanese): A's Add now undone, the edited card in neither of the sync's
  records (the backlog empty, as for a card studied to maturity), the setting off. The door asks a ⇄; Swap's read at its tag shows another word: *Add now*, the card untouched.

`getActiveProfile == "DevTest"` before anything and before teardown. Teardown: every note with the drill's tag deleted
(a test-only delete, holding `anki-writer`), Tidy's own decks deleted once empty, counted back to 0. The ledger, the
library, the settings and the backups are in a temp root (`SURASURA_TEST_ROOT`): Sonic's are never opened.
"""
import argparse
import json
import os
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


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
    root = tempfile.mkdtemp(prefix="connect-keys-drill-")
    os.environ["SURASURA_TEST_ROOT"] = root
    os.environ.pop("SURASURA_NO_ANKI_SYNC", None)
    sys.path.insert(0, REPO)
    from app import anki_connect, settings_manager
    from app.connect import door_routes, runner, swap
    from app.connect import ledger as ledger_mod
    from app.connect.ledger import Ledger
    from tests.connect.test_connect_keys import _backlog
    from tests.connect.test_j_swap_door import _connects_card, _library, _line
    from tests.connect.test_kantan_sl_swap import CASES, JA, ZH, Steps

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
        with anki_connect.writer("CONNECT-KEYS drill", wait=60):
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
    settings = {"junban_scope": "deck", "junban_deck": "DevTest"}
    try:
        if ask("getActiveProfile") != "DevTest":
            sys.exit("REFUSED: Anki isn't on DevTest")
        drill_tag = f"surasura::test-connect-keys-{run}"
        models = ask("modelNames")
        model = "Basic" if "Basic" in models else models[0]
        front, back = ask("modelFieldNames", modelName=model)[:2]
        out["model"] = model

        def add(word, text, tags):
            return write("addNotes", notes=[{"deckName": "DevTest", "modelName": model,
                                             "options": {"allowDuplicate": True}, "tags": [drill_tag] + tags,
                                             "fields": {front: word, back: text}}])[0]

        def edit(note, word):
            """The learner's edit in Anki's browser: the card's front (the sync's word field, Auto = the first)."""
            write("updateNoteFields", note={"id": note, "fields": {front: word}})

        def card_of(note):
            (info,) = ask("notesInfo", notes=[note])
            (card,) = ask("cardsInfo", cards=info["cards"])
            return {"word": info["fields"][front]["value"], "sentence": info["fields"][back]["value"],
                    "queue": card["queue"], "flags": card.get("flags"),
                    "swap_tag": swap.SWAP_TAG.lower() in [t.lower() for t in info.get("tags") or ()]}

        def mined(ledger, lang, row, word, text):
            """Connect's job for the ask "mines" its card in DevTest and ends as the runner ends it; past the grace."""
            note = add(word, text, [f"surasura::connect::{ledger.tag_id(row['job_id'])}"])
            time.sleep(1.5)
            ledger.end_batch(row["job_id"], 1, "done", [{"word": word, "reading": "", "outcome": "made",
                                                         "note_id": note}], deck="DevTest")
            runner._record_made(runner.Steps({}), ledger, lang, ledger.job_by_id(row["job_id"]), True)
            ledger.set_state(row["job_id"], "done")
            time.sleep(6)                   # past the grace: the batch "ended" before any mod could look like an edit
            ledger.conn.execute("UPDATE jobs SET updated_at = ?", (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),))
            ledger.conn.commit()
            time.sleep(7)
            return note

        def row_of(swap_id):
            with Ledger(ledger_mod.path()) as ledger:
                r = swap._rows(ledger, "id = ?", (swap_id,))[0]
            return {k: r.get(k) for k in ("state", "by", "old_note", "kind", "kind_why", "new_note", "took")}

        def pressed_through(lang, got, word, other, subtitle):
            """Connect's looks for the ask: queued (the job), mined, made -> the row at each."""
            seen = {}
            with Ledger(ledger_mod.path()) as ledger:
                seen["look_1"] = swap.look(Steps(subtitle=subtitle), ledger, lang, anki=anki, files=5)
                seen["queued"] = row_of(got["id"])
                row = swap._rows(ledger, "id = ?", (got["id"],))[0]
                seen["new"] = mined(ledger, lang, row, word, other)
                seen["look_2"] = swap.look(Steps(), ledger, lang, anki=anki, files=5)
                seen["made"] = row_of(got["id"])
            return seen

        anki = swap.AnkiSwap(a.url)
        out["ledger_in_temp_root"] = os.path.abspath(ledger_mod.path()).startswith(os.path.abspath(root))
        if not out["ledger_in_temp_root"]:
            sys.exit("REFUSED: the ledger isn't in the drill's temp root")

        # --- A: after a sync (Japanese)
        word, old_line, other = CASES["ja"]
        item = _library("ja")
        line = _line("ja", item, other)[0]
        old = add(word, old_line, [])
        with Ledger(ledger_mod.path()) as ledger:
            _connects_card(ledger, "ja", item, note=old)
        edit(old, "本")
        _backlog("ja", {old: "本"})                     # the sync's read of the edit
        out["A_card_before"] = card_of(old)
        got = door_routes.card_route({"lang": "ja", "word": word, "line_id": line}, None)
        out["A_add_now_press"] = got
        out["A_add_now"] = pressed_through("ja", got, word, other, JA)
        out["A_card_after_add_now"] = card_of(old)
        a_add_now = got["id"]
        got = door_routes.swap_route({"lang": "ja", "word": "本", "line_id": line}, None)
        out["A_swap_press"] = got
        out["A_swap_row"] = row_of(got["id"])
        out["A_swap"] = pressed_through("ja", got, "本", other, JA)
        out["A_card_after_swap"] = card_of(old)
        out["A_swap_undo"] = swap.act_undo(settings, "ja", got["id"])
        out["A_card_after_swap_undo"] = card_of(old)

        # --- B: before the next sync (Chinese, Same card on: the shipped default)
        zword, zold, zother = CASES["zh"]
        zitem = _library("zh")
        zline = _line("zh", zitem, zother)[0]
        zold_note = add(zword, zold, [])
        with Ledger(ledger_mod.path()) as ledger:
            _connects_card(ledger, "zh", zitem, note=zold_note)
        _backlog("zh", {zold_note: zword})              # synced before the edit
        edit(zold_note, "夜市")
        out["B_in_place_on"] = swap.in_place_on()
        got = door_routes.card_route({"lang": "zh", "word": zword, "line_id": zline}, None)
        out["B_press"] = got
        out["B"] = pressed_through("zh", got, zword, zother, ZH)
        with Ledger(ledger_mod.path()) as ledger:
            out["B_look_3"] = swap.look(Steps(), ledger, "zh", anki=anki, files=5)
        out["B_card_after"] = card_of(zold_note)

        # --- C: out of both records (as a matured card is), A new card (Japanese)
        out["C_a_add_now_undo"] = swap.act_undo(settings, "ja", a_add_now)
        _backlog("ja", {})
        s = settings_manager.load_settings()
        s[swap.SETTING], s["swap_in_place_chosen"] = False, True     # the learner's pick (a bare false reads as the default)
        settings_manager.save_settings(s)
        out["C_in_place_on"] = swap.in_place_on()
        got = door_routes.card_route({"lang": "ja", "word": word, "line_id": line}, None)
        out["C_press"] = got
        out["C"] = pressed_through("ja", got, word, other, JA)
        out["C_card_after"] = card_of(old)
    finally:
        try:
            if ask("getActiveProfile") == "DevTest":
                with anki_connect.writer("CONNECT-KEYS drill teardown", wait=60):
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
