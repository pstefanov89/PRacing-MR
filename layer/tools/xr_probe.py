"""Spike 0: какво предлага активният OpenXR runtime (напр. VDXR)?

Говори директно с openxr_loader.dll през ctypes, без `import xr`
(пакетът pyopenxr зарежда допълнителна DLL, която на някои машини не се зарежда).
Loader-ът се взима от инсталиран pyopenxr (без да го импортира) или от PATH.

Пусни при стартиран Virtual Desktop Streamer, свързан хедсет и избран VDXR:
    python layer/tools/xr_probe.py
Отчетът се записва в layer/tools/xr_probe_report.txt.
"""
import ctypes
import importlib.util
import os
import sys
from ctypes import (POINTER, Structure, byref, c_char, c_char_p, c_int32, c_uint32,
                    c_uint64, c_void_p, sizeof)
from pathlib import Path

REPORT = Path(__file__).with_name("xr_probe_report.txt")
lines = []

XR_TYPE_API_LAYER_PROPERTIES = 1
XR_TYPE_EXTENSION_PROPERTIES = 2
XR_TYPE_INSTANCE_CREATE_INFO = 3
XR_TYPE_INSTANCE_PROPERTIES = 32
API_VERSION_1_0_0 = 1 << 48  # XR_MAKE_VERSION(1, 0, 0)


class ExtensionProperties(Structure):
    _fields_ = [("type", c_uint32), ("next", c_void_p),
                ("extensionName", c_char * 128), ("extensionVersion", c_uint32)]


class ApiLayerProperties(Structure):
    _fields_ = [("type", c_uint32), ("next", c_void_p),
                ("layerName", c_char * 256), ("specVersion", c_uint64),
                ("layerVersion", c_uint32), ("description", c_char * 256)]


class ApplicationInfo(Structure):
    _fields_ = [("applicationName", c_char * 128), ("applicationVersion", c_uint32),
                ("engineName", c_char * 128), ("engineVersion", c_uint32),
                ("apiVersion", c_uint64)]


class InstanceCreateInfo(Structure):
    _fields_ = [("type", c_uint32), ("next", c_void_p), ("createFlags", c_uint64),
                ("applicationInfo", ApplicationInfo),
                ("enabledApiLayerCount", c_uint32), ("enabledApiLayerNames", POINTER(c_char_p)),
                ("enabledExtensionCount", c_uint32), ("enabledExtensionNames", POINTER(c_char_p))]


class InstanceProperties(Structure):
    _fields_ = [("type", c_uint32), ("next", c_void_p),
                ("runtimeVersion", c_uint64), ("runtimeName", c_char * 128)]


def out(s=""):
    print(s)
    lines.append(str(s))


def save():
    REPORT.write_text("\n".join(lines), encoding="utf-8")


def find_loader():
    spec = importlib.util.find_spec("xr")  # не изпълнява пакета
    if spec and spec.submodule_search_locations:
        for base in spec.submodule_search_locations:
            p = Path(base) / "library" / "windows_x86_64" / "openxr_loader.dll"
            if p.exists():
                return str(p)
            p = Path(base) / "library" / "openxr_loader.dll"
            if p.exists():
                return str(p)
    for d in os.environ.get("PATH", "").split(os.pathsep):
        p = Path(d) / "openxr_loader.dll"
        if p.exists():
            return str(p)
    return None


def two_call(fn, make, first_args):
    """OpenXR двустъпково извикване: брой, после данни."""
    count = c_uint32(0)
    r = fn(*first_args, 0, byref(count), None)
    if r < 0:
        raise RuntimeError(f"XrResult {r}")
    arr = (make * count.value)()
    for a in arr:
        a.type = {ExtensionProperties: XR_TYPE_EXTENSION_PROPERTIES,
                  ApiLayerProperties: XR_TYPE_API_LAYER_PROPERTIES}[make]
    r = fn(*first_args, count.value, byref(count), arr)
    if r < 0:
        raise RuntimeError(f"XrResult {r}")
    return list(arr)[: count.value]


class SystemGetInfo(Structure):
    _fields_ = [("type", c_uint32), ("next", c_void_p), ("formFactor", c_uint32)]


BLEND_NAMES = {1: "OPAQUE", 2: "ADDITIVE", 3: "ALPHA_BLEND"}


def probe_blend_modes(lib, inst):
    """Режимите на смесване с околната среда: ALPHA_BLEND = пасстру там, където кадърът е прозрачен."""
    get_system = lib.xrGetSystem
    get_system.restype = c_int32
    get_system.argtypes = [c_uint64, POINTER(SystemGetInfo), POINTER(c_uint64)]
    info = SystemGetInfo(4, None, 1)  # XR_TYPE_SYSTEM_GET_INFO, HEAD_MOUNTED_DISPLAY
    system = c_uint64(0)
    r = get_system(inst, byref(info), byref(system))
    if r < 0:
        out(f"\nxrGetSystem: XrResult {r} (хедсетът свързан ли е?)")
        return
    enum = lib.xrEnumerateEnvironmentBlendModes
    enum.restype = c_int32
    enum.argtypes = [c_uint64, c_uint64, c_uint32, c_uint32, POINTER(c_uint32), c_void_p]
    count = c_uint32(0)
    stereo = 2  # XR_VIEW_CONFIGURATION_TYPE_PRIMARY_STEREO
    r = enum(inst, system, stereo, 0, byref(count), None)
    modes = (c_uint32 * max(1, count.value))()
    if r >= 0:
        r = enum(inst, system, stereo, count.value, byref(count), modes)
    if r < 0:
        out(f"\nxrEnumerateEnvironmentBlendModes: XrResult {r}")
        return
    names = [BLEND_NAMES.get(m, str(m)) for m in list(modes)[: count.value]]
    out(f"\nEnvironment blend modes: {', '.join(names)}")
    out(f">>> ALPHA_BLEND: {'ДА' if 'ALPHA_BLEND' in names else 'НЕ'}")


def main():
    out(f"Python {sys.version.split()[0]} ({sys.executable})")
    path = find_loader()
    if not path:
        out("Не намерих openxr_loader.dll. Инсталирай: pip install pyopenxr")
        save()
        return 1
    out(f"Loader: {path}")
    lib = ctypes.CDLL(path)

    enum_ext = lib.xrEnumerateInstanceExtensionProperties
    enum_ext.restype = c_int32
    enum_ext.argtypes = [c_char_p, c_uint32, POINTER(c_uint32), c_void_p]
    enum_layers = lib.xrEnumerateApiLayerProperties
    enum_layers.restype = c_int32
    enum_layers.argtypes = [c_uint32, POINTER(c_uint32), c_void_p]

    try:
        exts = sorted(e.extensionName.decode() for e in two_call(enum_ext, ExtensionProperties, (None,)))
    except Exception as e:  # noqa: BLE001
        out(f"FAIL enumerate extensions: {e}")
        out("Вероятно няма активен OpenXR runtime. Стартирай Virtual Desktop Streamer.")
        save()
        return 2
    try:
        layers = sorted(l.layerName.decode() for l in two_call(enum_layers, ApiLayerProperties, ()))
    except Exception as e:  # noqa: BLE001
        layers = [f"(грешка: {e})"]

    out(f"\nExtensions ({len(exts)}):")
    for e in exts:
        out("  " + e)
    out(f"\nAPI layers ({len(layers)}):")
    for l in layers:
        out("  " + l)

    keys = ("passthrough", "spatial_entity", "anchor", "triangle_mesh", "composition_layer",
            "hand_tracking", "scene", "depth", "foveation")
    out("\nОт интерес за нас:")
    for e in [e for e in exts if any(k in e for k in keys)] or ["(нито едно)"]:
        out("  " + e)
    out(f"\n>>> XR_FB_passthrough: {'ДА' if 'XR_FB_passthrough' in exts else 'НЕ'}")

    # Истинско създаване на инстанция с наличните интересни разширения
    want = [e for e in ("XR_FB_passthrough", "XR_FB_triangle_mesh", "XR_FB_spatial_entity") if e in exts]
    names = (c_char_p * max(1, len(want)))(*[w.encode() for w in want])
    info = InstanceCreateInfo()
    info.type = XR_TYPE_INSTANCE_CREATE_INFO
    info.applicationInfo.applicationName = b"pracing_mr_probe"
    info.applicationInfo.applicationVersion = 1
    info.applicationInfo.engineName = b"none"
    info.applicationInfo.engineVersion = 1
    info.applicationInfo.apiVersion = API_VERSION_1_0_0
    info.enabledExtensionCount = len(want)
    info.enabledExtensionNames = names

    create = lib.xrCreateInstance
    create.restype = c_int32
    create.argtypes = [POINTER(InstanceCreateInfo), POINTER(c_uint64)]
    inst = c_uint64(0)
    r = create(byref(info), byref(inst))
    if r < 0:
        out(f"\nFAIL xrCreateInstance с {want}: XrResult {r}")
    else:
        getp = lib.xrGetInstanceProperties
        getp.restype = c_int32
        getp.argtypes = [c_uint64, POINTER(InstanceProperties)]
        props = InstanceProperties()
        props.type = XR_TYPE_INSTANCE_PROPERTIES
        if getp(inst, byref(props)) >= 0:
            v = props.runtimeVersion
            out(f"\nRuntime: {props.runtimeName.decode()}  v{v >> 48}.{(v >> 32) & 0xFFFF}.{v & 0xFFFFFFFF}")
        out(f"Инстанция със {want or 'без разширения'}: OK")
        probe_blend_modes(lib, inst)
        destroy = lib.xrDestroyInstance
        destroy.restype = c_int32
        destroy.argtypes = [c_uint64]
        destroy(inst)

    out(f"\nОтчет: {REPORT}")
    save()
    return 0


if __name__ == "__main__":
    sys.exit(main())
