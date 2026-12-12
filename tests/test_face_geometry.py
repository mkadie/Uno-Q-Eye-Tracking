# SPDX-License-Identifier: MIT
"""spike.face_geometry reads MediaPipe's canonical face model and Procrustes
basis out of the model bundle. Skipped when the bundle is not fetched."""
import os

import numpy as np
import pytest

from spike import face_geometry

pytestmark = pytest.mark.skipif(not os.path.exists(face_geometry.DEFAULT_PATH),
                                reason="models/bundle not fetched (setup.sh)")


def test_shapes():
    g = face_geometry.load()
    assert g.canonical.shape == (468, 3)
    assert g.uv.shape == (468, 2)
    assert g.faces.shape[1] == 3 and g.faces.max() < 468
    assert len(g.basis_ids) == len(g.basis_w) == 33
    assert np.all(g.basis_w > 0) and abs(g.basis_w.sum() - 1.0) < 0.1   # sums to 1.06 in the shipped file


def test_metric_scale_is_millimetres():
    g = face_geometry.load()
    ext = np.ptp(g.canonical, axis=0)
    assert 140 < ext[0] < 170    # face width
    assert 160 < ext[1] < 190    # forehead to chin
    assert 80 < ext[2] < 120     # ear plane to nose tip


def test_convention_matches_hand_model():
    """Same axes as spike.features._MODEL_3D: y up, z toward the camera."""
    g = face_geometry.load()
    nose, chin, forehead = g.canonical[1], g.canonical[152], g.canonical[10]
    assert forehead[1] > nose[1] > chin[1]            # y up
    assert nose[2] > g.canonical[127][2]              # nose tip in front of the ear
    assert abs(nose[0]) < 1 and abs(chin[0]) < 1      # midline on x = 0


def test_mirror_symmetry():
    g = face_geometry.load()
    for l, r in ((33, 263), (127, 356), (234, 454), (61, 291), (133, 362)):
        a, b = g.canonical[l], g.canonical[r]
        assert abs(a[0] + b[0]) < 0.5 and abs(a[1] - b[1]) < 0.5 and abs(a[2] - b[2]) < 0.5


def test_basis_excludes_mobile_points():
    """MediaPipe's rigid basis has no nose tip, chin or mouth corner."""
    g = face_geometry.load()
    ids = set(g.basis_ids.tolist())
    assert not ids & {1, 152, 61, 291}
    assert {4, 33, 263, 133, 362, 127, 356} <= ids
