"""The listener a linked phone calls (piyo-sync/0, `mobile/piyo-android/docs/sync.md`): HTTPS with this Surasura's own
certificate, on the learner's own network. Apart from the journey's door (`app/door.py`), which never leaves 127.0.0.1.

- **Who may call.** A caller outside the private networks (`is_local`) is hung up on before TLS. Every path but
  `POST /v0/pair` needs a linked phone's token, asked for before the path is looked at or a body is read as anything.
- **Nobody holds it up.** The TLS handshake runs on the caller's own thread, a caller silent for QUIET_S is let go, and
  at most CALLS_MOST are served at once.
- **The port** is chosen once and kept (`link.keep_port`): a linked phone knows no other. While a phone is linked, a
  port taken by another program is an OSError, not a reason to move.
- What isn't here yet (Live, the tutor), or was given no `prepare`, answers 404, which the app reads as "this Surasura can't".

`tests/test_piyo_phone_server.py`.
"""
import ipaddress
import json
import logging
import re
import shutil
import socket
import socketserver
import ssl
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs

from app.services import window_idle

PORT = 47652
PORTS = tuple(range(PORT, PORT + 10))
QUIET_S = 15.0
CALLS_MOST = 16
STOP_WAIT_S = 2.0
PAIR_MOST = 4096
RESULTS_MOST = 20 * 1024 * 1024
NETWORKS = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8")))
_JOB = re.compile(r"/v0/prepare/([0-9a-f]{1,40})(/retry)?\Z")
_PACK = re.compile(r"/v0/pack/([A-Za-z0-9_-]{1,80})\Z")

log = logging.getLogger(__name__)


def is_local(address):
    """An IPv4 address of a private network, or this computer's own: the ones the app links to."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return ip.version == 4 and any(ip in network for network in NETWORKS)


def local_address():
    """This computer's address on the learner's network, or None when it is on none."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.168.0.1", 9))       # (a datagram socket: nothing is sent, it only picks the way out)
            address = s.getsockname()[0]
        except OSError:
            return None
    return address if is_local(address) and not address.startswith("127.") else None


class Server:
    """One listener. `link` (`link.Link`), `settings()` the settings now, `on_call(line)` each call for the log
    (never a token or a code), `prepare` (`prepare.Prepare`) makes packs."""

    def __init__(self, link, host="0.0.0.0", ports=PORTS, settings=dict, on_call=None, prepare=None):
        self.link, self.host, self.ports, self.settings, self.prepare = link, host, ports, settings, prepare
        self.on_call = on_call or (lambda _line: None)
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
                self._listener = _Listener((self.host, port), context, self)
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
        self._calls, self._free = 0, threading.Condition()
        super().__init__(address, _Handler)

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def verify_request(self, request, client_address):
        return is_local(client_address[0])

    def process_request(self, request, client_address):
        with self._free:
            full = self._calls >= CALLS_MOST
            if not full:
                self._calls += 1
        if full:
            self.shutdown_request(request)
            return
        try:
            window_idle.thread(self.process_request_thread, args=(request, client_address), name="piyo-phone-call",
                               tier=window_idle.T2).start()
        except BaseException:                   # (no thread for it)
            self._done()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._done()

    def _done(self):
        with self._free:
            self._calls -= 1
            self._free.notify_all()

    def wait(self, seconds):
        with self._free:
            self._free.wait_for(lambda: self._calls == 0, seconds)

    def finish_request(self, request, client_address):
        request.settimeout(QUIET_S)
        try:
            with self.context.wrap_socket(request, server_side=True) as tls:
                _Handler(tls, client_address, self)
        except (OSError, ssl.SSLError, ValueError):     # silent, gone, or not speaking TLS: nobody to answer
            pass

    def handle_error(self, request, client_address):
        log.exception("a phone's call failed")


class _Refused(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class _Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "Surasura", ""

    def do_GET(self):
        self._serve({"/v0/packs": self._packs, "/v0/pack": self._newest,
                     **({"/v0/prepare/preview": self._preview} if self.server.owner.prepare else {})})

    def do_POST(self):
        self._serve({"/v0/pair": self._pair, "/v0/results": self._results,
                     **({"/v0/prepare": self._prepare} if self.server.owner.prepare else {})})

    def log_message(self, *_args):              # (http.server's own lines go to stderr, with the path as it came)
        pass

    def _serve(self, routes):
        self._answered, self._unread, who, note = None, self._length(), "a stranger", ""
        path = self.path.split("?", 1)[0]
        pack = _PACK.match(path) if self.command == "GET" else None
        job = _JOB.match(path) if self.server.owner.prepare else None
        if job and bool(job.group(2)) != (self.command == "POST"):
            job = None
        shown = path if path in routes else "/v0/pack/…" if pack else "/v0/prepare/…" if job else "another path"
        try:
            if path != "/v0/pair" or self.command != "POST":
                phone = self._phone()
                if phone is None:
                    raise _Refused(401, "This phone isn't linked to Surasura.")
                who = phone["name"]
            route = routes.get(path)
            if route is None and (pack or job):
                route = (lambda: self._pack(pack.group(1))) if pack else (
                    lambda: (self._retry if job.group(2) else self._job)(job.group(1)))
            if route is None:
                raise _Refused(404, "This Surasura can't do that yet.")
            note = route() or ""
        except _Refused as e:
            self._drain()
            self._json(e.status, {"error": str(e)})
        except (ConnectionError, TimeoutError, ssl.SSLError):
            note = "the phone hung up"
        except Exception:
            log.exception("a phone's call failed")
            if self._answered is None:
                self._json(500, {"error": "Surasura couldn't answer. Its log says why."})
        self.server.owner.on_call(f"{who}: {self.command} {shown} {self._answered or '-'}{' ' + note if note else ''}")

    # --- the routes ---------------------------------------------------------------------------------------------- #
    def _pair(self):
        body = self._body(PAIR_MOST)
        try:
            token = self.server.owner.link.take(body.get("code"), body.get("phone"))
        except OSError:
            log.exception("a phone couldn't be linked")
            raise _Refused(503, "Surasura couldn't save the link. Try again.") from None
        if token is None:
            raise _Refused(403, "That code isn't the one Surasura shows now.")
        self._json(200, {"token": token, "pc": socket.gethostname()})
        return "a phone was linked"

    def _results(self):
        from app.piyo_phone import results
        body = self._body(RESULTS_MOST)
        try:
            taken = results.receive(body, settings=self.server.owner.settings())
        except ValueError as e:
            raise _Refused(400, str(e)) from None
        why = [problem[:200] for problem in taken["problems"][:5]]
        self._json(200, {"received": taken["received"], **({"problems": why} if why else {})})
        return f"{len(taken['received'])} rounds here, {len(taken['problems'])} not taken"

    def _packs(self):
        from app.piyo_phone import days, packs
        self._json(200, packs.fetchable(days.anki_day(datetime.now())))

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
            raise _Refused(404, "Surasura doesn't have that pack.")
        with f:
            size = f.seek(0, 2)
            f.seek(0)
            self._head(200, "application/zip", size)
            shutil.copyfileobj(f, self.wfile, 256 * 1024)

    def _preview(self):
        asked = parse_qs(self.path.partition("?")[2])
        try:
            found = self.server.owner.prepare.preview(*(asked.get(k, [""])[0] for k in ("days", "start")))
        except ValueError as e:
            raise _Refused(400, str(e)) from None
        self._json(200, found)

    def _prepare(self):
        body, prepare = self._body(PAIR_MOST), self.server.owner.prepare
        try:
            job = prepare.start_now(body["now"]) if "now" in body else prepare.start(body.get("days"), body.get("start"))
        except ValueError as e:
            raise _Refused(400, str(e)) from None
        if job is None:
            raise _Refused(409, "Surasura is already making packs.")
        self._json(202, {"job": job})
        return "packs are being made"

    def _job(self, job):
        found = self.server.owner.prepare.view(job)
        if found is None:
            raise _Refused(404, "Surasura doesn't know that job.")
        self._json(200, found)

    def _retry(self, job):
        body = self._body(PAIR_MOST)
        if not self.server.owner.prepare.retry(job, body.get("date")):
            raise _Refused(409, "That day can't be made again now.")
        self._json(202, {"job": job})

    # --- a call's parts ------------------------------------------------------------------------------------------ #
    def _phone(self):
        kind, _, token = (self.headers.get("Authorization") or "").partition(" ")
        return self.server.owner.link.phone_of(token.strip()) if kind == "Bearer" else None

    def _length(self):
        """The body's length as said, 0 for none; None when it isn't said in a way read here."""
        said = self.headers.get("Content-Length")
        if self.headers.get("Transfer-Encoding"):
            return None
        return int(said) if said and said.isascii() and said.isdigit() and len(said) < 12 else None if said else 0

    def _body(self, most):
        """The body, a JSON object."""
        if self._unread is None:
            raise _Refused(411, "The call doesn't say how long it is.")
        if self._unread > most:
            raise _Refused(413, "That is too large.")
        data = self.rfile.read(self._unread)
        if len(data) < self._unread:
            raise ConnectionError("the phone stopped halfway")
        self._unread = 0
        try:
            body = json.loads(data.decode("utf-8"))
        except (ValueError, RecursionError):
            body = None
        if not isinstance(body, dict):
            raise _Refused(400, "That isn't JSON Surasura can read.")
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

    def _head(self, status, kind, length):
        self._answered = status
        self.send_response(status)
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
