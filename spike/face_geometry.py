# SPDX-License-Identifier: MIT
"""MediaPipe's face-geometry metadata, read straight from the model bundle.

`models/bundle/geometry_pipeline_metadata_landmarks.binarypb` is the file the
MediaPipe FaceLandmarker uses to produce its "facial transformation matrix".
It holds two things this project wants and had been approximating by hand:

  * the CANONICAL FACE MODEL -- 468 vertices (x, y, z in centimetres, plus
    u, v texture coordinates) of a neutral metric face, indexed exactly like
    the landmark model's output; and
  * the PROCRUSTES LANDMARK BASIS -- the landmark ids MediaPipe treats as
    rigid enough to fit a head pose to, with a weight each. 33 points:
    forehead, temples, cheekbones, eye corners, nose bridge, jaw hinge. No
    nose tip, no chin, no mouth: those move when a person talks.

Decoded with a minimal protobuf wire reader so the board never imports
mediapipe (it SIGILLs there). Wire layout, verified 2026-12-12:

  FaceGeometryPipelineMetadata
    1: Mesh3d { 1: vertex_type, 2: primitive_type,
                3: repeated float vertex_buffer (2340 = 468 x 5),
                4: repeated uint32 index_buffer (2694 = 898 x 3) }
    2: repeated WeightedLandmarkRef { 1: uint32 landmark_id, 2: float weight }
    3: input_source
"""
import os
import struct

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PATH = os.path.join(os.path.dirname(HERE), "models", "bundle",
                            "geometry_pipeline_metadata_landmarks.binarypb")


def _varint(b, i):
    r = s = 0
    while True:
        c = b[i]
        i += 1
        r |= (c & 0x7F) << s
        s += 7
        if c < 0x80:
            return r, i


def _fields(b):
    i, out = 0, []
    while i < len(b):
        key, i = _varint(b, i)
        f, w = key >> 3, key & 7
        if w == 0:
            v, i = _varint(b, i)
            out.append((f, w, v))
        elif w == 1:
            out.append((f, w, b[i:i + 8])); i += 8
        elif w == 2:
            n, i = _varint(b, i)
            out.append((f, w, b[i:i + n])); i += n
        elif w == 5:
            out.append((f, w, b[i:i + 4])); i += 4
        else:
            raise ValueError("unsupported wire type %d" % w)
    return out


class FaceGeometry:
    """canonical: (468, 3) float64 in mm (file is cm, scaled x10).
    uv: (468, 2). faces: (898, 3) int. basis_ids: (33,) int. basis_w: (33,) float."""

    def __init__(self, path=DEFAULT_PATH):
        data = open(path, "rb").read()
        verts, idx, ids, ws = [], [], [], []
        for f, w, v in _fields(data):
            if f == 1 and w == 2:
                for g, ww, x in _fields(v):
                    if g == 3 and ww == 5:
                        verts.append(struct.unpack("<f", x)[0])
                    elif g == 4 and ww == 0:
                        idx.append(x)
            elif f == 2 and w == 2:
                lid = wt = None
                for g, ww, x in _fields(v):
                    if g == 1 and ww == 0:
                        lid = x
                    elif g == 2 and ww == 5:
                        wt = struct.unpack("<f", x)[0]
                if lid is not None:
                    ids.append(lid); ws.append(1.0 if wt is None else wt)
        v = np.array(verts, dtype=np.float64).reshape(-1, 5)
        if v.shape[0] != 468:
            raise ValueError("expected 468 canonical vertices, got %d" % v.shape[0])
        self.canonical = v[:, :3] * 10.0          # cm -> mm
        self.uv = v[:, 3:5]
        self.faces = np.array(idx, dtype=np.int64).reshape(-1, 3)
        self.basis_ids = np.array(ids, dtype=np.int64)
        self.basis_w = np.array(ws, dtype=np.float64)

    def __repr__(self):
        return "FaceGeometry(%d verts, %d tris, basis %d pts)" % (
            len(self.canonical), len(self.faces), len(self.basis_ids))


_CACHE = {}


def load(path=DEFAULT_PATH):
    if path not in _CACHE:
        _CACHE[path] = FaceGeometry(path)
    return _CACHE[path]


if __name__ == "__main__":
    g = load()
    print(g)
    print("canonical extent mm (x,y,z):", np.ptp(g.canonical, axis=0).round(1))
    print("basis ids:", g.basis_ids.tolist())
    print("basis weights:", g.basis_w.round(3).tolist())
    for name, i in (("nose tip 1", 1), ("chin 152", 152), ("L eye outer 33", 33),
                    ("R eye outer 263", 263), ("L ear 127", 127), ("R ear 356", 356),
                    ("L ear 234", 234), ("R ear 454", 454), ("forehead 10", 10)):
        print("  %-16s %s" % (name, g.canonical[i].round(1)))
