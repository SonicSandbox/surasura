"""What one ✓ costs (MARK-FAST): the known words, their count and the sync's state read once a press and carried through,
and a changed word told from a move at the first part that differs.

What a wrong answer would cost: a word another writer (the Anki sync, the journey page, another window, surasura-cli)
put in the known words while a press was under way written over; a footer, a *N new* or a sync's number that is the
press's own and not the file's; a changed library taken for a move, so its Generate never comes.
On the real Japanese and Chinese known-words files of Test Resources.
"""
import hashlib
import json
import os
import random
import threading
import types

import pytest

from app import analyzer, anki_sync, plan_engine, plan_rules
from app.services import journey as J, word_lists, word_marks
from tests.test_journey_waits import _baseline, _trigger
from tests.test_word_marks import KNOWN_SAMPLE, NEW, _fresh_session, lang   # noqa: F401 (fixtures)

# What another writer adds meanwhile: words neither sample holds
OTHERS = {"ja": "灯台守", "zh": "灯塔"}


def _old_bytes(data):
    """KnownWord.json as every version before wrote it."""
    return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")


def _raw(language):
    with open(anki_sync._known_path(language), "rb") as f:
        return f.read()


def _words(language):
    return [e["dictForm"] for e in json.loads(_raw(language).decode("utf-8-sig"))["words"]]


def _another_writer(language, word=None):
    """Another program's write, as the sync makes it: the file read, a card's word appended, written whole."""
    word = word or OTHERS[language]
    data = json.loads(_raw(language).decode("utf-8-sig"))
    data["words"].append(anki_sync._entry(word, 1740000000001, language, "2026-12-31T12:00:00"))
    anki_sync._atomic_write_bytes(anki_sync._known_path(language), _old_bytes(data))
    return word


class Window:
    """The window's `Services`, as far as a mark goes: its own `mark_words`, `undo_marks` and `_words_marked`, with the
    numbers, the footer and the keeper stood in for. `between(step)`: what happens before the numbers and the count."""

    def __init__(self, language, between=lambda step: None):
        from app.qt import shell
        self.language, self.closing, self.replan, self.words_heard = language, threading.Event(), None, []
        self.hand_marks = types.SimpleNamespace(over=threading.Event(), keep=lambda: None)
        self.left = self.footer = None

        def leave_out(words):
            self.left = words

        def known_changed():
            between("count")
            count = anki_sync.count_known(language)
            self.footer = (count, anki_sync.moved_since_sync(language, count))

        def idle(_wait):
            between("idle")
        self.writer = types.SimpleNamespace(numbers=types.SimpleNamespace(language=language, leave_out=leave_out,
                                                                          idle=idle))
        self.automation = types.SimpleNamespace(known_changed=known_changed)
        for name in ("mark_words", "undo_marks", "_words_marked"):
            setattr(self, name, types.MethodType(getattr(shell.Services, name), self))


def _true_footer(language):
    """The footer worked out from the files alone, nothing kept: what it must say."""
    data = json.loads(_raw(language).decode("utf-8-sig"))
    total = anki_sync.known_figure(language, data["words"]).total
    with open(anki_sync._state_path(language), encoding="utf-8") as f:
        state = json.load(f)
    signed = state.get("moved_sig") == anki_sync.known_signature(anki_sync._known_path(language))
    return total, (total - state["moved_from"] if signed else None)


def _synced(language, moved_from=3):
    """The sync's state as its last run left it, signed for the file as it stands."""
    sig = anki_sync.known_signature(anki_sync._known_path(language))
    anki_sync._save_state(language, {"note_ids": [1740000000000], "note_terms": {"1740000000000": [NEW[language][0]]},
                                     "known_sig": sig, "moved_sig": sig, "moved_from": moved_from})


# --- item 1: read once a press ------------------------------------------------------------------------------------- #
def test_a_press_parses_the_known_words_once_and_says_what_it_said(lang, monkeypatch):
    _synced(lang)
    window, parsed, loads = Window(lang), [], json.loads
    word = NEW[lang][0]

    def counted(text, *a, **k):
        if '"dictForm"' in text:
            parsed.append(len(text))
        return loads(text, *a, **k)
    with monkeypatch.context() as patched:
        patched.setattr(anki_sync.json, "loads", counted)
        result = window.mark_words(lang, [(word, "known")])
    assert result.done == [(word, None, "known")] and result.error is None
    assert len(parsed) == 1, parsed                              # (before: the write, the numbers and the count, one each)
    assert window.footer == _true_footer(lang) and window.footer[1] is None   # (a hand's mark is no sync's)
    assert window.left == set(word_marks.marks(lang)) and word in window.left


def test_a_press_and_its_undo_write_the_bytes_they_always_wrote(lang):
    _synced(lang)
    window, word = Window(lang), NEW[lang][0]
    before = json.loads(_raw(lang).decode("utf-8-sig"))
    done = window.mark_words(lang, [(word, "known")])
    after = json.loads(_raw(lang).decode("utf-8"))
    assert _raw(lang) == _old_bytes(after)
    assert after["words"][:-1] == before["words"] and after["words"][-1]["dictForm"] == word
    count = window.footer[0]
    undone = window.undo_marks(lang, done.undo_id)
    assert undone.done == [(word, "known", None)]
    assert _raw(lang) == _old_bytes(before)
    assert window.footer == _true_footer(lang) and window.footer[0] == count - 1 and word not in window.left


@pytest.mark.parametrize("mark", ["known", "ignore", "learning"])
def test_what_another_writer_put_there_before_the_write_stays(lang, mark):
    # the door reads the known words for its stale rule, then the press writes: a sync landed in between
    known = anki_sync.KnownFile(lang)
    known.read()
    known.keys()
    other = _another_writer(lang)
    word = other if mark == "learning" else NEW[lang][0]         # (Still learning: of the very word that came)
    window = Window(lang)
    result = window.mark_words(lang, [(word, mark)], known=known)
    assert result.done and result.error is None
    assert other in _words(lang)
    assert window.footer[0] == _true_footer_count(lang)
    assert word_marks.states(lang, [word])[word] == mark


def _true_footer_count(language):
    return anki_sync.known_figure(language, json.loads(_raw(language).decode("utf-8-sig"))["words"]).total


@pytest.mark.parametrize("step", ["idle", "count"])
def test_what_another_writer_puts_there_after_the_write_is_counted_and_kept(lang, step):
    _synced(lang)
    came = []

    def between(at):
        if at == step and not came:
            came.append(_another_writer(lang))
    window = Window(lang, between)
    done = window.mark_words(lang, [(NEW[lang][0], "known")])
    assert came and came[0] in _words(lang) and NEW[lang][0] in _words(lang)
    assert window.footer == _true_footer(lang)
    window.undo_marks(lang, done.undo_id)                         # the press's Undo takes its own word, never theirs
    assert came[0] in _words(lang) and NEW[lang][0] not in _words(lang)
    assert window.footer == _true_footer(lang)


def test_a_press_that_waits_for_a_sync_writes_on_what_the_sync_left(lang):
    # the lock held by another writer: the press waits, then reads what was written meanwhile
    held, refused = anki_sync.hold_known_words(lang, "Anki known-words sync")
    assert refused is None and held is not None
    known = anki_sync.KnownFile(lang)
    known.read()
    waiting, out = threading.Event(), []
    press = threading.Thread(target=lambda: out.append(word_marks.apply(
        lang, [(NEW[lang][0], "known")], known=known, on_wait=lambda _holder: waiting.set())), daemon=True)
    press.start()
    try:
        assert waiting.wait(10)
        other = _another_writer(lang)
    finally:
        held.release()
    press.join(20)
    assert out and out[0].error is None
    assert {other, NEW[lang][0]} <= set(_words(lang))


def test_a_sync_by_another_program_is_the_number_said_next(lang):
    # the state kept from this program's own save is used only while the file still holds those bytes
    _synced(lang, moved_from=3)
    total = anki_sync.count_known(lang)
    assert anki_sync.moved_since_sync(lang, total) == total - 3
    path = anki_sync._state_path(lang)
    with open(path, encoding="utf-8") as f:
        state = json.load(f)
    size = os.path.getsize(path)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(dict(state, moved_from=5), f, ensure_ascii=False)
    assert os.path.getsize(path) == size                          # (the same size: only the bytes tell)
    assert anki_sync.moved_since_sync(lang, total) == total - 5
    for broken in (b"{", b"[]", "{\"moved_from\": 1".encode("utf-16")):
        with open(path, "wb") as f:
            f.write(broken)
        assert anki_sync.moved_since_sync(lang, total) is None
    os.remove(path)
    assert anki_sync.moved_since_sync(lang, total) is None


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_known_words_are_written_byte_for_byte_as_before(language):
    with open(KNOWN_SAMPLE[language], encoding="utf-8-sig") as f:
        sample = json.load(f)
    rows = sample["words"]
    was = {"knownStatus": "KNOWN", "hasCard": 1}
    turned = dict(rows[0], notKnown={"at": "2026-12-31T12:00:00", "ms": 1, "was": was, "why": []})
    odd = [dict(rows[0], dictForm="},\n      {"), dict(rows[0], dictForm='"}],\\n\u2028'), {}, [], None, NEW[language][0],
           {"a": 1.5, "b": None, "c": True, "d": ""}, {"only": []}]
    many = (rows * 600)[:600]
    for words in (rows, [], rows[:1], many[:255], many[:256], many[:257], many[:300] + [turned] + many[300:], odd):
        for data in (dict(sample, words=words), {"words": words}, {"words": words, "after": {"deep": [1, {}]}}, words):
            assert anki_sync._known_bytes(data) == _old_bytes(data)
    pick = random.Random(31)
    for _ in range(200):
        words = [pick.choice(odd + [turned, rows[0]]) for _ in range(pick.randrange(6))]
        assert anki_sync._known_bytes({"words": words}) == _old_bytes({"words": words})


# --- item 3: a no at the first part that differs ------------------------------------------------------------------- #
def _old_signature(parts, order_free=False):
    """The run signature as every version before hashed it."""
    if order_free:
        parts = dict(parts, files=sorted(([fp, sig, st] for fp, sig, _l, _w, st in parts["files"]), key=lambda f: f[0]))
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


SHOW = {"ja": "図書館の利用者", "zh": "商店每天都开门"}


@pytest.mark.parametrize("count", [0, 1, 255, 256, 257, 2000])
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_signature_in_pieces_is_the_old_digest(language, count):
    files = [[f"H:/{SHOW[language]}/{i // 12}/第{i}話 \"{i}\".srt", None if i == 3 else [1700000000.123 + i, 14426 + i],
              "HighPriority", 2.5 if i % 2 else 10, "anime"] for i in range(count)]
    parts = {"files": files, "known": "[true, 1700000000.5, 123]", "lists": [[1.5, 2], None, None], "freq": [],
             "args": [language, False, None, "asis"], "reference": [f[0] for f in files], "debug_word_stats": False,
             "settings": json.dumps({"表": SHOW[language]}, ensure_ascii=False), "auto_band": {"b": [1], "a": os.sep}}
    for order_free in (False, True):
        for chunked in (False, True):
            assert plan_rules.signature_digest(parts, order_free, chunked) == _old_signature(parts, order_free)
    assert plan_rules.signature_digest({}) == _old_signature({})


def _changes(parts):
    """{what changed since the plan: the run signature's parts then}, from a real library's."""
    files = parts["files"]
    first, rest = files[0], files[1:]
    renamed = [os.path.join(os.path.dirname(first[0]), "改名_" + os.path.basename(first[0]))] + first[1:]
    return {
        "nothing": parts,
        "a move": dict(parts, files=rest + [first]),
        "a move to another tier": dict(parts, files=rest + [first[:2] + ["GoalContent", 1, first[4]]]),
        "sorted again": dict(parts, files=sorted(files, key=lambda f: f[0], reverse=True)),
        "renamed": dict(parts, files=[renamed] + rest),
        "added": dict(parts, files=files + [renamed]),
        "removed": dict(parts, files=rest),
        "edited": dict(parts, files=[[first[0], [first[1][0] + 1, first[1][1]]] + first[2:]] + rest),
        "unreadable file": dict(parts, files=[[first[0], None] + first[2:]] + rest),
        "another kind": dict(parts, files=[first[:4] + ["book"]] + rest),
        "no files": dict(parts, files=[]),
        "a word known": dict(parts, known="[true, 1.5, 9]"),
        "a word known and a move": dict(parts, known="[true, 1.5, 9]", files=rest + [first]),
        "a list": dict(parts, lists=[[1.5, 9]] + parts["lists"][1:]),
        "one list more": dict(parts, lists=parts["lists"] + [[1.5, 9]]),
        "a setting": dict(parts, settings=parts["settings"] + " "),
        "an argument": dict(parts, args=parts["args"] + ["word_list"]),
        "another build": dict(parts, engine="0"),
        "a file set aside": dict(parts, files=rest, reference=["0" * 16]),
        "a part more": dict(parts, auto_band=None),
        "a part less": {k: v for k, v in parts.items() if k != "freq"},
        "no signature": None,
    }


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_only_a_move_is_a_move_whatever_changed(language, monkeypatch):
    # one real Generate; then each change, the answer beside the old road's: the whole signature, hashed as before
    store, settings, root, _controller = _baseline(language)
    try:
        from app.services import moves
        path = os.path.join(root, "results", analyzer.PLAN_FILE)
        header, whole = plan_engine.read_header(path), plan_engine.load(path)
        engine, stamp, parts, epoch = moves.plan_inputs(language, settings, store)
        yes = set()
        for name, now in _changes(parts).items():
            old = now is not None and _old_signature(now, order_free=True) == header["order_free_signature"]
            got = plan_engine.only_order(header, language, engine, stamp, now, epoch)
            assert got is old, name
            assert got is (plan_engine.check(whole, language, engine, stamp, now, epoch) is None), name
            # a plan that doesn't keep its parts: the whole signature alone answers, as it did
            bare = {k: v for k, v in header.items() if k != "order_free_parts"}
            assert plan_engine.only_order(bare, language, engine, stamp, now, epoch) is old, name
            yes |= {name} if got else set()
        assert yes == {"nothing", "a move", "a move to another tier", "sorted again"}
        for wrong in ((language, "0", stamp), ("zh" if language == "ja" else "ja", engine, stamp),
                      (language, engine, "another run's")):
            assert plan_engine.only_order(header, *wrong, parts, epoch) is False
        assert plan_engine.only_order(header, language, engine, stamp, parts, "another library") is False

        # the window's question: a move is one, and a word marked after it is no move, told without hashing the files
        _trigger("move", store, settings, root, language)
        assert J.moved_state(settings, language) == "owed"
        hashed, digest = [], plan_rules.signature_digest
        monkeypatch.setattr(plan_rules, "signature_digest", lambda *a, **k: hashed.append(a) or digest(*a, **k))
        assert word_marks.apply(language, [(NEW[language][0], "known")]).done
        assert J.moved_state(settings, language) is None and hashed == []
    finally:
        store.close()
        word_lists._BACKED_UP.clear()
