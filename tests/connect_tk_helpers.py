"""Shared by Connect's switch suites: settings.json's place, its contents and its bytes in the test root (the Tk
pieces that stood here went with the 2.x windows, lean 1)."""
import json
import os


def settings_path():
    return os.path.join(os.environ["SURASURA_TEST_ROOT"], "settings.json")


def read_settings():
    with open(settings_path(), encoding="utf-8") as f:
        return json.load(f)


def settings_bytes():
    with open(settings_path(), "rb") as f:
        return f.read()
