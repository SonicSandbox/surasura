"""Spoken words (SOURCE-PREF § 5): the list rows whose lean toward the kinds of content the learner set (*Sentences
from*) counts double while *Spoken words count double* is on (`sentence_score.SPOKEN`). Japanese-wide rules over a
row's lemma and the data the app ships — never the learner's own sentences. Japanese only: Chinese has none for now.

A lemma is a spoken word when
  V1  it is written all in hiragana (UniDic writes it so: おかえり, おしまい, おっと, ぺこぺこ, はっきり)
  V3  it is grammar: a word of the analyzer's aux or particle tables (`dictionary_data.aux_words`, `particle_words`)
  V4  it has a sound or feeling word's shape in katakana: XYXY (ペコペコ, ドキドキ), Xッと (ハッと, ギュッと), XッYリ /
      XンYリ (ハッキリ, ノンビリ) — never a katakana word that only ends ット (スコット, ポケット)
  V5  it is a set phrase's list row (`phrases.load()`: 方が良い, 気がする, かもしれない — the grammar ones among them)
"""
import re

_HIRAGANA = re.compile("[ぁ-ゖ][ぁ-ゖゝゞー]*")
_KATA = "[ァ-ヺー]"
_SOUND = re.compile(f"({_KATA}{{2}})\\1|{_KATA}{{1,2}}[ッっ]と|{_KATA}[ッン]{_KATA}リ")

_KEPT = []                  # [(the grammar words' lemmas, the set phrases' rows)]: read once a process


def _data():
    """(the aux and particle words' lemmas, the set phrases' list rows), read once — an empty set for data that can't
    be read (a spoken word is then found by its letters alone)."""
    if not _KEPT:
        grammar, phrase_rows = set(), set()
        try:
            from app import dictionary_data
            for table in (dictionary_data.aux_words(), dictionary_data.particle_words()):
                grammar.update(str(v[0]) for v in table.values() if v)
        except Exception:
            pass
        try:
            from app import phrases
            got = phrases.load()
            if got is not None:
                phrase_rows.update(entry.word for entry in got.entries)
        except Exception:
            pass
        _KEPT[:] = [(frozenset(grammar), frozenset(phrase_rows))]
    return _KEPT[0]


def is_spoken(lemma):
    """Whether the list row `lemma` (its UniDic lemma; a set phrase's row its lemmas joined) is a spoken word (above)."""
    if not lemma or not isinstance(lemma, str):
        return False
    if _HIRAGANA.fullmatch(lemma) or _SOUND.fullmatch(lemma):
        return True
    grammar, phrase_rows = _data()
    return lemma in grammar or lemma in phrase_rows
