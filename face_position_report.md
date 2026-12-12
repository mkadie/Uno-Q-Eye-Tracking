# How much would a better face position estimate help? A review of everything measured

*2026-12-12. Written from the recorded data only; nothing new was run on the board.
Companion to RESULTS.md §7–§11 and the faire study. Replay script:
`tools/pose_impact.py` (reads `board_artifacts/headpose_ab/*.jsonl`,
`board_artifacts/headsteady/head2_frames.jsonl`, `config.toml`).*

## The one-paragraph answer

Head position is the single largest **recoverable** error in this tracker, and
it enters through three doors of very different size. **Jitter** in the pose
estimate (0.7–0.8° per frame with the old 6-point fit) put ~70 px rms into
the compensated cursor; the 33-point basis measured on 2026-12-12 cuts the
cursor-side noise by a third to a half. **Systematic pose error** (the old fit
read yaw ~2× too large and distance is uncertain by ~17%) made the geometric
compensation apply corrections that disagree with the corrected pose by
~100 px typically and by 700–2000 px in a 20° turn; this is why `--headcomp`
fixed the tail but never the median. **Lost tracking** past ~20° of
*measured* turn (probably ~10° of real turn, see §1.3) is not a pose-estimate
problem at all: it is one eye leaving the image, and no face-position estimate
recovers it. The ceiling is known: the faire visitor whose head was held still
scored 2.11° against a 5.78° median and a 3.27° lab best. A webcam plus a good
monocular pose can plausibly close half of that gap; the second camera's
contribution is **absolute distance and a person-measured face**, not lower
jitter, and it is worth having for exactly the errors the webcam path cannot
calibrate away.

## 0. What the data says the error is made of

| evidence | number | source |
|---|---|---|
| faire, 111 visitors, session median error | p50 **5.78°**, 36% ≤ 5°, 10% got nothing | RESULTS "Per visitor" |
| lab best, Gate 1c bare-faced, 25 points | **3.27°** mean / 5.56° p95 | RESULTS 2026-09-21 |
| faire visitor with head held by a companion | **2.11°** median, scatter 12 px | RESULTS "steadiest visitor" |
| error is bias, not jitter | scatter / error **0.22** | faire study |
| moved from the calibration distance | 5.30° → **8.93°** | faire study |
| measured turn > 20° | valid rate **71% → 5%** | faire study |
| gaze talker on the NoIR camera, head still | p50 **312 px** (6.2°) off cell centre | RESULTS §7 |
| same, head moving on cue, no compensation | p50 347 / p95 1104 / worst 1771 px | RESULTS §8 |
| same, geometric head compensation (old pose) | p50 308 / **p95 790 / worst 967** px, 37 → 62 selections | RESULTS §8 |
| pose jitter with the head still, old fit, live | yaw sd **0.79°**, frame-to-frame 0.70°; 1° = **67 px** at 680 mm | §9, replay |
| pose jitter, 33-point basis, simulated input | yaw **0.21 / 0.17°** (was 0.51 / 0.40), p90 0.44 (was 1.37) | RESULTS §11 |

Read together: the median error is a slowly drifting bias that calibration
sets and head movement perturbs; the tail is the head; the total failures are
the head turned far enough to hide an eye. The sensor is not the limit — the
same camera, model and fit gave 2.11° to a person who did not move.

## 1. Webcam (one camera, face mesh pose: the C920 path and today's single CSI camera)

### 1.1 What "face position" does inside this pipeline

Two consumers, with different sensitivities:

- **`LinearMapper`** takes yaw and pitch as two of its six features. A
  *constant* pose bias and a *constant* scale error are absorbed by the fit
  (that is why the 2× yaw never showed in the regression), so for this
  consumer only pose **noise** matters, and it is weighted by whatever
  coefficient the fit chose. The 2026-10-04 finding "do not put head pose
  back into the regression" stands: it cannot extrapolate past the calibrated
  posture.
- **`HeadCompensator`** treats the pose as physical truth: it rotates a gaze
  ray by the measured head rotation and moves its origin to the measured eye
  centre. Here scale and bias matter in full: at 680 mm, **1° of yaw error is
  67 px** on this screen, and 1 mm of eye-centre error is 5.7 px.

### 1.2 Jitter: what the 33-point basis buys, replayed on the recorded sittings

The compensator was re-run on every recorded frame of sittings A and B with a
fixed eye-in-head direction (one that hits screen centre at the still
reference pose), once with the old pose (pnp6 / hand model) and once with the
new one (pnp33 / canonical), six noisy re-runs of each frame.

| sitting | pose | correction jitter per frame, px (6 reps) med / p90 | still-phase correction med / max px |
|---|---|---|---|
| A (no comp., head moving on cue) | old pnp6 | **43 / 96** | 83 / 386 |
| A | new pnp33 | **28 / 56** | 61 / 141 |
| B (compensated, head moving on cue) | old pnp6 | **32 / 53** | 148 / 253 |
| B | new pnp33 | **23 / 44** | 126 / 268 |

So the noise the compensator injects into the cursor drops **30–40%** at the
median and **40%** at the p90 (the yaw-only figure in §11 is ~50%, pitch
gains less). Against the live head-pointer sitting (§9: 84 px raw / 66 px
smoothed pointer scatter with the head still, of which ~70 px was estimator
jitter), the expectation for the pending re-measurement is **~35–45 px** of
estimator-driven scatter. That is a real but second-order gain on a cursor
whose median error is ~300 px: the median will not move for this reason.

### 1.3 Systematic error: the compensation that was applied was partly wrong

Same replay, now comparing *where* the two poses send the ray, frame by frame:

| sitting | correction applied, old pnp6 med / p95 / max px | new pnp33 med / p95 / max | **disagreement** med / p95 / max |
|---|---|---|---|
| A | 419 / **3387** / 3959 | 396 / 1465 / 1849 | **122 / 2042 / 2145** |
| B | 339 / **1455** / 3626 | 279 / 856 / 1557 | **95 / 683 / 2996** |

The old pose read up to 33–36° of yaw where the new one read 14–20° on the
same frames (the subject was asked for ~20°). Fed to the compensator, that
sends the ray **off the screen** in a turn: corrections of 1500–3400 px where
the geometrically plausible figure is 850–1500. Sitting B *was* compensated
with the old pose live, and still improved the tail (1104 → 790 px p95),
which says the compensator helped despite being roughly 2× over-corrected in
yaw: the over-correction and the under-rotated gaze estimate partly cancel.
**The prediction for sitting B with the corrected pose is a smaller, truer
correction and a lower p95; the median again should not move, because the
disagreement at the median (95–122 px) is of the order of the jitter and
below the 300 px bias.**

Two more systematic terms the webcam path cannot measure on its own:

- **Distance scale.** The hand model put the resting eye at **740 mm** in A,
  the canonical model at **806 mm**; the stereo disparity recorded on
  2026-11-26 (335 px, 196 mm tape baseline) implies **796 mm** for that
  sitting, and the subject's own estimate was "~60 cm". Three monocular
  answers spread 17%; only one is right. For the compensator, distance scales
  the rotation term: at a 20° turn that term is ~1300 px, so **17% of it is
  ~220 px** of systematic error. For the faire mapping, distance mismatch is
  the measured 5.30° → 8.93°.
- **The eye centre in the head.** `[0, 26.2, 22.7]` mm in the canonical frame
  is a population guess; a 10 mm per-person error is 57 px of parallax offset
  that moves with every lean. No per-person fit exists yet.

### 1.4 Re-reading the faire's head-turn cliff

`head_turn_deg` at the faire came from the old 6-point fit on the C920. §11
measured that fit at a yaw gain of ~2 against every canonical estimate, with a
+8–10° offset at rest for one subject. The gain is a property of the model's
depth (eye corners 26 mm behind the nose tip against 43 in the canonical
face) and so transfers to any camera; the offset may be subject-specific. The
"20° cliff" is therefore most likely **~10° of true head turn**, and the
"green zone ±15°" is **~±7°**. That is tighter than anybody assumed, and it
is consistent with the booth observation that the camera "could only see one
eye": at a true 10° the far eye's landmarks are already poor at 8–13 px of
iris. **A better pose estimate does not widen this zone; it only lets the
software know, truthfully, when the person has left it.** The 15° cue
("turn to face me") proposed in the study should be set at ~7–8° true, i.e.
read from the canonical pose, not the old one.

### 1.5 What a better monocular face position would and would not do, in order

| lever | status | expected effect on the webcam path |
|---|---|---|
| 33-point basis pose (`canonical33`) | shipped 2026-12-12, live re-test pending | cursor noise from pose −30–50%; headcomp p95 down; median unchanged |
| smooth the pose before the compensator (not the cursor after) | not done | removes most of the remaining ~35 px of pose-driven scatter at 25 fps |
| absolute distance from the glasses rims (3.7 mm IQR at 550 mm, measured) or a caliper | rims measured; not wired to the compensator | kills the 17% scale ambiguity (~220 px at a 20° turn); fixes `t_z` for the mapper |
| per-person eye-centre fit (two calibration postures) | not done | removes a ~50 px/10 mm parallax bias per person |
| a truthful "face me" cue at ~8° true turn | not done | recovers most of the 10% of visitors who got nothing; costs nothing |
| ArUco tag on the glasses as the pose source | measured 2026-09-30: affine 0.036–0.079 of screen, 0 losses in 359 frames | ~2× steadier than the face mesh for pointing; needs the glasses |
| putting pose back into the regression | rejected twice | no |

What none of these fix on one camera: the **~300 px median bias**, which is
calibration quality and drift (fixation scatter is 12–24 px, so iris
resolution is not it either); the **one-eye cliff**; and **light** (the lamp
made fixations 3.2× steadier; the 850 nm LED is invisible to the C920).

## 2. Dual IR cameras (two IMX219 NoIR on the carrier, 196 mm apart, 850 nm lamp)

### 2.1 What the second camera actually adds

The common expectation is "stereo gives a steadier pose". The data says the
monocular 33-point pose is already at 0.2° of jitter, and triangulation does
not beat that: with f = 1361 px and b = 196 mm, one pixel of disparity error
is 1–2.4 mm of depth across the seating band, which over a 150 mm face is
~0.4–0.9° of orientation noise per pixel of landmark disagreement between the
views. **Stereo's gain is in the systematic terms**, exactly the ones §1.3
says the webcam cannot calibrate away:

| quantity | monocular face mesh today | stereo, same landmarks |
|---|---|---|
| absolute distance | model-dependent, **three answers 17% apart** (740 / 796 / 806 mm) | **z = f·b/d**, no face model: ±1.4 mm per px of disparity at 600 mm, once the baseline is calipered |
| head orientation | solvePnP against an **average** face; bias from the person's own shape (the 8–10° rest offset is partly this) | 3D–3D fit on the **person's triangulated points**; no shape prior, so no shape bias |
| eye centre in the head | population guess `[0, 26.2, 22.7]` | eye corners triangulated per person; eyeball centre 12 mm behind, measured not assumed |
| yaw range before one eye is lost | ~±10° true (§1.4) | the cameras are **18.5° apart** as seen from 600 mm, so the camera on the side the head turns toward sees the face ~9° more frontally: **~±19° if the eye pipeline can switch cameras** |
| what the lamp does | 625 nm red only; the 850 nm LED is filtered out | both wavelengths visible; **glints** become possible, and a pupil–glint vector is first-order immune to head translation |

Disparity precision for the record (closed form, f 1361 px, b 196 mm):

| distance | disparity | depth per px of disparity error | monocular 17% ambiguity |
|---|---|---|---|
| 500 mm | 534 px | 0.9 mm | 85 mm |
| 600 mm | 445 px | 1.4 mm | 102 mm |
| 700 mm | 381 px | 1.8 mm | 119 mm |
| 800 mm | 333 px | 2.4 mm | 136 mm |

Even a 5 px disparity error (bad landmark correspondence) is 7–12 mm of
depth, ten times better than what the face model gives today.

### 2.2 Expected effect on the results

- **Compensator systematic error**: the 17% distance term (~220 px at a 20°
  turn) goes to ~5 px; the per-person eye-centre term (~50 px per 10 mm)
  becomes measurable. These are the terms behind "the median does not move":
  fixing them is the first thing in this review with a credible claim on the
  **median**, though only the part of the median that comes from posture
  change after calibration, not from calibration drift itself.
- **Jitter**: no gain over the 33-point monocular pose; do not buy stereo for
  this.
- **Range**: ~9° more head turn each way, *if* the eye landmark model can be
  pointed at whichever camera sees the face more frontally. That is the only
  lever in this report that touches the one-eye cliff.
- **Light**: NoIR + 850 nm is the path to glints and to the lamp working at
  all on these sensors (RESULTS §6: pinned at maximum gain, light not sensor
  is the limit).

### 2.3 Compute: how to get a second view without a second landmark model

Measured budget: two sensors at 30 fps + one landmark model + front-end =
84% CPU; a second landmark model does not fit. Three ways to a second view
that do fit, cheapest first, none measured:

1. **Face detector only on camera 2** (14 ms, already runs every 3rd frame
   in `bin/csiface`). It returns 6 keypoints: both eyes, nose, mouth, **both
   ears**. Triangulating those six against the matching mesh landmarks on
   camera 1 gives absolute distance and a coarse 3D head every third frame,
   enough to pin the scale and the eye centre. Correspondence quality is the
   risk (detector keypoints are not the mesh's points).
2. **Alternate the landmark model between cameras** at half rate for the
   head term, full rate for the eyes on camera 1. 2× latency on the pose,
   which is smoothed anyway.
3. **ArUco tag on camera 2** at zero inference: measured 0.036 of screen,
   100% detection, 18 fps. Gives the head without the face, but only to
   people wearing the glasses.

### 2.4 Owed before any of §2 can be measured

- **Baseline by caliper.** The 196 mm is tape ±10 mm, i.e. ±5% of every
  stereo distance. The carrier mounts inverted; the geometry must know.
- **Camera 2 intrinsics** (`camera_intrinsics_csi1.json` exists; there is no
  csi2 file) and a **stereo calibration** (relative pose, rectification).
- **Synchronisation.** The two camss paths are not hardware-synced. At 30 fps
  a half-frame skew is 16 ms; a head turning at 20°/s moves 0.3° in that
  time and 3 mm at 600 mm. Measure the skew (one LED flash in both views).
- **Exposure under the 850 nm lamp** on a NoIR sensor, and whether the face
  detector still finds a monochrome IR face (set `detect_input="gray"`).

## 3. Priorities, by expected pixels per hour of work

1. **Measure what is already shipped**: head-pointer sitting and sitting B
   with `canonical33` (the pending bench run). Confirms §1.2 and §1.3 live.
2. **Caliper the baseline and the seating distance**, one evening. It
   settles the 740 / 796 / 806 mm question for the compensator, and it is a
   prerequisite for all of §2.
3. **Smooth the pose before the compensator** and **move the "face me" cue to
   ~8° of canonical yaw**. Both are code only.
4. **Detector-only stereo on camera 2** for absolute distance and the eye
   centre (§2.3 item 1), then re-run sitting B. This is the first experiment
   with a claim on the median.
5. Glints under 850 nm are a separate project; nothing here depends on them.
