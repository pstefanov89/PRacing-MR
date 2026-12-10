"""Редът на OpenXR слоевете: кога трябва „Оптимизирай“ и какво прави. Регистърът е тестов (conftest)."""
# 10.12: Studio е на английски: очакваните текстове в проверките са преведени (същите съобщения).
import json
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows registry")

from pracing_mr import layer_install as li, layer_order as lo  # noqa: E402


def manifest(folder, name, exts=(), dll=None):
    folder.mkdir(parents=True, exist_ok=True)
    d = {"file_format_version": "1.0.0", "api_layer": {"name": name, "library_path": "x.dll"}}
    if exts:
        d["api_layer"]["instance_extensions"] = [{"name": e, "extension_version": "1"} for e in exts]
    p = folder / f"{dll or name}.json"
    p.write_text(json.dumps(d), encoding="utf-8")
    if dll:
        (folder / f"{dll}.dll").write_bytes(b"MZ")
    return p


def add(hive_name, path, value=0):
    import winreg
    hive, key = li.reg_key(hive_name)
    with winreg.CreateKeyEx(hive, key, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, str(path), 0, winreg.REG_DWORD, value)


def fake_elevate(args):
    """Админ процесът, но върху тестовия „HKLM“."""
    li.register(args[1] if args[0] == "register" else None, *li.reg_key("HKLM"))
    return 0


def setup_like_27_11(tmp_path, monkeypatch):
    """Истинската подредба (27.11, от loader-а): VD, NextLevelFPS, PRACINGLAB в HKLM; OFXRBridge в HKCU."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    add("HKLM", manifest(tmp_path / "vd", "XR_APILAYER_VIRTUALDESKTOP_oculus_compatibility"))
    add("HKLM", manifest(tmp_path / "nl", "XR_APILAYER_NLSG_nextlevelfps"))
    ours = manifest(li.install_dir(), li.LAYER, dll=li.LAYER)
    add("HKLM", ours)
    add("HKCU", manifest(tmp_path / "ofxr", "XR_APILAYER_OFXRBridge", dll="XR_APILAYER_OFXRBridge_manual-1"))
    add("HKCU", manifest(tmp_path / "off", "XR_APILAYER_MBUCCHIA_toolkit"), value=1)     # изключен: не брои
    return ours


def test_frame_generator_below_us_needs_optimization_and_fix_moves_us(tmp_path, monkeypatch):
    setup_like_27_11(tmp_path, monkeypatch)
    names = [l.name for l in lo.chain()]
    assert names == ["XR_APILAYER_VIRTUALDESKTOP_oculus_compatibility", "XR_APILAYER_NLSG_nextlevelfps", li.LAYER,
                     "XR_APILAYER_OFXRBridge"]
    assert lo.needs_optimization(lo.chain()) and lo.best_hive(lo.chain()) == "HKCU"
    calls = []
    st = li.optimize(elevate=lambda a: calls.append(a) or fake_elevate(a))
    assert calls == [["unregister"]]                    # от HKLM се маха (UAC); в HKCU се пише без администратор
    assert [l.name for l in lo.chain()][-2:] == ["XR_APILAYER_OFXRBridge", li.LAYER]
    assert not lo.needs_optimization(lo.chain())
    assert st.installed and "injected" in st.text()
    # ново „Инжектирай“ остава на мястото си (не се връща в HKLM под OFXR)
    src = tmp_path / "build"
    manifest(src, li.LAYER, dll=li.LAYER)
    li.inject(src, elevate=fake_elevate)
    assert not lo.needs_optimization(lo.chain()) and lo.chain()[-1].ours and len(li.status().entries) == 1
    li.remove(elevate=fake_elevate)
    assert not any(l.ours for l in lo.chain())


def test_hand_tracking_provider_must_be_below_us(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    hands = manifest(tmp_path / "ul", "XR_APILAYER_ULTRALEAP_hand_tracking", exts=("XR_EXT_hand_tracking",))
    add("HKLM", hands)
    add("HKLM", manifest(li.install_dir(), li.LAYER, dll=li.LAYER))
    assert lo.needs_optimization(lo.chain())             # ръцете са над нас: разширението не стига до нас
    assert lo.best_hive(lo.chain()) == "HKLM"


def test_fine_orders_and_not_injected(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    add("HKLM", manifest(tmp_path / "ofxr", "XR_APILAYER_OFXRBridge"))
    assert not lo.needs_optimization(lo.chain())         # не е инжектиран: друг бутон
    add("HKLM", manifest(li.install_dir(), li.LAYER, dll=li.LAYER))
    add("HKLM", manifest(tmp_path / "nl", "XR_APILAYER_NLSG_nextlevelfps"))   # панел под нас: без значение
    assert not lo.needs_optimization(lo.chain())
    add("HKCU", manifest(tmp_path / "copy", li.LAYER, dll=li.LAYER))         # две копия на слоя
    assert lo.needs_optimization(lo.chain())


def test_broken_manifest_uses_file_name(tmp_path):
    p = tmp_path / "XR_APILAYER_Something.json"
    p.write_text("{not json", encoding="utf-8")
    assert lo.read_manifest(str(p)) == ("XR_APILAYER_Something", ())
