"""*Make my new cards again…*'s sheet (REMAKE-KEEP, 3.0.22; PROVISIONAL words): the remake's count
(`tidy.remake_plan`) as a small table inside the window's one confirmation card (`confirm.ask(build=)`) — one row per
reason, its count, and **Goes** / **Stays**; the flags split by colour with what each means (the review loop's Ignore
and Swap, Junban's *set aside for later*, the learner's own), each with Anki's own flag colour as a chip beside its
words (`theme.ANKI_FLAG`, never themed: a colour is never the only copy of anything). Two ticks, off: *from before
Surasura* and *flagged and asked for*; each moves its rows between Goes and Stays live, and the card's title says the
number that goes (Yes is greyed while nothing does). Nothing here runs anything: the asker reads `before` / `wide` at
the answer.

The rows split every card the count read, once, in every state of the ticks (`rows`): a flagged or asked-for card from
before sits in *From before Surasura* while that tick is off, and in its flag's (or *asked for*'s) row once it is on —
it goes only with both ticks.
"""
from PyQt6.QtCore import QObject, QRectF, Qt
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QCheckBox, QGridLayout, QLabel, QWidget

from app import theme
from app.qt import settings_strings as S
from app.qt import style

MADE, BEFORE, FLAG, ASKED, KEPT = "made", "before", "flag", "asked", "kept"


def _kept_label(why):
    from app.connect import tidy, undo
    named = {tidy.KNOWN_MOVE: S.REMAKE_ROW_KNOWN, undo.STUDIED: S.REMAKE_ROW_STUDIED}
    return named.get(why) or (str(why)[:1].upper() + str(why)[1:])


def rows(plan, before, wide):
    """The table for the ticks `before` / `wide` -> [{"key", "label", "flag" (its chip's flag, or None), "n",
    "goes"}], in the sheet's order: made by Surasura · from before · each flag · asked for · then what always stays
    (Known's move, studied, the rest by count). The same rows whatever the ticks (a row is left out only when it is 0
    in every state of them), so a tick changes only counts and Goes / Stays."""
    from app.connect.settings_values import FLAG_COLOURS
    from app.connect import tidy, undo
    plan = plan or {}
    flagged, asked = list(plan.get("flagged") or ()), dict(plan.get("asked") or {})
    from_before = sum(int(f.get("before") or 0) for f in flagged) + int(asked.get("before") or 0)
    out = []

    def add(key, label, now, most, goes, flag=None):
        if most > 0:
            out.append({"key": key, "label": label, "flag": flag, "n": now, "goes": goes})

    made = len(plan.get("made") or ())
    add(MADE, S.REMAKE_ROW_MADE, made, made, True)
    b = len(plan.get("before") or ())
    add(BEFORE, S.REMAKE_ROW_BEFORE, b + (0 if before else from_before), b + from_before, bool(before))
    for f in flagged:
        m, fb, flag = int(f.get("made") or 0), int(f.get("before") or 0), int(f.get("flag") or 0)
        colour = FLAG_COLOURS[flag - 1] if 1 <= flag <= len(FLAG_COLOURS) else str(flag)
        means = S.REMAKE_FLAG_MEANS.get(f.get("kind"), S.REMAKE_FLAG_MEANS["yours"])
        add(f"{FLAG}:{flag}:{f.get('kind')}", S.REMAKE_ROW_FLAG.format(colour=colour, means=means),
            m + (fb if before else 0), m + fb, bool(wide), flag)
    m, ab = int(asked.get("made") or 0), int(asked.get("before") or 0)
    add(ASKED, S.REMAKE_ROW_ASKED, m + (ab if before else 0), m + ab, bool(wide))
    kept = dict(plan.get("kept") or {})
    first = [w for w in (tidy.KNOWN_MOVE, undo.STUDIED) if w in kept]
    rest = sorted((w for w in kept if w not in first),   # vet: ok — `first` holds at most 2 reasons
                  key=lambda w: (-int(kept[w]), str(w)))
    for why in first + rest:
        add(f"{KEPT}:{why}", _kept_label(why), int(kept[why]), int(kept[why]), False)
    return out


def ticks_of(plan):
    """Which ticks the sheet offers -> (before, wide, forced): a tick only when it can move a card; `forced` when
    nothing goes without a tick and only cards from before could (no flagged or asked-for card): the sheet asks about
    them alone, no tick (REMAKE 2's rule)."""
    plan = plan or {}
    flagged, asked = list(plan.get("flagged") or ()), dict(plan.get("asked") or {})
    w = sum(int(f.get("made") or 0) + int(f.get("before") or 0) for f in flagged)
    w += int(asked.get("made") or 0) + int(asked.get("before") or 0)
    b = len(plan.get("before") or ()) + sum(int(f.get("before") or 0) for f in flagged) + int(asked.get("before") or 0)
    forced = not plan.get("made") and not w and bool(plan.get("before"))
    return (b > 0 and not forced), w > 0, forced


def any_go(plan):
    """Can anything go, whatever is ticked?"""
    return any(r["goes"] and r["n"] for r in rows(plan, True, True))


def going(plan, before, wide):
    """How many cards go with these ticks (the title's number)."""
    return sum(r["n"] for r in rows(plan, before, wide) if r["goes"])


class Chip(QWidget):
    """A flag's colour as Anki paints it: a small dot beside its row's words."""

    def __init__(self, flag, parent):
        super().__init__(parent)
        self.flag = flag
        side = round(10 * theme.text_factor(style.current()[1]))
        self.setFixedSize(side, side)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(style.qcolor(theme.ANKI_FLAG[self.flag]))
        p.drawEllipse(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5))
        p.end()


class RemakeSheet(QObject):
    """The table and its two ticks, made into `card` (`confirm.ask(build=)`) above its words. `before` / `wide`: the
    ticks as they are now (the asker reads them at the answer)."""

    def __init__(self, card, plan):
        super().__init__(card)
        self.card, self.plan = card, plan or {}
        offer_before, offer_wide, self.forced = ticks_of(self.plan)
        self.before, self.wide = self.forced, False
        f = theme.text_factor(style.current()[1])
        box = card.layout()
        self.table = QWidget(card)
        self.table.setObjectName("remaketable")
        self.table.setAccessibleName(S.REMAKE_TABLE_NAME)
        grid = QGridLayout(self.table)
        grid.setContentsMargins(0, round(4 * f), 0, round(4 * f))
        grid.setHorizontalSpacing(round(10 * f))
        grid.setVerticalSpacing(round(4 * f))
        grid.setColumnStretch(1, 1)
        self.cells = {}
        for i, r in enumerate(rows(self.plan, self.before, self.wide)):
            if r["flag"]:
                grid.addWidget(Chip(r["flag"], self.table), i, 0, Qt.AlignmentFlag.AlignVCenter)
            label = self._label(r["label"])
            count = self._label("")
            count.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            state = self._label("")
            grid.addWidget(label, i, 1)
            grid.addWidget(count, i, 2)
            grid.addWidget(state, i, 3)
            self.cells[r["key"]] = (label, count, state)
        box.insertWidget(1, self.table)
        self.tick_before = self._tick(S.REMAKE_BEFORE, S.REMAKE_BEFORE_TIP) if offer_before else None
        self.tick_wide = self._tick(S.REMAKE_WIDE, S.REMAKE_WIDE_TIP) if offer_wide else None
        at = 2
        for tick in (self.tick_before, self.tick_wide):
            if tick is not None:
                box.insertWidget(at, tick)
                at += 1
        card.ring = lambda: [t for t in (self.tick_before, self.tick_wide) if t is not None]
        self.show()

    def _label(self, text):
        label = QLabel(text, self.table)
        label.setObjectName("confirmline")
        label.setTextFormat(Qt.TextFormat.PlainText)
        return label

    def _tick(self, text, tip):
        tick = QCheckBox(text, self.card)
        tick.setToolTip(tip)
        tick.setAccessibleName(text)
        tick.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        tick.toggled.connect(self._ticked)
        return tick

    def _ticked(self, _on=False):
        self.before = self.forced or bool(self.tick_before is not None and self.tick_before.isChecked())
        self.wide = bool(self.tick_wide is not None and self.tick_wide.isChecked())
        self.show()
        if self.card.isVisible():
            self.card.place()                               # (a title that wraps differently)

    def show(self):
        """Every row's count and Goes / Stays, the title and Yes, for the ticks as they are."""
        for r in rows(self.plan, self.before, self.wide):
            _label, count, state = self.cells[r["key"]]
            count.setText(S.REMAKE_ROW_COUNT.format(n=r["n"]))
            state.setText(S.REMAKE_GOES if r["goes"] else S.REMAKE_STAYS)
            name = "confirmhead" if r["goes"] else "confirmline"   # what goes reads first (ink, heavier)
            if state.objectName() != name:
                state.setObjectName(name)
                state.style().unpolish(state)
                state.style().polish(state)
        n = going(self.plan, self.before, self.wide)
        if self.forced:
            title = S.REMAKE_ASK_BEFORE_ONE if n == 1 else S.REMAKE_ASK_BEFORE.format(n=n)
        else:
            title = S.REMAKE_ASK_NONE if not n else S.REMAKE_ASK_ONE if n == 1 else S.REMAKE_ASK.format(n=n)
        self.card.title.setText(title)
        self.card.setAccessibleName(title)
        if self.card.yes is not None:
            self.card.yes.setEnabled(n > 0)
        self.count = n
