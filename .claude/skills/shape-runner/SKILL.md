---
name: shape-runner
description: How the SHAPE Isaac Sim runner (3_sim/simulator/isaac_motion.py) works and how it was changed before. Read it before changing the runner of a design.
---

# The runner

`3_sim/simulator/isaac_motion.py` runs one job (`system/isaac/job/job.json`) in Isaac Sim and judges its recording.

- Job: `entries[]` with `urdfs`, `arm` and `holds`, `items`, `solids`, `moves`, `waves`, `attach`, `sets`, `expect`, `apart`, `windows`.
- Mobile: a base moves on the virtual joints `floor_x`, `floor_y` and `floor_yaw` of its module; its wheels are not driven. An arm on it names `arm.mount` = {`urdf`, `link`} and is joined to that link in one articulation.
- Physics: `GRASP` (960 Hz with an arm, friction pads), `REAL` (rates, offsets, attach and blow-up limits), `IDLE` (still stretches skipped).
- Judging: `judge()` writes rows of `drives`, `pressed`, `carries`, `collisions`, `loose` and `blowup`. A row passes, fails, or is an event that the review decides.
- `--selftest` replays the plan without Isaac Sim. `--rejudge TIMELINE JOB` judges a recording again.

# Changing it for a design

- A project's own runner is `<project>/runner/isaac_motion.py`, with its tests in `test_project.py`. The job takes it instead of the shared runner. Later changes of the shared runner are merged into it (`base.py` is the shared runner it was copied from).
- Before the first run, fit it to the design: what the plan moves must move, and what the design should do must be judged.
- After a run, a cause the diagnosis places in the runner is fixed in the project's runner. A cause in the design goes back to its stage and module.
- Never make a check pass by loosening it.
- A fault that every design meets is fixed in the shared runner, with a test in `3_sim/tests/`.

# Changes

- 2026-12-11 (shared runner): an item is not attached to a carrier it is too far from to touch. Why: a lid the arm failed to grip was locked onto its vial from 970 mm away and flew off.
- 2026-12-11 (shared runner): a job cut to windows ends with its last window. Why: the arm frames ran on to the end of the whole plan (26,968 s instead of 1,311 s).
- 2026-12-11 (shared runner): a still stretch that cannot be skipped names the body that still moves. Why: runs were slow without saying what kept them from skipping.
- 2026-12-11 (shared flow): a run that came back is judged again with the current runner when only the runner changed. Why: a fix of the runner made the finished run count for nothing.
- 2026-12-11 (shared runner): an arm with `mount` rides on that link of a mobile base, and its plan is read in the frame of the link. Why: the arm was fixed to the world, so it could not go with its base (Isaac Sim's Robot Assembler joins two robots the same way).
