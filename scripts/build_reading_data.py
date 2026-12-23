"""Distil the words the tagger reads another way than the dictionary into app/reading_data.py (DEV ONLY — never shipped).

Why this exists
---------------
UniDic holds more than one reading for some spellings and picks one by its costs: 鍛冶 comes out タンヤ, though it holds
カジ too, 獰猛 ネイモウ, 欠片 ケッペン on one line and カケラ on the next (two rows of one word). JMdict's order alone is no
evidence against the tagger (明日 あす, 肋骨 ろっこつ and 早急 さっきゅう are standard, and listed second): a reading is
corrected only where the dictionary itself speaks against it. Which words those are is a question about Japanese, not
about any learner: JMdict, UniDic and JPDB 2024 decide it, here, once.

The rule (each step's count goes to the console). A JMdict kanji spelling the tagger reads, alone, as one word:
  R1 one word      one JMdict entry has that spelling (市場, 上手, 人気 are two words each: the sentence decides) and
                   UniDic's lemma is the spelling itself; the entry's first reading isn't the tagger's, nor marked
                   irregular or out of date.
  R2 the lists     JPDB 2024 ranks the first reading best, and JMdict doesn't mark the tagger's reading common.
  R3 against it    UniDic holds the first reading for the spelling too, and the tagger's reading is none of the
                   entry's, or is marked irregular, out of date or rare, or is said in none of the longer words JMdict
                   spells with it while the first one is (鍛冶屋, 刀鍛冶).
  R4 the guards    never a one-kanji word at a reading the list can't offer (app/one_kanji_data.py: 鉱, 邑), never a
                   reading that is a person's name (本田 ほんだ), never one the word's own longer form says (無性に
                   むしょうに), never a reading that is another verb's own form, said that verb's way: まわらす is 回る's
                   causative, にらめる 睨む's potential (逆立つ is さかだつ, so さかたてる is no form of it: it moves).

Run it after scripts/build_one_kanji_data.py and build_name_data.py. The tagger is read without this table. Rebuilding
changes cached tokenization: the analyzer's ENGINE_REVISION, token_index's SCHEMA_VERSION and KNOWN_READING and the
Japanese パターン BUILDER_VERSION go up with it, and the tables keyed by a moved word's reading are made again
(COMPOUND_PARTS, the phrases). A word that leaves the table, or moves to a third reading, needs its old pair kept for
the pairs Connect and the library store hold (`reading_data.now`).

Output: app/reading_data.py (committed; ships), with the EDRDG's attribution (CC BY-SA 4.0). Inputs:
docs/assets/reference_lists/JMdict_e.gz and JPDB 2024.json (gitignored), and UniDic (unidic-lite).

Usage:  python scripts/build_reading_data.py [--jmdict PATH]
"""

import argparse
import csv
import hashlib
import json
import os
import re
import struct
import sys
from collections import defaultdict
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
OUTPUT = os.path.join(ROOT, "app", "reading_data.py")
LISTS = os.path.join(ROOT, "docs", "assets", "reference_lists")
JMDICT = os.path.join(LISTS, "JMdict_e.gz")
OLD = frozenset(("ok", "ik"))                       # out of date, irregular
AGAINST = OLD | {"rk", "sk"}                        # ... rare, search only
_VOICED = dict(zip("かきくけこさしすせそたちつてとはひふへほ", "がぎぐげござじずぜぞだじずでどばびぶべぼ"))

_GODAN = ("わうえ", "かくけ", "がぐげ", "さすせ", "たつて", "なぬね", "ばぶべ", "まむめ", "らるれ")   # 買わす 買う 買える


def _katakana(text):
    return "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in text)


def norm(kana):
    """A reading in hiragana, づ / ぢ / を as they are said: two spellings of one sound are one reading."""
    from jmdict_flags import hiragana
    return hiragana(kana).replace("づ", "ず").replace("ぢ", "じ").replace("を", "お")


def unidic_readings():
    """{orthBase: {lForm}} of UniDic's own entries, proper nouns apart (its sys.dic, read whole)."""
    import unidic_lite
    with open(os.path.join(unidic_lite.DICDIR, "sys.dic"), "rb") as f:
        raw = f.read()
    head = struct.unpack("<10I", raw[:40])
    start = 72 + head[6]
    tokens, features = raw[start:start + head[7]], raw[start + head[7]:]
    out = defaultdict(set)
    for _l, _r, _pos, _cost, at, _c in struct.iter_unpack("<HHHhII", tokens):
        text = features[at:features.index(b"\0", at)].decode("utf-8")
        fields = next(csv.reader([text])) if '"' in text else text.split(",")
        if len(fields) >= 22 and not (fields[0] == "名詞" and fields[1] == "固有名詞"):
            out[fields[10]].add(norm(fields[6]))
    return out


def _says(reading, part):
    return part in reading or (part[0] in _VOICED and _VOICED[part[0]] + part[1:] in reading)


def _votes(entries, words):
    """{spelling: [longer words said with the first reading, … with the tagger's]} over JMdict's own spellings."""
    votes, seen = {s: [0, 0] for s in words}, set()
    for e in entries:
        for spelled, _pri, _inf in e["kanji"]:
            for a in range(len(spelled)):
                for b in range(a + 2, len(spelled) + 1):
                    s = spelled[a:b]
                    if s == spelled or s not in words or (s, e["seq"]) in seen:
                        continue
                    seen.add((s, e["seq"]))
                    said, (first, mine) = norm(e["kana"][0][0]), words[s]
                    f, m = _says(said, first), _says(said, mine)
                    if f and m:                                     # one inside the other: the longer is said
                        f, m = len(first) > len(mine), len(mine) > len(first)
                    votes[s][0] += f
                    votes[s][1] += m
    return votes


def _another_verbs_form(s, mine, tagger):
    """Whether `s` at the tagger's reading `mine` is another verb's own form: 回らす マワラス, the causative of 回る
    マワル; 睨める ニラメル, the potential of 睨む ニラム."""
    row = next((r for r in _GODAN if s[-1:] == "す" and s[-2:-1] == r[0] or s[-1:] == "る" and s[-2:-1] == r[2]), None)
    if row is None:
        return False
    verb = s[:-2] + row[1]
    nodes = list(tagger(verb))
    if len(nodes) != 1 or nodes[0].feature.pos1 != "動詞" or nodes[0].feature.lemma != verb:
        return False
    return norm(mine) == norm(nodes[0].feature.lForm)[:-1] + s[-2:]


def build(entries, tagger, jpdb, unidic, one_kanji, names, log):
    """{spelling: [the tagger's reading, the dictionary's]} (§ The rule). `jpdb`: {spelling: {reading: rank}}."""
    import jmdict_flags
    by_kanji, _ = jmdict_flags.index(entries)
    han = re.compile(f"[{jmdict_flags.HAN}]")
    met = {}
    for s, found in by_kanji.items():
        if not han.search(s):
            continue
        found = [e for e in found if not any(k == s and "sK" in inf for k, _p, inf in e["kanji"])]     # vet: ok — a word's one or two entries, run by hand
        nodes = list(tagger(s)) if found else ()
        if len(nodes) != 1:
            continue
        f = nodes[0].feature
        if not f.lForm or f.lForm == "*" or f.orthBase != s or f.lemma != s:
            continue
        found = [[r for r in e["kana"] if not r[3] and (not r[2] or s in r[2])] for e in found]
        found = [kana for kana in found if kana]
        said = {norm(f.lForm), norm(f.kanaBase or f.lForm)}
        if len(found) != 1 or norm(found[0][0][0]) in said or OLD & set(found[0][0][4]):
            continue
        met[s] = (f.lForm, found[0])
    log(f"  R1 one word of one entry, read another way: {len(met):,}")
    listed = {}
    for s, (mine, kana) in met.items():
        ranks, own = jpdb.get(s), next((r for r in kana if norm(r[0]) == norm(mine)), None)     # vet: ok — an entry's few readings, run by hand
        if ranks and min(ranks, key=ranks.get) == norm(kana[0][0]) and not (own and own[1]):
            listed[s] = (mine, kana[0][0], own)
    log(f"  R2 the lists agree: {len(listed):,}")
    votes = _votes(entries, {s: (norm(first), norm(mine)) for s, (mine, first, _o) in listed.items() if len(s) > 1})
    against = {}
    for s, (mine, first, own) in listed.items():
        f, m = votes.get(s, (0, 0))
        if norm(first) in unidic.get(s, ()) and (own is None or AGAINST & set(own[4]) or (f and not m)):
            against[s] = (mine, _katakana(first))
    log(f"  R3 the dictionary speaks against the tagger's: {len(against):,}")
    longer = defaultdict(set)                                   # the word's own form with kana after it (無性に)
    for e in entries:
        for spelled, _p, _i in e["kanji"]:
            m = re.match(r"^(.*?)([ぁ-ゖ]+)$", spelled)
            if m and m.group(1) in against:
                longer[m.group(1)].update((m.group(2), r[0]) for r in e["kana"])
    out = {}
    for s, (mine, first) in sorted(against.items()):
        own = jmdict_flags.hiragana(mine)
        if len(s) == 1 and (s, first) not in one_kanji:
            continue
        if own in names.get(s, ()) or any(r == own + tail for tail, r in longer[s]):
            continue
        if _another_verbs_form(s, mine, tagger):
            continue
        out[s] = [mine, first]
    log(f"  R4 past the guards: {len(out):,}")
    return out


def main(argv=None):
    import jmdict_flags
    from app import analyzer, name_data, one_kanji_data
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--jmdict", default=JMDICT)
    args = parser.parse_args(argv)
    analyzer._DICTIONARY_READINGS[:] = [{}]         # the tagger as it reads without this table
    jpdb = defaultdict(dict)
    with open(os.path.join(LISTS, "JPDB 2024.json"), encoding="utf-8") as f:
        for i, entry in enumerate(json.load(f), 1):
            if isinstance(entry, list):
                jpdb[entry[0]].setdefault(norm(entry[1]), i)
    names = defaultdict(set)
    for line in name_data.show_names():
        spelling, _tab, readings = line.partition("\t")
        names[spelling].update(jmdict_flags.hiragana(r) for r in re.split(r"[,\s;|]+", readings))
    created, entries = jmdict_flags.created(args.jmdict), jmdict_flags.load(args.jmdict)
    print(f"JMdict: {len(entries):,} entries, created {created}")
    table = build(entries, analyzer.Tagger(), jpdb, unidic_readings(), one_kanji_data.words(), names, print)
    body = json.dumps(table, ensure_ascii=False, sort_keys=True)
    revision = f"{date.today().isoformat()}-{hashlib.sha1(body.encode('utf-8')).hexdigest()[:8]}"
    with open(OUTPUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(TEMPLATE.format(revision=revision, created=created or "", count=len(table),
                                rows="".join(f"    {json.dumps(k, ensure_ascii=False)}: "
                                             f"{json.dumps(v, ensure_ascii=False)},\n" for k, v in table.items())))
    print(f"Wrote {OUTPUT}: {len(table)} words, revision {revision}")
    return 0


TEMPLATE = '''"""Words the tagger reads another way than the dictionary — GENERATED, DO NOT EDIT BY HAND.

Regenerate with:  python scripts/build_reading_data.py   (after build_one_kanji_data.py and build_name_data.py)

Revision: {revision}
  READINGS  {count} words -> {{{{spelling: [the tagger's reading, the dictionary's]}}}} (katakana): a word of one JMdict entry
            whose reading there the tagger doesn't give, though UniDic holds it, where the dictionary itself speaks
            against the tagger's — 鍛冶 is カジ, never タンヤ (the rule: scripts/build_reading_data.py). The tagger reads
            the word so (app/analyzer.py § The dictionary's reading).

Derived from JMdict (JMdict created {created}), a dictionary of the JMdict/EDICT project, property of the Electronic
Dictionary Research and Development Group (EDRDG), used in conformance with the Group's licence: Creative Commons
Attribution-ShareAlike 4.0 International (CC BY-SA 4.0), https://creativecommons.org/licenses/by-sa/4.0/ —
https://www.edrdg.org/edrdg/licence.html, https://www.edrdg.org/jmdict/j_jmdict.html. Changes: only the spelling and
the first reading of the words the tokenizer reads otherwise are kept (no glosses). This table is shared under the same
licence.
"""

REVISION = "{revision}"
JMDICT_CREATED = "{created}"
COUNT = {count}

_READINGS = {{
{rows}}}


def readings():
    """{{spelling: [the tagger's reading, the dictionary's]}} — every word (the table itself: never change it)."""
    return _READINGS


def now(word, reading):
    """The reading a (Word, Reading) pair kept from before the table has now: (鍛冶, タンヤ) is (鍛冶, カジ). Any other
    pair's own."""
    entry = _READINGS.get(word)
    return entry[1] if entry is not None and entry[0] == reading else reading
'''.replace("{{{{", "{{").replace("}}}}", "}}")


if __name__ == "__main__":
    sys.exit(main())
