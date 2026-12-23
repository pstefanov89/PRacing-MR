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
    body = "\n".join(lines) + "\n\n" + release_notes.FOOTER + "\n\n## What's Changed\n* PR by @x in https://github.com/x/y/pull/1\n"
    assert updates.release_notes(body) == tuple(x[2:] for x in lines)
    # граници: само своят раздел; версия без раздел -> празно (и код 1 от скрипта)
    sample = "# C\n\n## 1.1.0\n- b\n\n## 1.0.0\n- a\n  - a2\n\nOlder: see GitHub.\n"
    assert release_notes.section(sample, "1.1.0") == ["- b"]
    assert release_notes.section(sample, "1.0.0") == ["- a", "- a2"]
    assert release_notes.section(sample, "1.0") == [] and release_notes.section(sample, "2.0.0") == []
