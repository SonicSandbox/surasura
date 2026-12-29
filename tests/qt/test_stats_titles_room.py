"""Stats › Titles beside the picked title's card (KNOWN-KEPT): the figures' columns took the whole table, so at a window
of 1,000 to 1,600 px every row was named *…* (34 px at 1,000, 73 px from 1,100). The title is what a row is for: it is
read first and gives way last, and no heading or figure is cut for it.

Text widths need Windows' own fonts: measured in a child on Windows' platform, never put on the screen (as
test_wizard_text.py), at 100 and 150 %, every text size, a Japanese and a Chinese library, wider and narrower again."""
import json
import os
import subprocess
import sys

import pytest

pytest.importorskip("PyQt6")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TITLES = {"ja": ("葬送のフリーレン", "転生したらスライムだった件 コリウスの夢 完全版", "The Fellowship of the Ring: Extended Edition"),
          "zh": ("隐秘的角落", "一个关于成长与秘密的漫长夏天的故事 第一季", "Nirvana in Fire: The Complete First Season")}
COLUMNS = (844, 892, 1100, 844)              # the slab's room at a 1,000 px window (the least), from 1,100 on; back again


def _child():
    from PyQt6.QtCore import Qt
    os.environ["QT_QPA_PLATFORM"] = "windows"
    import ctypes                                     # Windows' scale stood in for over this desktop's own
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    system = ctypes.windll.user32.GetDpiForSystem() / 96.0
    os.environ["QT_SCALE_FACTOR"] = f"{float(os.environ['TITLES_SCALE']) / system:.6f}"
    from PyQt6.QtWidgets import QApplication
    app = QApplication(["titles-room"])
    from app.qt import stats_media, strings, style
    from app.qt.stats_parts import px
    out = []
    for size in ("S", "M", "L"):
        for language, names in TITLES.items():
            style.apply(app, "night", size, language)
            section = stats_media.MediaSection("accent")
            section.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
            section.show_figures({"titles": [
                {"key": str(i), "title": name, "status": "current", "kind": "youtube", "episodes": 2, "pct": 100.0,
                 "lines": 100.0, "new": 35.5, "hours": 123.4, "ready": 0, "next_learn": 12, "eps": [40, 31], "cards": 1}
                for i, name in enumerate(names)]})
            section.show()
            table = section.table
            edges = section.width() - section.beside.width()
            for status in ("current", "ready"):               # (Ready with none ready: *next: 12 to learn* under a figure)
                section.filled = None
                section._status(status)
                for room in COLUMNS:
                    section.resize(room + edges, 900)
                    for _ in range(3):
                        app.processEvents()
                    at = f"{size} {language} {status} {room}"
                    widths = [table.columnWidth(c) for c in range(5)]
                    figure, head = table.fontMetrics(), table.header().fontMetrics()
                    if sum(widths) > table.viewport().width():
                        out.append(f"{at}: {widths} in {table.viewport().width()}: a column past the edge")
                    if widths[0] - px(16) < figure.horizontalAdvance(names[0]):
                        out.append(f"{at}: the title column is {widths[0]} px: {names[0]!r} isn't whole")
                    for col in range(1, 5):
                        item = table.topLevelItem(0)
                        said = [item.text(col), item.data(col, stats_media.SUB_ROLE) or ""]
                        lines = table.headerItem().text(col).split("\n")
                        if " ".join(lines) != strings.STATS_COLUMNS[col]:
                            out.append(f"{at}: the heading reads {lines}")
                        if max(figure.horizontalAdvance(x) for x in said) + px(16) > widths[col] or \
                                max(head.horizontalAdvance(x) for x in lines) + px(20) > widths[col]:
                            out.append(f"{at}: column {col} is {widths[col]} px: {said + lines} is cut")
            section.close()
    print("RESULT " + json.dumps([out, app.primaryScreen().devicePixelRatio()]))


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own fonts and scaling (the app's platform)")
@pytest.mark.parametrize("scale", ["1", "1.5"])
def test_every_title_is_named_beside_the_card_and_no_heading_or_figure_is_cut(scale, tmp_path):
    env = dict(os.environ, TITLES_SCALE=scale, QT_QPA_PLATFORM="windows", SURASURA_FREEZE_MOTION="1",
               SURASURA_TEST_ROOT=str(tmp_path), PYTHONIOENCODING="utf-8")
    done = subprocess.run([sys.executable, "-c", "from tests.qt.test_stats_titles_room import _child\n_child()\n"],
                          cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)
    line = next((l for l in done.stdout.splitlines() if l.startswith("RESULT ")), None)
    assert line is not None, done.stdout[-2000:] + done.stderr[-4000:]
    problems, dpr = json.loads(line[len("RESULT "):])
    assert dpr == pytest.approx(float(scale), abs=0.01)
    assert not problems, "\n".join(problems[:20])
