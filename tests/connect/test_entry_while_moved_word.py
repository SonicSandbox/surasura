"""An episode never mined, with one word's job on it (a best sentence Surasura moved there), still gets its whole mining.

A moved word's job is no mining of its episode, but it is the one open job an episode may have. The episode's entry into
the top 20 came while it stood there, was refused and was read: never mined by itself, one card in place of them all.
The same for *Mine now* (the press went to the word's job alone), a show's earlier parts and a gap's *Make their cards*.
The mining refused is owed now (`Ledger.owed`) and queued at the look after that job ends, while its reason stands.

The suite's real subtitles in a store built from folders, the real inbox and ledger; a stand-in Anki Miner and Anki.
"""
import pytest

from app.connect import actions, inbox, level, library, runner
from app.connect.ledger import ASKED, LEVEL, MINE, SHOW, Ledger
from tests import connect_helpers as c
from tests.cli_helpers import same_token_store_as_the_children  # noqa: F401  (autouse)
from tests.connect.fake_steps import FakeSteps

WORD = {"ja": ("眼鏡", "メガネ"), "zh": ("眼镜", "yǎn jìng")}
REST = {"ja": ("駐車場", "チュウシャジョウ"), "zh": ("停车场", "tíng chē chǎng")}


@pytest.fixture(params=["ja", "zh"])
def lang(request):
    return request.param


@pytest.fixture
def entry(lang):
    """(the episode just below a top of two, the one above it): everything before is read, nothing mined."""
    c.library(lang)
    with c.store(lang) as s:
        library.ensure_reader(s)
        s.bookkeeping({"mine_line": 2}, copy_carries=True)
        ahead = [i for i in library.ahead(s)]
    _look(lang)
    with Ledger() as ledger, ledger.transaction():
        for job in ledger.jobs(lang):
            ledger.conn.execute("DELETE FROM jobs WHERE id = ?", (job["id"],))
    return ahead[2], ahead[1]


def _look(lang):
    with c.store(lang) as s, Ledger() as ledger:
        return inbox.consume(s, lang, ledger)


def _move_word(lang, item_id, state="queued"):
    with Ledger() as ledger, ledger.transaction():
        job_id = ledger.queue_level(lang, item_id, [WORD[lang]], source=level.BEST, store_id=_store_id(lang))
        if state != "queued":
            ledger.set_state(job_id, state, reason="Anki is closed." if state == "waiting" else None)
    return job_id


def _store_id(lang):
    with c.store(lang) as s:
        return library.store_id(s)


def _enter(lang, *item_ids):
    """Moved to the top of Current, as a learner does: the log's own entry (and the exit of those pushed below)."""
    with c.store(lang) as s:
        for item_id in item_ids:
            s.move([item_id], "now")
            assert item_id in library.mine_line(s)


def _end(job_id):
    with Ledger() as ledger:
        ledger.set_state(job_id, "done")


def _jobs(lang, item_id):
    with Ledger() as ledger:
        return [(j["kind"], j["state"]) for j in map(ledger.job_by_id, [j["id"] for j in ledger.jobs(lang)])
                if j["item_id"] == item_id]


@pytest.mark.parametrize("state", ["queued", "waiting", "mining", "done"])
def test_its_entry_into_the_top_gets_its_whole_mining_whatever_the_moved_words_job_is_doing(lang, entry, state):
    item, _above = entry
    job = _move_word(lang, item, state)
    _enter(lang, item)
    _look(lang)
    if state != "done":
        assert _jobs(lang, item) == [(LEVEL, state)], "never two open jobs of one episode"
        _look(lang)
        _end(job)
        _look(lang)
    assert sorted(_jobs(lang, item)) == [(LEVEL, "done"), (MINE, "queued")]
    _look(lang)
    assert len(_jobs(lang, item)) == 2
    with Ledger() as ledger:
        assert ledger.owed(lang) == {}


def test_a_word_moved_after_its_entry_finds_its_own_mining_there(lang, entry):
    item, _above = entry
    _enter(lang, item)
    _look(lang)
    with Ledger() as ledger, ledger.transaction():
        assert ledger.queue_level(lang, item, [WORD[lang]], source=level.BEST) is None
    assert _jobs(lang, item) == [(MINE, "queued")]


def test_an_episode_that_left_the_top_meanwhile_is_not_mined(lang, entry):
    item, _above = entry
    job = _move_word(lang, item)
    _enter(lang, item)
    _look(lang)
    with c.store(lang) as s:
        others = [i for i in library.ahead(s) if i != item][:2]
    _enter(lang, *others)
    _look(lang)
    _end(job)
    _look(lang)
    assert _jobs(lang, item) == [(LEVEL, "done")]


@pytest.mark.parametrize("undone", [False, True], ids=["it stands", "undone"])
def test_mine_now_sends_the_word_first_and_then_the_whole_episode(lang, entry, undone):
    item, _above = entry
    job = _move_word(lang, item, "waiting")
    with c.store(lang) as s:
        s.ask_mining([item])
    _look(lang)
    with Ledger() as ledger:
        assert ledger.job_by_id(job)["asked_at"], "the press is heard at once"
    if undone:
        with c.store(lang) as s:
            s.ask_mining([item], asked=False)
    _end(job)
    _look(lang)
    assert sorted(_jobs(lang, item)) == ([(LEVEL, "done")] if undone else [(ASKED, "queued"), (LEVEL, "done")])


@pytest.mark.parametrize("meanwhile", ["it stands", "undone", "mined"])
def test_mine_now_stays_owed_while_the_asks_cant_be_read(lang, entry, monkeypatch, meanwhile):
    # why: the asks unreadable (the store locked) is unknown, never "no asks" (AD-6): read so, the press would be lost,
    # or the whole look would fall. What the line owes another episode is queued all the same
    item, _above = entry
    with c.store(lang) as s:
        other = library.ahead(s)[3]                         # (below the top, as `item` is)
    jobs = [_move_word(lang, item), _move_word(lang, other)]
    with c.store(lang) as s:
        s.ask_mining([item])
    _enter(lang, other)
    _look(lang)
    with Ledger() as ledger:
        owed = ledger.owed(lang)
    assert {i: v[0] for i, v in owed.items()} == {item: ASKED, other: MINE}
    for job in jobs:
        _end(job)
    with monkeypatch.context() as m:
        m.setattr(library, "asks", lambda store: None)
        got = _look(lang)
    assert got["queued"] == [other] and got["asked"] == []
    assert _jobs(lang, item) == [(LEVEL, "done")]
    with Ledger() as ledger:
        assert ledger.owed(lang) == {item: owed[item]}
    with c.store(lang) as s:
        if meanwhile == "undone":
            s.ask_mining([item], asked=False)
        elif meanwhile == "mined":
            s.receipt(item, owed[item][3])          # (a receipt at the press answers it)
    got = _look(lang)
    assert got["asked"] == ([item] if meanwhile == "it stands" else [])
    assert sorted(_jobs(lang, item)) == ([(ASKED, "queued")] if meanwhile == "it stands" else []) + [(LEVEL, "done")]
    with Ledger() as ledger:
        assert ledger.owed(lang) == {}


def test_a_gaps_card_names_it_and_make_their_cards_mines_it(lang, entry):
    item, _above = entry
    job = _move_word(lang, item)
    with c.store(lang) as s, Ledger() as ledger:
        assert item in inbox._missed(s, ledger, lang, [item])
        with ledger.transaction():
            assert ledger.queue(lang, item, "user", None, store_id=library.store_id(s)) is None
        s.bookkeeping({"mine_line": 3}, copy_carries=True)      # (in the top with no entry to read: a gap's)
    _end(job)
    _look(lang)
    assert sorted(_jobs(lang, item)) == [(LEVEL, "done"), (MINE, "queued")]


def test_a_press_outlasts_an_entry_into_the_top_taken_back(lang, entry):
    # why: one mining is owed an episode; the line's own, noted over the press, would go when the episode leaves the top
    item, _above = entry
    job = _move_word(lang, item)
    with c.store(lang) as s:
        s.ask_mining([item])
        others = [i for i in library.ahead(s) if i != item][:2]
    _look(lang)
    _enter(lang, item)
    _look(lang)
    _enter(lang, *others)
    _look(lang)
    _end(job)
    _look(lang)
    assert sorted(_jobs(lang, item)) == [(ASKED, "queued"), (LEVEL, "done")]


@pytest.mark.parametrize("tier", ["now", "goal"])
def test_a_shows_earlier_part_comes_after_its_moved_word_while_in_current(lang, entry, tier):
    item, _above = entry
    job = _move_word(lang, item)
    with c.store(lang) as s, Ledger() as ledger:
        with ledger.transaction():
            assert ledger.queue(lang, item, "user", None, store_id=library.store_id(s), kind=SHOW) is None
        if tier != "now":
            s.move([item], tier)
    _end(job)
    _look(lang)
    part = [(SHOW, "queued")] if tier == "now" else []          # in Current: kept below the top as any part
    assert sorted(_jobs(lang, item)) == [(LEVEL, "done")] + part


def test_one_queued_by_another_way_meanwhile_is_owed_no_more(lang, entry):
    # why: still owed, it would come back by itself after you took that mining out of the line
    item, _above = entry
    job = _move_word(lang, item)
    _enter(lang, item)
    _look(lang)
    _end(job)
    with Ledger() as ledger, ledger.transaction():
        own = ledger.queue(lang, item, "user", None, store_id=_store_id(lang))
    _look(lang)
    with Ledger() as ledger:
        assert ledger.owed(lang) == {}
        ledger.set_state(own, "dropped")
    _look(lang)
    assert sorted(_jobs(lang, item)) == [(LEVEL, "done"), (MINE, "dropped")]


def test_the_owed_mining_of_an_unmarked_episode_waits_for_its_mark_once_the_switch_is_on(lang, entry, tmp_path):
    # *Mine only episodes I've pre-studied* turned on as the moved word is mined: that word's job ends whole, what is owed
    # is queued all the same and waits by name for the mark; marked, it is mined, each word one card
    low, _above = entry
    _move_word(lang, low)
    _enter(lang, low)
    plan = {"line": {lang: [low]}, "prestudied": [], "words": {str(low): [WORD[lang], REST[lang]]}}

    class Steps(FakeSteps):
        def consume(self, language, ledger):
            return runner.Steps.consume(self, language, ledger)

        def store_id(self, _lang):
            return _store_id(lang)

        def mine(self, *args):
            self.plan["prestudied_only"] = True
            return super().mine(*args)

    def run():
        steps = Steps(str(tmp_path), plan)
        steps.loaded = {}
        with Ledger() as ledger:
            runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda s: None, looks=3)
            return steps.anki.words(), [(j["kind"], j["state"], j.get("reason")) for j in ledger.jobs(lang)
                                        if j["item_id"] == low]
    words, jobs = run()
    assert words == [WORD[lang][0]] and (MINE, "waiting", runner.NOT_PRESTUDIED) in jobs
    plan.update(prestudied_only=True, prestudied=[low])
    words, jobs = run()
    assert sorted(words) == sorted([WORD[lang][0], REST[lang][0]]) and {state for _k, state, _w in jobs} == {"done"}


def test_in_one_run_the_word_then_the_episode_each_word_one_card(lang, entry, tmp_path):
    item, _above = entry
    _move_word(lang, item)
    _enter(lang, item)

    class Steps(FakeSteps):
        def consume(self, language, ledger):
            with c.store(language) as s:
                inbox.consume(s, language, ledger)

        def store_id(self, language):
            return _store_id(language)
    steps = Steps(str(tmp_path), {"line": {lang: [item]}, "words": {str(item): [WORD[lang], REST[lang]]}})
    with Ledger() as ledger:
        runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)
    assert sorted(w for e in steps.log if e[0] == "mine" and e[1] == item for w in e[3]) == sorted(
        [WORD[lang][0], REST[lang][0]])
    assert sorted(_jobs(lang, item)) == [(LEVEL, "done"), (MINE, "done")]
