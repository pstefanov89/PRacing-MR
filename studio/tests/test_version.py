from pathlib import Path
import wheelxr


def test_version_file_matches_package():
    v = (Path(__file__).resolve().parents[2] / "VERSION").read_text().strip()
    assert v == wheelxr.__version__
