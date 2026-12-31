"""The walk's compiled half (`app/walk_native.py`, native/walk) does what the Python it stands in for does.

Skipped where it isn't built (scripts/build_walk.py): Generate then runs the Python, which tests/test_walk_core.py
holds. What these prove: a store's row read by the library is the row the Python reads — its name joins, its songs'
lines, its kept numbers; a damaged row is refused, never half read; a line it counts is `LineWords`' count."""
import json
import random
import zlib
from array import array

import pytest

from app import names, sentence_table, walk_core, walk_native
from app.token_index import _RUN, _int32s, _spliced

np = pytest.importorskip("numpy")
pytestmark = pytest.mark.skipif(walk_native.library() is None, reason="native/walk is not built here")

LINES = [
    [("今日", "今日"), ("は", "は"), ("星", "星"), ("之", "之"), ("宮", "宮"), ("に", "に"), ("行く", "行っ"), ("て", "て"),
     ("居る", "い"), ("。", "。")],
    [("三", "三"), ("人", "人"), ("です", "です")],
    [("フランク", "フランク"), ("ライアン", "ライアン"), ("警部", "警部"), ("が", "が"), ("来る", "来"), ("た", "た")],
    [("ab", "ab"), ("？", "？"), ("見る", "見"), ("て", "て"), ("来る", "き"), ("た", "た")],
]


class _Store:
    def __init__(self, language, tables=None):
        self.language, self._names, self.switches = language, tables or {}, (True, True, True)

    def names_tables(self):
        return self._names


class _Walk:
    def __init__(self, tokens):
        self.types, self.own, self.ids = [None] + tokens, [], {}

    def intern(self, token):
        token = tuple(token)
        if token not in self.ids:
            self.ids[token] = _RUN + len(self.own)
            self.own.append(token)
        return self.ids[token]

    def token(self, i):
        return self.own[i - _RUN] if i >= _RUN else self.types[i]


def _row(texts, sentences, spans=(), language="ja"):
    """A store's row (names, texts, ids, words) of `sentences`, lists of (type id, token)."""
    data = [text.encode("utf-8") for text in texts]
    ends, starts = np.cumsum([len(d) for d in data]).tolist(), np.cumsum([0] + [len(s) for s in sentences]).tolist()
    return (zlib.compress(json.dumps({"n": [1, {"x": "s"}], "s": spans, "z": "\\\""}, ensure_ascii=bool(len(texts) % 2)
                                     ).encode("utf-8")),
            zlib.compress(_int32s([len(texts)] + ends) + b"".join(data)),
            zlib.compress(_int32s([len(texts)] + starts + [i for s in sentences for i, _t in s])),
            zlib.compress(sentence_table.file_words([(text, [t for _i, t in s]) for text, s in zip(texts, sentences)],
                                                    language)))


def _library():
    tokens = sorted({(lemma, "", surface, lemma) for line in LINES for lemma, surface in line})
    return tokens, {token: i for i, token in enumerate(tokens, 1)}


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_row_read_by_the_library_is_the_row_python_reads(lang):
    # why: one join made otherwise is a name counted as three words, in every sentence after it on another's tokens
    tokens, number = _library()
    letters = "星之宮谷君三年"
    for seed in range(150):
        rng = random.Random(seed)
        some = ["".join(rng.choices(letters, k=rng.randint(2, 5))) for _ in range(12)]
        tables = {kind: {s: [3, s, "ヨミ", s] for s in rng.sample(some, 5)} for kind in "kjw"}
        tables.update(lang=lang, stamp=seed)
        walk, store = _Walk(tokens), _Store(lang, tables)
        reader = walk_native.Reader(walk_native.library(), np, store, walk.intern)
        rows, want, songs = [], [], []
        for _file in range(3):
            texts, sentences, spans = [], [], []
            for s in range(rng.randint(1, 6)):
                line = rng.choice(LINES)
                texts.append("".join(surface for _l, surface in line))
                sentences.append([(number[(l, "", o, l)], (l, "", o, l)) for l, o in line])
                at = 0
                while rng.random() < .8 and at + 2 <= len(line):
                    n = rng.randint(2, 5)
                    b, kind = min(at + n, len(line)), rng.choice("kjw")
                    spelling = "".join(rng.choices(letters, k=b - at)) if rng.random() < .3 else rng.choice(
                        [x for x in some if len(x) >= 2])
                    end = at + len(spelling) if kind == "w" else b
                    if end > len(line):
                        break
                    if kind == "w":
                        spans.append([s, at, end, at, end, "w", spelling, rng.choice([None, spelling, list(spelling)]),
                                      "c" * len(spelling)])
                    else:
                        spans.append([s, at, end, at, end, kind, spelling, rng.choice([None, spelling + "・"])])
                    at = at + 1 if kind == "j" and rng.random() < .5 else end   # (katakana runs never overlap)
            blank = sorted(rng.sample(range(len(texts)), 1)) if rng.random() < .3 else []
            rows.append(_row(texts, sentences, spans, lang))
            songs.append(blank)
            starts = array("i", np.cumsum([0] + [len(s) for s in sentences]).tolist())
            ids = array("i", [i for s in sentences for i, _t in s])
            by_sentence = {}
            for s, a, b, token in names.chosen(range(len(texts)), spans, tables):
                by_sentence.setdefault(s, []).append((a, b, token))
            if by_sentence:
                starts, ids = _spliced(starts, ids, by_sentence, walk.intern)
            for s, text in enumerate(texts):
                here = [] if s in blank else ids[starts[s]:starts[s + 1]].tolist()
                kept = s not in by_sentence and s not in blank
                line = sentence_table.LineWords([t for _i, t in sentences[s]], text, lang)
                codes = [a << 1 | c for a, c in zip(line.at, line.counted)] if kept else [0] * len(here)
                want.append((text, here, kept, line.total if kept else None, codes))
        got = reader.read(rows, songs)
        assert got is not None, seed
        base, starts, at = got["base"].tolist(), got["starts"].tolist(), got["text_at"].tolist()
        assert base == np.cumsum([0] + [int.from_bytes(zlib.decompress(r[1])[:4], "little") for r in rows]).tolist()
        said = []
        for s in range(base[-1]):
            a, z, kept = starts[s], starts[s + 1], bool(got["kept"][s])
            said.append((bytes(got["raw"][at[s]:at[s + 1]]).decode("utf-8"), got["ids"][a:z].tolist(), kept,
                         int(got["totals"][s]) if kept else None, got["codes"][a:z].tolist()))
        assert said == want, seed


def test_a_damaged_row_is_refused():
    # why: a refused row is read again as tokens; one half read would count another file's words
    tokens, number = _library()
    line = LINES[0]
    row = _row(["".join(o for _l, o in line)], [[(number[(l, "", o, l)], (l, "", o, l)) for l, o in line]])
    walk = _Walk(tokens)
    reader = walk_native.Reader(walk_native.library(), np, _Store("ja", {"k": {"x": [1, "x", "", "x"]}}), walk.intern)
    assert reader.read([row], [()]) is not None
    texts, ids = zlib.decompress(row[1]), zlib.decompress(row[2])
    for at, bad in ((1, row[1][:-5]), (1, b"no"), (1, zlib.compress(texts[:-1])), (1, zlib.compress(texts[:2])),
                    (1, zlib.compress(_int32s([-1]))), (2, row[2][:9]), (2, zlib.compress(ids[:-4])),
                    (2, zlib.compress(ids[:-1])), (2, zlib.compress(_int32s([1, 0, 99, 1]))),
                    (0, zlib.compress(b'{"s": [[0, 1,')), (0, zlib.compress(b"[]"))):
        damaged = list(row)
        damaged[at] = bad
        assert reader.read([row, damaged], [(), ()]) is None, (at, bad)
    for words in (None, row[3][:7], zlib.compress(zlib.decompress(row[3])[:-2]), zlib.compress(b"\2\0")):
        got = reader.read([row[:3] + (words,)], [()])       # (its numbers alone: counted at the walk)
        assert got is not None and not got["kept"].any() and not got["codes"].any()


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_line_the_library_counts_is_line_words_count(lang):
    # why: the two numbers choose the card's sentence; a line counted otherwise is another sentence
    words = [("食べる", "食べ"), ("て", "て"), ("で", "で"), ("居る", "い"), ("来る", "き"), ("人", "人"), ("年", "年"),
             ("・", "・"), ("フランク", "フランク"), ("ライアン", "ライアン"), ("さん", "さん"), ("は", "は"), ("が", "が"),
             ("。", "。"), ("ok", "ok"), ("missing", "欠"), ("的", "的"), ("因为", "因为"), ("𠮟る", "𠮟る"), ("1", "1")]
    tokens = [(lemma, "", surface, lemma) for lemma, surface in words]
    walk = _Walk(tokens)
    rng, texts, lines = random.Random(1), [], []
    for _ in range(4000):
        picked, text = [], ""
        for _n in range(rng.randint(1, 9)):
            i = rng.randrange(len(words))
            picked.append(i + 1)
            text += rng.choice(["", "", "", " ", "3", "２", "三", "①", "・", "＝"])
            if words[i][1] != "欠":
                text += words[i][1]
        texts.append(text)
        lines.append(picked)
    b = walk_core.Batch()
    b.walk = walk
    b.starts = np.cumsum([0] + [len(x) for x in lines]).astype(np.int64)
    b.ids = np.array([i for x in lines for i in x], np.int32)
    data = [t.encode("utf-8") for t in texts]
    b.raw, b.text_at = np.frombuffer(b"".join(data), np.uint8), np.cumsum([0] + [len(d) for d in data]).astype(np.int64)
    b.codes, b.totals = np.zeros(len(b.ids), np.uint16), np.zeros(len(lines), np.int64)
    b.kept = np.zeros(len(lines), bool)
    reader = walk_native.Reader(walk_native.library(), np, _Store(lang), walk.intern)
    asked = np.arange(0, len(lines), 1 if lang == "ja" else 2, dtype=np.int64)
    reader.recount(b, asked, lang, _RUN)
    assert not b.kept[1::2].any() or lang == "ja"
    assert b.kept[asked].mean() > .3
    for s in np.flatnonzero(b.kept).tolist():
        line = sentence_table.LineWords([walk.token(i) for i in lines[s]], texts[s], lang)
        codes = b.codes[b.starts[s]:b.starts[s + 1]].tolist()
        assert (int(b.totals[s]), codes) == (line.total, [a << 1 | c for a, c in zip(line.at, line.counted)]), texts[s]
        assert list(line.head) == list(range(len(codes))), texts[s]
