"""The report's 🔍 Search tab (docs/agent instructions/Report_Search_Spec.md).

Two halves:

* **Engine** — a new `Forms` column on both result CSVs: the inflected forms a word was actually met
  in (食べ, 食べた …). It is what lets a search for 食べた find the 食べる card from real data rather
  than a guessed de-inflection. Measured on the live library when this was written: 342 of 3,704
  priority rows had a surface form that never appeared literally in their own Context 1.
* **Page** — the journey page's search folds the query and each word's spellings (its lemma, spelling,
  readings and Forms) one way: `fold`, mirrored in Python below (there is no JS engine in this suite).
  The old page's 🔍 tab (`templates/web_app.html`) retired with that page (WEBAPP-RETIRE, 3.0.29).
"""
import csv
import os
import sys
import unicodedata
from collections import Counter
from types import SimpleNamespace
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import analyzer


# --------------------------------------------------------------------------- #
# Engine: the Forms column
# --------------------------------------------------------------------------- #


def _run_analyzer(root, language, text):
    """Run the real analyzer over one real-text file in a sandbox and return both CSVs' rows."""
    high = root / "data" / language / "HighPriority"
    high.mkdir(parents=True)
    (root / "User Files" / language).mkdir(parents=True)
    results = root / "results"
    results.mkdir()
    (high / "a.txt").write_text(text, encoding="utf-8")

    with patch("app.analyzer.get_user_file", side_effect=lambda p: str(root / p)), \
         patch("app.analyzer.get_data_path",
               side_effect=lambda l=None: str(root / "data" / l) if l else str(root / "data")), \
         patch("app.analyzer.get_user_files_path",
               side_effect=lambda l=None: str(root / "User Files" / l) if l else str(root / "User Files")), \
         patch("app.analyzer.RESULTS_DIR", str(results)), \
         patch("app.analyzer.OUTPUT_CSV", str(results / "priority_learning_list.csv")), \
         patch("app.analyzer.OUTPUT_STATS", str(results / "file_statistics.txt")), \
         patch("app.analyzer.OUTPUT_PROGRESSIVE", str(results / "progressive_learning_list.csv")), \
         patch.object(sys, "argv", ["analyzer.py", "--language", language, "--min-freq", "1"]):
        analyzer.main()

    def rows(name):
        with open(results / name, encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))

    return rows("priority_learning_list.csv"), rows("progressive_learning_list.csv"), results


# One verb met in several inflections, plus the proper-noun pair the Orth tests use.
JA_TEXT = (
    "昨日は寿司を食べた。\n"
    "毎朝パンを食べる。\n"
    "もう晩ご飯を食べている。\n"
    "一緒に食べよう。\n"
    "須藤は鳥取へ行く。\n"
    "須藤がまた来た。\n"
)


@pytest.fixture
def ja_run(tmp_path):
    return _run_analyzer(tmp_path, "ja", JA_TEXT)


def test_forms_column_exists_on_both_lists_right_after_orth(ja_run):
    """Both lists feed the report; the search index reads Forms from whichever row it gets."""
    priority, progressive, _ = ja_run
    for rows in (priority, progressive):
        cols = list(rows[0].keys())
        assert "Forms" in cols
        assert cols.index("Forms") == cols.index("Orth") + 1


def test_forms_lists_an_inflected_surface_seen_in_the_content(ja_run):
    """食べた / 食べて reach the tokenizer as the stem 食べ — that stem must be searchable under 食べる."""
    priority, _, _ = ja_run
    forms = [f for r in priority if r["Word"] == "食べる" for f in r["Forms"].split("|") if f]
    assert "食べ" in forms, f"expected the stem 食べ among {forms!r}"


def test_forms_is_empty_not_nan_for_a_word_seen_only_in_its_own_spelling(ja_run):
    """A blank must be a real empty string in the CSV. The report treats NaN as absent too, but the
    file itself should never say 'nan'."""
    priority, _, _ = ja_run
    assert all(r["Forms"] != "nan" for r in priority)
    assert any(r["Forms"] == "" for r in priority), "most rows have no other form"


def test_forms_matches_between_the_two_lists(ja_run):
    """Same word, same forms, whichever list the search index happens to read it from."""
    priority, progressive, _ = ja_run
    prio = {(r["Word"], r["Reading"]): r["Forms"] for r in priority}
    for r in progressive:
        key = (r["Word"], r["Reading"])
        if key in prio:
            assert r["Forms"] == prio[key]


def test_word_stats_json_does_not_grow_a_surfaces_dump(ja_run):
    """word_stats.json was deliberately slimmed; the Counter is emitted as the CSV column instead."""
    import json
    _, _, results = ja_run
    stats = json.loads((results / "word_stats.json").read_text(encoding="utf-8"))
    assert stats, "the run should write word stats"
    assert all("surfaces" not in v for v in stats.values())
    assert all("orths" in v for v in stats.values()), "existing keys stay as they were"


def test_forms_excludes_the_lemma_and_the_displayed_spelling():
    """Those are already searchable as Word and Orth; repeating them would only add noise."""
    assert analyzer._display_forms("食べる", Counter({"食べる": 5}),
                                   Counter({"食べる": 3, "食べ": 2})) == "食べ"


def test_forms_are_commonest_first_and_capped():
    """The search matches forms as substrings, so the long tail only adds noise and bytes."""
    surfaces = Counter({f"言{'わ' * i}": 100 - i for i in range(1, 12)})
    out = analyzer._display_forms("言う", Counter({"言う": 1}), surfaces).split("|")
    assert len(out) == analyzer.FORMS_LIMIT == 8
    assert out[0] == "言わ" and out[1] == "言わわ", "commonest first"


def test_forms_ignores_blank_surfaces():
    assert analyzer._display_forms("有る", Counter(), Counter({"": 9, "有っ": 1})) == "有っ"
    assert analyzer._display_forms("有る", Counter(), Counter()) == ""
    assert analyzer._display_forms("有る", Counter(), None) == ""


def test_chinese_rows_get_an_empty_forms_column(tmp_path, zh_resources_dir):
    """Jieba's surface IS the dictionary form, so a Chinese word never has another form. Empty is
    correct, not a bug — asserted so nobody 'fixes' it."""
    with open(os.path.join(zh_resources_dir, "context_test.txt"), encoding="utf-8") as f:
        text = f.read()
    priority, _, _ = _run_analyzer(tmp_path, "zh", text)
    assert priority
    assert all(r["Forms"] == "" for r in priority)


def test_forms_is_not_named_like_an_example_sentence():
    """Both templates collect example sentences with startsWith('Context ')."""
    assert not "Forms".startswith("Context ")


def test_engine_revision_was_bumped_for_the_forms_column():
    """A new column changes what a run outputs for unchanged inputs. Without the bump the stored run
    signature still matches and the old report — with no Forms — is served. At least the revision that brought the
    column in, never pinned exactly: every later bump would break it (each bump adds its line here). (9 was the Forms
    column; 10 keys Japanese words by
    the lemma's reading — Bugfix_Batch_2026-09-22 fix C; 11 writes library_frequency.json on every
    run, with each word's first file, score and spelling — Junban_Backlog_Spec §11.1; 12 cuts a
    leading verse number off an example sentence — Junban_Backlog_Spec §16.11; 13 keeps a word's
    prefixes and suffixes, so 新幹線 and 可能性 are words — Patterns_Quality_Spec §6.6; 14 decides each
    お / ご word once for all its spellings — Patterns_Quality_Spec §15.9 — and gives a Chinese run no
    Japanese 文 ranks; 15 is the parsing fixes: encodings, subtitle markup and the
    formats' conventions, UAX #29 sentence ends, NFKC for the tagger, numbers and symbols no words; 16 keeps
    names whole — katakana names no dictionary lists, runs the library keeps using as one, JMnedict names; 17 reads a
    stretched word as itself and 𠮟 as 叱, keeps quotations in a row one sentence, ignores KnownWord.json's IGNORED
    entries and reads a card field as its one word; 18 makes words of words one word (上層部, 二十歳), a sound
    word + と its word (ドキッと), and lists a compound you can already read lower; 19 reads a card's polite お / ご,
    plural or さ as its word's grammar, and lists an お / ご word you can read through its word lower; 20 makes a
    story's own kanji terms the library keeps using one word, a katakana headword no dictionary join makes one word,
    and keeps a katakana name off the head of a word written on in hiragana; 21 makes a word general text writes as
    words one word though the tagger reads it otherwise alone (出来損ない), and lets a verb's stem stand in a noun the
    dictionaries mark (立ち位置, 待ち時間); 22 lets the dictionary decide whether a card is the word it is read as —
    心する, 一気に and 揚げる are words of their own, never 心's, 一気's or 上げる's row in the "In Anki" mark; 23 reads two
    fillers cut out of one interjection as that word (まあ), an unknown sound said over and over as its sound word
    (ハァハァハァ is はあはあ), a dash drawn out inside a word as a stretch, a dash as no word, and lets the next line's
    opening bracket glued to a full stop open the next sentence; 24 gives idioms and set phrases rows of their
    own — 気がする, 腑に落ちる — and puts a word's example sentences without a new phrase first; 25 lists one-kanji
    dictionary words where they stand on their own (手, 顔, こと) and lets no one-character word the list can't offer
    keep a sentence from i+1; 26 reads Chinese like Chinese — only the dictionary makes a word (他来 is 他 + 来), a
    phrase entry with grammar in it is its words, a number is no word, a doubled form is its word, Traditional is
    written in Taiwan's standard characters, …… and ；no longer end a sentence, and a Chinese card is its one word; 27
    makes the words the tagger cuts at their grammar the dictionary's words (くだらない, 知らせる, いつも, ちなみに), a
    pronoun + a suffix the lists carry one word (何様, お前さん), reads a katakana word stretched inside without the
    stretch where that is a word (バイバ～イ), and counts a pre-noun phrase usually written in kana only in kana; 28
    shows a sound word said with と in its と form where the dictionary lists it (ドキッと, ぐっと); 29 makes a one-kanji
    word right after a number's counter a piece of the count (the 目 of ２時間目); 30 rebuilds the idiom data so a
    dictionary spelling read as other words keys no phrase (彼の方 read 彼 + の + 方); 31 reads TV captions through the
    caption cleaner, so a word's small-type reading row is no words (P1.3-1); 32, the 3.0 batch, keeps a repeated
    Japanese frequency-list word's commoner rank and lists a missing item from its cached words; 33 makes Finished
    content reference, its names the name tables' evidence as a watched episode's are; 34 marks a known sentence's set
    phrases known, as it marks its words; 35 makes Context 1 always the word's first sentence outside Only i+1; 36 keeps a
    written number that opens a sentence (20,000人, 1.5倍) whole; 37 picks example sentences order-free (F7).)"""
    assert analyzer.ENGINE_REVISION >= 9


# --------------------------------------------------------------------------- #
# Render signature: template changes must re-render
# --------------------------------------------------------------------------- #

def _sig_args():
    return SimpleNamespace()


def _fake_templates(tmp_path, page_text):
    """The journey page's folder (`templates/journey/`, what the render signature hashes since J-RETIRE)."""
    (tmp_path / "templates" / "journey").mkdir(parents=True, exist_ok=True)
    (tmp_path / "templates" / "journey" / "page.html").write_text(page_text, encoding="utf-8")
    return lambda rel: str(tmp_path / rel)


def test_render_signature_changes_when_the_template_changes(tmp_path):
    """Before this, a template-only change (like adding this tab) was invisible to both fast paths:
    Generate reopened the old HTML until something else forced a re-render."""
    with patch("app.analyzer.get_resource", side_effect=_fake_templates(tmp_path, "<p>旧版</p>")):
        before = analyzer.compute_render_signature(_sig_args())
    with patch("app.analyzer.get_resource", side_effect=_fake_templates(tmp_path, "<p>新版</p>")):
        after = analyzer.compute_render_signature(_sig_args())
    assert before != after


def test_render_signature_is_stable_when_nothing_changes(tmp_path):
    with patch("app.analyzer.get_resource", side_effect=_fake_templates(tmp_path, "<p>同じ</p>")):
        assert analyzer.compute_render_signature(_sig_args()) == \
               analyzer.compute_render_signature(_sig_args())


def test_an_unreadable_template_never_breaks_the_signature(tmp_path):
    """The signature decides whether to reopen or re-render; it must never raise."""
    with patch("app.analyzer.get_resource", side_effect=lambda rel: str(tmp_path / "missing" / rel)):
        sig = analyzer.compute_render_signature(_sig_args())
    assert "templates-unreadable" in sig


def test_the_template_fingerprint_is_render_only_not_analysis():
    """A template change must re-render, never re-analyze: it is not in the run signature."""
    import inspect
    assert "_template_fingerprint" not in inspect.getsource(analyzer.run_signature_parts)


def test_generated_report_carries_forms_to_the_browser():
    """The column must survive into the journey page's word record (its 5th cell, what its search folds in), not
    just the CSV (the old page's {keys, rows} payload before J-RETIRE)."""
    import gzip
    import json
    from app import journey_render as jr
    rows = [{"Sequence": 1, "Source File": "a.txt", "Word": "食べる", "Orth": "食べる", "Forms": "食べ|食べよ",
             "Reading": "タベ", "Occurrences (Global)": 4.0, "Occurrences (File)": 4.0, "Count (High)": 4.0,
             "Count (Low)": 0.0, "Context 1": "昨日は寿司を食べた。", "Src 1": "HighPriority/a.txt"}]
    out = jr.build("ja", rows, [{"File": "a.txt", "Total Words": 8, "Known Count": 6, "Coverage (%)": 75.0}], stamp=1)
    words = [w for blob in out.chunks for w in json.loads(gzip.decompress(blob).decode("utf-8"))["w"]]
    assert words[0][0] == "食べる" and {"食べ", "食べよ"} <= set(words[0][4])


# --------------------------------------------------------------------------- #
# Python mirror of the page's fold
# --------------------------------------------------------------------------- #

def rs_norm(s):
    """Mirror of the journey page's `fold` (a Japanese page): NFKC, katakana -> hiragana, lower-case."""
    s = unicodedata.normalize("NFKC", s if isinstance(s, str) else "")
    s = "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)
    return s.lower()


def test_the_mirror_matches_the_page(project_root):
    """If the page's rule changes, this fails until the mirror above is updated with it."""
    with open(os.path.join(project_root, "templates", "journey", "page.html"), encoding="utf-8") as f:
        page = f.read()
    assert 'const fold = (s) => kana(String(s || "").normalize("NFKC")).toLowerCase();' in page
    assert ('function kana(s) { return LANG === "ja" ? String(s || "").replace(/[\\u30a1-\\u30f6]/g, (c) => '
            'String.fromCharCode(c.charCodeAt(0) - 0x60)) : String(s || ""); }') in page


def test_a_hiragana_query_matches_a_katakana_reading_and_back():
    assert rs_norm("たべる") == rs_norm("タベル")
    assert rs_norm("ヤガル") == rs_norm("やがる")


def test_half_and_full_width_normalise_together():
    assert rs_norm("ｶﾞﾝﾊﾞﾙ") == rs_norm("がんばる")
    assert rs_norm("ＳＮＯＷ") == rs_norm("snow")




def test_a_query_finds_a_word_by_any_part_of_its_spellings_readings_or_forms(project_root):
    """The page's search: the query folded and trimmed, found inside each word's folded index line (its lemma,
    spelling, reading, kana and Forms joined) — so 食べよ finds 食べる by its Forms, たべ by its reading."""
    with open(os.path.join(project_root, "templates", "journey", "page.html"), encoding="utf-8") as f:
        page = f.read()
    assert 'const raw = String(text || "").normalize("NFKC").trim(), q = fold(raw).trim()' in page
    assert "if (!a[j].includes(q)) continue;" in page
    assert 'fold([w[0], w[1], w[2], w[3], ...(Array.isArray(w[4]) ? w[4] : [])].join("\\u0001"))' in page
    line = rs_norm("\u0001".join(["食べる", "", "タベル", "", "食べ", "食べよ"]))
    for query in ("食べよ", " たべ ", "ﾀﾍﾞﾙ"):
        assert rs_norm(query).strip() in line, query
    assert rs_norm("飲む").strip() not in line
