"""A QR code (ISO/IEC 18004) as rows of dark and light modules: byte mode, error correction M, versions 1 to 6 (106
bytes at most, twice what a phone's link needs). Surasura ships no QR library, and the link is all it draws.

`tests/test_piyo_phone_qr.py` holds its output to another encoder's, module for module.
"""

# version -> (blocks, data bytes a block, error correction bytes a block), all for level M
_BLOCKS = {1: (1, 16, 10), 2: (1, 28, 16), 3: (1, 44, 26), 4: (2, 32, 18), 5: (2, 43, 24), 6: (4, 27, 16)}
_LEVEL_M = 0b00
_MASKS = (lambda r, c: (r + c) % 2 == 0, lambda r, c: r % 2 == 0, lambda r, c: c % 3 == 0,
          lambda r, c: (r + c) % 3 == 0, lambda r, c: (r // 2 + c // 3) % 2 == 0,
          lambda r, c: r * c % 2 + r * c % 3 == 0, lambda r, c: (r * c % 2 + r * c % 3) % 2 == 0,
          lambda r, c: ((r + c) % 2 + r * c % 3) % 2 == 0)


def matrix(text):
    """`text` (UTF-8) as a QR code -> its rows, True for dark; without the light border every reader needs around it
    (four modules). ValueError when it is longer than version 6 holds."""
    data = text.encode("utf-8")
    version = next((v for v, (blocks, size, _ec) in _BLOCKS.items() if len(data) <= blocks * size - 2), None)
    if version is None:
        raise ValueError(f"A QR code here holds 106 bytes at most, not {len(data)}.")
    base, fixed = _frame(version)
    _place(base, fixed, _codewords(data, version))
    drawn = [_masked(base, fixed, n) for n in range(len(_MASKS))]
    return min(drawn, key=_penalty)


# --- the data ------------------------------------------------------------------------------------------------------- #
_EXP, _LOG = [1] * 512, [0] * 256
for _i in range(1, 512):
    _EXP[_i] = _EXP[_i - 1] << 1 ^ (0x11D if _EXP[_i - 1] & 0x80 else 0)
for _i in range(255):
    _LOG[_EXP[_i]] = _i


def _times(a, b):
    return _EXP[_LOG[a] + _LOG[b]] if a and b else 0


def _correction(block, count):
    """The Reed-Solomon bytes for `block`."""
    poly = [1]
    for i in range(count):
        poly = [a ^ _times(b, _EXP[i]) for a, b in zip(poly + [0], [0] + poly)]
    rest = list(block) + [0] * count
    for i in range(len(block)):
        lead = rest[i]
        for j, factor in enumerate(poly):
            rest[i + j] ^= _times(factor, lead)
    return rest[len(block):]


def _codewords(data, version):
    blocks, size, count = _BLOCKS[version]
    bits = "0100" + f"{len(data):08b}" + "".join(f"{b:08b}" for b in data) + "0000"      # byte mode, length, the end
    words = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    words += [(0xEC, 0x11)[i % 2] for i in range(blocks * size - len(words))]
    split = [words[i * size:(i + 1) * size] for i in range(blocks)]
    checks = [_correction(block, count) for block in split]
    return [b[i] for i in range(size) for b in split] + [b[i] for i in range(count) for b in checks]


# --- the picture ----------------------------------------------------------------------------------------------------- #
def _frame(version):
    """The empty code: its patterns drawn, and which modules are theirs (the data goes round them)."""
    size = 17 + 4 * version
    base = [[False] * size for _ in range(size)]
    fixed = [[False] * size for _ in range(size)]

    def put(r, c, dark):
        if 0 <= r < size and 0 <= c < size:
            base[r][c], fixed[r][c] = dark, True
    for top, left in ((0, 0), (0, size - 7), (size - 7, 0)):            # the three corners, each with its light edge
        for r in range(-1, 8):
            for c in range(-1, 8):
                ring = max(abs(r - 3), abs(c - 3))
                put(top + r, left + c, ring in (0, 1, 3))
    for i in range(8, size - 8):                                        # the dotted lines between them
        put(6, i, i % 2 == 0)
        put(i, 6, i % 2 == 0)
    if version > 1:                                                     # the small square
        middle = 4 * version + 10
        for r in range(-2, 3):
            for c in range(-2, 3):
                put(middle + r, middle + c, max(abs(r), abs(c)) != 1)
    for i in range(9):                                                  # kept free for the format (`_masked`)
        for r, c in ((8, i), (i, 8)) + (((8, size - 1 - i), (size - 1 - i, 8)) if i < 8 else ()):
            if not fixed[r][c]:
                put(r, c, False)
    put(size - 8, 8, True)
    return base, fixed


def _place(base, fixed, words):
    """The data, from the bottom right in columns of two, up and down in turn."""
    size = len(base)
    bits = (word >> bit & 1 for word in words for bit in range(7, -1, -1))
    up = True
    for right in [c for c in range(size - 1, 6, -2)] + [5, 3, 1]:
        for r in range(size - 1, -1, -1) if up else range(size):
            for c in (right, right - 1):
                if not fixed[r][c]:
                    base[r][c] = bool(next(bits, 0))
        up = not up


def _masked(base, fixed, number):
    size, mask = len(base), _MASKS[number]
    out = [[dark ^ (not fixed[r][c] and mask(r, c)) for c, dark in enumerate(row)] for r, row in enumerate(base)]
    value = _LEVEL_M << 3 | number
    rest = value << 10
    for shift in range(4, -1, -1):
        if rest >> shift + 10 & 1:
            rest ^= 0x537 << shift
    form = (value << 10 | rest) ^ 0x5412
    for i in range(15):                                                 # the format, twice: by the corners
        dark = bool(form >> i & 1)
        out[i if i < 6 else i + 1 if i < 8 else size - 15 + i][8] = dark
        out[8][size - 1 - i if i < 8 else 15 - i if i < 9 else 14 - i] = dark
    return out


def _penalty(rows):
    """How hard the code is to read (the standard's four counts): the mask with the least is used."""
    size, total = len(rows), 0
    for lines in (rows, list(zip(*rows))):
        for line in lines:
            text = "".join("1" if dark else "0" for dark in line)
            run = 1
            for a, b in zip(text, text[1:] + "x"):
                if a == b:
                    run += 1
                else:
                    total += run - 2 if run >= 5 else 0
                    run = 1
            total += 40 * sum(text.startswith(p, i) for i in range(size - 10) for p in ("10111010000", "00001011101"))
    total += 3 * sum(rows[r][c] == rows[r][c + 1] == rows[r + 1][c] == rows[r + 1][c + 1]
                     for r in range(size - 1) for c in range(size - 1))
    dark = sum(map(sum, rows))
    return total + 10 * (abs(dark * 20 - size * size * 10) // (size * size))
