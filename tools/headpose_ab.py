#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""A/B of head-pose estimators on recorded camera frames, with SIMULATED INPUT.

The question (2026-12-12): is there a steadier way to read head pose from the
face mesh than the hand-made 6-point solvePnP (nose tip, chin, eye corners,
mouth corners)? Candidates, all from the SAME 478 landmarks, so this costs no
extra inference:

  pnp6        the current estimator, spike.features.head_pose
  pnp33w      MediaPipe's own recipe: its 33 Procrustes-basis landmarks fitted
              to its canonical face model, weighted as it weights them
  pnp33       the same 33 points, unweighted
  ears_nose   the user's suggestion: ear-side points + nose ridge only
  pnp468      every canonical vertex, unweighted
  kabsch33w   3D-3D weighted Procrustes using the mesh's own z (no camera
              model at all) -- how MediaPipe's transformation matrix is made

Jitter is measured by SIMULATED INPUT: each frame is re-run R times with
sensor noise and a sub-pixel shift added, the landmarks are run again, and the
spread of each estimator's angles across those R runs is its sensitivity to
the image noise the real camera has. That isolates estimator noise from the
head actually moving, which a 2 s recording cadence cannot. Consecutive-frame
differences are reported too (they include real motion, equally for all).

  tools/headpose_ab.py captures/A_still_v2 --label A_still_v2 --max 60 --stride 2 --reps 6
"""
import argparse, glob, json, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import cv2
import numpy as np

from spike import features, face_geometry, intrinsics as intr_mod
from spike.backends.litert_backend import LiteRTBackend

GEO = face_geometry.load()
EAR_NOSE = (127, 356, 234, 454, 93, 323,     # ear-side oval points
            1, 4, 6, 168, 197, 195)           # nose tip, ridge, bridge


def euler_deg(R):
    """Yaw/pitch/roll in degrees relative to a head facing the camera -- the
    convention of spike.features.head_pose (see its singularity comment)."""
    R = features._NOMINAL_T @ R
    sy = float(np.sqrt(R[0, 0] ** 2 + R[1, 0] ** 2))
    if sy > 1e-6:
        pitch = np.arctan2(R[2, 1], R[2, 2]); yaw = np.arctan2(-R[2, 0], sy); roll = np.arctan2(R[1, 0], R[0, 0])
    else:
        pitch = np.arctan2(-R[1, 2], R[1, 1]); yaw = np.arctan2(-R[2, 0], sy); roll = 0.0
    return [float(np.degrees(yaw)), float(np.degrees(pitch)), float(np.degrees(roll))]


def pnp(ids, lm, w, h, K, dist, weights=None):
    pts2 = np.array([lm[i][:2] for i in ids], dtype=np.float64) * (w, h)
    pts3 = GEO.canonical[list(ids)]
    if weights is not None:
        rep = np.maximum(1, np.round(np.asarray(weights) / np.max(weights) * 25)).astype(int)
        pts2 = np.repeat(pts2, rep, axis=0); pts3 = np.repeat(pts3, rep, axis=0)
    ok, rvec, tvec = cv2.solvePnP(pts3, pts2, K, dist, flags=cv2.SOLVEPNP_ITERATIVE)
    if not ok:
        return None
    R, _ = cv2.Rodrigues(rvec)
    return euler_deg(R) + [float(x) for x in tvec.ravel()]


def kabsch(ids, lm, w, h, weights, zscale):
    """Weighted similarity fit of mesh points (x*w, y*h, z*crop_side) to canonical."""
    P = np.array([lm[i][:3] for i in ids], dtype=np.float64) * (w, h, zscale)
    Q = GEO.canonical[list(ids)]
    wt = np.asarray(weights, dtype=np.float64); wt = wt / wt.sum()
    pc = (P * wt[:, None]).sum(0); qc = (Q * wt[:, None]).sum(0)
    P0, Q0 = P - pc, Q - qc
    H = (P0 * wt[:, None]).T @ Q0            # maps P -> Q
    U, S, Vt = np.linalg.svd(H)
    d = np.sign(np.linalg.det(Vt.T @ U.T))
    D = np.diag([1, 1, d])
    R_pq = Vt.T @ D @ U.T                    # canonical = R_pq @ mesh
    # The mesh is in image coordinates (x right, y down, z into the image);
    # the PnP rotations map canonical -> camera. Invert to match.
    R_cam_from_canon = R_pq.T
    return euler_deg(R_cam_from_canon) + [0.0, 0.0, 0.0]


def estimators(lm, w, h, K, dist, intr, zscale):
    out = {}
    t = time.perf_counter()
    y, p, r, tv = features.head_pose(lm, w, h, intr=intr)
    out["pnp6"] = [np.degrees(y), np.degrees(p), np.degrees(r)] + [float(x) for x in tv]
    out["_ms_pnp6"] = (time.perf_counter() - t) * 1000
    for name, ids, wts in (("pnp33w", GEO.basis_ids, GEO.basis_w),
                           ("pnp33", GEO.basis_ids, None),
                           ("ears_nose", EAR_NOSE, None),
                           ("pnp468", range(468), None)):
        t = time.perf_counter()
        out[name] = pnp(ids, lm, w, h, K, dist, wts)
        out["_ms_" + name] = (time.perf_counter() - t) * 1000
    t = time.perf_counter()
    out["kabsch33w"] = kabsch(GEO.basis_ids, lm, w, h, GEO.basis_w, zscale)
    out["_ms_kabsch33w"] = (time.perf_counter() - t) * 1000
    return out


NAMES = ("pnp6", "pnp33w", "pnp33", "ears_nose", "pnp468", "kabsch33w")


def perturb(bgr, rng, sigma, shift):
    h, w = bgr.shape[:2]
    dx, dy = rng.uniform(-shift, shift, 2)
    M = np.array([[1, 0, dx], [0, 1, dy]], dtype=np.float64)
    img = cv2.warpAffine(bgr, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    if sigma > 0:
        img = np.clip(img.astype(np.float32) + rng.normal(0, sigma, img.shape).astype(np.float32), 0, 255).astype(np.uint8)
    return img, dx, dy


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("frames_dir")
    ap.add_argument("--label", required=True)
    ap.add_argument("--max", type=int, default=60)
    ap.add_argument("--stride", type=int, default=1)
    ap.add_argument("--reps", type=int, default=6)
    ap.add_argument("--noise", type=float, default=4.0, help="gray-level sigma added per rep")
    ap.add_argument("--shift", type=float, default=1.0, help="max sub-pixel shift per rep (px)")
    ap.add_argument("--intr", default=os.path.join(ROOT, "camera_intrinsics_csi1.json"))
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()

    files = sorted(glob.glob(os.path.join(a.frames_dir, "cam_*.png")) or
                   glob.glob(os.path.join(a.frames_dir, "cap_*.png")))[::a.stride][:a.max]
    if not files:
        sys.exit("no frames in %s" % a.frames_dir)
    im0 = cv2.imread(files[0]); h, w = im0.shape[:2]
    intr = intr_mod.load(a.intr, width=w, height=h)
    K, dist = intr.K, intr.dist_coeffs
    models = os.path.join(ROOT, "models", "bundle")
    be = LiteRTBackend(os.path.join(models, "face_detector.tflite"),
                       os.path.join(models, "face_landmarks_detector.tflite"),
                       num_threads=a.threads, detect_input="both")
    rng = np.random.default_rng(a.seed)
    outdir = os.path.join(ROOT, "board_artifacts", "headpose_ab"); os.makedirs(outdir, exist_ok=True)
    outp = os.path.join(outdir, "%s.jsonl" % a.label)
    rows = []
    t_start = time.time()
    with open(outp, "w") as f:
        for n, fn in enumerate(files):
            bgr = cv2.imread(fn)
            res = be.detect(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
            if not res.ok:
                continue
            base = estimators(np.asarray(res.landmarks, dtype=np.float64), w, h, K, dist, intr, be.last_crop_side_px)
            reps = []
            for r in range(a.reps):
                img, dx, dy = perturb(bgr, rng, a.noise, a.shift)
                rr = be.detect(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
                if not rr.ok:
                    continue
                lm = np.asarray(rr.landmarks, dtype=np.float64).copy()
                lm[:, 0] -= dx / w; lm[:, 1] -= dy / h          # undo the shift
                reps.append(estimators(lm, w, h, K, dist, intr, be.last_crop_side_px))
            row = {"i": n, "file": os.path.basename(fn), "base": {k: base[k] for k in NAMES},
                   "ms": {k: base["_ms_" + k] for k in NAMES},
                   "reps": [{k: e[k] for k in NAMES} for e in reps]}
            f.write(json.dumps(row) + "\n"); rows.append(row)
            if n % 10 == 0:
                print("frame %d/%d  %.0fs" % (n + 1, len(files), time.time() - t_start), flush=True)

    # ---- summary ----
    print("\n== %s: %d frames, %d reps each, noise %.1f, shift %.1f px, %dx%d" %
          (a.label, len(rows), a.reps, a.noise, a.shift, w, h))
    print("%-10s %22s %22s %22s %9s %7s" % ("estimator", "jitter sd yaw deg", "sd pitch", "sd roll", "step yaw", "ms"))
    print("%-10s %22s %22s %22s %9s %7s" % ("", "med / p90", "med / p90", "med / p90", "med", ""))
    summary = {}
    for k in NAMES:
        sds = []
        for row in rows:
            v = np.array([e[k][:3] for e in row["reps"] if e[k] is not None])
            if len(v) >= 2:
                sds.append(v.std(0, ddof=1))
        sds = np.array(sds) if sds else np.full((1, 3), np.nan)
        base = np.array([row["base"][k][:3] for row in rows if row["base"][k] is not None])
        step = np.abs(np.diff(base, axis=0))
        ms = np.median([row["ms"][k] for row in rows])
        s = {"sd_med": np.median(sds, 0).round(3).tolist(), "sd_p90": np.percentile(sds, 90, 0).round(3).tolist(),
             "step_med": np.median(step, 0).round(3).tolist(), "yaw_range": [float(base[:, 0].min()), float(base[:, 0].max())],
             "ms": round(float(ms), 2)}
        summary[k] = s
        print("%-10s %9.3f / %-10.3f %9.3f / %-10.3f %9.3f / %-10.3f %9.3f %7.2f" % (
            k, s["sd_med"][0], s["sd_p90"][0], s["sd_med"][1], s["sd_p90"][1], s["sd_med"][2], s["sd_p90"][2],
            s["step_med"][0], ms))
    print("\nyaw range seen (deg):", {k: [round(x, 1) for x in summary[k]["yaw_range"]] for k in NAMES})
    # agreement with pnp6 on the base frames (slope of yaw)
    y6 = np.array([row["base"]["pnp6"][0] for row in rows])
    for k in NAMES[1:]:
        yk = np.array([row["base"][k][0] if row["base"][k] else np.nan for row in rows])
        m = ~np.isnan(yk)
        if m.sum() > 3:
            slope = np.polyfit(y6[m], yk[m], 1)[0]
            print("yaw slope %s vs pnp6: %.2f  (corr %.3f)" % (k, slope, np.corrcoef(y6[m], yk[m])[0, 1]))
    with open(os.path.join(outdir, "summary.jsonl"), "a") as f:
        f.write(json.dumps({"label": a.label, "frames": len(rows), "reps": a.reps, "noise": a.noise,
                            "shift": a.shift, "summary": summary}) + "\n")
    print("wrote", outp)


if __name__ == "__main__":
    main()
