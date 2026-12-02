"""The live Anki -> known words engine (`app/anki_sync.py`), against a fake AnkiConnect — never live Anki.

**Why this file is so long:** the engine writes the user's `KnownWord.json`, which CLAUDE.md §4 calls
sacred, and it is meant to run silently in the background. Every rule it lives by is a way the file
could otherwise be damaged without anyone noticing:

  * append-only — an existing entry is never modified, removed or reordered (spec D2/I3);
  * only studied notes count — the new-card backlog is what Junban ranks (D3);
  * a file that cannot be parsed is never written (I4); every write is atomic (I5);
  * delta syncs, with a full resync when anything that would change the answer changed — including
    another importer overwriting the file (D4);
  * Replace is the only path that removes entries, and it verifies a byte-identical backup first (D12).

`FakeCollection` behaves like a small Anki collection behind AnkiConnect: it answers `findNotes`
by actually evaluating the deck / `-is:new` / `-is:suspended` / `note:` / `edited:n` terms of the query, so a
test fails if the engine sends the wrong search, not merely if it sends a different string. It is
reached by patching the global `urllib.request.urlopen` — the same seam as `test_anki_connect.py`
and every Junban test.

Real Japanese (from `tests/Test Resources/ja/`) in every note field; one Chinese deck from
`tests/Test Resources/zh/`. The autouse `_isolate_user_data_root` fixture points `User Files/` at a
temp dir, and `test_nothing_is_written_outside_the_sandbox` asserts it.
"""
import json
import os
import re
import subprocess
import sys
import urllib.error
from types import SimpleNamespace
from unittest import mock

import pytest

from app import anki_sync
from app.path_utils import get_user_files_path

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = "http://127.0.0.1:8765"
NOTE_BASE = 1789712080047          # real-magnitude Anki note ids


# --------------------------------------------------------------------------- #
# The fake collection
# --------------------------------------------------------------------------- #
class _FakeResponse:
    def __init__(self, body):
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _ok(result):
    return {"result": result, "error": None}


class FakeCollection:
    """A handful of notes behind a fake AnkiConnect. Records every request (action + params)."""

    def __init__(self, notes=(), offline=False, edited_search=True):
        self.notes = []
        self.requests = []
        self.offline = offline
        self.edited_search = edited_search      # False: an Anki too old for `edited:n` (it refuses the search)
        for note in notes:
            self.add(**note)

    def add(self, word, deck="TheBank", model="Lapis", fields=None, new=False, suspended=False,
            note_id=None, edited=None):
        """`fields` is [(name, value), ...] in field order; default: Lapis-like Expression first.
        `edited`: how many days ago the note's text was last edited (None: long ago)."""
        if fields is None:
            fields = [("Expression", word), ("Sentence", f"{word}の例文です。"),
                      ("Meaning", "an English gloss")]
        note_id = note_id or NOTE_BASE + len(self.notes)
        self.notes.append({"noteId": note_id, "deck": deck, "model": model, "fields": fields,
                           "new": new, "suspended": suspended, "edited": edited})
        return note_id

    def edit(self, note_id, fields):
        """The user corrects a note in Anki today: new field values, its edit time now."""
        note = self.note(note_id)
        note["fields"] = fields
        note["edited"] = 0

    def note(self, note_id):
        return next(n for n in self.notes if n["noteId"] == note_id)

    # --- the wire ---
    def __call__(self, request, timeout=None):
        payload = json.loads(request.data.decode("utf-8"))
        self.requests.append(payload)
        if self.offline:
            raise urllib.error.URLError(ConnectionRefusedError(10061, "No connection could be made"))
        body = json.dumps(self._answer(payload), ensure_ascii=False).encode("utf-8")
        return _FakeResponse(body)

    def _answer(self, payload):
        action, params = payload["action"], payload.get("params") or {}
        if action == "multi":
            return _ok([self._answer(sub) for sub in params["actions"]])
        if action == "findNotes":
            if "edited:" in params["query"] and not self.edited_search:
                return {"result": None, "error": "Invalid search: edited:"}
            return _ok(self._find(params["query"]))
        if action == "notesInfo":
            by_id = {n["noteId"]: n for n in self.notes}
            return _ok([self._info(by_id[i]) if i in by_id else {} for i in params["notes"]])
        if action == "modelNames":
            return _ok(sorted({n["model"] for n in self.notes}))
        if action == "modelFieldNames":
            for n in self.notes:
                if n["model"] == params["modelName"]:
                    return _ok([name for name, _ in n["fields"]])
            return {"result": None, "error": "model was not found"}
        return _ok(None)

    @staticmethod
    def _unescape(value):
        return re.sub(r"\\(.)", r"\1", value)

    def _find(self, query):
        decks = [self._unescape(d) for d in re.findall(r'deck:"((?:[^"\\]|\\.)*)"', query)]
        models = [self._unescape(m) for m in re.findall(r'note:"((?:[^"\\]|\\.)*)"', query)]
        out = []
        for n in self.notes:
            if not any(n["deck"] == d or n["deck"].startswith(d + "::") for d in decks):
                continue
            if "-is:new" in query and n["new"]:
                continue
            if re.search(r"(?<!-)is:new", query) and not n["new"]:
                continue                        # the backlog: new cards only
            if "-is:suspended" in query and n["suspended"]:
                continue
            if models and n["model"] not in models:
                continue
            edited = re.search(r"edited:(\d+)", query)
            if edited and (n["edited"] is None or n["edited"] >= int(edited.group(1))):
                continue                        # Anki's edited:n — the text changed in the last n days
            out.append(n["noteId"])
        return out

    @staticmethod
    def _info(n):
        # Deliberately NOT in field order: a dict built from a reversed list. The engine must use
        # each field's `order`, never dict order (spec gotcha 9).
        fields = {name: {"value": value, "order": i}
                  for i, (name, value) in reversed(list(enumerate(n["fields"])))}
        return {"noteId": n["noteId"], "modelName": n["model"], "tags": [], "fields": fields}

    # --- what was asked ---
    @property
    def actions(self):
        return [r["action"] for r in self.requests]

    def notes_info_ids(self):
        return [i for r in self.requests if r["action"] == "notesInfo" for i in r["params"]["notes"]]


@pytest.fixture
def ja_words(ja_resources_dir):
    """Real vocabulary from the shared ja test sentences (context_test.txt)."""
    with open(os.path.join(ja_resources_dir, "context_test.txt"), encoding="utf-8") as f:
        text = f.read()
    words = ["冒険", "準備", "危険", "価値", "冒険家", "有名", "素晴らしい", "求める", "出かける", "今夜"]
    assert all(w[:2] in text for w in words), "the fixture words come from the real resource file"
    return words


@pytest.fixture
def migaku_file(ja_resources_dir):
    """A Migaku-shaped export (a slice of tests/Test Resources/ja/KnownWord.json): databaseFile header,
    KNOWN / LEARNING / UNKNOWN / IGNORED entries. Written into the sandboxed User Files/ja/."""
    with open(os.path.join(ja_resources_dir, "KnownWord.json"), encoding="utf-8") as f:
        data = json.load(f)
    words = data["words"]
    picked = [w for w in words if w["knownStatus"] == "KNOWN"][:30]
    for status in ("LEARNING", "UNKNOWN", "IGNORED"):
        picked += [w for w in words if w["knownStatus"] == status][:3]
    data["words"] = picked
    path = _known_path("ja")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    _write_json(path, data)
    return path


def _known_path(language="ja"):
    return os.path.join(get_user_files_path(language), "KnownWord.json")


def _state_path(language="ja"):
    return os.path.join(get_user_files_path(language), "anki_sync_state.json")


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def _words(language="ja"):
    with open(_known_path(language), encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, list) else data["words"]


def _anki_forms(language="ja"):
    return [w["dictForm"] for w in _words(language) if w.get("source") == "AnkiConnect"]


def _sync(fake, decks=("TheBank",), fields=(), **kw):
    with mock.patch("urllib.request.urlopen", fake):
        return anki_sync.sync(kw.pop("language", "ja"), URL, list(decks), list(fields), **kw)


def _replace(fake, decks=("TheBank",), fields=(), **kw):
    with mock.patch("urllib.request.urlopen", fake):
        return anki_sync.replace(kw.pop("language", "ja"), URL, list(decks), list(fields), **kw)


# --------------------------------------------------------------------------- #
# Pure helpers
# --------------------------------------------------------------------------- #
def test_scope_query_groups_decks_and_excludes_new_and_suspended():
    assert anki_sync.scope_query(["TheBank", "The Accelerator"]) == \
        '(deck:"TheBank" OR deck:"The Accelerator") -is:new -is:suspended'
    assert anki_sync.scope_query(["日本語::語彙"], include_suspended=True) == \
        '(deck:"日本語::語彙") -is:new'


def test_deck_names_with_quotes_are_escaped_in_the_query(ja_words):
    """A real deck name can contain quotes; unescaped, the search silently means something else."""
    deck = '語彙 "N3" \\ 厳選'
    assert anki_sync.scope_query([deck]) == '(deck:"語彙 \\"N3\\" \\\\ 厳選") -is:new -is:suspended'
    fake = FakeCollection([{"word": ja_words[0], "deck": deck}])
    result = _sync(fake, decks=[deck])
    assert result.error is None and result.added == 1, "the escaped query really finds the deck"


def test_resolve_fields_auto_named_two_fields_case_insensitive_and_unresolved():
    fields = ["Expression", "ExpressionFurigana", "Sentence", "Meaning"]
    assert anki_sync.resolve_fields(fields, []) == ["Expression"], "Auto = the first field"
    assert anki_sync.resolve_fields(fields, ["Sentence"]) == ["Sentence"]
    assert anki_sync.resolve_fields(fields, ["sentence", "EXPRESSION"]) == ["Sentence", "Expression"]
    assert anki_sync.resolve_fields(fields, ["Word"]) == [], "a note type lacking it resolves to nothing"
    assert anki_sync.resolve_fields(fields, ["Word", "Expression"]) == ["Expression"]
    assert anki_sync.resolve_fields([], []) == []


def test_deck_study_counts_is_one_multi_and_counts_only_studied_notes(ja_words):
    fake = FakeCollection()
    for w in ja_words[:3]:
        fake.add(w, deck="TheBank")
    fake.add(ja_words[3], deck="TheBank", new=True)
    fake.add(ja_words[4], deck="TheBank::サブ")                 # subdecks count toward the parent
    fake.add(ja_words[5], deck="The Accelerator", suspended=True)
    with mock.patch("urllib.request.urlopen", fake):
        counts = anki_sync.deck_study_counts(URL, ["TheBank", "The Accelerator"])
        with_suspended = anki_sync.deck_study_counts(URL, ["The Accelerator"], include_suspended=True)
        assert anki_sync.deck_study_counts(URL, []) == {}
    assert counts == {"TheBank": 4, "The Accelerator": 0}
    assert with_suspended == {"The Accelerator": 1}
    assert fake.actions == ["multi", "multi"], "one request per call; nothing sent for no decks"


def test_models_in_scope_lists_only_note_types_with_studied_notes_in_field_order(ja_words):
    fake = FakeCollection()
    fake.add(ja_words[0], model="Lapis")
    fake.add(ja_words[1], model="Kiku", fields=[("Word", ja_words[1]), ("Reading", "じゅんび")])
    fake.add(ja_words[2], model="Migaku Japanese", new=True,
             fields=[("Target Word", ja_words[2]), ("Sentence", "危険だ。")])
    fake.add(ja_words[3], model="Lapis", deck="Default")
    with mock.patch("urllib.request.urlopen", fake):
        models = anki_sync.models_in_scope(URL, ["TheBank"])
    assert models == {"Kiku": ["Word", "Reading"], "Lapis": ["Expression", "Sentence", "Meaning"]}
    assert fake.actions == ["modelNames", "multi", "multi"]


def test_importing_anki_sync_is_cheap():
    """The dashboard imports this on its UI thread (spec I6): no tkinter, pandas or tokenizers. A
    CLEAN subprocess, because pytest has already imported all of them in this one."""
    watch = ("tkinter", "pandas", "fugashi", "jieba")
    code = ("import app.anki_sync; import sys; "
            "print(','.join(m for m in %r if m in sys.modules))" % (watch,))
    env = {**os.environ, "PYTHONPATH": PROJECT_ROOT, "PYTHONIOENCODING": "utf-8"}
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env)
    assert result.returncode == 0, f"importing app.anki_sync failed:\n{result.stderr}"
    loaded = [m for m in result.stdout.strip().split(",") if m]
    assert loaded == [], f"`import app.anki_sync` eagerly loaded: {loaded}"


# --------------------------------------------------------------------------- #
# The first sync
# --------------------------------------------------------------------------- #
def test_first_sync_appends_studied_words_and_new_cards_never_count(ja_words):
    """D3: 73% of the reference collection is unstudied. Marking that backlog known would empty
    Junban's queue and lie to the analyzer."""
    fake = FakeCollection()
    studied = [fake.add(w) for w in ja_words[:4]]
    fake.add(ja_words[4], new=True)
    fake.add(ja_words[5], new=True)

    result = _sync(fake)

    assert result.error is None
    assert result.mode == "full", "no state yet -> full"
    assert (result.added, result.scanned) == (4, 4)
    assert _anki_forms() == ja_words[:4]
    entry = _words()[0]
    assert entry["knownStatus"] == "KNOWN" and entry["hasCard"] == 1 and entry["language"] == "ja"
    assert entry["ankiNoteId"] == studied[0], "source + note id make Anki words identifiable later"
    assert result.fields_by_model == {"Lapis": ["Expression"]}
    assert result.total_known == 4
    assert sorted(set(fake.notes_info_ids())) == sorted(studied), "new notes are never even fetched"


def test_missing_known_file_is_created_in_the_dict_format(ja_words):
    fake = FakeCollection([{"word": ja_words[0]}])
    assert not os.path.exists(_known_path())
    _sync(fake)
    with open(_known_path(), encoding="utf-8") as f:
        data = json.load(f)
    assert set(data) == {"exportDate", "source", "statistics", "words"}
    assert data["source"] == "AnkiConnect"
    assert [w["dictForm"] for w in data["words"]] == [ja_words[0]]


def test_suspended_cards_excluded_by_default_included_when_toggled_and_toggle_forces_full(ja_words):
    """D7: suspended cards are often the ones the user struggled with — off by default."""
    fake = FakeCollection()
    fake.add(ja_words[0])
    fake.add(ja_words[1], suspended=True)

    first = _sync(fake)
    assert _anki_forms() == [ja_words[0]]
    assert "-is:suspended" in fake.requests[0]["params"]["query"]

    fake.requests.clear()
    second = _sync(fake, include_suspended=True)
    assert second.mode == "full", "changing the toggle re-evaluates everything"
    assert "-is:suspended" not in fake.requests[0]["params"]["query"]
    assert _anki_forms() == [ja_words[0], ja_words[1]]
    assert (first.added, second.added) == (1, 1)


def test_nothing_is_written_outside_the_sandbox(ja_words):
    """The autouse sandbox must hold: the file and the state land under SURASURA_TEST_ROOT."""
    root = os.environ["SURASURA_TEST_ROOT"]
    _sync(FakeCollection([{"word": ja_words[0]}]))
    for path in (_known_path(), _state_path()):
        assert os.path.exists(path)
        assert os.path.commonpath([os.path.abspath(path), os.path.abspath(root)]) == os.path.abspath(root)
    assert not os.path.abspath(root).startswith(os.path.abspath(PROJECT_ROOT))


# --------------------------------------------------------------------------- #
# Delta and full
# --------------------------------------------------------------------------- #
def test_a_second_sync_with_no_changes_sends_one_findnotes_and_writes_nothing(ja_words):
    """The everyday case (~60 ms). Also proves known_sig is recorded AFTER our own write — otherwise
    this run would look like an external change and degrade to a full resync (gotcha 7)."""
    fake = FakeCollection([{"word": w} for w in ja_words[:5]])
    _sync(fake)
    before = _read_bytes(_known_path())
    mtime = os.stat(_known_path()).st_mtime_ns

    fake.requests.clear()
    result = _sync(fake)

    assert result.mode == "delta"
    assert fake.actions == ["multi"], "one request (the studied notes and the edited ones together); no notesInfo"
    assert (result.added, result.scanned, result.total_known) == (0, 0, 5)
    assert _read_bytes(_known_path()) == before
    assert os.stat(_known_path()).st_mtime_ns == mtime


def test_delta_fetches_exactly_the_newly_studied_notes(ja_words):
    fake = FakeCollection([{"word": w} for w in ja_words[:4]])
    _sync(fake)
    newly = [fake.add(w) for w in ja_words[4:7]]
    fake.add(ja_words[7], new=True)

    fake.requests.clear()
    result = _sync(fake)

    assert result.mode == "delta"
    assert fake.notes_info_ids() == newly
    assert result.added == 3 and result.scanned == 3
    assert _anki_forms() == ja_words[:7]


def test_state_records_the_current_note_set_not_a_union(ja_words):
    """Gotcha 8: a note deleted in Anki must drop out of the state (its word stays — append-only)."""
    fake = FakeCollection([{"word": w} for w in ja_words[:3]])
    _sync(fake)
    gone = fake.notes.pop(0)
    _sync(fake)
    state = anki_sync.load_state("ja")
    assert gone["noteId"] not in state["note_ids"]
    assert sorted(state["note_ids"]) == sorted(n["noteId"] for n in fake.notes)
    assert ja_words[0] in _anki_forms(), "the word of a deleted note is never removed"
    assert state["last_added"] == 0 and state["last_sync"]


def test_a_migaku_overwrite_between_syncs_forces_a_full_resync_that_reappends(ja_words, migaku_file):
    """D4: Migaku/Jiten imports overwrite KnownWord.json wholesale. The next sync notices (stat
    signature) and re-appends every Anki word instead of trusting its saved note ids."""
    migaku_bytes = _read_bytes(migaku_file)
    fake = FakeCollection([{"word": w} for w in ja_words[:4]])
    _sync(fake)
    assert _anki_forms() == ja_words[:4]

    with open(migaku_file, "wb") as f:                     # the Migaku importer runs again
        f.write(migaku_bytes + b"\n")
    fake.requests.clear()
    result = _sync(fake)

    assert result.mode == "full"
    assert sorted(set(fake.notes_info_ids())) == sorted(n["noteId"] for n in fake.notes)
    assert _anki_forms() == ja_words[:4]
    assert result.added == 4


@pytest.mark.parametrize("change", ["decks", "fields"])
def test_changing_decks_or_fields_forces_a_full_resync(ja_words, change):
    fake = FakeCollection()
    fake.add(ja_words[0], deck="TheBank")
    fake.add(ja_words[1], deck="The Accelerator")
    _sync(fake)
    fake.requests.clear()
    if change == "decks":
        result = _sync(fake, decks=["TheBank", "The Accelerator"])
        assert _anki_forms() == [ja_words[0], ja_words[1]]
    else:
        result = _sync(fake, fields=["Sentence"])
        # A word field holding a sentence is read as "Also read" reads one (`anki_match.holds_sentence`): whole.
        assert f"{ja_words[0]}の例文です" in _anki_forms()
    assert result.mode == "full"


def test_full_true_forces_a_full_resync(ja_words):
    """Shift-click in the window: re-reads notes whose word field was edited after syncing."""
    fake = FakeCollection([{"word": w} for w in ja_words[:2]])
    _sync(fake)
    fake.requests.clear()
    result = _sync(fake, full=True)
    assert result.mode == "full" and result.scanned == 2 and result.added == 0


def test_a_corrupt_state_file_is_quarantined_and_a_full_sync_adds_no_duplicates(ja_words):
    fake = FakeCollection([{"word": w} for w in ja_words[:3]])
    _sync(fake)
    with open(_state_path(), "w", encoding="utf-8") as f:
        f.write('{"note_ids": [1789712080047, 冒険')        # truncated mid-write
    result = _sync(fake)

    assert result.error is None and result.mode == "full"
    assert result.added == 0
    assert _anki_forms() == ja_words[:3], "appends are deduped, so the full sync is harmless"
    quarantined = [f for f in os.listdir(get_user_files_path("ja"))
                   if f.startswith("anki_sync_state.json.corrupt-")]
    assert len(quarantined) == 1
    assert anki_sync.load_state("ja")["decks"] == ["TheBank"], "a fresh, valid state replaced it"


# --------------------------------------------------------------------------- #
# Append-only against existing data
# --------------------------------------------------------------------------- #
def test_existing_entries_are_never_modified_or_reordered(ja_words, migaku_file):
    """I3. Every pre-existing entry must come back identical and in the same position."""
    before = json.loads(_read_bytes(migaku_file).decode("utf-8"))
    fake = FakeCollection([{"word": w} for w in ja_words])
    result = _sync(fake)
    after = json.loads(_read_bytes(migaku_file).decode("utf-8"))

    n = len(before["words"])
    assert after["words"][:n] == before["words"]
    assert len(after["words"]) == n + result.added
    assert after["databaseFile"] == before["databaseFile"], "unknown top-level keys preserved"
    assert after["statistics"] == before["statistics"] and after["exportDate"] == before["exportDate"]


def test_dedupe_against_known_and_hascard_entries_within_batch_and_nfkc(ja_words):
    """An existing KNOWN or hasCard=1 entry blocks the append; so does an earlier note in the same
    batch; halfwidth katakana (ｶﾞｯｺｳ) matches its fullwidth form (ガッコウ) after NFKC."""
    _write_json(_known_path(), {"exportDate": "2026-02-07T16:24:22", "statistics": {}, "words": [
        {"dictForm": ja_words[0], "secondary": "ぼうけん", "knownStatus": "KNOWN", "hasCard": 0},
        {"dictForm": ja_words[1], "secondary": "じゅんび", "knownStatus": "UNKNOWN", "hasCard": 1},
        {"dictForm": "ガッコウ", "secondary": "", "knownStatus": "KNOWN", "hasCard": 0},
    ]})
    fake = FakeCollection()
    for w in (ja_words[0], ja_words[1], "ｶﾞｯｺｳ", ja_words[2], ja_words[2], f" {ja_words[3]} "):
        fake.add(w)

    result = _sync(fake)

    assert _anki_forms() == [ja_words[2], ja_words[3]]
    assert result.added == 2
    assert result.total_known == 5


def test_an_existing_learning_entry_does_not_block_and_stays_byte_identical(ja_words, migaku_file):
    """The user studied it in Anki, so it is known now — but their Migaku entry is never touched."""
    learning = next(w for w in _words() if w["knownStatus"] == "LEARNING")
    ignored = next(w for w in _words() if w["knownStatus"] == "IGNORED")
    fake = FakeCollection([{"word": learning["dictForm"]}, {"word": ignored["dictForm"]}])

    _sync(fake)

    words = _words()
    assert learning in words and ignored in words, "originals unchanged"
    assert _anki_forms() == [learning["dictForm"], ignored["dictForm"]]


def test_a_legacy_list_format_file_is_appended_to_as_a_list(ja_words):
    legacy = [{"dictForm": "番", "secondary": "ばん", "knownStatus": "KNOWN", "hasCard": 0}]
    _write_json(_known_path(), legacy)
    _sync(FakeCollection([{"word": ja_words[0]}]))
    with open(_known_path(), encoding="utf-8") as f:
        data = json.load(f)
    assert isinstance(data, list)
    assert data[0] == legacy[0] and data[1]["dictForm"] == ja_words[0]


@pytest.mark.parametrize("content", [b'{"words": [{"dictForm": "\xe5\x86\x92\xe9\x99\xba"',
                                     b'"\xe5\x86\x92\xe9\x99\xba"',
                                     b'{"words": {"dictForm": "x"}}'])
def test_a_corrupt_known_file_is_never_written(ja_words, content):
    """I4 — the .apkg importer used to swallow this and overwrite the file with Anki-only words."""
    path = _known_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(content)
    result = _sync(FakeCollection([{"word": ja_words[0]}]))
    assert result.error and "nothing was changed" in result.error
    assert _read_bytes(path) == content
    assert not os.path.exists(_state_path()), "no state recorded for a run that wrote nothing"


def test_anki_offline_returns_an_error_and_touches_nothing(ja_words, migaku_file):
    fake = FakeCollection([{"word": w} for w in ja_words[:2]])
    _sync(fake)
    known, state = _read_bytes(migaku_file), _read_bytes(_state_path())

    fake.offline = True
    result = _sync(fake)

    assert result.error and "Is Anki running?" in result.error
    assert result.added == 0 and result.total_known == anki_sync.count_known("ja")
    assert _read_bytes(migaku_file) == known and _read_bytes(_state_path()) == state


def test_no_decks_is_an_error_without_contacting_anki(ja_words):
    fake = FakeCollection([{"word": ja_words[0]}])
    result = _sync(fake, decks=[])
    assert result.error and fake.requests == []


# --------------------------------------------------------------------------- #
# Fields and cleaning
# --------------------------------------------------------------------------- #
def test_field_resolution_auto_named_two_fields_case_insensitive_and_skipped_models(ja_words):
    fake = FakeCollection()
    fake.add(ja_words[0], model="Lapis")
    fake.add(ja_words[1], model="Kiku", fields=[("Word", ja_words[1]), ("Reading", "じゅんび")])

    auto = _sync(fake)
    assert _anki_forms() == [ja_words[0], ja_words[1]], "Auto = first field BY ORDER, per note type"
    assert auto.fields_by_model == {"Lapis": ["Expression"], "Kiku": ["Word"]}

    named = _sync(fake, fields=["expression"])               # case-insensitive
    assert named.fields_by_model == {"Lapis": ["Expression"], "Kiku": []}
    assert named.skipped_by_model == {"Kiku": 1}, "a wrong choice is visible, never silent"

    two = _sync(fake, fields=["Expression", "Reading"])
    assert two.fields_by_model == {"Lapis": ["Expression"], "Kiku": ["Reading"]}
    assert two.skipped_by_model == {}
    assert "じゅんび" in _anki_forms()


def test_field_cleaning_end_to_end(ja_words):
    """Ruby, bracket furigana, a second line, &quot; and [sound:] as real cards hold them — each field read
    as the ONE word it holds (`anki_match.card_word`, as Junban and the report read a card): the first
    line, its first word, without the quotes around it."""
    fake = FakeCollection()
    fake.add("", fields=[("Expression", "<ruby>冒険<rt>ぼうけん</rt></ruby>[sound:bouken.mp3]")])
    fake.add("", fields=[("Expression", " 準備[じゅんび]")])
    fake.add("", fields=[("Expression", "<div>危険</div><div>価値</div>")])
    fake.add("", fields=[("Expression", "&quot;有名&quot;")])
    fake.add("", fields=[("Expression", "素晴らしい・すばらしい")])
    _sync(fake)
    assert _anki_forms() == ["冒険", "準備", "危険", "有名", "素晴らしい"]


def test_a_japanese_fields_second_line_is_never_a_known_word_of_its_own():
    """A word with its reading typed on a second line — Anki writes a new line as a <br>, or as a <div>
    after the first. The known word is 撒く: before, the <div> line fused into 仰ぐあおぐ (no word at all) and
    the <br> line made まく, the reading, a known word of its own — which the analyzer reads alone as another
    word. A half-width field is its word in full width (ﾊﾞｼｯと is バシッと)."""
    fake = FakeCollection()
    fake.add("", fields=[("Expression", "撒く<br>まく")])
    fake.add("", fields=[("Expression", "仰ぐ<div>あおぐ</div>")])
    fake.add("", fields=[("Expression", "ﾊﾞｼｯと")])
    fake.add("", fields=[("Expression", "「冒険」")])
    _sync(fake)
    assert _anki_forms() == ["撒く", "仰ぐ", "バシッと", "冒険"]


def test_the_word_field_is_one_word_and_the_also_read_sentence_field_is_read_whole(monkeypatch):
    """The Anki window's two roles. The Word field holds one word: 撒く<br>まく is 撒く, never まく as a word of its
    own. "Also read" is read line by line, as its tooltip promises — a sentence field marks every word in the
    sentence as known: the analyzer tokenizes the whole line (you may have 1,000 cards but know 6,000 words)."""
    from app import analyzer
    fake = FakeCollection()
    fake.add("", fields=[("Expression", "撒く<br>まく"), ("Sentence", "昨日、友達と映画を見に行きました。")])
    _sync(fake, fields=["Expression", "Sentence"])
    assert _anki_forms() == ["撒く", "昨日、友達と映画を見に行きました。"]

    monkeypatch.setattr(analyzer, "SANITIZE_JA", True)
    _tuples, lemmas = analyzer.load_known_words(_known_path(), analyzer.JapaneseTokenizer())
    assert {"撒く", "昨日", "友達", "映画", "見る", "行く"} <= lemmas


def test_auto_with_nothing_in_also_read_reads_the_first_field_only():
    fake = FakeCollection()
    fake.add("", fields=[("Expression", "撒く<br>まく"), ("Sentence", "昨日、友達と映画を見に行きました。")])
    _sync(fake)
    assert _anki_forms() == ["撒く"]


def test_a_note_type_without_the_word_field_still_reads_also_read_line_by_line_and_never_as_a_word():
    """Roles go by what the user chose, not by what a note type happens to have: a Kiku note has no Expression,
    so its Sentence — the "Also read" field — is read line by line (two lines, two known terms, whether Anki
    wrote the second as a <br> or a <div>), never cut to its first word; and the backlog, which reads the Word
    field only, takes no word from it at all."""
    fake = FakeCollection()
    fake.add("", model="Kiku", fields=[("Word", "辞書"), ("Sentence", "駅前の本屋で辞書を買った。<br>帰りに公園を散歩した。")])
    fake.add("", model="Kiku", fields=[("Word", "雨"), ("Sentence", "朝から雨が降っていた。<div>傘を持って出かけた。</div>")])
    result = _sync(fake, fields=["Expression", "Sentence"])
    assert result.fields_by_model == {"Kiku": ["Sentence"]}
    assert _anki_forms() == ["駅前の本屋で辞書を買った。", "帰りに公園を散歩した。",
                             "朝から雨が降っていた。", "傘を持って出かけた。"]
    note = {"modelName": "Kiku", "fields": {"Word": {"value": "辞書", "order": 0},
                                            "Sentence": {"value": "駅前の本屋で辞書を買った。", "order": 1}}}
    assert anki_sync._backlog_entry(note, ["Expression", "Sentence"], "ja") is None
    assert anki_sync._backlog_entry(note, [], "ja")["word"] == "辞書"


def test_a_word_field_holding_a_sentence_is_read_as_also_read_reads_one(monkeypatch):
    """Sonic's alpha 9 try: his Word field is the card's Sentence, with nothing under Also read. Read as one word, でも、
    そんな気がする marked only でも. A word field that holds a sentence (`anki_match.holds_sentence`) is read as "Also
    read" reads one — the whole line, each line a term — so every word in it is known, and its set phrases (気がする's
    row, 気が為る) with Idioms and set phrases on. Each line loses the punctuation around it, as a word does. A second
    line in English holds no Japanese and is no term."""
    from app import analyzer
    fake = FakeCollection()
    fake.add("", fields=[("Expression", "気"), ("Sentence", "でも、そんな気がする。")])
    fake.add("", fields=[("Expression", "行く"), ("Sentence", "そうか。じゃあ、行こう<br>Okay, let's go then.")])
    fake.add("", fields=[("Expression", "遅い"), ("Sentence", "もう遅い気がする。<div>帰ろうか。</div>")])
    _sync(fake, fields=["Sentence"])
    assert _anki_forms() == ["でも、そんな気がする", "そうか。じゃあ、行こう", "もう遅い気がする", "帰ろうか"]

    monkeypatch.setattr(analyzer, "SANITIZE_JA", True)
    monkeypatch.setitem(analyzer.LOGIC, "phrase_rows", True)
    _tuples, lemmas = analyzer.load_known_words(_known_path(), analyzer.JapaneseTokenizer(library=False))
    assert {"でも", "そんな", "気", "為る", "気が為る", "遅い", "行く"} <= lemmas


def test_a_one_word_or_set_phrase_word_field_is_still_its_one_word():
    """What must not change: a word field holding one word — its reading on a second line or after a space or a comma,
    in brackets, after a stop, a list of dictionary words — is that word, as `card_word` reads it; a set-phrase card
    (気がする, 腑に落ちる) is the phrase, never read as a sentence; a field of one clause and no stop is read whole either
    way (そんな気がする)."""
    fake = FakeCollection()
    for value in ("撒く<br>まく", "「冒険」", "仰ぐ（あおぐ）", "撒く まく", "準備、じゅんび", "上層部、首脳部", "危険。",
                  "素晴らしい・すばらしい", "気がする", "腑に落ちる", "そんな気がする"):
        fake.add("", fields=[("Expression", value), ("Sentence", "昨日、友達と映画を見に行きました。")])
    _sync(fake, fields=["Expression"])
    assert _anki_forms() == ["撒く", "冒険", "仰ぐ", "準備", "上層部", "危険", "素晴らしい", "気がする", "腑に落ちる",
                             "そんな気がする"]


def test_notes_read_before_a_word_field_sentence_was_read_whole_are_read_again_once():
    """A sync state saved before this reading (no "reading" in it) makes the next sync a full one, once: the cards
    already seen give their whole sentence (append-only: the でも they gave before stays known). The sync after it is a
    delta again — nothing read twice."""
    fake = FakeCollection()
    fake.add("", fields=[("Expression", "気"), ("Sentence", "でも、そんな気がする。")])
    _sync(fake, fields=["Sentence"])
    state = json.loads(open(_state_path(), encoding="utf-8").read())
    assert state["reading"] == anki_sync.READING_VERSION
    del state["reading"]                                  # as 3.0's alphas saved it, the first clause read alone
    _write_json(_state_path(), state)
    _write_json(_known_path(), {"words": [anki_sync._entry("でも", 1, "ja", "2026-11-01T00:00:00")]})
    _write_json(_state_path(), dict(state, known_sig=anki_sync.known_signature(_known_path())))

    again = _sync(fake, fields=["Sentence"])
    assert again.mode == "full" and _anki_forms() == ["でも", "でも、そんな気がする"]
    assert _sync(fake, fields=["Sentence"]).mode == "delta"


def test_a_word_typed_with_a_stop_stays_the_entry_it_was_and_chinese_is_never_read_again():
    """A one-word card typed with a stop or an exclamation (ありがとう！ — kana, no JMdict kanji spelling) reads as a
    sentence of one clause: it is still the entry it was, ありがとう, so the one full re-read adds nothing beside it.
    Chinese read every line whole already: an old Chinese state is never read again in full for this."""
    fake = FakeCollection()
    fake.add("", fields=[("Expression", "ありがとう！"), ("Sentence", "本当にありがとう。")])
    fake.add("", fields=[("Expression", "すみません。")])
    _sync(fake)
    assert _anki_forms() == ["ありがとう", "すみません"]

    zh = FakeCollection()
    zh.add("", deck="中文::词汇", model="Chinese (basic)", fields=[("Hanzi", "冒险")])
    _sync(zh, decks=["中文"], language="zh")
    state = json.loads(open(_state_path("zh"), encoding="utf-8").read())
    del state["reading"]
    _write_json(_state_path("zh"), state)
    assert _sync(zh, decks=["中文"], language="zh").mode == "delta"


def test_replace_records_the_reading_so_the_next_sync_is_a_delta():
    """Replace reads every card with today's reading: it records it, so the sync after it reads nothing in full again."""
    fake = FakeCollection()
    fake.add("", fields=[("Expression", "気"), ("Sentence", "でも、そんな気がする。")])
    _sync(fake, fields=["Sentence"])
    state = json.loads(open(_state_path(), encoding="utf-8").read())
    del state["reading"]
    _write_json(_state_path(), state)
    assert _replace(fake, fields=["Sentence"]).error is None
    assert json.loads(open(_state_path(), encoding="utf-8").read())["reading"] == anki_sync.READING_VERSION
    assert _sync(fake, fields=["Sentence"]).mode == "delta"


def test_a_chinese_word_field_holding_a_sentence_is_read_whole_as_before():
    """Chinese: every field, the word field too, is read line by line already — a sentence there marks every word in
    it known (the analyzer cuts the line), and a word with its pinyin after a space stays one term. Nothing changed."""
    fake = FakeCollection()
    fake.add("", deck="中文::词汇", model="Chinese (basic)", fields=[("Hanzi", "我觉得，这次的冒险很有意思。")])
    fake.add("", deck="中文::词汇", model="Chinese (basic)", fields=[("Hanzi", "挑战 tiǎozhàn")])
    _sync(fake, decks=["中文"], language="zh")
    assert _anki_forms("zh") == ["我觉得，这次的冒险很有意思。", "挑战 tiǎozhàn"]


def test_a_chinese_field_still_gives_one_term_per_line():
    """What of a Chinese field is its word is still open: each line stays a term of its own, and a <br>
    between two words never fuses them."""
    fake = FakeCollection()
    fake.add("", deck="中文::词汇", model="Chinese (basic)", fields=[("Hanzi", "冒险<br>挑战")])
    _sync(fake, decks=["中文"], language="zh")
    assert _anki_forms("zh") == ["冒险", "挑战"]


def test_a_field_with_no_japanese_is_skipped(ja_words):
    fake = FakeCollection()
    fake.add(ja_words[0], fields=[("Meaning", "adventure; venture"), ("Expression", ja_words[0])])
    fake.add("", fields=[("Expression", "")])
    result = _sync(fake)
    assert result.added == 0 and not os.path.exists(_known_path()), "nothing appended, nothing written"
    assert result.skipped_by_model == {}, "resolved, just nothing usable in it"


def test_a_chinese_deck_appends_chinese_terms(zh_resources_dir):
    """The Anki button stays visible for zh (gotcha 12). Same path, zh's own User Files and regex."""
    with open(os.path.join(zh_resources_dir, "context_test.txt"), encoding="utf-8") as f:
        assert "挑战" in f.read()
    fake = FakeCollection()
    for w in ("冒险", "挑战", "勇敢", "坚强"):
        fake.add(w, deck="中文::词汇", model="Chinese (basic)",
                 fields=[("Hanzi", w), ("Pinyin", "màoxiǎn"), ("English", "adventure")])
    fake.add("", deck="中文::词汇", model="Chinese (basic)", fields=[("Hanzi", "ok")])

    result = _sync(fake, decks=["中文"], language="zh")

    assert result.error is None
    assert _anki_forms("zh") == ["冒险", "挑战", "勇敢", "坚强"]
    assert all(w["language"] == "zh" for w in _words("zh"))
    assert not os.path.exists(_known_path("ja"))


def test_a_card_written_in_cjk_extension_b_is_a_japanese_word():
    """𩸽 (ほっけ, Atka mackerel) and 𠮷 (the 吉 of 𠮷野家) are written in CJK Extension B, past U+FFFF. The
    sync's Japanese test was a copy of the analyzer's that stopped at U+9FAF, so such a card was skipped as
    holding no Japanese; both read app/unicode_ranges.py now. A field of Latin alone is still no word."""
    fake = FakeCollection()
    fake.add("𩸽")
    fake.add("𠮷")
    fake.add("", fields=[("Expression", "hokke")])
    result = _sync(fake)
    assert result.error is None and result.added == 2
    assert _anki_forms() == ["𩸽", "𠮷"]


def test_a_chinese_card_in_extension_a_or_b_or_a_ling_zero_is_a_chinese_word():
    """㗎 (a Cantonese particle, Extension A), 𨋢 (Hong Kong 'lift', Extension B) and 〇 (líng, the zero of
    二〇一六年) are Chinese characters: appended, where the old test ([一-鿿]) dropped all three."""
    fake = FakeCollection()
    for w in ("㗎", "𨋢", "〇"):
        fake.add(w, deck="中文::词汇", model="Chinese (basic)", fields=[("Hanzi", w), ("English", "a gloss")])
    result = _sync(fake, decks=["中文"], language="zh")
    assert result.error is None
    assert _anki_forms("zh") == ["㗎", "𨋢", "〇"]


# --------------------------------------------------------------------------- #
# count_known (D10)
# --------------------------------------------------------------------------- #
def test_count_known_counts_distinct_known_forms_across_sources(ja_words, migaku_file):
    migaku = _words()
    expected_migaku = len({w["dictForm"] for w in migaku
                           if w["knownStatus"] == "KNOWN" or w.get("hasCard") == 1})
    assert anki_sync.count_known("ja") == expected_migaku
    assert any(w["knownStatus"] in ("LEARNING", "UNKNOWN", "IGNORED") and w.get("hasCard") != 1
               for w in migaku), "the fixture really holds non-known entries to ignore"

    fresh = [w for w in ja_words if w not in {m["dictForm"] for m in migaku}]
    result = _sync(FakeCollection([{"word": w} for w in fresh]))
    assert result.total_known == anki_sync.count_known("ja") == expected_migaku + len(fresh)


def test_count_known_is_zero_for_a_missing_or_corrupt_file():
    assert anki_sync.count_known("ja") == 0
    os.makedirs(get_user_files_path("ja"), exist_ok=True)
    with open(_known_path(), "w", encoding="utf-8") as f:
        f.write("{冒険")
    assert anki_sync.count_known("ja") == 0


# --------------------------------------------------------------------------- #
# Replace / restore (D12)
# --------------------------------------------------------------------------- #
def _trash_files(language="ja"):
    trash = os.path.join(get_user_files_path(language), ".trash")
    return sorted(os.listdir(trash)) if os.path.isdir(trash) else []


def test_replace_dry_run_reports_the_numbers_and_writes_nothing(ja_words, migaku_file):
    before = _read_bytes(migaku_file)
    result = _replace(FakeCollection([{"word": w} for w in ja_words[:3]]), dry_run=True)
    assert result.mode == "dry-run" and result.error is None
    assert result.added == 3
    assert result.total_known == anki_sync.count_known("ja") > 3, "the CURRENT file's total"
    assert _read_bytes(migaku_file) == before and _trash_files() == []
    assert not os.path.exists(_state_path())


def test_replace_builds_an_anki_only_file_and_backs_up_the_old_one_byte_identical(ja_words, migaku_file):
    before = _read_bytes(migaku_file)
    fake = FakeCollection([{"word": w} for w in ja_words[:3]])
    fake.add(ja_words[3], new=True)

    result = _replace(fake)

    assert result.error is None and result.mode == "replace"
    # A clean slate from Anki: every Migaku entry is gone, the words dismissed there (IGNORED) too
    assert _anki_forms() == ja_words[:3] and len(_words()) == 3, "Migaku entries are gone"
    assert result.added == 3 and result.total_known == 3
    assert re.fullmatch(r"KnownWord\.\d{8}-\d{6}\.json", result.backup)
    assert _trash_files() == [result.backup]
    assert _read_bytes(os.path.join(get_user_files_path("ja"), ".trash", result.backup)) == before
    state = anki_sync.load_state("ja")
    assert state["last_backup"] == result.backup

    fake.requests.clear()
    assert _sync(fake).mode == "delta", "known_sig recorded after the replace's own write"


@pytest.mark.parametrize("scenario", ["offline", "empty"])
def test_replace_offline_or_with_zero_words_aborts_without_writing_or_backing_up(ja_words, migaku_file,
                                                                                   scenario):
    """An empty replace would wipe the user's list — never allowed."""
    before = _read_bytes(migaku_file)
    if scenario == "offline":
        fake = FakeCollection([{"word": ja_words[0]}], offline=True)
    else:
        fake = FakeCollection([{"word": ja_words[0], "new": True},
                               {"word": "", "fields": [("Expression", "adventure")]}])
    result = _replace(fake)
    assert result.error
    assert _read_bytes(migaku_file) == before
    assert _trash_files() == []
    assert not os.path.exists(_state_path())


def test_replace_aborts_before_writing_when_the_backup_copy_does_not_match(ja_words, migaku_file):
    before = _read_bytes(migaku_file)

    def bad_copy(src, dst):
        with open(src, "rb") as a, open(dst, "wb") as b:
            b.write(a.read()[:100])                          # a truncated copy (disk full, AV lock...)

    with mock.patch("app.anki_sync.shutil.copyfile", bad_copy):
        result = _replace(FakeCollection([{"word": w} for w in ja_words[:3]]))

    assert result.error and "Nothing was replaced" in result.error
    assert _read_bytes(migaku_file) == before
    assert not os.path.exists(_state_path())


def test_restore_backs_up_the_current_file_restores_byte_identical_and_clears_note_ids(ja_words,
                                                                                         migaku_file):
    original = _read_bytes(migaku_file)
    fake = FakeCollection([{"word": w} for w in ja_words[:3]])
    replaced = _replace(fake)
    anki_only = _read_bytes(migaku_file)

    result = anki_sync.restore_previous("ja")

    assert result.error is None and result.mode == "restore"
    assert _read_bytes(migaku_file) == original
    assert result.backup and result.backup != replaced.backup
    assert _read_bytes(os.path.join(get_user_files_path("ja"), ".trash", result.backup)) == anki_only, \
        "the restore is itself undoable"
    state = anki_sync.load_state("ja")
    assert state["note_ids"] == [] and state["last_backup"] == result.backup
    assert result.total_known == anki_sync.count_known("ja")

    fake.requests.clear()
    resync = _sync(fake)
    assert resync.mode == "full" and resync.scanned == 3, "the next sync re-evaluates cleanly"


def test_replace_drops_the_words_dismissed_in_migaku_counts_them_and_the_backup_keeps_them(ja_words, migaku_file):
    """Replace is a clean slate from Anki (by decision, the rule of every replacing import): the IGNORED entries —
    words the user dismissed in Migaku — are dropped, so they come back on the list. The dry run says how many, the
    number the confirmation shows; the dated backup still holds every one of them, as they were."""
    ignored = [w for w in _words() if w["knownStatus"] == "IGNORED"]
    assert len(ignored) == 3
    fake = FakeCollection([{"word": w} for w in ja_words[:3]])
    dry = _replace(fake, dry_run=True)
    assert (dry.added, dry.kept_graduated, dry.dropped_ignored) == (3, 0, 3)
    assert dry.total_known == anki_sync.count_known("ja") and dry.total_after == 3

    result = _replace(fake)

    assert result.error is None and result.dropped_ignored == 3 and result.total_after == result.total_known == 3
    assert [w for w in _words() if w["knownStatus"] == "IGNORED"] == []
    from app import token_index
    assert not set(token_index.ignored_entries(get_user_files_path("ja"), "ja")) & {w["dictForm"] for w in ignored}
    with open(os.path.join(get_user_files_path("ja"), ".trash", result.backup), encoding="utf-8") as f:
        backed_up = json.load(f)["words"]
    assert [w for w in backed_up if w["knownStatus"] == "IGNORED"] == ignored, "the backup keeps them, in order"


def test_replace_with_no_dismissed_words_counts_none_and_writes_anki_and_the_graduates_as_before(ja_words,
                                                                                                 migaku_file):
    """Empty state: a file with no IGNORED entries — nothing to drop (no "come back" line), the known and Graduates'
    numbers the same as with them."""
    with open(migaku_file, encoding="utf-8") as f:
        data = json.load(f)
    data["words"] = [w for w in data["words"] if w["knownStatus"] != "IGNORED"]
    data["words"].append({"dictForm": ja_words[6], "knownStatus": "KNOWN", "source": anki_sync.GRADUATED_SOURCE,
                          "language": "ja"})
    _write_json(migaku_file, data)
    result = _replace(FakeCollection([{"word": w} for w in ja_words[:3]]))
    assert result.error is None and (result.added, result.kept_graduated, result.dropped_ignored) == (3, 1, 0)
    assert result.total_known == result.total_after == 4
    assert [w["dictForm"] for w in _words()] == ja_words[:3] + [ja_words[6]]


def test_a_chinese_replace_drops_the_chinese_dismissed_words_and_its_backup_keeps_them(zh_resources_dir):
    """Chinese too: the Chinese list's IGNORED entries are dropped by its Replace and kept in its own backup."""
    with open(os.path.join(zh_resources_dir, "context_test.txt"), encoding="utf-8") as f:
        assert "冒险" in f.read()
    dismissed = {"dictForm": "危险", "knownStatus": "IGNORED", "language": "zh"}
    _write_json(_known_path("zh"), {"words": [{"dictForm": "勇敢", "knownStatus": "KNOWN", "language": "zh"},
                                              dismissed]})
    fake = FakeCollection()
    for w in ("冒险", "挑战"):
        fake.add(w, deck="中文::词汇", model="Chinese (basic)", fields=[("Hanzi", w)])

    result = _replace(fake, decks=["中文"], language="zh")

    assert result.error is None and result.dropped_ignored == 1 and result.total_known == 2
    assert [w["dictForm"] for w in _words("zh")] == ["冒险", "挑战"]
    with open(os.path.join(get_user_files_path("zh"), ".trash", result.backup), encoding="utf-8") as f:
        assert dismissed in json.load(f)["words"]


def test_replace_whose_numbers_changed_since_the_confirmation_writes_nothing_and_says_the_new_ones(ja_words,
                                                                                                   migaku_file):
    """The confirmation's numbers are the ones written: a card studied in Anki between the dry run and the yes makes
    the real replace stop before its backup, with the new numbers, so the window asks again."""
    before = _read_bytes(migaku_file)
    fake = FakeCollection([{"word": w} for w in ja_words[:3]])
    dry = _replace(fake, dry_run=True)
    fake.add(ja_words[3])                                     # studied meanwhile

    changed = _replace(fake, expect=anki_sync.confirmed(dry))

    assert changed.changed and changed.error is None and changed.mode == "dry-run"
    assert (changed.added, changed.total_after) == (4, 4)
    assert _read_bytes(migaku_file) == before and _trash_files() == [] and not os.path.exists(_state_path())

    result = _replace(fake, expect=anki_sync.confirmed(changed))
    assert result.error is None and not result.changed and result.mode == "replace" and result.total_known == 4


def test_replace_whose_dismissed_count_alone_changed_since_the_confirmation_writes_nothing(ja_words, migaku_file):
    """The dismissed count is one of the confirmed numbers too: a word dismissed (IGNORED) between the dry run and the
    yes moves only that count — Anki's words, the known totals and the Graduates' are the same — and the replace
    still stops before its backup, so the user is never told one number of words coming back and given another."""
    fake = FakeCollection([{"word": w} for w in ja_words[:3]])
    dry = _replace(fake, dry_run=True)
    data = json.loads(_read_bytes(migaku_file).decode("utf-8"))
    data["words"].append({"dictForm": "えっと", "knownStatus": "IGNORED", "hasCard": 0, "language": "ja"})
    _write_json(migaku_file, data)
    before = _read_bytes(migaku_file)

    changed = _replace(fake, expect=anki_sync.confirmed(dry))

    assert changed.changed and changed.error is None and changed.mode == "dry-run"
    assert (changed.added, changed.kept_graduated, changed.total_after) == (dry.added, dry.kept_graduated,
                                                                           dry.total_after)
    assert changed.dropped_ignored == dry.dropped_ignored + 1
    assert _read_bytes(migaku_file) == before and _trash_files() == [] and not os.path.exists(_state_path())


def test_restore_of_another_backup_than_the_one_confirmed_writes_nothing(ja_words, migaku_file):
    """Restore names the list it puts back (its backup); if the state points at another one by the time it runs (a
    second Replace meanwhile), nothing is restored and the window asks again."""
    first = _replace(FakeCollection([{"word": w} for w in ja_words[:3]]))
    second = _replace(FakeCollection([{"word": w} for w in ja_words[3:6]]))
    before = _read_bytes(migaku_file)
    result = anki_sync.restore_previous("ja", expect=first.backup)
    assert result.changed and result.error is None and _read_bytes(migaku_file) == before
    assert anki_sync.load_state("ja")["last_backup"] == second.backup
    assert anki_sync.restore_previous("ja", expect=second.backup).error is None


def test_restore_without_a_previous_replace_is_an_error():
    result = anki_sync.restore_previous("ja")
    assert result.error and result.mode == "restore" and result.backup is None


def test_replace_over_a_known_words_file_that_cannot_be_read_is_refused_the_dry_run_and_the_write(ja_words,
                                                                                                  migaku_file):
    """AD3-2: a KnownWord.json with one bad byte would count as "0 known now" and keep none of its dismissed or
    Graduates' words — the confirmation's numbers false. Replace refuses it as Sync does: nothing backed up, nothing
    written, the reason said (row 2's `known_file_refusal`, the rule of every replacing import)."""
    with open(migaku_file, "rb") as f:
        good = f.read()
    broken = good[: len(good) // 2]                           # truncated mid-file, as a crash or a hand edit leaves it
    with open(migaku_file, "wb") as f:
        f.write(broken)
    fake = FakeCollection([{"word": w} for w in ja_words[:3]])
    dry = _replace(fake, dry_run=True)
    assert dry.error and dry.total_after == 0, "no numbers to confirm"
    result = _replace(fake, expect=(3, 0, 0, 0, 3))           # the numbers the old dry run would have given
    assert result.error and not result.changed
    assert _read_bytes(migaku_file) == broken and _trash_files() == [] and not os.path.exists(_state_path())


def test_restore_whose_known_total_changed_since_the_confirmation_writes_nothing(ja_words, migaku_file):
    """AD3-8: "now N → then M" was confirmed; a sync that appended words meanwhile would be undone silently. The
    total is checked with the backup's name: changed, nothing restored, and the window asks again."""
    first = _replace(FakeCollection([{"word": w} for w in ja_words[:3]]))
    now = anki_sync.count_known("ja")
    fake = FakeCollection([{"word": w} for w in ja_words[:4]])
    _sync(fake)                                               # the automatic sync appends one word meanwhile
    assert anki_sync.count_known("ja") == now + 1
    before = _read_bytes(migaku_file)
    result = anki_sync.restore_previous("ja", expect=first.backup, now=now)
    assert result.changed and result.error is None and _read_bytes(migaku_file) == before
    assert anki_sync.restore_previous("ja", expect=first.backup, now=now + 1).error is None


def test_a_chinese_replace_and_restore_back_up_the_chinese_list_and_never_touch_the_japanese_one(migaku_file,
                                                                                                 zh_resources_dir):
    """Mutant H01 / H17 (row 3's Haiku list): the backup and the restore take the replaced language's own
    KnownWord.json — a Chinese Replace that copied the Japanese list as its backup would leave the Chinese words with no
    way back."""
    with open(os.path.join(zh_resources_dir, "context_test.txt"), encoding="utf-8") as f:
        assert "冒险" in f.read()
    ja_before = _read_bytes(migaku_file)
    _write_json(_known_path("zh"), {"words": [
        {"dictForm": w, "knownStatus": "KNOWN", "language": "zh"} for w in ("勇敢", "坚强")]})
    zh_before = _read_bytes(_known_path("zh"))
    fake = FakeCollection()
    for w in ("冒险", "挑战"):
        fake.add(w, deck="中文::词汇", model="Chinese (basic)", fields=[("Hanzi", w)])

    result = _replace(fake, decks=["中文"], language="zh")

    assert result.error is None and _anki_forms("zh") == ["冒险", "挑战"]
    backup = os.path.join(get_user_files_path("zh"), ".trash", result.backup)
    assert _read_bytes(backup) == zh_before, "the Chinese list's own bytes"
    assert _read_bytes(migaku_file) == ja_before
    restored = anki_sync.restore_previous("zh")
    assert restored.error is None and _read_bytes(_known_path("zh")) == zh_before
    assert _read_bytes(migaku_file) == ja_before, "the Japanese list untouched by the Chinese restore"


def test_replace_aborts_when_the_backup_copy_differs_at_the_same_length(ja_words, migaku_file):
    """Mutant H04: the backup is checked byte for byte, not by size — a copy of the right length with other bytes
    (a sector gone bad) is no backup."""
    before = _read_bytes(migaku_file)

    def bad_copy(src, dst):
        with open(src, "rb") as a, open(dst, "wb") as b:
            data = a.read()
            b.write(data[:-1] + (b"x" if data[-1:] != b"x" else b"y"))

    with mock.patch("app.anki_sync.shutil.copyfile", bad_copy):
        result = _replace(FakeCollection([{"word": w} for w in ja_words[:3]]))

    assert result.error and "Nothing was replaced" in result.error
    assert _read_bytes(migaku_file) == before and not os.path.exists(_state_path())


def test_a_known_words_file_broken_after_the_first_check_is_still_never_replaced(ja_words, migaku_file):
    """Mutant H07: Replace checks the file again under the known-words lock — one broken between the first check and
    the lock (another program's half write) is still refused, nothing backed up or written."""
    real = anki_sync._hold_known

    def broken_first(language, verb, *a, **k):
        with open(_known_path(language), "wb") as f:
            f.write(b'{"words": [{"dictForm": "')          # cut mid-entry
        return real(language, verb, *a, **k)

    with mock.patch.object(anki_sync, "_hold_known", broken_first):
        result = _replace(FakeCollection([{"word": w} for w in ja_words[:3]]))
    assert result.error and not result.changed
    assert _read_bytes(migaku_file) == b'{"words": [{"dictForm": "' and _trash_files() == []


def test_replace_counts_and_drops_the_dismissed_words_of_a_bare_list_known_words_file(ja_words, migaku_file):
    """Mutant H12: an older KnownWord.json is a bare list; its IGNORED entries are counted and dropped by Replace too,
    and kept by its backup."""
    with open(migaku_file, encoding="utf-8") as f:
        entries = json.load(f)["words"]
    ignored = [w for w in entries if w["knownStatus"] == "IGNORED"]
    assert ignored
    _write_json(migaku_file, entries)                        # the bare-list form
    fake = FakeCollection([{"word": w} for w in ja_words[:3]])
    dry = _replace(fake, dry_run=True)
    assert dry.dropped_ignored == len(ignored)
    result = _replace(fake)
    assert result.error is None
    assert [w for w in _words() if w["knownStatus"] == "IGNORED"] == []
    with open(os.path.join(get_user_files_path("ja"), ".trash", result.backup), encoding="utf-8") as f:
        assert [w for w in json.load(f) if w["knownStatus"] == "IGNORED"] == ignored


def test_a_dismissed_word_a_past_graduate_names_is_written_once_as_the_graduates(ja_words, migaku_file):
    """Mutant H15: a word both graduated (kept known) and dismissed in the old file is written once — the Graduate's
    KNOWN entry — never known and ignored at once."""
    word = ja_words[5]
    _write_json(migaku_file, {"words": [
        {"dictForm": word, "knownStatus": "KNOWN", "source": anki_sync.GRADUATED_SOURCE, "language": "ja"},
        {"dictForm": word, "knownStatus": "IGNORED", "language": "ja"}]})
    result = _replace(FakeCollection([{"word": w} for w in ja_words[:3]]))
    assert result.error is None and result.kept_graduated == 1 and result.dropped_ignored == 0
    assert [(w["dictForm"], w["knownStatus"]) for w in _words() if w["dictForm"] == word] == [(word, "KNOWN")]


# --------------------------------------------------------------------------- #
# Settings (I9)
# --------------------------------------------------------------------------- #
def test_sync_settings_have_defaults_and_never_change_the_run_signature(tmp_path):
    from app import analyzer, settings_manager
    from app.path_utils import get_user_file

    defaults = settings_manager.DEFAULT_SETTINGS
    assert defaults["anki_connect_url"] == "http://127.0.0.1:8765"
    assert defaults["anki_sync_auto"] is False and defaults["anki_sync_include_suspended"] is False
    assert defaults["anki_sync_decks"] == {} and defaults["anki_sync_fields"] == {}
    loaded = settings_manager.load_settings()
    loaded["anki_sync_decks"]["ja"] = ["TheBank"]
    assert settings_manager.DEFAULT_SETTINGS["anki_sync_decks"] == {}, "defaults are not aliased"

    args = SimpleNamespace(language="ja", min_freq=2, target_coverage=90, only_i_plus_one=False,
                           ensure_audio_example=False, include_single_chars=False,
                           exclude_freq_one=False, reinforce=False, context_min=10, context_max=50,
                           max_contexts=3)
    settings_path = get_user_file("settings.json")
    _write_json(settings_path, {"target_language": "ja"})
    base = analyzer.compute_run_signature("ja", [], args)
    _write_json(settings_path, {"target_language": "ja", "anki_connect_url": "http://localhost:8765",
                                "anki_sync_auto": True, "anki_sync_decks": {"ja": ["TheBank"]},
                                "anki_sync_fields": {"ja": ["Expression"]},
                                "anki_sync_include_suspended": True})
    assert base is not None
    assert analyzer.compute_run_signature("ja", [], args) == base


def test_optional_module_settings_never_change_the_run_signature():
    """The Junban panel saves its deck/order/touch-ups on every change, and the Anki window used to
    save every module's defaults. Hashing those made each click cost a full re-analysis on the next
    Generate. Module switches that only change what is SHOWN are excluded too — enable_youtube_preview
    among them since ENGINE_REVISION 11, when every run began writing the frequency cache it used to
    switch on. A setting the run does read still changes the signature."""
    from app import analyzer
    from app.path_utils import get_user_file

    args = SimpleNamespace(language="ja", min_freq=2, target_coverage=90, only_i_plus_one=False,
                           ensure_audio_example=False, include_single_chars=False,
                           exclude_freq_one=False, reinforce=False, context_min=10, context_max=50,
                           max_contexts=3)
    settings_path = get_user_file("settings.json")
    _write_json(settings_path, {"target_language": "ja"})
    base = analyzer.compute_run_signature("ja", [], args)

    _write_json(settings_path, {"target_language": "ja", "enable_junban": True,
                                "junban_deck": "TheBank", "junban_scope": "all",
                                "koe_voice": "Kore", "enable_koe": False, "reels_episode_range": "1-3",
                                "enable_reels": False, "hide_satoru": True,
                                "enable_youtube_transcripts": True, "youtube_risk_acknowledged": True,
                                "enable_youtube_preview": True})
    assert base is not None
    assert analyzer.compute_run_signature("ja", [], args) == base

    _write_json(settings_path, {"target_language": "ja", "exclude_single": False})
    assert analyzer.compute_run_signature("ja", [], args) != base


def test_the_anki_window_writes_only_its_own_keys(tmp_path):
    """Saving from the Anki window wrote the MERGED settings — every installed module's defaults —
    so Speech's hidden koe_* keys appeared for users who never revealed it."""
    import tkinter as tk
    from unittest.mock import MagicMock
    from app import anki_sync_gui
    from app.path_utils import get_user_file

    settings_path = get_user_file("settings.json")
    _write_json(settings_path, {"target_language": "ja", "theme": "Dark Flow"})
    root = tk.Tk()
    root.withdraw()
    try:
        host = MagicMock()
        host.var_anki_sync_auto = tk.BooleanVar(master=root, value=False)
        win = anki_sync_gui.AnkiSyncGui(root, app=host, language="ja")
        win.withdraw()
        win.decks = ["TheBank"]
        win._save()
    finally:
        root.destroy()
    with open(settings_path, encoding="utf-8") as f:
        saved = json.load(f)
    assert saved["anki_sync_decks"] == {"ja": ["TheBank"]}
    assert saved["theme"] == "Dark Flow", "what was on disk is kept"
    assert not [k for k in saved if k.startswith(("koe_", "junban_", "reels_"))], saved.keys()


# --------------------------------------------------------------------------- #
# The backlog (Junban_Backlog_Spec WP-B7): the new cards of the same decks, read-only
# --------------------------------------------------------------------------- #
_SOURCE = "[SubsPlease] Tetsunabe no Jan! - 04 (1080p)"


def _mined_fields(word, freqsort="30265"):
    """A Lapis note as anki_miner fills it (spec §4.2): the word, its sentence, its source and rank."""
    return [("Expression", word), ("Sentence", f"こいつは最低の{word}だよ。"),
            ("MiscInfo", f"{_SOURCE} @ 00:01:36"), ("FreqSort", freqsort)]


def _backlog_file(language="ja"):
    with open(os.path.join(get_user_files_path(language), "anki_backlog.json"), encoding="utf-8") as f:
        return json.load(f)


# --------------------------------------------------------------------------- #
# Edits: a card corrected after it was read is read again
# --------------------------------------------------------------------------- #
def test_a_card_edited_after_it_was_synced_is_read_again_and_nothing_is_removed(ja_words):
    """A card fixed in Anki after its word was synced (its word corrected, its sentence rewritten) is read again on
    the next everyday sync — Anki's own `edited:n` search, asked in the same request as the new notes — so the new
    word counts. Append-only: the word the edit took out stays known. The other notes are not read again."""
    fake = FakeCollection([{"word": w} for w in ja_words[:3]])
    _sync(fake)
    fixed = fake.notes[0]["noteId"]
    fake.edit(fixed, [("Expression", ja_words[5]), ("Sentence", f"{ja_words[5]}の例文です。")])

    fake.requests.clear()
    result = _sync(fake)

    assert result.mode == "delta" and result.added == 1
    assert fake.notes_info_ids() == [fixed], "only the edited note is read again"
    forms = [w["dictForm"] for w in _words()]
    assert ja_words[5] in forms and ja_words[0] in forms, "the new word is added; the old one stays known"


def test_an_anki_that_does_not_know_the_edited_search_still_syncs_new_cards(ja_words):
    """An Anki too old for `edited:n` refuses that search: the sync then reads new notes only, as it always did."""
    fake = FakeCollection([{"word": ja_words[0]}], edited_search=False)
    _sync(fake)
    fake.add(ja_words[1])

    result = _sync(fake)

    assert result.error is None and result.added == 1
    assert ja_words[1] in [w["dictForm"] for w in _words()]


def test_a_backlog_card_edited_after_it_was_read_gets_its_new_word():
    """The backlog reads a new card edited since it was written again, so the report's "In Anki" mark and Junban go
    by the corrected word — and a card whose word field was emptied loses its old entry."""
    fake = FakeCollection()
    critic = fake.add("評論家", fields=_mined_fields("評論家"), new=True)
    weep = fake.add("泣き虫", fields=_mined_fields("泣き虫"), new=True)
    with mock.patch("urllib.request.urlopen", fake):
        anki_sync.sync_backlog("ja", URL, ["TheBank"], [])
        fake.edit(critic, _mined_fields("批評家"))
        fake.edit(weep, _mined_fields(""))
        fake.requests.clear()
        count, error = anki_sync.sync_backlog("ja", URL, ["TheBank"], [])

    assert (count, error) == (1, None)
    assert sorted(fake.notes_info_ids()) == sorted([critic, weep]), "only the edited cards are read again"
    notes = _backlog_file()["notes"]
    assert notes[str(critic)]["word"] == "批評家" and str(weep) not in notes


def test_the_backlog_is_the_new_cards_of_the_same_decks_and_nothing_is_written_to_anki():
    """Only new, unsuspended cards of the chosen decks — studied ones are known words, not backlog —
    each with its word, its keys, its source and its FreqSort. Reads only: findNotes and notesInfo."""
    fake = FakeCollection()
    critic = fake.add("評論家", fields=_mined_fields("評論家"), new=True)
    fake.add("泣き虫", fields=_mined_fields("泣き虫"), new=True, suspended=True)
    fake.add("冒険", new=False)
    fake.add("甜麺醤", deck="The Accelerator", fields=_mined_fields("甜麺醤"), new=True)
    with mock.patch("urllib.request.urlopen", fake):
        count, error = anki_sync.sync_backlog("ja", URL, ["TheBank"], [])

    assert (count, error) == (1, None)
    entry = _backlog_file()["notes"][str(critic)]
    assert entry == {"word": "評論家", "keys": ["評論家"], "source": _SOURCE, "freqsort": 30265,
                     "line": "こいつは最低の評論家だよ。"}           # its sentence: the journey's On your card (#808)
    assert set(fake.actions) <= {"findNotes", "notesInfo"}
    assert anki_sync.backlog_keys("ja") == {"評論家"} and anki_sync.count_backlog("ja") == 1


def test_a_second_backlog_read_asks_only_about_notes_it_has_not_seen():
    """Delta by note id, like the known sync; a change of decks reads everything again."""
    fake = FakeCollection()
    fake.add("評論家", fields=_mined_fields("評論家"), new=True)
    with mock.patch("urllib.request.urlopen", fake):
        anki_sync.sync_backlog("ja", URL, ["TheBank"], [])
        weep = fake.add("泣き虫", fields=_mined_fields("泣き虫"), new=True)
        fake.requests.clear()
        count, _error = anki_sync.sync_backlog("ja", URL, ["TheBank"], [])
        assert count == 2 and fake.notes_info_ids() == [weep]

        fake.requests.clear()
        anki_sync.sync_backlog("ja", URL, ["TheBank", "The Accelerator"], [])
        assert len(fake.notes_info_ids()) == 2, "new decks: every note is read again"


def test_a_katakana_word_is_also_kept_under_its_hiragana_for_the_report():
    fake = FakeCollection()
    fake.add("スルリ", fields=_mined_fields("スルリ", ""), new=True)
    with mock.patch("urllib.request.urlopen", fake):
        anki_sync.sync_backlog("ja", URL, ["TheBank"], [])

    assert anki_sync.backlog_keys("ja") == {"スルリ", "するり"}
    assert list(_backlog_file()["notes"].values())[0]["freqsort"] is None


def test_a_new_card_written_in_cjk_extension_b_reaches_the_backlog():
    """A 𠮷 card waiting in Anki is marked in the report like any other: the backlog kept only cards holding
    Japanese by a range that stopped at U+9FAF, so it never reached the report."""
    fake = FakeCollection()
    fake.add("𠮷", fields=_mined_fields("𠮷"), new=True)
    with mock.patch("urllib.request.urlopen", fake):
        count, error = anki_sync.sync_backlog("ja", URL, ["TheBank"], [])
    assert (count, error) == (1, None)
    assert anki_sync.backlog_keys("ja") == {"𠮷"}


def test_a_hand_typed_field_is_read_as_the_one_word_junban_reads():
    """The label and the reorder read a card the same way (`anki_match.card_word`) — a word typed in
    quotes with its reading on a second line is 撒く, and its key is 撒く, not 「撒く」まく."""
    fake = FakeCollection()
    note = fake.add("撒く", fields=_mined_fields("「撒く」<br>まく"), new=True)
    with mock.patch("urllib.request.urlopen", fake):
        anki_sync.sync_backlog("ja", URL, ["TheBank"], [])

    assert _backlog_file()["notes"][str(note)]["word"] == "撒く"
    assert anki_sync.backlog_keys("ja") == {"撒く"}


def test_a_backlog_saved_by_an_older_version_is_read_again_once():
    """A note already read keeps its entry (delta by note id) — so a backlog saved before the field was
    read as its one word would keep 「撒く」まく for good. Another BACKLOG_VERSION reads every note again,
    once; the next sync is a delta again."""
    fake = FakeCollection()
    note = fake.add("撒く", fields=_mined_fields("「撒く」<br>まく"), new=True)
    os.makedirs(get_user_files_path("ja"), exist_ok=True)
    with open(os.path.join(get_user_files_path("ja"), "anki_backlog.json"), "w", encoding="utf-8") as f:
        json.dump({"version": 1, "decks": ["TheBank"], "fields": [], "notes": {
            str(note): {"word": "「撒く」まく", "keys": ["「撒く」まく"], "source": _SOURCE, "freqsort": 30265}}},
            f, ensure_ascii=False)
    with mock.patch("urllib.request.urlopen", fake):
        anki_sync.sync_backlog("ja", URL, ["TheBank"], [])
        assert fake.notes_info_ids() == [note], "an older backlog is read again"
        fake.requests.clear()
        anki_sync.sync_backlog("ja", URL, ["TheBank"], [])
        assert fake.notes_info_ids() == [], "and then kept, note by note"

    saved = _backlog_file()
    assert saved["version"] == anki_sync.BACKLOG_VERSION and saved["notes"][str(note)]["word"] == "撒く"


def test_a_failed_or_empty_backlog_read_keeps_the_last_one_and_known_words_are_never_touched(
        migaku_file):
    """Anki closed, or an empty answer where there was a backlog: the last backlog stays (the
    "refuse to write when the input can't be trusted" rule). KnownWord.json is not the backlog's."""
    before = _read_bytes(migaku_file)
    fake = FakeCollection()
    fake.add("評論家", fields=_mined_fields("評論家"), new=True)
    with mock.patch("urllib.request.urlopen", fake):
        anki_sync.sync_backlog("ja", URL, ["TheBank"], [])
    saved = _backlog_file()

    with mock.patch("urllib.request.urlopen", FakeCollection(offline=True)):
        count, error = anki_sync.sync_backlog("ja", URL, ["TheBank"], [])
    assert count == 1 and error and _backlog_file() == saved

    with mock.patch("urllib.request.urlopen", FakeCollection()):
        count, error = anki_sync.sync_backlog("ja", URL, ["TheBank"], [])
    assert count == 1 and "kept" in error and _backlog_file() == saved
    assert _read_bytes(migaku_file) == before
    assert anki_sync.sync_backlog("ja", URL, [], [])[1], "no decks, no read"


def test_a_deck_taken_out_leaves_no_waiting_count_but_the_same_decks_answered_empty_keep_it(ja_resources_dir):
    """A deck of 260 new cards picked by mistake, then taken out: the decks left hold no new card, so Anki's empty
    answer is the truth and the backlog is 0 — the bar said *260 waiting* until Connect's next cards. The guard that
    keeps the last backlog on an empty answer is for the same decks only (an Anki that answers empty by mistake)."""
    with open(os.path.join(ja_resources_dir, "KnownWord.json"), encoding="utf-8") as f:
        words = [w["dictForm"] for w in json.load(f)["words"] if w.get("dictForm")]
    words = list(dict.fromkeys(words))[:260]
    assert len(words) == 260, "260 real words for the mistaken deck's new cards"
    fake = FakeCollection()
    for word in words:
        fake.add(word, deck="Japanese::Jalup Sentences", fields=_mined_fields(word), new=True)
    fake.add("冒険", deck="Japanese::Mining Deck", new=False)          # the decks kept: studied cards only
    fake.add("評論家", deck="Japanese::Anki Miner", new=False)
    kept = ["Japanese::Mining Deck", "Japanese::Anki Miner"]
    with mock.patch("urllib.request.urlopen", fake):
        waiting, error = anki_sync.sync_backlog("ja", URL, kept + ["Japanese::Jalup Sentences"], [])
        assert error is None and waiting > 250, "the mistaken deck's new cards wait (a card with no word reads none)"
        assert anki_sync.count_backlog("ja") == waiting
        count, error = anki_sync.sync_backlog("ja", URL, kept, [])
    assert (count, error) == (0, None), "the new decks hold no new card: 0 waiting"
    saved = _backlog_file()
    assert saved["notes"] == {} and saved["decks"] == sorted(kept), "the file says so (the bar reads it)"
    assert anki_sync.count_backlog("ja") == 0

    # The same decks, answered empty where there was a backlog: kept, as before
    with mock.patch("urllib.request.urlopen", fake):
        anki_sync.sync_backlog("ja", URL, kept + ["Japanese::Jalup Sentences"], [])
    saved = _backlog_file()
    with mock.patch("urllib.request.urlopen", FakeCollection()):
        count, error = anki_sync.sync_backlog("ja", URL, kept + ["Japanese::Jalup Sentences"], [])
    assert count == waiting and "kept" in error and _backlog_file() == saved

    # Every deck taken out: no read of Anki, and the saved backlog says no card waits (0, not the last 260)
    with mock.patch("urllib.request.urlopen", FakeCollection(offline=True)):
        assert anki_sync.clear_backlog("ja") is True
    assert anki_sync.count_backlog("ja") == 0 and _backlog_file()["decks"] == []
    before = _read_bytes(_backlog_path())
    assert anki_sync.clear_backlog("ja") is False and _read_bytes(_backlog_path()) == before, "none held: untouched"
    assert anki_sync.clear_backlog("zh") is False, "never synced: nothing written"
    assert not os.path.exists(_backlog_path("zh"))


def _backlog_path(language="ja"):
    return os.path.join(get_user_files_path(language), "anki_backlog.json")


def _as_if_written_an_hour_ago(path):
    """Move the file's mtime back an hour — whether a read rewrote it then never hangs on the
    clock's tick. Returns the new mtime."""
    st = os.stat(path)
    os.utime(path, (st.st_atime, st.st_mtime - 3600))
    return os.stat(path).st_mtime


def test_an_unchanged_backlog_is_not_rewritten():
    """Every read rewrote anki_backlog.json with a fresh `synced_at` — which nothing reads. The file's
    (mtime, size) is in the report's render signature, so after an automatic Generate (which reads the
    backlog twice) the next press re-rendered the report, for seconds, instead of opening it at once.
    A read that finds the same cards leaves the file as it is, and answers exactly as before."""
    fake = FakeCollection()
    fake.add("評論家", fields=_mined_fields("評論家"), new=True)
    fake.add("スルリ", fields=_mined_fields("スルリ", ""), new=True)
    with mock.patch("urllib.request.urlopen", fake):
        first = anki_sync.sync_backlog("ja", URL, ["TheBank"], [])
        before = (_as_if_written_an_hour_ago(_backlog_path()), _read_bytes(_backlog_path()))
        second = anki_sync.sync_backlog("ja", URL, ["TheBank"], [])

    assert first == second == (2, None)
    assert (os.stat(_backlog_path()).st_mtime, _read_bytes(_backlog_path())) == before, \
        "same mtime, same bytes (so the same size)"
    assert anki_sync.backlog_keys("ja") == {"評論家", "スルリ", "するり"}


def test_a_new_card_rewrites_the_backlog():
    """What the report labels does change when a card is mined or learned, and those reads write —
    only those: the read after a change leaves the file alone again."""
    fake = FakeCollection()
    critic = fake.add("評論家", fields=_mined_fields("評論家"), new=True)
    with mock.patch("urllib.request.urlopen", fake):
        anki_sync.sync_backlog("ja", URL, ["TheBank"], [])
        mtime = _as_if_written_an_hour_ago(_backlog_path())
        weep = fake.add("泣き虫", fields=_mined_fields("泣き虫"), new=True)      # a card mined
        assert anki_sync.sync_backlog("ja", URL, ["TheBank"], []) == (2, None)
        assert os.stat(_backlog_path()).st_mtime != mtime
        assert set(_backlog_file()["notes"]) == {str(critic), str(weep)}

        mtime = _as_if_written_an_hour_ago(_backlog_path())
        assert anki_sync.sync_backlog("ja", URL, ["TheBank"], []) == (2, None)  # nothing new
        assert os.stat(_backlog_path()).st_mtime == mtime

        fake.note(critic)["new"] = False                                      # 評論家 learned
        assert anki_sync.sync_backlog("ja", URL, ["TheBank"], []) == (1, None)
        assert os.stat(_backlog_path()).st_mtime != mtime
        assert set(_backlog_file()["notes"]) == {str(weep)}
    assert anki_sync.backlog_keys("ja") == {"泣き虫"}


def test_the_backlog_option_is_on_by_default_and_never_forces_a_reanalysis():
    """D5: nothing for a user without Anki — the option does nothing without decks — and, like every
    Anki sync setting, it is not part of what a run computes."""
    from app import analyzer, settings_manager
    from app.path_utils import get_user_file

    assert settings_manager.DEFAULT_SETTINGS["anki_backlog_on_generate"] is True
    args = SimpleNamespace(language="ja", min_freq=2, target_coverage=90, only_i_plus_one=False,
                           ensure_audio_example=False, include_single_chars=False,
                           exclude_freq_one=False, reinforce=False, context_min=10, context_max=50,
                           max_contexts=3)
    settings_path = get_user_file("settings.json")
    _write_json(settings_path, {"target_language": "ja"})
    base = analyzer.compute_run_signature("ja", [], args)
    _write_json(settings_path, {"target_language": "ja", "anki_backlog_on_generate": False})
    assert base is not None and analyzer.compute_run_signature("ja", [], args) == base
