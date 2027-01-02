"""The listener a linked phone calls (piyo-sync/0, the Piyo app's `docs/sync.md`): HTTPS with this Surasura's own
certificate, on the network the phone was linked on. Apart from the journey's door (`app/door.py`), which never leaves
127.0.0.1. When it listens at all is `service`'s to say.

- **One network** (`network.Network`): bound to this computer's address there, never to every address it has. A caller
  from outside that network's own subnet is hung up on, and so is every caller once this computer is on another network
  (`here()`, asked at each call before a byte is answered: a cafe may give it the same address).
- **Who may call.** Every path but `POST /v0/pair` needs the token of a phone linked on this network, asked for before
  the path is looked at or a body is read as anything.
- **What a stranger on the same Wi-Fi learns:** that something here links phones, and a certificate that names nobody. No program's
  name, no version, no paths, no phone, nor whether a code is open.
- **Nobody holds it up.** The TLS handshake runs on the caller's own thread, and at most CALLS_MOST are served at once.
  A caller silent for QUIET_S is let go; one that has shown no token has STRANGER_S for the whole call, however slowly
  it sends, and ADDRESS_MOST calls at once from its address.
- **The port** is chosen once and kept (`link.keep_port`): a linked phone knows no other. While a phone is linked, a
  port taken by another program is an OSError, not a reason to move.
- What this server was given no part for (`prepare`, `live`, `tutor`) answers 404, which the app reads as "this Surasura
  can't".

`tests/test_piyo_phone_server.py`.
"""
import functools
import json
import logging
import re
import shutil
import socket
import socketserver
import ssl
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs

from app.piyo_phone import Refused
from app.services import window_idle

PORT = 47652
PORTS = tuple(range(PORT, PORT + 10))
QUIET_S = 15.0
STRANGER_S = 20.0                   # a call that has shown no linked phone's token: this long in all
CALLS_MOST = 16
ADDRESS_MOST = 6                    # ... and this many of them at once from one address
SAID_EVERY_S = 60.0                 # strangers' calls in the log: one line in this long
STOP_WAIT_S = 2.0
PAIR_MOST = 4096
RESULTS_MOST = 20 * 1024 * 1024
SAID_MOST = 64 * 1024               # a message in a live round
TUTOR_MOST = 512 * 1024
_JOB = re.compile(r"/v0/prepare/([0-9a-f]{1,40})\Z")
_RETRY = re.compile(r"/v0/prepare/([0-9a-f]{1,40})/retry\Z")
_LIVE = re.compile(r"/v0/live/([A-Za-z0-9]{1,40})\Z")
_END = re.compile(r"/v0/live/([A-Za-z0-9]{1,40})/end\Z")
_AUDIO = re.compile(r"/v0/live/audio/([A-Za-z0-9]{1,40})\.mp3\Z")
_PACK = re.compile(r"/v0/pack/([A-Za-z0-9_-]{1,80})\Z")

log = logging.getLogger(__name__)


class Server:
    """One listener. `link` (`link.Link`), `network` the one it listens on (`network.Network`), `settings()` the
    settings now, `on_call(line)` each call for the log (never a token, a code or a phone's own name), `here()` whether
    this computer is still on `network`, `prepare` (`prepare.Prepare`) makes packs, `live` (`live.Live`) plays rounds,
    `tutor` (`tutor.Tutor`) answers questions."""

    def __init__(self, link, network, ports=PORTS, settings=dict, on_call=None, here=None, prepare=None, live=None,
                 tutor=None):
        self.link, self.network, self.ports, self.settings, self.prepare = link, network, ports, settings, prepare
        self.live, self.tutor = live, tutor
        self.on_call = on_call or (lambda _line: None)
        self.here = here or (lambda: True)
        self.port = None
        self._listener = None

    def start(self):
        """Listening -> self. OSError: no port of its own is free."""
        context = self.link.tls_context()
        kept = self.link.port()
        ports = (kept,) if kept and self.link.phones() else ((kept,) if kept else ()) + tuple(self.ports)
        fault = None
        for port in ports:
            try:
                self._listener = _Listener((self.network.address, port), context, self)
                break
            except OSError as e:
                fault = e
        else:
            raise fault or OSError("no port to listen on")
        self.port = self._listener.server_address[1]
        try:
            self.link.keep_port(self.port)
        except OSError:
            self._listener.server_close()
            self._listener = None
            raise
        window_idle.thread(self._listener.serve_forever, args=(0.1,), name="piyo-phone", tier=window_idle.T2).start()
        return self

    def stop(self):
        """No new caller, and the ones inside get STOP_WAIT_S to be answered."""
        listener, self._listener = self._listener, None
        if listener is not None:
            listener.shutdown()
            listener.server_close()
            listener.wait(STOP_WAIT_S)


class _Listener(socketserver.ThreadingTCPServer):
    """(Not http.server's: that one asks the network for this computer's name as it opens.) Windows lets a second
    program bind a port already in use unless each says it won't be shared."""
    allow_reuse_address = False
    daemon_threads = True
    request_queue_size = 16

    def __init__(self, address, context, owner):
        self.context, self.owner = context, owner
        self._inside, self._free = {}, threading.Condition()        # the caller's (address, port) -> its _Call
        self._stranger_said = None
        super().__init__(address, _Handler)

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def verify_request(self, request, client_address):
        return self.owner.network.holds(client_address[0])

    def process_request(self, request, client_address):
        with self._free:
            strangers = sum(who[0] == client_address[0] and not c.known for who, c in self._inside.items())
            full = len(self._inside) >= CALLS_MOST or strangers >= ADDRESS_MOST
            if not full:
                self._inside[client_address] = _Call()
        if full:
            self.shutdown_request(request)
            return
        try:
            window_idle.thread(self.process_request_thread, args=(request, client_address), name="piyo-phone-call",
                               tier=window_idle.T2).start()
        except BaseException:                   # (no thread for it)
            self._done(client_address)
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._done(client_address)

    def _done(self, client_address):
        with self._free:
            self._inside.pop(client_address, None)
            self._free.notify_all()

    def wait(self, seconds):
        with self._free:
            self._free.wait_for(lambda: not self._inside, seconds)

    def service_actions(self):
        """(serve_forever's, at each turn.) A stranger's time is up: its thread gets an end of file and lets go."""
        late = time.monotonic() - STRANGER_S
        with self._free:
            over = [c.tls for c in self._inside.values() if c.tls is not None and not c.known and c.began < late]
        for tls in over:
            try:
                socket.socket.shutdown(tls, socket.SHUT_RDWR)       # (the plain one: its thread is reading the TLS)
            except OSError:
                pass

    def finish_request(self, request, client_address):
        call = self._inside[client_address]
        request.settimeout(QUIET_S)
        if not self.owner.here():
            return
        try:
            with self.context.wrap_socket(request, server_side=True, do_handshake_on_connect=False) as tls:
                call.tls = tls
                tls.do_handshake()
                _Handler(tls, client_address, self)
        except (OSError, ssl.SSLError, ValueError):     # silent, gone, or not speaking TLS: nobody to answer
            pass

    def knows(self, client_address):
        """The caller showed a linked phone's token: it has the time it needs."""
        self._inside[client_address].known = True

    def said(self, line, stranger):
        """A call for the log; strangers' at most once in SAID_EVERY_S (a scan never fills it)."""
        if stranger:
            now = time.monotonic()
            if self._stranger_said is not None and now - self._stranger_said < SAID_EVERY_S:
                return
            self._stranger_said = now
        self.owner.on_call(line)

    def handle_error(self, request, client_address):
        log.exception("a phone's call failed")


class _Call:
    """One caller inside: since when, its connection once there is one, and whether it showed a phone's token."""

    def __init__(self):
        self.began, self.tls, self.known = time.monotonic(), None, False


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._serve({"/v0/packs": self._packs, "/v0/pack": self._newest, "/v0/days": self._days,
                     **({"/v0/prepare/preview": self._preview} if self.server.owner.prepare else {})})

    def do_POST(self):
        self._serve({"/v0/pair": self._pair, "/v0/results": self._results,
                     **({"/v0/prepare": self._prepare} if self.server.owner.prepare else {}),
                     **({"/v0/live": self._live} if self.server.owner.live else {}),
                     **({"/v0/tutor": self._tutor} if self.server.owner.tutor else {})})

    def _more(self):
        """The paths with a name in them: (command, pattern, as the log says it, what answers)."""
        owner = self.server.owner
        return [("GET", _PACK, "/v0/pack/…", self._pack)] + ([
            ("GET", _JOB, "/v0/prepare/…", self._job), ("POST", _RETRY, "/v0/prepare/…", self._retry),
        ] if owner.prepare else []) + ([
            ("POST", _LIVE, "/v0/live/…", self._say), ("POST", _END, "/v0/live/…/end", self._end),
            ("GET", _AUDIO, "/v0/live/audio/…", self._audio)] if owner.live else [])

    def log_message(self, *_args):              # (http.server's own lines go to stderr, with the path as it came)
        pass

    def send_error(self, code, message=None, explain=None):
        """What isn't a call at all (another method, a broken request): the number, and none of http.server's page."""
        self.close_connection = True
        self._head(int(code), None, 0)

    def _serve(self, routes):
        self._answered, self._unread, phone, note = None, self._length(), None, ""
        path = self.path.split("?", 1)[0]
        route, shown = routes.get(path), path
        if route is None:
            for command, pattern, name, found in self._more():
                match = pattern.match(path) if command == self.command else None
                if match:
                    route, shown = functools.partial(found, *match.groups()), name
                    break
            else:
                shown = "another path"
        try:
            if path != "/v0/pair" or self.command != "POST":
                phone = self._phone()
                if phone is None:
                    raise Refused(401, "This phone isn't linked.")
                self.server.knows(self.client_address)
            if route is None:
                raise Refused(404, "This Surasura can't do that yet.")
            note = route() or ""
        except Refused as e:
            self._drain()
            self._json(e.status, {"error": str(e)})
        except (ConnectionError, TimeoutError, ssl.SSLError):
            note = "the phone hung up"
        except Exception:
            log.exception("a phone's call failed")
            if self._answered is None:
                self._json(500, {"error": "The PC couldn't answer. Its log says why."})
        who = f"phone {phone['id'][:4]}" if phone else "a stranger"
        self.server.said(f"{who}: {self.command} {shown} {self._answered or '-'}{' ' + note if note else ''}",
                         stranger=phone is None and self._answered != 200)

    # --- the routes ---------------------------------------------------------------------------------------------- #
    def _pair(self):
        body = self._body(PAIR_MOST)
        owner = self.server.owner
        try:
            token = owner.link.take(body.get("code"), body.get("phone"), owner.network.id)
        except OSError:
            log.exception("a phone couldn't be linked")
            raise Refused(503, "The PC couldn't save the link. Try again.") from None
        if token is None:
            raise Refused(403, "That code isn't the one the PC shows now.")
        self._json(200, {"token": token, "pc": socket.gethostname()})
        return "a phone was linked"

    def _results(self):
        from app.piyo_phone import results
        body = self._body(RESULTS_MOST)
        try:
            taken = results.receive(body, settings=self.server.owner.settings())
        except ValueError as e:
            raise Refused(400, str(e)) from None
        why = [problem[:200] for problem in taken["problems"][:5]]
        self._json(200, {"received": taken["received"], **({"problems": why} if why else {})})
        return f"{len(taken['received'])} rounds here, {len(taken['problems'])} not taken"

    def _packs(self):
        from app.piyo_phone import days, packs
        self._json(200, packs.fetchable(days.anki_day(datetime.now())))

    def _days(self):
        from app.piyo_phone import days
        self._json(200, days.standing(self.server.owner.settings()))

    def _newest(self):
        from app.piyo_phone import packs
        listed = packs.listing()
        if listed:
            self._json(200, {k: listed[0][k] for k in ("id", "size", "sha256")})
        else:
            self._head(204, None, 0)

    def _pack(self, pack_id):
        from app.piyo_phone import packs
        path = packs.path_of(pack_id)
        try:
            f = open(path, "rb") if path else None
        except OSError:
            f = None
        if f is None:
            raise Refused(404, "Surasura doesn't have that pack.")
        self._send(f, "application/zip")

    def _preview(self):
        asked = parse_qs(self.path.partition("?")[2])
        try:
            found = self.server.owner.prepare.preview(*(asked.get(k, [""])[0] for k in ("days", "start")))
        except ValueError as e:
            raise Refused(400, str(e)) from None
        self._json(200, found)

    def _prepare(self):
        body, prepare = self._body(PAIR_MOST), self.server.owner.prepare
        try:
            job = prepare.start_now(body["now"]) if "now" in body else prepare.start_dates(body["dates"]) \
                if "dates" in body else prepare.start(body.get("days"), body.get("start"))
        except ValueError as e:
            raise Refused(400, str(e)) from None
        if job is None:
            raise Refused(409, "Surasura is already making packs.")
        self._json(202, {"job": job})
        return "packs are being made"

    def _job(self, job):
        found = self.server.owner.prepare.view(job)
        if found is None:
            raise Refused(404, "Surasura doesn't know that job.")
        self._json(200, found)

    def _retry(self, job):
        body = self._body(PAIR_MOST)
        if not self.server.owner.prepare.retry(job, body.get("date")):
            raise Refused(409, "That day can't be made again now.")
        self._json(202, {"job": job})

    def _live(self):
        self._json(200, self.server.owner.live.start(self._body(PAIR_MOST)))
        return "a live round"

    def _say(self, session):
        said = self._body(SAID_MOST)
        self._known(self.server.owner.live.say(session, said.get("text"), said.get("id")))

    def _end(self, session):
        self._drain()                           # (nothing in it is read)
        self._unread = 0
        self._known(self.server.owner.live.end(session))

    def _known(self, answer):
        if answer is None:
            raise Refused(404, "Surasura doesn't know that round.")
        self._json(200, answer)

    def _audio(self, name):
        path = self.server.owner.live.audio(name)
        try:
            f = open(path, "rb") if path else None
        except OSError:                         # (its round was closed since)
            f = None
        if f is None:
            raise Refused(404, "Surasura doesn't have that line.")
        self._send(f, "audio/mpeg")

    def _tutor(self):
        self._json(200, self.server.owner.tutor.ask(self._body(TUTOR_MOST)))

    # --- a call's parts ------------------------------------------------------------------------------------------ #
    def _phone(self):
        kind, _, token = (self.headers.get("Authorization") or "").partition(" ")
        if kind != "Bearer":
            return None
        return self.server.owner.link.phone_of(token.strip(), self.server.owner.network.id)

    def _length(self):
        """The body's length as said, 0 for none; None when it isn't said in a way read here."""
        said = self.headers.get("Content-Length")
        if self.headers.get("Transfer-Encoding"):
            return None
        return int(said) if said and said.isascii() and said.isdigit() and len(said) < 12 else None if said else 0

    def _body(self, most):
        """The body, a JSON object."""
        if self._unread is None:
            raise Refused(411, "The call doesn't say how long it is.")
        if self._unread > most:
            raise Refused(413, "That is too large.")
        data = self.rfile.read(self._unread)
        if len(data) < self._unread:
            raise ConnectionError("the phone stopped halfway")
        self._unread = 0
        try:
            body = json.loads(data.decode("utf-8"))
        except (ValueError, RecursionError):
            body = None
        if not isinstance(body, dict):
            raise Refused(400, "That isn't JSON the PC can read.")
        return body

    def _drain(self):
        """What a refused caller is still sending, read and dropped: closed over it, the answer would be lost and the
        phone would see a broken connection instead of the reason."""
        left = min(self._unread or 0, RESULTS_MOST)
        while left > 0:
            part = self.rfile.read(min(left, 64 * 1024))
            if not part:
                break
            left -= len(part)

    def _send(self, f, kind):
        with f:
            size = f.seek(0, 2)
            f.seek(0)
            self._head(200, kind, size)
            shutil.copyfileobj(f, self.wfile, 256 * 1024)

    def _head(self, status, kind, length):
        self._answered = status
        self.send_response_only(status)         # (no Server line: a stranger isn't told what answers)
        if kind:
            self.send_header("Content-Type", kind)
        if status != 204:
            self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _json(self, status, value):
        data = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self._head(status, "application/json; charset=utf-8", len(data))
        self.wfile.write(data)
