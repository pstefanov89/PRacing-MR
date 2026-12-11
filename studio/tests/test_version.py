from pathlib import Path
import pracing_mr


def test_version_file_matches_package():
    v = (Path(__file__).resolve().parents[2] / "VERSION").read_text().strip()
    assert v == pracing_mr.__version__
