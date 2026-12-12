# SPDX-License-Identifier: MIT
"""features.head_pose(model="canonical33") recovers a known pose of the
canonical face, and is the default when the model bundle is present."""
import math
import os

import numpy as np
import pytest

from spike import face_geometry
from spike import features as F

pytestmark = pytest.mark.skipif(not os.path.exists(face_geometry.DEFAULT_PATH),
                                reason="models/bundle not fetched (setup.sh)")

W, H = 1640, 1232
K = np.array([[1361.0, 0, W / 2.0], [0, 1359.0, H / 2.0], [0, 0, 1.0]])


def _posed_landmarks(yaw_deg=0.0, pitch_deg=0.0, roll_deg=0.0, z=650.0):
    """All 468 canonical vertices projected at a known head pose, as the
    normalised (478, 3) array the backend returns (iris rows left zero)."""
    import cv2
    g = face_geometry.load()
    rp, ry, rr = (math.radians(a) for a in (pitch_deg, yaw_deg, roll_deg))
    Rx = np.array([[1, 0, 0], [0, math.cos(rp), -math.sin(rp)], [0, math.sin(rp), math.cos(rp)]])
    Ry = np.array([[math.cos(ry), 0, math.sin(ry)], [0, 1, 0], [-math.sin(ry), 0, math.cos(ry)]])
    Rz = np.array([[math.cos(rr), -math.sin(rr), 0], [math.sin(rr), math.cos(rr), 0], [0, 0, 1]])
    Rn = np.array([[1.0, 0, 0], [0, -1.0, 0], [0, 0, -1.0]])      # face the camera
    R = Rn @ (Rz @ Ry @ Rx)
    pts, _ = cv2.projectPoints(g.canonical, cv2.Rodrigues(R)[0],
                               np.array([[0.0], [0.0], [z]]), K, np.zeros(5))
    lm = np.zeros((478, 3))
    lm[:468, 0] = pts[:, 0, 0] / W
    lm[:468, 1] = pts[:, 0, 1] / H
    return lm


@pytest.mark.parametrize("yaw,pitch,roll", [(0, 0, 0), (20, 0, 0), (-15, 10, 0), (0, -12, 8), (25, 15, -5)])
def test_recovers_known_pose(yaw, pitch, roll):
    from spike import intrinsics
    intr = intrinsics.Intrinsics(fx=K[0, 0], fy=K[1, 1], cx=K[0, 2], cy=K[1, 2],
                                 dist_coeffs=np.zeros(5), width=W, height=H)
    y, p, r, t = F.head_pose(_posed_landmarks(yaw, pitch, roll), W, H, intr=intr, model="canonical33")
    assert abs(math.degrees(y) - yaw) < 0.5
    assert abs(math.degrees(p) - pitch) < 0.5
    assert abs(math.degrees(r) - roll) < 0.5
    assert abs(t[2] - 650.0) < 5.0


def test_default_is_canonical_and_hand6_differs():
    assert F.HEAD_POSE_MODEL == "canonical33"
    lm = _posed_landmarks(20, 0, 0)
    from spike import intrinsics
    intr = intrinsics.Intrinsics(fx=K[0, 0], fy=K[1, 1], cx=K[0, 2], cy=K[1, 2],
                                 dist_coeffs=np.zeros(5), width=W, height=H)
    y_default = F.head_pose(lm, W, H, intr=intr)[0]
    y_hand = F.head_pose(lm, W, H, intr=intr, model="hand6")[0]
    assert abs(math.degrees(y_default) - 20) < 0.5
    # the hand model's shallower depth reads the same face at a different yaw
    assert abs(math.degrees(y_hand) - math.degrees(y_default)) > 1.0


def test_unknown_model_rejected():
    with pytest.raises(ValueError):
        F.head_pose(_posed_landmarks(), W, H, focal_px=1360.0, model="nonsense")


def test_headcomp_eye_model_follows_pose_model(monkeypatch):
    """The compensator's eye offset must be in the frame of the pose model
    that produces the feature columns; mixing them puts the eye ~90 mm off."""
    from spike import headcomp as hc
    geo = hc.ScreenGeometry(1920, 1080, 423.0, 238.0, 91.0, -144.0, 31.0, 0.0)
    monkeypatch.setattr(F, "HEAD_POSE_MODEL", "canonical33")
    assert np.allclose(hc.HeadCompensator(geo).eye_model, F.EYE_MODEL_MM["canonical33"])
    monkeypatch.setattr(F, "HEAD_POSE_MODEL", "hand6")
    assert np.allclose(hc.HeadCompensator(geo).eye_model, F.EYE_MODEL_MM["hand6"])
    assert np.linalg.norm(np.subtract(F.EYE_MODEL_MM["hand6"], F.EYE_MODEL_MM["canonical33"])) > 50
