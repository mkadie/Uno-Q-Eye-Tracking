"""Geometric head compensation for a still-calibrated gaze mapper.

THE PROBLEM IT SOLVES. The gaze mapper is calibrated with the head still,
so it learns iris -> screen for ONE head pose. Move the head and the same
eye-in-head direction lands somewhere else on the screen; the mapper cannot
know that. Putting head pose INTO the regression does not help -- measured
2026-10-04, twice: a still calibration gives the head column no variance,
so the fit cannot learn its coefficient, and one degree of head wobble moved
the cursor 1290 px. The error is bias that follows the head, not jitter
(scatter/error 0.22 at the faire), and the one visitor whose head was held
still scored 2.11 deg against a 6.26 deg median.

WHAT THIS DOES INSTEAD. Treat the still mapper as what it is -- a map from
iris features to the point the eye looked at FROM THE CALIBRATION POSE --
and undo that pose geometrically:

    1. mapper(feat) -> P0, a screen point.      (calibration-pose answer)
    2. eye-in-head direction  d_head = R0^T (P0 - E0) / |P0 - E0|
       where R0, E0 are the head rotation and eye centre AT CALIBRATION.
    3. re-apply the LIVE pose:  d = R d_head,  from the live eye centre E.
    4. intersect the ray (E, d) with the screen plane -> P.

Head rotation and translation are compensated by construction; nothing
about the head is regressed, so the calibration protocol stays short and
still. The per-frame head pose comes from the feature vector itself
(features.extract columns 4-9: yaw, pitch, roll and the solvePnP
translation), so collect_point() and the talker need no new plumbing.

WHAT IT NEEDS, AND WHAT IT COSTS IF THEY ARE WRONG.
  - Camera intrinsics for THIS lens. The translation t and therefore every
    eye position is proportional to f; the C920's file on IMX219 frames is
    wrong by the ratio of the two focal lengths. tools/calibrate_camera.py
    capture csi.
  - Camera-to-screen geometry, config [screen_geometry]. An error here is a
    SYSTEMATIC offset that grows with head movement, not noise.
  - The eye centre in the face model. First-order insensitive: a 10 mm error
    at 600 mm is ~1 deg of direction, and only the part that CHANGES with
    pose leaks through.
  - A head pose that is not noise. The face mesh's solvePnP pose jitters;
    `strength` < 1 and the cursor's OneEuro filter are the mitigations until
    the second camera supplies pose stereoscopically.

Coordinates: camera frame is OpenCV's (x right, y DOWN, z forward out of the
lens) -- and because the lens faces the viewer, camera +x is the VIEWER'S
LEFT. Screen frame: origin at the active-area centre, x to the viewer's
right, y DOWN, z out of the screen toward the viewer. So x_c = -x_s. Euler convention is
features.head_pose()'s: angles of R_rel = N @ R_raw, decomposed ZYX, i.e.
R_rel = Rz(roll) @ Ry(yaw) @ Rx(pitch), N = diag(1, -1, -1).
"""
import math
import numpy as np

from spike import features

# N: 180 deg about x. The canonical face model faces away from the camera, so
# a head looking at the lens has R_raw ~ N, and features.head_pose() reports
# Euler angles of N @ R_raw so that they sit near zero. N is its own inverse.
N = np.diag([1.0, -1.0, -1.0])

# feature columns written by features.extract()
YAW, PITCH, ROLL, TX, TY, TZ = 4, 5, 6, 7, 8, 9
T_SCALE = np.array([100.0, 100.0, 1000.0])   # columns 7-9 are t / these, mm


def R_from_euler(yaw, pitch, roll):
    """R_rel for features.head_pose()'s decomposition (ZYX)."""
    cy, sy = math.cos(yaw), math.sin(yaw)
    cp, sp = math.cos(pitch), math.sin(pitch)
    cr, sr = math.cos(roll), math.sin(roll)
    Rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Rz = np.array([[cr, -sr, 0], [sr, cr, 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def euler_from_R(R):
    """The decomposition in features.head_pose(), kept identical on purpose."""
    sy = float(np.sqrt(R[0, 0] ** 2 + R[1, 0] ** 2))
    if sy > 1e-6:
        pitch = float(np.arctan2(R[2, 1], R[2, 2]))
        yaw = float(np.arctan2(-R[2, 0], sy))
        roll = float(np.arctan2(R[1, 0], R[0, 0]))
    else:
        pitch = float(np.arctan2(-R[1, 2], R[1, 1]))
        yaw = float(np.arctan2(-R[2, 0], sy))
        roll = 0.0
    return yaw, pitch, roll


def pose_from_feat(feat):
    """(R_raw, t_mm) of the head from a features.extract() row."""
    f = np.asarray(feat, dtype=np.float64)
    R_rel = R_from_euler(f[YAW], f[PITCH], f[ROLL])
    return N @ R_rel, f[[TX, TY, TZ]] * T_SCALE


class ScreenGeometry(object):
    """Pixels <-> camera-frame millimetres, through the screen plane."""

    def __init__(self, width_px, height_px, width_mm, height_mm,
                 camera_x_mm=0.0, camera_y_mm=-110.0, camera_z_mm=0.0,
                 camera_pitch_deg=0.0):
        self.W, self.H = float(width_px), float(height_px)
        self.mmx, self.mmy = width_mm / self.W, height_mm / self.H
        self.C = np.array([camera_x_mm, camera_y_mm, camera_z_mm], dtype=np.float64)
        th = math.radians(camera_pitch_deg)
        # Camera axes expressed in the SCREEN frame. The camera FACES the
        # viewer, so its right (+x, image right) is the viewer's LEFT: x_c is
        # -x_s. MEASURED 2026-11-27, the hard way: with x_c = +x_s the
        # compensation moved every point the wrong way under a head turn and
        # sitting B came out worse than the uncompensated A (p95 1229 vs
        # 837 px). The synthetic tests could not see it because they used
        # the same convention on both sides; test_handedness pins it now.
        # The screen frame (x right, y down, z toward viewer) is left-handed
        # and the camera frame (OpenCV) is right-handed, so Rc has det -1;
        # it is a change of coordinates, not a rotation, and that is fine.
        # Pitch > 0 tilts the lens down toward the viewer: z_c swings from +n
        # toward +y (down).
        x_c = np.array([-1.0, 0.0, 0.0])
        y_c = np.array([0.0, math.cos(th), -math.sin(th)])
        z_c = np.array([0.0, math.sin(th), math.cos(th)])
        self.Rc = np.stack([x_c, y_c, z_c], axis=1)     # cam -> screen (orthogonal, det -1)
        self.n = np.array([0.0, 0.0, 1.0])

    @classmethod
    def from_config(cls, cfg):
        s, g = cfg["screen"], cfg.get("screen_geometry", {})
        return cls(s["width_px"], s["height_px"], s["width_mm"], s["height_mm"],
                   g.get("camera_x_mm", 0.0), g.get("camera_y_mm", -110.0),
                   g.get("camera_z_mm", 0.0), g.get("camera_pitch_deg", 0.0))

    def cam_to_screen(self, p_cam):
        return self.C + self.Rc @ np.asarray(p_cam, dtype=np.float64)

    def screen_to_cam(self, p_s):
        return self.Rc.T @ (np.asarray(p_s, dtype=np.float64) - self.C)

    def px_to_cam(self, px, py):
        p_s = np.array([(px - self.W / 2.0) * self.mmx, (py - self.H / 2.0) * self.mmy, 0.0])
        return self.screen_to_cam(p_s)

    def cam_to_px(self, p_cam):
        p_s = self.cam_to_screen(p_cam)
        return (p_s[0] / self.mmx + self.W / 2.0, p_s[1] / self.mmy + self.H / 2.0)

    def intersect(self, origin_cam, dir_cam):
        """Pixel where the ray hits the screen plane, or None if it does not."""
        o = self.cam_to_screen(origin_cam)
        d = self.Rc @ np.asarray(dir_cam, dtype=np.float64)
        dn = float(d @ self.n)
        if dn >= -1e-9:            # parallel to, or heading away from, the screen
            return None
        s = -float(o @ self.n) / dn
        if s <= 0:
            return None
        p = o + s * d
        return (p[0] / self.mmx + self.W / 2.0, p[1] / self.mmy + self.H / 2.0)


class HeadCompensator(object):
    """Wraps a fitted mapper; predict(feat) returns a head-compensated pixel."""

    def __init__(self, geometry, eye_model_mm=None, strength=1.0):
        self.geo = geometry
        if eye_model_mm is None:
            # Must be in the frame of the pose model that produces the feature
            # columns -- see features.EYE_MODEL_MM.
            eye_model_mm = features.EYE_MODEL_MM[features.HEAD_POSE_MODEL]
        self.eye_model = np.asarray(eye_model_mm, dtype=np.float64)
        self.strength = float(strength)
        self.mapper = None
        self.R0 = None
        self.t0 = None
        self.stats = {"frames": 0, "fallback": 0}

    @classmethod
    def from_config(cls, cfg, strength=1.0):
        g = cfg.get("screen_geometry", {})
        return cls(ScreenGeometry.from_config(cfg),
                   g.get("eye_model_mm"), strength)

    @property
    def fitted(self):
        return self.mapper is not None and self.R0 is not None

    def eye_centre(self, R_raw, t):
        return R_raw @ self.eye_model + t

    def fit(self, X, mapper):
        """X: the calibration feature rows (one per point); mapper: already fitted on them."""
        X = np.atleast_2d(np.asarray(X, dtype=np.float64))
        # Mean pose over the calibration. Angles are small and near zero
        # (they are measured relative to facing the camera), so an
        # arithmetic mean is fine; a circular mean would be overkill here.
        yaw, pitch, roll = X[:, YAW].mean(), X[:, PITCH].mean(), X[:, ROLL].mean()
        self.R0 = N @ R_from_euler(yaw, pitch, roll)
        self.t0 = X[:, [TX, TY, TZ]].mean(axis=0) * T_SCALE
        self.mapper = mapper
        return self

    def predict(self, feat):
        px0, py0 = self.mapper.predict(feat)
        self.stats["frames"] += 1
        if not self.fitted or self.strength <= 0:
            return px0, py0
        E0 = self.eye_centre(self.R0, self.t0)
        P0 = self.geo.px_to_cam(float(px0), float(py0))
        v = P0 - E0
        nv = float(np.linalg.norm(v))
        if nv < 1e-6:
            self.stats["fallback"] += 1
            return px0, py0
        d_model = self.R0.T @ (v / nv)                     # eye-in-head direction
        R, t = pose_from_feat(feat)
        E = self.eye_centre(R, t)
        hit = self.geo.intersect(E, R @ d_model)
        if hit is None:
            self.stats["fallback"] += 1
            return px0, py0
        px, py = hit
        if self.strength < 1.0:
            px = px0 + self.strength * (px - px0)
            py = py0 + self.strength * (py - py0)
        return float(px), float(py)
