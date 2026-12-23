"""Ready to watch on the journey's stone (READY-WATCH, 3.0.23; READY-LEARNED, 3.0.24): an episode is ready only when
every word in it, wherever it was first met, is learned — known (studied in Anki at least once: the known-words sync
reads only studied notes) or ignored. A card made but never studied doesn't count: its word is still on the list. The
page's *N new* counts each word once, at its first episode, so an episode can show 0 new while it still holds an
earlier episode's word not learned: such an episode never gets the mark. A watched episode drops it; pre-studied and
ready both show. The render reads the plan's per-file counts (each file's uses of every listed row, the words not known
or ignored at its run) against the page's words (the list's rows: none of them learned yet) — its flag's 8
(`journey_render._ready`).
"""
import gzip
import json
import os

import pytest

from app import journey_render as jr
from app.plan_engine import COUNTS_FILE, Counts, CountsTable, read_counts

# Real words (the samples' own: placed_episode.srt, night_market.srt) and a line each from those samples
WORDS = {"ja": ["冒険", "文化祭", "準備", "授業"], "zh": ["夜市", "频道", "排队", "牛肉面"]}
KNOWN = {"ja": "大砲", "zh": "台北"}                     # a word in the plan but not listed (known): never in the way
LINE = {"ja": "文化祭の準備で大砲を作った", "zh": "我们去夜市排队吃牛肉面"}
READING = {"ja": {"冒険": "ボウケン", "文化祭": "ブンカサイ", "準備": "ジュンビ", "授業": "ジュギョウ"}, "zh": {}}
PATHS = ["Show/ep01.srt", "Show/ep02.srt", "Show/ep03.srt"]


class _NoPitch:
    def of(self, word, reading="", pinyin=""):
        return None


# [key, uses, …] a file: ep02's 0 is w0, met first in ep01; key 4 is the known word (not listed)
LINES = [[0, 2, 1, 1], [2, 3, 0, 2, 4, 1], [3, 1, 4, 5]]


def _setup(language, table_dir=None, lines=LINES, learned=(), progs=None):
    """Three episodes. Each word once, at its first episode: ep01 meets w0 and w1, ep02 meets w2, ep03 meets w3. The
    plan's per-file counts (`lines`): ep02 also holds w0 (first met in ep01); ep03 holds only its own w3 (and a known
    word). `learned`: the word numbers learned by the Generate the page is drawn from (studied in Anki, so in
    KnownWord.json, or ignored): off the list, so on no page row and no listed key. `table_dir`: the counts table the
    Generate writes beside the plan, written there and read back (its keys the listed rows only); else the plan's own
    tables, every key."""
    w = WORDS[language]
    first = [[w[0], w[1]], [w[2]], [w[3]]]
    rows = []
    for e, words in enumerate(first):
        for word in words:
            if w.index(word) in learned:
                continue
            rows.append({"Source File": PATHS[e].split("/")[1], "Source Path": PATHS[e], "Word": word, "Orth": word,
                         "Forms": word, "Reading": READING[language].get(word, ""), "Kana": "",
                         "Occurrences (Global)": 4.0, "Occurrences (File)": 2.0, "Count (High)": 1.0,
                         "Count (Low)": 0.0, "Modality": "", "Context 1": LINE[language], "Src 1": PATHS[e]})
    keys = [[word, READING[language].get(word, "")] for word in w] + [[KNOWN[language], ""]]
    if table_dir is None:
        return rows, Counts({}, [[p] for p in PATHS], keys, [{"main": m, "ph": (), "prog": (100, 90)} for m in lines]), w
    table = CountsTable()
    # the known word and the learned ones: no row, so not in the table
    table.start(keys, [None if k in learned else 1 for k in range(len(w))] + [None], PATHS)
    for f, m in enumerate(lines):
        table.add(m, [], (progs or {}).get(f, (100, 90)))      # `progs`: a file's (counted, known) %, else 90 %
    assert table.write(str(table_dir), "run-1")
    plan = read_counts(os.path.join(str(table_dir), COUNTS_FILE), "run-1")
    assert plan is not None and hasattr(plan.per_file, "keys_of")
    return rows, plan, w


@pytest.fixture(params=["counts table", "plan's own tables"])
def setup(request, tmp_path):
    return lambda language, **kw: _setup(language, tmp_path if request.param == "counts table" else None, **kw)


def _facts(watched=(), pre=None, missing=(), apart=False):
    """The three episodes as one show's (its library order), or `apart`: each its own work, so a show of one."""
    items = {n + 1: {"id": n + 1, "rel_path": p, "tier": "now", "work_id": n + 1 if apart else 1, "parent_folder": "Show",
                     "watched": 1 if n in watched else 0, "availability": "missing" if n in missing else "present",
                     "ord": n + 1, "source_type": "subtitle"} for n, p in enumerate(PATHS)}
    works = {w: {"id": w, "title": "星屑ステーション", "media_type": "anime"} for w in (1, 2, 3)}
    return jr.StoreFacts(items, works, [1, 2, 3], {}, pre or {}, {}, "e1")


def _ready(out):
    return [bool(e[10] & 8) for e in out.head["eps"]]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_card_made_but_never_studied_is_not_learned_so_no_episode_is_ready(language, setup):
    rows, plan, w = setup(language)
    # every word has a card waiting in Anki (the new-card backlog), none studied yet: all still on the list
    out = jr.build(language, rows, facts=_facts(), backlog=set(w), plan=plan, pitch=_NoPitch())
    eps = out.head["eps"]
    assert [e[7] for e in eps] == [2, 1, 1]                 # each word once, at its first episode
    assert _ready(out) == [False, False, False]
    assert [e[10] & 7 for e in eps] == [0, 0, 0]            # the other bits as before


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_an_episode_whose_words_are_all_studied_wherever_first_met_is_ready(language, setup):
    # w0 (ep01's, also in ep02) studied once — still young — and ep02's own w2 studied: both in KnownWord.json, so
    # off the list. ep02 holds only learned words: ready. w1 and w3 have cards made but never studied: ep01 and ep03
    # stay as they are
    rows, plan, w = setup(language, learned={0, 2})
    out = jr.build(language, rows, facts=_facts(), backlog={w[1], w[3]}, plan=plan, pitch=_NoPitch())
    assert [e[7] for e in out.head["eps"]] == [1, 0, 1]
    assert _ready(out) == [False, True, False]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_an_earlier_episodes_word_not_studied_keeps_a_later_episode_from_ready(language, setup):
    # ep02's own w2 and ep03's w3 studied; w0 — met first in ep01, used again in ep02 — has a card but isn't studied.
    # ep02 shows 0 new yet still holds w0: not ready (today's look); ep03 holds only learned words: ready
    rows, plan, w = setup(language, learned={2, 3})
    out = jr.build(language, rows, facts=_facts(), backlog={w[0], w[1]}, plan=plan, pitch=_NoPitch())
    assert [e[7] for e in out.head["eps"]] == [2, 0, 0]
    assert _ready(out) == [False, False, True]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_watched_episode_and_a_missing_file_never_carry_the_mark(language, setup):
    rows, plan, w = setup(language, learned={0, 2, 3})
    assert _ready(jr.build(language, rows, facts=_facts(), plan=plan, pitch=_NoPitch())) == [False, True, True]
    out = jr.build(language, rows, facts=_facts(watched={2}, missing={1}), plan=plan, pitch=_NoPitch())
    eps = out.head["eps"]
    assert _ready(out) == [False, False, False]
    assert eps[2][10] & 1 and eps[1][10] & 2                # watched; missing


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_pre_studied_and_ready_both_show(language, setup):
    rows, plan, w = setup(language, learned={3})
    out = jr.build(language, rows, facts=_facts(pre={3: ("2026-12-02T09:00:00", "press")}), plan=plan,
                   pitch=_NoPitch())
    ep = out.head["eps"][2]
    assert ep[10] & 8 and ep[11] == ["2026-12-02", "press"]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_with_no_plan_nothing_is_ready_and_the_anki_bit_is_as_before(language, setup):
    rows, plan, w = setup(language, learned={3})
    # no plan: the counts aren't known, so no episode is called ready (today's look); an empty library: no episodes
    assert _ready(jr.build(language, rows, facts=_facts(), pitch=_NoPitch())) == [False] * 3
    assert jr.build(language, [], plan=plan, pitch=_NoPitch()).head["eps"] == []
    # with no cards at all, a learned episode is still ready: cards don't decide it
    assert _ready(jr.build(language, rows, facts=_facts(), plan=plan, pitch=_NoPitch())) == [False, False, True]
    # the words' Anki bit (8 in each word's marks) still says which words are on a card
    out = jr.build(language, rows, facts=_facts(), backlog={w[2]}, plan=plan, pitch=_NoPitch())
    words = [x for blob in out.chunks for x in json.loads(gzip.decompress(blob))["w"]]
    assert [bool(x[6] & 8) for x in words] == [False, False, True]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_an_own_new_word_keeps_it_from_ready_even_where_its_plan_line_lacks_it(language, setup):
    # ep03's line holds no listed word (an older plan's, or a word the plan keys another way), yet its own new word w3
    # is on the page, a card made but not studied: not ready
    lines = [[0, 2, 1, 1], [2, 3, 0, 2], []]
    rows, plan, w = setup(language, lines=lines)
    assert _ready(jr.build(language, rows, facts=_facts(), backlog=set(w), plan=plan, pitch=_NoPitch())) == [False] * 3
    # …and once w3 is studied it is
    rows, plan, w = setup(language, lines=lines, learned={3})
    assert _ready(jr.build(language, rows, facts=_facts(), plan=plan, pitch=_NoPitch())) == [False, False, True]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_every_word_learned_marks_every_unwatched_episode_ready(language, tmp_path):
    # the counts table lists nothing (every word studied or ignored) and the page has no words: all three ready
    rows, plan, w = _setup(language, tmp_path, learned={0, 1, 2, 3})
    assert rows == [] and len(plan.keys) == 0
    out = jr.build(language, rows, facts=_facts(watched={0}), plan=plan, pitch=_NoPitch())
    assert _ready(out) == [False, True, True]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_plan_that_lists_words_the_page_lacks_marks_nothing_ready(language, setup):
    # the list's CSV unreadable (no page words) while the plan beside it lists four: nothing can be told learned, so
    # no episode is called ready — every line's listed words would otherwise be on no page and so never asked
    _rows, plan, w = setup(language)
    out = jr.build(language, [], facts=_facts(), backlog=set(w), plan=plan, pitch=_NoPitch())
    assert len(out.head["eps"]) == 3 and _ready(out) == [False] * 3


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_listed_word_the_page_does_not_show_still_keeps_its_episode_from_ready(language, tmp_path):
    # the counts table lists only words not learned, so a listed word counts whether or not the page shows it: here
    # w0 (first met in ep01, used in ep02) is listed but missing from the page's rows; ep02's own w2 is studied
    rows, plan, w = _setup(language, tmp_path, learned={2, 3})
    rows = [r for r in rows if r["Word"] != w[0]]
    out = jr.build(language, rows, facts=_facts(), plan=plan, pitch=_NoPitch())
    assert _ready(out) == [False, False, True]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_with_the_list_unread_the_counts_table_still_tells_a_learned_episode(language, tmp_path):
    # the list's CSV unreadable (no page words): the counts table alone still says ep03 holds no listed word (its own
    # w3 studied), so it is ready; ep01 and ep02 hold listed words, so they aren't
    _rows, plan, w = _setup(language, tmp_path, learned={2, 3})
    assert _ready(jr.build(language, [], facts=_facts(), plan=plan, pitch=_NoPitch())) == [False, False, True]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_plans_own_tables_tell_nothing_ready_when_no_page_word_is_in_the_plan(language):
    # an older run's plan (no counts table) keeps every key, learned or not, so only the page words' keys say which
    # are listed: with the page's words keyed apart from the plan's (another reading) none can be told, so none ready
    rows, plan, w = _setup(language, learned={2, 3})
    assert _ready(jr.build(language, rows, facts=_facts(), plan=plan, pitch=_NoPitch())) == [False, False, True]
    apart = [dict(r, Reading=r["Reading"] + "ー") for r in rows]
    assert _ready(jr.build(language, apart, facts=_facts(), plan=plan, pitch=_NoPitch())) == [False] * 3


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_plans_own_tables_read_an_earlier_word_met_inside_a_set_phrase(language):
    # an older plan keeps a file's set-phrase uses apart ("ph"): w0, used in ep02 only inside a phrase, still keeps
    # ep02 from ready; ep03 holds only learned words
    rows, plan, w = _setup(language, learned={2, 3})
    lines = [{"main": [0, 2, 1, 1], "ph": (), "prog": (100, 90)}, {"main": [2, 3, 4, 1], "ph": [0, 1], "prog": (100, 90)},
             {"main": [3, 1, 4, 5], "ph": (), "prog": (100, 90)}]
    plan = Counts({}, plan.files, plan.keys, lines)
    assert _ready(jr.build(language, rows, facts=_facts(), plan=plan, pitch=_NoPitch())) == [False, False, True]

# --- the Ready to watch list (Sonic's feature 2, 2026-12-13; each show's next first, OPEN 72 (c), 2026-12-19) ------ #
# `head["ready_list"]`: [[episode index, words to learn], …], at most `jr.READY_LIST_MAX`. *To learn* is the same count
# the ▶ reads, never made again: each distinct listed word (not known or ignored at the Generate) in the episode,
# wherever it was first met. Each show offers its next episode (the ▶'s own skips: watched, missing, set aside); ready
# ones first, and only when no show's next one is ready, each show's next with its words to learn.
def _ready_list(out):
    return out.head["ready_list"]


def _counts(monkeypatch, language, rows, **kw):
    """Each episode's words to learn as the list is handed them ({episode: n}, `_new_words`'): the count the ▶ reads,
    wherever each word was first met."""
    seen = {}
    real = jr._ready_list
    monkeypatch.setattr(jr, "_ready_list", lambda new_words, *a: seen.update(new_words) or real(new_words, *a))
    out = jr.build(language, rows, pitch=_NoPitch(), **kw)
    monkeypatch.setattr(jr, "_ready_list", real)
    return seen, out


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_with_none_ready_each_shows_next_comes_with_its_words_to_learn_fewest_first(language, setup, monkeypatch):
    rows, plan, w = setup(language)
    # nothing learned: ep01 holds w0 w1 (2), ep02 holds w2 and ep01's w0 (2: counted where met, not first met),
    # ep03 holds w3 and a known word (1). Each its own show and none ready (OPEN 72 (c)): each show's next with its
    # words to learn, fewest first, then library order — the list never goes empty
    counts, out = _counts(monkeypatch, language, rows, facts=_facts(apart=True), backlog=set(w), plan=plan)
    assert counts == {0: 2, 1: 2, 2: 1}
    assert _ready_list(out) == [[2, 1], [0, 2], [1, 2]]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_an_episode_on_the_ready_list_with_none_left_is_exactly_one_with_the_mark(language, setup):
    # w0 and w2 studied: ep02 holds none (the ▶), ep01 and ep03 one each
    rows, plan, w = setup(language, learned={0, 2})
    out = jr.build(language, rows, facts=_facts(apart=True), backlog={w[1], w[3]}, plan=plan, pitch=_NoPitch())
    assert _ready_list(out) == [[1, 0]]
    assert [e for e, _n in _ready_list(out)] == [e for e, r in enumerate(_ready(out)) if r]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_ready_list_leaves_out_a_watched_episode_and_a_missing_file(language, setup, monkeypatch):
    # ep02 (ready) watched, ep03's file gone: only ep01 is counted; one word left, so not ready, and as no show's next
    # one is, it comes with its one word to learn
    rows, plan, w = setup(language, learned={0, 2})
    counts, out = _counts(monkeypatch, language, rows, facts=_facts(watched={1}, missing={2}, apart=True), plan=plan)
    assert counts == {0: 1}
    assert _ready_list(out) == [[0, 1]]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_ready_list_ties_go_to_the_higher_share_known(language, tmp_path):
    # every word learned, so all three ready, each its own show; ep03's line says more of it is known (95 % against
    # 90 %): it goes first, then library order
    rows, plan, w = _setup(language, tmp_path, learned={0, 1, 2, 3}, progs={2: (100, 95)})
    out = jr.build(language, rows, facts=_facts(apart=True), plan=plan, pitch=_NoPitch())
    assert _ready_list(out) == [[2, 0], [0, 0], [1, 0]]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_ready_list_holds_at_most_its_max(language, tmp_path, monkeypatch):
    assert jr.READY_LIST_MAX == 5
    monkeypatch.setattr(jr, "READY_LIST_MAX", 2)
    rows, plan, w = _setup(language, tmp_path, learned={0, 1, 2, 3})
    out = jr.build(language, rows, facts=_facts(apart=True), plan=plan, pitch=_NoPitch())
    assert _ready_list(out) == [[0, 0], [1, 0]]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_with_no_plan_the_ready_list_is_empty(language, setup):
    rows, plan, w = setup(language)
    # no Generate's counts: nothing can be counted, so no list (the page then draws no section)
    assert _ready_list(jr.build(language, rows, facts=_facts(), pitch=_NoPitch())) == []
    assert _ready_list(jr.build(language, [], pitch=_NoPitch())) == []


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_an_episodes_own_new_word_counts_where_its_plan_line_lacks_it(language, setup, monkeypatch):
    # ep03's line holds no listed word (an older plan's), yet its own w3 is on the page, not learned: it counts 1
    rows, plan, w = setup(language, lines=[[0, 2, 1, 1], [2, 3, 0, 2], []])
    counts, out = _counts(monkeypatch, language, rows, facts=_facts(apart=True), backlog=set(w), plan=plan)
    assert counts == {0: 2, 1: 2, 2: 1}
    assert _ready_list(out) == [[2, 1], [0, 2], [1, 2]]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_an_older_plans_set_phrase_uses_count_once(language, monkeypatch):
    # an older plan keeps a file's set-phrase uses apart ("ph"): w0 inside a phrase in ep02 counts; met both in and out
    # of a phrase, once
    rows, plan, w = _setup(language, learned={2, 3})
    for main, n in (([2, 3, 4, 1], 1), ([2, 3, 0, 1], 1)):
        lines = [{"main": [0, 2, 1, 1], "ph": (), "prog": (100, 90)}, {"main": main, "ph": [0, 1], "prog": (100, 90)},
                 {"main": [3, 1, 4, 5], "ph": (), "prog": (100, 90)}]
        counts, out = _counts(monkeypatch, language, rows, facts=_facts(apart=True),
                              plan=Counts({}, plan.files, plan.keys, lines))
        assert counts == {0: 2, 1: n, 2: 0}, main
        assert _ready_list(out) == [[2, 0]], main


def test_the_ready_list_takes_five_and_puts_an_unknown_share_after_a_known_one():
    # straight on the list's own rule: seven ready episodes; ep 0's % known unknown (None), ep 3's not a number: both
    # after every known share, then library order; five kept
    eps = [[None] * 14 for _ in range(7)]
    for e, pct in enumerate([None, 80.0, 99.0, "x", 85.0, 90.0, 70.0]):
        eps[e][3], eps[e][6], eps[e][10] = e, pct, 0                  # each a show of its own
    assert jr._ready_list({e: 0 for e in range(7)}, eps) == [[2, 0], [5, 0], [4, 0], [1, 0], [6, 0]]
    assert jr._ready_list({e: 1 for e in range(7)}, eps) == [[2, 1], [5, 1], [4, 1], [1, 1], [6, 1]], \
        "none ready: each show's next, with its words to learn"
    assert jr._ready_list({}, eps) == []
    assert jr._ready_list({9: 0}, eps) == []          # an index the page lacks: no list, never the page's draw


# Within a show, in its own order (RR-1219 § 2, OPEN 72): a show offers its next episode (its first not watched, in
# library order) and the ready ones straight after it; never one further on while an earlier one is unwatched.
def _eps(shows, flags=None, pcts=None):
    """`shows`: each episode's show, in library order."""
    eps = [[None] * 14 for _ in shows]
    for e, s in enumerate(shows):
        eps[e][3], eps[e][6], eps[e][10] = s, (pcts or {}).get(e, 90.0), (flags or {}).get(e, 0)
    return eps


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_later_ready_episode_never_comes_before_the_shows_next_one(language, setup):
    # w1 w2 w3 studied, w0 not: ep01 and ep02 hold w0 (one word to learn each), ep03 none left (ready, the ▶'s mark).
    # One show: its next episode is ep01, so ep03 is not on the list, ready as it is; no show's next is ready, so ep01
    # comes with its one word to learn
    rows, plan, w = setup(language, learned={1, 2, 3})
    out = jr.build(language, rows, facts=_facts(), plan=plan, pitch=_NoPitch())
    assert _ready(out) == [False, False, True]
    assert _ready_list(out) == [[0, 1]], "the show's next first, never its later ready one"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_shows_next_episode_ready_brings_the_ready_ones_straight_after_it_in_order(language, tmp_path):
    # every word learned: the counts table tells it (an older plan's own tables can't: no page word left to key by)
    rows, plan, w = _setup(language, tmp_path, learned={0, 1, 2, 3})
    assert _ready_list(jr.build(language, rows, facts=_facts(), plan=plan, pitch=_NoPitch())) == [[0, 0], [1, 0], [2, 0]]
    out = jr.build(language, rows, facts=_facts(watched={0}), plan=plan, pitch=_NoPitch())
    assert _ready_list(out) == [[1, 0], [2, 0]]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_missing_file_is_passed_over_for_the_next_one_there(language, setup):
    # ep01's file gone: ep02 (none left) is the show's next, ep03 (one) ends the run
    rows, plan, w = setup(language, learned={0, 2})
    out = jr.build(language, rows, facts=_facts(missing={0}), plan=plan, pitch=_NoPitch())
    assert _ready_list(out) == [[1, 0]]


def test_a_shows_next_episode_with_no_count_keeps_the_whole_show_off_the_list():
    # ep 0 has no count (no plan line): the show can't say how near its next is, so none of it; never ep 1 or 2 instead
    assert jr._ready_list({1: 0, 2: 0}, _eps([0, 0, 0])) == []
    assert jr._ready_list({1: 0, 2: 0, 3: 0}, _eps([0, 0, 0, 1])) == [[3, 0]]


def test_shows_are_ranked_by_their_next_episode_and_each_shows_rows_stay_together():
    # show 0: eps 0 1 ready, 2 holds 3 (the run stops there); show 1: ep 3 holds 1 (not ready: off while another show's
    # next is ready, OPEN 72 (c)); show 2: ep 4 ready, 95 % known (first)
    eps = _eps([0, 0, 0, 1, 2], pcts={0: 90.0, 4: 95.0})
    assert jr._ready_list({0: 0, 1: 0, 2: 3, 3: 1, 4: 0}, eps) == [[4, 0], [0, 0], [1, 0]]
    # a show whose next holds words offers only that one, the ready ones after it never (its words met first in an
    # earlier episode are still to learn)
    assert jr._ready_list({0: 2, 1: 0, 2: 0}, _eps([0, 0, 0])) == [[0, 2]]


def test_a_show_whose_later_episodes_are_known_better_still_starts_at_its_first():
    # RR-1219 § 2's red case: eight ready episodes of one show, *% known* rising with the episode — the list used to
    # rank by it and gave 7, 6, 5, 4, 3; now the show's next and the ready ones after it, in its order
    eps = _eps([0] * 8, pcts={e: 80.0 + e for e in range(8)})
    assert jr._ready_list({e: 0 for e in range(8)}, eps) == [[0, 0], [1, 0], [2, 0]]


def test_interleaved_shows_keep_their_own_order_and_the_fallback_is_one_row_a_show():
    # a library whose two shows' episodes interleave (a book's parts between a show's): each keeps its own order
    eps = _eps([0, 1, 0, 1, 0, 1], pcts={1: 95.0})
    assert jr._ready_list({e: 0 for e in range(6)}, eps) == [[1, 0], [3, 0], [5, 0], [0, 0], [2, 0]]
    # none ready: one row a show, its next one, the fewest to learn first (never the show's later, nearer one)
    assert jr._ready_list({0: 4, 1: 6, 2: 1, 3: 2, 4: 0, 5: 0}, eps) == [[0, 4], [1, 6]]
    # one show's next ready: only the ready run, never the other show's near one beside it
    assert jr._ready_list({0: 3, 1: 0, 2: 0, 3: 5}, eps) == [[1, 0]]


def test_a_watched_or_set_aside_episode_is_passed_over_and_a_show_gives_at_most_its_run():
    eps = _eps([0] * 6 + [1], flags={0: 1})                            # ep 0 watched
    names = ["a", "b", None, "d", "e", "f", "g"]                        # ep 2 a set-aside namesake
    new = {1: 0, 3: 0, 4: 0, 5: 0, 6: 0}
    assert jr.READY_RUN_MOST == 3
    assert jr._ready_list(new, eps, names) == [[1, 0], [3, 0], [4, 0], [6, 0]]
