# SPDX-License-Identifier: GPL-3.0-or-later
"""Preview against the library for a bilibili.com link (BILIBILI s3, 3.0.27; Sonic's B1: bilibili.com as YouTube works):
`preview.run_preview` reads it signed in, with the learner's own sign-in and bilibili's own tick, as Download does.

What a wrong answer costs a learner: a bilibili.com page asked as them without their tick (their account's risk they
never took), or with no sign-in at all (bilibili.com gives no subtitles then: a wasted wait and a wrong "no transcript");
the old "open it on bilibili.tv" refusal on a link Surasura can now read; bilibili's Share text not read as its link; a
video already in the library fetched again (the BV id and its part, `_p<N>`, as the downloader names its file); a
multi-part video's "just this video" fetching a YouTube address; a hold or a sign-in trouble said as "no transcript".
yt-dlp is always faked (no network); the transcripts are real subtitle lines (tests/Test Resources), Japanese and
Chinese.
"""
import os
from unittest.mock import patch

import pytest

from app import youtube_hold
from modules.youtube_downloader import downloader as core
from modules.youtube_downloader import preview as pv
from modules.youtube_downloader import qt_strings as S
from modules.youtube_downloader.tests.test_run_preview import _cache
from tests.test_library_store_support import LANGUAGES, roots

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
RES = os.path.join(_ROOT, "tests", "Test Resources")
SUBTITLES = {"ja": os.path.join(RES, "ja", "placed_episode.srt"), "zh": os.path.join(RES, "zh", "night_market.srt")}

BV = "BV1Xx411c7mD"
VIDEO = f"https://www.bilibili.com/video/{BV}"
SHARE = f"【台北夜市小吃一日游】 {VIDEO}/?share_source=copy_web"
SIGNED = {"cookies": "firefox", "acknowledged": True}


def _lines(language):
    """A few real subtitle lines of the language (the .srt's text, never its numbers or times)."""
    with open(SUBTITLES[language], encoding="utf-8-sig") as f:
        rows = [r.strip() for r in f.read().splitlines()]
    return [r for r in rows if r and not r.isdigit() and "-->" not in r][:6]


class Pipe:
    """yt-dlp's lookup and download faked; each call recorded with what it was handed (the sign-in especially)."""

    def __init__(self, language, info=None, transcripts=1, said=()):
        self.language = language
        self.info = info if info is not None else {"_type": "video", "id": BV}
        self.transcripts, self.said = transcripts, said
        self.steps = []

    def probe(self, url, _log, **kw):
        self.steps.append(("probe", url, kw))
        return self.info

    def ensure(self, _log):
        return True

    def extract(self, urls, ws, lang, channel_first, log, should_stop=None, **kw):
        self.steps.append(("extract", tuple(urls), kw))
        for line in self.said:
            log(line)
        for i in range(self.transcripts):
            folder = os.path.join(os.path.dirname(ws), "Bilibili", "王老师")
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, f"王老师 - 第{i + 1}课 [bilibili-{BV}_p{i + 1}].txt"), "w",
                      encoding="utf-8") as f:
                f.write("\n".join(_lines(self.language)) + "\n")

    def run(self, url, bilibili=SIGNED, ask=None):
        with patch.object(pv, "analyze_transcript", side_effect=lambda t, lang: self.steps.append(("score",)) or
                          ([], None)), \
             patch.object(pv, "generate_preview_html", side_effect=self._html):
            return pv.run_preview(url, self.language, False, ask or (lambda n: pytest.fail("asked")),
                                  lambda _line: None, probe=self.probe, extract=self.extract, ensure=self.ensure,
                                  bilibili=bilibili)

    def _html(self, files, lang, out):
        self.steps.append(("html",))
        with open(out, "w", encoding="utf-8") as f:
            f.write("<html></html>")


# --- the id a transcript is filed under ---------------------------------------------------------------------------- #
@pytest.mark.parametrize("url, vid", [
    (VIDEO, f"bilibili-{BV}"),
    (f"{VIDEO}/?spm_id_from=333.1007.tianma.1-1-1.click", f"bilibili-{BV}"),
    (f"{VIDEO}?p=2", f"bilibili-{BV}_p2"),
    (f"https://m.bilibili.com/video/{BV}?share_source=copy&p=3", f"bilibili-{BV}_p3"),
    (f"{VIDEO}?vd_source=ab&p=12", f"bilibili-{BV}_p12"),
    (f"{VIDEO}?spm_id_from=1&up=3", f"bilibili-{BV}"),   # (s3 review) `up=` is not the part
    (f"{VIDEO}#p=2", f"bilibili-{BV}"),                   # (s3 review) the fragment never reaches yt-dlp
    (f"{VIDEO}?spm_id_from=1#top&p=2", f"bilibili-{BV}"),  # (s4 mutant M22) nor a part named after a `#`
    (f"https://www.bilibili.com/video/bv{BV[2:]}", f"bilibili-{BV}"),     # (s3 review) "BV" as yt-dlp writes it
    ("https://b23.tv/AbCd123", None),                    # a short link names no id until it is read
    ("https://www.bilibili.tv/en/video/2041863208", "bilibili-2041863208"),     # bilibili.tv's, as before
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
])
def test_a_bilibili_com_link_is_filed_under_its_bv_id_and_part_as_the_downloader_names_it(url, vid):
    assert pv.extract_video_id(url) == vid


# --- the gate: bilibili's own tick and a sign-in, before anything is asked ----------------------------------------- #
@pytest.mark.parametrize("language", LANGUAGES)
def test_without_bilibilis_tick_nothing_is_asked_and_the_window_says_where_to_tick(language):
    _cache(language, language)
    pipe = Pipe(language)
    out = pipe.run(VIDEO, bilibili={"cookies": "firefox", "acknowledged": False})
    assert out.error == S.PREVIEW_BILIBILI_NO_TICK and out.html is None and pipe.steps == []
    assert out.workspace is None


@pytest.mark.parametrize("language", LANGUAGES)
def test_without_a_sign_in_nothing_is_asked_and_the_window_says_where_to_choose_one(language):
    _cache(language, language)
    pipe = Pipe(language)
    out = pipe.run(VIDEO, bilibili={"cookies": "  ", "acknowledged": True})
    assert out.error == S.PREVIEW_BILIBILI_NO_LOGIN and pipe.steps == []


def test_a_caller_that_hands_no_access_is_turned_away_like_an_unticked_one():
    _cache("zh", "zh")
    pipe = Pipe("zh")
    assert pipe.run(VIDEO, bilibili=None).error == S.PREVIEW_BILIBILI_NO_TICK and pipe.steps == []


def test_the_tick_is_asked_before_the_list_so_a_missing_generate_never_hides_it():
    # (no list yet) the sign-in's words first: a Generate wouldn't make the link readable.
    pipe = Pipe("zh")
    out = pipe.run(VIDEO, bilibili={})
    assert out.error == S.PREVIEW_BILIBILI_NO_TICK and not out.generate


def test_the_old_go_to_bilibili_tv_refusal_is_retired():
    assert not hasattr(S, "BILIBILI_COM_REFUSED") and not hasattr(pv, "BILIBILI_COM_REFUSED")


# --- signed in: looked up, fetched and scored as YouTube's ---------------------------------------------------------- #
@pytest.mark.parametrize("language", LANGUAGES)
def test_a_signed_in_link_is_looked_up_and_fetched_with_the_sign_in_and_opens(language):
    _cache(language, language)
    pipe = Pipe(language)
    out = pipe.run(VIDEO, bilibili={"cookies": " firefox ", "acknowledged": True})
    assert out.error is None and out.html and os.path.exists(out.html)
    assert pipe.steps[0] == ("probe", VIDEO, {"login": "firefox"})
    assert pipe.steps[1] == ("extract", (VIDEO,), {"bilibili": {"cookies": " firefox ", "acknowledged": True}})
    assert [s[0] for s in pipe.steps] == ["probe", "extract", "score", "html"]


def test_bilibilis_share_text_is_read_as_its_link():
    _cache("zh", "zh")
    pipe = Pipe("zh")
    out = pipe.run(SHARE)
    link = f"{VIDEO}/?share_source=copy_web"
    assert out.html and pipe.steps[0][:2] == ("probe", link) and pipe.steps[1][1] == (link,)


def test_a_youtube_preview_is_handed_no_sign_in_even_when_one_is_set():
    _cache("ja", "ja")
    pipe = Pipe("ja", info={"_type": "video", "id": "dQw4w9WgXcQ"})
    out = pipe.run("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert out.html and pipe.steps[0][2] == {} and pipe.steps[1][2] == {}


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_bilibili_com_video_already_in_the_library_is_never_fetched(language):
    _cache(language, language)
    data_dir, _u = roots(language)
    folder = os.path.join(data_dir, "Bilibili", "王老师")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, f"王老师 - 汉语课 第一课 [bilibili-{BV}_p2].txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(_lines(language)))
    pipe = Pipe(language)
    with patch.object(pv, "get_data_path", return_value=data_dir):
        out = pipe.run(f"{VIDEO}?p=2")
        again = Pipe(language).run(f"{VIDEO}?p=1")
    assert out.error == pv.ALREADY_IN_LIBRARY and [s[0] for s in pipe.steps] == ["probe"]
    assert again.error is None and again.html                    # another part of it is new


def test_a_multi_part_videos_just_this_video_fetches_its_first_part_not_a_youtube_address():
    _cache("zh", "zh")
    pipe = Pipe("zh", info={"_type": "playlist", "id": BV, "entries": [{"id": f"{BV}_p1"}, {"id": f"{BV}_p2"}]})
    asked = []
    out = pipe.run(VIDEO, ask=lambda n: asked.append(n) or False)
    assert asked == [2] and out.html
    assert pipe.steps[1][:2] == ("extract", (f"{VIDEO}?p=1",))


def test_a_multi_part_videos_first_part_already_in_the_library_is_never_fetched():
    _cache("zh", "zh")
    data_dir, _u = roots("zh")
    folder = os.path.join(data_dir, "Bilibili", "王老师")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, f"王老师 - 第1课 [bilibili-{BV}_p1].txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(_lines("zh")))
    pipe = Pipe("zh", info={"_type": "playlist", "id": BV, "entries": [{"id": f"{BV}_p1"}, {"id": f"{BV}_p2"}]})
    with patch.object(pv, "get_data_path", return_value=data_dir):
        out = pipe.run(f"{VIDEO}?spm_id_from=333.788", ask=lambda n: False)
    assert out.error == pv.ALREADY_IN_LIBRARY and [s[0] for s in pipe.steps] == ["probe"]


def test_just_this_video_never_lands_the_part_in_the_fragment():
    # (s3 review) `…#top` + `?p=1` put the part where yt-dlp never reads it
    _cache("zh", "zh")
    pipe = Pipe("zh", info={"_type": "playlist", "id": BV, "entries": [{"id": f"{BV}_p1"}, {"id": f"{BV}_p2"}]})
    out = pipe.run(f"{VIDEO}?spm_id_from=333.788#top", ask=lambda n: False)
    assert out.html and pipe.steps[1][:2] == ("extract", (f"{VIDEO}?spm_id_from=333.788&p=1",))


def test_a_link_naming_its_part_is_that_part_even_if_read_as_a_list():
    # (s3 review) `?p=2` + `&p=1` named two parts and looked for `_p2_p1` in the library
    _cache("zh", "zh")
    pipe = Pipe("zh", info={"_type": "playlist", "id": BV, "entries": [{"id": f"{BV}_p1"}, {"id": f"{BV}_p2"}]})
    out = pipe.run(f"{VIDEO}?p=2", ask=lambda n: False)
    assert out.html and pipe.steps[1][:2] == ("extract", (f"{VIDEO}?p=2",))


def test_a_bilibili_tv_list_read_as_just_this_video_never_becomes_a_youtube_address():
    # (s3 review) the YouTube watch address was built for any site's video id
    _cache("zh", "zh")
    tv = "https://www.bilibili.tv/en/video/2041863208"
    pipe = Pipe("zh", info={"_type": "playlist", "entries": [{}, {}]})
    out = pipe.run(tv, ask=lambda n: False)
    assert out.html and pipe.steps[1][:2] == ("extract", (tv,))


def test_a_multi_part_videos_whole_list_fetches_the_link():
    _cache("ja", "ja")
    pipe = Pipe("ja", info={"_type": "playlist", "id": BV, "entries": [{"id": f"{BV}_p1"}, {"id": f"{BV}_p2"}]},
                transcripts=2)
    out = pipe.run(VIDEO, ask=lambda n: True)
    assert out.html and pipe.steps[1][:2] == ("extract", (VIDEO,))


# --- nothing came: why, in the learner's words --------------------------------------------------------------------- #
@pytest.mark.parametrize("language", LANGUAGES)
def test_bilibili_coms_hold_is_said_with_its_end_never_as_no_transcript(language, monkeypatch):
    _cache(language, language)
    until = 1_765_300_000
    monkeypatch.setattr(youtube_hold, "held", lambda now=None, site=youtube_hold.YOUTUBE:
                        until if site == youtube_hold.BILIBILI else None)
    out = Pipe(language, transcripts=0).run(VIDEO)
    assert out.error == youtube_hold.words(until, site=youtube_hold.BILIBILI)


def test_a_youtube_hold_is_never_said_for_a_bilibili_com_preview(monkeypatch):
    _cache("zh", "zh")
    monkeypatch.setattr(youtube_hold, "held", lambda now=None, site=youtube_hold.YOUTUBE:
                        1_765_300_000 if site == youtube_hold.YOUTUBE else None)
    out = Pipe("zh", transcripts=0).run(VIDEO)
    assert out.error == pv.NO_TRANSCRIPT


@pytest.mark.parametrize("said", [core.BILIBILI_NOT_SIGNED_IN, core._LOGIN_TROUBLES[0][1]])
def test_a_sign_in_trouble_is_said_in_its_own_words(said):
    _cache("zh", "zh")
    out = Pipe("zh", transcripts=0, said=("Looking up 1 item(s) — language: Chinese …", f"  ! {said}")).run(VIDEO)
    assert out.error == said


def test_no_subtitles_in_the_language_is_said_as_no_transcript():
    _cache("ja", "ja")
    out = Pipe("ja", transcripts=0, said=("  – no Japanese captions: 汉语课 第一课",)).run(VIDEO)
    assert out.error == pv.NO_TRANSCRIPT


def test_the_link_box_names_bilibili_not_only_bilibili_tv():
    assert "bilibili" in S.PREVIEW_LINK_HINT and "bilibili.tv" not in S.PREVIEW_LINK_HINT


# --- the 3.0 window's runs hand the sign-in to the fetch ------------------------------------------------------------ #
def test_the_windows_fetch_job_hands_the_sign_in_to_the_download(monkeypatch, tmp_path):
    seen = []

    def fetch_here(target, url, lang, ws, should_stop=None, extract=None, ensure=None, bilibili=None):
        seen.append((target, bilibili))
        return [], None

    class Job:
        def progress(self, _line):
            pass

        def finish(self, **_kw):
            pass

    class Registry:
        def submit(self, kind, label, start, cancel=None, on_quit=None):
            job = Job()
            start(job)
            return job
    monkeypatch.setattr(pv, "fetch_here", fetch_here)
    runs = pv.Runs(Registry(), "zh", VIDEO, "Preview", bilibili=SIGNED)
    assert runs.fetch(VIDEO, str(tmp_path)) == ([], None)
    assert seen == [(VIDEO, SIGNED)]
