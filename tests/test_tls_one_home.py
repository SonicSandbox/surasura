"""TLS-ROOTS: every `urllib` call off the machine goes through `app/tls.py`, and nothing anywhere switches a check off.

A new `urlopen` on Python's default trust would work here and fail on a learner's PC, silently; one with its checks off
would work everywhere and protect nobody. So the source is read: each name below, wherever it stands, is in the list
with its reason, or this fails naming the line.
"""
import ast
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CALLS = {"urlopen", "build_opener", "install_opener", "urlretrieve", "URLopener", "FancyURLopener", "HTTPSConnection",
         "HTTPSHandler", "SSLContext"}
UNCHECKED = {"_create_unverified_context", "_create_stdlib_context", "CERT_NONE", "CERT_OPTIONAL",
             "_create_default_https_context", "disable_warnings"}
LOOPBACK, LOCAL_FILE = "this computer only, no TLS", "a file:// address of a rehearsal"
ALLOWED = {"app/anki_connect.py": ({"urlopen": 1}, LOOPBACK),
           "app/update_checker.py": ({"urlopen": 1}, LOCAL_FILE),
           "app/piyo_phone/link.py": ({"SSLContext": 1}, "the phone link's own server side"),
           "modules/irodori/server.py": ({"build_opener": 1}, LOOPBACK)}


def _names(tree):
    """(name, line) of each name used: x.name, name, "name" (getattr's), `from m import name`. `tls.urlopen` / `tls.opener` are the home's."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            if not (isinstance(node.value, ast.Name) and node.value.id == "tls"):
                yield node.attr, node.lineno
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.value, node.lineno
        elif isinstance(node, ast.Name):
            yield node.id, node.lineno
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                yield alias.name, node.lineno


def _switched_off(tree):
    """Lines that turn a check off: `verify=False`, `check_hostname = False`, `context.verify_mode = …`."""
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg in ("verify", "check_hostname") \
                and isinstance(node.value, ast.Constant) and not node.value.value:
            yield node.value.lineno
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Attribute) and target.attr in ("check_hostname", "verify_mode", "verify"):
                    yield node.lineno


def _sources():
    for top in ("app", "modules"):
        for folder, folders, files in os.walk(os.path.join(ROOT, top)):
            folders[:] = [f for f in folders if f not in ("tests", "__pycache__")]
            for name in files:
                if name.endswith(".py"):
                    path = os.path.join(folder, name)
                    yield os.path.relpath(path, ROOT).replace(os.sep, "/"), path


def _look(rel, source):
    if rel == "app/tls.py":
        return []
    tree = ast.parse(source)
    found = [(name, line) for name, line in _names(tree) if name in CALLS]
    bad = [f"{rel}:{line} {name}" for name, line in _names(tree) if name in UNCHECKED]
    bad += [f"{rel}:{line} a check switched off" for line in _switched_off(tree)]
    allowed = dict(ALLOWED.get(rel, ({}, ""))[0])
    for name, line in found:
        allowed[name] = allowed.get(name, 0) - 1
        if allowed[name] < 0:
            bad.append(f"{rel}:{line} {name}: use app.tls's urlopen / opener")
    return bad


def test_every_secure_call_goes_through_the_one_home():
    seen, bad = 0, []
    for rel, path in _sources():
        with open(path, encoding="utf-8") as f:
            source = f.read()
        seen += 1
        if any(word in source for word in CALLS | UNCHECKED | {"verify", "check_hostname"}):
            bad += _look(rel, source)
    assert seen > 100 and not bad, "\n".join(bad)


@pytest.mark.parametrize("line", [
    "import urllib.request\nurllib.request.urlopen('https://x')", "from urllib.request import urlopen as u",
    "import urllib.request as r\nr.build_opener()", "import http.client\nhttp.client.HTTPSConnection('x')",
    "def f(opener=urllib.request.urlopen): pass", "import ssl\nssl._create_unverified_context()",
    "requests.get('https://x', verify=False)", "c.check_hostname = False", "session.verify = False",
    "getattr(urllib.request, 'urlopen')('https://x')", "import ssl\nssl.SSLContext(ssl.PROTOCOL_TLS)",
    "pool(cert_reqs='CERT_NONE')", "c.verify_mode = ssl.CERT_NONE"])
def test_the_look_finds_a_new_one(line):
    assert _look("app/new.py", line)


def test_the_homes_own_door_is_none():
    assert _look("app/new.py", "from app import tls\ntls.urlopen('https://x', timeout=5)\ntls.opener()") == []
