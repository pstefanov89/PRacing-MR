import pytest

from pracing_mr.steering import SteeringCalibration


def test_center_is_the_middle_and_lock_scales():
    c = SteeringCalibration(0, 1000, 900)
    assert c.to_degrees(500) == 0
    assert c.to_degrees(1000) == 450 and c.to_degrees(0) == -450
    assert c.to_degrees(750) == pytest.approx(225)


def test_clamped_to_half_lock():
    c = SteeringCalibration(100, 200, 540)
    assert c.to_degrees(10_000) == 270 and c.to_degrees(-5) == -270


@pytest.mark.parametrize("args", [(10, 10, 900), (0, 1000, 0)])
def test_invalid(args):
    with pytest.raises(ValueError):
        SteeringCalibration(*args)
