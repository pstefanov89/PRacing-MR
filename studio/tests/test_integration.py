"""Python студио -> истинска именувана споделена памет -> C++ (shm_probe.exe, същият код като слоя)."""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from pracing_mr import shm

# Собствено име (PRACING_SHM_NAME), за да не пречи пуснато Studio
TEST_SHM = f"PRacingMR.Test.{os.getpid()}"
PROBE = Path(os.environ.get("PRACING_BUILD_DIR") or Path(__file__).resolve().parents[2] / "build" / "Release") / "shm_probe.exe"

pytestmark = pytest.mark.skipif(sys.platform != "win32" or not PROBE.exists(),
                                reason="needs Windows and a built layer (cmake --build build --config Release)")


def probe() -> dict:
    out = subprocess.run([str(PROBE)], capture_output=True, text=True, timeout=10,
                         env={**os.environ, "PRACING_SHM_NAME": TEST_SHM}).stdout.split()
    assert out and out[0] == "ok", out
    return {k: float(v) for k, v in (kv.split("=") for kv in out[1:])}


def test_named_shared_memory_and_clock():
    block = shm.SharedBlock(tagname=TEST_SHM)
    try:
        block.write(0, int(time.perf_counter() * 1e6), -123.25, 42.0, 1)
        r = probe()
        assert r["angle"] == pytest.approx(-123.25)
        assert r["delay"] == 42.0 and r["mask"] == 1
        # perf_counter (Python) и QPC (C++) са един часовник: възрастта е времето за стартиране на процеса
        assert 0 <= r["age_ms"] < 2000
        block.write(0, int(time.perf_counter() * 1e6), 7.5, 10.0, 0)
        assert probe()["angle"] == pytest.approx(7.5)
    finally:
        block.close()
