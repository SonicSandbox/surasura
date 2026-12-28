"""Tools' shelf, the Qt-free half (`app/services/tools_shelf.py`; Settings revamp S13, Tools r2): which tiles stand on the
shelf and the one state each says — bright (HERE), dim (AWAY: not on this computer) or amber (NEEDS: a decision waits).
Pure: every case hands in the settings, the library's language (ja / zh), the page's look (ctx) and the live facts."""
import pytest

from app.services import tools_shelf as ts

LOOKED = frozenset({"looked", "modules.junban", "modules.irodori", "modules.youtube_downloader", "miner_found",
                    "ukai_on"})
SETTINGS = {"enable_junban": True, "enable_irodori": False, "enable_youtube_transcripts": True,
            "junban_auto_backfill": True}
FACTS = {"hato": "1.1.0", "ukai": ({"version": "0.4.2"}, 0), "tsubasa": "0.9.1",
         "torii": "0.1.0"}


def test_every_tool_present_and_known_stands_bright_with_its_one_state():
    shelf = ts.tiles(SETTINGS, "ja", LOOKED, FACTS)
    assert tuple(shelf) == ts.APPS + ts.SMALL                        # the shelf's order, apps first
    assert all(t.shows for t in shelf.values())
    says = {tool: (t.level, t.say, t.value) for tool, t in shelf.items()}
    assert says == {
        "anki_miner": (ts.HERE, "installed", ""), "hato": (ts.HERE, "version", "1.1.0"),
        "ukai": (ts.HERE, "version", "0.4.2"), "piyo": (ts.HERE, "ready", ""),
        "card_order": (ts.HERE, "on", ""), "backfill": (ts.HERE, "by_itself", ""),
        "ai_voice": (ts.HERE, "off", ""), "youtube": (ts.HERE, "on", ""), "tsubasa": (ts.HERE, "version", "0.9.1"),
        "torii": (ts.HERE, "reads", "")}
    assert ts.needs(shelf) == ()                                     # nothing amber: no *needs you*


@pytest.mark.parametrize("found, shows", [("0.1.0", True), ("", True), (None, False)])
def test_torii_stands_only_where_it_is_found(found, shows):
    """Nothing in Surasura installs it, so a computer without it sees no dim tile to wonder about."""
    tile = ts.tiles(SETTINGS, "zh", LOOKED, dict(FACTS, torii=found))["torii"]
    assert tile == (ts.Tile(True, ts.HERE, "reads", "") if shows else ts.Tile(False, None, "", ""))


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
    stone or a word (level None) until their read lands; Piyo (inside Surasura) is bright at once."""
    shelf = ts.tiles({}, "ja", frozenset(), {})
    assert {t for t in ts.TOOLS if not shelf[t].shows} == {"card_order", "backfill", "ai_voice", "youtube", "ukai",
                                                                "torii"}
    for tool in ("anki_miner", "hato", "tsubasa"):
        assert shelf[tool].shows and shelf[tool].level is None and shelf[tool].say == "", tool
    assert shelf["piyo"].level == ts.HERE


def test_switches_read_off_when_the_settings_never_name_them_and_backfill_says_on_a_press():
    shelf = ts.tiles({}, "ja", LOOKED, FACTS)
    assert [shelf[t].say for t in ("card_order", "ai_voice", "youtube", "backfill")] == ["off", "off", "off", "on_press"]


def test_hato_and_tsubasa_naming_no_version_say_installed():
    shelf = ts.tiles(SETTINGS, "zh", LOOKED, dict(FACTS, hato="", tsubasa=""))
    assert (shelf["hato"].say, shelf["tsubasa"].say) == ("installed", "installed")


def test_an_unknown_tool_is_a_key_error():
    with pytest.raises(KeyError):
        ts.tile("anilist", SETTINGS, "ja", LOOKED, FACTS)


# --- S14: a panel's setup stones and its foot -------------------------------------------------------------------------- #
def test_anki_miners_stones_follow_its_cards_own_checks_and_light_nothing_before_the_look():
    """The four stones are the card's four checks, in order: the first not ok stops the count (its stone ringed)."""
    codes, at = ts.steps("anki_miner", SETTINGS, "ja", {})
    assert codes == ("installed", "up_to_date", "profile", "set_up") and at is None     # not looked yet: nothing lit
    ok = {check: "ok" for check in ts.MINER_CHECKS}
    assert ts.steps("anki_miner", SETTINGS, "ja", {"miner": ok})[1] == 4
    assert ts.steps("anki_miner", SETTINGS, "ja", {"miner": dict(ok, anki_miner_profile="needs-you")})[1] == 2
    # the checks after a failed one are never run (`connect.setup`: "not-checked"): the count stops at the failure
    unrun = {"anki_miner": "ok", "anki_miner_version": "update", "anki_miner_profile": "not-checked",
             "anki_miner_setup": "not-checked"}
    assert ts.steps("anki_miner", SETTINGS, "ja", {"miner": unrun})[1] == 1
    assert ts.steps("anki_miner", SETTINGS, "ja", {"miner": {}})[1] == 0               # not installed


@pytest.mark.parametrize("language, key", [("ja", "subs_with_hato"), ("zh", "subs_with_hato_zh")])
def test_hatos_stones_are_here_then_the_learners_yes_for_this_librarys_language(language, key):
    assert ts.steps("hato", {}, language, {})[1] is None
    assert ts.steps("hato", {}, language, {"hato": None})[1] == 0                      # not installed
    assert ts.steps("hato", {}, language, {"hato": "1.2.0"})[1] == 1
    assert ts.steps("hato", {key: True}, language, {"hato": "1.2.0"})[1] == 2
    other = "subs_with_hato_zh" if language == "ja" else "subs_with_hato"
    assert ts.steps("hato", {other: True}, language, {"hato": ""})[1] == 1             # the other library's yes: not this


def test_ukais_stones_wait_on_the_pairing_and_piyo_and_the_small_tools_have_none():
    assert ts.steps("ukai", {}, "ja", {})[1] is None
    # unpaired: nothing here can tell Ukai is in the browser, so the first step is the next one
    assert ts.steps("ukai", {}, "ja", {"ukai": (None, 0)}) == (("in_chrome", "pair", "lines"), 0)
    assert ts.steps("ukai", {}, "ja", {"ukai": ({"version": "1.0.2"}, 0)})[1] == 2       # paired, no lines yet
    assert ts.steps("ukai", {}, "ja", {"ukai": ({"version": "1.0.2"}, 12)})[1] == 3
    for tool in ("piyo",) + ts.SMALL:
        assert ts.steps(tool, SETTINGS, "ja", FACTS) == ((), None)


def test_a_panels_foot_says_where_the_tool_lives_in_a_few_words():
    shelf = ts.tiles(SETTINGS, "ja", LOOKED, FACTS)
    assert ts.foot("ukai", shelf["ukai"], {"ukai": (None, 0)}) == ("browser", "")
    assert ts.foot("ukai", shelf["ukai"], FACTS) == ("paired_version", "0.4.2")
    assert ts.foot("ukai", shelf["ukai"], {"ukai": ({"id": "ext"}, 3)}) == ("paired", "")   # no version said
    assert ts.foot("hato", shelf["hato"], FACTS) == ("version", "1.1.0")
    for tool in ("piyo", "card_order", "backfill", "youtube"):
        assert ts.foot(tool, shelf[tool], FACTS) == ("inside", "")
    assert ts.foot("anki_miner", shelf["anki_miner"], FACTS) == ("", "")          # its card says its version
