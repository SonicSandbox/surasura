"""A subtitle whose file name is garbled reads as its real name, and its video is found by it.

A zip made on Japanese Windows holds its names in Shift_JIS and doesn't say so; an unpacker elsewhere (7-Zip, Windows'
own) reads those bytes as CP437 and leaves `âIü[âoü[âìü[âh - 11.srt` on disk for `オーバーロード - 11.srt`. The same
happens to a Chinese zip (GBK) and to a Mac's (UTF-8). One rule, `episode_names.mended`, gives the name back where a
name is read; no file is renamed.

What a wrong answer would cost: a real name changed (*Übel Blatt*, *Pokémon*), which the learner could not explain; a
garbled title in the library and the journey; a line whose video stands beside it with no ▶.
"""
import json
import os
import unicodedata

import pytest

from app import episode_names as en
from app import library_store as ls
from app import static_html_generator as gen
from app.connect import videos
from app.services import play
from tests.test_library_store_sources import _found, _source_root
from tests.test_library_store_support import LANGUAGES
from tests.test_line_video import _app, _finished
from tests.test_sources_scan import _drive, _empty, _fresh_module_state, _video  # noqa: F401
from tests.test_video_found import _elsewhere, _looks

SHOW = {"ja": "オーバーロード", "zh": "进击的巨人"}
CODEC = {"ja": "cp932", "zh": "gb2312"}


def garbled(name, codec):
    """`name` as an unpacker that reads its bytes as CP437 leaves it."""
    return name.encode(codec).decode("cp437")


@pytest.mark.parametrize("name, codec", [
    ("オーバーロード - 11.srt", "cp932"), ("進撃の巨人 第05話.ja.srt", "cp932"), ("日常 - 01.srt", "cp932"),
    ("[Group] ダンジョン飯 - 07 [1080p].ass", "cp932"), ("とらドラ!SP.srt", "cp932"), ("けいおん!!", "cp932"),
    ("进击的巨人 - 01.srt", "gb2312"), ("海贼王 第02集.srt", "gb2312"),
    ("オーバーロード - 12.srt", "utf-8"), ("進擊的巨人 - 03.srt", "utf-8")])
def test_a_garbled_name_is_read_as_the_name_it_was(name, codec):
    assert garbled(name, codec) != name and en.mended(garbled(name, codec)) == name
    # a Mac's copy of the garbled name (its accents apart, NFD) reads the same
    assert en.mended(unicodedata.normalize("NFD", garbled(name, codec))) == name


@pytest.mark.parametrize("name", [
    "Übel Blatt - 01.srt", "Pokémon - 01.srt", "Señorita - 01.srt", "Château d'Âme.srt", "Élève - 01.srt", "Él.srt",
    "Örökölt.srt", "Hämähäkki - 02.srt", "Hâlâ_GÜNÜNÜZ - 01.srt", "Ranma ½ - 03.srt", "¡Hola! ¿Qué tal?.srt", "Größe.srt",
    "Overlord II - 11.srt", "オーバーロード - 11.srt", "ポケモン.srt", "进击的巨人 - 01.srt", "進擊的巨人.srt", "", "π - 1998.srt",
    "âIü[âoü[âìü[âh オーバー.srt"])       # (partly real letters: no unpacker's doing)
def test_a_real_name_is_never_changed(name):
    assert en.mended(name) == name


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_one_reading_and_the_journey_say_the_real_show(language):
    show, name = SHOW[language], garbled(f"{SHOW[language]} - 11.srt", CODEC[language])
    n = en.identity(name)
    assert (n.show, n.episode) == (show, 11) and n.key == en.identity(f"{show} - 11.srt").key
    assert gen.shown_name(name) == f"{show} · Ep 11"
    assert en.folder_title(f"{garbled(show, CODEC[language])}/S02") == f"{show} Season 2"


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("where", ["beside", "elsewhere", "one folder below", "garbled too"])
def test_play_finds_the_video_of_a_garbled_subtitle_by_its_real_name(language, where, monkeypatch):
    """The press on ▷ asks for nothing: ▶'s lookup and Connect's (`runner.beside`, `videos.names_for`) ask one rule."""
    store, data_dir = _empty(language)
    good = f"{SHOW[language]} - 11"
    bad = garbled(good, CODEC[language])
    asked = []
    with store:
        item, rel = _finished(store, data_dir, language, bad + ".srt")
        if where == "beside":
            _video(os.path.join(data_dir, *rel.split("/")[:-1], good + ".mkv"))
        else:
            root = _drive("films")
            _video(os.path.join(root, *(["S1"] if where == "one folder below" else []),
                                (bad if where == "garbled too" else good) + ".mkv"))
            _elsewhere(monkeypatch, language, root)
            looks = _looks(language, store, data_dir)
            assert looks.look_for_videos() and looks.idle(20)
            looks.close()
        got = play.door_route({"lang": language, "item": item, "lines": [], "ask": True}, _app(asked, language))
        assert got["found"] and not asked, "a video with its real name was asked for"
    assert good + ".mkv" in videos.names_for(bad + ".srt") and bad + ".mkv" in videos.names_for(bad + ".ja.srt")


def _work(store, item):
    wid = store.item(item)["work_id"]
    return wid, *store.conn.execute("SELECT title, titles, title_by_user FROM works WHERE id = ?", (wid,)).fetchone()


def _as_before(store, item, title):
    """The title as the version before left it."""
    with store._command("test_old_titles", "sync") as cmd:
        wid = store.item(item)["work_id"]
        store.conn.execute("UPDATE works SET title = ?, titles = '[]' WHERE id = ?", (title, wid))
        store._rekey_work(wid)
        cmd.touch()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_garbled_title_already_in_the_library_is_mended_once_and_nothing_else_moves(language):
    store, data_dir = _empty(language)
    bad = garbled(SHOW[language], CODEC[language])
    with store:
        item, rel = _finished(store, data_dir, language, garbled(f"{SHOW[language]} - 11", CODEC[language]) + ".srt")
        _as_before(store, item, bad)
        order, place = store.token()[1], store.conn.execute("SELECT id, tier, ord, work_id, rel_path FROM items").fetchall()
        wid = _work(store, item)[0]
        assert store.retitle_folder_works() == [wid]
        assert _work(store, item)[1:] == (SHOW[language], json.dumps([bad], ensure_ascii=False), 0)
        assert store.search(SHOW[language])[0] == [wid] and wid in store.search(bad)[0]
        assert store.token()[1] == order and os.path.exists(os.path.join(data_dir, *rel.split("/")))
        assert store.conn.execute("SELECT id, tier, ord, work_id, rel_path FROM items").fetchall() == place
        assert store.retitle_folder_works() == []


def test_a_title_whose_garbled_letters_were_lost_is_read_from_its_files_again():
    """A loose file's title was written NFKC, which turns き's `½` into `1⁄2`: its bytes are gone from the title, not
    from the file's name."""
    store, data_dir = _empty("ja")
    show = "きんいろモザイク"
    with store:
        item, _rel = _finished(store, data_dir, "ja", garbled(f"{show} - 01", "cp932") + ".srt")
        old = unicodedata.normalize("NFKC", garbled(show, "cp932"))
        assert en.mended(old) == old
        _as_before(store, item, old)
        store.retitle_folder_works()
        assert _work(store, item)[1] == show


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_title_the_learner_named_and_a_real_accented_one_stay(language):
    store, data_dir = _empty(language)
    bad = garbled(SHOW[language], CODEC[language])
    with store:
        item, _ = _finished(store, data_dir, language, garbled(f"{SHOW[language]} - 11", CODEC[language]) + ".srt")
        _as_before(store, item, "Übel Blatt")           # (its folder's own name, whatever its files are called)
        assert store.retitle_folder_works() == [] and _work(store, item)[1] == "Übel Blatt"
        store.rename_work(store.item(item)["work_id"], bad)
        assert store.retitle_folder_works() == [] and _work(store, item)[1] == bad


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_new_loose_episode_and_a_new_garbled_folder_get_the_real_title(language):
    show, codec = SHOW[language], CODEC[language]
    assert ls.show_of_name(garbled(f"{show} - 11.srt", codec)) == show
    assert ls.folder_title(garbled(show, codec)) == show


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_garbled_folder_is_the_show_the_library_has_already(language):
    """One show, one title: the garbled zip's folder joins the show's own; its files and its folder keep their names."""
    store, data_dir = _empty(language)
    show, codec, src = SHOW[language], CODEC[language], _source_root()
    bad = garbled(show, codec)
    with store:
        root = store.add_source(src)
        first = _found(language, data_dir, src, bad, garbled(f"{show} - 01.srt", codec), 1)
        store.take_in(root, [first], first=True)
        got = _work(store, store.item_id(first["rel"]))
        assert got[1] == show and json.loads(got[2]) == [bad] and f"/{bad}/" in first["rel"]
        real = _found(language, data_dir, src, show, f"{show} - 02.srt", 2)
        other = SHOW["zh" if language == "ja" else "ja"]
        apart = _found(language, data_dir, src, other, f"{other} - 01.srt", 3)
        store.take_in(root, [real, apart])
        late = _found(language, data_dir, src, garbled(other, CODEC["zh" if language == "ja" else "ja"]), "02.srt", 4)
        store.take_in(root, [late])                              # the garbled one second
        works = [_work(store, store.item_id(f["rel"]))[0] for f in (first, real, apart, late)]
        assert works[0] == works[1] != works[2] == works[3]


def test_a_title_changed_between_the_read_and_the_write_is_kept(monkeypatch):
    """The helper reads, then writes in its own command while the window writes too: the newer name stands."""
    store, data_dir = _empty("ja")
    bad = garbled(SHOW["ja"], "cp932")
    with store:
        item, _ = _finished(store, data_dir, "ja", garbled(f"{SHOW['ja']} - 11", "cp932") + ".srt")
        _as_before(store, item, bad)
        real = store._unpacked_title

        def meanwhile(wid, title, fk):
            _as_before(store, item, "Overlord")
            return real(wid, title, fk)
        monkeypatch.setattr(store, "_unpacked_title", meanwhile)
        store.retitle_folder_works()
        assert _work(store, item)[1] == "Overlord"
