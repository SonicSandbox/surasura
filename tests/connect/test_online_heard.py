"""Michi-YT3: a YouTube title whose words were heard at arrival is mined from those words — never transcribed again.

Why these matter: the transcript the library counted is the heard one; mining must cut the cards from the same words
(one timeline: the heard SRT was made from the sound-only stream of the same video), never spend a second large-v3
run, never need the large model at mining, never raise the "no speech model" note, and tag the cards as made from the
audio. A heard block missing or broken falls back to YT2's path as it is. And the one hearing gate (`online.can_hear`)
answers as `Steps._subtitle_source` did. Against the fake Anki Miner; real Japanese and Chinese lines.
"""
import contextlib
import json
import os

import pytest

from app import locks
from app.connect import anki_miner, online, runner
from tests.connect.test_online_video import (HAS_MODEL, JOB, LINK, NO_MODEL, WEB, _episode,  # noqa: F401
                                             _speech_asked_afresh, steps)

HEARD = {"ja": [[1000, 4200, "今から皆さんにめちゃくちゃ難しい質問します。"], [4200, 7000, "今日はいい天気ですね"]],
         "zh": [[0, 3000, "大家好，欢迎回到我的频道。"], [3000, 6500, "今天我们要去台北的夜市吃东西"]]}


def _heard_title(tmp_path, monkeypatch, language, block=True, kind="transcribed"):
    """A transcript the downloader placed after hearing it (its header `transcribed`, its sidecar's `heard` block) in
    the language's data folder -> (its item, its rel)."""
    from app import path_utils
    from app.services import play
    from modules.youtube_downloader import downloader
    info = {"id": "dQw4w9WgXcQ", "title": "第3話", "channel": "ゆっくり日本語", "webpage_url": LINK,
            "upload_date": "20240501", "duration": 420}
    rel = "YouTube/ゆっくり日本語/ゆっくり日本語 - 第3話 [dQw4w9WgXcQ].txt"
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(downloader.build_text(info, "".join(c[2] for c in HEARD[language]), language, kind), "utf-8")
    payload = downloader.build_sidecar(info, [(c[2], c[0] // 1000) for c in HEARD[language]])
    if block is True:
        payload["heard"] = {"cues": HEARD[language], "model": "large-v3", "anki_miner": "3.13.0",
                            "made": "2026-12-16"}
    elif block is not None:
        payload["heard"] = block
    (tmp_path / downloader.sidecar_path(rel)).write_text(json.dumps(payload, ensure_ascii=False), "utf-8")
    monkeypatch.setattr(path_utils, "get_data_path", lambda lang: str(tmp_path))
    monkeypatch.setattr(play, "online_link", lambda language, rel, record=None: (LINK, None))
    return {"source_type": "youtube", "rel_path": rel}, rel


def _store_names(steps, monkeypatch, rel):
    class Store:
        def item(self, item_id):
            return {"rel_path": rel}
    monkeypatch.setattr(steps, "_open", lambda lang: contextlib.nullcontext(Store()))


@pytest.mark.parametrize("language", ("ja", "zh"))
def test_of_says_a_title_was_heard_only_with_a_whole_heard_block(tmp_path, monkeypatch, language):
    item, _rel = _heard_title(tmp_path, monkeypatch, language)
    web = online.of(language, item)
    assert web["heard"] is True and web["captions"] == "transcribed"
    assert online.subtitle_source(web) == online.CAPTIONS, "`transcribed` is never heard again (HEARD unchanged)"


@pytest.mark.parametrize("block", [None, {}, {"cues": []}, {"cues": [[1000, 900, "逆"]]}, {"cues": [["1", 2, "x"]]},
                                   {"cues": "今日は"}, "heard"],
                         ids=["none", "empty", "no-cues", "backwards", "not-ms", "not-a-list", "not-a-map"])
def test_a_missing_or_broken_heard_block_is_no_heard_title(tmp_path, monkeypatch, block):
    item, rel = _heard_title(tmp_path, monkeypatch, "ja", block=block)
    assert online.of("ja", item)["heard"] is False
    assert online.heard_srt("ja", rel, 21) is None


def test_heard_srt_is_written_inside_the_jobs_own_folder(tmp_path, monkeypatch):
    _item, rel = _heard_title(tmp_path, monkeypatch, "ja")
    out = online.heard_srt("ja", rel, 21)
    assert os.path.dirname(out) == online.place(21)
    with open(out, encoding="utf-8") as f:
        assert f.read() == ("1\n00:00:01,000 --> 00:00:04,200\n今から皆さんにめちゃくちゃ難しい質問します。\n\n"
                            "2\n00:00:04,200 --> 00:00:07,000\n今日はいい天気ですね\n\n")
    assert online.drop(21) and not os.path.exists(out), "gone with the job"


@pytest.mark.parametrize("language", ("ja", "zh"))
def test_a_heard_title_is_fetched_with_captions_and_mined_from_its_heard_words(steps, fake_miner, tmp_path,
                                                                               monkeypatch, language):
    """No speech model at all at mining: still its heard words, never `transcribe`, never the no-model note."""
    item, rel = _heard_title(tmp_path, monkeypatch, language)
    _store_names(steps, monkeypatch, rel)
    fake_miner.plan(app="3.13.0", features=["fetch"], fetch={}, speech=NO_MODEL)
    video, subtitle = steps.download(language, JOB, online.of(language, item))
    assert _episode(fake_miner)["youtube_subtitle_source"] == "captions"
    assert os.path.basename(subtitle) == "heard.srt" and os.path.dirname(subtitle) == online.place(21)
    assert os.path.isfile(video) and steps.fetched_with == {"21": online.HEARD_TEXT}
    assert "check" not in fake_miner.commands(), "the speech model never asked about"


@pytest.mark.parametrize("kind", ["transcribed", "native auto"])
def test_a_heard_title_is_never_heard_again_with_a_large_model_there(steps, fake_miner, tmp_path, monkeypatch, kind):
    """A large-v3 Anki Miner at mining: the heard block alone decides — fetched with captions, mined from the heard
    words, never a second large-v3 run (whatever its header says: a heard block beside a header still naming YouTube's
    own speech recognition is heard all the same)."""
    item, rel = _heard_title(tmp_path, monkeypatch, "ja", kind=kind)
    _store_names(steps, monkeypatch, rel)
    fake_miner.plan(app="3.13.0", features=["fetch"], fetch={}, speech=HAS_MODEL)
    _video, subtitle = steps.download("ja", JOB, online.of("ja", item))
    assert _episode(fake_miner)["youtube_subtitle_source"] == "captions"
    assert os.path.basename(subtitle) == "heard.srt" and steps.fetched_with == {"21": online.HEARD_TEXT}


def test_a_heard_title_fixes_the_no_model_note_and_its_cards_are_tagged_from_audio(steps, fake_miner, tmp_path,
                                                                                  monkeypatch):
    item, rel = _heard_title(tmp_path, monkeypatch, "ja")
    _store_names(steps, monkeypatch, rel)
    fake_miner.plan(app="3.13.0", features=["fetch"], fetch={}, speech=NO_MODEL)
    needs, fixed = [], []

    class Ledger:
        def need(self, *a, **k):
            needs.append(a)
            return True

        def set_state(self, *a, **k):
            pass
    monkeypatch.setattr(runner, "_blocked", lambda *a, **k: None)
    monkeypatch.setattr(runner, "_fixed", lambda ledger, lang, kinds=(): fixed.append(kinds))
    web = online.of("ja", item)
    runner._download(steps, Ledger(), "ja", JOB, web)
    assert not needs, "never the no-model note"
    assert fixed == [(online.KIND, online.CAPTIONS_KEPT_KIND)], "and it fixes one left from before"
    assert web["fetched_with"] == online.HEARD_TEXT


def test_a_heard_block_gone_falls_back_to_yt2s_path(steps, fake_miner, tmp_path, monkeypatch):
    """Its sidecar broken after `of` read it: the title's header says `transcribed`, so YouTube's captions (never a
    second hearing) — as any title whose transcript isn't YouTube's own speech recognition."""
    item, rel = _heard_title(tmp_path, monkeypatch, "ja")
    web = online.of("ja", item)
    _heard_title(tmp_path, monkeypatch, "ja", block={"cues": []})
    _store_names(steps, monkeypatch, rel)
    fake_miner.plan(app="3.13.0", features=["fetch"], fetch={}, speech=HAS_MODEL)
    _video, subtitle = steps.download("ja", JOB, web)
    assert _episode(fake_miner)["youtube_subtitle_source"] == "captions"
    assert steps.fetched_with == {"21": online.CAPTIONS} and os.path.basename(subtitle) != "heard.srt"


# --- The one hearing gate ----------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("ready,model,language,said", [
    (True, "large-v3", "ja", online.TRANSCRIBE), (True, "small", "ja", online.NOT_LARGE),
    (True, None, "ja", online.NOT_LARGE), (True, "small", "zh", online.TRANSCRIBE),
    (False, "large-v3", "ja", online.CAPTIONS), (None, "large-v3", "ja", online.CAPTIONS),
])
def test_can_hear_is_connects_gate(ready, model, language, said):
    exported = []

    def export():
        exported.append(True)
        return {"settings": {"asr_model": model}}
    assert online.can_hear("am.exe", language, "p1", lambda: ready, export) == said
    assert bool(exported) is (bool(ready) and language in online.LARGE_ONLY), "the export read only when it counts"


def test_can_hear_says_captions_when_anki_miner_cant_be_asked():
    def ready():
        raise anki_miner.AnkiMinerError("busy", "Anki Miner is busy")
    assert online.can_hear("am.exe", "ja", "p1", ready, None) == online.CAPTIONS


# --- The computer's one speech-model run --------------------------------------------------------------------------- #
def test_speech_is_a_shared_lock_and_a_stop_ends_its_wait():
    """Two installs never hear at once (a 3 GB model twice is past a laptop); a Stop pressed while another holds it
    ends the wait at once."""
    import threading
    assert anki_miner.SPEECH_LOCK in locks.SHARED
    taken, release = threading.Event(), threading.Event()

    def other():
        with locks.take(anki_miner.SPEECH_LOCK, "Connect's video"):
            taken.set()
            release.wait(5)
    t = threading.Thread(target=other)
    t.start()
    try:
        taken.wait(5)
        with pytest.raises(locks.Cancelled):
            with anki_miner.speech_turn("Hearing a YouTube video", lambda: True):
                pass
    finally:
        release.set()
        t.join(5)
    with anki_miner.speech_turn("Hearing a YouTube video", lambda: False):
        assert locks.in_use(anki_miner.SPEECH_LOCK)
