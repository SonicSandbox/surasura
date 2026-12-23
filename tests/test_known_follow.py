"""KNOWN-COUNT package 3: known rows follow their card (Sonic, 2026-12-20 — how he marks cards in Anki).

Why: a studied card's word and every word of its sentence count known (the i+1 premise: a sentence row marks all its
words known, names too). But the sync was append-only: a card he later suspended (a bad sentence, not i+1), flagged
green (Swap: the word wanted, another sentence) or edited kept marking its words known for ever. Now:

| his mark                         | the card's rows                                                          |
| -------------------------------- | ------------------------------------------------------------------------ |
| plain suspend, no flag           | word + sentence withdrawn, even rows synced before he suspended it       |
| green flag (studied)             | withdrawn (its old sentence); the swapped-in sentence counts once studied |
| suspend + green                  | withdrawn (green wins)                                                   |
| studied, no mark                 | known: the word and every word of the sentence                           |
| an edited card                   | the row it no longer holds (its old sentence) withdrawn                  |

A withdrawn row is kept in the file, marked (why, when), skipped by every reader, put back when the card counts again
(un-suspend, un-flag); never withdrawn while another counted card holds it. The first pass backs the file up first
and has one Undo. Real words of tests/Test Resources/ja/context_test.txt and real lines of
tests/Test Resources/<lang>/sentence_words.txt; the files in the test root (conftest's `_isolate_user_data_root`).
"""
import json
import os
import re
from unittest import mock

import pytest

from app import analyzer, anki_sync
from app.path_utils import get_user_files_path
from tests.test_anki_sync import URL, FakeCollection

JA_WORD, JA_SENTENCE = "友達", "私は昨日駅で友達に会いました。"
JA_WORD_2, JA_SENTENCE_2 = "本", "彼は本を読んでいる。"
JA_NAME_SENTENCE = "ケンはロンドンに住んでいる。"
ZH_WORD, ZH_SENTENCE = "书", "我昨天在商店买了一本书。"
FIELDS = ["Expression", "Sentence"]


class MarkedCollection(FakeCollection):
    """The fake AnkiConnect, with what his marks need: a card's flag (0 none, 3 green …), its tags, and the searches
    `is:suspended` / `flag:n` / `-flag:n` / `tag:x` / `-tag:x` as Anki reads them."""

    def card(self, word, sentence, flag=0, tags=(), **kw):
        note_id = self.add(word, fields=[("Expression", word), ("Sentence", sentence)], **kw)
        self.note(note_id).update(flag=flag, tags=[t.lower() for t in tags])
        return note_id

    def _find(self, query):
        asked = re.fullmatch(r"nid:([\d,]+)", query)
        if asked:                                          # Anki's note-id search: the notes it still has
            ids = {int(n) for n in asked.group(1).split(",")}
            return [n["noteId"] for n in self.notes if n["noteId"] in ids]
        out = []
        for note_id in super()._find(query):
            n = self.note(note_id)
            flag, tags = n.get("flag", 0), n.get("tags", [])
            if re.search(r"(?<![-\w])is:suspended", query) and not n["suspended"]:
                continue
            wanted = [int(f) for f in re.findall(r"(?<![-\w])flag:(\d)", query)]
            if wanted and flag not in wanted:
                continue
            if any(int(f) == flag for f in re.findall(r"-flag:(\d)", query)):
                continue
            if any(t.lower() not in tags for t in re.findall(r"(?<![-\w])tag:(\S+)", query)):
                continue
            if any(t.lower() in tags for t in re.findall(r"-tag:(\S+)", query)):
                continue
            out.append(note_id)
        return out


def _sync(fake, language="ja", **kw):
    with mock.patch("urllib.request.urlopen", fake):
        return anki_sync.sync(language, URL, ["TheBank"], FIELDS, **kw)


def _path(language="ja"):
    return os.path.join(get_user_files_path(language), anki_sync.KNOWN_FILE)


def _rows(language="ja"):
    with open(_path(language), encoding="utf-8") as f:
        return json.load(f)["words"]


def _row(term, language="ja"):
    found = [w for w in _rows(language) if w["dictForm"] == term]
    assert len(found) == 1, f"{term}: one row, never deleted, never doubled ({len(found)})"
    return found[0]


def _known(language="ja"):
    """What Generate marks known (`analyzer.load_known_words`' lemmas)."""
    analyzer.SANITIZE_JA = language == "ja"
    tokenizer = analyzer.JapaneseTokenizer() if language == "ja" else analyzer.ChineseTokenizer()
    return analyzer.load_known_words(_path(language), tokenizer)[1]


def _trash(language="ja"):
    folder = os.path.join(get_user_files_path(language), ".trash")
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


def _as_before():
    """The state an older version left (before rows followed their card): no `note_terms`, no pass made yet."""
    path = os.path.join(get_user_files_path("ja"), anki_sync.STATE_FILE)
    with open(path, encoding="utf-8") as f:
        state = json.load(f)
    for key in ("note_terms", "withdraw_pass"):
        state.pop(key, None)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f)


def _lines(resources):
    with open(os.path.join(resources, "sentence_words.txt"), encoding="utf-8") as f:
        return f.read().splitlines()


@pytest.fixture
def ja_lines(ja_resources_dir):
    lines = _lines(ja_resources_dir)
    assert {JA_SENTENCE, JA_SENTENCE_2, JA_NAME_SENTENCE} <= set(lines), "real lines of the test data"
    return lines


def test_a_plain_suspended_card_withdraws_its_word_and_sentence_even_rows_synced_before(ja_lines):
    # Why: he suspends (no flag) a card whose sentence isn't i+1; its rows were synced while he studied it, and kept
    # marking every word of that sentence known.
    fake = MarkedCollection()
    note = fake.card(JA_WORD, JA_SENTENCE)
    keep = fake.card(JA_WORD_2, JA_SENTENCE_2)
    _sync(fake)
    assert "駅" in _known() and _row(JA_SENTENCE)["knownStatus"] == "KNOWN"

    fake.note(note)["suspended"] = True
    result = _sync(fake)

    assert result.withdrawn == 2 and not result.error
    for term in (JA_WORD, JA_SENTENCE):
        row = _row(term)                                   # kept in the file, marked, never deleted
        assert row["knownStatus"] == anki_sync.WITHDRAWN_STATUS and row["hasCard"] == 0
        assert row["withdrawn"]["why"] == anki_sync.SUSPENDED and row["withdrawn"]["at"]
        assert row["withdrawn"]["was"] == {"knownStatus": "KNOWN", "hasCard": 1}
        assert row["ankiNoteId"] == note
    known = _known()
    assert "駅" not in known and JA_WORD not in known      # Generate no longer marks them known
    assert {JA_WORD_2, "読む"} <= known                    # the studied, unmarked card still counts whole
    assert _row(JA_SENTENCE_2)["knownStatus"] == "KNOWN" and keep
    assert anki_sync.count_known("ja") == 1                # the figure's word rows: 本 (never a sentence row) …
    # … and every reader of the rows reads them as not known
    assert anki_sync._known_keys(_rows()) == {JA_WORD_2, JA_SENTENCE_2}


def test_a_green_flag_withdraws_the_old_sentence_and_the_swapped_in_one_counts_once_studied(ja_lines):
    # Why: green = "I want the word, another sentence": the old sentence's words were never i+1 for him.
    fake = MarkedCollection()
    note = fake.card(JA_WORD, JA_SENTENCE)
    _sync(fake)

    fake.note(note)["flag"] = 3                            # studied, not suspended, green
    result = _sync(fake)
    assert result.withdrawn == 2
    assert _row(JA_SENTENCE)["withdrawn"]["why"] == anki_sync.SWAPPED
    assert "駅" not in _known()

    # Swap made a new card with another sentence; once studied it counts (the old sentence stays withdrawn)
    fake.note(note)["new"] = True                          # (the old card out of the way, as Swap leaves it)
    fake.card(JA_WORD, JA_SENTENCE_2)
    _sync(fake)
    assert _row(JA_SENTENCE)["knownStatus"] == anki_sync.WITHDRAWN_STATUS
    assert _row(JA_SENTENCE_2)["knownStatus"] == "KNOWN"
    assert _row(JA_WORD)["knownStatus"] == "KNOWN"         # the word back, from the new card (one row, not two)
    assert "読む" in _known() and "駅" not in _known()


def test_suspend_and_green_withdraws_and_green_wins(ja_lines):
    fake = MarkedCollection()
    note = fake.card(JA_WORD, JA_SENTENCE)
    _sync(fake)
    fake.note(note).update(suspended=True, flag=3)
    assert _sync(fake).withdrawn == 2
    assert {_row(t)["withdrawn"]["why"] for t in (JA_WORD, JA_SENTENCE)} == {anki_sync.SWAPPED}


def test_a_studied_unmarked_cards_sentence_marks_every_word_known_names_included(ja_lines):
    # Why: Sonic's rule, never changed: a sentence he studied is i+1, so all its words count (ケン, ロンドン too).
    fake = MarkedCollection()
    fake.card("住む", JA_NAME_SENTENCE)
    first = _sync(fake)
    again = _sync(fake)
    assert first.withdrawn == again.withdrawn == 0
    assert {"ケン", "ロンドン", "住む"} <= _known()
    assert _row(JA_NAME_SENTENCE)["knownStatus"] == "KNOWN"


def test_an_edited_cards_old_sentence_is_withdrawn_and_its_new_one_counts(ja_lines):
    fake = MarkedCollection()
    note = fake.card(JA_WORD, JA_SENTENCE)
    _sync(fake)
    fake.edit(note, [("Expression", JA_WORD), ("Sentence", JA_SENTENCE_2)])
    result = _sync(fake)
    assert result.withdrawn == 1 and result.added == 1
    assert _row(JA_SENTENCE)["withdrawn"]["why"] == anki_sync.EDITED
    assert _row(JA_WORD)["knownStatus"] == "KNOWN" and _row(JA_SENTENCE_2)["knownStatus"] == "KNOWN"


def test_un_suspend_and_un_flag_put_the_same_rows_back(ja_lines):
    # Why: reversible — the rows come back as they were (no second row), the moment the card counts again.
    fake = MarkedCollection()
    note = fake.card(JA_WORD, JA_SENTENCE)
    _sync(fake)
    before = {t: dict(_row(t)) for t in (JA_WORD, JA_SENTENCE)}
    for mark, unmark in (({"suspended": True}, {"suspended": False}), ({"flag": 3}, {"flag": 0})):
        fake.note(note).update(mark)
        assert _sync(fake).withdrawn == 2
        fake.note(note).update(unmark)
        result = _sync(fake)
        assert result.restored == 2 and result.added == 0
        assert {t: _row(t) for t in before} == before      # as they were: status, card, created, note id
        assert "駅" in _known()


def test_a_word_another_studied_card_holds_stays_known(ja_lines):
    # Why: withdrawn only while no counted card holds it — two cards share 友達; suspending one leaves it known.
    fake = MarkedCollection()
    note = fake.card(JA_WORD, JA_SENTENCE)
    fake.card(JA_WORD, JA_SENTENCE_2)
    _sync(fake)
    fake.note(note)["suspended"] = True
    assert _sync(fake).withdrawn == 1
    assert _row(JA_WORD)["knownStatus"] == "KNOWN"
    assert _row(JA_SENTENCE)["withdrawn"]["why"] == anki_sync.SUSPENDED


@pytest.mark.parametrize("why", ["leech", "surasura::later", "signal", "out of the decks", "other source"])
def test_rows_never_withdrawn_cards_surasura_or_anki_put_away_the_signal_out_of_the_decks_other_sources(ja_lines, why):
    # Why: only HIS marks take rows back — a leech (Anki's), Junban's later (Surasura's), Count as known in Anki's
    # suspended + marked (Connect's known signal), a card only moved out of the decks (append-only, as before) and
    # rows another source wrote stay as they are.
    fake = MarkedCollection()
    note = fake.card(JA_WORD, JA_SENTENCE)
    _sync(fake)
    if why == "out of the decks":
        fake.note(note)["deck"] = "Elsewhere"
    elif why == "other source":
        rows = _rows()
        for row in rows:
            row["source"] = "Migaku"
        with open(_path(), "w", encoding="utf-8") as f:
            json.dump({"words": rows}, f, ensure_ascii=False)
        fake.note(note)["suspended"] = True
    else:
        tag = {"leech": "leech", "surasura::later": "Surasura::later", "signal": "marked"}[why]
        fake.note(note).update(suspended=True, tags=[tag.lower()])
    result = _sync(fake)
    assert result.withdrawn == 0 and not result.error
    assert "駅" in _known()


def test_count_as_known_in_ankis_own_rows_are_never_withdrawn(ja_lines):
    # Why: the signal's rows (`knownBy`) are its own — it marks a suspended + marked card's word known.
    fake = MarkedCollection()
    note = fake.card(JA_WORD, JA_SENTENCE)
    _sync(fake)
    rows = [dict(r, knownBy="anki-signal") for r in _rows()]
    with open(_path(), "w", encoding="utf-8") as f:
        json.dump({"words": rows}, f, ensure_ascii=False)
    fake.note(note)["suspended"] = True
    assert _sync(fake).withdrawn == 0 and "駅" in _known()


def test_rows_read_under_other_fields_are_never_withdrawn_as_edited(ja_lines):
    # Why: Also read turned off reads the card differently — that is a setting, not an edit of his card.
    fake = MarkedCollection()
    fake.card(JA_WORD, JA_SENTENCE)
    _sync(fake)
    with mock.patch("urllib.request.urlopen", fake):
        result = anki_sync.sync("ja", URL, ["TheBank"], ["Expression"])
    assert result.withdrawn == 0 and _row(JA_SENTENCE)["knownStatus"] == "KNOWN"


def test_a_read_that_missed_a_counted_card_withdraws_nothing(ja_lines):
    # Why: the card it missed may hold the word — so nothing is withdrawn until every counted card is read.
    fake = MarkedCollection()
    note = fake.card(JA_WORD, JA_SENTENCE)
    _sync(fake)
    fake.note(note)["suspended"] = True
    other = fake.card(JA_WORD, JA_SENTENCE_2)              # a new card for the word, lost before its text was read
    answer = fake._answer

    def lose(payload):
        if payload["action"] == "notesInfo":
            payload = dict(payload, params={"notes": [n for n in payload["params"]["notes"] if n != other]})
        return answer(payload)
    fake._answer = lose
    assert _sync(fake).withdrawn == 0 and _row(JA_WORD)["knownStatus"] == "KNOWN"
    fake._answer = answer
    assert _sync(fake).withdrawn == 1 and _row(JA_WORD)["knownStatus"] == "KNOWN"   # 友達: the new card holds it


def test_the_first_pass_backs_the_file_up_first_and_its_undo_keeps_the_rows(ja_lines):
    # Why: the one-time pass over today's stale rows touches many rows at once: a dated copy first, one Undo.
    fake = MarkedCollection()
    note = fake.card(JA_WORD, JA_SENTENCE)
    _sync(fake)
    raw = open(_path(), "rb").read()
    fake.note(note)["suspended"] = True                    # suspended under the older version: today's stale rows
    _as_before()
    first = _sync(fake)
    assert first.withdraw_undo and _trash() and open(os.path.join(get_user_files_path("ja"), ".trash", _trash()[0]),
                                                     "rb").read() == raw

    assert anki_sync.undo_withdrawn("ja", first.withdraw_undo) == 2
    assert _row(JA_SENTENCE)["knownStatus"] == "KNOWN" and _row(JA_SENTENCE)[anki_sync.WITHDRAW_KEPT]
    later = _sync(fake)                                    # kept: the next sync never takes them again
    assert later.withdrawn == 0 and "駅" in _known()
    assert anki_sync.undo_withdrawn("ja", first.withdraw_undo) == 0      # twice is nothing more
    assert not later.withdraw_undo                         # once: later withdrawals are marks, no backup, no toast

    other = fake.card(JA_WORD_2, JA_SENTENCE_2)
    _sync(fake)
    copies = _trash()
    fake.note(other)["suspended"] = True
    second = _sync(fake)
    assert second.withdrawn == 2 and not second.withdraw_undo and _trash() == copies
    assert anki_sync.undo_withdrawn("ja", first.withdraw_undo) == 0      # the pass's Undo: its own rows only
    assert _row(JA_SENTENCE_2)["knownStatus"] == anki_sync.WITHDRAWN_STATUS


def test_no_backup_means_nothing_withdrawn(ja_lines, monkeypatch):
    fake = MarkedCollection()
    note = fake.card(JA_WORD, JA_SENTENCE)
    _sync(fake)
    fake.note(note)["suspended"] = True
    _as_before()
    from app import path_utils

    def refuse(*a, **k):
        raise OSError("disk full")
    with monkeypatch.context() as patched:
        patched.setattr(path_utils, "backup_to_trash", refuse)
        result = _sync(fake)
    assert result.withdrawn == 0 and not result.error and _row(JA_SENTENCE)["knownStatus"] == "KNOWN"
    again = _sync(fake)                                    # the pass waits for a sync whose backup works
    assert again.withdrawn == 2 and again.withdraw_undo and _trash()


def test_anki_unable_to_say_which_cards_are_marked_withdraws_nothing_and_still_appends(ja_lines):
    fake = MarkedCollection()
    note = fake.card(JA_WORD, JA_SENTENCE)
    _sync(fake)
    fake.note(note)["suspended"] = True
    fake.card(JA_WORD_2, JA_SENTENCE_2)
    answer = fake._answer

    def no_marks(payload):
        if payload["action"] == "findNotes" and "is:suspended flag:0" in payload["params"]["query"]:
            return {"result": None, "error": "collection is not available"}
        return answer(payload)
    fake._answer = no_marks
    result = _sync(fake)
    assert result.withdrawn == 0 and result.added == 2 and not result.error


def test_a_sync_missing_a_cards_answer_still_puts_rows_back_never_a_second_row(ja_lines):
    # Why: a sync that couldn't read every counted card (one deleted between Anki's two answers) withdraws nothing —
    # but a card counted again still puts its row back, never appends a second one beside it.
    fake = MarkedCollection()
    note = fake.card(JA_WORD, JA_SENTENCE)
    _sync(fake)
    fake.note(note)["suspended"] = True
    _sync(fake)
    fake.note(note)["suspended"] = False
    gone = fake.card(JA_WORD_2, JA_SENTENCE_2)             # newly studied, deleted before its text was read
    answer = fake._answer

    def lose_one(payload):
        if payload["action"] == "notesInfo":
            payload = dict(payload, params={"notes": [n for n in payload["params"]["notes"] if n != gone]})
        return answer(payload)
    fake._answer = lose_one
    result = _sync(fake)
    assert result.restored == 2 and result.added == 0
    assert _row(JA_WORD)["knownStatus"] == "KNOWN" and _row(JA_SENTENCE)["knownStatus"] == "KNOWN"


def test_a_deleted_cards_rows_are_withdrawn(ja_lines):
    # Why: a card he deleted no longer vouches for its sentence (the lead, from the laptop audit: 2 such rows).
    fake = MarkedCollection()
    note = fake.card(JA_WORD, JA_SENTENCE)
    fake.card(JA_WORD_2, JA_SENTENCE_2)
    _sync(fake)
    fake.notes = [n for n in fake.notes if n["noteId"] != note]
    assert _sync(fake).withdrawn == 2
    assert {_row(t)["withdrawn"]["why"] for t in (JA_WORD, JA_SENTENCE)} == {anki_sync.DELETED}
    assert "駅" not in _known() and "読む" in _known()


def test_rows_of_a_card_out_of_the_decks_are_asked_about_once_never_at_every_sync(ja_lines):
    # Why: rows of a card moved out of the decks stay (append-only); Anki is asked which cards he marked only for
    # cards it hasn't answered for yet — never the same question every five minutes.
    fake = MarkedCollection()
    note = fake.card(JA_WORD, JA_SENTENCE)
    _sync(fake)
    fake.note(note)["deck"] = "Elsewhere"

    def asks():
        return [r for r in fake.requests if r["action"] == "multi"
                and any("flag:0" in a["params"].get("query", "") for a in r["params"]["actions"])]
    fake.requests.clear()
    _sync(fake)
    assert len(asks()) == 1
    fake.requests.clear()
    _sync(fake)
    assert asks() == [] and "駅" in _known()


def test_a_card_back_in_the_decks_then_suspended_is_asked_about_again(ja_lines):
    # Why: "no mark" is remembered only while the card stays out of the counted set — once it counts again and is
    # then suspended, Anki is asked again and its rows withdrawn.
    fake = MarkedCollection()
    note = fake.card(JA_WORD, JA_SENTENCE)
    _sync(fake)
    fake.note(note)["deck"] = "Elsewhere"                  # out of the decks: kept, answered "no mark"
    assert _sync(fake).withdrawn == 0
    fake.note(note)["deck"] = "TheBank"
    _sync(fake)
    fake.note(note)["suspended"] = True
    assert _sync(fake).withdrawn == 2


@pytest.mark.parametrize("start_over", ["replace", "restore"])
def test_replace_and_restore_read_every_card_again_and_make_the_pass_again(ja_lines, start_over):
    # Why: a new file (Replace) or an older one back (Restore): what each card holds is read again, and an older
    # file's stale rows get the pass's backup and Undo.
    fake = MarkedCollection()
    note = fake.card(JA_WORD, JA_SENTENCE)
    _sync(fake)
    with mock.patch("urllib.request.urlopen", fake):
        anki_sync.replace("ja", URL, ["TheBank"], FIELDS)
    if start_over == "restore":
        anki_sync.restore_previous("ja")
    state = anki_sync.load_state("ja")
    assert not set(anki_sync._FOLLOW_STATE) & set(state)
    fake.note(note)["suspended"] = True
    result = _sync(fake)
    assert result.withdrawn == 2 and result.withdraw_undo


def test_a_state_from_before_reads_every_studied_note_once_then_deltas_again(ja_lines):
    # Why: what each card holds isn't in an older state: the first sync since reads every studied note once (the
    # pass over today's stale rows), the next is a delta again (no notesInfo).
    fake = MarkedCollection()
    fake.card(JA_WORD, JA_SENTENCE)
    fake.card(JA_WORD_2, JA_SENTENCE_2)
    _sync(fake)
    _as_before()
    fake.requests.clear()
    assert _sync(fake).mode == "delta" and len(fake.notes_info_ids()) == 2
    fake.requests.clear()
    _sync(fake)
    assert fake.notes_info_ids() == []


def test_chinese_a_suspended_cards_rows_are_withdrawn_and_come_back(zh_resources_dir):
    assert ZH_SENTENCE in _lines(zh_resources_dir)
    fake = MarkedCollection()
    note = fake.card(ZH_WORD, ZH_SENTENCE)
    _sync(fake, "zh")
    assert "商店" in _known("zh")
    fake.note(note)["suspended"] = True
    assert _sync(fake, "zh").withdrawn == 2
    assert "商店" not in _known("zh") and _row(ZH_SENTENCE, "zh")["withdrawn"]["why"] == anki_sync.SUSPENDED
    fake.note(note)["suspended"] = False
    assert _sync(fake, "zh").restored == 2 and "商店" in _known("zh")
