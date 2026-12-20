import pytest

from pracing_mr import shm
from pracing_mr.engine import Engine
from pracing_mr.settings import StudioSettings
from test_joystick import FakeApi


def make(**steer):
    s = StudioSettings()
    for k, v in steer.items():
        setattr(s.steering, k, v)
    block = shm.SharedBlock()
    return s, block, Engine(s, block=block, api=FakeApi(), clock=lambda: 0.0)


def test_writes_angle_time_and_visibility_to_shared_memory():
    # 16.12: беше със симулацията (махната); същото с истинско устройство: упор вдясно при lock 900 = +450
    s, block, eng = make(device_name="Simagic Alpha", lock_deg=900)
    eng._source.api.positions[0]["X"] = 65535
    eng.step(now=1.0)
    d = block.read()
    assert d["angle_deg"] == pytest.approx(450, abs=0.01)
    assert d["delay_ms"] == 0   # 10.12: забавянето е махнато (полето в паметта остава за формата)
    assert d["timestamp_us"] == 1_000_000
    assert d["visible_mask"] == (1 << shm.OBJ_WHEEL) | (1 << shm.OBJ_HANDS)
    s.hands_visible = False
    eng.step(now=1.1)
    assert block.read()["visible_mask"] == 1 << shm.OBJ_WHEEL
    s.wheel_visible, s.hands_visible = False, True
    eng.step(now=1.2)
    assert block.read()["visible_mask"] == 1 << shm.OBJ_HANDS


def test_no_device_chosen_writes_a_straight_wheel():
    # Без избрано устройство (нова инсталация без волан): паметта е жива (слоят рисува), воланът стои прав
    s, block, eng = make()
    st = eng.step(now=1.0)
    assert eng.state.source == "none" and not st.connected
    assert block.read()["angle_deg"] == 0 and block.read()["timestamp_us"] == 1_000_000


def test_joystick_calibration_and_visibility():
    s, block, eng = make(device_name="Simagic Alpha", axis="X", lock_deg=900)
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
    s, block, eng = make(device_name="Simagic Alpha", axis="X", lock_deg=900)
    eng._source.api.positions[0]["X"] = 65535
    eng.step(now=1.0)
    del eng._source.api.positions[0]
    st = eng.step(now=1.1)
    assert not st.connected and st.raw is None
    assert block.read()["angle_deg"] == pytest.approx(450, abs=0.01)
    assert block.read()["timestamp_us"] == 1_100_000  # слоят вижда, че студиото работи


def test_missing_device_and_reconfigure():
    s, block, eng = make(device_name="nope", device_id=9)
    assert eng.state.source == "none"
    assert not eng.step(now=1.0).connected
    # 16.12: без симулацията: друго устройство (и без него нищо не е свързано, ъгълът стои)
    s.steering.device_name = "Simagic Alpha"
    eng.reconfigure()
    assert eng.step(now=2.0).connected


def test_thread_runs_and_stops():
    import time

    s = StudioSettings()
    block = shm.SharedBlock()
    eng = Engine(s, block=block, api=FakeApi(), rate_hz=200)
    eng.start()
    # 20.12: беше „0.3 s -> поне 30 записа“; на GitHub (Windows) паднало с 24: таймерът там е ~15.6 ms, т.е. ~64 Hz,
    # не 200. Проверява се, че нишката пише и спира, а не колко бърза е машината: до 30 записа, най-много 5 s
    t0 = time.time()
    while eng.state.writes < 30 and time.time() - t0 < 5:
        time.sleep(0.01)
    eng.stop()
    assert eng.state.writes >= 30
    after = eng.state.writes
    time.sleep(0.1)
    assert eng.state.writes == after          # спряна: не пише повече


def test_wheel_plugged_in_after_start_is_found():
    """Базата е включена след Studio: без „Обнови“ се намира до RETRY_S секунди и ъгълът тръгва."""
    api = FakeApi()
    caps = api.caps
    api.caps = lambda i: None  # нищо не е включено
    s = StudioSettings()
    s.steering.device_name, s.steering.lock_deg = "Simagic Alpha", 900
    block = shm.SharedBlock()
    eng = Engine(s, block=block, api=api, clock=lambda: 0.0)
    assert eng.state.source == "none" and not eng.step(now=1.0).connected
    api.caps = caps  # включена
    api.positions[0]["X"] = 65535
    assert not eng.step(now=1.5).connected  # още не е време за ново търсене
    st = eng.step(now=2.1)
    assert st.connected and block.read()["angle_deg"] == pytest.approx(450, abs=0.01)
    block.close()
