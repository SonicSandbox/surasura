"""SWAP-KEEP (Sonic 2026-12-17: "I think this needs a setting. Some people would prefer to suspend the old card with an
undo, but I think other people would prefer to edit the old card in place"; words PROVISIONAL): one card in reviews
per swap, a setting for the cards Surasura didn't make, and no second card for one word.

- **The setting** (`swap_not_ours`): ⏸ *Suspend it* (the default: a new card, the learner's own suspended once it is
  made, Undo brings it back) · ✎ *Edit it* (rewritten in place — only its sentence side — with its old values kept for
  good: the kept folder `keep-<note>-<time>/` the 30-day purge skips, and `snapshot.json`, every field and tag as read
  before the write) · *Ask* (SWAP-ASK, kept for now). A saved "new" reads as ⏸; "ask" stays ask. ✎ on another note
  type is ⏸, said on *Needs you*.
- **s2:** the journey's ⇄ on a word whose card the learner made finds that card (the known sync's read), so the
  setting holds there too; Connect's own card always wins.
- **s0:** a new card where the setting says the same card always says why (its card gone, no sentence field).
- **dup-a:** an *Add now* whose word was carded after the press (its queued episode's job made it) is done with that card
  on the card's own line, a ⇄ on that card on another — never a second card through a front Anki doesn't see as a
  twin (答えを出す / 答えを出せる).
- **dup-b:** a job resumed at mining never sends a word Connect carded since its pick.

What a wrong answer costs: two cards for one word in the learner's reviews, a card of their own rewritten with no way
back after 30 days, or a swap that silently waits on a question the setting no longer asks.
Real lines: the simple Swap's CASES (tests/Test Resources); 答えを出す as the tester's ledger holds it; 排队 from
tests/Test Resources/zh/chinese_text_1.txt.
"""
import json
import os
import time

import pytest

from app import anki_sync, path_utils, settings_manager
from app.connect import fit_check, runner, swap, tidy
from app.connect.ledger import SWAP
from app.qt import settings_catalog, settings_strings
from app.services import needs
from tests import cli_helpers as h
from tests.connect.fake_steps import FakeSteps
from tests.connect.test_full_swap import (MAPPING, Anki as FullAnki, _card, _job_made, _rendered, _to_job,  # noqa: F401
                                          _value, _flag)
from tests.connect.test_kantan_sl_swap import CASES, Steps, _lists, _row, ledger  # noqa: F401  (fixtures)

NOT_OURS = swap.not_ours                # the real reader
# dup-a / dup-b: the simple Swap's ja lines, and 排队 (zh): the card's line, the line pressed
DUP = {"ja": ("借りる", "すみません、この本を借りたいんですが。", "ペンを借りてもいいですか"),
       "zh": ("排队", "他担心周末人太多，排队要很久。", "夜市的小吃摊前总是有很多人排队。")}
ITEM = 1153


class Anki(FullAnki):
    """The full Swap's fake plus the shelf's suspend (a suspended card is queue -1; unsuspend: its type's queue)."""

    def suspend(self, ids):
        self.log.append(("suspend", tuple(ids)))
        for i in ids:
            self.cards_[int(i)]["queue"] = -1

    def unsuspend(self, ids):
        self.log.append(("unsuspend", tuple(ids)))
        for i in ids:
            self.cards_[int(i)]["queue"] = self.cards_[int(i)].get("type", 0)


def _setting(monkeypatch, value):
    """The learner's *Cards Surasura didn't make* (None: never picked — the shipped default)."""
    monkeypatch.setattr(swap, "not_ours", lambda settings=None: NOT_OURS(
        ({} if value is None else {swap.NOT_OURS: value}) if settings is None else settings))


def _theirs(lang, model="Lapis", queue=2):
    """A card the learner made themselves (no record of Connect's), green, in reviews (`queue` 2), in `model`."""
    anki = _card(Anki(), lang)
    anki.cards_[9000]["queue"] = queue
    anki.notes_[900]["modelName"] = model
    return anki


def _ours(anki, ledger, lang, note=800):
    """A card Connect made earlier, of another word: its note type is the one Connect's cards are made in."""
    anki.add(note, "surasura::connect::x-0", "別", 1)
    job = ledger.queue(lang, 2, "user", None, store_id="s1")
    ledger.end_batch(job, 1, "done", [{"word": "別", "reading": "", "outcome": "made", "note_id": note,
                                       "sentence": "別の文です。"}], deck=MAPPING.deck)
    ledger.set_state(job, "done")
    return anki


def _made(ledger, lang, anki, row, note=950):
    """The swap's job made `note` (a new card) and the look that finishes it (tags, takes the old card)."""
    import calendar
    word = CASES[lang][0]
    _job_made(ledger, row, note)
    done_at = calendar.timegm(time.strptime(ledger.job_by_id(row["job_id"])["updated_at"], "%Y-%m-%dT%H:%M:%SZ"))
    anki.add(note, "surasura::connect::" + ledger.tag_id(row["job_id"]), word, done_at - 60)    # (never studied)
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    return _row(ledger, row["id"])


# --------------------------------------------------------------------------- #
# s1: ⏸ the default, ✎; Ask retired
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_loop_swap_on_a_card_surasura_didnt_make_suspends_it_by_default_and_undo_brings_it_back(ledger, lang,
                                                                                               monkeypatch):
    # Why: the default never stops to ask (SWAP-ASK's question) and never leaves two cards in reviews: a new card,
    # the learner's own suspended once it is made — and Undo gives it back exactly as it was
    _setting(monkeypatch, None)
    anki = _theirs(lang)
    _entry, row = _to_job(ledger, lang, anki, monkeypatch)
    assert (row["state"], row["kind"], row["kind_why"], row["answer"]) == (
        swap.QUEUED, swap.NEW_CARD, swap.NOT_CONNECTS, None)
    assert anki.cards_[9000]["queue"] == 2                  # asked, not made: still in reviews
    row = _made(ledger, lang, anki, row)
    assert (row["state"], json.loads(row["took"])) == (swap.MADE, [9000])
    assert anki.cards_[9000]["queue"] == -1
    monkeypatch.setattr(tidy, "run", lambda *a, **k: {"id": 1})      # (the new card's removal: Tidy's, tested there)
    got = swap.undo(anki, ledger, lang, row["id"])
    assert got["undone"] and anki.cards_[9000]["queue"] == 2
    assert swap.SWAP_TAG not in anki.notes_[900]["tags"]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_swaps_undo_gives_back_only_what_it_took_never_a_card_the_learner_suspended_or_buried(ledger, lang,
                                                                                                 monkeypatch):
    # Why (the lead's ruling, 12-17): the swap's own Undo restores each card as it was before the swap. The flagged
    # card's Suspend + Green was the move itself (SWAP-GREEN c, a: its Undo puts it back to study); another card of the
    # note the learner suspended stays suspended, a buried one is never taken (a suspend would drop the bury for good),
    # and the card the swap itself suspended comes back to reviews
    _setting(monkeypatch, None)
    anki = _theirs(lang, queue=-1)                      # Suspend + Green: the loop's move
    note = anki.notes_[900]
    for cid, queue in ((9001, -3), (9002, 2), (9003, -1)):  # its other cards: buried, in reviews, suspended by hand
        anki.cards_[cid] = dict(anki.cards_[9000], cardId=cid, ord=cid - 9000, queue=queue, flags=0)
        note["cards"].append(cid)
    _entry, row = _to_job(ledger, lang, anki, monkeypatch)
    row = _made(ledger, lang, anki, row)
    assert (row["state"], json.loads(row["took"])) == (swap.MADE, [9002])
    assert [anki.cards_[c]["queue"] for c in (9000, 9001, 9002, 9003)] == [-1, -3, -1, -1]
    monkeypatch.setattr(tidy, "run", lambda *a, **k: {"id": 1})
    assert swap.undo(anki, ledger, lang, row["id"])["undone"]
    assert [anki.cards_[c]["queue"] for c in (9000, 9001, 9002, 9003)] == [2, -3, 2, -1]
    assert anki.cards_[9000]["flags"] == 0 and swap.SWAP_TAG not in note["tags"]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_edit_in_place_on_a_card_you_made_changes_only_sentence_audio_picture_and_keeps_a_backup_forever(
        ledger, lang, tmp_path, monkeypatch):
    # Why: ✎ keeps the learner's reviews, so it writes only the sentence side; their old values are kept for good
    # (a card Surasura didn't make has no record of Connect's to fall back on) — the purge past 30 days leaves them, so
    # Undo still works a month on
    _setting(monkeypatch, swap.SAME)
    monkeypatch.setattr(swap, "kept_folder", lambda: str(tmp_path / "swap-kept"))
    monkeypatch.setattr(path_utils.threading, "Thread", _Now)
    monkeypatch.setattr(swap, "PURGE_EVERY_S", 0)
    monkeypatch.setattr(swap, "_PURGED", {})
    anki = _ours(_theirs(lang), ledger, lang)
    before = {k: v["value"] for k, v in anki.notes_[900]["fields"].items()}
    tags_before = list(anki.notes_[900]["tags"])
    _entry, row = _to_job(ledger, lang, anki, monkeypatch)
    assert (row["kind"], row["kind_why"]) == (swap.IN_PLACE, None)
    kind, _note = swap.write_in_place(anki, ledger, row, _rendered(tmp_path, lang), MAPPING, swap.kept_folder())
    assert kind == swap.IN_PLACE
    after = {k: v["value"] for k, v in anki.notes_[900]["fields"].items()}
    changed = {k for k in after if after[k] != before[k]}
    assert changed == {"Sentence", "SentenceAudio", "Picture", "SentenceFurigana", "Hint", "MiscInfo"}
    assert after["Word"] == before["Word"] and after["Patterns"] == before["Patterns"]
    (keep,) = [d for d in os.listdir(tmp_path / "swap-kept") if d.startswith(swap.KEEP_PREFIX)]
    assert keep.startswith(f"{swap.KEEP_PREFIX}900-")
    with open(tmp_path / "swap-kept" / keep / swap.SNAPSHOT, encoding="utf-8") as f:
        snap = json.load(f)
    assert (snap["noteId"], snap["fields"], snap["tags"]) == (900, before, tags_before)     # as before the write
    _job_made(ledger, swap.in_place_row(ledger, row["job_id"]), 900)
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    kept = [os.path.join(r, f) for r, _d, files in os.walk(tmp_path / "swap-kept") for f in files]
    assert sorted(os.path.basename(k) for k in kept) == ["sl-old.mp3", "sl-old.webp", swap.SNAPSHOT]
    then = time.time() - 31 * 24 * 60 * 60
    for path in kept:
        os.utime(path, (then, then))
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    assert all(os.path.isfile(k) for k in kept), "a card Surasura didn't make: its backup is never purged"
    got = swap.undo(anki, ledger, lang, row["id"])
    assert got["undone"]
    assert {k: v["value"] for k, v in anki.notes_[900]["fields"].items()} == before


def test_the_purge_skips_kept_for_good_folders_and_still_purges_the_rest(tmp_path):
    # Why: the copies of Connect's own cards' swaps still go after 30 days; only `keep-` folders stay
    old = tmp_path / "rid-1" / "a.mp3"
    kept = tmp_path / "keep-900-20261217" / "rid-2" / "b.mp3"
    for p in (old, kept):
        p.parent.mkdir(parents=True)
        p.write_bytes(b"ID3")
        then = time.time() - 31 * 24 * 60 * 60
        os.utime(p, (then, then))
    path_utils.cleanup_trash(str(tmp_path), keep_prefix=swap.KEEP_PREFIX)
    assert not old.exists() and not old.parent.exists() and kept.is_file()
    path_utils.cleanup_trash(str(tmp_path))                 # (anyone else's call: every folder, as before)
    assert not kept.exists()


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_edit_in_place_on_another_note_type_suspends_it_and_says_so(ledger, lang, monkeypatch):
    # Why: Surasura can name only its own note type's fields — another type is ⏸, said once on *Needs you*
    _setting(monkeypatch, swap.SAME)
    anki = _ours(_theirs(lang, model="Basic"), ledger, lang)
    _entry, row = _to_job(ledger, lang, anki, monkeypatch)
    assert (row["kind"], row["kind_why"]) == (swap.NEW_CARD, swap.NOT_FITS)
    row = _made(ledger, lang, anki, row)
    assert row["state"] == swap.MADE and anki.cards_[9000]["queue"] == -1
    (entry,) = needs._swap_entries({"swaps": swap.status_of(ledger.conn, lang)}, frozenset())
    assert entry.say.startswith(needs.STRINGS["swapped_why_not_fits"])


def test_saved_ask_or_new_reads_as_suspend_and_same_stays():
    # Why: SWAP-ASK's *A new card* was already ⏸ (SWAP-GREEN c) and its *Ask* is retired (Sonic, 12-17): both read as
    # ⏸; the key is unchanged, so an export carries it and an import reads it
    assert settings_manager.DEFAULT_SETTINGS[swap.NOT_OURS] == swap.SUSPEND
    for saved, read in (("new", swap.SUSPEND), ("ask", swap.SUSPEND), ("same", swap.SAME), ("suspend", swap.SUSPEND),
                        (None, swap.SUSPEND)):
        h.write_settings(**({} if saved is None else {swap.NOT_OURS: saved}))
        loaded = settings_manager.load_settings()
        assert (loaded[swap.NOT_OURS], swap.not_ours(loaded)) == (read, read), saved
    assert NOT_OURS({swap.NOT_OURS: "yes"}) == NOT_OURS({swap.NOT_OURS: None}) == swap.SUSPEND


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("held", [swap.ASK, swap.ONLY_NEW])
def test_a_swap_waiting_on_the_old_question_is_decided_by_the_setting_at_its_next_look(ledger, lang, held,
                                                                                      monkeypatch):
    # Why: a swap SWAP-ASK held for *Needs you*'s answer (a ledger from before Ask was retired) is never stranded: the
    # next look decides it by the setting, its question gone — and no card asks about it any more
    _setting(monkeypatch, None)
    anki = _ours(_theirs(lang), ledger, lang)
    start = swap._start
    monkeypatch.setattr(swap, "_start", lambda *a, **k: None)          # (the look that held it, before the retire)
    _entry, row = _to_job(ledger, lang, anki, monkeypatch)
    swap._set(ledger, row["id"], state=swap.ASKED, answer=held)
    monkeypatch.setattr(swap, "_start", start)
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    row = _row(ledger, row["id"])
    assert (row["state"], row["kind"], row["kind_why"], row["answer"]) == (
        swap.QUEUED, swap.NEW_CARD, swap.NOT_CONNECTS, None)
    assert swap.status_of(ledger.conn, lang) == {"made": [], "waits": [], "pairs": []}


# --------------------------------------------------------------------------- #
# s2: the journey's ⇄ finds the learner's own card
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_journey_swap_on_a_card_you_made_follows_the_setting(ledger, lang, monkeypatch):
    # Why: P7 — the page's ⇄ on a word whose card the learner made had no old card, so a second card came beside
    # theirs, never suspended; now the sync's read finds it and the setting decides. Connect's own card wins.
    from tests.connect.test_j_swap_door import _connects_card, _library, _line, _press
    word, _old, other = CASES[lang]
    item = _library(lang)
    line_id, _text = _line(lang, item, other)
    monkeypatch.setattr(anki_sync, "note_words", lambda language: {901: word, 77: "別"})
    got = _press("swap/queue", lang, word, line_id)
    row = _row(ledger, got["id"])
    assert (row["by"], row["old_note"]) == (swap.BY_JOURNEY, 901)
    # the press on *Add now* finds it too: a ⇄ on that card (`swapped`), never a second card beside it
    ledger.conn.execute("DELETE FROM swaps")
    got = _press("card/make", lang, word, line_id)
    assert (_row(ledger, got["id"])["old_note"], got.get("swapped")) == (901, True)
    ledger.conn.execute("DELETE FROM swaps")
    _connects_card(ledger, lang, item)                              # Connect's card 900 (an older note than 901)
    got = _press("swap/queue", lang, word, line_id)
    assert _row(ledger, got["id"])["old_note"] == 900


def test_a_note_connect_made_is_never_read_as_the_learners_own(ledger):
    # Why: a card Connect made is Connect's rule's (`deleted._newer_cards`: one it saw deleted is none) — never found
    # again as "the learner's own"; a kana spelling of the word is still the word (Japanese)
    from app.connect import deleted
    word, old, _other = CASES["ja"]
    job = ledger.queue("ja", 3, "user", None, store_id="s1")
    ledger.end_batch(job, 1, "done", [{"word": word, "reading": "", "outcome": "made", "note_id": 905,
                                       "sentence": old}], deck=MAPPING.deck)
    assert swap.old_card_of(ledger.conn, "ja", word, {905: word}) == 905
    deleted.ensure(ledger)
    ledger.conn.execute("INSERT INTO deleted (language, note_id, word, gone_at) VALUES ('ja', 905, ?, 'x')", (word,))
    assert swap.old_card_of(ledger.conn, "ja", word, {905: word}) is None
    assert swap.old_card_of(ledger.conn, "ja", "とげ", {906: "トゲ"}) == 906
    assert swap.old_card_of(ledger.conn, "zh", "我们", {907: "我们", 908: "你们"}) == 907


# --------------------------------------------------------------------------- #
# s0: a new card instead of the same always says why
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("skip, why, words", [
    ("its note type has no Sentence field", swap.NO_SENTENCE_FIELD, "swapped_why_no_field"),
    ("not in Anki", swap.CARD_GONE, "swapped_why_gone")])
def test_a_new_card_instead_of_the_same_always_says_why(ledger, lang, tmp_path, monkeypatch, skip, why, words):
    # Why: 夜明け's swap made a new card with no reason on *Needs you* — every new card where the setting says the
    # same card names its cause
    from app.connect import sentence_audio
    from tests.connect.test_full_swap import _made_by_connect
    anki = _card(Anki(), lang)
    _made_by_connect(ledger, lang)
    _entry, row = _to_job(ledger, lang, anki, monkeypatch)
    assert row["kind"] == swap.IN_PLACE
    monkeypatch.setattr(sentence_audio, "replace", lambda *a, **k: {"id": None, "filled": [], "skipped": {900: skip}})
    kind, said = swap.write_in_place(anki, ledger, row, _rendered(tmp_path, lang), MAPPING, str(tmp_path / "kept"))
    assert (kind, said) == (swap.NEW_CARD, why)
    swap.fall_back(ledger, row, said)
    made = {"id": row["id"], "word": CASES[lang][0], "kind": swap.NEW_CARD, "by": swap.BY_SWAP, "at": "x",
            "kind_why": _row(ledger, row["id"])["kind_why"]}      # (as `status_of` reads it once made)
    (entry,) = needs._swap_entries({"swaps": {"made": [made], "waits": []}}, frozenset())
    assert entry.say.startswith(needs.STRINGS[words])


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_kind_says_why_when_the_old_card_is_gone_or_has_no_sentence_field(ledger, lang, monkeypatch):
    from tests.connect.test_full_swap import _made_by_connect
    anki = _card(Anki(), lang)
    _made_by_connect(ledger, lang)
    for name in ("Sentence", "IsSentenceCard", "ExampleSentences"):         # (a note type with no field named like a sentence)
        del anki.notes_[900]["fields"][name]
    _entry, row = _to_job(ledger, lang, anki, monkeypatch)
    assert (row["kind"], row["kind_why"]) == (swap.NEW_CARD, swap.NO_SENTENCE_FIELD)


# --------------------------------------------------------------------------- #
# dup-a: an *Add now* carded after its press is never a second card
# --------------------------------------------------------------------------- #
def _add_now_then_carded(ledger, lang, monkeypatch, pressed):
    """The tester's row 83: *Add now* on 答えを出す (no card yet; its episode's job queued), then that job makes note
    625 from the card's line. -> (the ask's id, Anki)."""
    word, card_line, _other = DUP[lang]
    _lists(lang)
    monkeypatch.setattr(anki_sync, "note_words", lambda language: {})
    got = swap.make_card(lang, word, line_id=f"{ITEM}:12000", by=swap.BY_ADD_NOW, ledger=ledger, wake=False,
                         state_of=lambda w, r: None)
    job = ledger.queue(lang, ITEM, "user", None, store_id="s1")
    ledger.end_batch(job, 1, "done", [{"word": word, "reading": "", "outcome": "made", "note_id": 625,
                                       "sentence": card_line}], deck=MAPPING.deck)
    ledger.set_state(job, "done")
    anki = Anki()
    anki.add(625, "surasura::connect::x-1", word, 1, cards=[{"reps": 0, "type": 0, "queue": 0}])
    anki.notes_[625]["fields"]["Sentence"] = {"value": card_line, "order": 2}
    monkeypatch.setattr(swap, "_resolve_line_id", lambda *a, **k: (ITEM, pressed))
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: pytest.fail("the learner pressed a line"))
    return got["id"], anki


def _swap_jobs(ledger):
    return ledger.conn.execute("SELECT COUNT(*) FROM jobs WHERE kind = ?", (SWAP,)).fetchone()[0]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_add_now_whose_word_was_carded_by_its_queued_job_is_done_with_that_card(ledger, lang, monkeypatch):
    # Why: his 答えを出す — the line he pressed was the one his episode's job made the card from: the ask is done, no
    # cut, no refused duplicate, no 答えを出せる; nothing on *Needs you* to undo (its Undo would delete that card)
    word, card_line, _other = DUP[lang]
    swap_id, anki = _add_now_then_carded(ledger, lang, monkeypatch, card_line)
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    row = _row(ledger, swap_id)
    assert (row["state"], row["new_note"], row["kind_why"], row["item_id"]) == (swap.MADE, 625, swap.CARDED, ITEM)
    assert _swap_jobs(ledger) == 0 and not [e for e in anki.log if e[0] in ("suspend", "add_tags", "add_note")]
    assert swap.status_of(ledger.conn, lang)["made"] == []
    with pytest.raises(tidy.Refused) as e:
        swap.undo(anki, ledger, lang, swap_id)
    assert e.value.say == swap.NOT_SWAPPED and anki.deleted == []
    assert [a["state"] for a in swap.journey_asks(lang)] == [swap.MADE]     # the page marks that line its card's


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_add_now_carded_on_another_line_rewrites_that_card_in_place(ledger, lang, monkeypatch):
    # Why: another line → the press is a ⇄ on the card Connect made meanwhile (the setting: in place), never a second
    # note whose front passes Anki's duplicate check
    monkeypatch.setattr(swap, "in_place_on", lambda settings=None: True)
    word, _card_line, other = DUP[lang]
    swap_id, anki = _add_now_then_carded(ledger, lang, monkeypatch, other)
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    row = _row(ledger, swap_id)
    assert (row["state"], row["old_note"], row["by"], row["kind"]) == (swap.QUEUED, 625, swap.BY_JOURNEY,
                                                                        swap.IN_PLACE)
    assert json.loads(row["avoid"]) == [DUP[lang][1]] and row["line"] == other


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_add_now_with_no_card_yet_is_made_as_before(ledger, lang, monkeypatch):
    # Why: P1 — no card anywhere: the ask is the *Add now* it was (no old card, a new card from the line pressed)
    word, _card_line, other = DUP[lang]
    _lists(lang)
    monkeypatch.setattr(anki_sync, "note_words", lambda language: {})
    got = swap.make_card(lang, word, line_id=f"{ITEM}:12000", by=swap.BY_ADD_NOW, ledger=ledger, wake=False,
                         state_of=lambda w, r: None)
    monkeypatch.setattr(swap, "_resolve_line_id", lambda *a, **k: (ITEM, other))
    swap.look(Steps(), ledger, lang, anki=Anki(), files=5)
    row = _row(ledger, got["id"])
    assert (row["state"], row["by"], row["old_note"], row["kind"]) == (swap.QUEUED, swap.BY_ADD_NOW, None,
                                                                        swap.NEW_CARD)


# --------------------------------------------------------------------------- #
# dup-b: a job resumed at mining never sends a word carded since its pick
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_job_resumed_at_mining_never_sends_a_word_carded_since_its_pick(ledger, lang, tmp_path, monkeypatch):
    # Why: P4 — the job picked 答えを出す, waited at the cap; a swap carded it meanwhile; resumed, it sent the word
    # again and a different front made a second card. Now it is settled as the pick's `has-card`, never sent — but a
    # word in doubt (its own card, maybe) is still read back, never settled here.
    word, _card_line, other = DUP[lang]
    os.makedirs(tmp_path / "loop")
    steps = FakeSteps(str(tmp_path / "loop"))
    job_id = ledger.queue(lang, ITEM, "user", None, store_id="s1")
    job = ledger.job_by_id(job_id)
    words = [{"word": word, "reading": "", "line_start": 1.0, "line_end": 2.0, "line_text": other},
             {"word": "本", "reading": "", "line_start": 3.0, "line_end": 4.0, "line_text": DUP[lang][1]}]
    picked = {"video": "ep.mkv", "subtitle": "ep.ass", "profile": "p1", "words": words,
              "pairing": fit_check.version(steps.pairing(lang, job))}
    ledger.set_state(job_id, "mining", picked=picked)
    steps.made_words = lambda language, j: {word, "本"}
    with ledger.transaction():          # 本 was sent once and is in doubt: never settled by dup-b
        ledger.record_outcomes(job_id, 1, [dict(words[1], outcome="uncertain")])
    runner._mine(steps, ledger, lang, ledger.job_by_id(job_id))
    sent = [w for e in steps.log if e[0] == "mine" for w in e[3]]
    assert word not in sent and "本" in sent
    assert runner._outcome(ledger, job_id, words[0]) == "has-card"
    from app.connect import ledger as ledger_mod
    assert ledger_mod.left_of(lang, [ITEM]) == {ITEM: []}               # a word with its card is no "not made" word


def test_a_swaps_own_job_is_never_settled_by_its_word_having_a_card(ledger, tmp_path):
    # Why: a swap's word has its old card by design: dup-b must never stop the swap that replaces it
    os.makedirs(tmp_path / "loop")
    steps = FakeSteps(str(tmp_path / "loop"))
    steps.made_words = lambda language, j: pytest.fail("a swap's job never asks")
    job = {"id": 1, "kind": SWAP}
    todo = [{"word": "借りる", "reading": ""}]
    assert runner._carded_since_pick(steps, ledger, "ja", job, todo) == todo


# --------------------------------------------------------------------------- #
# s4: earlier swaps' pairs, put away once on the learner's press
# --------------------------------------------------------------------------- #
def _pair(ledger, lang, anki, monkeypatch, queue=2):
    """A loop swap made before the old card was taken (LOOP_TAKES_OLD came in 3.0.23): its new card beside the old one,
    the old card tagged, still in reviews (`queue`), never taken (`took` NULL)."""
    _setting(monkeypatch, None)
    _entry, row = _to_job(ledger, lang, anki, monkeypatch)
    row = _made(ledger, lang, anki, row)
    swap._set(ledger, row["id"], took=None)
    anki.cards_[9000]["queue"] = queue
    return _row(ledger, row["id"])


def _reads(anki, monkeypatch):
    """Counts the look's Anki reads (notesInfo, cardsInfo)."""
    got = []
    for name in ("notes", "cards"):
        real = getattr(anki, name)
        monkeypatch.setattr(anki, name, lambda ids, real=real, name=name: (got.append(name), real(ids))[1])
    return got


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_earlier_pairs_are_put_away_once_on_the_press_with_undo_and_never_asked_again(ledger, lang, tmp_path,
                                                                                     monkeypatch):
    # Why (Sonic 12-17): swaps from before the old card was taken left two cards of one word in reviews. The look only
    # finds them (never acts by itself); ONE *Needs you* line asks; the press suspends each older card — kept first,
    # recorded in `took` — and *Undo all* gives back exactly those; answered once, never asked again
    word = CASES[lang][0]
    anki = _theirs(lang)
    row = _pair(ledger, lang, anki, monkeypatch)
    mark = len(anki.log)
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    assert anki.cards_[9000]["queue"] == 2 and not any(op[0] == "suspend" for op in anki.log[mark:])
    pairs = swap.status_of(ledger.conn, lang)["pairs"]
    assert pairs == [{"id": row["id"], "word": word}]
    [entry] = [e for e in needs._swap_entries({"swaps": {"pairs": pairs}}, set()) if e.kind == needs.SWAP_MEND]
    assert entry.title == f"「{word}」 has two cards: suspend the older one?" and entry.data["ids"] == [row["id"]]
    assert entry.actions == ("swap_mend", "swap_mend_drop") and needs.SWAP_MEND in needs.NO_LATER
    reads = _reads(anki, monkeypatch)
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    assert reads == []                                                  # nothing new: no Anki read at each look
    assert swap.mend(anki, ledger, lang, [row["id"]], str(tmp_path)) == {"words": 1, "cards": 1}
    assert anki.cards_[9000]["queue"] == -1 and json.loads(_row(ledger, row["id"])["took"]) == [9000]
    assert anki.cards_[9500]["queue"] != -1                             # (its new card stays in reviews)
    [kept] = [os.path.join(tmp_path, d) for d in os.listdir(tmp_path) if d.startswith(f"keep-mend-{lang}-")]
    with open(os.path.join(kept, swap.SNAPSHOT), encoding="utf-8") as f:
        snap = json.load(f)
    assert [s_["id"] for s_ in snap["swaps"]] == [row["id"]] and snap["notes"] == [{"noteId": 900, "cards": [9000]}]
    assert swap.status_of(ledger.conn, lang)["pairs"] == []
    with pytest.raises(tidy.Refused):
        swap.mend(anki, ledger, lang, [row["id"]], str(tmp_path))      # pressed twice: nothing more
    del reads[:]                                                        # (the press's own reads)
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    assert reads == [] and swap.status_of(ledger.conn, lang)["pairs"] == []
    assert swap.mend_undo(anki, ledger, lang) == 1
    assert anki.cards_[9000]["queue"] == 2 and _row(ledger, row["id"])["took"] is None
    with pytest.raises(tidy.Refused):
        swap.mend_undo(anki, ledger, lang)
    del reads[:]
    swap.look(Steps(), ledger, lang, anki=anki, files=5)                # never asked again, though a pair once more
    assert reads == [] and swap.status_of(ledger.conn, lang)["pairs"] == []


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_mend_never_takes_a_card_the_learner_suspended_and_never_a_lone_card(ledger, lang, tmp_path, monkeypatch):
    # Why: a card the learner suspended stays theirs (Undo all must not bring it back), and an old card whose new card
    # was deleted is the word's only card: never a pair
    anki = _theirs(lang)
    row = _pair(ledger, lang, anki, monkeypatch, queue=-1)              # suspended by the learner
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    assert swap.status_of(ledger.conn, lang)["pairs"] == []
    anki.cards_[9000]["queue"] = 2                                      # back in reviews: found at the next change
    swap._set_meta(ledger, swap.MEND_FOUND + lang, None)
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    assert [p["id"] for p in swap.status_of(ledger.conn, lang)["pairs"]] == [row["id"]]
    anki.cards_[9000]["queue"] = -1                                     # suspended again before the press
    assert swap.mend(anki, ledger, lang, [row["id"]], str(tmp_path)) == {"words": 0, "cards": 0}
    assert swap.mend_undo(anki, ledger, lang) == 0 and anki.cards_[9000]["queue"] == -1
    # a fresh ledger: the new card deleted — no pair at the look, nothing taken at a press
    ledger.conn.execute("DELETE FROM meta WHERE key LIKE 'swap_mend%'")
    anki.cards_[9000]["queue"] = 2
    swap._set(ledger, row["id"], took=None)
    del anki.notes_[950]
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    assert swap.status_of(ledger.conn, lang)["pairs"] == []
    assert swap.mend(anki, ledger, lang, [row["id"]], str(tmp_path)) == {"words": 0, "cards": 0}
    assert anki.cards_[9000]["queue"] == 2
    # (review, user-data lens) the new card suspended by the learner: the old one is the word's only card in reviews
    ledger.conn.execute("DELETE FROM meta WHERE key LIKE 'swap_mend%'")
    anki.add(950, "surasura::connect::x", CASES[lang][0], 1, cards=[{"reps": 0, "type": 0, "queue": -1}])
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    assert swap.status_of(ledger.conn, lang)["pairs"] == []
    swap._set_meta(ledger, swap.MEND_FOUND + lang, {"rows": [row["id"]], "ids": [row["id"]]})   # (found before)
    assert swap.mend(anki, ledger, lang, [row["id"]], str(tmp_path)) == {"words": 0, "cards": 0}
    assert anki.cards_[9000]["queue"] == 2


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_mends_undo_all_never_gives_back_a_card_another_made_swap_still_holds(ledger, lang, tmp_path,
                                                                                  monkeypatch):
    # Why: one old card can be held out by two swaps (the mend's and a journey ⇄ made since); *Undo all* undoes the
    # mend only — the other swap's card stays out until that swap's own Undo, or the word has two cards again
    anki = _theirs(lang)
    row = _pair(ledger, lang, anki, monkeypatch)
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    assert swap.mend(anki, ledger, lang, [row["id"]], str(tmp_path)) == {"words": 1, "cards": 1}
    with ledger.transaction():
        ledger.conn.execute("INSERT INTO swaps (language, word, reading, old_note, by, state, new_note, tagged, took, "
                            "at, updated_at) SELECT language, word, reading, old_note, ?, state, 951, 1, ?, at, "
                            "updated_at FROM swaps WHERE id = ?", (swap.BY_JOURNEY, json.dumps([9000]), row["id"]))
    assert swap.mend_undo(anki, ledger, lang) == 0
    assert anki.cards_[9000]["queue"] == -1 and _row(ledger, row["id"])["took"] is None


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_mends_cross_is_never_asked_again_and_its_undo_asks_again(ledger, lang, tmp_path, monkeypatch):
    anki = _theirs(lang)
    row = _pair(ledger, lang, anki, monkeypatch)
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    assert swap.mend_answer(ledger, lang, swap.MEND_NO) is True
    assert swap.mend_answer(ledger, lang, swap.MEND_NO) is False       # (twice: nothing more)
    assert swap.status_of(ledger.conn, lang)["pairs"] == [] and anki.cards_[9000]["queue"] == 2
    with pytest.raises(tidy.Refused):
        swap.mend(anki, ledger, lang, [row["id"]], str(tmp_path))
    assert swap.mend_answer(ledger, lang, None) is True                 # its Undo: asked again
    assert [p["id"] for p in swap.status_of(ledger.conn, lang)["pairs"]] == [row["id"]]
    other = "zh" if lang == "ja" else "ja"
    assert swap.mend_answer(ledger, other, swap.MEND_NO) is True        # one language's answer is its own
    assert [p["id"] for p in swap.status_of(ledger.conn, lang)["pairs"]] == [row["id"]]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_mend_whose_suspend_anki_refused_stays_on_the_line_and_the_next_press_finishes_it(ledger, lang, tmp_path,
                                                                                           monkeypatch):
    # Why (review, failures lens): `took` is written before Anki's suspend; a suspend that fails must never strand the
    # pair — the line stays, and the next press suspends it and records the answer
    anki = _theirs(lang)
    row = _pair(ledger, lang, anki, monkeypatch)
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    real = anki.suspend

    def refused(ids):
        raise RuntimeError("Anki didn't take suspend")
    monkeypatch.setattr(anki, "suspend", refused)
    with pytest.raises(RuntimeError):
        swap.mend(anki, ledger, lang, [row["id"]], str(tmp_path))
    assert anki.cards_[9000]["queue"] == 2
    assert [p["id"] for p in swap.status_of(ledger.conn, lang)["pairs"]] == [row["id"]]
    assert swap.mend_answer(ledger, lang, swap.MEND_NO) is False       # (mid-press: not a ✕'s to take)
    monkeypatch.setattr(anki, "suspend", real)
    assert swap.mend(anki, ledger, lang, [row["id"]], str(tmp_path)) == {"words": 1, "cards": 1}
    assert anki.cards_[9000]["queue"] == -1 and swap.status_of(ledger.conn, lang)["pairs"] == []
    assert swap.mend_undo(anki, ledger, lang) == 1 and anki.cards_[9000]["queue"] == 2


@pytest.mark.parametrize("kind, why, by", [(swap.IN_PLACE, None, swap.BY_SWAP),
                                           (swap.NEW_CARD, swap.WORD_EDITED, swap.BY_SWAP),
                                           (swap.NEW_CARD, None, swap.BY_BAD_CARD)])
def test_only_a_new_card_swap_from_the_flag_or_the_journey_is_a_pair(ledger, monkeypatch, kind, why, by):
    # Why: ✎ is one card; a card edited to another word is two words; a *Bad card*'s old card was deleted
    anki = _theirs("ja")
    row = _pair(ledger, "ja", anki, monkeypatch)
    swap._set(ledger, row["id"], kind=kind, kind_why=why, by=by)
    swap.look(Steps(), ledger, "ja", anki=anki, files=5)
    assert swap.status_of(ledger.conn, "ja")["pairs"] == []


# --------------------------------------------------------------------------- #
# The Settings row
# --------------------------------------------------------------------------- #
def test_the_rows_choices_are_swaps_own_in_order_with_suspend_first_and_their_words():
    # Why: dropping Ask is one tuple — the row and Swap's reader move together; every choice has its words and tile
    (row,) = [r for r in settings_catalog.ROWS if r.id == swap.NOT_OURS]
    assert row.options == swap.NOT_OURS_CHOICES == (swap.SUSPEND, swap.SAME)       # Ask retired (Sonic, 12-17)
    assert (row.section, row.sub, row.adv) == ("flags", True, True)
    for key in ("OPTIONS", "OPTION_TIPS"):
        table = getattr(settings_strings, key)
        if True:
            assert set(table[swap.NOT_OURS]) == set(swap.NOT_OURS_CHOICES)
    label, help_, tip, _words = settings_strings.ROWS[swap.NOT_OURS]
    assert len(tip.split()) <= 12 and "⏸" in help_ and "✎" in help_


class _Now:
    """`path_utils.cleanup_trash_async`'s thread, run at once."""

    def __init__(self, target, daemon=None):
        self.target = target

    def start(self):
        self.target()
