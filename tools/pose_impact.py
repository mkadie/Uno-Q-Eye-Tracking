"""How much of the gaze cursor's error was head-pose error? Re-plays the
recorded sittings through the compensator geometry with the old (pnp6/hand6)
and new (pnp33/canonical) poses and reports the difference on screen."""
import json, math, sys, tomllib
import numpy as np
ROOT = __import__("os").path.join(__import__("os").path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
from spike import headcomp as hc, features as F

cfg = tomllib.load(open(f'{ROOT}/config.toml', 'rb'))
geo = hc.ScreenGeometry.from_config(cfg)
PXMM = cfg['screen']['width_px'] / cfg['screen']['width_mm']
print(f"px/mm {PXMM:.2f}")

EYE = {'pnp6': np.array(F.EYE_MODEL_MM['hand6']),
       'pnp33': np.array(F.EYE_MODEL_MM['canonical33']),
       'ears_nose': np.array(F.EYE_MODEL_MM['canonical33'])}

def pose(v):
    yaw, pitch, roll, tx, ty, tz = v
    R = hc.N @ hc.R_from_euler(math.radians(yaw), math.radians(pitch), math.radians(roll))
    return R, np.array([tx, ty, tz])

def eye(est, v):
    R, t = pose(v)
    return R, R @ EYE[est] + t

def compensated(est, v, R0, E0, target_px):
    """Where the compensator would put a gaze ray that hit target_px at the
    reference pose, given the current pose v."""
    P0 = geo.px_to_cam(*target_px)
    d_model = R0.T @ ((P0 - E0) / np.linalg.norm(P0 - E0))
    R, E = eye(est, v)
    hit = geo.intersect(E, R @ d_model)
    return None if hit is None else np.array(hit)

for label in ('A_still_v2', 'B_headcomp_v2'):
    rows = [json.loads(l) for l in open(f'{ROOT}/board_artifacts/headpose_ab/{label}.jsonl')]
    n = len(rows)
    ref_idx = range(0, 8)   # the first 8 frames (~16 s) are the still phase
    out = {}
    for est in ('pnp6', 'pnp33'):
        # reference pose = mean of still frames
        R0s, E0s = zip(*[eye(est, rows[i]['base'][est]) for i in ref_idx])
        R0 = sum(R0s) / len(R0s)   # angles are small; fine
        u, _, vt = np.linalg.svd(R0); R0 = u @ vt
        E0 = sum(E0s) / len(E0s)
        corr = []; jit = []; yaw = []; z = []
        for r in rows:
            c = compensated(est, r['base'][est], R0, E0, (960.0, 540.0))
            if c is None: continue
            corr.append(c - np.array([960.0, 540.0]))
            reps = [compensated(est, rp[est], R0, E0, (960.0, 540.0)) for rp in r['reps']]
            reps = np.array([x for x in reps if x is not None])
            if len(reps) >= 2: jit.append(reps.std(0))
            yaw.append(r['base'][est][0]); z.append(r['base'][est][5])
        out[est] = dict(corr=np.array(corr), jit=np.array(jit), yaw=np.array(yaw), z=np.array(z), E0=E0)
    a, b = out['pnp6'], out['pnp33']
    m = min(len(a['corr']), len(b['corr']))
    diff = np.linalg.norm(a['corr'][:m] - b['corr'][:m], axis=1)
    print(f"\n== {label}: {n} frames; still-reference eye centre pnp6 {a['E0'].round(0)}  pnp33 {b['E0'].round(0)} (cam mm)")
    for est, o in out.items():
        mag = np.linalg.norm(o['corr'], axis=1)
        j = np.linalg.norm(o['jit'], axis=1)
        print(f"  {est:6s} correction applied |px| med {np.median(mag):5.0f} p95 {np.percentile(mag,95):5.0f} max {mag.max():5.0f}"
              f" | per-frame jitter of the correction (px, 6 reps) med {np.median(j):4.1f} p90 {np.percentile(j,90):4.1f}"
              f" | yaw range {o['yaw'].min():5.1f}..{o['yaw'].max():5.1f} | z med {np.median(o['z']):4.0f}")
    print(f"  pnp6 vs pnp33 correction disagreement |px|: med {np.median(diff):.0f}  p95 {np.percentile(diff,95):.0f}  max {diff.max():.0f}")
    # still frames only: how much did the correction wander with the head 'still'
    for est, o in out.items():
        s = np.linalg.norm(o['corr'][list(ref_idx)], axis=1)
        print(f"  {est:6s} still-phase correction |px| med {np.median(s):.0f} max {s.max():.0f}")

# head2 (headsteady) still phase: pose jitter measured live with pnp6
rows = [json.loads(l) for l in open(f'{ROOT}/board_artifacts/headsteady/head2_frames.jsonl')]
P = np.array([r['pose'] for r in rows if r['phase'] == 'noise' and r['pose']])
hp = np.diff(P, axis=0) / math.sqrt(2)
print(f"\n== head2 still phase, {len(P)} frames (pnp6 live): sd yaw {P[:,0].std():.2f} pitch {P[:,1].std():.2f} roll {P[:,2].std():.2f} z {P[:,3].std():.1f} mm;"
      f" frame-to-frame yaw {hp[:,0].std():.2f} pitch {hp[:,1].std():.2f}")
D = np.median(P[:, 3])
print(f"   at z {D:.0f} mm, 1 deg of yaw = {D*math.tan(math.radians(1))*PXMM:.0f} px on screen")

# stereo depth precision, closed form
f = 1361.0; b = 196.0
for z in (500, 600, 700, 800):
    print(f"stereo z={z}: disparity {f*b/z:5.0f} px; dz per px of disparity error {z*z/(f*b):.2f} mm; mono scale ambiguity 17% = {0.17*z:.0f} mm")
