"""TLS-ROOTS: a secure call trusts Windows' store and certifi's roots (`app/tls.py`), and refuses what it refused before.

GitHub's certificate of 2026-12-26 chains to a root some PCs lack in Windows' store, while they still hold an old, ended
copy of it signed by another root: Python then said *certificate has expired* and no update was found. What a wrong mend
would cost: a certificate accepted that shouldn't be. So the made chain fails with Python's default (the fault itself),
passes with `tls`, and an ended, wrong-name, self-signed or unknown certificate is refused by both of its doors.

The PC's own store is never read or changed: `load_default_certs` is a stand-in, the server is this test's, on loopback.
"""
import http.server
import ssl
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

import certifi
import pytest

from app import tls, update_checker, updater


# --- no made chain needed (these run without `cryptography`) ------------------------------------------------------------
def _store(monkeypatch, *pems):
    """Windows' store, stood in for: what Python's default context finds there."""
    def load(self, purpose=ssl.Purpose.SERVER_AUTH):
        if pems:
            self.load_verify_locations(cadata="\n".join(pems))
    monkeypatch.setattr(ssl.SSLContext, "load_default_certs", load)


def test_the_context_checks_all_the_default_one_does_and_adds_certifis_roots(monkeypatch):
    _store(monkeypatch)
    plain, ours = ssl.create_default_context(), tls.context()
    assert ours.verify_mode == ssl.CERT_REQUIRED and ours.check_hostname is True
    assert (ours.verify_flags, ours.options, ours.minimum_version) == (plain.verify_flags, plain.options,
                                                                       plain.minimum_version)
    whole = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    whole.load_verify_locations(cafile=certifi.where())
    key = lambda c: sorted(str(x) for x in c.get_ca_certs())           # noqa: E731
    assert key(ours) == key(whole) and plain.get_ca_certs() == [], "every root of certifi's, read whole"
    assert any("ISRG Root X2" in x for x in key(ours)), "GitHub's root since 2026-12-26"


@pytest.mark.parametrize("bundle", [None, b"", b"-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----\n",
                                    b"-----BEGIN CERTIFICATE-----\n\xe6\x97\xa5!\n-----END CERTIFICATE-----\n"],
                         ids=["gone", "empty", "torn", "not-base64"])
def test_a_certifi_that_cant_be_read_leaves_windows_store_and_every_check(monkeypatch, tmp_path, bundle):
    path = tmp_path / "cacert.pem"
    if bundle is not None:
        path.write_bytes(bundle)
    monkeypatch.setattr(certifi, "where", lambda: str(path))
    _store(monkeypatch)
    made = tls.context()
    assert made.verify_mode == ssl.CERT_REQUIRED and made.check_hostname is True and made.get_ca_certs() == []


def test_a_refused_certificate_is_told_from_no_connection():
    bad = ssl.SSLCertVerificationError(1, "certificate verify failed: certificate has expired")
    assert update_checker.describe_failure(urllib.error.URLError(bad)).why == "certificate"
    assert "certificate has expired" in update_checker.describe_failure(urllib.error.URLError(bad)).detail
    try:
        raise updater.DownloadError(bad) from urllib.error.URLError(bad)
    except updater.DownloadError as e:
        assert tls.refused(e)
    for other in (urllib.error.URLError("getaddrinfo failed"), TimeoutError("timed out"),
                  urllib.error.URLError(ssl.SSLError(1, "wrong version number")), None):
        assert not tls.refused(other)
    assert update_checker.describe_failure(urllib.error.URLError(TimeoutError("timed out"))).why == "offline"


# --- a made chain, on this machine's own little server ------------------------------------------------------------------
NOW = datetime.now(timezone.utc)
YEAR = timedelta(days=365)


class Maker:
    """Makes certificates: `name` signed by `by` (itself: a root), from `start` to `end`."""

    def __init__(self):
        from cryptography.hazmat.primitives.asymmetric import ec
        self.keys, self.new = {}, lambda: ec.generate_private_key(ec.SECP256R1())

    def cert(self, name, by, start=NOW - YEAR, end=NOW + YEAR, host=None):
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        as_name = lambda n: x509.Name([x509.NameAttribute(x509.oid.NameOID.COMMON_NAME, n)])   # noqa: E731
        key, signer = self.keys.setdefault(name, self.new()), self.keys.setdefault(by, self.new())
        made = (x509.CertificateBuilder().subject_name(as_name(name)).issuer_name(as_name(by))
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(start).not_valid_after(end)
                .add_extension(x509.BasicConstraints(ca=host is None, path_length=None), critical=True))
        if host:
            made = made.add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False)
        return made.sign(signer, hashes.SHA256()).public_bytes(serialization.Encoding.PEM).decode("ascii")

    def key(self, name):
        from cryptography.hazmat.primitives import serialization
        return self.keys[name].private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                             serialization.NoEncryption()).decode("ascii")


class Answer(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *args):
        pass


class Server(http.server.ThreadingHTTPServer):
    def handle_error(self, request, client_address):        # a client that refused the certificate: expected here
        pass


@pytest.fixture
def pki(tmp_path):
    pytest.importorskip("cryptography")         # (the public CI has none: the parts above run there)
    maker = Maker()
    servers = []

    def serve(leaf, *chain):
        """A server showing `leaf` (its key: "leaf") and `chain` -> its https address."""
        both = tmp_path / f"served-{len(servers)}.pem"
        both.write_text(maker.key("leaf") + leaf + "".join(chain), encoding="ascii")
        server = Server(("127.0.0.1", 0), Answer)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(both)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        servers.append(server)
        return f"https://localhost:{server.server_address[1]}/"
    maker.serve = serve
    yield maker
    for server in servers:
        server.shutdown()
        server.server_close()


def _certifi(monkeypatch, tmp_path, *pems):
    path = tmp_path / "certifi.pem"
    path.write_text("# 公的なルート\n" + "\n".join(pems), encoding="utf-8")
    monkeypatch.setattr(certifi, "where", lambda: str(path))


def _both_doors(url):
    """What `tls.urlopen` and `tls.opener` answer: "ok", or why the certificate was refused."""
    said = []
    for door in (lambda: tls.urlopen(url, timeout=10), lambda: tls.opener().open(url, timeout=10)):
        try:
            with door() as response:
                said.append("ok" if response.read() == b"{}" else "?")
        except urllib.error.URLError as e:
            assert tls.refused(e), e
            said.append(e.reason.verify_message)
    assert said[0] == said[1]
    return said[0]


def _github(pki):
    """GitHub's chain of 2026-12-26 in small: leaf <- new root's copy signed by the old root, as the server sends it;
    and what a PC may hold: the old root, the new root itself, the old copy that ended."""
    old = pki.cert("old root", "old root")
    new = pki.cert("new root", "new root")
    ended_copy = pki.cert("new root", "old root", NOW - 5 * YEAR, NOW - YEAR)
    url = pki.serve(pki.cert("leaf", "new root", host="localhost"), pki.cert("new root", "old root"))
    return url, old, new, ended_copy


def test_an_ended_copy_of_the_root_in_windows_store_no_longer_stops_the_call(pki, monkeypatch, tmp_path):
    url, old, new, ended_copy = _github(pki)
    _store(monkeypatch, old, ended_copy)
    with pytest.raises(urllib.error.URLError) as before:       # the fault: Python's own default, on such a PC
        urllib.request.urlopen(url, timeout=10)
    assert before.value.reason.verify_message == "certificate has expired"
    _certifi(monkeypatch, tmp_path, old, new)
    assert _both_doors(url) == "ok"
    assert update_checker._http_json(url) == {}, "the update check itself"


def test_a_root_windows_never_fetched_is_certifis(pki, monkeypatch, tmp_path):
    url, old, new, _ended = _github(pki)
    _store(monkeypatch)
    _certifi(monkeypatch, tmp_path, new)
    assert _both_doors(url) == "ok"


def test_a_companys_own_root_in_windows_store_keeps_working(pki, monkeypatch, tmp_path):
    url = pki.serve(pki.cert("leaf", "company", host="localhost"))
    _store(monkeypatch, pki.cert("company", "company"))
    _certifi(monkeypatch, tmp_path, pki.cert("public", "public"))
    assert _both_doors(url) == "ok"


@pytest.mark.parametrize("what, why", [("ended", "certificate has expired"), ("early", "certificate is not yet valid"),
                                       ("other-name", "Hostname mismatch"), ("self-signed", "self-signed certificate"),
                                       ("unknown", "unable to get local issuer certificate")])
def test_a_bad_certificate_is_still_refused(pki, monkeypatch, tmp_path, what, why):
    root = pki.cert("public", "public")
    leaf = {"ended": lambda: pki.cert("leaf", "public", NOW - 2 * YEAR, NOW - YEAR, host="localhost"),
            "early": lambda: pki.cert("leaf", "public", NOW + YEAR, NOW + 2 * YEAR, host="localhost"),
            "other-name": lambda: pki.cert("leaf", "public", host="github.example"),
            "self-signed": lambda: pki.cert("leaf", "leaf", host="localhost"),
            "unknown": lambda: pki.cert("leaf", "stranger", host="localhost")}[what]()
    _store(monkeypatch, root)
    _certifi(monkeypatch, tmp_path, root)
    assert _both_doors(pki.serve(leaf)).startswith(why)
