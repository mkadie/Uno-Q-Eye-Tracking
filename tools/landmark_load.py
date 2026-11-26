#!/usr/bin/env python3
"""Run the face-landmark model in a loop on a fixed input and report ms per
inference. A synthetic CPU load with the SAME cost profile as the real
pipeline's expensive stage (46.6 ms measured 2026-10-03), so the cost of
streaming cameras alongside it can be measured instead of guessed.

    tools/landmark_load.py [--seconds 20] [--threads 3] [--label X]

Appends one JSON line to board_artifacts/landmark_load.jsonl. No camera."""
import argparse, json, os, sys, time, statistics as st, datetime
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ap = argparse.ArgumentParser(); ap.add_argument("--seconds", type=float, default=20)
ap.add_argument("--threads", type=int, default=3); ap.add_argument("--label", default="")
ap.add_argument("--model", default=os.path.join(ROOT, "models/bundle/face_landmarks_detector.tflite"))
a = ap.parse_args()
try:
    from ai_edge_litert.interpreter import Interpreter
except ImportError:
    from tflite_runtime.interpreter import Interpreter
it = Interpreter(model_path=a.model, num_threads=a.threads); it.allocate_tensors()
inp = it.get_input_details()[0]
x = np.random.default_rng(0).random(inp["shape"], dtype=np.float32).astype(inp["dtype"])
it.set_tensor(inp["index"], x); it.invoke()            # warm-up
ms = []; t_end = time.monotonic() + a.seconds
while time.monotonic() < t_end:
    t = time.perf_counter(); it.set_tensor(inp["index"], x); it.invoke(); ms.append((time.perf_counter() - t) * 1e3)
q = st.quantiles(ms, n=20)
gov = open("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor").read().strip()
out = {"when": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "label": a.label,
       "threads": a.threads, "n": len(ms), "ms_p50": round(st.median(ms), 1), "ms_p5": round(q[0], 1),
       "ms_p95": round(q[-1], 1), "governor": gov, "input_shape": [int(v) for v in inp["shape"]]}
print(json.dumps(out)); open(os.path.join(ROOT, "board_artifacts/landmark_load.jsonl"), "a").write(json.dumps(out) + "\n")
