"""The tooltip bubble outlives the control it serves (CONNECTIONS-FIXES 1): a control deleted while its bubble waits
or shows — Settings' *Forget Ukai*, a card's button, any control whose parent goes — never raises, and its bubble never
stays on screen over nothing.

What a wrong answer would cost a learner: an unhandled error in the log on a press (the Ukai try's *Forget Ukai*, twice),
or a bubble left floating where a control used to be until the next press.
"""
from PyQt6 import sip
from PyQt6.QtCore import QCoreApplication, QEvent, QPoint, QRect
from PyQt6.QtGui import QHelpEvent
from PyQt6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget

import pytest

from app.qt import tooltip
from tests.qt.conftest import wait_until


@pytest.fixture
def tips(qapp):
    t = tooltip.Tooltips().install()                    # the app-wide filter, as the window installs it
    yield t
    t.uninstall()


def _card(text):
    """A card with one plain button (as a QDialogButtonBox's are: a QPushButton the parent owns), shown."""
    card = QWidget()
    QVBoxLayout(card).addWidget(QPushButton("忘れる", card))
    button = card.findChild(QPushButton)
    button.setToolTip(text)
    card.show()
    QApplication.processEvents()
    return card, button


def _delete_later(card):
    """`card.deleteLater()` as the loop runs it (its children go in its destructor: no DeferredDelete of their own)."""
    card.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def test_a_hidden_cards_button_asked_for_its_tip_then_deleted_with_the_card_raises_nothing(tips, monkeypatch):
    # The Ukai try's traceback (both runs: `tooltip.py:178`, "wrapped C/C++ object of type QPushButton has been
    # deleted"): a confirmation card's plain QPushButton under the pointer. The press hid the card (its buttons got
    # their Hide then, nothing waiting yet); Qt's own tooltip clock still sent the ToolTip event to the button it kept
    # (Qt checks no visibility), so the bubble's timer started for a hidden button; the card's deleteLater then took
    # the button with it — no event of its own — and the timer's `_show_now` read the dead button.
    monkeypatch.setattr(tips, "delay", lambda: 30)
    card, button = _card("このペアリングを忘れます")
    card.hide()                                          # the answer: the card closes
    centre = button.rect().center()
    QApplication.sendEvent(button, QHelpEvent(QEvent.Type.ToolTip, centre, button.mapToGlobal(centre)))
    assert tips._timer.isActive()
    _delete_later(card)                                  # the card goes: the button with it, never alone
    assert sip.isdeleted(button)
    assert wait_until(lambda: not tips._timer.isActive(), 2)
    QApplication.processEvents()
    assert tips.showing() is None


def test_a_bubble_shown_for_a_button_that_goes_goes_with_it(tips):
    # Shown, then its control deleted with its parent: the bubble hides at once (never over an empty place).
    card, button = _card("把这个配对忘掉")
    tips.request(button)                                 # frozen: shows at once
    assert tips.showing() == "把这个配对忘掉"
    _delete_later(card)
    assert sip.isdeleted(button)
    assert wait_until(lambda: tips.showing() is None, 2)


def test_a_dead_target_asked_again_or_retexted_raises_nothing_and_the_next_control_still_shows(tips, monkeypatch):
    # Every other way in after the control went: a part's retext, the pointer leaving a part, a request for the next
    # control — the bubble still serves the next one.
    monkeypatch.setattr(tips, "delay", lambda: 30)
    card, button = _card("このペアリングを忘れます")
    tips.request(button)
    sip.delete(card)                                     # gone at once, as a C++ parent's delete
    tips._show_now()                                     # the timer's own call, straight after
    tips.retext(button, QRect(0, 0, 4, 4), "x")
    tips.hide_part_unless(button, QPoint(1, 1))
    assert tips.showing() is None
    other, again = _card("配对")
    monkeypatch.setattr(tips, "delay", lambda: 0)
    tips.request(again)
    assert tips.showing() == "配对"
    other.deleteLater()
