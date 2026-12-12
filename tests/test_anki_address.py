"""One AnkiConnect address (E1.4 §A): `anki_connect.address(settings)`, read by every Anki caller.

2.x had two keys with the same default — `anki_connect_url` and `junban_url` — so a hand edit of one split the sync
from Junban. Lean (Sonic 2026-12-11) reads only `anki_connect_url`. What this file holds:
  * the rule, over every case a settings.json can be in (a 2.x `junban_url` left in one is not read);
  * a source guard: nothing reads either key but `address()` and the named exceptions.
"""
import os
import re

import pytest

from app import anki_connect

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT = anki_connect.DEFAULT_URL
CUSTOM = "http://127.0.0.1:18765"           # a non-default loopback port, as a second AnkiConnect would use
OTHER = "http://localhost:28765"


@pytest.mark.parametrize("settings, expected", [
    ({}, DEFAULT),                                                           # not set
    (None, DEFAULT),
    ({"anki_connect_url": DEFAULT}, DEFAULT),
    ({"anki_connect_url": CUSTOM}, CUSTOM),                                  # the one key, edited
    ({"anki_connect_url": f"  {CUSTOM}\n"}, CUSTOM),                         # whitespace
    ({"anki_connect_url": ""}, DEFAULT),                                     # empty string
    ({"anki_connect_url": None}, DEFAULT),
    ({"junban_url": CUSTOM}, DEFAULT),                                       # 2.x's key: no longer read (lean)
    ({"anki_connect_url": OTHER, "junban_url": CUSTOM}, OTHER),
])
def test_the_address_rule(settings, expected):
    assert anki_connect.address(settings) == expected


# --- the source guard -------------------------------------------------------------------------------- #
# Where the two keys may be named in code: `address()` itself, the core default, the run signature's
# non-analysis list and where each setting belongs (`PLACED`, W1.3).
_ALLOWED = {
    os.path.join("app", "anki_connect.py"): 1,
    os.path.join("app", "settings_manager.py"): 1,
    os.path.join("app", "analyzer.py"): 1,
    os.path.join("app", "settings_placement.py"): 1,
    # 3.0's Settings page names the key, never reads the address: the row and its words, and the write that makes
    # *New cards a day* read Anki again (through `address()`)
    os.path.join("app", "qt", "settings_catalog.py"): 2,
    os.path.join("app", "qt", "settings_strings.py"): 1,
    os.path.join("app", "qt", "settings_connect.py"): 1,
}
_KEY = re.compile(r"""["'](anki_connect_url|junban_url)["']""")


def _code_files():
    for top in ("app", "modules"):
        for where, dirs, files in os.walk(os.path.join(_ROOT, top)):
            dirs[:] = [d for d in dirs if d not in ("tests", "__pycache__", "vendor")]
            for name in files:
                if name.endswith(".py"):
                    yield os.path.join(where, name)
    yield os.path.join(_ROOT, "app_entry.py")


def test_no_code_reads_either_address_key_but_the_one_function():
    found = {}
    for path in _code_files():
        with open(path, encoding="utf-8") as handle:
            count = len(_KEY.findall(handle.read()))
        if count:
            found[os.path.relpath(path, _ROOT)] = count
    assert found == _ALLOWED

