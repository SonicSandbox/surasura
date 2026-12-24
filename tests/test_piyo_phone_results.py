"""A phone's results into the practice rounds (app/piyo_phone/results.py). What a wrong answer would cost: a round
counted twice (the phone sends everything it has at every sync), a round lost, a day of practice on the wrong day, or
someone's own answer counted as a score. Real shapes: what the Piyo Android app writes (piyo-results/0).
"""
import json
import os
from datetime import datetime

import pytest

from app import practice_reviews
from app import practice_rounds as pr
from app.piyo_phone import results

MADE = datetime(2026, 12, 18, 7, 0, 0)
NOW = datetime(2026, 11, 21, 20, 0, 0)
CLOZE = {"round": {"words": 2, "role": "friend", "kind": "cloze", "source": "known"},
         "words": [{"word": "打ち切る", "orth": "打ち切る", "reading": "ウチキル", "lines": []},
                   {"word": "樽", "orth": "樽", "reading": "タル", "lines": []}]}


def _keep(start=CLOZE, language="ja", number=1, **more):
    """A round as it lies on the PC once its pack was made: saved on MADE's day, nothing answered."""
    round_id = f"20261218-07000{number}-0000000{number}"
    data = {"round_id": round_id, "language": language, "started": MADE.isoformat(), "saved": MADE.isoformat(),
            "round": dict(start["round"]), "words": start["words"], "lines": [], "notes": [], **more}
    os.makedirs(pr.folder(language), exist_ok=True)
    with open(os.path.join(pr.folder(language), round_id + ".json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    return round_id


def _played(from_round, id="phone-0b8e3b1e-0001", **more):
    return {"id": id, "pack_id": "2026-11-20-day", "from_round": from_round, "language": "ja", "kind": "cloze",
            "started": "2026-11-20T08:10:02", "ended": "2026-11-20T08:14:40",
            "results": [{"word": "打ち切る", "ok": False, "attempt": 1, "note": "うちきつた"},
                        {"word": "打ち切る", "ok": True, "attempt": 2}, {"word": "樽", "ok": True, "attempt": 1}],
            **more}


def _file(*rounds):
    return {"format": "piyo-results/0", "device_id": "4f6c2c0e", "written": "2026-11-21T18:00:00",
            "rounds": list(rounds)}


def _receive(*rounds, **more):
    return results.receive(_file(*rounds), now=NOW, **more)


def _rounds(language="ja"):
    return sorted(f for f in os.listdir(pr.folder(language)) if f.endswith(".json") and f[0].isdigit())


def test_a_round_counts_on_the_day_it_was_played_not_the_day_it_was_made_or_sent():
    round_id = _keep()
    assert _receive(_played(round_id))["received"] == ["phone-0b8e3b1e-0001"]
    data = pr.load("ja", round_id)
    assert (data["started"], data["ended"], data["saved"]) == ("2026-11-20T08:10:02", "2026-11-20T08:14:40",
                                                                "2026-11-20T08:14:40")
    assert [(r["word"], r["ok"], r["at"]) for r in data["results"]] == [
        ("打ち切る", False, "2026-11-20T08:14:40"), ("打ち切る", True, "2026-11-20T08:14:40"),
        ("樽", True, "2026-11-20T08:14:40")]
    assert data["results"][0]["note"] == "typed: うちきつた"
    progress = pr.progress("ja", now=NOW)
    assert progress["last_practised"] == "2026-11-20" and progress["days_practised"] == 1
    assert progress["minutes"]["today"] == 0 and pr.minutes_of(data) == 5


def test_the_same_file_again_adds_nothing_and_says_received_again():
    round_id = _keep()
    _receive(_played(round_id))
    before = pr.load("ja", round_id)
    assert _receive(_played(round_id))["received"] == ["phone-0b8e3b1e-0001"]
    assert pr.load("ja", round_id) == before


def test_a_crash_while_saving_keeps_the_round_as_it_was_and_the_next_sync_counts_it_once(monkeypatch):
    round_id = _keep()
    from app import anki_sync
    real = anki_sync._atomic_write_json

    def crash(*_a, **_k):
        raise OSError("the disk is full")
    monkeypatch.setattr(anki_sync, "_atomic_write_json", crash)
    answer = _receive(_played(round_id))
    assert answer["received"] == [] and answer["problems"]
    assert "ended" not in pr.load("ja", round_id)
    monkeypatch.setattr(anki_sync, "_atomic_write_json", real)
    assert _receive(_played(round_id))["received"]
    assert len(pr.load("ja", round_id)["results"]) == 3


def test_a_round_already_ended_is_never_added_to_but_the_play_is_kept_beside_it():
    """Imported by hand before Surasura did it itself, or the same pack played on a second phone."""
    own = [{"word": "樽", "ok": True, "attempt": 1, "at": "2026-12-19T10:00:00"}]
    round_id = _keep(ended="2026-12-19T10:00:00", results=own)
    assert _receive(_played(round_id))["received"] == ["phone-0b8e3b1e-0001"]
    data = pr.load("ja", round_id)
    assert data["results"] == own and data["ended"] == "2026-12-19T10:00:00"
    (play,) = data["phone"]
    assert play["counted"] is False and len(play["results"]) == 3


def test_a_round_the_pc_does_not_know_gets_a_file_of_its_own_once():
    """A pack from another PC, or a round file that is gone: the practice happened all the same."""
    for _ in range(2):
        for unknown in ("20261101-080000-deadbeef", "r-20261120-073001-1a2b", None):
            id = f"phone-{unknown}"
            assert _receive(_played(unknown, id=id))["received"] == [id]
    assert len(_rounds()) == 3
    assert pr.progress("ja", now=NOW)["answers"] == 9


def test_an_answer_the_learner_marked_is_a_note_and_a_tutors_judgement_is_an_attempt():
    round_id = _keep({"round": {"kind": "write", "role": "friend", "source": "known", "words": 1}, "words": []})
    _receive(_played(round_id, kind="write", results=[
        {"word": "Q1", "ok": True, "attempt": 1, "by": "self", "answer": "樽を運んだ。"},
        {"word": "Q2", "ok": True, "attempt": 1, "by": "tutor", "answer": "計画を打ち切った。"}]))
    data = pr.load("ja", round_id)
    assert [(r["word"], r["note"]) for r in data["results"]] == [("Q2", "judged by the tutor: 計画を打ち切った。")]
    assert [n["text"] for n in data["notes"]] == ["Q1: 樽を運んだ。 (marked 'had it' by the learner)"]


def test_a_scene_is_notes_and_minutes_never_a_score():
    round_id = _keep({"round": {"kind": "chat", "role": "friend", "source": "known", "words": 1}, "words": []})
    scene = _played(round_id, kind="scene", spoken=[{"word": "手伝う", "tries": 2}],
                    chat=[{"who": "learner", "text": "手伝うよ", "correction": "手伝うよ！"}])
    del scene["results"]
    _receive(scene)
    data = pr.load("ja", round_id)
    assert data["notes"][0]["text"] == "手伝う: said 2x" and not data.get("results")
    assert data["phone"][0]["chat"][0]["text"] == "手伝うよ" and data["phone"][0]["checked"] is False
    assert pr.progress("ja", now=NOW)["answers"] == 0


def test_a_practice_entry_keeps_what_the_tutor_said_and_leaves_the_round_open():
    round_id = _keep()
    entry = {**_played(round_id, id="phone-practice-1"), "practice": True, "results": [],
             "ai": [{"word": "樽", "helper": "why", "model": "m", "asked": "?", "reply": "A barrel."}]}
    assert _receive(entry)["received"] == ["phone-practice-1"]
    data = pr.load("ja", round_id)
    assert "ended" not in data and data["started"] == MADE.isoformat()
    assert data["phone"][0]["ai"][0]["reply"] == "A barrel."
    _receive(_played(round_id))                                          # the real play still counts afterwards
    assert len(pr.load("ja", round_id)["results"]) == 3


def test_a_round_only_looked_into_on_the_phone_is_no_practice():
    """Opened, the tutor asked once, left halfway: kept for what the tutor said, but no round, no day, no streak."""
    entry = {**_played("20261120-070001-00000001", id="phone-practice-1"), "practice": True, "results": [],
             "ai": [{"word": "樽", "helper": "why", "model": "m", "asked": "?", "reply": "A barrel."}]}
    assert _receive(entry)["received"] == ["phone-practice-1"]
    (kept,) = _rounds()
    now = pr.progress("ja", now=NOW)
    assert (now["rounds"], now["answers"], now["last_practised"], now["days_in_a_row"]) == (0, 0, None, 0)
    assert pr.history("ja") == {"rounds": [], "answers": []}
    assert "first_round" not in [w["id"] for w in pr.achievements("ja", now=NOW)["earned"]]
    _receive(_played("20261120-070001-00000001"))                        # the real play still counts afterwards
    assert pr.progress("ja", now=NOW)["rounds"] == 1


def test_a_pause_in_a_round_is_no_practice_when_the_phone_says_when_each_answer_came():
    round_id = _keep()
    times = ["2026-11-20T12:02:00", "2026-11-20T12:04:00", "2026-11-20T13:49:00"]        # (lunch in between)
    play = _played(round_id, started="2026-11-20T12:00:00", ended="2026-11-20T13:50:00")
    play["results"] = [dict(r, at=at) for r, at in zip(play["results"], times)]
    play["results"].append({"word": "Q9", "ok": True, "by": "self", "answer": "はい", "at": times[0]})
    _receive(play)
    data = pr.load("ja", round_id)
    assert [r["at"] for r in data["results"]] == times and data["notes"][0]["at"] == times[0]
    assert pr.minutes_of(data) == 4 + pr.PAUSE_MINUTES_MOST + 1


@pytest.mark.parametrize("at, kept", [("2026-11-20T08:00:00", "2026-11-20T08:10:02"), (7, "2026-11-20T08:14:40"),
                                      ("2026-11-25T08:00:00", "2026-11-20T08:14:40"), ("x", "2026-11-20T08:14:40")])
def test_an_answers_time_never_leaves_its_round(at, kept):
    round_id = _keep()
    play = _played(round_id)
    play["results"] = [dict(play["results"][0], at=at)]
    _receive(play)
    assert pr.load("ja", round_id)["results"][0]["at"] == kept


def test_a_dictation_counts_as_listening_in_the_reading_round_it_was_made_as():
    round_id = _keep({"round": {"kind": "reading", "role": "friend", "source": "known", "words": 1}, "words": []})
    _receive(_played(round_id, kind="dictation"))
    assert {r["kind"] for r in pr.load("ja", round_id)["results"]} == {"dictation"}
    assert "listening" in pr.progress("ja", now=NOW)["skills_last"]


def test_a_produce_round_is_kept_without_an_invented_error_type():
    round_id = _keep({"round": {"kind": "produce", "role": "friend", "source": "known", "words": 2}, "words": []})
    assert _receive(_played(round_id, kind="produce"))["received"]
    assert all("error_type" not in r for r in pr.load("ja", round_id)["results"])
    assert pr.recent_results("ja", now=NOW) == ({"打ち切る", "樽"}, set())
    pr.progress("ja", now=NOW, detail=True)


def test_more_results_than_one_save_takes_all_come_in():
    round_id = _keep()
    many = [{"word": f"Q{n}", "ok": n % 2 == 0, "attempt": 1} for n in range(45)]
    _receive(_played(round_id, results=many))
    assert len(pr.load("ja", round_id)["results"]) == 45


def test_a_missed_pattern_comes_back_as_a_review_from_the_day_it_was_missed():
    round_id = _keep()
    miss = {"word": "Q1", "ok": False, "attempt": 1, "pattern": "は vs が for a new topic"}
    _receive(_played(round_id, results=[miss]))
    (item,) = practice_reviews.load("ja").values()
    assert item["last"] == "2026-11-20T08:14:40" and item["reviews"] == 1
    _receive(_played(round_id, results=[miss]))
    assert next(iter(practice_reviews.load("ja").values()))["reviews"] == 1


def test_reviews_that_could_not_be_saved_are_rated_at_the_next_sync(monkeypatch):
    round_id = _keep()
    miss = {"word": "Q1", "ok": False, "attempt": 1, "pattern": "は vs が for a new topic"}

    def busy(*_a, **_k):
        raise ValueError("reviews.json can't be read")
    with monkeypatch.context() as m:
        m.setattr(practice_reviews, "apply", busy)
        assert _receive(_played(round_id, results=[miss]))["received"]
    assert practice_reviews.load("ja") == {}
    _receive(_played(round_id, results=[miss]))
    assert len(practice_reviews.load("ja")) == 1


def test_a_review_never_moves_an_items_last_day_backwards():
    """An item reviewed at the PC after the phone's play, sent later."""
    first = _keep()
    miss = {"word": "Q1", "ok": False, "attempt": 1, "pattern": "は vs が for a new topic"}
    practice_reviews.apply("ja", "20261121-100000-aaaaaaaa", [miss], now=datetime(2026, 11, 21, 10, 0, 0))
    _receive(_played(first, results=[miss]))
    (item,) = practice_reviews.load("ja").values()
    assert item["last"] == "2026-11-21T10:00:00"


def test_a_label_that_is_a_round_word_is_dropped_and_the_result_kept():
    round_id = _keep()
    _receive(_played(round_id, results=[{"word": "樽", "ok": False, "attempt": 1, "pattern": "樽"}]))
    (kept,) = pr.load("ja", round_id)["results"]
    assert kept["word"] == "樽" and "pattern" not in kept


@pytest.mark.parametrize("bad", [
    {"language": "../../x"}, {"language": "sv"}, {"started": "yesterday"}, {"ended": None},
    {"results": [{"word": "", "ok": True}]}, {"results": [{"word": "Q1", "ok": "yes"}]}, {"results": "none"},
    {"id": "../phone"}, {"id": 7},
])
def test_a_round_that_is_not_one_is_not_answered_with_and_never_stops_the_next(bad):
    first, second = _keep(), _keep(number=2)
    answer = _receive({**_played(first), **bad}, "not a round", _played(second, id="phone-good"))
    assert answer["received"] == ["phone-good"] and len(answer["problems"]) == 2
    assert not pr.load("ja", first).get("results")


def test_a_phone_whose_clock_is_ahead_never_practises_tomorrow():
    round_id = _keep()
    _receive(_played(round_id, started="2026-11-23T08:00:00", ended="2026-11-23T08:10:00"))
    assert pr.load("ja", round_id)["ended"] == NOW.isoformat()


def test_work_already_done_in_the_round_at_the_pc_is_kept():
    line = {"text": "よし、樽を運ぼう。", "at": "2026-12-19T09:00:00"}
    round_id = _keep(lines=[line])
    _receive(_played(round_id))
    data = pr.load("ja", round_id)
    assert data["lines"] == [line] and data["started"] == MADE.isoformat() and len(data["results"]) == 3


def test_an_unreadable_round_file_is_left_alone_and_not_answered_with():
    round_id = _keep()
    path = os.path.join(pr.folder("ja"), round_id + ".json")
    with open(path, "w", encoding="utf-8") as f:
        f.write('{"round": ')
    assert _receive(_played(round_id))["received"] == []
    assert open(path, encoding="utf-8").read() == '{"round": '


def test_with_rounds_not_kept_nothing_is_saved_and_nothing_is_answered():
    round_id = _keep()
    answer = _receive(_played(round_id), settings={"practice_keep_rounds": False})
    assert answer["received"] == [] and answer["problems"]
    assert "ended" not in pr.load("ja", round_id)


def test_chinese_rounds_go_to_the_chinese_folder():
    round_id = _keep(language="zh")
    _receive(_played(round_id, language="zh", results=[{"word": "夜市", "ok": True, "attempt": 1}]))
    assert pr.load("zh", round_id)["results"][0]["word"] == "夜市"


@pytest.mark.parametrize("data", [None, [], {}, {"format": "piyo-results/1", "rounds": []},
                                  {"format": "piyo-results/0", "rounds": {}}])
def test_a_file_of_another_kind_is_refused(data):
    with pytest.raises(ValueError):
        results.receive(data, now=NOW)


def test_the_rounds_session_file_moves_with_its_day():
    round_id = _keep()
    pr._write_session_file("ja", pr.load("ja", round_id))
    _receive(_played(round_id))
    assert os.listdir(os.path.join(pr.folder("ja"), pr.SESSIONS)) == [f"2026-11-20-{round_id}.md"]


@pytest.mark.parametrize("which", [{"pack_id": "sample-2026-11-20"}, {"pack_id": "test-tutor-1"},
                                   {"from_round": "test-20261120-114202-9b779322"}])
def test_a_round_of_a_sample_or_test_pack_is_received_and_never_kept(which):
    """The phone sends every round it has: a try of a sample pack would lower the learner's level in its skill."""
    answer = _receive(dict(_played(None), **which))
    assert answer == {"received": ["phone-0b8e3b1e-0001"], "problems": []}
    assert not os.path.isdir(pr.folder("ja")) or _rounds() == []


def test_a_round_first_kept_when_it_is_played_takes_its_id_and_words_from_its_pack():
    from tests.test_piyo_phone_packs import _pack
    round_id = "20261120-070001-00000001"
    items = [{"type": "cloze", "word": w} for w in ("打ち切る", "樽", "打ち切る", 7, None)] + ["x"]
    _pack("2026-11-20-day.piyo", rounds=[{"round_id": round_id, "kind": "cloze", "items": items}])
    assert _receive(_played(round_id))["problems"] == []
    data = pr.load("ja", round_id)
    assert [w["word"] for w in data["words"]] == ["打ち切る", "樽", "7"]
    assert data["round"] == {"words": 3, "role": "friend", "kind": "cloze", "source": "list"}
    assert (data["started"], data["ended"]) == ("2026-11-20T08:10:02", "2026-11-20T08:14:40")
    _receive(_played(round_id), _played(round_id, id="phone-0b8e3b1e-0002"))         # again, and played once more
    assert _rounds() == [round_id + ".json"] and len(pr.load("ja", round_id)["results"]) == 3


@pytest.mark.parametrize("rounds", [[], {}, None, [{"round_id": "20261120-070001-00000001", "kind": "cloze"}]])
def test_a_pack_that_is_gone_or_says_nothing_never_loses_a_played_round(rounds):
    from tests.test_piyo_phone_packs import _pack
    _pack("2026-11-20-day.piyo", rounds=rounds)
    assert _receive(_played("20261120-070001-00000001"))["received"] and len(_rounds()) == 1


def test_a_round_whose_pack_was_made_again_keeps_the_words_its_results_name():
    from tests.test_piyo_phone_packs import _pack
    _pack("2026-11-20-day.piyo", rounds=[{"round_id": "20261120-090000-00000009", "kind": "cloze", "items": []}])
    assert _receive(_played("20261120-070001-00000001"))["problems"] == []
    data = pr.load("ja", _rounds()[0][:-5])
    assert [w["word"] for w in data["words"]] == ["打ち切る", "樽"] and data["round"]["source"] == "list"


def test_questions_are_never_taken_for_words_when_the_pack_is_gone():
    play = _played("20261120-070001-00000001")
    _receive(dict(play, kind="reading", results=[{"word": "Q1", "ok": True, "attempt": 1}]))
    assert pr.load("ja", _rounds()[0][:-5])["words"] == []
