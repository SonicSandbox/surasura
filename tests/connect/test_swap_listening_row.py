"""RR-FIX (B; Sonic's yes, 2026-12-10, after a 3.0.26 Send report): while tsubasa listens to a raw episode's audio
(minutes: 8.5 in the report), the row said *Mining · 4%* and never moved — a Swap's one card looked stuck. The row now
names what it does and for how long: *Swap · 「降り注ぐ」 · Checking its subtitles match the audio · 3 min so far*
(a plain mining job: *Checking its subtitles match the audio · 3 min so far*; PROVISIONAL words; the pill *⇄* alone,
a plain job's *Checking*), counted from the start time Connect saves with the step, and the window's feed builds it again each minute from the record it already read (no read: the ledger doesn't move while
tsubasa listens).

What a wrong answer costs: a row frozen at its first minute (the stamp never moves during the listen), a feed that
rebuilds every tick for every row (S19), or a listen from an older Connect (no start time) shown as *0 min* for ever.
"""
import json
import time

from app.connect import feed, fit_check, status

WORD = "降り注ぐ"
TITLE = "Dr.Stone New World - 04.ja.srt"
NOW = 1_765_400_000.0


def _record(kind="swap", at=NOW - 190, step=fit_check.LISTENING, word=WORD):
    progress = {"percent": status.STEP_AT["fit-check"][0], "doing": status.LISTENING[1]}
    if at is not None:
        progress["listening_at"] = at
    job = {"job": 7, "item": 41, "title": TITLE, "kind": kind, "state": "fit-check", "reason": None, "since": None,
           "resume": None, "step": "Checking the timing", "words": 1, "made": 0, "not_made": {},
           "progress": progress if step else {"percent": 4, "doing": "Checking the timing"}, "stopping": False}
    if word is not None:
        job["word"] = word
    return {"running": True, "languages": {"ja": dict(status._empty("ja"), jobs=[job])}}


def test_a_swaps_row_names_the_swap_its_word_and_the_minutes_it_has_listened():
    # why: the report's row — *Mining · 4%* for 8.5 minutes on a Swap's one card
    item = feed.build(_record(), "ja", now=NOW).items[41]
    assert item.listening == "Swap · 「降り注ぐ」 · Checking its subtitles match the audio · 3 min so far"
    # the pill (Sonic, 12-10: just the swap icon; the minutes only on hover and in the bottom line): ⇄ the app's swap
    # mark — an open row's pill ends at the ▶ before it (the whole line would run over it)
    assert item.listening_pill == "⇄"


def test_a_plain_episodes_row_says_it_listens_and_for_how_long():
    item = feed.build(_record(kind="mine", word=None), "ja", now=NOW).items[41]
    assert (item.listening, item.listening_pill) == ("Checking its subtitles match the audio · 3 min so far", "Checking")


def test_the_first_minute_says_under_a_minute_never_zero():
    item = feed.build(_record(at=NOW - 20), "ja", now=NOW).items[41]
    assert item.listening.endswith("Checking its subtitles match the audio · < 1 min so far") and item.listening_pill == "⇄"


def test_a_listen_with_no_start_time_names_it_without_minutes():
    # why: a job saved by an older Connect (no start time) — never *0 min* for ever
    item = feed.build(_record(at=None), "ja", now=NOW).items[41]
    assert (item.listening, item.listening_pill) == ("Swap · 「降り注ぐ」 · Checking its subtitles match the audio", "⇄")


def test_a_swap_whose_word_cant_be_read_still_says_swap():
    item = feed.build(_record(word=""), "ja", now=NOW).items[41]
    assert (item.listening, item.listening_pill) == ("Swap · Checking its subtitles match the audio · 3 min so far", "⇄")


def test_a_start_time_from_the_future_or_unreadable_is_no_minutes():
    # why: the clock moved back (another PC's sync, a DST hand fix) or a record from elsewhere — no negative minutes
    for at in (NOW + 600, "soon", True):
        assert feed.build(_record(at=at), "ja", now=NOW).items[41].listening == (
            "Swap · 「降り注ぐ」 · Checking its subtitles match the audio")


def test_the_pill_never_counts_minutes():
    # why (Sonic, 12-10): the minutes live in the hover and the bottom line only
    for kind in ("swap", "mine"):
        assert "min" not in feed.build(_record(kind=kind), "ja", now=NOW).items[41].listening_pill


def test_the_pill_has_no_ear():
    # why (Sonic, 12-10): an ear didn't say what it meant — the swap mark alone, the words and minutes on hover
    for kind in ("swap", "mine"):
        assert "👂" not in feed.build(_record(kind=kind), "ja", now=NOW).items[41].listening_pill


def test_the_pill_never_uses_the_audiobooks_headphones():
    # why: 🎧 already means an audiobook before a title (rows.HEADPHONES); listening is the episode's own audio
    for kind in ("swap", "mine"):
        assert "🎧" not in feed.build(_record(kind=kind), "ja", now=NOW).items[41].listening_pill


def test_a_row_not_listening_keeps_its_percent():
    item = feed.build(_record(step=None), "ja", now=NOW).items[41]
    assert item.listening is None and item.listening_pill is None and item.progress == 4


def test_the_status_keeps_the_listens_start_and_the_swaps_word(tmp_path):
    from app.connect.ledger import Ledger
    with Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        with ledger.transaction():
            swap_id = ledger.queue_swap("ja", 41, WORD, "ふりそそぐ", "2026-12-10T07:00:00Z", store_id="s-41")
            mine_id = ledger.queue("ja", 42, "user", None, store_id="s-42")
        ledger.set_state(swap_id, "fit-check", progress={"step": fit_check.LISTENING, "at": NOW - 190})
        ledger.set_state(mine_id, "fit-check", progress={"step": fit_check.LISTENING})
        rows = {r["job"]: r for r in status._language(ledger.conn, "ja", True, False)["jobs"]}
    assert rows[swap_id]["word"] == WORD and rows[swap_id]["progress"]["listening_at"] == NOW - 190
    assert "word" not in rows[mine_id] and "listening_at" not in rows[mine_id]["progress"]


def test_connect_saves_when_the_listen_began(tmp_path, monkeypatch):
    from app.connect import runner
    from app.connect.ledger import Ledger
    from tests.connect.fake_steps import FakeSteps
    monkeypatch.setattr(status, "running", lambda: True)
    seen = []

    class Listens(FakeSteps):
        def fit(self, lang, job, pairing, video, subtitle):
            self.on_listening()
            seen.append(json.loads(ledger.job_by_id(job["id"])["progress"]))
            return fit_check.TIMED, "tsubasa", None, -0.88

    with Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        with ledger.transaction():
            ledger.queue("ja", 1, "user", None, store_id="store-1")
        before = time.time()
        runner.run({}, ["ja"], steps=Listens(str(tmp_path), {"line": {"ja": [1]}}), ledger=ledger,
                   sleep=lambda s: None, looks=1)
    assert seen[0]["step"] == fit_check.LISTENING and before - 1 <= seen[0]["at"] <= time.time() + 1


def test_the_rows_pill_and_the_status_bar_show_it_without_a_percent():
    from app.services import status as service
    from app.services import view_rows
    item = feed.build(_record(), "ja", now=NOW).items[41]
    st = view_rows._connected(view_rows.Status("mining", "", "", "accent"), item, "episode")
    assert st.label == "⇄" and st.stop == 7
    assert st.tip == "Making its cards now: Swap · 「降り注ぐ」 · Checking its subtitles match the audio · 3 min so far"

    from app.services import jobs

    class Job:
        state = jobs.RUNNING

        def __init__(self, *a):
            self.steps = [a]

        def progress(self, *a):
            self.steps.append(a)

        def hold(self, *a):
            self.steps.append(a)

        def finish(self):
            pass

    class Registry:
        def record(self, *a, **kw):
            self.job = Job(*a)
            return self.job

    reg = Registry()
    got = feed.build(_record(), "ja", now=NOW)
    service.mirror_connect(reg, got)
    said = [s for step in reg.job.steps for s in step if isinstance(s, str)]
    assert any(s.endswith("Swap · 「降り注ぐ」 · Checking its subtitles match the audio · 3 min so far") for s in said), said
    assert not any("%" in s for s in said), said


def test_the_feed_counts_the_minutes_on_without_reading_the_status_again():
    # why: tsubasa listening moves nothing in the ledger — the stamp stays, so the feed must rebuild from what it read
    clock = [NOW]
    reads = []

    def read(languages=None):
        reads.append(1)
        return dict(_record(), stamp="s1")
    provider = feed.Provider("ja", lambda: {"connect_enabled": True}, stamp=lambda languages=None: "s1", read=read,
                             clock=lambda: clock[0])
    first = provider.feed()
    assert first.items[41].listening.endswith("· 3 min so far")
    clock[0] = NOW + 30
    assert provider.feed() is first                     # the same minute: the same Feed object (S19)
    clock[0] = NOW + 61
    assert provider.feed().items[41].listening.endswith("· 4 min so far")
    assert len(reads) == 1


def test_a_feed_with_no_listen_is_never_rebuilt_on_an_unchanged_stamp():
    clock = [NOW]
    provider = feed.Provider("ja", lambda: {"connect_enabled": True}, stamp=lambda languages=None: "s1",
                             read=lambda languages=None: dict(_record(step=None), stamp="s1"), clock=lambda: clock[0])
    first = provider.feed()
    clock[0] = NOW + 3600
    assert provider.feed() is first

