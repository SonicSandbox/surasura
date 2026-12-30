"""Connect's actions in the window (P4.1 L2: rows 4.1.11 and 4.1.12's two hidden hooks; the P4.1 RUNBOOK's C2, C3, C6,
IK S3, S7). What the rows, Finished, the arrivals and *Needs you* ask for, routed:

- **One way to ask for mining (C2):** *Mine now* (Waiting's icon) and *Mine this* (a *Mine* status) — the rows'
  `mine_requested` —, Finished's *Mine* / *Mine it too* and the arrivals' *Mine them too* are all `Writer.ask_mining(ids)`,
  given through the drag controller's tickets (its toast's Undo, Ctrl+Z). The writer's after-commit hook
  (`shell.connect_after_commit`) then kicks Connect. A book's or a text's makes no ask: Anki Miner mines video only, so
  the bar says it waits for Anki Miner to read books (alpha 4 M1; K67, IK S3).
- ***Link…*** (No video's): the system's file picker, videos only (`runner.VIDEO_EXTENSIONS`) → `Writer.link_video`.
- ***Find its folder…*** (MV-2, Sonic: yes; a *No video* whose video left the folder it was in — Connect's line
  names it, `view_rows.Status.moved`): the system's folder picker, opened near where it was, then Settings' own *Add
  a folder…* (`settings_sources.add_folder`: `Store.add_source` and its look, on the looks' worker) — one way in;
  the store's join (MV-1) makes the show find its episodes there, and the look that recorded their videos kicks
  Connect (the shell's `_sources_looked`). Offered on the status's menu and on the episode's ⋯.
- ***Mine text*** (C6) and *Needs you*'s *Mine the text only* are gone (alpha 4 M1, Sonic 2026-10-27: "I honestly
  don't want to ever have to open anki miner. Ever."): nothing here opens Anki Miner's window. A book waits quietly
  (`view_rows`' *Waits for Anki Miner*) and Connect mines it by itself once Anki Miner reads books.
- **Connect off** (`settings_manager.connect_on` false): the rows' `connect_off` holds why (`feed.OFF_*`): their buttons
  ask nothing and their tips say why; the other asks say it in the bar. Read on a worker when the window opens and when
  Connect's switch or D29's automation is written.

- ***Make their cards*** (a gap in *Needs you*): Connect's ordinary work, never an ask (P4.1 WF, IK D-1 lean (a);
  P2.1-3): `connect.actions.make_cards` queues the gap's episodes as Connect's own jobs — nothing you deleted comes
  back — in the gap's own language, Connect is kicked, then the entry is answered as *Leave them* answers it.
- **The bulk asks** (Finished's *Mine* / *Mine it too*, the arrivals' *Mine them too*) ask by the rows' rule
  (`rows.asked_files`): never a file in Anki, being mined, or whose cards were deleted (P4.1 WF, adversary S5).
- **An episode's own ⋯** (row 28, Michi's row 24b ask): *Mine now* exactly where the episode's pill would be *Mine
  now* (`rows.action_of`, its tip the pill's), picked as the pill is clicked (`mine_row`, its ids the pill's).
- **Pressed, its pills turn at once** (round 8 row 45, the trial): each file asked for is a press of the window's
  (`mine:<language>:<id>` in `win.presses`, IK-3: the header's hairline runs with it) and is marked in each list
  (`RowsView.press_ids`, painted before the ask is handed to the writer). Its press ends when its status moves
  (Connect read the ask: `RowsView.press_moved`), the ask is refused (failed) or undone (the ticket's `told`), the
  language switches (`settle_all`), or — A-4 — `SETTLE_S` after the ask was saved: Connect not running, Anki closed, on
  battery, the pill gives way to Connect's own state and its reason (a wait is a state, never an endless *starting*).
  Saved, the feed is looked at now. Asked again while they turn, nothing is asked.
- ***Stop*** (R47, laptop rows 47 + 56; Michi's seam): a *Mining* pill whose job can still be stopped (`feed.Item.
  stoppable`, while Connect may run) is a button, and the episode's ⋯ offers *Stop mining* on the same rule
  (`rows.action_of`). Pressed, the file is a press of the window's (`stop:<language>:<job>`) and its pill reads
  *Stopping…* — painted before the stop is handed to a worker (`connect.actions.stop`, then the feed looked at now) —
  until the file leaves Mining (stopped: it waits for your *Mine now*; `RowsView.stop_moved`). Refused (the job past
  its stop point, or gone), the pill is its own again and the bar says why. This episode only: Connect goes on to the
  next (Sonic LF4-5 = A).
- ***Check again*** (Michi-NT, Mattias #XP44T6): a *Not timed* pill (listed in *Needs you*, or that entry dismissed)
  and the episode's ⋯ check its timing anew — `connect.actions.check_again` on a worker (the entry fixed, the job
  queued), then Connect kicked. Pressed, its pill turns at once (`check:<language>:<id>`, as *Mine now*'s) until its
  status moves; nothing to check again (the episode no longer waits on its timing): the bar says so.
- ***Change its video…*** (Kantan-B5, based on the approach in PR 421 by Mattias; PROVISIONAL words): a *Not timed*
  episode linked to another episode's video picks again — on its ⋯ beside *Check again* and on its *Needs you* card
  (`change_video`): the picker at the linked video's folder, the pick linked by the writer (one change, Undo), then its
  timing checked again once that change is saved. Nothing on disk moves.
- **The journey's ▷** (VIDEO-FOUND; PROVISIONAL words): a line whose video Surasura can't find — `show_video` asks for
  its folder, kept in *Videos kept elsewhere*, then for the video itself when it isn't there by its name.
Nothing here reads the store or the settings on the window's thread: the writes are the writer's, the looks a worker's.
"""
import os

import itertools
import threading

from PyQt6 import sip
from PyQt6.QtCore import QObject, QTimer
from PyQt6.QtWidgets import QApplication, QFileDialog

from app import path_utils
from app.qt import bridge, drag, item_menu, rows, strings, windows
from app.qt import press as qpress

OFF_KEYS = frozenset(("connect_enabled", "logic.automation", "automation"))
MINED = ("in_anki", "deleted")  # Kantan-B2: the statuses of a mined episode (`view_rows`): *Mine again* on its ⋯
SHOW_WAIT_S = 90.0      # VIDEO-FOUND: a picked folder's read waited for (a share's 4 levels); past it, said
SETTLE_S = 6.0          # an ask saved, then its pill's press ends (A-4: two of Connect's 3 s looks; PROVISIONAL)


def connect_off(settings):
    """Why Connect may not run now (the feed's own off line: `feed.OFF_CONNECT` / `feed.OFF_AUTOMATION`), or None."""
    from app import settings_manager
    from app.connect import feed
    if settings_manager.connect_on(settings):
        return None
    return feed._off(settings).line


def _video_patterns():
    """(A worker.) The picker's filter: the videos Connect can make cards from."""
    from app.connect import runner
    return " ".join("*" + ext for ext in runner.VIDEO_EXTENSIONS)


def _make_cards(language, gap_id):
    """(A worker.) Connect's `actions.make_cards`: the gap's episodes queued -> how many, or False."""
    from app.connect import actions
    return actions.make_cards(language, gap_id)


def _stop(language, job_id):
    """(A worker.) Connect's `actions.stop` -> True when the stop was recorded."""
    from app.connect import actions
    return actions.stop(language, job_id)


def _check_again(language, ids, settings):
    """(A worker.) Michi-NT: Connect's `actions.check_again` for each file, then Connect kicked when any was queued (a
    kick that fails leaves them queued: the next start checks them) -> the ids queued."""
    from app.connect import actions, kick
    queued = [i for i in ids if actions.check_again(language, i)]
    if queued:
        try:
            kick.kick(settings() or {})
        except Exception as e:
            print(f"Connect wasn't kicked: {e}")
    return queued


def _top_up(language, ids, settings):
    """(A worker.) TOP-UP: Connect's `actions.top_up` for the mined files `ids` (*Mine the new words*), then Connect
    kicked when any was queued (a kick that fails leaves them queued: the next start mines them) -> (the ids queued,
    {item id: (carded, turned)} of those it named nothing for: NOTHING-WHY's counts, `actions.top_up`'s `why`)."""
    from app.connect import actions, kick
    why = {}
    queued = actions.top_up(language, ids, why=why)
    if queued:
        try:
            kick.kick(settings() or {})
        except Exception as e:
            print(f"Connect wasn't kicked: {e}")
    return queued, why


def nothing_line(why):
    """NOTHING-WHY (§ 58 d ⭐, a tester's report #PZW73B; PROVISIONAL words): the bar's *Nothing new to mine* with what
    has no card from it — *n couldn't be made* (Anki Miner turned them down), *n carded elsewhere* (made from another
    episode), each word once over a show's episodes (a carded word is never also turned: `level.not_here`) — and where
    to read them (the episode's ⋯ › *Words it won't mine again…*); the old line when there are none. `why`:
    `_top_up`'s {item id: (carded, turned)}."""
    carded = {w for c, _t in (why or {}).values() for w in c}
    turned = {w for _c, t in (why or {}).values() for w, _r in t}
    parts = [strings.TOP_UP_TURNED.format(n=len(turned))] if turned else []
    parts += [strings.TOP_UP_CARDED.format(n=len(carded))] if carded else []
    return strings.TOP_UP_NOTHING_WHY.format(parts=" · ".join(parts)) if parts else strings.TOP_UP_NOTHING


class MineActions(QObject):
    """Made by the shell when it has a writer (as Finished's actions). The controller, the writer and the language are
    the window's as they are at each call (a language switch rebuilds `win.moves`: nothing here is rebuilt)."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.off = None                              # why Connect may not run (None: it may), read on a worker
        self.pick_file = lambda title, folder, patterns: QFileDialog.getOpenFileName(
            self.win, title, folder, strings.LINK_FILTER.format(patterns=patterns))[0]     # (tests replace it)
        self.pick_folder = lambda title, folder: QFileDialog.getExistingDirectory(self.win, title, folder)  # (tests)
        self.lists = [page.list for page in win.page_widgets.values() if hasattr(getattr(page, "list", None),
                                                                                  "mine_requested")]
        self.make_cards = _make_cards                # (tests replace it)
        self.stop_job = _stop                        # R47 (tests replace it)
        self.check_job = _check_again                # Michi-NT (tests replace it)
        self.top_up_job = _top_up                    # TOP-UP (tests replace it)
        self._stops = {}                             # R47: file id -> its Stop's press key
        self._asked = {}                             # round 8 row 45: file id -> (its ask's number, its press's key)
        self._asks = itertools.count(1)
        self._showing = False                        # VIDEO-FOUND: the journey's ▷ asks for a folder now
        for lst in self.lists:
            lst.press_moved = self.settle
            lst.stop_moved = self.stopped                # --- R47
            lst.stop_requested.connect(lambda row, ask: self.stop(ask))
            lst.check_requested.connect(lambda row, ask: self.check_again(ask))     # --- Michi-NT
            lst.mine_requested.connect(self.mine_row)
            lst.link_requested.connect(lambda row, ep, lst=lst: self.link(row, ep, lst))
            lst.find_folder_requested.connect(lambda row, ep: self.find_folder(ep))         # --- MV-2
        fin = getattr(win, "finished", None)
        if fin is not None:
            fin.on_mine = lambda row: self.mine_row(row, self._askable(row.episodes))      # P4.1 WF (S5)
            fin.on_mine_too = lambda row: self.mine_row(row, self._askable(row.episodes))
        tray = getattr(win, "arrivals_tray", None)
        if tray is not None:
            tray.mine_too = self.mine_ids
        needs = getattr(win, "needs_you", None)
        if needs is not None:
            needs.hooks["make_cards"] = self._needs_make_cards
            needs.hooks["try_again"] = self._needs_try_again      # Mattias #5
            needs.hooks["change_video"] = self._needs_change_video    # Kantan-B5 (PR 421)
            needs.rewire()
        items = getattr(win, "items", None)
        if items is not None:                        # --- row 28 (Michi's row 24b ask): an episode's ⋯ offers *Mine now*
            items.episode_hooks.append(self.episode_entries)
            items.row_hooks.append(self.row_entries)     # TOP-UP: a show's ⋯ offers *Mine the new words*
        win.bridge.settings_written.connect(self._settings_written)
        self.read_off()

    # --- Connect off ------------------------------------------------------------------------------------------- #
    def read_off(self):
        get = self.win.services.settings.get
        bridge.run_in_worker(lambda: connect_off(get()), then=self._off_read,
                             failed=lambda info: print(f"Connect's switch wasn't read: {info[1]}"))

    def _off_read(self, why):
        self.off = why
        for lst in self.lists:
            lst.connect_off = why

    def _settings_written(self, keys):
        if OFF_KEYS & set(keys or ()):
            self.read_off()

    # --- asking for mining (C2) ------------------------------------------------------------------------------ #
    @staticmethod
    def _askable(episodes):
        """The files of `episodes` an ask may name (`rows.asked_files`' *Mine this* rule: not in Anki, not being mined,
        their cards not deleted, on disk) -> their ids."""
        return [e.id for e in rows.asked_files("mine", episodes)]

    def mine_row(self, row, ids):
        """*Mine now* / *Mine this* / Finished's *Mine* and *Mine it too*: the ask for the files Anki Miner can mine
        (`videos_of`), the others left out and the toast saying so; none of them a video: the bar says they wait for
        Anki Miner to read books (alpha 4 M1). Nothing left to ask for: the bar says so."""
        ids = list(dict.fromkeys(ids))
        if not ids:
            self.win.say(strings.MINE_NOTHING)
            return None
        videos, other = videos_of(row, ids)
        if not videos:
            self.win.say(_waits_line(other))
            return None
        text = strings.MINE_ASKED if len(videos) == len(ids) else strings.MINE_ASKED_VIDEOS
        return self._ask(text.format(title=row.title), (row.key,), videos)

    def ask_items(self, text, ids):
        """Kura-AB3 A2 r4: *Mine now* for store items no row in view stands for (a book's first part, from *Add the
        narrator's voice*): the same ask, `text` its toast. -> the writer's number, or None."""
        return self._ask(text, (), list(dict.fromkeys(ids)))

    def mine_ids(self, ids):
        """The arrivals' *Mine them too*: of `ids`, the files the rows' rule may ask for (P4.1 WF, S5), told by the
        tray's own rows' episodes (a file the tray doesn't show isn't asked for); none left: the bar says so. Of those,
        the videos are asked for (`videos_of`, each tray row by its own files' types, as `mine_row`), the others left out
        and the toast saying so; none of them a video: the bar says they wait for Anki Miner to read books."""
        if self.off:                                 # Connect off: that is why nothing is asked, said first
            self.win.say(self.off)
            return None
        tray = getattr(self.win, "arrivals_tray", None)
        arrivals = [a for g in (getattr(tray, "groups", None) or ()) for a in g.rows]
        known = {e.id: e for a in arrivals for e in a.episodes}
        ids = self._askable([known[i] for i in dict.fromkeys(ids) if i in known])
        if not ids:
            self.win.say(strings.MINE_NOTHING)
            return None
        videos, other = set(), None
        for a in arrivals:
            v, o = videos_of(a, [e.id for e in a.episodes if e.id in ids])
            videos.update(v)
            other = other or o
        asked = [i for i in ids if i in videos]
        if not asked:
            self.win.say(_waits_line(other))
            return None
        if len(asked) < len(ids):
            text = strings.MINE_ASKED_N_VIDEOS[len(asked) == 1].format(n=len(asked))
        else:
            text = strings.MINE_ASKED_ONE if len(ids) == 1 else strings.MINE_ASKED_N.format(n=len(ids))
        return self._ask(text, (), asked)

    def _ask(self, text, keys, ids):
        """-> the writer's number, or None (Connect off: said in the bar; the store refused: the controller says)."""
        if self.off:
            self.win.say(self.off)
            return None
        moves = self.win.moves
        if moves is None or moves.refused() is not None:
            return None
        presses = qpress.presses_of(self.win)
        lang = getattr(self.win, "language", "")
        keys_of = {i: f"mine:{lang}:{i}" for i in ids}
        if all(presses.get(k).live() for k in keys_of.values()):
            return None                              # round 8 row 45: asked already, still turning — asked once
        n = next(self._asks)
        for i, key in keys_of.items():               # ... each file a press (the hairline runs, painted now) …
            qpress.begin(None, key, win=self.win, at=qpress.NOWHERE)     # (its pills are its mark: below)
            self._asked[i] = (n, key)
        for lst in self.lists:                       # ... and its pills turn now, painted before the ask is handed over
            lst.press_ids(ids)
        ticket = drag.Ticket(text, keys, ids)
        ticket.told = lambda event: self._told(event, ids, n)
        writer = moves.writer
        try:                                         # (refused: the ticket is told so: failed; the controller says why)
            return moves._give(ticket, lambda t: writer.ask_mining(ids, label=t))
        except Exception as e:                       # never a press left turning
            self.settle(ids, why=e)
            raise

    def _told(self, event, ids, n):
        """Round 8 row 45: the ask saved — Connect's feed looked at now, not at its next tick, and its presses end
        `SETTLE_S` later if Connect hasn't moved them by then (A-4); refused — failed; undone — done."""
        if event == "saved":
            if "miner" in getattr(self.win.services, "paused", ()):     # Mado-PZ: the ask waits for the resume
                self.win.say(strings.PAUSED_WAITS.format(what=strings.MINE_WAITS,
                                                         circle=strings.PAUSED_CIRCLE["miner"]))
            refresh = getattr(getattr(self.win.services, "status", None), "refresh_soon", None)
            if refresh is not None:
                refresh("connect")
            QTimer.singleShot(int(SETTLE_S * 1000), lambda: None if sip.isdeleted(self) else
                              self.settle([i for i in ids if self._asked.get(i, (None,))[0] == n]))
            return
        self.settle(ids, why=event if event == "refused" else None)

    def settle(self, ids, why=None):
        """The presses of the files `ids` end (done, or failed `why`), and their pills are their own again in every
        list."""
        presses = qpress.presses_of(self.win)
        for i in ids:
            got = self._asked.pop(i, None)
            if got is not None:
                p = presses.get(got[1])
                if p.live():
                    qpress.end(p, self.win, failed=why is not None, why=why)
        for lst in self.lists:
            lst.unpress(ids)

    def settle_all(self):
        """A language switch: no pressed Mine now (nor Stop, R47) of the language left."""
        self.settle(list(self._asked) + [i for lst in self.lists for i in lst.pressed_ids])
        self.stopped(list(self._stops) + [i for lst in self.lists for i in lst.stopping_ids])

    # --- Michi-NT: *Not timed*'s *Check again* ------------------------------------------------------------------- #
    def check_again(self, ask):
        """*Check again* on the files `ask` names (`rows.Ask`): their pills turn now — painted before the worker is
        handed the check — until their status moves (`press_moved` -> `settle`), or `SETTLE_S` after the check was
        queued; nothing queued (no episode waits on its timing any more) or a worker that failed: their pills are their
        own again and the bar says why. Connect off: nothing is checked and the bar says why. Pressed again while they
        turn: nothing."""
        if ask is None or not ask.ids:
            return None
        if self.off:
            self.win.say(self.off)
            return None
        lang = getattr(self.win, "language", "")
        ids = list(dict.fromkeys(ask.ids))
        presses = qpress.presses_of(self.win)
        keys_of = {i: f"check:{lang}:{i}" for i in ids}
        if all(presses.get(k).live() for k in keys_of.values()):
            return None                              # pressed already: still turning
        n = next(self._asks)
        for i, key in keys_of.items():
            qpress.begin(None, key, win=self.win, at=qpress.NOWHERE)     # (its pills are its mark: below)
            self._asked[i] = (n, key)
        for lst in self.lists:                       # its pills turn now, painted before the worker is handed it
            lst.press_ids(ids)
        get = self.win.services.settings.get

        def done(queued):
            if sip.isdeleted(self):
                return
            if not queued:
                self.settle(ids, why=strings.CHECK_AGAIN_NOTHING)
                self.win.say(strings.CHECK_AGAIN_NOTHING)
                return
            self._told("saved", ids, n)              # the feed looked at now; the press ends with its status

        def broke(info):
            if sip.isdeleted(self):
                return
            why = strings.CHECK_AGAIN_FAILED.format(why=info[0] if info else "")
            self.settle(ids, why=why)
            self.win.say(why)
        bridge.run_in_worker(self.check_job, lang, ids, get, then=done, failed=broke)
        return n

    # --- R47: a Mining pill's *Stop* ------------------------------------------------------------------------------ #
    def stop(self, ask):
        """*Stop* on the file `ask` names (`rows.Ask`: its job): its pill reads *Stopping…* now — painted before the
        worker is handed the stop — until the file leaves Mining (`stopped`); refused, it is its own again and the bar
        says why. Connect off: nothing is stopped and the bar says why. Pressed again meanwhile: nothing."""
        if ask is None or ask.job is None:
            return None
        if self.off:
            self.win.say(self.off)
            return None
        lang = getattr(self.win, "language", "")
        key = f"stop:{lang}:{ask.job}"
        if qpress.presses_of(self.win).get(key).live():
            return None                              # pressed already: still stopping
        ids = list(ask.ids)
        marked = [lst.press_stop(ids) for lst in self.lists]     # *Stopping…* painted now, before the worker
        shown = any(marked)                          # R47-A2: no list shows it — the press ends with the worker
        # IK-2 (intent keeper round 8, finding 2): its pill is its one mark; only a pill no list shows takes the bar's arc
        p = qpress.begin(None, key, win=self.win, at=qpress.NOWHERE if shown else None)
        for i in ids:
            self._stops[i] = key
        status = getattr(self.win.services, "status", None)

        def done(ok):
            if sip.isdeleted(self):
                return
            if not ok or not shown:
                self._end_stop(ids, why=None if ok else strings.MINE_STOP_REFUSED)
                return
            refresh = getattr(status, "refresh_soon", None)
            if refresh is not None:
                refresh("connect")                   # the feed looked at now: *Stopping…* is Connect's from there

        def broke(info):
            if not sip.isdeleted(self):
                self._end_stop(ids, why=strings.MINE_STOP_FAILED.format(why=info[0] if info else ""))
        bridge.run_in_worker(self.stop_job, lang, ask.job, then=done, failed=broke)
        return p

    def stopped(self, ids, late=False):
        """The files `ids` left Mining (stopped, or no longer mined): their Stop presses end, done. `late` (R47-A1):
        still Mining, but Connect dropped the stop as it began naming the clips — ended refused, the bar says so."""
        self._end_stop(ids, why=strings.MINE_STOP_TOO_LATE if late else None)

    def _end_stop(self, ids, why=None):
        """The Stop presses of `ids` end (done, or failed `why`); every list lets them go. `why` goes to the bar only
        when a press of this window's ended here (R47-A3: never one a language switch or the feed already ended)."""
        presses = qpress.presses_of(self.win)
        ended = False
        for i in ids:
            key = self._stops.pop(i, None)
            if key is not None and key not in self._stops.values():
                p = presses.get(key)
                if p.live():
                    qpress.end(p, self.win, failed=why is not None, why=why)
                    ended = True
        for lst in self.lists:
            lst.unstop(ids)
        if why is not None and ended:
            self.win.say(why)

    # --- row 28 (Michi's row 24b ask): an episode's own ⋯ ----------------------------------------------------- #
    def episode_entries(self, row, ep):
        """`ep`'s ⋯ (`item_menu.ItemActions.episode_hooks`): *Mine now* exactly when its pill would be *Mine now*
        (`rows.action_of`, the pill's one rule — whatever it offers *Mine now* on), its tip the pill's — Connect off,
        the entry is there and its tip says why; a write, so greyed by the menu while the store is read-only; picked,
        the pill's own path (`mine_row`: off, nothing is asked and the bar says why). R47: *Stop mining* exactly when
        its pill is *Stop* (never while Connect is off), its tip the pill's; no store write, so never greyed for one;
        picked, the pill's own `stop` — the menu has closed, so the pill shows the press. -> [Entry]"""
        if ep.status is None:
            return []
        name, tip, ask = rows.action_of(ep.status, (ep,), self.off, ep.media_word or row.media_word)
        moved = getattr(ep, "moved", None) or getattr(ep.status, "moved", None)
        if moved:                                    # --- MV-2: its video left its folder
            return [item_menu.Entry("ep-find-folder", strings.ROWS_FIND_FOLDER,
                                    strings.ROWS_FIND_FOLDER_TIP.format(folder=moved), True,
                                    payload=lambda: self.find_folder(ep), writes=True)]
        if name == rows.STOP:                        # --- R47
            return [item_menu.Entry("ep-stop", strings.MINE_STOP_ENTRY, tip, True, payload=lambda: self.stop(ask))]
        if name == rows.CHECK:                       # --- Michi-NT: no store write, so never greyed for one
            return [item_menu.Entry("ep-" + name, strings.ROWS_ACTION_NAMES[name], tip, True,
                                    payload=lambda: self.check_again(ask)),
                    # Kantan-B5 (PR 421): linked to the wrong video, it picks again — a write (greyed while read-only)
                    item_menu.Entry("ep-change-video", strings.ROWS_CHANGE_VIDEO, strings.ROWS_CHANGE_VIDEO_TIP, True,
                                    payload=lambda: self.change_video(ep.id, ep.label, ep.rel_path, keys=(row.key,)),
                                    writes=True)]
        if ep.status.kind in MINED and not ep.mining:   # --- Kantan-B2: a mined episode, its cards there or not
            return self.mined_entries(row, ep)
        if name not in ("mine-now", "try-again"):       # (Mattias #5: *Try again* where its pill is *Try again*)
            return []
        return [item_menu.Entry("ep-" + name, strings.ROWS_ACTION_NAMES[name], tip, True,
                                payload=lambda: self.mine_row(row, list(ask.ids)), writes=True)]

    # --- Kantan-B2 (a new tester, 2026-11-18: "is there a way to reset the episode to unmined?"; PROVISIONAL words)
    def mined_entries(self, row, ep):
        """A mined episode's ⋯: *Mine the new words* (TOP-UP: `top_up`; not while its stone is lit: *⛏ Mine these N*
        does its job then, FIX-PRESTUDY), *Mine again* (an ask, as *Mine now* is: the
        words whose cards you deleted come back, the cards still in Anki stay — an asked job makes only what Anki
        doesn't hold, `library.made_words_for`) and *Words it won't mine again…* (`unmined_words`, this episode's).
        -> [Entry]"""
        tip = strings.MINE_AGAIN_TIP if not self.off else strings.ROWS_ACTION_OFF.format(tip=strings.MINE_AGAIN_TIP,
                                                                                          why=self.off)
        top = [] if item_menu.lit_new(ep) else \
            [item_menu.Entry("ep-top-up", strings.TOP_UP, self._off_tip(strings.TOP_UP_TIP), True,
                             payload=lambda: self.top_up({ep.id: ep.label}), writes=True)]
        return top + [
                item_menu.Entry("ep-mine-again", strings.MINE_AGAIN, tip, True,
                                payload=lambda: self.mine_again(row, ep), writes=True),
                item_menu.Entry("ep-unmined-words", strings.UNMINED_ENTRY, strings.UNMINED_ENTRY_TIP, True,
                                payload=lambda: self.unmined_words(ep))]

    # --- TOP-UP (3.0.21, Sonic § 114 B; PROVISIONAL words): *Mine the new words* ------------------------------------ #
    def _off_tip(self, tip):
        return tip if not self.off else strings.ROWS_ACTION_OFF.format(tip=tip, why=self.off)

    def row_entries(self, row):
        """A show's ⋯ (`item_menu.ItemActions.row_hooks`): *Mine the new words* while any episode of it is mined and
        not being mined — for every such episode at once. -> [Entry]"""
        mined = [e for e in row.episodes if e.status is not None and e.status.kind in MINED and not e.mining]
        if not mined:
            return []
        return [item_menu.Entry(item_menu.HOOKED + "top-up", strings.TOP_UP, self._off_tip(strings.TOP_UP_SHOW_TIP),
                                True, payload=lambda: self.top_up({e.id: e.label for e in mined}), writes=True)]

    def top_up(self, labels):
        """*Mine the new words* on the mined files `labels` names ({id: label}): their pills turn now — painted before
        the worker is handed it — until their status moves (`press_moved` -> `settle`), or `SETTLE_S` after it was
        queued; the same words Connect tops up by itself (`connect.actions.top_up`: those no card holds and Connect
        never made), first and past the cap. Nothing to card, or a worker that failed: their pills are their own again and the bar says why.
        Connect off: nothing is asked and the bar says why. Pressed again while they turn: nothing."""
        ids = list(labels or ())
        if not ids:
            return None
        if self.off:
            self.win.say(self.off)
            return None
        lang = getattr(self.win, "language", "")
        presses = qpress.presses_of(self.win)
        keys_of = {i: f"top-up:{lang}:{i}" for i in ids}
        if all(presses.get(k).live() for k in keys_of.values()):
            return None                              # pressed already: still turning
        n = next(self._asks)
        for i, key in keys_of.items():
            qpress.begin(None, key, win=self.win, at=qpress.NOWHERE)     # (its pills are its mark: below)
            self._asked[i] = (n, key)
        for lst in self.lists:                       # its pills turn now, painted before the worker is handed it
            lst.press_ids(ids)
        get = self.win.services.settings.get

        def done(answer):
            if sip.isdeleted(self):
                return
            queued, why = answer
            if not queued:
                line = nothing_line(why)
                self.settle(ids, why=line)
                self.win.say(line)
                return
            took = set(queued)
            self.settle([i for i in ids if i not in took])
            self.win.say(strings.TOP_UP_ASKED[len(queued) == 1].format(label=labels.get(queued[0], ""),
                                                                       n=len(queued)))
            self._told("saved", list(queued), n)     # the feed looked at now; the press ends with its status

        def broke(info):
            if sip.isdeleted(self):
                return
            why = strings.TOP_UP_FAILED.format(why=info[0] if info else "")
            self.settle(ids, why=why)
            self.win.say(why)
        bridge.run_in_worker(self.top_up_job, lang, ids, get, then=done, failed=broke)

    def mine_again(self, row, ep):
        """*Mine again*: the episode asked for once more (`_ask`: one Ticket, its toast's Undo takes the ask back);
        not a video: the bar says it waits. -> the writer's number, or None."""
        videos, other = videos_of(row, [ep.id])
        if not videos:
            self.win.say(_waits_line(other))
            return None
        return self._ask(strings.MINE_AGAIN_ASKED.format(label=ep.label), (row.key,), list(videos))

    def unmined_words(self, ep):
        from app.qt import unmined_words
        return unmined_words.open_window(self.win, item_ids=(ep.id,), label=ep.label)
    # --- end row 28

    # --- Link… ------------------------------------------------------------------------------------------------ #
    def link(self, row, ep, lst=None):
        """No video's *Link…*: a video chosen in the system's picker → the writer's `link_video` (refused there with
        its words, as Needs you's). Round 8 row 45: the picker opens only after a worker (the video types), so the
        row's status turns from the press (`lst`'s, IK-2; none: the bar's arc) until the picker shows."""
        if self.win.moves is None:
            return
        from app.services import own_folder
        data, opener = path_utils.get_data_path(self.win.language), own_folder.opener_of(self.win)
        at = qpress.row_mark(lst, [ep.id], "no-media") if lst is not None else None

        def look():                                 # (the worker) the types, and where the picker starts: a7, the
            return _video_patterns(), own_folder.read(opener, data, (ep.id,), (ep.rel_path,))   # content's own

        def pick(found):
            patterns, folder = found
            moves = self.win.moves
            path = self.pick_file(strings.LINK_TITLE.format(label=ep.label), folder, patterns)
            if not path or moves is None or moves.refused() is not None:
                return
            writer = moves.writer
            moves._give(drag.Ticket(strings.LINKING_ONE.format(label=ep.label), (row.key,), (ep.id,)),
                        lambda t: writer.link_video(ep.id, path, label=t))
        qpress.run(None, ("link", ep.id), look, then=pick, failed=lambda info: self.win.say(str(info[1])),
                   win=self.win, at=at)

    # --- Kantan-B5 (Mattias's PR 421): *Change its video…* ------------------------------------------------------ #
    def change_video(self, item_id, label, rel_path=None, control=None, key=None, keys=()):
        """*Not timed*'s way out when the episode was linked to another episode's video (*Link…* shows only while it
        has none): the system's picker, videos only, opened at the folder of the video it is linked to now
        (`own_folder.read_video`, a worker); the pick linked as *Link…* links one (the writer's `link_video`: one
        change, its toast's Undo and Ctrl+Z; the newest link is the one Connect reads, `link.link`); once saved, its
        timing checked again at once (`check_job`: Connect's `check_again`, then kicked) and the bar says so. The
        video it has already: said, nothing written; refused by the store: the writer's note says why. Nothing on
        disk moves. `control` / `key`: the button pressed and its press (*Needs you*'s card); None: the bar's arc.
        `keys`: the row its ticket marks while the store is busy (the ⋯'s). Connect off: linked and its check written —
        Connect's next start checks it (its pairing moved: `runner._fit`'s re-pick). A link journalled while the store
        was busy and replayed at the next start has no ticket: the next start checks it the same way.
        -> the press, or None (pressed already, or no writer)."""
        if self.win.moves is None:
            return None
        from app.services import own_folder
        lang = getattr(self.win, "language", "")
        data, opener = path_utils.get_data_path(lang), own_folder.opener_of(self.win)

        def look():                                 # (the worker) the types, and the video it has now
            return _video_patterns(), own_folder.read_video(opener, data, item_id, rel_path)

        def pick(found):
            patterns, (folder, current) = found
            if sip.isdeleted(self) or self.win.moves is None or getattr(self.win, "language", None) != lang:
                return                              # (the window switched library meanwhile: nothing asked)
            if self.win.moves.refused() is not None:
                return                              # the store takes no change now: said (`refused`), no picker
            path = self.pick_file(strings.LINK_TITLE.format(label=label), folder, patterns)
            moves = self.win.moves
            if not path or moves is None or moves.refused() is not None or getattr(self.win, "language", None) != lang:
                return
            if current and os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(current)):
                self.win.say(strings.CHANGE_VIDEO_SAME)
                return
            ticket = drag.Ticket(strings.LINKING_ONE.format(label=label), keys, (item_id,))
            ticket.told = lambda event: self._video_changed(event, ticket, lang, item_id)
            writer = moves.writer
            moves._give(ticket, lambda t: writer.link_video(item_id, path, label=t))
        return qpress.run(control, key or ("change-video", lang, item_id), look, then=pick,
                          failed=lambda info: self.win.say(str(info[0] if info else "")), win=self.win)

    def _video_changed(self, event, ticket, lang, item_id):
        """The new link saved (never one refused, undone — its Undo pressed before it landed included — or let go):
        its timing checked again now, on a worker (`check_job`); the bar says so, and the feed and *Needs you* are
        read again (the card goes). Connect off: the check is still written (round 2 S1: `check_again` alone clears the
        old video's re-time and no-answer marks and a dismissed entry; its kick starts nothing while off), and the bar
        says the video is linked and why nothing is made."""
        if event != "saved" or ticket.change is None or ticket.undo_asked or sip.isdeleted(self):
            return
        get = self.win.services.settings.get

        def done(queued):
            if sip.isdeleted(self):
                return
            self.win.say(strings.CHANGE_VIDEO_LINKED_OFF.format(why=self.off) if self.off else
                         strings.NEEDS_CHECK_AGAIN if queued else strings.CHANGE_VIDEO_LINKED)
            refresh = getattr(getattr(self.win.services, "status", None), "refresh_soon", None)
            if refresh is not None:
                refresh("connect")
            needs = getattr(self.win, "needs_you", None)
            if needs is not None:
                needs.refresh()

        def broke(info):
            if not sip.isdeleted(self):
                self.win.say(strings.CHECK_AGAIN_FAILED.format(why=info[0] if info else ""))
        bridge.run_in_worker(self.check_job, lang, [item_id], get, then=done, failed=broke)

    def _needs_change_video(self, entry, _line=None):
        """*Not timed*'s card's *Change its video…*: the episode's own `change_video` (its label and copy from the
        entry, `services.needs`), its arc on the card's button. Another language's card: nothing asked."""
        data, needs = entry.data or {}, self.win.needs_you
        item_id = data.get("item_id")
        if item_id is None or needs is None or getattr(needs, "language", None) not in (None, self.win.language):
            return None
        return self.change_video(item_id, data.get("label") or strings.CHANGE_VIDEO_EPISODE, data.get("rel_path"),
                                 control=needs._control("change_video", entry),
                                 key=needs._press_key("change_video", entry))

    # --- MV-2: Find its folder… ------------------------------------------------------------------------------ #
    def find_folder(self, ep):
        """*Find its folder…*: the folder picker, opened at the folder above where its video was (never stat'ed here:
        the window's thread waits on no disk; the picker falls back on its own when it's gone), then Settings' *Add a
        folder…* with the folder picked (`settings_sources.add_folder`: the store's `add_source` and its look —
        refused there, greyed or said, as on Settings' page). -> True when a folder was asked for."""
        from app.qt import settings_sources
        why = settings_sources.why_not(self.win)
        if why is not None:                         # the library can't take a folder now: said, never a silent picker
            self.win.say(why)
            return False
        moved = getattr(ep, "moved", None) or getattr(getattr(ep, "status", None), "moved", None)
        where = os.path.dirname(moved) if moved else windows.content_folder()   # (Fresh-U row 11)
        folder = self.pick_folder(strings.FIND_FOLDER_TITLE.format(label=ep.label), where)
        if not folder:
            return False
        return bool(settings_sources.add_folder(self.win, self.win, folder))

    def show_video(self, asked):
        """VIDEO-FOUND, the journey's ▷ (`play.door_route`'s `asked`: the language, the episode's id, rel path, media
        and label): the window in front, *Link…*'s picker at the episode's own folder (FINDS-1230: the video itself, one
        picker; before, a folder first, which shows no file); its folder is kept in *Videos kept elsewhere*
        (`settings_store`'s write: Connect looks again too) and read now, so the show's other episodes are found by
        their names. ▶ finds the picked one by its name: nothing more; else it is linked (the writer's `link_video`).
        One at a time; a cancelled picker, or a file that is no video (said), changes nothing."""
        lang, label = asked["language"], asked["label"]
        if getattr(self.win, "language", None) != lang:
            return
        self.win.bring_to_front()                    # (pressed again: the picker open already comes back in front)
        if self._showing:
            return
        from app.connect import link
        from app.services import own_folder
        data, opener = path_utils.get_data_path(lang), own_folder.opener_of(self.win)
        self._showing = True
        failed = self._show_failed

        def guarded(step):                           # (a step that breaks lets the next press ask again)
            def run(got):
                try:
                    step(got)
                except Exception:
                    self._showing = False
                    raise
            return run

        def pick(got):
            if not self._still(lang):
                return
            patterns, start = got
            video = self.pick_file(strings.SHOW_VIDEO_TITLE.format(label=label), start or windows.content_folder(), patterns)
            if not video or not self._still(lang):
                self._showing = False
                return
            why = link.not_a_video(video)            # (`runner` is imported already: `_video_patterns`, on the worker)
            if why is not None:
                self._showing = False
                self.win.say(why)
                return
            self.win.say(strings.SHOW_VIDEO_LOOKING.format(label=label))
            self._keep_videos_in(lang, os.path.dirname(os.path.normpath(video)))
            qpress.run(None, ("show-video", "look"), lambda: self._look_there(asked),
                       then=guarded(lambda path: found(video, path)), failed=failed, win=self.win)

        def found(video, path):
            if not self._still(lang):
                return
            same = path and os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(video))
            moves = self.win.moves
            if same:
                self.win.say(strings.SHOW_VIDEO_FOUND.format(label=label))
            elif moves is not None and moves.refused() is None:     # (another found, or not read yet: his pick stands)
                moves._give(drag.Ticket(strings.LINKING_ONE.format(label=label), (), (asked["id"],)),
                            lambda t: moves.writer.link_video(asked["id"], video, label=t))
            self._showing = False
        qpress.run(None, ("show-video", "start"),
                   lambda: (_video_patterns(), own_folder.read(opener, data, (asked["id"],), (asked["rel"],))),
                   then=guarded(pick), failed=failed, win=self.win)

    def _still(self, lang):
        """The window is there and on `lang` yet; else the ask is let go."""
        if not sip.isdeleted(self) and getattr(self.win, "language", None) == lang:
            return True
        self._showing = False
        return False

    def _show_failed(self, info):
        self._showing = False
        self.win.say(str(info[0]))

    def _keep_videos_in(self, lang, folder):
        """`folder` added to `lang`'s *Videos kept elsewhere* (none when it is one already), Connect told as Settings'
        own row tells it."""
        from app.connect import settings_values, videos
        from app.qt import settings_store
        service = self.win.services.settings
        before = service.get()

        def add(settings):
            mine = videos.configured(settings, lang)
            if os.path.normcase(folder) in {os.path.normcase(os.path.normpath(f)) for f in mine}:
                return {}
            return {"connect_video_folders":
                    settings_values.folders_value(settings.get("connect_video_folders") or [], lang, mine + [folder])}
        changes = service.set_if(add)
        if changes:
            settings_store.kick_on_release(before, changes, service, win=self.win)

    def _look_there(self, asked):
        """(A worker.) The folders read again, then ▶'s own lookup -> the video's path, "" for none, None: not read yet."""
        from app.services import play
        self.win.services.settings.flush(SHOW_WAIT_S)
        looks, read = self.win.looks, threading.Event()
        if looks is not None and looks.look_for_videos() and looks.when_videos_looked(read.set) and \
                not read.wait(SHOW_WAIT_S):
            return None
        return play.to_open(asked["language"], asked["id"], asked["rel"], asked["media"])[0] or ""

    def _needs_make_cards(self, entry, _line=None):
        """A gap's *Make their cards* (P4.1 WF, IK D-1 lean (a)): Connect's ordinary work, not an ask — so no store
        write to refuse or undo later (adversary S3). On a worker: `actions.make_cards` in the entry's own language
        (*Needs you*'s, the language the gap came from — never the writer's of the language open now, adversary S4),
        Connect kicked when it queued any (as *Mine anyway* is), and only then the entry answered as *Leave them*
        answers it; the bar says how many episodes' cards come next, and *Needs you* is read again. Connect off:
        refused in the bar, nothing answered."""
        if self.off:
            self.win.say(self.off)
            return
        needs = self.win.needs_you
        gap_id = (entry.data or {}).get("gap_id")
        if needs is None or gap_id is None:
            return
        from app.services import needs as service
        make, kick, read_settings = self.make_cards, needs.connect_calls.get("kick"), needs.read_settings
        language, keys = needs.language, service.answer_keys(entry)

        def run():
            made = make(language, gap_id)
            if made is False:
                return made                         # no such gap, no ledger: nothing written, nothing answered
            if made and kick is not None:
                try:
                    kick(read_settings() or {})
                except Exception as e:              # a kick that fails leaves the jobs queued: the next start runs them
                    print(f"Connect wasn't kicked: {e}")
            service.answer(language, keys)
            return made
        needs._press("make_cards", entry, run, then=lambda made: needs._connect_done(
            _made_words(made, paused="miner" in getattr(self.win.services, "paused", ()))))   # (its arc)


    def _needs_try_again(self, entry, _line=None):
        """Mattias's field report (3.0.0, #5): *Try again* on a *Needs you* line that says Anki Miner stopped twice on a
        part — the rows' own ask for that file (C2: one way to ask, `_ask`: its pill turns, its toast with Undo), so a
        new try mines the words its cards don't hold yet. The line stays until that try goes through (fixed by itself)
        or fails again (a new line, counted again: `runner._fail_mining`). Connect off: said in the bar, nothing asked;
        another language's line (*Needs you* follows the window's): nothing asked, said."""
        item_id = (entry.data or {}).get("item_id")
        if item_id is None:
            return None
        needs = self.win.needs_you
        if needs is not None and getattr(needs, "language", None) not in (None, getattr(self.win, "language", None)):
            self.win.say(strings.MINE_NOTHING)
            return None
        return self._ask(strings.MINE_ASKED_ONE, (), [item_id])


def _waits_line(ep):
    """The bar's line for a *Mine* on files Anki Miner can't mine yet (alpha 4 M1, A4M1-3): audio's when the first such
    file is a podcast's or an audiobook's (`Episode.text`), else books'."""
    return strings.MINE_AUDIO_WAIT if getattr(ep, "text", None) == "audio" else strings.MINE_BOOKS_WAIT


def videos_of(row, ids):
    """K67 (IK S3: Anki Miner mines video only), one rule for one file and for many: of `ids`, the files that are
    videos, each by its own type (`Episode.media_word`; the row's for a first screen's cache from before — LM11b: a
    group holds several types) -> (their ids in order, the first other file's episode or None). A book's or a text's
    file counts with them once Connect mines books (Z-9: `Episode.text`, `view_rows._mines`), an audiobook's or a
    podcast's once it mines audio (Z-16)."""
    by = {e.id: e for e in row.episodes}
    word = getattr(row, "media_word", "video")
    videos, other = [], None
    for i in ids:
        ep = by.get(i)
        if ((ep.media_word if ep is not None else None) or word) == "video" or _mines_text(ep):
            videos.append(i)
        elif other is None:
            other = ep
    return videos, other


def _mines_text(ep):
    """A book's, a text's or an audio file's episode that Connect mines now (`view_rows._mines`: Z-9, Z-16)."""
    from app.services import view_rows
    text = getattr(ep, "text", False)
    return text in ("books", "audio") and view_rows._mines(text)


def _made_words(made, paused=False):
    """*Make their cards*'s line: how many come next — or, Anki Miner paused (Mado-PZ2), that they wait and which
    circle resumes them."""
    if made is False:
        return strings.MAKE_CARDS_GONE
    if not made:
        return strings.MAKE_CARDS_NONE
    if paused:
        return strings.PAUSED_WAITS.format(what=strings.MAKE_CARDS_WAIT[made == 1].format(n=made),
                                           circle=strings.PAUSED_CIRCLE["miner"])
    return strings.MAKE_CARDS_QUEUED[made == 1].format(n=made)
