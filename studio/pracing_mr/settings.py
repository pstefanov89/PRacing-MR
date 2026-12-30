"""Настройки на студиото и общите файлове със слоя (в %LOCALAPPDATA%\\PRacing-MR)."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path


# 10.12: компилирано с Nuitka (PRacingStudio.exe): Nuitka слага __compiled__ във всеки компилиран модул.
FROZEN = "__compiled__" in globals()


def exe_path() -> Path:
    """Пътят на PRacingStudio.exe. 12.12: не sys.executable - в Nuitka standalone той е несъществуващ python.exe в
    същата папка (UAC пишеше „Windows cannot find ...\\python.exe“ при Inject/Remove). Взима се от Windows."""
    if sys.platform == "win32":
        import ctypes
        buf = ctypes.create_unicode_buffer(32768)
        n = ctypes.windll.kernel32.GetModuleFileNameW(None, buf, len(buf))
        if n:
            return Path(buf.value)
    return Path(sys.argv[0]).resolve()


def app_dir() -> Path:
    """Папката на програмата: при exe - до него (там е и слоят, в папка layer); иначе коренът на репото."""
    return exe_path().parent if FROZEN else Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "PRacing-MR"


def wheel_obj_path() -> Path:
    return data_dir() / "wheel.obj"


def wheel_source_path() -> Path:
    """11.12: копие на модела в играта като изходен файл, когато няма друг (моделът е от стария скан)."""
    return data_dir() / "wheel_source.obj"


def wheel_pose_path() -> Path:
    return data_dir() / "wheel_pose.ini"


def shifter_path() -> Path:
    return data_dir() / "shifter.ini"


def button_box_path() -> Path:
    return data_dir() / "button_box.ini"


def legs_path() -> Path:
    return data_dir() / "legs.ini"


def hands_path() -> Path:
    return data_dir() / "hands.ini"


def fov_path() -> Path:
    return data_dir() / "fov.ini"


def gaze_path() -> Path:
    return data_dir() / "gaze.ini"


def perf_path() -> Path:
    return data_dir() / "perf.ini"


def layer_quality_path() -> Path:
    return data_dir() / "layer.ini"


def bindings_path() -> Path:
    return data_dir() / "bindings.ini"


def helmet_path() -> Path:
    """Каската за слоя (10.12: без настройка в Studio; слоят я рисува само ако файлът го има)."""
    return data_dir() / "helmet.rgba"


def display_fov_path() -> Path:
    return data_dir() / "display_fov.ini"


def fov_preview_bg_path() -> Path:
    """Скрийншот от играта за картинката на очилата в раздел „Поле“ (по желание)."""
    return data_dir() / "fov_preview_bg.png"


def game_running() -> bool:
    """Пусната ли е игра със слоя: слоят държи layer.log отворен за запис само за себе си (четене се позволява)."""
    path = layer_log_path()
    if not path.exists():
        return False
    if sys.platform != "win32":
        return False
    # Отваряне само за четене, което не позволява на другите да пишат: ако слоят го държи за запис -> отказ.
    # (До v0.9.4 тук се отваряше за запис и ако слоят отваряше лога точно тогава, оставаше без лог: iRacing.)
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                wintypes.DWORD, wintypes.HANDLE]
    GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING, ERROR_SHARING_VIOLATION = 0x80000000, 1, 3, 32
    h = k32.CreateFileW(str(path), GENERIC_READ, FILE_SHARE_READ, None, OPEN_EXISTING, 0, None)
    if h == wintypes.HANDLE(-1).value or h is None:
        return ctypes.get_last_error() == ERROR_SHARING_VIOLATION
    k32.CloseHandle(h)
    return False


def layer_log_path() -> Path:
    return data_dir() / "layer.log"


@dataclass
class ModelSettings:
    """Внесеният модел (model_import.ImportOptions + файлът). 10.12: Studio не прави модели, само внася готов."""
    path: str = ""
    size_mm: float = 330.0
    smooth_mm: float = 1.0
    margin_mm: float = 2.0
    inner_mm: float = 0.0       # 11.12: ореолът в отворите между спиците (margin_mm е само по външния ръб)
    depth_mm: float = 0.0
    auto_orient: bool = True
    flip: bool = False
    rotate_deg: float = 0.0
    axis_x_mm: float = 0.0
    axis_y_mm: float = 0.0

    def options(self):
        from .model_import import ImportOptions
        return ImportOptions(**{f.name: getattr(self, f.name) for f in fields(ImportOptions)})


@dataclass
class SteeringSettings:
    # 16.12: симулацията (синусоида без волан) е махната: източникът е винаги устройство; старите "source" и
    # "sim_*" в studio.json се пропускат при четенето
    device_name: str = ""  # име на устройството (OEM); при смяна на номера се търси по име
    device_id: int = -1
    axis: str = "X"
    lock_deg: float = 900.0  # lock-to-lock, както е настроен в софтуера на базата


@dataclass
class ShifterSettings:
    """26.12: скоростният лост: устройството, бутоните на предавките и размерите на модела (shifter.ShifterSize).
    Мястото му спрямо волана е в shifter.ini (мести го overlay-ът)."""
    visible: bool = False       # повечето нямат лост: включва се от плочката
    device_name: str = ""
    device_id: int = -1
    # 29.12 (потребителят: „бутоните са на обратно“): бутон за всяка предавка, 1-ва..6-та и задна; 0 = няма такава
    gears: list = field(default_factory=lambda: [1, 2, 3, 4, 5, 6, 7])
    size: dict = field(default_factory=dict)
    # готов 3D модел вместо кутията по размери: path ("" = без), ready = наш файл (от библиотеката), иначе import_opts
    path: str = ""
    ready: bool = False
    import_opts: dict = field(default_factory=dict)


@dataclass
class ButtonBoxSettings:
    """27.12: бутон боксът; мястото му спрямо волана е в button_box.ini (мести го overlay-ът)."""
    visible: bool = False
    model: str = ""             # buttonbox.CB1 / BOX; "" = още не е избиран: CB1, ако такъв е включен в компютъра
    roll_deg: int = 0           # монтиран настрани: 90, -90, 180
    size: dict = field(default_factory=dict)
    path: str = ""              # готов 3D модел, както при лоста
    ready: bool = False
    import_opts: dict = field(default_factory=dict)


@dataclass
class StudioSettings:
    steering: SteeringSettings = field(default_factory=SteeringSettings)
    model: ModelSettings = field(default_factory=ModelSettings)
    # 11.12: с какви настройки е моделът в играта и предишният (Revert връща към model_live; None = незнайно)
    model_live: ModelSettings | None = None
    model_prev: ModelSettings | None = None
    # 23.12: файл (пътят) -> {"settings": ModelSettings, "scale": мащабът от overlay-а}; само на този компютър
    model_memory: dict = field(default_factory=dict)
    keep_size: list = field(default_factory=list)      # 27.12: файлове с нарочно друг диаметър (Keep ... mm)
    wheel_visible: bool = True
    hands_visible: bool = True
    shifter: ShifterSettings = field(default_factory=ShifterSettings)
    buttonbox: ButtonBoxSettings = field(default_factory=ButtonBoxSettings)
    legs_visible: bool = False  # 27.12: отворът към краката и педалите (legs.ini)
    # действие (bindings.NAMES) -> {"device": име, "device_id": номер, "button": от 1}; клавишите са в bindings.ini
    buttons: dict = field(default_factory=dict)
    # полето на играта (fov_profiles.FovSettings като речник); до 10.12 се казваше "helmet" (с каската)
    fov: dict = field(default_factory=dict)
    # 19.12: бета програмата (About): предварителните версии при проверката и нещата, които още са само в бетата
    beta: bool = False
    # 19.12: анонимни данни (telemetry.py): None = още не е питан, True/False = отговорът; номерът на инсталацията е
    # случаен (не е свързан с човека), датата е на последното пращане (веднъж на ден)
    telemetry: bool | None = None
    install_id: str = ""
    telemetry_sent: str = ""
    # 24.12: за кой списък е съгласието (telemetry.CONSENT) и за кой последно е питан: новите данни тръгват чак
    # след „да“ за тях; „не“ оставя старите, както са били
    telemetry_level: int = 1
    telemetry_asked: int = 1
    # 20.12: проверка за нова версия при старт (About; изборът и в инсталатора); бутонът в About работи винаги
    update_check: bool = True
    # 20.12: id на последния приложен избор от инсталатора (install_choices.py): прилага се веднъж
    install_choices: str = ""

    def fov_settings(self):
        from .fov_profiles import from_dict
        return from_dict(self.fov)

    def button_bindings(self):
        from .bindings import NAMES, ButtonBinding
        out = {}
        for name, b in self.buttons.items():
            try:
                if name in NAMES:
                    out[name] = ButtonBinding(str(b["device"]), int(b["device_id"]), int(b["button"]))
            except (KeyError, TypeError, ValueError):
                continue  # повреден запис: пропуска се
        return out

    @staticmethod
    def _model_key(path: str) -> str:
        return os.path.normcase(os.path.abspath(path))

    def remember_model(self, m: ModelSettings | None, scale: float | None = None) -> None:
        """Настройките, въведени за този файл (без мащаб: старият остава). Последните 40 файла."""
        if m is None or not m.path:
            return
        key = self._model_key(m.path)
        old = self.model_memory.pop(key, None) or {}
        self.model_memory[key] = {"settings": asdict(m), "scale": scale or old.get("scale") or 1.0}
        for k in list(self.model_memory)[:-40]:
            del self.model_memory[k]

    def recall_model(self, path: str) -> tuple[ModelSettings, float] | None:
        """(настройките, мащабът) за този файл; None = още не е зареждан."""
        r = self.model_memory.get(self._model_key(path)) if path else None
        try:
            names = {f.name for f in fields(ModelSettings)}
            s = {k: v for k, v in r["settings"].items() if k in names}
            scale = float(r.get("scale") or 1.0)
            return ModelSettings(**{**s, "path": path}), scale if 0.5 <= scale <= 2.0 else 1.0
        except (TypeError, KeyError, ValueError, AttributeError):
            return None

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "StudioSettings":
        def pick(dc, src):
            names = {f.name for f in fields(dc)}
            return dc(**{k: v for k, v in (src or {}).items() if k in names})

        fov = d.get("fov", d.get("helmet"))
        def maybe(src):
            return pick(ModelSettings, src) if isinstance(src, dict) else None

        def whole(v):
            return v if type(v) is int and v > 0 else 1

        return cls(steering=pick(SteeringSettings, d.get("steering")), model=pick(ModelSettings, d.get("model")),
                   model_live=maybe(d.get("model_live")), model_prev=maybe(d.get("model_prev")),
                   keep_size=[k for k in d["keep_size"] if isinstance(k, str)] if isinstance(d.get("keep_size"), list) else [],
                   model_memory=dict(d["model_memory"]) if isinstance(d.get("model_memory"), dict) else {},
                   wheel_visible=bool(d.get("wheel_visible", True)),
                   hands_visible=bool(d.get("hands_visible", True)),
                   legs_visible=bool(d.get("legs_visible", False)),
                   shifter=pick(ShifterSettings, d.get("shifter") if isinstance(d.get("shifter"), dict) else None),
                   buttonbox=pick(ButtonBoxSettings, d.get("buttonbox") if isinstance(d.get("buttonbox"), dict) else None),
                   buttons=dict(d.get("buttons") or {}) if isinstance(d.get("buttons"), dict) else {},
                   fov=dict(fov) if isinstance(fov, dict) else {},
                   beta=d.get("beta") is True,
                   telemetry=d.get("telemetry") if isinstance(d.get("telemetry"), bool) else None,
                   install_id=str(d.get("install_id") or ""), telemetry_sent=str(d.get("telemetry_sent") or ""),
                   telemetry_level=whole(d.get("telemetry_level")), telemetry_asked=whole(d.get("telemetry_asked")),
                   update_check=d.get("update_check") is not False,
                   install_choices=str(d.get("install_choices") or ""))

    def save(self, path: str | Path | None = None) -> None:
        path = Path(path) if path else data_dir() / "studio.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path | None = None) -> "StudioSettings":
        path = Path(path) if path else data_dir() / "studio.json"
        try:
            return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            return cls()
