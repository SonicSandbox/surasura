"""A line that starts with dots keeps them on its card (KNOWN-SMALL).

A book's 「待て。……職人を呼べ。」 pressed at its second sentence, ……職人を呼べ。 on the page, made a card that said
職人を呼べ。: Anki Miner ends the sentence before at its dots and can't cut them onto the next one. Surasura puts them back
in front once the card is made, or as a swap writes it.

What a wrong answer would cost: a card that isn't the sentence its learner picked, or a sentence changed by hand written
over. Japanese and Chinese.
"""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from app import cues
from app.connect import book_units, media_names, pick, runner
from tests.connect.test_card_sent import LED, QUOTES, _book

WORDS = {"ja": "職人", "zh": "工匠"}
# the card's sentence as Anki Miner writes it, and with its dots
CARDS = {"ja": ("<b>職人</b>を呼べ。", "……<b>職人</b>を呼べ。"),
         "zh": ('<span lang="zh-Hans"><b>工匠</b>来了。</span>', '<span lang="zh-Hans">……<b>工匠</b>来了。</span>')}
FIELDS = {"sentence": "Sentence", "sentence_furigana": "SentenceFurigana", "audio": "SentenceAudio"}


class Anki:
    """The media step's Anki, holding `notes` {id: {field: value}}."""

    def __init__(self, notes, reviewing=False, slow=False):
        self.held, self.busy, self.slow, self.writes = notes, reviewing, slow, []

    def notes(self, ids):
        return [{"noteId": i, "fields": {k: {"value": v} for k, v in self.held[i].items()}} for i in ids if i in self.held]

    def reviewing(self):
        return self.busy

    def many(self, kind, items):
        assert kind == "point"
        for note, fields in items:
            self.writes.append((note, fields))
            if not self.slow:
                self.held[note].update(fields)
        return [(not self.slow, None) for _ in items]

    @contextmanager
    def writer(self, _verb):
        yield


def _steps(monkeypatch, anki):
    steps = runner.Steps({"connect_enabled": True, "anki_connect_url": "http://127.0.0.1:1"})
    steps._mapping, steps._mapping_job = SimpleNamespace(fields=FIELDS), 7
    monkeypatch.setattr(media_names, "AnkiConnectMedia", lambda _url: anki)
    return steps


def _row(tmp_path, lang, body, app="3.14.0"):
    """The picked row of the language's word in a book of `body`, pressed at its line that starts with dots."""
    epub, text = _book(tmp_path, body)
    read, tokens = cues.reading(text, lang)
    line = LED[lang][1]
    at = next(i for i, cue in enumerate(read) if cue.text.startswith(line[:4]))
    key = next(t for t in tokens if t.cue == at and WORDS[lang].endswith(t.lemma))
    swap = {"word": key.lemma, "reading": key.reading, "avoid": [], "line": read[at].text, "pressed": True}
    [word] = pick.pick(read, tokens, lang, lambda k: False, mode="unknown", swap=swap,
                       units=book_units.of(epub, lang, app=app))["words"]
    return word


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("quoted", [False, True])
def test_the_picked_word_says_the_dots_anki_miner_leaves_out(tmp_path, lang, quoted):
    speech, line = LED[lang]
    word = _row(tmp_path, lang, f"<p>{QUOTES[lang].format(speech) if quoted else speech}</p>")
    assert word["led"] == "……" and word["led"] + word["named"].strip("”") == line == word["line_text"].strip("”")


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_sentence_whose_dots_anki_miner_keeps_owes_none(tmp_path, lang):
    # why: at a paragraph's start the dots are the sentence's own on the card too: put back again, it had them twice
    assert "led" not in _row(tmp_path, lang, f"<p>{LED[lang][1]}</p>")


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_made_card_gets_its_dots_back_once(monkeypatch, lang):
    # why: the step runs again after a wait or a kill, and a bold or a language's span must not swallow the dots
    short, whole = CARDS[lang]
    anki = Anki({11: {"Sentence": short, "SentenceFurigana": ""}})
    steps, made = _steps(monkeypatch, anki), [(11, "……", LED[lang][1])]
    steps.lead_lines(lang, {"id": 7}, made)
    assert anki.held[11] == {"Sentence": whole, "SentenceFurigana": ""}, "an empty field stays empty"
    steps.lead_lines(lang, {"id": 7}, made)
    assert len(anki.writes) == 1


def test_the_furigana_field_says_the_same_sentence(monkeypatch):
    anki = Anki({11: {"Sentence": "<b>職人</b>を呼べ。", "SentenceFurigana": " 職人[しょくにん]を 呼[よ]べ。"}})
    _steps(monkeypatch, anki).lead_lines("ja", {"id": 7}, [(11, "……", "……職人を呼べ。")])
    assert anki.held[11] == {"Sentence": "……<b>職人</b>を呼べ。", "SentenceFurigana": "…… 職人[しょくにん]を 呼[よ]べ。"}


@pytest.mark.parametrize("said", ["職人を呼んでくれ。", "待て。……職人を呼べ。", ""])
def test_a_card_that_says_something_else_is_left_as_it_is(monkeypatch, said):
    # why: a sentence changed by hand, a longer cue of an audiobook, a deleted card: never written over
    anki = Anki({11: {"Sentence": said}})
    _steps(monkeypatch, anki).lead_lines("ja", {"id": 7}, [(11, "……", "……職人を呼べ。"), (12, "……", "……職人を呼べ。")])
    assert anki.writes == [] and anki.held[11] == {"Sentence": said}


@pytest.mark.parametrize("state, reason", [({"reviewing": True}, runner.REVIEWING), ({"slow": True}, runner.ANKI_SLOW)])
def test_while_you_review_or_anki_refuses_the_job_waits_at_mining(monkeypatch, state, reason):
    anki = Anki({11: {"Sentence": "職人を呼べ。"}}, **state)
    with pytest.raises(runner.Wait) as wait:
        _steps(monkeypatch, anki).lead_lines("ja", {"id": 7}, [(11, "……", "……職人を呼べ。")])
    assert wait.value.reason == reason and wait.value.resume == "mining"
    assert anki.held[11] == {"Sentence": "職人を呼べ。"} and bool(anki.writes) is ("slow" in state)


def test_only_the_made_cards_that_owe_dots_are_read(monkeypatch):
    # why: a job with no such line must ask Anki nothing more
    asked = []
    steps = SimpleNamespace(name_media=lambda *_a: None, lead_lines=lambda _l, _j, made: asked.append(made))
    rows = [{"word": w, "reading": "", "outcome": o, "note_id": n, "line_start": 0, "line_end": 1, "sentence": w}
            for w, o, n in (("職人", "made", 11), ("報酬", "made", 12), ("手綱", "duplicate", None))]
    ledger = SimpleNamespace(outcomes=lambda _j: rows)
    words = [{"word": "職人", "reading": "", "led": "……", "line_text": "……職人を呼べ。"},
             {"word": "報酬", "reading": "", "line_text": "報酬は惜しむな。"},
             {"word": "手綱", "reading": "", "led": "……", "line_text": "……手綱を引け。"}]
    runner._name_media(steps, ledger, "ja", {"id": 7}, {"words": words})
    assert asked == [[(11, "……", "……職人を呼べ。")]]
    runner._name_media(steps, ledger, "ja", {"id": 7}, {"words": words[1:2]})
    assert len(asked) == 1


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_swap_onto_such_a_line_writes_the_dots_with_it(monkeypatch, tmp_path, lang):
    # why: ⇄ writes the sentence itself; its Undo must find the text it wrote, so the dots go in before, not after
    from app.connect import anki_miner
    short, whole = CARDS[lang]
    word = {"word": WORDS[lang], "reading": "", "line_text": LED[lang][1], "led": "……"}
    steps = runner.Steps({"connect_enabled": True, "anki_connect_url": "http://127.0.0.1:1"})
    monkeypatch.setattr(anki_miner, "render_line",
                        lambda *_a, **_k: {(word["word"], ""): {"fields": {"Sentence": short, "Picture": "x"}}})
    monkeypatch.setattr(steps, "source", lambda *_a: None)
    ready = ("miner", str(tmp_path), {}, ({}, None, SimpleNamespace(fields=FIELDS)))
    got, rendered, why = steps._swap_render(lang, {"id": 7, "tag": "j7", "item_id": 1},
                                            {"reading": "book.epub"}, [word], 1, ready)
    assert got is word and why is None
    assert rendered["fields"]["Sentence"] == whole and rendered["fields"]["Picture"] == "x"
