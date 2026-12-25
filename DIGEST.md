# UNO Q gaze spike — portable digest

Self-contained context for a conversation that cannot see this repo (claude.ai
project knowledge, a fresh chat, a collaborator). Everything here is
**measured on hardware** unless marked otherwise. The working docs — CLAUDE.md,
RESULTS.md, RESTART.md, GLASSES.md, PLAN.md — stay in the repo; this is the
subset that travels.

Last updated **2026-12-12** (head pose from the canonical 33-point basis, RESULTS.md §11; 2026-11-30 board stack: arduino-app-cli 0.14.1, Debian 13.8, Mesa 26.1, new sound card — see RESTART.md top); CSI section 2026-11-26; body otherwise 2026-10-04.

## The project in five lines

Eye tracking bolted onto a sip-n-puff assistive device. Arduino UNO Q 4GB
(QRB2210, 4× Cortex-A53, **Adreno 702 GPU, no NPU**), Logitech C920x,
Debian. Deadline **30 Sep 2026**, DigiKey/Arduino Dream Lab contest. A separate
CircuitPython board does breath sensing and **stays the USB HID endpoint** —
the UNO Q is a sensor that streams gaze over UART, so the tracker is a bolt-on
for people who already built the sip-n-puff rather than a rewrite.

## The conclusion this weekend reached

**We are not losing the eye. We are losing the head.**

At the faire a father held his daughter's head still while she used the
tracker and the gaze went steady, no noise. That session scored **2.11 deg
median, p95 5.30, fixation scatter 12.0 px against a faire median of 24** --
**better than any run the developer ever recorded**, on the same camera,
model and fit. Every other measurement agrees:

| | |
|---|---|
| head turn past 20 deg | valid rate **71% -> 5%** |
| head pitch past 20 deg | **72% -> 4%** |
| moved from the calibration distance | 5.30 -> **8.93 deg** |
| error is bias/drift, not jitter | scatter/error **0.22** |
| head pointing (ArUco tag, no inference) | **0 losses in 359 frames** |

A tracker that is bias-dominated, decays with movement, collapses past 20 deg
of rotation and turns excellent when someone holds the head is not short of
iris resolution.

**The fix, suggested by Massimo Banzi at Maker Faire: a carrier board for
this SoC with two CSI ports.** Stereo gives head pose directly instead of
inferring it from a monocular face mesh -- and the face mesh's pose estimate
is exactly what dies past 20 deg, when it is most needed. NoIR sensor
variants also make the **850 nm LED already on our lamp** useful: it is
currently near-dead weight, because the C920 has an IR-cut filter as a colour
webcam should, which is why only the lamp's red 625 nm LEDs do any work.
On a bare sensor, 850 nm gives corneal glints and bright/dark pupil -- and
`iris_contrast` is already the measured predictor of steadiness here.

**The risk is compute and it is unmeasured.** No NPU, and the GPU measured
SLOWER than the CPU (below). One 720p stream alone is 29.9 fps before any
inference, and the landmark model alone costs 46.6 ms. Two streams plus
stereo plus a face mesh almost certainly does not fit. **Measure two
simultaneous captures before buying anything.**

**Cheaper experiment first, and it is now BUILT:** `bin/talker --mode
eyetag` feeds the TAG's position into the gaze mapping in place of the face
mesh's yaw/pitch. A **swap, not an addition** -- same six features, same
seven parameters -- so a win is the head signal and not extra capacity. If
head movement is what breaks gaze, this is most of what the second camera
buys, on hardware already on the desk. **Built 2026-09-30, never yet run
against a real face.**

## Where it stands

**THE FAIRE HAPPENED: Fri 25 + Sat 26 Sep 2026, 125 visitors, 2413 throws.**
(The study itself now lives in [Assistive_Device_Studies](https://github.com/mkadie/Assistive_Device_Studies/blob/main/studies/eye-tracking/README.md).)
The first data from people who are not the developer, and the single most
important thing in this document. All times PT; **the board logs UTC**, and
mixing the two invents a day that does not exist.

| day (PT) | sessions | throws | valid | p50 | p95 | hrs |
|---|---|---|---|---|---|---|
| Fri 25 Sep | 26 | 541 | 51% | 6.06° | 17.41° | 3.3 |
| Sat 26 Sep | 99 | 1872 | 54% | 6.74° | 22.27° | 14.3 |
| **Sun 27 Sep** | **0** | **0** | — | — | — | — |

Pooled over both days: **p50 6.26° / p95 20.60°**, 1478 of 2732 throws valid
(54%), seating p50 495 mm (p5–p95 394–637). **All 136 sessions used
`cal_points = 9`** — the short grid plus the linear model, in the field, all
weekend. That configuration held.

**THE RIG RAN THREE DAYS AND CAPTURED TWO.** The last throw is Sun 00:33 PT
and the last network time sync Sun 01:02; no session carries the frozen
post-failure timestamp, so the game did not run and silently fail to log — it
did not run at all. **A third of the exhibition produced no data and nothing
on the rig said so at the time.** Ship a heartbeat before the next one.

**The per-visitor numbers matter more than the pooled ones** (124 session
summaries): median error per visitor p50 **5.78°** (IQR 4.48–7.02), **87% of
visitors at ≤10°**, 74% at ≤7°, 36% at ≤5° — and **10% (13 visitors) got ZERO
valid throws.** A pooled median over throws is dominated by whoever stayed
longest and cannot show you the person who sat down, got nothing, and left.
Quote the 87% and the 10% together.

**Read that 6.26° against the developer's 3.27° and believe the 6.26.** One
practised subject who knows to hold still is not the population. Two findings
carry more weight than the headline:

- **Accuracy decays with movement away from the calibration distance.**
  Stayed put (≤18 mm): **5.30°** (n=735). Moved: **8.93°** (n=736). Half of
  all visitors moved. Re-calibrate on a shift; do not read this decay as
  tracker noise.
- **The error is bias/drift-dominated, not jitter.** Per-throw fixation
  scatter is 24 px p50 against an error scatter of 88 × 62 px — a ratio of
  **0.22**. So averaging over a dwell will **not** rescue it; the gain has to
  come from calibration, not filtering. This is the opposite of what the
  steadiness work would suggest on its own.

**The auto-flags dropped 43% of throws and moved p50 by only −0.46°.** A
filter eating a third of the data while barely changing the answer is
measuring itself — `head_turned` (538) and `face_lost` (511) dominate.
Believe the exclusion counts as a description of a faire, not of the tracker.

**One row carries a distance of −509.5 mm and is NOT flagged** — the
`bad_distance` guard let a physically impossible seating distance through into
the summary. One row in 1964 changes no conclusion, but a guard that misses a
*negative* distance will miss a merely wrong one, and those do not announce
themselves.

**STILL UNREAD in this data:** learning *within* a session (does a visitor
improve over their 12 throws?), and what separates the 13 visitors who got
nothing from the rest. That second question is the highest-value one left.
The file is `study_data/bff_gaze_study.jsonl`.

**Gate 1c bare-faced: 3.27° mean / 5.56° p95** (26 held-out targets). Against
`PLAN.md`'s fork — Path B is fps ≥ 15 and 2.0–3.5° — that is **Path B: build
the AAC grid, add zoom-to-refine.** It had been Path C ("do not build, diagnose
first") and **no hardware changed**; the gain came entirely from fixing the
fit. fps p50 18–25.

Caveats that matter: one subject, one run, dim light, and the worst single
point was 15.73° against a p95 of 5.56° — there is a tail the mean hides.
3.27° sits close to the 3.5° boundary. Repeat before committing schedule.

## The measured facts, in order of how much they cost to learn

**The 7-parameter linear model beats the 66-parameter degree-2 polynomial at
every point count tested.** Six features — both iris x/y, yaw, pitch — plus a
bias. Scored on 26 held-out targets:

| cal points | linear (7 par) | poly2 (66 par) |
|---|---|---|
| 9 | **3.49°** | 8.37° |
| 25 | **3.01°** | 3.27° |

Dropping roll, t_x, t_y, t_z and every quadratic term costs nothing
measurable. 9 points + linear is within half a degree of a 25-point fit at a
third of the sitting — which is the whole argument for a short grid in a
queue.

**Never judge a calibration by its training error.** The badly overfitted runs
reported training errors of **0.16°** and **0.40°**. The worse they
overfitted, the better they looked.

**Leave-one-out CV under-regularises temporally correlated samples.**
Calibration points collected over ~112 s share a head pose and blink state, so
LOO leaves a held-out point's own time-neighbours in training and it is
predicted partly from itself. Measured on one real run: LOO chose ridge 0.215
→ 11.97°; **blocked 5-fold** chose 46.4 → **2.53°**; oracle 2.22°. Same data,
same grid, same solver. Folds must be **contiguous in collection order** —
strided folds reproduce the failure while looking like k-fold.

**Angular error is meaningless without the viewing distance, and it must be
re-measured every sitting.** A stale 584 mm (should have been 504) inflated
every degree figure by 16% for months. **Prefer pixels when comparing across
sittings.**

**MediaPipe cannot execute on this board.** Its aarch64 wheel uses ARMv8.1 LSE
atomics; the QRB2210 is ARMv8.0 and dies with SIGILL. `import mediapipe`
*succeeds* — the .so loads lazily — so never test availability by importing;
smoke-test in a subprocess, because SIGILL cannot be caught. LiteRT is the
only backend.

**The C920 resets UVC controls at `VIDIOC_STREAMON`, silently.** Open, discard
warmup frames, *then* apply controls, then read them back. It also quantises
exposure to EV stops while streaming (39, 78, 156, 312, 625, 1250) and floors
anything else to the stop below, invisibly.

**720p beats 1080p here** (15.0 → 23.2 fps) and `input_size` should equal the
capture width — both models have fixed input sizes (128 detector, 256
landmark), so downscaling first buys no speed and only discards detail.
**3 threads, not 4**: four starved the MJPEG decode in the capture thread.

## The glasses-rim fiducial: distance yes, orientation no

Round lensless party glasses; the circular rims **are** the fiducial. A circle
projects to an exact ellipse and no other outline does, so every departure
from circular is pose information.

**Distance works.** Against a printed ArUco board in the same frames: 100%
detection and **3.7 mm error IQR at 550 mm**, 12.1 mm median across a
450–700 mm ladder. Bias is a board plane offset, not a radius error — six
rungs separate constant (7.7 mm rms) from proportional (9.6 mm rms).

**700 mm is the working limit**, for a geometric reason: the rim annulus gap
is 9.1 px at 450 mm and 5.9 px at 700 against a 4.0 px floor; detection falls
to 57%. **Seat people at 500–650.**

**Yaw does not work and cannot be tuned into working.** Gain 0.198,
correlation 0.138, rms 22.9° — no signal, from frames whose distance is good
to millimetres. Yaw is read as a *difference of two radii*: at 570 mm a 20°
turn moves them apart by **2.2 px** while measured fit noise is **4.2 px**.
SNR 0.53. ±5° would need 0.56 px, ~7× better than achieved.

Note this contradicted a synthetic model that reported yaw good to 0.435° —
which assumed **0.5 px** of fit noise against a real 4.2 px. The geometry was
right; the noise assumption was optimistic by an order of magnitude.

**So the rims give distance, not orientation**, and they add nothing to a
calibrated gaze mapping — which does not read `t_z` at all.

### Four silent detection bugs, each of which presented as "the rim isn't visible"

1. **Morphological closing destroyed the ring it was meant to rescue.** A 3×3
   close bridges the ~7–10 px rim gap. `close_px=3` → 0 surviving candidates;
   `close_px=0` → 3.
2. **Grayscale cannot see an orange rim on lit skin** — nearly isoluminant.
   The right lens was never found in *any* frame until edges were computed on
   the per-pixel max gradient across B, G, R, a\*, b\*. That is not colour
   thresholding: it picks no colour and has no cut, so it does not drift with
   the room lights.
3. **A square is a perfect ellipse by every test but fit residual.**
   `fitEllipse` on a square gives axis ratio 1.00 and arc coverage 1.00. Real
   rim residual 0.021–0.044, squares 0.100–0.106. A faire is full of squares.
4. **`findContours` cannot deliver a rim from a real face.** The outline is
   present at the right size but arrives broken into arcs *and* fused with
   brow and hair edges, so no connected component is a ring — the best-scoring
   contour in the frame was the **eye**. Hough centres + a radial profile
   (median over 180 angles, so a gap costs a few angles) work.

**Rank candidate pairs by span residual, never by ratio or size error.** Those
are cheap for clutter to fake — a spurious background pair beat the real rims
0.122 to 0.126 and a distance read 353 mm against a true 457.

## Lighting

Mild backlighting **did not hurt** (halo/face 1.21 gave the best pose rate
measured; the annulus never dropped below 100%). **The daylight/window case is
untested** and is the one a faire presents.

**Measure the halo around the head, not the frame average** — a lamp behind
the subject moved whole-frame bg/face from 0.82 to 0.83, i.e. reported
nothing, while the halo read 1.21. **Face brightness does not predict
detection**: face spanned 91–152 while pose ranged 48–84% with no ordering
between them.

**Rim detection needs its own exposure** (312/gain 192) — the gaze setting of
156/0 is short deliberately so a saccade does not smear. The trap: exposure
1250 *reads* as well exposed and is worse than useless, because 125 ms smears
the rim and a lens detected at 156 vanishes entirely. **Brighter and blinder
at once — fix darkness with gain, not time.**

## Rig constants (calipered, 10 pairs, spread ±0.2 mm)

Outer diameter **50.0 mm**, inner **44.0 mm**, rim 3.0 mm, centre-to-centre
separation **61.5 mm**. The separation is *not* the 67–75 mm predicted from
the 137 mm frame width — that estimate was 15.4% high, and the placeholder
built on it made the pair test hunt for the wrong ratio. **Measure it; do not
derive it.**

Camera intrinsics are calibrated (RMS 0.306 px, fx/fy agree to 0.2%). Every
distance is `f × size / pixels`, so an error in `f` is proportional error in
everything — larger than the difference between any two fiducial designs.

## Supplementary red light: 3.2× steadier gaze

**MEASURED 2026-09-23**, four runs alternating on/off/on/off so that a drift in
the subject cannot be mistaken for an effect of the lamp:

| condition | pooled median | 95% CI |
|---|---|---|
| lamp on | **82.5 px (1.65°)** | [69.9, 99.4] |
| lamp off | 267.5 px (5.35°) | [191.4, 322.4] |
| difference | **+183.7 px** | [+105.0, +242.8] |

Run 3 (lamp on, *later* in the session) matched run 1, so the effect tracks
the lamp and not fatigue. **Reproduced independently in the game** — a
different instrument on a different night: fixation scatter −44%, time to
acquire −23%, valid throws 93% → 97%.

The lamp is 16 red LEDs plus one 850 nm IR LED. **Red at ~625 nm passes the
webcam's IR-cut filter freely**, so the filter objection that kills a pure-IR
lamp on a consumer webcam does not apply.

**A second finding sits in the spread.** The two lamp-on runs differ by 5%;
the two lamp-off runs by **86%**. Without the lamp the tracker is not merely
worse, it is *unpredictable* — the more damaging property for a public demo.

**The accuracy benefit is unproven.** Offset-from-target overlapped between
conditions. Accuracy is dominated by calibration quality, which varies more
between sittings than the lamp varies it. The claim is narrow: **steadier,
yes; more accurate, unknown.**

## Measuring steadiness: many short fixations, never one long hold

The first protocol showed one dot for 15 s and reported scatter about its
single mean. Two runs of the SAME condition gave 153.8 and 276.9 px — an 80%
spread — because the subject's own ocular drift was being counted as tracker
noise (lag-1 autocorrelation 0.60–0.74). Nobody holds a fixation for 15 s.

On synthetic data with a known answer of 42 px, the old statistic reported
**169**; the rebuilt one reports **41**.

The fix: ~20 fixations of ~1.5 s at varying screen positions, the first 0.6 s
of each discarded as saccade and overshoot, **scatter measured about each
fixation's own mean**, a bootstrap CI on the median, and an A/B that
bootstraps the **difference** rather than printing two intervals and inviting
a comparison by eye. Alternate conditions; repeat each at least twice.

It also separates two things the first version conflated: **scatter**
(steadiness, which light improves) from **offset** (accuracy, which
calibration improves).

## Proxies trusted past their range — four times now

All four cost real time, and all four look like success:

- **Camera `gain` is a light meter only below its ceiling.** It read 109 in
  all four lighting conditions while face brightness varied 5.6× and iris
  contrast 8.8×. Reading "gain unchanged" as "the lamp did nothing" would have
  discarded a lamp that was plainly working.
- **Face brightness does not predict detection.** Face mean spanned 91–152
  while rim pose ranged 48–84% with no ordering between them.
- **Whole-frame mean cannot see a lamp aimed at a head.** A tag-detection
  trial read 1% / 80% / 80% on the same dark screen and was called "the
  camera settling", citing frame mean barely moving (13.9 → 17.2) as proof
  that light was not the variable. The room lights had been switched on
  mid-trial.

- **A centre-of-frame box is not a face.** `bin/graycheck` printed one as
  "face region" and reported R 11 / G 19 / B 23 in a run that found the face
  in **95%** of frames. It was measuring the wall. Measured inside the
  landmark bounding box instead, the same face read R 62.5 / G 16.0 / B 27.2.

The metric that does predict it is **iris contrast** — the edge the landmark
model actually localises. Room light alone 7.70, room plus lamp 15.11.

## The red lamp was blinding the face detector — fixed 2026-10-04

**The lamp this project recommends had been costing 24 points of face
detection since 2026-09-23.** It floods the face with one channel: R 62.5 /
G 16.0 / B 27.2 inside the landmark bbox. The detector was trained on faces
that are not like that.

**Brightening does not fix it**, which is the diagnosis and not a detail: ×1,
×2 and ×3.5 all found nothing on the same frame while grayscale found a face
instantly. The image is bright enough and is simply the wrong colour.

`bin/graycheck`, three detector inputs on identical frames, 20 s per condition:

| detector input | white light (122 fr) | red lamp only (119 fr) |
|---|---|---|
| colour | **116 (95%)** | 90 (76%) |
| gray | 104 (85%) | **118 (99%)** |
| **colour, retry gray on failure** | **116 (95%)** | **118 (99%)** |

**Gray is a FALLBACK, not a swap, and the control arm is the only reason that
is known.** Gray wins the lamp by +24 points and *loses* white light by 10.
The obvious reading of "use grayscale" trades one failure for another and
looks like a success, because the lamp run is the one you are staring at while
debugging it. Run colour first, retry gray only on failure: it cannot lose a
frame colour would have found, and it was a strict superset of colour on all
18 stashed stills too (10 / 13 / **15**).

**It costs nothing where the light is fine** — in the white-light arm the gray
retry *never executed once*, because ROI tracking meant the detector ran only
4 times in 122 frames. Under the lamp, 3 of 4 re-detections were found **only**
by gray. Worst case, on a frame where nothing is found so the retry always
runs, `detect()` goes 24.0 → 48.7 ms median; paid only on frames that returned
nothing, so recovery from a lost track polls at half speed. The landmark model
keeps full colour in every mode — it was never the stage that failed.

**This may partly explain the faire.** The head-turn cliff was 71% → 5% past
20°, measured with the lamp on. A detector starting from 76% instead of 95%
has far less margin to lose to a turned head, so the cliff may be shallower
than recorded.

## Two CSI ports and two NoIR cameras — both stream at once (measured 2026-11-26)

Both IMX219s run at 60 fps each for 6% CPU, **but only as raw 10-bit Bayer
through two hand-built camss paths** (`bin/csiraw`): libcamera's pipeline
routes both sensors through `csid0` and cannot open the second camera, and
its software ISP costs ~1.2 cores per 720p stream. Measured together: two
sensors at 30 fps + landmark model + 30 fps debayer front-end = 84% CPU,
landmark 38.9 ms p50 (29.6 alone). Unpack with `cv2.resize(INTER_NEAREST)`
(3.5 ms), rows are 2056 bytes. Run sensors at 30 fps: 60 fps of DMA alone
costs the model 9 ms. First sitting (`bin/csiface`, 2 min seated): the project's detector +
landmark model lock **100% on both NoIR cameras**, iris 9 px at ~60 cm, but
only with the sensor at maximum exposure/gain plus ×3.5 software brightening
— the room is dark to it, so the lamp's 850 nm LED is the next experiment.
The gaze talker then ran end to end on it (`bin/talker --camera csi`): 9/9
calibration points, 60 dwell selections, p50 312 px off cell centre —
the same spread the C920 gave, so the noise is the method, not the sensor.
**Geometric head compensation (2026-11-27, `spike/headcomp.py`, `bin/talker
--headcomp`)**: still iris-only calibration, then undo the calibration head
pose and re-apply the live one. Head moving on cue, same protocol: p95 1104 →
790 px, worst 1771 → 967, selections 37 → 62 in 4½ min; p50 unchanged
(347 → 308). Needs this lens's intrinsics (done, 62.1° HFOV) and the
camera-to-screen geometry (measured). A mirrored camera x axis made it WORSE
than no compensation — the sign is now pinned by a test.
Still unmeasured: calipered baseline, pose smoothing. Original notes follow.

### As written 2026-10-04

The hardware the two-camera hypothesis needed. Unknown and all of it
load-bearing: sensor, lens FOV, **baseline (caliper it — a drawing was 15.4%
wrong about the rim separation for months)**, and whether both ports stream at
once.

**The blocker is compute, not capture.** The landmark model is 46.6 ms and 97%
of the pipeline; the ceiling is 20.9 fps with one camera and ~10 with two. The
GPU measured **0.54× the CPU** and there is no NPU. **So do not design for two
landmark runs:** one camera for eyes, one for **tag-only head pose**, which is
cheap and is exactly what the head-movement hypothesis wants from a second
view. That is reasoning, not a measurement — it is the design to measure first.

**Today's grayscale fix is a prerequisite for NoIR, not a coincidence.** An
850 nm image is monochrome, which is precisely the condition that dropped
colour detection to 76%. For an IR feed set `detect_input="gray"` explicitly
rather than paying the fallback's doubled detector on every frame. The red
lamp's one 850 nm LED also starts contributing — the C920's IR-cut filter is
why only its red LEDs do anything today — and IR is invisible to the subject,
which beats a red glow in the face at a faire.

**But NoIR makes the window case worse**, and that case is already the only
untested one. No IR-cut filter means sunlight floods the sensor. Measure it
early.

## Demos

**Bunny Feeding Frenzy** — gaze-aimed arcade game, ~3.5 deg with a 9-point
grid. Seats the player before calibrating.

**T-Rex Talker 3.0** (`bin/talker`) — a 3x2 AAC board: gaze aims, SPACE/ENTER
speaks. Reads the device's real `.menu` files and plays its real recorded
clips. 3x2 because at 504 mm a cell is 640x540 px and 2x the measured error
needs 327 px at the mean, 556 at p95 — 3x2 is comfortable, 4x2 is tight on
both axes. **Status: runs; was "very jumpy" before the lamp.** Cell hysteresis was added
in response and is untested on hardware.

**Measured 2026-09-23 with the lamp on:** fixation scatter 26.7 → 15.0 px,
time to acquire 11.3 → 8.7 s (about 7 selections per minute), valid throws
93% → 97%. The talker's jumpiness was largely the light, and partly a UX
problem — not a reason to change trackers.

**Time to acquire is the usability number**, and 8.7 s is measured on a ~64 px
target that *moves*. A talker AAC cell is 640×540 px and stationary, so that
figure is a floor rather than a ceiling. Measuring it on the 3×2 board is the
test that would actually decide the interface.

## Crash-damaged logs, and the board's stability

**The RTC has no battery, and it fakes the crash log.** Every boot reads
`1970-01-01` from `rtc-pm8xxx`, and systemd then advances the clock to the
last value timesyncd saved — frozen at the board's last networked moment. So
`last -x reboot` prints a row of boots all bearing the *same* timestamp, and
they are not simultaneous crashes: they are N power-ups wearing one frozen
stamp. **Boot times, crash times and durations are fiction whenever the board
has no network**, which at a faire is most of the time. Dated crashes are only
believable when the clock was demonstrably syncing (2026-09-24: two, real).

What survives as evidence: 11 boot records, several logging only ~92 lines
before dying mid-`sysinit.target` with no cause recorded. That is the shape of
a power fault, not a software one — the board asks for 5V @ 3A, and
undervoltage here presents as random instability that reads like a bug.

Two more consequences worth carrying:

- **A crash can splice NUL bytes into an open log.** Line 1633 of the faire
  data came back as 234 NULs spliced in front of an otherwise intact record
  — ext4 had allocated the block but the write never landed. `json.loads`
  died on it and **took all 137 sessions with it**. Stripping the NULs
  recovers that line whole, so nothing was actually lost, but a loader that
  dies on one damaged byte run can cost a whole faire. Skip bad lines and
  **print the count** — a silently shortened dataset is the failure nobody
  questions.
- **The CPU governor reverts to `schedutil` on every boot**, so a crash
  silently voids any timing measured across it.

## The kiosk: every activity must be escapable by mouse alone

Built and running with auto-login. The faire configuration has **no
keyboard**, and on the day every activity was a one-way trip: the talker's
Back cell did nothing, the talker exited only on `q`, and the game only on
ESCAPE. All fixed 2026-09-24.

**The trap worth carrying to any OpenCV kiosk: `cv2.WINDOW_GUI_EXPANDED` is
ZERO.** On a Qt5 build, passing a bare `cv2.WINDOW_NORMAL` to `namedWindow`
therefore selects the *expanded* chrome, and Qt grabs right-click for its own
"Save image" popup — a dialog that blocks the app and needs a keyboard to
dismiss. Pass `WINDOW_NORMAL | WINDOW_GUI_NORMAL`. Nothing raises without it.

**Size a destructive control against the gaze error on purpose.** Gaze p95 is
~164 px, so an exit chip of that order in a screen corner is out of reach of a
visitor's wandering gaze and trivial for an operator's mouse. That asymmetry
is the guard; enlarging it to look friendlier hands the exit to the person in
the chair. Both exits also take a mouse click only — never a dwell — and need
a second click to confirm.

**The game's white face-light border is off.** It predated the lamp, and the
lamp measured 3.2× steadier — far more than a 12 px rim of white could buy.

## Head pointing: an ArUco tag on the glasses

Built 2026-09-30 for the visitors head turn had already excluded. A printed
DICT_4X4_50 tag drives the same 3x2 AAC board through the same dwell.

| | measured |
|---|---|
| detection | **100%**, 7.1 px per cell at 1280x720 |
| lost during use | **0 of 359 frames** |
| calibration | 5 of 5 points, RMS **0.0359 of screen** |
| fps | 17.3 (camera alone 19.0; both BEFORE the buffer fix below) |
| reachable field | **102 px horizontal, 37 px vertical** |

Subject's assessment: **"dead on."**

**No inference at all** -- no face mesh, no LiteRT. Affine 2x3 model, because
head-to-screen is near-linear: six parameters, five points over-determine
them. Ridge would only let the fit chase curvature that is not there.

**The reachable field is WIDE and SHALLOW.** People turn their heads far more
than they nod: 102 px of tag travel horizontally against 37 px vertically for
the whole screen. Against a ~3 px jitter floor that is 11x margin per column
on a 3-wide board but 6x per row on a 2-high one. **A denser head board
should add COLUMNS, not rows.** The suspicion that pointing down tilts the
tag away from the camera was tested and REFUTED -- 100% detection at all nine
targets of a 3x3 map, skew never above 0.04.

**Three traps, each of which reads as "the user's head is unstable":** the
tag on this rig is **id 2**, not the id 0 the spec named; a **dark room**
collects 0 samples and blames the head; and dropping to 960x540 to chase
frame rate costs a third of the detections for 2 fps.

## The silicon: a GPU that loses, an NPU that does not exist

CHECKED 2026-10-03 against Qualcomm's product brief and the board, because
"inference is CPU-bound" had been written down as a hardware fact when it was
a choice.

**There is no NPU.** The brief lists "AI Performance: Hexagon Processor,
Adreno 702" and says inference runs "via CPU and GPU". The Hexagon on this
part is the **always-on sensor/audio DSP** -- no HVX, no HMX, no TOPS figure
-- and on this board it is not exposed to userspace at all: no
`/dev/fastrpc*`, `/dev/adsprpc` or `/dev/cdsprpc`, and no QNN or SNPE
runtime. **There is no driver to fix.**

**The GPU is real and already driven.** Mesa 25.2.6, `a702_sqe.fw` loaded,
**OpenCL 3.0 via rusticl** (device `FD702`, 844 MHz, fp16, **1 compute
unit**) and **Vulkan via turnip**. OpenCV is built with OpenCL and reports
`useOpenCL: True`.

**And it is HALF the speed of the CPU.** SGEMM through OpenCV's OpenCL path:

| | CPU | GPU via rusticl |
|---|---|---|
| N=512 | 6.8 GFLOPS | 3.5 GFLOPS (**0.52x**) |
| N=1024 | 9.9 GFLOPS | 5.3 GFLOPS (**0.54x**) |

The part's theoretical fp32 is of order 200 GFLOPS, so this is almost
certainly **rusticl being untuned on freedreno rather than the silicon** --
but untuned is what is installed, and a benchmark beats a datasheet. The
only GPU path with a real chance is **Vulkan via turnip** (ncnn or MNN),
which bypasses rusticl entirely. Untried.

**The bottleneck is the landmark model, and a synthetic benchmark hid it.**
Timed on random noise, inference looked like 10.7 ms -- because no face is
found in noise, so the landmark stage never runs. With a real face:

| stage | per frame |
|---|---|
| **478-point landmark model** | **46.6 ms** (97% of the pipeline) |
| face detector | 14.4 ms, but runs on 3 frames in 80 (ROI tracking) |
| MJPEG decode | 15.4 ms, on the grabber thread, off the critical path |
| crop / warp / cvtColor | under 2 ms |

**Always benchmark inference on a frame with a face in it.**

**The one real win was one number.** `CAP_PROP_BUFFERSIZE` was 1 "for
latency" and delivered neither:

| buffers | fps | read wait | reads returning instantly |
|---|---|---|---|
| 1 | 19.0 | 63.5 ms | 0% |
| **2** | **29.9** | **32.8 ms** | **0%** |

With one buffer the driver has nowhere to put frame N+1 while we decode N,
drops it, and the next grab waits two full intervals. **It costs no latency
and that is measured** -- 0% of reads returned without waiting at any buffer
count. This lifts the camera-bound paths (head pointing, the game); the eye
pipeline stays near 21 fps because it is landmark-bound.

**Venus, the hardware video decoder, cannot help:** H264/VP9/HEVC only, and
the C920 offers only YUYV and MJPG here.

## Open

1. **Run `--mode eyetag` against a real face.** Built, never tried. The tag's
   position replaces the face mesh's yaw/pitch as the head-pose feature -- a
   swap, not an addition, so a win is the signal and not extra capacity. If
   it works it is most of what a second camera would buy.
2. **The dual-CSI board and two NoIR cameras are HERE.** Record the specs,
   caliper the baseline, confirm both ports stream at once -- and do not
   design for two landmark runs. See the section above.
2a. **Re-run the head-turn sweep with the detector fixed.** The 71% -> 5%
   cliff past 20 deg was measured with the lamp costing the detector 24
   points. That cliff is what explained the 10% who got nothing, and it bears
   on whether a second camera solves the right problem.
3. **Try Vulkan via turnip** (ncnn or MNN) for the landmark model. It is the
   only GPU path left after rusticl measured 0.54x the CPU.
4. **A controlled head-vs-eye A/B** -- same targets, duration, alternating.
5. Repeat Gate 1c in good light; the 3.27 deg run was dim (face 55.4 vs
   128.7) and sits 0.23 deg inside a decision boundary.
6. The window/backlit test. Needs daylight. Still the one condition a faire
   presents and the only one untested.
7. ~~Chase the 7.2 Hz~~ **LARGELY EXPLAINED 2026-10-03.** Two causes, both
   mundane: the CPU governor reverts to `schedutil` on every boot, and
   `CAP_PROP_BUFFERSIZE` was 1, which halved the camera rate. 19.0 -> 29.9
   fps from the buffer alone. What remains is the landmark model's 46.6 ms,
   which is not a mystery, just a cost.
8. Learning *within* a faire session -- does a visitor improve over 12
   throws? And what separates the 13 who got nothing. Highest-value question
   left in the dataset.
9. **Ship a heartbeat.** A third of the exhibition recorded nothing and
   nobody noticed for three days.
10. **Find the crashes** -- and fix the clock first, because without a
   battery-backed RTC you cannot tell when anything happened.
11. Reconcile three claims in the published article against the measurements:
   50-70 cm (measured band is 50-65), a 4x2 grid (the gaze build is 3x2),
   and head tracking dated 27 Sep (built 30 Sep).
12. Make linear the spike's default too; the game already switched.
13. Yaw from the **mean axis ratio** of the two coplanar rims -- the one
   untried rim idea with an argument behind it.
