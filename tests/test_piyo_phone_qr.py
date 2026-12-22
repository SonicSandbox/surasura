"""The link as a QR code (app/piyo_phone/qr.py): a phone's camera must read it. KNOWN is what another encoder (segno
1.6.6, byte mode, level M) draws for the same text, a fingerprint for each of the eight masks: one text that fills each
version, so every version's patterns, correction bytes and format are held to it, module for module. Which mask is used
is a matter of taste (any reader takes all eight), so ours only has to be one of them."""
import hashlib

import pytest

from app.piyo_phone import qr

LINK = "piyo-link:192.168.20.100:47652/K7Q2X6MFAB/QA3CFZD2JE6BT7QW"
KNOWN = {
    14: "6ef5393d947f1aea c812c5f506725e27 ffb57b2b4c6ee8d9 ccc91f0f0477739e 1977273b049c5e60 6e6cf55d5ba9ff00 "
        "a62c98b5f3a34a91 72984259b93b8d2c",
    26: "1078a567740449b1 967e770f3936b125 6fc7b93d5bea97d0 eb0a45330e2740ac 8b6d49029cf13b91 7871e2831bcd1d83 "
        "e1a0fec0013c4214 ad54d297d9373a71",
    42: "1b4d1e3e228c3664 03a408a427b0d9a8 dc3299280a4524ed d8188d57de12af6c aa73b6fcd221a5b1 cfb5393fa829c7e5 "
        "81c5b3d2e2931b1a a3d7329495ba2443",
    62: "3e67e0cbcb5a978b d795bae41b61da96 75d4ee942f49c03e 4ab2c7cc009cdd34 3fc066d402140791 60978f05cdc4e312 "
        "360b54319e798a2a 2b86aaef078f87d3",
    84: "2fa2bed0b38db53f 345fce2020b07ecd 4a9b49c71e37d387 693b2c43d6917593 df8cbb20ebdf1fc8 85d8ecdf9c195ef4 "
        "e7680d87e6b97aba 8fc9f7a48ef7c8be",
    106: "7c627409731995be c1aa006e967e518f 00fe5c0efb8eab0b d247493599a089ee 09228f708ae6aec4 f4d8fe3938b18ea0 "
         "b441a081f13afba0 3b1bbd4b30d2db7b",
}


def _print(rows):
    return hashlib.sha256("".join("1" if dark else "0" for row in rows for dark in row).encode()).hexdigest()[:16]


@pytest.mark.parametrize("length", KNOWN)
def test_every_module_is_as_another_encoder_draws_it_with_every_mask(length):
    text = (LINK * 2)[:length]
    version = list(KNOWN).index(length) + 1
    base, fixed = qr._frame(version)
    qr._place(base, fixed, qr._codewords(text.encode(), version))
    assert [_print(qr._masked(base, fixed, n)) for n in range(8)] == KNOWN[length].split()
    assert _print(qr.matrix(text)) in KNOWN[length].split()


def _read(rows):
    """What a reader makes of the code: its mask from the format, the bytes in order, the text."""
    size = len(rows)
    version = (size - 17) // 4
    form = sum(rows[i if i < 6 else i + 1 if i < 8 else size - 15 + i][8] << i for i in range(15)) ^ 0x5412
    assert form >> 13 == 0b00                                           # level M
    base, fixed = qr._frame(version)
    mask, bits, up = qr._MASKS[form >> 10 & 7], [], True
    for right in [c for c in range(size - 1, 6, -2)] + [5, 3, 1]:
        for r in range(size - 1, -1, -1) if up else range(size):
            bits += [rows[r][c] ^ mask(r, c) for c in (right, right - 1) if not fixed[r][c]]
        up = not up
    words = [int("".join("1" if b else "0" for b in bits[i:i + 8]), 2) for i in range(0, len(bits) - 7, 8)]
    blocks, block, _ec = qr._BLOCKS[version]
    stream = "".join(f"{words[i * blocks + b]:08b}" for b in range(blocks) for i in range(block))
    assert stream[:4] == "0100"
    length = int(stream[4:12], 2)
    return bytes(int(stream[12 + 8 * i:20 + 8 * i], 2) for i in range(length)).decode("utf-8")


@pytest.mark.parametrize("text", ["A", LINK, "piyo-link:10.0.0.2:1/ABCDEFGHIJ/QA3CFZD2JE6BT7QW", "ぴよ" * 10, "x" * 105])
def test_a_reader_gets_the_text_back(text):
    assert _read(qr.matrix(text)) == text


def test_a_text_too_long_is_refused():
    with pytest.raises(ValueError):
        qr.matrix("x" * 107)
