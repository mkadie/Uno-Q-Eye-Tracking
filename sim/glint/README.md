> **Unreviewed ADHD slop / Brain Dump post AI assistant pass**

# Glint simulation (2026-12-26)

Monte Carlo of pupil + corneal-glint gaze on this rig's measured geometry
(`config.toml [screen_geometry]`, `camera_intrinsics_csi1.json`). **Simulated,
not measured.** Results and what they mean: [`IR_BAR.md`](../../IR_BAR.md).

- Truth: aspheric cornea, per-person cornea radius, pupil depth and visual-axis
  offset, exact reflected and refracted ray paths, pixel noise, rig-measurement
  error, pupil-centre drift.
- Solver: spherical cornea, person parameters fitted from 9 calibration points.
  `known_RK=True` gives it the person's cornea radius and pupil depth, which is
  faster and used only for comparing layouts with each other.
- **Not modelled:** glasses, eyelashes, blinks, head rotation, motion blur,
  rolling shutter, segmentation bias.

Needs only numpy. Run from this directory:

```
python3 check_sanity.py          # zero noise must give 0.00 deg
python3 sweep_noise.py           # pixel noise and resolution
python3 sweep_layout.py          # 15 LED layouts
python3 sweep_tolerance.py 1 2 3 4   # 1 vs 2 cameras, rig error, light changes
python3 sweep_bar.py             # camera spacing and monitor size
python3 faire_recompute.py ../../study_data/bff_gaze_study.jsonl
```
