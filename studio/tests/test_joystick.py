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


def test_simulated_source_range():
    sim = joystick.SimulatedSource(lock_deg=900, amplitude_deg=90, period_s=4)
    assert sim.raw_at(0) == pytest.approx(32767.5)
    # четвърт период = +90 градуса = 90/900 от обхвата над центъра
    assert sim.raw_at(1.0) == pytest.approx(32767.5 + 6553.5)


@pytest.mark.skipif(sys.platform != "win32", reason="winmm only on Windows")
def test_real_winmm_does_not_crash():
    # Истинският API: на машина без волан връща празен списък, но не гърми
    devs = joystick.list_devices()
    assert isinstance(devs, list)
