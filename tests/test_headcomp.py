"""Synthetic geometry for spike.headcomp -- no camera, no model.

A fake mapper stands in for the calibrated iris model: its features ARE the
eye-in-head direction (two angles), and it answers with the pixel that
direction hits from the CALIBRATION pose. That isolates the thing under
test -- the undo-pose / re-apply-pose algebra -- from iris quality.
"""
import math, os, sys
import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from spike import headcomp as hc

W, H = 1920, 1080
GEO = hc.ScreenGeometry(W, H, 338.0, 190.0, camera_x_mm=0.0, camera_y_mm=-110.0,
                        camera_z_mm=0.0, camera_pitch_deg=0.0)
EYE = np.array([0.0, 32.7, -36.0])


def feat_for(d_model, R_raw, t):
    """A features.extract()-shaped row for an eye-in-head direction + head pose."""
    yaw, pitch, roll = hc.euler_from_R(hc.N @ R_raw)
    a = math.atan2(d_model[0], d_model[2])          # columns 0/1 stand in for iris x/y
    b = math.atan2(d_model[1], d_model[2])
    return np.array([a, b, a, b, yaw, pitch, roll, t[0] / 100.0, t[1] / 100.0, t[2] / 1000.0])


def d_model_from_angles(a, b):
    d = np.array([math.tan(a), math.tan(b), 1.0]); return d / np.linalg.norm(d)


class StillMapper(object):
    """What a perfect still calibration would learn: direction -> pixel at pose 0."""
    def __init__(self, R0, t0):
        self.R0, self.t0 = R0, t0
    def predict(self, feat):
        d_model = d_model_from_angles(feat[0], feat[1])
        E0 = R0_E(self.R0, self.t0)
        return GEO.intersect(E0, self.R0 @ d_model)


def R0_E(R, t):
    return R @ EYE + t


def pose(yaw_deg=0.0, pitch_deg=0.0, roll_deg=0.0, t=(0.0, 20.0, 600.0)):
    R_rel = hc.R_from_euler(math.radians(yaw_deg), math.radians(pitch_deg), math.radians(roll_deg))
    return hc.N @ R_rel, np.asarray(t, dtype=np.float64)


def looking_at(target_px, R_raw, t):
    """Eye-in-head direction that looks at target_px from this pose."""
    P = GEO.px_to_cam(*target_px); E = R0_E(R_raw, t)
    d = (P - E) / np.linalg.norm(P - E)
    return R_raw.T @ d


R0, T0 = pose()
MAPPER = StillMapper(R0, T0)
TARGETS = [(960, 540), (200, 150), (1700, 150), (200, 950), (1700, 950), (960, 100)]


def test_euler_round_trip():
    for yaw, pitch, roll in [(0.1, -0.2, 0.05), (-0.4, 0.3, -0.1), (0.0, 0.0, 0.0)]:
        R = hc.R_from_euler(yaw, pitch, roll)
        assert np.allclose(hc.euler_from_R(R), (yaw, pitch, roll), atol=1e-9)


def test_screen_pixel_round_trip():
    for px, py in TARGETS:
        p = GEO.px_to_cam(px, py)
        assert np.allclose(GEO.cam_to_px(p), (px, py), atol=1e-9)
        # the screen plane really is where the pixel says it is
        assert abs(GEO.cam_to_screen(p)[2]) < 1e-9


def test_pose_from_feat_inverts_feat_for():
    R, t = pose(12.0, -7.0, 3.0, (30.0, -10.0, 550.0))
    f = feat_for(np.array([0.0, 0.0, 1.0]), R, t)
    R2, t2 = hc.pose_from_feat(f)
    assert np.allclose(R2, R, atol=1e-9) and np.allclose(t2, t, atol=1e-9)


def test_still_mapper_is_exact_at_calibration_pose():
    comp = hc.HeadCompensator(GEO, EYE).fit([feat_for(np.array([0, 0, 1.0]), R0, T0)], MAPPER)
    for tgt in TARGETS:
        f = feat_for(looking_at(tgt, R0, T0), R0, T0)
        assert np.allclose(MAPPER.predict(f), tgt, atol=1e-6)
        assert np.allclose(comp.predict(f), tgt, atol=1e-6)


@pytest.mark.parametrize("yaw,pitch,roll,t", [
    (15.0, 0.0, 0.0, (0.0, 20.0, 600.0)),      # turn
    (0.0, -12.0, 0.0, (0.0, 20.0, 600.0)),     # nod
    (0.0, 0.0, 0.0, (0.0, 20.0, 480.0)),       # lean in 120 mm
    (0.0, 0.0, 0.0, (80.0, 20.0, 600.0)),      # slide sideways 80 mm
    (-20.0, 8.0, 5.0, (-40.0, 35.0, 650.0)),   # all of it
])
def test_compensation_recovers_target_after_head_motion(yaw, pitch, roll, t):
    comp = hc.HeadCompensator(GEO, EYE).fit([feat_for(np.array([0, 0, 1.0]), R0, T0)], MAPPER)
    R, tt = pose(yaw, pitch, roll, t)
    worst_raw, worst_comp = 0.0, 0.0
    for tgt in TARGETS:
        f = feat_for(looking_at(tgt, R, tt), R, tt)
        raw = np.hypot(*(np.subtract(MAPPER.predict(f), tgt)))
        fixed = np.hypot(*(np.subtract(comp.predict(f), tgt)))
        worst_raw, worst_comp = max(worst_raw, raw), max(worst_comp, fixed)
    # The still mapper is wrong by a lot once the head moves; the
    # compensation is exact on synthetic geometry.
    assert worst_raw > 40.0, worst_raw
    assert worst_comp < 1e-4, worst_comp


def test_strength_blends_between_raw_and_compensated():
    R, t = pose(15.0)
    f = feat_for(looking_at((960, 540), R, t), R, t)
    full = hc.HeadCompensator(GEO, EYE, strength=1.0).fit([feat_for(np.array([0, 0, 1.0]), R0, T0)], MAPPER)
    half = hc.HeadCompensator(GEO, EYE, strength=0.5).fit([feat_for(np.array([0, 0, 1.0]), R0, T0)], MAPPER)
    raw = np.array(MAPPER.predict(f)); fc = np.array(full.predict(f)); hf = np.array(half.predict(f))
    assert np.allclose(hf, (raw + fc) / 2.0, atol=1e-6)


def test_looking_away_falls_back_to_the_raw_answer():
    comp = hc.HeadCompensator(GEO, EYE).fit([feat_for(np.array([0, 0, 1.0]), R0, T0)], MAPPER)
    R, t = pose(0.0)
    f = feat_for(looking_at((960, 540), R, t), R, t)
    # turn the LIVE head 170 degrees: the re-applied ray points away from the screen
    Rb, tb = pose(170.0)
    f[4:7] = hc.euler_from_R(hc.N @ Rb)
    out = comp.predict(f)
    assert np.allclose(out, MAPPER.predict(f), atol=1e-9)
    assert comp.stats["fallback"] == 1


def test_wrong_focal_length_scales_into_an_offset_that_grows_with_rotation():
    """Intrinsics matter: a 1.3x focal error scales the solved distance. A
    pure SIDEWAYS shift is still compensated exactly (the ray from the shifted
    eye hits P0 + shift whatever the depth), but under a head TURN the wrong
    eye position turns into an error that grows with the angle."""
    comp = hc.HeadCompensator(GEO, EYE).fit([feat_for(np.array([0, 0, 1.0]), R0, T0 * [1, 1, 1.3])], MAPPER)
    errs = []
    for yaw in (0.0, 10.0, 20.0):
        R, tt = pose(yaw)
        f = feat_for(looking_at((300, 540), R, tt), R, tt * [1, 1, 1.3])
        errs.append(np.hypot(*(np.subtract(comp.predict(f), (300, 540)))))
    assert errs[0] < 1e-6 and errs[1] > 1.0 and errs[1] < errs[2], errs


def test_sideways_shift_is_compensated_whatever_the_depth_error():
    comp = hc.HeadCompensator(GEO, EYE).fit([feat_for(np.array([0, 0, 1.0]), R0, T0 * [1, 1, 1.3])], MAPPER)
    R, tt = pose(0.0, 0.0, 0.0, (120.0, 20.0, 600.0))
    f = feat_for(looking_at((960, 540), R, tt), R, tt * [1, 1, 1.3])
    assert np.hypot(*(np.subtract(comp.predict(f), (960, 540)))) < 1e-6


def test_handedness_viewer_right_is_camera_left():
    """Physical fact the synthetic round trips cannot check: a point on the
    viewer's RIGHT half of the screen must have NEGATIVE camera x, because the
    lens faces the viewer. Getting this wrong flips every compensation."""
    p = GEO.px_to_cam(W - 1, H / 2)            # right edge of the screen, viewer's right
    assert p[0] < 0, p
    p = GEO.px_to_cam(0, H / 2)                 # left edge
    assert p[0] > 0, p
    # and the lens at +91 mm (viewer's right) sees the screen CENTRE on its right: +x
    g = hc.ScreenGeometry(W, H, 338.0, 190.0, camera_x_mm=91.0, camera_y_mm=-144.0, camera_z_mm=31.0)
    c = g.px_to_cam(W / 2, H / 2)
    assert c[0] > 0 and c[1] > 0 and c[2] < 0, c   # centre is right of, below, and behind the lens plane
