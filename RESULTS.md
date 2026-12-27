# 2026-12-26 — Compared with Tobii 5 and Eyeware Beam; glint tracking SIMULATED, not measured

Full write-up and the emitter-bar proposal: [`IR_BAR.md`](IR_BAR.md). Code:
`sim/glint/`.

- **Today this trails both products.** Faire median 5.73 deg (123 visitors with
  a valid throw, recomputed from raw throws), best visitor 1.94, against
  0.65-0.74 published for Tobii 5 and 1.5 ideal claimed for Beam.
- **Simulated** pupil + glint on this rig, 2 cameras and 3 LEDs: 0.75 deg median,
  0.42 optimistic to 1.94 pessimistic. One camera: 0.86.
- **LED placement is a small effect** (0.81 to 0.97 deg over 15 layouts). Steady
  room light and pupil sharpness are larger.
- **The talker's "p50 ~300 px" (sections 7 and 8) is mostly the metric.** It is
  the distance from the cell centre. Someone looking at random points in a
  640 x 540 cell scores 235 px p50 / 356 p95 with a PERFECT tracker. The A/B
  comparisons still stand, and so does the 790 px tail. Log distance to a shown
  target to measure accuracy.

---

# 2026-11-26 — BOTH CSI CAMERAS STREAM AT ONCE, and the budget fits — but not through libcamera

Measured on the gaze board (`uno-q`, UNO Q 4 GB, Debian 13, kernel 6.16.7,
libcamera 0.4.0), governor `performance`, kiosk stopped, temps 48–57 °C.
Tools: `bin/csibench` (libcamera path), `bin/csiraw` (V4L2 path),
`tools/landmark_load.py` (the landmark model in a loop as a synthetic load).
Raw logs: `board_artifacts/csibench.jsonl`, `csiraw.jsonl`, `landmark_load.jsonl`.

**The question from 2026-10-04 was "can both CSI ports stream at once, and
does the compute budget survive it."** Answers: **yes, and yes** — with two
conditions that would each have cost a day to find later.

## 1. libcamera cannot open the second camera. At all.

Both IMX219s enumerate (`cam -l`: index 1 = `i2c-bus@1` = `imx219 1-0010`
on `csiphy0`; index 2 = `i2c-bus@0` = `imx219 3-0010` on `csiphy1`). One at a
time each works. Two together fail **both ways**:

| attempt | result |
|---|---|
| two `cam` processes | `Pipeline handler in use by another process` |
| one `cam` process, two `-c` blocks | `Failed to setup link 'msm_csiphy1'[1] -> 'msm_csid0'[0]: Device or resource busy` |

The "simple" pipeline handler routes **every** sensor through
`csid0 -> vfe0_rdi0`. The SoC has `csid1` and `vfe1` sitting idle. This is a
software routing choice, not hardware, and the fix is to not use libcamera for
capture (section 3). `FrameDurationLimits` is also unsupported by this
pipeline (`cam --script` rejects it), so the frame rate cannot be capped
through libcamera either.

## 2. libcamera's output costs ~1.2 cores, because the ISP is software

`cam` single camera, 300 frames, output negotiated to RGB888 whatever was
asked (YUV420 and NV12 were both "adjusted"):

| mode | fps p50 / p5 | CPU, whole board (4 cores) |
|---|---|---|
| 1280x720 | 59.9 / 30.0 | **30.8%** |
| 1912x1080 | 29.1 / 14.5 | 29.2% |
| 632x480 | 59.9 / 59.5 | 15.6% |

Add the landmark model (3 threads) to one 720p stream: **CPU 96%**, landmark
29.6 -> 32.9 ms p50 (p95 48.4), camera 56 -> 49.7 fps. One libcamera stream
plus inference already saturates the board; two would not fit. **The "CSI is
not USB, so capture is free" expectation from 2026-10-04 is wrong for the
libcamera path**: the debayer runs on the A53s.

## 3. Raw V4L2 through two separate camss paths: both at 60 fps for 6% CPU

`bin/csiraw` resets the media graph and builds two chains by hand:

    imx219 1-0010 -> csiphy0 -> csid0 -> vfe0_rdi0 -> /dev/video0
    imx219 3-0010 -> csiphy1 -> csid1 -> vfe1_rdi0 -> /dev/video4

Sensor mode 1640x1232 (2x2 binned, full FOV), `SRGGB10_1X10`, capture
pixelformat `pRAA` (10-bit packed), `v4l2-ctl --stream-mmap`:

| streams | fps each | CPU, whole board |
|---|---|---|
| cam1 alone | 59.9 | 4.8% |
| **both** | **59.9 / 59.9** | **6.0%** |
| both, `vertical_blanking=2182` | **30.02 / 30.02** | 4.1% |

The 60 fps is real, not a counter artefact: `pixel_rate` 364.8 MHz,
`hblank` 1920, `vblank` 475 -> 364.8e6 / ((1640+1920)·(1232+475)) = 60.0.
Frames are real and distinct (two views of the room, the usual stereo
shift; gray mean 31 at the default exposure 1703 / gain 232).

**Dead ends, measured:** 8-bit Bayer (`SRGGB8_1X8` / `BA81`) sets up but
`VIDIOC_STREAMON` returns `Broken pipe` and leaves a `vb2_buffer_done`
WARN in dmesg; unpacked 10-bit (`BG10`) returns zero frames; `RG10` is not
offered. **Only packed 10-bit works.** Setting the sensor `vertical_blanking`
BEFORE the pad formats is silently undone (the format set resets it to
475): set it after, which `csiraw -v` does.

## 4. Unpacking 10-bit on an A53 is the hidden cost — and there is a 3.5 ms trick

Rows are **2056 bytes** (2050 of data + 6 pad). Reshape by 2050 and the
image shears; the first two sample frames looked like diagonal streaks for
exactly that reason.

| consumer step, 1640x1232, one core | ms / frame |
|---|---|
| numpy bit-unpack to 10-bit | 49.0 — unusable |
| strided slice of the 4 high bytes per 5-byte group | 18.3 |
| **`cv2.resize(row_bytes[:, :2050], (1640,1232), INTER_NEAREST)`** | **3.47** — bit-identical to the top 8 bits |
| + `COLOR_BayerRG2GRAY` | 4.70 |
| + `COLOR_BayerRG2BGR` | 7.54 |

Nearest-neighbour from 2050 columns to 1640 samples byte floor(x·1.25),
which skips every 5th byte — the packed LSB byte — exactly. Verified equal
to the arithmetic unpack on every pixel. For a NoIR/IR feed the detector
wants gray anyway (`detect_input="gray"`, 2026-10-04), so the whole
front-end is ~5 ms.

## 5. The budget, measured together

`tools/landmark_load.py`: `face_landmarks_detector.tflite`, XNNPACK, 3
threads, 256x256, **29.6 ms p50 alone** (29.9 at the end of the session, so
no thermal drift). This is the model only; the 46.6 ms of 2026-10-03 was the
landmark stage inside the pipeline, so the two are not the same number.

| load | CPU all | landmark p50 / p95 ms | notes |
|---|---|---|---|
| landmark alone | — | 29.6 / 33.1 | |
| + both raw @ 60 fps | 76% | 38.5 / 43.8 | 300 MB/s of DMA; memory/IRQ contention, not CPU |
| + both raw @ 30 fps + 30 fps consumer, slow 18 ms unpack | 95% | 34.2 / 52.8 | consumer fell behind (432 late) |
| **+ both raw @ 30 fps + 30 fps consumer, 3.5 ms unpack** (cam1 unpack+gray, cam2 unpack) | **84%** | **38.9 / 53.6** | consumer held 30.0 fps, 15 ms p50 under contention |

**Conclusion: two cameras at 30 fps, one landmark model and the front-end
for both fit on the board with ~15% headroom**, which is the one-camera-for-
eyes / one-camera-for-head-pose design of 2026-10-04. Run the sensors at
30 fps, not 60: the extra DMA alone costs the landmark model 9 ms. Two
landmark runs would not fit; that conclusion stands.

## 6. First sitting on the NoIR sensors — the face mesh LOCKS, 100% for two minutes

`bin/csiface` (new): raw capture from both sensors via `bin/csisetup`, the
project's own LiteRT detector + landmark model on camera 1 in colour every
frame, the detector on camera 2 (gray) every 3rd frame, live view on the
board's monitor, canvas recorded every 2 s (`captures/`, gitignored — faces).
Subject held the carrier board by hand, ~50–65 cm, room lit by monitors only.

| run | what | cam1 lock | cam2 lock | iris px p50 (p5) | yaw p5–p95 | pitch p5–p95 | face mean |
|---|---|---|---|---|---|---|---|
| sitting1, 180 s | finding the camera; sensor-only exposure | 18% | 0% | 12.7 (6.1) | −36…+43 | −33…+53 | **28** |
| sitting2, 300 s | moving around, + software gain | 45% | 51% | 13.0 (4.7) | −57…+37 | −43…+60 | 110 |
| **sitting3, 120 s** | **seated, mostly still** | **100%** | **100%** | **9.1 (8.6)** | **−6…+9** | **−9…0** | 110 |
| **sitting4, 120 s** | **seated, FILL LIGHTS on** | **100%** | **100%** | **9.0 (8.5)** | **−8…+4** | **−11…+2** | 134 (×2.0 sw) |

Sitting 3 is the number: **797 frames, not one lost on either camera**,
tracking carried 770 of them (27 detector runs, all colour hits, the gray
retry never fired). Nose disparity between the cameras 335 px median at
that distance (443 px when closer in sitting 2) — the baseline is still not
calipered, so that is a disparity, not a distance.

**Iris radius 9 px at ~60 cm on the 1640x1232 binned mode**, between the
C920's 8.3 px (720p) and 13.2 px (1080p). The full 3280x2464 mode would
double it at the cost of 4x the pixels to unpack; the half-res crop-from-
full idea of 2026-08-16 applies here unchanged.

**Sitting 4 repeated sitting 3 with white fill lights on the face** (same
tool, AE fixed to move one control per step): identical lock, identical iris
(9.0 px p50, 8.5 p5), head still within ±8°, nose disparity 310 px. The
sensor-delivered face brightness roughly **doubled (28 → ~67)** and the
software brightening needed fell from ×3.5 to **×2.0** — but exposure and
gain were still pinned at 3300 / 232 for the whole run. Ordinary room fill
is not enough to bring an IMX219 at 30 fps off its ceiling at 60 cm; the
850 nm lamp (or a lot more visible light) still has to be measured.
Detector: 27 runs, 27 colour hits, gray retry never fired — under white
light the colour path is the right one, as 2026-10-04 predicted.

**Light is the problem, not the sensor.** The IMX219 ran pinned at its
maximum (exposure 3300 lines ≈ 33 ms, analogue gain 232) in every run and
the face still read **28/255**; the detector needed **×3.5–4 software
brightening** (`--digital-gain`) to lock reliably, at which point the picture
is visibly noisy. These are NoIR sensors: the lamp's 850 nm LED, useless on
the C920, is exactly what is missing here. **Measure with the lamp on before
judging iris quality from these frames.**

**The test tool is not the pipeline.** Its loop ran 6.6 fps while locked:
landmark 48 ms p50 under contention with the second detector, the 1920x1080
fullscreen draw (34 ms every 3rd frame) and two `v4l2-ctl` pipes. The budget
in section 5 (84% CPU at 30 fps, measured without display) is the number
for a real build; this tool trades speed for a picture the subject can aim
by.

**Setup facts that cost time:** the detector's `"both"` mode doubles the
cost on every frame while NOTHING is in view (24 → 48 ms) — fine for a
kiosk waiting for a visitor, misleading as a benchmark. `pgrep -f` a
pattern that is in your own ssh command line kills your own session. The
canvas-from-the-render-loop recorder (`--record`) exists because the board
has no screenshot tool, same as `bin/talker --record`.

## 7. The gaze talker runs on the NoIR camera — 60 dwell selections, p50 312 px off centre

`bin/talker --camera csi` (new flag; `spike/csi_camera.py` gives the IMX219
the same `open/read/close` contract as `camera.Camera`, raw V4L2, 30 fps,
software gain with a one-rung-per-step AE). Subject seated ~60 cm, fill
lights on, `--dwell 1.2 --points 9`, `--quiet` (no sound card on the board
today). Canvas + camera frame recorded every 2 s (`captures/talker_run3`,
gitignored: faces).

**Calibration: 9 of 9 points accepted on time, 28–29 of 30 samples each,
`no_face` the scarce reason.** Linear mapper, 6 features. Then the subject
used the board for ~5 minutes:

| | |
|---|---|
| selections by dwell | **60** (Yes 24, No 16, Play 7, Bathroom 6, Please/Thank you 3, Food/Drink 2, Back 2) |
| offset from cell centre | **p50 312 px (6.2°)**, p95 588 px (11.6°), worst 939 px |
| landed in the outer third of the cell | 52 of 60 |
| trail spread, last 90 samples | ~1320 × 680 px throughout |

Degrees use `viewing_distance_mm = 504` from config; today's distance was not
measured, so **believe the pixels**. For scale: a cell is 640 × 540 px and the
margin to its edge is 230 px, so a p50 of 312 px means the median selection
sat outside the inner two-thirds of its cell — it selected the right cell
because the board is 3 × 2, not because the estimate was tight. That is the
same picture the C920 gave (2026-10-04: median trail 1464 × 906 px while
locked, 26% settled frames), now reproduced on a different sensor, a
different lens, a different resolution and a raw-Bayer front-end. **The
noise is in the method, not the camera.**

Two things the run changed in the tool, both worth keeping:

- **A failed calibration point is retried once, then skipped**, and the
  fit needs 7 of 9. Before this, one blink-heavy or face-lost point aborted
  the whole calibration — it did so twice tonight before the subject had
  found the dots.
- **SIGTERM ends a session like `q`**, so a run stopped over ssh prints its
  selection report instead of dying in a traceback.

Operational: `print` to a redirected file is block-buffered, so the log
shows nothing until exit — start the talker with `PYTHONUNBUFFERED=1` when
watching from ssh. The recorder (`--record --record-cam`) is the live view.

## 8. Geometric head compensation: p95 1104 → 790 px, worst 1771 → 967, 37 → 62 selections

2026-11-27, 01:40–02:02. Four sittings of `bin/talker --camera csi`, same
subject, same seat, fill lights, carrier fixed to the monitor, IMX219
intrinsics and `[screen_geometry]` measured (above). Each sitting: 9-point
still calibration, then 4½ minutes on the 3×2 board with the head-movement
protocol SPOKEN from the dev machine (`tools/run_sitting.sh`): still → turn
~20° left → turn right → lean in → lean back → still. The talker logs the
offset of every dwell selection from the centre of the cell it landed in.

| sitting | mapper | selections | p50 | p95 | worst | outer third |
|---|---|---|---|---|---|---|
| A_still | linear, 6 features | 38 | 330 px | 837 px | 950 px | 32/38 |
| B_headcomp | iris-only + compensation, **x mirrored** | 38 | 372 px | 1229 px | 1632 px | 34/38 |
| A_still_v2 | linear, 6 features | 37 | 347 px | 1104 px | 1771 px | 35/37 |
| **B_headcomp_v2** | **iris-only + compensation, fixed** | **62** | **308 px** | **790 px** | **967 px** | 47/62 |

**Read A_still_v2 against B_headcomp_v2 — those two ran under the identical
runner.** (A_still's runner shell was broken by an edit mid-run, so its
cues went silent for 2½ minutes and its still phase ran long, which
flatters its tail.) With the head moving on cue:

- **p95 down 28%** (1104 → 790 px) and **worst down 45%** (1771 → 967).
  The tail is the head; the compensation took most of it out.
- **p50 barely moved** (347 → 308 px). The median was never the head: it is
  the bias/drift the faire measured (scatter/error 0.22), and nothing
  geometric about the head touches it.
- **68% more selections in the same 4½ minutes** (37 → 62). A dwell has to
  survive 1.2 s inside one cell; a cursor that stops swinging with the head
  completes more of them. That is the number a user would feel.
- Compensator fell back to the raw point on **0 of 984 frames** (5 of 989
  in the mirrored run).

**The mirrored run is the control nobody planned.** `x_c = +x_s` instead of
`−x_s` applies the correction with the wrong sign, which should roughly
DOUBLE the head's contribution — and B_headcomp's tail (1229 / 1632) sits
above both uncompensated runs. One sign, 440 px of p95. The synthetic tests
passed either way because they used the same convention on both sides;
`test_handedness_viewer_right_is_camera_left` now pins the physical fact.

**Caveats, in order of how much they could move these numbers:**

1. One subject, one sitting each. The B_headcomp_v2 calibration eye centre
   was at 590 mm; B_headcomp's at 764 mm; distance moved between runs.
2. Head pose is the face mesh's solvePnP, unsmoothed. The compensator
   inherits its jitter; the OneEuro filter downstream is all that stands
   against it. Smoothing the pose (or the second camera) is the next lever.
3. The eye-centre offset in the face model is a guess (−36 mm behind the
   nose tip); the per-person fit does not exist yet.
4. `[screen_geometry]` is good to ~10 mm; pitch assumed 0.
5. Offset-from-cell-centre counts only COMPLETED dwells, so it understates
   how bad the uncompensated runs were: the selections that never completed
   because the cursor swung out of the cell are the missing 25.

**Operational lessons from the night, each paid for:**

- Never edit a shell script while a shell is executing it: bash reads the
  file incrementally and the running instance breaks mid-line.
- The microphone hears the speakers. The runner now counts listener lines
  from after its own prompt — and an out-of-band announcement containing
  "go" or "ready" while a runner is listening WILL start it (02:55 tonight).
  Keep the keyword words out of anything spoken while waiting for one.
- `print` to a redirected log is block-buffered; `PYTHONUNBUFFERED=1`.

## 9. The head channel alone: 0.8° of estimator jitter, ~100 px of pointer scatter, and a poor affine

2026-11-26 18:26–18:32 PST (`bin/headsteady --label head2`, CSI cam 1, fill
lights, subject seated ~680 mm, every stage released by a spoken "go").
Head pose = `features.head_pose()` solvePnP on six face-mesh points with the
IMX219 intrinsics. Per-frame log: `board_artifacts/headsteady/head2_frames.jsonl`.

**Why this was run.** The compensated gaze cursor "jumped more than the head
moved" (B2). The compensator multiplies pose jitter by ~67 px/deg at this
distance, so the pose estimator's own noise, with the head genuinely still,
had to be measured on its own. Two earlier attempts are void: the first ran
with the board's screen locked on the login greeter (22° yaw sd — a person
looking for the dots, plus one solver glitch to tz = 22 mm), the second in
`--fast` mode outran its spoken instructions. Both are in the jsonl files as
`rehearsal*` and should not be read as measurements.

| phase | what the subject did | result |
|---|---|---|
| still, 10 s | held still on the centre dot | **yaw sd 0.80°, pitch sd 0.63°, roll 0.18°, distance sd 2.6 mm**; lag-1 0.28 / 0.56 |
| | frame-to-frame (high-pass) part of that | yaw 0.74°, pitch 0.42° — **the jitter IS the estimator**, slow wander adds little |
| | as a pointer | **84 px sd raw, 66 px smoothed** (67 px/deg) |
| pointing, raw ring, 12 dots | nose on each dot, 2.5 s | scatter **102 px** p50; offset to dot 324 px p50 / 610 p95 |
| pointing, smoothed ring, 12 dots | same | scatter **101 px**; offset **144 px p50 / 408 p95** |
| nose-tip pointer (open loop, both blocks) | landmark 1 image position → affine | scatter 81 / 69 px, offset 605 / 440 px p50 |
| calibration, 5 dots | affine fit RMS | pose angles **0.175** of screen, nose tip **0.112** (ArUco tag, Sept: 0.036–0.079) |

**What it says.**

1. **The solvePnP pose is good to ~0.7° per frame, and that is most of the
   pointer scatter.** 70 px of the 100 px fixation scatter is frame-to-frame
   jitter; the head itself wanders only ~30 px more. So the compensator was
   injecting ~70 px rms of head-pose noise into the gaze cursor — real, and
   about a quarter of the gaze p50, not the whole story. Smoothing in this
   tool changed nothing (101 vs 102 px) because it loops at only ~5 fps with
   `min_cutoff` 0.8; in the talker at 25 fps the same filter has something
   to work with. Smooth the POSE before the compensator, not the cursor after.
2. **A rigid tag still beats the face for head pointing**, 0.04–0.08 against
   0.11–0.18 of screen for the affine, and 70 px (0.036 × 1920) against 100 px
   of scatter. Nothing here says the face mesh can replace the glasses tag
   for a head-pointing talker; it says the face mesh is good enough to
   compensate gaze geometry, where the gain is first-order small.
3. **The nose-tip pointer is steadier but maps worse** (81 px scatter, 605 px
   offset). Nose position in the image mixes rotation with translation —
   lean 20 mm and it moves as much as a 2° turn — which the tag has too, but
   the tag's affine was calibrated on a tag that does not also translate
   with the jaw. Not a replacement for the angles.
4. **Offsets halved between the two pointing blocks** (324 → 144 px p50)
   with no change in scatter. Practice, or a steadier ring to steer by, or
   both; one subject cannot separate them. Either way the head reticle idea
   has its first number: a person pointing with their head lands within
   ~150 px median of a target after two minutes of practice.
5. **The green zone stands at ±15°.** From the faire file (2732 throws):
   valid rate 95% within 5° of max(|yaw|,|pitch|), 87–93% out to 20°, 73% at
   25°, 58% beyond. (This uses a plain "has an error" validity; the stricter
   `valid` flag in RESULTS § "head turn is a cliff" gives 71% → 5%.)

**Tooling that now exists, each lesson paid for tonight:**

- `bin/headsteady`: stages gated on a spoken "go" (file `/tmp/headsteady_go`
  touched by the runner), every instruction shown on screen with a countdown
  and held long enough to be spoken. `tools/run_headsteady.sh` speaks the
  cues through `~/dev/claude/bench-say.sh` and listens through
  `~/dev/claude/bench-listen.py` (vosk, small grammar).
- The microphone hears the speakers, the recogniser finalises an echo 1–3 s
  late, and a fixed grammar turns a spoken "hold" into "wait": the runners
  count listener lines from 4 s after their own prompt, and no announcement
  made while a runner is listening may contain go / ready / stop / wait.
- `light-locker` locked the board's screen during a 16-minute idle and the
  next run drew its dots behind the greeter. `xset s off -dpms` on `:0` for
  the session; `loginctl unlock-session` does not work on this image.

## Not measured here — still open before any stereo code

- Lens FOV, and iris pixel count at 500–650 mm **with the lamp** (section 6
  measured 9 px at ~60 cm with the sensor pinned at maximum gain and ×3.5
  software brightening; that is a floor, not the sensor's answer).
- The baseline, calipered. The carrier is mounted **inverted** (the frame is
  upside down), which the geometry must know.
- Exposure/gain control on the IMX219 (`exposure`, `analogue_gain` V4L2
  controls on the sensor subdev — the "set AFTER streamon" rule was measured
  on the C920 and is not known to transfer).
- ArUco tag detection cost on the second stream; the lamp's 850 nm LED on a
  NoIR sensor; the window/backlit case, which NoIR makes worse.
- `spike/camera.py` assumes one UVC device. A CSI source needs the
  media-ctl setup, the stride-aware unpack, and mmap capture (not
  `v4l2-ctl`) — none of that exists yet.

## Two traps for whoever does this next

1. **`pkill`/`pgrep -f` a pattern that is also in your own ssh command line
   kills your own session.** Lost one connection to it stopping the kiosk;
   use `pgrep -f 'bin/men[u]'`.
2. **libcamera resets the media links on every session; `csiraw` resets
   them on every run (`media-ctl -r`).** Mixing the two in one sitting is
   fine as long as nothing is streaming, and `csibench` still worked after
   `csiraw` — verified.

---

# Both tag experiments failed, and the reason is the calibration protocol

2026-10-04. Three modes, same subject, same board, same 1.2 s dwell.

| | frames | cell locked | trail while locked | whole-screen sweeps | **settled frames** |
|---|---|---|---|---|---|
| **EYE** (face-mesh yaw/pitch) | 838 | **71%** | **1464 x 906 px** | **40%** | **26%** |
| EYETAG (tag x,y) | 690 | 75% | 1897 x 1079 | 42% | **0%** |
| EYEPOSE (tag yaw/pitch, solvePnP) | 251 | 58% | 1919 x 1079 | 62% | **0%** |

"Settled" = a locked cell and a trail under 800 px wide. **Only the eye
baseline ever settles.** Neither tag variant managed it once.

**EYEPOSE had the BEST input conditions of the three** -- 100% joint
face+tag rate, white light, the tag steady to 3 x 2 px -- and came last.
That is the strongest single argument that the problem is not signal
quality.

## The mechanism: a gaze calibration tells you to hold your head still

Synthetic 9-point fit, varying only how much the head-pose column moved
during calibration, then asking how far ONE DEGREE of head wobble moves the
cursor at use time:

| head variance during calibration | cursor movement per degree |
|---|---|
| 10 deg | 2 px |
| 2 deg | 3 px |
| 0.2 deg | 5 px |
| **0.02 deg** | **1290 px** |

A 1920 px screen. **The feature is structurally starved of variance**,
because the calibration protocol explicitly asks the subject not to move
their head, and then standardising divides by that tiny sd and amplifies
the column's noise before ridge ever sees it.

**Why the face mesh's yaw/pitch survive the same protocol:** they are
derived from the same landmarks as the irises, so they co-vary with the
iris features and carry real signal. **The tag is rigid and genuinely
still -- which makes it a better pose estimate and a worse regressor.** An
independent, more accurate measurement is not automatically a more useful
feature.

## What was fixed

`LinearMapper` now DISABLES a near-constant feature instead of amplifying
it: the column is frozen at its calibration mean and its coefficient cannot
do damage. Thresholds are **per column** because the units differ -- an sd
of 0.02 is negligible for an angle in degrees and is real signal for a
normalised iris coordinate; one number cannot serve both. **Only the tag
columns are guarded**; the eye model's own columns are untouched, because
it is the validated path.

## What would have to change for a head feature to work

Not a better sensor. **A different calibration protocol** -- one that asks
the subject to move their head between points, so the column has variance
to carry signal. That is a real cost at a faire, where the whole argument
for the 9-point grid is that it fits in a queue.

## Honest limits of this comparison

**The three runs were NOT under identical conditions**, and that is a real
caveat rather than a footnote:

- EYE: regular glasses, no white light, camera higher.
- EYETAG: 79% joint rate, two calibration points thin on tag samples.
- EYEPOSE: round glasses, white light added, camera lowered, 100% joint.

So this is not a clean three-way. What survives the confound is the
settled-frame count -- 26% against 0% and 0% -- and the mechanism above,
which is measured on synthetic data where nothing is confounded.

## Two traps found on the way, both worth keeping

**SOLVEPNP_IPPE_SQUARE ignores your point ordering.** It assumes OpenCV's
canonical square, TL/TR/BR/BL with +y UP. Passing the repo's usual y-down
ordering gave **2608 px of reprojection error** -- complete garbage, easy to
blame on the tag or the intrinsics.

**solvePnP can return ok=True with a nan pose.** At yaw -25 deg and 600 mm,
where the tag is ~41 px across -- the normal working distance --
IPPE_SQUARE reported success and handed back a nan rvec. +25 deg was fine,
which is how it would have gone unnoticed. Every solve is now checked for
finiteness and reprojection, with a fallback solver.

## And the red lamp breaks face detection when it saturates

MEASURED on one captured frame, face region at R 62.2 / G 17.5 / B 27.9:

| input to the detector | result |
|---|---|
| as captured | no face |
| x2 brightness | **no face** |
| x3.5 brightness | **no face** |
| **grayscale** | **FACE FOUND** |
| CLAHE on L | FACE FOUND |

**Brightening does nothing; removing the colour cast fixes it.** The joint
face+tag rate was 14%, and the tag read 86% because black-and-white
geometry does not care about a colour cast. Adding white light took it to
**100%**.

So the lamp that is worth **3.2x steadier gaze** also **breaks the face
detector once it saturates the face**. The obvious fix -- feed the detector
a grayscale image -- was deliberately NOT applied today, because changing
the instrument mid-experiment would have confounded the comparison. It is
the first thing to try next.

# eyetag: a NEGATIVE result, and why the experiment was mis-designed

2026-10-04. Controlled A/B, same subject, same board, same lighting, same
1.2 s dwell, back to back, eye first.

| | eye (face-mesh pose) | eyetag (tag position) |
|---|---|---|
| frames | 838 | 690 |
| cell locked | 71% | 75% |
| selections / 100 frames | 3.7 | **9.9** |
| median trail while locked | **1464 x 906 px** | **1897 x 1079 px** |
| frames whose trail spans the WHOLE screen | -- | **42%** |
| frames with a locked cell AND a trail < 800 px | -- | **0** |

**eyetag was worse, and the one metric that looks better is the worst sign
of all.** 1919 x 1079 is the entire screen. The cursor was sweeping across
everything, and a point flying over cells with `--hold 3` commits them and
completes dwells on the way past. **The 166% rise in selections is the Midas
touch, not control** -- words fired that nobody chose. Zero frames settled.

## Why it failed: position is not orientation

REASONING, not measurement, but it is specific and testable.

`TagAssistedMapper` swapped the face mesh's `yaw` and `pitch` -- which are
**ANGLES** -- for the tag's `x` and `y` -- which are a **POSITION in the
image**. Those are not the same kind of quantity, and the substitution
quietly threw away the thing the model actually needed.

A 2-D tag centre **cannot distinguish a head that TRANSLATED from a head
that ROTATED.** Lean left without turning and the tag sweeps across the
image while the eyes keep looking at the same place. Turn left without
leaning and the tag barely moves while the gaze target changes completely.
The two cases have nearly opposite implications for where the gaze lands,
and the feature gives the model the same number for both.

The face mesh's yaw/pitch, for all that they degrade past 20 degrees, are at
least the right *kind* of signal.

## The experiment that should have been run

**Use the tag's POSE, not its position.** A single ArUco marker with a known
physical size and calibrated intrinsics gives full 6-DoF through
`cv2.solvePnP` on its four corners -- and both halves are already in this
repo: the tag is **27 mm** (`head_track.md`) and
`camera_intrinsics.json` is calibrated to RMS 0.306 px.

That yields real head yaw and pitch: the same quantity the model wants,
from a rigid marker that `bin/headrange` found at **100% across a 3x3 map
with skew never above 0.04** -- where the face mesh's own estimate collapses
past 20 degrees. The skew that `headrange` already measures IS the
orientation signal, and this code threw it away and kept only the centroid.

**Caveats on this run, which make it a weak test rather than a clean
refutation:**

- The tag signal was degraded: **79% joint rate** at the pre-flight check
  against 99% earlier in the day, and two calibration points completed only
  on the deadline with `no_tag scarce`. The head feature was thin exactly
  where it mattered.
- One subject, one sitting.

So: the swap as built does not work, and there is a concrete reason to think
the right swap was never tried.

## What the A/B was worth anyway

The protocol held. Two nine-point calibrations and two minutes of use, same
conditions, back to back, produced a clear answer in under ten minutes --
which is what the earlier head-vs-eye "comparison" could not do, because
those were two sessions at different tasks. **The trail-spread-while-locked
metric is the one that discriminated**; cell-lock rate and selection count
both pointed the wrong way.

# The published article, checked against the measurements, 2026-10-03

<https://www.digikey.com/en/maker/projects/eye-tracking-for-special-needs-with-uno-q-unoqdreamlab/40da686f404244749e2e62fe5d30972a>

The contest write-up. Read back against this repo's numbers so the published
claims and the measured ones cannot drift apart.

**CORRECTED FROM THE ARTICLE: the name is Massimo BANZI, not Manzi.** The
dual-CSI suggestion was recorded here from a verbal mention and spelled
wrong in `RESULTS.md`, `DIGEST.md`, the Drive snapshots and a commit
message. The article -- written by the person who had the conversation --
says Banzi, and Massimo Banzi is a co-founder of Arduino, which is the
likelier person to be discussing an Arduino carrier board at an Arduino
stand. Fixed everywhere a document can be fixed; the commit message stands
as written because history is not rewritten for a spelling.

| article says | repo measures | verdict |
|---|---|---|
| calibration guides through **9 points** | `cal_points = 9`, all 136 faire sessions | **agrees** |
| sit **50–70 cm** from the camera | 500–650 mm; at 700 mm detection falls to **57%** | **top end overstated** |
| holds within one box on a **4x2** screen | 3x2 chosen; "4x2 is tight on both axes at p95" | **see below** |
| "lots of drift" early on | bias/drift-dominated, scatter/error 0.22 | **agrees** |
| head movement / losing an eye is the cause | 71% -> 5% valid past 20 deg of turn | **agrees, and now quantified** |
| ArUco head tracking "near-perfect" | 100% detection, 0 losses in 359 frames | **agrees** |
| that work dated **27 Sep 2026** | head pointing was built **30 Sep** | **date to check** |
| plan: 2 CSI + NoIR + 850 nm | recorded here with the compute caveat | **agrees** |

**On 4x2 vs 3x2 -- both can be true and the article should say which.** The
T-Rex Talker device itself is a 4x2 board; the gaze build here is 3x2,
deliberately, because at 504 mm a 4x2 cell is tight against a p95 of 556 px
on both axes. "Holds within a single box on a 4x2 screen" is a fair claim
about the *device's* layout and a generous one about the *gaze* build.

**On 50–70 cm.** 70 cm is not a working distance, it is the edge of one:
the rim annulus gap falls to 5.9 px against a 4.0 px floor and detection
drops to 57%. The faire's own seating median was 495 mm. **50–65 cm is the
honest range** and is what the repo says.

**On the 27 Sep date.** The ArUco *marker board* work is 2026-09-20 and head
*pointing* -- a tag on the glasses driving the pointer -- was built
2026-09-30. Nothing in this repo's history lands on 27 Sep except the faire
itself, which captured no data that day. Worth reconciling before the
article is cited as a timeline.

# Where this is going: head movement is the problem, and two cameras are the fix

## The observation that frames everything

**At Maker Faire, a father held his daughter's head still while she used the
tracker, and the gaze went steady -- no noise.** That session is the one in
the data at Saturday 11:47: **2.11 deg median, p95 5.30, fixation scatter
12.0 px against a faire median of 24**, 40 throws, reaching level 2. It is
**better than any run the developer ever recorded**, including the 3.27 deg
lab figure, on the same camera, same model, same fit.

That is the strongest single result in the project, and it is not a result
about eye tracking. It is a result about heads.

## Hypothesis: we are not losing the EYE, we are losing the HEAD

Everything measured this weekend points the same way:

| evidence | number |
|---|---|
| head turn past 20 deg | valid rate **71% -> 5%** |
| head pitch past 20 deg | **72% -> 4%** |
| moved from the calibration distance | 5.30 -> **8.93 deg** |
| error is bias/drift, not jitter | scatter/error ratio **0.22** |
| head held still by another person | **2.11 deg**, scatter 12 px |
| head pointing, which does not care about eyes | **0 losses in 359 frames** |

A tracker that is bias-dominated, degrades with movement away from
calibration, collapses past 20 deg of rotation, and becomes excellent the
moment somebody holds the head, is not short of iris resolution. **It is
failing to know where the head is.**

## The fix: two cameras, and an IR source the camera can actually see

Suggested by **Massimo Banzi at Maker Faire**: there is a carrier board for
this SoC with **two CSI camera ports**. Two cameras give head pose directly
by stereo, rather than inferring it from a monocular face mesh, which is what
would let the gaze mapping be corrected for head movement instead of
degrading with it.

Two things it buys at once:

1. **Head-movement compensation.** Real head pose, continuously, instead of
   the yaw/pitch estimate the face mesh produces -- which is the estimate
   that dies past 20 deg, precisely when it is most needed.
2. **NoIR sensors plus the 850 nm illuminator we already own.** CSI camera
   modules come in NoIR variants with no IR-cut filter. 850 nm on a bare
   sensor produces corneal glints and a bright/dark pupil, which is how every
   commercial eye tracker localises a pupil -- and `iris_contrast` is already
   the measured predictor of steadiness here (7.70 room light, 15.11 with the
   red lamp).

**And it closes a loop we already measured.** The lamp is 16 red LEDs *plus
one 850 nm IR LED*. Red at ~625 nm passes the C920's IR-cut filter freely,
which is why the lamp works at all -- but **the 850 nm LED is doing almost
nothing, because the C920 has an IR-cut filter, as a colour webcam should.**
We are already carrying the IR source. We just cannot see it. A NoIR sensor
turns a component we already own from dead weight into the primary
illuminator.

**THE RISK IS COMPUTE, and it is not hypothetical.** This SoC has **no NPU**;
inference is CPU-bound. Measured here: one 1280x720 stream alone delivers
19.0 fps before any inference, and the full gaze pipeline runs 18-25 fps at
best. **Two streams plus stereo plus a face mesh may not fit**, and the
honest position is that nobody has measured it. Before buying anything,
measure two simultaneous captures and see what is left.

## A cheaper experiment to run FIRST, on hardware already in hand

We built head tracking today, and it produces a clean head-position signal at
18 fps **for almost no compute** -- an ArUco tag, ROI-tracked, no inference
at all. The gaze mapper's `LinearMapper` already takes yaw and pitch from the
face mesh as features.

**Untested, and it should be tested before hardware is ordered: feed the TAG
position into the gaze mapping as the head-pose feature**, replacing or
augmenting the face-mesh yaw/pitch. If head movement is what is breaking
gaze, and the tag knows where the head is when the face mesh does not, this
is the same compensation the second camera would buy -- on the board that is
already on the desk, for a few hours of work.

It may not work: a tag gives head position cleanly but says nothing about the
eye in the head, and the 2.11 deg session suggests the remaining error is
head-related rather than eye-related, which is the hopeful reading. Either
way it is a day, not a purchase order, and a negative result would sharpen
the case for the two-camera board rather than weaken it.

## Head pointing: the subject's assessment

**"Dead on."** Used across a full session after the calibration fixes: RMS
0.0359 of screen, 100% detection, not lost once in 359 frames, and a
reachable field of 102 x 37 px that comfortably carries a 3 x 2 board. For
the visitors whose head turn ended eye tracking -- 10% of the faire got
nothing at all -- this is not a fallback. On this evidence it is the better
input.

# Head pointing from an ArUco tag, 2026-09-30 — first run

A printed DICT_4X4_50 tag on the glasses, tracked by the same C920x, driving
the same 3x2 AAC board. Built to `head_track.md`. **This is not a better eye
tracker; it is the input for the head that eye tracking could not serve** --
gaze holds to about 15 degrees of head turn and is gone by 20.

| | measured |
|---|---|
| tag detection | **100%** (209/209), side 42.8 px = 7.1 px per cell |
| **tag lost during use** | **0 of 359 frames** |
| calibration | **5 of 5 points**, RMS **0.079 of screen** |
| tag span / gain | 105 x 98 px for the whole screen; 149 x 140 px per screen width |
| fps | 17.3 with detection; camera alone 19.0 |
| ROI efficiency | 208 of 209 frames on the cheap crop |
| completed dwell selections | 23 in one sitting |

**Subject report: "almost no drift, and it went right to my selections."**

**The comparable number, same subject and board and day, same 90-sample
trail, same 1.2 s dwell:** median trail spread fell from **1473 x 1060 px
(eye)** to **1178 x 368 px (head)**. The VERTICAL axis is the striking one --
**1060 -> 368 px, 65% tighter.** Horizontal fell only 20%, which is expected:
horizontal travel is mostly deliberate movement across a 3-wide board, where
vertical travel on a 2-high board is mostly noise.

**Do NOT read across these two sessions for anything else.** They were not a
controlled A/B: the eye session deliberately included large head turns to
provoke the cliff, and it ran 991 frames against 359. Cell-lock rate came out
at 61% in both, and selections per frame favour head by 39%, but neither
survives that difference in task. The trail spread is comparable because it
is a per-frame property of the same fixed-length window.

**`src` "lost" counting exists only in head mode.** Eye mode does not report
a lost face at all -- when the mesh fails, `gx` is None and the cursor
silently falls back to the stale mouse position. So "0% lost" for the eye row
of any comparison is an absence of instrumentation, not a measurement.

## The tag is id 2, and a wrong id looks exactly like bad lighting

`bin/tagcheck` reported **0% detection** and its advice pointed at lighting,
glare and working distance. All wrong: the detector was asked for marker 0
and correctly found nothing. Sweeping all 27 ArUco dictionaries over one
captured frame found it immediately -- DICT_4X4_50 **id 2**, 43.6 px side.
`head_track.md` specifies id 0; the object in the room wins. Defaults now
point at id 2 and the kiosk row passes it explicitly.

## 10. 2026-11-30 — Board system upgrade, one group at a time, tested between groups

The board was two Arduino releases and a Debian point release behind. The
question was whether any of it moves the gaze stack. **It does not.** Same
pytest line and same camera/landmark smoke before and after every group:

| after | app-cli | pytest | cam1 fps / mean | cam2 fps / mean | landmark ms |
|---|---|---|---|---|---|
| baseline | 0.12.1 | 274 pass, 1 skip | 18.4 / 32.4 | 18.2 / 32.6 | 26.6 |
| step 1 Arduino stack (3 pkgs + inotify-tools) | 0.14.1 | 274 / 1 | 18.8 / 35.2 | 18.9 / 35.7 | 25.4 |
| step 2 Debian core (249 up, 5 new) | 0.14.1 | 274 / 1 | 18.2 / 32.4 | 18.7 / 33.1 | 21.4 |
| step 3 Mesa 26.1 + X.Org 21.1.16 + lightdm, session restarted | 0.14.1 | 274 / 1 | 17.4 / 32.4 | 17.8 / 32.6 | 27.2 |
| step 4 firmware-qcom-soc/-dsp + reboot | 0.14.1 | 274 / 1 | 17.8 / 32.4 | 18.2 / 32.6 | 23.1 |

(`tools/smoke_check.py --label …`; fps here is the Python read-and-debayer
loop at full 1640×1232, not the sensor rate — it is a before/after number only.
The 35 mean on step 1 is room light, same for both cams.) Raw:
`board_artifacts/smoke.jsonl`.

What mattered in the recipe: `--no-install-recommends` (the recommends chain
wanted 222 new packages and 1 GB, 32 of them NVIDIA, on a board with 3 GB
free); `NEEDRESTART_MODE=l` so nothing restarted mid-step and the kiosk stayed
up until I restarted lightdm myself; `--force-confold` for vendor-edited
conffiles — and AGENTS.md still updated, because it was unmodified. Kernel
unchanged (vendor 6.16.7); initramfs rebuilt 16 → 23 MB and re-copied to the
ESP by kernel-install; systemd-boot 257.8 → 257.13 on the ESP.

**One real change: the DSP firmware gave the board a sound card** — ALSA card
`Arduino-Imola-HPH-LOUT` and a PipeWire HDMI sink. It never had one, which is
why the talker's spoken feedback was silent on this board (and `espeak-ng` is
not installed there either). Not yet exercised. Sink set to 0.50 under the
new quiet-hours volume rule (50% 22:00–08:00 local).

## 11. 2026-12-12 — A steadier head pose was in the model bundle all along: MediaPipe's 33-point rigid basis halves yaw jitter

**The question:** is there a better way to read head pose from the face mesh
than the nose-tip-centred 6-point solvePnP (nose, chin, eye outer corners,
mouth corners) — and does the vision stack already have one? **It does.**
`models/bundle/geometry_pipeline_metadata_landmarks.binarypb` is the file the
MediaPipe FaceLandmarker uses to make its "facial transformation matrix"; it
holds the **canonical 3D face model** (468 vertices, metric) and a
**Procrustes landmark basis** of 33 landmarks with weights — forehead,
temples, cheekbones, eye corners, nose bridge, jaw hinge. **No nose tip, no
chin, no mouth corners**, i.e. none of the points that move when a person
talks or holds a dwell. The ear-side points (127/356) are in it with the
lowest weight (0.005); the heaviest are 129/358 beside the nose (0.121).
`spike/face_geometry.py` reads it with a 60-line protobuf wire decoder, so
the board never imports mediapipe (SIGILL).

**Method (`tools/headpose_ab.py`), simulated input on real frames.** The
2 s recording cadence cannot separate estimator noise from the head moving,
so each recorded CSI frame (1640×1232) is re-run 6 times with Gaussian
sensor noise (σ 4 grey levels) and a random sub-pixel shift (±1 px), the
landmark model is run again each time, and the spread of each estimator's
angles across the 6 runs is its sensitivity to the image noise the camera
has. All estimators read the SAME 478 landmarks, so none costs extra
inference. Two sittings, 69 + 70 frames spanning still, ±20° turns, lean in,
lean back. Raw per-frame logs: `board_artifacts/headpose_ab/*.jsonl`.

| estimator | yaw sd med / p90 (A) | (B) | pitch sd med (A / B) | step yaw med (A / B) | ms |
|---|---|---|---|---|---|
| **pnp6** (current: nose, chin, eyes, mouth) | **0.51 / 1.37** | **0.40 / 0.69** | 0.37 / 0.37 | 1.25 / 1.41 | 0.8 |
| **pnp33w** MediaPipe basis, weighted | **0.21 / 0.47** | **0.19 / 0.35** | 0.35 / 0.31 | 0.81 / 0.54 | 0.9 |
| pnp33 same, unweighted | 0.21 / 0.44 | 0.17 / 0.39 | 0.32 / 0.31 | 0.80 / 0.63 | 0.5 |
| ears_nose (127/356/234/454/93/323 + nose ridge) | 0.26 / 0.53 | 0.22 / 0.40 | 0.32 / 0.30 | 1.03 / 0.71 | 0.3 |
| pnp468 every vertex | 0.21 / 0.42 | 0.17 / 0.36 | 0.40 / 0.36 | 0.86 / 0.59 | 1.7 |
| kabsch33w 3D-3D on mesh z, no camera model | 0.23 / 0.36 | 0.21 / 0.42 | 0.32 / 0.32 | 0.73 / 0.72 | 0.4 |

(degrees; "step" is the consecutive-frame difference 4 s apart, real motion
included equally for all.)

**Findings.**

1. **Yaw jitter halves** (0.51 → 0.21, 0.40 → 0.17 median) and the p90 tail
   drops 3× (1.37 → 0.44) by changing which landmarks solvePnP sees. Pitch
   gains ~15%, roll ~20%. Reproduced on both sittings. Weighting the basis
   as MediaPipe does changes nothing measurable; the unweighted 33 are the
   cheapest at 0.5 ms.
2. **The 6-point set was also WRONG, not just noisy.** Its yaw is ~2× the
   canonical estimate (slope 0.44–0.49 of the others against it, corr
   0.95) with a +8–10° bias at rest: a person facing the camera read as
   10° while every canonical fit read 0–1°. The hand model's shallow depth
   (eye corners 26 mm behind the nose tip; the canonical face says 43)
   amplifies yaw. **The geometric head compensation had been consuming that
   doubled yaw as truth** — which is consistent with it fixing the tail but
   not the median (§8). Re-run sitting B with the new pose before judging
   headcomp again.
3. **Ears + nose (the suggestion) is a real improvement over the current
   set — but not the best.** It beats pnp6 by ~2× in yaw and loses to the
   33-point basis by ~25%, and it threw one 25° yaw outlier in 139 frames
   where the basis threw none. The mesh's "ear" points sit on the face oval
   edge, which is exactly why MediaPipe gives them the lowest weights.
4. **Distances change.** The canonical face is 155 mm wide; the hand model
   assumed 87 mm between eye corners where the canonical has 89 and a
   different depth, so `t_z` reads ~17% larger (705 → 828 mm at rest in
   A). Neither is calipered; the baseline measurement is still owed, and the
   `[screen_geometry]` eye model should be re-checked against it.
5. **kabsch33w (no intrinsics) is competitive in jitter** but carries a +7°
   yaw bias from the z-scale heuristic (landmark z is in crop units; the
   backend now exposes `last_crop_side_px`). Not adopted; worth revisiting
   for the second camera, which has no intrinsics file.

**Shipped:** `features.HEAD_POSE_MODEL = "canonical33"` is the default;
`features.head_pose(..., model="hand6")` keeps the old set;
`bin/talker --headpose hand6` / `bin/headsteady --headpose hand6` revert at
the command line. Falls back to hand6 with one warning if `models/bundle` is
missing. **The head compensator's eye-centre offset moved with it:** it was
`[0, 32.7, -36]` in the hand model's nose-tip frame; in the canonical frame
the cyclopean eye centre is `[0, 26.2, 22.7]` (eye corners average
`(0, 26.2, 34.7)`, eyeball centre ~12 mm behind). `features.EYE_MODEL_MM`
holds both and `HeadCompensator` picks the one for the active pose model;
`config.toml` no longer pins a value (mixing frames puts the eye ~90 mm off). `tests/test_features.py` pins hand6 because its synthetic landmarks
only define those six points; `tests/test_face_geometry.py` pins the bundle
decode. **Not yet measured live:** the head-pointer sitting (§9) and sitting
B with the new pose — the prediction is ~half the 70 px of pointer scatter
that was estimator jitter, and a smaller headcomp correction.

## 960x540 is not the fix for the frame rate

The spec suggests dropping resolution if fps < 25. Measured both:

| | camera alone | with detection | detection rate |
|---|---|---|---|
| 1280x720 | 19.0 fps | 18.1 fps | **100%** |
| 960x540 | 22.2 fps | 20.1 fps | **67%** |

**Detection costs 0.9 fps.** The shortfall against the spec's 25 is the
sensor and the MJPEG decode, not the tracker, so `tagcheck` reports fps
rather than gating on it -- a gate there fails a rig that is working
perfectly. And the smaller frame trades a third of the detections for 2 fps,
because the tag falls to ~5.5 px per cell and the corners stop resolving.

# Head pointing has a WIDE, SHALLOW reachable field, 2026-09-30

`bin/headrange`, nine targets across the screen, lights on. **The suspicion
that pointing down tilts the tag away from the camera is REFUTED:**

| row | found | median skew |
|---|---|---|
| top (y 0.15) | **100%** | 0.02 |
| middle (y 0.50) | **100%** | 0.00 |
| bottom (y 0.85) | **100%** | 0.01 |

100% detection at all nine targets and skew never above 0.04, so the tag is
never meaningfully oblique and the bottom row is if anything *better* than
the top. The bottom-corner failures that prompted this were the room lights.

**What the map DID find is the real constraint: the tag travels 102 px
horizontally and only 37 px VERTICALLY across the whole screen.** People turn
their heads far more than they nod, so the vertical axis has under a third of
the range to work with -- and it is range, not detection, that limits what
can be built on this.

Per cell of a 3 x 2 board, against a calibration jitter floor of ~3 px:

| | tag travel per cell | margin over noise |
|---|---|---|
| 3 columns | 34 px | **11x** |
| 2 rows | 18.5 px | **6x** |

**So prefer WIDE boards to TALL ones for head pointing.** A 3-row board would
give ~12 px per row (4x margin) and a 4-row board ~9 px (3x) -- at which
point a single 3 px wobble is a third of a cell. The existing 3 x 2 talker is
well matched to this by luck rather than design; a denser grid should add
columns, not rows.

This also explains the gain figures the calibration reports: 104 px per
screen width against 66 per screen height, and the 73 x 46 px span of the
calibration itself. Three separate measurements agree that the vertical axis
is the thin one.

**Caveat: one subject, one sitting.** Neck range varies enormously, and the
whole point of calibrating per person is that a small span is not a failure
-- it means high gain. What this fixes is the DESIGN question of how many
rows a head-driven board can carry, and that answer should be re-measured on
anyone whose range differs.

## The sample-count protocol: RMS halved, retries nearly gone

Re-run 2026-09-30 after the change, lights on:

| | first run (0.7 s window, std) | after (18 samples, MAD) |
|---|---|---|
| samples per point | **8** (the floor) | **18** |
| points needing a retry | **5 of 5** | **2 of 5** |
| **RMS** | 0.0793 of screen | **0.0359** |
| tag span / gain | 105 x 98 px | 73 x 46 px (higher gain) |

**RMS more than halved.** The retry message now prints the jitter that
caused it (6.8 px and 10.8 px against a 3.0 px threshold), so a failed point
says how far off it was instead of only that it failed.

## A dark room reports itself as five unstable points

A calibration run with the room lights off collected **0 samples on 4 of 5
points** and reported them as "unstable" -- blaming the head for not holding
still when the tag was simply never seen. With the lights on the tag is
acquired in **0.5 s**.

**I misread this first, and the misreading is the interesting part.** A trial
gave 1% detection on a dark screen, then 80%, then 80% again on the same dark
screen, and I concluded the camera needed ~8 s to settle -- citing frame mean
barely moving (13.9 -> 17.2) as evidence that light was not the variable. The
room lights had in fact been switched on during the trial. **Frame mean did
not give it away because the lamp lights the FACE, not the scene** -- which
is the third appearance of the same trap, after camera `gain` pinned at its
ceiling and face brightness failing to predict rim detection. A whole-frame
statistic cannot see a light aimed at a head.

`calibrate_head` now waits for five consecutive tag detections before showing
the first dot, with the wait visible on screen, so a dark room says so.

## Calibration retried on every point, and the reason is frame rate

Every one of the 5 points logged `unstable (8 samples)` before passing. The
spec's 0.7 s collect window assumes 30 fps and yields ~21 samples; at this
board's 17 fps it yields exactly 8, which is `MIN_SAMPLES`. One twitch then
fails the 3 px stability test. **The collect loop should be sample-count
driven rather than time driven** so it adapts to whatever fps the board
delivers. Not yet changed -- the calibration succeeded 5 of 5 and the result
is good, so this is a smoothness fix, not a correctness one.

# Maker Faire, 2026-09-25/26 — 125 visitors, 2413 throws

The first data from people who are not the developer. `analyse_study.py` over
`study_data/bff_gaze_study.jsonl`. All times America/Los_Angeles — **the board
logs UTC and the faire is PT**, and mixing the two invents a day that does not
exist (it briefly showed "49 Sunday sessions" that were Saturday evening).

## THE RIG RAN THREE DAYS AND CAPTURED TWO

| day (PT) | sessions | throws | valid | p50 | p95 | clock | hrs |
|---|---|---|---|---|---|---|---|
| Tue 22 Sep | 3 | 54 | 92% | 6.03 | 14.75 | 19:40–20:02 | 0.4 |
| Wed 23 Sep | 1 | 39 | 97% | 5.23 | 8.36 | 17:18–17:20 | 0.0 |
| Thu 24 Sep | 6 | 92 | 92% | 4.41 | 7.79 | 16:13–16:37 | 0.4 |
| **Fri 25 Sep** | **26** | **541** | 51% | 6.06 | 17.41 | 10:14–13:31 | 3.3 |
| **Sat 26 Sep** | **99** | **1872** | 54% | 6.74 | 22.27 | 09:33–23:50 | 14.3 |
| Sun 27 Sep | 1 | 10 | 50% | 5.78 | 8.84 | 00:32–00:33 | 0.0 |

Tue–Thu are the developer. **Friday and Saturday are the faire: 125 sessions,
2413 throws.** The Sunday row is one session at 00:32 — Saturday night rolling
past midnight, not a third day.

**SUNDAY CAPTURED NOTHING.** The last throw is Sun 00:33 PT and the last
successful network time sync is Sun 01:02 PT; after that the board never
recorded another session. No session carries the frozen post-failure
timestamp either, so the game did not run and quietly fail to log — it did
not run at all. Whether the board would not boot or was not started cannot be
settled from its own logs (see the RTC finding below). **A third of the
exhibition produced no data and nothing on the rig said so at the time.**

**All 136 sessions used `cal_points = 9`** — the short grid plus the linear
model, in the field, all weekend. That is the configuration the schedule
assumed and it held.

| | |
|---|---|
| sessions / throws | **137 / 2732** |
| valid after auto-flags | 1478 (**54%**) |
| accuracy p50 / p95 | **6.26 deg / 20.60 deg** |
| worst | 49.16 deg |
| bias | -6.3, 2.7 px |
| scatter about the bias | x 88 px, y 62 px |
| seating p50 | 495 mm (p5-p95 394-637) |

**6.26 deg is the honest headline, not 3.27.** One practised subject who knows
to hold still is not the population, and the gap between those two numbers is
the size of that difference.

**Accuracy decays with movement away from the calibration distance.** Stayed
put (|d| <= 18 mm): 5.30 deg (n=735). Moved: 8.93 deg (n=736). **Half of all
visitors moved.** Recalibrate on a shift; do not read this decay as tracker
noise.

**The error is bias/drift-dominated, not jitter.** Per-throw fixation scatter
24 px p50 against an error scatter of 88 x 62 px -- ratio **0.22**. Averaging
over a dwell will NOT rescue it. The gain has to come from calibration, not
filtering, which is the opposite of what the steadiness result suggests alone.

**The auto-flags dropped 43% of throws and moved p50 by only -0.46 deg.** A
filter eating a third of the data while barely changing the answer is largely
measuring itself. `head_turned` 538, `face_lost` 511, `head_pitched` 348,
`bad_distance` 302. Median error of EXCLUDED throws was 7.08 vs 6.26 kept --
close enough that the flags are not separating good from bad very sharply.
Read the counts as a description of a faire crowd, not of the tracker.

**One row has dist_mm = -509.5 and is NOT flagged.** A physically impossible
seating distance reached the summary. One row in 1964 changes nothing, but a
guard that misses a *negative* distance will miss a merely wrong one, and
those do not announce themselves.

## Per visitor — the number that decides whether this is demoable

From the 124 session summaries (13 sessions ended with no summary at all):

| | |
|---|---|
| throws per visitor | p50 **12**, p95 58, max 148 |
| session median error | p50 **5.78°**, IQR 4.48–7.02, worst 33.74° |
| visitors with median ≤ 5° | 41 / 111 (**36%**) |
| visitors with median ≤ 7° | 83 / 111 (**74%**) |
| visitors with median ≤ 10° | 97 / 111 (**87%**) |
| **visitors with ZERO valid throws** | **13 (10%)** |

**One visitor in ten got nothing at all.** That is the number to quote, not
the 6.26° pooled median — a pooled average over throws is dominated by the
visitors who stayed longest, and it cannot show you the person who sat down,
got no tracking, and left. 87% at 10° or better with a 10% total-failure rate
is a fair one-line summary of the weekend.

**Saturday by hour shows no fatigue trend and no lighting trend** — valid rate
swung 13%–78% and p50 3.58°–13.31° hour to hour with no ordering. The 22:00
hour is the odd one: 78% valid (the best) at 13.31° p50 (the worst), which is
a calibration that held its lock while pointing somewhere wrong. Per-hour
variation is dominated by *who* sat down, not by the time of day.

**The log was crash-damaged and nearly unreadable.** Line 1633 came back with
234 NUL bytes spliced in front of it -- ext4 had allocated the block but the
write never landed. `json.loads` died on it and took all 137 sessions with
it. Stripping the NULs recovers the line intact, so nothing was lost, but
`analyse_study.load()` now skips unparsable lines and **prints the count**.

## What separated the visitors who got nothing: HEAD TURN, and it is a cliff

14 of 136 sessions (10%) produced not one valid throw. Four hypotheses were
put to the data; **one dominates and one is refuted.**

**Head turn is a cliff at ~20°, not a slope.** Across all 2594 throws:

| \|head turn\| | throws | valid | p50 err |
|---|---|---|---|
| 0–5° | 955 | **78%** | 5.69° |
| 5–10° | 532 | 71% | 6.22° |
| 10–15° | 313 | 58% | 7.08° |
| 15–20° | 199 | 63% | 10.41° |
| **20°+** | 591 | **5%** | 12.84° |

Pitch behaves the same way: 72% valid below 5°, **4% beyond 20°**. Past about
20° the tracker does not degrade, it stops — which is exactly the operator's
read at the booth, that the camera could only see one eye.

**Every one of the 14 failed sessions sat beyond that line.** Median
\|turn\| was ≥ 11.8° in all 14 and ≥ 25° in 10 of them, against 1.9° for
sessions that worked. `head_turned` fired on 71% of their throws and
`head_pitched` on 60%, versus 16% and 9%. Face detection ran at 0.75 against
1.00, and in four sessions the face was **never detected at all**.

**Distance is REFUTED as the differentiator.** The failed sessions' median
\|dist − cal\| was **0.0 mm** — they did not move — against 7.1 mm for the
sessions that worked. They sat at 543 mm vs 514 mm, both inside the band.
Only 3 of 14 sat outside 500–650 (736, 606, 361 mm) carrying `bad_distance`.
Distance costs accuracy once tracking works (5.30° vs 8.93°, above); it is
not what makes tracking fail outright.

**"Clicked and walked away" is real but small: 4 of 14** threw twice or fewer.
One threw once with a median pitch of 135° — looking somewhere else entirely.

**Three of the 14 stayed and kept trying** — 53, 55 and 28 throws — and never
got a single valid one, at \|turn\| of 32°, 60° and 46°. Those three are the
honest product failure. They wanted it to work, and nothing on screen told
them their head was the problem.

**The fix is already computable.** `head_turn_deg` is measured per frame and
is what the flag fires on. Nothing showed it to the player. A cue at 15° —
"turn to face me" — would have recovered most of this 10%, and costs no new
measurement.

## The steadiest visitor beat every lab run

Saturday 11:47, 40 throws, 25 valid, reaching level 2:

| | this visitor | faire median | developer best |
|---|---|---|---|
| median error | **2.11°** | 6.26° | 3.27° |
| p95 | **5.30°** | 20.60° | 5.56° |
| best single throw | **0.55°** | — | — |
| fixation scatter | **12.0 px** | 24 px | 15.0 px |

Her head was being held still by a companion throughout tuning and play. Head
\|turn\| 10.0°, \|pitch\| 6.5°, and a fixation scatter half the faire median —
the steadiness shows up in scatter rather than in pose, which is what holding
a head produces: a fixed offset, not a moving one.

**This is the ceiling the hardware can reach with a cooperative head, and it
is better than anything measured in the lab.** It also says the remaining
error is not sensor noise — the same camera, model and fit delivered 2.11° to
a person who held still. Whatever is costing the other visitors 4° is
posture, not silicon.

## THE RTC HAS NO BATTERY, AND IT FAKES THE CRASH LOG

Every boot:

```
rtc-pm8xxx ...: setting system clock to 1970-01-01T00:00:10 UTC (10)
systemd[1]: System time advanced to timestamp on
            /var/lib/systemd/timesync/clock: Sun 2026-09-27 08:02:32 UTC
```

The hardware clock reads **1970** on every power-up. systemd then advances it
to the last value saved by timesyncd — frozen at **Sun 2026-09-27 08:02:32
UTC**, the last time the board had a network. Until NTP resyncs, every boot
therefore reports that identical timestamp.

**So `last -x reboot` prints a row of boots all at "Sep 27 08:02" and they are
not six crashes at one moment — they are N power-ups wearing the same frozen
stamp.** Boot times, crash times and durations from `wtmp` or
`journalctl --list-boots` are **fiction** whenever the board has no network.
This supersedes the earlier note in `RESTART.md` that read those rows as
dated crashes; the 2026-09-24 crashes stand (distinct times, network up,
NTP synced), the "more on 09-27" reading does not.

What survives as evidence: there are 11 boot records, and several logged only
~92 lines before ending — they died within seconds of starting init, mid
`sysinit.target`, with nothing logged as a cause. That is the shape of a power
problem, not a software one. The board asks for 5V @ 3A.

**Two consequences for any future run:** timestamps in the study log are
`time.time()` and inherit the same frozen clock, so a session recorded after a
netless boot is stamped with the last sync — and **`bin/probe` should refuse
to start, or at minimum shout, when the clock is older than the newest line in
the study log.**

**Not yet done:** learning within a session, and
whether 9 points + linear held up in a queue.

# Results

Measurements from the actual board. Written as they arrive, because by
September nobody remembers why `focus` is 30.

Hardware: UNO Q 4 GB (QRB2210), Logitech C920x, Debian 13 trixie, kernel
6.16.7, glibc 2.41, Python 3.13.5. CPU governor `performance`, all 4 cores at
2016 MHz. Screen 1920x1080, active area 338 x 190 mm, eye-to-screen 584 mm.

**Scale, for reading everything below:** 0.1759 mm/px, and at 584 mm
**1 deg = 10.2 mm = 58 px**.

---

## The headline finding: MediaPipe cannot run on this board

**2026-08-08.** The prebuilt `mediapipe` 1.0.0 aarch64 wheel is compiled with
ARMv8.1 **LSE atomics**. The QRB2210's core is ARMv8.0 and has none, so the
library aborts the process with SIGILL the instant native code executes.

```
/proc/cpuinfo Features:  fp asimd crc32        <- no "atomics"
CPU architecture:        8
mediapipe smoke test:    killed by signal 4 (SIGILL)
```

`import mediapipe` **succeeds**, because `libmediapipe.so` is loaded lazily.
Only execution fails. Any check that tests importability reports a healthy
backend that will kill the program on the first frame containing a face.

This invalidates the conclusion in README.md § "The ARM64 question, resolved".
That section is right that the wheel *installs* -- glibc 2.41 is far past the
2.28 the manylinux tag needs -- and wrong that installing implies running.
**Installability and executability are different questions on ARM.**

Consequence: `backends/litert_backend.py`, written as the contingency and
shipped unverified, is now the primary and only path. See REPLICATION.md.

---

## Gate 0 -- `bin/probe` exits 0

| Check | Result |
|---|---|
| Platform | aarch64, glibc 2.41, 3.58 GB usable, 4 cores |
| MJPEG on `/dev/video0` | yes (required; YUYV at 1080p30 exceeds USB 2.0) |
| **C920 control locking** | **all 7 controls verified after STREAMON** |
| Backend | litert (mediapipe unavailable, reason reported) |
| Capture | 1920x1080 |

The C920 `VIDIOC_STREAMON` reset -- the trap `camera.py` is built around -- is
handled correctly on real hardware. `exposure_time_absolute`, `focus_absolute`,
`auto_exposure`, `focus_automatic_continuous`, `gain` and
`white_balance_automatic` all read back at their requested values after stream
start, with `warmup_frames = 8`. No need for the 15 that PLAN.md's Gate 0 table
suggests as the fallback.

### C920 exposure is quantised to EV stops while streaming

Not documented anywhere obvious, and it looks exactly like the STREAMON reset
the whole camera module exists to defeat -- so the natural response is to raise
`warmup_frames`, which cannot ever fix it.

With **no stream open**, every value sticks: 100, 156, 200, 250, 300, 400.
While **streaming**, the same writes land on a ladder:

| requested | actual | | requested | actual |
|---|---|---|---|---|
| 50 | 38 | | 250 | **156** |
| 100 | 77 | | 300 | 312 |
| 156 | 156 | | 500 | 312 |
| 200 | **156** | | | |

`39, 78, 156, 312, 625, 1250, 2500` -- factor-of-two steps, one EV apart, with
anything in between floored to the stop below. The control advertises
`min=3 max=2047 step=1`, and its default is 250, so nothing about the interface
hints at it.

The configured `exposure = 250` was therefore silently running at 156 the whole
time. Now set to **156** explicitly. 312 (~31 ms) is the next stop up and is
close to the entire 33 ms frame at 30 fps, which invites motion blur on a fast
gaze shift, so 156 is the right bright-room choice.

Separately, `exposure_dynamic_framerate` was found set to **1** (its default is
0). That control lets the camera shorten exposure on its own to hold frame
rate, overriding manual exposure. `camera.py` now forces it to 0 before writing
the exposure value.

---

## Camera truth -- focus swept against iris sharpness

`bin/facecheck --step 5 --frames 5`, subject seated at 584 mm. Metric is
variance of the Laplacian restricted to the iris neighbourhood, not the whole
frame -- a full-frame focus metric mostly measures the background.

| focus | sharpness | | focus | sharpness |
|---|---|---|---|---|
| 5 | 16.2 | | 40 | 21.5 |
| 20 | 12.7 | | 55 | 10.4 |
| 25 | 13.7 | | 70 | 6.3 |
| **30** | **25.7** | | 85 | 5.2 |
| 35 | 25.6 | | 100 | 4.8 |

**`focus_absolute = 30`**, flat to 35. Better than the far end by 5.4x. Face
detected on 5/5 frames at all 21 values swept, so the sweep measures sharpness
rather than detection reliability.

**Iris radius: 13.2 px.** This is the optical resolution the entire project
rests on. Comfortably above the ~5 px point where PLAN.md path C (narrower lens
/ Arducam M12) would become the argument. The C920's 78 deg lens is adequate at
this distance.

---

## Backend verification -- 10/10

`bin/facecheck` against a real face, at focus 30:

```
OK   landmarks inside frame                        100.0%
OK   478 landmarks (refined, has iris)             478
OK   eyes above nose tip                           eye y=458  nose y=528
OK   nose above chin                               nose y=528 chin y=704
OK   forehead above eyes                           brow y=344
OK   interocular / face height in 0.30-0.75        0.429
OK   right iris ring circular (cv<0.25)            0.079
OK   right iris diameter / eye width in 0.25-0.95  0.419
OK   left  iris ring circular (cv<0.25)            0.082
OK   left  iris diameter / eye width in 0.25-0.95  0.418
detector score 0.869
```

These are geometry assertions, not a visual check, because the failure mode
this backend was most likely to have is landmarks that are individually
plausible and collectively wrong -- a bad ROI inverse still yields 478 points
inside [0,1], it just does not arrange them like a face.

Reference frames from the sweep are saved on the board at `ref_frames.npz`
(44 arrays), so backend changes can be re-checked offline without a sitting.

---

## Preliminary latency -- NOT the bench result

Measured incidentally by `facecheck` on **full 1920x1080 frames**, which is not
how the pipeline runs. `bin/bench` downscales first; these are an upper bound.

| stage | ms |
|---|---|
| detector | 13.5 |
| landmark | 36.2 |
| **total** | **49.7 (~20 fps)** |

Raw model timings alone, on noise, 4 threads:

| model | p50 | p95 |
|---|---|---|
| `face_detector.tflite` (128x128) | 7.3 | 8.8 |
| `face_landmarks_detector.tflite` (256x256) | 24.4 | 25.4 |
| combined | ~31.7 (~31 fps ceiling) | |

So roughly 18 ms per frame is currently going into letterboxing and
`warpAffine` on a 1080p frame. Downscaling before `detect()` should recover
most of it. **Gate 1b needs the real sweep before any of this is trusted.**

---

## Gate 1b -- `bin/bench` : p50 18-25 fps, p5 14.2

Subject seated at ~584 mm, App Lab and dockerd stopped, governor `performance`.

### Before and after

| | before | after |
|---|---|---|
| fps p50 | 11.5 | **18.0-24.6** |
| fps p5 | 10.6 | **14.2** |
| detect rate | 100% | 100% |
| capture_ms | 30.5 | 11.7 |
| detect_ms | 11.0 | 0.4 |
| resize_ms | 6.7 | 1.2 |

Six changes, each measured rather than assumed:

1. **Threaded capture.** 30.5 ms per frame was spent inside `cap.read()` --
   exactly 1/30 s. Not work; the pipeline standing still waiting for the
   sensor. A single-slot newest-wins grabber overlaps it. Deliberately never
   returns a duplicate frame: that would let the benchmark report throughput
   the camera is not delivering.
2. **ROI tracking.** The detector ran on every frame. MediaPipe's own graph
   detects once then derives each ROI from the previous frame's landmarks,
   re-detecting only on loss. `detect_ms` p50 is now 0.0. The tracking scale is
   self-calibrated from the detector path rather than hardcoded -- a constant
   there would frame the face slightly differently and the landmark model,
   trained on one framing, would silently degrade the longer tracking ran.
3. **720p capture, not 1080p.** The original "capture wide, crop later"
   reasoning is sound but did not describe this pipeline: the frame was
   downscaled *before* the backend, and the backend cropped from the downscaled
   copy, so the 1080p pixels were discarded before anything used them -- while
   their MJPEG decode cost was paid every frame.
4. **3 inference threads, not 4.** Four threads on four cores starved the
   MJPEG decode in the capture thread, so the pipeline waited on a camera it
   had just outrun. 4thr 18.0 fps, 3thr 23.2 fps.
5. **`input_size = 1280`, i.e. no downscale at all.** Both models have FIXED
   input sizes -- 128 detector, 256 landmark -- so downscaling first buys *no
   speed whatsoever*; it only discards detail before the 256 crop.
   `input_size` is an accuracy knob on this backend, not a speed knob, which
   means Gate 1b's "pick the largest input_size whose p5 stays above 15" does
   not apply as written. Setting it to the capture width makes the resize a
   no-op (11.8 -> 1.1 ms) *and* crops from full-resolution pixels. Faster and
   sharper at once.
6. **`num_threads` never reached the backend.** `backends.create()` dropped
   `**kw`, so config was ignored and the default 4 always won.

### Why p5 is stuck at 14.2, and why the bar cannot be met

p5 did not move for *any* configuration tried -- thread count, resolution,
`REDETECT_EVERY`, input size. It sits at 14.1-14.4 throughout. That stability
is the finding.

**15.0 fps is exactly two camera frame periods** (2 x 33.3 ms = 66.7 ms). At
30 fps, frame completion times quantise to 33 / 67 / 100 ms. A frame that
misses its period waits for the next one and lands at exactly 15.0 fps or
worse. So p5 >= 15 requires that 95% of frames complete within roughly ONE
period.

The 256x256 landmark model costs **36-37 ms on its own** -- already above the
33.3 ms period, before capture, features or anything else. One frame per period
is therefore arithmetically impossible on this board with this model.

**30 fps is this C920's maximum at 720p MJPG** (checked:
`--list-frameintervals` offers 30/24/20/15/10/7.5/5). A faster camera would
raise the ceiling; nothing in software will.

So Gate 1b's threshold is not merely unmet, it is unmeetable as written. The
honest statement is: **sustained p50 of 18-25 fps, with a 5% tail at 14.2 fps
caused by camera frame quantisation, not by compute stalls.** Run-to-run p50
varies 18.0-24.6 depending on lighting and pose.

### Fork implication (PLAN.md § the Sunday-night fork)

On the fps criterion this is **Path B** (fps >= 15), and by p50 it touches
Path A (>= 20) on good runs. The fork now depends entirely on the angular
error from Gate 1c.

### Saved on the board

| file | what |
|---|---|
| `bench_baseline.json` | the pre-optimisation truth, 11.5 fps |
| `bench_tracked.json` | threading + tracking only |
| `bench_optimised.json` | the 320/480/640 sweep at 720p |
| `bench_final.json` | final config, 250 frames |

All four pulled to `board_artifacts/` on the dev machine 2026-08-16, along with
`soak.log` / `soak.done` / `load.log`. `ref_frames.npz` (39 MB) is still
board-only.

---

## Gaze in a real application, 2026-09-16 — the vertical axis is unusable

Bunny Feeding Frenzy was wired to the gaze pipeline and played on the board.
Running a real application turned out to be a better measuring instrument than
any of the bench tools, because it exercises the mapping continuously for
minutes at a time instead of for one 25-point sitting.

**The finding.** From the game's own telemetry, comparing where the gaze said
the player was looking against where the bunny actually was:

```
session A:  gaze mean y = 180, 189, 183       bunnies at y ~130-160
session B:  gaze mean y =  51,  48, 3, 4, 1   bunnies at y ~148-165
```

The vertical aim pins to the BOTTOM of the screen in one session and the TOP in
the next, then clamps at the edge. That is not drift -- drift is monotonic and
was separately measured at r(time, error) = +0.57 -- it is an essentially
ARBITRARY fit, landing somewhere different each calibration.

It corroborates, from an entirely independent direction, the correlation
already measured on the calibration data:

| axis | predicted-vs-true correlation |
|---|---|
| horizontal | **r_x = 0.78 - 0.90** |
| vertical | **r_y = 0.22** |

There is almost no vertical signal to fit, so the vertical half of every
mapping in this project has been close to noise. Horizontal has been working
the whole time.

**What follows from it.** Stop fitting the axis that does not work. Steer with
gaze-x and pin y to the target band. In the game the bunny spawn band is 26 px
tall out of 240, so discarding y costs nothing there -- and for the AAC grid in
`PLAN.md` it argues for **wide, short cells** rather than a square grid, which
is a design consequence, not a workaround.

This is specified and NOT yet implemented.

### Secondary findings, all measured in play

- **A degree-2 polynomial cannot be fitted from a short calibration.** 9 points
  against 66 parameters extrapolated to spans of **355,000 px** on a 320 px
  screen once the head left the calibration manifold. A 7-parameter linear fit
  is bounded and stable. This is the same over-parameterisation seen in Gate 1c,
  now visible in seconds rather than inferred.
- **Ridge on unstandardised features crushes the fit** -- training error 108 px
  and a predicted range of 27 px against a 243 px target. `calib.py` already
  documented this in `_moments()`; the lesson had to be learned twice.
- **Targets must be larger than the error.** The bunny was 3.7 deg against a
  5-8 deg error. Enlarged to 7.4 deg.
- **The screen is a usable face lamp.** Calibration now runs white-on-dark
  inverted and play carries a white border, because face brightness was
  measured at 21 under room light against the 90-140 the landmark model wants.

Full detail, including the traps that cost time, is in the game's own
`GAZE.md`.

---

## Full-res ROI crop — TRIED 2026-08-16, made things WORSE. Reverted.

The lead from run 7 was that iris resolution was the binding constraint: 8.3 px
at 1280x720 against 13.2 px measured at 1920x1080, with vertical gaze signal
nearly absent (`r_y` = 0.22). `config.toml` already named the fix -- crop the
face ROI from the full-res frame while detecting on a small one -- so it was
implemented (`litert_backend.detect(rgb, full=...)`) and measured.

**It does not work, and the reason is worth keeping.**

| | run 7: 720p, crop from same frame | run 8: 1080p, full-res crop |
|---|---|---|
| iris radius | 8.3 px | **10.0 px** |
| **raw iris-vs-target corr, x** | **0.902** | **0.664** |
| **raw iris-vs-target corr, y** | **0.622** | **0.545** |
| validation error | 8.2 deg | **18.2 deg** |
| face detection rate | 100% | **55%** |
| fps p50 | 23 | 14.8 |

The middle two rows are the measurement that matters: that is the **raw feature
signal**, computed before any fit, so it cannot be blamed on ridge, capacity or
drift. More iris pixels produced a *worse* gaze signal.

**Why**, and it is in the backend's own comments: the landmark model is trained
on ALIGNED faces, and the ROI is derived from the **downscaled detection
image**. Cropping from 1920 magnifies any ROI centring error 3x, so the face
lands mis-centred in the 256x256 crop. Sharpness went up, alignment went down,
and alignment matters more. The detection rate collapse (100% -> 55%) is the
same cause: a face at 701 mm is small in a 640-wide detector input.

**Do not retry this without first making the ROI itself more precise** -- e.g.
run the detector at full res too (expensive), or refine the ROI with a second
landmark pass before the final crop. The `full=` parameter is kept, tested
(`tests/test_fullres_crop.py`, 5 tests) and unused; a plain `detect(rgb)` is
byte-identical to before.

### Separately: the seated distance is wrong in config

`bin/bench` reports **median face distance 701 mm**, while `config.toml` says
`viewing_distance_mm = 584`. Angular error scales with that distance, so every
degree figure in the Gate 1c section is roughly **17% too large** (584/701).
That does not change any conclusion -- Path C at 5.1 deg is still Path C at
4.3 deg -- but it must be fixed before a number is published. Either sit at
584 mm as the config assumes, or re-measure and update `[screen]`.

---

## Gate 1c run 7 — AUTHORITATIVE. Runs 1-6 were confounded.

**Read this before anything below it.** Runs 1-6 presented both grids in raster
order, which made elapsed time collinear with target y (**r = +0.981** in the
calibration block). Under that confound "the head drifts over time" and "the
head follows the target down the screen" are the same measurement, and every
correlation involving head pose or time was inflated. `bin/calibrate` now
randomises presentation order (`--seed`, saved with the run; `--raster` only to
reproduce the old runs). Run 7 is the first clean measurement.

Confound gone: r(time, target y) **+0.981 -> -0.127** (calibration),
**+0.741 -> -0.333** (validation).

### The numbers, cleanly measured

25-point calibration, 26-point validation, chin rest, randomised order,
`ridge = "auto"` (CV chose 31.6).

| clicks of online recalibration | held-out mean | p95 |
|---|---|---|
| 0 | 8.22 deg | 16.54 deg |
| 1 | 7.37 | 14.94 |
| 3 | 6.11 | 12.02 |
| 8 | 5.58 | 10.29 |
| 16 | 5.48 | 8.86 |
| 20 | **5.12** | **7.95** |
| **chance** | **7.78** | **11.94** |

**Uncalibrated-by-clicks accuracy is at chance (8.22 vs 7.78).** Online
recalibration improves it monotonically and plateaus around **5 deg mean /
8 deg p95** by 20 clicks.

### Corrections to what runs 1-6 appeared to show

- **`r_x = 0.997` was an artefact.** Honest value on clean data: **0.784**.
  Under raster order, predictions driven by head pose correlated with targets
  ordered by position, which tracked time -- inflating it.
- **"2.42 deg after rescaling" was inflated by the same confound** and by
  fitting 2 parameters on 6 points. It is not a real accuracy figure.
- **Vertical gaze is very weak: `r_y = 0.221`**, slope 0.56. Horizontal carries
  most of what signal exists (`r_x` 0.784, slope 0.89).

### What IS now established

- **Drift is real and, for the first time, measurable.** With position
  decorrelated: r(time, `t_y`) = **+0.854**, r(time, `t_z`) = -0.813, and
  crucially **r(time, error) = +0.565**. The head moves monotonically over a
  ~3 minute session and the error grows with it. That is a clean drift
  measurement, impossible under the old raster design.
- **Online recalibration works directionally** -- 8.22 -> 5.12 deg over 20
  clicks, monotonic. The project's central design bet is supported in
  *direction*, though not to a usable absolute level yet.

### Where this leaves the fork

**On PLAN.md's criteria this is Path C** (error > 3.5 deg): "Do not build on
this. Diagnose first." Even 20 clicks of online recalibration plateau at
~5 deg, and the p95 of 7.95 deg implies a minimum reliable target far larger
than an AAC cell.

The strongest remaining lead is **iris resolution**, and `config.toml` already
names the fix: iris radius is **8.3 px** at the current 1280x720 capture,
against **13.2 px** measured at 1920x1080 on 2026-08-08. Gate 1b moved capture
to 720p for fps. The config comment spells out the untried option:

> If Gate 1c wants sharper irises, the fix is to crop the face ROI from the
> FULL-RES frame while detecting on the small one. Then, and only then, go back
> to 1080p.

That is the next experiment, and it is a real one: it would recover iris pixels
without paying the full 1080p pipeline cost. The near-absent vertical signal
(`r_y` = 0.221) is exactly what too-few iris pixels looks like, since vertical
iris excursion is the smaller of the two and is further cut by eyelid occlusion.

---

## Gate 1c run 5 — SUPERSEDED (confounded by raster order; see run 7)

**Run 5 (chin rest, drift-instrumented) settles it.** The tracker sees gaze
clearly; the fit then squashes its own output toward the screen centre, and
because the centre is exactly what "chance" predicts, an excellently-ordered
prediction scores like a blind one.

Reported validation: **14.41 deg mean / 21.32 deg p95**. Now the diagnosis.

### The evidence, in the order it forced the conclusion

**1. Drift is real, tiny in millimetres, and AMPLIFIED by the fit.** The
instrumentation added this session says the gap between blocks was **5 s**, not
minutes -- yet head pose still moved 2.05 sd in `t_y`. In absolute terms the
chin rest held the head to **~3 mm sd** and it then shifted **~6 mm**. Six mm at
584 mm is ~0.6 deg of geometry, so it cannot produce 14 deg *directly*. But the
fit leans on head-pose features (`t_y` correlated +0.93 with target y in run 2),
so a 6 mm pose change drags the whole mapping with it. **Small in millimetres,
large in degrees.** Neither "drift is the cause" nor "drift is too small to
matter" is correct on its own.

**2. The model ranks the held-out points nearly perfectly.**

| axis | predicted vs true |
|---|---|
| x | **r = +0.992** |
| y | r = +0.802 |

**3. But its output is compressed ~2.5x.** True x spans 153..1344 px; predicted
x spans 847..1317. The predictions are squeezed into the middle of the screen.

**4. Rescaling recovers almost everything.**

| | mean | p95 |
|---|---|---|
| as fitted | 6.66 deg | 12.48 deg |
| after an optimal per-axis rescale | **2.42 deg** | **3.87 deg** |
| chance | 7.84 deg | 12.54 deg |

`r_x = 0.99` holds at *every* ridge value from 1e-6 to 1, so the signal is not
a ridge artefact. What ridge changes is the gain: slope 0.80 at 1e-6 (correct
scale, noisy) through 2.69 at 1e-2 (lowest error, badly compressed) to 174 at
1.0. The fit is trading scale for variance and losing both ways.

**Caveat, stated plainly:** the 2.42 deg figure fits 2 parameters per axis on
6 validation points. It is optimistic and is an *upper bound on how much of the
error is scale rather than noise* -- not a Gate 1c result. The robust part is
`r_x = 0.992`, which needs no fitting.

### What this means

- **Not the camera, the backend, the features, the point count, or head
  motion.** All were ruled out across five sittings; see below.
- **It is the regression.** Ridge penalises the polynomial coefficients, which
  sets the output gain, while the unpenalised bias holds the centre -- so
  regularisation shrinks predictions toward the middle of the screen. With 25
  points against 66 parameters there is no ridge value that is simultaneously
  well-scaled and low-variance.
- **Vertical is genuinely weaker than horizontal** (r 0.80 vs 0.99), which is
  expected: eyelid occlusion and a shorter vertical iris excursion.

### The fix was implemented, and it was only PART of the story

Standardised ridge + CV-selected penalty are now in `calib.py` (`_moments`,
`_solve`, `ridge="auto"`). Evaluated on run 5's real held-out block:

| fit | ridge | mean | p95 | slope x | r_x |
|---|---|---|---|---|---|
| shipping default | 0.001 | 15.22 | 24.20 | 0.59 | 0.644 |
| standardised | 0.1 | 13.68 | 21.29 | 0.79 | 0.944 |
| standardised + auto | 10 (CV) | **12.58** | 18.84 | 0.67 | **0.997** |
| chance | -- | 7.84 | 12.54 | -- | -- |

**Honest verdict: standardising helped, but nowhere near enough.** 15.22 ->
12.58 deg is real and the ordering became near-perfect (r_x 0.644 -> 0.997),
but the result is still worse than chance. The "wrong gain" diagnosis was
correct about the *symptom* and incomplete about the *cause*.

### What is actually going on: drift is an AFFINE error, and it is correctable

`r_x = 0.997` with `slope_x = 0.67` says the mapping is right up to an affine
transform -- the ordering is essentially perfect and the scale/offset is wrong.
That is exactly the shape of error a **6 mm head shift** produces, and run 5
measured that shift directly (`t_y` moved 2.05 sd between blocks, 5 s apart).
Random noise does not look like this; a systematic pose change does.

An affine error needs very few points to correct -- which is precisely what
online recalibration does. Feeding validation points back as confirmed clicks:

| clicks | held-out mean error |
|---|---|
| 0 | 12.58 deg |
| 1 | 8.52 deg |
| 2 | 7.01 deg |
| 3 | **6.18 deg** |
| chance | 7.84 deg |

Monotonic, and it beats chance from two clicks. **This is the project's central
design bet -- that online recalibration is what makes a cheap tracker usable --
and it is now supported by measurement rather than argument.** It is also the
strongest evidence so far that the accuracy-over-time figure PLAN.md wants is
worth producing: the "without" arm really is bad, and clicks really do fix it.

**What is still NOT established:** an absolute accuracy figure. 6.18 deg after
3 clicks is measured on 3 held-out points, and the trend has not been followed
to convergence. Gate 1c still has no number, and none of the above should be
quoted as one.

### Superseded: the original "just standardise it" recommendation

*(Kept for the record -- this was written before the fix was measured. It was
right that the penalty was misallocated, wrong that it was the whole cause.)*

Standardise the features (z-score) before the ridge solve, and choose the
penalty by cross-validation rather than the fixed `ridge = 0.001`. The current
scaling in `features.extract` (`t/100`, `t_z/1000`) is a hand-set approximation
of exactly this, and its own comment says why it matters: without it "the ridge
penalty would fall almost entirely on the eye terms". The measurement above says
that is still happening.

**This is tuning, so it interacts with the one-shot baseline rule** (PLAN.md
Evening - First accuracy number). The judgement call, for the record: a baseline
of "the fit mis-scales its own output" is not the "without online
recalibration" arm -- it is a defect that would make the *with* arm look good
for the wrong reason. Fix the gain first, then record both arms against a
mapping that works. Runs 1-5 are all kept regardless.

**Update after implementing it:** the gain defect was real but secondary. The
dominant term is drift-induced affine error, and the "without recalibration"
arm is *supposed* to capture exactly that. So the baseline is now recordable
honestly -- against the standardised fit, which no longer has the coefficient
-scaling defect confounding it.

---

## Gate 1c runs 1-4 — the road to that conclusion

**Four sittings.** The headline is not an accuracy number, it is a mechanism:
**within a calibration block the tracker is good (2.7 deg); across a few
minutes it collapses (11.6 deg).** That gap is drift, and it is the exact thing
online recalibration exists to fix. See "What run 4 changed" below.

| run | grid | protocol | val mean | val p95 |
|---|---|---|---|---|
| 1 | 9 pt | normal | 16.49 deg | 27.79 deg |
| 2 | 25 pt | normal | 15.21 deg | 19.32 deg |
| 3 | 25 pt | "hold head still" (not achieved) | 8.97 deg | 13.90 deg |
| 4 | 25 pt | **chin rest** | 11.64 deg | 18.65 deg |
| 5 | 25 pt | chin rest + drift instrumentation | 14.41 deg | 21.32 deg |
| -- | -- | **chance (predict centroid)** | **7.84 deg** | **12.53 deg** |

**Read these with run 5's finding above:** the validation column is dominated by
the fit compressing its own output toward the screen centre, which is why every
row sits near chance regardless of protocol. The ordering information is intact
(`r_x = 0.99`); the gain is not.

The validation column is the harness's separate grid, collected minutes after
the calibration block. Chance is computed on that same grid, so it is
like-for-like. **On that measure every run is at or worse than chance** -- but
that is a statement about the *stale* mapping, not about the pipeline.

### What run 4 changed -- the chin rest worked, and that is what proved it

Head translation range across the grid:

| run | tx | ty | tz |
|---|---|---|---|
| 2 normal | 5.6 | 32.9 | 37.9 mm |
| 3 "head still" | 20.4 | 30.3 | 23.3 mm |
| **4 chin rest** | **8.8** | **12.3** | **22.3 mm** |

With the head mechanically fixed the eyes had to do the work, and the gaze
signal strengthened exactly as it should: `lx` vs target x **-0.904** (was
-0.827), `ly` vs target y **+0.807** (was +0.479), and the `ly` feature range
quadrupled, 0.0286 -> 0.1232.

**Better input, worse validation, best-ever training error (1.17 deg).** That
combination is not a head-pose problem and not a capacity problem. It is the
mapping going stale between blocks.

### Leave-one-out on run 4 -- what the pipeline can actually do

LOO holds out points from *within* the calibration block, so it measures the
tracker with a **fresh** mapping:

| model | params | LOO mean | LOO p95 |
|---|---|---|---|
| degree-1, all 10 feats | 11 | **2.73 deg** | 7.75 deg |
| degree-2, iris+yaw+pitch | 28 | 3.36 deg | **6.73 deg** |
| degree-2, all 10 (CURRENT) | 66 | 3.07 deg | 8.37 deg |
| chance | -- | 9.43 deg | 14.43 deg |

**2.73 deg mean is Path B territory** (PLAN.md: fps >= 15 and error 2.0-3.5).
So the hardware, the camera, the backend and the features are all good enough.

Two secondary findings, neither acted on yet:

- **Degree-1 (11 params) beats the current degree-2 (66) on this data.** 66
  parameters against 25 points was always thin. Changing it is tuning, so it
  waits until the baseline arm is recorded.
- The best p95 (6.73) comes from dropping the translation features, consistent
  with them carrying drift rather than gaze.

### So what is the Gate 1c number?

Arguably **run 4 IS the baseline**: 11.64 deg mean / 18.65 deg p95 is what a
fixed mapping with no online recalibration is worth after a few minutes. That
is the "without" arm the whole accuracy-over-time figure needs, and PLAN.md
says it can only be recorded once. It is unflattering because the honest
version of that arm *is* unflattering.

**But do not write it into the fork yet.** The harness does not save the
validation block's feature vectors, so drift cannot be quantified directly --
we infer it from the LOO/validation gap. Fix that first (below), because a
number this consequential should be measured, not inferred.

### Next, in order

1. ~~Save validation features~~ **DONE 2026-08-16.** `bin/calibrate` now
   writes `vX`, `vy`, `t_cal`, `t_val` into the `.npz` and prints a drift table
   at the end of every run. `GazeMapper.save(**extra)` carries them; `load()`
   ignores them, so the model format is unchanged. 6 tests in
   `tests/test_calib_extra.py`, suite now 96.
2. **Re-run with the chin rest.** The drift table now answers the question
   directly instead of by inference. Only the six head-pose features are drift
   indicators -- the iris features *should* differ between blocks, since the
   two grids point at different places, and a gaze feature that did not move
   would mean the tracker was dead.
3. Only then decide degree-1 vs degree-2, and record the baseline properly.

### Ruled OUT, with evidence -- do not re-derive

- **Not too few points.** 9 -> 25 moved validation 16.49 -> 15.21 deg.
- **Not regularisation.** Ridge swept 1e-4..1e3 by LOO; larger is monotonically
  worse, converging to chance.
- **Not extrapolation.** Five of six validation points lie *inside* the
  calibration grid (0.12-0.88), including dead centre; errors are uniform.
- **Not camera or detection.** `bin/facecheck` 10/10 at the same sitting,
  `bin/probe` exit 0.
- **Not the subject failing to fixate.** `lx` correlates **-0.904** with target
  x under the chin rest.
- **Not head motion alone.** The chin rest halved head translation and
  validation still did not improve.

Artifacts: `board_artifacts/cal_2026-08-16_run{1,2,3,4,5}*.npz`, all kept per
CLAUDE.md. Raw calibration points (`aX`, `ay`) are in each, so any re-analysis
below can be redone without another sitting.

### Does this fork the project?

**Not yet, and it is no longer looking like Path C.** With a fresh mapping the
pipeline measures **2.73 deg** (LOO, run 4), which is Path B. What is unresolved
is how fast that mapping goes stale -- a drift question, which is the part of
the project online recalibration was designed for, not a viability question.
Record the drift number properly (see "Next, in order") before writing anything
into the fork.

---

## Stability soak 2026-08-16 — PASSED

The re-run, with the two arms genuinely concurrent. **This is the one that
counts**; the 2026-08-09 attempt below was void.

| criterion | result |
|---|---|
| both arms overlapping | **45 min**, 15:12:50 → 15:57:50 host time |
| inference arm alive | `inf=1` across **39 consecutive** 60 s samples |
| camera errors | `err=0` throughout |
| board reachable | **0** ping failures |
| SoC temperature | 59–61 °C, flat; fell to 56 °C when load ended |
| **new `crash` in `last -x reboot`** | **none** — uptime spans the window |

The inference arm ended by completing its 2700 s, not by dying. Contrast
2026-08-09, where it stopped at 656 s and three crash boots bracketed it.

`soak.done` is absent because the bench arm was stopped deliberately at 18 of 30
runs once the window closed, to free the camera for `bin/facecheck`. The bench
arm logged **0 tracebacks** across those 18 runs.

Evidence: `board_artifacts/soak_watch_2026-08-16.log`,
`board_artifacts/soak.log.2026-08-16`. See `board_artifacts/README.md`.

**What made the difference** was not the board — it was finding that
`config.toml` pointed at `/dev/video0`, which on this boot is the Qualcomm Venus
decoder rather than the C920. See "Camera device path" below.

### Backend re-verified after the camera.py change — 10/10

`bin/facecheck --no-sweep`, subject seated, at `focus_absolute = 30`:

```
score 1.000   detect 0.0 ms  landmark 46.8 ms  total 47.2 ms
iris radius 6.3 px
BACKEND VERIFIED against a real face  (10/10 geometry checks)
```

All ten geometry checks pass with the by-id device path in `config.toml`, so
symlink resolution works end to end on hardware. Focus recommendation came back
**30**, unchanged, so the MEASURED value stands.

### Camera device path — /dev/videoN is not stable

`config.toml` held `/dev/video0`. On the 2026-08-16 boot that is the **Qualcomm
Venus video decoder**; the C920 was on `/dev/video2`. It genuinely was video0 on
2026-08-08 — the codec driver and USB enumeration race for the low numbers.

This is what voided the 2026-08-09 soak, and it is a nasty failure because it is
fast and silent: every `bin/bench` died instantly, so 15 iterations "completed"
in ~20 s and wrote `soak.done = FINISHED`, indistinguishable from a pass.

Fixed: `camera.py` resolves symlinks (`os.path.realpath`) and matches
`/dev/videoN` strictly instead of scraping digits — the old code turned a by-id
name into index **4046920163030**. `config.toml` now uses the stable by-id path.
Covered by `tests/test_camera_device.py`, 5 tests, no hardware. Suite: **90**.

### `gain` tracks room brightness -- probe is a light meter

Chased because `bin/probe` began failing with `BAD gain want=0 got=109` while
the other six controls stuck, contradicting the 2026-08-08 record. Resolved by
experiment the same day:

| room | probe runs | `gain` reads | probe verdict |
|---|---|---|---|
| dim (ambient, ~16:00) | 3 | **109** every time | 1 blocking issue |
| bright | 2 | **0** | `all controls survived stream start`, **exit 0** |

The C920 raises gain on its own in low light **despite `auto_exposure` reading
`1 (Manual Mode)` and `exposure_time_absolute` holding at 156**. Not a
control-ordering bug; `warmup_frames = 8` stands. Not the camera.py change
either -- `realpath` is a no-op on a plain node and six controls share the path.

Idle, the control always accepts the write (`--set-ctrl gain=0` -> reads 0), so
it is the streaming path that raises it.

**Consequences, which matter more than the bug did:**

- `bin/probe` doubles as the **light check**. Run it before any sitting; a
  `BAD gain` is the room being too dark, not a fault.
- Every number in this file was measured at gain 0. Match that or comparisons
  are invalid.
- The "three lighting conditions" item below is now partly predicted: the dim
  arm runs at raised gain, so it measures sensor noise *plus* lighting effects
  on the landmarks. Do not attribute all of the degradation to lighting.

---

## Stability soak 2026-08-09 — DID NOT PASS (superseded)

Not an accuracy measurement, but it gates Gate 1c, so it is recorded here.
The soak's job: prove the board survives 45 min under simultaneous camera +
pipeline + all-core inference load, so a brown-out cannot corrupt the one
baseline calibration that can only ever be recorded once.

| arm | planned | achieved |
|---|---|---|
| `bench` loop ×15 | 15 runs | 15/15, `soak.done` = `FINISHED` |
| all-core inference | 2700 s | **656 s / 22000 invokes, log stops mid-stream** |

**The two arms never overlapped**, so the condition under test was never
created. `soak.log`/`soak.done` last written 03:43:29; `load.log` last written
04:13:45 after 656 s of progress, i.e. it started ~04:02:49 — 19 minutes after
the bench arm had already finished. Back-to-back arms test neither.

**The board then crash-looped.** `last -x reboot` shows boots at 04:12, 04:15
and 04:16 all ending in `crash`, bracketing `load.log`'s final write. The arm
that stresses power is the arm that died, at ~24% of planned duration.

Two cautions on reading this:

- All timestamps are the board's own clock, which is wildly wrong (it booted
  believing it was Aug 10 when the host said Aug 16). *Relative* gaps within one
  boot are still meaningful; absolute times are not.
- **Soak fps is not a bench result.** 14 of the 15 runs sat at p50 ≈ 14.9 fps —
  the no-face path, with `landmark_ms` = 0.0 — against the Gate 1b p50 of 18–25.
  Nobody was seated, by design. Do not quote these as pipeline throughput.

Re-run procedure, with the ordering and mid-run verification that were missing,
is in `RESTART.md` § "The soak test".

---

## Still open

- [x] **Gate 1b** -- done. p50 18-25 fps, p5 14.2 (bar unmeetable, see above)
- [ ] Three lighting conditions: bright, dim, backlit worst case. **Note the dim
      arm runs at raised gain** (see "gain tracks room brightness"), so record
      `gain` alongside the result or the arms are not comparable.
- [ ] **Gate 1c** -- `bin/calibrate`, p95 angular error, implied target size
- [ ] **Baseline calibration saved before any tuning** -- can only be recorded once
- [x] **Stability soak** -- PASSED 2026-08-16 (45 min, both arms overlapping,
      no reboot). The 2026-08-09 attempt was void: camera node had moved.
- [x] **`gain` want=0 got=109** -- RESOLVED 2026-08-16: it is room brightness,
      not a fault. Bright room -> gain 0, probe exits 0. Run `bin/probe` as the
      light check before every sitting.
- [ ] Cause of the unexplained reboot (uptime 25 min, no dmesg USB complaints).
      **Second incident 2026-08-08 17:13:** after the host crash the board came
      back powered (PHY negotiated) but never finished booting -- carrier
      flapped 7x in 2 min, one DHCPDISCOVER, offered .250, no DHCPACK, then
      silent. Two power-shaped incidents now; suspect the 5V/3A supply. Recovery
      procedure in RESTART.md.
      **Still recurring after the hub re-cabling of 2026-08-08 20:05** -- that
      fix is NOT confirmed. Crash-terminated boots since: 8 clustered at
      Aug 8 22:26-22:27, 3 at Aug 9 04:12-04:16 (during the soak), 3 more at
      power-on Aug 16. The board has never recorded a clean shutdown.
- [ ] Can the eMMC be imaged? The whole replication plan depends on it

## 2026-09-19 — rim exposure, and a false annulus worth knowing about

Chasing "why does the rim annulus never form", two things came out that hold
regardless of the glasses.

**Rim detection needs its own exposure.** `[camera] exposure = 156, gain = 0`
is a *gaze* setting: short integration so a saccade does not smear. For rim
pose the target is a 50 mm edge on a slowly-moving head (`detect_every_n = 5`),
and 156/0 left the face at mean 20 — the rim edges were under the noise floor.
Twelve-point sweep of the C920 EV ladder against gain, face-ROI mean:

| exposure | gain 0 | gain 96 | gain 192 |
|---|---|---|---|
| 156  |  21 |  71 | 107 |
| 312  |  43 | 112 | **150** |
| 625  |  62 | 146 | 187 |
| 1250 | 113 | 201 | 228 |

The trap is the bottom-left corner. 1250 reads as a good exposure (mean 113)
and is *worse than useless*: 1250 is 125 ms, the head cannot hold still to
pixel precision that long, and the lens that was cleanly detected at 156
disappears from the candidate list altogether. Brighter and blinder at once.
The fix is **gain, not time** — gain costs a 50 mm rim far less shot noise
than it would cost an 8 px iris. Recorded as `rim_exposure`/`rim_gain` in
`[frame_rig]`.

**The ratio gate alone will accept junk.** At 625/96 a pair fitted
`a = 122.33 / 105.20`, ratio **1.163** against the wanted 1.1364 — inside the
±6 % tolerance, a clean ACCEPT. It was background clutter: arc coverage 0.28
and 0.33, residuals 0.072 and 0.080. A real rim in the same frames sits at
cov 0.94. Ratio says "these two ellipses are concentric and correctly
proportioned", and two sloppy fits satisfy that by accident often enough to
matter, because a bad fit's radius is close to arbitrary.

Fixed: `Ellipse` now carries the `coverage`/`residual` it was fitted with, and
`ring_pair()` refuses a pair whose worse member falls below
`MIN_RING_COVERAGE`. This changes nothing on the `find_rims()` path, which
already gated candidates before grouping — it exists because `ring_pair` is
public and documented as a standalone filter, and called directly it had no
quality floor at all. Enforced only when quality is present, so synthetic
ellipses still pass. Two tests pin both halves; 149 passing.

**Not measured:** the annulus still has not formed on real hardware. The
session's captures turned out to be of ordinary rectangular prescription
glasses, not the round pair — see GLASSES.md on why a non-circular outline
cannot work. The distance ladder (update.md §4.1) is still unrun.

## 2026-09-19 — first rim pose on hardware, and two bugs that were hiding it

Paired run with the marker board held beside the face and the round orange
glasses on, so ground truth and the rim estimate come from the SAME frames.

**The board is an excellent ruler.** 79–100% detection, distance stable to
**±1.0–2.9 mm**. That is the precision the rims have to beat, and it is
measured rather than assumed. `reproj` sits at **1.27–1.47 px**, above the
1 px threshold — most likely the printed board is not at exactly 100% scale.
Measure the 100 mm ruler on the printout; a 3% scale error walks straight
into every distance.

**Bug 1: `close_px = 3` was deleting the rim.** Morphological closing was on
by default to bridge broken outlines. The two edges of a 3 mm rim are ~7 px
apart at 1920, so a 3×3 close *bridges them* — it fuses the ring into one
thick blob whose contour no longer fits an ellipse. Same scene, same frame,
only that line different:

| close_px | candidates surviving cov≥0.40 & res≤0.06 |
|---|---|
| 3 | **0** |
| 0 | 3, including the rim at res 0.044 |

It was deleting the signal it was added to rescue, and silently — the failure
presents as "the rim was not visible". Now defaults to 0. Anything above 0
forfeits annulus mode entirely.

**Bug 2: grayscale cannot see an orange rim on lit skin.** They are close to
isoluminant, so the rim-to-skin boundary barely exists in luminance. The left
lens survived only because it happened to sit against the dark eye socket; the
right lens was **never found in any frame of the session**. Taking the
per-pixel max gradient across B, G, R, a* and b* (`max_gradient()`):

| edge image | survivors | lenses found | pair test |
|---|---|---|---|
| grayscale | 2 | left only | reject |
| max_gradient | 7 | **both** | **ACCEPT** |

This is not the colour thresholding CLAUDE.md rules out, and the distinction
matters: a threshold picks a colour and a cut, so it is tuned at setup and
drifts by lunchtime. Max gradient picks no colour and has no cut — "an edge in
any channel is an edge" is equally true of all five rim colours and of a hall
whose lights change. The ellipse is still found geometrically.

**Also fixed: a square is a perfect ellipse by every gate but residual.** All
four ArUco markers were being reported as flawless rims — `fitEllipse` on a
square contour gives axis_ratio 1.00 and coverage 1.00. Only residual
separates them (markers 0.100–0.106, real rim 0.021–0.044), so `max_residual`
went 0.18 → 0.06. Relevant well beyond the board: a faire is full of screens,
keycaps and picture frames.

**First rim pose on hardware:** pair mode (no annulus) 704.6 ± 14.2 mm against
a board reading of 632.6 mm. Yield is only 5% of frames and the annulus has
still never formed, so this is a proof of life, **not** a measurement. Do not
quote it.

**Still open:** annulus 0% — the inner edge is not resolving even with
max_gradient. Pair yield 5% is far too low. `separation_mm = 71.0` is still a
PLACEHOLDER, and the pair test depends on it, so the ratio gate is currently
being judged against a guess. The single-edge fallback is useless and should
not be trusted at all — it wanders across the room (fit centre std 326 px)
and was measuring a fan and a cardboard box.

### separation_mm measured — 61.5 mm, and the estimate was wrong

The one number update.md flagged as MISSING. Measured across the two **inner**
circles, twice, so the reading checks itself:

| reading | value | relation |
|---|---|---|
| closest inside points | 18 mm | sep − inner_d |
| farthest inside points | 105 mm | sep + inner_d |

→ inner_d = (105 − 18)/2 = **43.5 mm**, sep = **61.5 mm from both readings**.
The implied 43.5 also agrees with the separately calipered inner diameter of
44.0 to 0.5 mm, so three measurements are mutually consistent.

**61.5 is outside the 67–75 mm predicted from the 137 mm frame width** — the
prediction was 15.4% high. The 71.0 placeholder made the pair test hunt for a
separation/radius of 2.84 when the truth is 2.46, so it was scoring every
genuine rim pair as a poor match and could prefer a wrong one. Distance comes
from the radius alone and was never affected.

Sanity: outer span 61.5 + 50.0 = 111.5 mm leaves 12.8 mm per end piece of a
137 mm frame, typical for a chunky costume frame; 71.0 would have left 8 mm.

Still `measured_n = 1`. The batch **spread over ten pairs** is the number that
actually limits accuracy (±0.5 mm → 6.1 mm at 600 mm) and is still unmeasured.

### Rim distance WORKS — 2026-09-19, measured against the marker board

Paired frames, board held beside the face as ground truth, round orange
glasses worn, 1920, exposure 312 / gain 192, at ~390 mm.

| | value |
|---|---|
| board detection | 100%, steady to **±1.4 mm** |
| annulus formed | **100%** (was 0% all session) |
| rim pose produced | 85–92% of frames |
| outer-edge lock | measured/expected radius **p50 = 1.000** |
| paired error (rim − board) | **p50 −0.4 mm**, IQR 14.9 mm |
| with a 5-frame median | p50 −1.8 mm, **std 6.9 mm** |

The bias is essentially zero and the outer edge is being identified, not
guessed — a lock on the inner edge would read 1.136 and a 13.6% scale error.
The 5-frame median is free rather than a fudge: head pose is only sampled
every `detect_every_n = 5` frames anyway.

**Report this as percentiles, and here is why it matters.** Mean ± std says
376.8 ± 37.7 mm and reads like a broken estimator. The sorted radii say
otherwise:

```
81 82 83 83 83 83 84 84 84 84 84 84 84 84 84 85 85 ... 89 89 90 107
p5 83.1   p25 84.5   p50 86.0   p75 88.2   p95 88.9
```

The core is tight to about ±1.2% with roughly 4–8% gross outliers, and the
std is almost entirely those outliers. CLAUDE.md's convention caught a wrong
conclusion here — the mean said "tune the detector", the percentiles said
"reject outliers".

**Independent confirmation of `separation_mm = 61.5`:** distance computed from
the centre separation alone gives 388.1 mm against the board's 390.4 — a
2.3 mm bias, without using the radius at all.

**What made it work,** in order of size. None of these was a tuning change:

1. `close_px = 3` → 0. Closing bridged the ~7–10 px rim gap and destroyed the
   ring it was meant to rescue.
2. `max_gradient()` instead of luminance. An orange rim on lit skin is nearly
   isoluminant; grayscale never found the right lens in any frame.
3. `separation_mm` 71.0 → 61.5 measured. The pair gate was aimed at 2.84 when
   the truth is 2.46.
4. Hough centres instead of `findContours`. The rim outline is present at the
   right size but arrives broken and fused with brow and hair edges, so no
   connected component is ever a ring. Voting does not care about
   connectivity.
5. `ring_radii()` — radial profile, median over 180 angles. This is what
   finally produced an annulus: a gap costs a few angles and the median does
   not move.

**Still open:** the 4–8% outlier frames are not characterised — something else
in the scene occasionally wins the Hough vote. `radius_mm = 25.0` may be ~2%
off (Z from radius sat 13.6 mm low while Z from separation sat 2.3 mm low in
the same frames). No distance ladder yet: this is one distance, ~390 mm, not
the 450–700 mm sweep update.md asks for. Yaw is noisy (±12–16°) and untested
against the board's yaw.

## 2026-09-20 — DISTANCE LADDER (update.md §4.1), glasses vs marker board

Board rested against the **temple arm** so its plane sits level with the
lenses; rim and board measured on the same frames, ~50 frames per rung, 1920,
exposure 312 / gain 192.

| target | board (truth) | rim p50 | error p50 | error IQR | detection |
|---|---|---|---|---|---|
| 450 | 441.3 ± 1.7 | 417.2 | −24.4 | 14.7 | 77% |
| 500 | 492.1 ± 2.9 | 467.7 | −24.6 | 30.4 | 86% |
| 550 | 545.4 ± 4.2 | 528.9 | **−17.2** | **3.7** | **100%** |
| 600 | 599.7 ± 5.3 | 574.3 | −25.1 | 12.1 | 88% |
| 650 | 644.9 ± 2.1 | 641.9 | −3.2 | 5.4 | 89% |
| 700 | 694.2 ± 2.0 | 673.5 | −19.8 | 12.2 | 57% |

**The bias is a fixed plane offset, not a radius error.** This is the question
the ladder exists to answer, and the two hypotheses separate cleanly because
one is constant and the other is proportional:

| model | residual |
|---|---|
| constant offset | **7.7 mm rms** |
| proportional (radius wrong) | 9.6 mm rms |

corr(distance, error) = +0.50 — no clean distance trend. So `radius_mm = 25.0`
is **not** measurably wrong, and the −22.1 mm median is the card sitting behind
the lens plane: the temple arm runs backward from the frame front, so a card
flat against it is ~2 cm behind the lenses. That subtracts out. The earlier
suspicion that `radius_mm` was ~2% high is **not supported** — it came from a
single distance, where a plane offset and a scale error are indistinguishable.

**After subtracting the median bias**, per-rung residual is 8.2 mm rms, max
18.9 mm — and that spread is board *repositioning* between rungs, not the
detector: 650 mm is the outlier at +18.9 and it is also the rung with the best
board stability (±2.1), i.e. a well-held card in a slightly different place.

**Detector precision is the within-rung IQR:** median **12.1 mm**, best
**3.7 mm at 550**, worst 30.4 mm at 500. The 550 rung — 100% detection,
3.7 mm IQR — shows what this method can do when the pose is square and the
card is steady. update.md predicted 2–6 mm for the rim annulus; that is met at
550 and 650 and missed elsewhere.

**Detection falls off at 700 mm (57%)** and the reason is geometric, not
tuning: the annulus gap is 9.1 px at 450 but only **5.9 px at 700**, against a
`MIN_RING_SEPARATION_PX` floor of 4.0. The two rim edges are running out of
pixels. corr(distance, detection) = −0.36. **700 mm is near the working limit
of this rig at 1920**, and going further needs a bigger rim or more pixels,
not a better algorithm.

**Comparison the ladder was built to make:** marker board ±1.7–5.3 mm,
rim annulus 3.7–30.4 mm IQR. The board remains roughly 3× better, as
simulation predicted (~1 mm vs 2–6 mm). The rims are good enough to use and
not good enough to replace the board as the ruler.

**Not done:** the bare-face-mesh column of update.md's table. Backlit and dim
lighting conditions (§4.2) — everything here is one room, lamp-lit. Pose
agreement (§4.3): yaw was noisy at ±12–16° earlier and has still never been
compared against the board's yaw frame by frame.

## 2026-09-20 — YAW: the rims do NOT measure it. Negative result, with a reason.

`bin/yawcheck`, board flat on the forehead so it rotates with the head, 41
paired samples, board yaw −13° to +41°, at ~570 mm.

| quantity | value |
|---|---|
| **gain** (slope of rim yaw vs board yaw) | **0.198** |
| correlation | **0.138** |
| raw error | rms 22.9°, p95 \|e\| 36.5° |
| residual after fitting gain+offset | rms 19.1° |

A gain of 0.198 with a correlation of 0.138 is not a miscalibration — it is
**no signal**. The rim yaw estimate is essentially uncorrelated with real head
rotation. Distance from these same frames is good to single millimetres; yaw
from them is noise.

**Why, quantitatively.** Yaw comes from the depth difference between the rims
(trap c), `sin(yaw) = −(z_r − z_l)/S`, and depth comes from radius, so yaw is
read as a *difference of two radii*. That difference is tiny:

| Z | rim a | da/dz px/mm | Δa at 20° yaw | Δa at 10° |
|---|---|---|---|---|
| 400 | 85.4 | 0.213 | 4.49 px | 2.28 px |
| 550 | 62.1 | 0.113 | 2.37 px | 1.21 px |
| 700 | 48.8 | 0.070 | 1.47 px | 0.74 px |

MEASURED fit noise on a squared-up subject at ~570 mm, where the true
difference is ~0: the two rims fitted **58.5 and 54.3 px — 4.2 px apart**.

So at 570 mm a 20° yaw separates the radii by 2.2 px while the noise is
4.2 px. **Signal-to-noise 0.53 — the signal is below the noise.** For ±5° yaw
the radius pair would have to be good to 0.56 px, about **7× better** than we
achieve. This is not a tuning problem and no filter recovers it.

**This does not contradict trap (c), it adds to it.** The docs reject
eccentricity-derived yaw because it carries a couple of degrees of systematic
perspective bias. True — but the depth-difference path it recommends is
*noise*-limited at this rig's scale, and 2° of bias is far better than 19° of
noise. Worth testing: yaw from the mean axis ratio of the two rims, which are
coplanar and so should agree, averaging down the per-rim noise. Not yet
measured; the axis ratios were not recorded in this run.

**Consequences for the design.** The rims give **distance**, not orientation.
Anything wanting head *rotation* needs the marker board, the face mesh, or an
accepted 2° bias from eccentricity. The gaze mapping's `t_z` feature is fed by
distance and is unaffected.

**Caveats:** 41 samples, 7 of 12 coverage bins, one subject, one distance, one
room. The board range was asymmetric (−13° to +41°), so the fit is not
well balanced about centre. This is enough to rule the method out at this
scale, not enough to characterise it.

## 2026-09-20 — lighting conditions (update.md §4.2), partial

`bin/lighttest`, ~31–32 frames per condition, ~550–670 mm, same subject and
glasses throughout.

| condition | face | halo | halo/face | board | hough | annulus | pose | dist IQR |
|---|---|---|---|---|---|---|---|---|
| frontlit | 128.7 | – | – | 74% | 100% | 100% | 52% | 42.0 |
| backlit (lamp behind, front lights on) | 152.2 | – | – | 100% | 100% | 100% | 72% | 30.0 |
| backlit2 (lamp aimed at camera) | 122.7 | 112.6 | 0.92 | 0% | 100% | 100% | 48% | 154.9 |
| **backlit3 (front lights OFF)** | 91.2 | 110.4 | **1.21** | 100% | 100% | 100% | **84%** | 44.6 |

**Mild backlighting does not hurt — it helped.** At halo/face 1.21, which is
the most backlit condition achieved, rim pose reached **84%**, the best of any
condition measured, with the annulus at 100% throughout. The predicted failure
mode — backlighting kills the inner edge first and collapses the annulus — did
**not** appear at this level. The annulus never dropped below 100% in any
condition.

**Measure the halo, not the frame.** A whole-frame background average dilutes
a bright source behind the head into a lot of dark room: placing a lamp behind
the subject moved whole-frame bg/face from 0.82 to 0.83, i.e. reported no
change while the scene was plainly different. The ring immediately around the
head is what silhouettes a face, and it read 1.21 where the frame read 1.09.

**Face brightness is not the useful control.** Across these runs face mean
spanned 91–152 and pose ranged 48–84% with no ordering between them: the
*worst* pose (48%) came with a well-lit face of 122.7, and the *best* (84%)
with the darkest face at 91.2. Detection tracked seating distance and pair
stability, not illumination. `bin/aim`'s brightness thresholds are therefore a
guide to whether anything is visible at all, not a predictor of detection.

**NOT YET the real test.** halo/face 1.21 is a lamp on a wall at 00:40. A
window in daylight is far harsher — a faire hall with glazing behind the
visitor could easily exceed 3. **Repeat this in the morning with a window
behind the subject**; the sign of the effect is established, the magnitude at
the worst case is not. Also uncontrolled here: distance varied 515–669 mm
between conditions, and the ladder showed distance alone moves pose by tens of
points, so these percentages carry that confound. The backlit2 row is not
usable — the board was out of frame and distance IQR blew out to 154.9 mm.

## 2026-09-21 — Gate 1c bare-faced (update.md §4.4). CONFOUNDED by head drift.

`bin/calibrate --val-points 26`, shuffled (seed 863568333), no glasses, no rig.

| | value |
|---|---|
| calibration points | 9 |
| training error | 2.65° mean, 5.79° p95 *(self-flattery)* |
| **validation, 26 held-out points** | **6.61° mean, 13.60° p95**, worst 14.50° |
| in pixels | **333 px mean, 693 px p95** |
| implied minimum target | 244 mm → a 1×1 grid, i.e. too coarse to use |

**Do not quote the 6.61° as accuracy.** The drift check built into the tool
fired: head **pitch moved 16.1 sd** between the calibration and validation
blocks, with `t_x` at 2.2 sd and `t_y` at 1.4 sd. The gap was only 5 s, so
this is a genuine head movement, not slow drift — the validation grid was
scored against a head the fit never saw. The tool's own verdict: *read the
validation error as DRIFT, not accuracy.*

**The one clean comparison is in pixels**, because it does not depend on the
viewing-distance convention: **333 px here against run 7's 477 px.** Both
convert the same underlying pixel error, so the pipeline really has improved
since run 7 — that part is not confounded by drift *or* by distance.

**`viewing_distance_mm` corrected 584 → 504.** 584 was a stale 23-inch reading
from a different seating position; 504 was measured later and the subject
independently reported "around 500 mm" at this sitting — two estimates
agreeing to 1%. **Every angular error scales directly with this, so 584 was
inflating every degree figure by 16%.** Consequence for the record: run 7's
8.22°/5.12° were computed at 584. *If* that sitting was also at 504 — not
confirmed — its true figures were **9.52° / 5.93°**. Not retroactively
rewritten, but the earlier numbers cannot be compared to this one in degrees
without knowing each sitting's distance. **Measure the distance every sitting.**

**Lighting was poor and is a candidate explanation for part of the error.**
Face detection was 100% (30/30), but brightness on the detected face box was
**40.3** against the 128.7 measured earlier the same evening. A dim iris is a
noisy iris. Recorded here so the run is interpretable rather than discarded.

**Repeat this run** with (a) the head held still between blocks — the two grids
are minutes apart and nothing restrains the head, and (b) the lamp back to the
128.7 arrangement. Until then Gate 1c bare-faced is **not measured**.

## 2026-09-21 — GATE 1c BARE-FACED: 3.27°. This is Path B, not Path C.

`bin/calibrate --val-points 26`, bare-faced, shuffled, 25 calibration points,
ridge chosen by blocked 5-fold CV **from training data only**.

| | value |
|---|---|
| **validation, 26 held-out points** | **3.27° mean, 5.56° p95** |
| in pixels | 164 px mean, 279 px p95 |
| worst single point | 15.73° |
| drift between blocks | max 1.6 sd — clean |
| implied minimum target | 98 mm → 3×1 grid |

Against run 7's 8.22°, and in pixels — which is immune to the
viewing-distance question — **477 px → 164 px, a 2.9× improvement.**

**`PLAN.md` § the Sunday-night fork:** Path B is fps ≥ 15 and error 2.0–3.5°.
fps p50 is 18–25. Error is 3.27°. **That is Path B: build the AAC grid, add
zoom-to-refine for cursor work.** The project had been on Path C ("do not
build on this, diagnose first") since run 7. It is not on Path C any more,
and no hardware changed — the camera, the lens and the backend are the same.

### Two bugs in the fitting, and neither was visible in the training error

**1. `points = 9` was never enough.** The mapping has 66 parameters
(degree-2 poly on 10 features), so a 9-point grid trains on 8 of them. Same
subject, same session, same 26 validation targets:

| calibration points | validation |
|---|---|
| 9 | 8.4–8.5° |
| 25 | **2.34°** |

Now `points = 25` in `config.toml`. It costs ~112 s to collect against ~37 s.

**2. `ridge = "auto"` used leave-one-out CV, which under-regularises here.**
Calibration points are collected over ~112 s, so consecutive samples are
*temporally correlated* — same head pose, same blink state. LOO leaves a
held-out point's own time-neighbours in the training set, so the point is
predicted partly from itself: CV then reports that barely-penalised fits
generalise, and picks a penalty orders of magnitude too small. Measured on one
real 25-point run, validated on 26 separate targets:

| fold structure | ridge chosen | validation |
|---|---|---|
| leave-one-out | 0.215 | 11.97° |
| **blocked 5-fold** | 46.4 | **2.53°** |
| oracle (best possible) | 21.5 | 2.22° |

Same data, same grid, same solver — only the fold structure differs. Blocked
folds land within 0.3° of the oracle. Blocking is the standard remedy for
correlated samples and was chosen for that reason, not fitted to these runs.

**Both failures were invisible from inside.** The overfitted runs reported
training errors of **0.16°** and **0.40°** — the more badly they overfitted,
the better they looked. `auto` picked 100, 10, 1 and 0.1 across four runs of
the same subject at the same task.

### Also corrected: `viewing_distance_mm` 584 → 504

584 was a stale 23-inch reading from a different seating position. Every
angular error scales directly with it, so **584 inflated every degree figure
by 16%**. Degrees from different sittings cannot be compared without each
one's distance — **measure it every sitting**. Pixels are the safe currency.

### Caveats — do not over-read this

One run, one subject, one lighting condition (face-box brightness 55.4, below
the 128.7 measured earlier the same evening). The **worst single point was
15.73°** against a p95 of 5.56°, so there is a tail the mean hides. 3.27° sits
close to the 3.5° Path B/C boundary. **Repeat it** before committing seven
weeks of schedule to it — and repeat it in good light, since a dim iris is a
noisy iris and this run was dim.

## 2026-09-21 — the 66-parameter model was never earning its parameters

Scored on the same 26 held-out targets as the Gate 1c runs above, refitting
the stored feature vectors — no new sitting.

| calibration points | LinearMapper (7 par) | GazeMapper poly2 (66 par) |
|---|---|---|
| 9 | **3.49°** | 8.37° |
| 25 | **3.01°** | 3.27° |

**Linear wins at every point count tried, including 25 where poly2 was
supposed to have enough data.** `LinearMapper` uses six features — both iris
x/y, yaw, pitch — and a bias, against poly2's degree-2 expansion of all ten.
Dropping `roll`, `t_x`, `t_y`, `t_z` and every quadratic term costs nothing
measurable and buys a model that cannot overfit a short grid.

This reframes the Gate 1c result above. The headline 3.27° came from 25 points
plus the blocked-CV fix; **3.49° was available all along from 9 points and a
linear fit**, at a third of the sitting time. The blocked-CV work was still
necessary — it is what makes poly2 safe at 25 points — but the larger lesson
is that poly2 should probably not be the default at all.

**Not yet done:** poly2 is still the spike's default above 16 points, and
`config.toml` still points at it. Changing that is a one-line decision but it
deserves its own fresh run rather than a refit, since every number here comes
from data collected for a different model. The bunny game has already been
switched to linear for any grid it will present (see its `GAZE.md`).

**Caveat:** one subject, one session, two grids. Linear's margin at 25 points
(3.01 vs 3.27) is inside the run-to-run spread seen earlier tonight; its
margin at 9 points (3.49 vs 8.37) is not.

## 2026-09-21 — the PITCH feature sat on the ±π wrapping singularity

Reported from the board: "it was tracking very well, it has problems if you
tilt your head up or down after calibration."

**Measured cause.** `head_pose()` extracted Euler angles straight from
solvePnP's rotation matrix. The canonical face model faces *away* from the
camera, so a head looking at the lens is ~180° rotated, `R[2,2] ≈ −1`, and
`atan2(R[2,1], R[2,2])` lands on the wrap. Real 25-point calibration data:

```
-3.12 -3.12 ... -3.09  |  -1.25 -1.05 +0.82 +1.46 +2.47  |  +2.89 ... +3.13
      14 near −π              5 scattered                     6 near +π
```

**Standard deviation 2.69 rad — 154°** — for a seated head that barely moved.
A single sign flip is a jump of 2π in a feature the linear mapping multiplies
by a coefficient; measured, that moved the cursor **230 px**.

**Fixed** by taking Euler angles *relative* to the nominal facing-the-camera
rotation (`_NOMINAL_T`), so they sit near zero, far from any singularity.
Verified against synthetic poses: −20° → −20.00, 0 → 0.00, +20° → +20.00, with
yaw and roll at zero. Four regression tests, including one that sweeps through
level and asserts no discontinuity — the failure was never a wrong value, it
was a **step** between two nearly identical poses.

**But the wrap was NOT why head tilt breaks tracking**, and it is worth being
clear about that rather than claiming a fix we did not make. Measured on the
real mapping, a 10° tilt moves the cursor only **6 px**. The coefficient on
pitch is tiny.

**The actual mechanism is that nothing compensates.** Tilt the head up while
still looking at the same point and the eyes counter-rotate down: the iris
moves ~3.8 px in the image, and at the measured **139 screen-px per iris-px**
gain that is **~525 px ≈ 10° of gaze error**. The head-pose features exist to
absorb exactly this, and they cannot, because a 9-point calibration is
collected at one head pose and has almost no pose variation to learn the
coefficient from.

**So the pitch fix is necessary but not sufficient.** What follows from it:

| candidate | note |
|---|---|
| vary head pose *during* calibration | gives the pose coefficients something real to fit; costs sitting time |
| detect tilt and prompt a re-calibration | cheap, and the flags for it already exist |
| drop pose features entirely, require a still head | measured: iris-only is 4.65° vs 3.49° at 9 points, so pose IS earning its place at the same pose |

Untested: whether a calibration that deliberately samples two or three head
pitches recovers the compensation. That is the experiment the faire data may
answer for free, since visitors will not hold still.

## 2026-09-22 — first real gaze-study data (bunny game, fire-on-target)

40 throws, 37 valid, one adult subject, calibrated at 529 mm, 9-point grid.

| | value |
|---|---|
| error | p50 5.40°, p95 8.37° — **TRUNCATED, not accuracy** |
| throws outside the 90 px capture radius | **0 of 37** |
| **time to acquire** | p25 5.5 s, **p50 11.3 s**, p75 16.8 s, p95 26.1 s |
| fastest / slowest | 0.3 s / 28.0 s |
| calibration bias | 10.2, −0.8 px (≈0.8°) |
| seating drift during the round | 70 mm |

**The error figures are unusable and the run proves it.** Fire-on-target only
throws once the gaze is within 90 px, and **zero of 37 throws exceeded that** —
p95 of 8.37° sits against the 9° ceiling. The distribution was cut, not
measured. Use `BFF_STUDY_FIRE=dwell` when accuracy is the question.

**The usable number is 11.3 s to acquire — about 5 selections per minute**,
with an enormous spread (0.3–28 s).

**That is pessimistic for the actual application, by a lot.** A bunny is a
~64 px target that MOVES. A talker AAC cell is 640 × 540 px and stationary.
This measures gaze selection under close to the hardest conditions available,
so it is a floor rather than a ceiling — the same number on the 3×2 board is
the one that would decide the design.

**What the 11.3 s is made of**, and which lever is worth pulling:

| lever | effect | cost |
|---|---|---|
| bigger capture radius | fires sooner | truncates the error further |
| shorter hold (0.25 s) | fires sooner | a saccade crossing a bunny triggers it |
| better accuracy | fewer excursions outside the window | the real fix, and the hard one |
| **stationary, larger targets** | **the window stops moving** | none — it is what the product is |

**Calibration quality moves the result more than expected.** The previous
round's bias was 32.8, −23.3 px and it scored p50 8.99°; this round's was
10.2, −0.8 px at p50 5.40°. Same pipeline, same subject, 20 minutes apart.
Whatever the faire protocol ends up being, it needs to detect a bad
calibration and redo it rather than collecting a session on top of one.

**Also validated this run:** the bad-distance guard caught 0 failed solves
(the previous round had one at −509.5 mm), the self-check printed `gaze OK`
before collection, and 93% of throws passed the automatic distraction flags
with no operator input.

## 2026-09-23 — the red/IR lamp: +96% iris contrast, and gain is a saturated meter

The lamp is **16 red LEDs plus one 850 nm IR LED** — a red illuminator, not an
IR array. That matters: red at ~625 nm passes the C920's IR-cut filter freely,
so the filter concern raised for a pure-IR lamp mostly does not apply.

Four conditions, 8 s each, same subject and seat, `bin/irprobe`:

| condition | face mean | **iris contrast** | R/G | detection |
|---|---|---|---|---|
| dark, no lamp | 10.0 | 1.71 | 0.36 | 100% |
| room lights only | 34.2 | 7.70 | 0.42 | 100% |
| dark + lamp | 34.9 | 10.53 | 1.23 | 100% |
| **room + lamp** | **56.3** | **15.11** | 1.09 | 100% |

**The lamp nearly doubles iris contrast on top of room lighting** (7.70 →
15.11, +96%), and it is not merely adding photons: at essentially matched face
brightness (34.9 vs 34.2) it still beats room light by **+37%** on contrast.
That is the mechanism red light should have — it scatters less in the iris,
flattening texture and sharpening the pupil boundary.

**Detection was 100% in every condition, including face mean 10.0.** Face
detection is not the discriminator at this range and should not be used as one.

### Gain is a light meter only BELOW its ceiling

`gain` read **109 in all four conditions** while face brightness varied 5.6×
and iris contrast 8.8×. It is pinned at its maximum and has no headroom to
show a difference. Reading "gain unchanged" as "the lamp did nothing" would
have discarded a lamp that was plainly working — `bin/irprobe` now detects
saturation and says so rather than offering that interpretation.

This sits beside the earlier finding that face brightness does not predict rim
detection. Both are cases of a convenient proxy being trusted past its range.

### What this does NOT establish

**Iris contrast is a proxy, not the result.** Whether a 96% contrast gain
improves *gaze accuracy* is unmeasured. The obvious test — `bin/fixate` with
the lamp on and off — **cannot currently resolve it**: two runs of the SAME
condition gave 153.8 px and 276.9 px, an 80% spread. Any single on-vs-off
comparison would report a confident number in whichever direction the noise
fell.

To measure the accuracy effect, the fixation protocol needs fixing first:
several short fixations rather than one 15 s hold (lag-1 autocorrelation of
0.6–0.74 suggests the subject's own drift dominates a long hold), alternating
conditions, and enough repeats to compare distributions rather than points.

**Also: the room was dim throughout.** Room lights alone put the face at 34.2
where the same condition measured 128.7 four days earlier, and gain was
saturated in all four readings. Every comparison here is between dim
conditions, which is where a lamp has the most room to help. Whether it still
helps in a well-lit hall is not answered by this data.

**Unrelated confound found and fixed:** the CPU governor was `schedutil`, not
`performance`, which had the pipeline at 7.8 Hz against a camera capable of
19.4. Any timing measured before that fix is void.

## 2026-09-23 — the fixation protocol was measuring the subject, not the tracker

`bin/fixate` showed one dot for 15 s and reported the scatter about its single
mean. Two runs of the SAME condition then gave **153.8 px and 276.9 px** — an
80% spread — which made any A/B meaningless.

**The fault was in the statistic.** Lag-1 autocorrelation ran 0.60–0.74, so
the signal was dominated by something slow. Nobody holds a fixation for 15 s:
the eyes creep, the head settles, the chair moves. All of it landed in
"tracker noise". Demonstrated on synthetic data with a known answer:

| | value |
|---|---|
| true jitter | 42 px |
| old whole-run statistic | **169 px** (4× inflated by drift) |
| new per-fixation statistic | **41 px** |

### What the rebuilt protocol does

- **~20 short fixations, not one long hold.** ~1.5 s each, and scatter is
  measured about *that fixation's own mean*, so drift between fixations
  cannot contaminate it.
- **Positions vary** across a grid. A single centre dot measures the tracker
  where it performs best.
- **Settle time is discarded** — the first 0.6 s after a dot moves is a
  saccade and its overshoot, not a fixation.
- **The run is a distribution**, and a bootstrap gives the median a
  confidence interval.
- **The A/B bootstraps the DIFFERENCE**, not two separate CIs. Judging
  overlap between two intervals by eye is a different and weaker test, and it
  is the one people do without noticing.

Verified to both directions on synthetic data: 60 px vs 85 px resolves
(CI [−39.9, −22.8]), and two draws from the same distribution do **not**
(CI [−22.3, +11.8]) — it declines to claim a difference that is only noise.

It also separates two things the old version conflated:

| statistic | what it measures | what should improve it |
|---|---|---|
| per-fixation scatter | steadiness | illumination, iris contrast |
| offset from the dot | accuracy | calibration quality |

**Still required by the design, not optional:** run each condition at least
twice, alternating. One run per condition cannot distinguish a lamp's effect
from the subject getting tired over the session, and the tool now says so when
it sees a single run.

## 2026-09-23 — the red lamp cuts gaze scatter 3.2×. Four runs, alternating.

Rebuilt protocol, four runs in the order on / off / on / off so that a drift
in the subject across the session cannot be mistaken for an effect of the lamp.

| condition | runs (px) | pooled median | 95% CI |
|---|---|---|---|
| **lamp on** | 83.4, 79.3 | **82.5 px (1.65°)** | [69.9, 99.4] |
| lamp off | 170.6, 317.9 | 267.5 px (5.35°) | [191.4, 322.4] |
| **difference** | | **+183.7 px** | **[+105.0, +242.8]** |

The interval excludes zero by a wide margin. **The lamp reduces per-fixation
scatter by about 3.2×**, from 5.35° to 1.65°.

**The alternating order is what makes this trustworthy.** Run 3 (lamp on,
later in the session) came back at 79.3 px against run 1's 83.4 — so the
effect tracks the lamp, not elapsed time. A single on/off pair would have
produced a confident number that fatigue could equally explain.

**A second finding, in the spread rather than the median.** The two `lamp_on`
runs differ by 5%; the two `lamp_off` runs differ by **86%** (170.6 vs 317.9).
Without the lamp the tracker is not merely worse, it is *unpredictable* — and
for a public demo that is the more damaging property.

### What is NOT established: the accuracy effect

Offset-from-target, which is accuracy rather than steadiness:

| condition | offsets (px) |
|---|---|
| lamp on | 235.8, 303.0 |
| lamp off | 551.4, 297.0 |

**The ranges overlap and the effect is not resolved.** One `lamp_off` run was
the worst of the four and one was mid-pack. Accuracy is dominated by
calibration quality, which varies more between sittings than the lamp varies
it — consistent with 2026-09-22, where two calibrations twenty minutes apart
scored 8.99° and 5.40°.

So the honest claim is narrow: **the lamp makes the gaze point steadier, and
the accuracy benefit is unproven.** Steadiness is what a dwell-selection
interface consumes, so this is the useful half.

**Caveats:** one subject, one room, one evening, all four runs at a face
brightness well below the 128.7 seen earlier in the week. The pipeline ran at
7.2 Hz throughout against 18–25 documented, so each 1.5 s fixation yielded
only ~11 samples; both conditions share that handicap, but it makes every
per-fixation scatter noisier than it needs to be and is worth chasing.

## 2026-09-23 — the lamp effect reproduces in the game, on a different instrument

Same game, same subject, consecutive evenings. Not a controlled A/B — the
sessions differ in calibration, day and room state — but it is an independent
measurement of the same claim.

| | Tue 09-22, no lamp | Wed 09-23, LAMP ON | change |
|---|---|---|---|
| valid throws | 37 / 40 (93%) | 38 / 39 (97%) | |
| **fixation scatter p50** | 26.7 px | **15.0 px** | **−44%** |
| **time to acquire p50** | 11.3 s | **8.7 s** | **−23%** |
| selections per minute | 5.3 | **6.9** | +30% |
| error p50 (truncated) | 5.40° | 5.23° | unchanged |

**Two independent instruments now agree.** The controlled four-run A/B on
`bin/fixate` measured scatter falling 3.2× with the lamp; the game — different
code, different task, different night — shows it falling 44% and acquisition
speeding up 23%. Agreement across instruments is worth more than either
result alone, and neither was tuned to produce the other.

The truncated error being unchanged is expected rather than disappointing:
fire-on-target caps error by construction, so it cannot move.

**6.9 selections per minute is still the number to beat**, and it is measured
on a ~64 px target that moves. The AAC cell it is meant to inform is
640×540 px and stationary.

## 2026-10-04 — the red lamp was BLINDING the face detector, and grayscale fixes it

**The lamp this project recommends was costing 24 points of detection, and the
fix is to throw colour away — but only on the stage that was failing, and only
when it has already failed.**

### The problem

The red lamp makes the gaze point 3.2× steadier (2026-09-23) and it is in every
recommendation here. It also floods the face with a single channel. MEASURED
inside the landmark bounding box, 118 frames: **R 62.5 / G 16.0 / B 27.2**.
Green is a quarter of red. The face detector was trained on faces that are not
like that, and it quietly stopped finding them.

**Brightening does not fix it, and that is the whole diagnosis.** On a stashed
frame, the detector was fed the image at ×1, ×2 and ×3.5 brightness and found
nothing at any of them; grayscale found a face immediately. So this is not an
exposure problem that more light or more gain would solve — the image is
bright enough and is simply the wrong colour.

### The A/B, three detector inputs on identical frames

`bin/graycheck`, 20 s per condition, same subject, same seat, minutes apart.
Every frame goes to all three backends, so nothing is confounded by framing or
posture.

| detector input | white light (122 fr) | **red lamp only** (119 fr) |
|---|---|---|
| colour | **116 (95%)** | 90 (76%) |
| gray | 104 (85%) | **118 (99%)** |
| **colour, retry gray on failure** | **116 (95%)** | **118 (99%)** |
| face R/G/B inside the bbox | not measured (see below) | 62.5 / 16.0 / 27.2 |

**Neither pure input is the right default, and that is the finding.** Gray wins
the lamp by +24 points and *loses* white light by −10. A plain swap — which is
what "try the grayscale fix" naturally means — would have traded one failure
for another, and the white-light arm is the only reason that is known.

**Run colour first and retry in gray only on failure.** It cannot lose a frame
colour would have found, and both arms confirm it: 95% where colour got 95%,
99% where colour got 76%. It was also a strict superset of colour on every one
of 18 stashed stills (colour 10, gray 13, **both 15**), which is the property
it was designed around rather than a hoped-for one.

### What it costs

**Nothing when the light is fine.** In the white-light `both` arm the detector
ran 4 times in 122 frames — ROI tracking handled the rest — all 4 were found by
colour, and **the gray retry never executed once**.

**Under the lamp the retry is doing the work:** of 4 detector runs, 1 found by
colour and **3 by the gray retry**. The detector is the stage that loses the
track, and under the lamp it mostly could not recover without gray.

**The worst case is a doubling, and it is in the right place.** On a frame
where nothing is found, so the retry always runs, `detect()` went
**24.0 → 48.7 ms** median (p95 39.1 → 67.3). That is not the ~11 ms the
module's older re-detect comment would suggest — that figure was measured
another way and does not transfer. But it is paid only on frames that returned
nothing, where there was nothing to be late for. The visible effect is that
recovery from a lost track polls at half speed.

The landmark model sees **full colour in every mode**. It was never the stage
that failed. Where both arms found a face the irises sat a median 1.63 px / p95
3.49 px apart (lamp; 1.47 / 2.45 white light) — the entire cost channel, since
gray changes only the crop box, and in the shipped arm it is not even paid.

`LiteRTBackend(detect_input="both")` is now the default.

### A fourth whole-frame statistic read as a face

The first version of `graycheck` printed a centre-of-frame box as "face
region". In the white-light run it reported **R 11.2 / G 19.1 / B 23.4** — in a
run that found the face in 95% of frames. It was measuring the wall.

That is why the white-light row above has no face brightness: the run predates
the fix. It now measures inside the landmark bounding box, and the first run
with the fix returned R 62.5 / G 16.0 / B 27.2 — reproducing the single-frame
diagnosis that started this to within 1.5 counts, which is what says the new
metric is reading what it claims.

**Face brightness has now failed as a proxy for rim detection, gain has failed
as a light meter above its ceiling, frame mean has failed as a camera-settling
signal, and a centre box has failed as a face.** Convenient regions and
convenient scalars keep being trusted past their range in this project.
