"""A pack's lines read aloud (app/piyo_phone/voices.py), with stand-in voices: no server, no model."""
import io
import types
import wave

import pytest

from app import listening
from app.piyo_phone import voices


def _wav(frames=2400, rate=24000):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\1\0" * frames)
    return out.getvalue()


class Speaker:
    said, rates = [], {}

    def __init__(self, _settings):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.said.append("closed")

    def speak(self, text):
        self.said.append(text)
        return _wav(rate=self.rates.get(text, 24000))


@pytest.fixture
def own(monkeypatch):
    Speaker.said, Speaker.rates = [], {}
    module = types.SimpleNamespace(Speaker=Speaker, why_not=lambda _s: None,
                                   usable=lambda text: "too long" if len(text) > 20 else None)
    monkeypatch.setitem(listening.VOICES, "ja", lambda: module)
    monkeypatch.setattr(listening, "ffmpeg", lambda: "ffmpeg")
    return module


def test_a_story_is_cut_into_its_sentences_and_a_quote_stays_whole():
    assert voices.sentences("森の狩人\n「行け！早く。」と言った。本当！？\n…\n") == [
        "森の狩人", "「行け！早く。」と言った。", "本当！？"]


def test_a_line_is_one_wav_with_a_breath_between_its_sentences(own):
    with voices.Voice({}) as voice:
        rate, channels, pcm = listening.read_wav(voice.speak("雨だ。帰る。"))
    assert (rate, channels, len(pcm) // 2) == (24000, 1, 2 * 2400 + int(voices.PAUSE_S * 24000))
    assert Speaker.said == ["雨だ。", "帰る。", "closed"]
    assert voices.why_not({}) is None and voices.usable("雨だ。帰る。") is None
    assert voices.usable("雨" * 21) == "too long" and voices.usable("。")


def test_what_can_t_be_joined_is_said(own):
    Speaker.rates = {"帰る。": 48000}
    with voices.Voice({}) as voice, pytest.raises(listening.Problem):
        voice.speak("雨だ。帰る。")


def test_a_build_without_the_voice_says_so(own, monkeypatch):
    def gone():
        raise ImportError("not in this build")
    monkeypatch.setitem(listening.VOICES, "ja", gone)
    assert voices.why_not({}) == listening.NO_VOICE
    with pytest.raises(listening.Problem):
        voices.Voice({}).__enter__()


def test_no_ffmpeg_is_said_before_anything_is_written(own, monkeypatch, tmp_path):
    monkeypatch.setattr(listening, "ffmpeg", lambda: None)
    assert voices.why_not({}) == voices.NO_FFMPEG
    with pytest.raises(listening.Problem):
        voices.to_mp3(_wav(), str(tmp_path / "a.mp3"))
    assert not list(tmp_path.iterdir())
