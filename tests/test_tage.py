"""〜たげ read as the suffix たげ, never たげる (app/analyzer.py § 〜たげ; ENGINE 64, SCHEMA 40).

UniDic reads the suffix たげ 'looking as if one wants to' (言いたげな, 聞きたげに) as the 連用形 of たげる, てあげる's casual
form 'do for (someone)' — so the list counted たげる and a card got its meaning. After a verb, before な / に / で / だ, の,
a mark, a space or the line's end it is the suffix; たげる going on into a word that takes its 連用形 (買ったげた) and
its other forms (買ったげる, 教えたげよう) stay the auxiliary. Real Japanese, made-up sentences.
"""
import pytest

from app import analyzer


@pytest.fixture(scope="module")
def tokenizer():
    analyzer.SANITIZE_JA = True
    return analyzer.JapaneseTokenizer()


def _counted(tokenizer, text):
    return [lemma for _s, tokens in tokenizer.tokenize_sentences(text) for lemma, *_rest in tokens]


@pytest.mark.parametrize("text", [
    "何か言いたげな顔をしている。",                     # before な
    "彼は聞きたげにこちらを見た。",                     # before に
    "妹は何か言いたげだった。",                         # before だ
    "言いたげで、でも黙っていた。",                     # before で
    "言いたげ",                                         # the line's end
    "言いたげ　顔をそむけた",                           # a full-width space (a 空白 word)
    "言いたげ 顔をそむけた",                            # an ASCII space (the next word's white_space)
])
def test_tage_after_a_verb_is_the_suffix_never_tageru(tokenizer, text):
    # Why: 聞きたげに made a card for たげる 'do for (someone)'; the line says 'looking as if wanting to ask'.
    counted = _counted(tokenizer, text)
    assert "たげ" in counted and "たげる" not in counted


@pytest.mark.parametrize("text, form", [
    ("服を買ったげる", "たげる"),
    ("教えたげようか", "たげよう"),
    ("昨日、妹に服を買ったげた。", "たげ"),             # the 連用形 going on into た: the auxiliary
    ("お菓子を作ったげます。", "たげ"),
])
def test_the_auxiliary_tageru_stays(tokenizer, text, form):
    tokens = [t for _s, ts in tokenizer.tokenize_sentences(text) for t in ts]
    assert ("たげる", form) in [(t[0], t[2]) for t in tokens]
    assert "たげ" not in [t[0] for t in tokens]


def test_a_line_without_tage_is_passed_back_as_it_is(tokenizer):
    words = tokenizer.tagger("窓の外で鳥が鳴いている。")
    assert analyzer._tage(words) is words


def test_tage_with_no_verb_before_it_is_left_as_read(tokenizer):
    """たげ said alone, or after a noun (物問いたげ: the tagger reads 問い as a noun, and the set phrase 物問いたげ holds the
    たげる it reads), is not touched: the rule speaks of a verb's 連用形 only."""
    for text in ("たげ", "物問いたげな目"):
        words = tokenizer.tagger(text)
        assert analyzer._tage(words) is words, text
