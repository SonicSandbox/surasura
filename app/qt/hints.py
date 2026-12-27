"""The window's one-time hints (the help cards' spec §6.7, WP6; HC-3, PROVISIONAL): one shared helper for every hint
shown once — W-1's `keep_watched` (the first mark), the star ask, and the three moments that confused most (HC-3):

- `first_card_wait` — the first time card making waits on Anki (*Cards wait: Anki isn't open*);
- `first_amber` — the first time a circle turns amber (*A decision waits for you: press the amber circle*);
- `first_auto_generate` — the first background Generate (*Your journey is catching up with your moves*).

**Once** — settings.json's `hints_seen` (outside the run signature: no new setting) holds each hint shown: per library
(the hint's name with the library store's id, W-1's rule) or, for the star ask, per install. A hand-edited value that
isn't a list reads as none seen. Recorded as it shows: shown is never again, whatever happens next.

**Never over anything** (star_ask's rule, review A-2): a hint never replaces a live toast (its Undo would be lost),
and never shows during a drag, setup, the sort screen or while the window is minimised — it is owed then and shown at
the moment's next coming (`again`); **never two in one minute** (`GAP_S`). Each HC-3 hint is a toast with *Why?* → its
help card.
"""
import time

from app.qt import strings
from app.services import causes

GAP_S = 60.0                        # never two hints within this many seconds
HC3 = ("first_card_wait", "first_amber", "first_auto_generate")
CARD = {"first_card_wait": "cards", "first_amber": "circles", "first_auto_generate": "generate"}


class Hints:
    """One per window (the shell's), on the window's thread. `clock`: a test's stand-in (`time.monotonic`)."""

    def __init__(self, win, clock=None):
        self.win = win
        self.clock = clock or time.monotonic
        self.last = None                # when the newest hint showed (the clock's)
        self.owed = {}                  # name -> the show it waits to run (blocked when its moment came)
        self.shown = []                 # names shown this session (tests)
        self.done = set()               # hint ids found seen: never read again this session (each snapshot asks)

    # --- the one record --------------------------------------------------------------------------------------- #
    def seen_list(self):
        value = self.win.services.settings.get().get("hints_seen")
        return [h for h in value if isinstance(h, str)] if isinstance(value, (list, tuple)) else []

    def hint_id(self, name, per_library=True):
        """`name`'s id: with the library store's id (W-1: never keyed by the language), or `name` alone per install;
        None while the library's id isn't read yet."""
        if not per_library:
            return name
        store_id = None
        try:
            reader = getattr(getattr(self.win, "moves", None), "reader", None)
            store_id = reader.store_id() if reader is not None else None
        except Exception:
            pass
        return f"{name}:{store_id}" if store_id else None

    def unseen(self, name, per_library=True):
        """`name`'s id when it hasn't shown yet, else None (also when the settings can't keep it: never every time)."""
        hint = self.hint_id(name, per_library)
        if hint is None:
            return None
        try:
            return None if hint in self.seen_list() else hint
        except Exception:
            return None

    def mark(self, hint):
        """`hint` recorded as shown (its key alone written: the settings service's rule)."""
        seen = self.seen_list()
        if hint not in seen:
            self.win.services.settings.set({"hints_seen": seen + [hint]})

    # --- when ------------------------------------------------------------------------------------------------- #
    def blocked(self, toast_ok=False):
        """Whether a hint would cover something now: a live toast (`toast_ok`: the hint *is* that toast — W-1's), a
        drag, setup, the sort screen, a minimised window."""
        win = self.win
        services = getattr(win, "services", None)
        setup = getattr(services, "setup_open", None)
        toasts = getattr(win, "toasts", None)
        sorting = win.__dict__.get("_sort_screen") if hasattr(win, "__dict__") else None
        minimized = getattr(win, "isMinimized", None)
        card = win.__dict__.get("_help_card") if hasattr(win, "__dict__") else None
        try:
            covered = card is not None and card.isVisible()          # a help card's sheet over the window
        except RuntimeError:
            covered = False
        return (toasts is None or bool(getattr(toasts, "dragging", False)) or covered
                or (not toast_ok and bool(getattr(toasts, "alive", False)))
                or (setup is not None and setup.is_set()) or sorting is not None
                or (minimized is not None and minimized()))

    def too_soon(self):
        return self.last is not None and self.clock() - self.last < GAP_S

    def once(self, name, show, per_library=True, toast_ok=False, owe=True):
        """Show hint `name` once (`show()` makes its toast): now if nothing holds it, else owed for its next moment
        (`again`; `owe=False`: the moment itself asks again while it lasts — an HC-3 hint is never shown after its
        moment has passed). -> True when it showed."""
        hint = self.hint_id(name, per_library)
        if hint is None or hint in self.done:
            return False
        try:
            seen = hint in self.seen_list()
        except Exception:
            seen = True                     # nowhere to keep it: never a hint shown every time
        if seen:
            self.done.add(hint)             # never read again this session
            self.owed.pop(name, None)
            return False
        if self.blocked(toast_ok) or self.too_soon():
            if owe:
                self.owed[name] = (show, per_library, toast_ok)
            return False
        self.owed.pop(name, None)
        try:
            self.mark(hint)                 # recorded first: shown is never again
        except Exception:
            return False
        self.last = self.clock()
        self.done.add(hint)
        self.shown.append(name)
        show()
        return True

    def again(self):
        """A moment to show what's owed (the window's next view, a job's change): the oldest owed hint, if free."""
        for name, (show, per_library, toast_ok) in list(self.owed.items()):
            if self.once(name, show, per_library, toast_ok):
                return True
        return False

    # --- HC-3: the three moments ---------------------------------------------------------------------------------- #
    def hc3_done(self):
        """Whether the three HC-3 hints are all shown here (each snapshot stops looking then)."""
        ids = [self.hint_id(name) for name in HC3]
        return all(i is not None and i in self.done for i in ids)

    def toast(self, name, words):
        """An HC-3 hint's toast: its words, and *Why?* → its card."""
        cause = causes.Cause(strings.HINT_WHY[name], None, CARD[name])
        return lambda: self.win.toasts.show(words, why=cause)

    def jobs(self, views):
        """(Each registry snapshot.) The first card wait on Anki, the first background Generate."""
        if self.owed:
            self.again()
        if len(self.done) >= len(HC3) and self.hc3_done():
            return
        live = [v for v in views if v.state in ("queued", "waiting", "running")]
        wait = next((v for v in live if v.kind == "mine-anki" and v.reason), None)
        if wait is not None:                # (asked again by each snapshot while it lasts: never owed past it)
            self.once("first_card_wait", self.toast("first_card_wait", strings.HINT_CARD_WAIT.format(
                reason=wait.reason)), owe=False)
        if any(v.kind == "generate" and v.automatic and v.state == "running" for v in live):
            self.once("first_auto_generate", self.toast("first_auto_generate", strings.HINT_AUTO_GENERATE), owe=False)

    def coverage_moved(self, language, words, sentences):
        """COVERAGE-SENT: once per language, the note that Coverage % now counts sentences, and what the learner's word
        target became (the Generate that moved it, `Services._coverage_moved`)."""
        self.once(f"coverage_moved:{language}", lambda: self.win.toasts.show(
            strings.HINT_COVERAGE_MOVED.format(words=words, sentences=sentences)), per_library=False)

    def whole_words(self, language, words):
        """Once per language, the note that the words made whole which were known by their pieces were marked known
        (`services.new_words`), with *Undo*: those marks cleared on a worker; one that couldn't be is offered again."""
        from app.qt import press
        from app.services import new_words
        services, toasts = self.win.services, self.win.toasts

        def undo():
            def failed(_info=None):
                toasts.show(strings.WHOLE_WORDS_UNDO_FAILED, undo=undo, long=True)

            def done(result):
                if result is None or result.error is not None:
                    return failed()
                toasts.show(strings.WHOLE_WORDS_UNDONE)
            press.run(None, "words:whole-undo", new_words.undo, language, words, services.mark_words,
                      then=done, failed=failed, win=self.win)
        self.once(new_words.hint(language), lambda: toasts.show(
            strings.whole_words_known(words), undo=undo, long=True, tip=strings.WHOLE_WORDS_TIP), per_library=False)

    def strip(self, states):
        """(The strip's states, each refresh.) The first amber circle."""
        if any(st.needs and st.go is not None for st in states.values()):
            self.once("first_amber", self.toast("first_amber", strings.HINT_AMBER), owe=False)
