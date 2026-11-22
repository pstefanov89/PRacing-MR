import numpy as np
import pytest
from wheelxr.steering import SteeringCalibration, DelayLine, estimate_lag


def test_center_and_limits():
    c = SteeringCalibration(0, 65535, 900)
    assert c.to_degrees(32767.5) == pytest.approx(0)
    assert c.to_degrees(65535) == pytest.approx(450)
    assert c.to_degrees(0) == pytest.approx(-450)
    assert c.to_degrees(70000) == pytest.approx(450)  # clamp


def test_custom_center():
    c = SteeringCalibration(0, 1000, 540, center_raw=400)
    assert c.to_degrees(400) == 0
    assert c.to_degrees(400 + 100) == pytest.approx(54)


def test_from_samples():
    c = SteeringCalibration.from_samples([10, 500, 990, 20], 720)
    assert (c.raw_min, c.raw_max) == (10, 990)
    assert c.center_raw == 500


def test_invalid_calibration():
    with pytest.raises(ValueError):
        SteeringCalibration(5, 5, 900)
    with pytest.raises(ValueError):
        SteeringCalibration(0, 1, 0)


def test_delay_line_interpolation():
    d = DelayLine()
    for i in range(11):
        d.push(i * 0.01, i * 10.0)  # 1000 deg/s
    assert d.angle_at(0.055) == pytest.approx(55.0)
    assert d.delayed(now=0.10, delay_s=0.04) == pytest.approx(60.0)
    assert d.angle_at(-1) == 0.0
    assert d.angle_at(5) == 100.0


def test_delay_line_trims_and_rejects_bad_time():
    d = DelayLine(max_age_s=0.05)
    for i in range(100):
        d.push(i * 0.01, float(i))
    assert len(d) < 15
    assert d.angle_at(0.99 - 0.03) == pytest.approx(96.0)
    with pytest.raises(ValueError):
        d.push(0.5, 0.0)
    with pytest.raises(LookupError):
        DelayLine().angle_at(0)


@pytest.mark.parametrize("lag", [0.0, 0.037, 0.08, 0.123])
def test_estimate_lag(lag):
    dt = 0.002
    t = np.arange(0, 3, dt)
    f = lambda x: 200 * np.sin(2 * np.pi * 0.7 * x) + 80 * np.sin(2 * np.pi * 1.9 * x + 1)
    ref = f(t)
    obs = f(t - lag)
    assert estimate_lag(ref, obs, dt) == pytest.approx(lag, abs=0.002)


def test_estimate_lag_with_noise():
    rng = np.random.default_rng(1)
    dt = 0.005
    t = np.arange(0, 6, dt)
    f = lambda x: 150 * np.sin(2 * np.pi * 0.5 * x) + 60 * np.sin(2 * np.pi * 1.3 * x)
    obs = f(t - 0.06) + rng.normal(0, 8, t.size)
    assert estimate_lag(f(t), obs, dt) == pytest.approx(0.06, abs=0.01)


def test_estimate_lag_input_validation():
    with pytest.raises(ValueError):
        estimate_lag([1, 2], [1, 2], 0.01)
