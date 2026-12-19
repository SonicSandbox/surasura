"""YARDSTICK: the loanword sheet's list (`app/jlpt.py` `read_loans`, SPEC § 2.3) on a real-sounding episode
(`tests/Test Resources/ja/loanwords/episode.srt`): the library's katakana loanwords JMdict lists with no kanji form —
the easy ones and the tricky ones (made in Japan: サラリーマン; another source language: アルバイト, パン) apart — most used
first, never one already known, ignored, or a name of the library.

What a wrong answer would cost a learner: a word he doesn't know marked known at one press (a false friend ticked, a
name), or a word he knows offered again.
"""
import json
import os
import shutil

import pytest

from app import analyzer, jlpt
from app import token_index as ti

EPISODE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Test Resources", "ja", "loanwords", "episode.srt")


@pytest.fixture(autouse=True)
def _sanitized(monkeypatch):
    monkeypatch.setattr(analyzer, "SANITIZE_JA", True)     # as every Generate and the indexer read words


def _library(tmp_path, known=(), ignore=()):
    data = tmp_path / "data" / "ja" / "HighPriority"
    data.mkdir(parents=True)
    episode = str(data / "episode.srt")
    shutil.copy(EPISODE, episode)
    store = ti.reconcile_language("ja", [episode], path=str(tmp_path / "store.db"))
    user_files = tmp_path / "User Files" / "ja"
    user_files.mkdir(parents=True)
    words = [{"dictForm": w, "secondary": "", "knownStatus": "KNOWN", "language": "ja"} for w in known]
    (user_files / "KnownWord.json").write_text(json.dumps({"words": words}, ensure_ascii=False), encoding="utf-8")
    (user_files / "IgnoreList.txt").write_text("".join(f"{w}\n" for w in ignore), encoding="utf-8")
    return ti.open_store("ja", store.path), str(user_files)


def test_the_library_s_loanwords_easy_and_tricky_most_used_first(tmp_path):
    store, user_files = _library(tmp_path)
    try:
        got = jlpt.read_loans("ja", store=store, user_files=user_files)
    finally:
        store.close()
    kinds = {loan.word: loan.kind for loan in got}
    assert kinds == {"カメラ": "easy", "ケーキ": "easy", "テーブル": "easy", "テレビ": "easy", "ノート": "easy",
                     "ジュース": "easy", "アルバイト": "tricky", "サラリーマン": "tricky", "パン": "tricky"}
    # (うん 'yeah' is in the episode too: a hiragana word is never offered as the loanword its reading spells, ウン)
    assert [loan.word for loan in got][:2] == ["カメラ", "ケーキ"]       # twice each: first; then by spelling
    assert [loan.uses for loan in got] == sorted((loan.uses for loan in got), reverse=True)


def test_a_word_known_or_ignored_already_is_never_offered(tmp_path):
    store, user_files = _library(tmp_path, known=["テレビ"], ignore=["パン"])
    try:
        words = {loan.word for loan in jlpt.read_loans("ja", store=store, user_files=user_files)}
    finally:
        store.close()
    assert "テレビ" not in words and "パン" not in words and "カメラ" in words


def test_a_name_of_the_library_is_never_offered():
    # (pure: a katakana name the library's name tables hold — ルーク in a show — is never a loanword to mark)
    counts = {("カメラ", "カメラ"): 3, ("ノート", "ノート"): 1}
    got = jlpt.loans(counts, lambda key: False, names=frozenset({"ノート"}))
    assert [loan.word for loan in got] == ["カメラ"]
    assert jlpt.loans({}, lambda key: False) == []


def test_chinese_and_no_store_offer_nothing(tmp_path, monkeypatch):
    assert jlpt.read_loans("zh") is None
    monkeypatch.setattr(ti, "store_path_for", lambda language: str(tmp_path / "none.db"))
    assert jlpt.read_loans("ja") is None
