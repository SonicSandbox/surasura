"""Tools' shelf, the Qt-free half (`app/services/tools_shelf.py`; Settings revamp S13, Tools r2): which tiles stand on the
shelf and the one state each says — bright (HERE), dim (AWAY: not on this computer) or amber (NEEDS: a decision waits).
Pure: every case hands in the settings, the library's language (ja / zh), the page's look (ctx) and the live facts."""
import pytest

from app.services import tools_shelf as ts

LOOKED = frozenset({"looked", "modules.junban", "modules.irodori", "modules.youtube_downloader", "miner_found",
                    "ukai_on"})
SETTINGS = {"enable_junban": True, "enable_irodori": False, "enable_youtube_transcripts": True,
            "junban_auto_backfill": True}
FACTS = {"hato": "1.1.0", "ukai": ({"version": "0.4.2"}, 0), "tsubasa": "0.9.1"}


def test_every_tool_present_and_known_stands_bright_with_its_one_state():
    shelf = ts.tiles(SETTINGS, "ja", LOOKED, FACTS)
    assert tuple(shelf) == ts.APPS + ts.SMALL                        # the shelf's order, apps first
    assert all(t.shows for t in shelf.values())
    says = {tool: (t.level, t.say, t.value) for tool, t in shelf.items()}
    assert says == {
        "anki_miner": (ts.HERE, "installed", ""), "hato": (ts.HERE, "version", "1.1.0"),
        "ukai": (ts.HERE, "version", "0.4.2"), "piyo": (ts.HERE, "ready", ""),
        "card_order": (ts.HERE, "on", ""), "backfill": (ts.HERE, "by_itself", ""),
        "ai_voice": (ts.HERE, "off", ""), "youtube": (ts.HERE, "on", ""), "tsubasa": (ts.HERE, "version", "0.9.1")}
    assert ts.needs(shelf) == ()                                     # nothing amber: no *needs you*


def test_tools_not_on_this_computer_go_dim_and_say_get():
    """Anki Miner not found, hato not installed, tsubasa's program missing (a source run): dim, never hidden."""
    ctx = LOOKED - {"miner_found"}
    shelf = ts.tiles(SETTINGS, "ja", ctx, dict(FACTS, hato=None, tsubasa=False))
    assert (shelf["anki_miner"].level, shelf["anki_miner"].say) == (ts.AWAY, "get")
    assert (shelf["hato"].level, shelf["hato"].say) == (ts.AWAY, "get")
    assert (shelf["tsubasa"].level, shelf["tsubasa"].say) == (ts.AWAY, "not_found")
    assert all(shelf[t].shows for t in ("anki_miner", "hato", "tsubasa"))


def test_ukai_unpaired_turns_amber_and_is_the_one_that_needs_you():
    shelf = ts.tiles(SETTINGS, "ja", LOOKED, dict(FACTS, ukai=(None, 3)))
    assert (shelf["ukai"].level, shelf["ukai"].say) == (ts.NEEDS, "pair")
    assert ts.needs(shelf) == ("ukai",)
    paired_no_version = ts.tiles(SETTINGS, "ja", LOOKED, dict(FACTS, ukai=({"device": "pc"}, 0)))["ukai"]
    assert (paired_no_version.level, paired_no_version.say) == (ts.HERE, "paired")


def test_ukai_stands_only_while_its_door_class_is_on():
    """`ukai_on` off: Ukai's tile goes — and an amber Ukai off the shelf is never counted."""
    shelf = ts.tiles(SETTINGS, "ja", LOOKED - {"ukai_on"}, dict(FACTS, ukai=(None, 0)))
    assert not shelf["ukai"].shows and ts.needs(shelf) == ()


@pytest.mark.parametrize("module, gone", [
    ("modules.junban", {"card_order", "backfill"}),
    ("modules.irodori", {"ai_voice"}),
    ("modules.youtube_downloader", {"youtube"}),
])
def test_a_missing_module_takes_its_tiles_off_the_shelf_and_nothing_else(module, gone):
    shelf = ts.tiles(SETTINGS, "ja", LOOKED - {module}, FACTS)
    assert {tool for tool, t in shelf.items() if not t.shows} == gone


def test_ai_voice_goes_in_a_chinese_library_the_voice_reads_japanese():
    ja = ts.tiles(SETTINGS, "ja", LOOKED, FACTS)
    zh = ts.tiles(SETTINGS, "zh", LOOKED, FACTS)
    assert ja["ai_voice"].shows and not zh["ai_voice"].shows
    assert {t for t in ts.TOOLS if not zh[t].shows} == {"ai_voice"}   # every other tool stands for 中文 too


def test_before_the_look_answers_a_modules_tool_waits_unshown_and_the_apps_say_nothing_yet():
    """The page's first build: no ctx, no facts. A module's tile never shows then goes; the apps stand without a
    stone or a word (level None) until their read lands; Piyo and tsubasa (inside Surasura) are bright at once,
    tsubasa without a word until its version is read."""
    shelf = ts.tiles({}, "ja", frozenset(), {})
    assert {t for t in ts.TOOLS if not shelf[t].shows} == {"card_order", "backfill", "ai_voice", "youtube", "ukai"}
    for tool in ("anki_miner", "hato"):
        assert shelf[tool].shows and shelf[tool].level is None and shelf[tool].say == "", tool
    assert shelf["piyo"].level == ts.HERE
    assert (shelf["tsubasa"].level, shelf["tsubasa"].say) == (ts.HERE, "")


def test_switches_read_off_when_the_settings_never_name_them_and_backfill_says_on_a_press():
    shelf = ts.tiles({}, "ja", LOOKED, FACTS)
    assert [shelf[t].say for t in ("card_order", "ai_voice", "youtube", "backfill")] == ["off", "off", "off", "on_press"]


def test_hato_and_tsubasa_naming_no_version_say_installed():
    shelf = ts.tiles(SETTINGS, "zh", LOOKED, dict(FACTS, hato="", tsubasa=""))
    assert (shelf["hato"].say, shelf["tsubasa"].say) == ("installed", "installed")


def test_an_unknown_tool_is_a_key_error():
    with pytest.raises(KeyError):
        ts.tile("anilist", SETTINGS, "ja", LOOKED, FACTS)
