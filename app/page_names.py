"""Is a folder of pictures (or a `.zip`) a manga volume, or a program's, a game's, an album's? Told by names and counts
alone: no picture is opened. In doubt it isn't one: a real volume still comes in as a `.cbz`, or once it has its `.mokuro`.

A volume is a folder whose own name, or its pages' names, say so (*第01巻*, *Vol 3*, *Chapter 12*, *c012 (v02) - p005*);
or whose pages run in order and that has a Japanese or Chinese title, lies under one, or holds a whole volume's worth of
scanned pages. Pages in order alone say nothing: a game's frames and digits are numbered too."""
import os
import re
import unicodedata

PAGES_MIN = 10                  # page images a folder or a `.zip` holds, and nothing else, to be a volume (a `.cbz`: any)
WHOLE = 100                     # a volume with no word to say so has this many pages at least, and not more than
CHAPTER = 40                    # `.png` pages under a Japanese or Chinese title: this many (fewer: a game's digits)
OMNIBUS = 1200                  # ... this (a film's frames run to thousands)
IN_ORDER = 0.8                  # of the pictures: how many carry a page's number, and how full that run of numbers is
SCANNED = (".jpg", ".jpeg", ".webp", ".avif")       # what scans are kept as; icons, sprites and frames are `.png`

_TITLE = re.compile("[\u3005-\u3007\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff]")      # Japanese or Chinese writing
_NUM = r"[0-9〇一二三四五六七八九十百]+"
# a volume or a chapter, said in so many words
_SAYS = re.compile(rf"第\s*{_NUM}|{_NUM}\s*[巻卷冊册話话回章]|[巻卷話话]\s*{_NUM}|[上中下]\s*[巻卷]|"
                   r"(?<![a-z])(?:vol(?:ume)?|chap(?:ter)?|tome|tankobon)s?[\s._-]*\d", re.I)
# ... and shorter: a version (*icons v2*) reads the same, so its pages must run in order too
_HINTS = re.compile(r"(?<![a-z])(?:v|c|ch|ep)[\s._-]*\d{1,4}(?![\da-z])|(?<![a-z])(?:manga|raws?)(?![a-z])", re.I)
_NUMBER_ONLY = re.compile(r"[\W_]*\d{1,4}(?:[.\-_]\d{1,2})?[\W_]*")
# what a program, a game or an album calls such a folder: every word of its name is one of these (or a number, a size)
_NOT_PAGES = frozenset(
    "anim anims animation animations app apps asset assets avatar avatars background backgrounds badge badges banner "
    "banners bg button buttons camera card cards character characters clear cursor cursors dark data dcim default "
    "drawable effect effects emoji emojis emote emotes flag flags font fonts frame frames fx game games glyph glyphs "
    "graphics gui hud icon icons idle image images img imgs item items light logo logos map maps media mipmap output "
    "photo photos pic pics picture pictures preview previews render renders res resource resources run screen screens "
    "screenshot screenshots skin skins sprite sprites static sticker stickers texture textures theme themes thumb "
    "thumbnail thumbnails thumbs tile tiles tileset tilesets ui walk wallpaper wallpapers".split())
# ... said of a folder ABOVE the pictures: only what no library is called (*Media*, *Pictures*, *Games* hold anything)
_NOT_ABOVE = frozenset("asset assets cursor cursors drawable emoji emojis icon icons mipmap node res resources screenshots "
                       "skin skins sprite sprites texture textures theme themes tileset tilesets wallpaper wallpapers".split())
_PAGES_HELD = frozenset("image images img imgs jpg jpeg page pages png raw raws scan scans webp".split())     # `Vol 1/images`
_FILLER = frozenset("a and blue black green hd large left medium my new of old px red right small the white".split())
_NOT_PAGES_CJK = re.compile("アイコン|壁紙|壁纸|桌布|スクリーンショット|スクショ|截图|截圖|写真|照片|相片|素材|背景|图标|圖標|"
                            "表情|スタンプ|サムネ|カーソル|テクスチャ|新しいフォルダ|新建文件夹|新增資料夾|ピクチャ|图片|圖片|画像")
_CAMERA = re.compile(r"(?:img|dsc[nf]?|pxl|mvimg|photo|screen\s?shots?|capture|sprite|icon|frame|tile|wallpaper)"
                     r"[\s._(-]*$", re.I)


def _norm(name):
    return unicodedata.normalize("NFKC", name)


def _a_programs(name, said=_NOT_PAGES):
    """Does the folder's name say pictures of another kind (`said`), and nothing else?"""
    if _NOT_PAGES_CJK.search(name):
        return True
    words = re.findall(r"[^\W\d_]+", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).lower())
    return any(w in said for w in words) and all(w in _NOT_PAGES or w in said or w in _FILLER or len(w) == 1
                                                 for w in words)


def _numbered(stems):
    """The pages' run of numbers: (their words before the number, how many pictures carry it) of the names written one
    way, where nearly all are and few numbers are missing; None when they aren't in order. `012-013` is page 12."""
    ways = {}
    for stem in stems:
        parts = re.split(r"(\d+)", stem)
        if len(parts) > 3 and parts[-1] == "" and parts[-3] in ("-", "_") and parts[-2].isdigit() and \
                int(parts[-2]) == int(parts[-4]) + 1:
            parts = parts[:-4] + [parts[-4], ""]
        ways.setdefault(tuple(parts[0::2]), []).append([int(n) for n in parts[1::2]])
    words, runs = max(ways.items(), key=lambda way: len(way[1]))
    if not words[1:] or len(runs) < IN_ORDER * len(stems):
        return None
    for at in reversed(range(len(words) - 1)):       # the last number that differs: the page's
        held = {run[at] for run in runs}
        if len(held) > 1:
            full = len(held) >= IN_ORDER * (max(held) - min(held) + 1) and len({tuple(r) for r in runs}) == len(runs)
            return (words[at], len(runs)) if full else None
    return None


def is_volume(names, above):
    """Are the pictures `names` (their file names, one a page) a manga volume's? `above`: the names of the folders they
    lie in, the nearest first (a `.zip`: its own name, then its folder's)."""
    if len(names) < PAGES_MIN:
        return False
    stems = [_norm(os.path.splitext(n)[0]) for n in names]
    above = [_norm(a) for a in above if a]
    if len(above) > 1 and above[0].strip().lower() in _PAGES_HELD:
        above = above[1:]
    own, parents = (above[0] if above else ""), above[1:]
    if _SAYS.search(own):
        return True
    order = _numbered(stems)
    if order is None or _CAMERA.search(order[0]) or _a_programs(own) or \
            any(_a_programs(a, _NOT_ABOVE) for a in parents):
        return False
    if _HINTS.search(own) or _SAYS.search(stems[0]) or _HINTS.search(stems[0]):
        return True
    scans = sum(1 for n in names if n.lower().endswith(SCANNED)) > len(names) / 2
    title = parents[0] if parents and _NUMBER_ONLY.fullmatch(own) else own       # `よつばと！/12`: its chapter 12
    if (scans or len(names) >= CHAPTER) and (_TITLE.search(title) or title is not own and (
            _HINTS.search(title) or _SAYS.search(title))):
        return True
    return scans and WHOLE <= len(names) <= OMNIBUS
