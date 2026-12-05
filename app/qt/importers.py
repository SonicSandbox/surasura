"""The known-word importers (.apkg, Migaku, Jiten) and Extract, in Qt (W3.4 row 2; the RUNBOOK's row 2; the
inventory `inv-importers.md` §1–§4).

Four secondary windows, each one of a kind, each painting what `app/importers_view.py` decides. The work never runs
on this thread: a deck's fields and a Migaku export's word count are read on a worker (`bridge.run_in_worker`); the
imports, the Jiten fetch and Extract run as children (`app/services/tools.py`), jobs of the registry — `known-import`
(it shares `known-words` with the Anki sync) or `extract`. A child's lines reach the status line through a `Relay`;
its exit code decides; a failure offers *Open the log*. Replacing imports (Migaku, Jiten) read first and then ask once
with both numbers (IK-18), Cancel the default; the .apkg import asks once, naming what it adds. Jiten's key goes to
its child **by environment only** and is never saved. Closing a window never stops its child: the job carries on and
the bar shows its end.
"""
import os
import shutil
import tempfile

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel,
                             QLineEdit, QPlainTextEdit, QPushButton, QRadioButton, QSpinBox, QWidget)

from app import anki_db_import, extract, importers_view
from app.qt import bridge, confirm, removed, strings, windows
from app.qt import press as qpress
from app.services import jobs as jobs_module, tools

PREVIEW_LINES = 4


WAITS_FOR = "waits for "                                 # the registry's reason for a job held back by another


def _pick_file(parent, title, filters):
    """The OS's own file picker (allowed by the RUNBOOK) -> a path or ""."""
    path, _chosen = QFileDialog.getOpenFileName(parent, title, "", filters)
    return path


def _button(parent, text, tip, slot, kind=None):
    b = QPushButton(text, parent)
    b.setToolTip(tip)
    b.setAccessibleName(text)
    b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    if kind:
        b.setProperty("kind", kind)
    b.clicked.connect(lambda _c=False: slot())
    return b


def _line(parent, text, name="windowline"):
    label = QLabel(text, parent)
    label.setObjectName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


def _kept(plan):
    """A replace's lines for its confirmation: past Graduates' words kept, ignored words back on the list, each only
    when there are any (never "0 … kept")."""
    return "".join(f"\n{lines[n != 1].format(n=n)}." for lines, n in ((strings.KEPT_GRADUATED, plan.graduated),
                                                                     (strings.IGNORED_BACK, plan.ignored)) if n)


def _split(plan):
    """Migaku's question: how its export splits (Known · still learning or on a card · deleted · sentences left out,
    each part only when there are any) and, when some words are learning or carded, that only Known words count
    (MIGAKU-KNOWN); a list's: its words and the lines left out (MIGAKU-LIST)."""
    split = plan.split
    if split is None:
        return ""
    if plan.kind == "list":
        return "\n" + strings.LIST_SPLIT[split.known != 1].format(known=split.known) + (
            strings.LIST_SPLIT_LEFT_OUT[split.left_out != 1].format(n=split.left_out) if split.left_out else "") + "."
    line = strings.MIGAKU_SPLIT.format(known=split.known) + "".join(
        part.format(n=n) for part, n in ((strings.MIGAKU_SPLIT_LEARNING, split.learning),
                                         (strings.MIGAKU_SPLIT_DELETED, split.deleted),
                                         (strings.MIGAKU_SPLIT_LEFT_OUT[split.left_out != 1], split.left_out)) if n)
    only = strings.MIGAKU_KNOWN_ONLY if plan.added is None else strings.MIGAKU_KNOWN_ONLY_CHOICE
    return f"\n{line}." + (f"\n{only}" if split.learning else "")


def _replace_look(button, replace):
    """The add / replace question's action as its tick says: *Add* (primary) or *Replace* (danger)."""
    button.setText(strings.MIGAKU_ASK_YES if replace else strings.KNOWN_ASK_ADD)
    button.setToolTip(strings.MIGAKU_ASK_YES_TIP if replace else strings.KNOWN_ASK_ADD_TIP)
    button.setAccessibleName(button.text())
    button.setProperty("kind", "danger" if replace else "primary")
    button.style().unpolish(button)
    button.style().polish(button)


def _remove(kept):
    """A destroyed Jiten window's fetched cards (`kept[0]`, its folder): removed — the app quitting with the question
    open destroys the window with its main window, with no closeEvent."""
    folder, kept[0] = kept[0], None
    if folder:
        shutil.rmtree(folder, ignore_errors=True)


def _row(*widgets, stretch_at=None):
    box = QHBoxLayout()
    box.setContentsMargins(0, 0, 0, 0)
    for n, w in enumerate(widgets):
        box.addWidget(w, 1 if n == stretch_at else 0)
    return box


def _preview(parent, name):
    text = QPlainTextEdit(parent)
    text.setReadOnly(True)
    text.setAccessibleName(name)
    text.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    text.setMaximumHeight(text.fontMetrics().lineSpacing() * (PREVIEW_LINES + 1) + 12)
    return text


class ToolWindow(windows.SecondaryWindow):
    """A window whose writes are children: `_run` starts one as a job, its lines to the status line, its end to
    `done(code)`; *Open the log* shows after a run failed."""
    kind = "known-import"

    def __init__(self, shell, name, language=None):
        super().__init__(shell, name, language)
        self._lines = []
        self._result = None
        self.question = None                              # the open confirmation, dropped by a language switch
        self.child = None                                 # the child's job, followed while it waits (IK-58)
        self._job_state = None
        heard = getattr(shell, "bridge", None)
        if heard is not None:
            heard.jobs_changed.connect(self._follow)
        self.log_button = qpress.room(_button(self, strings.IMPORTERS_LOG, strings.IMPORTERS_LOG_TIP, self._open_log,
                                              "chip"))
        self.log_button.setVisible(False)
        self.layout().addWidget(self.log_button, 0, Qt.AlignmentFlag.AlignRight)

    def _open_log(self):
        """*Open the log*: opened on a worker (`press.open`: never the window's thread), its arc turning meanwhile."""
        qpress.open(self, tools.log_path(self.kind), control=self.log_button)

    def _run(self, label, argv, done, env=None, parse=None, after=None, on_quit="wait"):
        """`argv` as a child job of this window's kind. `parse(line)` -> a result or None (its RESULT line);
        `after(code)` runs on the tool's thread when it ends, the window open or not (a temporary file's cleanup).
        `on_quit`: a writer finishes before the app quits (`wait`: never cut between its backup or copy and its
        write); a child that only reads is cancelled."""
        self._lines, self._result = [], None
        lines, end = bridge.Relay(self), bridge.Relay(self)

        def line(text):
            found = parse(text) if parse is not None else None
            if found is not None:
                self._result = found
                return
            self._lines.append(text)
            if text.strip() and not text.startswith(" "):
                self.say(text.strip())

        def ended(code):
            self.log_button.setVisible(code != 0)
            done(code)                                    # it ends the write (`end_write`)
            self.refresh()

        lines.said.connect(self.alive(line))
        end.said.connect(self.alive(ended))

        def on_end(code):
            end.call(code)
            if after is not None:
                after(code)
        self.log_button.setVisible(False)
        self.begin_write()
        self.refresh()
        self.say(strings.IMPORTERS_BUSY)
        self.child = tools.run(self.shell.services.registry, self.kind, label, argv, env=env, on_line=lines.call,
                               on_end=on_end, on_quit=on_quit)
        self._job_state = None
        self._follow(self.shell.services.registry.snapshot())
        return self.child

    def _follow(self, views):
        """The registry's newest snapshot: while the child's job waits its turn (a sync holds the known words), the
        line says what runs first; once it runs, that it works. Repainted only when its state changed."""
        job = self.child
        if job is None or self.gone or not hasattr(job, "id"):
            return
        view = next((v for v in views if v.id == job.id), None)
        if view is None or (view.state, view.reason) == self._job_state:
            return
        self._job_state = (view.state, view.reason)
        if view.state == jobs_module.WAITING:
            reason = view.reason or ""
            self.say(strings.IMPORTERS_WAITING_FOR.format(what=reason[len(WAITS_FOR):]) if reason.startswith(WAITS_FOR)
                     else strings.IMPORTERS_WAITING.format(reason=reason))
        elif view.state == jobs_module.RUNNING:
            self.say(strings.IMPORTERS_BUSY)

    def ask(self, title, body, yes, yes_tip, on_answer, **how):
        """`confirm.ask` in this window, kept as `question` until it is answered or dropped. One question at a time and
        none while a write runs (alpha 6: three reads asked three times, and each Yes replaced the known words again):
        a newer question drops one still open, unanswered (its numbers are older); one read while a write runs is
        never asked (the write moves its numbers). -> the card, or None."""
        if self.busy():
            return None
        if self.question is not None and self.question.answer is None:
            self.question.drop()
        self.question = confirm.ask(self, title, body, yes, yes_tip, on_answer=on_answer, **how)
        return self.question

    def language_changed(self, language):
        """The open question named the other language's numbers: dropped, unanswered (AD1-12's rule)."""
        if self.question is not None:
            self.question.drop()
            self.question = None

    def _why(self):
        """The last line the child printed that says why it failed, or None."""
        for text in reversed(self._lines):
            why = importers_view.error_of(text)
            if why:
                return why
        return None

    def _wrote(self):
        """Known words written: the bar's count and the journey asked again (the automation, once it is made)."""
        automation = getattr(self.shell.services, "automation", None)
        if automation is not None:
            automation.known_changed()

    def _failed_line(self, why):
        return strings.IMPORTERS_FAILED.format(why=why) if why else strings.IMPORTERS_FAILED_PLAIN

    def refresh(self):
        """A subclass enables its controls for what it holds now."""


# --- .apkg known words (inv §2) ----------------------------------------------------------------------------------- #
class DeckWindow(ToolWindow):
    """Every word in one field of an exported deck becomes a known word (`anki_db_import`)."""

    def __init__(self, shell, language=None):
        super().__init__(shell, strings.APKG_NAME, language)
        self.deck = None
        self._reading = None
        self.body.addWidget(_line(self, strings.APKG_LINE))
        self.path = QLineEdit(self)
        self.path.setPlaceholderText(strings.APKG_FILE_HINT)
        self.path.setAccessibleName(strings.APKG_FILE_NAME)
        self.path.editingFinished.connect(lambda: self.choose(self.path.text().strip()))
        self.browse = _button(self, strings.APKG_BROWSE, strings.APKG_BROWSE_TIP, self._browse)
        self.body.addLayout(_row(self.path, self.browse, stretch_at=0))
        self.field = QComboBox(self)
        self.field.setAccessibleName(strings.APKG_FIELD_NAME)
        self.field.currentTextChanged.connect(lambda _t: self._show_sample())
        self.sample = _preview(self, strings.APKG_PREVIEW_NAME)
        self.body.addWidget(self.field)
        self.body.addWidget(self.sample)
        self.body.addWidget(_line(self, strings.APKG_EVERY_NOTE))
        self.go = _button(self, strings.APKG_IMPORT, strings.APKG_IMPORT_TIP, self._ask, "primary")
        self.body.addWidget(self.go, 0, Qt.AlignmentFlag.AlignRight)
        self.refresh()

    def _browse(self):
        path = _pick_file(self, strings.APKG_PICK_TITLE, strings.APKG_PICK_FILTER)
        if path:
            self.path.setText(path)
            self.choose(path)

    def choose(self, path):
        """A deck chosen: its fields read on a worker (a later choice wins)."""
        if path == self._reading or (self.deck is not None and path == getattr(self, "_deck_path", None)):
            return
        self.deck, self._deck_path = None, None
        self.field.clear()
        self.sample.setPlainText("")
        self.refresh()
        if not importers_view.is_deck(path):
            self._reading = None
            self.say(strings.APKG_NOT_A_DECK if path else "")
            return
        self._reading = path
        self.say(strings.APKG_READING)
        bridge.run_in_worker(anki_db_import.read_deck, path, then=self.alive(lambda d, p=path: self._read(p, d)),
                             failed=self.alive(lambda info, p=path: self._unread(p, info[0])))

    def _read(self, path, deck):
        if path != self._reading:
            return                                        # a later choice is being read
        self._reading = None
        self.deck, self._deck_path = deck, path
        self.field.blockSignals(True)
        self.field.addItems(deck.fields)
        if deck.default:
            self.field.setCurrentText(deck.default)
        self.field.blockSignals(False)
        self._show_sample()
        self.say(strings.APKG_READ.format(notes=deck.notes, fields=len(deck.fields)))
        self.refresh()

    def _unread(self, path, error):
        if path != self._reading:
            return
        self._reading = None
        self.say(strings.IMPORTERS_READ_FAILED.format(why=error))
        self.refresh()

    def _show_sample(self):
        text = self.deck.samples.get(self.field.currentText(), "") if self.deck is not None else ""
        if self.sample.toPlainText() != text:
            self.sample.setPlainText(text)
        self.refresh()

    def refresh(self):
        has = self.deck is not None
        self.field.setVisible(has)
        self.sample.setVisible(has)
        self.go.setEnabled(importers_view.can_import_deck(self._deck_path if has else None, self.deck,
                                                          self.field.currentText(), self.busy()))
        self.browse.setEnabled(not self.busy())

    def _ask(self):
        if not self.go.isEnabled():
            return
        field, deck, path, language = self.field.currentText(), self.deck, self._deck_path, self.language
        self.ask(strings.APKG_ASK_TITLE.format(language=strings.LANGUAGE_NAMES.get(language, language)),
                 strings.APKG_ASK_BODY.format(field=field, notes=deck.notes),
                 strings.APKG_ASK_YES, strings.APKG_ASK_YES_TIP,
                 on_answer=lambda yes: yes and self.start(path, field, language))

    def start(self, path, field, language):
        """The import as a child (`apkg_known_import`), in the language it was asked in."""
        return self._run(strings.APKG_NAME, ["anki_db_import.py", "--language", language, f"--file={path}",
                                             f"--field={field}"], self._done, parse=anki_db_import.parse_result)

    def _done(self, code):
        key, values = importers_view.deck_outcome(code, self._result, self._why())
        line = {"done": lambda: strings.APKG_DONE.format(**values), "nothing": lambda: strings.APKG_NOTHING,
                "failed": lambda: self._failed_line(values["why"])}[key]()
        if key == "done":
            self._wrote()
        self.say(line)
        self.end_write(line)


# --- Migaku (inv §3) ------------------------------------------------------------------------------------------------ #
class MigakuWindow(ToolWindow):
    """Migaku's database export or a list of words (`migaku_converter.read_any` tells them apart) becomes the known
    words (`migaku_converter`), after one confirmation with the numbers: with known words already there it asks add
    (the default) or replace (its tick); with none, it imports (MIGAKU-LIST)."""

    def __init__(self, shell, language=None):
        from app import migaku_converter
        super().__init__(shell, strings.MIGAKU_NAME, language)
        self.body.addWidget(_line(self, strings.MIGAKU_STEP1))
        self.code = QLineEdit(migaku_converter.CONSOLE_CODE, self)
        self.code.setReadOnly(True)
        self.code.setAccessibleName(strings.MIGAKU_CODE_NAME)
        self.copy = _button(self, strings.MIGAKU_COPY, strings.MIGAKU_COPY_TIP, self._copy)
        self.body.addLayout(_row(self.code, self.copy, stretch_at=0))
        self.body.addWidget(_line(self, strings.MIGAKU_STEP2))
        self.find = qpress.room(_button(self, strings.MIGAKU_FIND, strings.MIGAKU_FIND_TIP, self.find_it))
        self.choose = qpress.room(_button(self, strings.MIGAKU_CHOOSE, strings.MIGAKU_CHOOSE_TIP, self._choose))
        self.body.addLayout(_row(self.find, self.choose))
        self.refresh()

    def _copy(self):
        QApplication.clipboard().setText(self.code.text())
        self.say(strings.MIGAKU_COPIED)

    def find_it(self, folder=None):
        """*Find it*: the export looked for, then read, through *Choose…*'s press (`migaku:read`): a press while either
        looks or reads does nothing, so one press asks once."""
        if qpress.live(self, "migaku:read"):
            return
        self.say(strings.MIGAKU_LOOKING)
        qpress.run(self.find, "migaku:read", importers_view.find_migaku, folder, then=self.alive(self._found),
                   failed=self.alive(lambda info: self.say(strings.IMPORTERS_READ_FAILED.format(why=info[0]))),
                   win=self)

    def _found(self, answer):
        path, count = answer
        if path is None:
            self.say(strings.MIGAKU_NOT_MIGAKU if count else strings.MIGAKU_NO_DB)
            return
        self.read(path, control=self.find)

    def _choose(self):
        if qpress.live(self, "migaku:read"):
            return                                        # the file picked still being read: no second pick (P5-A1)
        path = _pick_file(self, strings.MIGAKU_PICK_TITLE, strings.MIGAKU_PICK_FILTER)
        if path:
            self.read(path, control=self.choose)

    def read(self, path, control=None):
        """Read the export's words first (a worker), then ask with both numbers. `control`: *Find it* or *Choose…*,
        pressed — its arc turns from the file picked until the question (round 8 row 45); a press of either meanwhile
        reads nothing more."""
        language = self.language
        then, failed = self.alive(lambda plan: self._ask(plan, language)), self.alive(self._unread)
        if control is not None:
            qpress.run(control, "migaku:read", importers_view.migaku_plan, path, language, then=then, failed=failed,
                       win=self)
            return
        bridge.run_in_worker(importers_view.migaku_plan, path, language, then=then, failed=failed)

    def _unread(self, info):
        from app import migaku_converter
        error = info[0]
        self.say(strings.MIGAKU_NOT_A_DB if isinstance(error, migaku_converter.NotMigaku)
                 else strings.KNOWN_UNREADABLE if isinstance(error, importers_view.KnownUnreadable)
                 else strings.IMPORTERS_READ_FAILED.format(why=error))

    def _ask(self, plan, language):
        if language != self.language:
            return                                        # read for the language the window has left
        if not plan.words:
            self.say(strings.LIST_EMPTY if plan.kind == "list" else strings.MIGAKU_EMPTY)
            return
        saved = plan.saved.strftime(strings.MIGAKU_SAVED) if plan.saved else strings.MIGAKU_SAVED_UNKNOWN
        name = strings.LANGUAGE_NAMES.get(language, language)
        parts = dict(file=os.path.basename(plan.path), time=saved, split=_split(plan), now=plan.now, after=plan.after,
                     kept=_kept(plan))
        if plan.added is None:                            # no known words yet: nothing to choose, it imports
            self.ask(strings.IMPORT_FIRST_TITLE.format(n=plan.after, language=name),
                     strings.IMPORT_FIRST_BODY.format(**parts), strings.IMPORT_FIRST_YES, strings.IMPORT_FIRST_YES_TIP,
                     default_no=bool(plan.ignored),
                     on_answer=lambda yes: yes and self.start(plan.path, language, importers_view.expect_arg(plan)))
            return
        asked = []

        def answered(yes):
            add = not asked[0].checked                    # the tick: replace instead
            if yes:
                self.start(plan.path, language, importers_view.expect_arg(plan, add), add=add)

        def build(card):
            asked.append(card)
            card.check.toggled.connect(lambda on: _replace_look(card.yes, on))

        self.ask(strings.KNOWN_ASK_TITLE.format(language=name), strings.KNOWN_ASK_BODY.format(added=plan.added, **parts),
                 strings.KNOWN_ASK_ADD, strings.KNOWN_ASK_ADD_TIP, default_no=True,
                 check=strings.KNOWN_ASK_REPLACE, check_tip=strings.KNOWN_ASK_REPLACE_TIP, build=build,
                 on_answer=answered)

    def start(self, path, language, expect=None, add=False):
        """The import as a child, in the language its numbers were read for: a replace, or an add (`add`); `expect`:
        those numbers (moved by the time it holds the lock, it writes nothing and the window asks again)."""
        argv = (["migaku_converter.py", path, "--language", language] + (["--expect", expect] if expect else [])
                + (["--add"] if add else []))
        return self._run(strings.MIGAKU_NAME, argv, lambda code: self._done(code, path, language, add))

    def _done(self, code, path=None, language=None, add=False):
        key, values = importers_view.replace_outcome(code, self._why())
        if key == "changed":
            self.say(strings.KNOWN_CHANGED)
            self.end_write()
            if path and language == self.language:
                self.read(path)                           # the numbers as they are now, asked again
            return
        done = strings.KNOWN_ADDED if add else strings.MIGAKU_DONE
        line = done if key == "done" else self._failed_line(values["why"])
        if key == "done":
            self._wrote()
        self.say(line)
        self.end_write(line)

    def refresh(self):
        for b in (self.find, self.choose):
            b.setEnabled(not self.busy())


# --- Jiten (inv §4) -------------------------------------------------------------------------------------------------- #
class JitenWindow(ToolWindow):
    """Jiten's words replace the known words (`jiten_converter`): fetched first in a child (the key by environment
    only), then one confirmation with both numbers, then the replace from the fetched cards (no second fetch).
    Japanese only."""

    def __init__(self, shell, language=None):
        super().__init__(shell, strings.JITEN_NAME, language)
        self._kept = [None]                               # the fetched cards' folder (`_folder`), in a box the
        self.destroyed.connect(lambda *_a, kept=self._kept: _remove(kept))   # window's end empties, close or not
        self.key = QLineEdit(self)
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setPlaceholderText(strings.JITEN_KEY_HINT)
        self.key.setAccessibleName(strings.JITEN_KEY_NAME)
        self.key.textChanged.connect(lambda _t: self.refresh())
        self.show_key = QCheckBox(strings.JITEN_SHOW, self)
        self.show_key.setProperty("kind", "toggle")
        self.show_key.setToolTip(strings.JITEN_SHOW_TIP)
        self.show_key.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.show_key.toggled.connect(self._show)
        self.get_key = qpress.room(_button(self, strings.JITEN_GET_KEY, strings.JITEN_GET_KEY_TIP,
                                           lambda: qpress.open(self, strings.JITEN_URL, control=self.get_key)))
        self.body.addLayout(_row(self.key, self.show_key, self.get_key, stretch_at=0))
        self.go = _button(self, strings.JITEN_IMPORT, strings.JITEN_IMPORT_TIP, self.fetch, "primary")
        self.credit = qpress.room(_button(self, strings.JITEN_CREDIT, strings.JITEN_CREDIT_TIP,
                                          lambda: qpress.open(self, strings.JITEN_CREDIT_URL, control=self.credit),
                                          "chip"))
        line = QHBoxLayout()
        line.addWidget(self.credit)
        line.addStretch(1)
        line.addWidget(self.go)
        self.body.addLayout(line)
        self.refresh()
        self.language_changed(self.language)

    @property
    def _folder(self):
        return self._kept[0]

    @_folder.setter
    def _folder(self, folder):
        self._kept[0] = folder

    def _show(self, on):
        self.key.setEchoMode(QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password)

    def language_changed(self, language):
        if self.question is not None:                     # Japanese only: the question and its cards go
            super().language_changed(language)
            self._drop_folder()
        self.say("" if language == "ja" else strings.JITEN_JAPANESE_ONLY)
        self.refresh()

    def refresh(self):
        self.go.setEnabled(self.language == "ja" and bool(self.key.text().strip()) and not self.busy())

    def fetch(self):
        """Step 1: the cards fetched into a folder of this window's own (the key in the child's environment)."""
        from app import jiten_converter
        if self.language != "ja":
            self.say(strings.JITEN_JAPANESE_ONLY)
            return None
        key = self.key.text().strip()
        if not key:
            self.say(strings.JITEN_NO_KEY)
            return None
        self._drop_folder()
        self._folder = tempfile.mkdtemp(prefix="surasura-jiten-")
        cards = os.path.join(self._folder, "cards.json")
        folder = self._folder

        def after(code):
            # On the tool's thread: the cards are kept only for a window still open to ask about them
            if code != 0 or self.gone:
                shutil.rmtree(folder, ignore_errors=True)
        job = self._run(strings.JITEN_NAME, ["jiten_converter.py", "--language", "ja", "--save-cards", cards],
                        lambda code: self._fetched(code, cards), env={jiten_converter.API_KEY_ENV: key}, after=after,
                        on_quit="cancel")
        self.say(strings.JITEN_FETCHING)
        return job

    def _fetched(self, code, cards):
        if code != 0:
            self._folder = None                           # removed by the fetch's `after`
            line = self._failed_line(self._why())
            self.say(line)
            self.end_write(line)
            return
        self.end_write()
        bridge.run_in_worker(importers_view.jiten_plan, cards, "ja", then=self.alive(self._ask),
                             failed=self.alive(self._unplanned))

    def _unplanned(self, info):
        """The fetched cards or the known words couldn't be read: said, nothing asked, the cards removed."""
        error = info[0]
        self.say(strings.KNOWN_UNREADABLE if isinstance(error, importers_view.KnownUnreadable)
                 else strings.IMPORTERS_READ_FAILED.format(why=error))
        self._drop_folder()

    def _ask(self, plan):
        if self.language != "ja":
            self._drop_folder()                           # the window left Japanese while the cards were read
            return
        if plan is None or not plan.words:
            self.say(strings.JITEN_EMPTY)
            self._drop_folder()
            return
        body = strings.JITEN_ASK_BODY.format(now=plan.now, after=plan.after, kept=_kept(plan))

        def answered(yes):
            if yes:
                self.replace(plan.path, importers_view.expect_arg(plan))
            else:
                self._drop_folder()
        self.ask(strings.JITEN_ASK_TITLE, body, strings.JITEN_ASK_YES, strings.JITEN_ASK_YES_TIP,
                 default_no=True, danger=True, on_answer=answered)

    def replace(self, cards, expect=None):
        """Step 2: the replace from the cards step 1 kept (no key, no fetch); `expect`: the numbers confirmed."""
        from app import anki_sync
        folder = self._folder
        self._folder = None                               # the child's now: removed when it ends

        def after(code):
            # On the tool's thread: the numbers moved — the cards stay for the window to ask again, if it is open
            if code == anki_sync.EXIT_CHANGED and not self.gone:
                self._folder = folder
            elif folder:
                shutil.rmtree(folder, ignore_errors=True)
        argv = ["jiten_converter.py", "--language", "ja", "--cards", cards] + (["--expect", expect] if expect else [])
        return self._run(strings.JITEN_NAME, argv, lambda code: self._done(code, cards, folder), after=after)

    def _done(self, code, cards=None, folder=None):
        key, values = importers_view.replace_outcome(code, self._why())
        if key == "changed":
            self.say(strings.KNOWN_CHANGED)
            self._folder = folder or self._folder         # kept by `after`, whichever of the two comes first
            if cards and self._folder:
                self._fetched(0, cards)                   # the same cards, the numbers as they are now (it ends the write)
            else:
                self.end_write()
            return
        line = strings.JITEN_DONE if key == "done" else self._failed_line(values["why"])
        if key == "done":
            self._wrote()
        self.say(line)
        self.end_write(line)

    def _drop_folder(self, closing=False):
        """The fetched cards' folder removed — never under a fetch still writing it, unless the window is closing (the
        fetch's `after` removes what it writes then)."""
        if self._folder and (closing or not self.busy()):
            shutil.rmtree(self._folder, ignore_errors=True)
            self._folder = None

    def closeEvent(self, event):
        self.key.clear()
        self._drop_folder(closing=True)
        super().closeEvent(event)


# --- Extract (inv §1) -------------------------------------------------------------------------------------------- #
class ExtractWindow(ToolWindow):
    """A file split into parts and added to the chosen section (`app/extract.py`, in a child)."""
    kind = "extract"

    def __init__(self, shell, language=None):
        super().__init__(shell, strings.EXTRACT_NAME, language)
        self.deck = None
        self._deck_path = None
        self._reading = None
        settings = shell.services.settings.get()
        self._length = str(settings.get("split_length", extract.DEFAULT_LENGTH) or extract.DEFAULT_LENGTH)
        self.path = QLineEdit(self)
        self.path.setPlaceholderText(strings.EXTRACT_FILE_HINT)
        self.path.setAccessibleName(strings.EXTRACT_FILE_NAME)
        self.path.editingFinished.connect(lambda: self.choose(self.path.text().strip()))
        self.browse = _button(self, strings.EXTRACT_BROWSE, strings.EXTRACT_BROWSE_TIP, self._browse)
        self.body.addLayout(_row(self.path, self.browse, stretch_at=0))
        self.name = QLineEdit(self)
        self.name.setPlaceholderText(strings.EXTRACT_OUT_HINT)
        self.name.setAccessibleName(strings.EXTRACT_OUT_NAME)
        self.name.textChanged.connect(lambda _t: (self._offer(None), self.refresh()))
        self.body.addWidget(self.name)

        # the split (anything but a deck)
        self.split_box = QWidget(self)
        split = QHBoxLayout(self.split_box)
        split.setContentsMargins(0, 0, 0, 0)
        self.by_length = QRadioButton(strings.EXTRACT_BY_LENGTH, self.split_box)
        self.by_pattern = QRadioButton(strings.EXTRACT_BY_PATTERN, self.split_box)
        self.by_length.setToolTip(strings.EXTRACT_BY_LENGTH_TIP)
        self.by_pattern.setToolTip(strings.EXTRACT_BY_PATTERN_TIP)
        self.methods = QButtonGroup(self.split_box)
        for r in (self.by_length, self.by_pattern):
            r.setProperty("kind", "choice")
            r.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            self.methods.addButton(r)
            split.addWidget(r)
        self.by_length.setChecked(True)
        self.by_length.toggled.connect(self._method_changed)
        self.by_pattern.toggled.connect(lambda _on: self.refresh())
        self.value = QLineEdit(self._length, self.split_box)
        self.value.setAccessibleName(strings.EXTRACT_VALUE_NAME)
        split.addWidget(self.value, 1)
        self.body.addWidget(self.split_box)
        self.group_box = QWidget(self)
        group = QHBoxLayout(self.group_box)
        group.setContentsMargins(0, 0, 0, 0)
        self.group = QCheckBox(strings.EXTRACT_GROUP, self.group_box)
        self.group.setProperty("kind", "toggle")
        self.group.setToolTip(strings.EXTRACT_GROUP_TIP)
        self.group.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.group.toggled.connect(lambda on: self.parts.setEnabled(on))
        self.parts = QSpinBox(self.group_box)
        self.parts.setRange(1, 999)
        self.parts.setValue(extract.DEFAULT_PARTS)
        self.parts.setAccessibleName(strings.EXTRACT_PARTS_NAME)
        self.parts.setEnabled(False)
        group.addWidget(self.group)
        group.addWidget(self.parts)
        group.addStretch(1)
        self.body.addWidget(self.group_box)

        # a deck
        self.deck_box = QWidget(self)
        deck = QHBoxLayout(self.deck_box)
        deck.setContentsMargins(0, 0, 0, 0)
        self.field = QComboBox(self.deck_box)
        self.field.setAccessibleName(strings.EXTRACT_FIELD_NAME)
        self.field.currentTextChanged.connect(lambda _t: self._show_sample())
        self.understand = QCheckBox(strings.EXTRACT_UNDERSTAND, self.deck_box)
        self.understand.setProperty("kind", "toggle")
        self.understand.setToolTip(strings.EXTRACT_UNDERSTAND_TIP)
        self.understand.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.understand.toggled.connect(lambda _on: self.refresh())
        deck.addWidget(self.field, 1)
        deck.addWidget(_line(self.deck_box, strings.EXTRACT_DECK_LINE))
        deck.addWidget(self.understand)
        self.body.addWidget(self.deck_box)
        self.sample = _preview(self, strings.EXTRACT_PREVIEW_NAME)
        self.body.addWidget(self.sample)

        # where it goes, and the button
        self.section = QComboBox(self)
        self.section.setAccessibleName(strings.EXTRACT_SECTION_NAME)
        for tier in extract.SECTIONS:
            self.section.addItem(strings.EXTRACT_SECTIONS[tier], tier)
        self.go = _button(self, strings.EXTRACT_GO, strings.EXTRACT_GO_TIP, self.check, "primary")
        line = QHBoxLayout()
        line.addWidget(self.section)
        self.section_line = _line(self, strings.EXTRACT_SECTION_LINE)      # a7: Current by default, said
        line.addWidget(self.section_line, 1)
        # Kantan-B4 (Mattias: a removed book added again said only "taken"): the file or its name is a title in
        # Removed → *Put back* (the Removed list's own command, its toast and Undo) · *Add as new*
        self.offer = None                                 # (the name check's answer, the job clicked) while they show
        self.back_door = _button(self, strings.EXTRACT_PUT_BACK, strings.EXTRACT_PUT_BACK_TIP.format(title=""),
                                 self._put_back)
        self.new_door = _button(self, strings.EXTRACT_ADD_NEW, strings.EXTRACT_ADD_NEW_TIP, self._add_new)
        for door in (self.back_door, self.new_door):
            door.setVisible(False)
            line.addWidget(door)
        line.addWidget(self.go)
        self.body.addLayout(line)
        self.refresh()

    def _browse(self):
        path = _pick_file(self, strings.EXTRACT_PICK_TITLE, strings.EXTRACT_PICK_FILTER)
        if path:
            self.path.setText(path)
            self.choose(path)

    def choose(self, path):
        """A file chosen: its name offered for the folder; a deck's fields read on a worker."""
        self._offer(None)
        if not self.name.text().strip() and path:
            self.name.setText(importers_view.default_name(path))
        if importers_view.is_deck(path) and path in (self._reading, self._deck_path):
            self.refresh()
            return
        self.deck, self._deck_path = None, None
        self.field.clear()
        self.sample.setPlainText("")
        self._reading = None
        if importers_view.is_deck(path):
            self._reading = path
            self.say(strings.APKG_READING)
            bridge.run_in_worker(anki_db_import.read_deck, path, 10,
                                 then=self.alive(lambda d, p=path: self._read(p, d)),
                                 failed=self.alive(lambda info, p=path: self._unread(p, info[0])))
        else:
            self.say("")
        self.refresh()

    def _read(self, path, deck):
        if path != self._reading:
            return
        self._reading = None
        self.deck, self._deck_path = deck, path
        self.field.blockSignals(True)
        self.field.addItems(deck.fields)
        default = importers_view.extract_field(deck.fields)
        if default:
            self.field.setCurrentText(default)
        else:
            self.field.setCurrentIndex(-1)
        self.field.blockSignals(False)
        self._show_sample()
        self.say(strings.APKG_READ.format(notes=deck.notes, fields=len(deck.fields)))

    def _unread(self, path, error):
        if path != self._reading:
            return
        self._reading = None
        self.say(strings.IMPORTERS_READ_FAILED.format(why=error))
        self.refresh()

    def _show_sample(self):
        text = self.deck.samples.get(self.field.currentText(), "") if self.deck is not None else ""
        if self.sample.toPlainText() != text:
            self.sample.setPlainText(text)
        self.refresh()

    def _method_changed(self, by_length):
        value = importers_view.split_value(by_length, self.value.text(), self._length)
        if value is not None:
            self.value.setText(value)

    def refresh(self):
        path = self.path.text().strip()
        deck = importers_view.is_deck(path)
        self.split_box.setVisible(not deck)
        self.group_box.setVisible(not deck)
        self.deck_box.setVisible(deck)
        self.sample.setVisible(deck and self.deck is not None)
        self.go.setEnabled(importers_view.can_extract(path, self.name.text(), self.field.currentText(),
                                                      self.understand.isChecked(), self.busy(), self.deck))
        self.new_door.setEnabled(self.go.isEnabled())     # Extract's own gate (review r2 S-2)

    def options(self):
        """The split as the child takes it: (method, value, parts — 0 when not grouping)."""
        method = "length" if self.by_length.isChecked() else "delimiter"
        return method, self.value.text(), (self.parts.value() if self.group.isChecked() else 0)

    def job(self):
        """What Extract runs, as the window holds it now (taken at the click: an edit during the name's check never
        changes it)."""
        method, value, parts = self.options()
        return {"path": self.path.text().strip(), "method": method, "value": value, "parts": parts,
                "section": self.section.currentData(), "field": self.field.currentText(), "language": self.language}

    def check(self):
        """Extract: the options checked here, the name on a worker (a taken one refused, its free name proposed),
        then the child. The window counts as writing from the click (one Extract at a time)."""
        if not self.go.isEnabled():
            return
        self._offer(None)
        job = self.job()
        if not importers_view.is_deck(job["path"]):
            fault = extract.check_options(job["method"], job["value"], bool(job["parts"]), job["parts"] or None)
            if fault:
                self.say(strings.EXTRACT_FAULTS[fault])
                return
        self.begin_write()
        self.refresh()
        self.say(strings.EXTRACT_CHECKING)
        bridge.run_in_worker(extract.check_name, self.name.text(), job["language"], job["path"],
                             then=self.alive(lambda answer: self._named(answer, job)),
                             failed=self.alive(lambda info: self._checked(self._failed_line(info[0]))))

    def _checked(self, line):
        """The check ended without a child: said, and the window idle again."""
        self.say(line)
        self.end_write(line)
        self.refresh()

    def _named(self, answer, job):
        if answer.name is None:
            self._checked(strings.EXTRACT_BAD_NAME)
            return
        entry = answer.removed                            # Kantan-B4: a title in Removed — never only "taken"
        if entry is not None and (not answer.taken or answer.free):
            self._offer(answer, job)
            self._checked(strings.EXTRACT_IN_REMOVED.format(title=removed.title_words(entry),
                                                            left=removed.left_words(entry)))
            return
        if entry is None and answer.free:                 # removed, its files purged since: the name is still free
            self._offer(answer, job)
            self._checked(strings.EXTRACT_REMOVED_GONE.format(name=answer.name))
            return
        if answer.taken:
            self.name.setText(answer.proposal)
            if entry is not None:                         # its name held by more than the removed one: Put back only
                self._offer(answer, job)
                self._checked(strings.EXTRACT_IN_REMOVED_TAKEN.format(
                    title=removed.title_words(entry), left=removed.left_words(entry), proposal=answer.proposal))
                return
            self._checked(strings.EXTRACT_TAKEN.format(name=answer.name, proposal=answer.proposal))
            return
        self.start(answer.name, job)
        self.end_write()                                  # the check's; the child's write goes on

    def _offer(self, answer, job=None):
        """Kantan-B4: *Put back* · *Add as new* for the title in Removed the name check met (`answer`) — *Add as new*
        only where it can take the name (free, or freed by the child: `free`) — or neither (None: a new check, another
        file or name)."""
        entry = answer.removed if answer is not None else None
        self.offer = (answer, job) if entry is not None or (answer is not None and answer.free) else None
        self.back_door.setVisible(entry is not None)
        self.new_door.setVisible(self.offer is not None and (not answer.taken or answer.free))
        if self.offer is None:
            return
        if entry is not None:
            self.back_door.setToolTip(strings.EXTRACT_PUT_BACK_TIP.format(title=removed.title_words(entry)))
        self.new_door.setToolTip(strings.EXTRACT_ADD_NEW_FREE_TIP.format(name=answer.name, proposal=answer.proposal)
                                 if answer.taken else strings.EXTRACT_ADD_NEW_TIP)

    def _put_back(self):
        """*Put back*: the Removed list's own command (`removed.give_back`: the writer's restore of this title's
        files, one toast, one Undo; its progress and place kept) — only in the library the check read."""
        if self.offer is None:
            return
        answer, job = self.offer
        title = removed.title_words(answer.removed)
        self._offer(None)
        failed = strings.EXTRACT_PUT_BACK_FAILED.format(title=title)
        if self._writing_library() != job["language"]:
            self.say(failed)                              # another library is open: its trash ids aren't these
            return
        self.say(strings.EXTRACT_PUTTING_BACK.format(title=title))     # the press's answer, at once

        def told(event):
            if event == "saved":
                self.say(strings.EXTRACT_PUT_BACK_DONE.format(title=title))
            elif event in ("refused", "ended"):
                self.say(failed)
        if removed.give_back(self.shell, answer.removed["trash_ids"], strings.REMOVED_BACK.format(title=title),
                             told=self.alive(told)) is None:
            self.say(failed)

    def _writing_library(self):
        """The language of the library the main window's writer writes now (None: none open)."""
        return getattr(getattr(getattr(self.shell, "moves", None), "writer", None), "language", None)

    def _add_new(self):
        """*Add as new*: the child as Extract's own, with `--as-new` when the removed title holds the name (it gives
        the name up in the trash first: `extract.free_name`)."""
        if self.offer is None or not self.go.isEnabled():
            return
        answer, asked = self.offer
        self._offer(None)
        job = self.job()                                  # the options as they are now (review r1 #5)
        if job["language"] != asked["language"]:
            return                                        # (another library now: the check's answer isn't its)
        if job["path"] != asked["path"]:                  # another file typed since (review r2 N-2): asked again
            self.check()
            return
        if not importers_view.is_deck(job["path"]):
            fault = extract.check_options(job["method"], job["value"], bool(job["parts"]), job["parts"] or None)
            if fault:
                self.say(strings.EXTRACT_FAULTS[fault])
                return
        self.start(answer.name, job, as_new=answer.taken)

    def trash_heard(self):
        """The trash moved (`removed.trash_heard`: a Put back, a Remove or its Undo anywhere): an offer showing is
        stale — taken away, its line with it (review r2 N-3)."""
        if self.offer is not None:
            self._offer(None)
            self.say("")

    def language_changed(self, language):
        """A language switch: the open offer was the other library's (review r1 #5)."""
        super().language_changed(language)
        self._offer(None)

    def start(self, name, job=None, as_new=False):
        """The child, every value glued to its option (a --- delimiter or a -draft name is a value, never an
        option)."""
        job = job or self.job()
        self._started = job["path"]                       # a5-2: the book a *Find its book…* waits for (`on_added`)
        argv = ["extract.py", "--language", job["language"], f"--file={job['path']}", f"--name={name}",
                "--section", job["section"]]
        if importers_view.is_deck(job["path"]):
            argv += [f"--field={job['field']}"]
        else:
            argv += ["--split", job["method"], f"--value={job['value']}", "--parts", str(job["parts"])]
        if as_new:
            argv.append("--as-new")
        return self._run(strings.EXTRACT_NAME, argv, self._done, parse=extract.parse_result)

    def _done(self, code):
        key, values = importers_view.extract_outcome(code, self._result, self._why())
        section = strings.EXTRACT_SECTIONS.get(values.get("section"), "")
        freed = getattr(self._result, "freed", None)       # Kantan-B4: *Add as new* renamed the removed one
        if key == "done":
            line = strings.EXTRACT_DONE.format(parts=values["parts"], section=section, name=values["name"])
        elif key == "processed":
            line = strings.EXTRACT_DONE_PROCESSED.format(parts=values["parts"], name=values["name"])
        elif key == "processed-only":
            line = strings.EXTRACT_PROCESSED_ONLY.format(parts=values["parts"], name=values["name"], section=section)
        elif key == "already":                          # SRC K3: never a duplicate
            line = strings.EXTRACT_ALREADY.format(title=values["title"], parts=values["parts"], name=values["name"])
        elif key == "taken":
            line = strings.EXTRACT_TAKEN.format(name=values["name"], proposal=values["name"] + " 2")
        elif key == "busy":
            line = strings.EXTRACT_FREE_BUSY.format(name=values["name"])
        elif key == "name":
            line = strings.EXTRACT_BAD_NAME
        elif key == "empty":
            line = strings.EXTRACT_EMPTY
        else:
            line = self._failed_line(values["why"])
        if freed:
            line += strings.EXTRACT_FREED.format(freed=freed)
            heard = getattr(windows.opened(self.shell, removed.WINDOW), "trash_heard", None)
            if heard is not None:
                heard()                                   # an open Removed list shows its new name
        self.say(line)
        self.end_write(line)
        waiting = getattr(self, "on_added", None)     # a5-2 (Hon): (the EPUB an audiobook waits for, its call)
        started = os.path.abspath(self._started) if getattr(self, "_started", None) else None
        if waiting is not None and started is not None and \
                os.path.normcase(started) == os.path.normcase(waiting[0]):   # that file's job, never another's
            if key == "done":
                self.on_added = None
                waiting[1](started)


# --- the doors (row 2: the importers and Extract) ------------------------------------------------------------------ #
def open_deck(shell):
    return windows.show(shell, "apkg_known", DeckWindow)


def open_migaku(shell):
    return windows.show(shell, "migaku", MigakuWindow)


def open_jiten(shell):
    return windows.show(shell, "jiten", JitenWindow)


def open_extract(shell):
    return windows.show(shell, "extract", ExtractWindow)

