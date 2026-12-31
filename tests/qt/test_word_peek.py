"""Hover-W: the word card over a Current row's *N new* (app/qt/word_peek.py, the rows' `new` part, the shell's host).

Sonic's yes to the look (2026-11-14, "It's good for hover"); the leans PROVISIONAL (TheForge hover-w-register.md).
What these prove, on the seeded window with real Japanese words in the card:
  - resting on a row's *N new* shows the card (the bubble's timing; frozen here: at once), its words asked at once;
    leaving it takes the hover card away after a short grace, never while the pointer is on the card;
  - the hover: New here three across and four down (twelve words, the list's order across the rows), the other parts
    one line each with *+N more*; a click keeps it open and expands every part; *+N more* opens its part at the top;
  - the longest real words drop the grid to two columns and are never cut;
  - Waiting to update is a band in the head; Esc closes the kept card; the card is built once; every button wired;
  - kept open, a word's sentence shows on one line with the word marked, its part named; a word without one: nothing.
"""
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QEvent, QPoint, Qt
from PyQt6.QtGui import QHelpEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QWidget

from app.qt import rows, word_peek
from app.services import title_words as TW
from tests.qt.conftest import wait_until
from tests.qt.test_drag import lst_of, world  # noqa: F401 (a fixture)
from tests.qt.test_wiring import problems

# Real words (RP-2's 注文の多い料理店 and the titles before it, through today's engine: Hover-W's shows.json)
NEW = ("どうも 何か 紳士 鉄砲 がた ごとん がたがたがた 白熊 二疋 木の葉 かさかさ 西洋 大歓迎 かぎ穴 わん 料理店 どこか "
       "じゃないか えらいひと 横っ腹 損害 山鳥 瀬戸 ブラシ カフスボタン 瓶 振りかける 酢 もみ込む 西洋料理").split()
BEFORE = (("喫茶店の朝", "という どういう ちょうどいい それに 遠慮 ことになる まで".split()),
          ("蜘蛛の糸", "気がつく どうか られる とする それでも どこまでも 善い事 ものがある".split()))
LONGEST = ("ありがとうございました ありがとうございます しばらくすると チンチロリン カフスボタン いつの間にか がたがたがた "
           "モカブレンド かも知れない ちょうどいい 手っ取り早い ネクタイピン").split()


def _w(label, at="ep1"):
    return TW.CardWord(label, label, "", False, at, 0)


def _card(row, new=NEW, before=BEFORE, anki=None, kept=False):
    groups = tuple(TW.Group(t, tuple(_w(x) for x in ws)) for t, ws in before)
    return TW.Card(key=row.key, title=row.title, tier="Soon", n_files=len(row.episodes), n_new=len(new),
                   today=len(new) + sum(len(g.words) for g in groups), new=tuple(_w(x) for x in new), anki=anki,
                   before=groups, kept=kept, episode=row.episodes[0] if row.episodes else None,
                   items=tuple(e.id for e in row.episodes))


class Provider:
    """The window's provider, answering at once with a card for any row (sentences when asked)."""

    def __init__(self, **kw):
        self.kw, self.asked, self.sentences_asked = kw, [], []
        self.found = {}

    def ask(self, row, view, done):
        self.asked.append(row.key)
        done(_card(row, **self.kw))

    def sentences(self, row, done):
        self.sentences_asked.append(row.key)
        done(self.found)

    def refresh_anki(self, force=False):
        pass


@pytest.fixture
def peek(world):     # noqa: F811
    seed, win, _writer = world()
    provider = Provider()
    win.services.title_words = provider
    lst = lst_of(win)
    i = next(i for i, e in enumerate(lst.model().entries) if e[0] == rows.ROW and e[1].n_new is not None)
    return win, lst, i, provider


def _new_part(lst, i):
    entry = lst.model().entries[i]
    for part in lst.delegate.parts(entry, lst.visualRect(lst.model().index(i, 0))):
        if part[0] == rows.NEW_PART:
            return part
    raise AssertionError("no N new part")


def _rest_on(lst, i):
    part = _new_part(lst, i)
    pos = part[1].center()
    QTest.mouseMove(lst.viewport(), pos)
    ev = QHelpEvent(QEvent.Type.ToolTip, pos, lst.viewport().mapToGlobal(pos))
    QApplication.sendEvent(lst.viewport(), ev)
    QApplication.processEvents()
    return part


def test_hover_w_resting_on_n_new_shows_the_card_and_its_words_are_asked_at_once(peek):
    win, lst, i, provider = peek
    _rest_on(lst, i)
    card = win.words.card
    assert wait_until(card.isVisible, 3) and not card.kept
    assert provider.asked == [lst.model().entries[i][1].key]
    words = [it for it in card.sheet.items if it.word is not None]
    assert [it.text for it in words[:12]] == NEW[:12]                   # New here: twelve, the list's order
    grid = words[:12]
    assert len({it.rect.left() for it in grid}) == 3 and len({it.rect.top() for it in grid}) == 4
    assert grid[1].rect.top() == grid[0].rect.top() and grid[3].rect.top() > grid[0].rect.top()   # across, then down
    mores = [it for it in card.sheet.items if it.more is not None]
    assert [m.more for m in mores] == [0, 2] and mores[0].text == f"+{len(NEW) - 12} more"
    on_the_way = [it for it in card.sheet.items if it.word is not None][12:]
    assert len({it.rect.top() for it in on_the_way}) == 1                # Learned on the way: one line
    assert card.width() <= round(word_peek.HOVER_W[1] * word_peek.fz()) + 2


def test_hover_w_leaving_n_new_takes_the_hover_card_away_unless_the_pointer_is_on_it(peek):
    win, lst, i, _provider = peek
    _rest_on(lst, i)
    card = win.words.card
    assert wait_until(card.isVisible, 3)
    card.pointer_in.emit(True)                                          # on the card: it stays
    win.words.left()
    assert win.words._grace.isActive()
    assert wait_until(lambda: not win.words._grace.isActive(), 3)      # the grace ran out with the pointer on it
    assert card.isVisible()
    card.pointer_in.emit(False)
    assert wait_until(lambda: not card.isVisible(), 3)


def test_hover_w_a_click_keeps_it_open_expands_every_part_and_esc_closes_it(peek):
    win, lst, i, _provider = peek
    part = _new_part(lst, i)
    QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, pos=part[1].center())
    card = win.words.card
    assert wait_until(lambda: card.isVisible() and card.kept, 3)
    words = [it.text for it in card.sheet.items if it.word is not None]
    assert words[:len(NEW)] == NEW and words[len(NEW):] == [w for _t, ws in BEFORE for w in ws]
    assert not [it for it in card.sheet.items if it.more is not None]   # nothing held back
    assert card.close_button.isVisible() and card.journey.isVisible()
    QTest.keyClick(win, Qt.Key.Key_Escape)
    assert wait_until(lambda: not card.isVisible(), 3)


ZH_NEW = "突然 办公室 紧张 安静 咖啡 终于".split()


@pytest.mark.parametrize("words", [NEW, ZH_NEW], ids=["ja", "zh"])
def test_a_card_opened_by_a_click_alone_has_its_two_buttons_at_its_foot_at_once(peek, words):
    """SMALL-24: the card is laid out before it is on screen; its buttons, placed only once it was, stood at its top
    left corner over its title until its words were read again."""
    win, lst, i, provider = peek
    row = lst.model().entries[i][1]
    win.words._cards = {row.key: _card(row, new=words)}        # its words are here already (the pointer passed over it)
    provider.ask = provider.sentences = lambda *_a: None       # ... and no later answer lays the card out again
    QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, pos=_new_part(lst, i)[1].center())
    card = win.words.card
    assert wait_until(lambda: card.isVisible() and card.kept, 3)
    for button in (card.journey, card.all_known):
        assert button.isVisible() and card.rect().contains(button.geometry())
        assert button.y() > card.scroll.geometry().bottom()


def test_hover_w_plus_n_more_opens_its_part_at_the_top_of_the_kept_card(peek):
    win, lst, i, _provider = peek
    _rest_on(lst, i)
    card = win.words.card
    assert wait_until(card.isVisible, 3)
    more = next(it for it in card.sheet.items if it.more == 2)
    card.clicked(more)
    assert card.kept and card.scroll.verticalScrollBar().value() == min(
        card._part_top[2], card.scroll.verticalScrollBar().maximum())
    assert card.sheet.findChildren(QWidget)                              # the part's wash band


def test_hover_w_the_longest_real_words_are_never_cut_and_three_columns_fit_or_two(peek):
    win, lst, i, provider = peek
    provider.kw = {"new": LONGEST, "before": ()}
    _rest_on(lst, i)
    card = win.words.card
    assert wait_until(card.isVisible, 3)
    words = [it for it in card.sheet.items if it.word is not None]
    lefts = sorted({it.rect.left() for it in words})
    assert len(lefts) in (2, 3) and len(words) == (12 if len(lefts) == 3 else 8)
    for it in words:
        assert it.rect.width() >= word_peek._adv(it.text, word_peek.WORD_ROLE)      # never elided
        assert it.rect.right() <= card.sheet.width()


def test_hover_w_waiting_to_update_is_a_band_in_the_head(peek):
    win, lst, i, provider = peek
    _rest_on(lst, i)
    card = win.words.card
    assert wait_until(card.isVisible, 3)
    plain = card.head_h
    card.hide()
    provider.kw = {"kept": True}
    win.words._cards.clear()
    _rest_on(lst, i)
    assert wait_until(lambda: card.isVisible() and card.card is not None and card.card.kept, 3)
    assert card.head_h > plain                                           # the band: plain words, not a faint note


def test_hover_w_kept_open_a_words_sentence_shows_with_the_word_marked_and_its_part(peek):
    win, lst, i, provider = peek
    provider.found = {("紳士", ""): TW.Sentence("二人の若い紳士が、すっかりイギリスの兵隊のかたちをして、", 5, 7, "Part 1")}
    part = _new_part(lst, i)
    QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, pos=part[1].center())
    card = win.words.card
    assert wait_until(lambda: card.kept and card.sentences, 3)
    assert provider.sentences_asked == [card.card.key]                  # once for the card
    gentleman = next(it for it in card.sheet.items if it.text == "紳士")
    card.hovered(gentleman)
    before, mid, after, place = card.sentence_parts()
    assert mid == "紳士" and before == "二人の若い" and place.strip().endswith("Part 1")
    other = next(it for it in card.sheet.items if it.text == "鉄砲")
    card.hovered(other)
    assert card.sentence_parts() is None                                 # no sentence for it: nothing, never a guess
    card.clicked(gentleman)                                              # a click keeps it after the pointer goes
    card.hovered(None)
    assert card.sentence_parts()[1] == "紳士"


def test_hover_w_the_card_is_built_once_and_every_button_on_it_is_wired(peek):
    win, lst, i, _provider = peek
    _rest_on(lst, i)
    card = win.words.card
    assert wait_until(card.isVisible, 3)
    made = len(card.findChildren(QWidget))
    for _ in range(3):
        card.hide()
        win.words._cards.clear()
        _rest_on(lst, i)
        assert wait_until(card.isVisible, 3)
        card.keep()
        card.close()
    assert len(card.findChildren(QWidget)) <= made + 1                   # (a wash band on its way out at most)
    found, _n = problems(win)
    assert not [p for p in found if "wordpeek" in p or "Open in the journey" in p or "✕" in p]


def test_hover_w_a_row_without_n_new_has_no_word_part(peek):
    win, lst, i, _provider = peek
    for j, entry in enumerate(lst.model().entries):
        if entry[0] != rows.ROW:
            continue
        names = [p[0] for p in lst.delegate.parts(entry, lst.visualRect(lst.model().index(j, 0)))]
        assert (rows.NEW_PART in names) == (entry[1].n_new is not None)


def test_hover_w_its_words_in_the_rows_menu_opens_the_card_kept_open(peek):
    """Lean 13, the keyboard's way in: ⋯ *Its words* — shown for a row with *N new* — opens its card kept open."""
    win, lst, i, provider = peek
    row = lst.model().entries[i][1]
    names = [e[0] for e in win.moves.menu_entries(row)]
    assert names[-1] == "words"
    win.moves.menu_pick(row, "words")
    card = win.words.card
    assert wait_until(lambda: card.isVisible() and card.kept, 3) and provider.asked[-1] == row.key


def test_hover_w_up_nexts_new_words_link_shows_its_next_episodes_card_and_its_click_still_opens_the_journey(peek):
    win, lst, _i, provider = peek
    j = next(j for j, e in enumerate(lst.model().entries) if e[0] == rows.HERO)
    entry = lst.model().entries[j]
    nxt = entry[1].episodes[entry[1].next_index]
    parts = lst.delegate.parts(entry, lst.visualRect(lst.model().index(j, 0)))
    link = next((p for p in parts if p[0] == "journey"), None)
    if link is None or nxt.n_new is None:
        pytest.skip("the seed's Up Next shows no *N new words ↗*")
    pos = link[1].center()
    QApplication.sendEvent(lst.viewport(), QHelpEvent(QEvent.Type.ToolTip, pos, lst.viewport().mapToGlobal(pos)))
    card = win.words.card
    assert wait_until(card.isVisible, 3)
    assert provider.asked[-1] == (entry[1].key, nxt.id) and nxt.label in card.card.title
    asked = []
    win.page_widgets["current"].on_journey = lambda row, ep: asked.append(ep)
    QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, pos=pos)
    assert wait_until(lambda: asked, 3) and asked[0] == nxt


def test_hover_w_r1_leaving_while_the_card_is_still_opening_takes_it_away(peek, monkeypatch):
    """Review r1 #1: an opening keeps the widget hidden until its motion ends — the pointer leaving *N new* then still
    starts the grace, so the card never stays up with the pointer gone."""
    win, lst, i, _provider = peek
    host = win.words
    import types
    opening = types.SimpleNamespace(cancel=lambda: None)
    monkeypatch.setattr(word_peek.motion, "opening_of", lambda w: opening if w is host.card else None)
    host.card.hide()
    host.left()
    assert host._grace.isActive()


def test_hover_w_r1_a_click_asks_for_the_words_again_even_with_the_rows_card_held(peek):
    """Review r1 #2: a move or a Generate since the last hover changes the words — the kept card is asked afresh."""
    win, lst, i, provider = peek
    _rest_on(lst, i)
    assert wait_until(win.words.card.isVisible, 3)
    n = len(provider.asked)
    part = _new_part(lst, i)
    QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, pos=part[1].center())
    assert wait_until(lambda: win.words.card.kept, 3) and len(provider.asked) == n + 1


# --- Kotoba-K: Known / Ignore on the kept card ------------------------------------------------------------------- #
class Marks:
    """The window's writer for the card's marks (`PeekHost.mark` / `undo`: asked at the click, each answers the write its
    queue runs): records each write and answers as `word_marks` would — or with `error`."""

    def __init__(self, error=None):
        self.calls, self.undos, self.error, self.undo_ids = [], 0, error, []

    def mark(self, marks):
        return lambda: self.write(marks)

    def write(self, marks):
        from app.services.word_marks import Marked
        self.calls.append(list(marks))
        if self.error:
            return Marked(error=self.error, busy=True)
        return Marked(done=[(w, None, m) for w, m in marks], undo_id=len(self.calls))

    def undo(self, undo_id=None):
        def write():
            from app.services.word_marks import Marked
            self.undos += 1
            self.undo_ids.append(undo_id)
            return Marked(done=[("x", "known", None)])
        return write


def _kept_with_marks(peek, error=None):
    win, lst, i, provider = peek
    marks = Marks(error)
    said = []
    win.words.mark, win.words.undo, win.words.say = marks.mark, marks.undo, said.append
    part = _new_part(lst, i)
    QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, pos=part[1].center())
    card = win.words.card
    assert wait_until(lambda: card.isVisible() and card.kept and card.card is not None, 3)
    return win, card, marks, said, provider


def _word_item(card, text):
    return next(it for it in card.sheet.items if it.text == text and it.word is not None)


def _pair(card, item, mark):
    card.hovered(item)
    r = card._pair_rect(item)
    at = QPoint(r.left() + r.width() // 4, r.center().y()) if mark == "known" else \
        QPoint(r.right() - r.width() // 4, r.center().y())
    hit = card.pair_at(at)
    assert hit is not None and hit.mark == mark and hit.word is item.word
    return hit


def test_kotoba_k_a_kept_words_hover_shows_known_and_ignore_and_a_click_marks_it_at_once(peek):
    win, card, marks, _said, _provider = _kept_with_marks(peek)
    gentleman = _word_item(card, "紳士")
    hit = _pair(card, gentleman, "known")
    assert card.hot_item is gentleman
    card.hovered(hit)                                                   # the pointer on the pair keeps it up
    assert card.hot_item is gentleman and card.hot_pair is hit
    card.clicked(hit)
    assert card.marked == {"紳士": "known"}                              # painted before the write
    assert wait_until(lambda: marks.calls == [[("紳士", "known")]], 3)
    card.clicked(_pair(card, _word_item(card, "紳士"), "known"))         # the lit side again: cleared
    assert card.marked == {}
    assert wait_until(lambda: marks.calls[-1] == [("紳士", None)], 3)
    card.clicked(_pair(card, _word_item(card, "紳士"), "ignore"))
    assert card.marked == {"紳士": "ignore"}
    assert wait_until(lambda: marks.calls[-1] == [("紳士", "ignore")], 3)
    assert _word_item(card, "紳士")                                       # it stays in place, dimmed, while open


def test_kotoba_k_learned_on_the_way_words_are_marked_too_and_the_hover_card_has_no_pair(peek):
    win, lst, i, _provider = peek
    _rest_on(lst, i)
    card = win.words.card
    assert wait_until(card.isVisible, 3) and not card.kept
    card.hovered(_word_item(card, "紳士"))
    assert card.hot_item is None and card.pair_at(QPoint(0, 0)) is None   # the hover card only shows: no marks
    card.hide()
    win2, card, marks, _said, _provider = _kept_with_marks(peek)
    hit = _pair(card, _word_item(card, "遠慮"), "ignore")
    card.clicked(hit)
    assert wait_until(lambda: marks.calls == [[("遠慮", "ignore")]], 3)


def test_kotoba_k_a_mark_that_fails_puts_the_word_back_and_says_why(peek):
    from app.qt import strings
    win, card, marks, said, _provider = _kept_with_marks(peek, error="Your known words are being updated by Anki.")
    card.clicked(_pair(card, _word_item(card, "鉄砲"), "known"))
    assert card.marked == {"鉄砲": "known"}
    assert wait_until(lambda: said, 3) and card.marked == {}
    assert said == [strings.WORDS_MARK_FAILED.format(why="Your known words are being updated by Anki.")]


def test_kotoba_k_i_know_all_of_these_marks_every_new_word_in_one_write_and_its_undo_puts_them_back(peek):
    from app.qt import strings
    win, card, marks, _said, _provider = _kept_with_marks(peek)
    card.clicked(_pair(card, _word_item(card, "紳士"), "ignore"))       # one marked already: left as it is
    assert wait_until(lambda: len(marks.calls) == 1, 3)
    assert card.all_known.isVisible() and card.all_known.text() == strings.WORDS_ALL_KNOWN
    assert card.all_known.toolTip()
    card.all_known.click()
    expect = [w for w in NEW if w != "紳士"]
    assert all(card.marked[w] == "known" for w in expect)               # painted with the press
    assert wait_until(lambda: len(marks.calls) == 2 and card.all_done, 3)
    assert marks.calls[1] == [(w, "known") for w in expect]
    assert card.all_known.text() == strings.WORDS_ALL_UNDO.format(n=len(expect))
    card.all_known.click()
    assert wait_until(lambda: marks.undos == 1 and card.all_done is None, 3)
    assert marks.undo_ids == [2]                                          # the batch's own write, never the last one
    assert card.marked == {"紳士": "ignore"} and card.all_known.text() == strings.WORDS_ALL_KNOWN


def test_kotoba_k_the_words_asked_again_keep_a_marked_word_in_place_while_the_counts_follow(peek):
    win, card, marks, _said, provider = _kept_with_marks(peek)
    provider.kw = dict(new=[w for w in NEW if w != "鉄砲"])             # the numbers have left it out
    card.clicked(_pair(card, _word_item(card, "鉄砲"), "known"))
    assert wait_until(lambda: card.card.n_new == len(NEW) - 1, 3)       # asked again after the write: the count follows
    assert [w.label for w in card.card.new] == NEW                       # ... and the word stays, dimmed, in its place
    card.close()
    assert card.marked == {}                                             # the next open reads the words as they are


def test_kotoba_k_two_quick_clicks_on_one_word_land_in_their_order(peek):
    """A review's finding: a ✓ and its clear, clicked at once, are written in that order (one queue), never the clear
    first — which would leave the word Known while the card shows it cleared."""
    win, card, marks, _said, _provider = _kept_with_marks(peek)
    import threading
    slow = threading.Event()

    def slow_mark(m):
        def write():
            if not marks.calls:
                slow.wait(1.0)                                          # the first write takes its time
            return marks.write(m)
        return write
    win.words.mark = slow_mark
    card.clicked(_pair(card, _word_item(card, "瓶"), "known"))
    card.clicked(_pair(card, _word_item(card, "瓶"), "known"))         # cleared at once, before the first answers
    slow.set()
    assert wait_until(lambda: len(marks.calls) == 2, 5)
    assert win.words._writes.idle(5)
    QApplication.processEvents()                                         # (both answers in, before the window goes)
    assert marks.calls == [[("瓶", "known")], [("瓶", None)]] and card.marked == {}


def test_kotoba_k_the_marks_follow_the_window_through_its_own_write(peek, monkeypatch):
    """The window's real path: `Services.mark_words` writes the user's lists (the test root's), and the numbers are told
    every marked word at once."""
    from app.services import word_lists, word_marks
    import types
    win, _lst, _i, _provider = peek
    left = []
    numbers = types.SimpleNamespace(language="ja", leave_out=lambda words: left.append(set(words)),
                                    idle=lambda timeout=None: True)
    monkeypatch.setattr(win.services.writer, "numbers", numbers)
    word_lists._BACKED_UP.clear()
    result = win._card_mark([("鉄砲", "ignore"), ("紳士", "known")])()
    assert result.error is None and len(result.done) == 2
    assert word_marks.marks("ja").get("鉄砲") == "ignore" and word_marks.marks("ja").get("紳士") == "known"
    assert left and {"鉄砲", "紳士"} <= left[-1]
    assert win._card_undo(result.undo_id)().done and "紳士" not in word_marks.marks("ja")
    word_marks._UNDO.clear()


def test_kotoba_k_keep_marked_keeps_only_the_marked_words_and_adds_new_ones():
    old = TW.Card(key="k", title="t", tier="Soon", n_files=1, n_new=3, today=4,
                  new=(_w("紳士"), _w("鉄砲"), _w("白熊")), anki=None,
                  before=(TW.Group("喫茶店の朝", (_w("遠慮"),)),), kept=False, episode=None, items=())
    new = old._replace(n_new=2, new=(_w("紳士"), _w("西洋")), before=())
    got = TW.keep_marked(old, new, {"鉄砲": "known", "遠慮": "ignore"})
    assert [w.label for w in got.new] == ["紳士", "鉄砲", "西洋"] and got.n_new == 2
    assert [(g.title, [w.label for w in g.words]) for g in got.before] == [("喫茶店の朝", ["遠慮"])]


# --- UNDO-MARKS: the batch's Undo is its own title's, and takes back only what still is the batch's ----------------- #
# (the learner's lists are the real ones here: `word_marks` on the test root's files, read back after each step)
BATCH = {"ja": ("鉄砲", "白熊", "山鳥"), "zh": ("夜市", "每天", "珍珠奶茶")}
NEXT = {"ja": ("カフスボタン", "損害"), "zh": ("办公室", "突然")}


@pytest.fixture(params=["ja", "zh"])
def listed(request, peek):
    """Two titles with new words of their own; the card open on the first, its marks written to the real lists."""
    import functools
    from app.services import word_lists, word_marks
    language = request.param
    win, lst, _i, provider = peek
    shown = [e[1] for e in lst.model().entries if e[0] == rows.ROW and e[1].n_new is not None][:2]
    assert len(shown) == 2
    words = {shown[0].key: BATCH[language], shown[1].key: NEXT[language]}
    provider.ask = lambda row, view, done: done(_card(row, new=words[row.key], before=()))
    word_lists._BACKED_UP.clear()
    word_marks._UNDO.clear()
    win.words.mark = lambda marks: functools.partial(word_marks.apply, language, list(marks))
    win.words.undo = lambda undo_id: functools.partial(word_marks.undo, language, undo_id)
    saved = lambda: word_marks.states(language, BATCH[language] + NEXT[language])  # noqa: E731
    yield win, win.words.card, shown, saved, language
    word_marks._UNDO.clear()


def _open_on(win, row):
    win.words.keep(row, win.rect().adjusted(40, 40, -400, -600))
    assert wait_until(lambda: win.words._here(row.key) and win.words.card.card is not None, 3)


def _settled(win):
    assert win.words._writes.idle(5)
    QApplication.processEvents()


def _fresh(card):
    from app.qt import strings
    return (card.all_known.text() == strings.WORDS_ALL_KNOWN and card.all_known.toolTip() == strings.WORDS_ALL_KNOWN_TIP
            and card.all_done is None and card.all_undo_id is None)


def _batch(win, card):
    from app.qt import strings
    card.all_known.click()
    assert wait_until(lambda: card.all_done, 3)
    assert card.all_known.text() == strings.WORDS_ALL_UNDO.format(n=len(card.all_done))


@pytest.mark.parametrize("left_by", ["esc", "x", "away", "row"])
def test_the_next_titles_card_never_says_undo_and_its_button_marks_only_when_it_says_so(listed, left_by):
    """The batch left as its Undo, the card closed (or another row's words shown in it): the next title's button says
    *I know all of these* — it said *Undo*, and pressing it marked that title's words known."""
    from app.qt import strings
    win, card, (first, second), saved, language = listed
    _open_on(win, first)
    _batch(win, card)
    lays = card.lays
    if left_by == "esc":
        QTest.keyClick(win, Qt.Key.Key_Escape)
    elif left_by == "x":
        card.close_button.click()
    elif left_by == "away":
        QTest.mouseClick(win, Qt.MouseButton.LeftButton, pos=QPoint(3, win.height() - 3))
    if left_by != "row":
        assert wait_until(lambda: not card.isVisible(), 3)
        assert _fresh(card) and card.lays == lays                        # nothing laid out as it goes
    _open_on(win, second)
    assert card.all_known.isVisible() and _fresh(card)
    card.all_known.click()                                              # ... and it does what it says
    assert wait_until(lambda: card.all_done, 3)
    assert list(card.all_done) == list(NEXT[language])
    assert card.all_known.text() == strings.WORDS_ALL_UNDO.format(n=2)
    card.all_known.click()                                              # that title's own Undo: the first one's stay
    assert wait_until(lambda: card.all_done is None, 3) and _fresh(card)
    assert saved() == {**{w: "known" for w in BATCH[language]}, **{w: None for w in NEXT[language]}}


def test_the_same_title_opened_again_starts_fresh_and_an_open_cards_refresh_keeps_its_undo(listed):
    win, card, (first, _second), saved, language = listed
    _open_on(win, first)
    _batch(win, card)
    undo_id = card.all_undo_id
    win.words._ask(first)                                               # the numbers come again: the card stays open
    QApplication.processEvents()
    assert card.all_done == list(BATCH[language]) and card.all_undo_id == undo_id and undo_id is not None
    card.close()
    _open_on(win, first)
    assert _fresh(card)
    assert set(saved()[w] for w in BATCH[language]) == {"known"}


def test_the_batchs_undo_leaves_the_word_ignored_since_and_the_card_shows_what_is_saved(listed):
    """*I know all of these*, one of the words to ⊘, then Undo: the ⊘ stays, in the list and on the card, and the
    button counts what it would still take back."""
    from app.qt import strings
    win, card, (first, _second), saved, language = listed
    a, b, c = BATCH[language]
    _open_on(win, first)
    _batch(win, card)
    card.clicked(_pair(card, _word_item(card, b), "ignore"))
    _settled(win)
    assert wait_until(lambda: card.all_known.text() == strings.WORDS_ALL_UNDO.format(n=2), 3)
    card.all_known.click()
    assert wait_until(lambda: card.all_done is None, 3) and _fresh(card)
    assert card.marked == {b: "ignore"}
    assert {w: m for w, m in saved().items() if m} == {b: "ignore"}


def test_the_card_shows_a_batch_word_as_another_window_left_it(listed):
    """A batch's word ignored elsewhere (the journey, Settings) while the card still shows its ✓: after the Undo the
    card shows the ⊘ that is saved."""
    from app.services import word_marks
    win, card, (first, _second), saved, language = listed
    a, b, c = BATCH[language]
    _open_on(win, first)
    _batch(win, card)
    word_marks.apply(language, [(c, "ignore")])
    word_marks.apply(language, [(a, "ignore")])
    word_marks.apply(language, [(a, "known")])                          # ... and one known again by a newer press
    card.all_known.click()
    assert wait_until(lambda: card.all_done is None, 3)
    assert card.marked == {a: "known", c: "ignore"}
    assert {w: m for w, m in saved().items() if m} == {a: "known", c: "ignore"}


def test_a_word_known_already_is_not_counted_and_every_word_changed_leaves_no_undo(listed):
    from app.qt import strings
    from app.services import word_marks
    win, card, (first, _second), saved, language = listed
    a, b, c = BATCH[language]
    word_marks.apply(language, [(a, "known")])                          # (the journey marked it as the card stood open)
    _open_on(win, first)
    _batch(win, card)
    assert card.all_known.text() == strings.WORDS_ALL_UNDO.format(n=2)
    for word in (b, c):
        card.clicked(_pair(card, _word_item(card, word), "known"))      # its lit ✓: cleared
    _settled(win)
    assert wait_until(lambda: _fresh(card), 3)                          # nothing of the batch left to take back
    assert {w: m for w, m in saved().items() if m} == {a: "known"}


def test_a_batch_word_whose_click_is_refused_stays_the_batchs(listed):
    from app.services.word_marks import Marked
    win, card, (first, _second), saved, language = listed
    _open_on(win, first)
    _batch(win, card)
    mark, win.words.mark = win.words.mark, lambda marks: lambda: Marked(error="Anki is writing them.", busy=True)
    card.clicked(_pair(card, _word_item(card, BATCH[language][0]), "ignore"))
    _settled(win)
    assert card.marked == {w: "known" for w in BATCH[language]} and len(card.all_done) == 3
    win.words.mark = mark
    card.all_known.click()
    assert wait_until(lambda: card.all_done is None, 3)
    assert not any(saved().values()) and card.marked == {}



# --- Mado-LT (3.0.18): an In Anki word's lit ✓ → Still learning, with the toast's Undo ------------------------------ #
# Real words: 注文の多い料理店's 看板 / 扉 / 戸口 in a Japanese learner's Anki; 招牌 / 门口 / 习惯 in a Chinese one's.
ANKI_JA = ("看板", "扉", "戸口")
ANKI_ZH = ("招牌", "门口", "习惯")


def _anki(words, leech_first=False):
    return tuple(TW.AnkiWord(w, leech_first and i == 0, 0, True, 2) for i, w in enumerate(words))


class Toasts:
    """The window's toast for the card (`PeekHost.toast`): records each (message, undo)."""

    def __init__(self):
        self.shown = []

    def __call__(self, message, undo):
        self.shown.append((message, undo))


def _kept_in_anki(peek, words=ANKI_JA, new=NEW, states=None, error=None):
    win, lst, i, provider = peek
    provider.kw = dict(new=list(new), anki=_anki(words) if isinstance(words, tuple) and isinstance(words[0], str)
                       else words)
    toasts = Toasts()
    asked = []

    def read(ws):
        asked.append(list(ws))
        return lambda: dict(states or {})
    win.words.states, win.words.toast = (read if states is not None else None), toasts
    win, card, marks, said, provider = _kept_with_marks(peek, error)
    return win, card, marks, said, toasts, asked


def test_mado_lt_an_in_anki_words_check_shows_lit_and_a_click_makes_it_still_learning_with_the_toasts_undo(peek):
    """WL ⑦: a word in Anki is known through Anki, so its ✓ shows lit; a click on it is *Still learning* — painted with
    the press (○ after it), written as the loop's mark, said in the toast whose Undo puts it back as it was."""
    from app.qt import strings
    win, card, marks, _said, toasts, _asked = _kept_in_anki(peek)
    sign = _word_item(card, "看板")
    assert word_peek.anki_word(sign.word) and word_peek.markable(sign.word)
    assert card.lit(sign.word) == "known"                                # known through Anki: lit before any click
    card.clicked(_pair(card, sign, "known"))
    assert card.marked == {"看板": "learning"} and card.lit(sign.word) is None     # painted before the write
    assert strings.WORDS_MARK_GLYPH["learning"] == "○"
    assert wait_until(lambda: marks.calls == [[("看板", "learning")]] and toasts.shown, 3)
    message, undo = toasts.shown[0]
    assert message == strings.WORDS_STILL_LEARNING.format(word="看板")
    undo()                                                              # the toast's Undo: that write, by its id
    assert wait_until(lambda: marks.undos == 1, 3) and marks.undo_ids == [1]
    assert wait_until(lambda: "看板" not in card.marked, 3)
    assert card.lit(_word_item(card, "看板").word) == "known"            # ✓ lit again


def test_mado_lt_still_learning_on_a_chinese_learners_card_reads_the_same(peek):
    """The card decides nothing per language: a Chinese learner's In Anki word reads lit and goes Still learning as a
    Japanese one does (the toast joins two words with 、 as the card names them)."""
    from app.qt import strings
    win, card, marks, _said, toasts, _asked = _kept_in_anki(peek, words=ANKI_ZH, new=("红烧肉", "饺子", "火锅"))
    for w in ("招牌", "门口"):
        card.clicked(_pair(card, _word_item(card, w), "known"))
    assert card.marked == {"招牌": "learning", "门口": "learning"}
    assert wait_until(lambda: len(marks.calls) == 2 and len(toasts.shown) == 2, 3)
    assert marks.calls == [[("招牌", "learning")], [("门口", "learning")]]
    assert toasts.shown[-1][0] == strings.WORDS_STILL_LEARNING.format(word="门口")
    assert card.lit(_word_item(card, "习惯").word) == "known"            # the one not clicked: still lit


def test_mado_lt_a_still_learning_write_that_fails_puts_the_check_back_and_says_why(peek):
    from app.qt import strings
    why = "Your known words are being updated by Anki."
    win, card, marks, said, toasts, _asked = _kept_in_anki(peek, error=why)
    card.clicked(_pair(card, _word_item(card, "扉"), "known"))
    assert card.marked == {"扉": "learning"}
    assert wait_until(lambda: said, 3) and card.marked == {}
    assert card.lit(_word_item(card, "扉").word) == "known"              # ✓ lit again
    assert said == [strings.WORDS_MARK_FAILED.format(why=why)] and toasts.shown == []    # no toast for what failed


def test_mado_lt_a_word_still_learning_from_before_reads_unlit_and_its_check_makes_it_known_again(peek):
    """What each In Anki word is now is read once when the card is kept (`word_marks.states`): one made Still learning
    on an earlier card shows its ✓ unlit; a click on it is known through Anki again — the loop's mark cleared (None),
    never a second "known" mark of the window's own."""
    win, card, marks, _said, toasts, asked = _kept_in_anki(peek, states={"戸口": "learning", "扉": None})
    assert wait_until(lambda: asked and card.anki_states == {"戸口": "learning"}, 3)
    assert asked == [list(ANKI_JA)]                                       # one read, of the card's In Anki words
    assert card.lit(_word_item(card, "戸口").word) is None
    assert card.lit(_word_item(card, "扉").word) == "known"
    card.clicked(_pair(card, _word_item(card, "戸口"), "known"))
    assert card.marked == {"戸口": "known"}
    assert wait_until(lambda: marks.calls == [[("戸口", None)]], 3)
    assert toasts.shown == []                                            # only Still learning has a toast
    assert win.words._writes.idle(5)
    QApplication.processEvents()
    assert asked == [list(ANKI_JA)]                                       # the words asked again: never read twice


def test_mado_lt_anki_closed_shows_no_pair_and_the_hover_card_marks_nothing(peek):
    """Anki absent (the card's *In Anki* says Anki didn't answer): no In Anki word to mark, nothing read; and the hover
    card (not kept) never shows a pair on an In Anki word."""
    win, card, marks, _said, toasts, asked = _kept_in_anki(peek, words="closed", states={})
    assert card.card.anki == "closed"
    assert not [it for it in card.sheet.items if it.word is not None and word_peek.anki_word(it.word)]
    QApplication.processEvents()
    assert asked == [] and marks.calls == [] and toasts.shown == []
    card.hide()
    win, lst, i, provider = peek
    provider.kw = dict(new=list(NEW), anki=_anki(ANKI_JA))
    _rest_on(lst, i)
    card = win.words.card
    assert wait_until(lambda: card.isVisible() and not card.kept and card.card.anki, 3)
    card.hovered(_word_item(card, "看板"))
    assert card.hot_item is None and card.pair_at(QPoint(0, 0)) is None


def test_mado_lt_the_windows_toast_says_still_learning_with_its_undo_and_hover(peek):
    """The shell's seam: Still learning is said in the window's usual toast, its Undo there, its hover the line that
    says how long Surasura keeps it."""
    from app.qt import strings
    win, _lst, _i, _provider = peek
    undone = []
    win._card_toast(strings.WORDS_STILL_LEARNING.format(word="看板"), lambda: undone.append(1))
    assert win.toasts.text == "看板: still learning"
    assert win.toasts.card.toolTip() == strings.WORDS_STILL_LEARNING_TIP


def test_mado_lt_a_card_closed_and_kept_again_reads_its_in_anki_words_again(peek):
    """A review's finding: the read was keyed to the row alone, so a card closed and kept again (its words reset with
    the close) skipped it — a word Still learning showed its ✓ lit, and a click wrote Still learning twice. Each keep
    reads them again; the words asked again after a mark never do."""
    win, card, marks, _said, toasts, asked = _kept_in_anki(peek, states={"看板": "learning"})
    assert wait_until(lambda: card.anki_states == {"看板": "learning"}, 3)
    card.close()
    assert wait_until(lambda: not card.isVisible(), 3)
    _win, lst, i, _provider = peek
    QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, pos=_new_part(lst, i)[1].center())
    assert wait_until(lambda: card.kept and card.card is not None and len(asked) == 2, 3)
    assert wait_until(lambda: card.anki_states == {"看板": "learning"}, 3)
    assert card.lit(_word_item(card, "看板").word) is None


def test_mado_lt_a_kept_cards_in_anki_words_leave_room_for_their_mark(peek):
    """The 150 % capture showed 看板○扉: the In Anki words flow a word gap apart, and the ○ (drawn after a word) ran into
    the next one. Kept, each leaves its mark's room before the next word, and a struggling word's badge after it."""
    from app.qt import strings
    win, card, marks, _said, toasts, _asked = _kept_in_anki(peek, words=_anki(ANKI_JA, leech_first=True))
    words = [it for it in card.sheet.items if it.word is not None and word_peek.anki_word(it.word)]
    room = max(word_peek._adv(g, "badge") for g in strings.WORDS_MARK_GLYPH.values())
    badge = next(it for it in card.sheet.items if it.text == strings.WORDS_LEECH)
    leech = next(it for it in words if it.text == ANKI_JA[0])
    assert badge.rect.left() >= leech.rect.right() + room                 # the badge after the mark's room
    young = [it for it in words if it.text != ANKI_JA[0]]
    a, b = young[0], young[1]
    assert a.rect.top() == b.rect.top() and b.rect.left() >= a.rect.right() + room
