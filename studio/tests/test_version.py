from pathlib import Path
import pracing_mr


def test_version_file_matches_package():
    v = (Path(__file__).resolve().parents[2] / "VERSION").read_text().strip()
    assert v == pracing_mr.__version__


def test_changelog_has_this_version():
    """20.12: релийзът взема бележките от CHANGELOG.md (packaging/release_notes.py); без раздел билдът спира."""
    import sys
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
    body = "\n".join(lines) + "\n\n## What's Changed\n* PR by @x in https://github.com/x/y/pull/1\n"
    assert updates.release_notes(body) == tuple(x[2:] for x in lines)
    # граници: само своят раздел; версия без раздел -> празно (и код 1 от скрипта)
    sample = "# C\n\n## 1.1.0\n- b\n\n## 1.0.0\n- a\n  - a2\n\nOlder: see GitHub.\n"
    assert release_notes.section(sample, "1.1.0") == ["- b"]
    assert release_notes.section(sample, "1.0.0") == ["- a", "- a2"]
    assert release_notes.section(sample, "1.0") == [] and release_notes.section(sample, "2.0.0") == []


def test_beta_from_a_pull_request(tmp_path):
    """21.12: бета от отворен PR (release.yml, packaging/beta.py): следващият свободен номер; VERSION и __version__
    заедно; бележките на бетата са тези на версията ѝ (бета без свой раздел в CHANGELOG.md)."""
    import sys
    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "packaging"))
    try:
        import beta
        import release_notes
    finally:
        sys.path.pop(0)
    assert beta.next_beta("0.20.0", []) == "0.20.0-beta.1"
    assert beta.next_beta("0.20.0", ["v0.20.0-beta.1", "v0.20.0-beta.3", "v0.19.0-beta.9", "v0.20.0"]) == \
        "0.20.0-beta.4"
    assert beta.next_beta("0.20.0-beta.2", ["v0.20.0-beta.2"]) == "0.20.0-beta.3"
    assert beta.next_beta("0.20.0", ["v0.20.0-beta.x", "v0.20.01-beta.5"]) == "0.20.0-beta.1"
    (tmp_path / "studio" / "pracing_mr").mkdir(parents=True)
    (tmp_path / "VERSION").write_text("0.20.0\n", encoding="ascii")
    init = tmp_path / "studio" / "pracing_mr" / "__init__.py"
    init.write_text('"""doc"""\n__version__ = "0.20.0"\n', encoding="utf-8")
    beta.set_version("0.20.0-beta.2", tmp_path)
    assert (tmp_path / "VERSION").read_text(encoding="ascii") == "0.20.0-beta.2\n"
    assert init.read_text(encoding="utf-8") == '"""doc"""\n__version__ = "0.20.0-beta.2"\n'
    sample = "## 1.1.0\n- b\n\n## 1.1.0-beta.2\n- only in beta 2\n\n## 1.0.0\n- a\n"
    assert release_notes.section(sample, "1.1.0-beta.1") == ["- b"]                  # своят раздел няма: на версията
    assert release_notes.section(sample, "1.1.0-beta.2") == ["- only in beta 2"]     # свой раздел: той
    assert release_notes.section(sample, "1.2.0-beta.1") == []                       # и версията няма: празно
