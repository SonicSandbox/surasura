"""JOURNEY-STUDY-ORDER s2: the journey marks 順's unlocking words — a word 順 brings forward in Anki, to just before the
card whose sentence needs it (§17), stays where it is first met on the journey, so the page says why: *⇡ for <word>*.

Read from 順's own record of its last successful re-order (`undo.load_helpers`), at the render and through the door's
state answer when the record is newer — only while it was made from the page's plan; no 順, no record, a broken one or
another plan's: no marks, never an error. Real words (`tests/Test Resources`, through the page fixture), ja and zh.
"""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import journey_page_fixture as fx  # noqa: E402
from journey_page_edge import Edge, find_edge  # noqa: E402

from app import journey_render  # noqa: E402

needs_edge = pytest.mark.skipif(not find_edge(), reason="Edge isn't installed")
PLAN = "run-2026-12-16-a"


# --- the record, as the journey reads it ---------------------------------------------------------------------------- #
@pytest.fixture
def undo():
    from modules.junban import undo as junban_undo
    return junban_undo


@pytest.mark.parametrize("language,helps", [("ja", {"眼鏡": "散歩"}), ("zh", {"眼镜": "散步"})])
def test_the_render_reads_the_record_made_from_its_own_plan(undo, language, helps):
    undo.save_helpers(language, helps, PLAN)
    assert journey_render.helper_words(language, PLAN) == helps
    assert journey_render.helper_words(language, "another-plan") == {}     # a newer Generate's page: no old marks
    assert journey_render.helper_words(language, None) == {}               # no plan: nothing to tell them by


def test_no_record_a_broken_one_or_no_junban_marks_nothing(undo, monkeypatch):
    assert journey_render.helper_words("ja", PLAN) == {}                    # 順 never ran
    os.makedirs(os.path.dirname(undo.helpers_path("ja")), exist_ok=True)
    with open(undo.helpers_path("ja"), "w", encoding="utf-8") as f:
        f.write("{half a file")
    assert journey_render.helper_words("ja", PLAN) == {}
    assert journey_render.helps_door_state("ja", None, None) is None
    undo.save_helpers("ja", {"眼鏡": "散歩"}, PLAN)
    monkeypatch.setitem(sys.modules, "modules.junban.undo", None)          # 順 absent: the import fails
    monkeypatch.delattr(sys.modules["modules.junban"], "undo", raising=False)
    assert journey_render.helper_words("ja", PLAN) == {}
    assert journey_render.helps_door_state("ja", None, None) is None


def _plan_file(run):
    import gzip
    from app.path_utils import get_user_file
    os.makedirs(get_user_file("results"), exist_ok=True)
    with gzip.open(os.path.join(get_user_file("results"), journey_render.PLAN_FILE), "wb") as f:
        f.write((json.dumps({"run_signature": "run-1", "order_free_signature": run}) + "\n").encode("utf-8"))


def test_the_door_answers_only_when_the_record_is_newer_than_the_page(undo):
    _plan_file(PLAN)
    undo.save_helpers("ja", {"眼鏡": "散歩"}, PLAN)
    written = os.stat(undo.helpers_path("ja")).st_mtime_ns
    assert journey_render.helps_door_state("ja", None, None) == {"words": {"眼鏡": "散歩"}}
    assert journey_render.helps_door_state("ja", written - 1, None) == {"words": {"眼鏡": "散歩"}}
    assert journey_render.helps_door_state("ja", written, None) is None     # the page already has it
    _plan_file("a-newer-plan")                                              # a Generate since: the marks go
    assert journey_render.helps_door_state("ja", None, None) == {"words": {}}
    from app.services import journey_door
    assert journey_door.READERS["helps"] == ("app.journey_render", "helps_door_state")


def test_the_plans_stamp_is_the_plan_files_header(tmp_path):
    import gzip
    assert journey_render.plan_run(str(tmp_path)) is None
    with gzip.open(os.path.join(str(tmp_path), journey_render.PLAN_FILE), "wb") as f:
        f.write((json.dumps({"run_signature": "run-1", "order_free_signature": PLAN}) + "\n{\"rows\": []}\n")
                .encode("utf-8"))
    assert journey_render.plan_run(str(tmp_path)) == PLAN                   # order-free: a redraw's = a Generate's
    assert journey_render.plan_run(str(tmp_path), "run_signature") == "run-1"


# --- the page ------------------------------------------------------------------------------------------------------- #
def _url(path):
    return "file:///" + path.replace("\\", "/")


def _first_two_words(parts):
    """The first unwatched episode's first two words (the page opens on the first), as met."""
    head = parts["head"]
    e = next(e for e in head["eps"] if not (e[10] & 1) and e[7] >= 2)
    words = {}
    for chunk in parts["chunks"]:
        for k, w in enumerate(chunk["w"]):
            words[chunk["w0"] + k] = w[0]
    return words[e[8]], words[e[8] + 1]


@needs_edge
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_pulled_word_shows_the_word_it_helps_and_a_kept_word_shows_nothing(tmp_path, lang):
    base = fx.build(lang, 30)
    pulled, kept = _first_two_words(base)
    helped = "散歩" if lang == "ja" else "散步"
    parts = fx.build(lang, 30, helps={pulled: helped})
    path = os.path.join(str(tmp_path), f"helps-{lang}.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(parts))
    with Edge() as e:
        e.open(_url(path), seconds=30)
        e.evaluate("localStorage.clear()")
        assert e.open(_url(path), seconds=30)
        mark = lambda: e.evaluate("(document.querySelector('#stage .hp') || {}).textContent || ''")   # noqa: E731
        tip = e.evaluate("(document.querySelector('#stage .hp') || {dataset: {}}).dataset.tip || ''")
        on_pulled = (e.evaluate("window.__J.wordNow(window.__J.curWordId())[0]"), mark())
        e.evaluate("window.__J.step(1)")
        on_kept = (e.evaluate("window.__J.wordNow(window.__J.curWordId())[0]"), mark())
        e.evaluate("window.__J.step(-1)")
        # the door: 順 re-ordered again since, from another plan (a newer Generate): this page's marks go
        e.evaluate("window.__J_FAKE_DOOR = async (route) => route === 'state' ? { ok: true, at: Date.now(), "
                   "helps: { words: {} } } : { ok: false, kind: 'not_yet' }")
        e.evaluate("window.__J.readState()")
        after_other = mark()
        # and from this page's plan again: back
        e.evaluate("window.__J_FAKE_DOOR = async (route) => route === 'state' ? { ok: true, at: Date.now(), "
                   "helps: { words: { %s: '%s' } } } : { ok: false, kind: 'not_yet' }"
                   % (json.dumps(pulled), helped))
        e.evaluate("window.__J.readState()")
        after_same = mark()
        errs = e.errors()
    assert not errs, errs
    assert on_pulled == (pulled, f"⇡ for {helped}"), on_pulled
    assert helped in tip and "Anki" in tip, tip
    assert on_kept == (kept, ""), on_kept                  # the next word, not brought forward: no mark
    assert after_other == "" and after_same == f"⇡ for {helped}", (after_other, after_same)


@needs_edge
def test_no_helps_in_the_head_no_marks_and_nothing_breaks(tmp_path):
    path = os.path.join(str(tmp_path), "plain.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(fx.build("ja", 30)))
    with Edge() as e:
        assert e.open(_url(path), seconds=30)
        e.evaluate("window.__J.step(1)")
        marks = e.evaluate("document.querySelectorAll('.hp').length")
        errs = e.errors()
    assert not errs, errs
    assert marks == 0
