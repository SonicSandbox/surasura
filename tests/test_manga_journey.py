"""M2 (05-manga-mokuro.md): in the journey, a line from a manga part shows its page after its source's name (*Vol 03 ·
p.42*): the line found in its part's text with whitespace ignored, its page the last of the part's `page_starts` at or
before it. Found on two pages, or not found: no page, never a wrong one. The volumes are built from the repository's
own lines (tests/test_manga_mokuro.py's), taken in by a real look.
"""
import gzip
import json
import os
from unittest.mock import patch

import pytest

from app import journey_render as jr
from app import static_html_generator as gen
from tests.test_manga_mokuro import _JA, _ZH, _block, _mokuro, _page
from tests.test_sources_scan import _drive, _empty, _fresh_module_state, _look  # noqa: F401

VOLUME = {"ja": "星の歌 第03巻", "zh": "灯下书简 第03卷"}


def _volume(language, n=45, said=None, blank_start=0):
    """A volume of `n` pages, `said` {page: [lines]} (the others blank), taken in by a look -> its parts' rel paths."""
    store, data_dir = _empty(language)
    src = _drive("Manga")
    said = {p: list(x) for p, x in (said or {}).items()}
    said[min(said)] += (_JA if language == "ja" else _ZH)[6:]   # enough of the script for the language rule (K6)
    pages = [_page(*[_block(x) for x in said.get(p, ())], n=p) for p in range(1, n + 1)]
    _mokuro(os.path.join(src, VOLUME[language] + ".mokuro"), pages)
    with store:
        _look(store, language, store.add_source(src), first=True)
        rels = [r for (r,) in store.conn.execute("SELECT rel_path FROM items ORDER BY id")]
    return rels


def _render(tmp_path, language, shown, facts=None):
    """The journey's render of one word a line of `shown` [(line, its source's rel path)], the store read as the
    window's render reads it (`facts` None) -> {line text: the line as its chunk carries it}."""
    results = tmp_path / "results"
    results.mkdir(parents=True, exist_ok=True)
    words, rows = [], []
    for n, (line, rel) in enumerate(shown, 1):
        word = next(line[i:i + 2] for i in range(len(line) - 1) if line[i:i + 2].strip() and line[i:i + 2] not in words)
        words.append(word)
        rows.append({"Sequence": n, "Source File": rel.rsplit("/", 1)[-1], "Source Path": rel, "Word": word,
                     "Orth": word, "Forms": word, "Reading": "", "Occurrences (File)": 2.0, "Count (High)": 1.0,
                     "Count (Low)": 0.0, "Context 1": line, "Src 1": rel})
    source_map = {rel: {"name": rel.rsplit("/", 1)[-1], "type": "manga", "abs": rel} for _l, rel in shown}
    stats = [{"File": rel.rsplit("/", 1)[-1], "Path": rel} for rel in dict.fromkeys(r for _l, r in shown)]
    with patch.object(gen, "RESULTS_DIR", str(results)), patch.object(gen, "_load_source_map", lambda: source_map):
        out = jr.render(language, rows, stats=stats, settings={}, facts=facts, stamp="s")
    found = {}
    for chunk in out.chunks:
        data = json.loads(gzip.decompress(chunk).decode("utf-8"))
        for word in data["w"]:
            for line in word[9] or ():
                found[line[0]] = line
    return found, out


def _page_of(line):
    return line[5] if len(line) > 5 else None


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_lines_on_both_sides_of_a_parts_edge_each_show_their_own_page(tmp_path, language):
    lines = _JA if language == "ja" else _ZH
    rels = _volume(language, said={1: [lines[0]], 23: [lines[1], lines[2]], 24: [lines[3]], 45: [lines[4]]})
    assert len(rels) == 2
    found, _out = _render(tmp_path, language, [(lines[0], rels[0]), (lines[2], rels[0]), (lines[3], rels[1]),
                                               (lines[4], rels[1])])
    assert {line: _page_of(found[line]) for line in found} == {lines[0]: 1, lines[2]: 23, lines[3]: 24, lines[4]: 45}
    assert all(found[line][4] is None for line in found)     # (no silent mark: the 5th place kept empty)


def test_a_line_is_found_with_whitespace_ignored_in_the_line_and_in_the_part():
    from app import extract
    part = extract.Part("冒険だ。\n今夜は冒険。\n\n冒険　する？", {"by": "pages", "pages": [1, 2],
                                                               "page_starts": [[1, 0], [2, 13]]})
    assert jr.line_page(part.chapter, part.text, "冒険 する？") == 2
    assert jr.line_page(part.chapter, part.text, "今夜は 冒険。") == 1
    assert jr.line_page(part.chapter, part.text, "冒険だ。今夜は冒険。") == 1    # a sentence over a balloon's end


def test_a_line_on_two_pages_or_nowhere_shows_no_page_and_a_line_over_a_pages_edge_none():
    text = "冒険だ。\n\n今夜は冒険。\n\n冒険だ。"
    chapter = {"by": "pages", "pages": [1, 3], "page_starts": [[1, 0], [2, 6], [3, 14]]}
    assert jr.line_page(chapter, text, "冒険だ。") is None              # pages 1 and 3
    assert jr.line_page(chapter, text, "見つからない。") is None
    assert jr.line_page(chapter, text, "今夜は冒険。") == 2
    assert jr.line_page(chapter, text, "") is None
    assert jr.line_page({"by": "pages", "page_starts": [[7, 0]]}, "冒険だ。", " 　") is None   # one page: still none
    assert jr.line_page({"by": "toc", "docs": [0, 1]}, text, "冒険だ。") is None      # a book's part: no pages
    assert jr.line_page({"by": "pages"}, text, "冒険だ。") is None                       # a record without its starts


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_line_said_twice_in_its_part_and_one_not_in_it_show_no_page_in_the_render(tmp_path, language):
    lines = _JA if language == "ja" else _ZH
    rels = _volume(language, said={2: [lines[0]], 9: [lines[1]], 12: [lines[1]], 30: [lines[2]]})
    found, _out = _render(tmp_path, language, [(lines[0], rels[0]), (lines[1], rels[0]), (lines[2], rels[0]),
                                               (lines[5], rels[1])])
    assert _page_of(found[lines[0]]) == 2
    assert _page_of(found[lines[1]]) is None                 # pages 9 and 12
    assert _page_of(found[lines[2]]) is None                 # said in part 2, its list names part 1: never a wrong one
    assert _page_of(found[lines[5]]) is None                 # in no part


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_part_whose_first_pages_are_blank_numbers_its_lines_by_the_volume(tmp_path, language):
    lines = _JA if language == "ja" else _ZH
    rels = _volume(language, n=20, said={4: [lines[0]], 5: [lines[1]], 20: [lines[2]]})
    found, _out = _render(tmp_path, language, [(lines[0], rels[0]), (lines[1], rels[0]), (lines[2], rels[0])])
    assert [_page_of(found[x]) for x in lines[:3]] == [4, 5, 20]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_line_of_another_source_carries_no_page_and_renders_as_before(tmp_path, language):
    lines = _JA if language == "ja" else _ZH
    _volume(language, said={1: [lines[0]]})
    found, _out = _render(tmp_path, language, [(lines[0], "Library/Notes/note.txt")])
    assert len(found[lines[0]]) <= 4


def test_without_the_store_no_line_has_a_page(tmp_path):
    rels = _volume("ja", said={1: [_JA[0]]})
    facts = jr.StoreFacts({}, {}, [], {}, {}, {}, "e1")
    found, _out = _render(tmp_path, "ja", [(_JA[0], rels[0])], facts=facts)
    assert _page_of(found[_JA[0]]) is None


def test_the_store_is_read_once_for_the_pages_too(tmp_path, monkeypatch):
    from app import library_store as ls
    rels = _volume("ja", said={1: [_JA[0]], 24: [_JA[1]]})
    opened = []
    real = ls.open_store
    monkeypatch.setattr(ls, "open_store", lambda *a, **k: opened.append(1) or real(*a, **k))
    found, _out = _render(tmp_path, "ja", [(_JA[0], rels[0]), (_JA[1], rels[1])])
    assert [_page_of(found[_JA[0]]), _page_of(found[_JA[1]])] == [1, 24] and len(opened) <= 1


_GO_LABEL = r"""(async (target) => {
  const J = window.__J, pg = J.page;
  for (let i = 0; i < pg.count(); i++) {
    await J.loadEp(i);
    const s = J.seq(i) || [];
    for (let wi = 0; wi < s.length; wi++) {
      const id = s[wi], w = J.wordNow(id);
      if (!w) continue;
      const k = w[9].findIndex((ln) => ln[0] === target);
      if (k < 0) continue;
      J.go(i, wi);
      const p = J.shownLines(id, w).ks.indexOf(k);
      const el = document.querySelector(`#stage .ln[data-li="${p}"] .src`);   // Where from: Icon, the default
      return el ? [el.dataset.tip, el.innerText.trim()] : ["(no line)", ""];
    }
  }
  return null;
})(%s)"""


def _edge():
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from journey_page_edge import find_edge
    return find_edge()


@pytest.mark.skipif(not _edge(), reason="Edge isn't installed")
def test_the_page_draws_a_manga_lines_page_after_its_parts_name_and_beside_its_icon_and_none_where_it_has_none(tmp_path):
    import journey_page_edge as jpe
    lines = _JA
    rels = _volume("ja", said={1: [lines[0]], 9: [lines[1]], 12: [lines[1]], 24: [lines[2]]})
    _found, out = _render(tmp_path, "ja", [(lines[0], rels[0]), (lines[1], rels[0]), (lines[2], rels[1])])
    page = str(tmp_path / "journey.html")
    jr.write_page(out, gen.journey_template(), page)
    with jpe.Edge() as e:
        assert e.open("file:///" + page.replace("\\", "/")), e.errors()
        shown = {x: e.evaluate(_GO_LABEL % json.dumps(x, ensure_ascii=False)) for x in lines[:3]}
        errs = e.errors()
    assert not errs, errs
    tip = {x: shown[x][0] for x in shown}
    assert tip[lines[0]].endswith(" · p.1") and tip[lines[2]].endswith(" · p.24")
    assert " · p." not in tip[lines[1]] and tip[lines[1]]          # on two pages: its name alone
    assert tip[lines[0]][:-len(" · p.1")] == tip[lines[1]]          # the part's own name before the page
    # with Where from on Icon (the name hidden), the page still shows beside the icon, and nothing where there's none
    assert [shown[x][1] for x in lines[:3]] == ["p.1", "", "p.24"]


def test_the_page_shows_the_page_after_the_sources_name_and_only_for_a_number():
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates", "journey",
                           "page.html"), encoding="utf-8") as f:
        page = f.read()
    assert "Number.isInteger(ln[5]) ? `${label} · p.${ln[5]}` : label" in page
