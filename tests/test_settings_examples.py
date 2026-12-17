"""Settings' example lines (the Settings revamp S6, BUILD-PLAN § 1.3: `app/services/settings_examples.py`): the
learner's own lines for the Length, Card line and Practising pictures, read from a real Generate's sentence table, the
shipped lines where the library has none.

What a wrong answer would cost: a length tile whose line isn't of its size (the picture says the opposite of the
choice); a *Nearest* tile that looks like *Best* (no extra new word: the choice shows no difference) or lights a word
the line doesn't hold; a Settings page that reads the library while it opens (the open's speed, G-SPEED); a stale
line after a new Generate (a word the learner knows by now); a picture that breaks on a missing or damaged table
instead of showing the shipped lines.
"""
import io
import json
import os

import pytest

from app import analyzer
from app.services import settings_examples as E
from tests import plan_file_cases as cases

RESOURCES = os.path.join(os.path.dirname(__file__), "Test Resources")


@pytest.fixture(scope="module", params=["ja", "zh"])
def run(request, tmp_path_factory):
    """RP-2's real library of one language, Generated at the shipped sentence-table level."""
    language = request.param
    root = str(tmp_path_factory.mktemp(f"examples-{language}"))
    case = f"rp2-{language}"
    cases.build(root, case)
    cases.generate(root, case, extra_env={"SURASURA_SENTENCE_TABLE": "2"})
    return language, root


def _in_root(monkeypatch, root):
    """This process reads the root's library as the window's would: its folders, and the token store the Generate
    wrote (the suite's own fixture points every test at an empty one of its own)."""
    from app import token_index
    monkeypatch.setenv("SURASURA_TEST_ROOT", root)
    monkeypatch.setenv("APPDATA", os.path.join(root, "appdata"))
    monkeypatch.setenv("LOCALAPPDATA", os.path.join(root, "localappdata"))
    monkeypatch.setattr(token_index, "store_path_for",
                        lambda language: os.path.join(root, "index", f"token_store_{language}.db"))
    E.forget()


def _lit(line, span):
    return line["text"][span[0]:span[1]]


def _check_line(line):
    """A line's spans lie inside its text, the word lit is never empty, the amber words never over it."""
    text, (a, b) = line["text"], line["word"]
    assert 0 <= a < b <= len(text), line
    for c, d in line["other"]:
        assert 0 <= c < d <= len(text) and (d <= a or b <= c), line


# --- the library's lines -------------------------------------------------------------------------------------------- #
def test_each_length_line_is_of_its_size_and_lights_a_word_of_the_list(run, monkeypatch):
    language, root = run
    _in_root(monkeypatch, root)
    got = E.examples(language)
    assert got["from"] == "library"
    for size, (low, high) in E.SIZES.items():
        line = got["length"][size]
        assert low <= len(line["text"]) <= high, (size, line)
        _check_line(line)
    own = [got["length"][s] for s in E.SIZES if not got["length"][s]["sample"]]
    assert own, "the library gave no length line"
    from app import sentence_table
    keys = sentence_table.open_table(os.path.join(root, "results", sentence_table.TABLE_FILE), language).head["keys"]
    lemmas = {k[0] for k in keys}
    for line in own:                    # the lit word is the start of a word of the list, as the text spells it
        lit = _lit(line, line["word"])
        assert any(lemma.startswith(lit) for lemma in lemmas), lit


def test_nearest_is_the_same_word_with_exactly_one_more_new_word_lit_amber(run, monkeypatch):
    """Japanese: the library has a word with a clean line and a line from another file with one more new word.
    Chinese RP-2 has none (every clean line is under eight characters): the shipped pair, whole."""
    language, root = run
    _in_root(monkeypatch, root)
    best, nearest = (E.examples(language)["line"][k] for k in ("best", "nearest"))
    for line in (best, nearest):
        _check_line(line)
    assert best["text"] != nearest["text"]
    assert best["others"] == 0 and not best["other"]
    assert nearest["others"] == 1 and len(nearest["other"]) == 1
    assert _lit(best, best["word"])[0] == _lit(nearest, nearest["word"])[0]       # one word, both tiles
    assert best["sample"] == nearest["sample"]                                    # never one of each
    if language == "ja":                # the library's own, from two files
        assert not best["sample"]
        assert (best["title"], best["episode"]) != (nearest["title"], nearest["episode"])


def test_practising_takes_one_words_lines_from_two_or_more_kinds(run, monkeypatch):
    """The store's kinds by file (a subtitle a drama, a text a book): a word met in both gets a line per tile it has
    and Balanced its cleanest — one word over every tile."""
    language, root = run
    _in_root(monkeypatch, root)

    def kinds(_language, sources, srcs, _read=None):
        return {s: ("drama" if str(sources[s][0]).endswith((".srt", ".ass")) else "book", None) for s in srcs}
    monkeypatch.setattr(E, "_kinds", kinds)
    focus = E._from_library(language).get("focus")
    if focus is None and language == "zh":      # (S6 #15: Japanese never skips — RP-2 ja has such a word)
        pytest.skip("RP-2 zh has no word in both a subtitle and a text of eight characters or more")
    assert focus is not None, language
    assert {"balanced", "speaking", "reading"} <= set(focus)
    assert focus["speaking"]["kind"] == "drama" and focus["reading"]["kind"] == "book"
    lit = {_lit(line, line["word"]) for line in focus.values()}
    stem = os.path.commonprefix(sorted(lit))                # one word, its forms (S6 #15: more than a first character)
    assert stem and all(len(stem) >= min(2, len(w)) and len(w) - len(stem) <= 3 for w in lit), lit
    for line in focus.values():
        _check_line(line)
        assert len(line["text"]) >= E.CARD_LEAST


def test_a_hit_reads_the_kept_file_and_a_new_generate_makes_it_again(run, monkeypatch):
    language, root = run
    _in_root(monkeypatch, root)
    made = []
    real = E._from_library
    monkeypatch.setattr(E, "_from_library", lambda lang, read=None: made.append(lang) or real(lang, read))
    kept = os.path.join(root, "local", f"settings_examples_{language}.json")
    if os.path.isfile(kept):            # (S6 #15: an earlier test of the module's run may have kept it — start clean)
        os.remove(kept)
    first = E.examples(language)
    assert len(made) == 1 and os.path.isfile(kept) and os.path.getsize(kept) < 16_000         # a few KB
    E.forget()                                                            # a new process: the kept file
    assert E.examples(language) == first and len(made) == 1
    was = len(made)
    table = os.path.join(root, "results", "sentences.bin")
    st = os.stat(table)
    os.utime(table, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))     # what a new Generate does to its stamp
    assert os.stat(table).st_mtime_ns != st.st_mtime_ns                       # (a whole 2 s: any file system's step)
    E.examples(language)
    assert len(made) == was + 1


def test_a_miss_reads_only_the_lists_first_rows_and_the_chosen_texts_once(run, monkeypatch):
    """The cost: the blocks of at most TOP_ROWS rows, one token-store read of only the lines it may show."""
    language, root = run
    _in_root(monkeypatch, root)
    from app import sentence_table, token_index
    asked, texts = [], []
    blocks = sentence_table.Table.blocks
    monkeypatch.setattr(sentence_table.Table, "blocks", lambda self, rows: asked.append(list(rows)) or
                        blocks(self, rows))
    some = token_index.Store.some_texts
    monkeypatch.setattr(token_index.Store, "some_texts", lambda self, a: texts.append(a) or some(self, a))
    E._from_library(language)
    assert len(asked) == 1 and len(asked[0]) <= E.TOP_ROWS
    assert len(texts) == 1
    assert sum(len(n) for n in texts[0].values()) <= 3 * E.TRIES + 2 * E.TRIES + 4 * E.TRIES


# --- the shipped lines ---------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_with_no_generate_every_picture_is_the_shipped_lines(tmp_path, monkeypatch, language):
    _in_root(monkeypatch, str(tmp_path))
    got = E.examples(language)
    assert got["from"] == "sample"
    assert set(got["length"]) == set(E.SIZES) and set(got["line"]) == {"best", "nearest"}
    assert {"balanced", "speaking", "reading"} <= set(got["focus"])
    for group in ("length", "line", "focus"):
        for line in got[group].values():
            assert line["sample"] is True
            _check_line(line)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_damaged_table_gives_the_shipped_lines_and_never_raises(tmp_path, monkeypatch, language):
    _in_root(monkeypatch, str(tmp_path))
    from app.path_utils import get_user_file
    results = get_user_file("results")
    os.makedirs(results, exist_ok=True)
    with open(os.path.join(results, "sentences.bin"), "wb") as f:
        f.write(b"SURATBL\n" + b"\x05\x00\x00\x00" * 3 + "壊れた".encode("utf-8"))
    got = E.examples(language)
    assert got["from"] == "sample" and got["length"]["medium"]["sample"]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_shipped_lines_are_real_lines_of_the_test_resources_of_their_size(language):
    """Every shipped line is a line of `tests/Test Resources/<lang>/` (never written for the page) and each length
    line is inside its size; the card pair's Nearest has one amber word, Best none."""
    path = os.path.join(os.path.dirname(E.__file__), "..", "assets", "settings_examples", f"{language}.json")
    with io.open(path, encoding="utf-8") as f:
        data = json.load(f)
    corpus = []
    for folder, _dirs, files in os.walk(os.path.join(RESOURCES, language)):
        for name in files:
            if name.endswith((".srt", ".txt", ".ass")):
                with io.open(os.path.join(folder, name), encoding="utf-8", errors="ignore") as f:
                    corpus.append(f.read())
    for group in data.values():
        for line in group.values():
            assert any(line["text"] in text for text in corpus), line["text"]
            _check_line(line)
    for size, (low, high) in E.SIZES.items():
        assert low <= len(data["length"][size]["text"]) <= high
    assert data["line"]["nearest"]["others"] == 1 and len(data["line"]["nearest"]["other"]) == 1
    assert data["line"]["best"]["others"] == 0


def test_the_plan_files_name_is_the_analyzers():
    """The service names the plan file and the run's stamp itself (importing the analyzer took 180 ms of a miss)."""
    assert E.PLAN_FILE == analyzer.PLAN_FILE and E.RUN_STAMP_FILE == analyzer.RUN_STAMP_FILE


def test_a_read_that_failed_is_never_kept_and_is_tried_again(run, monkeypatch):
    """No token store for a moment (busy, a drive offline): the shipped lines now, nothing kept — the next ask reads
    the library again and keeps it (a failure kept until the next Generate hid the learner's own lines)."""
    language, root = run
    _in_root(monkeypatch, root)
    from app import token_index
    kept = os.path.join(root, "local", f"settings_examples_{language}.json")
    if os.path.exists(kept):
        os.remove(kept)
    real = token_index.open_reader
    monkeypatch.setattr(token_index, "open_reader", lambda *a, **k: None)
    assert E.examples(language)["length"]["medium"]["sample"] is True
    assert not os.path.exists(kept)
    monkeypatch.setattr(token_index, "open_reader", real)
    assert E.examples(language)["from"] == "library" and os.path.exists(kept)


def test_a_table_of_another_run_is_not_read(run, monkeypatch, tmp_path):
    """The run's stamp names another Generate (its table write failed, the table left from before): shipped lines."""
    language, root = run
    _in_root(monkeypatch, root)
    stamp = os.path.join(root, "results", E.RUN_STAMP_FILE)
    with open(stamp, encoding="utf-8") as f:
        was = f.read()
    try:
        with open(stamp, "w", encoding="utf-8") as f:
            f.write("another run")
        assert E._from_library(language) == {}
    finally:
        with open(stamp, "w", encoding="utf-8") as f:
            f.write(was)


def test_a_line_counts_its_new_set_phrases_and_skips_the_lines_no_picture_shows(monkeypatch):
    """S12 (S6 #4, #8): Best's *no other new word* counts a set phrase not yet taught, as the score does (`new_phrase`:
    never the word's own, never one taught before it); a line shorter than 8 or longer than 60 characters is left out
    before any co-word work (no picture shows it)."""
    from app import sentence_score
    from app.sentence_table import _np
    np = _np()
    monkeypatch.setattr(sentence_score, "known_at", lambda formulas, placed: np.array([0, 5, 9, 9]))

    class Tab:                          # 支度 at place 3; 準備 taught first (0); 文化祭 later (7)
        head = {"keys": [("支度",), ("準備",), ("文化祭",)]}

        def formulas(self):
            return (np.array([0, 1, 2, 2]),)

        def blocks(self, top):
            # (a skipped line first: its co-words and phrases are stepped over, never read as the next line's)
            cols = {"src": np.array([0, 0, 1]), "number": np.array([2, 1, 3]), "chars": np.array([70, 20, 5]),
                    "starts": np.array([0, 0, 0]), "marks": np.array([0, 0, 0]), "ncow": np.array([1, 1, 0]),
                    "nphr": np.array([1, 3, 0])}
            return {0: (cols, np.array([1, 2]), np.array([2, 0, 2, 1]))}

    lines = E._lines(Tab(), [0], [3, 0, 7])
    assert [ln["number"] for ln in lines] == [1]                    # 70 and 5 characters: no picture shows them
    (line,) = lines
    assert line["other_rows"] == [2]                                # its one new co-word (文化祭), lit
    assert line["others"] == 2                                      # + 文化祭 as a new set phrase; 準備's taught; its own
