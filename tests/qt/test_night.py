"""The wide art of an opened title (FIN-ART, `app/qt/night.py`): every kind of picture becomes the panel's own night, its
words' side dark enough to read on, its subject clear, a printed title under the words unreadable. Pictures are drawn here."""
import numpy as np
import pytest
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QImage, QLinearGradient, QPainter

from app.qt import night, rows

W, H = 1192, 247


def ground():
    return rows.c("case-night").rgb()


def picture(w, h, top="#9fd4ff", low="#f4fbff", subject=.5, title=0):
    """A scene: a sky, a dark figure at `subject`, a printed title left of the middle."""
    image = QImage(w, h, QImage.Format.Format_RGB32)
    p = QPainter(image)
    g = QLinearGradient(0, 0, 0, h)
    g.setColorAt(0, QColor(top))
    g.setColorAt(1, QColor(low))
    p.fillRect(image.rect(), g)
    p.fillRect(QRectF(w * subject - h * .12, h * .3, h * .24, h * .7), QColor("#402018"))
    u = h * .042                                    # (E, H, E, H, ...: strokes, as no font is there offscreen)
    for n in range(title):
        x, y = w * .06 + n * 5.5 * u, h * .34
        for r in ((0, 0, 1.3, 5), (1, 0, 3, 1), (1, 2, 3, 1), (1, 4, 3, 1)) if n % 2 else \
                ((0, 0, 1.3, 5), (2.7, 0, 1.3, 5), (1, 2, 2, 1)):
            p.fillRect(QRectF(x + r[0] * u, y + r[1] * u, r[2] * u, r[3] * u), QColor("#f2f2f2"))
    p.end()
    return image


def made(image, at=.5, screen=1.5, **kw):
    scale = night.scale_for(image, H, screen)
    out = night.make(image, night.Place(W, H, 175, night.CLEAR, scale), screen, ground(), at, **kw)
    assert (out.width(), out.height()) == (round(W * scale), round(H * scale))
    return night._planes(np, out).astype(float) / 255, scale


def luminance(a):
    lin = np.where(a <= .04045, a / 12.92, ((a + .055) / 1.055) ** 2.4)
    return .2126 * lin[0] + .7152 * lin[1] + .0722 * lin[2]


PICTURES = {"a banner": (1900, 400, "#9fd4ff", "#f4fbff"), "a white one": (1900, 400, "#ffffff", "#ffffff"),
            "a black one": (1900, 400, "#000000", "#020202"), "a video": (1280, 720, "#9fd4ff", "#f4fbff"),
            "a tall cover": (460, 650, "#ffe9a0", "#ffffff"), "a tiny one": (60, 40, "#ffffff", "#c0e0ff"),
            "a square": (500, 500, "#ffffff", "#ffd0d0"), "one line": (400, 1, "#ffffff", "#ffffff")}


@pytest.mark.parametrize("name", PICTURES)
@pytest.mark.parametrize("screen", (1.0, 2.5))
def test_every_kind_of_picture_leaves_its_words_readable(qapp, name, screen):
    # why: the ceiling is what lets any picture stand under the words; the faint grey of the numbers is the one that fails
    a, scale = made(picture(*PICTURES[name]), screen=screen)
    light = luminance(a)[:, round(190 * scale):round((W - night.CLEAR) * scale)]
    dim = luminance(np.array(rows.c("ink-dim").getRgbF()[:3]).reshape(3, 1, 1)).item()
    assert (dim + .05) / (np.percentile(light, 98) + .05) >= 4.5


def test_the_scene_runs_out_with_no_edge_and_its_blacks_are_the_panels_ground(qapp):
    a, scale = made(picture(1900, 400))
    columns = a.mean((0, 1))
    steps = np.abs(np.diff(columns[:round((W - night.CLEAR + 40) * scale)]))
    assert steps.max() < 3 / 255                                            # (no edge anywhere under the words)
    black, _scale = made(picture(1900, 400, "#000000", "#000000", subject=.5))
    want = np.array(QColor(ground()).getRgbF()[:3])
    assert np.abs(black[:, :, 200:600].mean((1, 2)) - want).max() < 2 / 255


def test_the_fade_still_reaches_in_under_the_last_words(qapp):
    # why: it is liked as drawn; softening a title or a ceiling must not end it at the words' edge
    a, scale = made(picture(1900, 400))
    e = W - night.CLEAR
    strip = lambda x: a[:, :, round((e + x) * scale):round((e + x + 20) * scale)].mean()
    assert strip(-60) > strip(-420) + 4 / 255 and strip(100) > strip(0) > strip(-60)


def test_a_printed_title_is_found_and_cant_be_read_under_the_words(qapp):
    plain, titled = picture(1900, 400, "#101018", "#181420", .8), picture(1900, 400, "#101018", "#181420", .8, 10)
    assert night._letters(np, plain) == []
    assert len(night._letters(np, titled)) == 1
    a, scale = made(titled, at=.8)
    under = luminance(a)[:, round(200 * scale):round((W - night.CLEAR - 10) * scale)]
    rough = np.abs(under[:, 12:] - under[:, :-12])                          # (a letter's edge is sharp; a glow isn't)
    assert rough.max() < .012
    bare, _s = made(titled, at=.8, kind="frame")                            # ... the same picture shown whole keeps it
    assert night.kind_of(titled) == "wide" and bare.shape[1:] == a.shape[1:]


def test_a_printed_title_that_ends_just_past_the_words_leaves_no_half_letter_there(qapp):
    titled = picture(1900, 400, "#101018", "#181420", .8, 10)
    _l, right, _t, _b = night._letters(np, titled)[0]
    at = next(k / 100 for k in range(50, 100) if 20 < (lambda x, wide: x + right * wide - (W - night.CLEAR))(
        *night.laid((1900, 400), "wide", W, H, night.CLEAR, 1.5, k / 100)[:2]) < 120)
    a, scale = made(titled, at=at)
    edge = W - night.CLEAR
    beside = luminance(a)[:, round((edge - 40) * scale):round((edge + 40) * scale)]
    assert np.abs(beside[:, 12:] - beside[:, :-12]).max() < .03


@pytest.mark.parametrize("at", (0.0, .25, .5, .85, 1.0))
def test_wherever_the_subject_is_the_picture_reaches_the_panels_end(qapp, at):
    x, wide, high, up = night.laid((1900, 400), "wide", W, H, night.CLEAR, 1.5, at)
    assert x + wide >= W - .01 and high >= H - .01 and abs(wide / high - 4.75) < .01      # never stretched, never short
    assert night.laid((1280, 720), "frame", W, H, 455, 1.5, at)[0] + H * 16 / 9 == pytest.approx(W)    # a video: whole


def test_nothing_is_enlarged_past_its_own_pixels(qapp):
    for size, kind in (((1900, 400), "wide"), ((300, 100), "wide"), ((230, 345), "tall")):
        for screen in (1.0, 1.5, 2.5):
            _x, _wide, high, _up = night.laid(size, kind, W, H, night.CLEAR, screen, .5)
            assert high * screen <= night.GROW * size[1] + .01
