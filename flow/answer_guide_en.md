# How to answer

The questions of round 1 are asked in the terminal window, one by one, as soon as a questionnaire is ready. Each answer is written at once into `answer` and `text` of the files described below. Editing the files by hand works too.

1. **In the terminal**: each question shows the question, then what helps to answer it (options, the current value and its status, the bodies or joints it is about, part names and sizes, axes, why it is asked).
   - Type the answer after `answer >` and press Enter, then optionally your own words after `note >` (kept as the evidence).
   - `unknown` when you do not know; `b` goes back one question; `q` stops (answers so far are saved; the same command goes on where it stopped).
   - Numbers may carry a unit: `200mm`, `90deg`, `250g`. The tool turns them into the question's unit and shows the value it keeps.
   - Kinematics (all needed) come first, then dynamics (optional: Enter skips one, or decline them all). At the end a table lists every answer: type a number to answer that question again, Enter to submit.
2. **Files**: `kinematics.json` (up axis, bodies, detachable objects, joints, limits, start positions, what moves, functional spaces) and `dynamics.json` (masses, which joints are driven, maximum force and speed, a default density), both in the questionnaire's folder of the model (`round1`, later `round1_1` and `round1_2`).
   - **Every question in `kinematics.json` needs an answer** (`"unknown"` counts as an answer).
   - **`dynamics.json` is optional.** An empty question is skipped: the value stays open and the model lists it as an assumption.
   - If you edit a file by hand: change only `answer` and `text`, save as UTF-8, and write numbers WITHOUT quotes (`0.2`, `[0, 0.2]`). A quoted number (`"0.2"`, `"[0, 0.2]"`) is text and the tool that applies the answers rejects it.
3. **3D review page**: `review/review.html` in the same folder, opened in a browser. It shows the bodies, the joints (each axis drawn as an arrow toward +axis) and the functional spaces of the current model.
4. **Two fields per question**: `answer` (the value) and `text` (your own words, optional but recommended). `text` is kept in the model as the evidence. For a `text` question, the text is the answer.
5. **What to answer** (see `kind`):
   - `choice`: one of `options`, e.g. `+Z` or `passive` (in the terminal also its number).
   - `confirm`: `yes` or `no`.
   - `number`: one number in `unit`. Lengths in m (120 mm = 0.12), angles in rad (90° = 1.5708), masses in kg, densities in kg/m^3.
   - `numbers`: numbers in the order of `fields`, e.g. lower and upper limits `-0.1 0.2`, or maximum force and speed `2.5 3.0`.
   - Limits and start positions are measured from the CAD pose (0 = as drawn); the question says which way is positive. A start position must lie within the limits.
6. **If you do not know**, answer `unknown`. That is final: the value stays unknown, it is not asked again, and the model lists it as an assumption.
7. `current` is the value the agent has written now and its status (`inferred` = the agent's estimate from the CAD, `pending` = not known). If it is right, answer `yes` to the confirm question.
8. If you answer `passive` for a joint, leave its force and speed question empty. Answers that contradict each other are not applied (for example a body you answered `no` and a mass for that same body).
9. After you submit, the tool asks for one line (what you looked at, how long it took) and the next session applies your answers. At most two short questionnaires (`round1_1`, `round1_2`) may follow, only for answers that could not be applied, answers that contradict each other, or parts the agent changed because of your answers; they are asked in the same window. A questionnaire shows at most 25 questions, the most important first.
10. **Rounds 0 and 2** ask nothing. Type what should change in one or two plain sentences ("make the tray 20 mm wider", "the lid opens the other way"), or press Enter to go on.
