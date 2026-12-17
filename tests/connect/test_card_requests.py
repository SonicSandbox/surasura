"""The wire format sent to a Miner without the optional card features."""
import hashlib
import json
import os
from pathlib import Path

import pytest

from app.connect import add_audio, anki_miner as miner, fields, lineup


def test_legacy_card_requests(tmp_path, monkeypatch):
    """Check the exact arguments and file bytes from 1752c0d4. Only the scratch path varies."""
    info = {"app": "3.13.0", "features": ["named-words-whitelisted", "word-from-line", "render"]}
    mapping = fields.Mapping("日本語::Mining", "Lapis", {
        "word": "Word", "sentence": "Sentence", "audio": "SentenceAudio", "picture": "Picture"},
        "Word", "Sentence", None, None, None)
    words = [{"word": "本", "reading": "", "line_start": 12.5, "line_text": "この本を読みます。",
              "line_expansion": [0, 0], "sent": ["本"]}]
    video, sub = str(tmp_path / "ep.mkv"), str(tmp_path / "ep.srt")
    args = ("am.exe", "ja", "j7", video, sub, words, mapping, "Surasura", str(tmp_path))
    calls, digests = [], {}

    class Captured(Exception):
        pass

    def capture(program, argv, **kw):
        assert program == "am.exe"
        calls.append([arg.replace(str(tmp_path) + os.sep, "") for arg in argv])
        if argv[0] == "check":
            return {"ok": True, "result": {"ready": True, "items": []}}
        body = Path(argv[1]).read_bytes()
        for ascii_only in (True, False):
            prefix = json.dumps(str(tmp_path), ensure_ascii=ascii_only)[1:-1].encode()
            body = body.replace(prefix, b"ROOT")
        digests[argv[0]] = hashlib.sha256(body.replace(b"ROOT\\\\", b"ROOT/")).hexdigest()
        raise Captured

    monkeypatch.setattr(miner, "api", capture)
    with miner.card_session():
        with pytest.raises(Captured):
            miner._mine_held(*args, 1, 0.0, 30, known=(info, "p1"))
        with pytest.raises(Captured):
            miner.render_line(*args, known=(info, "p1"), sentence_only=True)
        with pytest.raises(Captured):
            add_audio.cut("am.exe", "ja", "p1", {1: lineup.Cue(video, sub, 12.5, 1, "本")}, str(tmp_path))
    check = ["check", "--language", "ja", "--profile", "p1"]
    assert calls == [check, ["mine", "run-1.json"], check, ["render", "render-1.json"], ["media", "media-1.json"]]
    run = "150adbee21284c8e169d8b51183a3e19cf8bf12cb78085098c80a3c156ba4831"
    assert digests == {"mine": run, "render": run,
                       "media": "5c45ef21f82a5dbe3a71f6ed7fdf4ed1bf4f04c2be50250baf4b3774c4dc7901"}
