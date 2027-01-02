"""A line read aloud and made mp3 (`prepare`, `live`), by Surasura's own AI voice (`app/listening.py`, VOICES).

`tests/test_piyo_phone_voices.py`.
"""
import io
import os
import re
import tempfile
import wave

from app import listening

LANGUAGE = "ja"
PAUSE_S = 0.35                      # between two sentences of one line (a story is one line)
NO_FFMPEG = "The PC needs ffmpeg to make a pack's audio."
_OPEN, _CLOSE, _ENDS = "「『（(【〈《", "」』）)】〉》", "。！？!?…"


def sentences(text):
    """The line cut after each 。！？!?… outside quotes and at each line break; what holds no word is dropped."""
    out, now, depth = [], "", 0
    for n, ch in enumerate(text):
        if ch == "\n":
            out.append(now)
            now, depth = "", 0
            continue
        now += ch
        depth += (ch in _OPEN) - (ch in _CLOSE and depth > 0)
        if ch in _ENDS and depth == 0 and text[n + 1:n + 2] not in tuple(_ENDS + _CLOSE):
            out.append(now)
            now = ""
    return [s.strip() for s in out + [now] if re.search(r"\w", s)]


def why_not(settings):
    """Why no pack can be voiced now, in a sentence, or None."""
    if not listening.ffmpeg():
        return NO_FFMPEG
    return listening.why_not(LANGUAGE, settings)


def usable(line):
    """Why the voice can't read a line, or None."""
    module = listening.voice(LANGUAGE)
    parts = sentences(line)
    if not parts:
        return "there is nothing to read in it"
    return next(filter(None, map(module.usable, parts)), None) if module is not None else None


def busy():
    """What entering a Voice raises while another run (card audio) holds it: for an `except`."""
    return getattr(listening.voice(LANGUAGE), "Busy", ())


class Voice:
    """The voice, held while inside."""

    def __init__(self, settings):
        self._settings, self._speaker = settings, None

    def __enter__(self):
        module = listening.voice(LANGUAGE)
        if module is None:
            raise listening.Problem(listening.NO_VOICE)
        speaker = module.Speaker(self._settings)
        speaker.__enter__()
        self._speaker = speaker
        return self

    def __exit__(self, *_exc):
        if self._speaker is not None:
            self._speaker.__exit__(None, None, None)

    def rest(self):
        """The seconds the voice wants before its next line (the graphics card's rest)."""
        return int(getattr(self._speaker, "rest_before", lambda: 0)())

    def speak(self, line):
        """The line as one wav."""
        parts = [listening.read_wav(self._speaker.speak(s)) for s in sentences(line)]
        if not parts or any(not pcm for _r, _c, pcm in parts):
            raise listening.Problem("No audio came back.")
        rate, channels = parts[0][:2]
        if any((r, c) != (rate, channels) for r, c, _pcm in parts):
            raise listening.Problem("The voice gave its sentences in different formats.")
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(channels)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes((b"\0" * (int(PAUSE_S * rate) * 2 * channels)).join(pcm for _r, _c, pcm in parts))
        return out.getvalue()


def to_mp3(wav, path):
    """The wav's bytes as an mp3 at `path`, whole or not at all."""
    tool = listening.ffmpeg()
    if not tool:
        raise listening.Problem(NO_FFMPEG)
    fd, source = tempfile.mkstemp(suffix=".wav", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(wav)
        listening._encode(tool, source, f"{path}.part")
        os.replace(f"{path}.part", path)
    finally:
        os.remove(source)
