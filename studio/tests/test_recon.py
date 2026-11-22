import numpy as np
import pytest
from wheelxr.recon.sim import SyntheticWheel, orbit_cameras, render_mask
from wheelxr.recon.hull import make_grid, carve
from wheelxr.recon.pose import estimate_wheel_pose
from wheelxr.recon.camera import look_at, Camera


def test_look_at_projects_target_to_center():
    R, t = look_at((1, 2, 3), (0, 0, 0))
    cam = Camera(200, 200, 160, 120, 320, 240, R, t)
    uv, z = cam.project(np.array([[0.0, 0.0, 0.0]]))
    assert uv[0] == pytest.approx([160, 120], abs=1e-6)
    assert z[0] > 0
    assert np.allclose(R.T @ R, np.eye(3), atol=1e-9)


def test_wheel_contains_basic_points():
    w = SyntheticWheel(center=(0, 0, 0), normal=(0, 1, 0))
    p = np.array([[0.0, 0.0, 0.0],      # хъб
                  [0.14, 0.0, 0.0],     # рим
                  [0.0, 0.0, 0.14],     # рим (друга страна)
                  [0.0, 0.2, 0.0],      # далеч по нормалата
                  [0.07, 0.0, 0.07]])   # между спиците: празно или спица
    inside = w.contains(p)
    assert inside[0] and inside[1] and inside[2] and not inside[3]


@pytest.fixture(scope="module")
def scene():
    center = np.array([0.1, 0.5, -0.05])
    normal = np.array([0.2, 1.0, 0.3])
    normal /= np.linalg.norm(normal)
    wheel = SyntheticWheel(center=center, normal=normal)
    cams = orbit_cameras(center, radius=0.55, n=24, seed=3)
    masks = [render_mask(wheel, c, grid_n=70) for c in cams]
    pts, step = make_grid(center, 0.2, 61)
    keep = carve(pts, cams, masks)
    return wheel, pts, keep, step, center, normal


def test_hull_contains_ground_truth_and_is_not_huge(scene):
    wheel, pts, keep, step, *_ = scene
    gt = wheel.contains(pts)
    recall = (keep & gt).sum() / gt.sum()
    iou = (keep & gt).sum() / (keep | gt).sum()
    # Измерено: recall ~0.81, IoU ~0.78 при воксел 6.7 мм. Загубата е по границите
    # (дискретизация на маските и вокселите), не липсващи части.
    assert recall > 0.75
    assert iou > 0.70


def test_pose_recovery_from_hull(scene):
    wheel, pts, keep, step, center, normal = scene
    c, n, r = estimate_wheel_pose(pts[keep])
    assert np.linalg.norm(c - center) < 0.01            # < 1 см
    ang = np.degrees(np.arccos(min(1.0, abs(float(n @ normal)))))
    assert ang < 8.0
    assert r == pytest.approx(0.15, abs=0.02)


def test_pose_needs_points():
    with pytest.raises(ValueError):
        estimate_wheel_pose(np.zeros((3, 3)))


def test_noisy_masks_still_work():
    center = np.array([0.0, 0.5, 0.0])
    wheel = SyntheticWheel(center=center, normal=(0, 1, 0))
    cams = orbit_cameras(center, 0.55, 20, seed=5)
    masks = [render_mask(wheel, c, grid_n=60, noise_px=0.7, seed=i) for i, c in enumerate(cams)]
    pts, _ = make_grid(center, 0.2, 51)
    keep = carve(pts, cams, masks, min_views_fraction=0.9)
    c, n, r = estimate_wheel_pose(pts[keep])
    assert np.linalg.norm(c - center) < 0.015
