"""The whole flow of ▶ and ⇄ on a book's line, the way a learner walks it (BOOK-PLAY, 3.0.22; #806).

The journey page rendered as the window renders it (`journey_render.render` + `write_page` with the app's own template)
for a book whose audiobook (three chapter MP3s) is paired and lined up, opened in headless Edge with the window's real
door in its address (`#door=<port>.<token>`, as Surasura opens it): the learner goes to a word, presses the line's ▶,
then its ⇄ (*Add now*: no card yet). Each step is the page's own code — `playLine`, `pickLine`, `doorCall` — over real
HTTP to the real door, store, ledger and line-up; nothing called directly.

What it holds still:
  - ▶ on a line the second chapter says loads that chapter's own file and starts at the line's cue (#806: a split
    audiobook plays each line from its own file);
  - ⇄ on it asks Connect for that very line (the ledger's ask: `b<item>` + the line's text) and the toast says so;
  - ⇄ on a line the audiobook never says shows the plain refusal, and no ▶ is offered on it.
What a wrong answer costs: a ▶ that plays another chapter's words, a ⇄ that says *no time in its file* on a book the
learner has the audiobook of, or a card asked from a line they didn't press. Page-level tests each passed while a
whole flow broke before (the 3.0.20 cut's C14), so this one drives it end to end. Skips where Edge isn't installed.
"""
import json
import os
import sys

import pytest

from app import door
from app import journey_render as jr
from app import static_html_generator as gen
from app.connect import door_routes, lineup, swap
from app.services import journey_door
from tests import cli_helpers as h
from tests.connect.test_kantan_sl_swap import _lists, ledger  # noqa: F401  (`ledger`: the fixture)
from tests.test_journey_render_book_play import _book, _cue, _render

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from journey_page_edge import find_edge  # noqa: E402

needs_edge = pytest.mark.skipif(not find_edge(), reason="Edge isn't installed")

# Go to the word whose line is `target` -> {id, k (its line), p (its place among the lines shown)}, or null
_GO = r"""(async (target) => {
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
      J.selLine(p);
      return { id, k, p, wi, word: w[0] };
    }
  }
  return null;
})(%s)"""

# The line's ▶ as drawn: true shown, false hidden (.none), null none — then pressed when `press`
_PLAY = r"""((p, press) => {
  const b = document.querySelector(`#stage .ln[data-li="${p}"] button.pl[data-play]`);
  if (!b) return null;
  const shown = !b.classList.contains("none");
  if (press && shown) b.click();
  return shown;
})(%d, %s)"""

_PLAYER = r"""(() => { const a = document.getElementById("player"); return { src: a.src, at: window.__asked }; })()"""

# Each start the page asks of the player (its currentTime set), kept on the page: what ▶ asks, whatever the file's own
# length (the suite's chapter MP3s are a fraction of a second of real audio: a browser that has read one already holds
# a seek to the cue at the file's end — a GitHub runner read 0.26 s once — so the player's own clock proves nothing)
_ASKED = r"""(() => {
  const a = document.getElementById("player");
  const d = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, "currentTime");
  window.__asked = [];
  Object.defineProperty(a, "currentTime", { configurable: true, get() { return d.get.call(this); },
                                            set(v) { window.__asked.push(v); d.set.call(this, v); } });
  return true;
})()"""

# ⇄ as it stands · its line's file no longer the library's · its hover then · put back
_DIM = r"""(() => {
  const J = window.__J, b = () => document.querySelector('[data-act="pick"]'), out = [];
  const id = J.curWordId(), w = J.wordNow(id), src = J.srcOf(id, w[9][J.shownLines(id, w).ks[J.S.line]][1]), was = src[5];
  out.push(b().classList.contains("dim"));
  src[5] = null; J.drawPart("acts"); out.push(b().classList.contains("dim"), b().dataset.tip);
  src[5] = was; J.drawPart("acts"); out.push(b().classList.contains("dim"));
  return out;
})()"""

# The page's next look at the record (its own read-back) -> ⇄ dim · its hover · the ★ on the chosen line
_READ = r"""(async () => {
  const J = window.__J;
  const known = document.querySelector('#stage [data-act="known"]');
  await J.readSwaps();
  const b = document.querySelector('[data-act="pick"]');
  if (!known.isConnected) return "✓ was drawn again: its focus and hover are lost";
  return [b.classList.contains("dim"), b.dataset.tip, !!document.querySelector("#stage .ln.sel .cm:not(.pick)")];
})()"""

# List, the word before the shown one made the shown one -> the first card's ⇄ dim, as it was in the word view
_LIST = r"""((wi) => {
  const J = window.__J;
  J.S.wi = wi ? 0 : 1; J.toggleList();
  const b = document.querySelector(`#stage .lc[data-k="${wi}"] [data-act="pick"]`);
  return b && b.classList.contains("dim");
})(%d)"""

# ⇄ pressed (the actions' button, as a click) -> the toast it ends with
_PICK = r"""(async () => {
  const t = document.getElementById("toast");
  t.classList.add("hide"); t.textContent = "";
  const b = document.querySelector('[data-act="pick"]');
  if (!b) return null;
  b.click();
  for (let n = 0; n < 300; n++) {
    if (!t.classList.contains("hide") && t.textContent) return t.textContent;
    await new Promise((r) => setTimeout(r, 50));
  }
  return "(no toast)";
})()"""


def _learners_edge():
    """The harness's headless Edge, started as a learner's browser is: without `--allow-file-access-from-files`
    (with it a file page's fetch carries an Origin other than `null`, which the door refuses, as it must)."""
    import subprocess
    import journey_page_edge as jpe

    class Edge(jpe.Edge):
        def _launch(self, width, height, scale):
            self.proc = subprocess.Popen(
                [self.path, "--headless=new", "--remote-debugging-port=0", "--user-data-dir=" + self.profile,
                 f"--window-size={width},{height}", "--no-first-run", "--disable-extensions",
                 "--disable-background-networking", "--disable-component-update", "--disable-sync",
                 "--autoplay-policy=no-user-gesture-required", "about:blank"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return Edge()


@pytest.fixture
def opened(tmp_path):
    """The window's door with the registry's routes, as `start_door` opens it."""
    d = door.start(journey_door.routes(journey_door.App()), str(tmp_path / "door"))
    try:
        yield d
    finally:
        door.stop()     # (the module's: `d.stop()` left `door.current()` a stopped door with its port, and a later
                        # test's wait for the window's door took it at once: refused, tests/FLAKES.md)


@needs_edge
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_learner_plays_a_book_line_from_its_chapter_then_asks_its_card_from_it(tmp_path, ledger, language, opened):
    # why: #806's whole flow — the page as the window writes it, the presses a learner makes, the door's answers
    book = _book(language, tmp_path)
    h.write_settings(target_language=language, connect_enabled=True)
    _lists(language)
    said, unsaid = book["lines"][5], book["lines"][7]          # chapter 2's line · a line no chapter says
    out = _render(tmp_path, language, book, [said, unsaid], store_facts=True)
    page = str(tmp_path / "journey.html")
    jr.write_page(out, gen.journey_template(), page)
    url = "file:///" + page.replace("\\", "/") + f"#door={opened.port}.{opened.token}"
    with _learners_edge() as e:
        assert e.open(url), e.errors()
        assert e.open_wait("window.__J.D.state === 'on' && (window.__J.D.routes || []).includes('card/make')"), \
            e.evaluate("JSON.stringify(window.__J.D)")
        at = e.evaluate(_GO % json.dumps(said, ensure_ascii=False))
        assert at, "the page shows the book's line"
        assert e.evaluate(_ASKED) is True
        assert e.evaluate(_PLAY % (at["p"], "true")) is True, "a ▶ on the lined-up line"
        assert e.open_wait("document.getElementById('player').src !== ''"), "▶ loaded a file"
        played = e.evaluate(_PLAYER)
        toast = e.evaluate(_PICK)
        gone = e.evaluate(_GO % json.dumps(unsaid, ensure_ascii=False))
        no_play = e.evaluate(_PLAY % (gone["p"], "false"))
        unheard = e.evaluate(_PICK)
        dims = e.evaluate(_DIM)
        waiting = e.evaluate(_READ)
        row = swap._rows(ledger, "line = ?", (unsaid,))[0]
        swap._set(ledger, row["id"], state=swap.MADE, new_note=1, item_id=jr_item(language, book))
        made = e.evaluate(_READ)
        listed = e.evaluate(_LIST % gone["wi"])
        errs = e.errors()
    assert not errs, errs
    # a line of a file the library doesn't hold can't be a card: ⇄ says so before the press, and is back after
    assert dims[0] is False and dims[1] is True and "library" in dims[2] and dims[3] is False, dims
    # its card made from the line while the page is open: the same look as a card's own line has after a Generate
    assert waiting[0] is False and waiting[2] is False, waiting
    assert made[0] is True and "has this sentence" in made[1] and made[2] is True, made
    assert listed is True, "in List the word's card says it too, another word the shown one"
    chapter = gen.pathlib.Path(book["files"][1]).as_uri()
    assert played["src"] == chapter, (played, chapter)
    start, _end = _cue(book["srts"][1], said)
    assert len(played["at"]) == 1 and abs(played["at"][0] - start) < 0.01, (played, start)
    # the toast in plain words: the word first, no English possessive after it (JOURNEY-ICONS)
    assert toast.startswith(at["word"] + ": asked, Connect makes its card from this line") and "'s" not in toast, toast
    row = swap._rows(ledger, "1 = 1")[0]
    assert (row["word"], row["line_id"], row["line"], row["state"]) == (at["word"], swap.book_line_id(
        jr_item(language, book)), said, swap.ASKED)
    assert no_play is False, "no ▶ on a line the audiobook never says"
    # BOOK-LINE: the line no chapter says is asked too (its card is the book's, its sound Card sound's)
    assert unheard.startswith(gone["word"] + ": asked, Connect makes its card from this line"), unheard
    assert [r["line"] for r in swap._rows(ledger, "1 = 1")] == [said, unsaid]
    assert lineup.read(book["key"])["status"] == lineup.DONE, "nothing in the line-up changed"


def jr_item(language, book):
    """The book part's item id in the store (the line's `b<item>`)."""
    from tests import connect_helpers as c
    with c.store(language) as s:
        return next(i for i in s.ids("now") if s.item(i)["rel_path"] == book["rel"])


# A word with a card of its own whose card line is not its first, and another word -> {wi, other, p: that line's place
# among those shown}; then each view's ⇄, dim or not: the word's first line · its card's line · List with the other word
# the shown one, the card's line chosen on its card · then its first line chosen there
_CARD_LINE = r"""(async () => {
  const J = window.__J, ks = (id) => J.shownLines(id, J.wordNow(id)).ks;
  for (let i = 0; i < J.page.count(); i++) {
    await J.loadEp(i);
    const s = J.seq(i) || [];
    for (let wi = 1; wi < s.length; wi++) {
      const w = J.wordNow(s[wi]);
      if (!w || !(w[6] & 8) || !Number.isInteger(w[10])) continue;
      const p = ks(s[wi]).indexOf(w[10]);
      if (p < 1 || ks(s[wi]).length < 2) continue;
      const dim = () => document.querySelector(J.S.list ? `#stage .lc[data-k="${wi}"] [data-act="pick"]` : '#stage [data-act="pick"]')
        .classList.contains("dim"), out = [];
      if (J.S.list) J.toggleList();
      J.go(i, wi); J.selLine(0); out.push(dim());
      J.selLine(p); out.push(dim());
      J.go(i, 0); J.toggleList(); out.push(J.curWordId() !== s[wi] && J.S.line === 0, dim());
      J.go(i, wi); J.selLine(0); out.push(dim());
      J.toggleList();
      return out;
    }
  }
  return null;
})()"""


@needs_edge
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_swap_dims_on_the_cards_own_line_and_each_card_in_list_says_its_own(tmp_path, language):
    # why: ⇄ dims with the line chosen (←/→, a click), and List draws many words at once — each card's ⇄ answers for
    # the line chosen on that card, not for the shown word's: a bright ⇄ there is a press the door only refuses
    import journey_page_fixture as fx
    path = str(tmp_path / "page.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(fx.build(language, 200)))
    with _learners_edge() as e:
        assert e.open("file:///" + path.replace("\\", "/"), seconds=60), e.errors()
        e.evaluate("window.__J_FAKE_DOOR = async (route) => ({ ok: true, at: Date.now(), routes: ['swap/queue', 'card/make'] });"
                   " window.__J.D.routes = ['swap/queue', 'card/make']; window.__J.D.state = 'on'; true")
        got = e.evaluate(_CARD_LINE)
        errs = e.errors()
    assert not errs, errs
    assert got == [False, True, True, True, False], got
