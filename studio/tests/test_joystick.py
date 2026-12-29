import sys

import pytest

from pracing_mr import joystick


class FakeApi:
    """Две устройства на номера 0 и 3; номер 1 е празен."""

    def __init__(self):
        self.positions = {0: dict(X=32768, Y=0, Z=65535), 3: dict(X=100, Y=200, Z=300)}
        self.buttons = {}  # номер -> dwButtons (бит 0 = бутон 1)

    def num_devs(self):
        return 16

    def caps(self, i):
        if i not in (0, 1, 3):
            return None
        c = joystick.JOYCAPSW()
        c.wMid, c.wPid = (0x3670, 0x0905) if i == 0 else (0x1234, 0x0001)
        c.szPname = "Generic"
        c.wXmax = c.wYmax = c.wZmax = 65535
        c.wNumAxes = 3
        return c

    def pos(self, i):
        if i not in self.positions:
            return None
        info = joystick.JOYINFOEX()
        for axis, v in self.positions[i].items():
            setattr(info, f"dw{axis}pos", v)
        info.dwButtons = self.buttons.get(i, 0)
        return info

    def oem_name(self, vid, pid):
        return "Simagic Alpha" if vid == 0x3670 else None


def test_list_devices_skips_unplugged_and_names():
    devs = joystick.list_devices(FakeApi())
    assert [(d.id, d.name) for d in devs] == [(0, "Simagic Alpha"), (3, "Generic")]
    assert devs[0].ranges["X"] == (0, 65535)
    assert devs[0].vid == 0x3670


def test_find_device_prefers_name():
    devs = joystick.list_devices(FakeApi())
    assert joystick.find_device(devs, "Simagic Alpha", 3).id == 0  # номерът се е сменил, името не
    assert joystick.find_device(devs, "missing", 3).id == 3
    assert joystick.find_device(devs, "missing", 7) is None


def test_find_device_same_name_uses_saved_id():
    """Fanatec: два „FANATEC Wheel“ (winmm 0 и 1), оста X мърда само на 1 (измерено с въртене, 26.11)."""
    devs = [joystick.Device(0, "FANATEC Wheel", 3767, 32, 6, {}), joystick.Device(1, "FANATEC Wheel", 3767, 32, 6, {}),
            joystick.Device(2, "PE GT2 Plate", 1155, 22882, 0, {})]
    assert joystick.find_device(devs, "FANATEC Wheel", 1).id == 1
    assert joystick.find_device(devs, "FANATEC Wheel", 0).id == 0
    assert joystick.find_device(devs, "FANATEC Wheel", 5).id == 0  # номерът се е сменил: първият с това име


def test_find_wheel():
    """27.12: така Windows показа Fanatec базата на потребителя: три еднакви имена, първото без оси."""
    dev = joystick.Device
    fan = [dev(1, "FANATEC Wheel", 3767, 32, 0, {}), dev(4, "FANATEC Wheel", 3767, 32, 6, {}),
           dev(5, "FANATEC Wheel", 3767, 32, 6, {})]
    box, pedals = dev(0, "Button box", 1, 1, 0, {}), dev(2, "Pedals", 1, 2, 3, {})
    find, first = joystick.find_wheel, joystick.first_wheel
    assert first([box, *fan]).id == 4 and find(fan, "", 4) is None                      # за пръв път: нито кутията, нито онзи без оси
    assert find(fan, "FANATEC Wheel", 5).id == 5                 # избраният не се сменя
    assert find(fan, "FANATEC Wheel", 1).id == 4 and find(fan, "FANATEC Wheel", 9).id == 4     # номерата са сменени
    assert find([box, pedals], "FANATEC Wheel", 2) is None       # изключен: педалите със същия номер не са волан
    assert first([box]) is None and first([]) is None
    assert find([box, pedals], "Button box", 0).id == 0          # изрично избран


def test_source_reads_axis_and_unplug():
    api = FakeApi()
    dev = joystick.list_devices(api)[0]
    src = joystick.JoystickSource(dev, "Z", api)
    assert src.read_raw() == 65535
    assert src.read_all()["X"] == 32768
    del api.positions[0]
    assert src.read_raw() is None
    with pytest.raises(ValueError):
        joystick.JoystickSource(dev, "Q", api)


@pytest.mark.skipif(sys.platform != "win32", reason="winmm only on Windows")
def test_real_winmm_does_not_crash():
    # Истинският API: на машина без волан връща празен списък, но не гърми
    devs = joystick.list_devices()
    assert isinstance(devs, list)


def test_windows_is_asked_by_one_thread_at_a_time():
    # 29.12: краш на Studio в dinput.dll; двигателят и прозорецът питаха за устройствата едновременно
    import threading
    import time
    inside, most = [0], [0]

    def call(*_):
        inside[0] += 1
        most[0] = max(most[0], inside[0])
        time.sleep(0.002)
        inside[0] -= 1
        return 0

    class Dll:
        joyGetPosEx = joyGetDevCapsW = joyGetNumDevs = staticmethod(call)

    def api():
        a = joystick.WinMM.__new__(joystick.WinMM)      # без winmm: различни обекти, един Windows
        a._dll = Dll
        return a

    ts = [threading.Thread(target=lambda a=api(): [(a.pos(0), a.caps(0), a.num_devs()) for _ in range(10)])
          for _ in range(3)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert most[0] == 1
