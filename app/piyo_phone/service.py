"""The window's side of Piyo on the phone: when the listener (`server`) runs, and on which network.

**It listens only while all of these hold**, and closes as soon as one doesn't:
- the learner's switch is on (settings.json `piyo_phone`) in a Japanese library, where its rows are (`piyo_phone.wanted`);
- this computer is on the network a phone was linked on (`network.networks`: the same router, never merely a private
  address), or *Link a phone*'s card is open, which listens on the network this computer goes out by now;
- the window runs (`close`, at quit).

So the switch alone opens nothing: Windows' firewall asks at the first *Link a phone*, beside the card that says what to
answer. While a phone is linked the network is looked at again every WATCH_S, and at each call before it is answered
(`server.Server.here`): a laptop opened at a cafe answers nobody, whatever address it gets there.

Every call here may touch a file, the network's tables or its sockets: a worker's work, never the window's thread;
`close` alone may be the window's (it never asks the network; a call inside gets `server.STOP_WAIT_S` to be answered).

`tests/test_piyo_phone_service.py`.
"""
import logging
import threading

from app import piyo_phone
from app.piyo_phone import link as linking
from app.piyo_phone import days, live, network, prepare, server, tutor
from app.services import window_idle

WATCH_S = 20.0

log = logging.getLogger(__name__)


class NotNow(Exception):
    """No phone can be linked now: `why` is "network" (this computer is on none), "off", or "fault"."""

    def __init__(self, why, message=""):
        super().__init__(message or why)
        self.why = why


class Phone:
    """`settings()` the settings now; `changed()` (any thread) once the listener or a phone moved; `on_call(line)` for
    the log. `where` is the tests'."""

    def __init__(self, settings, changed=None, on_call=None, where=None):
        self._settings, self._changed, self._on_call = settings, changed or (lambda: None), on_call
        self._where = where
        self._lock = threading.RLock()          # what is kept here: held for a moment, never while the network is asked
        self._following = threading.Lock()      # one `follow` at a time: the newest look at the network is the last
        self._link = self._server = self._fault = self._watcher = None
        self._prepare, self._live, self._tutor = prepare.Prepare(settings), live.Live(settings), tutor.Tutor(settings)
        self._inviting = False
        self._closed = threading.Event()

    def link(self):
        with self._lock:
            if self._link is None:
                self._link = linking.Link(where=self._where, changed=self._changed)
            return self._link

    def _wanted(self):
        return not self._closed.is_set() and piyo_phone.wanted(self._settings())

    def _expected(self):
        """Somebody may call: a card is open, or a phone is linked."""
        return self._wanted() and (self._inviting or bool(self.link().networks()))

    def follow_soon(self):
        window_idle.thread(self.follow, name="piyo-phone-follow", tier=window_idle.T2).start()

    def follow(self):
        """Listening or not, and where, as the switch, the phones and the network say now. A listener that can't start
        is a fault to show, never raised."""
        if not piyo_phone.uses_claude(self._settings()):
            self._tutor.stop()                  # (outside the locks: a line being read aloud is finished first)
            self._live.stop()
            self._prepare.stop()
        with self._following:
            found = network.networks() if self._expected() else []
            with self._lock:
                moved = self._settle(found)
        if moved:
            self._changed()

    def _settle(self, found):
        """(Under both locks.) The listener on the network it belongs on among `found`, or none -> whether it moved."""
        wanted = None
        if self._expected():
            linked = self.link().networks()
            wanted = found[0] if self._inviting and found else next((n for n in found if n.id in linked), None)
            if self._watcher is None:
                self._watcher = window_idle.thread(self._watch, name="piyo-phone-watch", tier=window_idle.T2)
                self._watcher.start()
        else:                                   # (nobody may call: a code left open is dead too)
            self._inviting = False
            if self._link is not None:
                self._link.close_code()
        before = (self._server and self._server.network, self._fault)
        if self._server is not None and self._server.network != wanted:
            self._stop()
        self._fault = None
        if wanted is not None and self._server is None:
            try:
                self._server = server.Server(self.link(), wanted, ports=server.PORTS, settings=self._settings,
                                             on_call=self._on_call, here=lambda: self._still_on(wanted),
                                             prepare=self._prepare, live=self._live, tutor=self._tutor).start()
            except Exception as e:
                self._fault = str(e) or type(e).__name__
                if self._fault != before[1]:    # (tried again at every look: said once)
                    log.exception("the phone's listener didn't start")
        return before != (self._server and self._server.network, self._fault)

    def _still_on(self, there):
        """(A call's thread.) Whether this computer is on the network `there` still; if not, the listener goes too."""
        if there in network.networks(there.address):
            return True
        self.follow_soon()
        return False

    def _watch(self):
        """The network looked at again while somebody may call; ends by itself when nobody may."""
        while not self._closed.wait(WATCH_S):
            try:
                with self._lock:
                    if not self._expected():
                        self._watcher = None
                        return
                self.follow()
            except Exception:                   # (a file held for a moment: the next look tries again)
                log.exception("the phone's network wasn't looked at")

    def _stop(self):
        listening, self._server = self._server, None
        if listening is not None:
            listening.stop()

    def close(self):
        """At quit: stopped, with all it runs, and never started again."""
        self._closed.set()
        self._tutor.close()
        self._live.close()
        self._prepare.close()
        with self._lock:
            self._stop()
            if self._link is not None:
                self._link.close_code()

    def state(self):
        """{"on": listening, "port", "fault": why it isn't though it should be, "away": phones are linked, none of them
        on this network, "phones": [{"id", "name", "linked"}]}"""
        with self._lock:
            phones = self.link().phones() if self._wanted() else []
            return {"on": self._server is not None, "port": self._server.port if self._server else None,
                    "fault": self._fault, "away": bool(phones) and self._server is None and not self._fault,
                    "phones": phones}

    def invitation(self):
        """The link to show now -> {"text", "left": seconds}. NotNow when no phone could use it. The listener is there
        for it until `end_invitation`."""
        if not self._wanted():
            raise NotNow("off")
        self._inviting = True
        try:
            self.follow()                       # (a port that was taken may be free by now)
            with self._lock:
                if self._server is None:
                    raise NotNow("fault" if self._fault else "network", self._fault or "")
                code = self.link().code()
                return {"text": linking.link_text(self._server.network.address, self._server.port, code["code"],
                                                  self.link().certificate_pin()), "left": code["left"]}
        except NotNow:
            self._inviting = False              # (nothing listens; the fault stays to be shown)
            raise
        except BaseException:                   # (no card will open, so none will close: the listener goes now)
            self.end_invitation()
            raise

    def end_invitation(self):
        """The card closed: its code is dead, and the listener goes too when no phone is linked here."""
        self._inviting = False
        with self._lock:
            if self._link is not None:
                self._link.close_code()
        self.follow()

    def changed_days(self):
        """The days whose pack no longer has the words of Anki's queue, soonest first, at most as many as one job makes:
        what a sorted queue may ask about. [] when nobody would fetch new packs, or none can be made now."""
        if not piyo_phone.uses_claude(self._settings()) or not self.state()["phones"] or self._prepare.running():
            return []
        found = days.standing(self._settings())
        return [d["date"] for d in found["days"] if d["moved"] or d["new"]][:days.DAYS_MOST] if found["checked"] else []

    def make_again(self, dates):
        """The packs of `dates` made again (`prepare.Prepare.start_dates`). ValueError, in words, when they can't be."""
        if self._prepare.start_dates(dates) is None:
            raise ValueError("Surasura is already making packs.")

    def unlink(self, phone_id):
        """(What it asked for ends with the last phone: nobody is left to fetch it, and the plan pays.)"""
        try:
            self.link().unlink(phone_id)
        finally:
            if not self.link().phones():
                self._tutor.stop()
                self._live.stop()
                self._prepare.stop()
            self.follow()
