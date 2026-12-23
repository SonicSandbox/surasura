"""The packs a phone can fetch (app/piyo_phone/packs.py): made by hand for now, so any file may lie in the folder. A
broken one never hides the good ones, and only a listed pack is ever handed out."""
import hashlib
import json
import os
import zipfile

import pytest

from app.piyo_phone import packs


def _pack(name, language="ja", when=None, body=None, **fields):
    folder = packs.folder(language)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("pack.json", body if body is not None else json.dumps(
            {"format": "piyo-pack/0", "id": name[:-5], "language": language, "made": "2026-11-20T07:30:00",
             "rounds": [{"round_id": "r1", "kind": "cloze", "items": []}], **fields}, ensure_ascii=False))
    if when:
        os.utime(path, (when, when))
    return path


def test_each_pack_is_listed_with_its_size_and_fingerprint_the_newest_first():
    old = _pack("2026-11-20-1.piyo", when=1_000_000_000)
    _pack("2026-11-22-day.piyo", when=1_000_000_100, date="2026-11-22", title="火曜日")
    _pack("2026-11-21-zh.piyo", language="zh", when=1_000_000_050)
    listed = packs.listing()
    assert [p["id"] for p in listed] == ["2026-11-22-day", "2026-11-21-zh", "2026-11-20-1"]
    assert listed[0]["date"] == "2026-11-22" and "date" not in listed[2]
    data = open(old, "rb").read()
    assert listed[2]["size"] == len(data) and listed[2]["sha256"] == hashlib.sha256(data).hexdigest()
    assert packs.path_of("2026-11-20-1") == old


def test_no_folder_is_no_packs_and_none_is_made():
    assert packs.listing() == [] and not os.path.exists(packs.folder("ja"))


@pytest.mark.parametrize("fields", [{"id": "../../secret"}, {"id": "a" * 81}, {"id": 7}, {"format": "piyo-pack/9"},
                                    {"body": "not json"}, {"body": "[]"}, {"language": "sv"}])
def test_a_broken_pack_is_passed_over_and_the_good_one_still_listed(fields):
    _pack("bad.piyo", **{**fields, "language": "ja"} if "body" in fields else fields) \
        if fields.get("language") != "sv" else _pack("bad.piyo", body=json.dumps(
            {"format": "piyo-pack/0", "id": "bad", "language": "sv", "rounds": []}))
    os.makedirs(packs.folder("ja"), exist_ok=True)
    open(os.path.join(packs.folder("ja"), "half.piyo"), "wb").write(b"PK\x03\x04half")
    _pack("good.piyo")
    assert [p["id"] for p in packs.listing()] == ["good"]
    assert packs.path_of("bad") is None


def test_a_day_that_is_not_one_is_left_out():
    _pack("odd.piyo", date="2026-13-40")
    assert "date" not in packs.listing()[0]


def test_two_files_with_one_id_are_one_pack_the_newest():
    _pack("a.piyo", id="same", when=1_000_000_000)
    newer = _pack("b.piyo", id="same", when=1_000_000_100, title="longer than the other one")
    assert len(packs.listing()) == 1 and packs.path_of("same") == newer


def test_a_huge_pack_json_is_never_read_whole(monkeypatch):
    monkeypatch.setattr(packs, "JSON_MOST", 1000)
    _pack("bomb.piyo", title="あ" * 5000)
    assert packs.listing() == []


def test_a_pack_written_again_gets_its_new_fingerprint():
    _pack("p.piyo", when=1_000_000_000)
    before = packs.listing()[0]["sha256"]
    _pack("p.piyo", when=1_000_000_200, title="いま")
    assert packs.listing()[0]["sha256"] != before
