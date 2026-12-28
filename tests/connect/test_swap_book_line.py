"""SWAP-BOOK (2026-12-08, report #XWD27P): a Swap whose new line is a book's or a text's line.

What a learner saw: *Surasura stopped on an error while making an episode's cards (TypeError): expected str, bytes or
os.PathLike object, not NoneType* in *Needs you*, and the swap never made. A swap's word is rendered on its new line
(`Steps._swap_render` → `anki_miner.render_line`) for both kinds of swap — the in-place one (FS-1) and the new card
beside its old one (AM-FIX) — and `render_line` always built a video's episode from `picked["video"]`. A book's or a
text's line has none (its file is `picked["reading"]`): `runfile.episode` took `os.path.abspath(None)` and the job
crashed before Anki Miner was asked.

The fix, read from Anki Miner's own source: its `render` takes the run file `mine` takes, reading episodes included
(3.11 `cli/api/runs.py` `_mine`: an episode with no subtitle file is read as Reading reads it; API.md *render*). So the
line is rendered as mining sends it: `runfile.reading_episode`, each word by its sentence, the book's run quiet (no
sound cut). A book lined up with its audiobook has its placed word cut from the audio, as `mine` cuts it. An Anki Miner
that can no longer read books (another one installed since the pick) leaves the book waiting, as mining does.

What a wrong answer costs: a learner's ⇄ on a book line that crashes at every look (and its *Needs you* card back after
every *Dismiss*), or a card rewritten from a line it wasn't asked for. Real lines: the simple Swap's CASES — the ja new
line is in `ja/library_episode.ass` (written here as a text's lines), the zh one in `zh/mixed_script_transcript.txt`
(a real text, used as it is).
"""
import json
import os
import re

import pytest

from app.connect import anki_miner, lineup, runner, swap
from app.connect.fields import SENTENCE_CARD
from tests.connect.fake_steps import FakeSteps
from tests.connect.test_am_fix_swap_duplicate import Anki, _simple_swap
from tests.connect.test_full_swap import MAPPING, _card, _value
from tests.connect.test_fs_flip_am_join import _in_place_swap
from tests.connect.test_kantan_sl_swap import CASES, ledger  # noqa: F401

def _plain(html):
    return re.sub(r"<[^>]+>", "", html)


RESOURCES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Test Resources")
CRASH = "expected str, bytes or os.PathLike object, not NoneType"


def _text(tmp_path, lang):
    """The text the swap's new line is in: zh — `mixed_script_transcript.txt` as it is; ja — the lines of
    `library_episode.ass` (the line's own scene) written out as a plain text, CRLF as a Windows editor saves it."""
    if lang == "zh":
        return os.path.join(RESOURCES, "zh", "mixed_script_transcript.txt")
    with open(os.path.join(RESOURCES, "ja", "library_episode.ass"), encoding="utf-8-sig") as f:
        lines = [line.split(",", 9)[9].strip() for line in f if line.startswith("Dialogue:")]
    path = tmp_path / "図書館で.txt"
    path.write_bytes("\r\n".join(re.sub(r"\{[^}]*\}", "", line) for line in lines).encode("utf-8"))
    return str(path)


def _book_words(lang):
    """The swap's word on its book line, as a book's pick names it (`pick.py`: a book's cue has no times, 0) — sent
    to Anki Miner by its sentence alone."""
    word, _old, other = CASES[lang]
    return [{"word": word, "reading": "", "orth": word, "surface": word, "sent": [word], "kind": "word",
             "line_start": 0.0, "line_end": 0.0, "line_text": other, "line_expansion": [0, 0], "line_skip": []}]


def _picked(text, book=None, lineup_state=None):
    """A book's or a text's job, as `_pick` leaves it: no video, no subtitle; `reading` the file Anki Miner reads."""
    out = {"words": [], "video": None, "subtitle": None, "reading": text, "book": book, "pairing": None,
           "profile": "p1"}
    if lineup_state is not None:
        out["lineup"] = lineup_state
    return out


class _Render:
    """Anki Miner's `api` answering `render` as its source writes a reading run's answer (`_render_rows`): the note's
    fields — a book's line has no clip and no picture, its source `<title> @ <location>` (API.md) — and the run file
    it was handed kept, to read what was sent."""

    def __init__(self, run_dir, lang, features=("render", "media", "reading", "word-from-line", "audio-episodes")):
        self.run_dir, self.lang = str(run_dir), lang
        self.info = {"app": "3.14.0", "features": list(features)}
        self.sent = []
        self.status = "rendered"

    def preflight(self, *a, **k):
        return self.info, "p1"

    def api(self, path, args, timeout=None, **_k):
        assert args[0] == anki_miner.RENDER
        with open(args[1], encoding="utf-8") as f:
            data = json.load(f)
        self.sent.append(data)
        word, _old, other = CASES[self.lang]
        run_id = data["episodes"][0]["run_id"]
        folder = os.path.join(self.run_dir, run_id)
        os.makedirs(os.path.join(folder, "render-001"), exist_ok=True)
        fields = {"Word": word, "Sentence": other.replace(word, f"<b>{word}</b>"), "SentenceAudio": "",
                  "Picture": "", "MiscInfo": "図書館で @ ¶4", "Hint": ""}
        with open(os.path.join(folder, "render-001.json"), "w", encoding="utf-8") as f:
            made = self.status == "rendered"
            json.dump({"words": [{"word": word, "mined_form": word, "status": self.status, "line_start": None,
                                  "unit_index": 3, "location": "¶4", "fields": fields if made else None, "files": []}]}, f,
                      ensure_ascii=False)
        return {"ok": True, "runs": [{"run_id": run_id, "ok": True, "file": "render-001.json"}]}


def _steps(tmp_path, monkeypatch, anki, lang, render=None, mapping=MAPPING):
    """Connect's real step, Anki Miner's look-ups answered, its `render` the real `render_line` over `_Render`'s api
    (so the run file built for the line is the one Anki Miner would read)."""
    from app.cli import verbs
    render = render or _Render(tmp_path / "run", lang)
    monkeypatch.setattr(anki_miner, "find", lambda loaded: "am.exe")
    monkeypatch.setattr(anki_miner, "preflight", render.preflight)
    monkeypatch.setattr(anki_miner, "api", render.api)
    monkeypatch.setattr(verbs, "_anki_miner_setup", lambda *a, **k: ({}, "p1", mapping))
    monkeypatch.setattr(swap, "AnkiSwap", lambda url: anki)
    steps = runner.Steps({"connect_enabled": True})
    monkeypatch.setattr(steps, "run_dir", lambda job: str(tmp_path / "run"))
    monkeypatch.setattr(steps, "_anki_miner_held", lambda lang: {})
    monkeypatch.setattr(steps, "_settings", lambda lang: {})
    monkeypatch.setattr(steps, "source", lambda lang, job: ("図書館で", None))
    monkeypatch.setattr(steps, "_media_key", lambda lang, job: "toshokan")
    return steps, render


def _episode(render):
    data = render.sent[-1]
    assert len(data["episodes"]) == 1
    return data, data["episodes"][0]


# --------------------------------------------------------------------------- #
# 1. The in-place swap (FS-1) and the new card beside its old one (AM-FIX), on a text's line
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_an_in_place_swap_onto_a_texts_line_renders_it_as_a_reading_episode_and_rewrites_the_same_card(
        ledger, lang, tmp_path, monkeypatch):
    """Job 552's path (`swap_in_place`): before, `TypeError` from `runfile.episode`'s abspath(None). Now the text's line
    is rendered as a reading episode — the file Anki Miner reads named, the word by its sentence and never by a time,
    the run quiet (no sound cut: the sentence card) — and the same card gets the new sentence; its old clip and
    picture go (a text's line has none), its reviews stay."""
    word, _old, other = CASES[lang]
    anki = _card(Anki(), lang)
    row = _in_place_swap(ledger, lang, anki, monkeypatch, tmp_path)
    job = ledger.job_by_id(row["job_id"])
    text = _text(tmp_path, lang)
    # the profile's audio card has a sentence-card mark (BOOK-CARD): a run that cuts no sound asks for that card
    steps, render = _steps(tmp_path, monkeypatch, anki, lang, mapping=MAPPING._replace(quiet_mark="IsSentenceCard"))
    done = steps.swap_in_place(lang, job, _picked(text), _book_words(lang), 1, ledger,
                               swap.in_place_row(ledger, row["job_id"]))
    assert done is not None and done["in_place"] and done["outcomes"][0]["note_id"] == 900
    data, episode = _episode(render)
    assert episode["reading_file"] == os.path.abspath(text)
    assert not {"video_file", "audio_file", "subtitle_file", "subtitle_offset"} & set(episode)
    assert [(w["word"], w["line_text"]) for w in episode["words"]] == [(word, other)]
    assert all("line_start" not in w for w in episode["words"])     # Anki Miner refuses a time on a reading word
    assert data["config"]["card_type"] == SENTENCE_CARD             # quiet (no sound cut), as mining's
    assert other in _plain(_value(anki, "Sentence"))
    assert (_value(anki, "SentenceAudio"), _value(anki, "Picture")) == ("", "")
    assert not any(op[0] == "add_note" for op in anki.log)          # the same card, never a new one
    assert swap._rows(ledger, "id = ?", (row["id"],))[-1]["kind"] == swap.IN_PLACE


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_new_card_beside_its_old_one_from_a_texts_line_is_made_never_a_crash(ledger, lang, tmp_path, monkeypatch):
    """Jobs 565 / 566's path (`swap_new_card`, the old card of Connect's note type): the same render, then the new note
    beside the old one — its sentence the text's line; the old card untouched."""
    word, old, other = CASES[lang]
    anki = _card(Anki(), lang)
    row = _simple_swap(ledger, lang, anki, monkeypatch)
    job = ledger.job_by_id(row["job_id"])
    text = _text(tmp_path, lang)
    steps, render = _steps(tmp_path, monkeypatch, anki, lang)
    done = steps.swap_new_card(lang, job, _picked(text), _book_words(lang), 1, ledger,
                               swap.new_card_row(ledger, row["job_id"]))
    assert done is not None and done["outcomes"][0]["outcome"] == "made"
    note = done["outcomes"][0]["note_id"]
    assert note != 900 and other in _plain(anki.notes_[note]["fields"]["Sentence"]["value"])
    assert old in _plain(_value(anki, "Sentence"))                  # the old card as it was
    assert _episode(render)[1]["reading_file"] == os.path.abspath(text)


# --------------------------------------------------------------------------- #
# 2. A book lined up with its audiobook: the word placed there is cut from the audio, as `mine` cuts it
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("placed", [True, False])
def test_a_lined_up_books_swap_cuts_a_placed_word_from_the_audio_else_renders_the_books_line(
        ledger, tmp_path, monkeypatch, placed):
    """`Steps.mine`'s rule for a lined-up book (`lineup.split`, its file's lines alone): placed → an audio episode at
    the cue (the sentence gets its sound); not placed → the book's line, as above."""
    lang = "ja"
    word, _old, other = CASES[lang]
    anki = _card(Anki(), lang)
    row = _in_place_swap(ledger, lang, anki, monkeypatch, tmp_path)
    job = ledger.job_by_id(row["job_id"])
    text, audio, srt = _text(tmp_path, lang), str(tmp_path / "図書館で.m4b"), str(tmp_path / "図書館で.srt")
    state = {"lined": "the line-up's own state"}
    split = []

    def fake_split(words, given, cap=0):
        split.append((given, cap))
        if not placed:
            return {}, list(words)
        return {(audio, srt): [dict(w, line_start=190.0, line_end=193.5, line_expansion=[0, 0], line_skip=[])
                               for w in words]}, []
    monkeypatch.setattr(lineup, "split", fake_split)
    monkeypatch.setattr(lineup, "lines_only", lambda subtitle, words, folder: subtitle)
    steps, render = _steps(tmp_path, monkeypatch, anki, lang)
    steps.swap_in_place(lang, job, _picked(text, lineup_state=state), _book_words(lang), 1, ledger,
                        swap.in_place_row(ledger, row["job_id"]))
    assert split == [(state, 150)], "the learner's *Never longer than* (150 by default: LONGSENT-FIX's C2)"
    episode = _episode(render)[1]
    if placed:
        assert (episode.get("audio_file"), episode.get("subtitle_file")) == (os.path.abspath(audio),
                                                                            os.path.abspath(srt))
        assert "reading_file" not in episode and episode["words"][0]["line_start"] == 190.0
    else:
        assert episode["reading_file"] == os.path.abspath(text) and "audio_file" not in episode


# --------------------------------------------------------------------------- #
# 3. An Anki Miner that can't read books (or mine audio) any more: the book waits, as mining's does
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lined", [False, True])
def test_a_book_swap_with_an_anki_miner_that_cant_read_it_waits_never_falls_back(ledger, tmp_path, monkeypatch,
                                                                                 lined):
    """Another Anki Miner since the pick, one naming `render` but not `reading` (a text's line) or not `audio-episodes`
    (a lined-up book's word placed in its audiobook): nothing sent, the job skipped with the books' or audio's wait
    (`BOOKS_WAIT` / `AUDIO_WAIT`, as `_mine_one`'s `no-reading` / `no-audio`: `_books_aside` reopens it once Anki Miner
    can), the swap still in place — never a new card for good."""
    lang = "zh"
    anki = _card(Anki(), lang)
    row = _in_place_swap(ledger, lang, anki, monkeypatch, tmp_path)
    job = ledger.job_by_id(row["job_id"])
    noted = []
    from app.connect import setup
    monkeypatch.setattr(setup, "note_anki_miner", noted.append)
    features = ("render", "media", "reading") if lined else ("render", "media", "audio-episodes")
    if lined:
        audio, srt = str(tmp_path / "book.m4b"), str(tmp_path / "book.srt")
        monkeypatch.setattr(lineup, "split", lambda words, given, cap=0: ({(audio, srt): [
            dict(w, line_start=4.0, line_end=6.0, line_expansion=[0, 0], line_skip=[]) for w in words]}, []))
        monkeypatch.setattr(lineup, "lines_only", lambda subtitle, words, folder: subtitle)
    render = _Render(tmp_path / "run", lang, features=features)
    steps, _render = _steps(tmp_path, monkeypatch, anki, lang, render=render)
    picked = _picked(_text(tmp_path, lang), lineup_state={"lined": True} if lined else None)
    with pytest.raises(runner.Skip) as e:
        steps.swap_in_place(lang, job, picked, _book_words(lang), 1, ledger, swap.in_place_row(ledger, row["job_id"]))
    assert e.value.why == (runner.AUDIO_WAIT if lined else runner.BOOKS_WAIT) and noted == [render.info]
    assert render.sent == []
    assert swap._rows(ledger, "id = ?", (row["id"],))[-1]["kind"] == swap.IN_PLACE


# --------------------------------------------------------------------------- #
# 4. Job 552: crashed twice, then the fixed build at its next look — made by itself, one *Needs you* card all along
# --------------------------------------------------------------------------- #
class _BookSteps(FakeSteps):
    """The fake run's steps (`fake_steps.FakeSteps`) with Connect's real swap steps on them: the in-place swap and its
    render, as `runner.Steps` has them."""
    swap_in_place = runner.Steps.swap_in_place
    _swap_setup = runner.Steps._swap_setup
    _swap_render = runner.Steps._swap_render
    url = "http://127.0.0.1:8765"

    def __init__(self, folder, plan, tmp_path):
        super().__init__(folder, plan)
        self.loaded = {"connect_enabled": True}
        self._tmp = tmp_path

    def run_dir(self, job):
        return str(self._tmp / "run")

    def _settings(self, lang):
        return {}

    def _anki_miner_held(self, lang):
        return {}

    def source(self, lang, job):
        return ("図書館で", None)

    def _media_key(self, lang, job):
        return "toshokan"

    def _open(self, lang):
        return None

    def fill(self, lang, job, note_ids, rewritten=None):
        """Backfill for the job's cards; a card rewritten in place named as such (`runner._fill`'s `rewritten`)."""
        self.log.append(("fill", job["item_id"], list(note_ids), bool(rewritten)))


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_job_552s_state_two_crashes_then_the_fixed_build_makes_it_by_itself_with_one_needs_you_card(
        ledger, lang, tmp_path, monkeypatch):
    """The report's job 552, made as it happened: the swap's job resumed at mining on a text's line, `render_line`
    crashing (3.0.25's TypeError) at one look and again at the next start — the ledger then holds what the report
    holds: `waiting`, resume `mining`, attempt 2, batch 1 `uncertain`, batch 2 `running`, no failure counted, its word
    `uncertain`; and ONE open *Needs you* entry for the job (a repeat never adds a second: `ledger.need`'s one open
    entry per language + kind + item, `one_open_need`). The fixed build's next look: batch 2 read back by the job's tag, a new batch renders
    the line, the card is rewritten in place, the job ends and its *Needs you* entry goes with it — no *Dismiss*."""
    word, _old, other = CASES[lang]
    anki = _card(Anki(), lang)
    row = _in_place_swap(ledger, lang, anki, monkeypatch, tmp_path)
    jid = row["job_id"]
    job = ledger.job_by_id(jid)
    text = _text(tmp_path, lang)
    ledger.set_state(jid, "mining", picked=dict(_picked(text), words=_book_words(lang)))
    plan = {"line": {lang: [job["item_id"]]}}
    steps, render = _steps(tmp_path, monkeypatch, anki, lang)
    real = anki_miner.render_line

    def crash(*a, **k):
        raise TypeError(CRASH)
    monkeypatch.setattr(anki_miner, "render_line", crash)
    monkeypatch.setattr(runner, "CRASH_TRIES", 99)     # the build that crashed (3.0.25) counted no error (CRASH-COUNT)
    for n in (1, 2):                    # 01:19, then 01:58 after a restart
        runner.run({}, [lang], steps=_BookSteps(str(tmp_path), plan, tmp_path), ledger=ledger,
                   sleep=lambda s: None, looks=1)
        errors = [x for x in ledger.needs(lang, listed=False) if x["kind"] == "error"]     # dismissed ones too
        assert len(errors) == 1 and errors[0]["job_id"] == jid and CRASH in errors[0]["say"], (n, errors)
    stuck = ledger.job_by_id(jid)
    assert (stuck["state"], stuck["resume"], stuck["attempt"], stuck["failures"]) == ("waiting", "mining", 2, 0)
    assert [(b["attempt"], b["state"]) for b in ledger.batches(jid)] == [(1, "uncertain"), (2, "running")]

    monkeypatch.setattr(anki_miner, "render_line", real)          # the fixed build
    monkeypatch.setattr(runner, "CRASH_TRIES", 2)
    fixed = _BookSteps(str(tmp_path), plan, tmp_path)
    runner.run({}, [lang], steps=fixed, ledger=ledger, sleep=lambda s: None, looks=1)
    steps_log = fixed.log
    ended = ledger.job_by_id(jid)
    assert ended["state"] == "done", ended
    assert ended["failures"] == 0
    assert other in _plain(_value(anki, "Sentence")) and not any(op[0] == "add_note" for op in anki.log)
    assert ("fill", job["item_id"], [900], True) in steps_log    # Backfill's ふりがな for the rewritten card
    assert _episode(render)[1]["reading_file"] == os.path.abspath(text)
    assert not [x for x in ledger.needs(lang, listed=False) if x["kind"] == "error"]   # closed, not only hidden


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_job_552_with_its_crash_still_there_ends_failed_at_the_second_start_with_one_card_and_its_swap_looks_on(
        ledger, lang, tmp_path, monkeypatch):
    """CRASH-COUNT: the same two crashes under today's count — the job never waits for a third start. The second ends
    it `failed` (its batch read back: nothing reached Anki), ONE *Needs you* card for the job (*Try again*; the error's
    line went with it), and its swap is told at once: the episode tried, so it looks at another line next (TRIES
    episodes, then it waits: never a loop)."""
    anki = _card(Anki(), lang)
    row = _in_place_swap(ledger, lang, anki, monkeypatch, tmp_path)
    jid = row["job_id"]
    job = ledger.job_by_id(jid)
    ledger.set_state(jid, "mining", picked=dict(_picked(_text(tmp_path, lang)), words=_book_words(lang)))
    plan = {"line": {lang: [job["item_id"]]}}
    _steps(tmp_path, monkeypatch, anki, lang)

    def crash(*a, **k):
        raise TypeError(CRASH)
    monkeypatch.setattr(anki_miner, "render_line", crash)
    for _start in (1, 2):
        runner.run({}, [lang], steps=_BookSteps(str(tmp_path), plan, tmp_path), ledger=ledger,
                   sleep=lambda s: None, looks=1)
    ended = ledger.job_by_id(jid)
    assert (ended["state"], ended["reason"]) == ("failed", runner.CRASH_FAILED)
    rows = ledger.conn.execute("SELECT kind, fixed_at, say FROM needs WHERE job_id = ? ORDER BY id", (jid,)).fetchall()
    assert [r[0] for r in rows] == ["error", "mine-failed"] and CRASH in rows[1][2], rows
    assert rows[0][1] is not None, "the job's error line went when it ended: one card a job"
    assert [b["state"] for b in ledger.batches(jid)] == ["uncertain", "uncertain"], "read back: nothing left running"
    assert not any(op[0] == "add_note" for op in anki.log)
    # its swap is told at once and looks on — here the fake library has only this episode, so after TRIES tries the
    # swap waits (`swap._finish`): nothing loops; the swap's own later jobs on the item end, and close its lines
    after = swap._rows(ledger, "id = ?", (row["id"],))[0]
    assert after["state"] == swap.WAITS and json.loads(after["tried"]) == [job["item_id"]] * swap.TRIES, after


# --------------------------------------------------------------------------- #
# NEEDS-22: Anki Miner answered, and the answer is no: never a failure to try again
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("kind", ["in place", "new card"])
@pytest.mark.parametrize("answer, state, why", [("no_definition", swap.WAITS, swap.NO_DEFINITION),
                                                ("not_found", swap.ASKED, None)])
def test_a_word_the_dictionary_lacks_is_answered_once_and_never_looked_at_again(ledger, tmp_path, monkeypatch, kind,
                                                                               answer, state, why):
    """Why: a person's name (春樹) has no entry; the run ended well with that answer, was tried again as a crash, said
    as one, and the swap then went from episode to episode for a word no line can help."""
    lang = "ja"
    anki = _card(Anki(), lang)
    row = _in_place_swap(ledger, lang, anki, monkeypatch, tmp_path) if kind == "in place" else \
        _simple_swap(ledger, lang, anki, monkeypatch)
    job = ledger.job_by_id(row["job_id"])
    steps, render = _steps(tmp_path, monkeypatch, anki, lang)
    render.status = answer
    step, of = (steps.swap_in_place, swap.in_place_row) if kind == "in place" else (steps.swap_new_card,
                                                                                    swap.new_card_row)
    done = step(lang, job, _picked(_text(tmp_path, lang)), _book_words(lang), 1, ledger, of(ledger, row["job_id"]))
    assert not done["doubt"] and [o["outcome"] for o in done["outcomes"]] == [answer] and len(render.sent) == 1
    assert not any(op[0] in ("add_note", "update") for op in anki.log)
    ledger.start_batch(job["id"], 1, str(tmp_path))
    ledger.end_batch(job["id"], 1, "done", [dict(o, reading=row.get("reading") or "") for o in done["outcomes"]])
    ledger.set_state(job["id"], "done")
    out = {"queued": 0, "made": 0, "waits": 0, "dropped": 0}
    swap._finish(ledger, lang, swap._rows(ledger, "id = ?", (row["id"],))[0], out, state_of=lambda *_a: None)
    [after] = swap._rows(ledger, "id = ?", (row["id"],))
    assert (after["state"], after["why"]) == (state, why)
    if why:
        assert not swap._due(dict(after, tried_at=1.0, tried_files=1), 2, 5.0), "no file, Generate or hour helps it"
        swap._set(ledger, row["id"], tried_at=1.0)
        assert not swap.due(ledger, lang), "and no Connect run opens the library for it alone"
        swap._set(ledger, row["id"], why=swap.TRIED)
        assert swap.due(ledger, lang), "another reason's wait is over by then"
        swap._set(ledger, row["id"], why=why)
        assert after["tried_at"] and [w["no_at"] for w in swap.status_of(ledger.conn, lang)["waits"]] == [1], \
            "when it was answered: a second no says its card again"
        from app.services import needs
        [card] = needs._swap_entries({"swaps": {"made": [], "waits": [dict(after, word="春樹")]}}, frozenset())
        assert "dictionary has no entry" in card.lines[0].text and "once a new episode" not in card.say
        [first, same, again] = [needs._swap_entries({"swaps": {"made": [], "waits": [dict(after, no_at=at)]}}, frozenset())[0].key
                                for at in (5, 5, 6)]
        assert first == same != again, "asked again and answered no again: said again, though its card was OK'd"
        both = [dict(after, word="春樹"), dict(after, id=99, word="図書館", why=swap.NOT_FOUND)]
        [card] = needs._swap_entries({"swaps": {"made": [], "waits": both}}, frozenset())
        assert "isn't tried again" in card.say and "once a new episode" in card.say
        [card] = needs._swap_entries({"swaps": {"made": [], "waits": both[1:]}}, frozenset())
        assert "isn't tried again" not in card.say and "once a new episode" in card.say
