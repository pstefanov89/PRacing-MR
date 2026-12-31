"""Studio + слоят заедно: истинският XR_APILAYER_PRACINGLAB.dll под фалшив OpenXR runtime (layer_harness.exe).

Studio кодът пише модела (wheel_mesh), позата (placement) и ъгъла (shm, истинската именувана памет); слоят рисува
в D3D11 текстури като VDXR; тестът чете пикселите в лявото око. Очите са на (+-0.032, 1.2, 0), гледат към -Z,
fov +-45 градуса. Моделът е "стрелка на часовник": правоъгълник 15 x 4 см от оста надясно, на 0.5 м пред очите.
"""
import math
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from pracing_mr import fov as fov_mod
from pracing_mr import gaze as gaze_mod
from pracing_mr import hands, placement, shm, wheel_mesh

# PRACING_BUILD_DIR: друг билд (напр. build_check/Release, докато играта държи DLL-а в build/ заключен)
BUILD = Path(os.environ.get("PRACING_BUILD_DIR") or Path(__file__).resolve().parents[2] / "build" / "Release")
HARNESS = BUILD / "layer_harness.exe"
DLL = BUILD / "XR_APILAYER_PRACINGLAB.dll"
KEY = (128, 0, 128, 255)
# Собствено име на споделената памет (PRACING_SHM_NAME): пуснато Studio пише в истинската и иначе пречи на теста
# (така се случи: симулацията му даде ъгъл 49.5 и воланът „изчезна“ от пробите).
TEST_SHM = f"PRacingMR.Test.{os.getpid()}"
CLEAR = (0, 0, 0, 0)

pytestmark = pytest.mark.skipif(sys.platform != "win32" or not HARNESS.exists() or not DLL.exists(),
                                reason="needs Windows and a built layer (cmake --build build --config Release)")

Z = -0.5  # равнината на модела
CENTER, RIGHT, LEFT, UP, DOWN = (0, 1.2, Z), (0.1, 1.2, Z), (-0.1, 1.2, Z), (0, 1.3, Z), (0, 1.1, Z)
PROBES = [RIGHT, LEFT, UP, DOWN]


def hand_mesh(direction: str) -> wheel_mesh.Mesh:
    """Правоъгълник от оста към direction ("right" или "left"), лицето към пилота (+Z)."""
    x0, x1 = (0.0, 0.15) if direction == "right" else (-0.15, 0.0)
    v = np.array([[x0, -0.02, 0], [x1, -0.02, 0], [x1, 0.02, 0], [x0, 0.02, 0]], float)
    return wheel_mesh.Mesh(v, np.array([[0, 1, 2], [0, 2, 3]]))


class FakeStudio:
    """Пуснато Studio: споделената памет (TEST_SHM) с волан и ръце видими; пише отново на всеки 0.3 s без нов запис,
    за да не остарее. 04.12: без Studio слоят не рисува волан/ръце/каска, затова стендът го има по подразбиране.
    write() е като SharedBlock.write (Engine и тестовете пишат през него); stop() = Studio е затворено."""
    _current = None

    def __init__(self, tag: str):
        if FakeStudio._current is not None:      # тест, който е паднал, без да спре процеса си
            FakeStudio._current.stop()
        FakeStudio._current = self
        self.block = shm.SharedBlock(tagname=tag)
        self.lock = threading.Lock()
        self.state = (0, 0.0, 0.0, (1 << shm.OBJ_WHEEL) | (1 << shm.OBJ_HANDS), 0, 0)
        self.last = 0.0
        self.running = True
        self._write_now()
        self.thread = threading.Thread(target=self._keepalive, daemon=True)
        self.thread.start()

    def _write_now(self):
        flags, angle, delay, mask, actions, gear = self.state
        self.block.write(flags, int(time.perf_counter() * 1e6), angle, delay, mask, actions, gear)
        self.last = time.perf_counter()

    def write(self, flags, timestamp_us, angle_deg, delay_ms, visible_mask, actions=0, gear=0):
        with self.lock:
            self.state = (flags, angle_deg, delay_ms, visible_mask, actions, gear)
            self.block.write(flags, timestamp_us, angle_deg, delay_ms, visible_mask, actions, gear)
            self.last = time.perf_counter()

    def _keepalive(self):
        while self.running:
            time.sleep(0.05)
            with self.lock:
                if self.running and time.perf_counter() - self.last > 0.3:
                    self._write_now()

    def stop(self):
        """Studio е затворено: и паметта се затваря (иначе следващ тест вижда пресни данни, под 3 s, като от живо
        Studio; така падна test_without_studio_only_fov_crop след друг тест)."""
        with self.lock:
            self.running = False
            if self.block is not None:
                self.block.close()
                self.block = None

    def start(self, tag: str = None):
        """Studio е пуснато отново (последното състояние)."""
        self.stop()
        self.thread.join(timeout=1)
        with self.lock:
            self.block = shm.SharedBlock(tagname=tag or TEST_SHM)
            self.running = True
            self._write_now()
        self.thread = threading.Thread(target=self._keepalive, daemon=True)
        self.thread.start()

    def close(self):
        self.stop()


class Harness:
    def __init__(self, appdata: Path, studio: bool = True, exe: Path | None = None, **extra_env):
        env = {**os.environ, "LOCALAPPDATA": str(appdata), "PRACING_SHM_NAME": TEST_SHM, **extra_env}
        self.studio = FakeStudio(TEST_SHM) if studio else None
        self.p = subprocess.Popen([str(exe or HARNESS), str(DLL)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True, env=env)
        assert self.readline() == "ready"

    def readline(self) -> str:
        line = self.p.stdout.readline().strip()
        assert line and not line.startswith("error"), line
        return line

    def cmd(self, text: str) -> str:
        self.p.stdin.write(text + "\n")
        self.p.stdin.flush()
        return self.readline()

    def frame(self, points=PROBES) -> dict:
        line = self.cmd("frame " + " ".join(f"{x} {y} {z}" for x, y, z in points))
        parts = dict(kv.split("=", 1) for kv in line.split())
        colors = [tuple(int(c) for c in px.split(",")) for px in parts["colors"].split(";")] if parts["colors"] else []
        return dict(result=int(parts["result"]), layers=int(parts["layers"]), ours=parts["ours"] == "1",
                    appflags=int(parts["appflags"]), oy=float(parts.get("oy", "0")), colors=colors)

    def sleep(self, ms: int) -> None:
        assert self.cmd(f"sleep {ms}") == "ok"

    def hand(self, side: str, center=None) -> None:
        arg = "off" if center is None else " ".join(str(c) for c in center)
        assert self.cmd(f"hand {side} {arg}") == "ok"

    def arm(self, side: str, elbow=None, shoulder=()) -> None:
        """Лакътят (и рамото) от проследяването на тялото; без лакът: няма данни за тази ръка."""
        arg = "off" if elbow is None else " ".join(str(c) for c in (*elbow, *shoulder))
        assert self.cmd(f"arm {side} {arg}") == "ok"

    def joint(self, side: str, index: int) -> tuple[float, float, float]:
        x, y, z, _r = (float(v) for v in self.cmd(f"joint {side} {index}").split())
        return x, y, z

    def quit(self) -> int:
        self.p.stdin.write("quit\n")
        self.p.stdin.flush()
        out = self.p.stdout.read()
        code = self.p.wait(timeout=10)
        if self.studio is not None:
            self.studio.stop()
        assert "bye live_trackers=0" in out, out  # слоят е освободил своите hand tracker-и
        return code


def lit(frame) -> list[str]:
    """Кои от PROBES са в цвета на ключа."""
    names = ["right", "left", "up", "down"]
    assert all(c in (KEY, CLEAR) for c in frame["colors"]), frame["colors"]  # без смесени пиксели вътре/вън
    return [n for n, c in zip(names, frame["colors"]) if c == KEY]


@pytest.fixture
def setup(tmp_path):
    data = tmp_path / "PRacing-MR"
    wheel_mesh.write_obj(hand_mesh("right"), data / "wheel.obj")
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    h = Harness(tmp_path)
    yield h, data
    if h.p.poll() is None:
        h.p.kill()


def write_angle(block, angle, mask=1, delay=0.0, actions=0, gear=0):
    block.write(0, int(time.perf_counter() * 1e6), angle, delay, mask, actions, gear)


def test_layer_end_to_end_with_studio(setup):
    h, data = setup

    # 1. Без Studio: моделът е прав, нашият слой е последен след слоя на играта
    f = h.frame()
    assert f["result"] == 0 and f["layers"] == 2 and f["ours"]
    assert lit(f) == ["right"]
    assert h.frame([(0.02, 1.2, Z), (0.3, 1.2, Z)])["colors"] == [KEY, CLEAR]
    # точно на ръба (x = 0) антиалиасингът дава частично покритие: premultiplied ключ, alpha между 0 и 255
    edge = h.frame([CENTER])["colors"][0]
    assert 0 < edge[3] < 255 and edge[1] == 0 and edge[0] == edge[2] < 128

    # 2. Studio пише +90 (надясно): стрелката сочи надолу; -90: нагоре
    block = h.studio
    try:
        write_angle(block, 90.0)
        h.sleep(1100)  # слоят търси споделената памет веднъж в секунда
        write_angle(block, 90.0)
        assert lit(h.frame()) == ["down"]
        write_angle(block, -90.0)
        assert lit(h.frame()) == ["up"]
        write_angle(block, 180.0)
        assert lit(h.frame()) == ["left"]

        # 3. Studio скрива волана -> слоят не добавя нищо
        write_angle(block, 0.0, mask=0)
        f = h.frame()
        assert f["layers"] == 1 and not f["ours"]
        write_angle(block, 0.0, mask=1)
        assert lit(h.frame()) == ["right"]

        # 4. Studio спира да пише (>1 s): моделът се показва и се изправя; 04.12: след 3 s (Studio е затворено)
        # моделът изчезва (досега оставаше)
        write_angle(block, -90.0)
        assert lit(h.frame()) == ["up"]
        block.stop()
        h.sleep(1200)
        assert lit(h.frame()) == ["right"]
        h.sleep(2000)
        f = h.frame()
        assert f["colors"] == [CLEAR] * 4 and not f["ours"]
        block.start()          # Studio е пуснато отново
        write_angle(block, 0.0)
        assert lit(h.frame()) == ["right"]
    finally:
        pass

    # 5. Studio мести позата (бутоните в раздел Позиция) -> слоят презарежда до 0.5 s
    placement.save(placement.WheelPlacement(0.2, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    h.sleep(700)
    f = h.frame([RIGHT, (0.25, 1.2, Z), (0.38, 1.2, Z)])
    assert f["colors"] == [CLEAR, KEY, CLEAR]  # моделът е от 0.2 до 0.35 м

    # 6. Studio генерира нов модел (раздел Модел) -> слоят презарежда
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    wheel_mesh.write_obj(hand_mesh("left"), data / "wheel.obj")
    h.sleep(700)
    assert lit(h.frame()) == ["left"]

    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    for expected in ["negotiated with loader", "instance for 'PRacing harness'", "wheel mesh:", "wheel pose loaded",
                     "ready: DXGI format 29", "self-test (own texture): shape pixel (128, 0, 128, 255)",
                     "connected to studio shared memory", "studio data: live", "studio data: none or stale",
                     "first frame with our layer (2 layers total)", "session destroyed"]:
        assert expected in log, expected


def test_layer_places_wheel_without_pose_and_uses_test_shapes(tmp_path):
    # Чисто начало: няма wheel.obj, няма поза -> тестовите фигури пред главата, позата се записва
    h = Harness(tmp_path)
    f = h.frame([(-0.2, 1.2 - 0.25, -0.6)])  # центърът на тестовия квадрат: 0.6 м напред, 0.25 надолу
    assert f["ours"] and f["colors"] == [KEY]
    assert h.quit() == 0
    pose = placement.load(tmp_path / "PRacing-MR" / "wheel_pose.ini")
    assert pose is not None and pose.z == pytest.approx(-0.6) and pose.y == pytest.approx(0.95)
    assert "using test shapes" in (tmp_path / "PRacing-MR" / "layer.log").read_text(encoding="utf-8")


def test_previous_layer_log_is_kept(tmp_path):
    # 09.12: iRacing се срина 2 пъти, а логът на сринатата сесия беше презаписан от следващото пускане
    data = tmp_path / "PRacing-MR"
    data.mkdir()
    (data / "layer.log").write_text("crashed session\n", encoding="utf-8")
    h = Harness(tmp_path)
    h.frame()
    assert h.quit() == 0
    assert (data / "layer.prev.log").read_text(encoding="utf-8") == "crashed session\n"
    assert "negotiated with loader" in (data / "layer.log").read_text(encoding="utf-8")


def test_last_ten_layer_logs_are_kept(tmp_path):
    # 09.12: срив в iRacing, после две пускания на AC: с един предишен лог този на срива вече го нямаше
    data = tmp_path / "PRacing-MR"
    logs = data / "logs"
    logs.mkdir(parents=True)
    for i in range(12):
        (logs / f"layer-20261201-0000{i:02d}.log").write_text(f"old {i}\n", encoding="utf-8")
    (data / "layer.log").write_text("crashed session\n", encoding="utf-8")
    h = Harness(tmp_path)
    h.frame()
    assert h.quit() == 0
    kept = sorted(p.name for p in logs.glob("layer-*.log"))
    assert len(kept) == 10 and kept[0] == "layer-20261201-000003.log"            # най-старите махнати
    assert (logs / kept[-1]).read_text(encoding="utf-8") == "crashed session\n"  # новото е с часа на файла


def test_game_input_is_left_alone(tmp_path):
    # 09.12: iRacing падна с нашия набор действия (местенето с контролер). 12.12 местенето е махнато: слоят не добавя
    # действия и връзки към входа на играта в никоя игра (преди тук: sets=2, touch_bindings=7 извън iRacing)
    h = Harness(tmp_path)
    assert h.cmd("appinput touch") == "appinput attach=0 sets=1 touch_bindings=2"
    h.frame()
    assert h.quit() == 0
    log = (tmp_path / "PRacing-MR" / "layer.log").read_text(encoding="utf-8")
    assert "controllers:" not in log


def test_studio_engine_drives_layer(setup):
    # Истинският двигател на Studio (нишка, 250 Hz) с фалшив волан: докрай надясно при lock 180 = +90 градуса
    from pracing_mr.engine import Engine
    from pracing_mr.settings import StudioSettings
    from test_joystick import FakeApi

    h, _ = setup
    cfg = StudioSettings()
    cfg.steering.device_name, cfg.steering.lock_deg = "Simagic Alpha", 180
    api = FakeApi()
    api.positions[0]["X"] = 65535
    block = h.studio
    eng = Engine(cfg, block=block, api=api)
    eng.start()
    try:
        h.sleep(1100)
        assert lit(h.frame()) == ["down"]
        api.positions[0]["X"] = 0  # докрай наляво = -90
        h.sleep(50)
        assert lit(h.frame()) == ["up"]
    finally:
        eng.stop()
        block.close()
    assert h.quit() == 0


# --- Ръце (XR_EXT_hand_tracking) ---
# Синтетичната ръка (MakeTestHand в hand_mesh.h) е разперена в равнина на 0.35 м пред очите, вляво от
# волана-стрелка, за да не се застъпват. Точките се питат от стенда (joint), за да не се дублира геометрията.
HAND_C = (-0.15, 1.2, -0.35)
IDX_DISTAL, MID_DISTAL, THUMB_TIP = 9, 14, 5
FAR = (-0.15, 0.95, -0.35)  # под китката


def hand_probes(h):
    idx, mid = h.joint("right", IDX_DISTAL), h.joint("right", MID_DISTAL)
    gap = tuple((a + b) / 2 for a, b in zip(idx, mid))
    return [HAND_C, idx, h.joint("right", THUMB_TIP), gap, FAR]


def test_hands_drawn_finely_with_gaps(setup):
    h, data = setup
    h.hand("right", HAND_C)
    probes = hand_probes(h)
    f = h.frame(probes + [RIGHT])
    assert f["ours"]
    # длан, става, връх на палеца: ключ; между показалеца и средния пръст и под китката: празно; воланът си е там
    # (черната ивица извън ключа е изключена по подразбиране; с нея пролуката от ~5 px тук става черна)
    assert f["colors"] == [KEY, KEY, KEY, CLEAR, CLEAR, KEY]

    # Ръката изчезва от проследяването -> мешът остава още малко (задържане 300 ms, v0.9.8: ръкавици мигаха),
    # после изчезва, воланът остава
    h.hand("right")
    assert h.frame(probes + [RIGHT])["colors"][:3] == [KEY, KEY, KEY]  # задържана на мястото си
    h.sleep(400)
    f = h.frame(probes + [RIGHT])
    assert f["colors"] == [CLEAR] * 5 + [KEY]

    # По-голям запас от Studio (hands.ini) -> пролуката между пръстите се затваря
    h.hand("right", HAND_C)
    hands.save(hands.HandStyle(margin_mm=15.0), data / "hands.ini")
    h.sleep(700)
    assert h.frame(probes)["colors"][3] == KEY

    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    # v0.3.1: „lost“ стана „not tracked“ с кода от xrLocateHandJointsEXT, isActive и броя валидни стави
    # (диагностика след първата проба с очилата, където ръцете не излязоха); лявата ръка без данни се отчита веднага.
    for expected in ["hand tracking: enabled by layer", "hand tracking: ready (margin 4.0 mm)",
                     "right hand tracked (xrLocateHandJointsEXT 0, isActive 1, 26 valid joints",
                     "right hand not tracked (xrLocateHandJointsEXT 0, isActive 0",
                     "left hand not tracked", "hands: margin 15.0 mm"]:
        assert expected in log, expected


def test_shorter_fingers_from_hands_txt(setup):
    # 16.12: „Finger length“ (hands.ini finger_mm): изрезката стърчеше пред пръстите. Точка 7 мм отвъд върха на
    # показалеца по последната кост: с подразбиращото се (радиус 6 мм + запас 4 мм) е ключ, с -10 мм е празно;
    # ставата преди върха си остава ключ.
    h, data = setup
    h.hand("right", HAND_C)
    tip, dist = h.joint("right", 10), h.joint("right", 9)
    d = [a - b for a, b in zip(tip, dist)]
    n = sum(v * v for v in d) ** 0.5
    beyond = tuple(t + v / n * 0.007 for t, v in zip(tip, d))
    assert h.frame([beyond, dist])["colors"] == [KEY, KEY]
    hands.save(hands.HandStyle(finger_mm=-10.0), data / "hands.ini")
    h.sleep(700)
    assert h.frame([beyond, dist])["colors"] == [CLEAR, KEY]
    assert h.quit() == 0
    assert "fingers -10.0 mm" in (data / "layer.log").read_text(encoding="utf-8")


@pytest.mark.parametrize("edge", [None, 0, 6])
def test_black_edge_outside_the_key(tmp_path, edge):
    # 10.12: розовият ръб след компресията на VD -> черна ивица от edge пиксела точно извън ключа (по подразбиране 0:
    # пробвано с 3 в iRacing, розовото стана тъмнолилава линия).
    # Лявото око, 512 px на 90°: ~0.0039 тангента на пиксел; левият ръб на стрелката-волан е при x = 0 (тангента 0.064).
    data = tmp_path / "PRacing-MR"
    wheel_mesh.write_obj(hand_mesh("right"), data / "wheel.obj")
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    if edge is not None:
        (data / "layer.ini").write_text(f"[layer]\nmsaa = 1\nedge = {edge}\n", encoding="ascii")
    h = Harness(tmp_path)
    px = 2 / 512
    near, mid, far = (at_tangent(0.064 - k * px, 0.0) for k in (1.5, 4.5, 12))
    f = h.frame([RIGHT, near, mid, far])
    want = {None: [KEY, CLEAR, CLEAR, CLEAR], 0: [KEY, CLEAR, CLEAR, CLEAR], 6: [KEY, BLACK, BLACK, CLEAR]}[edge]
    assert f["colors"] == want
    assert h.quit() == 0
    assert f"black edge {0 if edge is None else edge} px" in (data / "layer.log").read_text(encoding="utf-8")


def test_key_color_from_layer_file(tmp_path):
    # 10.12: цветът на ключа се сменя в layer.ini (същият трябва да е в Chroma key на VD); ръцете в режим ключ също
    data = tmp_path / "PRacing-MR"
    wheel_mesh.write_obj(hand_mesh("right"), data / "wheel.obj")
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    (data / "layer.ini").write_text("[layer]\nmsaa = 1\nkey = 0 0 255\n", encoding="ascii")
    h = Harness(tmp_path)
    h.hand("right", HAND_C)
    f = h.frame([RIGHT, LEFT, HAND_C])
    assert f["colors"] == [(0, 0, 255, 255), CLEAR, (0, 0, 255, 255)]
    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "key color 0 0 255" in log and "shape pixel (0, 0, 255, 255)" in log


def test_layer_moves_old_txt_settings_to_ini(tmp_path):
    # 17.12: старите .txt: слоят ги пренася сам при старта (не чака Studio). Иначе не намира позата, слага волана
    # пред главата в нов wheel_pose.ini и Studio после трие стария .txt като по-стар (позата се загуби така).
    data = tmp_path / "PRacing-MR"
    wheel_mesh.write_obj(hand_mesh("right"), data / "wheel.obj")
    (data / "wheel_pose.txt").write_text(f"pracing-wheel-pose 1\n0.0 1.2 {Z} 0.0 0.0\n", encoding="ascii")
    (data / "layer.txt").write_text("pracing-layer 1\nmsaa 1\nkey 0 0 255\nsoft 5\nrecenter_auto 1\n", encoding="ascii")
    (data / "seat.txt").write_text("pracing-seat 1\n0.1 1.3 0.0 4.0\n", encoding="ascii")
    (data / "fov.ini").write_text("[fov]\nouter = 1.0\n", encoding="ascii")
    (data / "fov.txt").write_text("pracing-fov 1\nhorizontal 0.5\n", encoding="ascii")
    os.utime(data / "fov.txt", (1, 1))  # .ini е по-нов: .txt само се трие
    h = Harness(tmp_path)
    f = h.frame([RIGHT, LEFT])
    assert f["colors"] == [(0, 0, 255, 255), CLEAR]  # позата и цветът на ключа от старите файлове
    assert h.quit() == 0
    assert not list(data.glob("*.txt"))
    assert (data / "layer.ini").read_text(encoding="ascii") == "[layer]\nmsaa = 1\nedge = 0\nkey = 0 0 255\nhide_hands = 1\n" \
        "recenter_headset = 0\n"   # 28.12: нов ред; включеното recenter_auto от стария файл не го пуска
    assert (data / "seat.ini").read_text(encoding="ascii") == "[seat]\nposition = 0.10000 1.30000 0.00000\nyaw = 4.000\n"
    assert (data / "fov.ini").read_text(encoding="ascii") == "[fov]\nouter = 1.0\n"
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "settings: wheel_pose.txt -> wheel_pose.ini" in log and "settings: fov.txt removed" in log


def test_silhouette_hands_like_quest(setup):
    h, data = setup
    hands.save(hands.HandStyle(mode="silhouette"), data / "hands.ini")  # плътност отвътре 0.3
    h.sleep(700)
    h.hand("right", HAND_C)
    idx = h.joint("right", IDX_DISTAL)
    # Профил от 13 мм (извън силуета на ставата: радиус 7 + запас 4 мм) към центъра ѝ през 0.5 мм. Стендът е
    # 512 px (1 px ≈ 1.4 мм тук, ръбът е 2 px), затова не една точка: първият опит с точка на 1.5 мм навътре
    # (и после профил от 10.5 мм) даде само 136, т.е. не стигна до най-външния пиксел.
    probes = hand_probes(h)
    palm, joint, tip, gap, far = h.frame(probes)["colors"]
    profile = [c[3] for c in h.frame([(idx[0] - d / 2000, idx[1], idx[2]) for d in range(26, -1, -1)])["colors"]]
    assert 60 <= palm[3] <= 95, palm  # ~0.3: играта се вижда през ръката
    assert profile[0] == 0 and max(profile) >= 230, profile  # отвън празно, ръбът почти плътен
    assert profile[-1] <= 95, profile  # към центъра пак прозрачно
    assert palm != KEY and gap == CLEAR and far == CLEAR

    # Ръка пред волана: върху волана остава ключът (истинската ръка от камерата), без розова смес
    front = (EYE_X + (0.1 - EYE_X) * 0.35 / 0.5, 1.2, -0.35)
    h.hand("right", front)
    assert h.frame([RIGHT])["colors"] == [KEY]
    assert h.quit() == 0
    assert "hands: silhouette, color 210 214 222, opacity 0.30" in (data / "layer.log").read_text(encoding="utf-8")


# --- Камерата не прозира около/през картината на играта ---
BLACK = (0, 0, 0, 255)
SOURCE_ALPHA = 2  # XR_COMPOSITION_LAYER_BLEND_TEXTURE_SOURCE_ALPHA_BIT
EYE_X = -0.032  # лявото око


def at_tangent(tx, ty, z=-0.5):
    """Точка, която лявото око вижда под тангенси (tx, ty)."""
    return (EYE_X - tx * z, 1.2 - ty * z, z)


def test_black_border_where_game_does_not_draw(setup):
    h, data = setup
    # Играта рисува само 75% от тангенса на полето (като NextLevelFPS / намалено FOV)
    assert h.cmd("app 0.75 0") == "ok"
    inside, outside, corner = at_tangent(0.6, 0.4), at_tangent(0.85, 0.2), at_tangent(-0.95, -0.95)
    f = h.frame([inside, outside, corner, RIGHT])
    assert f["ours"] and f["colors"] == [CLEAR, BLACK, BLACK, KEY]  # воланът и картината на играта са непокътнати

    # Без волан и ръце нашият слой пак е там: заради рамката
    block = h.studio
    try:
        write_angle(block, 0.0, mask=0)
        h.sleep(1100)
        write_angle(block, 0.0, mask=0)
        f = h.frame([inside, outside])
        assert f["ours"] and f["colors"] == [CLEAR, BLACK]
        # Играта рисува цялото поле -> няма рамка и няма нужда от нашия слой
        assert h.cmd("app 1 0") == "ok"
        f = h.frame([inside, outside])
        assert not f["ours"] and f["layers"] == 1
    finally:
        block.close()
    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "black border on: game fov (-36.9 36.9 36.9 -36.9) is smaller than display (-45.0 45.0 45.0 -45.0)" in log
    assert "black border off" in log


def test_game_layer_made_opaque(setup):
    h, data = setup
    assert h.cmd("app 1 1") == "ok"  # играта праща кадъра си с alpha
    f = h.frame([RIGHT])
    assert f["ours"] and f["appflags"] & SOURCE_ALPHA == 0 and f["colors"] == [KEY]
    assert h.quit() == 0
    assert "source alpha removed (game made opaque)" in (data / "layer.log").read_text(encoding="utf-8")


def app_views(h):
    line = h.cmd("appviews")
    parts = dict(kv.split("=", 1) for kv in line.split())
    w, hh = (int(x) for x in parts["size"].split("x"))
    return (w, hh), [float(x) for x in parts["fov"].split(",")]


def test_fov_crop_game_renders_less_with_black_border(setup):
    h, data = setup
    # без fov.ini: играта получава пълното поле и резолюция, рамка няма
    size, fov = app_views(h)
    assert size == (512, 512) and fov[1] == pytest.approx(math.pi / 4, abs=1e-5)
    assert h.frame([at_tangent(0.85, 0.2)])["colors"] == [CLEAR]
    h.quit()

    # Studio пише fov.ini; важи от следващото пускане на играта (резолюцията се избира при старта)
    fov_mod.save(fov_mod.FovCrop(outer=0.75, inner=0.75, up=0.70, down=0.70), data / "fov.ini")
    h = Harness(data.parent)
    size, fov = app_views(h)
    assert size == (384, 358)  # 512 * 0.75 и 512 * 0.70: същата плътност на пикселите
    assert math.tan(fov[1]) == pytest.approx(0.75, abs=1e-5) and math.tan(fov[2]) == pytest.approx(0.70, abs=1e-5)
    assert math.tan(fov[0]) == pytest.approx(-0.75, abs=1e-5) and math.tan(fov[3]) == pytest.approx(-0.70, abs=1e-5)
    # нашият слой е с пълното поле: извън полето на играта е черно (VD го показва черно, не камерата), вътре е
    # картината на играта, воланът си е на мястото
    f = h.frame([at_tangent(0.6, 0.5), at_tangent(0.85, 0.2), at_tangent(0.3, 0.8), RIGHT])
    assert f["ours"] and f["colors"] == [CLEAR, BLACK, BLACK, KEY]
    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "fov crop: game gets 75% out / 75% in, 70% up" in log and "game resolution 384x358 instead of 512x512" in log
    # fov_state.ini за Studio: runtime-ът дава пълното, ние 75/70 %, играта рисува каквото ѝ дадохме -> никой друг
    from pracing_mr import fov_check
    st = fov_check.load_state(data / "fov_state.ini")
    assert math.tan(st["runtime"][1]) == pytest.approx(1.0, abs=1e-4)
    assert math.tan(st["given"][1]) == pytest.approx(0.75, abs=1e-4) and st["game"] == st["given"]
    assert fov_check.who_cut(st, full=st["runtime"], toolkit=[]) == []


def crop_setup(tmp_path, **env):
    data = tmp_path / "PRacing-MR"
    wheel_mesh.write_obj(hand_mesh("right"), data / "wheel.obj")
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    fov_mod.save(fov_mod.FovCrop(outer=0.75, inner=0.75, up=0.70, down=0.70), data / "fov.ini")
    return data, Harness(tmp_path, **env)


GREEN, RED = (0, 255, 0, 255), (255, 0, 0, 255)


def test_fov_crop_composites_game_into_our_layer(tmp_path):
    # VDXR опъва слоя на играта върху пълното поле (с очилата: „всичко е по-близо“); затова при намалено поле
    # картината на играта отива в нашия слой с пълното поле, на мястото си, и слоят на играта не се праща
    data, h = crop_setup(tmp_path)
    assert app_views(h)[0] == (384, 358)
    assert h.cmd("appimage 0 1 0") == "ok"
    inside, outside = at_tangent(0.6, 0.5), at_tangent(0.85, 0.2)
    f = h.frame([inside, outside, RIGHT, at_tangent(-0.7, -0.65)])
    assert f["ours"] and f["layers"] == 1  # само нашият слой
    assert f["colors"] == [GREEN, BLACK, KEY, GREEN]  # играта на мястото си, черно отвън, воланът отгоре
    assert h.cmd("appimage 1 0 0") == "ok"  # следващ кадър на играта: друго изображение от swapchain-а
    assert h.frame([inside])["colors"] == [RED]
    # горната половина червена, долната зелена: картината не е обърната (полето на стенда е симетрично, едноцветна
    # картина не би го хванала); ръбът при тангент 0.70 е точен и отгоре, и отдолу
    assert h.cmd("appimage 1 0 0 0 1 0") == "ok"
    probes = [at_tangent(0.1, 0.5), at_tangent(0.1, -0.5), at_tangent(0.1, 0.69), at_tangent(0.1, 0.71),
              at_tangent(0.1, -0.69), at_tangent(0.1, -0.71), at_tangent(0.74, 0.3), at_tangent(0.76, 0.3)]
    assert h.frame(probes)["colors"] == [RED, GREEN, RED, BLACK, GREEN, BLACK, RED, BLACK]
    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "game image composited into our layer (384x358" in log
    assert "512x512 per eye" in log  # нашият слой: пълната резолюция на очите


def test_d3d12_game_gets_the_wheel_and_the_composite(tmp_path):
    # 16.12: AC EVO е D3D12 (само XR_KHR_D3D12_enable) и слоят оставаше пасивен. Сега рисува през D3D11On12 върху
    # устройството и опашката на играта. Стендът като D3D12 игра: воланът в ключа, картината на играта (D3D12
    # ресурс) композирана на мястото си, и процесът излиза (обвивките на картините ѝ се пускат със сесията; преди
    # това стендът засядаше при изхода). Всички тестове тук минават и с HARNESS_D3D12=1 (пуснато на 16.12).
    data, h = crop_setup(tmp_path, HARNESS_D3D12="1")
    assert app_views(h)[0] == (384, 358)
    assert h.cmd("appimage 0 1 0") == "ok"
    f = h.frame([at_tangent(0.6, 0.5), at_tangent(0.85, 0.2), RIGHT])
    assert f["ours"] and f["layers"] == 1
    assert f["colors"] == [GREEN, BLACK, KEY]
    assert h.cmd("appimage 1 0 0") == "ok"
    assert h.frame([at_tangent(0.6, 0.5)])["colors"] == [RED]
    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "graphics: D3D12" in log and "D3D12 session: drawing through D3D11On12" in log


def test_fov_crop_set_in_the_overlay_previews_saves_and_applies_after_restart(tmp_path):
    # 17.12 (потребителят): полето се нагласява от overlay-а (таб View) с преглед: докато табът е отворен, слоят
    # рисува черно на новите граници; Save пише fov.ini; играта получава новото поле чак при следващия старт.
    # Тук: горе 0.70 -> 0.40 (15 натискания по 0.02). Точките са встрани от панела (той е около центъра).
    from pracing_mr import bindings
    data, h = crop_setup(tmp_path)
    assert app_views(h)[0] == (384, 358)
    bit = {n: 1 << bindings.NAMES.index(n)
           for n in ("overlay", "menu_up", "menu_down", "menu_left", "menu_right", "menu_select")}
    block = h.studio
    top, mid, bottom = at_tangent(0.6, 0.5), at_tangent(0.6, 0.35), at_tangent(0.6, -0.5)
    try:
        write_angle(block, 0.0, mask=1)
        h.sleep(1100)
        assert h.cmd("appimage 0 1 0") == "ok"
        assert h.frame([top, mid, bottom])["colors"] == [GREEN, GREEN, GREEN]
        _press(h, block, bit["overlay"])
        _press(h, block, bit["menu_up"])     # табовете
        _press(h, block, bit["menu_right"])  # Hands
        _press(h, block, bit["menu_right"])  # View
        for _ in range(3):
            _press(h, block, bit["menu_down"])  # Outer, Inner, Top
        for _ in range(15):
            _press(h, block, bit["menu_left"])
        assert h.frame([top, mid, bottom])["colors"] == [BLACK, GREEN, GREEN]  # прегледът
        assert fov_mod.load(data / "fov.ini").up == pytest.approx(0.70)  # без Save файлът е същият
        for _ in range(3):
            _press(h, block, bit["menu_down"])  # Bottom, резолюцията, Save
        _press(h, block, bit["menu_select"])
        saved = fov_mod.load(data / "fov.ini")
        assert saved.up == pytest.approx(0.40) and saved.down == pytest.approx(0.70)
        assert saved.outer == pytest.approx(0.75) and saved.inner == pytest.approx(0.75)
        _press(h, block, bit["overlay"])  # затворен: без преглед, играта още е със старото поле
        assert h.frame([top, mid, bottom])["colors"] == [GREEN, GREEN, GREEN]
    finally:
        block.close()
    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    # резолюцията в прегледа: височината (0.40 + 0.70) / 2 от 512 = 282
    assert "fov preview: outer 0.750 inner 0.750 up 0.400 down 0.700 -> 384x282 per eye" in log
    assert "fov saved: outer 0.750 inner 0.750 up 0.400 down 0.700 (applies after the game restarts)" in log
    h2 = Harness(tmp_path)  # „рестарт на играта“
    assert app_views(h2)[0] == (384, 282)
    assert h2.quit() == 0


def test_fov_crop_without_composite_sends_game_layer(tmp_path):
    data, h = crop_setup(tmp_path, PRACING_NO_COMPOSITE="1")
    app_views(h)
    assert h.cmd("appimage 0 1 0") == "ok"
    f = h.frame([at_tangent(0.6, 0.5), at_tangent(0.85, 0.2)])
    assert f["layers"] == 2 and f["colors"] == [CLEAR, BLACK]  # играта е в своя слой, нашият носи само рамката
    assert h.quit() == 0


def test_layer_msaa_off_and_cost_log(tmp_path):
    data = tmp_path / "PRacing-MR"
    wheel_mesh.write_obj(hand_mesh("right"), data / "wheel.obj")
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    (data / "layer.ini").write_text("[layer]\nscale = 0.50\nmsaa = 1\n", encoding="ascii")  # стар файл
    h = Harness(tmp_path)
    for _ in range(5):
        f = h.frame([RIGHT, LEFT, CENTER])
    # без MSAA: на ръба (x = 0) няма частично покритие; старият ред scale се пренебрегва (пълна резолюция)
    assert f["colors"][:2] == [KEY, CLEAR] and f["colors"][2] in (KEY, CLEAR)
    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "512x512 per eye, antialiasing 1x" in log
    assert "our layer cost (end of session):" in log and "CPU" in log


def test_border_and_alpha_can_be_disabled(tmp_path):
    h = Harness(tmp_path, PRACING_NO_BORDER="1", PRACING_KEEP_APP_ALPHA="1")
    assert h.cmd("app 0.75 1") == "ok"
    f = h.frame([at_tangent(0.85, 0.2)])
    assert f["appflags"] & SOURCE_ALPHA and f["colors"] == [CLEAR]
    assert h.quit() == 0


def test_studio_shows_and_hides_hands_separately(setup):
    h, _ = setup
    h.hand("left", (0.2, 1.0, -0.35))  # лявата ръка, под волана вдясно
    left_palm = (0.2, 1.0, -0.35)
    block = h.studio
    try:
        write_angle(block, 0.0, mask=1 << shm.OBJ_WHEEL)
        h.sleep(1100)
        write_angle(block, 0.0, mask=1 << shm.OBJ_WHEEL)
        assert h.frame([RIGHT, left_palm])["colors"] == [KEY, CLEAR]  # само воланът
        write_angle(block, 0.0, mask=1 << shm.OBJ_HANDS)
        assert h.frame([RIGHT, left_palm])["colors"] == [CLEAR, KEY]  # само ръцете
        write_angle(block, 0.0, mask=0)
        f = h.frame([RIGHT, left_palm])
        assert not f["ours"] and f["layers"] == 1  # нищо за рисуване -> без нашия слой
        write_angle(block, 0.0, mask=(1 << shm.OBJ_WHEEL) | (1 << shm.OBJ_HANDS))
        assert h.frame([RIGHT, left_palm])["colors"] == [KEY, KEY]
    finally:
        block.close()
    assert h.quit() == 0


def test_runtime_without_hand_tracking_keeps_wheel(tmp_path):
    data = tmp_path / "PRacing-MR"
    wheel_mesh.write_obj(hand_mesh("right"), data / "wheel.obj")
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    h = Harness(tmp_path, HARNESS_NO_HAND_EXT="1")
    h.hand("right", HAND_C)
    f = h.frame([RIGHT, HAND_C])
    assert f["ours"] and f["colors"] == [KEY, CLEAR]
    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "runtime refused XR_EXT_hand_tracking" in log
    assert "hand tracking: not available in this runtime" in log


def test_hands_can_be_disabled_by_environment(tmp_path):
    data = tmp_path / "PRacing-MR"
    h = Harness(tmp_path, PRACING_NO_HANDS="1")
    h.hand("right", HAND_C)
    f = h.frame([HAND_C])
    assert f["ours"] and f["colors"] == [CLEAR]  # тестовите фигури на волана, но не и ръката
    assert h.quit() == 0
    assert "hand tracking: off" in (data / "layer.log").read_text(encoding="utf-8")


def test_studio_buttons_drive_layer_actions(setup):
    # Бутон от волана/бутон бокса: Studio праща бита на действието в споделената памет, слоят го изпълнява
    # (клавишите от bindings.ini не могат да се натиснат от теста; пътят след „натиснато“ е общ)
    from pracing_mr import bindings
    h, data = setup
    toggle = 1 << bindings.NAMES.index("wheel_toggle")
    block = h.studio
    try:
        write_angle(block, 0.0, mask=1)
        h.sleep(1100)  # слоят търси паметта веднъж в секунда
        write_angle(block, 0.0, mask=1)
        assert lit(h.frame()) == ["right"]
        write_angle(block, 0.0, mask=1, actions=toggle)
        h.frame()  # натиснат: скрива
        write_angle(block, 0.0, mask=1, actions=toggle)
        f = h.frame()  # още е задържан: не превключва пак
        assert f["colors"] == [CLEAR] * 4
        write_angle(block, 0.0, mask=1)
        h.frame()  # пуснат
        write_angle(block, 0.0, mask=1, actions=toggle)
        h.frame()
        write_angle(block, 0.0, mask=1)
        assert lit(h.frame()) == ["right"]  # второ натискане: пак се вижда
    finally:
        block.close()
    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "wheel hidden" in log and "wheel shown" in log


def test_bindings_file_is_loaded_and_bad_file_kept_out(tmp_path):
    from pracing_mr import bindings
    data = tmp_path / "PRacing-MR"
    keys = dict(bindings.DEFAULTS, pause="F9")
    bindings.save(keys, data / "bindings.ini")
    h = Harness(tmp_path)
    h.frame([CENTER])
    (data / "bindings.ini").write_text("[bindings]\npause = ctrl+Nope\n", encoding="ascii")
    h.sleep(700)
    h.frame([CENTER])
    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "bindings loaded" in log and "bindings.ini is invalid: keeping previous keys" in log


def test_wheel_out_of_view_sends_no_layer(tmp_path):
    # Воланът зад главата (очите гледат към -Z): нищо за рисуване -> нашият слой не се праща (VD не смесва
    # празен цял кадър); щом пак е отпред, се рисува
    data = tmp_path / "PRacing-MR"
    wheel_mesh.write_obj(hand_mesh("right"), data / "wheel.obj")
    placement.save(placement.WheelPlacement(0.0, 1.2, 0.5, 0.0, 0.0), data / "wheel_pose.ini")
    h = Harness(tmp_path)
    f = h.frame([])
    assert not f["ours"] and f["layers"] == 1
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    h.sleep(700)
    f = h.frame()
    assert f["ours"] and lit(f) == ["right"]
    assert h.quit() == 0
    assert "wheel out of view 1 frames" in (data / "layer.log").read_text(encoding="utf-8")


def test_border_color_changes_live(tmp_path):
    # Цветът на рамката от Studio (fov.ini border) се сменя, без да се рестартира играта
    data, h = crop_setup(tmp_path)
    app_views(h)
    assert h.cmd("appimage 0 1 0") == "ok"
    outside = at_tangent(0.85, 0.2)
    assert h.frame([outside])["colors"] == [BLACK]
    fov_mod.save(fov_mod.FovCrop(outer=0.75, inner=0.75, up=0.70, down=0.70, border=(255, 0, 0)), data / "fov.ini")
    h.sleep(700)
    assert h.frame([outside, at_tangent(0.6, 0.5)])["colors"] == [RED, GREEN]
    assert h.quit() == 0
    assert "border color 255 0 0" in (data / "layer.log").read_text(encoding="utf-8")


def test_border_covers_wheel_like_a_helmet(tmp_path):
    # Рамката е най-отгоре: воланът, който влезе в нея, не се вижда (като ръба на каска)
    data = tmp_path / "PRacing-MR"
    wheel_mesh.write_obj(hand_mesh("right"), data / "wheel.obj")
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    fov_mod.save(fov_mod.FovCrop(outer=0.2, inner=0.2, up=0.7, down=0.7, border=(255, 0, 0)), data / "fov.ini")
    h = Harness(tmp_path)
    app_views(h)
    assert h.cmd("appimage 0 1 0") == "ok"
    # RIGHT е на тангент ~0.26 > 0.2: в рамката -> червено, не ключ; самото начало на волана (0.07) е в играта
    near_axis = (0.005, 1.2, Z)
    assert h.frame([RIGHT, near_axis])["colors"] == [RED, KEY]
    assert h.quit() == 0


def write_helmet(data, **kw):
    from pracing_mr import helmet
    s = helmet.HelmetSettings(mode="builtin", color=(0, 0, 255), **kw)
    rgba = helmet.builtin(s, size=512)
    helmet.write_rgba(data / "helmet.rgba", rgba, helmet.DEFAULT_SPAN, helmet.DEFAULT_SPAN)
    return helmet.opening_window(rgba, helmet.DEFAULT_SPAN, helmet.DEFAULT_SPAN)


def test_nothing_shown_outside_the_car(setup):
    # 10.12: Studio чете играта; в менюто/зареждането (позната игра, не в колата) няма волан, ръце и каска
    h, data = setup
    write_helmet(data, width_deg=30, up_deg=20, down_deg=25)
    h.sleep(700)
    h.hand("right", (0.2, 1.2, -0.35))
    probes = [RIGHT, at_tangent(0.9, 0.0)]  # воланът, каската встрани
    assert h.frame(probes)["colors"][0] == KEY
    block = h.studio
    try:
        block.write(shm.FLAG_GAME_KNOWN, int(time.perf_counter() * 1e6), 0.0, 0.0, 3)
        h.sleep(100)
        f = h.frame(probes)
        assert not f["ours"] or f["colors"] == [CLEAR, CLEAR]
        block.write(shm.FLAG_GAME_KNOWN | shm.FLAG_IN_CAR, int(time.perf_counter() * 1e6), 0.0, 0.0, 3)
        h.sleep(100)
        wheel, side = h.frame(probes)["colors"]
        assert wheel == KEY and side[3] == 255  # пак воланът и каската
    finally:
        block.close()
    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "game: not in the car (menu, loading)" in log and "game: in the car" in log


def test_helmet_on_top_with_see_through_opening(setup):
    h, data = setup
    write_helmet(data, width_deg=30, up_deg=20, down_deg=25)
    h.sleep(700)  # слоят я зарежда на живо
    h.hand("right", (0.2, 1.2, -0.35))  # ръката вдясно, в каската (тангент ~0.66 > tan 30 = 0.58)
    f = h.frame([at_tangent(0.0, 0.0), at_tangent(0.9, 0.0), at_tangent(0.0, 0.6), RIGHT, (0.2, 1.2, -0.35)])
    open_c, side, top, wheel, hand = f["colors"]
    assert open_c == CLEAR  # през отвора: играта
    assert side[3] == 255 and side[2] > side[0] and top[3] == 255  # каската: плътна, синкава (затъмнена навън)
    assert wheel == KEY  # воланът е в отвора
    assert hand != KEY and hand[3] == 255  # ръката е зад каската: не се вижда
    # без файл: без каска
    (data / "helmet.rgba").unlink()
    h.sleep(700)
    assert h.frame([at_tangent(0.9, 0.0)])["colors"] == [CLEAR]
    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "helmet: 512x512" in log and "helmet off" in log


def test_helmet_window_crops_each_side_and_learns_display_fov(tmp_path):
    data = tmp_path / "PRacing-MR"
    wheel_mesh.write_obj(hand_mesh("right"), data / "wheel.obj")
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    fov_mod.save(fov_mod.FovCrop(window=(0.6, 0.6, 0.5, 0.4)), data / "fov.ini")
    h = Harness(tmp_path)
    size, fov = app_views(h)
    # първо пускане: полето на очите още не се знае -> полето се реже, резолюцията не
    assert size == (512, 512)
    assert [round(math.tan(a), 4) for a in fov] == [-0.6, 0.6, 0.5, -0.4]
    h.frame([CENTER])
    assert h.quit() == 0
    assert (data / "display_fov.ini").exists()
    h = Harness(tmp_path)
    size, _ = app_views(h)
    assert size == (307, 230)  # 512 * 1.2/2 и 512 * 0.9/2: същата плътност на пикселите
    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "window 0.60 0.60 0.50 0.40" in log and "display fov unknown" not in log


def test_studio_sees_game_running_and_can_read_log(tmp_path, monkeypatch):
    # Слоят държи layer.log: Studio го чете (последният ред в лентата долу), но не може да пише -> „играта е пусната“
    from pracing_mr import settings
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert not settings.game_running()  # още няма лог
    h = Harness(tmp_path)
    h.frame([CENTER])
    assert settings.game_running()
    assert "[pracing]" in settings.layer_log_path().read_text(encoding="utf-8")
    assert h.quit() == 0
    assert not settings.game_running()


def test_vertical_crop_asymmetric(tmp_path):
    # Нагоре и надолу поотделно (като отвора на каската): ръбът е точно на всеки от тях
    data = tmp_path / "PRacing-MR"
    fov_mod.save(fov_mod.FovCrop(up=0.5, down=0.8), data / "fov.ini")
    h = Harness(tmp_path)
    size, fov = app_views(h)
    assert math.tan(fov[2]) == pytest.approx(0.5, abs=1e-5) and math.tan(fov[3]) == pytest.approx(-0.8, abs=1e-5)
    assert size == (512, 333)  # без запомнено поле: средно (0.5 + 0.8) / 2 = 0.65
    assert h.cmd("appimage 0 1 0") == "ok"
    f = h.frame([at_tangent(0, 0.49), at_tangent(0, 0.51), at_tangent(0, -0.79), at_tangent(0, -0.81)])
    assert f["colors"] == [GREEN, BLACK, GREEN, BLACK]
    assert h.quit() == 0


@pytest.mark.parametrize("crop", [
    fov_mod.FovCrop(outer=0.75, inner=0.75, up=0.6, down=0.9),
    fov_mod.FovCrop(window=(0.6, 0.5, 0.5, 0.4)),
    fov_mod.FovCrop(outer=0.5, inner=0.5, up=0.8, down=0.7, window=(0.9, 0.3, 0.6, 0.9)),
])
def test_studio_predicts_game_resolution_like_the_layer(tmp_path, crop):
    # Studio показва колко пиксела ще рисува играта: същата сметка като слоя, от display_fov.ini, който пише слоят
    data = tmp_path / "PRacing-MR"
    fov_mod.save(crop, data / "fov.ini")
    h = Harness(tmp_path)
    app_views(h)
    h.frame([CENTER])  # слоят научава полето на очите и резолюцията
    assert h.quit() == 0
    display = fov_mod.load_display(data / "display_fov.ini")
    assert display is not None and (display.width, display.height) == (512, 512)
    h = Harness(tmp_path)
    size, _ = app_views(h)
    assert h.quit() == 0
    assert fov_mod.game_resolution(display, crop) == size


def test_composite_uses_released_image_when_game_renders_ahead(tmp_path):
    # iRacing (и др.) може да вземе следващото изображение, преди да е подало текущото: тогава в нашия слой трябва
    # да е последното ОСВОБОДЕНО (подаденото), не последното ВЗЕТО (то още се рисува -> трептене)
    data, h = crop_setup(tmp_path)
    app_views(h)
    assert h.cmd("appimage 0 1 0") == "ok"   # подаден зелен кадър
    assert h.cmd("appahead 1 0 0") == "ok"   # следващият се рисува в червено, още не е освободен
    inside = at_tangent(0.3, 0.2)
    assert h.frame([inside])["colors"] == [GREEN]
    assert h.cmd("apprelease") == "ok"
    assert h.frame([inside])["colors"] == [RED]
    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "game renders ahead" in log and "same texture 1" in log


def test_composite_side_by_side_texture_like_iracing(tmp_path):
    # iRacing: двете очи в една широка текстура (напр. 4608 = 2 x 2304); всяко око е в своя imageRect
    data, h = crop_setup(tmp_path)
    app_views(h)
    assert h.cmd("appsbs") == "ok"  # лявото око е в дясната (червена) половина
    f = h.frame([at_tangent(0.0, 0.0), at_tangent(-0.7, 0.6), at_tangent(0.7, -0.6)])
    assert f["colors"] == [RED, RED, RED]  # цялото ляво око: само от своята половина, без зелено от съседната
    assert h.quit() == 0
    assert "game texture 768x358" in (data / "layer.log").read_text(encoding="utf-8")


def test_composite_is_pixel_exact_sharp(tmp_path):
    # С нашето намалено поле картината омекваше спрямо FOV Tangent на VD (билинейно взимане с нецяло отместване).
    # Шахматна дъска от единични пиксели в играта -> в нашия слой само чисто черно и бяло, нито един сив пиксел.
    import numpy as np
    from PIL import Image
    data, h = crop_setup(tmp_path)
    app_views(h)
    assert h.cmd("appimage -1 0 0") == "ok"
    h.frame([])
    out = tmp_path / "eye.ppm"
    assert h.cmd(f"dump {out}") == "ok"
    assert h.quit() == 0
    rgb = np.asarray(Image.open(out).convert("RGB")).astype(int)
    hgt, wid = rgb.shape[:2]
    # вътрешността на картината на играта (тангент |x| < 0.7, |y| < 0.65 от 0.75 / 0.70): средата на кадъра;
    # само безцветните пиксели (тестовият волан в цвета на ключа също е там; първият опит го броеше за „сив“)
    box = rgb[int(hgt * 0.22):int(hgt * 0.78), int(wid * 0.18):int(wid * 0.82)]
    neutral = (box[..., 0] == box[..., 1]) & (box[..., 1] == box[..., 2])
    core = box[..., 0]
    grey = (neutral & (core > 8) & (core < 247)).sum()
    assert grey == 0, f"{grey} grey pixels: the game image is resampled"
    assert (core == 0).any() and (core == 255).any()
    # и съседните пиксели са различни (дъската е запазена, не размазана в едно)
    pairs = neutral[:, 1:] & neutral[:, :-1]
    assert (np.abs(np.diff(core, axis=1))[pairs] > 200).mean() > 0.99


def test_composite_uses_the_game_eye_pose(tmp_path):
    # При композиране нашият слой носи картината на играта: трябва да е с позата, с която играта е рисувала, а не с
    # нашата (по-късна) — иначе VD я досмята спрямо друга поза и при движение на главата „сече“ (iRacing)
    data, h = crop_setup(tmp_path)
    app_views(h)
    assert h.cmd("appimage 0 1 0") == "ok"
    assert h.cmd("appturn 10") == "ok"  # играта е рисувала с глава, завъртяна на 10 градуса
    f = h.frame([])
    assert f["ours"] and f["layers"] == 1
    assert f["oy"] == pytest.approx(math.sin(math.radians(5)), abs=1e-4)  # кватернион: половината ъгъл
    assert h.quit() == 0


def test_without_composite_layer_keeps_runtime_pose(setup):
    h, _ = setup
    assert h.cmd("app 1 0") == "ok"
    f = h.frame([])
    assert f["ours"] and f["oy"] == pytest.approx(0.0, abs=1e-6)
    assert h.quit() == 0


@pytest.mark.parametrize("dw", [1, -1, 3])
def test_composite_has_no_seam_when_game_size_differs(tmp_path, dw):
    # „Невидима линия по средата; при движение всичко се отмества с малко“: играта рисува с пиксел-два по-широко
    # от мястото си -> разпределянето на разликата повтаряше/прескачаше колона (шев). Сега: точно 1:1.
    import numpy as np
    from PIL import Image
    data, h = crop_setup(tmp_path)
    app_views(h)
    assert h.cmd(f"appsize {dw} 0") == "ok"
    assert h.cmd("appimage -1 0 0") == "ok"
    h.frame([])
    out = tmp_path / "eye.ppm"
    assert h.cmd(f"dump {out}") == "ok"
    assert h.quit() == 0
    rgb = np.asarray(Image.open(out).convert("RGB")).astype(int)
    hgt, wid = rgb.shape[:2]
    box = rgb[int(hgt * 0.22):int(hgt * 0.78), int(wid * 0.18):int(wid * 0.82)]
    neutral = (box[..., 0] == box[..., 1]) & (box[..., 1] == box[..., 2])
    v = box[..., 0]
    pairs = neutral[:, 1:] & neutral[:, :-1]
    same = (np.abs(np.diff(v, axis=1)) < 50) & pairs
    cols = np.nonzero(same.sum(axis=0) > same.shape[0] // 4)[0]
    assert len(cols) == 0, f"duplicated/skipped columns at {cols}"


@pytest.mark.parametrize("dh", [1, -1, 2])
def test_composite_has_no_horizontal_seam(tmp_path, dh):
    # Шевът в очилата беше хоризонтален: повторен/прескочен РЕД, когато височината на играта се различава с пиксел
    import numpy as np
    from PIL import Image
    data, h = crop_setup(tmp_path)
    app_views(h)
    assert h.cmd(f"appsize 0 {dh}") == "ok"
    assert h.cmd("appimage -1 0 0") == "ok"
    h.frame([])
    out = tmp_path / "eye.ppm"
    assert h.cmd(f"dump {out}") == "ok"
    assert h.quit() == 0
    rgb = np.asarray(Image.open(out).convert("RGB")).astype(int)
    hgt, wid = rgb.shape[:2]
    box = rgb[int(hgt * 0.22):int(hgt * 0.78), int(wid * 0.18):int(wid * 0.82)]
    neutral = (box[..., 0] == box[..., 1]) & (box[..., 1] == box[..., 2])
    v = box[..., 0]
    pairs = neutral[1:, :] & neutral[:-1, :]
    same = (np.abs(np.diff(v, axis=0)) < 50) & pairs
    rows = np.nonzero(same.sum(axis=1) > same.shape[1] // 4)[0]
    assert len(rows) == 0, f"duplicated/skipped rows at {rows}"


def test_hand_hold_off_disappears_at_once(setup):
    # hold_ms 0 в Studio: както преди v0.9.8, изгубената ръка изчезва веднага
    h, data = setup
    hands.save(hands.HandStyle(hold_ms=0), data / "hands.ini")
    h.sleep(700)
    h.hand("right", HAND_C)
    assert h.frame([HAND_C])["colors"] == [KEY]
    h.hand("right")
    assert h.frame([HAND_C])["colors"] == [CLEAR]
    assert h.quit() == 0
    assert "hold 0 ms" in (data / "layer.log").read_text(encoding="utf-8")


# --- Ръкавици (24.12, glove_hold.h) ---
# Лявата ръка държи волана отляво (моделът „right“ е отдясно и не ѝ пречи). +90° = надясно: ръката отива горе.
GRIP_HAND = (-0.13, 1.2, -0.45)
GRIP_UP = (0.0, 1.33, -0.45)


def hold_wheel_then_lose_it(h, data, **style):
    hands.save(hands.HandStyle(hold_ms=300, **style), data / "hands.ini")
    h.sleep(700)
    h.hand("left", GRIP_HAND)
    for _ in range(12):  # ~0.4 s хватка
        assert h.frame([GRIP_HAND])["ours"]
        h.sleep(30)
    h.hand("left")
    for _ in range(12):  # изгубена за ~0.7 s, над hold_ms; кадрите вървят, както в игра
        h.frame([GRIP_HAND])
        h.sleep(60)


def wheel_to(h, deg):
    h.studio.write(0, int(time.perf_counter() * 1e6), deg, 0.0, (1 << shm.OBJ_WHEEL) | (1 << shm.OBJ_HANDS))


def test_gloves_lost_hand_stays_and_turns_with_the_wheel(setup):
    h, data = setup
    hold_wheel_then_lose_it(h, data, gloves=True)
    assert h.frame([GRIP_HAND, GRIP_UP])["colors"] == [KEY, CLEAR]
    wheel_to(h, 90.0)
    assert h.frame([GRIP_HAND, GRIP_UP])["colors"] == [CLEAR, KEY]
    # Очилата пак я виждат, другаде: важи истинската
    h.hand("left", HAND_C)
    assert h.frame([HAND_C, GRIP_UP])["colors"] == [KEY, CLEAR]
    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    for expected in ["gloves on", "gloves: left hand lost on the wheel, held there", "gloves: left hand let go after",
                     "gloves: held on the wheel this session: left 1 times"]:
        assert expected in log, expected


@pytest.mark.parametrize("style", [dict(gloves=False), dict(gloves=True, mode="silhouette")])
def test_gloves_off_or_silhouette_hand_disappears(setup, style):
    # Без отметката: както досега (hold_ms, после я няма). При силует: призракът щеше да се вижда, затова изчезва
    h, data = setup
    hold_wheel_then_lose_it(h, data, **style)
    assert h.frame([GRIP_HAND])["colors"] == [CLEAR]
    assert h.quit() == 0
    assert "lost on the wheel" not in (data / "layer.log").read_text(encoding="utf-8")


# --- Целите ръце (30.12, arms.h): лакътят и рамото от XR_FB_body_tracking ---
ARM_HAND, ARM_ELBOW, ARM_SHOULDER = (-0.2, 1.3, -0.5), (-0.25, 1.01, -0.5), (-0.02, 0.86, -0.5)  # 25 и 27.5 см
FOREARM, UPPER_ARM = (-0.225, 1.13, -0.5), (-0.135, 0.935, -0.5)


def arms_setup(tmp_path, arms=True, env=None, **style):
    data = tmp_path / "PRacing-MR"
    wheel_mesh.write_obj(hand_mesh("right"), data / "wheel.obj")
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    hands.save(hands.HandStyle(arms=arms, **style), data / "hands.ini")  # преди старта на „играта“
    return Harness(tmp_path, **(env or {})), data


def test_arms_from_the_hand_to_the_shoulder(tmp_path):
    h, data = arms_setup(tmp_path)
    h.hand("left", ARM_HAND)
    assert h.frame([ARM_HAND, FOREARM, UPPER_ARM])["colors"] == [KEY, CLEAR, CLEAR]  # още няма данни за тялото
    h.arm("left", ARM_ELBOW, ARM_SHOULDER)
    assert h.frame([ARM_HAND, FOREARM, UPPER_ARM])["colors"] == [KEY, KEY, KEY]
    h.arm("left", ARM_ELBOW)  # рамото не се вижда: до лакътя
    assert h.frame([FOREARM, ARM_ELBOW, UPPER_ARM])["colors"] == [KEY, KEY, CLEAR]
    hands.save(hands.HandStyle(arms=False), data / "hands.ini")
    h.sleep(700)
    assert h.frame([ARM_HAND, FOREARM])["colors"] == [KEY, CLEAR]
    hands.save(hands.HandStyle(arms=True), data / "hands.ini")  # включена при старта: сега важи веднага
    h.sleep(700)
    assert h.frame([ARM_HAND, FOREARM])["colors"] == [KEY, KEY]
    assert h.quit() == 0  # и проследяването на тялото е освободено (live_trackers=0)
    log = (data / "layer.log").read_text(encoding="utf-8")
    for expected in ["arms: ready", "arms: left elbow found, 25.0 cm from the wrist, shoulder 27.5 cm further",
                     "arms: left shown in 3 of 4 frames with a hand (0 from the last good elbow)"]:
        assert expected in log, expected


def test_arms_in_the_silhouette(tmp_path):
    h, _data = arms_setup(tmp_path, mode="silhouette")
    h.hand("left", ARM_HAND)
    h.arm("left", ARM_ELBOW, ARM_SHOULDER)
    forearm, upper, outside = h.frame([FOREARM, UPPER_ARM, (-0.4, 1.13, -0.5)])["colors"]
    assert forearm not in (KEY, CLEAR) and upper not in (KEY, CLEAR) and outside == CLEAR
    assert h.quit() == 0


def test_arm_of_a_lost_hand_stays_with_the_gloves(tmp_path):
    # Изгубена ръка: Virtual Desktop праща лакътя другаде. Ръкавиците държат ръката, а тя пази последния добър лакът
    h, data = arms_setup(tmp_path)
    elbow = (GRIP_HAND[0] - 0.02, GRIP_HAND[1] - 0.28, Z)
    h.arm("left", elbow)
    hold_wheel_then_lose_it(h, data, gloves=True, arms=True)
    middle = (GRIP_HAND[0] - 0.01, GRIP_HAND[1] - 0.16, Z)
    assert h.frame([GRIP_HAND, middle])["colors"] == [KEY, KEY]
    h.arm("left", (0.3, 0.7, Z))
    assert h.frame([GRIP_HAND, middle, (0.15, 0.85, Z)])["colors"] == [KEY, KEY, CLEAR]
    h.hand("left", ARM_HAND)  # пак се вижда, другаде, и лакътят е верен
    h.arm("left", ARM_ELBOW)
    assert h.frame([ARM_HAND, FOREARM, middle])["colors"] == [KEY, KEY, CLEAR]
    assert h.quit() == 0


@pytest.mark.parametrize("arms", [False, True])
def test_no_arms_keeps_the_hands_as_before(tmp_path, arms):
    # Изключени: слоят изобщо не иска проследяване на тялото. Включени, но runtime-ът го няма: остават китките
    h, data = arms_setup(tmp_path, arms=arms, env={"HARNESS_NO_BODY_EXT": "1"})
    h.hand("left", ARM_HAND)
    h.arm("left", ARM_ELBOW, ARM_SHOULDER)
    assert h.frame([ARM_HAND, FOREARM])["colors"] == [KEY, CLEAR]
    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert ("runtime refused XR_FB_body_tracking" in log) == arms and "hand tracking: ready" in log


def test_fov_crop_outer_inner_separately(tmp_path):
    """27.11: навън и навътре поотделно. Лявото око: навън (вляво) 50 %, навътре (вдясно) цялото -> ширината
    пада по сбора на тангентите (0.5 + 1) / 2 = 0.75; Studio вижда в fov_state.ini какво сме дали."""
    data = tmp_path / "PRacing-MR"
    wheel_mesh.write_obj(hand_mesh("right"), data / "wheel.obj")
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    fov_mod.save(fov_mod.FovCrop(outer=0.5, inner=1.0), data / "fov.ini")
    h = Harness(tmp_path)
    size, fov = app_views(h)
    assert math.tan(fov[0]) == pytest.approx(-0.5, abs=1e-5) and math.tan(fov[1]) == pytest.approx(1.0, abs=1e-5)
    assert size == (384, 512)
    h.frame([CENTER])
    assert h.quit() == 0
    from pracing_mr import fov_check
    st = fov_check.load_state(data / "fov_state.ini")
    assert math.tan(st["given"][0]) == pytest.approx(-0.5, abs=1e-4) and st["game"] == st["given"]


def test_without_studio_only_fov_crop(tmp_path):
    """04.12 (потребителят): без пуснато Studio воланът и ръцете бяха видими и трябваше да се спират на ръка.
    Сега без Studio: само намаленото поле (играта в нашия слой, черно отвън); без волан, ръце и каска.
    Studio тръгне -> всичко както е зададено; Studio спре (над 3 s) -> пак само полето."""
    data = tmp_path / "PRacing-MR"
    wheel_mesh.write_obj(hand_mesh("right"), data / "wheel.obj")
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    fov_mod.save(fov_mod.FovCrop(outer=0.75, inner=0.75, up=0.70, down=0.70), data / "fov.ini")
    write_helmet(data, width_deg=30, up_deg=20, down_deg=25)
    h = Harness(tmp_path, studio=False)
    app_views(h)                       # първи кадър: сесията и swapchain-ите на играта
    assert h.cmd("appimage 0 1 0") == "ok"
    h.hand("right", (0.2, 1.2, -0.35))
    probes = [at_tangent(0.1, 0.1), at_tangent(0.85, 0.2), RIGHT, (0.2, 1.2, -0.35), at_tangent(0.6, 0.0)]
    h.frame(probes)
    f = h.frame(probes)
    # играта в полето, черно отвън (рамката е част от рязането); на мястото на волана и ръката: играта; без каска
    assert f["ours"] and f["colors"] == [GREEN, BLACK, GREEN, GREEN, GREEN], f["colors"]
    studio = FakeStudio(TEST_SHM)
    try:
        h.sleep(1100)                  # слоят търси паметта веднъж в секунда
        f = h.frame([RIGHT, at_tangent(0.6, 0.0)])
        assert f["colors"][0] == KEY                      # воланът
        assert f["colors"][1] not in (GREEN, CLEAR)       # каската (отворът е до 30°: тангент 0.6 е в нея)
        studio.stop()                  # Studio е затворено
        h.sleep(3300)
        f = h.frame([RIGHT, at_tangent(0.6, 0.0), at_tangent(0.85, 0.2)])
        assert f["colors"] == [GREEN, GREEN, BLACK], f["colors"]
    finally:
        studio.stop()
    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "studio running: wheel, hands and helmet as set in studio" in log
    assert "studio not running: wheel, hands and helmet off (fov crop stays)" in log


QUEST3_LEFT = (-0.942478, 0.698132, 0.767945, -0.959931)     # display_fov.ini на потребителя (VD, Quest 3)


def test_fov_crop_on_quest3_asymmetric_display(tmp_path, crop=(0.74, 0.76, 0.76, 0.64)):
    """05.12 (потребителят: „точката на въртене е зад очите ми“ с намаленото поле): стендът досега беше само със
    симетрично поле ±45°. С несиметричното поле на Quest 3 (лявото око: 54° навън, 40° навътре) и неговите проценти
    (fov.ini: outer 0.74, inner 0.76, up 0.76, down 0.64): картината на играта трябва да е точно там, където
    играта я е рисувала: ръбовете на всяка страна и средата ѝ (по x и по y) на тангентите от полето на играта."""
    data = tmp_path / "PRacing-MR"
    wheel_mesh.write_obj(hand_mesh("right"), data / "wheel.obj")
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    out, inn, up, down = crop
    fov_mod.save(fov_mod.FovCrop(outer=out, inner=inn, up=up, down=down), data / "fov.ini")
    h = Harness(tmp_path, HARNESS_FOV=",".join(str(v) for v in QUEST3_LEFT))
    _, fov = app_views(h)
    L, R, U, D = (math.tan(v) for v in QUEST3_LEFT)
    exp = (L * out, R * inn, U * up, D * down)                 # лявото око: навън = наляво
    assert np.allclose([math.tan(v) for v in fov], exp, atol=1e-4), (fov, exp)
    xm, ym = (exp[0] + exp[1]) / 2, (exp[2] + exp[3]) / 2     # средата на картината на играта (тангенти)
    e = 0.02
    # ръбовете: вътре играта, вън черно
    assert h.cmd("appimage 0 1 0") == "ok"
    f = h.frame([at_tangent(exp[0] + e, ym), at_tangent(exp[0] - e, ym), at_tangent(exp[1] - e, ym),
                 at_tangent(exp[1] + e, ym), at_tangent(xm, exp[2] - e), at_tangent(xm, exp[2] + e),
                 at_tangent(xm, exp[3] + e), at_tangent(xm, exp[3] - e)])
    assert f["colors"] == [GREEN, BLACK] * 4, f["colors"]
    # средата по y: горе червено, долу зелено; по x: ляво червено, дясно зелено
    assert h.cmd("appimage 1 0 0 0 1 0") == "ok"
    f = h.frame([at_tangent(xm, ym + e), at_tangent(xm, ym - e)])
    assert f["colors"] == [RED, GREEN], f["colors"]
    assert h.cmd("appimage 1 0 0 0 1 0 cols") == "ok"
    f = h.frame([at_tangent(xm - e, ym), at_tangent(xm + e, ym), at_tangent(exp[0] + e, exp[2] - e),
                 at_tangent(exp[1] - e, exp[3] + e)])
    assert f["colors"] == [RED, GREEN, RED, GREEN], f["colors"]
    assert h.quit() == 0


def _gaze(h) -> dict:
    line = h.cmd("gaze")
    assert line.startswith("gaze "), line
    out = {}
    for kv in line.split()[1:]:
        k, v = kv.split("=")
        out[k] = [float(x) for x in v.split(",")] if "," in v else v
    return out


def test_gaze_emulation(tmp_path):
    """09.12 (потребителят): Quest 3 няма очи, iRacing (foveated) рисува остро в средата -> таванът остър, воланът
    не. Слоят подава поглед през XR_EXT_eye_gaze_interaction: главата, наведена с `pitch` (gaze.ini).
    Стендът: главата е в (0, 1.2, 0), завъртяна наляво с 30°; runtime-ът няма очи (невалиден поглед)."""
    data = tmp_path / "PRacing-MR"
    data.mkdir(parents=True)
    gaze_mod.save(gaze_mod.Gaze(True, -15), data / "gaze.ini")       # както го пише Studio
    h = Harness(tmp_path, studio=False, HARNESS_GAZE_EXT="1")
    g = _gaze(h)
    # потребителят сменя наклона в Studio по време на игра -> важи без рестарт (слоят гледа файла на 0.5 s)
    gaze_mod.save(gaze_mod.Gaze(True, 10), data / "gaze.ini")
    h.sleep(600)
    h.frame()
    up = _gaze(h)
    h.quit()
    assert up["dir"][1] == pytest.approx(math.sin(math.radians(10)), abs=1e-3), up["dir"]
    assert g["sys"] == "1" and g["suggest"] == "0" and g["active"] == "1"
    assert int(g["flags"], 16) == 0xF                    # валидна и проследявана
    assert g["time"] != "0"                              # XrEyeGazeSampleTimeEXT попълнено
    yaw, pitch = math.radians(30), math.radians(-15)
    want = (-math.sin(yaw) * math.cos(pitch), math.sin(pitch), -math.cos(yaw) * math.cos(pitch))
    assert g["dir"] == pytest.approx(want, abs=1e-3), g["dir"]
    assert g["pos"] == pytest.approx((0, 1.2, 0), abs=1e-4)
    log = (data / "layer.log").read_text(encoding="utf-8", errors="replace")
    assert "gaze: emulation on (pitch -15.0 deg), game enabled XR_EXT_eye_gaze_interaction" in log
    assert "(eye gaze)" in log and "gaze: first emulated gaze given to the game" in log


def test_gaze_off_passes_through(tmp_path):
    """Без gaze.ini (или игра без разширението): нищо не се пипа, играта вижда това, което дава runtime-ът."""
    h = Harness(tmp_path, studio=False, HARNESS_GAZE_EXT="1")       # без файл
    g = _gaze(h)
    h.quit()
    assert (g["sys"], g["active"], int(g["flags"], 16)) == ("0", "0", 0)
    data = tmp_path / "PRacing-MR"
    (data / "gaze.ini").write_text("[gaze]\non = 1\npitch = -15\n")
    h = Harness(tmp_path, studio=False)                              # играта не иска разширението
    g = _gaze(h)
    h.quit()
    assert (g["sys"], g["active"], int(g["flags"], 16)) == ("0", "0", 0)


# ---------- ръцете за играта (12.12, game_hands.h) ----------

def _ctrl(h, side, x, y, z, yaw=0.0, squeeze=0.0, trigger=0.0):
    assert h.cmd(f"controller {side} {x} {y} {z} {yaw} {squeeze} {trigger}") == "ok"
    h.frame([])


def test_hands_hidden_from_the_game(setup):
    # 12.12 (потребителят): ръцете като устройство за играта правят проблеми. По подразбиране (hide_hands 1) играта не
    # вижда ставите, а „контролерът“ на ръка, която се следи от камерите (жестът на VD), е неактивен.
    h, data = setup
    assert h.cmd("appinput touch") == "appinput attach=0 sets=1 touch_bindings=2"
    _ctrl(h, "right", 0.2, 1.0, -0.4, trigger=1)
    assert h.cmd("appread") == "appread trigger=1,1.00 aim=1 hand=0"   # истински контролер: играта го получава
    h.hand("right", (0.2, 1.0, -0.4))                                     # ръката се следи: жест
    h.frame([])
    assert h.cmd("appread") == "appread trigger=0,0.00 aim=0 hand=0"
    h.hand("right")                                                       # пак контролер
    h.frame([])
    assert h.cmd("appread") == "appread trigger=1,1.00 aim=1 hand=0"
    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "game hands: hidden from the game" in log and "right hand tracked by the cameras" in log
    assert "controller reads hidden from the game" in log


def test_hands_can_be_given_to_the_game(tmp_path):
    # hide_hands 0: играта получава всичко, и ставите, и жеста като контролер
    data = tmp_path / "PRacing-MR"
    data.mkdir()
    (data / "layer.ini").write_text("[layer]\nhide_hands = 0\n", encoding="ascii")
    h = Harness(tmp_path)
    assert h.cmd("appinput touch") == "appinput attach=0 sets=1 touch_bindings=2"
    _ctrl(h, "right", 0.2, 1.0, -0.4, trigger=1)
    h.hand("right", (0.2, 1.0, -0.4))
    h.frame([])
    assert h.cmd("appread") == "appread trigger=1,1.00 aim=1 hand=1"
    assert h.quit() == 0
    assert "the game gets them (hide_hands 0)" in (data / "layer.log").read_text(encoding="utf-8")


SETTLE_MS = 3100   # 28.12: до 3 s от първата картина скокът е от зареждането (kSpaceSettle) и не се следва


def test_wheel_stays_in_the_room_when_vd_resets_the_space(setup):
    # 09.12 (AC): свалени и сложени очила -> VD нулира, STAGE се мести с 238 мм (без поза в събитието), воланът
    # оставаше на старите координати. 11.12-15.12 нарочно не следвахме нулирането (воланът в кокпита); 15.12
    # потребителят: „махаме ресета от Meta бутона“ -> воланът пак остава в стаята, кокпитът се подравнява с бутона.
    h, data = setup
    h.frame([])
    h.sleep(SETTLE_MS)
    assert h.cmd("recenter 0.1 -0.238 0 30 1") == "ok"
    h.frame([])
    h.frame([])
    assert h.quit() == 0
    p = placement.load(data / "wheel_pose.ini")
    c, s_ = math.cos(math.radians(30)), math.sin(math.radians(30))
    # старото място (0, 1.2, Z), завъртяно на 30° около вертикалата и изместено -> новите координати
    assert (p.x, p.y, p.z) == pytest.approx((Z * s_ + 0.1, 1.2 - 0.238, Z * c), abs=1e-3)
    assert p.yaw_deg == pytest.approx(30.0, abs=0.1)
    assert "wheel follows the space reset" in (data / "layer.log").read_text(encoding="utf-8")


def test_space_jump_before_the_event_counts_too(setup):
    # в лога на AC скокът е 10 ms преди събитието
    h, data = setup
    h.frame([])
    h.sleep(SETTLE_MS)
    h.cmd("recenter 0 -0.2 0 0 0")
    h.frame([])                                   # скокът: чака събитие
    assert placement.load(data / "wheel_pose.ini").y == pytest.approx(1.2)
    h.cmd("spaceevent")
    h.frame([])
    assert h.quit() == 0
    assert placement.load(data / "wheel_pose.ini").y == pytest.approx(1.0, abs=1e-3)


def test_wrong_head_pose_far_away_does_not_move_the_wheel(setup):
    # 18.12 (AC EVO + OFXR, при старта): главата на 19.6 м и обратно, после събитие за смяна; воланът отиде на 20 м.
    # Скок над 3 м е грешна поза: и двете половини се отказват.
    h, data = setup
    h.frame([])
    h.cmd("recenter 6 16 -11 0 0")                # грешната поза
    h.frame([])
    h.cmd("recenter -6 -16 11 0 0")               # и обратно
    h.frame([])
    h.cmd("spaceevent")
    h.frame([])
    assert h.quit() == 0
    w = placement.load(data / "wheel_pose.ini")
    assert w.y == pytest.approx(1.2) and abs(w.x) < 1 and abs(w.z) < 1
    assert "space jump ignored: wrong head pose" in (data / "layer.log").read_text(encoding="utf-8")


def test_space_reset_moves_the_saved_pose_too(setup):
    # 15.12: Save в overlay-а пази позата в координатите на STAGE; след нулиране Load трябва да върне волана на
    # същото място в стаята, т.е. записаната поза се мести със същото (тук: 0.2 м надолу).
    h, data = setup
    (data / "wheel_pose_saved.ini").write_text(placement.format_placement(
        placement.WheelPlacement(x=0.3, y=1.1, z=-0.5)), encoding="utf-8")
    h.frame([])
    h.sleep(SETTLE_MS)
    h.cmd("recenter 0 -0.2 0 0 1")
    h.frame([])
    assert h.quit() == 0
    saved = placement.load(data / "wheel_pose_saved.ini")
    assert (saved.x, saved.y, saved.z) == pytest.approx((0.3, 0.9, -0.5), abs=1e-3)


def test_jump_while_the_game_loads_moves_nothing(setup):
    # 28.12 (AC, лога на потребителя): с първата картина STAGE скочи с 1.26 м със събитие за нулиране; воланът отиде
    # на 2.14 м височина и записаното място (Save) се развали. Скокът при старта не мести нищо.
    h, data = setup
    saved = placement.format_placement(placement.WheelPlacement(x=0.3, y=1.1, z=-0.5))
    (data / "wheel_pose_saved.ini").write_text(saved, encoding="utf-8")
    h.frame([])
    h.cmd("recenter 0.3 1.2 0.2 15 1")
    for _ in range(3):
        h.frame([])
    assert h.quit() == 0
    p = placement.load(data / "wheel_pose.ini")
    assert (p.x, p.y, p.z, p.yaw_deg) == pytest.approx((0.0, 1.2, Z, 0.0))
    assert (data / "wheel_pose_saved.ini").read_text(encoding="utf-8") == saved
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "space reset while the game starts: the wheel stays" in log and "wheel follows" not in log


def test_saved_position_survives_resets_with_one_recenter(setup):
    # 28.12 (потребителят): „save съм веднъж правилно разположение, после ние трябва да го следваме“. Save, после
    # пространството се мести и със събитие, и без; един Recenter от същото място връща волана точно спрямо човека,
    # Load също, а файловете на Save не са пипани. Наклонът на волана (pitch) също остава.
    from pracing_mr import bindings
    h, data = setup
    bit = {n: 1 << bindings.NAMES.index(n) for n in ("overlay", "menu_down", "menu_select", "recenter")}
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, -12.0), data / "wheel_pose.ini")
    block = h.studio
    try:
        write_angle(block, 0.0, mask=1)
        h.sleep(1100)
        h.frame([])
        _press(h, block, bit["overlay"])
        for _ in range(9):                       # -> Save this position
            _press(h, block, bit["menu_down"])
        _press(h, block, bit["menu_select"])
        files = [(data / n).read_bytes() for n in ("wheel_pose_saved.ini", "seat_saved.ini")]
        h.sleep(SETTLE_MS)
        write_angle(block, 0.0, mask=1)
        assert h.cmd("recenter 0.4 -0.3 0.1 0 1") == "ok"      # Meta: следва се
        h.frame([])
        h.frame([])
        h.sleep(1600)                            # след прозореца на събитието (after_s)
        write_angle(block, 0.0, mask=1)
        assert h.cmd("recenter 0.1 0.5 0 30 0") == "ok"        # разместване без събитие: не се следва
        h.frame([])
        _press(h, block, bit["recenter"])
        p = placement.load(data / "wheel_pose.ini")
        _press(h, block, bit["menu_down"])       # -> Last saved position
        _press(h, block, bit["menu_select"])
        again = placement.load(data / "wheel_pose.ini")
    finally:
        block.close()
    assert h.quit() == 0
    # старото място, изместено с първото и после завъртяно на 30° и изместено с второто
    c, s_ = math.cos(math.radians(30)), math.sin(math.radians(30))
    x, z = 0.4, Z + 0.1
    want = (x * c + z * s_ + 0.1, 1.2 - 0.3 + 0.5, -x * s_ + z * c)
    for w in (p, again):
        assert (w.x, w.y, w.z) == pytest.approx(want, abs=2e-3)
        assert (w.yaw_deg, w.pitch_deg) == pytest.approx((30.0, -12.0), abs=0.1)
    assert files == [(data / n).read_bytes() for n in ("wheel_pose_saved.ini", "seat_saved.ini")]


def test_head_jump_without_space_event_does_not_move_the_wheel(setup):
    # бързо завъртане/загубено проследяване без нулиране: воланът си стои
    h, data = setup
    h.frame([])
    h.cmd("recenter 0 0.3 0 40 0")
    for _ in range(3):
        h.frame([])
    assert h.quit() == 0
    p = placement.load(data / "wheel_pose.ini")
    assert (p.x, p.y, p.z, p.yaw_deg) == pytest.approx((0.0, 1.2, Z, 0.0))
    assert "wheel follows" not in (data / "layer.log").read_text(encoding="utf-8")


def _press(h, block, bit):
    write_angle(block, 0.0, mask=1)   # Studio пише постоянно: преди натискането бутонът се вижда пуснат
    h.frame([])
    write_angle(block, 0.0, mask=1, actions=bit)
    h.frame([])
    write_angle(block, 0.0, mask=1)
    h.frame([])


def test_pause_button_also_resumes(setup):
    # 31.12 (потребителят): бутонът от бутон бокса паузираше слоя, но не можеше да го пусне (само клавиатурата)
    from pracing_mr import bindings
    h, data = setup
    bit = 1 << bindings.NAMES.index("pause")
    block = h.studio
    try:
        write_angle(block, 0.0, mask=1)
        h.sleep(1100)
        h.frame([])
        for _ in range(4):
            _press(h, block, bit)
    finally:
        block.close()
    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert log.count("layer PAUSED") == 2 and log.count("layer resumed") == 2


def test_held_button_is_not_a_new_press_after_studio_was_silent(setup):
    # 31.12 (потребителят: „само се паузира“): ключе на PXN стои включено, Studio замълча за над секунда -> пауза
    from pracing_mr import bindings
    h, data = setup
    bit = 1 << bindings.NAMES.index("pause")
    block = h.studio
    log = lambda: (data / "layer.log").read_text(encoding="utf-8")
    try:
        write_angle(block, 0.0, mask=1, actions=bit)   # включено още преди играта
        h.sleep(1100)
        for _ in range(3):
            write_angle(block, 0.0, mask=1, actions=bit)
            h.frame([])
        assert "layer PAUSED" not in log()
        with block.lock:                               # Studio мълчи (иначе FakeStudio пише само на 0.3 s)
            h.sleep(1300)
            h.frame([])
            h.frame([])
        for _ in range(3):
            write_angle(block, 0.0, mask=1, actions=bit)
            h.frame([])
        assert log().count("studio data: live") == 2 and "layer PAUSED" not in log()
        write_angle(block, 0.0, mask=1)
        h.frame([])
        _press(h, block, bit)                          # истинско натискане след това работи
    finally:
        block.close()
    assert h.quit() == 0
    assert log().count("layer PAUSED") == 1


def test_recenter_brings_the_wheel_back_to_the_seat(setup):
    # 10.12 (потребителят): рецентрираш, наместваш волана; после пространството се разместя (свалени очила)
    # -> воланът е на грешно място в стаята. Второ рецентриране (действието, Ctrl+Alt+Space) от същото място
    # (главата пак в позиция за каране) го връща точно там: изместването на главата = изместването на пространството.
    from pracing_mr import bindings
    h, data = setup
    rc = 1 << bindings.NAMES.index("recenter")
    block = h.studio
    try:
        write_angle(block, 0.0, mask=1)
        h.sleep(1100)  # слоят търси паметта веднъж в секунда
        _press(h, block, rc)
        assert (data / "seat.ini").exists()
        assert placement.load(data / "wheel_pose.ini").y == pytest.approx(1.2)   # първото: само запомня
        assert h.cmd("recenter 0.1 -0.238 0 30 0") == "ok"   # разместване без събитие: слоят не го следва
        h.frame([])
        assert placement.load(data / "wheel_pose.ini").y == pytest.approx(1.2)
        _press(h, block, rc)
        h.sleep(1100)
        for _ in range(3):
            h.frame([])
    finally:
        block.close()
    assert h.quit() == 0
    p = placement.load(data / "wheel_pose.ini")
    c, s_ = math.cos(math.radians(30)), math.sin(math.radians(30))
    # старото място (0, 1.2, Z), завъртяно на 30° около вертикалата и изместено -> новите координати
    assert (p.x, p.y, p.z) == pytest.approx((Z * s_ + 0.1, 1.2 - 0.238, Z * c), abs=1e-3)
    assert p.yaw_deg == pytest.approx(30.0, abs=0.1)
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert log.count("recenter +") >= 3        # 30.12: главата и малко след натискането
    assert "recenter (action): seat saved" in log and "recenter (action): wheel to the seat" in log


def test_small_reset_is_followed_too(setup):
    # 29.12 (iRacing, лога): нулиране с 3 см и 10° е под границите за скок (5 см, 15°); воланът оставаше завъртян
    # спрямо стаята, а после Recenter го местеше още повече. Скокът е преди събитието, както в лога.
    h, data = setup
    for _ in range(4):
        h.frame([])
    h.sleep(SETTLE_MS)
    for _ in range(4):
        h.frame([])
    c, s_ = math.cos(math.radians(10)), math.sin(math.radians(10))
    h.cmd("recenter -0.03 0 0 -20 0")             # главата на стенда е на 30°: остава на 3 см и 10° от началото
    h.frame([])
    h.sleep(1100)                                # и не се брои към събитието
    for _ in range(4):
        h.frame([])
    h.cmd(f"recenter {0.03 * c} 0 {0.03 * s_} -10 0")   # нулирането: началото пак е при главата
    h.frame([])
    h.cmd("spaceevent")
    h.frame([])
    assert h.quit() == 0
    p = placement.load(data / "wheel_pose.ini")
    assert (p.x, p.y, p.z, p.yaw_deg) == pytest.approx((-Z * s_ + 0.03 * c, 1.2, Z * c + 0.03 * s_, -10.0), abs=2e-3)


def test_recenter_after_adjusting_in_the_overlay_keeps_the_adjusted_place(setup):
    # 29.12 (потребителят): бутонът мести волана винаги, както в играта („работи само за фпс панела“ не го искаше),
    # но спрямо мястото, от което е нагласен, а не спрямо старата седалка. Без Save.
    from pracing_mr import bindings
    h, data = setup
    bit = {n: 1 << bindings.NAMES.index(n) for n in ("overlay", "menu_down", "menu_right", "recenter")}
    block = h.studio
    try:
        write_angle(block, 0.0, mask=1)
        h.sleep(1100)
        _press(h, block, bit["recenter"])            # старата седалка
        h.cmd("recenter 0.2 0 0 0 0")                # сяда другаде (на стенда: разместване без събитие)
        h.frame([])
        _press(h, block, bit["overlay"])
        _press(h, block, bit["menu_down"])
        _press(h, block, bit["menu_right"])          # Left / right: +5 мм
        _press(h, block, bit["recenter"])
        p = placement.load(data / "wheel_pose.ini")
        assert (p.x, p.y, p.z) == pytest.approx((0.005, 1.2, Z), abs=1e-3)      # от същото място: не мърда
        h.cmd("recenter 0.05 0 0 20 0")
        h.frame([])
        _press(h, block, bit["recenter"])
    finally:
        block.close()
    assert h.quit() == 0
    assert placement.load(data / "wheel_pose.ini").yaw_deg == pytest.approx(20.0, abs=0.1)


def test_broken_old_save_is_not_loaded(tmp_path):
    # 29.12 (лога): Save отпреди 28.12, развален от скоковете при зареждане: воланът отиде 1.1 m над главата
    from pracing_mr import bindings
    data = tmp_path / "PRacing-MR"
    wheel_mesh.write_obj(hand_mesh("right"), data / "wheel.obj")
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    placement.save(placement.WheelPlacement(0.2, 3.2, 0.0, 0.0, 0.0), data / "wheel_pose_saved.ini")
    h = Harness(tmp_path)
    bit = {n: 1 << bindings.NAMES.index(n) for n in ("overlay", "menu_down", "menu_select", "recenter")}
    (data / "seat.ini").unlink(missing_ok=True)
    block = h.studio
    try:
        write_angle(block, 0.0, mask=1)
        h.sleep(1100)
        h.frame([])
        _press(h, block, bit["overlay"])
        for _ in range(11):                       # Recenter от overlay-а запомня седалката
            _press(h, block, bit["menu_down"])
        (data / "seat_saved.ini").unlink(missing_ok=True)
        _press(h, block, bit["menu_select"])
        (data / "seat_saved.ini").unlink(missing_ok=True)
        for _ in range(13):                      # -> Last saved position
            _press(h, block, bit["menu_down"])
        _press(h, block, bit["menu_select"])
    finally:
        block.close()
    assert h.quit() == 0
    assert placement.load(data / "wheel_pose.ini").y == pytest.approx(1.2)
    assert "out of reach, not loaded" in (data / "layer.log").read_text(encoding="utf-8")


@pytest.mark.parametrize("on", [True, False])
def test_headset_reset_recenters_when_the_option_is_on(tmp_path, on):
    # 28.12: отметката в Studio. Седнал е с 0.6 m встрани от седалката (на стенда: разместване без събитие), после
    # задържа Meta. Вкл.: воланът идва при него; изкл.: остава на мястото си в стаята. Събитията са две през 0.9 s,
    # както ги праща VD; скокът при зареждането не рецентрира и при включена отметка.
    from pracing_mr import bindings
    data = tmp_path / "PRacing-MR"
    wheel_mesh.write_obj(hand_mesh("right"), data / "wheel.obj")
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    (data / "layer.ini").write_text(f"[layer]\nrecenter_headset = {int(on)}\n", encoding="utf-8")
    h = Harness(tmp_path)   # layer.ini се чете при старта на играта: преди нея, не със setup
    block = h.studio
    try:
        write_angle(block, 0.0, mask=1)
        h.sleep(1100)
        _press(h, block, 1 << bindings.NAMES.index("recenter"))   # седалката
        h.cmd("spaceevent")                      # зареждането
        h.frame([])
        h.sleep(SETTLE_MS)
        write_angle(block, 0.0, mask=1)
        h.frame([])
        assert "recenter (headset)" not in (data / "layer.log").read_text(encoding="utf-8")
        h.cmd("recenter 0 0 -0.6 0 0")
        h.frame([])
        h.sleep(1600)                            # този скок да не се брои към събитието
        write_angle(block, 0.0, mask=1)
        assert h.cmd("recenter 0.1 -0.2 0 30 1") == "ok"
        h.frame([])
        h.frame([])
        for _ in range(2):
            h.sleep(900)
            write_angle(block, 0.0, mask=1)
            h.frame([])
            h.cmd("spaceevent")
            h.frame([])
    finally:
        block.close()
    assert h.quit() == 0
    p = placement.load(data / "wheel_pose.ini")
    z = Z - 0.6 if on else Z                     # при човека / на старото място, после скокът на нулирането
    c, s_ = math.cos(math.radians(30)), math.sin(math.radians(30))
    assert (p.x, p.y, p.z) == pytest.approx((z * s_ + 0.1, 1.0, z * c), abs=2e-3)
    assert ("recenter (headset): wheel to the seat" in (data / "layer.log").read_text(encoding="utf-8")) == on


def test_headset_recenter_event_does_not_recenter_to_the_seat(setup):
    # 10.12 събитие от очилата + recenter_auto 1 (по подразбиране в layer.ini) водеше волана при седалката.
    # 11.12: вече не; старият layer.ini не пречи. 15.12: воланът следва нулирането (остава в стаята), но не отива
    # при седалката: позата е тази от test_wheel_stays_in_the_room_when_vd_resets_the_space.
    from pracing_mr import bindings
    h, data = setup
    (data / "layer.ini").write_text("[layer]\nrecenter_auto = 1\n", encoding="utf-8")
    block = h.studio
    try:
        write_angle(block, 0.0, mask=1)
        h.sleep(1100)
        _press(h, block, 1 << bindings.NAMES.index("recenter"))   # седалката е запомнена
        h.sleep(SETTLE_MS)
        write_angle(block, 0.0, mask=1)
        assert h.cmd("recenter 0.1 -0.238 0 30 1") == "ok"
        h.frame([])
        h.frame([])
        h.sleep(600)
        write_angle(block, 0.0, mask=1)
        h.frame([])
    finally:
        block.close()
    assert h.quit() == 0
    p = placement.load(data / "wheel_pose.ini")
    c, s_ = math.cos(math.radians(30)), math.sin(math.radians(30))
    assert (p.x, p.y, p.z) == pytest.approx((Z * s_ + 0.1, 1.2 - 0.238, Z * c), abs=1e-3)
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "wheel follows the space reset" in log and "wheel to the seat" not in log


def test_overlay_closes_itself_when_no_key_is_pressed(tmp_path):
    # 15.12 (потребителят): overlay-ът да се затваря сам, ако не цъкаш нищо. overlay.ini: timeout 5 (най-малкото);
    # клавиш отлага затварянето, после панелът изчезва от картината и в лога е причината. overlay.ini се чете при
    # създаването на сесията, затова е записан преди стенда (не през setup).
    from pracing_mr import bindings
    data = tmp_path / "PRacing-MR"
    wheel_mesh.write_obj(hand_mesh("right"), data / "wheel.obj")
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    (data / "overlay.ini").write_text("[overlay]\ntimeout = 5\n", encoding="utf-8")
    h = Harness(tmp_path)
    bit = {n: 1 << bindings.NAMES.index(n) for n in ("overlay", "menu_down")}
    block = h.studio
    inside = at_tangent(0.15, 0.15)
    try:
        write_angle(block, 0.0, mask=1)
        h.sleep(1100)
        _press(h, block, bit["overlay"])
        assert h.frame([inside])["colors"][0] != CLEAR
        h.sleep(3000)
        _press(h, block, bit["menu_down"])      # клавиш на 3 s: броенето започва отначало
        h.sleep(3000)
        assert h.frame([inside])["colors"][0] != CLEAR   # 6 s от отварянето, 3 s от клавиша: още е отворен
        h.sleep(2300)
        assert h.frame([inside])["colors"][0] == CLEAR
    finally:
        block.close()
        if h.p.poll() is None and h.quit() != 0:
            raise AssertionError("harness exit code")
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "overlay closed (no keys for 5 s)" in log


def test_overlay_moves_the_wheel_and_is_drawn_on_top(setup):
    # 14.12: overlay в играта (Ctrl+F12, Ctrl+стрелки; тук бутоните през Studio, пътят след „натиснато“ е общ).
    # Панелът е закачен към главата малко над погледа напред, не в ключа. 15.12: по подразбиране на 1.2 м (стерео:
    # центърът е изместен с ~0.03 тангента за всяко око), +-0.30 по x, +-0.22 по y около y 0.08, непрозрачност 85 %.
    from pracing_mr import bindings
    h, data = setup
    bit = {n: 1 << bindings.NAMES.index(n)
           for n in ("overlay", "menu_up", "menu_down", "menu_left", "menu_right", "menu_select")}
    block = h.studio
    inside, outside = at_tangent(0.15, 0.15), at_tangent(0.6, 0.0)
    try:
        write_angle(block, 0.0, mask=1)
        h.sleep(1100)  # слоят търси паметта веднъж в секунда
        f = h.frame([inside, outside, RIGHT])
        assert f["colors"][:2] == [CLEAR, CLEAR] and f["colors"][2] == KEY
        _press(h, block, bit["menu_right"])  # затворен: стрелките не правят нищо
        assert placement.load(data / "wheel_pose.ini").x == pytest.approx(0.0)
        _press(h, block, bit["overlay"])
        panel, out_c, below, wheel = h.frame([inside, outside, at_tangent(0.0, -0.25), RIGHT])["colors"]
        # 15.12: полупрозрачен: alpha ~ 0.85 * 255 (смесено с прозрачния фон)
        assert 205 <= panel[3] <= 230 and panel != KEY and out_c == CLEAR and below == CLEAR
        # тук моделът е на нивото на очите и панелът е над него (в колата воланът е ~тангент -0.4, под панела):
        # ключът прозира през панела, но вече не е чистият цвят на ключа
        assert wheel != KEY and wheel[3] == 255
        _press(h, block, bit["menu_down"])   # Show the wheel -> Left / right
        _press(h, block, bit["menu_right"])
        assert placement.load(data / "wheel_pose.ini").x == pytest.approx(0.005, abs=1e-5)
        for _ in range(5):                   # -> Model size
            _press(h, block, bit["menu_down"])
        _press(h, block, bit["menu_left"])
        assert placement.load(data / "wheel_pose.ini").scale == pytest.approx(0.99)
        # 15.12: Save -> местене -> Load връща записаното (Ctrl+Enter натиска бутона)
        _press(h, block, bit["menu_down"])   # Follow the cameras (31.12)
        _press(h, block, bit["menu_right"])
        assert "wheel_stretch = 1.010" in (data / "overlay.ini").read_text(encoding="ascii")
        _press(h, block, bit["menu_left"])
        _press(h, block, bit["menu_down"])   # Drawn wheel (31.12)
        _press(h, block, bit["menu_down"])   # Save this position
        _press(h, block, bit["menu_select"])
        saved = placement.load(data / "wheel_pose_saved.ini")
        assert saved.x == pytest.approx(0.005, abs=1e-5) and saved.scale == pytest.approx(0.99)
        for _ in range(8):                   # Save -> Model size -> ... -> Left / right
            _press(h, block, bit["menu_up"])
        _press(h, block, bit["menu_right"])
        assert placement.load(data / "wheel_pose.ini").x == pytest.approx(0.010, abs=1e-5)
        for _ in range(9):                   # Left / right -> ... -> Last saved position
            _press(h, block, bit["menu_down"])
        _press(h, block, bit["menu_select"])
        assert placement.load(data / "wheel_pose.ini").x == pytest.approx(0.005, abs=1e-5)
        _press(h, block, bit["menu_down"])   # Recenter
        _press(h, block, bit["menu_down"])   # Start position: Reset
        _press(h, block, bit["menu_select"])
        _press(h, block, bit["menu_down"])   # табовете: надясно -> Hands -> View (17.12) -> Panel
        _press(h, block, bit["menu_right"])
        _press(h, block, bit["menu_right"])
        _press(h, block, bit["menu_right"])
        for _ in range(3):                   # -> Distance
            _press(h, block, bit["menu_down"])
        _press(h, block, bit["menu_right"])
        assert "distance = 1.30" in (data / "overlay.ini").read_text(encoding="ascii")
        _press(h, block, bit["overlay"])     # затваря
        f = h.frame([inside])
        assert f["colors"] == [CLEAR]
    finally:
        block.close()
    assert h.quit() == 0
    p = placement.load(data / "wheel_pose.ini")
    assert (p.x, p.y, p.z) == pytest.approx((0.0, 0.95, -0.6), abs=1e-3)  # пред главата: 0.6 м напред, 0.25 надолу
    assert p.scale == pytest.approx(0.99)  # мащабът е на модела: остава
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "overlay open" in log and "overlay closed" in log and "wheel placed in front of the head" in log
    assert "wheel pose saved" in log and "wheel pose loaded from the saved one" in log
    assert "size 0.990" in log and "overlay panel: (0.00, 0.08) at 1.3 m" in log and "cannot draw" not in log


@pytest.mark.parametrize("stretch", [None, 1.12])
def test_wheel_follows_the_cameras(tmp_path, stretch):
    # 31.12: изрезката на волана, разтегната около посоката на погледа (лявото око: x -0.032, права глава)
    data = tmp_path / "PRacing-MR"
    wheel_mesh.write_obj(hand_mesh("right"), data / "wheel.obj")
    placement.save(placement.WheelPlacement(0.1, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    if stretch:
        (data / "overlay.ini").write_text(f"[overlay]\nwheel_stretch = {stretch}\n", encoding="ascii")
    at = lambda x: (x, 1.2, Z)
    seen = lambda x: -0.032 + (x + 0.032) * (stretch or 1.0)   # къде се вижда точка x от модела
    h = Harness(tmp_path)
    try:
        write_angle(h.studio, 0.0, mask=1)
        h.sleep(1100)
        h.frame([])
        f = h.frame([at(seen(0.10) - 0.004), at(seen(0.10) + 0.004), at(seen(0.25) - 0.004), at(seen(0.25) + 0.004)])
        assert f["colors"] == [CLEAR, KEY, KEY, CLEAR]
    finally:
        h.studio.close()
    assert h.quit() == 0
    p = placement.load(data / "wheel_pose.ini")
    assert (p.x, p.y, p.z) == pytest.approx((0.1, 1.2, Z))   # самото място не се мени


def _drawn(tmp_path, picture, behind=0.015, colors=True):
    """Волан 0.30 x 0.04 м с цветове (червен); само с overlay.ini, като след рестарт."""
    from pracing_mr import wheel_color
    data = tmp_path / "PRacing-MR"
    v = np.array([[-0.15, -0.02, 0], [0.15, -0.02, 0], [0.15, 0.02, 0], [-0.15, 0.02, 0]], float)
    mesh = wheel_mesh.Mesh(v, np.array([[0, 1, 2], [0, 2, 3]]))
    wheel_mesh.write_obj(mesh, data / "wheel.obj")
    if colors:
        wheel_color.write(v[mesh.faces], np.full((2, 3, 4), (200, 20, 20, 0), np.uint8),
                          data / "wheel_color" / wheel_color.path_for(data / "wheel.obj").name)
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    (data / "overlay.ini").write_text(f"[overlay]\nwheel_picture = {picture}\nhands_behind = {behind}\n", encoding="ascii")
    h = Harness(tmp_path)
    write_angle(h.studio, 0.0, mask=3)
    h.sleep(1100)
    return h, data


def is_red(c):
    return c[3] == 255 and c[0] > 100 and max(c[1:3]) < 60


@pytest.mark.parametrize("picture", [0.0, 0.4, 1.0])
def test_drawn_wheel_from_the_rim_inwards(tmp_path, picture):
    # 31.12: рисуваният волан вместо камерите: 40 % = навън от 0.09 м, навътре остава ключът (истинският волан)
    h, data = _drawn(tmp_path, picture)
    try:
        h.frame([])
        rim, inner, outside = h.frame([(0.12, 1.2, Z), (-0.06, 1.2, Z), (0.0, 1.3, Z)])["colors"]
        assert outside == CLEAR
        assert is_red(rim) if picture else rim == KEY
        assert is_red(inner) if picture == 1 else inner == KEY
    finally:
        h.studio.close()
        assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "drawn wheel: wheel_color" in log and ", 2 triangles" in log and "failed" not in log


def test_studio_slider_changes_the_drawn_wheel_while_the_game_runs(tmp_path):
    from pracing_mr import wheel_color
    h, data = _drawn(tmp_path, 0.0)
    try:
        h.frame([])
        assert h.frame([(0.12, 1.2, Z)])["colors"] == [KEY]
        wheel_color.save_amount(1.0, data / "overlay.ini")
        h.sleep(600)
        h.frame([])
        assert is_red(h.frame([(0.12, 1.2, Z)])["colors"][0])
        wheel_color.save_amount(0.0, data / "overlay.ini")
        h.sleep(600)
        h.frame([])
        assert h.frame([(0.12, 1.2, Z)])["colors"] == [KEY]
    finally:
        h.studio.close()
        assert h.quit() == 0
    assert "hands_behind = 0.015" in (data / "overlay.ini").read_text(encoding="ascii")


def test_drawn_wheel_without_colours_is_plain(tmp_path):
    h, data = _drawn(tmp_path, 1.0, colors=False)
    try:
        h.frame([])
        c = h.frame([(0.12, 1.2, Z)])["colors"][0]
        assert c[3] == 255 and max(c[:3]) < 90 and max(c[:3]) - min(c[:3]) < 12
    finally:
        h.studio.close()
        assert h.quit() == 0
    assert "no colours for this model, plain" in (data / "layer.log").read_text(encoding="utf-8")


@pytest.mark.parametrize("dz, behind, seen", [(0.06, 0.015, True), (-0.10, 0.015, False), (-0.10, -0.005, True),
                                              (-0.03, 0.06, True)])
def test_hand_behind_the_drawn_wheel_is_hidden(tmp_path, dz, behind, seen):
    # 31.12 (потребителят): „ако ръката е зад волана, тя да не се показва“; колко зад него: от overlay-а, Off = винаги се вижда
    h, _data = _drawn(tmp_path, 1.0, behind)
    k = (0.5 - dz) / 0.5                     # дланта на лъча през центъра (главата е на 1.2 м, на 0.5 м от волана)
    try:
        h.hand("right", (0.05 * k, 1.2, Z + dz))
        h.frame([])
        h.sleep(100)
        c = h.frame([(0.05, 1.2, Z)])["colors"][0]
        assert c == KEY if seen else is_red(c)
    finally:
        h.studio.close()
        assert h.quit() == 0


def test_shifter_linked_to_the_wheel_leans_with_the_gear(setup):
    # 26.12: скоростният лост: кутия + лост в цвета на ключа, на място спрямо волана
    from pracing_mr import bindings, shifter
    h, data = setup
    only = 1 << shm.OBJ_SHIFTER
    size = shifter.ShifterSize(width=60, depth=60, height=60, base=0, lever=130, knob=36, margin=0)
    # началото (средата на плочата) е 0.15 надясно и 0.10 под волана: (0.15, 1.10, Z)
    shifter.save(shifter.ShifterPlace(0.15, -0.10, 0.0, reverse="left", travel_mm=5.0), data / "shifter.ini")
    box, knob = (0.15, 1.07, Z), (0.15, 1.19, Z)
    leaned = (0.15 + 0.0534, 1.19, Z)      # канал 5-6: 24 мм при плочата; топката е двойно по-далеч от оста
    block = h.studio
    try:
        write_angle(block, 0.0, mask=only)
        h.sleep(1100)
        assert h.frame([box, knob])["colors"] == [CLEAR, CLEAR]                 # няма модел: нищо, без грешка
        shifter.write_models(size, data)
        h.sleep(700)
        write_angle(block, 0.0, mask=only)
        assert h.frame([box, knob, leaned, RIGHT])["colors"] == [KEY, KEY, CLEAR, CLEAR]   # и без волана
        write_angle(block, 0.0, mask=only, gear=5)
        assert h.frame([box, knob, leaned])["colors"] == [KEY, CLEAR, KEY]
        write_angle(block, 0.0, mask=only, gear=0)                              # от предавка: остава в канала ѝ
        assert h.frame([knob, leaned])["colors"] == [CLEAR, KEY]
        write_angle(block, 0.0, mask=only, gear=shifter.GEAR_NONE)              # 29.12: махнат лост: прав, не „забил“
        assert h.frame([knob, leaned])["colors"] == [KEY, CLEAR]
        write_angle(block, 0.0, mask=only, gear=5)
        assert h.frame([leaned])["colors"] == [KEY]
        # завъртането на волана не го върти
        write_angle(block, 90.0, mask=only | 1)
        assert h.frame([box, leaned])["colors"] == [KEY, KEY]
        # воланът е преместен 0.1 наляво (рецентриране, наместване): лостът идва с него
        placement.save(placement.WheelPlacement(-0.1, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
        h.sleep(700)
        write_angle(block, 0.0, mask=only)
        assert h.frame([(0.05, 1.07, Z), box])["colors"] == [KEY, CLEAR]
        # клавишът/бутонът го скрива; втори път го връща. Без бит от Studio го няма
        toggle = 1 << bindings.NAMES.index("shifter_toggle")
        for want in (CLEAR, KEY):
            write_angle(block, 0.0, mask=only, actions=toggle)
            h.frame([])
            write_angle(block, 0.0, mask=only)
            assert h.frame([(0.05, 1.07, Z)])["colors"] == [want]
        write_angle(block, 0.0, mask=1)
        assert h.frame([(0.05, 1.07, Z)])["colors"] == [CLEAR]
    finally:
        pass
    assert h.quit() == 0


def test_shifter_is_moved_in_the_overlay(setup):
    # 26.12: таб Shifter (последният) само когато лостът е включен; записва shifter.ini, воланът не мърда
    from pracing_mr import bindings, shifter
    h, data = setup
    bit = {n: 1 << bindings.NAMES.index(n) for n in ("overlay", "menu_up", "menu_down", "menu_left", "menu_right")}
    both = 1 | 1 << shm.OBJ_SHIFTER
    shifter.write_models(shifter.ShifterSize(), data)
    block = h.studio

    def press(name):
        for actions in (bit[name], 0):
            write_angle(block, 0.0, mask=both, actions=actions)
            h.frame([])
    write_angle(block, 0.0, mask=both)
    h.sleep(1100)
    h.frame([])
    for name in ("overlay", "menu_up", "menu_left", "menu_down", "menu_down", "menu_right", "menu_right"):
        press(name)
    p = shifter.load(data / "shifter.ini")
    assert p is not None and p.x == pytest.approx(0.36 + 0.010, abs=1e-5) and p.y == pytest.approx(-0.14)
    assert placement.load(data / "wheel_pose.ini").x == pytest.approx(0.0)
    assert h.quit() == 0


def test_button_box_linked_to_the_wheel_has_its_own_key_and_tab(setup):
    # 27.12: бутон боксът: неподвижен модел спрямо волана, свой клавиш и свой (последен) таб; лостът не се влияе
    from pracing_mr import bindings, buttonbox, shifter
    h, data = setup
    bit = {n: 1 << bindings.NAMES.index(n) for n in bindings.NAMES}
    both = 1 << shm.OBJ_SHIFTER | 1 << shm.OBJ_BUTTONBOX
    size = shifter.ShifterSize(width=60, depth=60, height=60, base=0, lever=130, knob=36, margin=0)
    shifter.save(shifter.ShifterPlace(0.15, -0.10, 0.0), data / "shifter.ini")
    shifter.write_models(size, data)
    (data / "button_box.ini").write_text(buttonbox.format_place(buttonbox.BoxPlace(-0.15, -0.05, 0.0)), encoding="ascii")
    mesh = buttonbox.ready_mesh(buttonbox.BOX, buttonbox.BoxSize(80, 60, 30, 10), 0.0)
    buttonbox.write_obj(mesh, data / buttonbox.PART)
    box, beside, lever = (-0.15, 1.15, Z), (-0.05, 1.15, Z), (0.15, 1.07, Z)
    block = h.studio
    write_angle(block, 0.0, mask=both)
    h.sleep(1100)
    assert h.frame([box, beside, lever])["colors"] == [KEY, CLEAR, KEY]
    write_angle(block, 0.0, mask=1 << shm.OBJ_SHIFTER)                      # само лостът
    assert h.frame([box, lever])["colors"] == [CLEAR, KEY]
    for want in (CLEAR, KEY):                                              # клавишът му не скрива лоста
        write_angle(block, 0.0, mask=both, actions=bit["buttonbox_toggle"])
        h.frame([])
        write_angle(block, 0.0, mask=both)
        assert h.frame([box, lever])["colors"] == [want, KEY]
    # воланът е преместен 0.1 надясно: идва с него
    placement.save(placement.WheelPlacement(0.1, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    h.sleep(700)
    write_angle(block, 0.0, mask=both)
    assert h.frame([beside, (-0.15, 1.15, Z)])["colors"] == [KEY, CLEAR]
    # в overlay-а: последният таб, две стъпки надясно; пише само button_box.ini
    before = (data / "shifter.ini").read_bytes()
    for name in ("overlay", "menu_up", "menu_left", "menu_down", "menu_down", "menu_right", "menu_right"):
        for actions in (bit[name], 0):
            write_angle(block, 0.0, mask=both | 1, actions=actions)
            h.frame([])
    p = buttonbox.load(data / "button_box.ini")
    assert p is not None and p.x == pytest.approx(-0.15 + 0.010, abs=1e-5) and p.y == pytest.approx(-0.05)
    assert (data / "shifter.ini").read_bytes() == before
    assert placement.load(data / "wheel_pose.ini").x == pytest.approx(0.1)
    assert h.quit() == 0


def test_legs_opening_is_hidden_by_the_dashboard_edge(setup):
    # 27.12: отвор към стаята под ръба на таблото; над ръба и отстрани остава играта. Окото е на височината на волана.
    from pracing_mr import bindings
    h, data = setup
    only = 1 << shm.OBJ_LEGS
    bit = {n: 1 << bindings.NAMES.index(n) for n in bindings.NAMES}
    edge = -0.6                                     # ръбът: 0.2 под и 0.1 зад волана, т.е. (0, 1.0, -0.6)
    under, above, side = (0, 0.95, edge), (0, 1.05, edge), (0.45, 0.95, edge)
    block = h.studio

    def press(name, mask=only):
        for actions in (bit[name], 0):
            write_angle(block, 0.0, mask=mask, actions=actions)
            h.frame([])
    write_angle(block, 0.0, mask=1)
    assert h.frame([under])["colors"] == [CLEAR]                            # изключен в Studio: нищо
    write_angle(block, 0.0, mask=only)
    assert h.frame([under, above, side])["colors"] == [KEY, CLEAR, CLEAR]   # без никакъв файл, и без волана
    for want in (CLEAR, KEY):
        press("legs_toggle")
        assert h.frame([under])["colors"] == [want]
    # Compare: ивици, и над ръба (таблото не закрива); втори път: пак отворът
    row = [(-0.2 + i * 0.004, 0.95, edge) for i in range(100)]
    press("legs_compare")
    got = h.frame(row)["colors"]
    assert 0.35 < sum(c == KEY for c in got) / len(got) < 0.65
    assert sum(a != b and KEY in (a, b) for a, b in zip(got, got[1:])) >= 10
    press("legs_compare")
    assert all(c == KEY for c in h.frame(row)["colors"])
    # overlay: таб Legs е последен; ръбът 2 стъпки надолу -> записан, воланът на място
    both = only | 1
    for name in ("overlay", "menu_up", "menu_left", "menu_down", "menu_down", "menu_down", "menu_left", "menu_left"):
        press(name, both)
    text = (data / "legs.ini").read_text()
    assert "position = 0.00000 -0.21000 -0.10000" in text
    assert placement.load(data / "wheel_pose.ini").x == pytest.approx(0.0)
    press("overlay", only)
    # от файл (Studio или друга сесия): ръбът под погледа -> там вече е играта; без файл: началната форма
    (data / "legs.ini").write_text("[legs]\nposition = 0 -0.4 -0.1\n")
    h.sleep(700)
    write_angle(block, 0.0, mask=only)
    assert h.frame([under, (0, 0.72, edge)])["colors"] == [CLEAR, KEY]
    (data / "legs.ini").unlink()
    h.sleep(700)
    write_angle(block, 0.0, mask=only)
    assert h.frame([under])["colors"] == [KEY]
    assert h.quit() == 0


def _box_in_front(data, x=0.0, **place):
    """Кутия 80 x 60 x 40 мм в средата на (x, 1.2, Z). При x = EYE (лявото око, то се чете): лявата и дясната ѝ половина са в двете половини на картината."""
    from pracing_mr import buttonbox
    data.mkdir(parents=True, exist_ok=True)
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    buttonbox.save(buttonbox.BoxPlace(x, 0.0, 0.0, **place), data / "button_box.ini")
    buttonbox.write_obj(buttonbox.ready_mesh(buttonbox.BOX, buttonbox.BoxSize(80, 60, 30, 10), 0.0), data / buttonbox.PART)


EYE = -0.032


@pytest.mark.parametrize("near,far,sampled", [(0.1, 100, 1), (0.1, 0, 0), (0, 0.05, 1), (50, 0.02, 0)])
def test_things_in_the_game_cover_the_button_box(tmp_path, near, far, sampled):
    # 29.12 (потребителят): нещо от играта между него и бокса го закрива. Дълбочината на играта: обикновена, с
    # безкрайна далечина, обърната (така рисуват новите игри); текстура за четене и такава, която се копира (sampled 0)
    data = tmp_path / "PRacing-MR"
    _box_in_front(data, EYE, behind=True)
    h = Harness(tmp_path)
    app_views(h)
    only, block = 1 << shm.OBJ_BUTTONBOX, h.studio
    left, right = (EYE - 0.02, 1.2, Z), (EYE + 0.02, 1.2, Z)

    def look():
        write_angle(block, 0.0, mask=only)
        return h.frame([left, right])["colors"]
    write_angle(block, 0.0, mask=only)
    h.sleep(1100)
    assert look() == [KEY, KEY]                                             # играта не дава дълбочина
    dist = -Z
    assert h.cmd(f"appdepth {dist - 0.1} {dist + 0.1} {near} {far} {sampled}") == "ok"
    assert look() == [CLEAR, KEY]                                           # вляво е пред бокса, вдясно е зад него
    assert h.cmd(f"appdepth {dist + 0.1} {dist - 0.1} {near} {far} {sampled}") == "ok"
    assert look() == [KEY, CLEAR]
    # предната страна на бокса е на 2 см от средата му: каквото е вътре в него, не го закрива
    assert h.cmd(f"appdepth {dist - 0.015} {dist - 0.045} {near} {far} {sampled}") == "ok"
    assert look() == [KEY, CLEAR]
    _box_in_front(data, EYE, behind=False)                                       # изключено в Studio или в overlay-а
    h.sleep(700)
    assert look() == [KEY, KEY]
    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "things in the game cover the button box" in log and "cannot be read" not in log and "failed" not in log


def test_size_of_the_simple_button_box_is_set_in_the_overlay(setup):
    # 29.12 (потребителят): габаритите вътре от играта. Пише ги в button_box.ini, а Studio ги показва в мм
    from pracing_mr import bindings, buttonbox
    h, data = setup
    _box_in_front(data, resizable=True)
    bit = {n: 1 << bindings.NAMES.index(n) for n in bindings.NAMES}
    only, block = 1 | 1 << shm.OBJ_BUTTONBOX, h.studio
    beside, above = (0.055, 1.2, Z + 0.02), (0.0, 1.235, Z + 0.02)

    def press(name):
        for actions in (bit[name], 0):
            write_angle(block, 0.0, mask=only, actions=actions)
            h.frame([])
    write_angle(block, 0.0, mask=1 << shm.OBJ_BUTTONBOX)
    h.sleep(1100)
    assert h.frame([beside, above])["colors"] == [CLEAR, CLEAR]
    for name in ("overlay", "menu_up", "menu_left", *["menu_down"] * 7, *["menu_right"] * 8):    # Width: +40 мм
        press(name)
    p = buttonbox.load(data / "button_box.ini")
    assert p.stretch == pytest.approx((1.5, 1, 1), abs=2e-3) and p.scale == 1 and p.resizable
    got = buttonbox.in_the_game(buttonbox.BoxSize(80, 60, 30, 10, 0), p, 0)
    assert (got.width, got.height, got.depth, got.controls) == pytest.approx((120, 60, 30, 10), abs=0.2)
    press("overlay")
    write_angle(block, 0.0, mask=1 << shm.OBJ_BUTTONBOX)
    assert h.frame([beside, above])["colors"] == [KEY, CLEAR]
    assert h.quit() == 0


# ---------- панелът с производителността (perf.h, 24.12) ----------

def _perf_ini(tmp_path, text):
    data = tmp_path / "PRacing-MR"
    data.mkdir(parents=True, exist_ok=True)
    (data / "perf.ini").write_text("[perf]\n" + text, encoding="ascii")
    return data


def _frames(h, n, cpu_ms=2.0, period_ms=11.1111, skip=1, gpu=0) -> dict:
    out = dict(kv.split("=", 1) for kv in h.cmd(f"frames {n} {cpu_ms} {period_ms} {skip} {gpu}").split())
    return {k: tuple(float(x) for x in v.split(",")) if "," in v else v for k, v in out.items()}


@pytest.mark.parametrize("d3d12", [False, True])
def test_performance_panel_in_the_cockpit_and_on_the_head(tmp_path, d3d12):
    # Главата на стенда е в (0, 1.2, 0), завъртяна на 30° наляво: седалката (няма записана) е тя. Панелът в кокпита
    # на 0° и 1 м е точно пред нея, в стаята; закачен за главата е в пространството VIEW, пред погледа.
    data = _perf_ini(tmp_path, "on = 1\ncockpit = 0 0 1\nhead = 0 0 1\nsize = 0.35\nopacity = 0.5\n")
    # с поза на волана: иначе той се слага пред главата и това място става седалката
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    h = Harness(tmp_path, **({"HARNESS_D3D12": "1"} if d3d12 else {}))
    h.cmd("appviews")
    q = _frames(h, 60)
    s, c = math.sin(math.radians(30)), math.cos(math.radians(30))
    assert q["quad"] == "room"
    assert q["pos"] == pytest.approx((-s, 1.2, -c), abs=1e-3) and q["normal"] == pytest.approx((s, 0, c), abs=1e-3)
    assert q["size"][0] == pytest.approx(0.35, abs=1e-3)
    # фонът: 0x16191E с alpha 0.5, умножен в линейно (runtime-ът смесва така); текстът е плътен
    r, g, b, a = (int(v) for v in h.cmd("quadpixel 4 4").split(","))
    assert a == 128 and 11 <= r <= 18 and r < g < b < 0x1E
    row = [tuple(int(v) for v in h.cmd(f"quadpixel {x} 40").split(",")) for x in range(16, 60)]
    # голямото число (fps); 27.12: беше бяло, вече е зелено, оранжево или червено според херците
    assert max(p[3] for p in row) == 255 and max(max(p[:3]) for p in row) > 200
    # Studio сменя файла, докато играта върви
    _perf_ini(tmp_path, "on = 1\nfixed_to = head\nhead = 0 0 1\nsize = 0.35\nshow = fps\n")
    small = _frames(h, 120)
    assert small["quad"] == "view" and small["pos"] == pytest.approx((0, 0, -1), abs=1e-3)
    assert small["size"][1] < q["size"][1] / 2                                  # само един ред
    assert small["size"][0] < q["size"][0] / 2                                  # 27.12: и по-тесен
    _perf_ini(tmp_path, "on = 0\n")
    assert _frames(h, 60)["quad"] == "none"
    assert h.quit() == 0
    log = (data / "layer.log").read_text(encoding="utf-8")
    assert "performance panel off" in log and "cannot" not in log and "rejected" not in log


def test_small_performance_panel_says_who_limits_in_its_color(tmp_path):
    # 27.12 (потребителят): кой бави е в цвета на CPU или GPU от графиката, а Small е само числото, без „fps“ и херци
    data = _perf_ini(tmp_path, "on = 1\nsize = 0.35\nopacity = 1\nshow = fps limit\n")
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    h = Harness(tmp_path)
    h.cmd("appviews")
    q = _frames(h, 100, cpu_ms=14.5)
    assert q["quad"] == "room"

    def colors(x0, x1):
        out = set()
        for y in range(10, 62, 2):
            for x in range(x0, x1):
                v = h.cmd(f"quadpixel {x} {y}")
                if not v.startswith("error"):
                    out.add(tuple(int(c) for c in v.split(","))[:3])
        return out
    number, note = colors(14, 60), colors(100, 170)
    # стендът пада на половин честота и според машината бави CPU (син) или GPU (оранжев): важното е, че не е бяло.
    # Кой цвят за кого е: limiter в test_layer.cpp
    assert {(0x1F, 0xA2, 0xF0), (0xFF, 0x7A, 0x2E)} & note
    grey = {c for c in number | note | colors(60, 100) if max(c) - min(c) < 24 and min(c) > 0x60}
    assert not grey                                                      # сивото „fps“ го няма
    assert h.quit() == 0


def test_performance_numbers_in_the_log(tmp_path):
    # Редът „performance:“ на 900 кадъра: играта на стенда работи 6 ms на кадър при 90 Hz. На натоварена машина (CI)
    # кадри може да се изпуснат: проверява се смисълът, не точните fps.
    # 29.12: в GitHub излязоха 11.1 ms CPU при граница 11 (същият код мина в другите три пускания). Границата остава,
    # защото 11.1 дава и грешка, която брои чакането за кадъра; но тя греши всеки път, а машината не: до три опита.
    for attempt in range(3):
        home = tmp_path / str(attempt)
        data = _perf_ini(home, "on = 1\n")
        h = Harness(home)
        h.cmd("appviews")
        _frames(h, 905, cpu_ms=6, gpu=1)
        assert h.quit() == 0
        log = (data / "layer.log").read_text(encoding="utf-8")
        assert re.search(r"encoder -?\d+ %", log)
        line = next(x for x in log.splitlines() if "performance: 0" not in x and "fps, 1% low" in x)
        v = [float(x) for x in re.search(r"performance: ([\d.]+) fps, 1% low ([\d.]+), (\d+) Hz.*CPU ([\d.]+) ms \(([\d.]+) until the frame is sent\), "
                                         r"GPU ([\d.]+) ms", line).groups()]
        fps, low, hz, cpu, sent, gpu = v
        assert hz == 90 and low <= fps <= 91 and 5.9 <= cpu and 0 < sent <= cpu + 0.1 and gpu > 0
        if low > 20 and cpu < 11 and gpu < 50:
            return
    pytest.fail(f"three runs in a row were too slow: {line}")


def test_performance_panel_key_overlay_place_and_recenter(setup):
    # Клавишът/бутонът включва панела и го записва; „Put it where I look“ го слага по погледа (по подразбиране е
    # встрани); нулиране на пространството от VD: остава на мястото си спрямо седалката в стаята, като волана.
    from pracing_mr import bindings, perf
    h, data = setup
    bit = {n: 1 << bindings.NAMES.index(n) for n in bindings.NAMES}
    block = h.studio
    write_angle(block, 0.0, mask=1)
    h.sleep(1100)
    h.cmd("appviews")
    assert _frames(h, 3)["quad"] == "none"
    _press(h, block, bit["perf_toggle"])
    assert perf.load(data / "perf.ini").on
    q = _frames(h, 60)
    assert q["quad"] == "room" and q["ours"] == "1"        # над волана, отделен слой
    _press(h, block, bit["overlay"])
    _press(h, block, bit["menu_up"])                        # табовете
    for _ in range(4):
        _press(h, block, bit["menu_right"])                 # Hands, View, Panel, Stats
    for _ in range(6):
        _press(h, block, bit["menu_down"])
    _press(h, block, bit["menu_select"])                    # Put it where I look
    _press(h, block, bit["overlay"])
    q = _frames(h, 5)
    s, c = math.sin(math.radians(30)), math.cos(math.radians(30))
    d = math.sqrt(0.43 ** 2 + 0.23 ** 2 + 0.75 ** 2)         # мястото по подразбиране: разстоянието остава
    assert q["pos"] == pytest.approx((-d * s, 1.2, -d * c), abs=5e-3)
    p = perf.load(data / "perf.ini")
    assert (p.cockpit.x, p.cockpit.y, p.cockpit.z) == pytest.approx((0, 0, d), abs=5e-3) and not p.head
    # след зареждането (kSpaceSettle)
    h.sleep(SETTLE_MS)
    write_angle(block, 0.0, mask=1)
    # VD мести пространството с 0.1 м и 20°: новите координати на същото място в стаята
    assert h.cmd("recenter 0.1 0 0 20 1") == "ok"
    h.frame([])                                             # играта чете събитията тук
    h.frame([])
    q2 = _frames(h, 5)
    a = math.radians(20)
    x, z = q["pos"][0], q["pos"][2]
    assert q2["pos"] == pytest.approx((x * math.cos(a) + z * math.sin(a) + 0.1, 1.2, -x * math.sin(a) + z * math.cos(a)),
                                      abs=5e-3)
    _press(h, block, bit["perf_toggle"])
    assert _frames(h, 3)["quad"] == "none" and not perf.load(data / "perf.ini").on
    assert h.quit() == 0
    assert "performance panel placed where you look" in (data / "layer.log").read_text(encoding="utf-8")


def test_runtime_that_refuses_the_performance_panel_keeps_the_wheel(tmp_path):
    data = _perf_ini(tmp_path, "on = 1\n")
    wheel_mesh.write_obj(hand_mesh("right"), data / "wheel.obj")
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    h = Harness(tmp_path, HARNESS_NO_QUAD="1")
    h.cmd("appviews")
    assert _frames(h, 90) == {"quad": "none", "ours": "1"}
    assert lit(h.frame()) == ["right"]
    assert h.quit() == 0
    assert "off for this session" in (data / "layer.log").read_text(encoding="utf-8")


def vram_line(tmp_path, msaa):
    data = tmp_path / "PRacing-MR"
    wheel_mesh.write_obj(hand_mesh("right"), data / "wheel.obj")
    placement.save(placement.WheelPlacement(0.0, 1.2, Z, 0.0, 0.0), data / "wheel_pose.ini")
    (data / "layer.ini").write_text(f"[layer]\nmsaa = {msaa}\n", encoding="ascii")
    h = Harness(tmp_path)
    h.frame([RIGHT])
    h.sleep(5600)  # VramWatch мери на 5 s
    h.frame([RIGHT])
    assert h.quit() == 0
    lines = [ln for ln in (data / "layer.log").read_text(encoding="utf-8").splitlines() if "vram: gpu" in ln]
    assert lines, "no vram line"
    return lines[-1]


def test_vram_is_logged_for_studio(tmp_path):
    from pracing_mr import sysinfo
    plain = sysinfo.parse_vram(vram_line(tmp_path / "a", 1))
    msaa = sysinfo.parse_vram(vram_line(tmp_path / "b", 4))
    # Нашите байтове се броят винаги. Числата на картата: само при истинска карта. CI (21.12) рисува на WARP,
    # софтуерната карта на Windows: тя казва 0 MB видео памет (тестът падна там с gpu 0).
    assert plain["vram_pracing_mb"] > 0
    if plain["vram_gpu_mb"] > 0 and plain["vram_game_mb"] > 0:
        assert plain["vram_game_mb"] >= plain["vram_pracing_mb"]
    # 512x512 на око: без MSAA поне целите (2 очи x 512x512x4 = 2 MB); 4x MSAA добавя поне цвета (2 x 4 MB).
    # Измерено 21.12: 7 MB без MSAA, 17 MB с 4x (първо очаквах +14 с дълбочината; тя не е цялата 4x)
    assert plain["vram_pracing_mb"] >= 2
    assert msaa["vram_pracing_mb"] >= plain["vram_pracing_mb"] + 8
    if plain.get("vram_all_mb", 0) > 0:  # броячите на Windows (на CI може да ги няма или да са 0)
        assert plain["vram_all_mb"] >= plain["vram_game_mb"]
