"""Words made whole that a learner knew by their pieces start known, once (app/services/new_words.py).

What a wrong answer would cost: だから and 一つ at the top of the list of a learner who has known them for years (the
step not made), a word the learner never knew taken off the list for good (made too freely, or made again after Undo),
an ignored or Still learning word turned known, a known-words file changed without its dated copy.
"""
import json
import os

import pytest

from app import anki_sync, path_utils, settings_manager
from app.services import new_words, word_lists, word_marks

MANY = {f"語{i}" for i in range(new_words.ENOUGH)}


@pytest.fixture(autouse=True)
def _fresh_session():
    word_lists._BACKED_UP.clear()
    word_marks._UNDO.clear()
    yield
    word_lists._BACKED_UP.clear()


@pytest.fixture
def files():
    """A learner's known words (食べる from Anki, いつでも Still learning) and an Ignore list that names 何でも."""
    folder = path_utils.get_user_files_path("ja")
    os.makedirs(folder, exist_ok=True)
    entries = [{"dictForm": "食べる", "knownStatus": "KNOWN", "hasCard": 1, "source": "AnkiConnect"},
               {"dictForm": "いつでも", "knownStatus": "LEARNING", "hasCard": 0,
                "notKnown": {"at": "2026-12-01T10:00:00", "ms": 1, "was": {"knownStatus": "KNOWN", "hasCard": 0}}}]
    with open(anki_sync._known_path("ja"), "w", encoding="utf-8") as f:
        json.dump({"words": entries}, f, ensure_ascii=False)
    with open(word_lists.list_path("ignore", "ja"), "w", encoding="utf-8") as f:
        f.write("何でも\n")
    return folder


def _known():
    with open(anki_sync._known_path("ja"), encoding="utf-8") as f:
        return {e["dictForm"] for e in json.load(f)["words"] if e.get("knownStatus") == "KNOWN"}


def _pieces(*words):
    return {piece for word in words for piece in new_words.PIECES[word]}


def test_a_word_is_known_by_its_pieces_only_when_every_one_is_known():
    tuples = _pieces("それから")
    assert "それから" in new_words.by_pieces(tuples, set())
    assert "それから" not in new_words.by_pieces(set(list(tuples)[1:]), set())
    assert "それから" not in new_words.by_pieces(tuples, {"それから"})             # known already: nothing to mark
    assert "それから" not in new_words.by_pieces(tuples, set(), {"それから"})      # ignored: stays ignored


def test_a_count_starts_known_only_for_a_learner_with_many_known_words():
    # why: 一 and つ never stood on the list, so nothing says a beginner knows 一つ
    assert "一つ" not in new_words.by_pieces(set(), {"食べる"})
    assert {"一つ", "九つ"} <= set(new_words.by_pieces(set(), MANY))


def test_a_word_its_pieces_dont_say_is_never_marked():
    for word in ("どうして", "すみません", "ようこそ", "二度と", "久しぶり", "ところで", "ところが", "だって", "または", "よって",
                 "したがって", "とんでもない", "相変わらず", "いただきます", "留まる"):
        assert word not in new_words.PIECES


def test_every_piece_is_a_word_the_list_offered_and_every_mark_is_read_back_known(tmp_path):
    # why: a piece spelled otherwise than the tagger spells it is never known, and the step would do nothing; 何も is a
    # word only with a negative after it, so its mark is read by its spelling
    from app import analyzer
    analyzer.SANITIZE_JA = True
    tokenizer = analyzer.JapaneseTokenizer(library=False)
    path = tmp_path / "KnownWord.json"
    path.write_text(json.dumps({"words": [{"dictForm": w, "knownStatus": "KNOWN"} for w in new_words.PIECES]}),
                    encoding="utf-8")
    assert set(new_words.PIECES) <= analyzer.load_known_words(str(path), tokenizer)[1]
    read = {(t[0], t[1]) for text in ("だから、猫です。", "彼から。", "それだけ。", "寒いけれど。", "いつ？", "誰？", "何？", "これ。", "今。", "少し。",
                                      "少ない。", "三日ほど。") for t in tokenizer.tokenize(text)}
    for word, pieces in new_words.PIECES.items():
        assert set(pieces) <= read, (word, pieces)
        assert all(len(lemma) > 1 or analyzer.single_kind((lemma, reading)) == 2 for lemma, reading in pieces), word


def test_the_step_marks_once_with_a_copy_and_leaves_ignored_and_still_learning_words_alone(files):
    tuples = _pieces("それから", "いつでも", "何でも")
    assert new_words.is_open(settings_manager.load_settings(), "ja")
    marked = new_words.settle("ja", tuples, MANY, {"何でも"})
    assert "それから" in marked and "一つ" in marked and "いつでも" not in marked and "何でも" not in marked
    assert _known() == {"食べる", *marked}
    assert [n for n in os.listdir(os.path.join(files, ".trash")) if n.startswith("KnownWord.")]
    settings = settings_manager.load_settings()
    assert settings[new_words.KEY] == {"ja": marked} and not new_words.is_open(settings, "ja")
    # Undo (the window's: each mark cleared) takes them all back, and nothing marks them again
    word_marks.apply("ja", [(word, None) for word in marked])
    assert _known() == {"食べる"} and not new_words.is_open(settings_manager.load_settings(), "ja")


def test_a_new_learner_is_settled_with_nothing_marked():
    assert new_words.settle("ja", set(), set()) == []
    assert not new_words.is_open(settings_manager.load_settings(), "ja")
    assert not os.path.exists(anki_sync._known_path("ja"))


def test_held_files_leave_the_step_open(files, monkeypatch):
    monkeypatch.setattr(word_marks, "apply", lambda *_a, **_k: word_marks.Marked(error="held", busy=True))
    assert new_words.settle("ja", _pieces("それから"), set()) is None
    assert new_words.is_open(settings_manager.load_settings(), "ja") and _known() == {"食べる"}


def test_chinese_has_no_such_step():
    assert not new_words.is_open({}, "zh")


def test_the_indexer_makes_the_step_and_the_known_words_are_read_again(files, monkeypatch):
    # why: it runs before the first Generate, so that list already leaves the marked words out
    from app import indexer, token_index
    with open(anki_sync._known_path("ja"), "w", encoding="utf-8") as f:
        json.dump({"words": [{"dictForm": w, "knownStatus": "KNOWN"} for w in ("それ", "から", "食べる")]}, f)
    content = os.path.join(path_utils.get_data_path("ja"), "HighPriority")
    os.makedirs(content, exist_ok=True)
    with open(os.path.join(content, "猫の話.txt"), "w", encoding="utf-8") as f:
        f.write("それから猫が来た。\n")
    monkeypatch.setattr("sys.argv", ["indexer", "--language", "ja"])
    indexer.main()
    assert "それから" in _known() and "これから" not in _known()      # (これ isn't known)
    store = token_index.open_store("ja")
    try:
        cached = store.get_cached_known(token_index.known_signature(anki_sync._known_path("ja")), store.known_suffix())
    finally:
        store.close()
    assert cached is not None and "それから" in cached[1]


def test_the_window_is_told_once_and_its_undo_clears_those_marks(monkeypatch):
    from types import SimpleNamespace
    from app.qt import bridge, hints, shell
    held, told, marked = {}, [], []

    def reload():
        held[new_words.KEY] = {"ja": ["だから", "一つ"]}
        return held
    services = SimpleNamespace(settings=SimpleNamespace(get=lambda: held, reload=reload), _words_marked=marked.append,
                               whole_words_heard=[lambda *a: told.append(a)])
    shell.Services._whole_words_known(services, "ja")
    shell.Services._whole_words_known(services, "ja")
    assert told == [("ja", ["だから", "一つ"])] and marked == ["ja"]

    shown, wrote = [], []
    toasts = SimpleNamespace(show=lambda text, undo=None, tip=None: shown.append((text, undo)))
    win = SimpleNamespace(toasts=toasts, services=SimpleNamespace(
        mark_words=lambda language, marks: wrote.append((language, marks)) or word_marks.Marked()))
    monkeypatch.setattr(bridge, "run_in_worker", lambda fn, *a, then=None, failed=None: then(fn(*a)))
    note = SimpleNamespace(win=win, once=lambda name, show, per_library=True: show())
    hints.Hints.whole_words(note, "ja", ["だから", "一つ"])
    text, undo = shown[0]
    assert "2" in text and "だから" in text
    undo()
    assert wrote == [("ja", [("だから", None), ("一つ", None)])] and len(shown) == 2
