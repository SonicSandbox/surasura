"""How Surasura makes a secure call off this machine: the one home of its TLS trust (TLS-ROOTS).

Python's own default trusts what lies in Windows' certificate store at that moment, and nothing else. Windows fetches a
public root only when a program that asks Windows itself needs it, which Python never does; and it may still hold an old
copy of one, signed by another root and long ended, which OpenSSL then takes before the good one the server sends. Both
fail a perfectly good server: GitHub's certificate of 2026-12-26 read as *certificate has expired* that way, and no
update was found any more. `context()` trusts Windows' store **and** certifi's public roots (Mozilla's list; `requests`
brings it, the build carries it), so a company's own root in Windows' store keeps working, and a public one Windows
lacks is there.

Never less checking: `ssl.create_default_context`'s rules whole (the chain, the dates, the host's name). An ended,
self-signed or wrong-name certificate is refused as before. There is no way to switch any of it off here.

Every `urllib` call off the machine goes through `urlopen` or `opener` (tests/test_tls_one_home.py finds one that
doesn't); loopback calls (AnkiConnect, the voice's server) have no TLS and stay as they are. The standard library's
module attributes are called (`urllib.request.urlopen`), so a test's patch of them still holds.
"""
import logging
import re
import ssl
import urllib.request

logger = logging.getLogger(__name__)
_PEM = re.compile(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", re.S)


def roots_in(path):
    """The certificates of a PEM bundle as DER, a list (package_app.py checks a build's bundle with it too)."""
    with open(path, encoding="ascii", errors="replace") as f:
        return [ssl.PEM_cert_to_DER_cert(pem) for pem in _PEM.findall(f.read())]


def _public_roots():
    """certifi's roots as DER, one after another (OpenSSL 3 reads its PEM file in ~280 ms, this in ~35), or b"" when
    there is no certifi to read: Windows' store alone, as before."""
    try:
        import certifi
        return b"".join(roots_in(certifi.where()))
    except (ImportError, OSError, ValueError) as e:
        logger.warning("certifi's roots couldn't be read (%s): Windows' store alone", e)
        return b""


def context():
    """A new client context: Python's default one (Windows' store, every check on), with certifi's roots beside it."""
    made = ssl.create_default_context()
    made.set_alpn_protocols(["http/1.1"])            # as http.client's own default context
    roots = _public_roots()
    if roots:
        try:
            made.load_verify_locations(cadata=roots)
        except ssl.SSLError:                         # a torn file: what it could read stays, the checks stay
            pass
    return made


def urlopen(request, timeout):
    """`urllib.request.urlopen` with `context()`."""
    return urllib.request.urlopen(request, timeout=timeout, context=context())


def opener(*handlers):
    """`urllib.request.build_opener(*handlers)` with `context()`."""
    return urllib.request.build_opener(urllib.request.HTTPSHandler(context=context()), *handlers)


def refused(error):
    """Whether `error` (or what it carries: a URLError's reason, a DownloadError's cause) is a certificate refused."""
    for _ in range(5):
        if error is None:
            return False
        if isinstance(error, ssl.SSLCertVerificationError):
            return True
        reason = getattr(error, "reason", None)
        error = reason if isinstance(reason, BaseException) else error.__cause__
    return False
