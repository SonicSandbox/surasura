"""TAGS-118's proof on DevTest: the one-time rename of a card's older Surasura tags, on real Anki (never run by the
suites; by hand, under `with-lock.sh anki`, Anki open — the drill loads DevTest and puts the profile back at the end).

    python tests/connect/live_tag_names_drill.py --profile DevTest

- Four Lapis notes tagged as cards made before TAGS-118 (each with the drill's tag): A `Surasura::from::<show>` +
  Junban's `Surasura::for::<show>`, recorded made by a job of the real ja test library (its first-met from the store);
  B `surasura::learned::<show>::s01e03` + `from` (no ledger row); C a Chinese show's `from`; D the learner's own tag
  and an old `for` in other letter case.
- (a) **Anki's own search** for the old prefixes (`tag_names.QUERY`, as the rename sends it) finds all four — the one
  thing the suites' fake can't prove (Anki's tag search, its `::` and its case folding).
- (b) **The rename** (`tag_names.run`, its search narrowed to the drill's tag so DevTest's other notes are never
  touched), **killed after its first write**: the record says `writing`, no card has lost a name; then run again:
  finished, `done`, every note's tags as planned.
- (c) **An in-place swap's sentence tag** (`sentence_audio.replace(drop=…)` as `swap.write_in_place` calls it): A's
  sentence tag rewritten with the write, its Undo puts the old one back.
- (d) **The rename's Undo through its door** (`tag_names.act`: the plan, then `--confirm`): every old tag back, the new
  ones off, the learner's own tag kept.

`getActiveProfile == "DevTest"` before anything and before teardown. Teardown: the drill's notes deleted (holding
`anki-writer`), counted back to 0. The ledger and the library are in a temp root (`SURASURA_TEST_ROOT`): Sonic's are
never opened. Prints counts only.
"""
import argparse
import json
import os
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BOCCHI = "ぼっち・ざ・ろっく！"
ZHEN = "甄嬛传"


def say(*parts):
    print(*parts, file=sys.stderr, flush=True)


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
    root = tempfile.mkdtemp(prefix="tags118-drill-")
    os.environ["SURASURA_TEST_ROOT"] = root
    os.environ.pop("SURASURA_NO_ANKI_SYNC", None)
    sys.path.insert(0, REPO)
    from app import anki_connect
    from app.connect import library, runfile, sentence_audio, swap, tag_names
    from app.connect import ledger as ledger_mod
    from app.connect.ledger import Ledger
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
        with anki_connect.writer("TAGS-118 tag names drill", wait=60):
            return ask(action, **params)

    def tags_of(nids):
        return {int(n["noteId"]): sorted(n["tags"]) for n in ask("notesInfo", notes=list(nids))}

    def fold(tags):
        return sorted(t.casefold() for t in tags)

    found = ask("getActiveProfile")
    if ask("guiReviewActive"):
        sys.exit("REFUSED: someone is reviewing in Anki")
    if found != "DevTest":
        say("loading DevTest (found", found, ")")
        write("loadProfile", name="DevTest")
        on("DevTest")
    run = time.strftime("%Y%m%d%H%M%S")
    drill_tag = f"surasura::test-tags118-{run}"
    out = {"profile_found": found, "checks": {}}
    checks = out["checks"]
    try:
        if ask("getActiveProfile") != "DevTest":
            sys.exit("REFUSED: Anki isn't on DevTest")
        if "Lapis" not in ask("modelNames"):
            sys.exit("STOP: DevTest has no Lapis note type")
        have = ask("modelFieldNames", modelName="Lapis")
        c.library("ja")
        if not os.path.abspath(ledger_mod.path()).startswith(os.path.abspath(root)):
            sys.exit("REFUSED: the ledger isn't in the drill's temp root")
        bocchi, zhen = runfile.show_slug(BOCCHI), runfile.show_slug(ZHEN)
        seeds = {"A": ("約束", [f"Surasura::from::{bocchi}", f"Surasura::for::{bocchi}"]),
                 "B": ("気配", [f"surasura::learned::{bocchi}::s01e03", f"Surasura::from::{bocchi}"]),
                 "C": ("后宫", [f"Surasura::from::{zhen}"]),
                 "D": ("溜め息", ["自分のタグ", f"SURASURA::For::{bocchi}"])}
        nids = {}
        for key, (word, old) in seeds.items():
            values = {f: "" for f in have}
            values.update({"Expression": word, "Sentence": f"<b>{word}</b>のことを考えた。", "Hint": "drill"})
            nids[key] = write("addNote", note={"deckName": "DevTest", "modelName": "Lapis", "fields": values,
                                               "options": {"allowDuplicate": True}, "tags": old + [drill_tag]})
        before = tags_of(nids.values())
        # (a) Anki's own search, the rename's query as sent
        hits = set(ask("findNotes", query=tag_names.QUERY))
        checks["a_search_finds_all_four"] = all(n in hits for n in nids.values())
        out["search_hits_on_devtest"] = len(hits)
        ledger = Ledger(ledger_mod.path())
        try:
            with c.store("ja") as s:
                item = s.ids("now")[0]
                place = library.source(s, item)
            job = ledger.queue("ja", item, "user", None, store_id="drill")
            ledger.end_batch(job, 1, "done", [{"word": "約束", "reading": "", "outcome": "made",
                                               "note_id": nids["A"]}])

            class Narrowed(tag_names.AnkiTags):         # DevTest's other notes are never touched by the drill
                def find(self, query):
                    return anki_connect.find_notes(self.url, f"tag:{drill_tag} ({query})")

            class Killed(Narrowed):
                writes = 0

                def tag(self, ids, tag, on=True):
                    if self.writes >= 1:
                        raise ConnectionError("the drill's kill")
                    self.writes += 1
                    return super().tag(ids, tag, on=on)

            stores = lambda lang: library.open_store(lang) if lang == "ja" else None   # noqa: E731
            # (b) the rename, killed after its first write, then run again
            try:
                tag_names.run(Killed(a.url), ledger, stores)
                checks["b_kill_raised"] = False
            except ConnectionError:
                checks["b_kill_raised"] = True
            rec = tag_names.record(ledger)
            mid = tags_of(nids.values())
            checks["b_after_kill_writing"] = rec["state"] == tag_names.WRITING
            checks["b_after_kill_no_name_lost"] = all(set(fold(before[n])) <= set(fold(mid[n])) for n in mid)
            got = tag_names.run(Narrowed(a.url), ledger, stores)
            after = tags_of(nids.values())
            out["rename"] = got
            first_a = runfile.source_tag(runfile.FIRST_MET_PREFIX, *place)
            want = {
                nids["A"]: [drill_tag, first_a, first_a.replace("::first-met::", "::sentence::"),
                            f"Surasura::up-next::{bocchi}"],
                nids["B"]: [drill_tag, f"Surasura::first-met::{bocchi}::s01e03"],
                nids["C"]: [drill_tag, f"Surasura::first-met::{zhen}", f"Surasura::sentence::{zhen}"],
                nids["D"]: [drill_tag, "自分のタグ", f"Surasura::up-next::{bocchi}"]}
            checks["b_done"] = tag_names.done(ledger)
            checks["b_tags_as_planned"] = all(fold(after[n]) == fold(w) for n, w in want.items())
            checks["b_no_old_left"] = not ask("findNotes", query=f"tag:{drill_tag} ({tag_names.QUERY})")
            out["b_mismatch"] = {k: after[n] for k, n in nids.items() if fold(after[n]) != fold(want[n])}
            # (c) an in-place swap's sentence tag on A, as swap.write_in_place writes it, and its Undo
            writer = sentence_audio.AnkiConnectNotes(a.url)
            new_sentence = runfile.source_tag(runfile.SENTENCE_PREFIX, BOCCHI, (1, 7))
            wrote = sentence_audio.replace(writer, ledger, nids["A"], {"Hint": "drill swap"}, {"Hint": "drill"},
                                           tag=swap.SWAP_TAG, by=swap.BY_SWAP, extra=(new_sentence,),
                                           drop=(runfile.SENTENCE_PREFIX,))
            swapped = tags_of([nids["A"]])[nids["A"]]
            sentences = [t for t in swapped if t.casefold().startswith(runfile.SENTENCE_PREFIX.casefold())]
            checks["c_sentence_rewritten"] = bool(wrote.get("id")) and fold(sentences) == fold([new_sentence])
            sentence_audio.undo(writer, ledger, wrote["id"])
            checks["c_undo_puts_it_back"] = fold(tags_of([nids["A"]])[nids["A"]]) == fold(after[nids["A"]])
        finally:
            ledger.close()
        # (d) the rename's Undo through its door: the plan, then --confirm
        settings = {"connect_enabled": True, "anki_connect_url": a.url}
        plan = tag_names.act(settings, confirm=False)
        checks["d_plan_counts_four"] = plan["cards"] == 4 and plan["state"] == tag_names.DONE
        now = tags_of(nids.values())
        checks["d_plan_wrote_nothing"] = all(fold(now[n]) == fold(after[n]) for n in now)
        done = tag_names.act(settings, confirm=True, sync=lambda loaded: None)
        back = tags_of(nids.values())
        checks["d_undone"] = done["undone"] is True
        checks["d_every_old_tag_back"] = all(fold(back[n]) == fold(before[n]) for n in back)
        out["d_mismatch"] = {k: back[n] for k, n in nids.items() if fold(back[n]) != fold(before[n])}
        again = tag_names.act(settings, confirm=True, sync=lambda loaded: None)
        checks["d_twice_nothing_more"] = again["undone"] is False
    finally:
        try:
            if ask("getActiveProfile") == "DevTest":
                with anki_connect.writer("TAGS-118 tag names drill teardown", wait=60):
                    left = ask("findNotes", query="tag:surasura::test-tags118-*")  # this run's and any earlier one's
                    if left:
                        ask("deleteNotes", notes=left)
                out["teardown_left"] = len(ask("findNotes", query="tag:surasura::test-tags118-*"))
        finally:
            if a.back_to and a.back_to != "DevTest":
                write("loadProfile", name=a.back_to)
                on(a.back_to)
                out["profile_back"] = ask("getActiveProfile")
            out["pass"] = bool(checks) and all(checks.values())
            print(json.dumps(out, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
