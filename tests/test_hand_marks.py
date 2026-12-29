"""A mark made by hand kept until it is written (MARKS-HOLD: app/services/hand_marks.py).

What a wrong answer would cost: a word the learner saw marked, lost at a close because a known-words sync was waiting
for Anki, with nothing said; a mark written over a newer one of the same word; one written twice after a crash; a mark
of one language written into the other's list; a mark the window took back and said so, coming back at the next start;
a file written at every ordinary close. On the real Japanese and Chinese known-words files of Test Resources.
"""
import json
import os
import shutil
import threading

import pytest

from app import anki_sync, path_utils
from app.services import hand_marks, word_lists, word_marks

RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Test Resources")
KNOWN_SAMPLE = {"ja": os.path.join(RES, "ja", "KnownWord.json"), "zh": os.path.join(RES, "zh", "KnownWords.json")}
NEW = {"ja": ("喫茶店", "ハルヒ", "山猫"), "zh": ("风筝", "鲁迅", "百草园")}   # (none in the samples' known words)


def _new_process():
    """What a fresh Surasura knows of the marks made before it: nothing."""
    word_lists._BACKED_UP.clear()
    word_marks._UNDO.clear()
    word_marks._CHANGED.clear()


@pytest.fixture(autouse=True)
def _session():
    _new_process()
    yield
    _new_process()


@pytest.fixture(params=["ja", "zh"])
def lang(request):
    language = request.param
    folder = path_utils.get_user_files_path(language)
    os.makedirs(folder, exist_ok=True)
    shutil.copy(KNOWN_SAMPLE[language], os.path.join(folder, "KnownWord.json"))
    return language


class Elsewhere:
    """The known words' lock held by another program, as a sync waiting for Anki holds it."""

    def __init__(self, language, monkeypatch):
        monkeypatch.setattr(anki_sync, "KNOWN_LOCK_WAIT", 0.3)
        self.language, self.go, self.held = language, threading.Event(), threading.Event()
        self.thread = threading.Thread(target=self._hold, daemon=True)
        self.thread.start()
        assert self.held.wait(10)

    def _hold(self):
        held, refused = anki_sync.hold_known_words(self.language, "Anki known-words sync")
        assert refused is None
        self.held.set()
        self.go.wait(30)
        held.release()

    def ends(self):
        self.go.set()
        self.thread.join(10)


def _closed_with(language, *presses):
    """A Surasura closed with `presses` ([(word, mark)] each) still to be written."""
    marks = hand_marks.HandMarks()
    for press in presses:
        marks.asked(language, press)
    marks.window_gone()
    marks.close()
    _new_process()


def _kept(language):
    try:
        with open(hand_marks.path(language), encoding="utf-8") as f:
            return [(e["word"], e["mark"]) for e in json.load(f)["marks"]]
    except FileNotFoundError:
        return None


def _bytes(language):
    with open(anki_sync._known_path(language), "rb") as f:
        return f.read()


def test_what_a_close_left_is_written_at_the_next_start_in_the_order_pressed(lang):
    first, second, third = NEW[lang]
    _closed_with(lang, [(first, "known")], [(second, "ignore"), (third, "known")], [(first, "ignore")])
    assert _kept(lang) == [(first, "known"), (second, "ignore"), (third, "known"), (first, "ignore")]
    followed = []
    assert hand_marks.HandMarks(follow=followed.append).write_kept()
    assert word_marks.states(lang, NEW[lang]) == {first: "ignore", second: "ignore", third: "known"}
    assert followed == [lang], "the window's numbers follow, as after a mark"
    assert _kept(lang) is None, "written once: nothing left for the start after"


def test_each_language_keeps_its_own(lang):
    # Why: the two lists share spellings (学校): a mark goes back to the language it was pressed in
    other = "zh" if lang == "ja" else "ja"
    _closed_with(lang, [(NEW[lang][0], "known")])
    assert hand_marks.HandMarks().write_kept()
    assert word_marks.states(lang, [NEW[lang][0]]) == {NEW[lang][0]: "known"}
    assert not os.path.exists(anki_sync._known_path(other))


def test_a_mark_that_landed_as_the_process_ended_is_not_written_again(lang):
    word = NEW[lang][0]
    _closed_with(lang, [(word, "known")])
    word_marks.apply(lang, [(word, "known")])                     # it landed after all, its file left behind
    before = _bytes(lang)
    _new_process()
    followed = []
    assert hand_marks.HandMarks(follow=followed.append).write_kept()
    assert _bytes(lang) == before and followed == [] and _kept(lang) is None


def test_the_second_press_is_written_when_only_the_first_landed(lang):
    word = NEW[lang][0]
    _closed_with(lang, [(word, "known")], [(word, "ignore")])
    word_marks.apply(lang, [(word, "known")])
    _new_process()
    assert hand_marks.HandMarks().write_kept()
    assert word_marks.states(lang, [word]) == {word: "ignore"}


def test_a_word_known_by_hand_turned_and_turned_back_ends_known_when_only_the_first_landed(lang):
    # Why: Still learning takes a hand's own Known away and leaves no mark: the word then looks like neither press
    word = NEW[lang][0]
    word_marks.apply(lang, [(word, "known")])
    _closed_with(lang, [(word, "learning")], [(word, "known")])
    word_marks.apply(lang, [(word, "learning")])
    _new_process()
    assert hand_marks.HandMarks().write_kept()
    assert word_marks.states(lang, [word]) == {word: "known"}


def test_a_later_mark_of_the_word_stands(lang):
    # another program's (the phone's review through Connect, the command line), while Surasura was closed
    word, other = NEW[lang][0], NEW[lang][1]
    _closed_with(lang, [(word, "known"), (other, "known")])
    word_marks.apply(lang, [(word, "ignore")])
    _new_process()
    assert hand_marks.HandMarks().write_kept()
    assert word_marks.states(lang, [word, other]) == {word: "ignore", other: "known"}


def test_a_word_marked_and_cleared_since_the_start_is_left_as_the_learner_left_it(lang):
    word = NEW[lang][0]
    _closed_with(lang, [(word, "known")])
    word_marks.apply(lang, [(word, "ignore")])                    # this Surasura's own, before the kept one's turn
    word_marks.apply(lang, [(word, None)])
    assert hand_marks.HandMarks().write_kept()
    assert word_marks.states(lang, [word]) == {word: None} and _kept(lang) is None


def test_an_anki_word_turned_still_learning_at_the_close_is_turned_at_the_start(lang):
    known = next(e["dictForm"] for e in anki_sync._read_known_file(lang)[1] if anki_sync._is_known(e))
    _closed_with(lang, [(known, "learning")])
    assert hand_marks.HandMarks().write_kept()
    assert word_marks.states(lang, [known]) == {known: "learning"}


def test_while_another_program_holds_the_known_words_the_marks_wait_and_are_asked_again(lang, monkeypatch):
    word = NEW[lang][0]
    _closed_with(lang, [(word, "known")])
    monkeypatch.setattr(hand_marks, "RETRY_S", 0.05)
    sync = Elsewhere(lang, monkeypatch)
    written = threading.Event()
    marks = hand_marks.HandMarks(follow=lambda _language: written.set())
    assert not marks.write_kept() and _kept(lang) == [(word, "known")]
    marks.start()
    assert not written.wait(0.5)
    sync.ends()
    assert written.wait(10) and word_marks.states(lang, [word]) == {word: "known"}
    marks.close()


def test_a_close_before_the_kept_marks_had_their_turn_keeps_them_and_the_new_ones(lang):
    first, second, _third = NEW[lang]
    _closed_with(lang, [(first, "known")])
    _closed_with(lang, [(second, "known")])
    assert _kept(lang) == [(first, "known"), (second, "known")]


def test_a_write_that_has_to_wait_is_on_disk_meanwhile_with_the_presses_after_it(lang, monkeypatch):
    # Why: the process may end in the middle of the wait (a crash, the PC switched off), with no close to keep them
    first, second, _third = NEW[lang]
    sync = Elsewhere(lang, monkeypatch)
    monkeypatch.setattr(anki_sync, "KNOWN_LOCK_WAIT", 20)
    marks, result = hand_marks.HandMarks(), []
    one = marks.asked(lang, [(first, "known")])

    def write():
        result.append(word_marks.apply(lang, [(first, "known")], on_wait=lambda _holder: marks.keep()))
        marks.answered(one, result[0].error is None)
    writer = threading.Thread(target=write)
    writer.start()
    _until(lambda: _kept(lang) == [(first, "known")])
    two = marks.asked(lang, [(second, "known")])
    _until(lambda: _kept(lang) == [(first, "known"), (second, "known")])
    sync.ends()
    writer.join(20)
    assert result[0].error is None and _kept(lang) == [(second, "known")]
    marks.answered(two)
    assert _kept(lang) is None


def _until(check):
    deadline = threading.Event()
    for _ in range(400):
        if check():
            return
        deadline.wait(0.025)
    raise AssertionError("never came")


def test_a_refused_mark_is_let_go_while_the_window_can_say_so_and_kept_once_it_cannot(lang):
    first, second, _third = NEW[lang]
    marks = hand_marks.HandMarks()
    refused, late = marks.asked(lang, [(first, "known")]), marks.asked(lang, [(second, "known")])
    marks.answered(refused, landed=False)                         # put back on the card, said in the bar
    marks.window_gone()
    marks.answered(late, landed=False)                            # nobody left to tell
    marks.close()
    assert _kept(lang) == [(second, "known")]


def test_an_ask_replaced_by_the_next_is_one_ask(lang):
    # the Known words' list: what waits there is asked again whole at every press
    first, second, _third = NEW[lang]
    marks = hand_marks.HandMarks()
    one = marks.asked(lang, [(first, "learning")])
    two = marks.asked(lang, [(first, "learning"), (second, "learning")], instead=one)
    assert marks.asked(lang, [], instead=two) is None             # pressed back before any write
    marks.close()
    assert _kept(lang) is None


def test_a_close_with_nothing_waiting_reads_and_writes_nothing(lang, monkeypatch):
    marks = hand_marks.HandMarks()
    marks.answered(marks.asked(lang, [(NEW[lang][0], "known")]))
    for name in ("_write", "_read"):
        monkeypatch.setattr(marks, name, lambda *_a: pytest.fail("the files were touched"))
    marks.keep()
    marks.close()


def test_nothing_is_written_to_the_file_after_the_close(lang):
    # the next start may be reading it already
    word = NEW[lang][0]
    marks = hand_marks.HandMarks()
    number = marks.asked(lang, [(word, "known")])
    marks.close()
    marks.answered(number)
    assert _kept(lang) == [(word, "known")]


def test_known_words_that_cannot_be_read_keep_the_marks_for_the_next_start(lang):
    word, path, said = NEW[lang][0], anki_sync._known_path(lang), []
    _closed_with(lang, [(word, "known")])
    good = _bytes(lang)
    with open(path, "wb") as f:
        f.write(good[: len(good) // 2])                           # cut in half: no reader takes it
    assert hand_marks.HandMarks(log=said.append).write_kept(), "not asked again this session"
    assert _kept(lang) == [(word, "known")] and len(said) == 1 and _bytes(lang) == good[: len(good) // 2]
    with open(path, "wb") as f:
        f.write(good)
    _new_process()
    assert hand_marks.HandMarks().write_kept()
    assert word_marks.states(lang, [word]) == {word: "known"}


def test_a_damaged_file_of_kept_marks_is_set_aside_and_the_next_close_keeps_its_own(lang):
    path = hand_marks.path(lang)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write('{"marks": [{"word": "喫茶'.encode("utf-8"))
    said = []
    assert hand_marks.HandMarks(log=said.append).write_kept() and len(said) == 1
    assert not os.path.exists(path) and os.path.exists(path + ".unreadable")
    _closed_with(lang, [(NEW[lang][1], "known")])
    assert _kept(lang) == [(NEW[lang][1], "known")]
