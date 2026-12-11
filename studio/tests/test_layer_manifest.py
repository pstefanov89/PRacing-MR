"""Манифестът на OpenXR слоя трябва да съвпада с името в CMake и в layer.cpp."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NAME = "XR_APILAYER_PRACINGLAB"


def test_manifest_fields():
    data = json.loads((ROOT / "layer" / "manifest" / f"{NAME}.json").read_text(encoding="utf-8"))
    assert data["file_format_version"] == "1.0.0"
    layer = data["api_layer"]
    assert layer["name"] == NAME
    assert layer["library_path"] == f"./{NAME}.dll"
    assert re.fullmatch(r"\d+\.\d+", layer["api_version"])
    # Без disable_environment implicit слой не може да се изключи при проблем в игра.
    assert layer["disable_environment"] == f"DISABLE_{NAME}"


def test_name_matches_sources():
    cmake = (ROOT / "layer" / "CMakeLists.txt").read_text(encoding="utf-8")
    assert f"set(LAYER_NAME {NAME})" in cmake
    cpp = (ROOT / "layer" / "src" / "layer.cpp").read_text(encoding="utf-8")
    assert f'kLayerName = "{NAME}"' in cpp
    ps1 = (ROOT / "layer" / "tools" / "install_layer.ps1").read_bytes()
    assert NAME.encode() in ps1
    ps1.decode("ascii")  # Windows PowerShell 5.1 чупи не-ASCII без BOM


def test_studio_installer_uses_same_name():
    import sys
    sys.path.insert(0, str(ROOT / "studio"))
    from pracing_mr import layer_install
    assert layer_install.LAYER == NAME
