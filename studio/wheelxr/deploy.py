"""Автоматично качване на скенера на Quest по ADB и пускане с адреса на PC,
за да изпраща логове. Всички ADB извиквания минават през `runner`, за тестове."""
from __future__ import annotations

import argparse
import re
import socket
import subprocess
import sys

PACKAGE = "com.wheelxr.scanner"
ACTIVITY = "com.unity3d.player.UnityPlayerActivity"


def default_runner(args):
    r = subprocess.run(args, capture_output=True, text=True, timeout=180)
    return r.returncode, r.stdout + r.stderr


def local_ip() -> str:
    """IP на PC в локалната мрежа (без реално изпращане на пакети)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


class DeployError(RuntimeError):
    pass


class QuestDeployer:
    def __init__(self, adb="adb", device=None, runner=default_runner):
        self.adb = adb
        self.device = device  # "ip:5555" или сериен номер; None = единственото устройство
        self.run = runner

    def _adb(self, *args, check=True):
        cmd = [self.adb] + (["-s", self.device] if self.device else []) + list(args)
        code, out = self.run(cmd)
        if check and code != 0:
            raise DeployError(f"{' '.join(cmd)} failed ({code}): {out.strip()}")
        return out

    def connect_wifi(self, ip: str, port: int = 5555):
        out = self.run([self.adb, "connect", f"{ip}:{port}"])[1]
        if "connected" not in out:
            raise DeployError(f"adb connect failed: {out.strip()}")
        self.device = f"{ip}:{port}"

    def devices(self):
        out = self._adb("devices")
        return [m.group(1) for m in re.finditer(r"^(\S+)\s+device$", out, re.M)]

    def keep_awake(self):
        """Спира заспиването и датчика за доближаване (не е проверено на всички OS версии)."""
        self._adb("shell", "settings", "put", "system", "screen_off_timeout", "2147483647", check=False)
        self._adb("shell", "am", "broadcast", "-a", "com.oculus.vrpowermanager.prox_close", check=False)

    def install(self, apk: str):
        out = self._adb("install", "-r", apk)
        if "Success" not in out:
            raise DeployError(f"install failed: {out.strip()}")

    def launch(self, pc_host: str, pc_port: int = 9777):
        self._adb("shell", "am", "force-stop", PACKAGE, check=False)
        out = self._adb("shell", "am", "start", "-n", f"{PACKAGE}/{ACTIVITY}",
                        "-e", "pc_host", pc_host, "-e", "pc_port", str(pc_port))
        if "Error" in out:
            raise DeployError(f"launch failed: {out.strip()}")

    def deploy(self, apk: str, pc_host: str, pc_port: int = 9777):
        if not self.devices():
            raise DeployError("no device in 'adb devices'")
        self.keep_awake()
        self.install(apk)
        self.launch(pc_host, pc_port)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Deploy WheelXR scanner to Quest")
    ap.add_argument("apk")
    ap.add_argument("--quest-ip", help="ако е зададен: adb connect ip:5555")
    ap.add_argument("--pc-host", default=None)
    ap.add_argument("--pc-port", type=int, default=9777)
    ap.add_argument("--adb", default="adb")
    a = ap.parse_args(argv)
    d = QuestDeployer(adb=a.adb)
    try:
        if a.quest_ip:
            d.connect_wifi(a.quest_ip)
        d.deploy(a.apk, a.pc_host or local_ip(), a.pc_port)
    except DeployError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    print("Deployed and launched.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
