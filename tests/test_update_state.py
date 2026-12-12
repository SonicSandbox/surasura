"""S1.1-2: nothing automatic writes settings.json — a failed update's note lives in the install's own local folder.

2.4.0 recorded a failed in-app update (`failed_update_version`, the loop-breaker that turns that version into a manual
download) through the dashboard's full save of settings.json. From 2.5 it goes to
`get_local_data_path()/update_state.json`, written atomically; an old key 2.4.0 may leave in settings.json is honoured
(read, never written back) and the dashboard's next save drops it. `skipped_version` stays in settings.json: the
user's own *Skip* click writes it.

The real dashboard on a settings.json in the test root; a Japanese version-free install name is the test root's."""


from app import settings_manager
from app import updater


def test_the_failed_version_is_no_longer_a_setting():
    assert "failed_update_version" not in settings_manager.get_default_settings()


def test_an_unwritable_state_never_raises(monkeypatch, tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setattr(updater, "update_state_path", lambda: str(blocker / "update_state.json"))
    assert updater.record_failed_version("2.5.1") is False
    assert updater.failed_version({}) == ""

