"""Saved practice rounds (app/practice_rounds.py, H9; Sonic 2026-10-28: past rounds kept as an option, to do again, and
replies kept as context for later): one file per round in User Files/<lang>/practice/, written whole and atomically
under the `practice` lock; a crash mid-save or an unreadable file never costs an earlier round; what a later round
reads back stays short. Real Japanese and Chinese rounds (words and lines from the test resources' kind of content).
"""
import json
import os
import secrets
import threading
import time
from datetime import datetime, timedelta

import pytest

from app import practice_rounds as pr

JA_START = {"round": {"words": 2, "role": "senpai", "kind": "chat", "source": "soon"},
            "words": [{"word": "冒険", "orth": "冒険", "reading": "ボウケン", "lines": [
                          {"line": "冒険は危険だが、価値がある。", "from": "ep01.srt"}]},
                      {"word": "議事録", "orth": "議事録", "reading": "ギジロク", "lines": [
                          {"line": "会議の議事録を確認してください。", "from": "ep01.srt"}]}]}
ZH_START = {"round": {"words": 1, "role": "shopkeeper", "kind": "quiz", "source": "latest"},
            "words": [{"word": "夜市", "orth": "夜市", "reading": "ye4 shi4", "lines": [
                          {"line": "我们明天去夜市吧。", "from": "night_market.srt"}]}]}


def _files(folder):
    """The files in `folder` (its sessions/ and backups/ folders aside: Piyo's session files, PIYO-FLUENT s3)."""
    return sorted(f for f in os.listdir(folder) if os.path.isfile(os.path.join(folder, f)))


def _round_file(language, round_id):
    return os.path.join(pr.folder(language), round_id + ".json")


def _saved(language, start, lines=(), notes=(), when=None):
    """A round kept with `lines` and `notes`; `when` (seconds ago) dates its file so the newest-first order is known."""
    round_id = pr.new_id()
    pr.save(language, round_id, start=start)
    if lines or notes:
        pr.save(language, round_id, lines=list(lines), notes=list(notes))
    if when is not None:
        stamp = time.time() - when
        os.utime(_round_file(language, round_id), (stamp, stamp))
    return round_id


@pytest.mark.parametrize("language,start,line,note", [
    ("ja", JA_START, "【senpai】おう、冒険の話でもするか？", "冒険と危険をよく間違える"),
    ("zh", ZH_START, "【shopkeeper】欢迎光临！今天夜市人很多。", "总是把夜市说成早市"),
])
def test_a_round_is_kept_at_its_start_then_its_lines_and_notes_are_added(language, start, line, note):
    """The first save writes the round's choices and words (so it can be done again exactly); later saves add only
    what the learner asked to keep, each with when, and mark the round saved again."""
    round_id = pr.new_id()
    first = pr.save(language, round_id, start=start)
    assert first["round"] == start["round"] and first["words"] == start["words"]
    assert first["lines"] == [] and first["notes"] == [] and first["language"] == language
    pr.save(language, round_id, lines=[line, "  "], notes=note)          # blank lines are not kept; a note may be one text
    data = json.loads(open(_round_file(language, round_id), encoding="utf-8").read())
    assert [x["text"] for x in data["lines"]] == [line] and [x["text"] for x in data["notes"]] == [note]
    assert data["round"] == start["round"] and data["started"] <= data["saved"]
    (listed,) = pr.rounds(language)
    assert listed["round_id"] == round_id and listed["role"] == start["round"]["role"]
    assert listed["round_words"] == [w["orth"] for w in start["words"]]
    assert listed["lines_kept"] == 1 and listed["notes_kept"] == 1
    assert pr.load(language, round_id)["words"] == start["words"]


def test_a_crash_mid_save_leaves_the_round_and_every_other_round_as_they_were(monkeypatch):
    """The write is temp file + replace: a crash before the replace leaves the round's old bytes, no stray file, and
    the other rounds untouched."""
    from app import anki_sync
    kept = _saved("ja", JA_START, lines=["【senpai】冒険に行こうぜ。"])
    other = _saved("ja", JA_START, notes=["議事録はまだ早い"])
    before = {rid: open(_round_file("ja", rid), "rb").read() for rid in (kept, other)}

    def crash(*_args):
        raise OSError("the power went")
    with monkeypatch.context() as patched:
        patched.setattr(anki_sync.os, "replace", crash)
        with pytest.raises(OSError):
            pr.save("ja", kept, lines=["【senpai】次は議事録の話だ。"])
    assert {rid: open(_round_file("ja", rid), "rb").read() for rid in (kept, other)} == before
    assert _files(pr.folder("ja")) == sorted([kept + ".json", other + ".json"])
    pr.save("ja", kept, lines=["【senpai】次は議事録の話だ。"])                # and the next save goes on from it
    assert len(pr.load("ja", kept)["lines"]) == 2


def test_an_unreadable_round_is_left_alone_never_listed_and_never_written_over():
    good = _saved("ja", JA_START, lines=["【senpai】冒険だな。"], when=100)
    broken = pr.new_id()
    os.makedirs(pr.folder("ja"), exist_ok=True)
    raw = '{"round": {"role": "senpai"'.encode("utf-8")                 # half a file, as an editor might leave it
    with open(_round_file("ja", broken), "wb") as f:
        f.write(raw)
    assert [r["round_id"] for r in pr.rounds("ja")] == [good]
    with pytest.raises(ValueError, match="left as it is"):
        pr.save("ja", broken, start=JA_START, lines=["【senpai】上書きするな。"])
    with pytest.raises(ValueError, match="left as it is"):
        pr.load("ja", broken)
    assert open(_round_file("ja", broken), "rb").read() == raw
    assert [c["round_id"] for c in pr.context("ja")] == [good]


@pytest.mark.parametrize("bad", ["../../KnownWord", "..\\settings", "20261029-120000-zzzzzzzz", "20261029-120000-abcd", "",
                                 None, "20261029-120000-abcdef01/../../x"])
def test_a_round_id_that_is_not_one_is_refused_and_nothing_is_written(bad):
    """The AI passes the id: anything but Surasura's own id shape is refused, so no file outside practice/ is touched."""
    with pytest.raises(ValueError, match="No saved round"):
        pr.save("ja", bad, start=JA_START, lines=["冒険"])
    assert not os.path.exists(pr.folder("ja")) or os.listdir(pr.folder("ja")) == []


def test_a_round_never_started_can_not_be_saved():
    with pytest.raises(ValueError, match="Start a round"):
        pr.save("ja", pr.new_id(), lines=["【senpai】冒険だ。"])


def test_too_many_or_too_long_texts_are_refused_with_what_to_do_and_nothing_is_saved():
    round_id = _saved("zh", ZH_START)
    before = open(_round_file("zh", round_id), "rb").read()
    with pytest.raises(ValueError, match="shorten"):
        pr.save("zh", round_id, lines=["夜市" * (pr.TEXT_CHARS // 2 + 1)])
    with pytest.raises(ValueError, match="another call"):
        pr.save("zh", round_id, notes=["夜市很热闹"] * (pr.PER_SAVE + 1))
    assert open(_round_file("zh", round_id), "rb").read() == before


def test_what_a_new_round_reads_back_is_short_and_newest_first():
    """Only the newest CONTEXT_ROUNDS rounds with something kept, each its newest items, CONTEXT_CHARS in all; a round
    kept with nothing added is passed over; the round done again comes first."""
    oldest = _saved("ja", JA_START, lines=["【senpai】一番古い冒険の話。"], when=500)
    rounds = [_saved("ja", JA_START, lines=[f"【senpai】冒険の話、その{n}。"], notes=[f"メモ{n}"], when=400 - n * 50)
              for n in range(4)]
    _saved("ja", JA_START, when=10)                                      # the newest: nothing kept in it
    got = pr.context("ja")
    assert [c["round_id"] for c in got] == rounds[::-1][:pr.CONTEXT_ROUNDS]
    assert got[0]["notes"] == ["メモ3"] and got[0]["lines"] == ["【senpai】冒険の話、その3。"]
    assert got[0]["role"] == "senpai" and got[0]["kind"] == "chat"
    again = pr.context("ja", first=oldest)
    assert again[0]["round_id"] == oldest and len(again) == pr.CONTEXT_ROUNDS + 1

    many = _saved("ja", JA_START, lines=["冒" * (pr.TEXT_CHARS - 1)] * pr.PER_SAVE, when=0)
    got = pr.context("ja")
    assert got[0]["round_id"] == many and len(got[0]["lines"]) <= pr.CONTEXT_ITEMS
    assert sum(len(t) for c in got for t in c["lines"] + c["notes"]) <= pr.CONTEXT_CHARS


def test_no_rounds_yet_lists_nothing_and_reads_nothing_back():
    assert pr.rounds("ja") == [] and pr.context("zh") == []
    with pytest.raises(ValueError, match="No saved round"):
        pr.load("ja", pr.new_id())


def test_two_saves_at_once_keep_both_lines():
    """Two AI sessions saving to one round at once: the `practice` lock makes one wait, so neither line is lost."""
    round_id = _saved("ja", JA_START)
    errors = []

    def add(text):
        try:
            pr.save("ja", round_id, lines=[text])
        except Exception as e:          # pragma: no cover - reported below
            errors.append(e)
    threads = [threading.Thread(target=add, args=(f"【senpai】冒険{n}。",)) for n in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert errors == []
    assert sorted(x["text"] for x in pr.load("ja", round_id)["lines"]) == sorted(f"【senpai】冒険{n}。" for n in range(6))


def test_rounds_are_never_trimmed_however_many_there_are():
    ids = [_saved("zh", ZH_START, when=n) for n in range(pr.LIST_LIMIT + 3)]
    assert len(pr.rounds("zh", limit=1000)) == pr.LIST_LIMIT                     # a listing is capped …
    assert _files(pr.folder("zh")) == sorted(i + ".json" for i in ids)   # … the files never are


def test_the_switch_is_on_unless_it_is_set_to_false():
    assert pr.keeps({}) and pr.keeps(None) and pr.keeps({"practice_keep_rounds": True})
    assert not pr.keeps({"practice_keep_rounds": False})


@pytest.mark.parametrize("hand_edited", [{}, {"lines": []}, {"round": "senpai", "lines": []}, {"round": {}, "lines": 5},
                                         {"round": {}, "words": 3}, {"round": {}, "notes": "メモ"}, ["not", "a", "round"]])
def test_a_hand_edited_round_of_the_wrong_shape_is_passed_over_and_never_written_over(hand_edited):
    """Valid JSON of the wrong shape (round not an object, lines not a list...) is "not a round": the listing and the
    read-back pass it over (the other rounds still come), a save refuses it and leaves its bytes as they were."""
    good = _saved("ja", JA_START, notes=["冒険が好き"], when=100)
    odd = pr.new_id()
    raw = json.dumps(hand_edited, ensure_ascii=False).encode("utf-8")
    with open(_round_file("ja", odd), "wb") as f:
        f.write(raw)
    assert [r["round_id"] for r in pr.rounds("ja")] == [good]
    assert [c["round_id"] for c in pr.context("ja")] == [good]
    with pytest.raises(ValueError, match="isn't a round"):
        pr.save("ja", odd, lines=["【senpai】冒険だ。"])
    assert open(_round_file("ja", odd), "rb").read() == raw


def test_a_saved_rounds_words_come_back_clean_whatever_a_hand_edit_left():
    data = {"words": [{"word": "冒険"}, {"word": "夜市", "orth": 5, "lines": ["我们明天去夜市吧。", {"line": "夜市很热闹。"}]},
                      "散歩", {"orth": "議事録"}, {"word": ""}]}
    assert pr.words(data) == [{"word": "冒険", "orth": "冒険", "reading": "", "lines": []},
                              {"word": "夜市", "orth": "夜市", "reading": "", "lines": [{"line": "夜市很热闹。", "from": ""}]}]


def test_a_round_done_again_with_nothing_kept_still_reads_back_only_the_usual_three():
    plain = _saved("zh", ZH_START, when=500)                              # kept, nothing added
    rounds = [_saved("zh", ZH_START, notes=[f"笔记{n}"], when=400 - n * 50) for n in range(4)]
    got = pr.context("zh", first=plain)
    assert [c["round_id"] for c in got] == rounds[::-1][:pr.CONTEXT_ROUNDS]
    again = pr.context("zh", first=rounds[0])                              # the oldest of them, done again: first, once
    assert [c["round_id"] for c in again] == [rounds[0]] + rounds[::-1][:pr.CONTEXT_ROUNDS]
    newest = pr.context("zh", first=rounds[-1])                            # the newest, done again: still once
    assert [c["round_id"] for c in newest] == [rounds[-1]] + rounds[::-1][1:pr.CONTEXT_ROUNDS + 1]


def test_a_round_reads_back_its_newest_items_first_and_only_a_few_of_them():
    """Short lines, many of them: a round gives back its newest CONTEXT_ITEMS lines, newest first (the char cap isn't
    what stops it)."""
    texts = [f"夜市{n}" for n in range(pr.CONTEXT_ITEMS + 4)]
    _saved("zh", ZH_START, lines=texts)
    (got,) = pr.context("zh")
    assert got["lines"] == texts[::-1][:pr.CONTEXT_ITEMS]


def test_only_surasuras_own_round_files_are_listed():
    """A file the learner (or another program) put in practice/ — a copy, notes of their own — is never taken for a
    round: listed, read back or written."""
    good = _saved("ja", JA_START, notes=["冒険が好き"], when=100)
    for name in ("notes.json", good + " (copy).json", "20261029-010000-abcdef01.json.bak"):
        with open(os.path.join(pr.folder("ja"), name), "w", encoding="utf-8") as f:
            json.dump({"round": {"role": "friend"}, "notes": [{"text": "ほかのファイル"}]}, f, ensure_ascii=False)
    assert [r["round_id"] for r in pr.rounds("ja")] == [good]
    assert [c["round_id"] for c in pr.context("ja")] == [good]


def test_a_hand_edited_choice_never_floods_the_ai_and_a_round_is_known_by_its_file_name():
    """A role a hand edit made huge is left out of the listing and the read-back; a body naming another id (or none) is
    still the round its file name says."""
    good = _saved("ja", JA_START, notes=["冒険が好き"])
    path = _round_file("ja", good)
    data = json.loads(open(path, encoding="utf-8").read())
    data["round"]["role"] = "先輩" * 5000
    data["round_id"] = "20200101-000000-00000000"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    (listed,) = pr.rounds("ja")
    assert "role" not in listed and listed["kind"] == "chat"
    (back,) = pr.context("ja")
    assert back["round_id"] == good and back["role"] is None and back["notes"] == ["冒険が好き"]


def test_a_text_too_long_for_what_is_left_is_passed_and_an_older_short_one_still_comes():
    """The read-back's 1,500 characters: the newest round takes nearly all; in the next, its newest text no longer fits
    and is passed, and its older, short one still comes."""
    older = _saved("zh", ZH_START, notes=["早市", "夜" * (pr.TEXT_CHARS - 1)], when=100)
    full = pr.CONTEXT_CHARS // (pr.TEXT_CHARS - 1)
    newest = _saved("zh", ZH_START, notes=["市" * (pr.TEXT_CHARS - 1)] * full, when=0)
    got = pr.context("zh")
    assert [c["round_id"] for c in got] == [newest, older] and got[1]["notes"] == ["早市"]
    assert sum(len(t) for c in got for t in c["notes"] + c["lines"]) <= pr.CONTEXT_CHARS


def test_a_null_among_the_lines_is_not_kept_as_text():
    round_id = _saved("ja", JA_START)
    pr.save("ja", round_id, lines=[None, "【senpai】冒険だ。"])
    assert [x["text"] for x in pr.load("ja", round_id)["lines"]] == ["【senpai】冒険だ。"]


def test_a_round_done_again_shows_its_words_with_the_reading_it_kept():
    # review #2 (3.0.1): a round kept the reading of each word's shown spelling (いい感じ イイカンジ, beside its row's
    # ヨイカンジ); done again, it shows the same — a round from before 3.0.1 has none, and goes with its reading
    kept = {"words": [{"word": "良い感じ", "orth": "いい感じ", "reading": "ヨイカンジ", "kana": "イイカンジ",
                       "lines": [{"line": "いい感じに仕上がったね。", "from": "ep02.srt"}]},
                      {"word": "冒険", "orth": "冒険", "reading": "ボウケン", "lines": []},
                      {"word": "散歩", "orth": "散歩", "reading": "サンポ", "kana": 7, "lines": []}]}
    words = pr.words(kept)
    assert words[0]["kana"] == "イイカンジ" and words[0]["reading"] == "ヨイカンジ"
    assert "kana" not in words[1] and "kana" not in words[2]          # none kept, or not a string: left out


# --- Kantan-B2 (AUDIT A4, finding 10): the newest round, as Settings' Piyo row and Things to try read it ------------- #
# What a wrong answer would cost: a row that says no round was played after one was (the learner thinks Piyo never
# connected), a date or word count from another round or language, or one unreadable file hiding every round after it.
def test_last_round_is_none_without_a_round_and_the_newest_saved_rounds_date_and_words_after():
    from datetime import datetime
    assert pr.last_round("ja") is None                                       # no practice folder yet
    three = dict(JA_START, words=JA_START["words"] + [{"word": "喫茶店", "orth": "喫茶店", "reading": "キッサテン",
                                                         "lines": [{"line": "喫茶店の朝は静かだ。", "from": "朝.txt"}]}])
    _saved("ja", three, when=600)                                            # an older one, 3 words
    newest = _saved("ja", JA_START, lines=["冒険は危険だが、価値がある。"], when=60)
    when, n = pr.last_round("ja")
    assert n == 2 and isinstance(when, datetime)
    assert abs(when.timestamp() - os.path.getmtime(_round_file("ja", newest))) < 1
    assert pr.last_round("zh") is None                                       # never another language's


def test_last_round_passes_an_unreadable_newest_file_and_reads_the_next():
    _saved("ja", JA_START, when=600)
    broken = os.path.join(pr.folder("ja"), pr.new_id() + ".json")
    with open(broken, "w", encoding="utf-8") as f:
        f.write("{冒険")                                                    # a hand edit cut short: left as it is
    when, n = pr.last_round("ja")
    assert n == 2
    assert open(broken, encoding="utf-8").read() == "{冒険"


# --- a produce round's results (Piyo's output drills, 2026-11-19): each attempt as the AI judged it, a log only ------ #
PRODUCE_START = {"round": {"words": 1, "role": "coworker", "kind": "produce", "source": "known"},
                 "words": [{"word": "跳躍", "orth": "跳躍", "reading": "チョウヤク", "lines": []}]}


def test_a_produce_rounds_results_are_kept_in_order_and_listed_by_count():
    round_id = pr.new_id()
    pr.save("ja", round_id, start=PRODUCE_START)
    pr.save("ja", round_id, results=[{"word": "跳躍", "error_type": "reading_error", "attempt": 1, "ok": False,
                                      "note": "ちょうちゃく"}])
    data = pr.save("ja", round_id, results=[{"word": "跳躍", "error_type": "ok", "attempt": 2, "ok": True}])
    assert [(r["error_type"], r["attempt"], r["ok"], r.get("note")) for r in data["results"]] == [
        ("reading_error", 1, False, "ちょうちゃく"), ("ok", 2, True, None)]
    assert all(r["at"] for r in data["results"])
    with open(_round_file("ja", round_id), encoding="utf-8") as f:
        assert json.load(f)["results"] == data["results"]
    (listed,) = pr.rounds("ja")
    assert listed["results_kept"] == 2 and listed["kind"] == "produce"


@pytest.mark.parametrize("bad, says", [
    ({"word": "跳躍", "error_type": "typo", "attempt": 1, "ok": False}, "error_type is one of"),
    ({"word": "跳躍", "error_type": "ok", "attempt": 0, "ok": True}, "attempt"),
    ({"word": "跳躍", "error_type": "ok", "attempt": True, "ok": True}, "attempt"),
    ({"word": "跳躍", "error_type": "ok", "attempt": 1, "ok": "yes"}, "ok is true"),
    ({"word": "", "error_type": "ok", "attempt": 1, "ok": True}, "word"),
    ({"word": "跳躍", "error_type": "ok", "attempt": 1, "ok": True, "level": 9}, "not level"),
    # every kind's optional feedback keys (PIYO-FLUENT): a score out of 10, a severity, the language's category
    ({"word": "跳躍", "error_type": "ok", "attempt": 1, "ok": True, "score": 11}, "score is a whole number"),
    ({"word": "跳躍", "error_type": "ok", "attempt": 1, "ok": True, "score": 7.5}, "score is a whole number"),
    ({"word": "跳躍", "error_type": "ok", "attempt": 1, "ok": True, "score": True}, "score is a whole number"),
    ({"word": "跳躍", "error_type": "ok", "attempt": 1, "ok": False, "severity": "🔴"}, "severity is one of"),
    ({"word": "跳躍", "error_type": "ok", "attempt": 1, "ok": False, "category": "measure_words"}, "category is one"),
    # a produce round's own shape stays: error_type and attempt are still asked for
    ({"word": "跳躍", "ok": True}, "error_type is one of"),
    ({"word": "跳躍", "error_type": "ok", "ok": True}, "attempt"),
    ({"word": "跳躍", "error_type": "ok", "attempt": 1, "ok": True, "note": "x" * (pr.TEXT_CHARS + 1)}, "note"),
    ("ok", "Each result"),
])
def test_a_result_that_isnt_one_is_refused_with_what_to_send_and_nothing_is_saved(bad, says):
    round_id = pr.new_id()
    pr.save("ja", round_id, start=PRODUCE_START)
    good = {"word": "跳躍", "error_type": "ok", "attempt": 1, "ok": True}
    with pytest.raises(ValueError, match=says):
        pr.save("ja", round_id, lines=["kept?"], results=[good, bad])
    data = pr.load("ja", round_id)
    assert data["lines"] == [] and "results" not in data


def test_too_many_results_in_one_save_are_refused():
    round_id = pr.new_id()
    pr.save("ja", round_id, start=PRODUCE_START)
    one = {"word": "跳躍", "error_type": "retrieval_miss", "attempt": 1, "ok": False}
    with pytest.raises(ValueError, match="At most"):
        pr.save("ja", round_id, results=[one] * (pr.PER_SAVE + 1))


def test_a_round_kept_before_results_still_loads_lists_and_reads_back():
    round_id = _saved("ja", JA_START, lines=["冒険に行こう。"])
    with open(_round_file("ja", round_id), encoding="utf-8") as f:
        assert "results" not in json.load(f)
    (listed,) = pr.rounds("ja")
    assert "results_kept" not in listed and listed["lines_kept"] == 1
    assert pr.context("ja")[0]["lines"] == ["冒険に行こう。"]


def test_recent_results_name_the_words_passed_and_those_only_missed_in_the_last_days():
    """A word passed lately (even after a miss) is passed; a word only missed is missed; a result older than
    FRESH_DAYS counts for nothing."""
    from datetime import datetime, timedelta
    round_id = pr.new_id()
    pr.save("ja", round_id, start=PRODUCE_START)
    pr.save("ja", round_id, results=[
        {"word": "跳躍", "error_type": "reading_error", "attempt": 1, "ok": False},
        {"word": "跳躍", "error_type": "ok", "attempt": 2, "ok": True},
        {"word": "受容", "error_type": "retrieval_miss", "attempt": 1, "ok": False},
        {"word": "俳優", "error_type": "ok", "attempt": 1, "ok": True}])
    data = pr.load("ja", round_id)
    old = (datetime.now() - timedelta(days=pr.FRESH_DAYS + 1)).isoformat(timespec="seconds")
    data["results"][-1]["at"] = old                     # 俳優 passed too long ago
    with open(_round_file("ja", round_id), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    assert pr.recent_results("ja") == ({"跳躍"}, {"受容"})
    assert pr.recent_results("ja", now=datetime.now() + timedelta(days=pr.FRESH_DAYS + 2)) == (set(), set())


# --- every kind's results (PIYO-FLUENT, 2026-12-12): the feedback's category, severity and score, produce unchanged -- #
RECOGNIZE_START = {"round": {"words": 2, "role": "friend", "kind": "recognize", "source": "soon"},
                   "words": [{"word": "冒険", "orth": "冒険", "reading": "ボウケン", "lines": []}]}
CLOZE_ZH_START = {"round": {"words": 1, "role": "friend", "kind": "cloze", "source": "known"},
                  "words": [{"word": "冒险", "orth": "冒险", "reading": "mao4 xian3", "lines": []}]}
WRITE_START = {"round": {"words": 3, "role": "coworker", "kind": "write", "source": "known"}, "words": []}


def test_any_kinds_results_keep_their_category_severity_and_score_and_need_only_the_word_and_ok():
    """A recognition answer, a reading's question and a writing task are judged in the one feedback format: what was
    wrong (its category), how much (red / yellow / green) and a score out of 10 are kept with each result; error_type
    and attempt are produce's own and stay optional elsewhere."""
    round_id = pr.new_id()
    pr.save("ja", round_id, start=RECOGNIZE_START)
    data = pr.save("ja", round_id, results=[
        {"word": "冒険", "ok": False, "category": "word_choice", "severity": "yellow", "score": 6,
         "note": "danger for 冒険: that is 危険"},
        {"word": "冒険", "ok": True, "score": 10, "severity": "green"}])
    assert [(r["word"], r["ok"], r.get("category"), r.get("severity"), r.get("score")) for r in data["results"]] == [
        ("冒険", False, "word_choice", "yellow", 6), ("冒険", True, None, "green", 10)]
    assert all("error_type" not in r and "attempt" not in r for r in data["results"])
    task = pr.new_id()
    pr.save("ja", task, start=WRITE_START)
    kept = pr.save("ja", task, results=[{"word": "task 1", "ok": False, "category": "particles", "severity": "red",
                                         "score": 0}])
    assert kept["results"][0]["category"] == "particles" and kept["results"][0]["score"] == 0     # 0 is a score


def test_chinese_results_take_chinese_categories_and_refuse_japanese_ones():
    round_id = pr.new_id()
    pr.save("zh", round_id, start=CLOZE_ZH_START)
    data = pr.save("zh", round_id, results=[{"word": "冒险", "ok": False, "category": "measure_words",
                                              "severity": "yellow", "score": 5},
                                             {"word": "冒险", "ok": False, "category": "aspect", "score": 4}])
    assert [r["category"] for r in data["results"]] == ["measure_words", "aspect"]
    with pytest.raises(ValueError, match="category is one of word_choice, word_order, grammar, politeness, spelling, "
                                         "measure_words, aspect"):
        pr.save("zh", round_id, results=[{"word": "冒险", "ok": False, "category": "particles"}])
    assert len(pr.load("zh", round_id)["results"]) == 2                 # nothing saved from the refused call


def test_a_produce_result_keeps_its_shape_and_may_carry_the_feedback_too():
    round_id = pr.new_id()
    pr.save("ja", round_id, start=PRODUCE_START)
    data = pr.save("ja", round_id, results=[{"word": "跳躍", "error_type": "collocation_mismatch", "attempt": 1,
                                              "ok": False, "category": "particles", "severity": "yellow",
                                              "score": 6}])
    (got,) = data["results"]
    assert {k: got[k] for k in ("word", "error_type", "attempt", "ok")} == {
        "word": "跳躍", "error_type": "collocation_mismatch", "attempt": 1, "ok": False}
    assert (got["category"], got["severity"], got["score"]) == ("particles", "yellow", 6)


def test_a_word_recognized_or_filled_in_is_no_word_said_so_produce_still_offers_it():
    """Produce's freshness reads only produce rounds: 冒険 recognized in a recognition round this week is still a word
    the learner hasn't said, and a cloze miss isn't a produce miss."""
    produce = pr.new_id()
    pr.save("ja", produce, start=PRODUCE_START)
    pr.save("ja", produce, results=[{"word": "跳躍", "error_type": "ok", "attempt": 1, "ok": True}])
    other = pr.new_id()
    pr.save("ja", other, start=RECOGNIZE_START)
    pr.save("ja", other, results=[{"word": "冒険", "ok": True, "score": 10},
                                  {"word": "受容", "ok": False, "score": 2}])
    assert pr.recent_results("ja") == ({"跳躍"}, set())


def test_each_produce_error_type_falls_into_one_category_of_each_language():
    for language, categories in pr.CATEGORIES.items():
        assert categories[:5] == ("word_choice", "word_order", "grammar", "politeness", "spelling")
        for error_type in pr.ERROR_TYPES:
            got = pr.category_of(error_type, language)
            assert (got is None) if error_type == "ok" else (got in categories), (language, error_type)
    assert pr.category_of("reading_error", "ja") == "reading" and pr.category_of("reading_error", "zh") == "spelling"
    assert pr.category_of("tone_drift", "zh") == "politeness"


def test_a_round_with_no_kind_is_read_as_an_older_produce_round_by_the_save_and_by_freshness_alike():
    """Both readers take a kind-less round as produce: a bare {word, ok} is refused there, so it can never pass a
    word in produce's freshness without its error type and try."""
    round_id = pr.new_id()
    pr.save("ja", round_id, start={"round": {"words": 1, "role": "friend"}, "words": []})
    with pytest.raises(ValueError, match="error_type is one of"):
        pr.save("ja", round_id, results=[{"word": "跳躍", "ok": True}])
    pr.save("ja", round_id, results=[{"word": "跳躍", "error_type": "ok", "attempt": 1, "ok": True}])
    assert pr.recent_results("ja") == ({"跳躍"}, set())


# --- progress (PIYO-FLUENT s2): read from the kept round files alone ----------------------------------------------- #
NOW = datetime(2026, 12, 12, 20, 0)        # a Saturday, ISO week 2026-W50


def _kept(language, kind, results, days_ago, lines=(), round_kind=True):
    """A round file as `save` writes it, dated `days_ago` before NOW (its results at that time, its file's time too),
    so every date progress reads is known. Results: (word, ok, extra) — extra the optional keys."""
    when = NOW - timedelta(days=days_ago)
    at = when.isoformat(timespec="seconds")
    round_id = when.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(4)
    data = {"round_id": round_id, "language": language, "started": at, "saved": at,
            "round": {"words": len(results), "role": "friend", "source": "known", **({"kind": kind} if round_kind else {})},
            "words": [], "lines": [{"text": t, "at": at} for t in lines], "notes": [],
            "results": [dict({"word": word, "ok": ok, **extra}, at=at) for word, ok, extra in results]}
    path = _round_file(language, round_id)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    stamp = when.timestamp()
    os.utime(path, (stamp, stamp))
    return path


def test_progress_with_no_rounds_kept_is_all_zero_and_says_no_day_practised():
    """Empty state: no practice folder at all (a learner who never kept a round) gives zeros, never an error."""
    got = pr.progress("ja", now=NOW)
    assert got["rounds"] == 0 and got["answers"] == 0 and got["patterns"] == [] and got["accuracy"] == {}
    assert got["days_in_a_row"] == 0 and got["last_practised"] is None and got["lately"] == {"right": 0, "of": 0}
    assert set(got["levels"]) == set(pr.SKILLS.values()) and set(got["levels"].values()) == {0}


@pytest.mark.parametrize("language,mistake,word,note,shared", [
    ("ja", "particles", "冒険", "冒険を出かけます → 冒険に出かけます", "reading"),
    ("zh", "measure_words", "冒险", "一张冒险 → 一次冒险", "spelling"),
])
def test_progress_ranks_mistakes_by_category_with_the_newest_example_and_maps_produce_error_types(
        language, mistake, word, note, shared):
    """The top patterns: each category's mistakes counted across kinds (a produce round's error type through
    category_of: reading_error is reading in Japanese, spelling in Chinese), the most first, each with its newest
    example; a right answer is no mistake."""
    _kept(language, "cloze", [(word, False, {"category": mistake, "note": "older"})], days_ago=6)
    _kept(language, "write", [("task 1", False, {"category": mistake, "note": note, "severity": "yellow"}),
                              ("task 2", True, {"category": "grammar"})], days_ago=1)
    _kept(language, "produce", [(word, False, {"error_type": "reading_error", "attempt": 1})], days_ago=2)
    got = pr.progress(language, now=NOW)
    assert [(p["category"], p["mistakes"]) for p in got["patterns"]] == [(mistake, 2), (shared, 1)]
    assert got["patterns"][0]["example"] == {"word": "task 1", "kind": "write", "note": note}
    assert got["patterns"][1]["example"] == {"word": word, "kind": "produce"}
    assert got["rounds"] == 3 and got["answers"] == 4


def test_progress_accuracy_is_per_kind_and_week_oldest_first_with_the_mean_score_and_only_the_newest_weeks():
    """Accuracy by week: right of how many and the mean score, per kind, the newest WEEKS weeks only — an older
    week still counts in the patterns and levels, never in accuracy."""
    _kept("ja", "reading", [("Q1", True, {"score": 9}), ("Q2", False, {"category": "particles", "score": 6})],
          days_ago=0)
    _kept("ja", "reading", [("Q1", True, {}), ("Q2", True, {})], days_ago=7)
    _kept("ja", "reading", [("Q1", False, {"category": "grammar"})], days_ago=40)
    _kept("ja", "cloze", [("冒険", True, {"score": 10})], days_ago=8)
    got = pr.progress("ja", now=NOW)
    assert got["accuracy"] == {
        "cloze": [{"week": "2026-W49", "right": 1, "of": 1, "score": 10.0}],
        "reading": [{"week": "2026-W49", "right": 2, "of": 2}, {"week": "2026-W50", "right": 1, "of": 2, "score": 7.5}]}
    assert {p["category"] for p in got["patterns"]} == {"particles", "grammar"}


def test_the_streak_counts_days_back_from_today_or_from_yesterday_and_a_gap_ends_it():
    """A practice day is one with a round started or anything saved: nothing yet today keeps yesterday's run; a
    missed day ends it; a round without results (a chat with kept lines) still counts as practice."""
    for days_ago in (1, 2, 3, 5):
        _kept("zh", "chat", [], days_ago=days_ago, lines=["【friend】我们明天去夜市吧。"])
    got = pr.progress("zh", now=NOW)
    assert got["days_in_a_row"] == 3 and got["last_practised"] == "2026-12-11" and "or_more" not in got
    _kept("zh", "chat", [], days_ago=0, lines=["【friend】冒险很难。"])
    assert pr.progress("zh", now=NOW)["days_in_a_row"] == 4


def test_progress_reads_only_the_last_progress_days_and_passes_over_a_file_it_cant_read_leaving_it_as_it_is():
    _kept("ja", "cloze", [("冒険", False, {"category": "particles"})], days_ago=pr.PROGRESS_DAYS + 5)
    bad = os.path.join(pr.folder("ja"), "20261211-100000-0badf00d.json")
    with open(bad, "w", encoding="utf-8") as f:
        f.write("{not json")
    before = open(bad, "rb").read()
    _kept("ja", "recognize", [("危険", True, {})], days_ago=0)
    got = pr.progress("ja", now=NOW)
    assert got["rounds"] == 1 and got["patterns"] == [] and got["answers"] == 1
    assert open(bad, "rb").read() == before


def test_levels_go_by_the_share_right_of_each_skills_newest_answers_capped_while_they_are_few():
    """A level 0-5 per skill: none yet 0; under LEVEL_MIN answers at most LEVEL_FEW_MOST; then LEVELS' steps over the
    newest LEVEL_RESULTS (an old run of misses no longer counts once 20 newer answers are in)."""
    assert [pr.level_of([True] * n) for n in (0, 1, 9, 10)] == [0, 2, 2, 5]
    assert pr.level_of([True] * 9 + [False]) == 5 and pr.level_of([True] * 8 + [False] * 2) == 4
    assert pr.level_of([True] * 13 + [False] * 7) == 3 and pr.level_of([True] * 10 + [False] * 10) == 2
    assert pr.level_of([True] * 9 + [False] * 11) == 1
    _kept("ja", "produce", [("跳躍", False, {"error_type": "retrieval_miss", "attempt": 1})] * 20, days_ago=3)
    _kept("ja", "produce", [("跳躍", True, {"error_type": "ok", "attempt": 1})] * 20, days_ago=1)
    _kept("ja", "cloze", [("冒険", True, {})] * 3, days_ago=1)
    levels = pr.progress("ja", now=NOW)["levels"]
    assert levels["output"] == 5 and levels["recognition"] == 2 and levels["writing"] == 0


def test_a_workouts_answers_count_under_their_steps_kind_and_a_wrong_kind_is_refused():
    """A workout's results say their step's kind: accuracy and levels read it; one with none stays under workout (no
    skill); a kind that isn't a practice kind is refused with nothing saved."""
    round_id = pr.new_id()
    pr.save("ja", round_id, start={"round": {"words": 2, "role": "friend", "kind": "workout", "source": "known"},
                                   "words": []})
    pr.save("ja", round_id, results=[{"word": "冒険", "ok": True, "kind": "recognize"},
                                     {"word": "準備", "ok": False, "kind": "cloze", "category": "particles"},
                                     {"word": "task 1", "ok": True, "kind": "write", "score": 8},
                                     {"word": "危険", "ok": True}])
    with pytest.raises(ValueError, match="kind .*is one of chat, reading"):
        pr.save("ja", round_id, results=[{"word": "冒険", "ok": True, "kind": "listening"}])
    got = pr.progress("ja")
    assert set(got["accuracy"]) == {"recognize", "cloze", "write", "workout"}
    assert got["levels"]["recognition"] == 2 and got["levels"]["writing"] == 2   # 1 of 2, 1 of 1: few
    assert got["patterns"][0]["example"] == {"word": "準備", "kind": "cloze"}
    assert len(pr.load("ja", round_id)["results"]) == 4


# --- the practice profile ----------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("language,level,interests", [
    ("ja", "N3", ["アニメ", "料理"]),
    ("zh", "HSK 4", ["夜市", "冒险小说"]),
])
def test_the_profile_is_set_kept_whole_changed_in_part_and_cleared_and_never_listed_as_a_round(
        language, level, interests):
    assert pr.profile(language) == {}
    got = pr.set_profile(language, explain_in="English", level=level, interests=interests + ["  ", interests[0]])
    assert got == {"explain_in": "English", "level": level, "interests": interests}   # blanks and repeats dropped
    assert pr.set_profile(language, level="") == {"explain_in": "English", "interests": interests}
    assert pr.set_profile(language, interests=[]) == {"explain_in": "English"}
    cleared = json.loads(open(os.path.join(pr.folder(language), pr.PROFILE), encoding="utf-8").read())
    assert "level" not in cleared and "interests" not in cleared                   # cleared: gone from the file too
    assert pr.set_profile(language) == {"explain_in": "English"}                     # nothing given: only a read
    path = os.path.join(pr.folder(language), pr.PROFILE)
    data = json.loads(open(path, encoding="utf-8").read())
    assert data["explain_in"] == "English" and "saved" in data
    assert pr.rounds(language) == [] and pr.last_round(language) is None            # not a round
    assert pr.progress(language)["rounds"] == 0


def test_a_profile_value_too_long_or_not_text_is_refused_with_nothing_saved_and_a_later_key_is_kept():
    pr.set_profile("ja", level="N4")
    path = os.path.join(pr.folder("ja"), pr.PROFILE)
    data = json.loads(open(path, encoding="utf-8").read())
    data["voice"] = "a later Surasura's key"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    before = open(path, "rb").read()
    for bad in ({"level": "とても" * 20}, {"explain_in": 3}, {"interests": [f"趣味{n}" for n in range(11)]},
                {"interests": {"冒険": 1}}):
        with pytest.raises(ValueError, match="Nothing was saved"):
            pr.set_profile("ja", **bad)
    assert open(path, "rb").read() == before
    pr.set_profile("ja", interests=["冒険"])
    assert json.loads(open(path, encoding="utf-8").read())["voice"] == "a later Surasura's key"


def test_a_profile_that_cant_be_read_is_left_as_it_is_and_said():
    os.makedirs(pr.folder("zh"), exist_ok=True)
    path = os.path.join(pr.folder("zh"), pr.PROFILE)
    with open(path, "w", encoding="utf-8") as f:
        f.write('["HSK 4"]')
    before = open(path, "rb").read()
    with pytest.raises(ValueError, match="left as it is"):
        pr.profile("zh")
    with pytest.raises(ValueError, match="left as it is"):
        pr.set_profile("zh", level="HSK 5")
    assert open(path, "rb").read() == before



def test_progress_passes_over_what_a_hand_edit_made_odd_and_reads_a_time_with_a_zone():
    """A hand-edited round: a kind or an error type that is a list, a word that is a number, a time with a zone —
    progress reads what it can, never raises; a save with such a kind is refused in words."""
    path = _kept("zh", "cloze", [("冒险", False, {"kind": ["cloze"], "error_type": ["x"]}),
                                 (7, False, {"category": "aspect"})], days_ago=1)
    data = json.loads(open(path, encoding="utf-8").read())
    data["results"].append({"word": "挑战", "ok": True, "at": "2026-12-11T10:00:00+09:00"})
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    stamp = (NOW - timedelta(days=1)).timestamp()
    os.utime(path, (stamp, stamp))
    got = pr.progress("zh", now=NOW)
    assert got["answers"] == 3 and got["patterns"] == [{"category": "aspect", "mistakes": 1,
                                                        "example": {"word": "", "kind": "cloze"}}]
    round_id = pr.new_id()
    pr.save("zh", round_id, start=ZH_START)
    with pytest.raises(ValueError, match="kind .*is one of"):
        pr.save("zh", round_id, results=[{"word": "夜市", "ok": True, "kind": ["quiz"]}])


def test_a_streak_that_reaches_the_first_day_read_says_it_may_be_longer_and_one_with_a_gap_there_doesnt():
    for days_ago in range(pr.PROGRESS_DAYS + 1):                    # today and every day back to the first day read
        _kept("ja", "chat", [], days_ago=days_ago, lines=["【friend】冒険の準備はできていますか？"])
    got = pr.progress("ja", now=NOW)
    assert got["days_in_a_row"] == pr.PROGRESS_DAYS + 1 and got["or_more"] is True
    for path in [p for _m, p in pr._newest("ja")][-1:]:            # the first day read, practised no more
        os.replace(path, path + ".moved")
    got = pr.progress("ja", now=NOW)
    assert got["days_in_a_row"] == pr.PROGRESS_DAYS and "or_more" not in got


def test_a_profile_value_a_hand_edit_made_odd_is_left_out_of_what_a_brief_carries():
    os.makedirs(pr.folder("ja"), exist_ok=True)
    with open(os.path.join(pr.folder("ja"), pr.PROFILE), "w", encoding="utf-8") as f:
        json.dump({"explain_in": "English", "level": "とても" * 30, "interests": ["アニメ", 3, "料理" * 30, " 料理 "]},
                  f, ensure_ascii=False)
    assert pr.profile("ja") == {"explain_in": "English", "interests": ["アニメ", "料理"]}



def test_mistake_patterns_with_as_many_mistakes_go_newest_first():
    """A tie in the count: the category with the newest mistake comes first, whichever file was read first."""
    _kept("ja", "write", [("task 1", False, {"category": "word_order"})], days_ago=3)
    _kept("ja", "cloze", [("冒険", False, {"category": "spelling"})], days_ago=1)
    _kept("ja", "cloze", [("危険", False, {"category": "particles"})], days_ago=2)
    assert [p["category"] for p in pr.progress("ja", now=NOW)["patterns"]] == ["spelling", "particles", "word_order"]


def test_progress_in_detail_adds_each_days_answers_and_the_kinds_of_rounds():
    """The Stats tab's Piyo (2026-12-17): the last weeks' calendar and which kinds of rounds were kept — asked for
    with detail=True, so Piyo's own progress tool reads the same answer as before."""
    _kept("ja", "cloze", [("冒険", True, {}), ("準備", False, {})], days_ago=0)
    _kept("ja", "chat", [("授業", True, {})], days_ago=3)
    plain = pr.progress("ja", now=NOW)
    assert "days" not in plain and "kinds" not in plain
    got = pr.progress("ja", now=NOW, detail=True)
    assert got["days"] == {"2026-12-12": 2, "2026-12-09": 1}
    assert got["kinds"] == ["chat", "cloze"]
    assert {k: v for k, v in got.items() if k not in ("days", "kinds")} == plain


def test_history_reads_every_kept_round_however_old_by_day():
    """The Stats tab's Piyo achievements (2026-12-17) count every kept round, not progress's 90 days: each round's
    day and each answer's day and rightness, oldest first; a file that can't be read passed over."""
    _kept("ja", "cloze", [("冒険", True, {}), ("準備", False, {})], days_ago=200)
    _kept("ja", "chat", [("授業", True, {})], days_ago=1)
    bad = os.path.join(pr.folder("ja"), "20260101-000000-deadbeef.json")
    with open(bad, "w", encoding="utf-8") as f:
        f.write("{")
    got = pr.history("ja")
    assert got["rounds"] == ["2026-05-26", "2026-12-11"]
    assert got["answers"] == [["2026-05-26", True], ["2026-05-26", False], ["2026-12-11", True]]
    assert pr.history("zh") == {"rounds": [], "answers": []}


def test_history_keeps_an_answer_whose_round_has_no_time_and_skips_a_time_it_cant_place():
    path = _kept("ja", "cloze", [("冒険", True, {})], days_ago=3)
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    data["started"] = data["saved"] = "0001-01-01T00:00:00+01:00"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    got = pr.history("ja")
    assert got["rounds"] == [] and got["answers"] == [["2026-12-09", True]], "the answer's own time still counts"
