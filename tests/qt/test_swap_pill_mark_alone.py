"""RR-FIX (B; Sonic, 2026-12-10, on the pill's shot): a Swap's row while tsubasa checks its subtitles against the audio
is the swap mark alone — *⇄*, no mining spinner before it ("does it even need the spinner if it has the swap icon?"):
the title's row above keeps its own spinner, and the hover says the whole line. A plain mining job's *Checking* pill is
unchanged: its spinner and its word.

What a wrong answer costs: two marks side by side saying the same thing (⟳ ⇄), or a plain job's pill losing the only
mark that says it is mining.
"""
import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtCore import QRect
from PyQt6.QtGui import QImage, QPainter

from app.connect import feed
from app.qt import rows
from app.services import view_rows


def _painted_icons(status, monkeypatch):
    """The icons `paint_pill` draws for `status` (the pill at its own size)."""
    drawn = []
    real = rows.icon
    monkeypatch.setattr(rows, "icon", lambda p, kind, *a, **k: (drawn.append(kind), real(p, kind, *a, **k)))
    size = rows.pill_size(status)
    img = QImage(size.width() + 4, size.height() + 4, QImage.Format.Format_ARGB32)
    img.fill(0)
    p = QPainter(img)
    rows.paint_pill(p, status, QRect(2, 2, size.width(), size.height()))
    p.end()
    return drawn


def test_a_swaps_listening_pill_is_the_swap_mark_alone_no_spinner(qapp, monkeypatch):
    swap = view_rows.Status("mining", feed.SWAP_PILL, "Making its cards now: Swap · 「降り注ぐ」 · …", "accent", 7)
    assert _painted_icons(swap, monkeypatch) == []
    plain = view_rows.Status("mining", feed.LISTEN_PILL, "Making its cards now: …", "accent", 7)
    assert rows.pill_size(swap).width() < rows.pill_size(plain).width(), "no room kept for an icon"


def test_a_plain_checking_pill_keeps_its_spinner(qapp, monkeypatch):
    plain = view_rows.Status("mining", feed.LISTEN_PILL, "Making its cards now: …", "accent", 7)
    assert _painted_icons(plain, monkeypatch) == ["mining"]
