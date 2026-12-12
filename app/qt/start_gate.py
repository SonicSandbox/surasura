"""The start gate (W3.5 part 3; S3.1 D3, D12): before the window's services open the library.

`gate(app) -> bool` is called by `shell.main()` after the single-instance claim and before `Services()`: the store must
not open on a library that isn't there, nor before a Start over has moved it. It asks `first_run.state()` (file checks only, ~1 ms
on an everyday start) and returns True at once — no window — when nothing needs doing. Otherwise it opens a small
window of its own and runs the application's loop until it is safe to go on (True) or the user quits (False):

  * A library folder this PC has never seen (`LIBRARY_NEW`: a new install, or a library on a drive or online not
    there yet): a welcome step, never made by itself (WZ-9 (c), Sonic 2026-10-15) — *Start my library here* the main
    button (Enter), "Already have a library on a drive or online?" in its tooltip, *Try again*, *Quit*.
  * The refusals — the library folder not there (never made by itself, D3: *Try again*, or the user's own *Start with
    a new, empty library here*), a library folder holding a program, the write check refused (Controlled Folder
    Access, D12: its steps) — each with its one sentence, *Try again* and *Quit*. (2.x's import and its screens are
    gone: lean, Sonic 2026-12-11.)
  * **Windows won't let Surasura save to the library** (Controlled folder access, 3.0.1: `first_run.run`'s `blocked`
    with reason `cfa`, `app/cfa.py`): one line and two ways out — *Move my library to C:\\Users\\<you>\\Surasura*
    (`library_move.move` on a worker: copied, checked, switched; *Moving your library…* with its progress and
    *Cancel* — a running Connect stopped first, *Stopping card making first…*, MOVE-STOPS), then *Your library has moved* with *Open Surasura* and its one *Undo* (`library_move.undo`) — and
    *Allow Surasura in Windows Security* (Windows Security's Ransomware protection page opened, both programs named),
    *Try again* once allowed, *Quit*.
  * **Start over / Put back** (Fresh library 3.0.1, `first_run.PROFILE_MOVE`; the spec §6.3–6.5): on the restart's
    own start (`gate(app, move=True)`) the move runs before anything opens — *Setting your old Surasura aside…* only
    past QUIET_SHOW s; another Surasura program still running is waited for (*Waiting for … to close*, *Not now*). A
    request found on any other start is asked (*Start over now* / *No, keep everything*), never run (P16). A move that
    didn't run says why (*Try again*, *Not now*: the window opens as it was); one a rename undid names what held it;
    one a kill stopped part way was rolled back (*everything is as it was*); one that can't be put back where it was
    (`stuck`) never opens the window (*Try again*, *Quit*); a note that can't be read is set aside on the learner's
    word only (*Set it aside*).

An everyday start that has quiet work (a Blacklist to merge, the library recorded for the first time) runs it on a
worker with no window; the window shows only if that work is refused, or after QUIET_SHOW s. All work runs on `bridge.run_in_worker`; the gate's thread only paints. Esc does nothing (the gate
is the start, not an overlay); ✕ is *Quit*. Its strings are here (`strings.py` is another agent's file); the look is
the application's (`style.apply`).
"""
import sys
import threading
import time

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from app import cfa, library_move, path_utils, theme
from app.qt import bridge, hud, style, tooltip
from app.qt import press as qpress
from app.services import first_run

# --- start_gate: the strings (RS-7: short, what it does for the user; a tip holds anything longer) ------------------ #
TITLE = "Surasura"
GETTING_READY = "Getting your library ready…"
STARTING = "Starting…"
STOPPING = "Stopping after this file…"
MISSING_HEADING = "Your library isn't there"
MISSING_LINE = "Surasura can't find {folder}. Connect its drive or go online, then try again."
NEW_HEADING = "Welcome to Surasura"
NEW_LINE = "Surasura will keep your shows, books and known words in this folder:\n{folder}"   # WZ-9 (c): welcome
PROGRAM_HEADING = "Your library folder holds a Surasura program"
PROGRAM_LINE = ("Move the program out of {folder}, or run Setup again to choose another folder for your library. Then "
                "try again.")
BLOCKED_HEADING = "Surasura can't save to your library folder"
READY_STOPPED_HEADING = "Surasura couldn't get your library ready"
CHECK_HEADING = "Surasura couldn't look at your library"
LOOKING = "Looking…"
CANCEL = "Cancel"
TRY_AGAIN = "Try again"
TRY_AGAIN_TIP = "Look again and carry on."
BLOCKED_TRY_TIP = "Look again once Surasura is allowed.\n• No need to restart."
QUIT = "Quit"
QUIT_TIP = "Close Surasura for now.\n• Nothing is lost."
NEW_HERE = "Start with a new, empty library here"
MISSING_NEW_TIP = "Make an empty library in this folder.\n• Only if your old library is gone for good."
START_HERE = "Start my library here"
START_HERE_TIP = ("Make your library in this folder and start setting up.\n"
                  "• Already have a library on a drive or online? Connect it, then press Try again.")
# Fresh library 3.0.1: Start over / Put back at the start (the mover's own refusals are `profile_reset`'s words)
MOVE_WORKING = {"start-over": "Setting your old Surasura aside…", "put-back": "Putting your Surasura back…"}
MOVE_WAITING = "Waiting for {who} to close…"
MOVE_WAITING_LINE = "Surasura goes on by itself once it has closed."
# START-OVER (3.0.24): Connect is stopped first, never waited out (the press is the learner's yes; PROVISIONAL)
MOVE_STOPPING = "Stopping card making first…"
MOVE_STOPPING_LINE = {"start-over": "Start over goes on by itself once it has stopped.",
                      "put-back": "Put back goes on by itself once it has stopped."}
MOVE_ASK_HEADING = {"start-over": "Start over is waiting", "put-back": "Put back is waiting"}
MOVE_ASK_LINE = {"start-over": "You asked to start Surasura over, but it didn't restart then. Start over now?",
                 "put-back": "You asked to put back what you had, but Surasura didn't restart then. Put it back now?"}
MOVE_NOW = {"start-over": "Start over now", "put-back": "Put it back now"}
MOVE_NOW_TIP = {"start-over": "Set everything aside in one dated backup and start setup from the beginning.",
                "put-back": "Put back what you had. What you have now goes into a backup of its own."}
MOVE_KEEP = "No, keep everything"
MOVE_KEEP_TIP = "Open Surasura as it is. Nothing is changed."
MOVE_DIDNT_HEADING = {"start-over": "Start over didn't run", "put-back": "Put back didn't run"}
MOVE_ROLLED_HEADING = {"start-over": "Start over was stopped part way", "put-back": "Put back was stopped part way"}
MOVE_ROLLED_LINE = "Everything is as it was. Try again?"
MOVE_STUCK_HEADING = "Surasura can't put everything back where it was"
MOVE_UNREADABLE_HEADING = "Surasura can't read its note of a Start over"
MOVE_NOT_NOW = "Not now"
MOVE_NOT_NOW_TIP = "Open Surasura as it is. You'll be asked again next time."
MOVE_OPEN = "Open Surasura"
MOVE_OPEN_TIP = "Open Surasura as it is."
MOVE_SET_ASIDE = "Set it aside"
MOVE_SET_ASIDE_TIP = ("Put the note aside and open Surasura.\n"
                      "• Its backups stay where they are, in each place's Backups folder.")
# 3.0.1: Windows' Controlled folder access (the words of the move itself are `library_move`'s, the line `cfa`'s)
CFA_MOVE = "Move my library to {target}"
CFA_MOVE_TIP = ("Copy your library there, check every file, then use it from there.\n"
                "• Your old folder is kept just as it was.\n"
                "• Undo is offered once it's done.")
CFA_ALLOW = "Allow Surasura in Windows Security"
CFA_ALLOW_TIP = "Open Windows Security's Ransomware protection.\n• {steps}"
CFA_ALLOWING = "{steps} Then press Try again."
CFA_TRY_TIP = "Look again once Surasura is allowed.\n• No need to restart."
LIB_MOVING = "Moving your library…"
# MOVE-STOPS (3.0.25): Connect stopped first for a move too — MOVE_STOPPING over this line (PROVISIONAL)
LIB_STOPPING_LINE = "Your library moves by itself once it has stopped."
LIB_COUNT = "Copying and checking · {done:,} of {total:,} files"
LIB_CANCEL_TIP = "Stop moving your library.\n• Nothing is changed: it stays where it is."
LIB_MOVED_HEADING = "Your library has moved"
LIB_DIDNT_HEADING = "Your library wasn't moved"
LIB_UNDO = "Undo"
LIB_UNDO_TIP = ("Use your library from its old folder again.\n"
                "• The new copy is renamed and kept, never deleted.")
LIB_OPEN = "Open Surasura"
LIB_OPEN_TIP = "Open Surasura with your library in its new folder."
LIB_SCREENS = ("cfa", "lib-moving", "lib-moved", "lib-didnt")
# Their presses (app/qt/press.py, the Qt guide's *Every press reacts at once*): each screen is its own mark (NOWHERE)
PRESS_MOVE, PRESS_UNDO, PRESS_OPEN = ("gate", "move-library"), ("gate", "undo-move"), ("gate", "open-moved")
MOVE_SCREENS = ("move-moving", "move-waiting", "move-ask", "move-didnt", "move-rolled", "move-stuck",
                "move-unreadable")

PROGRESS_EVERY = 0.05          # s: the library move's progress reaches the window at most this often
QUIET_SHOW = 0.3               # s: quiet work still running after this shows *Getting your library ready…*


class Gate(QWidget):
    """The gate's window and its steps. `result` is None until it ends (`ended`), then True (go on) / False (quit)."""

    def __init__(self, app, st, error=None, move=False):
        super().__init__(None, Qt.WindowType.Window)
        self.app = app
        self.st = st
        self.error = error
        self.move = bool(move)                    # this start is a Start over's own restart: an asked move runs (P16)
        self.moving = None                        # the move under way: its wait's cancel (a threading.Event)
        self.move_words = None                    # what the last move said (its screen's line)
        self.not_now = False                      # *Not now* pressed while another program was waited for
        self.result = None
        self.ended = False
        self.looping = False                      # inside `gate`'s run of the application's loop
        self.working = False
        self.quit_after = False
        self.cfa = None                           # the refused library's facts (`first_run.blocked`'s `cfa`)
        self.undoable = False                     # *Undo* offered (the move just done)
        self.undo_words = None                    # what the last Undo said (shown on the screen after it)
        self._cancel = threading.Event()
        self._runs = 0
        self.screen = None
        style.apply(app)                          # the shell applies the user's look again when its window opens
        self.setObjectName("startgate")
        self.setWindowTitle(TITLE)
        f = theme.text_factor(style.current()[1])
        root = QVBoxLayout(self)
        pad = round(24 * f)
        root.setContentsMargins(pad, pad, pad, pad)
        root.setSpacing(round(12 * f))
        self.heading = self._label("windowheading", root)
        self.line = self._label("windowline", root)
        self.line.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.stage = self._label("windowstatus", root)
        self.bar = QProgressBar(self)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(2)                # the hairline
        self.bar.setRange(0, 0)
        root.addWidget(self.bar)
        root.addStretch(1)
        row = QHBoxLayout()
        row.setSpacing(round(10 * f))
        self.choose_button = self._button(CFA_MOVE, CFA_MOVE_TIP, self.choose, row, "primary")
        self.fresh_button = self._button(START_HERE, START_HERE_TIP, self.fresh, row)
        self.try_button = self._button(TRY_AGAIN, TRY_AGAIN_TIP, self.try_again, row, "primary")
        row.addStretch(1)
        self.cancel_button = self._button(CANCEL, LIB_CANCEL_TIP, self.cancel, row)
        self.quit_button = self._button(QUIT, QUIT_TIP, self.quit, row)
        root.addLayout(row)
        self.setMinimumWidth(round(theme.size("dialog", style.current()[1])))
        self.tips = tooltip.Tooltips(parent=self).install(app)
        self.relay = bridge.Relay(self)
        self.relay.said.connect(self._progress)

    def _label(self, name, layout):
        label = QLabel(self)
        label.setObjectName(name)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        label.setVisible(False)
        layout.addWidget(label)
        return label

    def _button(self, label, tip, slot, row, kind=None):
        b = QPushButton(label, self)
        b.setToolTip(tip)
        b.setAccessibleName(label)
        b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        b.setAutoDefault(False)
        if kind:
            b.setProperty("kind", kind)
        b.clicked.connect(lambda _c=False: slot())
        b.setVisible(False)
        row.addWidget(b)
        return b

    # --- what it shows ----------------------------------------------------------------------------------------- #
    def _set(self, label, text):
        text = text or ""
        if label.text() != text:
            label.setText(text)
        label.setVisible(bool(text))

    def _word(self, b, text, tip, kind=None):
        """A button's words for this screen (the fresh and choose buttons say what they do here)."""
        if b.text() != text:
            b.setText(text)
            b.setAccessibleName(text)
        b.setToolTip(tip)
        if b.property("kind") != kind:
            b.setProperty("kind", kind)
            b.style().unpolish(b)
            b.style().polish(b)

    def _action(self):
        journal = (self.st or {}).get("journal") or {}
        return "put-back" if journal.get("action") == "put-back" else "start-over"

    def _move_screen(self, name, message):
        """A Start over's (or a Put back's) screen: its words and its buttons."""
        self.screen = name
        act = self._action()
        heading, line = {
            "move-moving": (MOVE_WORKING[act], None),
            "move-waiting": (message, MOVE_STOPPING_LINE[act] if message == MOVE_STOPPING else MOVE_WAITING_LINE),
            "move-ask": (MOVE_ASK_HEADING[act], MOVE_ASK_LINE[act]),
            "move-didnt": (MOVE_DIDNT_HEADING[act], message),
            "move-rolled": (MOVE_ROLLED_HEADING[act], MOVE_ROLLED_LINE),
            "move-stuck": (MOVE_STUCK_HEADING, message),
            "move-unreadable": (MOVE_UNREADABLE_HEADING, message),
        }[name]
        self._set(self.heading, heading)
        self._set(self.line, line)
        busy = name in ("move-moving", "move-waiting")
        self._set(self.stage, None)
        self.bar.setVisible(busy)
        if busy:
            self.bar.setRange(0, 0)
        self._word(self.choose_button, MOVE_NOW[act], MOVE_NOW_TIP[act], "primary")
        other = {"move-ask": (MOVE_KEEP, MOVE_KEEP_TIP, None), "move-unreadable": (MOVE_SET_ASIDE, MOVE_SET_ASIDE_TIP,
                                                                                  None),
                 "move-rolled": (MOVE_OPEN, MOVE_OPEN_TIP, None), "move-waiting": (MOVE_NOT_NOW, MOVE_NOT_NOW_TIP, None)}
        self._word(self.fresh_button, *other.get(name, (MOVE_NOT_NOW, MOVE_NOT_NOW_TIP, None)))
        self._word(self.try_button, TRY_AGAIN, TRY_AGAIN_TIP, "primary")
        shown = {"move-moving": (), "move-waiting": (self.fresh_button,),
                 "move-ask": (self.choose_button, self.fresh_button, self.quit_button),
                 "move-didnt": (self.try_button, self.fresh_button, self.quit_button),
                 "move-rolled": (self.try_button, self.fresh_button, self.quit_button),
                 "move-stuck": (self.try_button, self.quit_button),
                 "move-unreadable": (self.fresh_button, self.quit_button)}[name]
        for b in (self.choose_button, self.fresh_button, self.try_button, self.cancel_button, self.quit_button):
            b.setVisible(b in shown)
            b.setEnabled(True)
        if not self.isVisible():
            self.show()
            self.raise_()
            self.activateWindow()

    def _target(self):
        return (self.cfa or {}).get("target") or cfa.move_target()

    def _lib_screen(self, name, message):
        """Controlled folder access's screens (3.0.1): the refusal, the move under way, its answer."""
        self.screen = name
        heading = {"cfa": cfa.HEADING, "lib-moving": LIB_MOVING, "lib-moved": LIB_MOVED_HEADING,
                   "lib-didnt": LIB_DIDNT_HEADING}[name]
        self._set(self.heading, heading)
        self._set(self.line, message)
        busy = name == "lib-moving"
        self._set(self.stage, STARTING if busy else None)
        self.bar.setVisible(busy)
        if busy:
            self.bar.setRange(0, 0)
        steps = cfa.allow_steps()
        self._word(self.choose_button, CFA_MOVE.format(target=self._target()), CFA_MOVE_TIP, "primary")
        if name == "lib-moved":
            self._word(self.fresh_button, LIB_UNDO, LIB_UNDO_TIP, None)
            self._word(self.try_button, LIB_OPEN, LIB_OPEN_TIP, "primary")
        else:
            self._word(self.fresh_button, CFA_ALLOW, CFA_ALLOW_TIP.format(steps=steps), None)
            self._word(self.try_button, TRY_AGAIN, CFA_TRY_TIP if name == "cfa" else TRY_AGAIN_TIP, None)
        self._word(self.cancel_button, CANCEL, LIB_CANCEL_TIP, None)
        shown = {"cfa": (self.choose_button, self.fresh_button, self.try_button, self.quit_button),
                 "lib-moving": (self.cancel_button,),
                 "lib-moved": (self.try_button, self.fresh_button) if self.undoable else (self.try_button,),
                 "lib-didnt": (self.try_button, self.quit_button)}[name]
        for b in (self.choose_button, self.fresh_button, self.try_button, self.cancel_button, self.quit_button):
            b.setVisible(b in shown)
            b.setEnabled(True)
        if not self.isVisible():
            self.show()
            self.raise_()
            self.activateWindow()

    def show_screen(self, name, message=None):
        """One of: preparing, missing, new, program, blocked, stopped, check — its words and its buttons; a Start
        over's own (`MOVE_SCREENS`); Controlled folder access's (`LIB_SCREENS`)."""
        if name in MOVE_SCREENS:
            self._move_screen(name, message)
            return
        if name in LIB_SCREENS:
            self._lib_screen(name, message)
            return
        self.screen = name
        st = self.st or {}
        library = st.get("library") or ""
        heading, line = {
            "preparing": (GETTING_READY, None),
            "missing": (MISSING_HEADING, MISSING_LINE.format(folder=library)),
            "new": (NEW_HEADING, NEW_LINE.format(folder=library)),
            "program": (PROGRAM_HEADING, PROGRAM_LINE.format(folder=library)),
            "blocked": (BLOCKED_HEADING, message),
            "stopped": (READY_STOPPED_HEADING, message),
            "check": (CHECK_HEADING, message),
        }[name]
        self._set(self.heading, heading)
        self._set(self.line, line)
        busy = name == "preparing"
        self._set(self.stage, STARTING if busy else None)
        self.bar.setVisible(busy)
        if busy:
            self.bar.setRange(0, 0)
        self._word(self.fresh_button, *(START_HERE, START_HERE_TIP, "primary") if name == "new" else
                   (NEW_HERE, MISSING_NEW_TIP, None))
        self._word(self.try_button, TRY_AGAIN, BLOCKED_TRY_TIP if name == "blocked" else TRY_AGAIN_TIP,
                   None if name == "new" else "primary")
        shown = {"preparing": (),
                 "missing": (self.try_button, self.fresh_button, self.quit_button),
                 "new": (self.fresh_button, self.try_button, self.quit_button)}.get(
            name, (self.try_button, self.quit_button))
        for b in (self.choose_button, self.fresh_button, self.try_button, self.cancel_button, self.quit_button):
            b.setVisible(b in shown)
            b.setEnabled(True)
        if not self.isVisible():
            self.show()
            self.raise_()
            self.activateWindow()

    def _progress(self, value):
        if value and value[0] == "lib-wait":
            if not self.ended and self.screen == "lib-moving" and not self._cancel.is_set():
                self._lib_waiting(value[1])
            return
        if value and value[0] == "lib-move":
            _kind, done, total = value
            if not self.ended and self.screen == "lib-moving" and not self._cancel.is_set():
                self._set(self.stage, LIB_COUNT.format(done=done, total=total))
                if self.bar.maximum() != max(1, total):
                    self.bar.setRange(0, max(1, total))
                self.bar.setValue(min(done, total))
            return
        if value and value[0] == "move-wait":
            if not self.ended and self.working:
                self._waiting(value[1])

    # --- the steps --------------------------------------------------------------------------------------------- #
    def start(self):
        """Decide the first screen from the state (or run the quiet work of an everyday start)."""
        if self.st is None:
            self.show_screen("check", str(self.error or ""))
            return
        kind = self.st["state"]
        if kind == first_run.PROFILE_MOVE:
            journal = self.st.get("journal") or {}
            if journal.get("status") == "unreadable":
                from app import profile_reset
                self.show_screen("move-unreadable", profile_reset.UNREADABLE.format(path=journal.get("path")))
            elif journal.get("status") == "asked" and not self.move:
                self.show_screen("move-ask")                 # P16: never run unasked
            else:
                self._run_move()
        elif kind == first_run.LIBRARY_MISSING:
            self.show_screen("missing")
        elif kind == first_run.HOLDS_PROGRAM:
            self.show_screen("program")
        elif kind == first_run.LIBRARY_NEW:
            self.show_screen("new")
        else:
            self._run(quiet=True)

    def _run(self, fresh=False, quiet=False):
        self.working = True
        self._cancel = threading.Event()
        self._runs += 1
        if not quiet or self.isVisible():         # (quiet work after Try again: the shown window says it works)
            self.show_screen("preparing")
        else:
            QTimer.singleShot(round(QUIET_SHOW * 1000), lambda n=self._runs: self._slow(n))
        bridge.run_in_worker(first_run.run, self.st, cancel=self._cancel.is_set, fresh=fresh,
                             then=self._ran, failed=self._crashed)

    # --- Fresh library: the move at the start ------------------------------------------------------------------- #
    def _run_move(self):
        """The journal run (`first_run.run(move=True)`, on a worker): a line only past QUIET_SHOW s (renames take well
        under a second); another program's mark waited for, said (`_waiting`)."""
        self.working = True
        self._runs += 1
        self.moving = threading.Event()
        if self.isVisible():
            self.show_screen("move-moving")
        else:
            QTimer.singleShot(round(QUIET_SHOW * 1000), lambda n=self._runs: self._slow_move(n))
        relay = self.relay

        def on_wait(holders):
            relay.call(("move-wait", holders))
        bridge.run_in_worker(first_run.run, self.st, cancel=self.moving, move=True, on_wait=on_wait,
                             then=self._moved, failed=self._crashed)

    def _slow_move(self, run):
        if not self.ended and self.working and run == self._runs and self.screen != "move-waiting":
            self.show_screen("move-moving")

    def _waiting(self, holders):
        """Another program waited for: one the learner closes is named first; Connect alone is being stopped."""
        from app import profile_reset
        holders = holders or [{}]
        first = next((h for h in holders if h.get("kind") != profile_reset.CONNECT), None)
        if first is None:
            self.show_screen("move-waiting", MOVE_STOPPING)
            return
        who = profile_reset.WHO.get(first.get("kind"), "another Surasura program")
        self.show_screen("move-waiting", MOVE_WAITING.format(who=who))

    def _moved(self, result):
        self.working = False
        self.moving = None
        if self.ended:
            return
        if self.quit_after:
            self.finish(False)
            return
        move = result.get("move") or {}
        status, words = move.get("status") or result.get("status"), move.get("words") or result.get("message")
        not_now, self.not_now = self.not_now, False
        if not_now and status == "refused":       # *Not now* ended the wait: nothing moved, the window as it was
            self.finish(True)                     # (the wait over before the press: the move's own answer rules —
            return                                #  never a window over a move that ran or got stuck, G3)
        self.move_words = words
        if status in ("done", "none", "asked") and not (status == "asked" and self.move):
            if status == "asked":
                self.show_screen("move-ask")
            else:
                self._after_move()
        elif status == "rolled-back":
            self.show_screen("move-rolled")
        elif status == "stuck":
            self.show_screen("move-stuck", words)
        elif status == "refused" and move.get("reason") == "unreadable":
            self.show_screen("move-unreadable", words)
        else:                                     # refused (the request kept) or undone (a rename held: all undone)
            self.show_screen("move-didnt", words)

    def _after_move(self):
        """The move settled: the start's state looked at again (the window opens, or the next screen)."""
        self._looking()
        bridge.run_in_worker(first_run.state, then=self._after_looked, failed=self._look_failed)

    def _after_looked(self, st):
        if self.ended:
            return
        self.st, self.error = st, None
        if st["state"] == first_run.PROFILE_MOVE and (st.get("journal") or {}).get("status") == "asked":
            self.finish(True)                     # *Not now*'s request kept: the window opens, asked next time
        elif not first_run.needs_run(st):
            self.finish(True)
        else:
            self.start()

    def _move_now(self):
        """*Start over now* (the learner's yes, P16) / *Try again*: a request taken back since is asked again first."""
        if self.working:
            return
        from app import profile_reset
        journal = (self.st or {}).get("journal") or {}
        if profile_reset.pending() is None:       # rolled back or undone: the request gone with it
            try:
                profile_reset.request(journal.get("action") or profile_reset.START_OVER, journal.get("backup"))
            except profile_reset.MoveRefused as e:
                self.show_screen("move-didnt", e.words)
                return
        self.move = True
        self._run_move()

    def _move_other(self):
        """The screen's other button: *No, keep everything* (the request taken back), *Not now* (kept: asked next
        time; a wait ended), *Open Surasura*, *Set it aside* (an unreadable note, on the learner's word)."""
        from app import profile_reset
        if self.screen == "move-waiting":
            if self.moving is not None:
                self.moving.set()                 # the wait ends; the move answers refused, nothing moved
            self.not_now = True
            return
        if self.working:
            return
        if self.screen == "move-ask":
            profile_reset.cancel_request()
            self._after_move()
        elif self.screen == "move-unreadable":
            if profile_reset.set_aside_journal():
                self._after_move()
            else:
                self.show_screen("move-unreadable", self.line.text())
        elif self.screen == "move-rolled":
            self._after_move()
        else:
            self.finish(True)                     # *Not now*: the request kept, the window as it was

    def _slow(self, run):
        """Quiet work still running: say so (a start with nothing on screen looks dead)."""
        if not self.ended and self.working and run == self._runs and not self.isVisible():
            self.show_screen("preparing")

    def _ran(self, result):
        self.working = False
        if self.ended:
            return
        if self.quit_after:
            self.finish(False)
            return
        status, reason = result["status"], result.get("reason")
        if status == "done":
            self.finish(True)
        elif status == "blocked" and reason == "cfa":
            self.cfa = result.get("cfa") or {}
            self.show_screen("cfa", result["message"])
            if self.undo_words:                   # just undone: what Undo did, under the refusal's line
                self._set(self.stage, self.undo_words)
                self.undo_words = None
        elif status == "blocked":
            self.show_screen("blocked", result["message"])
        elif reason == "library_missing":
            self.show_screen("missing")
        elif reason == "library_new":
            self.show_screen("new")
        elif reason == "holds_program":
            self.show_screen("program")
        else:
            self.show_screen("stopped", result["message"])

    # --- Controlled folder access: *Move my library*, its Undo, *Allow* (3.0.1) ---------------------------------- #
    def _move_library(self):
        if self.working or qpress.live(self, PRESS_MOVE):
            return                                # (pressed already: nothing of the running move is touched)
        self.working = True
        self.undoable = False
        self._cancel = threading.Event()
        self.show_screen("lib-moving")            # the press's mark: its own screen, painted before the work starts
        relay = self.relay

        def progress(done, total):
            relay.call(("lib-move", done, total))

        def on_wait(holders):
            relay.call(("lib-wait", holders))
        if qpress.run(None, PRESS_MOVE, library_move.move, self._target(), _throttled_files(progress),
                      self._cancel.is_set, on_wait, then=self._library_moved, failed=self._crashed, win=self,
                      at=qpress.NOWHERE) is None:
            self.working = False                  # (live already: the press under way answers)

    def _lib_waiting(self, holders):
        """MOVE-STOPS: *Move my library* waits for another program (`library_move.move`'s `on_wait`) — `_waiting`'s
        rule: one the learner closes is named first; Connect alone is being stopped. *Cancel* stays. None left (the
        wait over): *Moving your library…* again."""
        from app import profile_reset
        if not holders:
            self._set(self.heading, LIB_MOVING)
            self._set(self.line, None)
            return
        first = next((h for h in holders if h.get("kind") != profile_reset.CONNECT), None)
        if first is None:
            self._set(self.heading, MOVE_STOPPING)
            self._set(self.line, LIB_STOPPING_LINE)
            return
        self._set(self.heading, MOVE_WAITING.format(who=library_move.WHO.get(first.get("kind"),
                                                                             "another Surasura program")))
        self._set(self.line, MOVE_WAITING_LINE)

    def _library_moved(self, result):
        self.working = False
        if self.ended:
            return
        if self.quit_after:
            self.finish(False)
            return
        if result.get("status") == "done":
            _paths_moved()
            self.undoable = library_move.can_undo() is not None
            self.show_screen("lib-moved", result.get("words"))
        else:
            self.show_screen("lib-didnt", result.get("words"))

    def _undo_library(self):
        if self.working or not self.undoable:
            return
        self.working = True
        self._looking()                           # the press's mark: LOOKING on the stage line, buttons held
        if qpress.run(None, PRESS_UNDO, library_move.undo, then=self._library_undone, failed=self._crashed,
                      win=self, at=qpress.NOWHERE) is None:
            self.working = False

    def _library_undone(self, result):
        self.working = False
        self.undoable = False
        if self.ended:
            return
        if self.quit_after:                       # ✕ while it undid: quit, never open over the learner's ✕
            _paths_moved()
            self.finish(False)
            return
        _paths_moved()
        if result.get("status") != "done":
            self.show_screen("lib-didnt", result.get("words"))
            return
        self.undo_words = result.get("words")
        self._after_move()                        # the old library again: the gate looks at it (CFA's screen again)

    def _allow(self):
        """Windows Security's Ransomware protection page, and the steps to allow both programs on the screen."""
        cfa.open_settings()
        self._set(self.stage, CFA_ALLOWING.format(steps=cfa.allow_steps()))

    def _crashed(self, info):
        self.working = False
        if self.ended:
            return
        if self.quit_after:
            self.finish(False)
            return
        if self.screen in LIB_SCREENS:
            self.show_screen("lib-didnt", str(info[0]))
            return
        if self.screen in MOVE_SCREENS or (self.st or {}).get("state") == first_run.PROFILE_MOVE:
            from app import profile_reset
            journal = profile_reset.pending() or {}
            in_flight = journal.get("status") in (profile_reset.MOVING, profile_reset.DONE, "unreadable")
            self.show_screen("move-stuck" if in_flight else "move-didnt", str(info[0]))   # never *Not now* over a
            return                                                                          # journal in flight (G3)
        self.show_screen("stopped", str(info[0]))

    def try_again(self):
        """Look again (on a worker): the start goes on from its new state. A Start over's screen: the move again
        (`_move_now`; a stuck one settles from where it is)."""
        if self.working:
            return
        if self.screen in MOVE_SCREENS:
            self._move_now()
            return
        if self.screen == "lib-moved":            # *Open Surasura*: the gate looks at the moved library and goes on
            self.undoable = False
            self._looking()                       # the press's mark: LOOKING on the stage line, buttons held
            qpress.run(None, PRESS_OPEN, first_run.state, then=self._after_looked, failed=self._look_failed,
                       win=self, at=qpress.NOWHERE)
            return
        self._looking()
        bridge.run_in_worker(first_run.state, then=self._looked_again, failed=self._look_failed)

    def _looking(self):
        for b in (self.choose_button, self.fresh_button, self.try_button):
            b.setEnabled(False)
        self._set(self.stage, LOOKING)

    def _looked_again(self, st):
        if self.ended:
            return
        self.st, self.error = st, None
        self.start()

    def _look_failed(self, info):
        if not self.ended:
            self.st, self.error = None, info[0]
            self.start()

    def choose(self):
        """The main button of a waiting Start over's screen (*Start over now*, `_move_now`) and of Controlled folder
        access's (*Move my library*)."""
        if self.screen in MOVE_SCREENS:
            self._move_now()
        elif self.screen == "cfa":
            self._move_library()

    def fresh(self):
        if self.screen in MOVE_SCREENS:
            self._move_other()
            return
        if self.screen == "cfa":
            self._allow()
            return
        if self.screen == "lib-moved":
            self._undo_library()
            return
        if not self.working:
            self._run(fresh=True)

    def cancel(self):
        """Stop the library's move between two files: nothing is changed."""
        if self.working and not self._cancel.is_set():
            self._cancel.set()
            self.cancel_button.setEnabled(False)
            self._set(self.stage, STOPPING)

    def quit(self):
        """Quit now — or, while the library moves, once it has stopped between two files."""
        if self.ended:
            return
        if self.working:
            self.quit_after = True
            self.cancel()
            if self.moving is not None:           # a Start over waiting for another program: the wait ends (nothing
                self.moving.set()                 # moved, the request kept) and the gate quits
            self.quit_button.setEnabled(False)
            return
        self.finish(False)

    def finish(self, ok):
        if self.ended:
            return
        self.ended, self.result = True, bool(ok)
        self.tips.uninstall(self.app)
        self.hide()
        self.deleteLater()
        if self.looping:
            self.app.exit(0)

    # --- keys and ✕ -------------------------------------------------------------------------------------------- #
    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:      # the start's window: Esc closes nothing
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.screen == "new":
            focused = self.focusWidget()          # WZ-9 (c): Enter is *Start my library here* — or the button the
            target = focused if isinstance(focused, QPushButton) else self.fresh_button     # keyboard is on
            if target.isVisible() and target.isEnabled():
                event.accept()
                target.click()
                return
        super().keyPressEvent(event)

    def closeEvent(self, event):
        if self.ended:
            event.accept()
            return
        event.ignore()                            # ✕ is Quit (once a running move has stopped)
        self.quit()


def _throttled_files(call):
    """The move's `progress(done, total)` handed on at most every PROGRESS_EVERY s, and always its last file."""
    last = {"t": 0.0}

    def tick(done, total):
        now = time.monotonic()
        if done >= total or now - last["t"] >= PROGRESS_EVERY:
            last["t"] = now
            call(done, total)
    return tick


def _paths_moved():
    """The library folder changed under this process (a move or its Undo, before anything opened it): library.json is
    read again, and the two modules that keep `results` from their import follow it."""
    path_utils.forget_library()
    for name in ("app.analyzer", "app.static_html_generator"):
        module = sys.modules.get(name)
        if module is not None and hasattr(module, "RESULTS_DIR"):
            module.RESULTS_DIR = path_utils.get_user_file("results")


def gate(app, move=False):
    """Before `Services()`: True when the window may open the library, False to quit (see the module docstring).
    `move`: this start is a Start over's own restart (`shell.move_mark`): an asked move runs here (P16)."""
    try:
        st, error = first_run.state(), None
    except Exception as e:                        # an unexpected read failure: the gate says so, never guesses
        st, error = None, e
    hud.mark("gate")
    if st is not None and not first_run.needs_run(st):
        return True
    g = Gate(app, st, error, move=move)
    g.start()
    if not g.ended:
        keep = app.quitOnLastWindowClosed()
        app.setQuitOnLastWindowClosed(False)      # the gate's window hiding must never quit the window's loop
        g.looping = True
        try:
            app.exec()
        finally:
            g.looping = False
            app.setQuitOnLastWindowClosed(keep)
    return bool(g.result)
