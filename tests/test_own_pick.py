"""ASK-WHY 2: what Surasura picks by itself is never a sentence another card has, and the page shows whose it is.

The dashed ☆ was the first sentence shown, whoever's card had it, and *Add now* sent it as one the learner pressed: it
could only end in the ring's *!*. The page asks for the lines Connect's cards hold (`lines/held`), the one record the
picks go by (`ledger.used_lines`), so the ☆, *Add now* and Connect's own picks say one thing.

Real lines (tests/Test Resources, ja and zh); the ledger is real; the page runs in headless Edge.
"""
import json
import os
import sys
import unicodedata

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import journey_page_fixture as fx  # noqa: E402
from journey_page_edge import find_edge  # noqa: E402

needs_edge = pytest.mark.skipif(find_edge() is None, reason="Edge isn't installed here")


def _js(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


@pytest.fixture(scope="module")
def edge():
    from journey_page_edge import Edge
    with Edge() as e:
        yield e


def _open(e, tmp_path, lang):
    path = os.path.join(str(tmp_path), f"held-{lang}.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(fx.build(lang, 40), extra_js=_js("journey_page_held.js")))
    assert e.open("file:///" + path.replace("\\", "/"), seconds=30), e.errors()


@needs_edge
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_page_never_suggests_a_sentence_another_card_has_and_says_whose_it_is(edge, tmp_path, lang):
    _open(edge, tmp_path, lang)
    got = edge.evaluate("window.__held()")
    assert not edge.errors(), edge.errors()
    assert got["n"] > 5 and not got["miss"], json.dumps(got, ensure_ascii=False, indent=1)


@needs_edge
def test_two_lines_are_compared_on_the_page_as_connect_compares_them(edge, tmp_path):
    # why: a mark the page keeps and Connect drops is a line the page thinks free
    from app import cues
    from app.connect.sentences import norm_line
    root = os.path.join(HERE, "Test Resources")
    texts = [c.text for rel, lang in (("ja/library_episode.ass", "ja"), ("ja/placed_episode.srt", "ja"), ("zh/night_market.srt", "zh"))
             for c in cues.read(os.path.join(root, *rel.split("/")), lang) if c.text]
    texts += ["そんなに無防備だと　お触りしちゃうぞ～。", "<b>無防備</b>だと&nbsp;お触り[さわり][sound:a b.mp3]！？", "ﾊﾝｶｸ ＡＢＣ…①", "「『（Ａ）』」—–-ー〜・:;/", ""]
    texts += ["あ" + ch + "い" for ch in map(chr, range(0x20, 0x3100)) if unicodedata.category(ch)[0] in "PSZ"]
    _open(edge, tmp_path, "ja")
    got = edge.evaluate("%s.map(window.__J.normLine)" % json.dumps(texts))
    assert [(t, g, norm_line(t)) for t, g in zip(texts, got) if g != norm_line(t)] == []
