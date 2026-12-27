"""Distil OpenJLPT and JMdict into app/jlpt_data.py (DEV ONLY — never shipped): YARDSTICK, the JLPT levels measured
against the learner's own library.

Why this exists
---------------
The Stats page's JLPT tile and section count each level's words as Surasura counts words: by the token store's
(lemma, reading) keys, the analyzer's own. The window never holds the tokenizer, so each JLPT word is read ONCE, here,
by the app's own tokenizer, and the table ships the key it reaches — the card ladder's rule (app/anki_match.py: the
word as written first, its lemma second; `one_word` for a word with an ending on it, お皿 -> 皿, 挨拶する -> 挨拶) —
or, for a word misread alone, the key it has in OpenJLPT's own example lines of it (`in_a_line`: 金 alone is the name
キン, in お金が 金 カネ):

  VOCAB      every OpenJLPT word, N5 to N1: its level, spelling, reading and the key it reaches — or, for a word the
             tokenizer can't read as ONE word of that reading, the reason (CAUSES), and no key. Those words are
             counted apart (*n words Surasura can't count yet*), never as known, coming up or missing.
  GRAMMAR    every OpenJLPT grammar point: id, level, pattern, one line of meaning, its formation.
  LOANWORDS  the katakana words JMdict gives no kanji form (`jmdict_flags.is_loanword`, the parser's rule), 2 kana or
             more, no sound word (on-mim), common across Japanese — inside the top COMMON_RANK headwords of JPDB 2024
             or Jiten, never BCCWJ — each "easy" or "tricky": made-in-Japan English (ls_wasei) or a source language
             other than English is tricky (サラリーマン, アルバイト), the rest easy. *Mark loanwords as known…* starts
             with the easy ones ticked.

Inputs live in docs/assets/reference_lists/ (gitignored, the local bundle): OpenJLPT-0.3.0/ (the release's
json/vocab/n*.json, json/grammar/n*.json, meta.json, LICENSE, NOTICE.md — https://github.com/evanclan/OpenJLPT),
JMdict_e.gz, JPDB 2024.json and Jiten.json. A different OpenJLPT release is refused (`PINNED`): pin the new one here
and read its NOTICE first. Rebuilding with an unchanged tokenizer and inputs gives the same bytes (`--check` proves
it). A tokenizer change that moves a key shows in tests/test_jlpt_data.py's spot checks: rebuild then.

Usage:  python scripts/build_jlpt_data.py            (writes app/jlpt_data.py)
        python scripts/build_jlpt_data.py --check    (exit 1 when the committed table differs from a rebuild)
"""

import json
import os
import re
import sys
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

LISTS_DIR = os.path.join(ROOT, "docs", "assets", "reference_lists")
PINNED = "0.3.0"
SOURCE = os.path.join(LISTS_DIR, f"OpenJLPT-{PINNED}")
OUTPUT = os.path.join(ROOT, "app", "jlpt_data.py")
LEVELS = ("N5", "N4", "N3", "N2", "N1")
HEADWORD_LISTS = ("JPDB 2024", "Jiten")
COMMON_RANK = 20000
NUMERALS = set("〇一二三四五六七八九十百千万億兆零") | {"ゼロ"}
AUXILIARIES = {"だ", "です", "ます", "た", "ない", "ぬ", "う", "よう", "れる", "られる", "せる", "させる", "たい", "らしい"}
_KANJI = re.compile(r"[\u3400-\u9fff\uf900-\ufaff々]")
_KATAKANA = re.compile(r"^[\u30a1-\u30fa\u30fc]+$")

# Why a word reaches no key (VOCAB's last field when its key is empty). Each is a class the register lists; the
# fixable ones are word rules: a call for the tokenizer's own rules, never made here.
CAUSES = {
    "number": "a number the tokenizer never counts as a word (一, 百, ゼロ)",
    "affix": "a prefix or suffix the tokenizer never reads alone (再, 号, 相)",
    "counter": "a number with a counter, read as the counter alone (五日 -> 日, 二十日 -> 日)",
    "reading": "the tokenizer reads the spelling as another word (年 とし read ネン, 角 かど read カク)",
    "name": "the tokenizer reads the spelling as a name (大分 だいぶ read オオイタ)",
    "phrase": "several words to the tokenizer, no one word (もう一度, ごめんなさい)",
    "compound": "a compound the tokenizer splits (上等 -> 上 + 等)",
}


def katakana(text):
    return "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in text)


def _openjlpt(kind):
    meta = json.load(open(os.path.join(SOURCE, "meta.json"), encoding="utf-8"))
    if meta.get("version") != PINNED:
        sys.exit(f"OpenJLPT {meta.get('version')} found, {PINNED} pinned: read its NOTICE, then pin it here")
    rows = []
    for level in LEVELS:
        with open(os.path.join(SOURCE, "json", kind, level.lower() + ".json"), encoding="utf-8") as handle:
            rows.extend(json.load(handle))
    return rows


def _clean(text):
    """One line: NFC, tabs and line ends as spaces."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(text or ""))).strip()


# --- vocabulary ------------------------------------------------------------------------------------------------- #
class Reader:
    """The app's own tokenizer (what the token store holds) + the raw tagger (a token's own sound, which the
    analyzer's tuple doesn't keep: 応じる is 応ずる's, said おうじる)."""

    def __init__(self):
        import fugashi
        from app import analyzer
        analyzer.SANITIZE_JA = True         # as analyzer.main sets it: the store's lemmas (ノート, never ノート-note)
        self.tok = analyzer.JapaneseTokenizer()
        self.raw = fugashi.Tagger()

    def tokens(self, text):
        return self.tok.tokenize(text)

    def sound(self, text):
        return "".join(node.feature.kana or "" for node in self.raw(text))

    def proper(self, text):
        return any(node.feature.pos2 == "固有名詞" for node in self.raw(text))

    def by_reading(self, lemma, reading):
        """The key the word's reading, written in kana alone, reads as — when it is `lemma` said that way
        (明日 あした -> (明日, アシタ), 方 かた -> (方, カタ)), else None."""
        got = self.tokens(reading)
        if len(got) == 1 and got[0][0] == lemma and got[0][1] == katakana(reading):
            return got[0][0], got[0][1]
        return None


def _grammar_keys():
    """The particles (sentence_table's UniDic list) and the auxiliaries a key may be: a word the tokenizer reads as
    one of them by another name (じゃ 'well then' as で) would count every use of it."""
    from app import sentence_table
    return set(sentence_table._JA_PARTICLES.split()) | AUXILIARIES


def _plain(kana):
    """Kana in hiragana, its voicing marks off: ぐらい and くらい are one particle."""
    from app import anki_match
    return "".join(ch for ch in unicodedata.normalize("NFD", anki_match.fold_kana(kana)) if ch not in "\u3099\u309a")


def read_word(reader, word, reading):
    """(lemma, key reading, how) for a word that reaches a key — how: "" (as written), "form" (its own sound is the
    reading: 応じる -> 応ずる), "kana" (its reading in kana reaches it: 明日 あした), "L7" (one word with its ending or
    prefix off: 挨拶する, お皿) — else ("", "", cause), a CAUSES key. A word read as another particle or auxiliary
    (じゃ 'well then' read as the particle で) would count every use of that one, so it reaches none ("reading"); one
    read as itself (ほど, 位 as くらい) is that word."""
    from app import anki_match
    tokens = anki_match.ending_apart(reader.tokens(word))
    if not tokens:
        if all(ch in NUMERALS for ch in word) or word in NUMERALS:
            return "", "", "number"
        if _KANJI.search(word):
            got = reader.by_reading(word, reading)
            if got:
                return got[0], got[1], "kana"
        return "", "", "affix"
    if len(tokens) >= 2:
        token = anki_match.one_word(tokens)
        if token is None:
            whole = all(_KANJI.search(t[2] or "") for t in tokens)
            return "", "", "compound" if whole else "phrase"
        return token[0], token[1], "L7"
    lemma, key_reading, surface, orth = tokens[0][:4]
    if word not in (lemma, orth, surface) and anki_match.fold_kana(word) not in (
            anki_match.fold_kana(orth or ""), anki_match.fold_kana(surface or "")):
        return "", "", "counter" if any(ch in NUMERALS for ch in word) or word.startswith("いく") else "reading"
    if lemma in _grammar_keys() and _plain(lemma) != _plain(reading):
        return "", "", "reading"
    if _KANJI.search(word) and key_reading != katakana(reading):
        if reader.sound(word) == katakana(reading):
            return lemma, key_reading, "form"
        got = reader.by_reading(lemma, reading)
        if got:
            return got[0], got[1], "kana"
        return "", "", "name" if reader.proper(word) else "reading"
    return lemma, key_reading, ""


def in_a_line(reader, word, reading, spellings, examples):
    """(lemma, key reading) of the word in OpenJLPT's own example lines of it — the token written in one of its
    spellings and read as it, keyed by one of them (金 in お金が: 金 カネ; だまされた: 騙す ダマス), the most met first —
    else None. `spellings`: its JMdict entry's kanji spellings. A homograph's key is none (二 read in に, the
    particle; 葦 よし in よし!): its lemma is no spelling of the word."""
    spelled, sound, met = set(spellings) | {word}, katakana(reading), {}
    for text in examples:
        for lemma, key_reading, surface, orth in (t[:4] for t in reader.tokens(text)):
            if key_reading == sound and lemma in spelled and (orth in spelled or reading in (orth, surface)):
                met[lemma, key_reading] = met.get((lemma, key_reading), 0) + 1
    return max(met, key=met.get) if met else None


def _kanji_spellings(ids):
    """{JMdict entry id: its kanji spellings} for `ids`."""
    import gzip
    import xml.etree.ElementTree as ET
    out = {}
    with gzip.open(os.path.join(LISTS_DIR, "JMdict_e.gz"), "rb") as handle:
        for _event, el in ET.iterparse(handle, events=("end",)):
            if el.tag == "entry":
                seq = int(el.findtext("ent_seq"))
                if seq in ids:
                    out[seq] = [_clean(k.findtext("keb")) for k in el.findall("k_ele")]
                el.clear()
    return out


def vocab_rows(reader):
    entries = _openjlpt("vocab")
    read = [read_word(reader, _clean(e["word"]), _clean(e["reading"])) for e in entries]
    spellings = _kanji_spellings({e.get("jmdict_id") for e, got in zip(entries, read) if not got[0]})
    rows = []
    for entry, (lemma, key_reading, how) in zip(entries, read):
        word, reading = _clean(entry["word"]), _clean(entry["reading"])
        if not lemma:
            got = in_a_line(reader, word, reading, spellings.get(entry.get("jmdict_id"), ()),
                            [_clean(ex.get("ja")) for ex in entry.get("examples") or ()])
            if got:
                lemma, key_reading, how = got[0], got[1], "line"
        rows.append((entry["level"], word, reading, lemma, key_reading, how or "."))
    return rows


# --- grammar ---------------------------------------------------------------------------------------------------- #
# A pattern's text (〜ことにする, 〜ば〜ほど, 〜れる / 〜られる（passive）) becomes forms the library's tokens are
# matched against (app/jlpt.py `file_points`): each " / " a variant, a （note） or (optional part) left out, each
# 〜 a gap. A piece is read by the app's tokenizer alone and after each of PREFIXES (a piece that follows a verb reads
# differently after one: ないで alone is 無い + だ, after 行か it is ない + て) — and only the readings that find the
# point in its own OpenJLPT examples are kept. A point no reading finds there is counted apart ("?"), never ranked.
PAREN = re.compile(r"[（(][^）)]*[）)]")
PREFIXES = ("", "行か", "行き", "行っ", "行け", "行こ", "食べ", "高く", "高い", "静か", "学生")
# Sonic, 2026-12-18 § 9 Q7: the points that are also a plain word (もの 'thing', うち 'home', ところ 'place', わけ
# 'reason', こと) — a point whose every word but its grammar is one of these is shown with ≈.
PLAIN_WORDS = {"物", "内", "所", "訳", "事"}


def _variants(pattern):
    out = []
    for variant in re.split(r"\s*/\s*", pattern):
        pieces = [p.strip() for p in re.split(r"[〜～…]", PAREN.sub("", variant)) if p.strip()]
        if pieces:
            out.append(pieces)
    return out


def _piece(reader, piece, prefix, cache):
    """The piece's tokens read after `prefix` — ((lemma, surface or None), …) — or None when the prefix's tokens
    don't end where the piece starts, or the piece's don't spell it whole (a letter read into the prefix's word)."""
    key = (prefix, piece)
    if key not in cache:
        tokens = [t for sentence in reader.tok.tokenize_sentences(prefix + piece) for t in sentence[1]]
        taken, at = 0, 0
        while at < len(tokens) and taken < len(prefix):
            taken += len(tokens[at][2])
            at += 1
        got = None
        if taken == len(prefix) and tokens[at:] and "".join(t[2] for t in tokens[at:]) == piece:
            grammar = _grammar_keys() | {"です"}
            got = tuple((t[0], t[2] if t[0] in grammar and t[2] != t[0] else None) for t in tokens[at:])
        cache[key] = got
    return cache[key]


def _spoken(form):
    """`form` with では said じゃ (わけじゃない is 〜わけではない: Sonic, 2026-12-18 § 9 Q5): the tokenizer reads じゃ
    as the copula written じゃ."""
    out = []
    for piece in form:
        piece, k = list(piece), 0
        while k < len(piece) - 1:
            if piece[k] == ("で", None) and piece[k + 1] == ("は", None):
                piece[k:k + 2] = [("だ", "じゃ")]
            k += 1
        out.append(tuple(piece))
    return tuple(out)


def _examples(reader, point):
    return [sentence[1] for ex in point.get("examples") or () for sentence in reader.tok.tokenize_sentences(
        unicodedata.normalize("NFC", ex.get("ja") or ""))]


def grammar_rows(reader):
    """(GRAMMAR rows, GRAMMAR_FORMS rows)."""
    import itertools
    from app import jlpt
    cache, rows, forms = {}, [], []
    for index, g in enumerate(_openjlpt("grammar")):
        examples = _examples(reader, g)
        kept, alone = [], []
        for pieces in _variants(_clean(g["pattern"])):
            choices = [[r for r in (_piece(reader, p, pre, cache) for pre in PREFIXES) if r] for p in pieces]
            if not all(choices):
                continue
            alone.append(tuple(c[0] for c in choices))
            for form in itertools.product(*[list(dict.fromkeys(c)) for c in choices]):
                if form not in kept and any(jlpt._form_at(ex, form) is not None for ex in examples):
                    kept.append(form)
        found = bool(kept)
        kept += [form for form in map(_spoken, kept) if form not in kept]
        for form in (kept or list(dict.fromkeys(alone))):
            forms.append((str(index), " 〜 ".join(" ".join(lemma if surface is None else f"{lemma}|{surface}"
                                                          for lemma, surface in piece) for piece in form)))
        words = {lemma for form in (kept or alone) for piece in form for lemma, _s in piece} - _grammar_keys()
        plain = bool(words) and words <= PLAIN_WORDS
        flags = ("≈" if plain else "") + ("" if found else "?") or "."
        rows.append((_clean(g["id"]), g["level"], _clean(g["pattern"]), _clean(g.get("meaning")),
                     _clean(g.get("formation")), flags))
    return rows, forms


# --- loanwords -------------------------------------------------------------------------------------------------- #
def _headwords(name):
    with open(os.path.join(LISTS_DIR, name + ".json"), encoding="utf-8") as handle:
        raw = json.load(handle)
    return [entry[0] if isinstance(entry, list) else entry for entry in raw]


def loanword_rows():
    """[(spelling, "easy" | "tricky")], sorted."""
    import gzip
    import xml.etree.ElementTree as ET
    common = set()
    for name in HEADWORD_LISTS:
        common.update(_headwords(name)[:COMMON_RANK])
    out = {}
    with gzip.open(os.path.join(LISTS_DIR, "JMdict_e.gz"), "rb") as handle:
        for _event, el in ET.iterparse(handle, events=("end",)):    # (the file's own DTD names its entities)
            if el.tag != "entry":
                continue
            if el.find("k_ele") is None:
                misc = {m.text for m in el.iter("misc")}
                sources = [ls for ls in el.iter("lsource")]
                lang = "{http://www.w3.org/XML/1998/namespace}lang"
                tricky = any(ls.get("ls_wasei") == "y" or ls.get(lang, "eng") != "eng" for ls in sources)
                sound = any("on-mim" in (m or "") or "onomatopoeic" in (m or "") for m in misc)
                for r in el.findall("r_ele"):
                    spelling = unicodedata.normalize("NFC", r.findtext("reb") or "")
                    if (len(spelling) >= 2 and _KATAKANA.match(spelling) and not sound and spelling in common):
                        kind = "tricky" if tricky else "easy"
                        if out.get(spelling) != "tricky":
                            out[spelling] = kind
            el.clear()
    return sorted(out.items())


# --- the module ------------------------------------------------------------------------------------------------- #
def render(vocab, grammar, forms, loanwords):
    def block(rows):
        return "\n".join("\t".join(row) for row in rows)

    per_level = {lv: sum(1 for r in vocab if r[0] == lv) for lv in LEVELS}   # vet: ok — the build, once: 5 levels
    apart = {lv: sum(1 for r in vocab if r[0] == lv and not r[3]) for lv in LEVELS}   # vet: ok — the build, once: 5 levels
    g_level = {lv: sum(1 for r in grammar if r[1] == lv) for lv in LEVELS}   # vet: ok — the build, once: 5 levels
    easy = sum(1 for _s, k in loanwords if k == "easy")
    plain = sum(1 for r in grammar if "≈" in r[5])
    unfound = sum(1 for r in grammar if "?" in r[5])
    head = f'''"""The JLPT levels of words and grammar points, and the loanwords JMdict lists — GENERATED, DO NOT EDIT.

Regenerate with:  python scripts/build_jlpt_data.py

  VOCAB      {len(vocab):,} words of OpenJLPT {PINNED} ({", ".join(f"{lv} {per_level[lv]:,}" for lv in LEVELS)}), one line each:
             level, word, reading, then the token store's key it reaches — lemma, reading — and how
             ("." as written, "form", "kana", "L7": scripts/build_jlpt_data.py `read_word`; "line" in its own example
             lines: `in_a_line`), or an empty key and the
             reason it reaches none (`CAUSES`): {", ".join(f"{lv} {apart[lv]}" for lv in LEVELS)} words counted apart.
  GRAMMAR    {len(grammar)} grammar points ({", ".join(f"{lv} {g_level[lv]}" for lv in LEVELS)}): id, level, pattern, meaning, formation,
             flags ("≈" also a plain word: {plain} points; "?" found in none of its own examples: {unfound}, counted
             apart; "." neither).
  GRAMMAR_FORMS  {len(forms):,} forms the points are found in: the point's line number in GRAMMAR, then its pieces
             (" 〜 " between), each piece's tokens (space between) as lemma, or lemma|written form where the form is
             the grammar (app/jlpt.py `Point`). GRAMMAR_TAIL: the particles and auxiliaries a sure line of a plain-word
             point may end in.
  LOANWORDS  {len(loanwords):,} katakana words of JMdict with no kanji form, common across Japanese (top {COMMON_RANK:,} of
             JPDB 2024 or Jiten): {easy:,} easy, {len(loanwords) - easy:,} tricky (made-in-Japan English, or another
             source language).

The levels are OpenJLPT's (https://github.com/evanclan/OpenJLPT), its contributors, licensed under Creative Commons
Attribution-ShareAlike 4.0 International (CC BY-SA 4.0), https://creativecommons.org/licenses/by-sa/4.0/ — itself
built from Jonathan Waller's JLPT lists (CC BY, https://www.tanos.co.uk/jlpt/) and JMdict / KANJIDIC2 (EDRDG). There
is no official JLPT list: the levels are the community's. The loanwords are derived from JMdict, the
Japanese-multilingual dictionary of the JMdict/EDICT project, property of the Electronic Dictionary Research and
Development Group (EDRDG), used in conformance with the Group's licence (CC BY-SA 4.0,
https://www.edrdg.org/edrdg/licence.html). Changes: of OpenJLPT, only each word's spelling, reading and level and
each grammar point's id, level, pattern, meaning and formation are kept (meanings, romaji and the example sentences
dropped); the keys are Surasura's reading of each word; of JMdict, only the loanword spellings and their kind. This
table is shared under the same licence.
"""

OPENJLPT = "{PINNED}"
LEVELS = {LEVELS!r}
COMMON_RANK = {COMMON_RANK}

'''
    tail = " ".join(sorted(_grammar_keys() | {"です"}))
    return (head + f'VOCAB = """\\\n{block(vocab)}\n"""\n\nGRAMMAR = """\\\n{block(grammar)}\n"""\n\n'
            f'GRAMMAR_FORMS = """\\\n{block(forms)}\n"""\n\nGRAMMAR_TAIL = "{tail}"\n\n'
            f'LOANWORDS = """\\\n{block(loanwords)}\n"""\n')


def build():
    reader = Reader()
    grammar, forms = grammar_rows(reader)
    return render(vocab_rows(reader), grammar, forms, loanword_rows())


def main(argv):
    text = build()
    if "--check" in argv:
        with open(OUTPUT, encoding="utf-8", newline="") as handle:
            same = handle.read() == text
        print("app/jlpt_data.py matches a rebuild" if same else "app/jlpt_data.py DIFFERS from a rebuild")
        return 0 if same else 1
    with open(OUTPUT, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    print(f"wrote {OUTPUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
