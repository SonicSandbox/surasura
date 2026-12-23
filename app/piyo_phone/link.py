"""The link between this Surasura and the learner's phones (piyo-sync/0, the Piyo app's `docs/sync.md`): a certificate
of its own that the phone pins, a code that pairs a phone once, and the phones linked, each on the network it was
linked on (`network.Network.id`): its token opens nothing on another.

**The code** is 50 random bits, alive only while the window shows it (`code` … `close_code`), for CODE_S seconds and
CODE_TRIES wrong tries. It buys a phone its token: 32 random bytes, of which only the SHA-256 is kept.

**The file** `piyo_phone_keystore.json` in the persistent folder (`path_utils.PARTS`: it STAYS on *Start over*; Send
report leaves its name out, `report.SECRET_NAMES`' `*keystore*`): the certificate and its key, the port and the
phones. Never settings.json (it leaves with every export), never a log. Made with the first code asked for, not before;
written whole; one that can't be read is set aside, never written over: the phones are then linked again.

`tests/test_piyo_phone_link.py`.
"""
import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import ssl
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone

FILE = "piyo_phone_keystore.json"
CODE_S = 600
CODE_TRIES = 5
CODE_CHARS = 10
PIN_CHARS = 16
NAME_CHARS = 40
YEARS = 20                          # the certificate's life: the phone trusts the pin, not the date

log = logging.getLogger(__name__)


def path():
    from app.path_utils import persistent_root
    return os.path.join(persistent_root(), FILE)


def link_text(address, port, code, pin):
    """What the QR code holds, and the text under it."""
    return f"piyo-link:{address}:{port}/{code}/{pin}"


def _b32(data):
    return base64.b32encode(data).decode("ascii").rstrip("=")


def _hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _make_certificate():
    """A self-signed P-256 certificate and its key, as PEM texts. Its name says nothing: anyone on the network is shown
    it, and the phone looks at the pin alone."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.oid.NameOID.COMMON_NAME, "link")])
    now = datetime.now(timezone.utc)
    made = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=2))
            .not_valid_after(now + timedelta(days=365 * YEARS)).sign(key, hashes.SHA256()))
    return (made.public_bytes(serialization.Encoding.PEM).decode("ascii"),
            key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                              serialization.NoEncryption()).decode("ascii"))


class Link:
    """One Surasura's link. `where` its file (default `path()`), `clock` monotonic seconds, `changed()` once a phone
    is linked or unlinked, or the code is spent (any thread, never under `take`'s lock)."""

    def __init__(self, where=None, clock=time.monotonic, changed=None):
        self.where = where or path()
        self._clock, self._changed = clock, changed
        self._lock = threading.RLock()
        self._kept = None
        self._code = None           # {"code", "until", "tries"} while one is open

    # --- the certificate ---------------------------------------------------------------------------------------- #
    def certificate(self):
        return self._made()["certificate"]

    def certificate_pin(self):
        der = ssl.PEM_cert_to_DER_cert(self.certificate())
        return _b32(hashlib.sha256(der).digest())[:PIN_CHARS]

    def tls_context(self):
        kept = self._made()
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        # (Python reads a certificate from files only: there for this one call, in a folder of this account's)
        with tempfile.TemporaryDirectory() as folder:
            files = [os.path.join(folder, name) for name in ("certificate.pem", "key.pem")]
            for file, text in zip(files, (kept["certificate"], kept["key"])):
                with open(file, "w", encoding="ascii") as f:
                    f.write(text)
            context.load_cert_chain(*files)
        return context

    # --- the port, remembered: a linked phone knows only the one it was linked with ------------------------------ #
    def port(self):
        return self._load().get("port")

    def keep_port(self, port):
        with self._lock:
            if self._made().get("port") != port:
                self._write(dict(self._made(), port=port))

    # --- the pairing code ---------------------------------------------------------------------------------------- #
    def code(self):
        """The code to show now -> {"code", "left": seconds}: the open one, or a new one when it is spent."""
        with self._lock:
            now = self._clock()
            if not self._open(now):
                self._code = {"code": _b32(secrets.token_bytes(7))[:CODE_CHARS], "until": now + CODE_S, "tries": 0}
            return {"code": self._code["code"], "left": max(0, int(self._code["until"] - now))}

    def close_code(self):
        with self._lock:
            self._code = None

    def _open(self, now):
        return self._code is not None and now < self._code["until"] and self._code["tries"] < CODE_TRIES

    def take(self, code, name, network):
        """A phone's `code`, given on the network with the id `network` -> its token when it is the open one, which is
        spent then; else None. OSError: right, but it couldn't be kept (the phone isn't linked)."""
        with self._lock:
            if not self._open(self._clock()):
                return None
            given = code.strip().upper() if isinstance(code, str) else ""
            right = hmac.compare_digest(given.encode("utf-8"), self._code["code"].encode("ascii"))
            token = self._add_phone(name, network) if right else None
            if right:
                self._code = None
            else:
                self._code["tries"] += 1
            spent = right or self._code["tries"] >= CODE_TRIES
        if spent:                               # (the card shows another code)
            self._said()
        return token

    def _add_phone(self, name, network):
        token = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii").rstrip("=")
        phone = {"id": secrets.token_hex(8), "name": _name(name), "token": _hash(token),
                 "network": network, "linked": datetime.now().isoformat(timespec="seconds")}
        kept = self._made()
        self._write(dict(kept, phones=kept["phones"] + [phone]))
        return token

    # --- the phones ---------------------------------------------------------------------------------------------- #
    def phones(self):
        """The linked phones, the first linked first -> [{"id", "name", "linked"}]."""
        return [{k: p[k] for k in ("id", "name", "linked")} for p in self._load()["phones"]]

    def networks(self):
        """The ids of the networks a phone is linked on."""
        return {p["network"] for p in self._load()["phones"]}

    def phone_of(self, token, network):
        """The phone linked on `network` (its id) that holds `token`, or None."""
        if not isinstance(token, str) or not token:
            return None
        given, found = _hash(token), None
        for phone in self._load()["phones"]:
            if hmac.compare_digest(given, phone["token"]) and phone["network"] == network:
                found = {k: phone[k] for k in ("id", "name", "linked")}
        return found

    def unlink(self, phone_id):
        """The phone's token is refused from now on. OSError: the file couldn't be written; it is refused until
        Surasura closes all the same."""
        with self._lock:
            kept = dict(self._made())
            kept["phones"] = [p for p in kept["phones"] if p["id"] != phone_id]
            self._kept = kept
            try:
                self._write(kept)
            finally:
                self._said()

    # --- the file ------------------------------------------------------------------------------------------------ #
    def _said(self):
        if self._changed is not None:
            try:
                self._changed()
            except Exception:
                log.exception("the window wasn't told of a phone")

    def _load(self):
        """What is kept; no phones, and nothing written, while there is no file."""
        with self._lock:
            if self._kept is None:
                self._kept = _read(self.where)
            return self._kept or {"phones": []}

    def _made(self):
        """What is kept, its certificate made if this is the first time one is needed."""
        with self._lock:
            if "certificate" not in self._load():
                certificate, key = _make_certificate()
                self._write({"certificate": certificate, "key": key, "phones": []})
            return self._kept

    def _write(self, kept):
        from app.anki_sync import _atomic_write_bytes
        os.makedirs(os.path.dirname(self.where), exist_ok=True)
        _atomic_write_bytes(self.where, json.dumps(kept, ensure_ascii=False, indent=1).encode("utf-8"))
        self._kept = kept


def _name(name):
    """The phone's own name for itself, fit to show: one short line, with nothing a tooltip would take for its own markup."""
    text = " ".join(name.split()) if isinstance(name, str) else ""
    return "".join(c for c in text if c.isprintable() and c not in "<>&")[:NAME_CHARS].strip() or "Phone"


def _read(where):
    """The file's content, or None when there is none. One that isn't a link's is set aside first. OSError: it is there
    but can't be read now (nothing is made in its place)."""
    try:
        with open(where, encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        return None
    except UnicodeDecodeError:
        text = ""
    try:
        kept = json.loads(text)
        phones = kept["phones"]
        if (all(isinstance(kept[k], str) for k in ("certificate", "key")) and isinstance(phones, list)
                and all(isinstance(p[k], str) for p in phones for k in ("id", "name", "token", "network", "linked"))):
            ssl.PEM_cert_to_DER_cert(kept["certificate"])
            return kept
    except (ValueError, KeyError, TypeError):
        pass
    aside = f"{where}.broken-{datetime.now():%Y%m%d-%H%M%S}"
    os.replace(where, aside)
    log.warning("the phones' link couldn't be read and was set aside: %s", os.path.basename(aside))
    return None
