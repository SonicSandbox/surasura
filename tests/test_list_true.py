"""LIST-TRUE: the list on disk is the library's as it stands — with no word to learn, after a watched mark is taken
back, after a word is marked.

What these prove, on real text (short passages of everyday Japanese and Chinese, and RP-2's two libraries):

  - a Generate that finds no word to learn writes the priority list empty, its header alone, as it does the progressive
    one: before, the file kept the last run's words — every ignored word came back in an export, in Chinese the
    Japanese ones after a language switch — and a first Generate with nothing to list was never current;
  - *Spoilers* on, *Keep studying* on, a watched mark taken back: the sentences of that episode leave the list. The
    window saw it, the run and surasura-cli's status didn't: one question now (`analyzer.drawn_as_now`);
  - with the token store out of reach, a Chinese file is split into words once a run, not twice, for the same lists;
  - a word marked known or ignored: the list worked out again from the plan is not the list a Generate writes, so a
    Generate it is. Kept here so the shortcut is not tried again by mistake.
"""
import csv
import os
import sqlite3
from pathlib import Path
from unittest.mock import patch

import pytest

from app import analyzer, exports, plan_engine, plan_rules, run_args
from app.services import word_marks
from tests import plan_file_cases as cases

LANGUAGES = ("ja", "zh")
# Two short books a language: 利用 stands inside 利用者, 商店 stands on its own (§ a mark, below)
BOOKS = {"ja": ("図書館の利用者は静かにしてください。毎日ここを利用します。毎日本を借ります。",
                "利用者は誰でも図書館で本を借りられます。利用者の皆さん、本は大切にしてください。"),
         "zh": ("我昨天在商店买了一本书。商店每天都开门。", "我们一起去商店买水果。今天商店关门了。")}
NOTHING = "--min-freq=99999"        # a cut-off no word of the books reaches
REUSED = "reusing existing results"


def _root():
    return Path(os.environ["SURASURA_TEST_ROOT"])


def _books(language):
    folder = _root() / "data" / language / "HighPriority"
    folder.mkdir(parents=True)
    (_root() / "User Files" / language).mkdir(parents=True)
    (_root() / "results").mkdir(exist_ok=True)
    for n, text in enumerate(BOOKS[language]):
        (folder / f"{n}.txt").write_text(text, encoding="utf-8")


def _argv(language, *flags):
    return ["analyzer.py", f"--language={language}", "--no-open", *(flags or ("--min-freq=1",))]


def _generate(language, *flags):
    """One run in this process, as the command line starts it."""
    results = _root() / "results"
    with patch("app.analyzer.RESULTS_DIR", str(results)), \
         patch("app.analyzer.OUTPUT_CSV", str(results / "priority_learning_list.csv")), \
         patch("app.analyzer.OUTPUT_STATS", str(results / "file_statistics.txt")), \
         patch("app.analyzer.OUTPUT_PROGRESSIVE", str(results / "progressive_learning_list.csv")), \
         patch("sys.argv", _argv(language, *flags)):
        assert not analyzer.main()


def _list(kind="priority"):
    """(its header, its rows) as the file holds them."""
    with open(_root() / "results" / f"{kind}_learning_list.csv", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        return tuple(reader.fieldnames), rows


def _words(kind="priority"):
    return [row["Word"] for row in _list(kind)[1]]


def _exported(language, tmp_path):
    """What each export of the list hands the learner -> [(kind, entries)]; a refused one writes no file."""
    out, tmp_path = [], tmp_path / f"exports-{len(os.listdir(tmp_path))}"
    tmp_path.mkdir()
    for n, export in enumerate((lambda at: exports.frequency_list(language, "migaku", at),
                                lambda at: exports.frequency_list(language, "yomitan", at),
                                lambda at: exports.frequency_list(language, "txt", at),
                                lambda at: exports.sentence_list(language, at))):
        at = tmp_path / f"{language}-{n}"
        got = export(str(at))
        assert at.exists() == (got.kind == "done")
        out.append((got.kind, got.count))
    return out


# --- an empty list is written empty ------------------------------------------------------------------------------------ #

@pytest.mark.parametrize("language", LANGUAGES)
def test_every_word_ignored_empties_the_list_and_every_reader_of_it(language, tmp_path, capsys):
    # Why: a learner who ignored every word of a small library got all of them back in the exported list, in the old
    # order, and the next Generate reused that file.
    from app import anki_match
    from app.arrivals_worker import Worker
    from app.cli import verbs
    _books(language)
    _generate(language)
    header, rows = _list()
    assert rows and [c for c in header if not c.startswith(("Context ", "Src "))] == list(analyzer.PRIORITY_HEAD), \
        "the empty list's header is a written one's, but the sentences"
    assert {kind for kind, _count in _exported(language, tmp_path)} == {"done"}
    assert word_marks.apply(language, [(row["Word"], "ignore") for row in rows]).done
    _generate(language)
    assert "No unknown words found!" in capsys.readouterr().out
    assert _list() == (analyzer.PRIORITY_HEAD, []) and _list("progressive") == (analyzer.PROGRESSIVE_HEAD, [])
    assert _exported(language, tmp_path) == [("no data", 0)] * 4, "nothing to export, no file made"
    path = str(_root() / "results" / "priority_learning_list.csv")
    assert not anki_match.build_index(path, language=language).rank_of, "Junban ranks no card by it"
    assert verbs._listed(type("Args", (), {"wait": 5})(), language) == {}, "Connect and surasura-cli: a list of no words"
    with patch("app.analyzer.RESULTS_DIR", str(_root() / "results")):
        assert Worker._listed(object.__new__(Worker)) == {}, "New arrivals ranks nothing by it"
    assert analyzer.journey_is_current(_argv(language), language) is True
    _generate(language)
    assert REUSED in capsys.readouterr().out and _words() == []


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_first_generate_with_nothing_to_list_is_finished_and_kept(language, capsys):
    # Why: with no list file at all the run was never current: every look at the journey owed it a whole Generate again.
    _books(language)
    _generate(language, NOTHING)
    assert _list() == (analyzer.PRIORITY_HEAD, [])
    assert analyzer.journey_is_current(_argv(language, NOTHING), language) is True
    assert analyzer.journey_check(_argv(language, NOTHING), language) is True
    capsys.readouterr()
    _generate(language, NOTHING)
    assert REUSED in capsys.readouterr().out


def test_an_empty_list_never_holds_the_other_languages_words(tmp_path):
    # Why: Japanese Generated, then Chinese with no word often enough: the Chinese export was the Japanese list.
    _books("ja")
    _books("zh")
    _generate("ja")
    assert _words()
    _generate("zh", NOTHING)
    assert _words() == [] and _exported("zh", tmp_path) == [("no data", 0)] * 4


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_stale_list_signed_before_this_revision_is_drawn_once_more(language, monkeypatch):
    # Why: the wrong pair is on a learner's disk already, signed as finished; only the engine's revision tells it apart.
    revision = analyzer.ENGINE_REVISION
    monkeypatch.setattr(analyzer, "ENGINE_REVISION", 78)
    _books(language)
    _generate(language)
    path = _root() / "results" / "priority_learning_list.csv"
    kept = path.read_bytes()
    _generate(language, NOTHING)
    path.write_bytes(kept)                                          # what revision 78 left beside its own stamp
    assert analyzer.journey_is_current(_argv(language, NOTHING), language) is True
    monkeypatch.setattr(analyzer, "ENGINE_REVISION", revision)
    assert revision > 78 and analyzer.journey_is_current(_argv(language, NOTHING), language) is False
    _generate(language, NOTHING)
    assert _words() == [] and analyzer.journey_is_current(_argv(language, NOTHING), language) is True


# --- a watched mark taken back leaves no sentence behind ------------------------------------------------------------------ #

@pytest.fixture(params=LANGUAGES)
def studied(request, tmp_path_factory, monkeypatch):
    """RP-2's library Generated with *Spoilers: None* and nothing watched, *Keep studying watched episodes* on: a
    watched mark moves no file out of the count, only which sentences may be shown. -> (language, root, store)"""
    from app import library_store
    from app.path_utils import get_data_path, get_user_files_path
    language = request.param
    settings = {"target_language": language, "logic": {"spoilers": "none"}}
    root = cases.kept_library(tmp_path_factory, f"rp2-{language}", monkeypatch, settings,
                              run_args.analyzer_args(settings, language, headless=True)[1:])
    # (this process reads the run's own token store, not the one conftest sets a test apart with)
    monkeypatch.setattr("app.token_index.store_path_for",
                        lambda of: os.path.join(root, "index", f"token_store_{of}.db"))
    store = library_store.open_store(language, get_data_path(language), get_user_files_path(language))
    store.set_library_options(keep_watched=True)
    yield language, root, store
    store.close()


def _settings():
    from app import settings_manager
    return settings_manager.load_settings()


def _run(root, language, *flags):
    return cases.generate(root, f"rp2-{language}",
                          argv=run_args.analyzer_args(_settings(), language, headless=True)[1:] + list(flags))


def _shown():
    """How many of the list's words show a sentence."""
    return sum(bool(row.get("Context 1")) for row in _list()[1])


def _answers(language):
    """(the window's answer, surasura-cli status's, what the journey's keeper would ask for)"""
    from app.services import journey
    argv = run_args.analyzer_args(_settings(), language, headless=True)
    return (analyzer.journey_is_current(argv, language), analyzer.journey_check(argv, language),
            journey.moved_state(_settings(), language))


@pytest.mark.parametrize("moved", [False, True], ids=["the Generate's order", "an order redrawn since"])
def test_a_watched_mark_taken_back_takes_its_sentences_off_the_list(studied, moved):
    # Why: the run said "reusing existing results" and kept the sentences of an episode the learner had just said they
    # hadn't seen; the window saw it was owed, so the keeper asked again at every look, for nothing. An order redrawn
    # since the Generate has another signature than the run's stamp: the same answer there.
    language, root, store = studied
    if moved:
        assert store.move([store.ids("now")[-1]], "now", before_id=store.ids("now")[0]) is not None
        assert "Redrew the journey" in _run(root, language, "--from-plan")
    settled = "drawn" if moved else None
    assert _answers(language) == (True, True, settled) and _shown() == 0, "nothing watched: no sentence is safe"
    seen = store.ids("now")[:3]
    store.set_watched(seen)
    assert _answers(language) == (False, False, "owed")
    assert "Redrew the journey" in _run(root, language, "--from-plan")
    assert _answers(language) == (True, True, settled) and _shown() > 0, "the watched episodes' sentences"
    before = _words()
    store.set_watched(seen, False)
    assert _answers(language) == (False, False, "owed"), "one question, one answer"
    out = _run(root, language, "--from-plan")
    assert "Redrew the journey" in out and REUSED not in out
    assert _shown() == 0 and _words() == before, "no sentence stays; the words and their order do"
    assert _answers(language) == (True, True, settled), "drawn once: nothing is owed at the next look"
    assert REUSED in _run(root, language, "--from-plan"), "nothing changed since: reused, as ever"


def test_generate_pressed_after_a_mark_is_taken_back_redraws_too(studied):
    # Why: the button's own run carries no `--from-plan`: it reused the old sentences as well.
    language, root, store = studied
    seen = store.ids("now")[:3]
    store.set_watched(seen)
    assert "Redrew the journey" in _run(root, language) and _shown() > 0
    store.set_watched(seen, False)
    out = _run(root, language)
    assert "Redrew the journey" in out and REUSED not in out and _shown() == 0


def test_the_command_lines_look_at_spoilers_opens_every_store_read_only(studied, monkeypatch):
    # Why: `status` writes nothing, whatever it asks: the library store's own open may add an index or a column.
    language, _root_, store = studied
    store.set_watched(store.ids("now")[:3])
    opened, connect = [], sqlite3.connect

    def seen(database, *args, **kwargs):
        opened.append(str(database))
        return connect(database, *args, **kwargs)
    argv = run_args.analyzer_args(_settings(), language, headless=True)
    monkeypatch.setattr(sqlite3, "connect", seen)
    assert analyzer.journey_check(argv, language) is False
    libraries = [path for path in opened if "library" in os.path.basename(path)]
    assert len(libraries) >= 2, opened
    assert all("mode=ro" in path for path in opened if ".db" in path), opened


def test_a_store_that_isnt_there_reads_as_no_file_let_in(monkeypatch):
    # Why (missing dependency): with no library store nothing is known as watched, to the window and to `status` alike.
    settings = {"logic": {"spoilers": "none"}}
    drawn = {"spoil": analyzer.spoil_stamp(frozenset())}
    for language in LANGUAGES:
        for read_only in (False, True):
            assert analyzer.spoil_drawn(language, drawn, settings, read_only) is True
            assert analyzer.spoil_drawn(language, {}, settings, read_only) is False


# --- the token store out of reach -------------------------------------------------------------------------------------- #

@pytest.mark.parametrize("language, reads", [("zh", 1), ("ja", 2)])
def test_with_the_token_store_out_of_reach_no_file_is_split_for_a_count_nothing_reads(language, reads, monkeypatch):
    # Why: a locked or damaged token store costs a learner time, never words; the time was a count of the whole library
    # only the retired shortlists read. (Japanese keeps its own first pass: the one-kanji words' uses as pieces.)
    from app import token_index
    _books(language)
    _generate(language)
    whole = {kind: _list(kind) for kind in ("priority", "progressive")}
    assert whole["priority"][1]
    split, real = [], analyzer.file_sentences

    def out_of_reach(*_args, **_kwargs):
        raise OSError("the token store can't be opened")

    def counted(store, tokenizer, path, *rest):
        assert store is None
        split.append(os.path.basename(path))
        return real(store, tokenizer, path, *rest)
    monkeypatch.setattr(token_index, "open_store", out_of_reach)
    monkeypatch.setattr(analyzer, "file_sentences", counted)
    _generate(language)
    assert sorted(split) == sorted(["0.txt", "1.txt"] * reads)
    assert {kind: _list(kind) for kind in whole} == whole, "the same words, scores, order and sentences"


# --- a marked word: the Generate's list, never one worked out from the plan ------------------------------------------- #

def _pass_rows(result):
    return [(row["Word"], row["Baseline %"]) for row in result.progressive]


@pytest.mark.parametrize("mark", ["known", "ignore"])
@pytest.mark.parametrize("language, term", [("ja", "利用"), ("zh", "商店")])
def test_a_marked_words_list_is_the_generates_and_the_plan_alone_gives_another(language, term, mark, monkeypatch):
    # Why: the plan has every word's uses, so taking the marked word out of it looks like the next list in no time. It
    # isn't: 利用者's uses were priced against 利用 not known (it would stand first; it is sixth), and each file's
    # starting share still counts 商店 as unknown (0 %, where it is 16.67 %).
    _books(language)
    _generate(language)
    plan = str(_root() / "results" / analyzer.PLAN_FILE)
    engine = plan_engine.Engine(plan_engine.load(plan, trusted=True))
    assert term in _words()
    word_marks.apply(language, [(term, mark)])
    assert word_marks.marks(language) == {term: mark}
    engine.leave_out({term})
    whole = plan_rules.progressive_pass
    with monkeypatch.context() as m:        # the marked word learned before the first file
        m.setattr(plan_rules, "progressive_pass",
                  lambda files, known, lemmas, *rest: whole(files, known, lemmas | {term}, *rest))
        quick = engine.result()
    _generate(language, "--min-freq=1", "--from-plan")              # what the journey's keeper asks for
    header, rows = _list()
    truth = plan_engine.Engine(plan_engine.load(plan, trusted=True)).result()
    assert [(r["Word"], int(r["Score"])) for r in rows] == [(r["Word"], r["Score"]) for r in truth.priority]
    assert [(r["Word"], float(r["Baseline %"])) for r in _list("progressive")[1]] == _pass_rows(truth), \
        "a word marked since the plan is a Generate: the lists are its own plan's"
    assert term not in _words() and {r["Word"] for r in quick.priority} == set(_words()), "both leave the word out"
    place = lambda result, word: [r["Word"] for r in result.priority].index(word) + 1       # noqa: E731
    score = lambda result, word: next(r["Score"] for r in result.priority if r["Word"] == word)     # noqa: E731
    if language == "ja":
        assert (place(truth, "利用者"), score(truth, "利用者")) == (6, 15)
        assert (place(quick, "利用者"), score(quick, "利用者")) == (1, 30)
        assert (truth.progressive[0]["Baseline %"], quick.progressive[0]["Baseline %"]) == (40.0, 35.0)
    else:
        assert [(r["Word"], r["Score"]) for r in truth.priority] == [(r["Word"], r["Score"]) for r in quick.priority]
        assert (truth.progressive[0]["Baseline %"], quick.progressive[0]["Baseline %"]) == (16.67, 0.0)


# --- the window's one-read press beside the empty list, and the first runs after an update ------------------------------- #

def test_the_last_word_marked_empties_the_list_and_its_undo_brings_it_back_with_spoilers_on(studied, tmp_path):
    # Why: the press hands its own parse of the known words on, and the list is written empty now: an Undo the
    # Generate didn't see would leave a learner with no list at all.
    from tests.test_mark_fast import Window
    language, root, store = studied
    store.set_watched(store.ids("now"))
    window = Window(language)
    _run(root, language)
    last = next(row["Word"] for row in _list()[1] if row.get("Context 1"))      # (a watched episode's sentence on it)
    for _ in range(4):                                              # (words the list held back come up as it empties)
        others = [w for w in _words() if w != last]
        if not others:
            break
        assert window.mark_words(language, [(w, "known") for w in others]).error is None
        _run(root, language)
    assert _words() == [last] and _shown() == 1 and {kind for kind, _n in _exported(language, tmp_path)} == {"done"}
    pressed = window.mark_words(language, [(last, "known")])
    assert _answers(language) == (False, False, None), "a mark is no move: a Generate is owed"
    _run(root, language)
    assert _words() == [] and _exported(language, tmp_path) == [("no data", 0)] * 4
    assert _answers(language) == (True, True, None) and REUSED in _run(root, language), "empty, and finished"
    assert window.undo_marks(language, pressed.undo_id).done == [(last, "known", None)]
    assert _answers(language) == (False, False, None)
    _run(root, language)
    assert _words() == [last] and _shown() == 1
    assert {kind for kind, _n in _exported(language, tmp_path)} == {"done"} and _answers(language) == (True, True, None)


@pytest.mark.parametrize("language", LANGUAGES)
def test_an_update_to_this_revision_costs_one_generate_and_splits_no_file_again(language, monkeypatch, capsys):
    # Why: a second Generate, or the whole library read anew, would hold every learner up at the update.
    revision, split = analyzer.ENGINE_REVISION, []
    monkeypatch.setattr(analyzer, "ENGINE_REVISION", 78)
    _books(language)
    _generate(language)
    before = _words()
    monkeypatch.setattr(analyzer, "ENGINE_REVISION", revision)
    for cls in (analyzer.JapaneseTokenizer, analyzer.ChineseTokenizer):
        monkeypatch.setattr(cls, "tokenize_sentences", lambda *a, _was=cls.tokenize_sentences, **k: (split.append(a), _was(*a, **k))[1])
    assert analyzer.journey_is_current(_argv(language), language) is False
    capsys.readouterr()
    _generate(language)
    assert REUSED not in capsys.readouterr().out and split == [] and _words() == before
    assert analyzer.journey_is_current(_argv(language), language) is True
    _generate(language)
    assert REUSED in capsys.readouterr().out
