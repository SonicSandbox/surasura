"""The window's side of Piyo on the phone: the listener runs while the switch is on (settings.json `piyo_phone`) and at
no other time. Every call here may touch a file or the network's sockets: a worker's work, never the window's thread.

`tests/test_piyo_phone_service.py`.
"""
import logging
import threading

from app import piyo_phone
from app.piyo_phone import link as linking
from app.piyo_phone import days, live, prepare, server, tutor
from app.services import window_idle

HOST = "0.0.0.0"

log = logging.getLogger(__name__)


class NotNow(Exception):
    """No phone can be linked now: `why` is "network" (this computer is on none), "off", or "fault"."""

    def __init__(self, why, message=""):
        super().__init__(message or why)
        self.why = why


class Phone:
    """`settings()` the settings now; `changed()` (any thread) once the listener or a phone moved; `on_call(line)` for
    the log. `host` and `where` are the tests'."""

    def __init__(self, settings, changed=None, on_call=None, host=None, where=None):
        self._settings, self._changed, self._on_call = settings, changed or (lambda: None), on_call
        self._host, self._where = host or HOST, where
        self._lock = threading.RLock()
        self._link = self._server = self._fault = None
        self._prepare, self._live, self._tutor = prepare.Prepare(settings), live.Live(settings), tutor.Tutor(settings)
        self._closed = False

    def link(self):
        with self._lock:
            if self._link is None:
                self._link = linking.Link(where=self._where, changed=self._changed)
            return self._link

    def follow_soon(self):
        window_idle.thread(self.follow, name="piyo-phone-follow", tier=window_idle.T2).start()

    def follow(self):
        """Listening or not, as the switch says now. A listener that can't start is a fault to show, never raised."""
        if not piyo_phone.uses_claude(self._settings()):
            self._tutor.stop()                  # (outside the lock: a line being read aloud is finished first)
            self._live.stop()
            self._prepare.stop()
        with self._lock:
            wanted = not self._closed and piyo_phone.wanted(self._settings())
            if wanted == (self._server is not None):
                return
            if wanted:
                try:
                    self._server = server.Server(self.link(), host=self._host, ports=server.PORTS,
                                                 settings=self._settings, on_call=self._on_call,
                                                 prepare=self._prepare, live=self._live, tutor=self._tutor).start()
                    self._fault = None
                except Exception as e:
                    log.exception("the phone's listener didn't start")
                    self._fault = str(e) or type(e).__name__
            else:
                self._stop()
        self._changed()

    def _stop(self):
        listening, self._server, self._fault = self._server, None, None
        if self._link is not None:
            self._link.close_code()
        if listening is not None:
            listening.stop()

    def close(self):
        """At quit: stopped, with all it runs, and never started again."""
        self._tutor.close()
        self._live.close()
        self._prepare.close()
        with self._lock:
            self._closed = True
            self._stop()

    def state(self):
        """{"on": listening, "port", "fault": why it isn't though it should be, "phones": [{"id", "name", "linked"}]}"""
        with self._lock:
            known = self._server is not None or self._link is not None
            return {"on": self._server is not None, "port": self._server.port if self._server else None,
                    "fault": self._fault, "phones": self.link().phones() if known and not self._fault else []}

    def invitation(self):
        """The link to show now -> {"text", "left": seconds}. NotNow when no phone could use it."""
        with self._lock:
            if self._server is None:
                self.follow()                   # (a port that was taken may be free by now)
            if self._server is None:
                raise NotNow("fault" if self._fault else "off", self._fault or "")
            address = server.local_address()
            if address is None:
                raise NotNow("network")
            code = self.link().code()
            return {"text": linking.link_text(address, self._server.port, code["code"], self.link().certificate_pin()),
                    "left": code["left"]}

    def end_invitation(self):
        with self._lock:
            if self._link is not None:
                self._link.close_code()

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
