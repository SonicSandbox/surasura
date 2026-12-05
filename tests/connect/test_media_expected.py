"""MEDIA-EXPECTED (DISCORD-1204 bug 1): a card Anki Miner made without the sentence audio or picture it was set to
have is no card — Connect deletes its own new note, sends the word once more, and a second time leaves it
`media_failed` with one *Needs you* line for the episode. Media the card wasn't set to have (no field mapped for it, an
audio episode's picture, a book) never counts against it; an Anki Miner older than `media_missing` is trusted."""
import json

import pytest

from app.connect import anki_miner, media_names, runner
from app.connect.ledger import Ledger
from tests.connect.test_kantan_ma_left_out import WORDS, _run, _steps

BOTH = ["audio", "picture"]


def _mines(steps):
    return [(e[2], e[3]) for e in steps.log if e[0] == "mine"]


def _state(path, jid=None):
    """(the job's state, {word: outcome}, [(kind, say)] of the open Needs you lines)."""
    with Ledger(path) as ledger:
        job = ledger.jobs()[0] if jid is None else ledger.job_by_id(jid)
        outcomes = {o["word"]: o["outcome"] for o in ledger.outcomes(job["id"])}
        needs = ledger.conn.execute("SELECT kind, say FROM needs WHERE fixed_at IS NULL").fetchall()
    return job["state"], outcomes, needs


def _media_steps(tmp_path, lang, **plan):
    steps = _steps(tmp_path, lang)
    steps.plan.update(plan)
    return steps


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_card_without_its_sentence_audio_is_deleted_and_made_again_whole(tmp_path, lang):
    # why: Anki Miner 3.14 creates the note even when the clip produced no file (`media_missing`); Connect recorded it
    # made, so the learner got a card with no sound and the word was never offered again
    (first, _r1), (second, _r2) = WORDS[lang]
    steps = _media_steps(tmp_path, lang, expected_media=BOTH, media_missing={first: [["audio"]]})
    path = str(tmp_path / "ledger.sqlite")
    _run(steps, path, lang)
    assert _mines(steps) == [(1, [first, second]), (2, [first])], "the short card's word goes once more, alone"
    drops = [e[1] for e in steps.log if e[0] == "drop_notes"]
    assert len(drops) == 1 and len(drops[0]) == 1, "Connect's own short note deleted, once"
    assert drops[0][0] not in steps.anki.notes(), "gone from Anki"
    state, outcomes, needs = _state(path)
    assert state == "done" and outcomes == {first: "made", second: "made"}, "the retry made it whole"
    assert needs == [], "a retry that worked needs nothing from you"
    assert sorted(steps.anki.words()) == sorted([first, second]), "one card a word: the short one never stays"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_card_short_twice_is_not_made_and_says_so_once_on_needs_you(tmp_path, lang):
    # why: Sonic's rule — deleted, tried once more, then *Needs you*; never a third try inside the job
    (first, _r1), (second, _r2) = WORDS[lang]
    steps = _media_steps(tmp_path, lang, expected_media=BOTH, media_missing={first: [["picture"], ["picture"]]})
    path = str(tmp_path / "ledger.sqlite")
    _run(steps, path, lang)
    assert _mines(steps) == [(1, [first, second]), (2, [first])], "tried once more, never a third time"
    assert len([e for e in steps.log if e[0] == "drop_notes"]) == 2, "both short notes deleted"
    state, outcomes, needs = _state(path)
    assert state == "done" and outcomes == {first: "media_failed", second: "made"}
    assert first not in steps.anki.words()
    assert len(needs) == 1 and needs[0][0] == runner.NO_MEDIA_NEED
    assert f"「{first}」" in needs[0][1] and "Example Show - 01" in needs[0][1] and "the card for" in needs[0][1]
    from app.connect import ledger as ledger_mod
    left = ledger_mod.left_of(lang, [1], db_path=path)[1]
    assert any(first in str(row) and ledger_mod.LEFT_WHY["media_failed"] in str(row) for row in left), \
        "the episode's *Not made from this episode* names it with its reason"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_both_missing_is_one_short_card_and_one_delete(tmp_path, lang):
    (first, _r1), (second, _r2) = WORDS[lang]
    steps = _media_steps(tmp_path, lang, expected_media=BOTH, media_missing={first: [BOTH]})
    path = str(tmp_path / "ledger.sqlite")
    _run(steps, path, lang)
    assert [len(e[1]) for e in steps.log if e[0] == "drop_notes"] == [1]
    assert _state(path)[1] == {first: "made", second: "made"}


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_media_the_card_was_not_set_to_have_never_counts_against_it(tmp_path, lang):
    # why: Sonic — "If it's specified to make without... then it wouldn't because they told it": no picture field
    # mapped (or an audio episode) and no picture is a whole card
    (first, _r1), (second, _r2) = WORDS[lang]
    steps = _media_steps(tmp_path, lang, expected_media=["audio"], media_missing={first: [["picture"]]})
    path = str(tmp_path / "ledger.sqlite")
    _run(steps, path, lang)
    assert _mines(steps) == [(1, [first, second])], "one batch: nothing tried again"
    assert not [e for e in steps.log if e[0] in ("drop_notes", "note_media")], "nothing deleted, nothing read"
    assert _state(path)[1] == {first: "made", second: "made"}


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_nothing_expected_at_all_trusts_every_card(tmp_path, lang):
    # why: a book (Z-9) or a profile with no media fields mapped: Anki Miner's missing media say nothing about the card
    (first, _r1), (second, _r2) = WORDS[lang]
    steps = _media_steps(tmp_path, lang, media_missing={first: [BOTH]})
    path = str(tmp_path / "ledger.sqlite")
    _run(steps, path, lang)
    assert _mines(steps) == [(1, [first, second])] and _state(path)[1] == {first: "made", second: "made"}


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_an_anki_miner_older_than_media_missing_is_trusted_as_before(tmp_path, lang):
    # why: no `media_missing` key at all (before 3.14) is no news: never read as "everything missing"
    (first, _r1), (second, _r2) = WORDS[lang]
    steps = _media_steps(tmp_path, lang, expected_media=BOTH)
    path = str(tmp_path / "ledger.sqlite")
    _run(steps, path, lang)
    assert _mines(steps) == [(1, [first, second])] and _state(path)[1] == {first: "made", second: "made"}
    assert not [e for e in steps.log if e[0] in ("drop_notes", "note_media")]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_files_anki_did_not_store_are_found_by_reading_the_notes_once(tmp_path, lang):
    # why: `media_store_failures` names no card — the made notes' fields are read once (`notesInfo`), and only the
    # one whose sentence audio is empty is short
    (first, _r1), (second, _r2) = WORDS[lang]
    steps = _media_steps(tmp_path, lang, expected_media=BOTH, media_unsure=True, media_missing={},
                         carried={first: ["picture"]})
    path = str(tmp_path / "ledger.sqlite")
    _run(steps, path, lang)
    reads = [e[1] for e in steps.log if e[0] == "note_media"]
    assert len(reads[0]) == 2, "the batch's made notes in one read"
    assert _mines(steps) == [(1, [first, second]), (2, [first])]
    assert reads[1:] == [[n for n in reads[1] if n not in reads[0]]], "the retry's note read alone"
    _state_, outcomes, needs = _state(path)
    # `carried` keeps saying the audio is missing: short twice -> not made, said once
    assert outcomes == {first: "media_failed", second: "made"} and len(needs) == 1


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_delete_while_you_review_waits_and_is_done_first_at_the_next_look(tmp_path, lang):
    # why: Connect never deletes while you review (K88); a kept short note would be a card with no sound for good
    (first, _r1), (second, _r2) = WORDS[lang]
    steps = _media_steps(tmp_path, lang, expected_media=BOTH, media_missing={first: [["audio"]]},
                         drop_wait=runner.REVIEWING)
    path = str(tmp_path / "ledger.sqlite")
    _run(steps, path, lang)
    state, outcomes, _needs = _state(path)
    assert state == "waiting" and outcomes[first] == runner.NO_MEDIA, "it waits, the word unsettled"
    assert len(steps.anki.words()) == 2, "nothing deleted while you review"
    assert _mines(steps) == [(1, [first, second])], "no batch before the delete"
    steps.plan["drop_wait"] = None
    before = len(steps.log)
    _run(steps, path, lang)
    assert _mines(steps) == [(1, [first, second]), (2, [first])], "deleted first, then tried once more"
    look = [e[0] for e in steps.log[before:] if e[0] in ("drop_notes", "mine")]
    assert look[:2] == ["drop_notes", "mine"], "the short note goes before the next batch (never found by its tag)"
    assert _state(path)[:2] == ("done", {first: "made", second: "made"})
    assert sorted(steps.anki.words()) == sorted([first, second])


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_short_note_never_keeps_its_names_tag_owed(tmp_path, lang):
    # why: the names' tag Anki didn't take is added before filling (adversary #7) — never to a note Connect deleted
    (first, _r1), (_second, _r2) = WORDS[lang]
    steps = _media_steps(tmp_path, lang, expected_media=BOTH, media_missing={first: [["audio"]]},
                         names_tag_refused=True)
    path = str(tmp_path / "ledger.sqlite")
    _run(steps, path, lang)
    dropped = {n for e in steps.log if e[0] == "drop_notes" for n in e[1]}
    tagged = {n for e in steps.log if e[0] == "tag_names" for n in e[1]}
    assert dropped and tagged and not dropped & tagged


def test_outcomes_keep_media_missing_and_whether_anki_stored_every_file():
    words = [{"word": "迷宮", "reading": "メイキュウ", "sent": ["迷宮"], "line_start": 1.0},
             {"word": "大衆", "reading": "タイシュウ", "sent": ["大衆"], "line_start": 2.0}]
    rows = [{"word": "迷宮", "status": "created", "note_id": 7, "media_missing": ["audio"]},
            {"word": "大衆", "status": "created", "note_id": 8}]
    got = anki_miner.outcomes(words, rows, stored=2)
    assert [o["media_missing"] for o in got] == [["audio"], None], "no key (an older Anki Miner): None, trusted"
    assert all(o["media_unsure"] for o in got)
    assert not any(o["media_unsure"] for o in anki_miner.outcomes(words, rows))


@pytest.mark.parametrize("said, stored", [(3, 3), (0, 0), (None, 0), (True, 0), (-1, 0), ("2", 0)])
def test_only_a_real_count_of_unstored_files_makes_cards_unsure(said, stored):
    assert anki_miner._stored({"media_store_failures": said}) == stored
    assert anki_miner._stored(None) == 0


def test_carried_names_only_the_mapped_fields_that_hold_a_file():
    note = {"noteId": 1, "fields": {"SentenceAudio": {"value": "[sound:sl-abc.opus]"},
                                    "Picture": {"value": ""}, "Sentence": {"value": "迷宮に入った。"}}}
    assert media_names.carried(note, {"audio": "SentenceAudio", "picture": "Picture"}) == {"audio"}
    note["fields"]["Picture"]["value"] = '<img src="sl-abc.webp">'
    assert media_names.carried(note, {"audio": "SentenceAudio", "picture": "Picture"}) == {"audio", "picture"}
    assert media_names.carried(note, {"audio": "SentenceAudio"}) == {"audio"}, "a role not mapped is never read"
    assert media_names.carried({"noteId": 2}, {"audio": "SentenceAudio"}) == set()


@pytest.mark.parametrize("picked, want", [
    ({"video": "S:/anime/ぼっち・ざ・ろっく！/ぼっち・ざ・ろっく！ 01.mkv"}, {"audio", "picture"}),
    ({"video": "S:/audiobooks/かがみの孤城/かがみの孤城 01.mp3"}, {"audio"}),     # Z-16: its picture is the cover
    ({"video": None, "reading": {"kind": "epub"}}, set()),                            # Z-9: a book
])
def test_the_media_a_card_is_set_to_have_follow_the_episode_and_the_mapping(monkeypatch, picked, want):
    steps = runner.Steps.__new__(runner.Steps)
    monkeypatch.setattr(steps, "_export_fields", lambda lang, job: {"word": "Expression", "audio": "SentenceAudio",
                                                                     "picture": "Picture"}, raising=False)
    assert set(steps.media_fields("ja", {"id": 1}, picked)) == want
    monkeypatch.setattr(steps, "_export_fields", lambda lang, job: {"word": "Expression", "audio": "SentenceAudio"},
                        raising=False)
    assert set(steps.media_fields("ja", {"id": 1}, picked)) == want - {"picture"}, "no picture field: none expected"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_card_cut_from_another_episodes_line_is_judged_by_that_episodes_file(tmp_path, monkeypatch, lang):
    # why: Kantan-SD 6 — a word moved to an audio episode's line was never set to have a picture there (Z-16), while
    # the home episode's video card was
    from tests.connect.test_kantan_sd6_best_mining import _best_from, _spread
    home, away = WORDS[lang]
    _best_from(monkeypatch, away)
    steps = _spread(tmp_path, lang)
    steps.plan.update(expected_media=BOTH, videos={"2": str(tmp_path / "episode-2.mp3")},
                      media_missing={home[0]: [["picture"]], away[0]: [["picture"]]})
    path = str(tmp_path / "ledger.sqlite")
    _run(steps, path, lang)
    assert [w for _a, w in _mines(steps)] == [[home[0], away[0]], [home[0]]], "only the video's card tried again"
    assert _state(path)[1] == {home[0]: "made", away[0]: "made"}


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_an_older_anki_miner_with_unstored_files_is_trusted_as_before(tmp_path, lang):
    # why: no `media_missing` on its rows: Sonic's "no key = trust it as today", its store failures too
    (first, _r1), (second, _r2) = WORDS[lang]
    steps = _media_steps(tmp_path, lang, expected_media=BOTH, media_unsure=True, carried={first: []})
    path = str(tmp_path / "ledger.sqlite")
    _run(steps, path, lang)
    assert not [e for e in steps.log if e[0] in ("drop_notes", "note_media")]
    assert _state(path)[1] == {first: "made", second: "made"}


class _Held:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _real_steps():
    steps = runner.Steps.__new__(runner.Steps)
    steps.url = "http://127.0.0.1:9"
    return steps


def test_the_real_delete_never_runs_while_you_review_nor_while_another_program_writes(monkeypatch):
    # why: K88 — Connect never deletes a note while you review in Anki (Undo's rule); a busy writer waits too
    from app import anki_connect, locks
    sent = []
    monkeypatch.setattr(anki_connect, "invoke", lambda action, url, **kw: sent.append((action, kw)))
    monkeypatch.setattr(anki_connect, "writer", lambda verb, wait=0.0: _Held())
    monkeypatch.setattr(anki_connect, "reviewing", lambda url: True)
    with pytest.raises(runner.Wait) as got:
        _real_steps().drop_notes("ja", [1001, 1002])
    assert got.value.reason == runner.REVIEWING and sent == []

    def busy(verb, wait=0.0):
        raise locks.Busy(anki_connect.WRITER_LOCK, {"verb": "順 reorder"})
    monkeypatch.setattr(anki_connect, "writer", busy)
    with pytest.raises(runner.Wait) as got:
        _real_steps().drop_notes("ja", [1001])
    assert got.value.reason == runner.WRITER_BUSY and sent == []
    monkeypatch.setattr(anki_connect, "writer", lambda verb, wait=0.0: _Held())
    monkeypatch.setattr(anki_connect, "reviewing", lambda url: False)
    _real_steps().drop_notes("ja", ["1001", 1002])
    assert sent == [("deleteNotes", {"notes": [1001, 1002]})], "one request, the ids as numbers"


def test_the_real_notes_read_trusts_every_card_when_anki_cant_answer(monkeypatch):
    from app import anki_connect
    steps = _real_steps()
    monkeypatch.setattr(steps, "media_fields", lambda lang, job, picked: {"audio": "SentenceAudio",
                                                                           "picture": "Picture"}, raising=False)
    notes = [{"noteId": 7, "fields": {"SentenceAudio": {"value": ""}, "Picture": {"value": '<img src="a.webp">'}}},
             {"noteId": 8, "fields": {"SentenceAudio": {"value": "[sound:b.opus]"}, "Picture": {"value": ""}}}]
    monkeypatch.setattr(media_names.AnkiConnectMedia, "notes", lambda self, ids: notes)
    assert steps.note_media("ja", {"id": 1}, {}, [7, 8]) == {7: {"picture"}, 8: {"audio"}}

    def gone(self, ids):
        raise anki_connect.AnkiError("Anki is busy")
    monkeypatch.setattr(media_names.AnkiConnectMedia, "notes", gone)
    assert steps.note_media("ja", {"id": 1}, {}, [7, 8]) == {}, "a read that failed deletes nothing"


def test_a_swaps_card_is_never_judged_nor_deleted():
    # why: FS-1 rewrites the learner's old card in place — its note is theirs, with its reviews: never Connect's to delete
    class Steps:
        def media_fields(self, lang, job, picked):
            return {"audio": "SentenceAudio", "picture": "Picture"}
    made = [{"word": "迷宮", "reading": "メイキュウ", "outcome": "made", "note_id": 1001, "media_missing": ["audio"]}]
    assert runner._short_of_media(Steps(), None, "ja", {"id": 1, "item_id": 1, "kind": runner.SWAP}, {}, made) == []
    assert made[0]["outcome"] == "made" and made[0]["note_id"] == 1001



@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_kill_before_the_needs_you_line_still_says_it_once_mining_ends(tmp_path, monkeypatch, lang):
    # why: `media_failed` is settled by the batch's end: a kill before its line was written never meets that word
    # again, so the line is said once more where mining ends (the same words: nothing written twice)
    from tests.connect.fake_steps import Killed
    (first, _r1), (second, _r2) = WORDS[lang]
    steps = _media_steps(tmp_path, lang, expected_media=BOTH, media_missing={first: [["audio"], ["audio"]]})
    path = str(tmp_path / "ledger.sqlite")
    real, calls = runner._no_media_need, []

    def killed_once(*a):
        calls.append(1)
        if len(calls) == 1:
            raise Killed("after-end-batch")
        return real(*a)
    monkeypatch.setattr(runner, "_no_media_need", killed_once)
    with pytest.raises(Killed):
        _run(steps, path, lang)
    _run(steps, path, lang)
    state, outcomes, needs = _state(path)
    assert outcomes[first] == "media_failed" and len(needs) == 1 and f"「{first}」" in needs[0][1]
    assert first not in steps.anki.words(), "its note deleted at the next look"


def test_skip_this_word_still_owes_a_word_waiting_to_be_sent_again(tmp_path):
    # why: a word whose card came short waits to be sent once more: *Skip this word* must not finish the part
    # without it (the skip's own list of unsettled outcomes)
    from app.connect import actions
    from tests.connect.test_rm3_skip_refused import _need, _refused_part
    _steps_, path = _refused_part(tmp_path)
    with Ledger(path) as ledger, ledger.transaction():
        ledger.conn.execute("UPDATE outcomes SET outcome = ?, note_id = NULL WHERE word = ?", (runner.NO_MEDIA, "気配"))
    [need] = _need(path)
    assert actions.skip_refused("ja", need["id"], path=path) == actions.SKIPPED_OWES
    with Ledger(path) as ledger:
        assert ledger.jobs("ja")[0]["state"] == "failed", "its Try again stands for the word still owed"
