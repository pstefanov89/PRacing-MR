"""Помощният процес за контролерите: Studio го пуска пак, ако падне, и той не остава след Studio."""
import subprocess
import sys
import time

import pytest

from pracing_mr import joy_process, joystick
from test_joystick import FakeApi

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="winmm")


def wait(cond, s=15.0):
    end = time.perf_counter() + s
    while time.perf_counter() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def studio(tmp_path):
    """Страната на Studio с истински, но празен процес; работата на помощника се вика от теста."""
    p = joy_process.ControllerProcess([sys.executable, "-c", "import time; time.sleep(60)"], tmp_path / "studio.log")
    p.REFRESH_WAIT_S = 0.05
    yield p
    p.close()


def test_same_devices_as_without_the_process(studio):
    fake = FakeApi()
    fake.buttons[3] = 0b101
    reader = joy_process.Reader(studio.block, fake)
    studio.oem_name = fake.oem_name
    assert joystick.list_devices(studio) == joystick.list_devices(fake)
    fake.positions[3]["X"] = 777
    src = joystick.JoystickSource(joystick.list_devices(studio)[1], "X", studio)
    src.read_raw()                      # Studio иска устройството
    reader.step()
    assert src.read_raw() == 777 and studio.pos(3).dwButtons == 0b101 and studio.pos(1) is None


def test_only_asked_devices_are_read_and_unplugged_one_comes_back(studio):
    fake, t, reads = FakeApi(), [0.0], []
    pos = fake.pos
    fake.pos = lambda i: reads.append(i) or pos(i)
    reader = joy_process.Reader(studio.block, fake, clock=lambda: t[0])
    reads.clear()
    reader.step()
    assert reads == []
    studio.pos(0)
    reader.step()
    assert reads == [0]
    old = fake.positions.pop(0)
    reader.step()
    assert studio.pos(0) is None
    reads.clear()
    reader.step()
    assert reads == []                  # откачено: не се търси на всяка стъпка
    fake.positions[0] = old
    t[0] += 0.6
    reader.step()
    assert studio.pos(0).dwXpos == 32768


def test_half_written_slot_gives_the_last_good_values(studio):
    fake = FakeApi()
    joy_process.Reader(studio.block, fake)
    assert studio.pos(0).dwXpos == 32768
    studio.block.slots[0].seq += 1      # помощникът падна по средата на запис
    studio.block.slots[0].info.dwXpos = 5
    assert studio.pos(0).dwXpos == 32768
    joy_process.Reader(studio.block, fake)
    assert studio.block.slots[0].seq % 2 == 0 and studio.pos(0).dwXpos == 32768


def test_real_process_restarts_after_a_crash_and_leaves_with_studio(tmp_path):
    api = joy_process.ControllerProcess(log=tmp_path / "studio.log")
    try:
        api.num_devs()
        assert api.block.refreshed == 1
        before = joystick.list_devices(api)
        first = api.proc
        first.kill()
        first.wait(5)
        assert wait(lambda: api._keep_alive() or api.restarts == 1)
        beat = api.block.beat
        assert wait(lambda: api.block.beat > beat + 5)
        assert joystick.list_devices(api) == before
        assert "started again" in (tmp_path / "studio.log").read_text(encoding="utf-8")
    finally:
        api.close()
    assert api.proc.poll() is not None


def test_helper_exits_when_studio_is_gone():
    code = ("import os, sys; from pracing_mr import joy_process as j; a = j.ControllerProcess(); a.num_devs();"
            "print(a.proc.pid, flush=True); os._exit(3)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60,
                         env={**__import__("os").environ, "PYTHONPATH": str(joy_process.Path(joy_process.__file__).parents[1])})
    pid = int(out.stdout)
    alive = lambda: str(pid) in subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
    assert wait(lambda: not alive(), 8)
