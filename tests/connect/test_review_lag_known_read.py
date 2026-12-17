"""REVIEW-LAG: Connect's known test (`verbs._known_test`, the one `swap.states` asks at each look) reads only the known
terms the token store's per-term cache (G8, `Store.known_terms`) doesn't hold, when KnownWord.json moved since the
store's signature cache was kept — and gives the very words a full read of the file gives.

Why: after each Generate in a review spell, Connect's look read every ~14k known terms again (6-9 s on a laptop) for a
word or two Anki had just synced; the sentence picker's read right after it (`sentence_corpus.known_sets`) took 0.5 s,
because it already went through the per-term cache.

Real known-words files from tests/Test Resources (a slice, for speed), ja + zh; the store where Connect looks for it
(`token_index.store_path_for`, in the test root); nothing written to it by the known test (read-only).
"""
import json
import os

import pytest

from app import analyzer
from app import sentence_corpus as sc
from app import token_index as ti
from app.cli import verbs
from app.path_utils import get_user_files_path

_NEW = {"ja": ("寝坊", "鯨幕", "勘違い"), "zh": ("夜市", "麻辣烫", "臭豆腐")}


def _known_file(language, resources, extra=()):
    """The real known-words file's first 300 known entries, plus `extra` terms a sync added, as the user's file."""
    name = "KnownWord.json" if language == "ja" else "KnownWords.json"
    with open(os.path.join(resources, name), encoding="utf-8-sig") as f:
        data = json.load(f)
    words = data["words"] if isinstance(data, dict) else data
    words = [w for w in words if w.get("knownStatus") == "KNOWN" and w.get("dictForm")][:300]
    held = {w["dictForm"] for w in words}
    words += [{"dictForm": term, "knownStatus": "KNOWN"} for term in extra if term not in held]
    folder = get_user_files_path(language)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "KnownWord.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"words": words}, f, ensure_ascii=False)
    return path, held


def _counting(monkeypatch, language):
    """Every text a known term is read by the tokenizer with."""
    cls = analyzer.JapaneseTokenizer if language == "ja" else analyzer.ChineseTokenizer
    name = "tokenize_sentences" if language == "ja" else "tokenize"
    real = getattr(cls, name)
    asked = []

    def counted(self, text, *a, **k):
        asked.append(text)
        return real(self, text, *a, **k)
    monkeypatch.setattr(cls, name, counted)
    return asked


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_connects_known_test_after_a_sync_reads_only_the_new_terms_and_knows_what_a_full_read_knows(
        monkeypatch, language, ja_resources_dir, zh_resources_dir):
    resources = ja_resources_dir if language == "ja" else zh_resources_dir
    tokenizer, script = verbs._reading({}, language)        # as `swap.states` makes them
    path, held = _known_file(language, resources)
    store = ti.open_store(language, path=ti.store_path_for(language))
    try:
        sc.known_sets(language, store, {})                  # a run before: the signature cache + the per-term cache
        kept_sig = store.get_meta("known_sig")
    finally:
        store.close()

    # Anki synced two words (the file moves: the signature cache misses)
    new = [w for w in _NEW[language] if w not in held][:2]
    assert len(new) == 2
    path, _ = _known_file(language, resources, extra=new)
    asked = _counting(monkeypatch, language)
    got = []
    real_load = analyzer.load_known_words
    monkeypatch.setattr(analyzer, "load_known_words",
                        lambda *a, **k: (lambda r: (got.append(r), r)[1])(real_load(*a, **k)))
    known = verbs._known_test(language, tokenizer, script)
    assert set(new) <= set(asked), "the synced words are read"
    assert not set(asked) & held, "no term the store holds is tokenized again"

    monkeypatch.setattr(analyzer, "load_known_words", real_load)
    full = real_load(path, verbs._reading({}, language)[0])    # every term read, nothing held
    assert got == [full], "the very sets a full read of the file gives"
    assert all(known(pair) for pair in full[0]) and full[0]
    assert all(known((term, "")) for term in new), "the synced words themselves are known (their lemmas)"

    store = ti.open_store(language, path=ti.store_path_for(language))
    try:
        assert store.get_meta("known_sig") == kept_sig, "the known test writes nothing to the store"
    finally:
        store.close()


def test_with_no_terms_held_the_known_test_reads_the_whole_file_as_before(monkeypatch, ja_resources_dir):
    # why: a store keyed to another tokenizer (an update) holds no usable terms — every term is read, never an error
    tokenizer, script = verbs._reading({}, "ja")
    _known_file("ja", ja_resources_dir)
    store = ti.open_store("ja", path=ti.store_path_for("ja"))
    try:
        sc.known_sets("ja", store, {})
        store.set_meta("build_sig", "another tokenizer")
    finally:
        store.close()
    path, held = _known_file("ja", ja_resources_dir, extra=_NEW["ja"][:1])
    asked = _counting(monkeypatch, "ja")
    known = verbs._known_test("ja", tokenizer, script)
    assert len(set(asked) & held) > 3, "every term read again"
    full = analyzer.load_known_words(path, verbs._reading({}, "ja")[0])
    assert all(known(pair) for pair in full[0])


def test_a_per_term_cache_it_cannot_read_falls_back_to_the_whole_file(monkeypatch, ja_resources_dir):
    # why: a blob that unpacks but holds something else must not stop Connect's look — the file is read as before
    tokenizer, script = verbs._reading({}, "ja")
    _known_file("ja", ja_resources_dir)
    store = ti.open_store("ja", path=ti.store_path_for("ja"))
    try:
        sc.known_sets("ja", store, {})
    finally:
        store.close()
    path, _held = _known_file("ja", ja_resources_dir, extra=_NEW["ja"][:1])

    def broken(self, *a, **k):
        raise TypeError("not a term table")
    monkeypatch.setattr(ti.Store, "known_terms", broken)
    known = verbs._known_test("ja", tokenizer, script)
    full = analyzer.load_known_words(path, verbs._reading({}, "ja")[0])
    assert full[0] and all(known(pair) for pair in full[0])
