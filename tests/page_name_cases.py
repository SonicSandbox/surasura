"""Folders of pictures as they lie on real computers, by their names: (what it is, the folders they lie in — nearest
first —, their names, a manga volume?). Read by `test_page_names.py`."""


def _n(form, count, start=1, step=1):
    return [form.format(n) for n in range(start, start + count * step, step)]


CASES = [
    # --- volumes and chapters, as scans, downloads and mokuro's own layouts have them ---
    ("numbered pages, 第01巻", ["星の歌 第01巻", "漫画"], _n("{:03}.jpg", 180), True),
    ("a Chinese volume", ["城南新闻 第3卷", "漫画"], _n("{:03}.jpg", 160), True),
    ("a Chinese chapter", ["第12话", "城南新闻"], _n("{}.webp", 22), True),
    ("a Japanese title alone", ["よつばと！", "本"], _n("{:03}.jpg", 24), True),
    ("a Japanese title, .png pages", ["よつばと！", "本"], _n("{:03}.png", 190), True),
    ("p_012 in Volume 2", ["Yotsubato Volume 2", "manga"], _n("p_{:03}.jpg", 200), True),
    ("v01, .png", ["Yotsubato v01", "manga"], _n("{:04}.png", 200, 0), True),
    ("a chapter folder", ["Chapter 12", "Yotsubato"], _n("{:03}.png", 18), True),
    ("a downloader's chapter", ["Scans_Ch.012", "Yotsubato"], _n("{:03}.jpg", 20), True),
    ("chapters by number under a Japanese title", ["12", "よつばと！"], _n("{:02}.jpg", 20), True),
    ("chapters by number under a volume", ["003", "Yotsubato v01"], _n("{:02}.jpg", 20), True),
    ("cover and pages", ["Yotsubato vol.1", "Books"], ["cover.jpg", "credits.png"] + _n("{:03}.jpg", 180), True),
    ("double pages", ["Yotsubato v02", "Books"],
     _n("{:03}.jpg", 20) + ["021-022.jpg", "024-025.jpg"] + _n("{:03}.jpg", 40, 26), True),
    ("the scan groups' long names", ["Yotsubato (2005) (Digital)", "Books"],
     [f"Yotsubato - c{1 + n // 25:03} (v01) - p{n:03} [Digital].jpg" for n in range(150)], True),
    ("a volume by its pages alone", ["Yotsubato", "Books"], _n("{:03}.jpg", 190), True),
    ("Vol 1/images", ["images", "Vol 1", "Yotsubato"], _n("{}.jpg", 180), True),
    ("第3巻, pages named by nothing", ["第3巻", "よつばと"], [f"{n * 7919:x}a.jpg" for n in range(40, 200)], True),
    ("full-width numbers", ["よつばと！　１巻", "漫画"], _n("ページ{:03}.jpg", 180), True),
    ("a library in Pictures", ["灯 第01巻", "Pictures"], _n("{:03}.jpg", 180), True),
    ("a title in a folder called Media", ["灯", "Manga", "Media"], _n("{:03}.jpg", 180), True),
    # --- a program's, a game's, a theme's ---
    ("a skin's digits: default", ["default", "skin"], _n("{}.png", 10, 0), False),
    ("a skin's digits: clear", ["clear", "overlay"], _n("{}.png", 10, 0), False),
    ("a weather set: clear", ["clear"], _n("clear_{:02}.png", 24), False),
    ("a theme's pictures: default", ["default"], _n("{:03}.jpg", 40), False),
    ("a long one: default", ["default"], _n("{:04}.jpg", 240), False),
    ("icons", ["icons", "app"], ["add.png", "back.png", "close.png", "copy.png", "cut.png", "edit.png", "go.png",
                                 "home.png", "open.png", "save.png", "undo.png"], False),
    ("icons by size", ["icons v2"], _n("icon-{}.png", 12, 16, 16), False),
    ("sprites", ["hero", "sprites", "Game"], _n("hero_{:02}.png", 32), False),
    ("animation frames", ["walk", "enemy"], _n("{:04}.png", 24), False),
    ("animation frames under a name", ["slime", "enemy"], _n("frame_{:03}.png", 120), False),
    ("a film's frames", ["output"], _n("{:06}.jpg", 5000), False),
    ("a film's frames under its title", ["Yotsubato PV"], _n("{:06}.jpg", 5000), False),
    ("a visual novel's backgrounds", ["bg", "ゲーム"], _n("bg{:03}.png", 60), False),
    ("a Japanese game's digits", ["数字", "ゲーム"], _n("{}.png", 10, 0), False),
    ("textures", ["block", "textures", "assets"], _n("{:03}.png", 200), False),
    ("a dictionary's pictures", ["img", "大辞泉"], _n("{:05}.png", 900, 1, 7), False),
    # --- the learner's own ---
    ("wallpapers", ["Wallpapers", "Pictures"], _n("{:03}.jpg", 120), False),
    ("wallpapers, in Japanese", ["壁紙", "Pictures"], _n("{:03}.jpg", 120), False),
    ("wallpapers by any name", ["Wallpapers"], [f"{w}.jpg" for w in "sea sky tree fox cat dog sun moon hill lake".split()],
     False),
    ("screenshots", ["Screenshots", "Pictures"], _n("Screenshot ({}).png", 60), False),
    ("screenshots, in Japanese", ["スクリーンショット"], _n("スクリーンショット ({}).png", 60), False),
    ("screenshots by date", ["Anime", "Pictures"], [f"mpv-shot{n:04}.jpg" for n in range(1, 31)], False),
    ("a phone's photos", ["旅行", "Pictures"], _n("IMG_{}.jpg", 80, 2031), False),
    ("a camera's photos", ["100CANON", "DCIM"], _n("DSC_{:04}.jpg", 300), False),
    ("an album renamed by number", ["Paris 2019", "Pictures"], _n("{:03}.jpg", 60), False),
    ("flashcard pictures", ["collection.media"], [f"paste-{n * 7919:x}.jpg" for n in range(40, 400)], False),
    ("nine pages", ["第01巻", "よつばと"], _n("{:03}.jpg", 9), False),
]
