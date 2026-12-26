> **Unreviewed ADHD slop / Brain Dump post AI assistant pass**

# IR emitter bar: give this project a proper test

2026-12-26. **Proposal. Nothing here is built.** Numbers are marked measured,
simulated or published.

## Where the project stands

This is a good open source project, and it has earned a proper hardware test.
The code, the faire data, the calibration runs and the failures are all public
under MIT, and it runs on Linux on a hobby board. What it lacks is a fair test
of the method commercial trackers rely on: near-IR light and corneal glints
(LED reflections off the eye). Every gaze result so far uses face-mesh irises.

| Tracker | Typical error | Kind of number |
|---|---|---|
| Tobii Eye Tracker 5 | 0.65-0.74 deg | published, two small independent tests |
| Eyeware Beam | 1.5 deg ideal, to 5 deg calibrated | vendor's own claim |
| **This project, head held still** | **2.11 deg** | measured, one faire visitor |
| **This project, lab best** | **3.27 deg** | measured, one subject |
| **This project, faire** | **5.73 deg** | measured, median of 123 visitors with a valid throw |
| **This project with glints, 2 cameras + 3 LEDs** | **0.75 deg** (0.42 to 1.94) | **simulated only** |

The published figures were read from search summaries, not the papers. Check
them before citing. 5.73 is recomputed from the raw throws; RESULTS.md's 5.78
comes from 111 session summaries.

**So today it trails both products. Simulated glint tracking roughly ties Tobii 5
and beats Beam's best claim.** Only hardware can say whether that is real.

## What to build

![Front view of the bar](docs/ir_bar_layout.svg)

Three printed circuit boards: one across the top of the monitor, two hanging
down the sides.

**Emitters**

- 17 test positions: 7 on the top bar, 5 on each side bar.
- Each position has one 850 nm near-IR LED and one red LED (~625 nm), side by
  side. That is 34 channels.
- **Every LED is controlled on its own**: on/off and brightness.
- The side bars must reach the bottom corners of the picture. Bottom corners
  plus top centre was the best 3-LED layout simulated.
- Both side bars are the same board, with a jumper to set its address.

**Cameras**

- Mounts for the 2 IMX219 NoIR cameras are part of the top bar, with several
  mounting positions. Simulated error is flat from 60 to 300 mm spacing
  (0.80 to 0.84 deg), so choose spacing for head-turn coverage and cable length.
- Slotted adapter plates, because the camera module's hole pattern is not
  recorded in this repo.
- A slot in front of each lens for a removable IR-pass filter. Red tests need
  it out.

**Why cameras and LEDs share the boards.** Glint tracking needs to know where
each LED is relative to each camera. Today's tape measurements are good to
about 10 mm, which costs accuracy in simulation (0.75 to 0.90 deg); 2 mm costs
nothing. Fixed holes on a board give that for free. **The sliding side arms do
not**, so they need marked stops or a printed scale, and a lock.

**Arms and mounting**

- Side bars slide outward and downward on locking arms to fit the monitor.
- Target range: the current 15.3 in panel (338 x 190 mm picture) to 27 in
  (about 598 x 336 mm). Expect less accuracy on bigger screens: simulated
  0.82 deg at 15 in, 0.98 at 24, 1.04 at 27.
- **First choice: a VESA plate** (75 and 100 mm patterns) clamped between monitor
  and stand, with an arm over the top.
- **Minimum:** a rigid clamp on the top edge with a rear brace, so nothing moves
  when the monitor is bumped. Any movement after calibration is error.

**Electronics requirements** (parts not chosen)

- Constant-current drive per LED. Brightness by current, or by PWM fast enough
  not to band on a rolling-shutter camera.
- Drivers on each bar, one short cable between bars, one control bus to the UNO Q.
- **Its own power supply.** This board already has suspected power trouble.
- LEDs default off, and turn off if the controller stops talking.
- A hardware current limit that software cannot exceed.
- Read back which LEDs are on, so every recording logs its own lighting.

**Eye safety comes before anyone sits in front of it.** A talker user may face
this all day. As a rough scale, one LED of 100 mW/sr at 600 mm gives about
0.3 W/m2 at the eye, and all 17 near-IR LEDs about 5 W/m2. The commonly quoted
long-exposure corneal limit is 100 W/m2. That is not a safety assessment: check
the real LEDs, the closest distance a face can get, and the retinal limits
against IEC 62471 and CIE 245.

## How to test it

**Step 0, before ordering boards.** Tape three loose 850 nm LEDs in place, record
10 s of a still eye, and measure the jitter of the pupil and glint centres.

| Jitter | What it means |
|---|---|
| under 0.3 px | Tobii-class accuracy is realistic; order boards |
| 0.3 to 0.5 px | go on, but plan on full resolution or averaging frames |
| over 0.5 px | roughly Beam-class; fix optics and light first |

**Step 1, emitters one at a time.** All 34 LEDs in turn, same seat. Log glint
found or not, glint and pupil jitter, exposure and gain.

**Step 2, combinations.** Alternate conditions and repeat each at least twice,
as `bin/fixate` already requires.

| Test | Question |
|---|---|
| all off / red / IR / red + IR | does IR beat the red lamp, already measured 3.2x steadier? |
| top centre only | the one-lamp baseline; worst layout simulated |
| bottom corners + top centre | the simulated best; does it hold up? |
| LEDs next to a camera / far from it | bright pupil or dark pupil? |
| all 17 near-IR | do more glints help when some are lost? |
| with glasses | which positions avoid reflections? Not simulated |
| room light up and down | how far does the pupil shift? Largest simulated error |

**Step 3, the comparison.** Same people, screen, targets and distance: this rig,
Tobii and Beam, 26 held-out points. That replaces the table at the top with
numbers measured the same way.

For near-IR runs set `detect_input="gray"`.

## What the simulation says about placement

Placement matters less than expected: 15 layouts spanned 0.81 to 0.97 deg.
Pupil sharpness and steady light matter more. **That is a reason to build an
adjustable bar, not a reason to skip it**: the simulation leaves out glasses,
eyelashes, blinks and head rotation, which are what placement is likely to
decide. Code and limits: [`sim/glint/`](sim/glint/README.md).

## Still to decide

- Camera module model and hole pattern, and CSI cable length to the top bar.
- LED part numbers, drive current and beam angle, after step 0.
- Whether the bars are single boards or joined sections. Long boards cost more.
- Hardware licence for the board files. NOTICE.md covers software only today.
