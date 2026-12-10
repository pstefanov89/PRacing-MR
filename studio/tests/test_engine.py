import pytest

from pracing_mr import shm
from pracing_mr.engine import Engine
from pracing_mr.settings import StudioSettings
from test_joystick import FakeApi


def make(source="sim", **steer):
    s = StudioSettings()
    s.steering.source = source
    for k, v in steer.items():
        setattr(s.steering, k, v)
    block = shm.SharedBlock()
    return s, block, Engine(s, block=block, api=FakeApi(), clock=lambda: 0.0)


def test_sim_writes_angle_to_shared_memory():
    s, block, eng = make("sim", lock_deg=900, sim_amplitude_deg=90, sim_period_s=4)
    eng.step(now=1.0)  # четвърт период след старта (t0 = 0) -> +90
    d = block.read()
    assert d["angle_deg"] == pytest.approx(90, abs=0.01)
    assert d["delay_ms"] == 0   # 10.12: забавянето е махнато (полето в паметта остава за формата)
    assert d["timestamp_us"] == 1_000_000
    assert d["visible_mask"] == (1 << shm.OBJ_WHEEL) | (1 << shm.OBJ_HANDS)
    assert eng.state.source == "sim" and eng.state.connected
    s.hands_visible = False
    eng.step(now=1.1)
    assert block.read()["visible_mask"] == 1 << shm.OBJ_WHEEL
    s.wheel_visible, s.hands_visible = False, True
    eng.step(now=1.2)
    assert block.read()["visible_mask"] == 1 << shm.OBJ_HANDS


def test_sim_can_be_paused():
    s, block, eng = make("sim", lock_deg=900, sim_amplitude_deg=90, sim_period_s=4)
    s.steering.sim_paused = True
    eng.step(now=1.0)  # без пауза тук е +90
    assert block.read()["angle_deg"] == pytest.approx(0, abs=0.01)
    s.steering.sim_paused = False
    eng.step(now=1.0)
    assert block.read()["angle_deg"] == pytest.approx(90, abs=0.01)


def test_joystick_calibration_and_visibility():
    s, block, eng = make("joy", device_name="Simagic Alpha", axis="X", lock_deg=900)
    assert eng.state.source == "Simagic Alpha"
    eng.step(now=1.0)
    assert block.read()["angle_deg"] == pytest.approx(0.0, abs=0.01)  # 32768 е почти средата

    eng._source.api.positions[0]["X"] = 65535
    eng.step(now=1.01)
    assert block.read()["angle_deg"] == pytest.approx(450, abs=0.01)  # упор вдясно = половината от lock

    # 10.12: без обратна посока и ръчно центриране (махнати от Studio): нулата е винаги средата на оста
    eng._source.api.positions[0]["X"] = 0
    eng.step(now=1.02)
    assert block.read()["angle_deg"] == pytest.approx(-450, abs=0.01)

    s.wheel_visible = False
    eng.step(now=1.04)
    # Скритият волан маха само неговия бит; битът на ръцете (OBJ_HANDS, v0.3) си остава, докато ръцете са включени.
    assert block.read()["visible_mask"] == 1 << shm.OBJ_HANDS


def test_unplugged_wheel_keeps_last_angle():
    s, block, eng = make("joy", device_name="Simagic Alpha", axis="X", lock_deg=900)
    eng._source.api.positions[0]["X"] = 65535
    eng.step(now=1.0)
    del eng._source.api.positions[0]
    st = eng.step(now=1.1)
    assert not st.connected and st.raw is None
    assert block.read()["angle_deg"] == pytest.approx(450, abs=0.01)
    assert block.read()["timestamp_us"] == 1_100_000  # слоят вижда, че студиото работи


def test_missing_device_and_reconfigure():
    s, block, eng = make("joy", device_name="nope", device_id=9)
    assert eng.state.source == "none"
    assert not eng.step(now=1.0).connected
    s.steering.source = "sim"
    eng.reconfigure()
    assert eng.step(now=2.0).connected


def test_thread_runs_and_stops():
    import time

    s = StudioSettings()
    block = shm.SharedBlock()
    eng = Engine(s, block=block, api=FakeApi(), rate_hz=200)
    eng.start()
    time.sleep(0.3)
    eng.stop()
    # 200 Hz за 0.3 s: поне 30 записа дори на натоварена машина
    assert eng.state.writes >= 30


def test_wheel_plugged_in_after_start_is_found():
    """Базата е включена след Studio: без „Обнови“ се намира до RETRY_S секунди и ъгълът тръгва."""
    api = FakeApi()
    caps = api.caps
    api.caps = lambda i: None  # нищо не е включено
    s = StudioSettings()
    s.steering.source, s.steering.device_name, s.steering.lock_deg = "joy", "Simagic Alpha", 900
    block = shm.SharedBlock()
    eng = Engine(s, block=block, api=api, clock=lambda: 0.0)
    assert eng.state.source == "none" and not eng.step(now=1.0).connected
    api.caps = caps  # включена
    api.positions[0]["X"] = 65535
    assert not eng.step(now=1.5).connected  # още не е време за ново търсене
    st = eng.step(now=2.1)
    assert st.connected and block.read()["angle_deg"] == pytest.approx(450, abs=0.01)
    block.close()
