"""24.12: тестовите версии на отворените PR-и: от отговора на GitHub до бутона „Install“."""
import os
import time

import pytest

from pracing_mr import updates


def raw(tag, version, title="", pre=True, body="- New thing\n\nTest build of pull request.\n", url=None):
    name = f"PRacingStudio-{version}-setup.exe"
    return {"tag_name": tag, "name": title, "prerelease": pre, "html_url": f"https://gh/{tag}", "body": body,
            "assets": [{"name": name, "size": 5, "created_at": "2026-12-24T21:55:01Z", "digest": "sha256:ab",
                        "browser_download_url": url or f"{updates.DOWNLOAD_PREFIX}{tag}/{name}"}]}


RELS = [raw("test-pr-13", "0.20.0-pr.13.140", "Test build #13: Follow my hands"),
        raw("test-pr-21", "0.20.0-pr.21.143", "Test build #21: Gloves"),
        raw("v0.19.1", "0.19.1", pre=False), raw("v0.18.0", "0.18.0", pre=False), raw("v0.20.0-beta.1", "0.20.0-beta.1")]


def test_list_and_official():
    b = updates.test_builds(RELS)
    assert [(x.number, x.title, x.built) for x in b] == [(21, "Gloves", "2026-12-24 21:55"),
                                                         (13, "Follow my hands", "2026-12-24 21:55")]
    assert b[0].release.version == "0.20.0-pr.21.143" and b[0].release.notes == (("0.20.0-pr.21.143", ("New thing",)),)
    assert updates.official(RELS).version == "0.19.1"  # не бетата и не тестовите
    # чужд адрес, инсталатор на друг PR, без инсталатор: не са в списъка
    bad = [raw("test-pr-5", "0.20.0-pr.5.1", url="https://evil/x.exe"), raw("test-pr-6", "0.20.0-pr.7.1"),
           {"tag_name": "test-pr-8", "prerelease": True}, None]
    assert updates.test_builds(bad) == [] and updates.official([]) is None


def test_never_offered_by_itself_and_the_release_replaces_it():
    k = updates.version_key
    assert k("0.19.1") < k("0.20.0-pr.21.143") < k("0.20.0-beta.1") < k("0.20.0")
    # ни в бета програмата: тагът test-pr-21 не е версия
    assert updates.newest(RELS[:3], "0.19.1", beta=True) is None
    # от тестова версия: 0.19.1 не е „нова“, а 0.20.0 е (и от друг PR)
    assert updates.newest(RELS, "0.20.0-pr.21.143") is None
    assert updates.newest([raw("v0.20.0", "0.20.0", pre=False)], "0.20.0-pr.21.143").version == "0.20.0"
    assert updates.test_number("0.20.0-pr.21.143") == 21
    assert updates.test_number("0.20.0") is None and updates.test_number("0.20.0-beta.1") is None


@pytest.fixture
def dialog():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from pracing_mr.test_builds_dialog import TestBuildsDialog
    app = QApplication.instance() or QApplication([])
    made = []

    def make(current, fetch=lambda: RELS, can=True):
        d = TestBuildsDialog(None, current, can, fetch)
        made.append(d)
        end = time.time() + 5
        while d._timer.isActive() and time.time() < end:
            app.processEvents()
            time.sleep(0.01)
        assert not d._timer.isActive()
        return d
    yield make
    for d in made:
        d.close()


def test_pick_from_the_list(dialog):
    d = dialog("0.19.1")
    assert {n: b.text() for n, b in d.buttons.items()} == {0: "Installed", 21: "Install", 13: "Install"}
    got = []
    d.install_requested.connect(got.append)
    d.buttons[21].click()
    assert got[0].version == "0.20.0-pr.21.143" and got[0].installer_url.endswith("0.20.0-pr.21.143-setup.exe")


def test_go_back_and_newer_build_of_the_same(dialog):
    d = dialog("0.20.0-pr.21.120")  # по-стар билд на #21
    assert {n: b.text() for n, b in d.buttons.items()} == {0: "Go back", 21: "Update", 13: "Install"}
    got = []
    d.install_requested.connect(got.append)
    d.buttons[0].click()
    assert got[0].version == "0.19.1" and not got[0].beta
    assert not dialog("0.20.0-pr.21.143").buttons[21].isEnabled()  # точно този е инсталиран
    assert dialog("0.19.1", can=False).buttons[13].text() == "Download"  # портабъл: страницата


def test_newer_official_opens_whats_new(dialog):
    """27.12 (потребителят): пишеше, че има официална версия, а бутонът беше сив."""
    for can in (True, False):       # и копие, което не се обновява само: прозорчето казва какво да се направи
        d, got, installed = dialog("0.18.0", can=can), [], []
        d.notes_requested.connect(got.append)
        d.install_requested.connect(installed.append)
        assert d.buttons[0].text() == "What's new" and d.buttons[0].isEnabled()
        d.buttons[0].click()
        assert [r.version for r in got] == ["0.19.1"] and not installed and not d.isVisible()
    assert not dialog("0.19.2").buttons[0].isEnabled()      # по-стара официална не се предлага


def test_no_internet_says_so(dialog):
    def fail():
        raise OSError("offline")
    d = dialog("0.19.1", fetch=fail)
    assert "Could not load" in d.status.text() and not d.buttons
