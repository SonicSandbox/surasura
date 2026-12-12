# SPDX-License-Identifier: GPL-3.0-or-later
"""JUNBAN-ORDER (3.0.27): with *Learn two shows at once* on, each title's turn takes **its next card in the order you'll
meet them** — 順's one question ("Put your new cards in the order you'll meet them?") and the order without side by
side — never the title's best word by Score from anywhere in the title.

Why it shipped wrong: Kyou-A wove each title's highest-Score word first (`impact`, the 3.0.12 SCOPE's "most useful"),
and its tests asserted that very pick where Score and the journey disagree. So a title's first-episode word could sit
~100 rows down and a learner did days of new cards without clearing episode 1. The rule since: every ordering option
carries a test named after the promise the window shows for it, on a scene where that promise and Score disagree.

What a wrong answer would cost a learner: new cards from late episodes before the first episode's words; one title's
turns skipping ahead while the other follows its episodes. Real words (Japanese and Chinese), a real library store for
the run; never Anki.
"""
import pytest

from modules.junban import connect, pins, plan as P, reposition, spaced
from modules.junban.tests.connect_scene import scene, settings, without_connect
from modules.junban.tests.test_reposition import _patched, _results

LANGUAGES = ["ja", "zh"]
WORDS = {"ja": ["約束", "冒険", "友達", "図書館", "世界", "時間", "未来", "散歩"],
         "zh": ["约定", "冒险", "朋友", "图书馆", "电影", "老师", "音乐", "散步"]}


# --- the weave itself (`plan(weave=)`) ------------------------------------------------------------------------------ #
def _card(card_id, word, file, score, tier="list", **extra):
    """A list card as `_plan_scope` hands it over in content order: `sort` the journey's key (the file it is first met
    in, then Score), `impact` the priority list's key (Score first: what the turns followed before)."""
    card = {"card_id": card_id, "due": 100 + card_id, "type": 0, "queue": 0, "word": word, "deck": "日本語",
            "note": 5000 + card_id, "tier": tier, "sort": (file, -score), "impact": (-score,)}
    card.update(extra)
    return card


def _two_titles(language):
    """Title A: w0 (episode 1), w1 (episode 2), w2 (episode 3); title B: w3 (episode 1), w4 (episode 2) — in each title
    the best word by Score is met LAST. `rank` is the content-order list's row (the order met), as 順 reads it."""
    w = WORDS[language]
    cards = [_card(1, w[0], 1, 10), _card(2, w[1], 3, 50), _card(3, w[2], 5, 90),
             _card(4, w[3], 2, 20), _card(5, w[4], 4, 80)]
    rank = {card["word"]: n for n, card in enumerate(sorted(cards, key=lambda c: c["sort"]))}
    return cards, rank, [[1, 2, 3], [4, 5]]


def _words(stats):
    return [row.word for row in stats["order"]]


def _of(stats, group):
    return [row.word for row in stats["order"] if row.weave is not None and row.weave[0] == group]


@pytest.mark.parametrize("language", LANGUAGES)
def test_each_titles_turn_takes_its_next_card_in_the_order_youll_meet_them_not_its_best_by_score(language):
    """A's episode 1, B's episode 1, A's 2, B's 2, A's 3 — not A's episode-3 word first because its Score is highest."""
    w = WORDS[language]
    cards, rank, groups = _two_titles(language)
    _writes, stats = P.plan([dict(c) for c in cards], rank, weave=groups, width=2)
    assert _words(stats) == [w[0], w[3], w[1], w[4], w[2]]
    assert [row.weave[0] for row in stats["order"]] == [0, 1, 0, 1, 0]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("width", [2, None])
def test_inside_each_title_the_woven_order_is_its_order_without_side_by_side(language, width):
    """The promise as a property: three titles, two (or all) at a time — each title's cards come in exactly the order
    the plan gives them with the weave off."""
    w = WORDS[language]
    cards, rank, groups = _two_titles(language)
    cards += [_card(6, w[5], 6, 70), _card(7, w[6], 7, 30), _card(8, w[7], 8, 60)]
    rank = {card["word"]: n for n, card in enumerate(sorted(cards, key=lambda c: c["sort"]))}
    groups = [[1, 2, 3], [4, 5], [6, 7, 8]]
    _writes, plain = P.plan([dict(c) for c in cards], rank)
    _writes, woven = P.plan([dict(c) for c in cards], rank, weave=groups, width=width)
    for g, ids in enumerate(groups):
        assert _of(woven, g) == [row.word for row in plain["order"] if row.card_id in ids]
    day = [row.weave[0] for row in woven["order"][:4]]
    assert day == ([0, 1, 0, 1] if width == 2 else [0, 1, 2, 0])


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_tiers_stay_a_titles_list_words_before_its_i_plus_1_card_met_in_episode_1(language):
    """Junban's tiers are kept: A's i+1 card (met in episode 1) waits until both titles' list words are woven, though
    it is met before them — as without side by side."""
    w = WORDS[language]
    cards, rank, groups = _two_titles(language)
    cards.append(dict(_card(6, w[5], 1, 5, tier="i+1"), sort=(0,), impact=None))
    groups[0].append(6)
    _writes, stats = P.plan([dict(c) for c in cards], rank, weave=groups, width=2)
    assert _words(stats) == [w[0], w[3], w[1], w[4], w[2], w[5]]


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_word_in_both_titles_is_one_slot_and_the_turn_goes_to_the_titles_next_word_met(language):
    """B's own card of A's episode-1 word takes no turn (Kyou-B's twins): B's turn goes to its episode-1 word, the twin
    waits after the turns — the word is never studied twice in a day."""
    w = WORDS[language]
    cards, rank, groups = _two_titles(language)
    cards.append(_card(6, w[0], 1, 10))                  # the same word, mined from B's episode
    groups[1].insert(0, 6)
    _writes, stats = P.plan([dict(c) for c in cards], rank, weave=groups, width=2)
    assert _words(stats) == [w[0], w[3], w[1], w[4], w[2], w[0]]
    assert [row.card_id for row in stats["order"]][-1] == 6
    assert len(set(_words(stats)[:5])) == 5


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_held_list_card_takes_its_journey_place_once_the_other_title_picks_its_word(language):
    """A list card held for a word of its sentence (`waits`: that word and its list place, in the journey's key) joins
    its title's turns at that place once B picks the word — before A's later episodes, after A's earlier ones."""
    w = WORDS[language]
    cards, rank, groups = _two_titles(language)
    cards.append(dict(_card(6, w[5], 2, 60, tier="multi"), held=True, waits=((w[3],), (2, -60)), sort=(1, 9000),
                      impact=None))
    groups[0].append(6)
    _writes, stats = P.plan([dict(c) for c in cards], rank, weave=groups, width=2)
    assert _words(stats) == [w[0], w[3], w[5], w[4], w[1], w[2]]


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_held_i_plus_1_card_whose_word_never_comes_takes_no_turn(language):
    """Only list words take turns (Kyou-D): a held card of the i+1 tier waiting for a word no title gives keeps its
    planned place after the woven cards — never a turn of its own, however early it is met (mutant M14)."""
    w = WORDS[language]
    cards, rank, groups = _two_titles(language)
    cards.append(dict(_card(6, w[5], 1, 99, tier="i+1"), held=True, waits=((w[7],), (0, -99)), sort=(0,),
                      impact=None))
    groups = [[1, 2, 6], [4, 5, 3]]                 # w2 is B's here: B still has a list word when A has only the held one
    _writes, stats = P.plan([dict(c) for c in cards], rank, weave=groups, width=2)
    assert _words(stats) == [w[0], w[3], w[1], w[4], w[2], w[5]]
    assert stats["woven"] == 5


@pytest.mark.parametrize("language", LANGUAGES)
def test_under_priority_order_each_turn_follows_score_as_junban_does(language):
    """*Priority* (Score first) is the order Junban follows there: the turns follow it too — the weave never picks its
    own order, it takes turns over Junban's."""
    w = WORDS[language]
    cards, rank, groups = _two_titles(language)
    cards = [dict(c, sort=c["impact"]) for c in cards]      # `journey_sort("priority", …)`: Score first
    rank = {card["word"]: n for n, card in enumerate(sorted(cards, key=lambda c: c["sort"]))}
    _writes, stats = P.plan(cards, rank, weave=groups, width=2)
    assert _words(stats) == [w[2], w[4], w[1], w[3], w[0]]
    assert [row.weave[0] for row in stats["order"]] == [0, 1, 0, 1, 0], "woven, turn and turn about"


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_click_in_the_preview_weaves_the_order_youll_meet_them_as_the_run_will(language):
    """I5: `replan` (the preview after a click) gives the run's journey turns, row for row."""
    cards, rank, groups = _two_titles(language)
    _writes, stats = P.plan([dict(c) for c in cards], rank, weave=groups, width=2)
    for off in ([1], [4], [2, 5]):
        clicked = P.replan(stats["order"], exclude=off)
        run = P.plan([dict(c) for c in cards], rank, exclude=off, weave=groups, width=2)
        assert [(r.card_id, r.position) for r in clicked[1]["order"]] == [(r.card_id, r.position)
                                                                           for r in run[1]["order"]]


# --- through the runs 順 makes, on a real store ----------------------------------------------------------------------- #
# Show A (6 episodes) and show B (3) on NOW, side by side on, the journey's files numbered as the store interleaves
# them. In each show the best word by Score is in episode 2; episode 1's words are the weaker ones.
PLACES = {0: ("a", 0), 5: ("a", 0), 1: ("a", 1), 3: ("b", 0), 2: ("b", 1)}
SCORES = {0: 40, 5: 35, 1: 90, 3: 20, 2: 80}
SAID = {"ja": "{}の話をした。", "zh": "我们聊了{}。"}


def _store_scene(tmp_path, language):
    """-> (store, a, b, fake, journey {word index: file number}, the word indexes in the order met). Anki holds the
    cards best Score first (the order the weave left them before), A's episode-2 word first."""
    from tests.test_side_by_side import _library
    from modules.junban import show_tags
    store, a, b, _book, _d = _library(language)
    store.set_library_options(side_by_side=True)
    store.record_analysed(store.versions()["order_version"])          # (as a Generate leaves it)
    w = WORDS[language]
    items = {"a": a, "b": b}
    files = show_tags.file_items(language)
    journey = {k: files.index(items[title][episode]) + 1 for k, (title, episode) in PLACES.items()}
    by_score = sorted(SCORES, key=lambda k: -SCORES[k])
    fake = scene(tmp_path, without_connect([(w[k], SAID[language].format(w[k]), 1000 + k, [], 0) for k in by_score]))
    for k in by_score:
        title, episode = PLACES[k]
        rel = store.item(items[title][episode])["rel_path"].replace("\\", "/")
        source = rel.split("/")[-2] + " — " + rel.split("/")[-1].rsplit(".", 1)[0] + " @ 00:01:00"
        fake.notes[fake.card_of(w[k])["note"]]["fields"]["MiscInfo"]["value"] = source
    order = sorted(journey, key=lambda k: (journey[k], -SCORES[k]))
    _results(tmp_path, progressive=[(journey[k], w[k], w[k], SCORES[k], 5) for k in order])
    return store, a, b, fake, journey, order


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("order", ["content", "priority"])
def test_through_every_run_each_titles_cards_come_in_the_learners_own_order(tmp_path, monkeypatch, language, order):
    """The 順 window's preview, its Reorder (what lands in Anki) and — as I'll meet it — the fast re-plan's automatic
    job. *As I'll meet it*: turn and turn about, each show's episode-1 words before its episode-2 word — A's w0, B's
    w3, A's w5, then B's and A's episode-2 words; never a show's episode-2 word (its best by Score) first. *By leverage*: each show's highest-Score card first, as Junban orders
    without side by side (Sonic 12-09: "keeping that setting in tact, but doing it for the 2 options as split")."""
    monkeypatch.setattr(connect, "PINS", True)
    monkeypatch.setattr(pins, "read", lambda language: ([], {}, {}, set()))
    store, a, b, fake, journey, met = _store_scene(tmp_path, language)
    assert store.side_by_side()[:2] == [a, b]
    w = WORDS[language]
    if order == "content":
        want = [w[0], w[3], w[5], w[2], w[1]]               # A ep1, B ep1, A ep1, B ep2, A ep2: turn and turn about
        assert set(want[:3]) == {w[k] for k in met if PLACES[k][1] == 0}
    else:
        _results(tmp_path, priority=[(w[k], w[k], SCORES[k], 5) for k in sorted(SCORES, key=lambda k: -SCORES[k])])
        want = [w[1], w[2], w[0], w[3], w[5]]               # each show's best by Score first, turn and turn about
    chosen = settings(junban_unlisted="list_first", target_language=language, study_order=order)
    with _patched(fake):
        _writes, preview = reposition.dry_run(chosen)
        report = reposition.run(chosen)
    assert report["ok"], report["problems"]
    assert [row.word for row in preview["order"]] == want
    assert [row.weave[0] for row in preview["order"]] == [0, 1, 0, 1, 0]
    assert fake.queue_order() == want, "what lands in Anki is what the preview showed"
    if order == "content":
        rows = [{"Sequence": journey[k], "Word": w[k], "Orth": w[k], "Score": SCORES[k], "Occurrences (Global)": 5}
                for k in met]
        with _patched(fake):
            job = reposition.run(chosen, refresh=False, job=spaced.Job(automatic=True, rows=rows))
        assert job["ok"], job["problems"]
        assert fake.queue_order() == want, "the fast re-plan keeps the journey's turns: nothing to rewrite"
    store.close()
