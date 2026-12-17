import re
from pathlib import Path

from pracing_mr import settings, shm
from pracing_mr.settings import StudioSettings

ROOT = Path(__file__).resolve().parents[2]


def test_roundtrip_and_defaults(tmp_path):
    path = tmp_path / "studio.json"
    assert StudioSettings.load(path) == StudioSettings()  # липсващ файл -> подразбиране
    s = StudioSettings()
    s.steering.device_name = "FANATEC Wheel"
    s.steering.lock_deg = 1080
    s.model.size_mm = 312
    s.model.path = "C:/модели/волан.glb"
    s.fov = {"crop_top": 40.0}
    s.wheel_visible = False
    s.save(path)
    assert StudioSettings.load(path) == s


def test_tolerates_unknown_and_broken(tmp_path):
    path = tmp_path / "studio.json"
    path.write_text('{"steering": {"lock_deg": 540, "future_field": 1, "invert": true, "center_raw": 3}, '
                    '"model": null}', encoding="utf-8")
    s = StudioSettings.load(path)
    assert s.steering.lock_deg == 540 and s.model == settings.ModelSettings()
    path.write_text("{broken", encoding="utf-8")
    assert StudioSettings.load(path) == StudioSettings()


def test_old_helmet_settings_become_the_field(tmp_path):
    """До 10.12 полето беше в "helmet" (заедно с каската): чете се оттам, каската се губи."""
    path = tmp_path / "studio.json"
    path.write_text('{"helmet": {"mode": "builtin", "width_deg": 40, "crop_top": 41, "color": [1, 2, 3]}}',
                    encoding="utf-8")
    f = StudioSettings.load(path).fov_settings()
    assert (f.crop_top, f.crop_out, f.color) == (41, 50, (1, 2, 3))


def test_shm_name_matches_cpp_header():
    header = (ROOT / "layer" / "include" / "pracing" / "shm_layout.h").read_text(encoding="utf-8")
    assert re.search(r'kShmName = L"([^"]+)"', header).group(1) == shm.SHM_NAME
    assert re.search(r"kObjWheel = (\d+);", header).group(1) == str(shm.OBJ_WHEEL)
    assert re.search(r"kObjHands = (\d+);", header).group(1) == str(shm.OBJ_HANDS)


def test_paths_under_localappdata(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert settings.wheel_obj_path() == tmp_path / "PRacing-MR" / "wheel.obj"
    assert settings.wheel_pose_path().name == "wheel_pose.ini"
