"""A shelf write Anki didn't take raises, and records nothing (review B #8; the shelf's Anki writes in
`app/connect/shelf.py`: `_taken`, which the adapter's unsuspend / untag calls answer through).

What each test holds still:

  * `_taken` raises `AnkiError` when Junban's answer names a failure, and returns quietly when it names none. A wrong
    answer would let a write Anki refused be counted as done. No Anki, no sleeps, no network.
"""
import pytest

from app import anki_connect
from app.connect import shelf


def test_a_write_anki_did_not_take_raises_and_a_taken_one_passes():
    # Why: "failures" is Anki's refusal list; a non-empty list must never be counted as a write that went through.
    with pytest.raises(anki_connect.AnkiError):
        shelf._taken(([], [(5, "busy")]), "suspend")

    assert shelf._taken(([5], []), "suspend") is None
