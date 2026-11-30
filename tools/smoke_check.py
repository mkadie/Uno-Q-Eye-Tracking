#!/usr/bin/env python3
"""Board smoke check used around system upgrades (2026-11-30).

Streams each CSI camera for a few seconds, loads the face-landmark model and
runs it on a frame, and appends one JSON line to board_artifacts/smoke.jsonl:

    tools/smoke_check.py --label before_upgrade [--seconds 4]

No face is required: the point is that both camera chains deliver frames at
the expected rate and size and that the model loads and runs. Compare the
line for a label against the previous one.
"""
import argparse, json, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import numpy as np

from spike.csi_camera import CsiCamera


def stream(cam, seconds):
    c = CsiCamera(cam=cam, ae=False)
    out = {"cam": cam}
    t0 = time.monotonic()
    try:
        c.open()
        n, means, first = 0, [], None
        while time.monotonic() - t0 < seconds:
            f = c.read(timeout=2.0)
            if f is None:
                continue
            if first is None:
                first = time.monotonic()
                out["shape"] = list(f.shape)
            n += 1
            means.append(float(f.mean()))
        dt = time.monotonic() - first if first else 0
        out.update(frames=n, fps=round(n / dt, 1) if dt else 0.0,
                   mean=round(float(np.mean(means)), 1) if means else None,
                   verified=bool(c.all_verified()))
    except Exception as e:  # noqa: BLE001 - report, never crash the check
        out["error"] = repr(e)
    finally:
        try:
            c.close()
        except Exception:
            pass
    return out


def landmark(frame):
    """Load the face-mesh backend exactly as bin/csiface does and run one detect."""
    import cv2
    out = {}
    t0 = time.monotonic()
    try:
        from spike.backends.litert_backend import LiteRTBackend
        models = os.path.join(ROOT, "models/bundle")
        be = LiteRTBackend(os.path.join(models, "face_detector.tflite"),
                           os.path.join(models, "face_landmarks_detector.tflite"),
                           num_threads=3, detect_input="both")
        out["load_s"] = round(time.monotonic() - t0, 2)
        if frame is None:
            frame = np.zeros((480, 640, 3), np.uint8)
            out["frame"] = "synthetic"
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        t1 = time.monotonic()
        r = be.detect(rgb)
        out["detect_ms"] = round((time.monotonic() - t1) * 1000, 1)
        out["face"] = bool(r)
    except Exception as e:  # noqa: BLE001
        out["error"] = repr(e)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--seconds", type=float, default=4.0)
    a = ap.parse_args()
    rec = {"t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "label": a.label,
           "uname": os.uname().release}
    frame = None
    rec["cams"] = []
    for cam in (1, 2):
        r = stream(cam, a.seconds)
        rec["cams"].append(r)
    # one more short grab from cam 1 for the landmark pass
    c = CsiCamera(cam=1, ae=False)
    try:
        c.open(); frame = c.read(timeout=3.0)
    except Exception as e:  # noqa: BLE001
        rec["grab_error"] = repr(e)
    finally:
        c.close()
    rec["landmark"] = landmark(frame)
    os.makedirs(os.path.join(ROOT, "board_artifacts"), exist_ok=True)
    with open(os.path.join(ROOT, "board_artifacts", "smoke.jsonl"), "a") as f:
        f.write(json.dumps(rec) + "\n")
    print(json.dumps(rec, indent=1))
    bad = [c for c in rec["cams"] if c.get("frames", 0) < 10 or c.get("error")]
    return 1 if bad or rec["landmark"].get("error") else 0


if __name__ == "__main__":
    sys.exit(main())
