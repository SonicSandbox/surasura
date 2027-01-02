"""READ-TRIES: a file read in the moment it is replaced is read a moment later, never an error.

The known words are replaced whole (`os.replace`) by a sync, a ✓ and Connect. On Windows an open in those few
milliseconds is a PermissionError: a Generate that met it stopped with exit code 1. What a wrong answer costs: a
Generate that fails for nothing — or a file that is truly missing or refused read as empty, or only after a long wait.
"""
import builtins
import json
import os
import time

import pytest

from app import analyzer, anki_sync, path_utils

WORDS = {"ja": ["図書館", "読む"], "zh": ["图书馆", "看书"]}
LANGS = pytest.mark.parametrize("lang", ["ja", "zh"])


def _known(folder, lang):
    path = folder / "KnownWord.json"
    path.write_text(json.dumps({"words": [{"dictForm": w, "knownStatus": "KNOWN"} for w in WORDS[lang]]},
                               ensure_ascii=False), encoding="utf-8")
    return str(path)


def _refuse(monkeypatch, path, times):
    """The next `times` opens of `path` are refused, as while `os.replace` is at work -> the opens asked, counted."""
    opened, real = [], builtins.open

    def refusing(file, *a, **k):
        if file == path:
            opened.append(file)
            if len(opened) <= times:
                raise PermissionError(13, "Permission denied", file)
        return real(file, *a, **k)
    monkeypatch.setattr(builtins, "open", refusing)
    return opened


@LANGS
@pytest.mark.parametrize("times", [1, len(path_utils.READ_WAITS) if hasattr(path_utils, "READ_WAITS") else 4])
def test_a_generate_reads_the_known_words_though_they_are_replaced_just_then(tmp_path, monkeypatch, lang, times):
    path = _known(tmp_path, lang)
    opened = _refuse(monkeypatch, path, times)
    tokenizer = analyzer.JapaneseTokenizer() if lang == "ja" else analyzer.ChineseTokenizer()
    _tuples, lemmas = analyzer.load_known_words(path, tokenizer)
    assert WORDS[lang][0] in lemmas
    assert len(opened) >= times + 1


@LANGS
def test_the_words_read_are_the_new_files(tmp_path, monkeypatch, lang):
    # the replace lands between two tries: what is read is the file that stands there then, whole
    path = _known(tmp_path, lang)
    _refuse(monkeypatch, path, 1)
    new = json.dumps({"words": []}).encode()
    monkeypatch.setattr(path_utils.time, "sleep", lambda _s: anki_sync._atomic_write_bytes(path, new))
    assert json.loads(path_utils.read_text(path, lang)) == {"words": []}


def test_a_file_that_is_not_there_is_said_at_once(tmp_path, monkeypatch):
    monkeypatch.setattr(path_utils.time, "sleep", lambda _s: pytest.fail("waited for a file that isn't there"))
    with pytest.raises(FileNotFoundError):
        path_utils.read_text(str(tmp_path / "KnownWord.json"), "ja")


def test_a_folder_in_its_place_is_said_at_once(tmp_path, monkeypatch):
    # (Windows answers a folder's open with the same PermissionError)
    monkeypatch.setattr(path_utils.time, "sleep", lambda _s: pytest.fail("waited for a folder"))
    with pytest.raises(OSError):
        path_utils.read_text(str(tmp_path), "ja")


def test_a_file_that_stays_refused_keeps_its_own_error_after_a_moment(tmp_path, monkeypatch):
    path = _known(tmp_path, "ja")
    opened = _refuse(monkeypatch, path, 99)
    began = time.monotonic()
    with pytest.raises(PermissionError) as e:
        path_utils.read_text(path, "ja")
    assert e.value.filename == path and len(opened) == len(path_utils.READ_WAITS) + 1
    assert round(sum(path_utils.READ_WAITS), 3) <= 0.15 and time.monotonic() - began < 5     # (a slow machine's sleep)
    assert os.path.getsize(path), "nothing is written by a read"
