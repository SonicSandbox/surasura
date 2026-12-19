"""BETA-CHANNEL: the 🧪 Test versions tick and the 🔥 preview feed, as the update check reads them.

A fake GitHub answers by URL (no request leaves the machine); a fake feed is a release folder built by the packager's
own function and signed with a test preview key. What must hold:
- tick off: exactly today's read (`releases/latest`), never the list;
- tick on: the list's newest non-draft release, pre-release or not; a pre-release is a "beta"; the list failing falls
  back to today's read;
- the feed: read only while SURASURA_PREVIEW_FEED names a folder (a release build too), only when signed by a preview
  key (never the release key: a preview can't pass for a release, nor a release for a preview), only once every part
  it names is there whole (Syncthing may bring update.json first).
"""
import hashlib
import json
import os

import pytest

import package_app
from app import build_info
from app import ed25519
from app import update_checker as uc

REPO = "SonicSandbox/surasura"
LATEST = uc._LATEST_RELEASE_API.format(repo=REPO)
LIST = uc._LIST_RELEASES_API.format(repo=REPO)
PREVIEW_SEED = hashlib.sha256("スラスラ preview key (tests only)".encode("utf-8")).digest()
RELEASE_SEED = hashlib.sha256("スラスラ release key (tests only)".encode("utf-8")).digest()


def _release(version, prerelease=False, draft=False):
    tag = f"v{version}"
    base = f"https://github.com/{REPO}/releases/download/{tag}"
    return {"tag_name": tag, "html_url": f"https://github.com/{REPO}/releases/tag/{tag}", "prerelease": prerelease,
            "draft": draft, "assets": [{"name": "update.json", "browser_download_url": f"{base}/update.json"}]}


def _manifest(version, formats=None):
    m = {"version": version, "update_type": "full", "format": 1}
    if formats is not None:
        m["data_formats"] = formats
    return json.dumps(m)


class _Answers(dict):
    """The fake GitHub's answers, and the URLs asked, in order (`asked`)."""


@pytest.fixture
def github(monkeypatch):
    """-> answers: {url: answer} (a dict / list = JSON, a str = text, an Exception = raised); `asked` lists the URLs."""
    answers, asked = _Answers(), []

    def answer(url, *_a, **_k):
        asked.append(url)
        value = answers.get(url)
        if isinstance(value, Exception):
            raise value
        return value

    monkeypatch.setattr(uc, "_http_json", answer)
    monkeypatch.setattr(uc, "_http_text", answer)
    monkeypatch.delenv(uc.UPDATE_SOURCE_ENV, raising=False)
    monkeypatch.delenv(uc.PREVIEW_FEED_ENV, raising=False)
    monkeypatch.setattr(uc, "_keep_telemetry_url", lambda value: None)
    answers.asked = asked
    return answers


@pytest.fixture
def gh(github):
    return github


def _serve(gh, *releases, manifests=None):
    gh[LIST] = [r for r in releases]
    stable = [r for r in releases if not r["prerelease"] and not r["draft"]]
    if stable:
        gh[LATEST] = max(stable, key=lambda r: uc.parse_version(r["tag_name"]))
    for r in releases:
        v = uc.version_string(r["tag_name"])
        gh[r["assets"][0]["browser_download_url"]] = (manifests or {}).get(v, _manifest(v))


# --- the tick -------------------------------------------------------------------------------------------------------

def test_tick_off_reads_only_releases_latest_as_today(gh):
    # Without the tick nothing changes: one read of releases/latest, never the list, and the stable wins.
    _serve(gh, _release("3.0.30", prerelease=True), _release("3.0.29"))
    info = uc.get_update_info()
    assert info.version == "3.0.29" and info.channel == "stable"
    assert LIST not in gh.asked


def test_tick_on_takes_the_newest_pre_release_as_a_beta(gh):
    _serve(gh, _release("3.0.31", prerelease=True), _release("3.0.30", prerelease=True), _release("3.0.29"))
    info = uc.get_update_info(test_versions=True)
    assert info.version == "3.0.31" and info.channel == "beta"
    assert LATEST not in gh.asked                       # one request: the list


def test_tick_on_a_beta_older_than_stable_is_never_offered_over_it(gh):
    # 3.0.30's beta never promoted, 3.0.31 stable since: the stable is the newest — the order of the list doesn't matter.
    _serve(gh, _release("3.0.30", prerelease=True), _release("3.0.31"), _release("3.0.29"))
    info = uc.get_update_info(test_versions=True)
    assert info.version == "3.0.31" and info.channel == "stable"


def test_tick_on_skips_drafts_and_tags_without_a_version(gh):
    junk = _release("3.0.99", draft=True)
    weird = dict(_release("3.0.40", prerelease=True), tag_name="nightly")
    _serve(gh, junk, weird, _release("3.0.30", prerelease=True), _release("3.0.29"))
    gh[LIST] = [junk, weird, "not a release", gh[LIST][2], gh[LIST][3]]
    info = uc.get_update_info(test_versions=True)
    assert info.version == "3.0.30" and info.channel == "beta"


def test_tick_on_the_list_failing_falls_back_to_todays_read(gh):
    import urllib.error
    _serve(gh, _release("3.0.30", prerelease=True), _release("3.0.29"))
    gh[LIST] = urllib.error.URLError("offline")
    info = uc.get_update_info(test_versions=True)
    assert info.version == "3.0.29" and info.channel == "stable"
    assert gh.asked[:2] == [LIST, LATEST]


def test_tick_on_an_empty_list_falls_back_to_todays_read(gh):
    _serve(gh, _release("3.0.29"))
    gh[LIST] = []
    assert uc.get_update_info(test_versions=True).version == "3.0.29"


def test_the_release_carries_its_data_formats(gh):
    formats = {"library_store": 3, "word_store": 46}
    _serve(gh, _release("3.0.30", prerelease=True), _release("3.0.29"),
           manifests={"3.0.30": _manifest("3.0.30", formats)})
    assert uc.get_update_info(test_versions=True).data_formats == formats
    assert uc.get_update_info().data_formats is None            # 3.0.29's manifest carried none


# --- the preview feed -----------------------------------------------------------------------------------------------

def _program(root, version):
    files = {"Surasura.exe": f"MZ window {version}".encode(), "_internal/base_library.zip": b"PK stdlib",
             "_internal/templates/journey/page.html": "<title>旅</title>\n".encode("utf-8")}
    for rel, data in files.items():
        p = root.joinpath(*rel.split("/"))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)


@pytest.fixture
def feed(tmp_path, monkeypatch):
    """-> make(version, seed): a feed folder built and signed as the preview cut does; the env pointing at it, the
    preview key trusted."""
    monkeypatch.setattr(uc, "PREVIEW_KEYS", (ed25519.public_key(PREVIEW_SEED),))
    monkeypatch.setattr(uc, "PUBLIC_KEYS", (ed25519.public_key(RELEASE_SEED),))

    def make(version="3.0.29.1", seed=PREVIEW_SEED):
        final = tmp_path / f"dist-{version}" / "Surasura"
        final.mkdir(parents=True)
        _program(final, version)
        out = tmp_path / "feed"
        out.mkdir(exist_ok=True)
        (tmp_path / "key.hex").write_text(seed.hex() + "\n", encoding="ascii")
        monkeypatch.setenv(package_app.SIGNING_KEY_ENV, str(tmp_path / "key.hex"))
        package_app._build_release(str(final), version, package_app.load_build_config(), out_dir=str(out))
        monkeypatch.setenv(uc.PREVIEW_FEED_ENV, str(out))
        return out
    return make


def test_a_signed_preview_feed_is_read_in_a_release_build(feed, monkeypatch):
    out = feed()
    monkeypatch.setattr(build_info, "RELEASE_BUILD", True)      # an installed program is a release build
    info = uc.preview_info()
    assert info.version == "3.0.29.1" and info.channel == "preview"
    assert info.signed and info.package is not None
    assert uc.classify_update("3.0.29", info) == "APP"
    assert info.notes_url.startswith("file:")


def test_no_preview_without_the_switch_or_with_its_folder_missing(feed, monkeypatch, tmp_path):
    feed()
    monkeypatch.delenv(uc.PREVIEW_FEED_ENV)
    assert uc.preview_info() is None
    monkeypatch.setenv(uc.PREVIEW_FEED_ENV, str(tmp_path / "gone"))
    assert uc.preview_info() is None                            # missing: nothing offered, nothing raised


def test_a_feed_signed_by_the_release_key_or_unsigned_is_not_a_preview(feed, tmp_path):
    out = feed(seed=RELEASE_SEED)
    assert uc.preview_info() is None
    (out / uc.SIGNATURE_ASSET).unlink()
    assert uc.preview_info() is None


def test_a_preview_key_never_signs_a_github_release(gh, feed, monkeypatch):
    # The preview key is trusted from the feed only: a manifest signed with it, served by GitHub, is told only (FULL).
    out = feed()
    monkeypatch.delenv(uc.PREVIEW_FEED_ENV)
    rel = _release("3.0.30", prerelease=True)
    base = f"https://github.com/{REPO}/releases/download/v3.0.30"
    rel["assets"] = [{"name": n, "browser_download_url": f"{base}/{n}"} for n in os.listdir(out)]
    gh[LIST] = [rel]
    raw = (out / "update.json").read_text(encoding="utf-8")
    gh[f"{base}/update.json"] = raw
    monkeypatch.setattr(uc, "_read_bytes", lambda url, **k: (out / uc.SIGNATURE_ASSET).read_bytes())
    info = uc.get_update_info(test_versions=True)
    assert info.version == "3.0.29.1" and not info.signed
    assert uc.classify_update("3.0.29", info) == "FULL"


def test_a_half_synced_feed_waits_for_its_parts(feed):
    # Syncthing can bring update.json before a part: a part missing, or still short, is not offered yet.
    out = feed()
    part = next(p for p in out.iterdir() if p.name.startswith("surasura_part_"))
    data = part.read_bytes()
    part.write_bytes(data[:-1])
    assert uc.preview_info() is None
    part.unlink()
    assert uc.preview_info() is None
    part.write_bytes(data)
    assert uc.preview_info().version == "3.0.29.1"


def test_the_packager_writes_the_trees_data_formats_into_the_signed_manifest(feed):
    # The guard's half on the release side: update.json names the formats, under the signature.
    from app import data_formats
    out = feed()
    manifest = json.loads((out / "update.json").read_text(encoding="utf-8"))
    assert manifest["data_formats"] == data_formats.from_source(data_formats._read_here)
    assert uc.preview_info().data_formats == manifest["data_formats"]


def test_the_freeze_records_the_data_formats_in_build_info(monkeypatch, tmp_path):
    # A frozen program reads its own numbers from build_info (no source inside it); put back exactly after.
    from app import data_formats
    info = tmp_path / "build_info.py"
    info.write_bytes(b'RELEASE_BUILD = False\nBUILD_ID = None\n')
    monkeypatch.setattr(package_app, "BUILD_INFO", str(info))
    with package_app._release_flag(True, "20261218T000000Z-abcd", None):
        text = info.read_text(encoding="utf-8")
    assert f"DATA_FORMATS = {data_formats.from_source(data_formats._read_here)!r}" in text
    assert info.read_bytes() == b'RELEASE_BUILD = False\nBUILD_ID = None\n'


# --- the 🧪 tick's own rule (settings_manager) -------------------------------------------------------------------- #
@pytest.mark.parametrize("settings, on", [
    ({}, False),                                                         # off by default
    ({"update_test_versions": True}, True),
    ({"update_test_versions": True, "update_check_enabled": False}, False),   # the check off: nothing asked at all
    ({"update_test_versions": 1}, False),                                 # only True turns it on
    (None, False),
])
def test_test_versions_is_on_only_with_the_check_on(settings, on):
    from app import settings_manager
    assert settings_manager.update_test_versions_on(settings) is on
    assert settings_manager.get_default_settings()["update_test_versions"] is False
