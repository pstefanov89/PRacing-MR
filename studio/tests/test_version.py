import os
import subprocess
import sys
from pathlib import Path

import pytest

import pracing_mr


def test_version_file_matches_package():
    v = (Path(__file__).resolve().parents[2] / "VERSION").read_text().strip()
    assert v == pracing_mr.__version__


def test_changelog_has_this_version():
    """20.12: релийзът взема бележките от CHANGELOG.md (packaging/release_notes.py); без раздел билдът спира."""
    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "packaging"))
    try:
        import release_notes
    finally:
        sys.path.pop(0)
    from pracing_mr import updates
    text = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    lines = release_notes.section(text, pracing_mr.__version__)
    assert lines and all(x.startswith("- ") for x in lines)
    # каквото release.yml слага в релийза, Studio го чете обратно същото (с бележките на GitHub след него)
    body = "\n".join(lines) + "\n\n" + release_notes.FOOTER + "\n\n## What's Changed\n* PR by @x in https://github.com/x/y/pull/1\n"
    assert updates.release_notes(body) == tuple(x[2:] for x in lines)
    # граници: само своят раздел; версия без раздел -> празно (и код 1 от скрипта)
    sample = "# C\n\n## 1.1.0\n- b\n\n## 1.0.0\n- a\n  - a2\n\nOlder: see GitHub.\n"
    assert release_notes.section(sample, "1.1.0") == ["- b"]
    assert release_notes.section(sample, "1.0.0") == ["- a", "- a2"]
    assert release_notes.section(sample, "1.0") == [] and release_notes.section(sample, "2.0.0") == []


# --- 24.12: номерът се избира при merge (packaging/next_version.py, changes/) ---

@pytest.fixture
def nv():
    root = str(Path(__file__).resolve().parents[2] / "packaging")
    sys.path.insert(0, root)
    try:
        import next_version
    finally:
        sys.path.remove(root)
    return next_version


@pytest.fixture
def repo(tmp_path):
    """Малко репо като нашето, с пусната v0.19.1. merge(файл, текст) = мърджнат PR; git(...) = команда."""
    def git(*args):
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=tmp_path, check=True,
                       capture_output=True, env=env)

    def merge(name, text):
        (tmp_path / "changes").mkdir(exist_ok=True)
        (tmp_path / "changes" / name).write_text(text, encoding="utf-8")
        git("add", "-A")
        git("commit", "-m", name)

    (tmp_path / "studio" / "pracing_mr").mkdir(parents=True)
    (tmp_path / "studio" / "pracing_mr" / "__init__.py").write_text('__version__ = "0.19.1"\n', encoding="utf-8")
    (tmp_path / "VERSION").write_text("0.19.1\n", encoding="ascii")
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n\nText.\n\n## 0.19.1\n\n- old\n", encoding="utf-8")
    git("init", "-b", "main")
    merge("README.md", "how to\n")
    git("tag", "v0.19.1")
    return tmp_path, git, merge


def test_versions_go_up_in_the_order_of_merging(nv, repo):
    root, git, merge = repo
    assert nv.plan(root) == {"version": "0.19.1", "since": "v0.19.1", "changes": "0"}  # PR само с текст: без версия
    seen = []
    for name, text in [("fps.md", "feature\n- Panel\n"), ("tile.md", "fix\n- Faster\n"), ("gloves.md", "feature\n- G\n")]:
        merge(name, text)
        p = nv.plan(root)
        assert p["changes"] == "1"  # вече пуснатите файлове не се броят пак
        git("tag", "v" + p["version"])
        seen.append(p["version"])
    assert seen == ["0.20.0", "0.20.1", "0.21.0"]


def test_two_merges_in_one_release_take_the_bigger_step(nv, repo):
    from pracing_mr import updates
    root, git, merge = repo
    merge("a-fix.md", "fix\n- Fixed\n")
    merge("b-new.md", "feature\n- New one\n- New two\n")
    git("tag", "v0.20.0-beta.3")  # бета не е пусната версия
    p = nv.plan(root)
    assert p == {"version": "0.20.0", "since": "v0.19.1", "changes": "2"}
    nv.stamp(p["version"], p["since"], root)
    assert (root / "VERSION").read_text(encoding="ascii") == "0.20.0\n"
    assert '__version__ = "0.20.0"' in (root / "studio" / "pracing_mr" / "__init__.py").read_text(encoding="utf-8")
    log = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    assert log == "# Changelog\n\nText.\n\n## 0.20.0\n\n- New one\n- New two\n- Fixed\n\n## 0.19.1\n\n- old\n"
    from importlib import import_module
    sys.path.insert(0, str(Path(nv.__file__).parent))
    try:
        release_notes = import_module("release_notes")
    finally:
        sys.path.pop(0)
    assert updates.release_notes("\n".join(release_notes.section(log, "0.20.0"))) == ("New one", "New two", "Fixed")


def test_deleting_or_editing_released_files_releases_nothing(nv, repo):
    root, git, merge = repo
    merge("a.md", "feature\n- A\n")
    git("tag", "v0.20.0")
    merge("a.md", "feature\n- A, better words\n")
    assert nv.plan(root)["changes"] == "0"
    (root / "changes" / "a.md").unlink()
    git("add", "-A")
    git("commit", "-m", "clean")
    assert nv.plan(root)["changes"] == "0"


@pytest.mark.parametrize("text", ["", "- no step\n", "feature\n", "Feature: x\n- a\n", "fix\nplain text\n"])
def test_broken_change_file_stops_the_pull_request(nv, repo, text):
    root, _git, merge = repo
    merge("bad.md", text)
    with pytest.raises(nv.ChangeError, match="changes/bad.md"):
        nv.plan(root)


def test_bump_and_last_release(nv):
    assert [nv.bump("v0.19.1", s) for s in ("fix", "feature", "major")] == ["0.19.2", "0.20.0", "1.0.0"]
    # 0.9 < 0.10: по числа, не по азбука
    assert nv.last_release(["v0.9.0", "v0.10.0", "v0.11.0-beta.1", "other", "v1"]) == "v0.10.0"
    with pytest.raises(nv.ChangeError):
        nv.last_release([])


def test_change_files_in_this_branch_are_valid(nv):
    # всеки файл в changes/ на този клон: грешка се вижда в тестовете, преди GitHub
    folder = Path(__file__).resolve().parents[2] / "changes"
    for p in folder.glob("*.md"):
        if p.name != "README.md":
            nv.parse_change(p.read_text(encoding="utf-8"), p.name)


def test_beta_of_an_open_pull_request(nv, repo):
    # 21.12: бета от отворен PR; 24.12: от версията, която PR-ът би получил сега
    root, git, merge = repo
    assert nv.plan(root, beta=True)["changes"] == "0"  # без файл в changes/: release.yml спира с грешка
    merge("a.md", "feature\n- A\n")
    assert nv.plan(root, beta=True)["version"] == "0.20.0-beta.1"
    for tag in ("v0.20.0-beta.1", "v0.20.0-beta.3", "v0.19.2-beta.9", "v0.20.0-beta.x"):
        git("tag", tag)
    p = nv.plan(root, beta=True)
    assert p["version"] == "0.20.0-beta.4" and p["since"] == "v0.19.1"
    nv.stamp(p["version"], p["since"], root)
    assert (root / "VERSION").read_text(encoding="ascii") == "0.20.0-beta.4\n"
    assert "## 0.20.0-beta.4\n\n- A\n" in (root / "CHANGELOG.md").read_text(encoding="utf-8")
    assert nv.plan(root)["version"] == "0.20.0"  # истинската версия след merge
