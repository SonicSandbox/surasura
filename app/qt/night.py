"""The wide art of an opened title, made once into its panel's own night (FIN-ART; the look approved 2027-01-02, the
recipe in TheForge `3.0/tracks/window/reviews/fin-look-2-register.md`). Whatever the picture (a banner, a video's frame, a
tall cover, a cover's two colours) it becomes a night scene: its subject clear at the right, the scene running on to the
left out of focus and into the dark, under the last words too.

`make(image, place, ...)` -> an opaque QImage as large as the panel. A worker's: nothing here touches a widget.
Lengths are px at 100 % and the standard text size; `Place.scale` turns them into the picture's own pixels.

**Fast by what it leaves out:** what is out of focus is worked out on a copy `Q` times smaller; only the part that stays
sharp is worked out pixel by pixel, a few rows at a time (they stay in the processor's cache), its curves from tables."""
from collections import namedtuple

from PyQt6.QtCore import QRect, Qt
from PyQt6.QtGui import QColor, QImage

Q = 4                                               # the soft copy is this many times smaller
ROWS = 16                                           # rows worked out at once (a whole number of the soft copy's)
RED, GREEN, BLUE = .2140, .7160, .0700              # a colour's light, in 257ths (55, 184, 18: whole numbers in 16 bits)
MOON = (.66, .90, 1.50)                             # the light white things take
NAVY = (.62, .96, 1.75)                             # what colours lean to under the words
WORDS = .062                                        # no light under the words is stronger
GROW = 1.6                                          # a picture is never enlarged past this
HIGH = 400                                          # the rows worth making
CLEAR = 396                                         # the clear part, at the panel's right

# `w` x `h` the panel, `cover` where its cover ends, `clear` the clear part's width, `scale` picture pixels a px
Place = namedtuple("Place", "w h cover clear scale")


def _np():
    from app.sentence_score import numpy_one_thread
    return numpy_one_thread()


def kind_of(image):
    """*tall* (a cover), *frame* (a video's 16:9: shown whole) or *wide*."""
    ratio = image.width() / max(1, image.height())
    return "tall" if ratio < 1.15 else "frame" if ratio < 1.9 else "wide"


def unbarred(image):
    """A video's 4:3 frame without the black bars its 16:9 picture was laid between (YouTube's own smaller frames)."""
    w, h = image.width(), image.height()
    bar = (h - round(w * 9 / 16)) // 2
    if abs(w / max(1, h) - 4 / 3) > .02:
        return image
    np = _np()
    small = _planes(np, _scaled(image, 64, 48))
    return image.copy(0, bar, w, h - 2 * bar) if max(small[:, :5].mean(), small[:, -5:].mean()) < 20 else image


def scale_for(image, h, screen):
    """The pixels a px worth making: the screen's, but no more than the picture has (`h`: the panel's height), nor than
    `HIGH` of them (most banners have 400; what a 4K screen needs more is enlarged as it is shown)."""
    return min(screen, 1.5 if kind_of(image) == "tall" else max(1.5, min(HIGH, image.height()) / h))


def laid(size, kind, w, h, clear, screen, at, down=.5):
    """Where a picture of `size` lies in the panel: (its left end, its width, its height, how far it is moved up), its
    subject (`at` of its width, `down` of its height) in the clear part, its right end never short of the panel's."""
    ratio, middle = size[0] / size[1], w - clear * .44
    if kind == "tall":
        high = (clear + 150) / ratio
    else:
        high = h * (min(1.25, max(1, w * .74 / (h * ratio))) if kind == "wide" else 1)
    high = min(high, GROW * size[1] / screen)
    wide = ratio * high
    if kind == "frame" or wide < clear * 1.05:
        x = w - wide
    else:
        x = max(w - wide, middle - at * wide)
    return x, wide, high, min(max(0, down * high - h / 2), max(0, high - h))


def subject(image, share):
    """Where a picture's subject is: (across, down), 0 to 1, `share` the clear part's width as a part of the picture's.
    Worked out on a copy 96 pixels wide. What counts: skin-like colour where there is detail close by (a face has it, a
    bare wall doesn't), then how far a place stands out from the picture's own ground, then detail."""
    np = _np()
    a = _planes(np, _scaled(image, 96, max(8, round(96 * image.height() / image.width())))).astype(np.float32)
    r, g, b = a
    light = .30 * r + .59 * g + .11 * b
    edges = np.zeros(light.shape, np.float32)
    edges[:, 1:] += abs(np.diff(light, axis=1))
    edges[1:] += abs(np.diff(light, axis=0))
    out = abs(a - np.median(a.reshape(3, -1), axis=1)[:, None, None]).mean(0)
    skin = (r > 175) & (r - b > 18) & (r - b < 95) & (r - g > 4) & (r - g < 62) & (g >= b - 4)
    score = edges / (edges.mean() + 1) + .5 * out / (out.mean() + 1)
    if .01 < skin.mean() < .45:
        score += 3.2 * skin * np.minimum(2, _box(np, _box(np, edges, 3, 0), 3, 1) / (edges.mean() + 1))
    n = score.shape[1]
    w = max(3, min(n, round(n * share)))
    window = np.hanning(w + 2)[1:-1]
    first = int(np.convolve(score.sum(0), window, "valid").argmax())
    columns, rows = score[:, first:first + w].sum(0) * window, score[:, first:first + w].sum(1)
    across = first + (columns * (np.arange(w) + .5)).sum() / max(columns.sum(), 1e-6)
    down = (rows * (np.arange(len(rows)) + .5)).sum() / max(rows.sum(), 1e-6)
    return round(float(across) / n, 3), round(float(down) / len(rows), 3)


def _smooth(np, t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def _ease(np, t):
    t = np.clip(t, 0, 1)
    return t * t * t * (t * (6 * t - 15) + 10)


def _planes(np, image):
    """The image's three colours, 0 to 255 -> (3, h, w) bytes."""
    image = image.convertToFormat(QImage.Format.Format_RGB888)
    bits = image.constBits()
    bits.setsize(image.sizeInBytes())
    w, h = image.width(), image.height()
    return np.frombuffer(bits, np.uint8).reshape(h, -1)[:, :w * 3].reshape(h, w, 3).transpose(2, 0, 1).copy()


def _scaled(image, w, h):
    return image.scaled(max(1, w), max(1, h), Qt.AspectRatioMode.IgnoreAspectRatio,
                        Qt.TransformationMode.SmoothTransformation)


def _mirror(np, n, size, start):
    """For each of `n` places, which of a picture's `size` lines lies there when it begins at `start`: past its ends it
    runs on mirrored."""
    i = np.abs(np.arange(n) - start) % (2 * size)
    return np.where(i >= size, 2 * size - 1 - i, i)


def _box(np, a, r, axis):
    n, pad = 2 * r + 1, [(0, 0)] * a.ndim
    pad[axis] = (r + 1, r)
    total = np.cumsum(np.pad(a, pad, "edge"), axis=axis, dtype=np.float32)
    ahead, behind = [slice(None)] * a.ndim, [slice(None)] * a.ndim
    ahead[axis], behind[axis] = slice(n, None), slice(0, -n)
    return (total[tuple(ahead)] - total[tuple(behind)]) * np.float32(1 / n)


def _blur(np, a, sigma):
    """(planes, h, w) out of focus, `sigma` in its own pixels: three boxes, on a smaller copy still where it is wide."""
    k = max(1, int(sigma / 1.6))
    h, w = a.shape[1:]
    if k > 1:
        hh, ww = -(-h // k), -(-w // k)
        a = np.pad(a, ((0, 0), (0, hh * k - h), (0, ww * k - w)), "edge").reshape(-1, hh, k, ww, k).mean((2, 4))
    r = max(1, round((np.sqrt(4 * (sigma / k) ** 2 + 1) - 1) / 2))
    for _ in range(3):
        a = _box(np, _box(np, a, r, 1), r, 2)
    return _larger(np, a, k)[:, :h, :w] if k > 1 else a


def _larger(np, a, k, rows=None):
    """(planes, h, w) made `k` times larger, in floats: no steps in the dark. `rows` (first, past the last): those only."""
    n, h, w = a.shape
    first, last = rows or (0, h * k)
    y = np.clip((np.arange(first, last, dtype=np.float32) + .5) / k - .5, 0, h - 1)
    y0 = np.minimum(y.astype(int), max(0, h - 2))
    f = (y - y0).astype(np.float32)[None, :, None]
    a = a[:, y0] * (1 - f) + a[:, np.minimum(y0 + 1, h - 1)] * f
    a = np.concatenate((a[:, :, :1], a, a[:, :, -1:]), 2)
    out = np.empty((n, last - first, w, k), np.float32)
    for i in range(k):
        g = (i + .5) / k - .5
        s = 1 if g >= 0 else 0                      # (between this pixel and the next, or the one before)
        g = np.float32(g if g >= 0 else g + 1)
        out[..., i] = a[:, :, s:s + w] * (1 - g) + a[:, :, s + 1:s + 1 + w] * g
    return out.reshape(n, last - first, w * k)


def _light(c):
    return c[0] * RED + c[1] * GREEN + c[2] * BLUE


class _Grade:
    """Day into night: a curve taken from the clear part (its lightest 2 % white, its middle brought down to .34), white
    and pale things in the moon's blue, skin and gold spared. `depth`: a little more of it at the end."""

    def __init__(self, np, view, masks, depth=.75):
        self.np, self.depth, self.rest, self.last = np, depth, 1.0, 1.0
        y = self._index(view)
        self.hi = hi = float(np.percentile(y, 98)) / 65535 + .01
        middle = float(np.median(y)) / 65535 / hi
        g = float(np.clip(np.log(.34) / np.log(np.clip(middle, .05, .98)), .95, 3.6))
        by, one = min(1, min(1.5, .93 / hi) * hi), np.arange(256, dtype=np.float32) / 255
        light = (np.arange(4096, dtype=np.float32) + .5) / 4096
        self.each = (np.clip(one / hi, 0, 1.1) ** g * by).astype(np.float32)               # each colour by itself
        self.whole = (np.clip(light / hi, 0, 1.1) ** g / np.maximum(light, .01) * by / 255).astype(np.float32)
        lit = _light(self._curve(view, masks[0]))
        self.rest = float(min(1, .50 / max(float(np.median(lit)), .01)) ** .6)             # (still light: dimmed, its
        out = self(view, masks)                                                            # lights last)
        self.last = float(min(1, .56 / max(float(np.median(_light(out))), .01)) ** .6)

    def _index(self, a):
        u16 = self.np.uint16
        return a[0].astype(u16) * u16(55) + a[1].astype(u16) * u16(184) + a[2].astype(u16) * u16(18)

    def _curve(self, a, white):
        by = self.whole[self._index(a) >> 4] * (1 - white)
        return [a[i] * by + self.each[a[i]] * white for i in range(3)]

    def __call__(self, a, masks):
        """`a`: three planes of bytes; `masks`: how white, how warm, how leaf-green each pixel's place is."""
        np, (white, warm, lime) = self.np, masks
        c = self._curve(a, white)
        light = _light(c)
        if self.rest < 1:
            k = self.rest + (1 - self.rest) * np.minimum(light, 1)
            c = [x * k for x in c]
            light = light * k
        w = np.clip((.50 * white + .40 * (1 - white) * (1 - light)) * (1 - .72 * warm) + .46 * lime, 0, .8)
        stays, moon = 1 - w, light * w
        c = [np.minimum(x * stays + moon * m, 1) for x, m in zip(c, MOON)]
        z = _light(c)
        k = (1 + self.depth * 1.5 * (z - .30) * (1 - z)) * self.last
        return [np.clip(x * k, 0, 1) for x in c]


def _masks(np, small):
    """How white, warm and leaf-green the soft copy is (a jpg's blocks would show at the picture's own size)."""
    a = small.astype(np.float32) / 255
    top = a.max(0)
    white = 1 - (top - a.min(0)) / (top + .02)
    warm, lime = np.clip((a[0] - a[2]) * 4, 0, 1), np.clip((a[1] - np.maximum(a[0], a[2])) * 3, 0, 1)
    return _blur(np, np.stack((white, warm, lime)).astype(np.float32), 1.5)


def _letters(np, image):
    """Where a printed title stands in the picture: [(left, right, top, bottom)], shares of it. Letters are two flat
    tones side by side that change often along a row, over a long stretch: a horizon changes along no row, and a drawing
    has more tones or stops sooner."""
    h, n, step, long = 124, 28, 7, 15
    small = _scaled(image, round(image.width() * h / image.height()), h)
    if small.width() <= n + step * long:
        return []
    light = _light(_planes(np, small).astype(np.float32) / 255)
    squares = np.lib.stride_tricks.sliding_window_view(light, (n, n))[::step, ::step]
    values = np.sort(squares[:, :, ::4, 1::2].reshape(*squares.shape[:2], -1), 2)
    size, count = values.shape[2], np.arange(1, values.shape[2], dtype=np.float32)
    total = np.cumsum(values, 2)
    dark, lit = total[..., :-1] / count, (total[..., -1:] - total[..., :-1]) / (size - count)
    share = count / size
    between = share * (1 - share) * (lit - dark) ** 2
    at = between.argmax(2)[..., None]                           # (the split that leaves the two tones flattest)
    of = lambda a: np.take_along_axis(a, at, 2)[..., 0]
    flat, apart, much = of(between) / (values.var(2) + 1e-5), of(lit - dark), 1 - (at[..., 0] + 1) / size
    found = (flat > .86) & (apart > .22) & (much > .15) & (much < .65)
    split = of(dark + lit) / 2
    for r, c in zip(*found.nonzero()):
        bright = squares[r, c] > split[r, c]
        found[r, c] = ((bright[:, 1:] != bright[:, :-1]).sum(1) >= 2).mean() > .6
    out, w = [], small.width()
    for r, row in enumerate(found):
        ends = np.flatnonzero(np.diff(np.concatenate(([0], row.astype(np.int8), [0]))))
        out += [(a * step / w, ((b - 1) * step + n) / w, r * step / h, (r * step + n) / h)
                for a, b in zip(ends[::2], ends[1::2]) if b - a >= long]
    if not out:
        return []
    left, right, top, bottom = zip(*out)
    return [(min(left), max(right), max(0, min(top) - .08), min(1, max(bottom) + .08))]


def _grain(np):
    """One step of 255, or the dark shows bands."""
    return (np.random.default_rng(3).random((256, 256), np.float32) - .5) * np.float32(2.4)


def make(image, place, screen, ground, at=.5, down=.5, kind=None):
    """(A worker.) -> the panel's picture, `place.w` x `place.h` px at `place.scale`, opaque. `ground`: the panel's own
    colour, where the picture's blacks land (so it has no edge anywhere)."""
    np, kind = _np(), kind or kind_of(image)
    W, H, D, clear = place.w, place.h, place.scale, place.clear
    slant, run, whole = {"tall": (40, 290, False), "frame": (14, 150, True), "wide": (60, 290, False)}[kind]
    x, wide, high, up = laid((image.width(), image.height()), kind, W, H, clear, screen, at, down)
    words, subject = W - clear, x + at * wide
    pw, ph = round(W * D), round(H * D)
    sw, sh = -(-pw // Q), -(-ph // Q)
    cut = max(0, int((words - 140) * D) // Q)                   # left of it nothing is sharp
    # the picture, and its soft copy, laid over the whole panel
    full = _scaled(image, round(wide * D), round(high * D))
    soft = _planes(np, _scaled(full, round(full.width() / Q), round(full.height() / Q)))
    y = np.arange(sh) + round(up * D / Q)
    y = np.minimum(np.where(y >= soft.shape[1], np.maximum(0, 2 * soft.shape[1] - 1 - y), y), soft.shape[1] - 1)
    small = soft[:, y][:, :, _mirror(np, sw, soft.shape[2], round(x * D / Q))]
    first = max(0, min(full.width() - 1, int(cut * Q - x * D)))
    sharp = _planes(np, full.copy(QRect(first, 0, full.width() - first, full.height())) if first else full)
    y = np.arange(sh * Q) + round(up * D)
    y = np.minimum(np.where(y >= sharp.shape[1], np.maximum(0, 2 * sharp.shape[1] - 1 - y), y), sharp.shape[1] - 1)
    columns = np.minimum(_mirror(np, sw * Q, full.width(), round(x * D))[cut * Q:] - first, sharp.shape[2] - 1)
    sharp = sharp[:, y][:, :, np.maximum(columns, 0)]
    masks = _masks(np, small)
    view = int((words + 40) * D) // Q
    grade = _Grade(np, sharp[:, 1::Q, (view - cut) * Q + 1::Q], masks[:, :, view:])
    # --- the soft copy: the light on the subject, its bloom, three depths out of focus
    X = ((np.arange(sw, dtype=np.float32) + .5) * Q / D)
    Y = ((np.arange(sh, dtype=np.float32) + .5) * Q / D)
    lit = min(max(subject, words + clear * .35), W - clear * .25) if kind != "frame" else W - clear * .45
    across = np.exp(-.9 * ((X - lit) / 440) ** 2)
    falls = np.exp(-.9 * ((Y - H / 2) / 330) ** 2)
    c = np.stack(grade(small, masks)) * (.42 + .58 * falls[:, None] * across[None])
    bloom = _blur(np, np.maximum(c - .5, 0), 8 * D / Q) * .20
    c += bloom
    near, mid, far_off = (_blur(np, c, s * D / Q) for s in (1.6, 5, 20))
    lean = X[None] + slant * (Y[:, None] / H - .5) * 2              # the lower scene reaches further left
    blur = np.clip((words + 50 - lean) / 330, 0, 1) * 2.6
    edge = (x + (30 if whole else 110) - X) / (60 if whole else 130)
    blur = np.maximum(blur, np.clip(edge, 0, 1)[None] * 3).astype(np.float32)
    part = [np.clip(1 - np.abs(blur - i), 0, 1) for i in range(4)]
    out_of = near * part[1] + mid * part[2] + far_off * part[3]
    # a printed title that would stand under the words: out of focus until it can't be read. The light it had stays, so
    # the fade is as long as ever; a picture without one is left alone
    for l, r, t, b in _letters(np, image) if kind == "wide" else ():
        across_ = _smooth(np, (X - x - l * wide) / 40 + 1) * _smooth(np, (x + r * wide - X) / 40 + 1)
        if x + r * wide > words + 130:              # (one that ends just past the words: to its last letter, never half)
            across_ = across_ * (1 - _smooth(np, (X - (words + 30)) / 75))
        down_ = _smooth(np, (Y + up - t * high) / 30 + 1) * _smooth(np, (b * high - Y - up) / 30 + 1)
        gone = (down_[:, None] * across_[None]).astype(np.float32)
        if gone.max() > 0:
            part[0] = part[0] * (1 - gone)
            out_of = out_of * (1 - gone) + _blur(np, c, 48 * D / Q) * gone
    deep = _light(far_off)
    dark = _Dark(np, place, run, words)
    left = dark(list((c * part[0] + out_of)[:, :, :cut + 2]), lean[:, :cut + 2],
                deep[:, :cut + 2], X[:cut + 2])
    # --- the picture itself, a few rows at a time
    ground = [v / 255 for v in QColor(ground).getRgb()[:3]]
    out = np.empty((sh * Q, sw * Q, 4), np.uint8)
    out[..., 3] = 255
    grain, left = _grain(np), np.stack(left)
    Xf = (np.arange(cut * Q, sw * Q, dtype=np.float32) + .5) / D
    Yf = (np.arange(sh * Q, dtype=np.float32) + .5) / D
    across = .58 * np.exp(-.9 * ((Xf - lit) / 440) ** 2)
    falls = np.exp(-.9 * ((Yf - H / 2) / 330) ** 2)
    beside = np.concatenate((masks, bloom * part[0] + out_of, part[0][None], deep[None]))[:, :, max(0, cut - 1):]
    skip = Q if cut else 0                          # (one soft pixel more at its left, or the two parts show a seam)
    tile = np.tile(grain, (1, -(-sw * Q // 256)))[:, :sw * Q]
    for top in range(0, sh * Q, ROWS):
        end = min(top + ROWS, sh * Q)
        a = _larger(np, beside, Q, (top, end))[:, :, skip:]
        c = grade(sharp[:, top:end], a[:3])
        k = (.42 + falls[top:end, None] * across[None]) * np.clip(a[6], 0, 1)
        c = dark([p * k + q for p, q in zip(c, a[3:6])], Xf[None] + slant * (Yf[top:end, None] / H - .5) * 2, a[7], Xf)
        noise = tile[np.arange(top, end) % 256]
        for i, g in enumerate(ground):
            base = np.float32(g * 255 + .5)
            if cut:
                out[top:end, :cut * Q, 2 - i] = np.clip(
                    _larger(np, left[i:i + 1], Q, (top, end))[0, :, :cut * Q] * (255 - 255 * g) + noise[:, :cut * Q]
                    + base, 0, 255)
            out[top:end, cut * Q:, 2 - i] = np.clip(c[i] * (255 - 255 * g) + noise[:, cut * Q:] + base, 0, 255)
    return QImage(out.data, pw, ph, sw * Q * 4, QImage.Format.Format_RGB32).copy()


class _Dark:
    """Into the dark toward the words: full light at the subject, a few hundredths under them, what is light going out
    last; and a ceiling no light passes there, rising by equal steps to the eye."""

    def __init__(self, np, place, run, words):
        self.np, self.run, self.words, self.cover = np, run, words, place.cover

    def __call__(self, c, lean, deep, x):
        np, run, words = self.np, self.run, self.words
        light = _light(c)
        t = _ease(np, (lean + np.clip((light - deep) * 320, -40, 110) - (words - 130 * run / 290)) * (1 / (run + 40)))
        least = .10 + .12 * _ease(np, (x - self.cover) / (words - self.cover + 60))
        tone = least + (1 - least) * t
        light = light * tone
        top = _smooth(np, (x - (words - 60 * run / 290)) / run)
        top = np.exp(np.log(WORDS) * (1 - top) + np.log(3.) * top).astype(np.float32)
        low = top * (1 - np.exp(-light / top)) / np.maximum(light, 1e-4)
        cold = .55 * (1 - t)
        keep, light = tone * (1 - cold) * low, light * cold * low
        return [p * keep + light * n for p, n in zip(c, NAVY)]
