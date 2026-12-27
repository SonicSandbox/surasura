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
    # いつか is "some day", never "when?"; 何も and 少しも are "nothing" only by the negative after them; のに, とも and だか
    # were never asked of the learner
    for word in ("どうして", "すみません", "ようこそ", "二度と", "久しぶり", "ところで", "ところが", "だって", "または", "よって",
                 "したがって", "とんでもない", "相変わらず", "いただきます", "留まる", "いつか", "何も", "少しも", "今にも", "何だか",
                 "それなのに", "少なくとも", "では", "それでは", "幾つ"):
        assert word not in new_words.PIECES


def test_an_ignored_piece_is_no_known_one():
    # why: Ignore says "never on my list", not "I know it"
    assert "だから" not in new_words.by_pieces(set(), set(), {"から"})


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
    read = {(t[0], t[1]) for text in ("だから、猫です。", "彼から。", "それだけ。", "寒いけれど。", "いつ？", "誰？", "何？", "これ。", 
                                      "三日ほど。") for t in tokenizer.tokenize(text)}
    for word, pieces in new_words.PIECES.items():
        assert set(pieces) <= read, (word, pieces)
        assert all(len(lemma) > 1 or analyzer.single_kind((lemma, reading)) == 2 for lemma, reading in pieces), word


def test_the_step_marks_once_with_a_copy_and_leaves_ignored_and_still_learning_words_alone(files):
    tuples = _pieces("それから", "いつでも", "何でも")
    before = open(anki_sync._known_path("ja"), "rb").read()
    assert new_words.is_open(settings_manager.load_settings(), "ja")
    marked = new_words.settle("ja", tuples, MANY, {"何でも"})
    assert "それから" in marked and "一つ" in marked and "いつでも" not in marked and "何でも" not in marked
    assert _known() == {"食べる", *marked}
    copies = [n for n in os.listdir(os.path.join(files, ".trash")) if n.startswith("KnownWord.")]
    assert [open(os.path.join(files, ".trash", n), "rb").read() for n in copies] == [before]      # the file as it was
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


def _keep_fails(monkeypatch, times):
    """settings.json can't be written from the `times`-th save on."""
    real, saves = settings_manager.save_keys, []

    def save(*args, **kwargs):
        saves.append(1)
        if len(saves) >= times:
            raise OSError("your settings file couldn't be written just now")
        return real(*args, **kwargs)
    monkeypatch.setattr(settings_manager, "save_keys", save)


def test_nothing_is_marked_when_the_words_cant_be_written_down_first(files, monkeypatch):
    # why: words marked with no record would be said by no one, and marked again after an Undo
    before = open(anki_sync._known_path("ja"), "rb").read()
    _keep_fails(monkeypatch, 1)
    assert new_words.settle("ja", _pieces("それほど"), set()) is None
    assert open(anki_sync._known_path("ja"), "rb").read() == before


def test_a_run_stopped_between_the_two_files_is_finished_by_the_next(files, monkeypatch):
    with monkeypatch.context() as m:
        _keep_fails(m, 2)                                   # the marks land, their record doesn't
        assert new_words.settle("ja", _pieces("それほど"), set()) is None
    assert "それほど" in _known() and new_words.is_open(settings_manager.load_settings(), "ja")
    # the next run reads それほど as known already: still its own word, said and undone with the rest
    assert new_words.settle("ja", _pieces("それほど", "誰か"), {"それほど"}) == ["それほど", "誰か"]
    assert new_words.marked(settings_manager.load_settings(), "ja") == ["それほど", "誰か"]


def test_a_word_the_learner_marked_by_hand_is_never_called_the_steps_own(files):
    # why: the line's Undo would take the learner's own mark away
    word_marks.apply("ja", [("誰か", "known")])
    assert new_words.settle("ja", _pieces("それほど", "誰か"), {"誰か"}) == ["それほど"]


def test_a_known_words_file_that_cant_be_written_is_left_as_it_is_and_asked_again(files):
    path = anki_sync._known_path("ja")
    before = open(path, "rb").read()
    os.chmod(path, 0o444)
    try:
        readable_only = not os.access(path, os.W_OK)
        answer = new_words.settle("ja", _pieces("それほど"), set())
        if os.name == "nt":                                 # (elsewhere a rename replaces a read-only file)
            assert readable_only and answer is None and open(path, "rb").read() == before
            assert new_words.is_open(settings_manager.load_settings(), "ja")
    finally:
        os.chmod(path, 0o666)
    if os.name == "nt":
        assert new_words.settle("ja", _pieces("それほど"), set()) == ["それほど"]


def test_two_runs_at_once_mark_once(files):
    # why: a windowless run and a window's can both be asked for; the indexer's lock lets one in at a time
    import subprocess
    import sys
    with open(anki_sync._known_path("ja"), "w", encoding="utf-8") as f:
        json.dump({"words": [{"dictForm": w, "knownStatus": "KNOWN"} for w in ("それ", "から")]}, f)
    runs = [subprocess.Popen([sys.executable, "-m", "app.indexer", "--language", "ja"], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT) for _ in range(2)]
    for run in runs:
        out = run.communicate(timeout=100)[0]
        assert run.returncode == 0, out
    with open(anki_sync._known_path("ja"), encoding="utf-8") as f:
        words = [e["dictForm"] for e in json.load(f)["words"]]
    settled = new_words.marked(settings_manager.load_settings(), "ja")
    assert sorted(words) == sorted(["それ", "から", *settled]) and "それから" in settled


def test_an_imported_settings_file_never_opens_the_step_again(files, tmp_path):
    # why: settings exported before the change would mark the words again after an Undo
    from app.services import settings_io
    new_words.settle("ja", _pieces("それほど"), set())
    path = tmp_path / "old.json"
    path.write_text(json.dumps(settings_io.build({"target_language": "ja", new_words.KEY: {"ja": ["誰か"]}})),
                    encoding="utf-8")
    assert settings_io.apply(settings_io.read(str(path))).ok
    assert new_words.marked(settings_manager.load_settings(), "ja") == ["それほど"]


def test_chinese_has_no_such_step():
    assert not new_words.is_open({}, "zh")


@pytest.mark.parametrize("known, check, word, steps", [
    (("それ", "から", "食べる"), None, "それから", ["だから", "それから"]),
    (("久しい", "振り"), "久しぶり", "久しぶり", [])])                 # a ✓ alone: marked, though the step names no word
def test_the_indexer_makes_the_step_and_the_known_words_are_read_again(files, monkeypatch, known, check, word, steps):
    # why: it runs before the first Generate, so that list already leaves the marked words out
    from app import indexer, token_index
    if check:
        _checks(check)
    with open(anki_sync._known_path("ja"), "w", encoding="utf-8") as f:
        json.dump({"words": [{"dictForm": w, "knownStatus": "KNOWN"} for w in known]}, f)
    content = os.path.join(path_utils.get_data_path("ja"), "HighPriority")
    os.makedirs(content, exist_ok=True)
    with open(os.path.join(content, "猫の話.txt"), "w", encoding="utf-8") as f:
        f.write("それから猫が来た。\n")
    monkeypatch.setattr("sys.argv", ["indexer", "--language", "ja"])
    indexer.main()
    assert word in _known() and "これから" not in _known()      # (これ isn't known)
    assert new_words.marked(settings_manager.load_settings(), "ja") == steps
    store = token_index.open_store("ja")
    try:
        cached = store.get_cached_known(token_index.known_signature(anki_sync._known_path("ja")), store.known_suffix())
    finally:
        store.close()
    assert cached is not None and word in cached[1]


def _window(settings, marks, monkeypatch):
    """The shell's half with stand-ins -> (tell(), what the window heard, the languages followed)."""
    from types import SimpleNamespace
    from app.qt import shell
    told, followed = [], []
    monkeypatch.setattr(word_marks, "marks", lambda _language: marks)
    services = SimpleNamespace(settings=settings, _words_marked=followed.append,
                               whole_words_heard=[lambda *a: told.append(a)])
    return lambda: shell.Services._whole_words_known(services, "ja"), told, followed


def test_the_window_is_told_after_the_step_and_again_only_until_the_note_was_shown(monkeypatch):
    # why: the window closed before its note (or none was open): the marks would stand unsaid for good
    from types import SimpleNamespace
    held = {}

    def reload():
        held[new_words.KEY] = {"ja": ["だから", "一つ"]}
        return held
    settings = SimpleNamespace(get=lambda: held, reload=reload)
    tell, told, followed = _window(settings, {"だから": "known", "一つ": "known"}, monkeypatch)
    tell()
    assert told == [("ja", ["だから", "一つ"])] and followed == ["ja"]

    held.clear()                                            # a ✓ from the JLPT page alone: nothing to say, all to follow
    monkeypatch.setattr(settings, "reload", lambda: held.update({new_words.KEY: {"ja": []}}) or held)
    tell, told, followed = _window(settings, {"久しぶり": "known"}, monkeypatch)
    tell()
    assert told == [] and followed == ["ja"]

    held[new_words.KEY] = {"ja": ["だから", "一つ"]}
    tell, told, followed = _window(settings, {"だから": "known"}, monkeypatch)       # the next start; 一つ cleared by hand
    tell()
    assert told == [("ja", ["だから"])] and followed == []
    for odd in (5, True, "x"):                              # a hand-edited list of hints: never an error
        held["hints_seen"] = odd
        tell()
    told.clear()
    held["hints_seen"] = [new_words.hint("ja")]
    tell()
    assert told == []


def test_the_notes_undo_clears_those_marks_and_is_offered_again_when_it_couldnt(monkeypatch):
    from types import SimpleNamespace
    from app.qt import hints, press, strings
    shown, wrote = [], []
    answers = [word_marks.Marked(error="held", busy=True), word_marks.Marked()]
    toasts = SimpleNamespace(show=lambda text, undo=None, tip=None, long=False: shown.append((text, undo)))
    monkeypatch.setattr(word_marks, "states", lambda _language, words: dict.fromkeys(words, "known"))
    win = SimpleNamespace(toasts=toasts, services=SimpleNamespace(
        mark_words=lambda language, marks: wrote.append((language, marks)) or answers.pop(0)))
    monkeypatch.setattr(press, "run", lambda _control, _key, fn, *a, then=None, failed=None, win=None: then(fn(*a)))
    note = SimpleNamespace(win=win, once=lambda name, show, per_library=True: show())
    hints.Hints.whole_words(note, "ja", ["だから", "一つ"])
    shown[0][1]()
    assert shown[1][0] == strings.WHOLE_WORDS_UNDO_FAILED
    shown[1][1]()
    assert shown[2] == (strings.WHOLE_WORDS_UNDONE, None)
    assert wrote == [("ja", [("だから", None), ("一つ", None)])] * 2


def test_undo_leaves_a_word_the_learner_marked_otherwise_since(files):
    # why: the line may wait (the window minimised); 誰か ignored meanwhile must stay ignored
    marked = new_words.settle("ja", _pieces("それほど", "誰か"), set())
    assert marked == ["それほど", "誰か"]
    word_marks.apply("ja", [("誰か", "ignore")])
    new_words.undo("ja", marked, word_marks.apply)
    assert word_marks.states("ja", marked) == {"それほど": None, "誰か": "ignore"} and _known() == {"食べる"}


def test_a_settings_file_that_cant_be_read_stops_the_step(files):
    # why: read as the defaults, it would be written over by them, unasked
    path, before = path_utils.get_settings_path(), open(anki_sync._known_path("ja"), "rb").read()
    with open(path, "wb") as f:
        f.write(b'{"target_language": "ja", ')
    with pytest.raises(settings_manager.SettingsError):
        new_words.settle("ja", _pieces("それほど"), set())
    assert open(path, "rb").read() == b'{"target_language": "ja", '
    assert open(anki_sync._known_path("ja"), "rb").read() == before


def test_a_settled_language_is_never_settled_again(files):
    # why: a run that read the settings before another run's end, or before the learner's Undo
    marked = new_words.settle("ja", _pieces("それほど"), set())
    new_words.undo("ja", marked, word_marks.apply)
    assert new_words.settle("ja", _pieces("それほど"), set()) is None and _known() == {"食べる"}


def test_a_step_that_couldnt_run_asks_for_the_indexer_once_a_start(files, monkeypatch):
    # why: with no new file nothing else starts the indexer; asked at each focus, a write-protected file would start it
    # again and again
    from app.services import chores
    monkeypatch.setattr(chores, "_words_asked", set())
    assert chores._words_open("ja") and not chores._words_open("ja") and not chores._words_open("zh")
    monkeypatch.setattr(chores, "_words_asked", set())
    new_words.settle("ja", _pieces("それほど"), set())
    assert not chores._words_open("ja")


def test_the_line_names_its_words():
    from app.qt.strings import whole_words_known
    assert "14 words" in whole_words_known(list(new_words.PIECES)[:14]) and "…" in whole_words_known(["だから"] * 4)
    assert "…" not in whole_words_known(["だから", "一つ"]) and "だから now counts" in whole_words_known(["だから"])


# --- the learner's own ✓ from the JLPT page (KnownJlptWords.json) -------------------------------------------------- #
def _checks(*spelled):
    """The JLPT page's ✓ on each word, as it was given while the word had no key."""
    from app import jlpt
    from app.services import grammar_marks
    ids = [jlpt.mark_id(w) for w in jlpt.words() if w.word in spelled]
    assert len(ids) == len(spelled)
    grammar_marks.apply("ja", ids, True, grammar_marks.WORDS)


def _checked():
    from app.services import grammar_marks
    return {i.split("|")[0] for i in grammar_marks.known("ja", grammar_marks.WORDS)}


def test_a_check_from_the_jlpt_page_is_known_on_the_list_too_and_undo_leaves_it(files):
    # why: the learner said it themselves; the line's Undo takes back what Surasura concluded, never their word
    _checks("久しぶり", "誰か", "一つ", "いくつ")
    tuples = {("久しい", "ヒサシイ"), ("振り", "ブリ"), *_pieces("誰か", "それほど")}
    before = open(anki_sync._known_path("ja"), "rb").read()
    marked = new_words.settle("ja", tuples, set())
    assert marked == ["それほど"]                              # the line's words: the step's own alone
    assert _known() == {"食べる", "それほど", "久しぶり", "誰か", "一つ", "幾つ"}
    copies = [n for n in os.listdir(os.path.join(files, ".trash")) if n.startswith("KnownWord.")]
    assert [open(os.path.join(files, ".trash", n), "rb").read() for n in copies] == [before]      # one write, one copy
    new_words.undo("ja", marked, word_marks.apply)
    assert _known() == {"食べる", "久しぶり", "誰か", "一つ", "幾つ"} and _checked() == {"久しぶり", "誰か", "一つ", "いくつ"}


def test_a_check_that_would_make_another_word_known_stays_on_the_jlpt_page(files):
    # why: a known すみません makes 済む known, and よって 因る: words the learner never said they know
    _checks("すみません", "よって", "一日", "もう一度")        # (一日 is ついたち too; もう一度 has no key)
    assert new_words.settle("ja", {("ます", "マス")}, set()) == []
    assert _known() == {"食べる"} and _checked() == {"すみません", "よって", "一日", "もう一度"}


def test_a_checked_word_ignored_or_still_learning_stays_as_it_is(files):
    _checks("何でも", "いつでも")
    new_words.settle("ja", _pieces("何でも", "いつでも"), set(), {"何でも"})
    assert _known() == {"食べる"} and word_marks.states("ja", ["何でも", "いつでも"]) == {"何でも": "ignore", "いつでも": "learning"}


def test_a_run_stopped_midway_loses_no_check(files, monkeypatch):
    # why: only the step's own words are written down in settings.json: a ✓ read once and not marked would be gone
    # (誰か is known by its piece too: theirs all the same, never the step's to undo)
    _checks("久しぶり", "誰か")
    tuples = {("久しい", "ヒサシイ"), ("振り", "ブリ"), *_pieces("それほど", "誰か")}
    with monkeypatch.context() as m:                        # stopped after the words were written down, before the marks
        m.setattr(word_marks, "apply", lambda *_a, **_k: (_ for _ in ()).throw(KeyboardInterrupt()))
        with pytest.raises(KeyboardInterrupt):
            new_words.settle("ja", tuples, set())
    assert _known() == {"食べる"}
    with monkeypatch.context() as m:                        # ... then after the marks, before their record
        _keep_fails(m, 2)
        assert new_words.settle("ja", tuples, set()) is None
    assert {"久しぶり", "誰か", "それほど"} <= _known()
    assert new_words.settle("ja", tuples, {"久しぶり", "誰か", "それほど"}) == ["それほど"]


def test_checks_that_cant_be_read_leave_the_step_open(files):
    from app.services import grammar_marks
    _checks("久しぶり")
    with open(grammar_marks.path("ja", grammar_marks.WORDS), "wb") as f:
        f.write(b'{"version": 1, ')
    assert new_words.settle("ja", _pieces("それほど"), set()) is None
    assert new_words.is_open(settings_manager.load_settings(), "ja") and _known() == {"食べる"}


def test_every_checked_word_is_a_jlpt_key_and_its_pieces_are_all_it_makes_known(tmp_path):
    # why: a piece missing here is a word made known in silence; a key two words share would mark both
    from app import analyzer, jlpt
    analyzer.SANITIZE_JA = True
    tokenizer = analyzer.JapaneseTokenizer(library=False)
    path = tmp_path / "KnownWord.json"
    for word, pieces in new_words.CHECKED.items():
        rows = {(w.word, w.reading) for w in jlpt.words() if w.key is not None and w.key[0] == word}
        assert len(rows) == 1, (word, rows)
        path.write_text(json.dumps({"words": [{"dictForm": word, "knownStatus": "KNOWN"}]}), encoding="utf-8")
        tuples, lemmas = analyzer.load_known_words(str(path), tokenizer)
        made = {t for t in tuples if t[0] != word and (len(t[0]) > 1 or analyzer.single_kind(t) == 2)}
        assert word in lemmas and made == set(pieces), word
