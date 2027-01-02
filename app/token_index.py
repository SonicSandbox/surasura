"""Persistent, incremental per-file token store (SQLite).

Why this exists
---------------
Tokenizing the whole library is by far the most expensive part of a run. The word-selection
preview (density bands / coverage %) needs the library's frequency distribution *instantly*, and
Generate wants to reuse unchanged files' tokens. So we keep a persistent per-file token store and
reconcile only the DELTA — added / changed / removed files — against filesystem truth.

Why SQLite (not JSON)
---------------------
- **O(delta) updates.** A JSON index must load + rewrite the WHOLE file on every change (to
  subtract a file's counts). SQLite updates only the changed rows, so a one-file change never
  rewrites hundreds of MB.
- **Concurrency for free.** WAL + `BEGIN IMMEDIATE` gives atomic commits, lock-free concurrent
  readers, and writer serialization (via `busy_timeout`) — replacing a hand-rolled lockfile +
  atomic-rename. It's embedded/local (no server, no network) and rolls back cleanly if a process
  is killed mid-write.

Design invariants (do not break)
--------------------------------
1. **Store RAW counts** — every target token, BEFORE the known/ignore filter. Known/ignore changes
   re-filter cheaply at READ time (`unknown_frequencies`), never re-tokenizing.
2. **Trust the filesystem, not UI events.** Reconcile compares (mtime, size)/existence, so a file
   edited/added/removed outside the content importer is still caught.
3. **Maintain the `aggregate` incrementally** — never re-sum the whole library on read.
4. **Disposable/regenerable** — a schema-version mismatch or corruption simply rebuilds.

Counted and kept (L2.2 05 §5.10, E2.2)
---------------------------------------
Each file is **counted** (`files.counted` 1: the analysed tiers, and a missing item until the user decides) or
**kept** (0: Finished, New arrivals, removed items whose sentences weren't forgotten). `reconcile(files, ...,
kept=)` takes both lists; a kept file is tokenized and cached like any other (`file_tokens` serves both), but every
sum reads counted files only — the aggregate and `bound` (a file moving between the lists moves its counts in or out,
never re-tokenized: invariant 3 holds), `total_tokens`, `has_tokens`, `file_count`, the name tables and their
adjustment, the phrase table and its matches. A file in neither list leaves. A store made before the flag gets the
column by an `ALTER TABLE`, every row counted (it was counted before): nothing is rebuilt.

A third class, **set aside** (W-1, K-W2: `files.aside` 1, `counted` 0 — reference: Finished (W-1b) and a watched
episode while the library's *Keep studying watched episodes* is off; `reconcile(..., aside=)`): tokenized and cached as
a counted file is, its text kept as a kept file's, never summed — every count above leaves it exactly as it leaves a
kept file — but still the name tables' evidence (their sums, the names Ignore names reads, the arrivals gate's records:
`_EVIDENCE`), so a stone never changes what a word is and a finished show keeps its names whole in the episodes ahead.
A file moves between the three classes with no tokenizing. Its own column, added in place like `counted` (no
SCHEMA_VERSION): a build before it reads an aside row as kept — never summed — so neither build's sums go wrong in the
other.

A kept or set-aside file's text lives in `kept_text_<lang>_<key>.db` beside the library store (`_KeptText`), never in
this cache: invariant 4 stays true for this file — a wipe or a reset deletes only it, and the next reconcile reads a
kept file that is gone from the disk back in from its kept text. Kept rows and kept text go only when the user forgets
a file (`reconcile`'s `forgotten`), never because a list left them out. A file that moves keeps its row (`reconcile`'s
re-key: one leaving row and one new path with the same name, size and modified time).
"""

import os
import functools
import json
import hashlib
import re
import zlib
import sqlite3
import sys
import time
from array import array
from collections import Counter
from itertools import chain
from operator import itemgetter

from app import lock_times

# Bump when the on-disk SHAPE changes — or when the tokenizer would now produce DIFFERENT sentences
# for the same file, since the cached blobs would otherwise keep serving the old split. A mismatched
# DB is dropped + rebuilt.
# v2 added the per-file token SEQUENCE blob (so Generate reuses unchanged files' tokens).
# v3 fixed subtitle sentence splitting (halfwidth ｡, terminators glued to adjacent symbols, and
#    continuation arrows joining cues), so every cached tokenization predates the fix.
# v4 widened the token tuple to (lemma, reading, surface, orth). A v3 blob unpacks three values
#    into a four-value loop and raises, so the old cache cannot be read — it has to be rebuilt.
# v5 Japanese readings are the lemma's (UniDic lForm), no longer the conjugated surface's, so every
#    cached blob — and the aggregate built from them — carries the old, per-conjugation readings.
# v6 prefixes and suffixes are joined to their word, so every cached blob holds the old pieces
#    (幹線 for 新幹線, 可能 + 性 for 可能性 — analyzer.join_affixes).
# v7 the join table's お / ご words are decided once per word (おやすみ joins as お休み does; お話し
#    splits as お話 does) and 複雑さ / 三大祭り stay in pieces — still 2.3, so users rebuild once; a v6 blob
#    holds the first table's words (Patterns_Quality_Spec §15.9).
# v8 the parsing fixes (2026-09-27) change what a file's text becomes — its encoding, its
#    markup and conventions, where sentences end, the tagger reading NFKC, numbers and symbols no words — so every
#    cached blob holds the old sentences and tokens.
# v9 names stay whole (app/names.py): a v8 blob holds a name the tagger cut in pieces, and the store now records each
#    file's name candidates in a column a v8 store lacks — still 2.4, so users rebuild once with v8.
# v10 the text a file becomes reads differently again: a word stretched with a wave dash or a long mark is read as the
#    word (すご～い), 𠮟 as 叱, and sentences end by the quotation and caption rules — a v9 blob holds the old tokens
#    and sentences; still 2.4, so users rebuild once.
# v11 words made of words are one word (上層部, 二十歳, 走り出す), a sound word + と is one (ドキッと), お守り and お帰り
#    are words of their own and laughter stays in pieces: a v10 blob holds compounds in pieces, ドキッ + と, a laugh
#    joined as a name and those お / ご words split — still 2.4, so users rebuild once with v8, v9 and v10.
# v12 each file's record also holds the words that are people's names there (app/names.py, for Settings' "Ignore
#    names"): a v11 store's records hold none, so the switch would hide no name from a file read before — still 2.4,
#    so users rebuild once with v8–v11.
# v13 each file also records its runs of one-kanji pieces, how often each kanji stands alone, and whether a
#    transcript's captions are auto-generated — a story's own kanji terms are one word; a katakana word the lists hold
#    that no dictionary join makes is one word, and a katakana name no longer takes the head of a word written on in
#    hiragana — still 2.4, so users rebuild once with v8–v12.
# v14 a word general text writes as words though the tagger reads it otherwise alone is one word (出来損ない: 出来 +
#    損ない in a sentence), and a verb's stem may stand in a noun the dictionaries mark (待ち + 時間, 立ち + 位置): a v13
#    blob holds those words in pieces — still 2.4, so users rebuild once with v8–v13.
# v15 two fillers cut out of one interjection are that word (まあ, not ま + あ), a sound said three times or more that
#    the dictionary doesn't know is the sound word said twice (ハァハァハァ is はあはあ), a dash drawn out inside a word is
#    a stretch (ザ─────ック), a dash is never a word, and the next line's opening bracket glued to a full stop opens
#    the next sentence: a v14 blob holds the pieces and the old sentences — still 2.4, so users rebuild once with v8–v14.
# v16 each file also records how often each one-kanji word stands there as a piece of something else (年 in 三年, 斬 in
#    斬魄刀 — analyzer.bound_uses), kept summed in the `bound` table: the Rarity slider counts a one-kanji list word by
#    the uses Generate counts, where it stands on its own — still 2.4, so users rebuild once with v8–v15.
# v17 Chinese is cut by analyzer.chinese_cut — jieba's dictionary only, CC-CEDICT's words, numbers no words, doubled
#    forms at their word, Traditional through Simplified — with the new sentence ends: a v16 blob holds Chinese cut by
#    jieba's guesses and phrases, numbers as words and …… / ；ending sentences — still 2.4, so users rebuild once
#    with v8–v16.
# v18 a verb + its negative or causative and a word + particles the dictionary lists are one word (くだらない, 知らせる,
#    いつも, ちなみに), a pronoun + a suffix the lists carry is one (何様, お前さん), and a katakana word stretched
#    inside is read without the stretch where that is a word (バイバ～イ): a v17 blob holds them in pieces — still 2.4,
#    so users rebuild once with v8–v17.
# v19 a one-kanji word right after a number's counter written in kanji is a piece of the count (the 目 of ２時間目,
#    analyzer._bound_at): a v18 store counted it as a use in each file's `bound` record — still 2.4, so users rebuild
#    once with v8–v18.
# v20 an .ass file is read through the caption cleaner (app/caption_clean.py, ENGINE_REVISION 31): a v19 blob holds a
#    TV caption's small-type reading rows as words — the release after 2.5, so users rebuild once (P1.3-1 a).
# v21 Kansai forms are read as Kansai (analyzer § Kansai, ENGINE_REVISION 38): the negative after a verb (やってへん,
#    来えへん, 見いひん) is the verb + its ending, Kansai's ちゃう is 違う, and JMdict's Kansai words the tagger can't read
#    are one word (あかん, おかん): a v20 blob holds 辺, 干る, 彼 and fillers there — 3.0, so users rebuild once.
# v22 a pronoun is a compound's part and a verb's stem carries a suffix that makes a noun (私生活, 言い方 — ENGINE_REVISION
#    39): a v21 blob holds them in pieces — 3.0, so users rebuild once with v20–v21.
# v23 a subtitle line shown again (the same text, its times touching the copy before: analyzer.shown_again,
#    ENGINE_REVISION 40) is read once: a v22 blob holds its words two or three times — 3.0, so users rebuild once with
#    v20–v22.
# v24 an unknown word of two kanji or more is one word with the one-kanji pieces the tagger cut beside it (犍陀 + 多 =
#    犍陀多, ENGINE_REVISION 42): a v23 blob holds the pieces — users rebuild once.
# v25 a sound standing on its own (a filler, ほっ, えへへ: analyzer § Sounds are no words, ENGINE_REVISION 43) is no
#    word: a v24 blob counts it — users rebuild once.
# v26 a transcript's groups in parentheses go (a Netflix transcript's speaker labels and sound notes: analyzer
#    _TRANSCRIPT_GROUP_RE, ENGINE_REVISION 44): a v25 blob counts them — users rebuild once.
# v27 a file's own name clues make its names one word (names § A show's own name clues, ENGINE_REVISION 45; name_data
#    SHOW_NAMES): a v26 blob holds them in pieces or as common words — users rebuild once.
# v28 each file also keeps each sentence's line and its song marks (`lines`: app/song_lines.file_lines, ENGINE_REVISION
#    46), which a run reads to leave a show's opening and ending songs out of the counts: a v27 row has none — users
#    rebuild once.
# v29 each file also keeps each line's counts for the sentence table (`file_words` in `words`: E-INDEX, read by a
#    Generate at plan_rules.SENTENCE_TABLE >= 1; ENGINE_REVISION 50, the flip to 2): a v28 row has none, and the
#    walk would count every line itself (the same table, a slower Generate) — users rebuild once.
# v30 each file's tokens are kept once, as int32 ids into the store's vocabulary (`types`, `ids`), and its sentences'
#    texts apart (`texts`): the `tokens` JSON column goes, the small columns come first and reconcile reads them from
#    their own index (`files_head`) — DSA-WALK, G1 / G2 (a Generate looks a token up by its id, never decodes its JSON).
#    A v29 store can't be read as this one (`open_reader` gives None): users rebuild once.
# v31 an .ass caption's one-character lines join with no space, and a one-kanji word after a lone letter is a piece
#    (its `bound` counts: analyzer._after_label, ENGINE_REVISION 51): a v30 row holds 願 for お願い, 棟 for A棟's
#    counter — users rebuild once.
# v32 a verb's stem + つかれ in kana is 疲れる (analyzer._tsukare), and 棟 right after a kanji or a katakana word is a
#    piece (its `bound` counts: analyzer._after_a_word; ENGINE_REVISION 52): a v31 row holds 突く for 歩きつかれた, 棟
#    むね for 研究棟 — users rebuild once.
# v33 kana つかれ with no stem before it is 疲れる where nothing before it can be what a つく verb takes
#    (analyzer._tsukare, ENGINE_REVISION 53): a v32 row holds 突く for もうつかれた — users rebuild once.
# v34 the reference data's compound parts mark a part the compound's reading doesn't say (ENGINE_REVISION 57): the
#    store's known terms hold a known 毒棘's piece 棘 (とげ) — users rebuild once.
# v35 a potential that is a verb of its own (analyzer § A potential that is a verb of its own, ENGINE_REVISION 58): a
#    v34 row holds 近付く for 顔を近づける — users rebuild once.
# v36 a transcript's unpunctuated stretches cut into sentences, two speakers' dash-led lines in one cue apart
#    (analyzer.transcript_sentences, close_caption; ENGINE_REVISION 59): a v35 row holds such a video as one
#    sentence — users rebuild once.
# v37 Chinese names (ENGINE_REVISION 61): a run of single characters before 先生 / 小姐 … is one name, and each
#    Chinese file records its name candidates (app/names.py § Chinese): a v36 row holds 阿 / 兹 / 克 for 阿兹克先生
#    and no names column — users rebuild once. (36: SENTENCES-1.)
# v38 the Chinese cut (ZH-CUT-1, ENGINE_REVISION 62): a v37 row holds 本书 for 三本书, 喝咖啡 and 十分高兴 whole —
#    users rebuild once.
# v39 each Chinese file's record keeps the lines its runs were said in ("l"; ZH-CUT-2, ENGINE_REVISION 63): a v38 row
#    has none, so a line said in many files would still teach the show's table a word; and the cut's next round
#    (a v38 row holds 本书 for 十几本书, 十分想念 and 看不到 whole) — users rebuild once.
# v40 Japanese: 〜たげ after a verb is the suffix たげ, and a sound adverb of one mora said twice standing alone is a
#    sound (KOTOBA-B, ENGINE_REVISION 64): a v39 row counts たげる and ぐぐ there — users rebuild once.
# v42 each file's line words (`words`) are the row's last column, after `texts` and `ids`, and the walk reads them only
#    where it uses them (LINEWORDS-WASTE): before them, every read of a file's tokens walked past their overflow pages
#    (lib20k ~1.2 s of a Generate). Nothing is counted otherwise; an older row holds them in the old place — users rebuild
#    once.
# v43 a Japanese row break cuts the tagger's reading (analyzer § A row break; KOTOBA-ROWBREAK, ENGINE_REVISION 68):
#    a v42 row holds 焦 + るな for 焦るな␣階段 — users rebuild once.
# v44 a `transcribed` transcript is machine-made (`analyzer.AUTO_CAPTIONS`, ENGINE_REVISION 70; Michi-YT3): a v43 row
#    read its names as a person's — users rebuild once.
# v45 fansub ruby is no speech (caption_clean § Fansub ruby; KOTOBA-32, ENGINE_REVISION 71): a v44 row holds a
#    Furigana-style reading's kana as words (くう, どう for 空洞) and a row's pieces cut apart (魔法 + 陣) — users
#    rebuild once.
# v46 a word is read as the dictionary reads it where the dictionary speaks against the tagger's reading (analyzer
#    § The dictionary's reading, ENGINE_REVISION 76): a v45 row holds 鍛冶 as タンヤ — users rebuild once.
# v47 どうして, ようこそ, すみません, 二度と are one word each, 俺達 counts 俺, Chinese lines in a Japanese file are skipped
#    (ENGINE_REVISION 77): a v46 row holds どう + する + て, 俺 as a piece, and the Chinese lines — users rebuild once.
# v48 だから, 一つ, いつか, 久しぶり … are one word each, 留まる is とどまる (ENGINE_REVISION 78): a v47 row holds だ + から —
#    users rebuild once.
SCHEMA_VERSION = 48

# The form of each file's remembered share of the name tables' adjustments (meta names_adjust_files,
# Store._names_adjust): a change here, or to how a share is computed, makes every file's share computed again.
_NAMES_SHARES = 1

# The form of each counted file's share of the songs a Generate leaves out (the `songs` table, meta songs_counted,
# Store.keep_song_counts): a change here, or to how a share is counted, makes every share counted again. The engine's
# number doesn't (`_songs_state`): a change to the counting the share mirrors — the store's `bound` pieces, its
# language test — moves SCHEMA_VERSION, the phrases MATCHER_VERSION; one to the share's own walk moves this.
_SONG_SHARES = 1
# The files whose song lines a first count holds at once (`keep_song_counts`: one batch counted, then let go).
_SONG_BATCH = 500
# A phrase re-find of this many files or more reads only the sentences that can hold a phrase (`_PhraseGate`); fewer
# are read whole (the gate's numpy and its vocabulary read would cost them more than it saves).
_PHRASE_GATE_FILES = 500             # (the gate's start, ~0.3-0.5 s, is the old read of ~150 files)
_PHRASE_BATCH = 500                 # (the files it reads a query, their runs looked for at once)


# --------------------------------------------------------------------------- #
# Keys, paths, signatures
# --------------------------------------------------------------------------- #
def make_key(lemma, reading):
    """Stable string key for a (lemma, reading) pair — mirrors word_stats.json ('lemma|reading')."""
    return f"{lemma}|{reading}"


def split_key(key):
    """Inverse of make_key. Splits on the first '|' (lemmas never contain it)."""
    lemma, _sep, reading = key.partition("|")
    return lemma, reading


def _norm(path):
    """Normalize a path into a stable primary key (case-insensitive on Windows)."""
    return os.path.normcase(os.path.abspath(path))


def file_signature(path):
    """(mtime, size) — the cheap fingerprint we reconcile against. Raises OSError if missing."""
    st = os.stat(path)
    return st.st_mtime, st.st_size


def _signatures(paths):
    """{path: `file_signature(path)`, or None when it raises (gone)} for `paths` — read from one `os.scandir` listing
    of each folder (the library store's `_listed_stats`, R6: no handle opened per file; a 20k start's 20,000 os.stat
    0.46 s, the listings ~0.09 s — DSA-START), the same numbers as os.stat's; os.stat for a path the listing doesn't
    give (spelled otherwise, the rest of a big folder)."""
    from app.library_store import _listed_stats
    folders = {}
    for path in paths:
        folder, name = os.path.split(path)
        folders.setdefault(folder, {}).setdefault(name, []).append(path)
    out = {}
    for folder, names in folders.items():
        listed = _listed_stats(folder, names) if folder else {}
        for name, spelled in names.items():
            st = listed.get(name)
            for path in spelled:
                if st is not None:
                    out[path] = (st.st_mtime, st.st_size)
                    continue
                try:
                    out[path] = file_signature(path)
                except OSError:
                    out[path] = None
    return out


def _noted_moves(moved, leaving, existing, signatures, listed):
    """D7a: [(old key, new key)] of the library store's move notes the reconcile may re-key by — the old path leaving,
    the new one listed and present with no row, the old row the note's old file (its size; its time to the µs: the
    row keeps a float) and the new file the note's to the nanosecond; each key once, the latest note first."""
    out, taken = [], set()
    for old, old_size, old_ns, new, size, mtime_ns in reversed(list(moved or ())):
        old_key, new_key = _norm(old), _norm(new)
        if old_key not in leaving or new_key in existing or signatures.get(new_key) is None or \
                old_key in taken or new_key in taken:
            continue
        row = existing[old_key]
        if row["size"] != old_size or not isinstance(old_ns, int) or abs(row["mtime"] - old_ns / 1e9) > 1e-6:
            continue
        try:
            st = os.stat(listed[new_key])
        except OSError:
            continue
        if (st.st_size, st.st_mtime_ns) != (size, mtime_ns):
            continue
        out.append((old_key, new_key))
        taken |= {old_key, new_key}
    return out


def store_path_for(language):
    """Where the token store DB for a language lives.

    Local disk (WAL is unhappy on cloud-synced folders), survives app updates, and separate from
    the regenerable results/. `SURASURA_TEST_ROOT` overrides it so tests never touch real %APPDATA%.
    """
    root = os.environ.get("SURASURA_TEST_ROOT")
    if root:
        base = os.path.join(root, "index")
    else:
        from app.path_utils import get_persistent_user_data_path
        base = get_persistent_user_data_path()
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, f"token_store_{language}.db")


# --------------------------------------------------------------------------- #
# Per-file counts blob (compact; used to subtract a file's contribution on change/remove)
# --------------------------------------------------------------------------- #
# zlib's level for the blobs: 4 compresses a full re-read's 200 MB of tokens in about 2.3 s where the default (6) took
# 5.4 s, for a store about 12% bigger. Every level reads back the same data (zlib), so a store written at the old
# level is read as it is: the cached tokens don't change, and neither does SCHEMA_VERSION.
_BLOB_LEVEL = 4


def _encode_counts(counts):
    return zlib.compress(json.dumps(counts, ensure_ascii=False).encode("utf-8"), _BLOB_LEVEL)


def _decode_counts(blob):
    if not blob:
        return {}
    try:
        return json.loads(zlib.decompress(blob).decode("utf-8"))
    except Exception:
        return {}


def _encode_tokens(sentences):
    """Per-file tokenized sentences [(s_text, [[lemma,reading,surface],...]),...] -> compact blob.
    Reused by Generate so unchanged files never re-tokenize."""
    return zlib.compress(json.dumps(sentences, ensure_ascii=False).encode("utf-8"), _BLOB_LEVEL)


def _decode_tokens(blob):
    if not blob:
        return []
    try:
        return json.loads(zlib.decompress(blob).decode("utf-8"))
    except Exception:
        return []


# The id layout (v30, DSA-WALK): each file's tokens are kept once, as int32 ids into the store's one vocabulary (`types`:
# one row a distinct token, [lemma, reading, surface, orth] as the tokenizer gives it), and its sentences' texts apart.
#   ids   = zlib(int32 little-endian: n, starts[0..n] (each sentence's first token, starts[n] the count), type ids)
#   texts = zlib(int32 little-endian: n, ends[0..n-1] (each text's end, in UTF-8 bytes), the texts' UTF-8 joined)
# A Generate's walk reads a token's state by its id (an array lookup, never a token's JSON: G1); a reader asking a few
# lines' texts slices them out by their offsets (`some_texts`, never the whole file decoded: E-PICK).
_INT = "i"
assert array(_INT).itemsize == 4
_SWAP = sys.byteorder != "little"


def _int32s(values):
    """`values` as int32 little-endian bytes."""
    out = array(_INT, values)
    if _SWAP:
        out.byteswap()
    return out.tobytes()


def _from_int32s(raw):
    """int32 little-endian bytes -> an array of ints."""
    out = array(_INT)
    out.frombytes(raw)
    if _SWAP:
        out.byteswap()
    return out


def _encode_ids(sentences, intern):
    """A file's tokenized sentences [(text, [[lemma, reading, surface, orth], ...]), ...] -> its `ids` blob; `intern`:
    a token -> its type id."""
    starts, ids = [0], []
    for _text, tokens in sentences:
        ids.extend(map(intern, tokens))
        starts.append(len(ids))
    return zlib.compress(_int32s([len(sentences)] + starts + ids), _BLOB_LEVEL)


def _ids_bytes(blob):
    """(n, the raw ids blob's bytes) — the walk's own read (numpy over the bytes); None when it can't be read."""
    try:
        raw = zlib.decompress(blob)
        n = int.from_bytes(raw[:4], "little", signed=True)
        if n < 0 or len(raw) < 4 * (n + 2) or len(raw) % 4:
            return None
        return n, raw
    except Exception:
        return None


def _read_ids(blob):
    """An `ids` blob -> (starts, ids), lists of ints (sentence n's tokens are ids[starts[n]:starts[n + 1]]); None when
    it can't be read."""
    held = _ids_bytes(blob) if blob else None
    if held is None:
        return None
    n, raw = held
    values = _from_int32s(raw)
    starts = values[1:n + 2].tolist()
    ids = values[n + 2:].tolist()
    if starts[0] != 0 or starts[-1] != len(ids):
        return None
    return starts, ids


def _encode_texts(sentences):
    """A file's sentences -> its `texts` blob."""
    data = [text.encode("utf-8") for text, _tokens in sentences]
    ends, at = [], 0
    for piece in data:
        at += len(piece)
        ends.append(at)
    return zlib.compress(_int32s([len(data)] + ends) + b"".join(data), _BLOB_LEVEL)


def _read_texts(blob, numbers=None):
    """A `texts` blob -> every sentence's text, in order — or, given `numbers`, {number: text} of those alone (a number
    past the file's last sentence left out): only the asked pieces decoded. None when it can't be read."""
    try:
        raw = zlib.decompress(blob)
        n = int.from_bytes(raw[:4], "little", signed=True)
        base = 4 * (n + 1)
        ends = _from_int32s(raw[4:base])
        if len(ends) != n or (n and base + ends[-1] != len(raw)):
            return None
        if numbers is None:
            text = raw[base:]
            out, at = [], 0
            for end in ends:
                out.append(text[at:end].decode("utf-8"))
                at = end
            return out
        out = {}
        for number in numbers:
            if 0 <= number < n:
                out[number] = raw[base + (ends[number - 1] if number else 0):base + ends[number]].decode("utf-8")
        return out
    except Exception:
        return None


# --------------------------------------------------------------------------- #
# Schema
# --------------------------------------------------------------------------- #
# What the songs a Generate leaves out count in each counted file (RARITY-SONGS: `Store.keep_song_counts`), so the
# store's counts are the list's while *Count song lyrics* is off. A store made before it gets the table at its next
# open (`_add_counted`): nothing in it moves, and no version.
_SONGS_TABLE = """
CREATE TABLE IF NOT EXISTS songs (      -- one counted file's share of the songs left out, as of its stamp
    path TEXT PRIMARY KEY, mtime REAL, size INTEGER,
    tag TEXT,                  -- json [the sentence numbers left out, what the name tables made of the file]
    total INTEGER,             -- their tokens, as the aggregate counts them
    counts BLOB,               -- zlib(json [[lemma, reading, n], ...]) — their words
    bound BLOB,                -- zlib(json [[lemma, reading, n], ...]) — their one-kanji words' uses as pieces
    phrases BLOB               -- zlib(json [{phrase index: uses}, {"lemma|reading": uses given to a phrase}])
);
"""
# Each file's own length as read (HOURS-REAL: the level's "about every N hours", `Store.lengths`), stamped like `songs`
# and read only through a join on (path, mtime, size): a changed, moved or re-keyed file's old row simply stops
# matching (read as missing), so no other write path touches it. A store made before it gets the table at its next
# open (`_add_counted`) and its rows from the indexer's back-fill (`backfill_lengths`): nothing rebuilt, no version.
# WITHOUT ROWID: read by its key alone, one B-tree (the level read's join at 20k files 29 -> 24 ms).
_LENGTHS_TABLE = """
CREATE TABLE IF NOT EXISTS lengths (    -- one file's length, as of its stamp
    path TEXT PRIMARY KEY, mtime REAL, size INTEGER,
    seconds REAL,              -- a timed file's length (analyzer.last_moment); NULL: no times
    chars INTEGER,             -- its sentences' characters, whitespace out
    spoken INTEGER             -- 1: a subtitle or a transcript (no times: minutes_per_file, never reading speed);
                               -- 2 (_UNREAD): the back-fill couldn't read it (counted as missing; read again next run)
) WITHOUT ROWID;
"""
_GRAMMAR_TABLE = """
CREATE TABLE IF NOT EXISTS grammar (    -- YARDSTICK: one file's JLPT grammar points, as of its stamp (a cache)
    path TEXT PRIMARY KEY, mtime REAL, size INTEGER,
    state TEXT,                -- what found them: the matcher's table and the tokenizer (`_grammar_state`)
    hits BLOB                  -- zlib'd uint32s: the points, their offsets, their lines (`_grammar_blob`)
);                             -- (a rowid table: its rows are big — a WITHOUT ROWID one read them 7x slower by path)
"""
# Which words a file may hold (PICK-SLOW): a Bloom filter of its counted lemmas, so a look for the files holding some
# words (`Store.holding`) opens only the few it can't rule out. Derived from the file's `counts` alone and read only
# while its whole stamp is the file's row's — path, mtime, size, tokens (`total`) and `build`, the tokenizer identity
# that counted it (`_sieve_build`: a build from before this table re-reads files without writing here). No matching row
# (a store from before, until the indexer's back-fill), or no `bits`: the file's counts are looked at, so a missing row
# is only slower. Added at a store's next open like `lengths`: no version. The key holds the whole stamp, so
# `sieves_missing` reads two indexes and no row; the rows are read whole, in their own order (a rowid table).
_SIEVES_TABLE = """
CREATE TABLE IF NOT EXISTS sieves (
    path TEXT, mtime REAL, size INTEGER, total INTEGER, build INTEGER,     -- the file's row it was made from
    bits BLOB,                 -- SIEVE_BITS bits a lemma (`_sieve`); NULL: never ruled out
    PRIMARY KEY (path, mtime, size, total, build)
);
"""
# `lengths.spoken` of a row the back-fill couldn't read (a source offline, a file held): the level counts it as missing
# (today's number), `lengths_missing` doesn't (the index check never loops on it) and each indexer run reads it again.
_UNREAD = 2
# `grammar.hits`' shape (YARDSTICK): read at every Japanese Generate, a file's row is one zlib'd uint32 array, never JSON
# (a JSON read a file was ~0.5 s of lib2k's warm Generate). A change of shape is in the rows' state: they are found again.
_GRAMMAR_FORMAT = 2
GRAMMAR_SURE = 1 << 31      # a line's top bit: the point is sure there (`jlpt.sentence_points`)


def _grammar_blob(hits):
    """`jlpt.file_points`' {point index: ([lines], [sure lines])} as `grammar.hits` keeps it: zlib'd uint32s — k, the k
    points ascending, k + 1 offsets into the lines, then each point's lines (a sure line's top bit set)."""
    points, offsets, lines = sorted(hits), [0], []
    for index in points:
        all_lines, sure = hits[index]
        sure = set(sure)
        lines.extend(no | GRAMMAR_SURE if no in sure else no for no in all_lines)
        offsets.append(len(lines))
    return zlib.compress(array("I", [len(points), *points, *offsets, *lines]).tobytes())
# The rows the indexer's back-fill fills a pass (`backfill_lengths`): one write transaction each, the texts it decodes
# let go between them.
BACKFILL_BATCH = 500
# IF NOT EXISTS on every object, kept as a second guard. Two processes can both read a stale `user_version` (the
# background indexer and a Generate run race routinely) and both decide the schema is missing; what keeps them apart is
# the write lock: _ensure_schema builds inside BEGIN IMMEDIATE and looks at the version again inside it, so the second
# finds the first's build done and runs nothing.
_SCHEMA = """
CREATE TABLE IF NOT EXISTS files (     -- small columns first, the biggest last (v30: none read past a big one)
    path   TEXT PRIMARY KEY,   -- normcase abspath
    mtime  REAL, size INTEGER, -- reconcile signature (filesystem truth)
    total  INTEGER,            -- token count for this file
    counted INTEGER NOT NULL DEFAULT 1, -- 1 counted, 0 kept: tokenized, never summed (module docstring)
    aside INTEGER NOT NULL DEFAULT 0,   -- 1 with counted 0: set aside (W-1), never summed, the name tables' evidence
    counts BLOB,               -- zlib(json {"lemma|reading": n}) for O(delta) subtract
    bound  BLOB,               -- zlib(json {"lemma|reading": n}) — one-kanji words' uses as pieces (Japanese)
    names  BLOB,               -- zlib(json app.names.Record data) — the file's name candidates (both languages)
    lines BLOB,                -- zlib(json [key << 2 | marks, ...]) — each sentence's line (app/song_lines.py)
    texts BLOB,                -- the sentences' texts (`_encode_texts`)
    ids BLOB,                  -- the sentences' tokens as type ids (`_encode_ids`) — cached tokenization for Generate
    words BLOB                 -- zlib(sentence_table.file_words): each line's two numbers' inputs, counted
                               -- once while the sentence table is on (E-INDEX); NULL: the walk counts them. Last
                               -- (v42): a read of a file's tokens never walks past its overflow pages
);
-- What reconcile looks at for every file (G2): read from this index alone, never through a row's blobs.
CREATE INDEX IF NOT EXISTS files_head ON files(path, mtime, size, total, counted, aside);
CREATE TABLE IF NOT EXISTS types (      -- the vocabulary: each distinct token once (`ids` holds their numbers)
    id INTEGER PRIMARY KEY, lemma TEXT, reading TEXT, surface TEXT, orth TEXT,
    UNIQUE (lemma, reading, surface, orth)
);
CREATE TABLE IF NOT EXISTS aggregate (  -- maintained rollup; the preview reads this
    lemma TEXT, reading TEXT, count INTEGER,
    PRIMARY KEY (lemma, reading)
);
CREATE INDEX IF NOT EXISTS idx_aggregate_count ON aggregate(count DESC);
CREATE TABLE IF NOT EXISTS bound (      -- maintained rollup of the files' `bound`: the preview reads this too
    lemma TEXT, reading TEXT, count INTEGER,
    PRIMARY KEY (lemma, reading)
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
""" + _SONGS_TABLE + _LENGTHS_TABLE + _GRAMMAR_TABLE + _SIEVES_TABLE


def _statements(script):
    """A script's statements, one by one (a ';' inside a comment ends none: sqlite3.complete_statement decides)."""
    out, part = [], ""
    for piece in script.split(";"):
        part += piece + ";"
        if sqlite3.complete_statement(part):
            statement = part.strip().rstrip(";").strip()
            if statement:
                out.append(statement)
            part = ""
    return out


_HEAD_INDEX = "CREATE INDEX IF NOT EXISTS files_head ON files(path, mtime, size, total, counted, aside)"
_REBUILD = ([f"DROP TABLE IF EXISTS {t}" for t in ("files", "types", "aggregate", "bound", "meta", "songs",
                                                     "lengths", "grammar", "sieves")]
            + _statements(_SCHEMA))


def _schema_ready(conn):
    """The store is this schema, every table there. A table or column missing (a half-built DB) is "not ready"; any other
    error — busy, a disk error, damage — is raised, never read as "build it again" (the build drops every table)."""
    if conn.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
        return False
    try:
        conn.execute("SELECT names, bound, texts, ids FROM files LIMIT 1")
        conn.execute("SELECT 1 FROM types LIMIT 1")
        conn.execute("SELECT 1 FROM aggregate LIMIT 1")
        conn.execute("SELECT 1 FROM bound LIMIT 1")
        conn.execute("SELECT 1 FROM meta LIMIT 1")
    except sqlite3.OperationalError as e:
        if "no such" in str(e).lower():
            return False
        raise
    return True


def _figure_text(conn):
    """The known-words figure's row (`set_cached_known(figure=)`) of a store about to be built again, as stored — the
    one row a build keeps: it is a count of words, no schema's tokens. None: no row, or no such table."""
    try:
        row = conn.execute("SELECT value FROM meta WHERE key='known_figure'").fetchone()
    except sqlite3.OperationalError as e:
        if "no such" in str(e).lower():
            return None
        raise
    return row[0] if row else None


def _ensure_schema(conn):
    """The schema, built when it is missing or old — inside BEGIN IMMEDIATE, the version looked at again inside the lock:
    two first opens (Generate and the indexer) both read user_version 0, and the second's drops, landing between the
    first's statements, gave it "no such table" (read as damage: open_store deleted the store) or took tables it was
    already writing to. Now the second waits for the first's build (up to the busy timeout; past it, "database is
    locked", which open_store raises and never deletes on) and finds it done. Statement by statement, never
    executescript (it COMMITs the open transaction first); a build cut short leaves nothing (rolled back)."""
    if not _schema_ready(conn):
        conn.execute("BEGIN IMMEDIATE")
        try:
            if not _schema_ready(conn):
                figure = _figure_text(conn)
                for statement in _REBUILD:
                    conn.execute(statement)
                if figure is not None:      # (the known-words figure's last read: no lower count until the next one)
                    conn.execute("INSERT INTO meta(key, value) VALUES('known_figure', ?)", (figure,))
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
    _add_counted(conn)


# A file's class (module docstring): its (counted, aside) columns read as one value — `_STATE` in SQL — and written back
# by `_columns`. Sums read `counted = 1`; the name tables' evidence reads `_EVIDENCE`.
KEPT, COUNTED, ASIDE = 0, 1, 2
_STATE = "CASE WHEN counted = 1 THEN 1 WHEN aside = 1 THEN 2 ELSE 0 END"
_EVIDENCE = "(counted = 1 OR aside = 1)"
_ADDED = (("counted", "INTEGER NOT NULL DEFAULT 1"), ("aside", "INTEGER NOT NULL DEFAULT 0"),
          ("lines", "BLOB"),      # a row written before it has none: no song marks until the file is read again
          ("words", "BLOB"))      # likewise: no kept counts (the walk counts its lines: the same numbers) until then


def _columns(state):
    """(counted, aside) for a file's class."""
    return (1 if state == COUNTED else 0), (1 if state == ASIDE else 0)


def _add_counted(conn):
    """The counted / kept flag (E2.2) and the set-aside one (W-1) on a store made before them: added, every row counted
    and none aside — as it was read before — so the store is read exactly as it was, nothing rebuilt and no version
    moved. Two first opens may race to add them; the loser finds them there (looked at again inside the write lock; a
    "duplicate column" is success; any other error is raised, and open_store deletes the store only when it says the
    file is damaged: `_damaged`)."""
    def missing():
        have = [r[1] for r in conn.execute("PRAGMA table_info(files)")]
        return [(name, kind) for name, kind in _ADDED if name not in have]

    def no_head():                  # (reconcile's covering index, G2: gone with a files table made again by hand)
        return conn.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='files_head'").fetchone() is None

    def no_songs():                 # (the songs' shares, RARITY-SONGS: a store made before them)
        return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='songs'").fetchone() is None

    def no_lengths():               # (the files' lengths, HOURS-REAL: a store made before them)
        return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='lengths'").fetchone() is None
    def no_grammar():               # (the files' JLPT grammar, YARDSTICK: a store made before it)
        return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='grammar'").fetchone() is None

    def no_sieves():                # (which words a file may hold, PICK-SLOW: a store made before them)
        return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sieves'").fetchone() is None
    if not missing() and not no_head() and not no_songs() and not no_lengths() and not no_grammar() \
            and not no_sieves():
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        for name, kind in missing():
            conn.execute(f"ALTER TABLE files ADD COLUMN {name} {kind}")
        if no_head():
            conn.execute(_HEAD_INDEX)
        if no_songs():
            conn.execute(_SONGS_TABLE.strip())
        if no_lengths():
            conn.execute(_LENGTHS_TABLE.strip())
        if no_grammar():
            conn.execute(_GRAMMAR_TABLE.strip())
        if no_sieves():
            conn.execute(_SIEVES_TABLE.strip())
        conn.commit()
    except sqlite3.OperationalError as e:
        conn.rollback()
        if "duplicate column" not in str(e).lower():
            raise


def _delete_db(path):
    for suffix in ("", "-wal", "-shm"):
        try:
            os.remove(path + suffix)
        except OSError:
            pass


def open_store(language, path=None):
    """Open (or create/rebuild) the SQLite token store for a language. WAL, busy-timeout, schema
    ensured, corruption self-heals by rebuilding; any other database error (busy, a full disk, an I/O error) is
    raised, the store kept (`_damaged`)."""
    db_path = path or store_path_for(language)
    os.makedirs(os.path.dirname(db_path), exist_ok=True)

    def _connect():
        c = sqlite3.connect(db_path, timeout=5.0, **lock_times.CONNECT)
        try:
            # Before the switch to WAL: a new file's switch is a rollback-mode commit, and at the default FULL each
            # attempt fsyncs a journal — under a disk storm one attempt's wait could use the loop's whole 5 s.
            c.execute("PRAGMA synchronous=NORMAL")
            # A new file's switch to WAL answers "database is locked" at once — no busy timeout — while another
            # connection makes the same file (two first opens: Generate and the indexer on a first run). Asked
            # again until the busy timeout, as any other wait for the file.
            deadline = time.monotonic() + 5.0
            while True:
                try:
                    c.execute("PRAGMA journal_mode=WAL")
                    break
                except sqlite3.OperationalError as e:
                    if not _locked(e) or time.monotonic() > deadline:
                        raise
                    time.sleep(0.02)
            c.execute("PRAGMA busy_timeout=5000")
            _ensure_schema(c)
        except Exception:
            c.close()   # never leak a handle to a corrupt file (Windows can't delete an open file)
            raise
        return c

    try:
        return Store(_connect(), language, db_path)
    except sqlite3.DatabaseError as e:
        if not _damaged(e):
            raise                       # busy, a full disk, an I/O error: the file may be whole — never delete it
        # Corrupt DB -> delete + rebuild (it's a regenerable cache). The kept text beside it is another file: untouched.
        _delete_db(db_path)
        return Store(_connect(), language, db_path)


def open_reader(language, path=None):
    """The token store opened to read only (the warm arrivals worker, E2.2 D10: "writes nothing") — no schema ensured,
    no rebuild of a damaged file, SQLite refusing any write (`query_only`) — or None when there is none or it can't be
    read. Opened `mode=rw` (never made), not `mode=ro`: a read-only connection to a WAL file makes its -wal / -shm
    files and can't remove them when it closes, so they'd stay behind; this one, the last to close, tidies them as
    every other connection does."""
    db_path = path or store_path_for(language)
    if not os.path.exists(db_path):
        return None
    try:
        from pathlib import Path
        c = sqlite3.connect(Path(os.path.abspath(db_path)).as_uri() + "?mode=rw", uri=True, timeout=5.0)
    except sqlite3.Error:
        return None
    try:
        c.execute("PRAGMA busy_timeout=5000")
        c.execute("PRAGMA query_only=ON")
        if c.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            c.close()                   # another schema's store (v29's tokens are JSON): not read until it is built
            return None
        c.execute("SELECT 1 FROM meta LIMIT 1")
        have = {r[1] for r in c.execute("PRAGMA table_info(files)")}
    except sqlite3.Error:
        c.close()
        return None
    store = Store(c, language, db_path)
    if "aside" not in have:         # a store no writer has opened since the set-aside mark: read as it was (no column
        store._evidence = "counted = 1" if "counted" in have else "1"   # added here: a reader never writes)
    return store


def whole_read_needed(language, signature, path=None):
    """FIRST-START (3.0.29): must every file of `language` be read again — the store there, but built by another schema
    (`PRAGMA user_version`; the first writable open drops it whole) or under another tokenizer identity than
    `signature` (`build_signature`; none yet: a store the drop emptied, or a re-read a quit cut short — `reconcile` is one
    transaction)? One PRAGMA and one meta row, read only: the store is never made, dropped nor written. False with no
    store (a first install: setup's own load screen) or one that can't be read (the store's own heal)."""
    db_path = path or store_path_for(language)
    if not os.path.exists(db_path):
        return False
    try:
        from pathlib import Path
        c = sqlite3.connect(Path(os.path.abspath(db_path)).as_uri() + "?mode=rw", uri=True, timeout=5.0)
    except sqlite3.Error:
        return False
    try:
        c.execute("PRAGMA query_only=ON")
        if c.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            return True
        row = c.execute("SELECT value FROM meta WHERE key='build_sig'").fetchone()
        return row is None or row[0] != signature
    except sqlite3.Error:
        return False
    finally:
        c.close()


# SQLite's primary result codes (Python 3.11's sqlite3.SQLITE_*), read from an error's `sqlite_errorcode`.
_BUSY_CODES = (5, 6, 15)        # SQLITE_BUSY, SQLITE_LOCKED, SQLITE_PROTOCOL
_DAMAGE_CODES = (11, 26)        # SQLITE_CORRUPT, SQLITE_NOTADB


def _code(error):
    """The error's primary SQLite result code, or None (an error raised by hand, an older Python): read by its text."""
    code = getattr(error, "sqlite_errorcode", None)
    return None if code is None else code & 0xFF


def _locked(error):
    """SQLite's "database is locked" / "busy" / "locking protocol": another connection holds the file, or the WAL
    index was changing as this one looked (SQLITE_PROTOCOL, after SQLite's own retries) — an OperationalError, which is
    a DatabaseError too, and never a sign of a damaged file. Waited on and asked again where an open waits; else raised."""
    code = _code(error)
    if code is not None:
        return code in _BUSY_CODES
    text = str(error).lower()
    return isinstance(error, sqlite3.OperationalError) and (
        "locked" in text or "busy" in text or "locking protocol" in text)


def _damaged(error):
    """The file itself is damaged — SQLite says it is corrupt or not a database (a file cut short or scribbled on lands
    here too) — the one error open_store answers by deleting the store (a cache: built again). Anything else says
    nothing of the file and is raised, the store kept: busy or a locking protocol (another connection), a full disk (a
    rebuild would only fill it again), a disk I/O error (the disk's: a rebuild meets the same disk), no permission,
    can't open. Never deleted for it: the next open tries again, and Generate runs on without the cache meanwhile. By
    its text only when raised without a code: SQLite's own words for damage, never any "malformed" (JSON's is not)."""
    code = _code(error)
    if code is not None:
        return code in _DAMAGE_CODES
    text = str(error).lower()
    return any(words in text for words in ("database disk image is malformed", "malformed database schema",
                                           "not a database"))


# --------------------------------------------------------------------------- #
# Kept text (L2.2 05 §5.10, E2.2): the sentences of the files the store keeps and may not read again from the disk
# --------------------------------------------------------------------------- #
_KEPT_SCHEMA = """
CREATE TABLE IF NOT EXISTS kept (
    rel   TEXT PRIMARY KEY,   -- the file's path relative to the data folder ('/'), as the store keys it (normcase)
    text  TEXT,               -- what extract_text made of it (facts "rebuilt": its cached sentences, one a line)
    facts TEXT,               -- JSON: what the file said of itself as it was read (extract_text's "captions")
    mtime REAL, size INTEGER  -- the file's (mtime, size) when its text was read
);
"""


def kept_text_path(language, data_dir):
    """`kept_text_<lang>_<key>.db`: beside the library store's own file and keyed as it is (the language and the data
    folder: `library_store.library_db_path`) — the local data folder, never %APPDATA% beside this cache; under the test
    root as the library store's. Only the path: its folder is made when the file is (`_KeptText._connect`), so a
    reconcile with nothing kept, or a look at where it sits, makes nothing in the data folder."""
    from app import library_store
    db = library_store.library_db_path(language, data_dir)
    return os.path.join(os.path.dirname(db), "kept_text_" + os.path.basename(db)[len("library_"):])


class _KeptText:
    """`kept_text_<lang>_<key>.db` (`kept_text_path`): the text of each kept or set-aside file, and of each counted file
    gone from the disk, so a wipe of the token store (a cache: it deletes itself when damaged, a new schema or tokenizer
    identity empties it) can read them back in. Its own file, `synchronous=FULL`, never touched by the store's wipe or
    reset; a file's text goes only when the user forgets it (`reconcile`'s `forgotten`). Opened only when something is
    kept, read or dropped — a reconcile with nothing kept never makes it. A file that isn't a database any more is set
    aside once (renamed, with a printed line) and a new one started, never fatal; any other error (locked, the disk
    full) is raised, so the reconcile rolls back and deletes nothing."""

    def __init__(self, path, data_dir=None):
        self.path = path
        self.root = _norm(data_dir) if data_dir else None
        self.conn = None

    def _rel(self, key):
        """The store's key (a normcase absolute path) as the kept text keys it: relative to the data folder."""
        if self.root and key.startswith(self.root + os.sep):
            return key[len(self.root) + 1:].replace(os.sep, "/")
        return key

    def _key(self, rel):
        return _norm(os.path.join(self.root, rel)) if self.root and not os.path.isabs(rel) else rel

    def _connect(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)     # (made with the file, never before it)
        c = sqlite3.connect(self.path, timeout=5.0)
        try:
            c.execute("PRAGMA busy_timeout=5000")
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=FULL")
            c.executescript(_KEPT_SCHEMA)
            c.execute("SELECT rel, text, facts, mtime, size FROM kept LIMIT 1")
        except Exception:
            c.close()
            raise
        return c

    def _set_aside(self, error):
        """Rename the damaged file aside (a new name each time: an earlier copy is never overwritten). False when it
        can't be moved (held open elsewhere): it is left as it is and nothing is started anew."""
        stamp = time.strftime('%Y%m%d-%H%M%S')
        aside, n = f"{self.path}.damaged-{stamp}", 1
        while any(os.path.exists(aside + suffix) for suffix in ("", "-wal", "-shm")):
            n += 1
            aside = f"{self.path}.damaged-{stamp}-{n}"
        try:
            os.replace(self.path, aside)
        except OSError as e:
            print(f"Some kept sentences couldn't be read ({error}), and {os.path.basename(self.path)} couldn't be set "
                  f"aside ({e}): it is left as it is.")
            return False
        for suffix in ("-wal", "-shm"):
            try:
                os.replace(self.path + suffix, aside + suffix)
            except OSError:
                pass
        print(f"Some kept sentences couldn't be read ({error}): {os.path.basename(self.path)} was set aside as "
              f"{os.path.basename(aside)} and a new one started.")
        return True

    def _run(self, work, default, create=False):
        """`work(conn)` on the file — `default` when it doesn't exist and isn't to be made (`create`)."""
        for attempt in (0, 1):
            try:
                if self.conn is None:
                    if not create and not os.path.exists(self.path):
                        return default
                    self.conn = self._connect()
                return work(self.conn)
            except sqlite3.DatabaseError as e:
                if isinstance(e, sqlite3.OperationalError) or attempt:
                    raise                           # locked, the disk full, an I/O error: nothing is set aside
                self.close()
                if not self._set_aside(e):          # not a database (damaged): once
                    raise                           # it can't be moved: never written over, the caller's work undone
                create = True
        return default

    def held(self, stamps=False):
        """{key: whether its text was rebuilt from cached sentences} — every file whose text is kept; `stamps`:
        {key: (rebuilt, mtime, size)}, the (mtime, size) of the file the text was kept for."""
        def work(conn):
            return {self._key(rel): ("rebuilt" in json.loads(facts or "{}"), mtime, size) if stamps else
                    "rebuilt" in json.loads(facts or "{}")
                    for rel, facts, mtime, size in conn.execute("SELECT rel, facts, mtime, size FROM kept")}
        return self._run(work, {})

    def has(self, keys):
        """The `keys` whose text is kept — read only (never made, never set aside: a cheap check's). Raises when the
        file can't be read."""
        if not os.path.exists(self.path):
            return set()
        import pathlib
        c = sqlite3.connect(pathlib.Path(self.path).as_uri() + "?mode=ro", uri=True, timeout=0.5)
        try:
            rels = {self._rel(key): key for key in keys}
            return {rels[rel] for (rel,) in c.execute("SELECT rel FROM kept") if rel in rels}
        finally:
            c.close()

    def get(self, key):
        """(text, facts, mtime, size) kept for the store's `key`, or None."""
        def work(conn):
            row = conn.execute("SELECT text, facts, mtime, size FROM kept WHERE rel=?", (self._rel(key),)).fetchone()
            return None if row is None else (row[0] or "", json.loads(row[1] or "{}"), row[2], row[3])
        return self._run(work, None)

    def put(self, rows):
        """Keep {key: (text, facts, mtime, size)}, in one transaction, committed before this returns."""
        if not rows:
            return

        def work(conn):
            with conn:
                conn.executemany("INSERT OR REPLACE INTO kept(rel, text, facts, mtime, size) VALUES(?,?,?,?,?)",
                                 [(self._rel(key), text, json.dumps(facts or {}, ensure_ascii=False), mtime, size)
                                  for key, (text, facts, mtime, size) in rows.items()])
        self._run(work, None, create=True)

    def drop(self, keys):
        keys = list(keys)
        if keys:
            def work(conn):
                with conn:
                    conn.executemany("DELETE FROM kept WHERE rel=?", [(self._rel(key),) for key in keys])
            self._run(work, None)

    def rekey(self, old, new):
        """A moved file's text follows it (9a)."""
        def work(conn):
            with conn:
                conn.execute("DELETE FROM kept WHERE rel=?", (self._rel(new),))
                conn.execute("UPDATE kept SET rel=? WHERE rel=?", (self._rel(new), self._rel(old)))
        self._run(work, None)

    def close(self):
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:
                pass
            self.conn = None


def _rebuilt_text(sentences, names=None):
    """(text, facts) of a file read from its cached sentences, one a line — all there is to keep of a file gone from the
    disk before its text was kept (the spaces the tagger drops are gone with it); `names`, its name record, says
    whether its captions were auto-generated ("a")."""
    facts = {"rebuilt": True}
    if names and names.get("a"):
        facts["auto"] = True
    if names and names.get("w"):
        facts["clues"] = names["w"]     # the file's own name clues (names § A show's own name clues), read with it
    return "\n".join(s_text for s_text, _tokens in sentences), facts


def _spliced(starts, ids, by_sentence, intern):
    """(starts, ids) with each sentence's joins made — {sentence: [(a, b, token), ...]} in the order `names.chosen`
    gives them (never overlapping), made from the last, as `names.apply_spans` makes them: tokens a..b become the one
    token's id. One pass over the file: the sentences no join touches are copied as they are."""
    out, moved, at = array(_INT), {}, 0
    for s_no in sorted(by_sentence):
        first, last = starts[s_no], starts[s_no + 1]
        sentence = ids[first:last].tolist()
        for a, b, token in reversed(by_sentence[s_no]):
            sentence[a:b] = [intern(token)]
        out.extend(ids[at:first])
        out.extend(array(_INT, sentence))
        at = last
        moved[s_no] = len(sentence) - (last - first)
    new_starts, shift = array(_INT, starts), 0
    for k in range(1, len(starts)):
        shift += moved.get(k - 1, 0)
        new_starts[k] += shift
    out.extend(ids[at:])
    return new_starts, out


_INTERN_WHOLE = 50                  # files written in one reconcile from which the whole vocabulary is read at once


class _Interner:
    """Token -> its type id, for one reconcile's writes — inside its BEGIN IMMEDIATE, the vocabulary's one writer. A
    build (a new store, or `_INTERN_WHOLE` files or more) reads the whole vocabulary once; a few files look up only the
    tokens they hold, by value (the UNIQUE index), 200 a query. A token not there yet is added with the next id."""

    def __init__(self, cur, files):
        self.cur = cur
        self.ids = {}
        self.next = (cur.execute("SELECT MAX(id) FROM types").fetchone()[0] or 0) + 1
        self.whole = self.next == 1 or files >= _INTERN_WHOLE
        if self.whole and self.next > 1:
            self.ids = {row[1:]: row[0] for row in cur.execute("SELECT id, lemma, reading, surface, orth FROM types")}

    def file(self, sentences):
        """Look up the tokens of a file about to be written that this reconcile hasn't met (none when whole)."""
        if self.whole:
            return
        ids = self.ids
        wanted = list({tuple(t) for _text, tokens in sentences for t in tokens if tuple(t) not in ids})
        for at in range(0, len(wanted), 200):
            batch = wanted[at:at + 200]
            for row in self.cur.execute(
                    "SELECT id, lemma, reading, surface, orth FROM types WHERE (lemma, reading, surface, orth) IN "
                    f"(VALUES {','.join(['(?,?,?,?)'] * len(batch))})", [x for t in batch for x in t]):
                ids[row[1:]] = row[0]

    def __call__(self, token):
        key = tuple(token)
        found = self.ids.get(key)
        if found is None:
            found = self.ids[key] = self.next
            self.next += 1
            self.cur.execute("INSERT INTO types(id, lemma, reading, surface, orth) VALUES(?,?,?,?,?)", (found, *key))
        return found


# --- A Generate's walk on ids (G1, DSA-WALK) ------------------------------------------------------------------------ #
# What a run's per-token tests say of a token (`analyzer.main`'s walk), one number a type: decided once a type, then read
# for every token by an array lookup. Ordered: every class from W_KNOWN up counts toward a file's total, W_KNOWN..W_NAMED
# as known; from W_NAMED up a token needs the walk's Python (a one-character word the report names where it stands on
# its own, a one-kanji word that may be a piece, an unknown) — every other sentence holds nothing to do but its counts.
W_SKIP, W_KNOWN, W_ONE, W_NAMED, W_BOUND, W_UNKNOWN = 1, 2, 3, 4, 5, 6
_RUN = 1 << 30                      # a run's own type ids (a name join's token, a file the store couldn't give) from here


def _np():
    """numpy, at the walk's first use only (`sentence_table._np`: the one door to it)."""
    from app import sentence_table
    return sentence_table._np()


class Walk:
    """A Generate's walk over its files on the store's type ids (G1): the vocabulary read once, each type's class and its
    word's key decided once (`classify(token)` -> (class, key)), a file's counts by array lookups. Tokens the store
    doesn't hold (a name join's, a file read without the store) get the run's own ids, `_RUN` up — never a store id,
    whatever another process adds to the vocabulary meanwhile."""

    def __init__(self, store, classify, words=True):
        np = self.np = _np()
        self.store, self.classify = store, classify
        self.words = words              # read each file's kept line words (`Store.file_ids`): only when they are used
        self.types = [None]             # store type id -> token; read whole once (every file of a run is walked)
        if store is not None:
            one = {}.setdefault         # each string held once (a lemma is mostly its surface and orth: 20k 62 -> 25 MB)
            for row in store.conn.execute("SELECT id, lemma, reading, surface, orth FROM types ORDER BY id"):
                if row[0] >= len(self.types):
                    self.types.extend([None] * (row[0] - len(self.types)))
                    _id, lemma, reading, surface, orth = row
                    self.types.append((one(lemma, lemma), one(reading, reading), one(surface, surface),
                                       one(orth, orth)))
        self.own, self.own_ids = [], {}     # the run's own: id - _RUN -> token, token -> id
        self.cls = np.zeros(len(self.types), np.uint8)      # 0: not decided yet
        self.kid = np.zeros(len(self.types), np.int32)
        self.own_cls, self.own_kid = np.zeros(64, np.uint8), np.zeros(64, np.int32)
        self.keys, self._kids = [], {}      # key number -> the word's key (as `classify` gave it first), and back

    def intern(self, token):
        """A token's run-own id (`Store.file_ids`' joins; a file read without the store)."""
        token = tuple(token)
        found = self.own_ids.get(token)
        if found is None:
            found = self.own_ids[token] = _RUN + len(self.own)
            self.own.append(token)
        return found

    def _decide(self, cls, kid, numbers, token_of):
        """Class and key number of each type of `numbers` (its index into `cls` / `kid`) not decided yet."""
        for t in numbers:
            c, key = self.classify(token_of(t))
            k = self._kids.get(key)
            if k is None:
                k = self._kids[key] = len(self.keys)
                self.keys.append(key)
            cls[t], kid[t] = c, k

    def _states(self, ids):
        """(classes, key numbers) of `ids`, a file's type ids — a type met first here decided now; None when an id names
        no token (a damaged vocabulary: the caller reads the file as tokens)."""
        np = self.np
        own = ids >= _RUN
        if own.any():
            cls, kid = np.empty(len(ids), np.uint8), np.empty(len(ids), np.int32)
            for part, of in ((~own, self._store_states), (own, self._own_states)):
                got = of(ids[part])
                if got is None:
                    return None
                cls[part], kid[part] = got
            return cls, kid
        return self._store_states(ids)

    def _store_states(self, ids):
        np = self.np
        if not len(ids):
            return self.cls[:0], self.kid[:0]
        if int(ids.min()) < 1:
            return None
        top = int(ids.max())
        if top >= len(self.types):      # written since the walk began (another process's index): read by id
            new = [int(i) for i in np.unique(ids[ids >= len(self.types)])]
            held = self.store._tokens_of(new)
            self.types.extend([None] * (top + 1 - len(self.types)))
            for i in new:
                self.types[i] = held.get(i)
        if len(self.cls) < len(self.types):
            self.cls = np.concatenate([self.cls, np.zeros(len(self.types) - len(self.cls), np.uint8)])
            self.kid = np.concatenate([self.kid, np.zeros(len(self.types) - len(self.kid), np.int32)])
        cls = self.cls[ids]
        if not cls.all():
            new = np.unique(ids[cls == 0]).tolist()
            if any(self.types[t] is None for t in new):
                return None
            self._decide(self.cls, self.kid, new, self.types.__getitem__)
            cls = self.cls[ids]
        return cls, self.kid[ids]

    def _own_states(self, ids):
        np = self.np
        local = ids - _RUN
        if len(self.own_cls) < len(self.own):
            grow = max(len(self.own), 2 * len(self.own_cls)) - len(self.own_cls)
            self.own_cls = np.concatenate([self.own_cls, np.zeros(grow, np.uint8)])
            self.own_kid = np.concatenate([self.own_kid, np.zeros(grow, np.int32)])
        cls = self.own_cls[local]
        if not cls.all():
            self._decide(self.own_cls, self.own_kid, np.unique(local[cls == 0]).tolist(), self.own.__getitem__)
            cls = self.own_cls[local]
        return cls, self.own_kid[local]

    def token(self, i):
        return self.own[i - _RUN] if i >= _RUN else self.types[i]

    def file(self, path, blank=None):
        """A file of the store as the walk reads it (`WalkFile`), the name tables' joins made (`Store.file_ids`) and the
        sentences of `blank` (a set of sentence numbers: a show's song lines) holding no words; None when the store
        can't give it (not indexed, unreadable, no sentence): the caller reads it as tokens (`read`)."""
        held = self.store.file_ids(path, self.intern, self.words) if self.store is not None else None
        if held is None:
            return None
        starts, ids, joined, texts, words = held
        if len(starts) < 2:
            return None                 # no sentence: read as tokens (a non-empty file is tokenized again there)
        np = self.np
        got = self._made(np.frombuffer(starts, np.int32), np.frombuffer(ids, np.int32), texts, None, words,
                         joined, blank)
        if got is not None:
            try:
                got._open()             # (a damaged texts blob, or not the ids' sentences: read as tokens)
            except (zlib.error, ValueError, IndexError):
                return None
        return got

    def read(self, sentences):
        """`WalkFile` of a file read as tokens ([(text, tokens), ...] or any iterable of them, read once: the store
        couldn't give it) — its tokens the run's own ids."""
        np, intern = self.np, self.intern
        starts, ids, texts = array(_INT, [0]), array(_INT), []
        for text, tokens in sentences:
            texts.append(text)
            ids.extend(map(intern, tokens))
            starts.append(len(ids))
        return self._made(np.frombuffer(starts, np.int32), np.frombuffer(ids, np.int32), None, texts, None, set(),
                          None)

    def _made(self, starts, ids, texts_blob, texts, words, joined, blank):
        np = self.np
        n = len(starts) - 1
        if blank:
            out = sorted(no for no in blank if 0 <= no < n)
            if out:
                lengths = np.diff(starts)
                keep = np.ones(n, bool)
                keep[out] = False
                ids = ids[np.repeat(keep, lengths)]
                lengths[out] = 0
                starts = np.concatenate([[0], np.cumsum(lengths)]).astype(np.int32)
        states = self._states(ids)
        if states is None:
            return None
        return WalkFile(self, starts, ids, states[0], states[1], texts_blob, texts, words, joined)


class WalkFile:
    """One file as `Walk` reads it: `starts` / `ids` (sentence n's tokens are ids[starts[n]:starts[n + 1]]), each token's
    class `cls` and key number `kid`; `words` the kept counts (`Store.file_words`), `joined` the sentences a name table
    joined. A sentence's text and tokens are built only when asked (`self[n]`: what `analyzer.main` reads of a sentence
    that holds something to do)."""

    def __init__(self, walk, starts, ids, cls, kid, texts_blob, texts, words, joined):
        self.walk, self.starts, self.ids, self.cls, self.kid = walk, starts, ids, cls, kid
        self.n = len(starts) - 1
        self._blob, self._texts, self.words, self.joined = texts_blob, texts, words, joined
        self._raw = self._ends = None
        self._built = {}
        self._at = self._of = None      # the starts as ints and the id -> token lookup, made at the first sentence read

    def __len__(self):
        return self.n

    def __getitem__(self, no):
        """(text, tokens) of sentence `no` — tokens (lemma, reading, surface, orth) tuples, a new list each sentence."""
        if not 0 <= no < self.n:
            raise IndexError(no)
        got = self._built.get(no)
        if got is None:
            at = self._at
            if at is None:
                # (once a file: the starts as ints, and — when every id is the store's, as nearly always — the
                # vocabulary's own lookup, so a sentence's tokens are one map in C, never a Python call a token: 16 M
                # tokens a warm Generate at 20k)
                at = self._at = self.starts.tolist()
                ids = self.ids
                self._of = (self.walk.types.__getitem__ if not len(ids) or int(ids.max()) < _RUN
                            else self.walk.token)
            got = self._built[no] = (self.text(no), list(map(self._of, self.ids[at[no]:at[no + 1]].tolist())))
        return got

    def _open(self):
        """The row's texts read and checked against its ids (`Walk.file`, before the walk reads the file)."""
        raw = zlib.decompress(self._blob)
        n = int.from_bytes(raw[:4], "little", signed=True)
        base = 4 * (n + 1)
        ends = _from_int32s(raw[4:base])
        if n != self.n or len(ends) != n or (n and base + ends[-1] != len(raw)):
            raise ValueError("the texts are not the ids' sentences")
        self._raw, self._ends, self._base = raw, ends, base

    def text(self, no):
        if self._texts is not None:
            return self._texts[no]
        if self._raw is None:
            self._open()
        ends, base = self._ends, self._base
        return self._raw[base + (ends[no - 1] if no else 0):base + ends[no]].decode("utf-8")

    def counted(self):
        """(the file's total words, known words) as the walk's per-token tests count them — every token counted from
        W_KNOWN up, known W_KNOWN..W_NAMED (a one-kanji word standing as a piece: the walk adds it)."""
        np = self.walk.np
        by = np.bincount(self.cls, minlength=W_UNKNOWN + 1)
        return int(by[W_KNOWN:].sum()), int(by[W_KNOWN:W_NAMED + 1].sum())

    def lines(self):
        """The number of sentences holding a counted token (from W_KNOWN up, as `counted` counts them): one `reduceat`
        over the file's classes, a sentence's "any" (COMPREHENSION-1: *Known sentences*' sentences), never a walk a
        sentence. Empty sentences are left out first (reduceat reads an empty stretch as its next token)."""
        np = self.walk.np
        if not self.n or not len(self.cls):
            return 0
        heads = self.starts[:-1]
        return int(np.count_nonzero(np.logical_or.reduceat(self.cls >= W_KNOWN, heads[heads < self.starts[1:]])))

    def counted_lines(self):
        """`lines`' sentences themselves: their numbers, ascending (an int array; `len` is `lines()`) — the clear lines
        Generate's grammar table needs (YARDSTICK: those not left unclear by the walk)."""
        np = self.walk.np
        if not self.n or not len(self.cls):
            return np.zeros(0, dtype=np.int64)
        heads = self.starts[:-1]
        filled = np.flatnonzero(heads < self.starts[1:])
        return filled[np.logical_or.reduceat(self.cls >= W_KNOWN, heads[filled])]

    def counter(self):
        """Counter of every token's key, in the order first met (the walk's `file_token_cache`); `self.first` the same
        as two arrays, (key numbers, uses) — what the progressive pass reads (G5)."""
        np = self.walk.np
        out = Counter()
        kids, first, counts = np.unique(self.kid, return_index=True, return_counts=True)
        order = np.argsort(first, kind="stable")
        kids, counts = kids[order], counts[order]
        keys = self.walk.keys
        dict.update(out, zip(map(keys.__getitem__, kids.tolist()), counts.tolist()))
        # (kept for the whole run, every file's: the counts in the smallest type that holds them — 20k 13 M entries)
        self.first = kids, counts.astype(np.uint16 if not len(counts) or counts.max() < 1 << 16 else np.int32)
        return out

    def sentences(self, mask):
        """The numbers of the sentences holding a token `mask` holds, in order."""
        np = self.walk.np
        return np.unique(np.searchsorted(self.starts, np.flatnonzero(mask), side="right") - 1).tolist()

    def where(self, mask):
        """{sentence number: [(token number in it, class, key), ...]} of the tokens `mask` holds, in order."""
        np = self.walk.np
        at = np.flatnonzero(mask)
        out = {}
        if len(at):
            sentence = np.searchsorted(self.starts, at, side="right") - 1
            keys = self.walk.keys
            for s, t, c, k in zip(sentence.tolist(), (at - self.starts[sentence]).tolist(), self.cls[at].tolist(),
                                  self.kid[at].tolist()):
                found = out.get(s)
                if found is None:
                    found = out[s] = []
                found.append((t, c, keys[k]))
        return out


# --------------------------------------------------------------------------- #
# The store
# --------------------------------------------------------------------------- #
READINGS_CHUNK = 500               # lemmas per query of `Store.readings` (SQLite's own limit is 32766)
HOLDING_FIRST = 8                  # paths in `Store.holding`'s first query, doubled each query up to HOLDING_CHUNK
HOLDING_CHUNK = 500                # paths per query of `Store.holding`, at most
HOLDING_SET_AT = 40                # words asked at once from which `Store.holding` reads a file's counts into a set
HOLDING_SIEVED_AT = 120            # paths `Store.holding` looks at before it asks the sieves which of the rest it can skip,
                                   # HOLDING_CHUNK or more (a common word's `most` is met by then: never asked; the
                                   # whole store's sieves cost about what 500 files' counts do at 20,000)


class Store:
    _evidence = _EVIDENCE       # the name tables' evidence, as this store's columns can say it (`open_reader`)

    def __init__(self, conn, language=None, path=None):
        self.conn = conn
        self.language = language
        self.path = path            # the store's file
        self._names = None          # the library's name tables, read on the first cached file (Japanese)
        self._tables_read = None    # (names_tables' stored text, its parse): names_tables
        self._words_read = None     # (names_words' stored text, the names in it): names_words
        self._adjust = None         # (meta names_adjust as stored, parsed): `_names_entry`
        self.switches = None        # the name switches (`_library_switches`) a process without the run's settings reads
        self.songs_out = None       # are the songs out of the counts: a run's answer (True / False); None reads Settings
        self._songs_read = None     # (the store state read at, meta songs_counted parsed, the share): `_songs_share`
        self._songs_state_now = None    # the state a run's `keep_song_counts` kept its shares under (no settings read again)
        self._types = {}            # type id -> (lemma, reading, surface, orth): the vocabulary rows read so far

    def close(self):
        try:
            self.conn.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # -- signatures / totals ------------------------------------------------- #
    def total_tokens(self):
        """The counted files' tokens (a kept file's never count)."""
        r = self.conn.execute("SELECT COALESCE(SUM(total), 0) FROM files WHERE counted = 1").fetchone()
        return int(r[0]) if r else 0

    def has_tokens(self):
        """Does any counted file hold a token — `total_tokens()` > 0 (a file's total is never negative), without
        summing every file."""
        return self.conn.execute("SELECT 1 FROM files WHERE total > 0 AND counted = 1 LIMIT 1").fetchone() is not None

    def file_count(self):
        """How many counted files the store holds (the library's size, as the Rarity slider's average file reads it)."""
        return int(self.conn.execute("SELECT COUNT(*) FROM files WHERE counted = 1").fetchone()[0])

    def lengths(self):
        """The counted files' lengths (HOURS-REAL; `word_selection.library_hours` turns them into hours): {"timed_seconds":
        the timed files' seconds, "untimed_spoken": spoken files with no times, "chars": the read files' characters,
        "missing": counted files with no length row for their stamp (a store from before, until its back-fill) or one
        it couldn't read (`_UNREAD`)}. One
        statement: the counted files through `files_head`, each joined to its row by the primary key."""
        row = self.conn.execute(
            "SELECT TOTAL(l.seconds), "
            "SUM(l.path IS NOT NULL AND l.seconds IS NULL AND l.spoken = 1), "
            "TOTAL(CASE WHEN l.seconds IS NULL AND l.spoken = 0 THEN l.chars END), "
            "SUM(l.path IS NULL OR l.spoken = 2) "
            "FROM files f LEFT JOIN lengths l "
            "ON l.path = f.path AND l.mtime = f.mtime AND l.size = f.size WHERE f.counted = 1").fetchone()
        return {"timed_seconds": float(row[0] or 0), "untimed_spoken": int(row[1] or 0), "chars": int(row[2] or 0),
                "missing": int(row[3] or 0)}

    def lengths_by_path(self, paths):
        """WL-5: each of `paths`' length (HOURS-REAL's facts, per file: `word_selection.file_hours` turns one into hours)
        -> {path as given: (seconds, spoken, chars)} — `seconds` None for a file with no times, `spoken` 1 a spoken
        file, 0 a read one; a path the store doesn't hold, or holds with no length for its stamp (a store from before,
        until its back-fill) or one it couldn't read, is left out (the caller counts it as a file with no times). One
        statement for every path: the files joined to their rows by the primary key."""
        asked = {}
        for p in paths:
            asked.setdefault(_norm(p), p)
        if not asked:
            return {}
        out = {}
        for path, seconds, spoken, chars in self.conn.execute(
                "SELECT f.path, l.seconds, l.spoken, l.chars FROM files f "
                "JOIN lengths l ON l.path = f.path AND l.mtime = f.mtime AND l.size = f.size "
                "WHERE f.path IN (SELECT value FROM json_each(?)) AND l.spoken != ?",
                (json.dumps(list(asked)), _UNREAD)):
            out[asked[path]] = (seconds, spoken, chars or 0)
        return out

    def lengths_missing(self):
        """Does any row (counted, kept or set aside) lack a length for its stamp — the indexer's back-fill has work."""
        return self.conn.execute(_MISSING_LENGTHS + " LIMIT 1").fetchone() is not None

    def backfill_lengths(self, language=None, limit=BACKFILL_BATCH):
        """Fill `limit` rows at most that have no length for their stamp (a store from before `lengths`), from what the
        store keeps — the characters from the row's cached texts (no tokenizer) — and the raw file's times
        (`analyzer.file_length`: a subtitle's, a transcript's header or sidecar). The indexer's, never a Generate's. The
        rows are read first and written in one short transaction, each only while its file row still has that stamp;
        rows whose file left the store go. Returns how many rows it looked at (`limit`: there may be more). A row whose
        read fails still gets its row, marked `_UNREAD`: one fault can't hold the rest back, nor keep `lengths_missing`
        true — the window would launch the indexer at every look; `retry_unread` reads it again."""
        return self._fill_lengths(self.conn.execute(_MISSING_SELECT + " LIMIT ?", (limit,)), language)

    def retry_unread(self, language=None):
        """The rows the back-fill couldn't read (`_UNREAD`), read again — once an indexer run, BACKFILL_BATCH a
        transaction: a library on an unplugged drive gets its real lengths once it's back. Returns how many are left
        unread."""
        keys = [r[0] for r in self.conn.execute(
            "SELECT f.path FROM files f JOIN lengths l ON l.path = f.path AND l.mtime = f.mtime AND l.size = f.size "
            "WHERE l.spoken = ?", (_UNREAD,))]
        for i in range(0, len(keys), BACKFILL_BATCH):
            part = keys[i:i + BACKFILL_BATCH]
            self._fill_lengths(self.conn.execute("SELECT path, mtime, size, texts FROM files WHERE path IN (%s)"
                                                 % ",".join("?" * len(part)), part), language)
        return self.conn.execute("SELECT COUNT(*) FROM lengths WHERE spoken = ?", (_UNREAD,)).fetchone()[0]

    def _fill_lengths(self, rows, language):
        """`backfill_lengths`' read (each of `rows`, streamed: (path, mtime, size, texts blob)) and its one write."""
        from app import analyzer
        language = language or self.language
        found = []
        for path, mtime, size, blob in rows:
            try:
                texts = _read_texts(blob) if blob else None
                spoken, seconds = analyzer.file_length(path, language)
                spoken = 1 if spoken else 0
            except Exception:
                texts, seconds, spoken = None, None, _UNREAD
            found.append((path, mtime, size, seconds, _chars(texts or ()), spoken, path, mtime, size))
        cur = self.conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        try:
            cur.executemany("INSERT OR REPLACE INTO lengths(path, mtime, size, seconds, chars, spoken) "
                            "SELECT ?, ?, ?, ?, ?, ? WHERE EXISTS "
                            "(SELECT 1 FROM files WHERE path = ? AND mtime = ? AND size = ?)", found)
            cur.execute("DELETE FROM lengths WHERE path NOT IN (SELECT path FROM files)")
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        return len(found)

    def _build_sig(self):
        """The tokenizer identity the store's files were counted under, as `reconcile` keeps it (None: never said)."""
        row = self.conn.execute("SELECT value FROM meta WHERE key='build_sig'").fetchone()
        return row[0] if row else None

    def sieves_missing(self):
        """Does any row (counted, kept or set aside) lack a sieve for its stamp — the indexer's back-fill has work."""
        return self.conn.execute(_MISSING_SIEVES + " LIMIT 1", (_sieve_build(self._build_sig()),)).fetchone() is not None

    def backfill_sieves(self, stop=None):
        """Make the sieves the store lacks (a store from before them) from each file's kept counts — no file read, no
        tokenizer. The indexer's, never a Generate's: BACKFILL_BATCH files read and worked out, then written in one
        short transaction, each only while its file's row still has that stamp; `stop()` is asked between two batches
        (a Generate waits: `indexer.yielding`): what is written stays and the next run goes on from there, one batch at
        least, so a Generate that waits for long (a quiet machine) never keeps it from ending. Every
        file looked at gets its row (`_sieve` None: `bits` NULL), so `sieves_missing` turns false. Returns how many
        files it looked at."""
        sig = self._build_sig()
        build = _sieve_build(sig)
        keys = [r[0] for r in self.conn.execute(_MISSING_SIEVES + " ORDER BY f.rowid", (build,))]
        done = 0
        for i in range(0, len(keys), BACKFILL_BATCH):
            if done and stop is not None and stop():
                break
            part = keys[i:i + BACKFILL_BATCH]
            found = [(path, mtime, size, total, build, _sieve_of(blob)) for path, mtime, size, total, blob in
                     self.conn.execute("SELECT path, mtime, size, total, counts FROM files WHERE path IN (%s)"
                                       % ",".join("?" * len(part)), part)]
            cur = self.conn.cursor()
            cur.execute("BEGIN IMMEDIATE")
            try:
                if self._build_sig() != sig:        # counted anew under another identity meanwhile: that run's to write
                    self.conn.rollback()
                    break
                held = {r[0]: r[1:] for r in cur.execute("SELECT path, mtime, size, total FROM files WHERE path IN (%s)"
                                                         % ",".join("?" * len(part)), part)}
                _write_sieves(cur, [row for row in found if held.get(row[0]) == row[1:4]])
                self.conn.commit()
            except Exception:
                self.conn.rollback()
                raise
            done += len(part)
        return done

    def _may_hold(self, looks):
        """What the sieves say of `looks` (lists of lemmas; None: can't be asked): {file key: the looks it may hold, a
        bit each}. A file it doesn't name has no sieve for its row as it is now: it may hold any. {} when they can't be
        read (a store no writer has opened since they came)."""
        asked = [(1 << n, [_sieve_hashes(lemma) for lemma in look]) for n, look in enumerate(looks) if look is not None]
        always = sum(1 << n for n, look in enumerate(looks) if look is None)
        out = {}
        try:
            build = _sieve_build(self._build_sig())
            stamps = {r[0]: r[1:] for r in self.conn.execute("SELECT path, mtime, size, total FROM files")}
            for path, mtime, size, total, made, bits in self.conn.execute(
                    "SELECT path, mtime, size, total, build, bits FROM sieves"):
                if made != build or bits is None or stamps.get(path) != (mtime, size, total):
                    continue
                may, m = always, len(bits) * 8
                for bit, words in asked:
                    for h, g in words:
                        for i in _SIEVE_ROUNDS:
                            at = (h + i * g) % m
                            if not bits[at >> 3] >> (at & 7) & 1:
                                break
                        else:
                            continue
                        break
                    else:
                        may |= bit
                out[path] = may
        except sqlite3.OperationalError:
            return {}
        return out

    def counted(self, keys):
        """Does a counted file hold one of `keys` ((lemma, reading))? The rollup's own rows: no file looked at."""
        return any(self.conn.execute("SELECT 1 FROM aggregate WHERE lemma = ? AND reading IS ? LIMIT 1", key).fetchone()
                   for key in keys)

    def files(self):
        """Every file's key — counted, kept and set aside — from the covering index alone."""
        return [r[0] for r in self.conn.execute("SELECT path FROM files INDEXED BY files_head")]

    def counted_files(self):
        """The counted files' keys (normcase absolute paths), in the table's order."""
        return [r[0] for r in self.conn.execute("SELECT path FROM files WHERE counted = 1 ORDER BY rowid")]

    def kept_files(self):
        """The kept files' keys: tokenized and cached, never counted."""
        return [r[0] for r in self.conn.execute(f"SELECT path FROM files WHERE {_STATE} = 0 ORDER BY rowid")]

    def aside_files(self):
        """The set-aside files' keys (W-1): tokenized and cached, never counted, the name tables' evidence."""
        return [r[0] for r in self.conn.execute(f"SELECT path FROM files WHERE {_STATE} = 2 ORDER BY rowid")]

    def file_counts(self, path):
        """{key: count} of the file at `path` as this store counted it (`key` is `make_key(lemma, reading)`), or None
        when the file isn't in the store, has no counts yet or a damaged blob: its counts blob, never its sentences (Piyo's struggling
        words coming up in the journey; the title hover's `title_words.counts_of` reads the same)."""
        row = self.conn.execute("SELECT counts FROM files WHERE path=?", (_norm(path),)).fetchone()
        if not row or not row[0]:
            return None
        try:
            return json.loads(zlib.decompress(row[0]).decode("utf-8"))
        except (zlib.error, ValueError):          # a damaged blob: the file as unread, as `counts_of` reads it
            return None

    def said(self, keys=(), runs=()):
        """(the `keys`, the `runs`) that some file may hold: a word no file ever said isn't in the vocabulary (`types`
        holds every word a file counts, and only grows), so a look over the files' counts for it (`holding`) would open
        every one and find nothing. A few lookups by the vocabulary's own index; order and duplicates kept."""
        met = {}

        def known(lemma, reading=None, whole=False):
            at = (lemma, reading, whole)
            if at not in met:
                try:
                    met[at] = "|" in lemma + (reading or "") or self.conn.execute(     # (a bar: `holding` decides)
                        "SELECT 1 FROM types WHERE lemma = ?" + (" AND reading IS ?" if whole else "") + " LIMIT 1",
                        (lemma, reading) if whole else (lemma,)).fetchone() is not None
                except UnicodeEncodeError:                  # half a character: no text SQLite takes
                    met[at] = True
            return met[at]
        return ([(lemma, reading) for lemma, reading in keys if known(lemma, reading, True)],
                [run for run in runs if run and all(known(lemma) for lemma in run)])

    def holding(self, paths, keys=(), runs=(), most=None):
        """The `paths` (in their order) whose counted words hold one of `keys` ((lemma, reading)) or every lemma of one
        of `runs` (a several-word target) — a byte search of each file's counts blob, never its sentences: the cheap
        first look before a pass that reads them (Piyo's rounds from Anki, `sentence_corpus.files_holding`). `most`:
        each key or run's first `most` files only (a common word is in nearly every file; a run's words may stand
        apart in a file, 手 … を … 出す, so a caller looks again without `most` for what those didn't give). The counts
        are the tokenizer's words, before the name tables: a name they join (app/names.py) is found as its parts.
        AUDIO-WASTE: the blobs are read a query per HOLDING_FIRST paths, doubled up to HOLDING_CHUNK, and with
        HOLDING_SET_AT keys and runs or more asked, a file's counts are read once into its keys and lemmas (a look a
        word, not a search of the blob a word: that was 145 s for 1,000 words over 20,000 files) — the same answer as
        the byte search, which stays for few words, for a blob or word JSON writes with an escape (a backslash: then a
        quote in it isn't a key's own) and for a blob not in the writer's shape.
        PICK-SLOW: with few words asked, once HOLDING_SIEVED_AT paths are looked at and some are still open, the files
        left are the ones the sieves can't rule out (`_may_hold`): a word in few files or none, or words never in one
        file together, opened every file (20k: 2.3-2.9 s, 10 s cold)."""
        keys, runs = list(keys), [run for run in runs if run]
        wanted = [[json.dumps(make_key(lemma, reading), ensure_ascii=False).encode("utf-8")] for lemma, reading in keys]
        looks = [[(True, make_key(lemma, reading))] for lemma, reading in keys]
        wanted += [[json.dumps(lemma, ensure_ascii=False)[:-1].encode("utf-8") + b"|" for lemma in run]
                   for run in runs]
        looks += [[(False, lemma) for lemma in run] for run in runs]
        plain = [all(b"\\" not in p for p in parts) and all(whole or "|" not in s for whole, s in look)
                 for parts, look in zip(wanted, looks)]
        by_set = len(wanted) >= HOLDING_SET_AT
        # the set read's one-word looks, by what they look for (each file's own words met by one intersection);
        # every other look (a several-word run, one JSON escapes) is asked one by one
        one_key, one_lemma, by_each = {}, {}, []
        for n, look in enumerate(looks):
            if plain[n] and len(look) == 1:
                (one_key if look[0][0] else one_lemma).setdefault(look[0][1], []).append(n)
            else:
                by_each.append(n)
        by_lemma = any(not whole for look in looks for whole, _s in look)
        paths = list(paths)
        found = [0] * len(wanted)
        open_ = len(wanted) if most is None or most > 0 else 0     # (keys and runs still under `most`)
        out, at, size = [], 0, HOLDING_FIRST
        sieved = by_set                                 # (many words: nearly every file may hold one of them)
        while at < len(paths):
            if not sieved and at >= HOLDING_SIEVED_AT and (most is None or open_ > 0) and len(paths) - at >= HOLDING_CHUNK:
                sieved = True
                may = self._may_hold([None if any("|" in lemma for lemma in look) else look     # (a bar: parts unclear)
                                      for look in ([lemma] for lemma, _reading in keys)] + [
                                     None if any("|" in lemma for lemma in run) else run for run in runs])
                if may:
                    still = sum(1 << n for n in range(len(wanted)) if most is None or found[n] < most)
                    paths = [p for p in paths[at:]
                             if (may[p] if p in may else may.get(_norm(p), still)) & still]
                    at = 0
                    if not paths:
                        return out
            batch = paths[at:at + size]
            at, size = at + len(batch), min(size * 2, HOLDING_CHUNK)    # (a `most` caller stopping early reads few)
            normed = [_norm(p) for p in batch]
            names = list(dict.fromkeys(normed))
            blobs = dict(self.conn.execute(
                f"SELECT path, counts FROM files WHERE path IN ({','.join('?' * len(names))})", names))
            for path, name in zip(batch, normed):
                if most is not None and open_ <= 0:
                    return out
                blob = blobs.get(name)
                try:
                    text = zlib.decompress(blob) if blob else b""
                except zlib.error:
                    text = b""
                counts = lemmas = None
                if by_set and text and b"\\" not in text:
                    try:
                        counts = json.loads(text.decode("utf-8"))
                    except (ValueError, RecursionError):
                        counts = None
                    # (only the writer's own shape, {"lemma|reading": n}: a key without a bar or a value that
                    # isn't a count is searched byte by byte, as before)
                    if not isinstance(counts, dict) or not all(
                            "|" in k and type(n) is int for k, n in counts.items()):
                        counts = None
                    else:
                        lemmas = {k.partition("|")[0] for k in counts} if by_lemma else ()
                hit = False
                if counts is None:
                    held_now = [n for n, parts in enumerate(wanted)
                                if (most is None or found[n] < most) and all(p in text for p in parts)]
                else:
                    held_now = [n for s in one_key.keys() & counts.keys() for n in one_key[s]]
                    held_now += [n for s in one_lemma.keys() & lemmas for n in one_lemma[s]]
                    for n in by_each:
                        if plain[n]:
                            held = all((s in counts) if whole else (s in lemmas) for whole, s in looks[n])
                        else:
                            held = all(p in text for p in wanted[n])
                        if held:
                            held_now.append(n)
                for n in held_now:
                    if most is not None and found[n] >= most:
                        continue
                    found[n] += 1
                    hit = True
                    if most is not None and found[n] == most:
                        open_ -= 1
                if hit:
                    out.append(path)
        return out

    def _tokens_of(self, ids, cur=None):
        """This store's {type id: token} holding every id of `ids` — the ones not read before fetched by id, 500 a
        query (a reader of a few files never reads the whole vocabulary). Ids are never reused: `types` only grows."""
        types = self._types
        missing = [i for i in set(ids) if i not in types]
        conn = cur if cur is not None else self.conn
        for at in range(0, len(missing), 500):
            batch = missing[at:at + 500]
            for row in conn.execute(f"SELECT id, lemma, reading, surface, orth FROM types WHERE id IN "
                                    f"({','.join('?' * len(batch))})", batch):
                types[row[0]] = row[1:]
        return types

    def _stored(self, texts_blob, ids_blob, cur=None):
        """A row's sentences as the tokenizer gave them, [[text, [[lemma, reading, surface, orth], ...]], ...] — new
        lists each call (a caller may join tokens in place: names.apply_spans); [] when the row can't be read (the
        caller tokenizes the file again: `analyzer.file_sentences`)."""
        held = _read_ids(ids_blob) if ids_blob else None
        texts = _read_texts(texts_blob) if texts_blob else None
        if held is None or texts is None or len(texts) != len(held[0]) - 1:
            return []
        starts, ids = held
        types = self._tokens_of(ids, cur)
        try:
            tokens = [list(types[i]) for i in ids]
        except KeyError:
            return []                               # (a vocabulary row gone: the store is damaged)
        return [[text, tokens[starts[n]:starts[n + 1]]] for n, text in enumerate(texts)]

    def file_tokens(self, path):
        """Cached tokenized sentences for a file: [(s_text, [[lemma,reading,surface],...]),...].
        Empty list if the file isn't indexed. Lets Generate reuse tokens for unchanged files.

        Japanese: with the library's name tables applied (app/names.py) — the cache holds each file as it reads
        alone, plus where its name candidates sit, so a new table needs no re-tokenizing."""
        row = self.conn.execute("SELECT names, texts, ids FROM files WHERE path=?", (_norm(path),)).fetchone()
        if not row:
            return []
        return self._named(self._stored(row[1], row[2]), row[0])

    def file_texts(self, path):
        """`file_tokens(path)`'s sentences' texts, in their order, without their tokens (the `texts` column alone; the
        name tables never change a text) — [] if the file isn't indexed, None when its row can't be read (the caller
        reads `file_tokens`)."""
        row = self.conn.execute("SELECT texts FROM files WHERE path=?", (_norm(path),)).fetchone()
        if not row:
            return []
        return _read_texts(row[0]) if row[0] else None

    def some_texts(self, asked):
        """{path: sentence numbers} -> {path: {number: text}} — `file_texts`' texts of those sentences alone (sliced
        out of `texts` by their offsets: only those decoded), one query a batch of files: {} for a file the store
        doesn't hold, None for one whose row can't be read (the caller reads `file_texts`)."""
        keys = {}
        for p in asked:
            keys.setdefault(_norm(p), []).append(p)
        out, wanted = {}, list(keys)
        for at in range(0, len(wanted), 500):
            batch = wanted[at:at + 500]
            for path, blob in self.conn.execute(
                    f"SELECT path, texts FROM files WHERE path IN ({','.join('?' * len(batch))})", batch):
                for p in keys[path]:
                    out[p] = _read_texts(blob, asked[p]) if blob else None
        for p in asked:
            out.setdefault(p, {})
        return out

    def _song_shares(self, asked, found, met, lang, ones, phrases_only=False, names_of=None):
        """{path: share} — what the song lines of `asked` ({path: sentence numbers, ascending}) count, in
        `_SongSum.add`'s shape: their words, tokens, one-kanji pieces and set phrases, read as `file_tokens` reads them
        (the name tables applied) and counted as the aggregate counts them (a token with target-language characters).
        Only those lines' texts and type ids are sliced out (a number past the file's last sentence left out), and a
        line the tables leave as it is is counted by its type ids: each type's language asked once (`lang`, {type id:
        counted?}; `ones`, the types written as one kanji or more rarely: the caller's, across batches), its tokens made
        only where a one-kanji piece or a phrase's word can stand. The phrases: those the last index found in the file (`met`, `phrase_matches`) when they fit it, else
        searched for (`found`; None: none counted). One query a batch of files. A file the store doesn't hold, or whose
        row can't be read, is missing: the caller reads `file_tokens`. `phrases_only`: the set phrases alone are
        counted (the words, tokens and pieces left empty), and a file whose kept matches don't fit it is missing too —
        the caller asked for the lines holding a match only (`keep_song_counts` after a matcher change). `names_of`, a dict:
        receives the names column's spans of each file it has a key for, decoded once (`_names_read_in` reads them)."""
        from app import analyzer
        has_lang, language = analyzer.has_target_language, self.language
        keys = {_norm(p): p for p in asked}
        out, wanted = {}, list(keys)
        for at in range(0, len(wanted), 500):
            batch = wanted[at:at + 500]
            for path, names_blob, texts_blob, ids_blob in self.conn.execute(
                    f"SELECT path, names, texts, ids FROM files WHERE path IN ({','.join('?' * len(batch))})", batch):
                numbers = asked[keys[path]]
                held = _ids_bytes(ids_blob) if ids_blob else None
                texts = _read_texts(texts_blob, numbers) if texts_blob else None
                if held is None or texts is None:
                    continue
                n, raw = held
                values = _from_int32s(raw)
                if values[1] != 0 or values[n + 1] != len(values) - n - 2:
                    continue
                flat = met.get(path)
                if phrases_only and (flat is None or flat[0] != n):
                    continue                            # (kept matches that don't fit: the caller reads it whole)
                numbers = [k for k in numbers if k in texts and k < n]
                rows = [values[n + 2 + values[k + 1]:n + 2 + values[k + 2]].tolist() for k in numbers]
                ids = set(chain.from_iterable(rows))
                types = self._tokens_of(ids)
                try:
                    for i in (() if phrases_only else ids.difference(lang)):    # each type asked once
                        lemma, _reading, surface, _orth = types[i]
                        lang[i] = has_lang(lemma, language) or has_lang(surface, language)
                        if len(lemma) == 1 and lemma >= "\u3400":
                            ones.add(i)                 # (bound_uses' own first test: a word written as one kanji)
                    lines = [[texts[k], row, None] for k, row in zip(numbers, rows)]
                    listed = None
                    if names_of is not None and keys[path] in names_of and names_blob:
                        listed = names_of[keys[path]] = _name_list(names_blob)
                    spans, switches = self._name_spans(names_blob, numbers, listed)
                    if spans:                           # the lines a table joins: their own tokens, joined
                        from app import names
                        spanned = sorted({span[0] for span in spans})
                        place = {k: j for j, k in enumerate(spanned)}
                        small = [[lines[k][0], [list(types[i]) for i in lines[k][1]]] for k in spanned]
                        hit = set()
                        names.apply_spans(small, [[place[span[0]]] + list(span[1:]) for span in spans], self._names,
                                          *switches, joined=hit)
                        for j in hit:
                            lines[spanned[j]][2] = small[j][1]
                    out[keys[path]] = _sung_share(lines, types, lang, ones, found,
                                                  flat[1] if flat is not None and flat[0] == n else None, numbers,
                                                  language, not phrases_only)
                except (KeyError, IndexError):
                    continue                            # (a vocabulary row gone, kept matches past a line: damaged)
        return out

    def _named(self, sentences, names_blob, joined=None):
        """`sentences` with the library's name tables applied (`file_tokens`); `joined`, a set: receives the numbers
        of the sentences a table joined."""
        spans, switches = self._name_spans(names_blob)
        if spans:
            from app import names
            names.apply_spans(sentences, spans, self._names, *switches, joined=joined)
        return sentences

    def _name_spans(self, names_blob, numbers=None, listed=None):
        """(the name spans `_named` applies to a file's sentences, the switches they are applied under) — none when the
        switches are off or there are no tables. `numbers`: only the spans in those sentences of the file, each
        span's sentence its place among them (a span joins inside its own sentence: `_song_shares`). `listed`: the
        blob's spans when the caller has decoded them already (`_name_list`)."""
        switches = self.switches if self.switches is not None else _library_switches(self.language)
        spans = []
        if names_blob and any(switches):
            if self._names is None:
                self._names = self.names_tables() or {}
            if self._names:
                spans = _name_list(names_blob) if listed is None else listed
                if spans and numbers is not None:
                    at = {n: k for k, n in enumerate(numbers)}
                    spans = [[at[span[0]]] + list(span[1:]) for span in spans if span[0] in at]
        return spans, switches

    def file_words(self, path):
        """(sentences, words): `file_tokens`' sentences, and each line's two numbers as the indexer counted them
        (`sentence_table.FileWords`, E-INDEX) — words None when the row keeps none (written while the sentence table
        was off, by a build before them, by another rule, or unreadable): the walk counts every line, as before. A
        sentence a name table joined is left to the walk (its tokens are not the indexed ones)."""
        row = self.conn.execute("SELECT names, texts, ids, words FROM files WHERE path=?",   # (the row's order: read
                                (_norm(path),)).fetchone()                                  # forward, never back)
        if not row:
            return [], None
        joined = set()
        sentences = self._named(self._stored(row[1], row[2]), row[0], joined)
        words = None
        if row[3]:
            from app import sentence_table
            try:
                words = sentence_table.read_file_words(zlib.decompress(row[3]), self.language, joined)
            except zlib.error:
                pass
        return sentences, words

    def file_ids(self, path, intern, words=True):
        """The walk's read of a file (G1): (starts, ids, joined, texts, words) — `starts` / `ids` int32 arrays (sentence
        n's tokens are ids[starts[n]:starts[n + 1]]), with the library's name tables applied as `file_tokens` applies
        them: each join a splice, its token's id `intern(token)` (the run's own numbering for a token the store may not
        hold); `joined` the sentences a join changed; `texts` the row's texts blob (`_read_texts`); `words` as
        `file_words` gives them — None, never read, when `words` is False (the sentence table's workers read their
        own: LINEWORDS-WASTE). None when the file isn't indexed or its row can't be read (the walk reads
        `file_words`). `names.chosen` reads only the spans and the sentences' count, so no token is decoded here."""
        row = self.conn.execute(f"SELECT names, texts, ids{', words' if words else ''} FROM files WHERE path=?",
                                (_norm(path),)).fetchone()      # (the row's order: its blobs read forward, never back)
        held = _ids_bytes(row[2]) if row and row[2] else None
        if held is None or not row[1]:
            return None
        n, raw = held
        values = _from_int32s(raw)
        starts, ids = values[1:n + 2], values[n + 2:]
        if starts[0] != 0 or starts[-1] != len(ids):
            return None
        joined = set()
        switches = self.switches if self.switches is not None else _library_switches(self.language)
        if row[0] and any(switches):
            if self._names is None:
                self._names = self.names_tables() or {}
            spans = _decode_counts(row[0]).get("s", []) if self._names else ()
            if spans:
                from app import names
                by_sentence = {}
                for s_no, a, b, token in names.chosen(range(n), spans, self._names, *switches):
                    by_sentence.setdefault(s_no, []).append((a, b, token))
                if by_sentence:
                    starts, ids = _spliced(starts, ids, by_sentence, intern)
                    joined.update(by_sentence)
        kept = None
        if words and row[3]:
            from app import sentence_table
            try:
                kept = sentence_table.read_file_words(zlib.decompress(row[3]), self.language, joined)
            except zlib.error:
                pass
        return starts, ids, joined, row[1], kept

    def file_lines(self, paths):
        """{path: lines} of the files of `paths` the store holds: each sentence's [line key, marks]
        (app/song_lines.file_lines), in the order of `file_tokens`' sentences — what a run reads to leave a show's songs
        out (analyzer.songs_left_out). One query a batch, only the small column: no sentence is decoded."""
        keys = {_norm(p): p for p in paths}
        out, wanted = {}, list(keys)
        for at in range(0, len(wanted), 500):
            batch = wanted[at:at + 500]
            rows = self.conn.execute(f"SELECT path, lines FROM files WHERE path IN ({','.join('?' * len(batch))})",
                                     batch).fetchall()
            for path, blob in rows:
                if blob is not None:                 # a row written before the column has none: not held
                    out[keys[path]] = _decode_tokens(blob)
        return out

    def file_stamps(self, paths):
        """{path: [mtime, size]} of the files of `paths` the store holds — what a work's kept songs are checked by
        (`songs_kept`): one query a batch, no blob read."""
        keys = {_norm(p): p for p in paths}
        out, wanted = {}, list(keys)
        for at in range(0, len(wanted), 500):
            batch = wanted[at:at + 500]
            for path, mtime, size in self.conn.execute(
                    f"SELECT path, mtime, size FROM files WHERE path IN ({','.join('?' * len(batch))})", batch):
                out[keys[path]] = [mtime, size]
        return out

    def songs_kept(self):
        """The songs a run left out, each work's kept until its files change (analyzer.song_sentences): {work:
        [digest, {path: [sentence number, ...]}]}, or {} (none kept, or unreadable)."""
        try:
            kept = json.loads(self.get_meta("songs_left_out") or "{}")
        except ValueError:
            return {}
        return kept if isinstance(kept, dict) else {}

    def keep_songs(self, kept):
        """Keep `kept` (`songs_kept`'s shape) — rolled back on a failure (a store locked by the indexer), so the run's
        connection is left with no transaction open."""
        try:
            self.set_meta("songs_left_out", json.dumps(kept, ensure_ascii=False, separators=(",", ":")))
        except Exception:
            self.conn.rollback()
            raise

    # -- the songs a run leaves out, out of the store's counts too (RARITY-SONGS) -- #
    def keep_song_counts(self, songs, settings=None, key=None):
        """`_count_songs` (below), but when `key` — analyzer.song_sentences' fingerprint of `songs`: every work's kept
        answer under its digest of its files' stamps — is the one the last count kept its shares for, under the same
        state and name tables, and the song files counted now are the ones holding a share (none set aside, brought
        back or left unreadable since), the shares stand as they are: no song file's names or tag is read (WARM-BACK:
        the check read every song file's row, its names and its tag — 11,440 files, ~0.6 s a Generate at lib20k). The
        mark goes before any count that may write, so it never names shares it didn't see."""
        mark = None
        if key is not None:
            state = self._songs_state(settings)
            names = _digest(_names_reads(self.names_tables())) if self.language in ("ja", "zh") else None
            mark = json.dumps([key, state, names], ensure_ascii=False, separators=(",", ":"))
            if self.get_meta("songs_key") == mark:
                paths, counted = [_norm(path) for path, numbers in songs.items() if numbers], set()
                for at in range(0, len(paths), 500):
                    batch = paths[at:at + 500]
                    counted.update(path for (path,) in self.conn.execute(
                        f"SELECT path FROM files WHERE counted = 1 AND path IN ({','.join('?' * len(batch))})", batch))
                if counted == {path for (path,) in self.conn.execute("SELECT path FROM songs")}:
                    self._songs_state_now = state
                    return
        if self.get_meta("songs_key") is not None:
            self._mark_songs(None)
        self._count_songs(songs, settings)
        if mark is not None:
            try:
                self._mark_songs(mark)
            except Exception:
                pass                                    # no mark: the next Generate checks every file, as before

    def _mark_songs(self, mark):
        """Meta songs_key set to `mark`, or gone (None); committed unless a caller's transaction is open."""
        own = not self.conn.in_transaction
        try:
            if mark is None:
                self.conn.execute("DELETE FROM meta WHERE key='songs_key'")
            else:
                self.conn.execute("INSERT INTO meta(key, value) VALUES('songs_key', ?) ON CONFLICT(key) DO UPDATE "
                                  "SET value=?", (mark, mark))
            if own:
                self.conn.commit()
        except Exception:
            if own:
                self.conn.rollback()
            raise

    def _count_songs(self, songs, settings=None):
        """Keep what the songs a run leaves out (`songs`: analyzer.song_sentences' {path: [sentence number, ...]})
        count in each counted file — their words, tokens, one-kanji pieces and set phrases, read as `file_tokens` reads
        them (the name tables applied) and counted as the aggregate counts them (a token with target-language
        characters) — so `word_counts`, `bound_counts`, `phrase_table` and `phrase_sums` count what the list counts
        while *Count song lyrics* is off: the Rarity readout, Automatic rarity and Generate's floor are one recipe again.
        A file's share is kept (the `songs` table) under its (mtime, size), its numbers and what the name tables make of
        its names (`_names_read_in`, asked again only when what the tables join moved), so a Generate reads again only
        a file whose songs or reading moved, and their sum (meta songs_counted) moves by those files alone. All of it is
        counted again when the tokenizer, a name switch, the phrase data or the schema changed. One transaction:
        rolled back on a failure (a store locked by the indexer) and raised. `settings`: the run's one read."""
        state = self._songs_state_now = self._songs_state(settings)
        reads = switches = names = None
        if self.language in ("ja", "zh"):
            reads, switches = _names_reads(self.names_tables()), _library_switches(self.language)
            names = _digest(reads)
        try:
            held_sum = json.loads(self.get_meta("songs_counted") or "{}")
        except ValueError:
            held_sum = {}
        if not isinstance(held_sum, dict):
            held_sum = {}                               # (not a sum this code wrote: counted again)
        same_state = held_sum.get("state") == state
        found = None
        if self.language == "ja" and phrase_rows_on(self.language, settings):
            from app import phrases
            found = phrases.load()
        # The phrase data or the matcher alone moved (the state's last two, `_songs_state`): each file's words, tokens
        # and one-kanji pieces stand as counted and only its set phrases are counted again — from the song lines that
        # hold one of the file's kept matches (the phrase re-find's): any other line gives a phrase nothing
        # (PHRASE-REFIND). A vocabulary with a gap (a damaged store) counts every share again, as before.
        last = held_sum.get("state")
        rephrase = (found is not None and not same_state and isinstance(last, list) and len(last) == len(state)
                    and last[:-2] == state[:-2] and _types_whole(self) is not None)
        held = {}
        if same_state or rephrase:
            held = {path: (mtime, size, tag) for path, mtime, size, tag in
                    self.conn.execute("SELECT path, mtime, size, tag FROM songs")}
        wanted = {_norm(path): sorted(numbers) for path, numbers in songs.items() if numbers}
        rows, keys = {}, list(wanted)
        for at in range(0, len(keys), 500):
            batch = keys[at:at + 500]
            for path, mtime, size, blob in self.conn.execute(
                    f"SELECT path, mtime, size, names FROM files WHERE counted = 1 AND path IN "
                    f"({','.join('?' * len(batch))})", batch):
                rows[path] = (mtime, size, blob)
        names_moved = held_sum.get("names") != names
        to_read = []                                    # (path, mtime, size, its tag or None: made as it is read, stands)
        for path, (mtime, size, blob) in rows.items():
            entry, tag = held.get(path), None
            if entry is not None and entry[:2] == (mtime, size):
                if not names_moved and _tag_numbers(entry[2]) == wanted[path]:
                    tag = entry[2]                      # read as it was: its share stands
                else:
                    read_in = _names_read_in(blob, reads, switches) if reads is not None and blob else None
                    tag = json.dumps([wanted[path], read_in], ensure_ascii=False, separators=(",", ":"))
                if tag == entry[2]:                     # (or the tables moved, but not what they make of this file)
                    if rephrase:
                        to_read.append((path, mtime, size, tag, True))
                    continue
            to_read.append((path, mtime, size, tag, False))
        # The set phrases the last index found, when there are files to read (a first count reads the library's
        # songs: one read of the kept matches, never a search of every song line).
        met = self.phrase_matches([path for path, *_rest in to_read]) if found is not None and to_read else {}
        write, fresh, lang, ones = [], _SongSum({}), {}, set()
        restated, uses = [], _SongSum({})                # (rephrase: the rows whose phrases alone move; every phrase use)
        named = reads is not None and any(switches)
        for at in range(0, len(to_read), _SONG_BATCH):  # a batch at a time: a library's song lines never held at once
            batch = to_read[at:at + _SONG_BATCH]
            again, whole = {}, {}
            for path, _mtime, _size, _tag, stands in batch:
                flat = met.get(path) if stands else None
                if flat is not None:                    # its phrases alone: the song lines holding a kept match
                    matched = set(flat[1][::4])
                    again[path] = [k for k in wanted[path] if k in matched]
                else:
                    whole[path] = wanted[path]
            phrased = self._song_shares(again, found, met, lang, ones, phrases_only=True) if again else {}
            whole.update({path: wanted[path] for path in again if path not in phrased})
            names_of = {path: None for path, _mtime, _size, tag, _stands in batch if tag is None} if named else None
            shares = self._song_shares(whole, found, met, lang, ones, names_of=names_of) if whole else {}
            for path, mtime, size, tag, _stands in batch:
                share = phrased.get(path)
                if share is not None:                   # its words as counted: its row's phrases alone rewritten
                    restated.append((_encode_counts(share[3]), path))
                    uses.add(share, 1)
                    continue
                share = shares.get(path)
                if share is None:
                    sentences = self.file_tokens(path)
                    if not sentences:
                        continue                        # its row can't be read: no share kept, its songs count
                    share = _sung_share([[text, None, tokens] for text, tokens in
                                         (sentences[n] for n in wanted[path] if n < len(sentences))],
                                        {}, lang, ones, found, None, None, self.language)
                if tag is None:                         # (its names decoded once: `_song_shares`' read of them)
                    blob = rows[path][2]
                    read_in = (_names_read_in(blob, reads, switches, (names_of or {}).get(path))
                               if reads is not None and blob else None)
                    tag = json.dumps([wanted[path], read_in], ensure_ascii=False, separators=(",", ":"))
                write.append((path, mtime, size, tag, share[1], _encode_counts(share[0]), _encode_counts(share[2]),
                              _encode_counts(share[3])))
                fresh.add(share, 1)
                if rephrase:
                    uses.add(([], 0, [], share[3]), 1)
        gone = [path for path in held if path not in rows]
        replaced = [w[0] for w in write if w[0] in held]
        if same_state and not write and not gone and not names_moved:
            return                                      # nothing moved since the last Generate: nothing written
        own = not self.conn.in_transaction
        try:
            if own:
                self.conn.execute("BEGIN IMMEDIATE")
            if same_state or rephrase:
                kept = _SongSum(held_sum)
                for path in gone + replaced:            # their old shares come off (O(what moved), never a re-sum)
                    row = self.conn.execute("SELECT total, counts, bound, phrases FROM songs WHERE path=?",
                                            (path,)).fetchone()
                    if row is not None:
                        kept.add(_song_share(row), -1)
                self.conn.executemany("DELETE FROM songs WHERE path=?", [(path,) for path in gone])
            else:
                kept = _SongSum({})
                self.conn.execute("DELETE FROM songs")
            self.conn.executemany("INSERT OR REPLACE INTO songs(path, mtime, size, tag, total, counts, bound, phrases) "
                                  "VALUES(?,?,?,?,?,?,?,?)", write)
            self.conn.executemany("UPDATE songs SET phrases=? WHERE path=?", restated)
            kept.merge(fresh)
            if rephrase:                                # every file's phrases counted again: their sum made anew, in
                kept.uses, kept.taken = uses.uses, uses.taken   # the files' order (as a count of every share sums them)
            value = json.dumps(kept.value(state, names), ensure_ascii=False, separators=(",", ":"))
            self.conn.execute("INSERT INTO meta(key, value) VALUES('songs_counted', ?) ON CONFLICT(key) DO UPDATE "
                              "SET value=?", (value, value))
            if own:
                self.conn.commit()
        except Exception:
            if own:                                     # (a caller's own transaction is the caller's to end)
                self.conn.rollback()
            raise

    def _songs_state(self, settings=None):
        """What every song share is counted under: the share's form, the schema, the tokenizer's identity and,
        Japanese, the name switches, the phrase data and its switch (`settings`: a run's one read) — never
        ENGINE_REVISION: a share is the store's own counting of the lines (its tokens, `bound` pieces and language test,
        which SCHEMA_VERSION moves with), so a bump for another rule counts no song line again (RARITY-SONGS 2)."""
        state = [_SONG_SHARES, SCHEMA_VERSION, self.get_meta("build_sig")]
        if self.language == "zh":
            state += [list(_library_switches(self.language))]     # the Chinese names layer (app/names.py § Chinese)
        if self.language == "ja":
            on = phrase_rows_on(self.language, settings)
            state += [list(_library_switches(self.language)), on]
            if on:                                      # (off: the phrase data is never read, as the run reads none)
                from app import phrase_data, phrases
                state += [phrase_data.REVISION, phrases.MATCHER_VERSION]
        return state

    def _songs_share(self, settings=None):
        """What the songs the last Generate left out count in the files still counted at its stamps (`_SongSum`), or
        None: the songs are counted (Settings' *Count song lyrics* on, or the run said so: `songs_out`), none were
        kept, or they were kept under another tokenizer, name switch, phrase data or schema (`_songs_state`). A file
        changed, set aside or gone since keeps its songs in the counts until the next Generate keeps it again."""
        try:
            out = self.songs_out if self.songs_out is not None else not songs_counted(settings)
            if not out:
                return None
            # the store as of this read: another connection's commit moves data_version, this one's total_changes
            seen = (self.conn.execute("PRAGMA data_version").fetchone()[0], self.conn.total_changes)
            if self._songs_read is None or self._songs_read[0] != seen:
                raw = self.get_meta("songs_counted")
                held = json.loads(raw) if raw else None
                share = None
                if isinstance(held, dict):
                    share = _SongSum(held)
                    for row in self.conn.execute(
                            "SELECT s.total, s.counts, s.bound, s.phrases FROM songs s LEFT JOIN files f ON "
                            "f.path = s.path WHERE f.path IS NULL OR f.counted != 1 OR f.mtime IS NOT s.mtime "
                            "OR f.size IS NOT s.size"):
                        share.add(_song_share(row), -1)
                self._songs_read = (seen, held, share)  # (read once a store state: the readout asks three times)
            _seen, held, share = self._songs_read
            if share is None:
                return None
            state = self._songs_state_now if self.songs_out is not None else None
            if held.get("state") != (state or self._songs_state(settings)):
                return None
            return share
        except Exception:
            return None

    # -- the library's name tables (app/names.py) ---------------------------- #
    def names_tables(self):
        """The name tables the last index computed, or None (none yet, or not a Japanese store). Parsed again only when
        the stored text changes (`_tables_read`): a Generate asked six times a run — the phrase basis twice, the run's
        own tables, the known-words key, the cached files (STORE-KEY 2). The same dict each call: read it, never change
        it."""
        try:
            raw = self.get_meta("names_tables") or "null"
            kept = getattr(self, "_tables_read", None)       # (a reader made with `Store.__new__` has none)
            if kept is None or kept[0] != raw:
                kept = self._tables_read = (raw, json.loads(raw))
            return kept[1]
        except Exception:
            return None

    def names_words(self):
        """The library's names the last index found (`names.name_words`, stored beside the tables: Ignore names), as a
        tuple — () before the first index, None when the store can't be read (closed, damaged). Parsed again only when the stored text changes (`_words_read`): with Ignore
        names on, every ignore set a caller holding this store reads asks (STORE-KEY 3: Connect at each card, the
        Rarity slider at each refresh), and the list is the library's every name."""
        try:
            raw = self.get_meta("names_words") or "null"
            kept = getattr(self, "_words_read", None)        # (a reader made with `Store.__new__` has none)
            if kept is None or kept[0] != raw:
                words = json.loads(raw)
                kept = self._words_read = (raw, tuple(str(word) for word in words if word)
                                           if isinstance(words, list) else ())
            return kept[1]
        except Exception:
            return None

    def _update_names_tables(self, cur, build_signature=None):
        """Compute the library's name tables from every file's recorded candidates (and the last tables, for the
        flip guard) and store them, with the library's names (`names.name_words`, for Ignore names) — after a
        reconcile changed something. `build_signature`: the tokenizer identity the files were just
        read with (reconcile's), for `_names_adjust`'s per-file memory."""
        from app import analyzer, names
        row = cur.execute("SELECT value FROM meta WHERE key='names_tables'").fetchone()
        try:
            previous = json.loads(row[0]) if row else None
        except Exception:
            previous = None
        # In the table's own order (rowid, as a scan reads it): the tables and the adjustments sum the files in it. The
        # tables (and the names) from the evidence — counted and set-aside files (W-1: a stone never changes what a word
        # is); the adjustment to the running totals from the counted files alone, as the totals hold them.
        rows = cur.execute(f"SELECT path, mtime, size, names, counted FROM files WHERE names IS NOT NULL AND "
                           f"{_EVIDENCE} ORDER BY rowid").fetchall()
        records = [_decode_counts(row[3]) for row in rows]
        if self.language == "zh":
            # Chinese (app/names.py § Chinese): the show's names and terms; the names Ignore names hides are read off
            # the vocabulary (one pass, set lookups), never off the table's joins.
            tables = names.zh_tables(records, previous)
            words = names.zh_name_words([row[0] for row in cur.execute("SELECT DISTINCT lemma FROM types")], tables)
        else:
            tables = names.compute_tables(records, previous, analyzer._sanitize_term)
            words = None
        counted = [i for i, row in enumerate(rows) if row[4] == 1]
        adjust = self._names_adjust(cur, tables, [rows[i][:4] for i in counted], [records[i] for i in counted],
                                    build_signature)
        if words is None:
            words = names.name_words(records, tables, analyzer._sanitize_term)
        for key, value in (("names_tables", tables), ("names_adjust", adjust), ("names_words", words)):
            value = json.dumps(value, ensure_ascii=False)
            cur.execute("INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=?",
                        (key, value, value))
        self._names = None

    def _names_adjust(self, cur, tables, files, records, build_signature=None):
        """What the name tables change in the running totals, for each way the three switches can be set. The
        aggregate counts each file as it reads alone; the list counts its cached tokens with the tables applied
        (file_tokens) — so the Rarity slider's numbers, and the band automatic rarity picks from them, must add each
        joined name and take away its pieces, counted as the aggregate counts (a token with target-language
        characters) — and the one-kanji words a join makes or unmakes pieces of something else (`bound`: 斬 + 魄 + 刀
        joined as a term are no pieces any more; a word beside them no longer stands glued to them). {"111" | "110" |
        … | "001" (recurring, kanji, terms): {"counts": [[lemma, reading, delta], ...], "total": delta, "bound":
        [[lemma, reading, delta], ...]}}.

        `files` ((path, mtime, size, names blob), in the table's order) and their decoded `records`. Each file's
        share is remembered (meta names_adjust_files) with what decides it — the file as read ((mtime, size), under
        the same tokenizer identity and engine) and what the tables make of its name candidates (`_names_held`) — so
        a change reads again only the files it touched or whose names the tables now read otherwise; every file's
        share is then summed in the table's order, exactly as one pass over every file sums them."""
        from app import analyzer
        if not tables:
            return {}
        spellings = {kind: set(table) for kind, table in tables.items() if isinstance(table, dict)}
        terms = spellings.get("w", ())
        combos = [(f"{r:d}{k:d}{t:d}", (bool(r), bool(k), bool(t)))
                  for r in (1, 0) for k in (1, 0) for t in (1, 0) if r or k or t]
        if self.language == "zh":       # Chinese's one table sits in the terms place (`_library_switches`)
            combos = [(combo, switches) for combo, switches in combos if combo == "001"]
        deltas = {combo: [Counter(), 0, Counter()] for combo, _switches in combos}
        if build_signature is None:
            row = cur.execute("SELECT value FROM meta WHERE key='build_sig'").fetchone()
            build_signature = row[0] if row else None
        state = [_NAMES_SHARES, SCHEMA_VERSION, analyzer.ENGINE_REVISION, build_signature]
        row = cur.execute("SELECT value FROM meta WHERE key='names_adjust_files'").fetchone()
        try:
            kept = json.loads(row[0]) if row else {}
            kept = kept.get("files", {}) if kept.get("state") == state else {}
        except (ValueError, AttributeError):
            kept = {}
        reads = _names_reads(tables)
        shares = {}
        for (path, mtime, size, _blob), record in zip(files, records):
            spans = record.get("s", [])
            if not any(span[6] in spellings.get(span[5], ()) or (span[5] == "w" and _holds_a_term(span[6], terms))
                       for span in spans):
                continue                                # no joined name here: nothing to decode
            held = _names_held(spans, reads, (True, True, True))
            entry = kept.get(path)
            if entry is None or entry[0] != mtime or entry[1] != size or entry[2] != held:
                stored = cur.execute("SELECT texts, ids FROM files WHERE path=?", (path,)).fetchone()
                entry = [mtime, size, held, self._names_share(self._stored(*stored, cur=cur), spans, tables, combos)]
            shares[path] = entry
            for combo, (counts, total, pieces) in entry[3].items():
                delta = deltas[combo]
                for lemma, reading, n in counts:
                    delta[0][(lemma, reading)] += n
                delta[1] += total
                for lemma, reading, n in pieces:
                    delta[2][(lemma, reading)] += n
        value = json.dumps({"state": state, "files": shares}, ensure_ascii=False, separators=(",", ":"))
        cur.execute("INSERT INTO meta(key, value) VALUES('names_adjust_files', ?) ON CONFLICT(key) DO UPDATE SET value=?",
                    (value, value))
        return {combo: {"counts": [[l, r, n] for (l, r), n in counts.items() if n], "total": total,
                        "bound": [[l, r, n] for (l, r), n in pieces.items() if n]}
                for combo, (counts, total, pieces) in deltas.items()}

    def _names_share(self, sentences, spans, tables, combos):
        """One file's share of `_names_adjust`, for each switch combination: {combo: [[[lemma, reading, delta], ...],
        total delta, [[lemma, reading, delta], ...] (bound)]} — every word it touches, in the order first touched, a
        delta that nets to nothing included: summed file by file in the table's order, the words come in the order a
        single pass meets them."""
        from app import analyzer, names
        has_lang = analyzer.has_target_language
        share = {}
        alone = {}                                      # sentence -> its pieces as the file reads alone (every combo's)
        for combo, switches in combos:
            counts, total, bound = Counter(), 0, Counter()
            cuts = {}                                   # sentence -> its joins, in order
            for s, a, b, token in names.chosen(sentences, spans, tables, *switches):
                cuts.setdefault(s, []).append((a, b, token))
                joined = [(token, 1)] + [(piece, -1) for piece in sentences[s][1][a:b]]
                for (lemma, reading, surface, *_rest), sign in joined:
                    if has_lang(lemma, self.language) or has_lang(surface, self.language):
                        counts[(lemma, reading)] += sign
                        total += sign
            # A join takes its pieces away and gives each word beside it a new neighbour; no other word's place
            # changes, so only those are asked again (a word's piece-ness is decided by its neighbours). Chinese keeps
            # every word: no pieces.
            for s, joins in (cuts.items() if self.language == "ja" else ()):
                text, tokens = sentences[s]
                pieces = alone.get(s)
                if pieces is None:
                    pieces = alone[s] = analyzer.bound_uses(text, tokens)
                joined, gone, beside, shift = list(tokens), set(), set(), 0
                for a, b, _token in joins:
                    gone.update(range(max(a - 1, 0), min(b + 1, len(tokens))))
                    if a:
                        beside.add(a - 1 - shift)
                    if b < len(tokens):
                        beside.add(a - shift + 1)
                    shift += b - a - 1
                for a, b, token in reversed(joins):
                    joined[a:b] = [token]
                for i in gone & pieces:
                    bound[(tokens[i][0], tokens[i][1])] -= 1
                for i in analyzer.bound_uses(text, joined, only=sorted(beside)):
                    bound[(joined[i][0], joined[i][1])] += 1
            share[combo] = [[[l, r, n] for (l, r), n in counts.items()], total,
                            [[l, r, n] for (l, r), n in bound.items()]]
        return share

    def _names_entry(self):
        """What the name tables change with the switches set now (`_names_adjust`, one switch combination) — {} when all
        are off or before the first index (Chinese's one table sits in the terms place). Parsed once while the stored
        value stays the same: a slider
        refresh reads it twice (`word_counts`, `bound_counts`)."""
        combo = "".join("1" if on else "0" for on in _library_switches(self.language))
        if "1" not in combo:
            return {}
        try:
            raw = self.get_meta("names_adjust") or "{}"
            if self._adjust is None or self._adjust[0] != raw:
                self._adjust = (raw, json.loads(raw))
            return self._adjust[1].get(combo) or {}
        except Exception:
            return {}

    def _names_adjustment(self):
        """({(lemma, reading): delta}, total delta) that the name tables make with the switches set now — ({}, 0) when
        all are off or before the first index."""
        try:
            entry = self._names_entry()
            return {(l, r): n for l, r, n in entry.get("counts", ())}, int(entry.get("total", 0))
        except Exception:
            return {}, 0

    def _names_bound(self):
        """{(lemma, reading): delta} — how the name tables' joins change the one-kanji words' uses as pieces of
        something else, with the switches set now ({} as `_names_adjustment`)."""
        try:
            return {(l, r): n for l, r, n in self._names_entry().get("bound", ())}
        except Exception:
            return {}

    # -- meta key/value (run-signature, known-words cache) ------------------- #
    def get_meta(self, key, default=None):
        r = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return r[0] if r else default

    def set_meta(self, key, value):
        self.conn.execute(
            "INSERT INTO meta(key, value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=?",
            (key, value, value))
        self.conn.commit()

    # -- known-words cache (skip re-tokenizing known terms every run) -------- #
    def known_suffix(self, settings=None):
        """What else decides how a Japanese known word reads, as the text `_known_key` adds to a signature: the names
        switches and the library's name tables (a known name is one word only with them), and the phrases and pronouns
        switches (a known 予想通り or 何様 is one word or two) — so any change reads the known words again. The switches
        are read fresh, as the build signature's are: the dashboard's check must see a change as the indexer it
        launches will. Each call reads settings.json and parses the name tables' blob, so a miss works it out once and
        hands it to every step (`suffix=`: the lookup, the per-term cache, the write — STORE-KEY). Chinese: the
        names layer's table stamp while logic.names_zh_terms is on, else "".
        `settings`: the caller's fresh read (a run's one, Connect's and Junban's at their start: ONE-READ), read
        instead of the file."""
        if self.language not in ("ja", "zh"):
            return ""
        try:
            from app import settings_manager
            logic = settings_manager.loaded(settings)["logic"]
        except Exception:
            return ""
        reading = f"|reading={KNOWN_READING}"
        if self.language == "zh":
            # The Chinese names layer (app/names.py § Chinese): a known word is read with the table, while it's on.
            stamp = (self.names_tables() or {}).get("stamp") if logic.get("names_zh_terms", True) else None
            return f"{reading}|names=1:{stamp}" if stamp is not None else reading
        suffix = reading
        switches = [bool(logic.get(k, True))
                    for k in ("names_katakana", "names_recurring", "names_kanji", "names_work_terms")]
        stamp = (self.names_tables() or {}).get("stamp") if any(switches[1:]) else None
        if switches != [True] * 4 or stamp is not None:
            suffix = f"{suffix}|names={''.join('1' if s else '0' for s in switches)}:{stamp}"
        for key in ("phrases_and_titles", "pronoun_bases"):
            if not logic.get(key, True):
                suffix = f"{suffix}|{key}=off"
        # Idioms and set phrases on the list: a known phrase is also known as its lemmas joined, and a known sentence's
        # phrases are known — the phrases' own, found by their finder, so the phrase data's revision and the finder's
        # version too (analyzer.load_known_words).
        if not logic.get("phrase_rows", True):
            return suffix
        try:
            from app import phrase_data, phrases
            return f"{suffix}|phrase_rows={phrase_data.REVISION}/{phrases.MATCHER_VERSION}"
        except Exception:
            return f"{suffix}|phrase_rows=on"

    def _known_key(self, signature, suffix=None):
        """`signature` with `known_suffix` (worked out here when the caller hasn't)."""
        if not signature:
            return signature
        return signature + (self.known_suffix() if suffix is None else suffix)

    def get_cached_known(self, signature, suffix=None):
        """Return (known_tuples, known_lemmas) if the cache matches `signature`, else None.
        `signature` encodes KnownWord.json's (exists, mtime, size) — so any edit/delete/add misses. `suffix`: the
        caller's `known_suffix`, worked out once for its whole miss.

        Parsed again only when the cached values change (`_KNOWN_READ`): every Rarity slider refresh, and the
        dashboard's check before launching the indexer, asked — each caller gets sets of its own."""
        signature = self._known_key(signature, suffix)
        if not signature or self.get_meta("known_sig") != signature:
            return None
        try:
            raw = (self.get_meta("known_tuples") or "[]", self.get_meta("known_lemmas") or "[]")
            kept = _KNOWN_READ[0]
            if kept is None or kept[0] != raw:
                kept = _KNOWN_READ[0] = (raw, {(l, r) for l, r in json.loads(raw[0])}, set(json.loads(raw[1])))
            return set(kept[1]), set(kept[2])
        except Exception:
            return None

    def _terms_key(self, script, suffix=None):
        """What decides how one known term reads, but the term (G8): the language, the script, the tokenizer's identity
        (`build_sig`) and the known words' own switches and tables (`_known_key`) — any change reads every term again."""
        return self._known_key(json.dumps(["terms", self.language, script, self.get_meta("build_sig")]), suffix)

    def known_terms(self, script="asis", suffix=None):
        """{term: (its (lemma, reading)s, its lemmas)}: each known term as the last normalization read it, while what
        decides how a term reads is unchanged (`_terms_key`) — else {} (`analyzer.load_known_words` reads them all)."""
        raw = self.get_meta("known_terms")
        try:
            key, terms = self._unpacked_terms(raw) if raw else (None, {})
        except Exception:
            return {}
        if not raw or key != self._terms_key(script, suffix):
            return {}
        return {term: (set(tuples), set(lemmas)) for term, (tuples, lemmas) in terms.items()}

    @staticmethod
    def _unpacked_terms(raw):
        """(its key, {term: (its (lemma, reading)s, its lemmas)}) of the per-term cache as `_known_terms_value` packed
        it. Tuples: a look keeps them (`kept_terms`), and Python's collector walks a set at each full collection, the
        window's thread waiting (12,000 terms' sets: 9 ms), but a tuple of texts only once."""
        key, terms = json.loads(zlib.decompress(raw if isinstance(raw, bytes) else bytes.fromhex(raw)))
        return key, {term: (tuple(map(tuple, tuples)), tuple(lemmas)) for term, tuples, lemmas in terms}

    def kept_terms(self, script="asis", suffix=None):
        """(`known_terms`, the packed value they came from) for a look (`preview_known`), unpacked again only when that
        value changes (`_TERMS_READ`): a burst of ✓ asks at each read. Shared by every caller: read, never changed."""
        raw = self.get_meta("known_terms")
        if not raw:
            return {}, None
        kept = _TERMS_READ[0]
        if kept is None or kept[0] != raw:
            kept = _TERMS_READ[0] = (raw, *self._unpacked_terms(raw))
        return (kept[2], kept[0]) if kept[1] == self._terms_key(script, suffix) else ({}, None)

    def _known_terms_value(self, script, terms, suffix=None):
        """The per-term cache as `meta.known_terms` holds it: its key and the terms, JSON, zlib, hex text."""
        return zlib.compress(json.dumps([self._terms_key(script, suffix),
                                         [[term, [list(t) for t in tuples], list(lemmas)]
                                          for term, (tuples, lemmas) in terms.items()]],
                                        ensure_ascii=False).encode("utf-8"), _BLOB_LEVEL).hex()

    def set_known_terms(self, script, terms, suffix=None):
        self._put_meta((("known_terms", self._known_terms_value(script, terms, suffix)),))

    def set_cached_known(self, signature, known_tuples, known_lemmas, suffix=None, terms=None, script="asis",
                         ignored=None, figure=None):
        """Keep a normalization for `signature` — and, given `terms`, the per-term cache with it, in the same
        transaction (one commit a miss; `suffix`: the miss's own `known_suffix`). `ignored`: (the file's own
        `known_signature`, its IGNORED dictForms) from the miss's one parse, kept beside them (`cached_ignored`).
        `figure`: (the file's own `known_signature`, `anki_sync.figure_record`'s record) from the same read, kept
        beside them (`cached_figure`: the known-words figure's sentence words, KNOWN-COUNT)."""
        if suffix is None:
            suffix = self.known_suffix()
        rows = [("known_sig", self._known_key(signature, suffix)),
                ("known_tuples", json.dumps([list(t) for t in known_tuples], ensure_ascii=False)),
                ("known_lemmas", json.dumps(list(known_lemmas), ensure_ascii=False))]
        if terms is not None:
            rows.append(("known_terms", self._known_terms_value(script, terms, suffix)))
        if ignored is not None:
            rows.append(self._ignored_row(ignored))
        if figure is not None:
            rows.append(("known_figure", json.dumps(list(figure), ensure_ascii=False)))
        self._put_meta(rows)

    def cached_figure(self, file_signature=None):
        """(the record, fresh) the last read of the known words left for the figure (`set_cached_known(figure=)`;
        `anki_sync.figure_record`): `fresh` while KnownWord.json is the file it read (`file_signature`, its
        `known_signature` now). A stale record still answers — the figure stays near until the indexer reads the file
        again (tier 2), never 0 for a moment. None: a store from before the row, or one that can't be read."""
        try:
            raw = self.get_meta("known_figure")
        except Exception:
            return None
        return _figure_row(raw, lambda: file_signature)

    @staticmethod
    def _ignored_row(ignored):
        return "known_ignored", json.dumps([ignored[0], list(ignored[1])], ensure_ascii=False)

    def set_cached_ignored(self, ignored):
        """Keep (the file's `known_signature`, its IGNORED dictForms) alone: a cache hit whose store had no row yet (a
        store from before it) writes it once, from the ignore set's one parse, so the next hit parses none."""
        self._put_meta((self._ignored_row(ignored),))

    def cached_ignored(self, file_signature):
        """KnownWord.json's IGNORED dictForms as the last miss parsed them (`set_cached_known(ignored=)`), while the file
        is the one it parsed (`file_signature`: its `known_signature` now) — so a Generate whose known words hit their
        cache parses the file for none of them (ONE-READ 4) — else None (another file, a store from before the row)."""
        try:
            raw = self.get_meta("known_ignored")
            if not raw:
                return None
            signature, entries = json.loads(raw)
        except Exception:
            return None
        if signature != file_signature or not isinstance(entries, list):
            return None
        return [str(e) for e in entries]

    def _put_meta(self, rows):
        """`rows` ((key, value)s) into meta in one transaction."""
        cur = self.conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        try:
            for k, v in rows:
                cur.execute("INSERT INTO meta(key, value) VALUES(?,?) "
                            "ON CONFLICT(key) DO UPDATE SET value=?", (k, v, v))
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def _listed(self, files, kept, flags, forgotten=None, aside=None):
        """The lists as reconcile reads them: (counted, aside, kept, forgotten), the first three {key: path} in their
        lists' order. A path in two lists is counted, else aside. Kept: `kept`, then every kept row the store holds
        (`flags`: key -> its class, KEPT / COUNTED / ASIDE) that no list names — a kept row never goes because a list
        left it out — except the `forgotten` ones (the user's *forget its sentences*), which go with their kept text: a
        set of keys, never one a list names. Aside: `aside`, and with `aside` None (a caller that knows only the run's
        list) every aside row the store holds that no list names — it stays aside, as a kept row stays kept."""
        counted = {_norm(p): p for p in files}
        put = {}
        for p in aside or ():
            key = _norm(p)
            if key not in counted:
                put.setdefault(key, p)
        held = {}
        for p in kept or ():
            key = _norm(p)
            if key not in counted and key not in put:
                held.setdefault(key, p)
        gone = {_norm(p) for p in forgotten or ()} - set(counted) - set(put) - set(held)
        for key, flag in flags.items():
            if key in counted or key in put or key in held or key in gone:
                continue
            if flag == KEPT:
                held[key] = key
            elif flag == ASIDE and aside is None:
                put[key] = key
        return counted, put, held, gone

    def needs_reconcile(self, files, kept=None, elsewhere=None, forgotten=None, data_dir=None, aside=None,
                        moved=None):
        """Cheap disk-vs-store delta check (stat only, NO tokenizer) — for a GUI pre-gate. `kept`, `elsewhere`,
        `forgotten`, `data_dir` and `aside` as `reconcile` takes them; `moved` changes nothing here (a moved file's
        old row is one no list names: work, re-keyed by the reconcile). A listed file gone from the disk keeps its row as
        it is, so it is a change only when its flag moved, when the store lacks it and its file is elsewhere (a removed
        item's, in the trash), or when its text isn't kept yet (the reconcile keeps it at once: a missing item's only
        sentences never wait for an unrelated change)."""
        rows = {r[0]: (r[1], r[2], r[3]) for r in self.conn.execute(f"SELECT path, mtime, size, {_STATE} FROM files")}
        counted, put, held, _gone = self._listed(files, kept, {key: row[2] for key, row in rows.items()}, forgotten,
                                                 aside)
        if any(key not in counted and key not in put and key not in held for key in rows):
            return True
        others = {_norm(p): where for p, where in (elsewhere or {}).items()}
        missing = []                        # rows whose file is gone, unchanged otherwise: is their text kept?
        signatures = _signatures([*counted.values(), *put.values(), *held.values()])
        for listed, flag in ((counted, COUNTED), (put, ASIDE), (held, KEPT)):
            for key, realpath in listed.items():
                row = rows.get(key)
                signature = signatures[realpath]
                if signature is None:
                    if (row is None and key in others and os.path.exists(others[key])) or (
                            row is not None and row[2] != flag):
                        return True
                    if row is not None:
                        missing.append(key)
                    continue
                if row is None or row[:2] != signature or row[2] != flag:
                    return True
        if missing:
            try:
                return len(self._kept_text(data_dir).has(missing)) < len(missing)
            except Exception:
                return True                 # can't tell: the reconcile looks
        return False

    def unread_files(self, files, kept=None, forgotten=None, aside=None, **_more):
        """How many listed files a reconcile would tokenize (new or changed): stat only, as `needs_reconcile`."""
        rows = {r[0]: (r[1], r[2], r[3]) for r in self.conn.execute(f"SELECT path, mtime, size, {_STATE} FROM files")}
        counted, put, held, _gone = self._listed(files, kept, {key: row[2] for key, row in rows.items()}, forgotten,
                                                 aside)
        listed = {**counted, **put, **held}
        signatures = _signatures(listed.values())
        return sum(1 for key, path in listed.items() if signatures[path] is not None
                   and (key not in rows or rows[key][:2] != signatures[path]))

    # -- reconcile (delta, one transaction) ---------------------------------- #
    def _apply(self, cur, counts, table="aggregate"):
        cur.executemany(
            f"INSERT INTO {table}(lemma, reading, count) VALUES(?,?,?) "
            "ON CONFLICT(lemma, reading) DO UPDATE SET count = count + ?",
            [(*split_key(key), n, n) for key, n in counts.items()],
        )

    def _kept_text(self, data_dir=None):
        """The library's kept text (`_KeptText`, `kept_text_path`), keyed relative to the data folder (default the
        language's)."""
        if data_dir is None:
            from app.path_utils import get_data_path
            data_dir = get_data_path(self.language)
        return _KeptText(kept_text_path(self.language, data_dir), data_dir)

    def reconcile(self, files, tokenize_file, build_signature=None, workers=None, kept=None, elsewhere=None,
                  data_dir=None, forgotten=None, aside=None, moved=None, progress=None, settings=None):
        """Bring the store in sync with the on-disk `files`, re-tokenizing ONLY changed/new files.

        tokenize_file(path) -> {"sentences": [...], "counts": Counter} (Japanese: and "names", the file's
        name candidates, and "bound", its one-kanji words' uses as pieces of something else). Sequences are
        cached (for Generate reuse); counts maintain the aggregate, and "bound" the bound table; after
        a change the library's name tables are computed again. Runs in a single BEGIN IMMEDIATE
        transaction (atomic; serialized against other writers).

        `build_signature` (optional) fingerprints the TOKENIZER IDENTITY (e.g. the Chinese `script`
        conversion). Reconcile keys "unchanged" on (mtime, size) only, so a tokenizer-config
        change wouldn't otherwise refresh cached tokens. If the stored signature differs, every
        cached tokenization is stale -> drop it all and rebuild. (Callers MUST pass a CONSISTENT
        signature — the analyzer and the background indexer both derive it from the same setting —
        or the store would thrash, each rebuilding what the other just wrote.)

        `workers`: how many processes tokenize the changed files (W1.3, `pool_workers`): None decides — the tokenizing
        pool in the indexer only (the process holding the `indexer` lock), one process everywhere else; 0 or 1, one
        process. Every file's tokens are the same either way, and this process alone writes the store, file by file in
        the files' order.

        Counted and kept (module docstring): `files` is the counted list, `kept` the kept one — tokenized and cached,
        never summed; a path in both is counted, and a file moving between them moves its counts, never re-tokenized.
        A kept row neither list names stays kept, its text too (`kept` None: a caller that knows only the run's list —
        Generate, the sentence dictionary); a counted row neither list names goes, as ever. `forgotten`: the paths
        whose sentences the user forgot (*This file is junk*) — their rows and kept text go, unless a list names them.
        `elsewhere`: {listed path: where its file is now} (a removed item's, in the trash). `data_dir`: what the kept
        text is keyed relative to (default the language's data folder). A listed file gone from the disk keeps its row
        as it is. `aside` (W-1): the set-aside list — tokenized in the pool as the counted list is, its text kept as a
        kept file's (W-1b: Finished is set aside, and its files are the ones most often deleted), never summed, the
        name tables' evidence; a file moving to or from it moves its counts (or none, from kept), never re-tokenized.
        An aside row no list names stays aside with `aside` None, and goes, as a counted row does, when the caller
        names the list.

        `progress(done, total)` (Mado-O, setup's load screen): after each file tokenized, of the files that need it —
        nothing else about the run changes.

        Before anything is deleted or wiped, the text of every kept or set-aside file and of every counted file gone
        from the disk is kept (`_KeptText`, its own file, written first): read from its file (or `elsewhere`), else —
        the file gone — rebuilt from its cached sentences. A wipe reads such a file back in from it
        (`tokenize_file.tokenize_text`). A listed file the store lacks takes the row of a leaving one — or of a kept
        row no list names whose file is gone — when they are the only two with that name, size and modified time (the
        file moved, 9a): re-keyed with its kept text, never re-tokenized. Two or more alike: each read as it is.
        `moved` (D7a): the library store's move notes, (old, old size, old mtime_ns, new, size, mtime_ns) — a renamed
        file the name can't match takes the row of its old path when that path is leaving, the new one has no row, the
        row is the old file's (its size and time) and the new file is still the note's; else it is read as it is (a
        stale note is harmless).
        """
        read = getattr(tokenize_file, "read_text", None)
        from_text = getattr(tokenize_file, "tokenize_text", None)
        texts = self._kept_text(data_dir)
        cur = self.conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        # what the counted (or set-aside) files hold changed: the name tables and the set phrases are read again
        changed = False
        try:
            # "counted": the file's class (KEPT / COUNTED / ASIDE, `_STATE`)
            # Read from `files_head` alone (G2): a file's counts and bound only when it changed, leaves or moves class
            # (`blobs`) — the whole store's blobs were read to reach these flags (20k: 13 s cold).
            existing = {
                r[0]: {"mtime": r[1], "size": r[2], "total": r[3], "counted": r[4]}
                for r in cur.execute(f"SELECT path, mtime, size, total, {_STATE} FROM files")
            }

            def blobs(key):
                """(counts, bound) of a file the store holds, decoded, read by its path."""
                found = cur.execute("SELECT counts, bound FROM files WHERE path=?", (key,)).fetchone()
                return (_decode_counts(found[0]), _decode_counts(found[1])) if found else ({}, {})
            current, put, held, gone = self._listed(files, kept, {key: row["counted"] for key, row in existing.items()},
                                                    forgotten, aside)
            listed = dict(current)
            listed.update(put)
            listed.update(held)
            others = {_norm(p): where for p, where in (elsewhere or {}).items()}
            # (None: gone, or vanished between listing and stat — its row stays as it is)
            found = _signatures(listed.values())
            signatures = {key: found[realpath] for key, realpath in listed.items()}
            wipe, stored = False, cur.execute("SELECT value FROM meta WHERE key='build_sig'").fetchone()
            if build_signature is not None:
                wipe = stored is not None and stored[0] != build_signature   # tokenizer identity changed -> full rebuild

            # The file moved (9a): a listed file the store lacks takes the row of a leaving one (or of a kept row no list
            # names, its file gone) — one to one, by name, size and modified time; its key changed, nothing else, and its
            # kept text follows.
            leaving = {key: None for key in existing if key not in listed}
            named = {_norm(p) for p in kept or ()}
            orphans = [key for key in held if key not in named and signatures[key] is None]
            if leaving or orphans:
                pairs = _noted_moves(moved, leaving, existing, signatures, listed)    # D7a: the library store's proof
                taken = {k for pair in pairs for k in pair}
                olds, news = {}, {}
                for key in list(leaving) + orphans:
                    row = existing[key]
                    if key not in taken:
                        olds.setdefault((os.path.basename(key), row["mtime"], row["size"]), []).append(key)
                for key, signature in signatures.items():
                    if signature is not None and key not in existing and key not in taken:
                        news.setdefault((os.path.basename(key), *signature), []).append(key)
                pairs += [(olds[same][0], key) for same, (key,) in ((same, keys) for same, keys in news.items()
                                                                     if len(keys) == 1) if len(olds.get(same, ())) == 1]
                for old, key in pairs:
                    cur.execute("UPDATE files SET path=? WHERE path=?", (key, old))
                    cur.execute("DELETE FROM sieves WHERE path=?", (key,))
                    cur.execute("UPDATE sieves SET path=? WHERE path=?", (key, old))
                    existing[key] = existing.pop(old)
                    if existing[key]["counted"]:
                        changed = True              # the phrase table and matches follow the new path
                    leaving.pop(old, None)
                    if old in held:
                        del held[old], listed[old], signatures[old]
                    texts.rekey(old, key)

            # Kept text first — before anything below is deleted or wiped: each kept or set-aside file, and each
            # counted file gone from the disk, whose row the store holds and whose text isn't kept yet (one rebuilt from
            # cached sentences is read again once its file can be read). And each row about to leave whose file is gone
            # from the disk, unless the user forgot it: a caller that can't see the library's missing items (the
            # sentence dictionary before its list was read, Generate without the library store) or a removed item met
            # before the indexer keeps it never takes its only sentences with it — a later list naming it reads it back
            # from them.
            lost = [key for key in leaving if key not in gone and not os.path.exists(key)]
            have = texts.held(stamps=True) if (held or put or lost or None in signatures.values()) else {}
            keep_now = {}
            for key in listed:
                signature, row = signatures[key], existing.get(key)
                if row is None or (key in current and signature is not None):
                    continue
                if signature is not None and (wipe or (row["mtime"], row["size"]) != signature):
                    continue                                # read from its file below, its text kept then
                source = listed[key] if signature is not None else others.get(key)
                # Kept already, for this row's file (its (mtime, size)): kept again only when it was rebuilt and its
                # file can be read now. Kept for an older file (it came back changed, then went again): kept anew.
                if key in have and have[key][1:] == (row["mtime"], row["size"]) and not (
                        have[key][0] and read is not None and source and os.path.exists(source)):
                    continue
                _keep_batched(texts, keep_now, key, self._text_of(cur, key, row, source, read))
            for key in lost:
                if key not in have or have[key][1:] != (existing[key]["mtime"], existing[key]["size"]):
                    _keep_batched(texts, keep_now, key, self._text_of(cur, key, existing[key], others.get(key), read))
            texts.put(keep_now)

            if wipe:
                # (`types` stays: an id is never given to another token, so a reader holding ids or types read before
                # the wipe never reads a wrong token; a new tokenizer's tokens are added beside the old ones)
                cur.execute("DELETE FROM files")
                cur.execute("DELETE FROM sieves")
                cur.execute("DELETE FROM aggregate")
                cur.execute("DELETE FROM bound")
                existing, leaving, changed = {}, {}, True
            # What the files change in the aggregate, summed over the whole pass and written once at the end: a full
            # rebuild wrote a million rows (every word of every file) where the library has some 50,000 words.
            # Keys stay in the order they are first met, so new words are added in the same order as file by file.
            # Likewise the one-kanji words' uses as pieces (`pieces`, the bound table). Counted files only; a set-aside
            # file changing still changes the name tables' evidence (`changed`).
            delta, pieces = Counter(), Counter()

            # Removals — subtract vanished files (a file in no list).
            for key in leaving:
                row = existing.pop(key)
                if row["counted"] == COUNTED:
                    counts, bound = blobs(key)
                    delta.subtract(counts)
                    pieces.subtract(bound)
                if row["counted"] != KEPT:
                    changed = True
                cur.execute("DELETE FROM files WHERE path=?", (key,))
                cur.execute("DELETE FROM sieves WHERE path=?", (key,))

            interner = None
            build = _sieve_build(build_signature if build_signature is not None else stored[0] if stored else None)
            sieves = []         # written BACKFILL_BATCH together: read whole, they shouldn't lie among the files' blobs

            def write(key, mtime, size, result, row, flag):
                nonlocal changed, interner
                if interner is None:
                    interner = _Interner(cur, len(todo) + len(by_hand))
                counts = {k: n for k, n in result["counts"].items() if n > 0}
                bound = {k: n for k, n in (result.get("bound") or {}).items() if n > 0}
                total = sum(counts.values())
                if row is not None and row["counted"] == COUNTED:  # changed: subtract the stale contribution first
                    old_counts, old_bound = blobs(key)
                    delta.subtract(old_counts)
                    pieces.subtract(old_bound)
                if flag == COUNTED:
                    delta.update(counts)
                    pieces.update(bound)
                if flag != KEPT or (row is not None and row["counted"] != KEPT):
                    changed = True
                names = result.get("names")
                lines = result.get("lines")
                words = result.get("words")
                sentences = result["sentences"]
                interner.file(sentences)
                cur.execute(
                    "INSERT OR REPLACE INTO files(path, mtime, size, total, counted, aside, counts, bound, names, "
                    "lines, words, texts, ids) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (key, mtime, size, total, *_columns(flag), _encode_counts(counts),
                     _encode_counts(bound) if bound else None, _encode_counts(names) if names is not None else None,
                     _encode_tokens(lines) if lines else None, zlib.compress(words, _BLOB_LEVEL) if words else None,
                     _encode_texts(sentences), _encode_ids(sentences, interner)),
                )
                _write_length(cur, key, mtime, size, result.get("length"), sentences)
                sieves.append((key, mtime, size, total, build, _sieve(counts)))
                if len(sieves) >= BACKFILL_BATCH:
                    _write_sieves(cur, sieves)
                    sieves.clear()

            # Adds / changes — reuse unchanged (fast path), tokenize only the delta; a flag that moved moves the counts.
            todo, by_hand = [], []
            for key, realpath in listed.items():
                signature, row = signatures[key], existing.get(key)
                flag = COUNTED if key in current else ASIDE if key in put else KEPT
                if row is not None and (signature is None or (row["mtime"], row["size"]) == signature):
                    if row["counted"] != flag:          # unchanged, in another list: its counts move, no tokenizing
                        if COUNTED in (flag, row["counted"]):   # kept <-> aside: no count moves, the evidence does
                            counts, bound = blobs(key)
                            if flag == COUNTED:
                                delta.update(counts)
                                pieces.update(bound)
                            else:
                                delta.subtract(counts)
                                pieces.subtract(bound)
                        cur.execute("UPDATE files SET counted=?, aside=? WHERE path=?", (*_columns(flag), key))
                        changed = True
                    continue
                if signature is not None:
                    if flag != KEPT:
                        todo.append((key, realpath, signature, row, flag))
                    else:
                        by_hand.append((key, realpath, signature, row, flag, None))
                    continue
                source = others.get(key)                # gone, not in the store: its file elsewhere, else its kept text
                if source:
                    try:
                        by_hand.append((key, source, file_signature(source), None, flag, None))
                        continue
                    except OSError:
                        pass
                kept_text = texts.get(key) if from_text is not None else None
                if kept_text is not None:
                    by_hand.append((key, None, kept_text[2:], None, flag, kept_text[:2]))
            tokenized = _tokenized([t[1] for t in todo], tokenize_file, workers)
            keep_read = {}
            try:
                for done, ((key, realpath, (mtime, size), row, flag), result) in enumerate(zip(todo, tokenized), 1):
                    write(key, mtime, size, result, row, flag)
                    if progress is not None:
                        progress(done, len(todo))
                    # A set-aside file, tokenized in the pool as a counted one is: its text kept as a kept file's
                    # (W-1b), read from its file — unless the text kept is already this file's, read from it.
                    if flag == ASIDE and not (key in have and have[key][1:] == (mtime, size) and not have[key][0]):
                        _keep_batched(texts, keep_read, key, self._text_of(
                            cur, key, {"mtime": mtime, "size": size}, realpath, read, result))
            finally:
                tokenized.close()                 # the pool's workers end here, before the tables below
            # A kept file, or one read back from elsewhere or from its kept text: here, its text kept as it is read.
            for key, path, (mtime, size), row, flag, text_facts in by_hand:
                if text_facts is not None:
                    write(key, mtime, size, from_text(*text_facts), row, flag)
                    continue
                if read is not None and from_text is not None:
                    text, facts = read(path)
                    result = from_text(text, facts)
                else:
                    result = tokenize_file(path)
                    text, facts = _rebuilt_text(result["sentences"], result.get("names"))
                write(key, mtime, size, result, row, flag)
                if flag != COUNTED or signatures[key] is None:
                    _keep_batched(texts, keep_read, key, (text, facts, mtime, size))
            texts.put(keep_read)
            _write_sieves(cur, sieves)

            self._apply(cur, delta)
            cur.execute("DELETE FROM aggregate WHERE count <= 0")  # prune emptied words
            self._apply(cur, pieces, "bound")
            cur.execute("DELETE FROM bound WHERE count <= 0")
            if self.language in ("ja", "zh") and (changed or cur.execute(
                    "SELECT 1 FROM meta WHERE key='names_tables'").fetchone() is None):
                self._update_names_tables(cur, build_signature)
            if build_signature is not None and (stored is None or stored[0] != build_signature):   # S19: once
                cur.execute("INSERT INTO meta(key, value) VALUES('build_sig', ?) "
                            "ON CONFLICT(key) DO UPDATE SET value=?", (build_signature, build_signature))
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            texts.close()
            raise
        if gone:
            # The sentences the user forgot leave the kept text too — only once the store's own change is committed.
            texts.drop([key for key in texts.held() if key in gone])
        texts.close()
        self._update_phrases(changed, settings)
        return self

    def _text_of(self, cur, key, row, source, read, result=None):
        """(text, facts, mtime, size) to keep for a listed file the store holds: read from `source` (its file, or where
        it is now) when it can be, else rebuilt from its cached sentences (`_rebuilt_text`) — `result`'s, a file just
        tokenized, when given."""
        if source and read is not None:
            try:
                mtime, size = file_signature(source)
                text, facts = read(source)
                return text, facts, mtime, size
            except Exception:
                pass
        if result is not None:
            return (*_rebuilt_text(result["sentences"], result.get("names")), row["mtime"], row["size"])
        blob, names = cur.execute("SELECT texts, names FROM files WHERE path=?", (key,)).fetchone()
        return (*_rebuilt_text([(text, ()) for text in (_read_texts(blob) if blob else None) or ()],
                               _decode_counts(names) if names else None), row["mtime"], row["size"])

    # -- the phrase table (idioms and set phrases on the list, app/phrases.py) --------------------------------- #
    def _phrases_basis(self, revision):
        """What the set phrases are found in — (what every file's count shares: the phrase data and the matcher, the
        tokenizer's identity and the name tables' switches; what the name tables make of the words they join
        (`_names_reads`), and a digest of it). `file_tokens` reads the cached words through both."""
        from app import phrases
        reads = _names_reads(self.names_tables())
        base = json.dumps([revision, phrases.MATCHER_VERSION, self.get_meta("build_sig"),
                           list(_library_switches(self.language))])
        return base, reads, _digest(reads)

    def _update_phrases(self, changed, settings=None):
        """Count the set phrases in the cached tokens — as a run reads them, the name tables applied — so the Rarity
        slider and automatic rarity count phrase rows as Generate lists them: each phrase's uses and spellings, and the
        uses its words that live only inside it give it (token_index.unknown_distribution). One tally per file, kept
        while the file reads the same: its (mtime, size), and what the name tables make of its name candidates
        (`_names_read_in`, looked at again only when what the tables join changed — not as their evidence grows) — so
        a change re-reads only the files it touched; all of them again when the phrase data, the tokenizer's identity
        or the switches change — then only the sentences that can hold a phrase are read (`_PhraseGate`, from
        `_PHRASE_GATE_FILES` files: PHRASE-REFIND). Each file's matches are kept too, for Generate (`phrase_matches`): a counted file's and a
        set-aside one's (Finished: the finished walk's example sentences, found once here, never searched for at every
        Generate — DSA-PHRASE), each with what the name tables made of its words (its fifth number). The table counts
        counted files only (a kept file is never Generate's to read). After the reconcile's own transaction: it reads
        what that wrote. Japanese with the switch on only; a failure leaves the last table (never fatal). `settings`: the
        reconcile's (a run's one read)."""
        if self.language != "ja" or not phrase_rows_on(self.language, settings):
            return
        try:
            from app import phrase_data, phrases
            found = phrases.load()
            if found is None:
                return
            base, reads, names = self._phrases_basis(phrase_data.REVISION)
            # ("aside": the set-aside files' matches are kept too — a store whose last table kept counted files' alone
            # reads them in once, its counted files' kept as they are)
            state = json.dumps([base, names, "aside"])
            last_state = self.get_meta("phrases_state")
            if not changed and last_state == state:
                return                                  # nothing read differently since the last table
            held, held_matches, names_moved = {}, {}, True
            try:
                kept = json.loads(self.get_meta("phrase_files") or "{}")
                kept_matches = json.loads(self.get_meta("phrase_matches") or "{}")
                if kept.get("state") == base and kept_matches.get("state") == base:
                    held, held_matches = kept.get("files", {}), kept_matches.get("files", {})
                    names_moved = kept.get("names") != names or kept_matches.get("names") != names
            except ValueError:
                pass
            switches = _library_switches(self.language)
            files, matches, looked = {}, {}, []
            for path, mtime, size, blob, flag in self.conn.execute(
                    f"SELECT path, mtime, size, names, {_STATE} FROM files WHERE {_EVIDENCE}").fetchall():
                entry, met = held.get(path), held_matches.get(path)
                # (a file moved to Finished keeps its matches: only a counted file needs its tally)
                same = (met is not None and met[:2] == [mtime, size]
                        and (flag != COUNTED or (entry is not None and entry[:2] == [mtime, size])))
                read_in = None                  # (what the tables make of its names, once a file: `_names_read_in`)
                if same and names_moved:
                    read_in = _names_read_in(blob, reads, switches)
                    same = met[4:5] == [read_in]
                looked.append((path, mtime, size, blob, flag, entry, met, read_in, same))
            # (many files to search again — new phrase data, a new matcher: only the sentences that can hold a phrase)
            gate = (_phrase_gate(self, found)
                    if sum(not row[-1] for row in looked) >= _PHRASE_GATE_FILES else None)
            reading = self._phrase_lines([row[0] for row in looked if not row[-1]], gate, any(switches))
            for path, mtime, size, blob, flag, entry, met, read_now, same in looked:
                if not same:
                    count, sentences, numbers, places, listed = next(reading)
                    flat = []
                    if read_now is None:
                        read_now = _names_read_in(blob, reads, switches, listed)
                    entry = [mtime, size, read_now, *phrases.tally(sentences, found, flat, places)]
                    if numbers is not None:
                        flat[::4] = [numbers[k] for k in flat[::4]]     # (each match's sentence, by its number)
                    met = [mtime, size, count, flat, read_now]
                if flag == COUNTED:
                    files[path] = entry
                matches[path] = met
            # Only what moved is written (S19): a Finished <-> watched flip moves a file's matches, never the table
            writes = []
            if names_moved or files != held:
                writes += [("phrase_files", {"state": base, "names": names, "files": files}),
                           ("phrases", phrases.table(((entry[3], entry[4]) for entry in files.values()), found))]
            if names_moved or matches != held_matches:
                writes.append(("phrase_matches", {"state": base, "names": names, "files": matches}))
            if last_state != state:
                writes.append(("phrases_state", state))
            for key, value in writes:
                self.set_meta(key, value if isinstance(value, str) else
                              json.dumps(value, ensure_ascii=False, separators=(",", ":")))
        except Exception as e:
            print(f"Warning: could not count the set phrases for the Rarity slider: {e}")

    def _phrase_lines(self, paths, gate, named=True):
        """(the file's sentence count, its sentences read as `file_tokens` reads them, their numbers in the file, the
        places a phrase can start in each (`phrases.tally`'s), its name spans or None) for each of `paths`, in turn,
        for `_update_phrases`: with `gate`, only those that can hold a set phrase (`_PhraseGate.lines`,
        `_PHRASE_BATCH` files a query), the names column decoded once (`named`: a name switch is on) and handed back
        for `_names_read_in`; with none, or a row the gate can't read so, every one (numbers, places, spans None)."""
        step = _PHRASE_BATCH if gate is not None else 1
        for at in range(0, len(paths), step):
            batch, got, listed = paths[at:at + step], {}, {}
            if gate is not None:
                rows = self.conn.execute(f"SELECT path, names, texts, ids FROM files WHERE path IN "
                                         f"({','.join('?' * len(batch))})", batch).fetchall()
                listed = {row[0]: _name_list(row[1]) if named and row[1] else None for row in rows}
                got = dict(zip([row[0] for row in rows],
                               gate.lines(self, [row[1:] + (listed[row[0]],) for row in rows])))
            for path in batch:
                lines = got.get(path)
                if lines is None:
                    sentences = self.file_tokens(path)
                    yield len(sentences), sentences, None, None, None
                else:
                    yield (*lines, listed[path])

    def _grammar_state(self):
        from app import jlpt_data
        return json.dumps([jlpt_data.OPENJLPT, _digest(jlpt_data.GRAMMAR_FORMS), self.get_meta("build_sig"),
                           _GRAMMAR_FORMAT])

    def update_grammar(self, limit=None, batch=None):
        """Find the JLPT grammar points in each counted and set-aside file's cached tokens (`jlpt.file_points`) and keep
        them in `grammar` beside its row — once a file while it reads the same (its stamp, and the state: the forms'
        table and the tokenizer's identity), so a change finds only the files it touched (YARDSTICK, SPEC § 6.3: ≈ 1.4 ms
        a file, once; never inside a Generate's walk nor the indexer's: the background step after a Generate,
        `jlpt.refresh`). Rows of files the store no longer holds go. `limit` files a call at most (None: all), kept
        `batch` files a transaction (None: one) — a step stopped midway keeps what it found. -> the files it read.
        Japanese only; a file that can't be read is left (the others found), a failure of the store leaves the rows as
        they were from its batch on (never fatal)."""
        if self.language != "ja":
            return 0
        done = 0
        try:
            from app import jlpt
            state = self._grammar_state()
            held = {row[0]: tuple(row[1:]) for row in self.conn.execute("SELECT path, mtime, size, state FROM grammar")}
            files = self.conn.execute(f"SELECT path, mtime, size FROM files WHERE {_EVIDENCE}").fetchall()
            todo = [(path, mtime, size) for path, mtime, size in files if held.get(path) != (mtime, size, state)]
            gone = set(held) - {row[0] for row in files}
            if limit is not None:
                todo = todo[:limit]
            if gone:
                with self.conn:
                    self.conn.executemany("DELETE FROM grammar WHERE path=?", [(path,) for path in gone])
            step, failed = batch or max(len(todo), 1), 0
            for at in range(0, len(todo), step):
                rows = []
                for path, mtime, size in todo[at:at + step]:
                    try:
                        hits = jlpt.file_points([tokens for _text, tokens in self.file_tokens(path)])
                    except Exception as e:      # one file's tokens that can't be read: that file left, never the rest
                        failed += 1
                        if failed == 1:
                            print(f"Warning: could not find the grammar points of a file: {e}")
                        hits = {}               # kept as none found (its stamp): the same bytes never read better, so
                                                # it isn't asked again (each start's step and fold) until it changes
                    rows.append((path, mtime, size, state, _grammar_blob(hits)))
                with self.conn:
                    self.conn.executemany("INSERT OR REPLACE INTO grammar VALUES (?, ?, ?, ?, ?)", rows)
                done += len(rows)
            return done
        except Exception as e:
            print(f"Warning: could not find the grammar points: {e}")
            return done

    def grammar_arrays(self, paths):
        """{path as asked: (points, offsets, lines)} — the grammar `update_grammar` kept for each of `paths` whose row is
        current (its stamp and state), as `_grammar_blob` keeps it: three uint32 arrays (point k's lines are
        `lines[offsets[k]:offsets[k + 1]]`, a sure line's top bit `GRAMMAR_SURE` set) — what Generate's tally reads, one
        `frombuffer` a file. A file not found yet is left out (the table counts it unread until the background step
        finds it: `jlpt.refresh`)."""
        np = _np()
        out = {}
        asked = {}
        for p in paths:
            asked.setdefault(_norm(p), []).append(p)
        for path, blob in self.conn.execute(
                "SELECT g.path, g.hits FROM grammar g JOIN files f ON f.path = g.path AND f.mtime = g.mtime"
                " AND f.size = g.size WHERE g.state = ? AND g.path IN (SELECT value FROM json_each(?))",
                (self._grammar_state(), json.dumps(list(asked)))):
            try:
                a = np.frombuffer(zlib.decompress(blob), dtype=np.uint32)
                k = int(a[0])
            except (zlib.error, IndexError, TypeError, ValueError):
                continue                # a damaged row: that file left out (unread), never the rest of its batch
            found = (a[1:k + 1], a[k + 1:2 * k + 2], a[2 * k + 2:])
            for p in asked[path]:
                out[p] = found
        return out

    def grammar_hits(self, paths):
        """`grammar_arrays` as `jlpt.file_points` gives it: {path as asked: {point index: ([lines], [sure lines])}}."""
        out = {}
        for p, (pts, offs, vals) in self.grammar_arrays(paths).items():
            lines, sure = (vals & (GRAMMAR_SURE - 1)).tolist(), (vals >= GRAMMAR_SURE).tolist()
            out[p] = {k: (lines[a:b], [no for no, s in zip(lines[a:b], sure[a:b]) if s])
                      for k, a, b in zip(pts.tolist(), offs[:-1].tolist(), offs[1:].tolist())}
        return out

    def grammar_missing(self):
        """Does a counted or set-aside file lack its current grammar row (a store from before YARDSTICK, a matcher or
        tokenizer change)? The window's start asks (`chores`' grammar check), so the background step finds them
        (Japanese only; False on any error)."""
        if self.language != "ja":
            return False
        try:
            state = self._grammar_state()
            return self.conn.execute(
                f"SELECT 1 FROM files f LEFT JOIN grammar g ON g.path = f.path AND g.mtime = f.mtime AND g.size = f.size"
                f" AND g.state = ? WHERE {_EVIDENCE} AND g.path IS NULL"
                f" LIMIT 1", (state,)).fetchone() is not None
        except Exception:
            return False

    def phrase_matches(self, paths):
        """{path: (its sentences, [sentence, start, end, index, ...])} — the set phrases the last index found in each
        of `paths`' cached tokens, read as `file_tokens` reads them (`_update_phrases`), for the counted and set-aside
        files whose matches are current — none when the phrase data, the name tables' words or a switch changed since.
        Generate reads these instead of searching every sentence again, its finished walk too (analyzer.main checks them
        against its tokens too)."""
        if self.language != "ja":
            return {}
        try:
            from app import phrase_data
            kept = json.loads(self.get_meta("phrase_matches") or "{}")
            base, _reads, names = self._phrases_basis(phrase_data.REVISION)
            if kept.get("state") != base or kept.get("names") != names:
                return {}
            rows = {path: [mtime, size] for path, mtime, size in self.conn.execute(
                f"SELECT path, mtime, size FROM files WHERE {_EVIDENCE}")}
            files, out = kept.get("files", {}), {}
            for path in paths:
                met = files.get(_norm(path))
                if met is not None and rows.get(_norm(path)) == met[:2]:
                    out[path] = (met[2], met[3])
            return out
        except Exception:
            return {}

    def phrase_table(self, settings=None):
        """The phrase table the last index counted ({"rows", "taken"}, `_update_phrases`), or None — none with the
        switch off, for Chinese, or before the first index. `settings`: the caller's read (`phrase_rows_on`)."""
        if self.language != "ja" or not phrase_rows_on(self.language, settings):
            return None
        try:
            table = json.loads(self.get_meta("phrases") or "null")
        except Exception:
            return None
        songs = self._songs_share(settings)
        if table and songs is not None and (songs.uses or songs.taken):   # the songs a Generate leaves out
            from app import phrases
            found = phrases.load()
            rows = table.get("rows") or {}
            for index, n in songs.uses.items():
                phrase = found.entry(int(index)) if found is not None else None
                row = rows.get(phrase.word + "|" + phrase.reading) if phrase is not None else None
                if row is not None:
                    row[0] -= n
            table["rows"] = {name: row for name, row in rows.items() if row[0] > 0}
            taken = table.get("taken") or {}
            for name, n in songs.taken.items():
                if name in taken:
                    taken[name] -= n
            table["taken"] = {name: n for name, n in taken.items() if n > 0}
        return table

    def phrase_tallies(self):
        """{path: ({phrase index: [uses, [spellings]]}, {"lemma|reading": uses given to a phrase})} — each counted
        file's `phrases.tally` as the last index kept it (`_update_phrases`), or None when one is missing or not
        current (the phrase data, the name tables' words or a switch changed since): the phrases one by one, which the
        summed table (by row) can't tell apart — E2.2's gate on the phrase rows (`arrivals.Gates`)."""
        if self.language != "ja":
            return None
        try:
            from app import phrase_data
            kept = json.loads(self.get_meta("phrase_files") or "{}")
            base, _reads, names = self._phrases_basis(phrase_data.REVISION)
            if kept.get("state") != base or kept.get("names") != names:
                return None
            files, out = kept.get("files", {}), {}
            for path, mtime, size in self.conn.execute("SELECT path, mtime, size FROM files WHERE counted = 1"):
                entry = files.get(path)
                if entry is None or entry[:2] != [mtime, size]:
                    return None
                out[path] = (entry[3], entry[4])
            return out
        except Exception:
            return None

    def phrase_sums(self):
        """`phrase_tallies` summed by phrase, as the arrivals gate reads it: ({phrase index: uses}, {phrase index:
        [spellings, as met]}) over the counted files, or None when `phrase_tallies` would be. Each file's tally is read
        on its own (SQLite's `json_each` over the kept table), so the whole table — hundreds of MB of Python objects at
        20,000 files, most of it left on the heap after — is never held at once (E2.3). Its reads are one read
        transaction (one snapshot, as `phrase_tallies`' one value was): an index committed between them never mixes a
        new table with the old check."""
        if self.language != "ja":
            return None
        own = not self.conn.in_transaction
        try:
            if own:
                self.conn.execute("BEGIN")
            from app import phrase_data
            base, _reads, names = self._phrases_basis(phrase_data.REVISION)
            head = self.conn.execute("SELECT json_extract(value, '$.state'), json_extract(value, '$.names') FROM meta "
                                     "WHERE key = 'phrase_files' AND json_valid(value)").fetchone()
            if head is None or head[0] != base or head[1] != names:
                return None
            counted = {path: [mtime, size] for path, mtime, size in self.conn.execute(
                "SELECT path, mtime, size FROM files WHERE counted = 1")}
            uses, spellings, seen = Counter(), {}, 0
            for path, text in self.conn.execute("SELECT j.key, j.value FROM meta, json_each(meta.value, '$.files') "
                                                "AS j WHERE meta.key = 'phrase_files'"):
                stamp = counted.get(path)
                if stamp is None:
                    continue                            # a file no longer counted: not the gate's
                entry = json.loads(text)
                if not isinstance(entry, list) or len(entry) < 5 or entry[:2] != stamp:
                    return None                         # stale, or a shape `phrase_tallies` couldn't read either
                seen += 1
                for index, (n, spelled) in entry[3].items():
                    uses[int(index)] += n
                    held = spellings.setdefault(int(index), [])
                    held.extend(x for x in spelled if x not in held)
            if seen != len(counted):
                return None
            songs = self._songs_share()
            if songs is not None:                       # the songs a Generate leaves out (`keep_song_counts`)
                for index, n in songs.uses.items():
                    if int(index) in uses:
                        uses[int(index)] -= n
                uses = Counter({index: n for index, n in uses.items() if n > 0})
            return uses, spellings
        except Exception:
            return None
        finally:
            if own and self.conn.in_transaction:
                try:
                    self.conn.execute("COMMIT")
                except sqlite3.Error:
                    pass

    def names_records(self):
        """The name tables' evidence (counted and set-aside files'): their name records (`names.Record` data), in the
        table's order — what the name tables are computed from (`_update_names_tables`)."""
        return list(self.iter_names_records())

    def iter_names_records(self):
        """`names_records` one at a time: a reader that only sums them never holds every file's record at once."""
        for (blob,) in self.conn.execute(
                f"SELECT names FROM files WHERE names IS NOT NULL AND {self._evidence} ORDER BY rowid"):
            yield _decode_counts(blob)

    def names_record(self, path):
        """One file's name record (counted or kept), or None: not held, or not a Japanese store."""
        row = self.conn.execute("SELECT names FROM files WHERE path=?", (_norm(path),)).fetchone()
        return _decode_counts(row[0]) if row and row[0] else None

    def readings(self, lemmas):
        """{lemma: the reading the library uses it with most} for each of `lemmas` the aggregate holds with a reading
        (Mado-LT 4: *Your words* shows it for a known word whose entry names none — the sync writes `secondary` "").
        Read by the aggregate's own key (lemma first), a chunk of `READINGS_CHUNK` lemmas a query."""
        best, out = {}, {}
        lemmas = list(dict.fromkeys(lemma for lemma in lemmas if lemma))
        for at in range(0, len(lemmas), READINGS_CHUNK):
            chunk = lemmas[at:at + READINGS_CHUNK]
            rows = self.conn.execute("SELECT lemma, reading, count FROM aggregate WHERE lemma IN (%s)"
                                     % ",".join("?" * len(chunk)), chunk)
            for lemma, reading, n in rows:
                if reading and (n or 0) > best.get(lemma, -1):
                    best[lemma], out[lemma] = n or 0, reading
        return out

    # -- read layer (known/ignore filter WITHOUT re-tokenizing) -------------- #
    def word_counts(self, settings=None):
        """({(lemma, reading): uses}, total tokens) — the aggregate as a run counts the library. Japanese: with the
        name tables' joins, so these counts are the list's (a joined name counts once, its pieces no more there).
        `settings`: the caller's read (the songs' switches: `_songs_share`)."""
        rows = self.conn.execute("SELECT lemma, reading, count FROM aggregate").fetchall()
        counts = {(lemma, reading): n for lemma, reading, n in rows}
        adjust, total_adjust = self._names_adjustment()
        songs = self._songs_share(settings)
        if songs is not None:                           # the songs a Generate leaves out (`keep_song_counts`)
            adjust = Counter(adjust)
            adjust.subtract(songs.counts)
            total_adjust -= songs.total
        if adjust:
            for key, delta in adjust.items():
                counts[key] = counts.get(key, 0) + delta
            # What no longer counts goes — deleted in place, not the whole table copied (every slider refresh reads it).
            for key in [key for key, n in counts.items() if n <= 0]:
                del counts[key]
        return counts, self.total_tokens() + total_adjust

    def bound_counts(self, settings=None):
        """{(lemma, reading): uses} — how often each one-kanji word stands as a piece of something else (年 in 三年,
        斬 in 斬魄刀: analyzer.bound_uses), counted as `word_counts` counts: with the name tables' joins. A one-kanji
        list word's uses on the list are its count less these. `settings`: as `word_counts`'."""
        rows = self.conn.execute("SELECT lemma, reading, count FROM bound").fetchall()
        bound = {(lemma, reading): n for lemma, reading, n in rows}
        for key, delta in self._names_bound().items():
            bound[key] = bound.get(key, 0) + delta
        songs = self._songs_share(settings)
        if songs is not None:                           # the songs a Generate leaves out (`keep_song_counts`)
            for key, n in songs.bound.items():
                left = bound.get(key, 0) - n
                if left > 0:
                    bound[key] = left
                else:
                    bound.pop(key, None)
        return bound

    def forms(self, lemmas):
        """{lemma: {each form the library writes it in}} for each of `lemmas` it holds: a few lookups by the vocabulary's
        own index, as `said`'s."""
        out = {}
        for lemma in lemmas:
            found = {surface for (surface,) in self.conn.execute("SELECT surface FROM types WHERE lemma = ?", (lemma,))}
            if found:
                out[lemma] = found
        return out

    def keys_spelled(self, spellings):
        """{(lemma, reading)} of every word the library meets in one of `spellings` (a token's orth): one statement over
        the vocabulary (`types`), however many spellings. *Your word list* (WL-2) finds the words a list may reach by
        it before a Generate's aggregation."""
        rows = self.conn.execute("SELECT DISTINCT lemma, reading FROM types WHERE orth IN (SELECT value FROM json_each(?))",
                                 (json.dumps(list(spellings), ensure_ascii=False),)).fetchall()
        return {(lemma, reading) for lemma, reading in rows}

    def unknown_frequencies(self, known_tuples=None, known_lemmas=None, ignore_set=None,
                            skip_singles=False, settings=None):
        """Project the aggregate into the *learnable unknown* distribution (`unknown_distribution`), the set
        phrases' rows included when the switch is on (`phrase_table`), the one-kanji list words by their uses where
        they stand on their own (`bound_counts`). `settings`: the caller's read (`settings_manager.loaded`)."""
        counts, total = self.word_counts(settings)
        return unknown_distribution(counts, total, known_tuples, known_lemmas, ignore_set, skip_singles,
                                    self.language, self.phrase_table(settings),
                                    self.bound_counts(settings) if skip_singles and self.language == "ja" else None)


def unknown_distribution(counts, total_tokens, known_tuples=None, known_lemmas=None, ignore_set=None,
                         skip_singles=False, language=None, phrases=None, bound=None):
    """{total_tokens, known_tokens, unknown:[(key,count)...], all_counts:[asc]} from the library's per-word counts
    ({(lemma, reading): uses}) and the learner's lists — the Rarity slider's numbers, and the analyzer's own when it
    decides a band without the store.

    Japanese, with the tokenizer's compound table: also "compounds" — ({key: uses}, {key: its parts}) for every
    compound the learner neither knows nor ignores that the library holds, and every such compound inside one — so
    each band can count a compound too rare for it toward its free parts, as Generate's list does
    (analyzer.LearningView; word_selection.preview). A part is kept only when a use could reach the list through
    it: free, and an unknown word that can be listed (a single character can't) or an unknown compound.

    `phrases`, the store's phrase table (`Store.phrase_table`), adds the set phrases as Generate lists them: each one
    the learner neither knows nor ignores as a whole (its Word, its reading, or a spelling on the lists) is an unknown
    of its own uses — unless its lemmas joined are a word the library holds — and a word that lives only inside its
    phrase counts without the uses it gives the phrase. Coverage and the known share stay the tokens'.

    `skip_singles` (Japanese, Settings' "List one-kanji words only when they're dictionary words" on): a one-character
    word counts as the list counts it (analyzer § One-character words) — a one-kanji dictionary word by its uses where
    it stands on its own, less `bound` ({(lemma, reading): uses as pieces of something else}, `Store.bound_counts`);
    any other one-character word, and those pieces, are nothing to learn (known tokens)."""
    known_tuples = known_tuples or set()
    known_lemmas = known_lemmas or set()
    ignore_set = ignore_set or set()
    bound = bound or {}
    table = {}
    single_kind = None
    if language == "ja":
        from app import analyzer
        table = analyzer.compound_parts()
        single_kind = analyzer.single_kind
    met = []                        # the unknown compounds the library holds
    taken = (phrases or {}).get("taken") or {}

    unknown, known_tokens = [], 0
    for key, n in counts.items():               # key = (lemma, reading), looked up as it is (this runs per word)
        lemma = key[0]
        if lemma in ignore_set or key in known_tuples or lemma in known_lemmas:
            known_tokens += n
            continue
        if skip_singles and len(lemma) == 1:
            # Only a one-kanji dictionary word is learnable, where it stands on its own; the rest still count toward
            # the total.
            if single_kind is None or single_kind(key) != 2:
                known_tokens += n
                continue
            pieces = bound.get(key, 0)
            if pieces:
                known_tokens += min(pieces, n)
                n -= pieces
                if n <= 0:
                    continue
        name = f"{lemma}|{key[1]}"                      # make_key
        unknown.append((name, n - taken[name] if name in taken else n))
        if key in table:
            met.append(key)
    rows = (phrases or {}).get("rows") or {}
    if rows:
        lemmas = {key[0] for key in counts}
        for name, row in rows.items():
            n = phrase_row_uses(name, row, lemmas, known_tuples, known_lemmas, ignore_set)
            if n is not None:
                unknown.append((name, n))

    # Most uses first, ties by key: two stable sorts in C, not a key tuple built per word.
    unknown.sort(key=itemgetter(0))
    unknown.sort(key=itemgetter(1), reverse=True)
    all_counts = sorted(counts.values())         # every word's uses, ascending (one sort, in C)
    freqs = {"total_tokens": total_tokens, "known_tokens": known_tokens, "unknown": unknown,
             "all_counts": all_counts}
    if table:
        uses, parts, bases = {}, {}, {}
        todo = met
        while todo:
            key = todo.pop()
            if key in parts:
                continue
            uses[key] = counts.get(key, 0)
            kept = []
            for lemma, reading, free in table[key]:
                part = (lemma, reading)
                if not free or lemma in ignore_set or part in known_tuples or lemma in known_lemmas:
                    continue
                if part in table:
                    todo.append(part)
                elif skip_singles and len(lemma) == 1 and (single_kind is None or single_kind(part) != 2):
                    continue
                kept.append((lemma, reading, True))
                bases[make_key(lemma, reading)] = (counts.get(part, 0) - taken.get(make_key(lemma, reading), 0)
                                                   - (bound.get(part, 0) if skip_singles else 0))
            parts[key] = tuple(kept)
        freqs["compounds"] = (uses, parts, bases)
    return freqs


def phrase_row_uses(name, row, lemmas, known_tuples, known_lemmas, ignore_set):
    """A phrase row of the store's table (`name` "Word|Reading", `row` [uses, spellings]) as an unknown of the Rarity
    slider's (`unknown_distribution`): its uses — or None when it has none, its lemmas joined are a word the library
    holds (`lemmas`), or the learner knows or ignores it as a whole (its Word, its reading, a spelling)."""
    n, spelled = row
    word, _sep, reading = name.partition("|")
    if not n or word in lemmas or (word, reading) in known_tuples \
            or any(s in known_lemmas or s in ignore_set for s in (word, *spelled)):
        return None
    return n


def phrase_rows_on(language, settings=None):
    """Settings -> "Idioms and set phrases on your list" (logic.phrase_rows, on by default), Japanese only — read fresh,
    as the build signature's switches are: the dashboard's slider must see a change as the next Generate will
    (`settings`: a run's one read, `settings_manager.loaded`)."""
    if language != "ja":
        return False
    try:
        from app import settings_manager
        return bool(settings_manager.loaded(settings)["logic"].get("phrase_rows", True))
    except Exception:
        return False


def songs_counted(settings=None):
    """Settings -> *Count song lyrics (OP / ED)* (logic.count_song_lyrics, off by default) — read fresh, as
    `phrase_rows_on` is: the Rarity readout sees a change as the next Generate will (`settings`: a run's one read)."""
    try:
        from app import settings_manager
        return bool(settings_manager.loaded(settings)["logic"].get("count_song_lyrics", False))
    except Exception:
        return False


def _tag_numbers(tag):
    """A `songs` row's tag -> its sentence numbers, or None when it can't be read (the file is read again)."""
    try:
        return json.loads(tag)[0]
    except (ValueError, TypeError, KeyError, IndexError):
        return None


def _song_share(row):
    """One `songs` row's share (total, counts, bound, phrases columns) in `_SongSum.add`'s shape."""
    total, counts, bound, phrases = row
    phrases = _decode_counts(phrases) or [{}, {}]
    return _decode_counts(counts) or [], total or 0, _decode_counts(bound) or [], phrases


def _sung_share(lines, types, lang, ones, found, flat, numbers, language, words=True):
    """One file's song lines counted (`Store._song_shares`): `lines` [[text, type ids, tokens or None], ...] — a line
    with tokens (the name tables joined some of it, or the file read whole) counted token by token, every other by its
    type ids (`types` {id: token}, `lang` {id: counted?}, `ones` the ids written as one kanji). `flat`: the file's kept
    phrase matches ([sentence, start, end, index, ...], `numbers` the lines' sentence numbers), else they are searched
    for (`found`; None: none). `words` False: the phrases alone (the rest left empty).
    -> ([[lemma, reading, n], ...], tokens, [[lemma, reading, n], ...] one-kanji pieces, [{index: uses}, taken]) —
    each list in the order a walk of the lines meets it (the bytes `keep_song_counts` has always kept)."""
    from app import analyzer
    has_lang = analyzer.has_target_language
    counts, total, pieces = Counter(), 0, Counter()
    if not words:
        pass
    elif all(line[2] is None for line in lines):
        met = Counter(chain.from_iterable(line[1] for line in lines))   # every line's type ids, counted in C
        for i, n in met.items():
            if lang[i]:
                counts[types[i][:2]] += n
                total += n
    else:
        for _text, row, tokens in lines:
            if tokens is None:
                for i in row:
                    if lang[i]:
                        counts[types[i][:2]] += 1
                        total += 1
            else:
                for lemma, reading, surface, *_rest in tokens:
                    if has_lang(lemma, language) or has_lang(surface, language):
                        counts[(lemma, reading)] += 1
                        total += 1
    if language == "ja" and words:
        for text, row, tokens in lines:
            if tokens is None:
                if ones.isdisjoint(row):
                    continue                            # no word written as one kanji: no piece (bound_uses' own test)
                tokens = [types[i] for i in row]
            for i in analyzer.bound_uses(text, tokens):
                pieces[(tokens[i][0], tokens[i][1])] += 1
    uses, taken = {}, {}
    if found is not None and flat is not None:
        from app import phrases
        place = {k: j for j, k in enumerate(numbers)}
        given, line = set(), None                       # a sentence's word positions given already (`tally`'s)
        for at in range(0, len(flat), 4):
            j = place.get(flat[at])
            if j is None:
                continue                                # (a phrase in a line that is no song)
            start, index = flat[at + 1], flat[at + 3]
            uses[str(index)] = uses.get(str(index), 0) + 1
            _text, row, tokens = lines[j]
            if j != line:
                given, line = set(), j
            for k in phrases.bound_at(found.entry(index)):
                if start + k in given:
                    continue                            # a word under a phrase and the one inside it: one use
                given.add(start + k)
                token = tokens[start + k] if tokens is not None else types[row[start + k]]
                name = f"{token[0]}|{token[1]}"
                taken[name] = taken.get(name, 0) + 1
    elif found is not None:
        from app import phrases
        sung = [[text, tokens if tokens is not None else [list(types[i]) for i in row]] for text, row, tokens in lines]
        held, taken = phrases.tally(sung, found)
        uses = {str(k): v[0] for k, v in held.items()}
    return ([[l, r, n] for (l, r), n in counts.items()], total, [[l, r, n] for (l, r), n in pieces.items()],
            [uses, taken])


class _SongSum:
    """What the songs left out count, summed over the counted files' shares (meta songs_counted): `counts` and
    `bound` {(lemma, reading): n}, `total`, the set phrases' `uses` {phrase index (text): n} and `taken`
    {"lemma|reading": n}. `add(share, sign)` adds (1) or takes off (-1) one file's share
    ([[lemma, reading, n], ...], total, [[lemma, reading, n], ...], [uses, taken])."""

    def __init__(self, held):
        self.counts = Counter({(l, r): n for l, r, n in held.get("counts", ())})
        self.bound = Counter({(l, r): n for l, r, n in held.get("bound", ())})
        self.total = int(held.get("total", 0))
        self.uses = Counter(held.get("uses") or {})
        self.taken = Counter(held.get("taken") or {})

    def add(self, share, sign):
        counts, total, bound, (uses, taken) = share
        for lemma, reading, n in counts:
            self.counts[(lemma, reading)] += sign * n
        for lemma, reading, n in bound:
            self.bound[(lemma, reading)] += sign * n
        self.total += sign * total
        for index, n in uses.items():
            self.uses[index] += sign * n
        for name, n in taken.items():
            self.taken[name] += sign * n

    def merge(self, other):
        """Add `other` (another sum) in: as adding each of its shares in turn."""
        self.counts.update(other.counts)
        self.bound.update(other.bound)
        self.total += other.total
        self.uses.update(other.uses)
        self.taken.update(other.taken)

    def value(self, state, names):
        """The sum as meta songs_counted keeps it (what nets to nothing left out)."""
        return {"state": state, "names": names, "total": self.total,
                "counts": [[l, r, n] for (l, r), n in self.counts.items() if n],
                "bound": [[l, r, n] for (l, r), n in self.bound.items() if n],
                "uses": {k: n for k, n in self.uses.items() if n}, "taken": {k: n for k, n in self.taken.items() if n}}


def read_names_tables(language):
    """The library's name tables the language's store holds (app/names.py), read without writing anything — None
    when there is no store or no tables yet."""
    return _read_meta(language, "names_tables")


def read_meta_text(language, key, any_schema=False):
    """The text `key` the language's store keeps in its meta table, as written (`Store.set_meta`), read through a
    `mode=ro` connection — None when there is no store, no such value, or a store of another schema: read as not built,
    as `open_reader` reads it (SKEW-READERS; its values are that schema's, and the writer builds it again at its next
    open) — but for `any_schema`, a value no schema decides (the figure's row, which that build keeps). Never writes,
    never raises."""
    path = store_path_for(language)
    if not os.path.isfile(path):
        return None
    try:
        from pathlib import Path
        conn = sqlite3.connect(Path(os.path.abspath(path)).as_uri() + "?mode=ro", uri=True, timeout=5.0)
        try:
            if not any_schema and conn.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
                return None
            row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        finally:
            conn.close()
        return row[0] if row else None
    except sqlite3.Error:
        return None


def _read_meta(language, key):
    """The JSON value `key` the language's store keeps in its meta table (`read_meta_text`), read without writing
    anything — None when there is no store of this schema or no such value."""
    text = read_meta_text(language, key)
    try:
        return json.loads(text) if text is not None else None
    except ValueError:
        return None


def ignored_names(language, settings=None, store=None):
    """The library's names as ignored words — with Ignore names on (logic.ignore_names, off by default: a learner
    learns names too, unless they choose not to): the lemmas the last index found to be people's names
    (app/names.py `name_words`), read without writing anything. Part of `ignored_entries`, so every ignore set holds
    them — the list, the Rarity slider and automatic rarity, Junban, 例文, the sentence dictionary, the YouTube
    preview. [] with the switch off and before the first index. The switch is read fresh, as the build
    signature's are: the dashboard's slider must see a change as the next Generate will. `settings`: the ones a caller
    has just loaded (Connect's known words, `sentence_corpus.known_sets`: STORE-KEY 2; Generate's), read instead of the
    file; one with no `logic` reads the file. `store`: the caller's open token store for this language, read for the
    names (its parse kept: `Store.names_words`) — none, or one that can't be read: a read-only connection of its own,
    opened fresh (STORE-KEY 3). Chinese since NAMES-ZH-1 (app/names.py `zh_name_words`)."""
    if language not in ("ja", "zh"):
        return []
    try:
        logic = settings.get("logic") if isinstance(settings, dict) else None
        if not isinstance(logic, dict):
            from app import settings_manager
            logic = settings_manager.load_settings()["logic"]
        if not logic.get("ignore_names", False):
            return []
    except Exception:
        return []
    held = store.names_words() if store is not None else None
    if held is not None:
        return list(held)
    words = _read_meta(language, "names_words")
    return [str(word) for word in words if word] if isinstance(words, list) else []


def _library_switches(language):
    """(recurring, kanji, terms): which of the library's name tables apply, as the run's settings say — Chinese's one
    table in the terms place (logic.names_zh_terms: app/names.py § Chinese)."""
    if language not in ("ja", "zh"):
        return (False, False, False)
    try:
        from app import analyzer
        if language == "zh":
            return (False, False, bool(analyzer.LOGIC.get("names_zh_terms", True)))
        return tuple(bool(analyzer.LOGIC.get(key, True))
                     for key in ("names_recurring", "names_kanji", "names_work_terms"))
    except Exception:
        return (False, False, False)


def _types_whole(store):
    """(the lowest type id, the highest) of `store`'s vocabulary, or None when it is empty or has a gap (a row gone:
    the store is damaged)."""
    low, top, count = store.conn.execute("SELECT min(id), max(id), count(*) FROM types").fetchone()
    if not count or top - low + 1 != count:
        return None
    return low, top


def _phrase_gate(store, phrase_set):
    """A `_PhraseGate` over `store`'s vocabulary, or None when the vocabulary has a gap (each file is read whole, as
    before)."""
    whole = _types_whole(store)
    return _PhraseGate(store, phrase_set, *whole) if whole is not None else None


class _PhraseGate:
    """Which of a file's sentences can hold a set phrase, judged on its type ids (PHRASE-REFIND): `PhraseSet.find`
    walks its trie lemma by lemma, so a match is its phrase's whole lemma run in a row, and a sentence holding no
    phrase's run holds no match. Each lemma a phrase holds gets a code (1 up; 0 for every other lemma), each run of
    codes one number (c0·K^(L-1) + … + c(L-1), K the codes' count + 1, wrapping at 2^64: two runs may share a number —
    a sentence is then read for nothing, never missed), grown a word a step from each place a phrase can start while
    some phrase starts with it. A sentence a name span stands in is read too (a join makes its words anew). The whole
    vocabulary is read once (a re-find this big reads nearly every type: `Store._types`)."""

    def __init__(self, store, phrase_set, low, top):
        np = self.np = _np()
        codes, firsts, runs, starts = {}, set(), {}, {}
        for entry in phrase_set.entries:
            firsts.add(entry.key[0])
            for lemma in entry.key:
                codes.setdefault(lemma, len(codes) + 1)
        k, wrap = len(codes) + 1, (1 << 64) - 1
        for entry in phrase_set.entries:
            number = 0
            for length, lemma in enumerate(entry.key, 1):
                number = (number * k + codes[lemma]) & wrap
                starts.setdefault(length, set()).add(number)    # (each run a phrase starts with)
            runs.setdefault(len(entry.key), set()).add(number)
        self.runs, self.starts = ({length: np.array(sorted(held), np.uint64) for length, held in table.items()}
                                  for table in (runs, starts))
        self.k, self.longest, self.low, self.top = np.uint64(k), max(runs), low, top
        self.code, self.first = np.zeros(top + 1, np.uint64), np.zeros(top + 1, bool)
        types = store._types
        for i, *token in store.conn.execute("SELECT id, lemma, reading, surface, orth FROM types"):
            types[i] = token = tuple(token)
            at = codes.get(token[0])
            if at is not None:
                self.code[i], self.first[i] = at, token[0] in firsts

    def lines(self, store, rows):
        """For each row (names, texts, ids, its name spans decoded or None) of a batch: (the file's sentence count,
        the sentences that can hold a phrase — [text, tokens], read as `file_tokens` reads them, the name tables
        applied — their numbers, ascending, and each one's places a phrase's whole run starts at, `PhraseSet.find`'s
        `places`: None for a sentence a table joined, its words made anew), or None when the row doesn't read as
        `file_tokens` would read it (the caller reads it whole). The runs are looked for once over the batch's ids (a
        run across two files' ends only reads a sentence for nothing)."""
        np, held = self.np, []
        for _names, _texts, ids_blob, _listed in rows:
            got = _ids_bytes(ids_blob) if ids_blob else None
            if got is not None:
                n, raw = got
                values = np.frombuffer(raw, "<i4")
                ids = values[n + 2:]
                if (values[1] != 0 or values[n + 1] != len(ids)
                        or (ids.size and (ids.min() < self.low or ids.max() > self.top))):
                    got = None
                else:
                    got = (n, values[1:n + 2], ids)
            held.append(got)
        found = self._runs([got for got in held if got is not None])
        out, types = [], store._types
        for (names_blob, texts_blob, _ids, listed), got in zip(rows, held):
            if got is None:
                out.append(None)
                continue
            n, starts, ids = got
            spans, switches = store._name_spans(names_blob, listed=listed)
            at = found.get(id(got), {})
            numbers = sorted(set(at).union(span[0] for span in spans if span[0] < n))
            texts = _read_texts(texts_blob, numbers + [n - 1, n]) if texts_blob else None
            if texts is None or n in texts or (n and n - 1 not in texts):
                out.append(None)                        # (its texts don't count its sentences: read whole)
                continue
            # the kept sentences' ids taken out in one gather, each token the vocabulary's own tuple (read only here:
            # a name join puts a new token in the sentence's list, never changes one)
            first = starts[numbers].astype(np.int64)
            lengths = starts[[k + 1 for k in numbers]].astype(np.int64) - first
            cuts = np.concatenate(([0], np.cumsum(lengths)))
            try:
                tokens = list(map(types.__getitem__,
                                  ids[np.repeat(first - cuts[:-1], lengths) + np.arange(cuts[-1])].tolist()))
                cuts = cuts.tolist()
                lines = [[texts[k], tokens[cuts[j]:cuts[j + 1]]] for j, k in enumerate(numbers)]
            except KeyError:
                out.append(None)
                continue
            places = [at.get(k, ()) for k in numbers]  # (a sentence read for its names alone: no run, none)
            if spans:
                from app import names
                place, joined = {k: j for j, k in enumerate(numbers)}, set()
                names.apply_spans(lines, [[place[span[0]]] + list(span[1:]) for span in spans if span[0] in place],
                                  store._names, *switches, joined=joined)
                for j in joined:
                    places[j] = None
            out.append((n, lines, numbers, places))
        return out

    def _runs(self, read):
        """{id(a file's entry): {the number of a sentence holding a phrase's whole run: the places in it such runs
        start at, ascending}} for `read`'s files ((n, starts, ids) each), looked for over all their ids at once."""
        np = self.np
        if not read:
            return {}
        ids = np.concatenate([got[2] for got in read])
        tokens_at = np.concatenate(([0], np.cumsum([got[2].size for got in read])))   # each file's first token
        lines_at = np.concatenate(([0], np.cumsum([got[0] for got in read])))          # each file's first sentence
        firsts = np.concatenate([got[1][:-1].astype(np.int64) + offset                  # every sentence's first token
                                 for got, offset in zip(read, tokens_at[:-1].tolist())])
        code, size, hits = self.code[ids], ids.size, []
        at = np.flatnonzero(self.first[ids])            # each place a phrase can start, its run grown a word a step
        number = code[at]
        for length in range(1, self.longest + 1):
            if length > 1:
                keep = at < size - (length - 1)
                at, number = at[keep], number[keep] * self.k + code[at[keep] + (length - 1)]
                keep = self._among(self.starts[length], number)  # (a run no phrase starts with goes no further)
                at, number = at[keep], number[keep]
            if not at.size:
                break
            runs = self.runs.get(length)
            if runs is not None:
                hits.append(at[self._among(runs, number)])
        found = {}
        if hits:
            place = np.unique(np.concatenate(hits))     # (ascending: sentence by sentence, each one's in order)
            line = np.searchsorted(firsts, place, "right") - 1
            file = np.searchsorted(lines_at, line, "right") - 1
            for f, k, i in zip(file.tolist(), (line - lines_at[file]).tolist(), (place - firsts[line]).tolist()):
                found.setdefault(id(read[f]), {}).setdefault(k, []).append(i)
        return found

    def _among(self, held, numbers):
        """Which of `numbers` are in `held` (sorted): a binary search each, in numpy."""
        place = self.np.minimum(self.np.searchsorted(held, numbers), len(held) - 1)
        return held[place] == numbers


def _holds_a_term(spelling, terms):
    """Does a recorded run of one-kanji tokens (`spelling`) hold a stretch the terms table (`terms`) names? Any stretch
    of 2+ of its pieces may be one, once other names have taken theirs."""
    return bool(terms) and any(spelling[start:end] in terms for start in range(len(spelling) - 1)
                               for end in range(start + 2, len(spelling) + 1))


def _names_reads(tables):
    """What the library's name tables make of the runs they join: {kind: {spelling: [lemma, reading, orth]}} — without
    their stickiness and evidence, which move with nearly every new file and change no word (names.choose asks only
    whether a table holds a spelling)."""
    return {kind: {spelling: entry[1:] for spelling, entry in table.items()}
            for kind, table in (tables or {}).items() if kind in ("k", "j", "w") and isinstance(table, dict)}


def _names_read_in(blob, reads, switches, spans=None):
    """What the name tables (`_names_reads`) make of one file's recorded name candidates (its `names` column), as a
    short digest — each one a table holds, a term inside a run of one-kanji words included, with the word it becomes:
    the file's cached words read differently only when this does. "" when none is held. `spans`: the column's spans
    when the caller has decoded them already (`_name_list`: one decode a file)."""
    recurring, kanji, terms = switches
    if not blob or not (recurring or kanji or terms):
        return ""
    held = _names_held(_name_list(blob) if spans is None else spans, reads, switches)
    return _digest(held) if held else ""


def _name_list(blob):
    """A file's `names` column -> its recorded name spans (its record's "s"), [] when none."""
    return _decode_counts(blob).get("s", []) if blob else []


def _names_held(spans, reads, switches):
    """What the name tables (`_names_reads`) make of one file's recorded name candidates (`spans`, its record's "s"),
    with the switches (recurring, kanji, terms) set so: [[kind, spelling, [lemma, reading, orth]], ...], sorted — each
    one a table holds, a term inside a run of one-kanji words included, with the word it becomes. All that the tables
    decide of the file's joins: `names.choose` asks only whether a table holds a spelling, and makes it that word."""
    recurring, kanji, terms = switches
    held = set()
    for span in spans:
        kind, spelling = span[5], span[6]
        if kind == "w":
            if terms:
                table = reads.get("w", {})
                held.update(("w", spelling[a:b]) for a in range(len(spelling) - 1)
                            for b in range(a + 2, len(spelling) + 1) if spelling[a:b] in table)
        elif ((kind == "k" and recurring) or (kind == "j" and kanji)) and spelling in reads.get(kind, {}):
            held.add((kind, spelling))
    return sorted([kind, spelling, reads[kind][spelling]] for kind, spelling in held)


def _digest(value):
    """A short fingerprint of a JSON-able `value`."""
    return hashlib.sha1(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]


def known_signature(known_path, script="asis"):
    """A tokenizer-free fingerprint of the known-words file: (exists, mtime, size). A deleted or
    edited or newly-added KnownWord.json all yield a DIFFERENT signature, so the cache invalidates.

    `script` is the EFFECTIVE Chinese script (zh_script.effective). The cached set is normalized in
    that script, so switching script must miss even though the file is untouched. Folded in only when
    converting, so as-is signatures stay byte-identical and nobody re-normalizes on upgrade (I2)."""
    try:
        st = os.stat(known_path)
        sig = [True, st.st_mtime, st.st_size]
    except OSError:
        sig = [False, None, None]   # missing / deleted
    if script in ("s", "t"):
        sig.append(f"script={script}")
    # The studied kana cards' sentences beside it (KANA-KNOWN) decide how those terms read: folded in only while the
    # file is there, so a folder without it signs as before (no re-normalizing on upgrade, I2).
    try:
        st = os.stat(kana_sentences_path(known_path))
        sig.append(["kana", st.st_mtime, st.st_size])
    except OSError:
        pass
    return json.dumps(sig)


# --------------------------------------------------------------------------- #
# A ✓ taken back owes no Generate (GENERATE-OWES): what the last run read of the known words and the Ignore list
# --------------------------------------------------------------------------- #
# The run signature signs both files by their time and size, so a ✓ and its Undo, which leave the very same bytes, asked
# for a whole Generate. Beside its signature a finished run therefore keeps what it signed each file as and a digest of
# what the file held (this meta row: [[the known words' signature, digest], [the Ignore list's [mtime, size], digest]]);
# a file that moved and holds the same again signs as it did (`as_the_run_read`). Only ever for a *nothing moved*: no
# row, a file that moves while it is read or can't be read is signed by its time and size, a Generate as before. (The
# known words by the file's bytes, the Ignore list by the words its lines name, in their order.) The row
# is true only while whatever lasts was made from those words: a run lets it go before it writes anything and keeps it
# once it is done, and only if neither file moved meanwhile (`RunLists`); a re-order of Anki made from other words drops
# it too (`forget_run_lists`), since only the Generate after it puts the cards back.
RUN_LISTS_META = "last_run_lists"
# ... and apart from it a digest of the learner's own marks that run read among the known words
# (`word_marks.marks_digest`): what the window's start asks, so that a ✓ made just before a close is made up for and the
# words a sync brought wait for their own switch (`marked_since`). Always what the run read, whatever moved since.
RUN_HAND_META = "last_run_hand"
_NO_WORDS = "none"      # the digest of a file that isn't there, or names no word (a first ✓ or ⊘ taken back leaves one)


def lists_stat(known_file, ignore_file, script="asis"):
    """[the known words' `known_signature`, the Ignore list's [mtime, size] (None: no file)], as the run signature
    signs them. Stat only."""
    try:
        st = os.stat(ignore_file)
        ignore = [st.st_mtime, st.st_size]
    except OSError:
        ignore = None
    return [known_signature(known_file, script), ignore]


def _lists_read(known_file, ignore_file, script):
    """(`lists_stat`, [the known words' digest, the Ignore list's]) of the files as they stand — None when one moved
    while they were read, or can't be read."""
    def held(path):
        try:
            with open(path, "rb") as f:
                return f.read()
        except FileNotFoundError:
            return None

    def digest(raw):
        return hashlib.sha256(raw).hexdigest() if raw else _NO_WORDS

    def no_entry(raw):
        try:
            data = json.loads(raw.decode("utf-8-sig"))
        except ValueError:
            return False
        return (data.get("words") if isinstance(data, dict) else data) == []

    def entries(raw):       # the list's words as a run reads its lines: a ⊘ taken back may leave a line end after the last
        try:
            lines = [line.strip() for line in raw.decode("utf-8-sig").splitlines()]
        except ValueError:
            return raw
        return "\n".join(line for line in lines if line and not line.startswith("#")).encode("utf-8")
    stats = lists_stat(known_file, ignore_file, script)
    try:
        known, kana, ignore = held(known_file), held(kana_sentences_path(known_file)), held(ignore_file)
    except OSError:
        return None
    if lists_stat(known_file, ignore_file, script) != stats:
        return None
    if known is not None and len(known) < 1000 and no_entry(known):
        known = None
    return stats, [_digest([script, digest(known), kana and digest(kana)]), digest(ignore and entries(ignore))]


def as_the_run_read(language, known_file, ignore_file, script, stats, store=None):
    """`stats` (`lists_stat`, as the caller read them) as the run signature signs them: a file that moved since the
    last run and holds what that run read is signed as it was then, every other one by its time and size. `store`: the
    run's own open token store (ONE-READ), else a reader of its own."""
    try:
        kept = json.loads((read_meta_text(language, RUN_LISTS_META) if store is None else
                           store.get_meta(RUN_LISTS_META)) or "null")
        if not kept or [was for was, _digest_then in kept] == stats:
            return stats
        now = _lists_read(known_file, ignore_file, script)
        if now is None or now[0] != stats:
            return stats
        return [was if then == digest else stat for (was, then), stat, digest in zip(kept, stats, now[1])]
    except Exception:
        return stats


def reads_as_the_run(language, known_file, ignore_file, script, stats):
    """Whether the two files as they stand (`stats`) hold what the last run kept (`RUN_LISTS_META`); False with no
    row."""
    try:
        kept = json.loads(read_meta_text(language, RUN_LISTS_META) or "null")
        return bool(kept) and [was for was, _digest_then in kept] == \
            as_the_run_read(language, known_file, ignore_file, script, stats)
    except Exception:
        return False


def marked_since(language):
    """Whether a mark of the learner's among the known words came, or went, since the last run read them (MARK-AT-CLOSE;
    the Ignore list is the run signature's "lists"). True when it can't be told."""
    try:
        kept = read_meta_text(language, RUN_HAND_META)
        from app import anki_sync
        from app.services import word_marks
        return not kept or kept != word_marks.marks_digest(anki_sync._known_path(language))
    except Exception:
        return True


class RunLists:
    """One run's hold of `RUN_LISTS_META` (§ above), made before the run is signed. `let_go()`: before it writes
    anything; `keep(signed)`: once all it writes is written, with what it signed (the signature's own two)."""

    def __init__(self, store, known_file, ignore_file, script):
        self._store, self._files = store, (known_file, ignore_file, script)
        self.stats = lists_stat(*self._files)
        self._read = None
        self._hand = ""

    def let_go(self):
        if self._store is None or self._read is not None:
            return
        try:
            kept, hand = json.loads(self._store.get_meta(RUN_LISTS_META) or "null"), self._store.get_meta(RUN_HAND_META)
            self._store.set_meta(RUN_LISTS_META, "")
            self._store.set_meta(RUN_HAND_META, "")
            self._read = _lists_read(*self._files)
            if self._read is not None and kept and hand and kept[0][1] == self._read[1][0]:
                self._hand = hand               # (the very known words the last run read: not parsed for it again)
            elif self._read is not None:
                from app.services import word_marks
                self._hand = word_marks.marks_digest(self._files[0])
        except Exception as e:                  # (a store that can't be written can't be stamped either)
            print(f"Warning: what this run reads of your words couldn't be kept ({e}).")

    def keep(self, signed):
        if self._read is None or self._read[0] != self.stats:
            return                              # (moved since it was signed: that change owes its Generate, undone or not)
        try:
            self._store.set_meta(RUN_HAND_META, self._hand)
            if lists_stat(*self._files) != self.stats:
                return
            self._store.set_meta(RUN_LISTS_META, json.dumps(list(zip(signed, self._read[1]))))
        except Exception as e:
            print(f"Warning: what this run read of your words couldn't be kept ({e}).")


def forget_run_lists(language):
    """Something that lasts was made from other known words than the last run's (a re-order of Anki): their Undo owes
    a Generate again."""
    if not read_meta_text(language, RUN_LISTS_META):
        return                                  # nothing kept (a re-order after the first): the store stays closed
    store = open_store(language)
    try:
        if store.get_meta(RUN_LISTS_META):
            store.set_meta(RUN_LISTS_META, "")
    finally:
        store.close()


# A studied Japanese card written in kana alone counts for the word its own sentence shows it to be (KANA-KNOWN; the
# rule: `anki_match.card_word_in_sentence`, Junban's and the ✓ chip's). The known-words sync keeps each such card's
# word and raw sentence here, beside KnownWord.json — {"version": 1, "notes": {note id: [word, sentence]}} — so
# KnownWord.json itself stays append-only (anki_sync D2/I3); `analyzer.load_known_words` reads it.
KANA_SENTENCES_FILE = "anki_kana_sentences.json"


def kana_sentences_path(known_path):
    return os.path.join(os.path.dirname(known_path), KANA_SENTENCES_FILE)


def kana_sentence_notes(known_path, strict=False):
    """{note id: [word, raw sentence]} kept beside `known_path` (`KANA_SENTENCES_FILE`); {} when there is none or it
    can't be read (the terms then read as themselves, as before). `strict` (the sync's delta, which writes the rest
    back): a file that is there but can't be read raises ValueError instead — never {} written over it."""
    from app.path_utils import read_text
    try:
        data = json.loads(read_text(kana_sentences_path(known_path), "ja"))
        notes = data.get("notes") if isinstance(data, dict) else None
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:      # (UnicodeDecodeError is a ValueError)
        if strict:
            raise ValueError(f"{KANA_SENTENCES_FILE} can't be read: {e}") from e
        return {}
    if not isinstance(notes, dict):
        if strict:
            raise ValueError(f"{KANA_SENTENCES_FILE} holds no notes")
        return {}
    return {str(nid): [pair[0], pair[1]] for nid, pair in notes.items()
            if isinstance(pair, list) and len(pair) == 2 and all(isinstance(p, str) and p for p in pair)}


def kana_sentences(known_path):
    """{word (NFKC, stripped): its studied cards' sentences, sorted, each once} from `kana_sentence_notes`."""
    import unicodedata
    by_word = {}
    for word, sentence in kana_sentence_notes(known_path).values():
        by_word.setdefault(unicodedata.normalize("NFKC", word).strip(), set()).add(sentence)
    return {word: tuple(sorted(said)) for word, said in by_word.items()}


# --------------------------------------------------------------------------- #
# The Rarity slider's distribution — one recipe for the dashboard and the analyzer
# --------------------------------------------------------------------------- #
def preview_frequencies(store, language, user_files_dir, script="asis", settings=None, lengths=True):
    """The unknown-word distribution behind the Rarity slider's numbers. ONE recipe, shared: the
    dashboard's preview reads it, and the analyzer's automatic rarity decides from it, so the band the
    dashboard shows is the band Generate uses. Neither side keeps its own copy.

    Tokenizer-free, so the dashboard can run it (fugashi never enters the GUI process): known words
    are the store's normalized known cache when it matches KnownWord.json, else that file's terms by
    the readings the cache kept (`preview_known`); the three lists are their plain lines (the analyzer's
    own ignore set also reads a hiragana line through the tokenizer, する -> 為る, and still decides the
    list itself — this one only the band); Japanese one-character words count as the list counts them, by Settings' "List one-kanji
    words only when they're dictionary words" (`singles_rule`). None for an empty store. `settings`: the caller's read
    (`settings_manager.loaded`: the Settings page's level read hands its own), read for every switch here instead of
    settings.json (SETTINGS-OPEN 2: four reads of the file a preview, each one parsed). `lengths` (HOURS-REAL): the
    counted files' lengths too, as "lengths" (`Store.lengths`: the level's hours) — a Generate's automatic rarity asks
    none (it picks by word counts)."""
    if not store.has_tokens():
        return None
    out = store.unknown_frequencies(**preview_lists(store, language, user_files_dir, script, settings),
                                    settings=settings)
    if lengths:
        try:
            out["lengths"] = store.lengths()
        except sqlite3.Error:
            pass                                # the hours as before (Minutes per file); the counts still read
    _PREPARED.add(language)                     # (its tables decoded: `preview_prepared`)
    return out


def preview_lists(store, language, user_files_dir, script="asis", settings=None):
    """The learner's lists as `preview_frequencies` counts by them: {known_tuples, known_lemmas, ignore_set,
    skip_singles} — `unknown_frequencies`' (and `unknown_distribution`'s) keyword arguments. `settings`: as
    `preview_frequencies`'."""
    known_tuples, known_lemmas = preview_known(store, language, user_files_dir, script, settings)
    return {"known_tuples": known_tuples, "known_lemmas": known_lemmas,
            "ignore_set": preview_ignore_set(user_files_dir, language, script, store, settings),
            "skip_singles": language == "ja" and singles_rule(settings)}


def preview_known(store, language, user_files_dir, script="asis", settings=None):
    """(known (lemma, reading)s or None, known lemmas) as a look counts them, without a tokenizer: the store's cached
    normalization while KnownWord.json is the file the last Generate read. Changed since (a ✓ in the window): each term
    the file holds as known now by the reading that Generate kept of it (`Store.kept_terms`), so a ✓ takes no other
    word out of the counts (する is known as 為る, 時間 through 時間帯), and a term it never read by its spelling. No
    reading kept (an old store, a changed switch): every term by its spelling (`preview_known_approx`)."""
    path = os.path.join(user_files_dir, "KnownWord.json")
    signature = known_signature(path, script)
    suffix = store.known_suffix(settings)
    cached = store.get_cached_known(signature, suffix)
    if cached is not None:
        return cached
    try:
        got = _known_by_kept(store, path, language, script, signature, suffix)
    except Exception:
        got = None                              # (a file or a value that won't read)
    return got or (None, preview_known_approx(user_files_dir, language, script))


def _known_by_kept(store, path, language, script, signature, suffix):
    """`preview_known`'s sets from the kept readings, or None when none are kept. Made once a change of the file or of
    the readings (`_KNOWN_KEPT`); sets of the caller's."""
    terms, raw = store.kept_terms(script, suffix)
    if not terms:
        return None
    kept = _KNOWN_KEPT.get(path)
    if kept is None or kept[0] != (language, signature) or kept[1] is not raw:
        from app import analyzer
        from app.zh_script import convert
        japanese = language == "ja"
        said_by = kana_sentences(path) if japanese else {}
        tuples, lemmas = set(), set()
        for written in _known_file_terms(path, language):
            term, asked, _said_as, _said = analyzer.known_term(written, said_by, japanese)
            read = terms.get(asked)
            if read is not None:
                tuples.update(read[0])
                lemmas.update(read[1])
            elif term:
                lemmas.add(convert(term, script))
        kept = _KNOWN_KEPT[path] = ((language, signature), raw, tuples, lemmas)
    return set(kept[2]), set(kept[3])


def prepare_preview(language, user_files_dir):
    """Decode, ahead of the Rarity slider's first refresh, what that refresh would otherwise decode before it counts:
    the analyzer's compound table (`unknown_distribution`'s compounds) and one-kanji words, and KnownWord.json's
    IGNORED entries (`ignored_entries`' file part: the names are read at each refresh anyway, so none here — ONE-READ).
    Each is decoded once per process, by whichever caller asks first, and kept as decoded — so nothing here changes a
    number. The dashboard calls it on a background thread as its window opens (MasterDashboardApp._prepare_preview).
    Never fatal."""
    try:
        if language == "ja":
            from app import analyzer
            analyzer.compound_parts()
            analyzer.single_kind(("手", "テ"))      # a one-kanji word: its table is read on the first one asked
            _PREPARED.add(language)
        _ignored_file_entries(user_files_dir, language)
    except Exception:
        pass


_PREPARED = set()                   # the languages whose preview tables this process has decoded


def preview_prepared(language):
    """Whether a preview read now decodes nothing first: `prepare_preview` or a preview read has run in this process
    (Chinese has no table to decode). Before that, a read's first step is json.loads of the reference tables — C calls
    that hold Python's lock 50–110 ms each, so the window's thread waits on them (SETTINGS-OPEN 2: the Settings
    page's level read, asked while the page builds, then waits for its build's end)."""
    return language != "ja" or language in _PREPARED


def singles_rule(settings=None):
    """Settings -> "List one-kanji words only when they're dictionary words" (exclude_single, on by default): the
    analyzer's rule for Japanese one-character words (analyzer § One-character words) — off lists every one. Read
    fresh, as the build signature's switches are: the dashboard's slider must see a change as the next Generate
    will (`settings`: the caller's fresh read, `settings_manager.loaded`)."""
    try:
        from app import settings_manager
        return bool(settings_manager.loaded(settings).get("exclude_single", True))
    except Exception:
        return True


def preview_ignore_set(user_files_dir, language, script="asis", store=None, settings=None):
    """The ignore / blacklist / graduated words as preview_frequencies reads them — cheap plain-text
    reads, each file in its own encoding, in the library's Chinese script like the analyzer reads them
    (stdlib only, so the conversion is safe in the GUI process; the tables load only if a script is
    chosen) — and KnownWord.json's IGNORED entries and, with Ignore names on, the library's names (`ignored_entries`),
    as the analyzer ignores them. `store`: the caller's open token store, read for the names (`ignored_names`);
    `settings`: the caller's read, for Ignore names."""
    from app.path_utils import read_text
    from app.zh_script import convert
    ignore = set()
    for name in ("IgnoreList.txt", "Blacklist.txt", "GraduatedList.txt"):
        try:
            for line in read_text(os.path.join(user_files_dir, name), language).splitlines():
                s = line.strip()
                if s and not s.startswith("#"):
                    ignore.add(convert(s, script))
        except Exception:
            pass
    ignore.update(convert(term, script) for term in ignored_entries(user_files_dir, language, settings, store))
    return ignore


def ignored_entries(user_files_dir, language, settings=None, store=None):
    """The dictForms of KnownWord.json's IGNORED entries, as written — Migaku's status for a word the user dismissed
    there — and, with Ignore names on, the library's names (`ignored_names`). They are ignored words, as a line of the
    Ignore list is: off the list, and never an unknown in a sentence. One reader for every ignore set — the analyzer's
    (`analyzer.load_ignored_entries`, a list's lines read the way the lists are) and the Rarity preview's
    (`preview_ignore_set`), so the slider counts what the list counts. Tokenizer-free, in the file's own encoding; a
    file that won't read ignores none of its entries.

    The file's entries are read again only when the file changes (`known_signature`, as the known-words cache is):
    every Rarity slider refresh asked, and parsing a large KnownWord.json was about a quarter of the refresh. The names
    are asked every time — the switch and the library's tables change without the file."""
    kept = _ignored_file_entries(user_files_dir, language)
    # (handed on only when given: a stand-in that takes the language alone — the parsing suite's, tests' — still fits)
    handed = {k: v for k, v in (("settings", settings), ("store", store)) if v is not None}
    return list(kept) + ignored_names(language, **handed)


def _ignored_file_entries(user_files_dir, language):
    """KnownWord.json's IGNORED dictForms (`ignored_entries`' file part), decoded again only when the file changes:
    the kept list itself (read only — callers copy it)."""
    from app.path_utils import read_text
    path = os.path.join(user_files_dir, "KnownWord.json")
    signature = (language, known_signature(path))
    kept = _IGNORED_ENTRIES.get(path)
    if kept is None or kept[0] != signature:
        try:
            data = json.loads(read_text(path, language))
        except Exception:
            data = None
        kept = _IGNORED_ENTRIES[path] = (signature, _ignored_of(data))
    return kept[1]


def _ignored_of(data):
    """The IGNORED dictForms of a parsed KnownWord.json (a dict with "words", or a list; anything else: none)."""
    entries = data.get("words", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
    return [str(e.get("dictForm") or "").strip() for e in entries
            if isinstance(e, dict) and e.get("knownStatus") == "IGNORED" and str(e.get("dictForm") or "").strip()]


def keep_ignored_entries(path, language, signature, data=None, entries=None):
    """`_ignored_file_entries`' answer kept from a parse a caller already made of the KnownWord.json at `path`
    (`analyzer.load_known_words`: a Generate whose known words missed their cache parses the file once for both,
    ONE-READ 3), under `signature` — its `known_signature`, taken before that read (a write in between is read
    again at the next ask). `entries`: the IGNORED dictForms themselves, as the token store kept them
    (`Store.cached_ignored`: a known cache's hit, ONE-READ 4), instead of `data`."""
    _IGNORED_ENTRIES[path] = ((language, signature), _ignored_of(data) if entries is None else list(entries))


def kept_ignored_entries(path, language):
    """(signature, IGNORED dictForms) kept for the KnownWord.json at `path` (`keep_ignored_entries`), or None."""
    kept = _IGNORED_ENTRIES.get(path)
    if kept is None or kept[0][0] != language:
        return None
    return kept[0][1], kept[1]


def known_figure_record(language, known_path):
    """(the record, fresh) of `Store.cached_figure` for the KnownWord.json at `known_path`: its one meta row, read
    through `read_meta_text`'s `mode=ro` connection (writes nothing, makes nothing; no tokenizer — surasura-cli's
    reading verbs count through it and open every store read only), an older schema's too (before the store is built
    again). A store that can't give it now (busy, set aside as damaged): the last one this process read, not fresh —
    never a count without its sentence words for a moment. None: no row there, and none read by this process."""
    store = store_path_for(language)
    found = _figure_row(read_meta_text(language, "known_figure", any_schema=True), lambda: known_signature(known_path))
    if found is None:
        kept = _FIGURE_KEPT.get(store)
        return (kept, False) if kept is not None else None
    _FIGURE_KEPT[store] = found[0]
    return found


def _figure_row(raw, file_signature):
    """(the record, fresh) from the figure's meta row as stored (`set_cached_known(figure=)`), `fresh` while it was
    made from `file_signature()` — or None: no row, or one of another shape. Never raises."""
    try:
        if not raw:
            return None
        signature, record = json.loads(raw)
        if not isinstance(record, dict):
            return None
        return record, signature == file_signature()
    except Exception:
        return None


_FIGURE_KEPT = {}       # a token store's path -> the figure's record last read from it (`known_figure_record`)
_IGNORED_ENTRIES = {}   # KnownWord.json's path -> (its signature, its IGNORED dictForms), for ignored_entries
_KNOWN_KEPT = {}        # KnownWord.json's path -> ((the language, its signature), the packed readings, `_known_by_kept`'s two sets)
_KNOWN_APPROX = {}      # KnownWord.json's path -> ((its signature, the script), `preview_known_approx`'s answer)
# How the analyzer reads a known term beyond the tokenizer and the settings (`known_suffix`): 1 = a sentence's speaker
# label is no word of it (analyzer ENGINE_REVISION 74); 2 = a known katakana abbreviation makes none of its pieces known
# (75); 3 = the dictionary's reading (76); 4 and 5 = words the tagger cuts are whole (77, 78). Raised when that reading changes: every known cache reads again.
KNOWN_READING = 5
_KNOWN_READ = [None]    # ((the known cache's two values as stored), their tuples, their lemmas): Store.get_cached_known
_TERMS_READ = [None]    # (the per-term cache as packed, its key, its terms): Store.kept_terms


def _known_file_terms(path, language):
    """KnownWord.json's known and carded dictForms, as written and in its order. The parse is one call that holds
    Python's lock, the window's thread waiting (STATS-LAG): its two callers keep what they make of it, once a change of
    the file, and it answers `_ignored_file_entries` too. A file that won't read raises."""
    from app.path_utils import read_text
    signature = known_signature(path)                   # (before the read: a write during it is read next time)
    data = json.loads(read_text(path, language))        # its own encoding
    entries = data.get("words", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
    terms = tuple(e["dictForm"] for e in entries                    # (an entry of another shape: left out, alone)
                  if isinstance(e, dict) and (e.get("knownStatus") == "KNOWN" or e.get("hasCard") == 1)
                  and e.get("dictForm") and isinstance(e["dictForm"], str))
    keep_ignored_entries(path, language, signature, data=data)
    return terms


def preview_known_approx(user_files_dir, language, script="asis"):
    """Known lemmas WITHOUT the tokenizer (dictForm approximation), for a look with no kept reading to go by
    (`preview_known`) — parsing KnownWord.json is the expensive bit on a big library, so it's kept off the common
    (fresh-cache) path, and made once a change of the file (`_known_file_terms`): the answer is kept by its
    `known_signature`. A file that won't read is never kept. A set of the caller's."""
    from app.zh_script import convert
    path = os.path.join(user_files_dir, "KnownWord.json")
    signature = (language, known_signature(path))       # (before the read: a write during it is read next time)
    kept = _KNOWN_APPROX.get(path)
    if kept is not None and kept[0] == (signature, script):
        return set(kept[1])
    known = set()
    try:
        for term in _known_file_terms(path, language):
            known.add(convert(term, script))
        _KNOWN_APPROX[path] = ((signature, script), frozenset(known))
    except Exception:
        pass
    return known


# --------------------------------------------------------------------------- #
# Tokenizer factory (default; injectable for tests)
# --------------------------------------------------------------------------- #
def build_signature(language, reinforce=False, script="asis", settings=None):
    """Fingerprint of the tokenizer identity that produced the cache, passed to reconcile so a
    config change invalidates stale tokens. What varies at runtime: Chinese `script`
    conversion, the sentence boundaries settings.json sets — they decide
    where every file splits — what a Japanese book's kana in parentheses become, whether a
    katakana name is one word (logic.names_katakana), whether a phrase or a title is
    (logic.phrases_and_titles) and whether a pronoun + a suffix is (logic.pronoun_bases; language is
    already isolated per DB; a tokenizer-LIBRARY change, or a change of a DEFAULT, is handled by
    bumping SCHEMA_VERSION, which rebuilds). Normalized so ja ignores a stray script. Chinese
    `reinforce` is retired: every store reads "reinforce=False", the string a store built as shipped
    already holds. Each suffix appears ONLY when it departs from the default — the script when
    converting, the boundaries when edited, the readings when not hiragana only, the katakana names,
    the phrases or the pronouns when off — so a store built as shipped keeps its exact old signature
    and upgrading never rebuilds anyone's index (spec I2). `settings`: a run's one read of settings.json (ONE-READ);
    None reads it here, once for every switch."""
    from app.zh_script import effective
    try:
        from app import settings_manager
        settings = settings_manager.loaded(settings)
    except Exception:
        settings = None             # (each switch then reads, and fails, as before: its default)
    sig = f"{language}|reinforce=False"
    eff_script = effective(language, script)
    if eff_script != "asis":
        sig = f"{sig}|script={eff_script}"
    boundaries = _edited_boundaries(language, settings)
    if boundaries is not None:
        sig = f"{sig}|boundaries={boundaries}"
    readings = _chosen_paren_readings(language, settings)
    if readings is not None:
        sig = f"{sig}|paren_readings={readings}"
    for key in ("names_katakana", "phrases_and_titles", "pronoun_bases"):
        if _switched_off(language, key, settings):
            sig = f"{sig}|{key}=off"
    return sig


def _edited_boundaries(language, settings=None):
    """The language's sentence boundaries as settings.json sets them (every run and the indexer split
    with these) — a sorted JSON list — or None when they are the default set in any order: load_settings
    adds any default character an old copy lacks, so the user's own 。！？!?\\n｡ counts as the default.
    Read fresh, not from the analyzer's import-time LOGIC: the dashboard's check must see a hand edit
    as the indexer it launches will (`settings`: the caller's fresh read, `settings_manager.loaded`)."""
    try:
        from app import settings_manager
        default = settings_manager.DEFAULT_SETTINGS["logic"]["sentence_boundaries"].get(language)
        current = settings_manager.loaded(settings)["logic"]["sentence_boundaries"].get(language)
    except Exception:
        return None
    if not isinstance(current, str) or not isinstance(default, str) or set(current) == set(default):
        return None
    return json.dumps(sorted(set(current)), ensure_ascii=False)


def _chosen_paren_readings(language, settings=None):
    """What a Japanese book's kana in parentheses right after kanji become when settings.json chooses
    other than the default (logic.paren_readings: "any" or "off" — analyzer.strip_text_conventions
    reads it), else None: hiragana only, an unknown value, or a Chinese store the rule never reaches.
    Read fresh, as the boundaries are. The analyzer (its known options) is imported only for a choice that isn't the
    default: the window asks before its first frame (`shell.reread_check`), and that import held the frame (START-FIRST)."""
    if language != "ja":
        return None
    try:
        from app import settings_manager
        logic = settings_manager.loaded(settings)["logic"]
        default = settings_manager.DEFAULT_SETTINGS["logic"]["paren_readings"]
        if logic.get("paren_readings", default) == default:
            return None
        from app import analyzer
        option = analyzer.paren_readings(logic)
    except Exception:
        return None
    return None if option == default else option


def _switched_off(language, key, settings=None):
    """Whether settings.json switches off a Japanese reading rule applied as a file is tokenized — katakana names
    (logic.names_katakana: app/names.py), phrases and titles as one word (logic.phrases_and_titles) or pronouns with
    a suffix (logic.pronoun_bases) — for a Japanese store. Read fresh, as the boundaries are."""
    if language != "ja":
        return False
    try:
        from app import settings_manager
        return not settings_manager.loaded(settings)["logic"].get(key, True)
    except Exception:
        return False


# --------------------------------------------------------------------------- #
# The tokenizing pool (W1.3; the window's spec 04 §4.2; research/11, 11-W3: 3.3× on 4 workers, 67 MB each)
# --------------------------------------------------------------------------- #
# The indexer tokenizes the changed files in worker processes when there are enough of them to pay for the workers'
# start: each worker builds the same tokenizer from the parent's settings, the results come back in the files' order
# (never as they finish), and only the parent writes the store. `index_pool_workers` in settings.json: None (the
# default) sizes it from the CPU count and the free memory, 0 is one process, N is N workers.
POOL_MIN_FILES = 64          # fewer changed files: one process (a worker's start costs about what 60 files do)
POOL_WORKER_MB = 100         # measured 67 MB private per worker; the rest is headroom
POOL_BATCH_PER_WORKER = 8    # files handed out at a time per worker: what can wait for the writer is bounded
_POOL_WORKER = {}


def _free_memory_mb():
    """Physical memory free now, in MB (None when it can't be told)."""
    try:
        if os.name == "nt":
            import ctypes

            class _Status(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            status = _Status()
            status.dwLength = ctypes.sizeof(_Status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return status.ullAvailPhys // (1024 * 1024)
            return None
        return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // (1024 * 1024)
    except Exception:
        return None


EVERY_CORE_ENV = "SURASURA_EVERY_CORE"     # FIRST-START: the window's whole re-read, for that one indexer run


def every_core():
    """K5 C4 (alpha 4): Settings' *Use every core* (`use_every_core`, off): the indexer's and a look's pools take every
    logical CPU instead of half. Unreadable settings: off. FIRST-START (3.0.29): the indexer the window starts for a
    whole re-read after an update takes every core whatever the setting says (EVERY_CORE_ENV in its environment: the
    rest of Surasura waits for it), the learner's setting untouched."""
    if os.environ.get(EVERY_CORE_ENV) == "1":
        return True
    try:
        from app import settings_manager
        return bool(settings_manager.load_settings().get("use_every_core", False))
    except Exception:
        return False


def pool_workers(n_files, setting=None, cpus=None, free_mb=None, every=False):
    """How many processes tokenize `n_files` changed files: 1 is this process alone. `setting`: settings.json's
    `index_pool_workers` (None = automatic: half the logical CPUs — no fixed ceiling since 2026-10-25, the laptop's 8
    threads still give 4 — at most what a quarter of the free memory holds, and only from POOL_MIN_FILES files; N asks
    for N, never more than the CPUs, the files or what half the free memory holds). `every` (*Use every core*,
    `every_core`): automatic takes every logical CPU, at most what half the free memory holds."""
    if n_files < 2:
        return 1
    if setting is not None:
        try:
            setting = int(setting)
        except (TypeError, ValueError, OverflowError):
            setting = None
    cpus = cpus if cpus is not None else (os.cpu_count() or 1)
    free_mb = free_mb if free_mb is not None else _free_memory_mb()
    if setting is not None:
        size = min(setting, n_files, cpus)
        if free_mb is not None:
            size = min(size, max(1, int(free_mb * 0.5) // POOL_WORKER_MB))
        return max(1, size)
    if n_files < POOL_MIN_FILES:
        return 1
    size = cpus if every else max(1, cpus // 2)
    if free_mb is not None:
        size = min(size, max(1, int(free_mb * (0.5 if every else 0.25)) // POOL_WORKER_MB))
    return size if size >= 2 else 1


def _pool_start(language, reinforce, script, logic):
    """A worker's start: the parent's tokenizer settings, then the same tokenizer (`make_tokenizer`). A worker never
    outlives its parent: on Windows a killed indexer leaves its pool's pipe open, and the workers would wait on it, so
    each one watches the parent's process handle and ends with it."""
    import multiprocessing
    import threading
    parent = multiprocessing.parent_process()
    if parent is not None:
        def watch():
            parent.join()
            os._exit(1)
        threading.Thread(target=watch, name="pool-parent-watch", daemon=True).start()
    from app import analyzer
    analyzer.LOGIC.clear()
    analyzer.LOGIC.update(logic)
    _POOL_WORKER["tokenize"] = make_tokenizer(language, reinforce, script)


def _pool_tokenize(path):
    return _POOL_WORKER["tokenize"](path)


KEPT_TEXT_BATCH = 200       # texts read for the kept-text file, held before they are written: bounded at any library size


# The rows with no length for their stamp (`Store.lengths_missing`, `backfill_lengths`): every row, kept and set aside
# too, so a file that comes back counted has its length.
_MISSING_LENGTHS = ("SELECT f.path FROM files f WHERE NOT EXISTS (SELECT 1 FROM lengths l "
                    "WHERE l.path = f.path AND l.mtime = f.mtime AND l.size = f.size)")
_MISSING_SELECT = ("SELECT f.path, f.mtime, f.size, f.texts FROM files f WHERE NOT EXISTS (SELECT 1 FROM lengths l "
                   "WHERE l.path = f.path AND l.mtime = f.mtime AND l.size = f.size)")


def _chars(texts):
    """The characters of a file's sentences (`texts`: their strings), whitespace out — what a read file's reading
    speed is counted in (HOURS-REAL)."""
    return sum(map(len, "".join(texts).split()))


def _write_length(cur, key, mtime, size, length, sentences):
    """`reconcile`'s write of a file's length row (HOURS-REAL): `length` — the tokenizer's {"seconds", "spoken"}, from
    the reader's facts — with its sentences' characters. None (a file read back from its kept text, whose facts may hold
    no times, or a tokenizer that says none): a row only where none matches its stamp, untimed, spoken by its kind."""
    chars = _chars(s_text for s_text, _tokens in sentences)
    if length is not None:
        cur.execute("INSERT OR REPLACE INTO lengths(path, mtime, size, seconds, chars, spoken) VALUES(?,?,?,?,?,?)",
                    (key, mtime, size, length.get("seconds"), chars, 1 if length.get("spoken") else 0))
        return
    from app.path_utils import SUBTITLE_EXTENSIONS
    spoken = 1 if os.path.splitext(key)[1].lower() in SUBTITLE_EXTENSIONS else 0
    cur.execute("INSERT OR REPLACE INTO lengths(path, mtime, size, seconds, chars, spoken) SELECT ?, ?, ?, NULL, ?, ? "
                "WHERE NOT EXISTS (SELECT 1 FROM lengths WHERE path = ? AND mtime = ? AND size = ?)",
                (key, mtime, size, chars, spoken, key, mtime, size))


# The rows with no sieve for their stamp and the build they were counted under (`Store.sieves_missing`,
# `backfill_sieves`): two covering indexes, no row of either table.
_MISSING_SIEVES = ("SELECT f.path FROM files f WHERE NOT EXISTS (SELECT 1 FROM sieves s WHERE s.path = f.path "
                   "AND s.mtime = f.mtime AND s.size = f.size AND s.total IS f.total AND s.build = ?)")
SIEVE_BITS = 10                 # bits a lemma, _SIEVE_ROUNDS of them set: about 1 file in 100 not ruled out by chance
_SIEVE_ROUNDS = range(5)
_ESCAPED = re.compile(r'["\\\x00-\x1f]')       # what JSON writes with a backslash
_SIEVE_FORMAT = 1               # raise it when `_sieve` or `_sieve_hashes` changes: every row is then missing


def _sieve_build(build_sig):
    """The number a sieve keeps for the tokenizer identity (`build_signature`) its file was counted under."""
    return zlib.crc32(f"{_SIEVE_FORMAT}|{build_sig or ''}".encode("utf-8", "surrogatepass"))


@functools.lru_cache(maxsize=65536)
def _sieve_hashes(lemma):
    """A lemma's two hashes, the same in every process: its bits are (h + i * g) % the sieve's length."""
    n = int.from_bytes(hashlib.blake2b(lemma.encode("utf-8", "surrogatepass"), digest_size=8).digest(), "little")
    return n & 0xFFFFFFFF, n >> 32 | 1


def _sieve(counts):
    """A file's sieve: the lemmas of its `counts` ({"lemma|reading": n}). None — the file is never ruled out — when
    `Store.holding`'s byte search could find a word elsewhere: not the writer's shape, or a key JSON writes escaped."""
    if not all("|" in key and type(n) is int for key, n in counts.items()) or _ESCAPED.search("".join(counts)):
        return None
    lemmas = {key.partition("|")[0] for key in counts}
    bits = bytearray((len(lemmas) * SIEVE_BITS + 7) // 8 or 1)
    m = len(bits) * 8
    for lemma in lemmas:
        h, g = _sieve_hashes(lemma)
        for i in _SIEVE_ROUNDS:
            at = (h + i * g) % m
            bits[at >> 3] |= 1 << (at & 7)
    return bytes(bits)


def _sieve_of(blob):
    """`_sieve` of a file's counts blob, or None when it can't be read as the writer's own."""
    try:
        counts = json.loads(zlib.decompress(blob)) if blob else None
        return _sieve(counts) if isinstance(counts, dict) else None
    except (zlib.error, ValueError, RecursionError):
        return None


def _write_sieves(cur, rows):
    """Write (path, mtime, size, total, build, bits) rows, each in place of any its file had."""
    cur.executemany("DELETE FROM sieves WHERE path=?", [(row[0],) for row in rows])
    cur.executemany("INSERT INTO sieves(path, mtime, size, total, build, bits) VALUES(?,?,?,?,?,?)", rows)


def _keep_batched(texts, held, key, value):
    """Hold one file's text to keep (`reconcile`); the held ones are written (`texts.put`) once there are
    KEPT_TEXT_BATCH, so a first index of thousands of set-aside files never holds all their text at once. The caller
    writes what is left, before its commit."""
    held[key] = value
    if len(held) >= KEPT_TEXT_BATCH:
        texts.put(held)
        held.clear()


def _tokenized(paths, tokenize_file, workers):
    """Each path's tokenization, in `paths`' order: here, or in a pool of worker processes (see `reconcile`)."""
    spec = getattr(tokenize_file, "pool_spec", None)
    size = 1
    if spec is not None and len(paths) >= 2:
        if workers is None:
            from app import locks
            if locks.held_in_process("indexer"):
                try:
                    from app import settings_manager
                    setting = settings_manager.load_settings().get("index_pool_workers")
                except Exception:
                    setting = None
                size = pool_workers(len(paths), setting, every=every_core())
        else:
            size = pool_workers(len(paths), workers)
    if size <= 1:
        for path in paths:
            yield tokenize_file(path)
        return
    import copy
    import multiprocessing
    from app import analyzer
    print(f"Indexer: tokenizing {len(paths)} files in {size} processes.")
    context = multiprocessing.get_context("spawn")
    batch = size * POOL_BATCH_PER_WORKER       # results waiting for the writer: a bounded few, never the library
    with context.Pool(size, initializer=_pool_start, initargs=spec + (copy.deepcopy(analyzer.LOGIC),)) as pool:
        for start in range(0, len(paths), batch):
            for result in pool.imap(_pool_tokenize, paths[start:start + batch], chunksize=4):
                yield result


def make_tokenizer(language, reinforce=False, script="asis"):
    """Build the default `tokenize_file(path) -> {"sentences", "counts"}`, reusing the analyzer's
    real tokenizer + text extraction so the store matches what a run would produce.

    - `sentences`: the FULL tokenize_sentences output [(s_text, [(lemma,reading,surface),...]),...]
      (every token, so Generate's aggregation can reuse it verbatim).
    - `counts`: Counter('lemma|reading' -> n) over tokens whose lemma OR surface has target-language
      chars (mirrors the analyzer's file_total_words accounting) — the aggregate the preview reads.
    - Japanese, `bound`: Counter('lemma|reading' -> n) of the one-kanji words' uses that are pieces of something
      else as the file reads alone (analyzer.bound_uses) — the bound table the preview reads.
    """
    from app import analyzer, plan_rules, song_lines

    # ja lemmas carry a gloss suffix the analyzer strips; match it so store lemmas == run lemmas.
    analyzer.SANITIZE_JA = (language == "ja")
    # Japanese: each file as it reads alone, its name candidates recorded beside it (app/names.py) — the library's
    # tables are applied as the cache is read (`Store.file_tokens`), so a new table needs no re-tokenizing.
    tok = analyzer.ChineseTokenizer(reinforce_segmentation=reinforce, script=script, library=False) \
        if language == "zh" else analyzer.JapaneseTokenizer(library=False)
    has_lang, extract, bound_uses = analyzer.has_target_language, analyzer.extract_text, analyzer.bound_uses
    lemma_in_language = {}      # lemma -> has_lang(lemma), asked once per word: the count below runs on every token

    def read_text(path):
        """(text, facts): the file's text as every run reads it, and what it says of itself (a transcript of
        auto-generated captions) — what the kept text keeps."""
        facts = {}
        return extract(path, language, facts), facts

    def tokenize_text(text, facts=None):
        """`tokenize_file`'s result for a file's text and facts (`read_text`) — a kept file read back in from its kept
        text gives exactly what its file gave."""
        from app import names
        facts = facts or {}
        record = names.Record()
        record.auto = bool(facts.get("auto")) or facts.get("captions") in analyzer.AUTO_CAPTIONS
        if language == "zh":
            # Chinese: each file's runs of single characters (app/names.py § Chinese), recorded as Japanese's candidates
            sentences = list(tok.tokenize_sentences(text, names=record))
        else:
            record.clues = facts.get("clues")      # the file's own name clues, kept with its record
            sentences = list(tok.tokenize_sentences(text, names=record, clues=record.clues) if record.clues
                             else tok.tokenize_sentences(text, names=record))
        counts, bound = Counter(), Counter()
        for s_text, s_tokens in sentences:
            for lemma, reading, surface, _orth in s_tokens:
                in_language = lemma_in_language.get(lemma)
                if in_language is None:
                    in_language = lemma_in_language[lemma] = has_lang(lemma, language)
                if in_language or has_lang(surface, language):
                    counts[make_key(lemma, reading)] += 1
            if language == "ja":
                for i in bound_uses(s_text, s_tokens):
                    bound[make_key(s_tokens[i][0], s_tokens[i][1])] += 1
        result = {"sentences": sentences, "counts": counts,
                  "lines": song_lines.file_lines(sentences, facts.get("song_marks") or ())}
        if "spoken" in facts:   # the reader's own read (HOURS-REAL); a text kept from before, or rebuilt, says none
            result["length"] = {"seconds": facts.get("seconds"), "spoken": bool(facts["spoken"])}
        if plan_rules.SENTENCE_TABLE >= 1:
            # The sentence table's two numbers, counted once a file here (in the pool's workers), not at every Generate
            # (E-INDEX: sentence_table.file_words). Off, nothing is counted and the row keeps none
            try:
                from app import sentence_table
                result["words"] = sentence_table.file_words(sentences, language)
            except Exception:
                pass
        result["names"] = record.data()
        if language == "ja":
            result["bound"] = bound
        return result

    def tokenize_file(path):
        return tokenize_text(*read_text(path))

    tokenize_file.pool_spec = (language, reinforce, script)      # a pool's worker builds the same tokenizer
    tokenize_file.read_text, tokenize_file.tokenize_text = read_text, tokenize_text   # kept files (reconcile)
    return tokenize_file


def reconcile_language(language, files, path=None, reinforce=False, script="asis"):
    """Convenience: open the store and reconcile it with the default tokenizer."""
    store = open_store(language, path)
    try:
        store.reconcile(files, make_tokenizer(language, reinforce, script),
                        build_signature=build_signature(language, reinforce, script))
    finally:
        store.close()
    return store


# --------------------------------------------------------------------------- #
# Small math helpers (unchanged)
# --------------------------------------------------------------------------- #
def to_ppm(count, total_tokens):
    """Occurrences -> parts-per-million density (the scale-invariant 'how common' measure)."""
    return (count / total_tokens * 1_000_000) if total_tokens else 0.0


def coverage_percent(known_tokens, total_tokens):
    """Share of the library already understood (0-100)."""
    return (known_tokens / total_tokens * 100) if total_tokens else 0.0
