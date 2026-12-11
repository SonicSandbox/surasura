"""The sentence table, made cheap at Generate (E-SPEED): the same numbers and the same bytes as the way first built.

What these prove:
  - the one pass that counts a line's two numbers (`LineWords`: words besides the word, where it starts) gives every
    line of the real ja + zh files the numbers the rule written out whole gives (`LineWords._linked`, kept for a line
    that holds a name link) — with and without people's names, for every word and every set-phrase span in it;
  - the lines that take the rule's corners (a token the text doesn't hold, a helping verb after て, a counter after
    its number, a person with a title, a call, a name link) agree too;
  - the table packed from real lines is the same bytes as before the speed work (its content pinned: the head, the
    sources, the formulas and every block, decompressed — so a zlib of another build can't move it). The lines are the
    real files as tokenized when the pin was taken (`sentence_table_lines.json`): a change to the parsing, or a PC
    whose dictionary splits a line otherwise, never moves the pin;
  - a line offered for several words keeps each word's own numbers and co-words, and the finish lets go of the packed
    lines (another line can still be added after it) and works in little more memory than the lines themselves.

What a wrong answer would cost a learner: the card's sentence chosen on a wrong count of what it says about the word,
or a Generate that holds hundreds of MB more at its end than it did — the slow PC the app is meant for runs out.
"""
import hashlib
import json
import os
import tracemalloc
import zlib

import pytest

from app import plan_rules
from app import sentence_table as st

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESOURCES = os.path.join(REPO, "tests", "Test Resources")
FILES = {
    "ja": ("sentence_words.txt", "context_test.txt", "runaway_transcript.txt", "phrases_sample.srt",
           "placed_episode.srt", "rare_compound_episode.ja.srt", "readings_sample.srt", "repeated_lines.ja.srt",
           "utterances_sample.srt", "library_episode.ass", "tv_captions.ass"),
    "zh": ("sentence_words.txt", "mixed_script_transcript.txt", "chinese_text_1.txt", "night_market.srt",
           "context_test.txt"),
}


def _lines(language):
    """Every sentence of the language's real files, as the walk reads them: [(text, tokens)], tokens as the store
    keeps them (lemma, reading, surface, spelling)."""
    from app import analyzer
    tokenizer = analyzer.JapaneseTokenizer() if language == "ja" else analyzer.ChineseTokenizer()
    out = []
    for name in FILES[language]:
        for text, tokens in analyzer._tokenize_file(tokenizer, os.path.join(RESOURCES, language, name), language):
            out.append((text, [tuple(t) for t in tokens]))
    return out


@pytest.fixture(scope="module", params=["ja", "zh"])
def real(request):
    language = request.param
    return language, _lines(language)


def _whole(tokens, text, language, people):
    """The rule written out whole, asked of any line (the one pass asks it only of a line holding a name link)."""
    words = st.LineWords.__new__(st.LineWords)
    words.tokens = tokens
    words._linked(tokens, text, *st._lists(language), people)
    return words


def _answers(words, tokens):
    keys = list(dict.fromkeys((t[0], t[1]) for t in tokens))
    spans = [(a, a + n) for n in (1, 2, 3) for a in range(len(tokens))]
    return (list(words.at), [bool(c) for c in words.counted], words.total, [words.of_word(k) for k in keys],
            [words.of_span(a, b) for a, b in spans], words.of_word(("無い語", "ナイゴ")))


def _people(lines):
    """Names to ask the person rule with: every katakana surface of two or more (taken as its lemma), and 私 — a word
    the library would never name, so a line about it counts it and a call to it does not."""
    import re
    kata = re.compile(r"[゠-ヿ]{2,}")
    return frozenset({t[0] for _text, tokens in lines for t in tokens if kata.fullmatch(t[2])} | {"私"})


def test_the_one_pass_gives_every_real_line_the_numbers_the_rule_written_out_whole_gives(real):
    # why: the one pass is what Generate runs a million times at 20,000 files; the rule written out whole is the one
    # the sentence study scored. Every real line, every word and every phrase span in it: the same two numbers
    language, lines = real
    assert len(lines) > 100
    for people in (frozenset(), _people(lines)):
        for text, tokens in lines:
            assert _answers(st.LineWords(tokens, text, language, people), tokens) == \
                _answers(_whole(tokens, text, language, people), tokens), text


CORNERS = [
    # (text, tokens as (lemma, reading, surface), people)
    ("駅人", [("」", "", "」"), ("駅", "エキ", "駅"), ("人", "ヒト", "人")], ()),                      # a token not in the text
    ("見ている", [("見る", "ミル", "見"), ("て", "テ", "て"), ("居る", "イル", "いる")], ()),            # a helping verb
    ("見 いる", [("見る", "ミル", "見"), ("て", "テ", "て"), ("居る", "イル", "いる")], ()),             # て not in the text
    ("走っていく", [("走る", "ハシル", "走っ"), ("て", "テ", "て"), ("行く", "イク", "いく")], ()),
    ("三人と２０分", [("人", "ニン", "人"), ("と", "ト", "と"), ("分", "フン", "分")], ()),               # counters
    ("ルーサー警部は来た", [("ルーサー", "ルーサー", "ルーサー"), ("警部", "ケイブ", "警部"), ("は", "ハ", "は"),
                          ("来る", "クル", "来"), ("た", "タ", "た")], ("ルーサー",)),                    # a person, titled
    ("ありがとう、ルーサー", [("ありがとう", "アリガトウ", "ありがとう"), ("ルーサー", "ルーサー", "ルーサー")],
     ("ルーサー",)),                                                                                  # a call
    ("ルーサー！ 来て", [("ルーサー", "ルーサー", "ルーサー"), ("来る", "クル", "来"), ("て", "テ", "て")],
     ("ルーサー",)),
    ("ルーサーだ", [("ルーサー", "ルーサー", "ルーサー"), ("だ", "ダ", "だ")], ("ルーサー",)),
    ("フランク・ライアンが来た", [("フランク", "フランク", "フランク"), ("ライアン", "ライアン", "ライアン"),
                              ("が", "ガ", "が"), ("来る", "クル", "来"), ("た", "タ", "た")], ("フランク",)),
    ("Ａ＝Ｂです", [("Ａ", "エー", "Ａ"), ("Ｂ", "ビー", "Ｂ"), ("です", "デス", "です")], ()),
    ("……", [("…", "", "…"), ("…", "", "…")], ()),                                                    # marks only
    ("", [], ()),
    ("駅駅", [("駅", "エキ", "駅"), ("駅", "エキ", "駅")], ()),                                          # a word twice
    ("いるいる", [("居る", "イル", "いる"), ("居る", "イル", "いる")], ()),                              # a helper first
    ("駅は三", [("駅", "エキ", "駅"), ("は", "ハ", "は"), ("三", "サン", "三")], ()),                    # first, a numeral last
    ("ルーサー、は", [("ルーサー", "ルーサー", "ルーサー"), ("警部", "ケイブ", "警部"), ("は", "ハ", "は")],
     ("ルーサー",)),                                                                                  # a title not in the text
]


@pytest.mark.parametrize("text, tokens, people", CORNERS, ids=[c[0] or "empty" for c in CORNERS])
def test_the_rules_corners_count_in_the_one_pass_as_in_the_rule_written_out_whole(text, tokens, people):
    # why: the real files hold few of these; each is a branch of the rule (a quote mark cut off, 見ている, 三人, a
    # titled name, a call at the line's end or before a mark, a name of two pieces) the one pass takes on its own
    tokens = [(lemma, reading, surface, surface) for lemma, reading, surface in tokens]
    people = frozenset(people)
    assert _answers(st.LineWords(tokens, text, "ja", people), tokens) == \
        _answers(_whole(tokens, text, "ja", people), tokens)


def test_a_chinese_line_with_an_equals_sign_takes_the_rule_written_out_whole_and_agrees():
    # why: = is a name link for the rule; a Chinese line holding one (a formula in a transcript) goes the long way
    from app import analyzer
    (text, tokens), = analyzer.ChineseTokenizer().tokenize_sentences("他说一加一=二，老师笑了。")
    assert "=" in text
    assert _answers(st.LineWords(tokens, text, "zh"), tokens) == _answers(_whole(tokens, text, "zh", frozenset()),
                                                                          tokens)


def _pack(language, lines):
    """A table packed as the walk packs it from real lines: every word of a line that is said twice or more in the
    language's files is a row; each line offered for each of its words with the line's other words as co-words (the
    same set object for all of a line's words, as the walk passes it) and its two numbers from LineWords; a word known
    from the start (the first three rows) is left out of the formulas."""
    from collections import Counter
    said = Counter(k for _text, tokens in lines for k in {(t[0], t[1]) for t in tokens})
    keys = sorted(k for k, n in said.items() if n >= 2)
    row = {k: i for i, k in enumerate(keys)}
    p = st.Packer()
    for number, (text, tokens) in enumerate(lines):
        words = st.LineWords(tokens, text, language)
        unknown = {(t[0], t[1]) for t in tokens} - set(keys[:3])
        for key in dict.fromkeys((t[0], t[1]) for t in tokens):
            p.add(key, number % 7, number, len(text), plan_rules.text_hash_of(text), unknown, (number % 3,) * (number % 2),
                  *words.of_word(key), over=len(text) > 40)
    clauses = (lambda k: plan_rules.TRUE if k in keys[:3] else ((row[k],),) if k in row else plan_rules.FALSE)
    return p, p.finish(keys, row.get, clauses, lambda k: row.get(k, -1), lambda k: k, lambda i: i if i < 2 else None,
                       [[f"show/{n}.srt", "subtitle", None] for n in range(7)],
                       {"engine": "e47", "run_signature": "sig", "language": language},
                       places=list(range(len(keys))))


def _content(path):
    """sha256 of the table's content: its head, sources and formulas as read, and every block decompressed."""
    raw = open(path, "rb").read()
    hl, sl, fl = (int.from_bytes(raw[8 + 4 * i:12 + 4 * i], "little") for i in range(3))
    at = 20
    parts = []
    for size in (hl, sl, fl):
        parts.append(zlib.decompress(raw[at:at + size]))
        at += size
    # VERSION 5 (DSA-WALK, G11) compresses the rows in groups: each group read back into its rows, and the head as
    # VERSION 4 wrote it (one zlib a row: its size; no groups), so the pins below hold the very same content
    head = json.loads(parts[0])
    lengths = iter([lines * st._BYTES + 4 * (cows + phrs)
                    for lines, cows, phrs in zip(head["lines"], head["cows"], head["phrs"])])
    rows = []
    for n_rows, size in zip(head.pop("groups"), head["sizes"]):
        data, cut = zlib.decompress(raw[at:at + size]), 0
        at += size
        for _row in range(n_rows):
            n = next(lengths)
            rows.append(data[cut:cut + n])
            cut += n
        assert cut == len(data)
    assert at == len(raw) and head["v"] == st.VERSION == 5
    head.update(v=4, sizes=[len(zlib.compress(row, st.LEVEL)) for row in rows])
    parts[0] = json.dumps(head, separators=(",", ":"), ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(b"|".join(parts + rows)).hexdigest()


# Pinned from 3.0-dev d171b0c7 (the table as E-TABLE built it), before the speed work: re-pin only with a change of
# the table's bytes made on purpose (and its format's VERSION). Re-pinned for VERSION 4 (E-FAST: a source's digest in
# one spelling) — the head's version only: packed at VERSION 3 the same lines give d171b0c7's pins
# (ja bc918e6d…, zh 5988eb87…), and these lines' sources carry no digest. VERSION 5 (the rows in groups) read back
# as VERSION 4 wrote them (`_content`): the same pins.
PINNED = {"ja": "cf8db621212cfd2fb9213f256fe88d979028cae89f2627c1e0658314bdbcd2de",
          "zh": "1849c6566a32a81d82d5912e9c2149d5266261a693ca739991d77ccac6bd71db"}


def _frozen(language):
    """The real files' lines as tokenized when the pin was taken: [(text, tokens)]."""
    with open(os.path.join(RESOURCES, language, "sentence_table_lines.json"), encoding="utf-8") as f:
        return [(text, [tuple(t) for t in tokens]) for text, tokens in json.load(f)]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_table_packed_from_real_lines_is_the_same_bytes_as_before_the_speed_work(language, tmp_path):
    # why: the speed work changes how the lines are held and put together, never what the table says; a reader
    # (the card's pick, Swap) must read exactly what it read before
    lines = _frozen(language)
    assert len(lines) > 100
    _p, table = _pack(language, lines)
    path = str(tmp_path / st.TABLE_FILE)
    table.write(path)
    assert _content(path) == PINNED[language]


def test_a_line_offered_for_several_words_keeps_each_words_own_numbers_and_co_words(tmp_path):
    # why: the packer reuses the co-words' ids of a line offered again with the same set; a set it has not seen, or
    # one seen before another, must still get its own ids — never the last line's
    a, b, c = ("駅", "エキ"), ("人", "ヒト"), ("犬", "イヌ")
    first, second = {b, c}, {a}
    p = st.Packer()
    p.add(a, 0, 0, 5, 11, first, besides=2, starts=0)
    p.add(b, 0, 0, 5, 11, first, besides=1, starts=1)       # the same line, the same set: its ids reused
    p.add(c, 0, 1, 4, 12, second, besides=1, starts=2)
    p.add(b, 0, 2, 6, 13, first, besides=3, starts=4)       # the first set again, after another
    p.add(c, 0, 3, 6, 14, {a, b}, besides=0, starts=5)      # a new set equal to none before
    keys = [a, b, c]
    row = {k: i for i, k in enumerate(keys)}
    t = p.finish(keys, row.get, lambda k: ((row[k],),), row.get, lambda k: k, lambda i: None, [["s", "subtitle", None]],
                 {"engine": "e47", "run_signature": "sig", "language": "ja"})
    path = str(tmp_path / "t.bin")
    t.write(path)
    t = st.open_table(path)
    got = {}
    for k in range(3):
        cols, cow, _phr = t.block(k)
        at = 0
        for i in range(len(cols["src"])):
            n = int(cols["ncow"][i])
            got.setdefault(k, []).append((int(cols["number"][i]), int(cols["besides"][i]), int(cols["starts"][i]),
                                          sorted(cow[at:at + n].tolist())))
            at += n
    # co-words numbered by key: 人 0, 犬 1, 駅 2
    assert got == {0: [(0, 2, 0, [0, 1])], 1: [(0, 1, 1, [0, 1]), (2, 3, 4, [0, 1])],
                   2: [(1, 1, 2, [2]), (3, 0, 5, [0, 2])]}


def _big(lines=40000, cowords=17):
    """A packer of many lines with many co-words each (as the Chinese root: 17 a line), real keys' shape."""
    keys = [(f"語{i}", f"ゴ{i}") for i in range(900)]
    p = st.Packer()
    for n in range(lines):
        p.add(keys[n % 900], n // 50, n % 50, 20 + n % 40, n * 2654435761,
              {keys[(n * 7 + j * 13) % 900] for j in range(cowords)}, (), n % 9, n % 60)
    row = {k: i for i, k in enumerate(keys)}
    return p, keys, row


def test_the_finish_lets_go_of_the_packed_lines_and_works_in_little_more_memory_than_they_take():
    # why: the finish runs at the end of a Generate, at the run's most memory; working in 8-byte copies of every
    # line and co-word cost a 400-file Chinese library 160 MB there (the packed lines took 19 MB)
    p, keys, row = _big()
    packed = 40000 * 31 + 40000 * 17 * 4        # the lines as packed: 31 bytes a line, 4 a co-word's id
    tracemalloc.start()
    try:
        t = p.finish(keys, row.get, lambda k: ((row[k],),), row.get, lambda k: k, lambda i: None,
                     [["s", "subtitle", None]], {"engine": "e47", "run_signature": "sig", "language": "zh"})
        _now, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert sum(t.head["lines"]) == 40000
    # measured: 5.1 x packed since the speed work, 11.8 x on 3.0-dev d171b0c7 (its int64 copies) — the bound between
    assert peak < 8 * packed, (peak, packed)
    p.add(keys[0], 0, 99, 5, 1)                 # no view of the packed lines is left behind
    assert len(p) == 40001


def _state(p):
    """Everything a packer holds: its lines, groups, co-word and phrase ids and the keys in their id order."""
    return (bytes(p._lines), p._grp.tobytes(), p._gat.tobytes(), p._cow.tobytes(), p._phr.tobytes(), list(p._keys))


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_one_call_a_sentence_packs_what_one_call_a_word_packs(language, tmp_path):
    # why (COVERAGE-SPEED A): a Coverage % walk offers ~3.4x Level's lines; `add_lines` offers a sentence's in one
    # call, so it must leave the packer byte for byte as one `add` a word does — the lines, their groups, the ids in
    # the order numbered — over the hard cap or not, with phrases or none, a set seen before or new, and the ids
    # `Sets` asked for first (`ids_of`) reused, never another sentence's
    lines = _frozen(language)
    said = {}
    for _text, tokens in lines:
        for k in {(t[0], t[1]) for t in tokens}:
            said[k] = said.get(k, 0) + 1
    common = sorted(k for k, n in said.items() if n >= 3)[:3]
    one, batch = st.Packer(), st.Packer()
    held = None
    for number, (text, tokens) in enumerate(lines):
        words = st.LineWords(tokens, text, language)
        keys = list(dict.fromkeys((t[0], t[1]) for t in tokens))
        unknown = held if number % 5 == 1 and held else set(keys) - set(common)   # (every 5th: the last set again)
        held = unknown
        phrases, over, h = (number % 3,) * (number % 2), len(text) > 40, plan_rules.text_hash_of(text)
        if number % 4 == 0:
            assert batch.ids_of(unknown) == batch.ids_of(unknown)    # (Sets' question first: its ids kept for the lines)
        for key in keys:
            one.add(key, number % 7, number, len(text), h, unknown, phrases, *words.of_word(key), over=over)
        batch.add_lines(keys, number % 7, number, len(text), h, unknown, phrases, words, over=over)
        assert len(batch) == len(one)
    # the same lines and groups; only the ids' order may differ (`ids_of` numbers a set before its line's word),
    # which the table never shows: its co-words are numbered by key
    a, b = _state(one), _state(batch)
    assert len(a[0]) == len(b[0]) and a[1:3] == b[1:3] and set(a[5]) == set(b[5]) and a[5] != b[5]
    row = {k: i for i, k in enumerate(sorted(one._keys))}
    for p in (one, batch):
        t = p.finish(sorted(one._keys), row.get, lambda k: ((row[k],),), row.get, lambda k: k, lambda i: None,
                     [[f"show/{n}.srt", "subtitle", None] for n in range(7)],
                     {"engine": "e47", "run_signature": "sig", "language": language})
        t.write(str(tmp_path / f"{id(p)}.bin"))
    assert _content(str(tmp_path / f"{id(one)}.bin")) == _content(str(tmp_path / f"{id(batch)}.bin"))


def test_one_call_a_sentence_without_ids_asked_first_is_the_same_bytes_and_ids():
    # why: with no `ids_of` (Level, Word list: no `Sets`) the packer must be byte for byte, ids included, as before
    lines = _frozen("ja")
    one, batch = st.Packer(), st.Packer()
    for number, (text, tokens) in enumerate(lines):
        words = st.LineWords(tokens, text, "ja")
        keys = list(dict.fromkeys((t[0], t[1]) for t in tokens))
        unknown = set(keys)
        for key in keys:
            one.add(key, 0, number, len(text), number * 7, unknown, (), *words.of_word(key), over=number % 9 == 0)
        batch.add_lines(keys, 0, number, len(text), number * 7, unknown, (), words, over=number % 9 == 0)
    assert _state(one) == _state(batch)
    batch.add_lines([], 0, 0, 1, 1, unknown, (), words)        # (no word: nothing packed, no group)
    assert _state(one) == _state(batch)


def test_one_call_a_sentence_caps_the_two_numbers_as_one_call_a_word_does():
    # why: a line's two numbers are one byte each — 255 words besides it or more, or a word starting at or past 255
    # characters (a long book line), are kept as 255, never a struct error that stops the Generate's table
    class Far:
        def of_word(self, key):
            return (300, 400) if key[0] == "遠" else (254, 254)
    keys = [("遠", "トオ"), ("近", "チカ")]
    one, batch, same = st.Packer(), st.Packer(), set(keys)
    for key in keys:
        one.add(key, 0, 0, 900, 5, same, (), *Far().of_word(key))
    batch.add_lines(keys, 0, 0, 900, 5, same, (), Far())
    assert _state(one) == _state(batch)
    lines = st._np().frombuffer(bytes(batch._lines), st._LINE_COLUMNS)
    assert lines["besides"].tolist() == [255, 254] and lines["starts"].tolist() == [st.STARTS_PAST, 254]
