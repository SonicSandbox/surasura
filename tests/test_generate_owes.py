"""A ✓ (or ⊘) taken back before a Generate has run owes none (GENERATE-OWES): the known words and the Ignore list sign
as the last run signed them while they hold what it read (`token_index.RUN_LISTS_META`).

What a wrong answer would cost: a list made from a word since taken back that stays as it is, because the files look like
the last run's again (a mark that came while a run read them, a run cut off, a sync in between, Anki re-ordered by it).
One real Generate per language on the plan file's small Japanese and Chinese libraries.
"""
import base64
import gzip
import json
import os
import re

import pytest

from app import analyzer, anki_sync, library_store as ls, path_utils, token_index
from app.services import journey as J, word_lists, word_marks
from tests import services_helpers as h
from tests.test_journey_cutover import _page
from tests.test_journey_waits import _baseline, _trigger

NEW = {"ja": "灯台守", "zh": "灯塔"}       # in neither library's lists
LISTS = ("priority_learning_list.csv", "progressive_learning_list.csv")


@pytest.fixture(params=["ja", "zh"])
def made(request, monkeypatch):
    # (the child run's own token store, not the in-process tests' one)
    monkeypatch.setattr(token_index, "store_path_for",
                        lambda language: os.path.join(h.root(), "index", f"token_store_{language}.db"))
    word_lists._BACKED_UP.clear()
    word_marks._UNDO.clear()
    path = anki_sync._known_path(request.param)
    store, settings, root, controller = _baseline(request.param)
    with open(path, encoding="utf-8-sig") as f:             # (as the app writes it: the shape a ✓ leaves)
        data = json.load(f)
    anki_sync._atomic_write_bytes(path, json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))
    _generate(controller, settings, request.param)
    assert _current(settings, request.param)
    yield request.param, settings, controller
    store.close()
    word_marks._UNDO.clear()


def _generate(controller, settings, language):
    from app.services import generate as G
    run = controller.request(language, settings=settings, quiet=True)
    assert h.until(lambda: run.done and controller.state().state in (G.CURRENT, G.FAILED) and controller._run is None, 300)
    assert controller.state().state == G.CURRENT


def _current(settings, language):
    from app import run_args
    return analyzer.journey_is_current(run_args.analyzer_args(settings, language), language) is True


def _files(language):
    folder = path_utils.get_user_files_path(language)
    return os.path.join(folder, "KnownWord.json"), os.path.join(folder, "IgnoreList.txt"), "asis"


def _lists():
    out = []
    for name in LISTS:
        with open(os.path.join(path_utils.get_user_file("results"), name), "rb") as f:
            out.append(f.read())
    return out


def _row(language):
    return token_index.read_meta_text(language, token_index.RUN_LISTS_META)


@pytest.mark.parametrize("mark", ["known", "ignore"])
def test_a_mark_taken_back_owes_nothing_and_one_that_stands_does(made, mark):
    language, settings, controller = made
    before = _lists()
    done = word_marks.apply(language, [(NEW[language], mark)])
    assert done.done and not _current(settings, language), "a mark that stands owes its Generate"
    assert J.moved_state(settings, language) is None
    assert word_marks.undo(language, done.undo_id).done
    assert _current(settings, language), "taken back: nothing is owed"
    store = token_index.open_store(language)                # ... and the list is the one a full Generate gives
    store.set_meta("last_run_signature", "")
    store.close()
    assert not _current(settings, language)
    _generate(controller, settings, language)
    assert _lists() == before and _current(settings, language)


def test_the_page_redrawn_after_it_still_knows_the_known_words(made):
    # a ✓, its Undo, then a move: the quick redraw, whose page looks the known words up by the file's new time
    from app import journey_render
    language, settings, _controller = made
    known = anki_sync._known_path(language)
    words = journey_render._known_terms(language)
    word_marks.undo(language, word_marks.apply(language, [(NEW[language], "known")]).undo_id)
    assert words and journey_render._known_terms(language) == []
    store = token_index.open_store(language)
    try:
        args = analyzer.parse_analysis_args(["--language", language])
        analyzer._known_again(store, language, known, token_index.known_signature(known), "asis", args, settings)
    finally:
        store.close()
        analyzer.names.let_go_library_tables()
    assert journey_render._known_terms(language) == words


def _page_data():
    """{block: its data} of the page: the words, their meanings, the kanji with a known word each (Japanese)."""
    blocks = re.findall(r'<script type="application/gzip-base64" id="(j-[^"]+)">(.*?)</script>', _page(h.root()))
    return {name: gzip.decompress(base64.b64decode(blob)).decode("utf-8") for name, blob in blocks}


def _run(controller, settings, language, *more):
    from app import run_args
    from app.services import generate as G
    argv = run_args.analyzer_args(settings, language, opens=False) + [G.PROGRESS_FLAG, *more]
    run = controller.request(language, settings=settings, argv=argv, quiet=True)
    assert h.until(lambda: run.done and controller.state().state in (G.CURRENT, G.FAILED) and controller._run is None, 300)
    assert controller.state().state == G.CURRENT


def test_a_whole_redraw_after_it_writes_the_page_a_generate_writes(made):
    # a ✓, its Undo, then a title moved: what is owed is the quick redraw alone, the known word beside each kanji
    # and all (the page looks them up by the file's new time: without them it is drawn poorer, and nothing says so)
    language, settings, controller = made
    plan = J.plan_file()
    was = os.stat(plan).st_mtime_ns
    word_marks.undo(language, word_marks.apply(language, [(NEW[language], "known")]).undo_id)
    store = ls.open_store(language, path_utils.get_data_path(language), path_utils.get_user_files_path(language))
    try:
        _trigger("move", store, settings, h.root(), language)
    finally:
        store.close()
    assert J.moved_state(settings, language) == "owed", "only the order moved"
    _run(controller, settings, language, J.REDRAW_ARG)
    assert os.stat(plan).st_mtime_ns == was, "redrawn from the plan, no Generate"
    assert J.moved_state(settings, language) == "drawn" and _row(language), "and nothing more is owed"
    redrawn = _page_data()
    store = token_index.open_store(language)
    store.set_meta("last_run_signature", "")
    store.close()
    _run(controller, settings, language)
    assert os.stat(plan).st_mtime_ns != was
    assert redrawn and redrawn == _page_data()


def test_a_mark_taken_back_while_the_run_reads_the_library_never_lends_its_words(made, monkeypatch):
    # the ✓'s words are kept by the indexer under the ✓'s own time; the Undo lands after the run began and before it is
    # signed: it signs as the last run, so it must read the words under that very time, never the ✓'s
    language, settings, _controller = made
    from app import run_args
    done = word_marks.apply(language, [(NEW[language], "known")])
    real, asked = analyzer.prepare_library, []

    def undone_meanwhile(*args, **kw):
        out = real(*args, **kw)
        assert word_marks.undo(language, done.undo_id).done
        return out

    def read(_store, known_file, known_sig, *_a, **_kw):
        asked.append((known_sig, token_index.known_signature(known_file, "asis")))
        raise KeyboardInterrupt                             # (what it reads them as is the answer: no more of the run)
    monkeypatch.setattr(analyzer, "prepare_library", undone_meanwhile)
    monkeypatch.setattr(analyzer, "read_known_words", read)
    monkeypatch.setenv("SURASURA_FORCE_RUN", "1")
    monkeypatch.setattr("sys.argv", run_args.analyzer_args(settings, language, opens=False))
    with pytest.raises(KeyboardInterrupt):
        analyzer.main()
    assert asked and asked[0][0] == asked[0][1]


@pytest.mark.parametrize("lands", [False, True])
def test_new_arrivals_keeps_no_figure_of_a_view_a_mark_landed_in(made, monkeypatch, lands):
    # its figures are kept on disk under the last run's own key: a ✓ read into one would be shown again after its Undo
    from app import arrival_figures, arrivals_worker
    language, _settings, _controller = made
    monkeypatch.setattr(analyzer, "RESULTS_DIR", path_utils.get_user_file("results"))
    worker = arrivals_worker.Worker(language)
    build, done = worker._build, []

    def built(plan, fresh=False):
        warm = build(plan, fresh)
        if lands and not done:
            done.append(word_marks.apply(language, [(NEW[language], "known")]))
        return warm
    monkeypatch.setattr(worker, "_build", built)
    warm = worker.current()
    fits = arrival_figures.fits_of(worker.plan_stat, warm["parts"])
    if not lands:
        assert worker.plan_stat is not None and warm["parts"] is not None
        assert fits == arrival_figures.fits(language), "kept, and found again at the next open"
        return
    assert fits is None
    word_marks.undo(language, done[0].undo_id)
    again = worker.current()
    assert again is not warm, "and the view is read again"
    assert arrival_figures.fits_of(worker.plan_stat, again["parts"]) == arrival_figures.fits(language) is not None


def test_another_word_that_came_between_is_still_owed(made):
    language, settings, _controller = made
    done = word_marks.apply(language, [(NEW[language], "known")])
    path = anki_sync._known_path(language)
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    data["words"].insert(0, anki_sync._entry("山猫" if language == "ja" else "百草园", 1740000000001, language,
                                             "2026-12-31T12:00:00"))
    anki_sync._atomic_write_bytes(path, json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))
    assert word_marks.undo(language, done.undo_id).done
    assert not _current(settings, language)


def test_a_run_lets_its_row_go_first_and_keeps_it_only_when_neither_file_moved(made):
    language, settings, _controller = made
    kept, files = json.loads(_row(language)), _files(language)
    signed = [was for was, _d in kept]
    store = token_index.open_store(language)
    try:
        run = token_index.RunLists(store, *files)
        run.let_go()
        assert not _row(language), "a run cut off from here on leaves no row"
        done = word_marks.apply(language, [(NEW[language], "known")])       # the run may have read this ✓
        run.keep(signed)
        assert not _row(language)
        word_marks.undo(language, done.undo_id)
        run.keep(signed)
        assert not _row(language), "the file holds the same again, but it moved under the run"
    finally:
        store.close()
    assert not _current(settings, language), "so its Generate is owed, as before"


def test_a_re_order_made_from_the_mark_owes_the_generate_again(made):
    language, settings, _controller = made
    from modules.junban import reposition
    now = dict(settings, target_language=language)
    words = reposition._words_of_the_list(now)
    assert words is not None
    reposition._owe_the_list(now, words)
    assert _row(language), "a re-order from the list's own words owes nothing"
    done = word_marks.apply(language, [(NEW[language], "known")])
    reposition._owe_the_list(now, words)                    # the ✓ landed while it was placing the cards
    word_marks.undo(language, done.undo_id)
    assert not _row(language) and not _current(settings, language)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_first_mark_taken_back_leaves_files_that_read_as_none(language, tmp_path):
    known, ignore = str(tmp_path / "KnownWord.json"), str(tmp_path / "IgnoreList.txt")
    none = token_index._lists_read(known, ignore, "asis")[1]
    with open(known, "w", encoding="utf-8") as f:
        json.dump(anki_sync._fresh_file([]), f)
    with open(ignore, "w", encoding="utf-8") as f:
        f.write(word_lists.HEADERS["ignore"] + "\n")
    assert token_index._lists_read(known, ignore, "asis")[1] == none
    assert token_index._lists_read(known, ignore, "t")[1][0] != none[0], "another Chinese script reads anew"
    with open(ignore, "a", encoding="utf-8") as f:
        f.write(NEW[language] + "\n")
    assert token_index._lists_read(known, ignore, "asis")[1][1] != none[1]


def test_a_file_that_moves_while_it_is_read_is_never_the_runs(monkeypatch, tmp_path):
    known, ignore = str(tmp_path / "KnownWord.json"), str(tmp_path / "IgnoreList.txt")
    with open(known, "w", encoding="utf-8") as f:
        json.dump(anki_sync._fresh_file([]), f)
    stats = [token_index.lists_stat(known, ignore), ["moved", None]]
    monkeypatch.setattr(token_index, "lists_stat", lambda *_a: stats.pop(0))
    assert token_index._lists_read(known, ignore, "asis") is None
