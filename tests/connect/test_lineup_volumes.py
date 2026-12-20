"""AB-VOLUMES (PROVISIONAL): a book paired with its audiobook in volumes (上.m4b + 下.m4b, one EPUB of the whole novel)
is lined up ONCE, as one audiobook of 上's file then 下's — Anki Miner's `sync` handed both, in volume order, under the
reading's own key — and a word of the novel's second half is cut from 下's file. Before, Connect read only the first
audiobook paired with the book, so the cards of the novel's second half got no narrator audio.

Real data: the suite's real Japanese sentences in a real EPUB, two real M4B volumes (`世界の終りとハードボイルド・
ワンダーランド 上 / 下`), paired by a real look into a real store; Anki Miner is the suite's fake (3.11's `sync`),
run as a child process exactly as the real one is. ja + zh (a Chinese 上册 / 下册).
"""
import os

import pytest

from app import audiobooks
from app.connect import lineup, runner
from tests.connect.test_lineup import _job, _record_miner, _srt_of, _until
from tests.test_audiobook_items import _chars, _epub, _lines
from tests.test_audiobook_volumes import SEKAI, WEICHENG, _heard, _volume
from tests.test_sources_scan import _drive, _empty, _look


@pytest.fixture(autouse=True)
def no_child_left():
    """No line-up child of an earlier test, and none left running."""
    lineup._RUNNING.clear()
    yield
    for proc, _out in list(lineup._RUNNING.values()):
        if proc.poll() is None:
            proc.kill()
            proc.wait(10)
    lineup._RUNNING.clear()


def _paired(language, fake_miner, monkeypatch):
    title = SEKAI if language == "ja" else WEICHENG
    vols = ("上", "下") if language == "ja" else ("上册", "下册")
    store, _data_dir = _empty(language)
    src = _drive("driveA")
    folder = os.path.join(src, "Books", title)
    book = _epub(os.path.join(folder, f"{title}.epub"), "9784101001340", language, repeat=120)
    half = _chars(language, repeat=120) / 6 / 3600 / 2
    files = [_volume(folder, title, v, half) for v in vols]
    with store:
        _look(store, language, store.add_source(src), first=True)
        heard = _heard(store)
        recs = {i: store._audiobook_rows(i)[0][2]["audiobook"] for i in heard}
    assert len(heard) == 2 and all(r["book"] and r["book"]["how"] == audiobooks.SURE for r in recs.values())
    order = sorted(heard, key=lambda i: audiobooks.volume_rank(recs[i]["volume"]))
    key = audiobooks.reading_key(recs[i]["book"]["key"] for i in order)
    _record_miner()
    steps = runner.Steps({"connect_anki_miner_path": fake_miner.path})
    monkeypatch.setattr(steps, "_miner_profile", lambda lang, job: (fake_miner.path, "p-surasura"))
    monkeypatch.setattr(steps, "on_battery", lambda: False)
    lines = _lines(language)
    srts = {os.path.basename(f): {"status": "synced", "srt": _srt_of(lines[k * 6:(k + 1) * 6])}
            for k, f in enumerate(files)}
    return {"steps": steps, "book": os.path.abspath(book), "files": [os.path.abspath(f) for f in files],
            "upper": order[0], "key": key, "srts": srts, "lines": lines}


@pytest.mark.parametrize("language", ("ja", "zh"))
def test_the_volumes_are_lined_up_once_as_one_audiobook_and_a_second_half_word_is_cut_from_its_volume(
        language, fake_miner, monkeypatch):
    paired = _paired(language, fake_miner, monkeypatch)
    fake_miner.plan(speech={"installed": ["small"], "model": "small"}, sync={"files": paired["srts"], "report": {
        "grade": "A", "sentence_pct": 95, "audio_pct": 92, "unheard": []}, "hold": 0.5})
    steps = paired["steps"]
    with pytest.raises(runner.Wait) as w:
        steps.line_up(language, dict(_job(), language=language), paired["book"])
    assert w.value.reason == runner.LINING_UP_FILE.format(k=1, n=2)              # one line-up of both volumes
    assert lineup.running(paired["key"])                                          # under the reading's own key
    _until(lambda: not lineup.running(paired["key"]))
    got = steps.line_up(language, dict(_job(), language=language), paired["book"])
    assert [f["audio_file"] for f in got["lineup"]["files"]] == paired["files"]     # 上 then 下
    assert got["item_id"] == paired["upper"] and got["lineup"]["key"] == paired["key"]
    assert fake_miner.commands().count("sync") == 1
    word = {"word": "x", "reading": "x", "surface": paired["lines"][7][:2], "line_text": paired["lines"][7]}
    groups, rest = lineup.split([word], got["lineup"])
    assert not rest and list(groups)[0][0] == paired["files"][1]                   # the second half: 下's own file
    assert steps.lined_up(language, paired["book"])["lineup"]["files"] == got["lineup"]["files"]
