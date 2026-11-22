import pytest
from wheelxr.deploy import QuestDeployer, DeployError, PACKAGE


class FakeAdb:
    def __init__(self, devices_out="List of devices attached\nabc123\tdevice\n", install_out="Success", start_out="Starting: Intent"):
        self.calls = []
        self.devices_out, self.install_out, self.start_out = devices_out, install_out, start_out

    def __call__(self, cmd):
        self.calls.append(cmd)
        if "devices" in cmd:
            return 0, self.devices_out
        if "install" in cmd:
            return 0, self.install_out
        if "start" in cmd:
            return 0, self.start_out
        if "connect" in cmd:
            return 0, "connected to 192.168.1.50:5555"
        return 0, ""


def test_full_deploy_sequence():
    f = FakeAdb()
    QuestDeployer(runner=f).deploy("app.apk", "192.168.1.10", 9777)
    flat = [" ".join(c) for c in f.calls]
    assert any("install -r app.apk" in c for c in flat)
    start = [c for c in flat if " start " in c][0]
    assert PACKAGE in start and "pc_host 192.168.1.10" in start and "pc_port 9777" in start
    # заспиването се изключва преди инсталиране
    assert flat.index(next(c for c in flat if "screen_off_timeout" in c)) < flat.index(next(c for c in flat if " install " in c))


def test_no_device():
    f = FakeAdb(devices_out="List of devices attached\n\n")
    with pytest.raises(DeployError):
        QuestDeployer(runner=f).deploy("a.apk", "1.2.3.4")


def test_install_failure():
    f = FakeAdb(install_out="Failure [INSTALL_FAILED_OLDER_SDK]")
    with pytest.raises(DeployError):
        QuestDeployer(runner=f).deploy("a.apk", "1.2.3.4")


def test_connect_wifi_sets_device_and_targets_it():
    f = FakeAdb()
    d = QuestDeployer(runner=f)
    d.connect_wifi("192.168.1.50")
    assert d.device == "192.168.1.50:5555"
    d.devices()
    assert f.calls[-1][:3] == ["adb", "-s", "192.168.1.50:5555"]


def test_connect_failure():
    d = QuestDeployer(runner=lambda c: (0, "failed to connect"))
    with pytest.raises(DeployError):
        d.connect_wifi("10.0.0.1")
