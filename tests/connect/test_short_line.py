"""SHORT-LINE: a short line of a book gets the narrator from its own place, or no sound: never another place's.

A line under `lineup.MIN_CHARS` letters was only ever a cue of its own. Said inside a longer speech it had no clip, or,
when the same words stood alone anywhere in the book, that other place's: another speaker, another chapter (one line in
fourteen of the short ones inside speeches, in twelve novels). A line that is its own cue took the book's first copy.
Now the pick keeps the text's letters on both sides of the line, and the line-up is asked for the place that goes on the
same way.

What a wrong answer would cost: a card whose voice is someone else's; or a silent card where the narrator says the line.
EPUBs written here as books write them, lined up as Anki Miner cuts them (a 「…」 speech is one cue); Japanese, Chinese.
"""
import pytest

from app import cues
from app.connect import book_units, lineup, pick
from tests.connect.test_card_sent import _book

# the word, the short line, what its speaker says next, the narration before it, the one after it, two other paragraphs
TEXT = {
    "ja": ("親方", "親方だ。", "早く道をあけろ。", "見張りの男が門の上から大きな声で叫んだ。", "人々は慌てて道の両側に分かれた。",
           "その朝、町には冷たい雨が降っていた。", "鐘の音が遠くの寺から静かに聞こえてきた。", "「{}」"),
    "zh": ("师傅", "师傅来了。", "快把大门打开。", "看门的老人站在高高的墙上大声喊了起来。", "大家连忙退到了路的两边。",
           "那天早上，城里下着冰冷的雨。", "远处的寺庙里传来了安静的钟声。", "“{}”"),
}


def _placed(tmp_path, lang, part, spoken, line=None, word=None, new=None, **swap):
    """The learner presses `line` in the part `part` ([its paragraphs]); the audiobook says the paragraphs `spoken` (the
    whole book's), a cue each -> (the index in `spoken` its clip is cut from, the words sent) or (None, [the rest])."""
    epub, text = _book(tmp_path, "".join(f"<p>{p}</p>" for p in part))
    read, tokens = cues.reading(text, lang)
    word = word or TEXT[lang][0]
    asked = {"word": word, "reading": "", "avoid": [], "line": line or TEXT[lang][1], "pressed": True, **swap}
    known = lambda key: key[0] not in (new or [word])       # noqa: E731
    [row] = pick.pick(read, tokens, lang, known, mode="unknown", units=book_units.of(epub, lang, app="3.14.0"),
                      swap=asked)["words"]
    srt, audio = tmp_path / "book.srt", tmp_path / "book.m4b"
    srt.write_text("".join(f"{n}\n00:{n:02}:00,000 --> 00:{n:02}:09,000\n{p}\n\n" for n, p in enumerate(spoken)),
                   encoding="utf-8")
    audio.write_bytes(b"\0")
    state = {"status": lineup.DONE, "grade": "A",
             "files": [{"status": "synced", "audio_file": str(audio), "subtitle_file": str(srt)}]}
    groups, rest = lineup.split([row], state)
    sent = [w for ws in groups.values() for w in ws]
    return (int(sent[0]["line_start"] // 60), sent) if sent else (None, rest)


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("elsewhere", [False, True])
@pytest.mark.parametrize("last", [False, True])
def test_a_short_line_inside_a_speech_takes_that_speech_never_the_same_words_said_elsewhere(tmp_path, lang, elsewhere, last):
    word, line, more, before, after, rain, bell, quote = TEXT[lang]
    speech = quote.format(more + line if last else line + more)
    part = [before, speech, after]
    spoken = ([rain, quote.format(line), bell] if elsewhere else [rain, bell]) + part
    at, sent = _placed(tmp_path, lang, part, spoken)
    assert at == spoken.index(speech), "red before: no clip, or the first chapter's"
    assert lineup.clean(sent[0]["says"]) == lineup.clean(line), "the card's text stays the line pressed, alone"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_short_line_that_is_its_own_cue_takes_its_own_copy_not_the_books_first(tmp_path, lang):
    word, line, more, before, after, rain, bell, quote = TEXT[lang]
    part, own = [before, quote.format(line), after], quote.format(line)
    assert _placed(tmp_path, lang, part, [rain, own, bell] + part)[0] == 4
    assert _placed(tmp_path, lang, part, [rain] + part + [own, bell])[0] == 2


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_passage_the_narrator_skipped_never_borrows_the_same_words_from_another_place(tmp_path, lang):
    # why: the words are said once in the audiobook, alone, in a chapter the learner isn't reading
    word, line, more, before, after, rain, bell, quote = TEXT[lang]
    for speech in (quote.format(line + more), quote.format(line)):
        at, rest = _placed(tmp_path, lang, [before, speech, after], [rain, quote.format(line), bell])
        assert at is None and len(rest) == 1, "the book's card, with no sound"
        at, _rest = _placed(tmp_path, lang, [before, speech, after], [rain, quote.format(line), bell, before, after])
        assert at is None, "the lines around it said, itself not"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_one_side_is_enough_when_the_other_was_skipped_and_two_places_that_fit_are_none(tmp_path, lang):
    word, line, more, before, after, rain, bell, quote = TEXT[lang]
    speech = quote.format(line + more)
    part = [before, speech, after]
    assert _placed(tmp_path, lang, part, [rain, quote.format(line), speech, after])[0] == 2, "the line before it skipped"
    assert _placed(tmp_path, lang, part, [rain, quote.format(line), before, quote.format(line), bell])[0] == 3, "after it"
    assert _placed(tmp_path, lang, part, part + [rain] + part)[0] is None, "a scene told twice, word for word"
    assert _placed(tmp_path, lang, part, [before, quote.format(line), bell, speech, after])[0] is None, \
        "each side points to another place"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_first_and_the_last_line_of_a_part_are_known_by_the_side_they_have(tmp_path, lang):
    word, line, more, before, after, rain, bell, quote = TEXT[lang]
    speech, own = quote.format(line), quote.format(line)
    assert _placed(tmp_path, lang, [speech, after, bell], [own, rain, speech, after, bell])[0] == 2
    assert _placed(tmp_path, lang, [bell, before, speech], [own, rain, bell, before, speech])[0] == 4
    assert _placed(tmp_path, lang, [speech], [rain, own, bell])[0] is None, "a part of one short line: nothing to know it by"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_long_line_said_twice_takes_its_own_place_too_and_one_with_no_neighbours_the_first_as_before(tmp_path, lang):
    word, line, more, before, after, rain, bell, quote = TEXT[lang]
    long = line.rstrip("。") + "，" * (lang == "zh") + "、" * (lang == "ja") + more
    assert len(lineup.clean(long)) >= lineup.MIN_CHARS
    part = [before, quote.format(long), after]
    assert _placed(tmp_path, lang, part, [rain, quote.format(long), bell] + part, line=long)[0] == 4
    assert _placed(tmp_path, lang, part, [rain, quote.format(long), bell], line=long)[0] == 1, "its words said once: as before"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_short_line_twice_in_its_speech_is_judged_by_the_wider_side(tmp_path, lang):
    # why: 「X。new word。X。」: the first X has the new word after it, the second before it; either way the clip says it
    word, line, more, before, after, rain, bell, quote = TEXT[lang]
    text = lineup.clean(line + more + line)
    cue = lineup.Cue("a.m4b", "a.srt", 0.0, 9.0, text)
    short, rest = len(lineup.clean(line)), len(lineup.clean(more))
    assert lineup.crowded(cue, {"line_text": line, "room": [0, 99]}), "the second one: the new word is before it"
    assert lineup.crowded(cue, {"line_text": line, "room": [99, 0]}), "the first one: after it"
    assert not lineup.crowded(cue, {"line_text": line, "room": [short + rest, short + rest]})


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_speech_with_another_new_word_beside_the_short_line_stays_silent(tmp_path, lang):
    word, line, more, before, after, rain, bell, quote = TEXT[lang]
    other = {"ja": "道", "zh": "大门"}[lang]
    part = [before, quote.format(line + more), after]
    spoken = [rain, quote.format(line), bell] + part
    assert _placed(tmp_path, lang, part, spoken, new=[word, other])[0] is None


def test_a_line_over_two_cues_or_with_the_word_left_out_is_no_cue_and_a_pick_with_no_neighbours_is_placed_as_before():
    found = [lineup.Cue("a.m4b", "a.srt", float(n), n + 0.9, lineup.clean(t)) for n, t in enumerate(
        ("その朝、町には冷たい雨が降っていた", "親方だ", "", "見張りの男が大きな声で叫んだ", "親", "方だ", "人々は慌てて道の両側に分かれた"))]
    book = lineup.Book(found)
    around = ["見張りの男が大きな声で叫んだ", "人々は慌てて道の両側に分かれた"]
    assert lineup.place("親方だ。", "親方", book, sides=around) is None
    assert lineup.place("親方だ。", None, book, sides=around) is None, "never the cue it only starts in"
    assert lineup.place("親方だ。", "親方", book) == found[1]
    around = ["その朝町には冷たい雨が降っていた", "見張りの男が大きな声で叫んだ"]
    assert lineup.place("親方だ。", "親方", book, sides=around) == found[1], "an empty cue between counts for nothing"
    assert lineup.place("親方だ。", "弟子", book, sides=around) is None
    assert lineup.place("……。", None, book, sides=around) is None


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_pick_keeps_sixteen_letters_of_the_text_on_each_side_of_its_line(tmp_path, lang):
    word, line, more, before, after, rain, bell, quote = TEXT[lang]
    _at, [row] = _placed(tmp_path, lang, [rain, before, quote.format(line + more), after, bell], [rain])
    ahead, behind = lineup.clean(rain + before), lineup.clean(more + after + bell)
    assert row["sides"] == [ahead[-16:], behind[:16]], "over more than one line where the next is short"
    _at, [row] = _placed(tmp_path, lang, [quote.format(line), after], [rain])
    assert row["sides"] == ["", lineup.clean(after)[:16]], "the text's own end: what there is"


def test_one_side_alone_names_a_place_only_when_it_is_whole():
    # why: a few letters beside a 「はい」 are said all over a book; sixteen are not
    whole = "の男が門の上から大きな声で叫んだ"
    assert len(whole) == lineup.BESIDE
    found = [lineup.Cue("a.m4b", "a.srt", float(n), n + 0.9, t) for n, t in enumerate(("見張り" + whole, "親方だ", "雨が降っていた"))]
    other = "人々は慌てて道の両側に分かれたと"
    assert lineup.place("親方だ。", "親方", found, sides=[whole, other]) == found[1]
    assert lineup.place("親方だ。", "親方", found, sides=[whole[1:], other]) is None


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_card_sound_and_add_audio_give_a_card_its_own_places_sound_by_the_letters_its_pick_kept(tmp_path, lang):
    """PLAY-PLACE: the card made before its book was lined up. Its sentence alone found nothing inside a speech, or the
    one place elsewhere that says the same words; the pick's letters are in the ledger, beside what the clip may say."""
    from app.connect import add_audio
    from app.connect.ledger import Ledger, rooms
    word, line, more, before, after, rain, bell, quote = TEXT[lang]
    _at, [row] = _placed(tmp_path, lang, [before, quote.format(line + more), after], [rain])
    path = str(tmp_path / "ledger.sqlite")
    with Ledger(path) as ledger:
        job = ledger.queue(lang, 1, "user", None, store_id="s1")
        ledger.set_state(job, "mining", picked={"words": [row]})
        ledger.end_batch(job, 1, "done", [{"word": row["word"], "reading": row["reading"], "outcome": "made",
                                           "note_id": 500, "sentence": line}], deck="D")
    kept = rooms(path, [500])[500]
    assert kept == {"room": row["room"], "sides": row["sides"], "line_text": row["line_text"]}

    def cue_of(*said, sentence=line, of=kept):
        found = [lineup.Cue("a.m4b", "a.srt", float(n), n + 0.9, lineup.clean(t)) for n, t in enumerate(said)]
        cue = add_audio.place(sentence, word, found, of)
        return None if cue is None else int(cue.start)
    speech = quote.format(line + more)
    assert cue_of(rain, before, speech, after) == 2, "red before: silent"
    assert cue_of(rain, line, bell, before, speech, after) == 4, "red before: the other place's voice"
    assert cue_of(rain, line, bell, before, after) is None, "the passage skipped: no sound, never the other place's"
    assert cue_of(rain, line, bell, before, speech, after, of=dict(kept, sides=None)) == 1, "an older card: as before"
    assert cue_of(rain, before, speech, after, sentence=bell) is None
    assert cue_of(bell, rain, before, speech, after, sentence=bell) == 0, "its sentence rewritten: by its own words"
    assert cue_of(word, rain, before, speech, after, sentence=word) == 0, "a short one too"


@pytest.mark.parametrize("sides", [None, 7, ["あ"], ["あ", 7], ["あ", "い", "う"]])
def test_a_pick_whose_letters_cant_be_read_is_placed_by_its_words(tmp_path, sides):
    import json
    import sqlite3
    from app.connect.ledger import rooms
    path = str(tmp_path / "ledger.sqlite")
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE jobs (id INTEGER PRIMARY KEY, picked TEXT)")
    conn.execute("CREATE TABLE outcomes (job_id INTEGER, word TEXT, reading TEXT, outcome TEXT, note_id INTEGER)")
    word = {"word": "親方", "reading": "オヤカタ", "room": [0, 7], "sides": sides, "line_text": "親方だ。"}
    conn.execute("INSERT INTO jobs VALUES (1, ?)", (json.dumps({"words": [word]}),))
    conn.execute("INSERT INTO outcomes VALUES (1, '親方', 'オヤカタ', 'made', 900)")
    conn.commit()
    conn.close()
    assert rooms(path, [900]) == {900: {"room": [0, 7], "sides": None, "line_text": "親方だ。"}}
