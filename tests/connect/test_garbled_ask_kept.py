"""A card asked for on an episode with a garbled name is still that ask once the name reads right.

Two changes meet here: a garbled title is mended in the journey (`episode_names.mended`), and the journey keeps each ask
by the key its page had for the sentence. A sentence with a time is keyed by its episode's number in the library, which
the mend never touches; one without (its video not found, or the audio switch off) by its text and its episode's title.

What a wrong answer costs a learner: after an update their sentence shows no ☆, and a second press makes a second card.
Real Japanese (.ass) and Chinese (.srt) subtitles; the library, the ledger and the door are real.
"""
import os
import shutil

import pytest

from app import cues, library_store
from app import episode_names as en
from app.connect import door_routes, swap
from tests import cli_helpers as h
from tests import connect_helpers as c
from tests.connect.test_journey_pending import _asks
from tests.connect.test_kantan_sl_swap import CASES, JA, ZH, _lists, _row, ledger  # noqa: F401
from tests.connect.test_swap_time import _cue, _page_body, _page_line, _post, opened  # noqa: F401
from tests.test_garbled_names import CODEC, SHOW, garbled


def _garbled_library(lang):
    """The case's real subtitle as an episode whose name an unpacker garbled, no video -> (item id, rel path, its path)."""
    path = JA if lang == "ja" else ZH
    folder = h.seed_library(lang, files=[os.path.basename(path)], templates=False)
    name = garbled(f"{SHOW[lang]} - 11", CODEC[lang]) + os.path.splitext(path)[1]
    os.remove(os.path.join(folder, os.path.basename(path)))
    shutil.copyfile(path, os.path.join(folder, name))
    h.write_settings(target_language=lang, connect_enabled=True, line_player=False)
    data_dir, user_files = c.dirs(lang)
    assert library_store.maintain(lang, data_dir, user_files, from_folders=True) == library_store.EXIT_DONE
    _lists(lang)
    with c.store(lang) as s:
        [item] = s.ids("now")
        rel = str(s.item(item)["rel_path"]).replace("\\", "/")
    return item, rel, os.path.join(data_dir, *rel.split("/"))


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("timed", [True, False])
def test_an_ask_made_under_the_garbled_title_is_one_ask_after_the_mend(tmp_path, ledger, lang, opened, timed,  # noqa: F811
                                                                      monkeypatch):
    monkeypatch.setattr(door_routes, "_connect_running", lambda: False)
    word, _old, other = CASES[lang]
    item, rel, path = _garbled_library(lang)
    cue = _cue(lang, other)
    at = cues.seconds(cue.start) if timed else None

    def page(results):  # the sentence as a journey rendered now holds it, and the press it sends (each version its own
        results.mkdir()                                                     # folder: the names kept there go by the code)
        text, _at, src = _page_line(results, lang, word, rel, path, cue.text)
        assert src[5] == item
        return src[0], _page_body(word, text, at, src)
    with monkeypatch.context() as before:
        before.setattr(en, "mended", lambda name: name)         # the journey as the version before drew it
        en.identity.cache_clear()
        old_title, old = page(tmp_path / "before")
    en.identity.cache_clear()
    got = _post(opened, "card/make", lang, old)
    assert got.get("ok"), got
    title, new = page(tmp_path / "after")
    assert SHOW[lang] in title and SHOW[lang] not in old_title

    [ask] = _asks(opened, lang)["swaps"]
    assert ask["line"] == old["line_id"]
    assert (ask["line"] == new["line_id"]) is timed, "with a time the page finds it at once"
    # pressed again on the mended page: the same ask, now under the key this page has. Never a second card
    again = _post(opened, "card/make", lang, dict(new, at=2))
    assert again.get("ok") and again["id"] == got["id"], again
    [ask] = _asks(opened, lang)["swaps"]
    assert (ask["id"], ask["line"]) == (got["id"], new["line_id"])
    assert _row(ledger, got["id"])["line_id"] == swap.line_id(item, cues.seconds(cue.start))
