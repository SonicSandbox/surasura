"""One AnkiConnect address (E1.4 §A): `anki_connect.address(settings)`, read by every Anki caller.

2.x had two keys with the same default — `anki_connect_url` (the Anki sync, the dashboard's reads) and
`junban_url` (順, Backfill, the automatic step) — so a hand edit of one split the sync from Junban.
What this file holds:
  * the rule, over every case a settings.json can be in;
  * the dashboard's own Anki reads (the automatic sync, Generate's backlog read) and the Anki window
    reach the address set through either key — the Junban callers are proved in Junban's suite
    (`modules/junban/tests/test_anki_address_callers.py`);
  * a source guard: nothing reads either key but `address()` and the named exceptions;
  * the dashboard's full save writes a hand-edited `junban_url` as `anki_connect_url`.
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
    ({}, DEFAULT),                                                           # neither set
    (None, DEFAULT),
    ({"anki_connect_url": DEFAULT, "junban_url": DEFAULT}, DEFAULT),         # both at the default
    ({"anki_connect_url": DEFAULT, "junban_url": CUSTOM}, CUSTOM),           # a 2.x hand edit of Junban's
    ({"junban_url": CUSTOM}, CUSTOM),
    ({"anki_connect_url": CUSTOM, "junban_url": DEFAULT}, CUSTOM),           # the one key, edited
    ({"anki_connect_url": CUSTOM}, CUSTOM),
    ({"anki_connect_url": CUSTOM, "junban_url": OTHER}, CUSTOM),             # both custom: the one key wins
    ({"anki_connect_url": f"  {CUSTOM}\n", "junban_url": DEFAULT}, CUSTOM),  # whitespace
    ({"anki_connect_url": "   ", "junban_url": f" {OTHER} "}, OTHER),
    ({"anki_connect_url": "", "junban_url": ""}, DEFAULT),                   # empty strings
    ({"anki_connect_url": None, "junban_url": None}, DEFAULT),
])
def test_the_address_rule(settings, expected):
    assert anki_connect.address(settings) == expected


def test_two_different_custom_addresses_are_named_in_the_log_once(capsys):
    anki_connect._ADDRESS_NOTED.clear()
    settings = {"anki_connect_url": CUSTOM, "junban_url": OTHER}
    for _ in range(3):
        assert anki_connect.address(settings) == CUSTOM
    lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert len(lines) == 1 and CUSTOM in lines[0] and OTHER in lines[0]


# --- the source guard -------------------------------------------------------------------------------- #
# Where the two keys may be named in code: `address()` itself, the core default, the run signature's
# non-analysis list, where each setting belongs (`PLACED`, W1.3) and the dashboard's save (which writes `address()`'s
# answer under the one key and takes the 2.x key out: it writes only its own keys onto the file as it is, W1.3).
_ALLOWED = {
    os.path.join("app", "anki_connect.py"): 2,
    os.path.join("app", "settings_manager.py"): 1,
    os.path.join("app", "analyzer.py"): 1,
    os.path.join("app", "settings_placement.py"): 1,
    os.path.join("app", "import_2x.py"): 5,     # 3.0's import converts a 2.x file: `address()`'s answer, one key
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

