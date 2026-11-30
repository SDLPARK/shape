# flow: one runner for the three stages

`run.py` takes a project from a written workflow to simulation assets, one step per call:

```
stage 1  concept   workflow and constraints  ->  module set, system.md, one description per module        (1_concept/)
         plan      an existing device: CAD, video, description  ->  its workflow, operations and motion steps (1_concept/, goal twin)
stage 2  cad       module description        ->  CAD (STEP), bill of materials, requirement-to-part trace  (2_cad/)
stage 3  sim       CAD                       ->  rigid-body package through an interview                   (3_sim/)
         system    all modules               ->  one scene and the workflow as a replay
```

A project either designs a new set-up (`goal` `build`) or turns one the person has into simulation assets (`twin`).
A person who has a module description starts at stage 2. One who has CAD (or photos) of an existing device starts with
the plan: stage 1 then designs nothing, its agent plans the workflow, the operations and the motion steps of every
module from the CAD, a video and a description of the device (below, "The plan of an existing device"), and stage 3
follows. Every stage is one coding
agent (Claude Code or the Codex CLI) with the prompt and context of its stage folder; this folder holds what the
stages share: starting a session, its limits and records, and the state of a project.

## Commands

```
python flow/run.py new <project> [--model opus|sonnet|gpt] [--workflow FILE | --description FILE | --step FILE.. | --photos A B ..]
                                 [--name NAME] [--goal build|twin] [--no-web] [--video FILE] [--view FILE] [--files A B ..] [--step FILE.. --description FILE --photos A B ..]
python flow/run.py <project> input --video FILE | --description FILE | --photos A B .. | --files A B .. | --view FILE   more input for a project that exists
python flow/run.py <project> input M03 --photos A B .. | --description FILE             photos and a description of one module
python flow/run.py <project> status [--json]
python flow/run.py <project> concept            stage 1 (goal twin with a CAD: the plan of the existing device)
python flow/run.py <project> concept --edit FILE     stage 1, a finished concept: the records of requirements the person changed; no agent session
python flow/run.py <project> concept --select K02 | F02=F02-B ..   stage 1: the person takes another combination or other candidates of the chart
python flow/run.py <project> cad [M01]          stage 2 for every module that needs CAD, or for one; a CAD that came as a file is revised from its photos and the video
python flow/run.py <project> cad M01 --fix FILE stage 2: fix chosen cautions, checks and parts of a CAD (one that was accepted is opened again)
python flow/run.py <project> sim [M01]          stage 3: up to the questionnaire with its proposed answers
python flow/run.py <project> cad M01 --restart  the module starts over from its beginning (what was made moves to _old): a CAD that stage 2
                                                draws or revises is made again; a module whose CAD is given starts over at its model
                                                (`sim M01 --restart` is the same command for such a module)
python flow/run.py <project> sim M01 --submit   stage 3: the person has looked at the answers and submits them
python flow/run.py <project> sim M01 --submit --by NAME   the same with no person there: NAME sends them in the person's place
python flow/run.py <project> sim M01 --set FILE stage 3, a finished model: the values the person changed; the tool applies them, no agent session
python flow/run.py <project> sim M01 --rebuild  stage 3, a finished model: the package is built again with the tool as it is now
python flow/run.py <project> sim M01 --reply "..."   stage 3, a finished model: what the simulation showed and what to fix; a correction round, then the package is built again
python flow/run.py <project> concept --confirm | cad M01 --confirm | sim M01 --confirm   a finished stage as it is now: the person looked at it again and accepts it; no step runs
python flow/run.py <project> system             the scene, the workflow replay, the assets bundle and the Isaac job
python flow/run.py <project> system --scenario X01=3 | X01=never   the same batch with another outcome of its repeats, beside the result
python flow/run.py <project> motion --reply "..."   the design's own motion script is written again with the person's change, then the system
                                                    (an experimental add-on: only with SHAPE_MOTION=on)
python flow/run.py <project> isaac --yes|--no   the person's choice: test the finished assets in Isaac Sim, or not
python flow/run.py <project> diagnose           the diagnosis of the Isaac Sim run, made again (it follows a run that left failures by itself)
python flow/run.py <project> diagnose --reply '{"D01.Q1": "..."}' | --dismiss D03 [--note "..."]   the person answers its questions, or sets an entry aside
python flow/run.py <project> pause | resume     hold what runs in the project (an agent session, a package build), and let it go on
```

`--problem KEY` on a change (`--reply`, `--fix`, `--set`, `--select`) says which problem of `system/verification.json`
it is sent for (below, "From a problem back to its stage"). `--diagnosis D01` on a `--reply` says that the words are the
request of that entry of the diagnosis of the run (below, "The diagnosis of a run").

`--goal` defaults to `build` for a workflow or a description and to `twin` for a CAD or photos. `--photos` starts
at stage 2 with pictures of one device the person has and no CAD of: the CAD is drawn from the photos (one module;
a set-up of several devices from photos is not made yet). `--step` takes the CAD of a set-up that exists, one module for
every STEP file: files (the modules are numbered M01, M02 .. in the order given); a folder that holds one STEP file,
with the photos of that module (pictures in the folder or in its `photos/`) and what the person wrote about it
(`description.txt`); or a folder of such folders. A folder named `<id>_<name>` (`M03_press`) keeps that id and name, so
that the description of the set-up can name its modules. Photos beside one CAD are photos of that module
(`modules/<M>/picture/`); beside several they show the set-up (`input/files/`), and `<project> input M03 --photos A B ..`
adds photos of one module later. A CAD that came as a file is taken as it is unless there are photos of its module or a
video of the set-up: then `cad M03` runs round 0 of stage 2 on it (`2_cad/prompts/round0.md`: the agent compares the
photos, and the frames of the video in `video/` of its folder, with the CAD and adds or corrects what the simulation
needs, as Python code that loads the file), and from there the CAD is one of stage 2: the person asks for changes
(`--reply`, `--fix`) and accepts it (`--proceed`). `cad M03 --confirm` takes the file as it is instead, and so does
`sim M03` on a module that was never started; `status` shows the choice as a todo of kind `revise` and as `cad.revise`
of the module. The CADs are revised first: the todos of stage 2 of such a project stand before its plan (`concept`), and the
plan reads every CAD as it stands then. `--video FILE` (with `new`, any entry, or later with
`<project> input --video FILE`) is a video of the device or the work: it is copied to `input/files/` and sampled with
ffmpeg (`ffmpeg` in `paths.json`, else the one on PATH) into frames and contact sheets under `input/video/`
(`frames.json`, `cadtwin.video.v1`: one frame every `every_s` seconds, at most 120 of the whole video, 640 px wide, the
second of each frame; `sheet_NN.jpg`, twelve frames each with their seconds burned in), which the agent reads with its
image tool. Without ffmpeg the video is kept and `frames.json` says so (`note`); `input --video` again makes the frames
once ffmpeg is there. `--description FILE` beside `--step` or `--photos` (or `input --description FILE`) is the person's
written description of the existing device and its run (short sentences, each with its source; "unknown" where no source
gives a value), kept as `input/workflow.md`. The agent sessions of stages
1 and 2 may search the web and open pages (a paper, a data sheet, a product page) unless the project was made with
`--no-web`; what they searched and opened is listed in `logs/<tag>_web.json` of the session's folder. A PDF (a data
sheet, a manual, a paper), which the web tools cannot read, is saved into the session's folder with `tools/fetch.py
<address>` and read there: `work/vendor/<name>.pdf` and its text `<name>.txt` (one block per page, taken out with pypdf,
which the agent's Python environment must have: `uv pip install --python <agent environment> pypdf`; a page that is a
picture gives no text), listed with its address and sha256 in `work/vendor/fetched.json` (`fetched` in project.json: rows `{file, url, from, bytes, sha256, time, text, pages,
pages_in_text, pages_without_text}`, `file` and `text` relative to the session's folder, `text` `null` with a `note`
when no text could be taken out) and as `{"file": <address>}` in the web log. `fetch.py` saves PDF files only (at most 40 MB),
from public http(s) addresses on the usual port, runs nothing, and is in `tools/` only for a session that may use the web.

A call runs the steps it can and stops where the person is needed; `status` says what is needed (`todo`). The
person's input goes in with the same command: `--reply "..."` (a change request, or the answer to the agent's
questions in stage 1), `--proceed` (accept and go on), `--fix FILE` in stage 2 (the cautions and parts the person
chose, `{"items": [{"caution": "K01", "how": "..."}, {"part": "<name>", "how": "..."}, {"check": "motion_overlaps:slide@45", "how": "..."}]}`:
one short session changes only those; `how` may be empty for a caution or a check; a `check` item names a row of
`work/cad_check.json` as `<list>:<id>`, and `logs/fixes.json` says per item whether the check found it again afterwards),
and for the stage 3 questionnaire the `answer` and `text`
fields of `kinematics.json` and `dynamics.json`, written in place and then submitted (`sim --submit`). `--retry` runs
a failed step again. On a finished model `sim M01 --set FILE` takes the values the person changed afterwards,
`{"values": [{"rule": "limits", "joint": "<name>", "answer": [lower, upper], "text": "..."}, {"rule": "mass", "body": "<name>", "answer": 1.2},
{"rule": "motions", "answer": [...the steps...]}]}` (the rules are those of the questionnaire: `limits`, `home`, `effort_velocity`,
`acceleration`, `mass`, `motions`; a value that is already there is asked again so that it can be changed, one question per
joint or body; a row that finds no value of the model stops the command before anything changes; a joint that follows another
has no values of its own): the tool writes a short questionnaire on the final contract (`roundm<k>`), fills
these answers in, applies them and builds the package again; the result before it is kept as `result_before_m<k>` (k is
the next number no log, round folder or kept result of the model has: a stage 3 that started over keeps the results). The
values go in whole or not at all: the tool first applies them to a copy, and when one is refused nothing changes and
the command says which and why. A value a person gave, confirmed or measured is never replaced by one that comes
without the person (`--by NAME`, or a value taken over from a record): that answer is a `conflict`, and the person
changes the value or leaves it. When the values went in and the package could not be built, the decision is recorded
as `failed`, the command fails and names the result kept from before. No agent
session runs, so it takes about as long as the build. With `--json` the last line a command prints is `{"ok": ..., "message": ..., "todo": ..., "stages": {...}}`.
`--by NAME` on any of these says that NAME, not the person, made the decision (an operator script, a test): it is
written into `decisions.jsonl`, and answers sent that way are never counted as looked at by a person.
Changing something afterwards touches only what depends on it. A CAD that was accepted, also one whose stage 3 is
finished, is opened again by `cad M01 --fix FILE` or `cad M01 --reply "..."` (`logs/reopen_f<k>.json`; a finished result
is kept as `result_before_f<k>`); when it is accepted again (`cad M01 --proceed`) the model of stage 3 is taken over
to the CAD as it is now, without a session, when every body, joint and space still finds its parts by name, and
`sim M01` builds the package again; when it does not fit any more, stage 3 of that module starts over (what it had made
moves to `work/stage3_before_fix_<time>`). A fix may change only the record of the CAD and not its file (the range of a
motion, the target of a step in `explain`): `logs/reopen_f<k>.json` keeps what the record said when the CAD was opened
again (`record`), and after `sim M01` has built the package the model takes over the values the record changed, as
`sim --set` would, where it still held what the record said before. These values go in as values of the record
(`answered_by` `document`): one the model holds differently because it was changed in stage 3 stays and is named, and
so does one a person gave. A target that lies outside the limits the model holds is not taken over, and those limits
stay: both are named for the person to settle. The note of the fix is closed (`taken_over`: `took`, `left`, `round`) only once the values are in
the model and the package is built, so a build that fails leaves the take-over to be done again; what was left is
named in the `review` todo of the model. A value of a finished model is changed with `sim M01 --set FILE` (above).
The person's words on a finished model (`sim M01 --reply "..."`: what the simulation showed and what to fix) open a
correction round `c<k>` of stage 3 in the same session (`--correct` of `run_interview.py`): the result before is kept as
`result_before_c<k>`, a further `--reply` goes on in the round while it is open, and when the agent ends it the package is
built again (`correction` in `decisions.jsonl`). A model whose sessions left no record (`logs/session.json`) takes none.
`work/drawn_at.json` of a model keeps the place the concept gave the module when its CAD was drawn: when the person
moves the module in the concept afterwards and keeps its CAD (`--keep`), the system level sets the CAD at the new place
(shifted, and turned about the vertical) and the stage 2 check takes the seats and the envelope back to where the CAD
was drawn, so that it need not be drawn again. Every CAD that stays through a change of the concept is checked again
against the concept as it is now (`work/cad_check.json`: the times of its operations, its components, its seats).

A change request on an accepted concept (`concept --reply "..."`) opens stage 1 again; when it is accepted anew, the
modules whose description changed start their CAD over (the old folder moves to `_old`) and the others go on;
`concept --proceed --keep M01` keeps the CAD of a module whose description changed in a way that does not touch
what is drawn. Accepted without it, the CAD can still be kept afterwards: `concept --keep M01` on the accepted concept
brings back the CAD that acceptance moved aside (`concept/logs/set_aside.json`), as long as the module has started no
new CAD, and checks it against the concept as `--keep` does (`keep` in `decisions.jsonl`); `status` has a to-do `keep`
at the module, the viewer's "Keep the CAD".

### The plan of an existing device (goal `twin`, entry `cad` or `photos`)

The device exists, so nothing is designed; what the simulation needs is the plan: what happens in one run, and how each
module moves. `concept` runs the stage 1 machinery with the prompt `1_concept/prompts/plan_twin.md` (`plan_twin_reply.md`
for a reply): the session's folder `concept/` gets the input (the frames and sheets of the video, the description, the
photos of the modules under `input/photos/<id>/`) and `reference/modules.json`, the modules of the project as the flow
knows them (id, name, folder, CAD file as it stands, photos, what is written about the module in `text/description.txt`,
and for a finished model its box, its moving joints with limits and home,
bodies, seats, functional spaces and the motion sequence it plays today, metres and radians, up = +Z). The agent writes
`design.json` as always, with `plan` (`{"of": "existing", "sources": [...], "assumptions": [...], "open": [...]}`),
the modules with their ids and names as given, `items`, `seats`, `workflow`, `batch`, `operations` each with `basis` and
`evidence` (`[{"kind": "video", "t_s": 12.5 | [75, 77]}, {"kind": "description", "text": "<the sentence>", "ref": "<its
source>"}, {"kind": "photo" | "cad", "file": "..."}, {"kind": "assumption", "text": "..."}]`), and for every module whose
model exists `steps`, the motion sequence stage 3 plays (`[{"joint", "to", "start_s" | "after", "wait_s", "speed",
"operation", "wave", "basis", "evidence", "note"}]`, the fields of a step of `sim --set` rule `motions`). With a video it
reproduces the video; with a description, the description; with the CAD alone it plans by its own judgement and marks
every row with an assumption. It never asks: a plan does not end in `status` `"questions"` (the checker turns questions
into `plan.open`), what no evidence gives is assumed and said so, and the person adds facts with `--description` or
corrects the model after the simulation (`sim M01 --reply`, `--set`). The checker (`1_concept/concept.py`, `plan` set)
leaves out the chart, the links between workflow steps, the description fields for CAD, method, equipment, the placed
components and the overlap of footprints (the modules stand where the CAD has them) and checks the format, the batch, the
arm's ways, the evidence (an operation without evidence fails, one on an assumption alone is `unknown`) and the steps
(their operations belong to the module; with the model there, the joint exists and `to` lies within its limits).
`system.md` carries the sources, the assumptions, the open points, an evidence column and the table of motion steps.
`concept --proceed` accepts the plan: it refuses one that drops, renames or adds a module of the project, writes the
module files (`steps` included; a given CAD is never restarted or redrawn), and puts the planned steps into every finished
model as `sim M01 --set` with rule `motions` would (no session; `result_before_m<k>` kept; a decision `set` with `plan`;
`steps_applied` in the module file says what became of them: `applied`, `failed`, `refused` when the names or targets did
not fit the model, with the words of the refusal in `why`, and `stopped` when the command stopped before the model could
take them; stopped steps, and refused ones once the model was built after the refusal, are tried at the next `sim` of
that module: `status` has a to-do `again` at it, the viewer's Try again). A model finished later takes its planned steps when `sim`
finishes it. The system stage then replays exactly these steps. A project that starts from CAD alone has no model when
the plan is written: the plan names the moving parts as the CAD does, and those steps are refused once the model is
there. `status` then has a to-do at stage 1 (`plan`: the modules, with the reason), `system` does not start while such
steps are left, and a reply to the plan (`concept --reply "..."`) writes `reference/modules.json` anew, so the session
and its checker see the joints of the finished models, and carries the refusals after the person's words; the plan
writes the steps with those joints and waits to be accepted again. `sim M01 --set` sets the steps of one module by hand. For such a project `status` does not skip stage 1, `system` and `isaac`
need the plan accepted, and `sim` may run before it.
When the `sim` command that finishes the last model ends, every model is finished and steps are refused, the flow asks
the plan session for this by itself: once per project, with fixed words and nobody's reply (the prompt
`1_concept/prompts/plan_twin_again.md` and the refusals; only the steps of the modules listed are written again). The
record of replies keeps the fixed words with `by` `flow` and `auto`, the decision is a `reply` by `flow`, and
`concept/logs/plan_again.json` says when it ran, for which modules and what came of it (`written`, `failed` or
`undone`; a session that fails leaves the plan as it was, and nothing is asked a second time, except after `undone`,
below). The plan then waits for the person, who reads it and accepts it or replies; the to-do says that the flow wrote
it (`plan_again`). Nothing is accepted by the flow.
A reply to stage 1 whose session the isolation check flags (it reached something outside its folder) is taken back,
not the stage: `design.json`, its documents and the marks `DONE` and `READY` stand as before the reply, the request
counts as failed, and what the session wrote, its records, its cost and the flag stay in `concept/logs`
(`design_not_accepted_reply_<n>.json`, `READY_of_reply_<n>`, `CONTAMINATED_reply_<n>.json` with `taken_back`: when,
and by whom). The person can send the
reply again; the session is then told that its last turn was not kept. When the reply was the flow's own, it is asked
once more (`undone`, `tries` in `plan_again.json`) and not a third time. `concept --retry` does the same for a stage 1
that such a reply left failed, and starts the stage over only when its first session was the one flagged.
A session that goes on is told the Python interpreter of the run again, in the first line of its prompt, whenever the
record of its last turn does not show it (`python` in `logs/<tag>_run.json`): the first prompt of a session names it,
and a session must not go on with a path from another environment.

Before stage 3 of a module whose CAD is given and not revised in stage 2, the gate: `sim M01` (or `cad M01`, when there
is nothing to revise the CAD from) runs the geometry check of the CAD
(`2_cad/check_cad.py`, into `work/cad_check.json`) and one review session (`review.py`, the project's model, read-only, at
most its cap) that judges whether the CAD is complete and free of problems (every part present, no interference, the
moving parts identifiable: row `G0`, beside the problems the check found). The verdict is kept in `work/cad_gate.json`
(`{time, cad, step, check, problems, reviewed, review, verdict, reasons}`) for that version of the STEP file and shown as
`cad.gate` of the module in project.json. A CAD that fails stops `sim` with a todo of kind `checks` for the person: fix the
CAD file (the gate runs again), or accept it as it is (`cad M01 --confirm`, an acceptance that stands for that version).
Without a review (switched off, or no answer) the rule alone decides.

After `isaac --yes` has brought a result back, `flow/compare.py` sets the simulation against the real device when the
project has a video or a description: for every operation of the batch, frames of the simulation video
(`system/isaac/results/system.mp4`; the runner writes it when it is given `--ffmpeg`, and renders no frames with `--no-video`) at the times `system/workflow.json` gives the
operation (in the video these lie later by the rest the runner records before the plan begins, `sim_lead_s`), over the frames of the real video at the seconds the plan's evidence names, as one contact sheet
`system/isaac/compare/<operation>.jpg`; a review session judges several operations at a time (yes, no, cannot_tell, with
the reason). `system/isaac/compare.json` (`cadtwin.compare.v1`: `{of, applicable, note, sim_video, sim_lead_s, real_video, description,
operations: [{id, text, verdict, reason, sheet, sim_t_s, real_t_s, evidence}], counts, cost_usd, records}`) keeps it,
`state.json` of the run carries `compare` (`{file, summary, counts, applicable}`) and `isaac` prints the one line. Without
a video and a description, or without a simulation video or ffmpeg, it says why it is not applicable.

### The diagnosis of a run

The report of a run says what failed, and the verification follows every failure through the identifiers to a stage
(`problems`, below). Neither says what happened in the run, or why. After a run that left failures, `flow/diagnose.py`
starts one diagnosis session (a new session of the project's model, read-only with its image tool, at most 5 USD, no
time limit; once per report, not while `SHAPE_REVIEW=off`). Its findings are the problems the run found and the
operations `compare.json` says the simulation does not reproduce. For each the session is given
(`system/diagnosis/<version of the system the run was made from>/evidence.json`): the measured rows of the report, its
rows of the batch and their operations with the evidence of the plan, what the model says of the joints and bodies in
it and what it assumed, the trace, and frames of the simulation video: the start of its row of the batch, the moments
the rows of the run name, the end of the row, with frames of the real video below them (the seconds the plan took the
operation from, and on to where the next operation begins, as a step lasts on the device until then), as single
frames and one contact sheet (`frames/`); the whole simulation video is there as contact sheets (`run_video/`).
Without a simulation video or ffmpeg there are no frames and the diagnosis says so. For an existing device (goal
`twin`) the description, the frames of its video and the photos are named as the reference.

When the runner's record of every frame lies in the results (`system/isaac/results/system_timeline.json`; it is large,
and the session cannot read it), a finding also holds how the things in it moved (`motion`): the joints it names and
those that move the bodies it names (how far each stands from where the run began, along or about its axis), those
bodies, the body each seat of its rows is on, the loose parts and the items (where each is, how far it moved and
tilted), each at the moments of the frames and where it stood farthest from its place in between. An item also says
how far it is from where the plan has it (`off_plan_mm`, `off_plan_tilt_deg`, `plan_on`): the tracks of the replay say
on what the item rides from when (a body, a link of the arm, another item, or the world) and where it is then, and
that place is carried along as the carrier moves in the run. Every second is a second of the report: the recording of
the run begins before the plan, as the runner lets the scene rest first (`run.lead_s`, from the frame record or the
runner's report), so the frame record is read that much earlier and a frame of the video is taken that much later. In the file, what
several findings share stands once: `rows` (of the batch), `operations` and `modules` (the records of each module,
what its model left open or assumed, the joints and bodies named, and `cad_given` when its CAD is the person's).

`diagnosis.json` (`cadtwin.diagnosis.v1`) holds one entry per cause:

```
{"schema": "cadtwin.diagnosis.v1", "time": "...", "of": {"system": V, "report": V}, "model": "...", "cost_usd": 0.0, "error": null,
 "session": "session_1.json", "note": null, "evidence": "evidence.json",
 "entries": [{"id": "D01", "title": "...", "findings": ["PB01", "CMP:O07"], "problems": ["<key of PB01>"],
              "what": {"text": "...", "rows": [16], "operations": ["O14"], "modules": ["M05"], "frames": ["<path>"], "sheets": ["<path>"]},
              "reference": {"text": "...", "differs": "..."} | null,
              "cause": {"origin": "design" | "tool" | "unknown", "stage": "requirements" | "concept" | "plan" | "cad" | "sim" | null,
                        "module": "M05" | null, "tool": "runner" | "physics" | "planner" | "build" | "other" | null,
                        "certainty": "confirmed" | "candidate", "why": "...", "evidence": [{"file": "<path>", "says": "..."}]},
              "request": {"stage": "concept" | "cad" | "sim", "module": "M05" | null, "args": ["--reply"], "text": "..."} | null,
              "no_request": null | "<why nothing is sent>",
              "questions": [{"id": "D01.Q1", "text": "...", "why": "..."}],
              "trace": [{"problem": "PB01", "stage": "cad", "module": "M05", "agrees": true}]}],
 "tools": ["D02"], "questions": 1, "answers": ["D01.Q1"]}
```

What the session answers is taken by rule. A finding belongs to exactly one entry: the first that names it, and one the
answer leaves out gets an entry of its own marked `not_diagnosed`. A cause is `confirmed` only when the answer names a
file of the project that shows it; otherwise it is a `candidate`, and its request says so first. A cause in the tools
(the runner, the physics of the simulator, the planner of the arm, the build of a model's collision pieces) never has a request: `tools` lists these entries
apart. A request goes to the command of its stage (`requirements`, `concept` and `plan` to `concept`; `cad` to `cad M`,
or to `sim M` when the CAD of the module is given, as stage 2 takes no change for it; `sim` to `sim M`) and ends with
the sentence every change request of the flow ends with; a module the design does not have gets none. `trace` says
whether the rule of the verification had named the same stage.

Nothing in the diagnosis is a decision. The person sends a request as drafted or changed (`<stage> --reply "..."
--diagnosis D01 --problem KEY`; `decisions.jsonl` keeps `"diagnosis": {"of": V, "entries": {"D01": "as_drafted" |
"edited"}}`, `as_drafted` when the request is in the words word for word, and `"answers": true` when the person's
answers ride along), answers its questions (`diagnose --reply`, kept in `answers.json` with who gave them; action
`diagnosis_answer`) or sets an entry aside (`diagnose --dismiss`, action `diagnosis_dismiss`). `diagnose` makes the
diagnosis again, with the answers; the one before stays in the folder as `diagnosis_<n>.json`, and every session keeps
its prompt and its answer in `session_<n>.json`. `stages.system.isaac.diagnosis` in project.json names the diagnosis
of the run that lies in the project and says whether it is of the report as it is now (`current`).

`concept --edit FILE` changes the records of requirements without a session: `{"requirements": [{"id": "R03", "accept":
"...", "verify": {...}, "rationale": "..."}]}`, only the fields that change. A requirement of the request takes `source`,
`parent`, `rationale`, `assumptions`, `accept`, `verify` (the whole object) and `binding`; one a module needs for it
(`M01-R02`) takes `rationale`, `accept` and `verify`. The statement, the level and the limit are not changed this way:
the design must follow those, so they go through `--reply`. The tool checks the design, raises the version of every
requirement that changed (`rev`, `history`, with who changed what), writes the pages again and keeps the design as it
was in `logs/design_before_edit_<n>.json`. The descriptions the CAD is drawn from do not carry these records, so no CAD
starts over; a result that was made for a requirement whose statement or plan changed is marked for another verification
(`requirements` of project.json), and `system` judges it again.

`concept --select` is the person's choice in the chart of candidates (below): the id of a combination, or pairs
`FUNCTION=CANDIDATE` laid over the recommended combination. It runs a concept session like `--reply`: the session
examines the combination when it is not in the chart yet, and designs it unless the examination finds a conflict or a
candidate that does not meet a must requirement, in which case the design stays and `selection.confirm` says what
speaks against the choice. Choosing a candidate that changes the request is the person's agreement to that change.
The decision is recorded as `select` with the candidates asked for.

## A project folder

```
<project>/
  project.json                 index and state (below); rewritten by every command
  input/workflow.md            the request: the workflow, the space, the budget, the power, environment and safety (a twin: the description of the device)
  input/files/                 optional attachments (a sketch or a photo of the space, the video)
  input/video/                 the frames and contact sheets of the video, frames.json (made by flow/video.py)
  concept/                     stage 1 (a twin: the plan; reference/modules.json lists the modules and their models)
    design.json                the one state of the concept: requirements, modules, links, layout, checks
    system.md                  written from design.json: the whole system on one page
    descriptions/M01_<name>.txt   written from design.json: one module, the input of stage 2
    logs/
  modules/M01_<name>/          one folder per module that needs CAD (a module folder of run_interview.py)
    text/description.txt       the description of stage 1, or the person's own
    <model>/round0/            stage 2: review page of the CAD
    <model>/<name>_revised.step, bom.csv, work/trace.json
    <model>/round1, round1_1, round2/   stage 3: questionnaires and review pages
    <model>/result/package/    stage 3: URDF files, meshes, scene.json, report.json, the review page
    <model>/result/review_record.json   stage 3: what was proposed, what the person looked at and changed
    <model>/result/open_values.json     stage 3: every value of the model that no person confirmed
    <model>/work/cad_gate.json          a given CAD: the verdict of the gate before stage 3 (with work/cad_check.json)
  decisions.jsonl              every accept, reply, fix and submit, with who made it
  links.json                   every requirement through the stages: its function, its structure, its behaviour
  system/
    scene.json                 the space, the modules placed in it, the items on their seats and the checks
    workflow.json              one batch, row by row: the joints of the modules, the arm, and where every item is
    verification.json          every requirement against what was checked for it, and who accepted each stage
    assets.zip                 the packages of all modules with the scene, the workflow and the verification
    arm/<id>_review_data.js    the robot arm of a module for the viewer
    isaac/job/                 the job for Isaac Sim; isaac/results/ is where its output comes back
    isaac/state.json, report.json, workflow.mp4   the person's choice, and what the run showed
    isaac/compare.json, compare/<operation>.jpg   the simulation against the real video or description, operation by operation
    _isaac_old/<version>/      an earlier run, set aside when the next one started (with ran_on/: its scene, workflow, verification)
    motion/                    the design's own motion script (motion.py) with its input, output and sessions; deleted when the
                               concept is accepted again
```

Ids connect the stages and are never renumbered: a requirement `R01`, a module `M01`, a requirement of one module
`M01-R01`, a part `P01` of a module, then the bodies and joints of its contract by name.

### project.json (`cadtwin.project.v3`)

```
{"schema": "cadtwin.project.v3", "name": "...", "model": "gpt", "entry": "workflow" | "description" | "cad" | "photos",
 "goal": "build" | "twin", "web": true,
 "created": "...", "updated": "...", "code": {"commit": "...", "tool_sha256": "..."},
 "input": {"workflow": "input/workflow.md", "files": [], "version": V,
           "video": {"file": "input/files/x.mp4", "frames": "input/video/frames.json", "count": 109, "sheets": 10, "note": null} | null},
 "stages": {"concept": {"status": S, "design": "concept/design.json", "system": "concept/system.md",
                        "log": "concept/logs/run.log", "seconds": 0, "cost_usd": null,
                        "fetched": "concept/work/vendor/fetched.json" | null,
                        "infeasible": "<one line: why no design is proposed>" | null,
                        "version": V, "from": {"input": V}, "stale": false, "verdict": VERDICT},
            "cad": {"status": S, "seconds": 0, "cost_usd": null, "verdict": VERDICT},
            "sim": {"status": S, "seconds": 0, "cost_usd": null, "verdict": VERDICT},
            "system": {"status": S, "scene": "system/scene.json", "workflow": "system/workflow.json", "video": null,
                       "assets": "system/assets.zip" | null, "verification": "system/verification.json" | null, "verdict": VERDICT,
                       "version": V, "from": {"concept": V, "cad": V, "sim": V, "tools": V}, "stale": false,
                       "scenarios": [{"tag": "X01=3", "workflow": "system/scenarios/X01=3.json"}],
                       "isaac": {"status": "idle" | "running" | "done" | "failed" | "declined" | "unavailable",
                                 "video": "system/isaac/workflow.mp4" | null, "report": "system/isaac/report.json" | null,
                                 "note": "<one line>", "version": V, "from": {"system": V}, "stale": false,
                                 "diagnosis": null | {"file": "system/diagnosis/<V>/diagnosis.json", "time": "...", "of": {"system": V, "report": V},
                                                      "current": true, "entries": 0, "requests": 0, "tools": 0, "questions": 0, "cost_usd": 0.0, "error": null}}}},
 "modules": [{"id": "M01", "name": "powder_doser", "kind": "new" | "existing" | "manual", "needs_cad": true,
              "role": "process" | "carrier" | "utility", "static": false,
              "folder": "modules/M01_powder_doser", "description": "modules/M01_powder_doser/text/description.txt",
              "description_version": V,
              "cad": {"status": S, "step": "...", "bom": "...", "trace": "...", "check": ".../work/cad_check.json",
                      "parts": ".../work/parts_data.js" | null, "fetched": ".../work/vendor/fetched.json" | null,
                      "review": ".../round0/review/review.html", "log": "...", "seconds": 0, "cost_usd": null,
                      "stopped": null | "turns" | "cost" | "usage" | "stop" (the session that draws it stopped at this limit, or was cut off: todo `resume`),
                      "said": ["..."] (only while the status is "failed", also under "sim": the last lines of the module's log),
                      "cautions": {"unreviewed": 0, "resolved": 0, "needs_check": 0} | null,
                      "fix_log": ".../logs/fixes.json" | null, "verdict": VERDICT,
                      "gate": {"verdict": "pass" | "fail", "reviewed": true, "accepted": false, "file": ".../work/cad_gate.json", "review": "review/..."} | null
                              (a given CAD: the gate before stage 3),
                      "revise": {"photos": ["modules/M03_press/picture/a.jpg"], "video": true} | null
                              (a CAD that came as a file and that round 0 can revise, or revises: what it has to go by),
                      "criteria": {"function": "pass" | "fail" | "unknown" | "stated", ...} | null,
                      "version": V, "from": {"concept": V}, "stale": false},
              "sim": {"status": S, "round": "1", "kinematics": ".../round1/kinematics.json",
                      "dynamics": ".../round1/dynamics.json", "review": ".../round1/review/review.html",
                      "package": ".../result/package", "report": ".../result/package/report.json",
                      "record": ".../result/review_record.json", "video": null, "log": "...", "seconds": 0, "cost_usd": null,
                      "open": ".../result/open_values.json" | null, "never_asked": ".../result/never_asked.json" | null,
                      "deferred": ".../round1/deferred.json" | null, "carried_over": ".../work/carried_over.json" | null,
                      "verdict": VERDICT, "version": V, "from": {"cad": V}, "stale": false,
                      "accepted": {"by": "person" | "<name>", "time": "...", "current": true, "note": "..." (when it must be looked at again)} | null}}],
 "decisions": {"log": "decisions.jsonl", "by_person": 0, "on_behalf": 0},
 "todo": null | {"kind": "answers" | "reply" | "proceed" | "resume" | "revise" | "checks" | "review" | "isaac", "stage": "concept" | "cad" | "sim" | "system",
                 "module": "M01" | null, "text": "...", "files": {...}},
 "todos": [...every open todo, in the order of the stages; `todo` is the first of them...],
 "running": null | {"stage": "...", "module": "M01" | null, "since": "...", "pid": 0, "log": "...",
                     "paused": null | {"asked": "...", "by": "person"}}}
```

`S` is `idle`, `running`, `waiting` (the person is needed, see `todo`), `done` or `failed`. Paths are relative to
the project folder and are `null` until the file exists. A program that shows a project reads this file and the
files it names, and calls the commands above; it does not need the layout inside the module folders.

`V` is a version: the first 12 hex digits of the sha256 of the file a stage made (the input `workflow.md`, or with
attachments the names and hashes of all input files; `design.json`; a module's STEP file; the final `contract.json`),
`null` until it exists. `from` names the versions a result was made from, and `stale` is true when one of them has
changed since, so the result should be looked at or made again. For a module's CAD, `from.concept` is the version of
the description its session was given, compared with `description_version`, the description as stage 1 wrote it
last. A CAD that stays when the description changes (`concept --proceed --keep`, or a fix of an accepted CAD) is checked
against the new description; `from.checked_for` then names that description and the CAD is not stale: what does not
fit is in its check. When the model of stage 3 is taken over to a CAD that was fixed afterwards, `work/carried_over.json`
names the parts whose place or size changed and the bodies, joints and spaces of the model that sit on them
(`{step_before, step_after, parts, bodies, joints, spaces}`); their numbers are not worked out again, `sim.carried_over`
points at the file and the verdict of the model keeps one open line about it until stage 3 is made again. A package's `from.cad` is the STEP file its contract is bound to. The system's version is made from the three
versions in its `from` (`cad` and `sim` each stand for all modules), and the Isaac report names the system version
it tested (`of`).

`VERDICT` keeps "made" apart from "verified": `{"made": true, "verified": false, "checks": {"pass": 0, "fail": 0,
"unknown": 0}, "open": ["<one line each: what is not shown yet>"]}`. `made` says the files of the stage are there.
`verified` is true only when no check failed or stayed open and `open` is empty; `open` lists what stands between
the two: checks that failed or could not be decided (with their ids), cautions nobody looked at, values no person
confirmed, answers that were sent in the person's place, and that Isaac Sim has not run. A stage's verdict sums up
its modules. `status` `done` therefore means only that the stage ran to its end. A todo of kind `checks` says that a
CAD waits with checks that failed: the person fixes them (`--fix` with `check` items), changes the request, or
accepts as it is.

`decisions.jsonl` has one line per decision, written after its step has run: `{"time", "stage", "module", "action": "accept" |
"reply" | "edit" | "select" | "fix" | "submit" | "set" | "rebuild" | "isaac_yes" | "isaac_no", "by": "person" | "<name>",
"from": {...}, "of": {...}, "result": "applied" | "no_change" | "failed", "requirements": {"R01": "<mark>", "M01-R02": "<mark>"} (an
acceptance), "confirmed": true (an acceptance by `--confirm`), "problem": "<key>" (a change sent for a problem)}`. `from` and `of`
are the versions the decision was made on and the versions it ended on: `{"concept": V}` (with `"picks"` for a
selection), `{"cad": V, "record": V}` (the CAD file of a module and its record, `work/trace.json` as a whole),
`{"cad": V, "record": V, "model": V}`, `{"system": V}`. `result` says what came of it: `applied`; `no_change` when the
session ran to its end and changed neither the file nor its record; `failed` when the session was cut off or ended with
an error, the answers were not taken, or the package was not built. Only an applied decision counts as carried out,
and a command whose decision failed ends with a failure. An acceptance keeps, for every requirement the stage stands
for (all of the request for stage 1; those a module carries and what it needs for them for its CAD and its model),
the mark of what counted as met when it was made (`requirements`).

An acceptance stands for exact versions. It covers what is there now when the version it was made on is the one that
is there, or when every change since was a decision that was applied (`edit`, `set`, `rebuild`), each made on the
version the one before ended on. The version of a model covers its contract and its package
(`result/package/manifest.json`), so a package the tool built again is another version. When a finished stage is not
covered by its acceptance (the tool took a model over to a fixed CAD, a package was built again), or what counts as
met for a requirement was changed after the acceptance, `cad.accepted` or `sim.accepted` of the module in
project.json says so (`{"by", "time", "current": false, "note"}`) and a todo of kind `review` asks the person to look
again: `--confirm` accepts the stage as it is now, `--reply` or `sim --set` changes it. Until then the numbers the CAD
works out for a requirement (`margins`) and a requirement a person confirms at that stage are not counted.
`decisions` in project.json counts those by the person and those made in the person's place.

`requirements` in project.json is the list a viewer shows: `{"file": "system/verification.json" | null, "rows": [{"id",
"text", "group", "level", "rev", "link": "linked" | "partly_linked" | "not_linked" | "no_cad", "result": "pass" | "fail" |
"error" | "not_run" | "inconclusive", "outside": true (shown only by a test on the real device), "stale": false,
"stale_why": "..." | null}], "counts": {"result": {...}, "link": {...}, "stale": 0}, "links": "links.json"}`. Where a requirement is in the CAD
(`link`) and whether it is shown to be met (`result`) are two things: a linked requirement is not thereby met. `stale`
says that the result must be made again, because what it was made against has changed since: the statement or the plan
of the requirement, the CAD or the model of a module that carries it, or the design. Before the system stage has run
the links are worked out on the spot and `file` is `null`. `stages.concept.selection` says which combination of
candidates the design follows: `{"recommended": "K01", "picks": {...}, "states": {...}, "remaining": 3, "chosen_by":
"agent" | "person" | "<name>", "asked": {...} | null, "accepted": {"by", "time"} | null}` (`null` without a chart).

`role` is what a module is for: `process` (it does a step of the workflow), `carrier` (it moves items) or `utility`
(the shared control cabinet, a supply). `static` is true when nothing in the module moves and nothing stands in it
(the concept says so, it has no seat, and the trace of its CAD, once there, explains no motion):
stage 3 then asks nothing and builds its package as one fixed body (`sim.kinematics` and `sim.dynamics` stay `null`).

The scene is written as soon as the concept is accepted and again after every CAD or simulation step that changed a
CAD or a package (also a CAD that still waits to be accepted); until
every module that needs CAD has its package it is a draft (`"draft": true` in `scene.json`): `stages.system.status`
stays `idle`, and `workflow` and `assets` stay `null`; the draft carries what stage 1 planned for the arm as checks
`arm_ways`. With all packages there, `system` also writes
`system/assets.zip` and the Isaac job, and the todo of kind `isaac` asks the person once. `isaac --no` records
`declined`. `isaac --yes` runs the job with the command `isaac_runner` of `paths.json` (a list; `{job}` and `{results}`
stand for the two folders) and is `unavailable` on a machine without one: the job folder can then be run where Isaac
Sim is, its output put into `system/isaac/results`, and `isaac` without an option reads it in. Nothing is sent to
Isaac Sim before the person says yes. The job carries the versions it was made from (`job.json` `of`), the runner
writes them into its report, and a result is read in as a result for the assets only when it names the version of the
system that is there: one of another version, or one that names none, is kept with a note, `isaac.stale` is true and
the todo asks again. A new run never overwrites an earlier one: when it starts (or when results of another system are read in), what the run before left in `system/isaac` (state, runner log, report, comparison and its sheets, results, video, and `ran_on/`, the scene, workflow and verification of the system it was judged against) moves to `system/_isaac_old/<version of that system>/` (`isaac.earlier` lists them); until then the report stays in place, so that its diagnosis can still be answered after the system is made again. The version of the system is made from the concept, the CADs, the models and the tools
(`from.tools`: the planner and the checks of the system stage, the checks of the concept and of the CADs together, the
Isaac job and its runner, and the robot files the arm is planned from), so a scene, a verification and a run made by
other tools are stale like those of another CAD. A result also names the runner that moved and judged it (`runner`,
the hash of `isaac_motion.py` as it ran): one made by another runner than the one here, or by one that does not say,
is not read in as a result of these assets until its recordings are judged again or the job is run again.
`stages.system.stale_why` of project.json names what changed since the scene was made (`concept`, `cad`, `sim`,
`tools`, `motion`); `status` prints it, and `isaac` refuses a stale system with the same words instead of reading a result in.

### The design's own motion script

An experimental add-on, off unless `SHAPE_MOTION=on` (in the environment of the viewer or of `run.py`). Off, the
default and how the runs of the paper were made, the system is built as before the add-on: no script is read or
written, a row without a step stays `missing` and goes to the design, and the diagnosis has no stage `motion`.
Not yet tested: floor moves in Isaac Sim; a robot arm on a moving base is not supported.

A row of the batch that a module with a model carries out, while the module's motion sequence has no step for it, is
`missing` in the replay. With the add-on on, the system stage then lets a new session of the project's model (read only, at most 3 USD, two
sessions for one input) write `system/motion/motion.py`: a Python script (standard library and numpy only) that reads
`input.json` (the space, the modules with their joints, the seats, the items, the rows and the operations to give moves,
`need`, each with its rows) and writes `steps.json` (`shape.motion.v1`: `floor`, `steps` in the form of a package's motion sequence
`{module, operation, joint, to, speed, wait_s}`, and `left`: the rows no joint can carry out, with the reason). The stage
runs the script at every build and plays the steps it may use (`checked.json`: an operation of `need`; for one the concept
names motions for, only a joint that answers to one of them, so that no other joint stands in for a motion whose joint is
fixed or missing — that operation stays `missing` and goes to the design; a joint of the module,
within its limits) like a package's, with the same checks and the same Isaac job; such a row says `generated` (the
version of the script). A module named in `floor` (one fixed articulation, no robot arm on it) moves across the space:
it gets floor_x and floor_y (metres along the space) and floor_yaw (about the vertical through its place), in the
replay, the viewer and the Isaac job (a URDF around its package's, `<urdf>_floor.urdf`); while it moves its bodies are
also held against the other modules and every item, and the arm is not looked at. The script judges nothing and never
replaces a package's steps. It belongs to its design: it is never part of the repository, the version of the system
includes it (`from.motion`), and an acceptance of the concept deletes `system/motion`. With the review
agents off (`SHAPE_REVIEW=off`) no session writes a script; one that lies there still runs. A problem the script causes goes back to it: a row
with `generated` moves that runs into something is traced to `motion` (the CAD of the module is the other way), the
diagnosis of a run may name `motion` as the stage of a cause, and the change goes as `motion --reply "..."` (the viewer
sends it after the changes of the models and the CADs of the same round, which it reads).

Attachments in `input/files/` are copied into the session folders. `--files A B ..` (with `new` or `input`) puts files there, and a
folder as it is: what the person has about the set-up or the request, such as the control code of an existing device, its
configuration or documents; the plan of an existing device names every one of them as evidence it may read. The agents read
png, jpg, jpeg, webp, gif, pdf, step, stp and text of any kind (txt, md, csv, json, source code); another format is copied
but may not be opened.

Three more things such a program may rely on. `review_data.js`, the meshes of a review page, lies next to every
`review.html`. The videos are H.264 `.mp4` files: `stages.system.video` is `system/isaac/workflow.mp4` and a module's
`sim.video` is `<module>/<model>/result/isaac/motion.mp4`, both `null` until Isaac Sim has made them. And a command
that must be stopped is stopped with its whole process tree (`taskkill /PID <pid> /T /F` with `running.pid`): ending
`run.py` alone leaves the agent session running. The stopped step then shows as failed and runs again with `--retry`.

### concept/design.json (`cadtwin.concept.v5`)

```
{"schema": "cadtwin.concept.v5", "status": "complete" | "conditional" | "questions" | "infeasible",
 "infeasible": "<one line in English: why no design can meet the request>",
 "plan": {"of": "existing", "sources": ["cad", "video", "description", "photos"], "assumptions": ["..."], "open": ["..."]} (a plan of an existing device only),
 "requirements": [{"id": "R01", "text": "<the person's words>", "level": "must" | "prefer" | "open",
                   "group": "workflow" | "space" | "budget" | "power" | "safety" | "optional",
                   "source": "<where it comes from>", "parent": "R01" | null, "rationale": "<why it stands>", "assumptions": ["..."],
                   "accept": "<what must be true for it to count as met>",
                   "verify": {"by": "check" | "replay" | "simulation" | "person" | "test",
                              "at": "concept" | "cad" | "sim" | "system" | "isaac" | "device",
                              "conditions": "<under which conditions it is shown>", "method": "<what is measured, and how>",
                              "checks": ["replay", "end_state"], "uncovered": ["<what `accept` states and no check compares>"],
                              "for": "<mark of what counts as met when the plan was written; set by the tool>"},
                   "binding": "as_written" | "result" (a requirement of the workflow),
                   "rev": 2, "history": [{"rev": 1, "time": "...", "by": "agent", "change": "written"},
                                         {"rev": 2, "time": "...", "by": "person", "change": "changed: accept, verify"}]}],
 "functions": [{"id": "F01", "text": "<what must happen to the item>", "requirements": ["R02"], "given": "..." | null, "single": "..." | null,
                "candidates": [{"id": "F01-A", "name": "...", "principle": "...", "conditions": ["..."], "evidence": ["E03"], "unknowns": ["U01"],
                                "meets": [{"requirement": "R02", "status": "yes" | "no" | "open", "why": "...", "basis": B, "evidence": ["E03"]}],
                                "merges": ["F02"], "changes": "..." | null, "agreed": "..." | null, "unused": "..." | null,
                                "screen": {"status": "kept" | "open" | "needs_person" | "dropped", "why": ["..."], "late": true}}]}],
 "combinations": [{"id": "K01", "name": "...", "picks": {"F01": "F01-A", "F02": "F02-B"},
                   "checks": [{"on": "requirements" | "order" | "handover" | "interface" | "shared", "status": "ok" | "conflict" | "open",
                               "why": "...", "basis": B, "evidence": ["E04"]}],
                   "compare": [{"criterion": "X1", "says": "...", "basis": B, "evidence": ["E04"]}],
                   "verdict": "recommended" | "alternative" | "rejected", "why": "...",
                   "state": {"status": "feasible" | "open" | "needs_person" | "infeasible", "why": ["..."]}}],
 "selection": {"criteria": [{"id": "X1", "name": "...", "from": ["R12"], "why": "..."}], "recommended": "K01", "why": "...",
               "depends_on": [{"unknown": "U01" | null, "if": "...", "then": "K02" | null}], "confirm": ["..."]},
 "morph": {"functions": 6, "candidates": 14, "standing": 11, "possible": 24, "examined": 5,
           "centre": {"F01": "F01-A"}, "differs": {"K01": 0, "K02": 1},
           "states": {"feasible": 2, "open": 1, "needs_person": 1, "infeasible": 1}, "recommended": "K01", "picks": {"F01": "F01-A"},
           "realized_by": {"F01-A": ["M01"]}, "remaining": [{"kind": "candidate" | "unknown" | "combination" | "depends" | "confirm" | "person",
                                                             "id": "U01" | null, "text": "..."}],
           "procedure": {"status": "pass" | "unknown", "why": "...", "chart": "<time>", "combine": "<time>", "runs": 4, "late": ["F03-C"]} | null},
 "unknowns": [{"id": "U01", "what": "...", "needed_for": "<the decision that hangs on it>", "modules": ["M01"], "requirements": ["R03"],
               "assumed": "<the value taken for now>" | null, "decided_by": "person" | "test" | "supplier" | "cad", "critical": true}],
 "evidence": [{"id": "E01", "kind": "paper" | "manual" | "catalogue" | "standard" | "page", "title": "...", "url": "...",
               "doi": "..." | null, "read": "abstract" | "full text" | "page", "checked": "2026-11-15", "note": "<what was taken>"}],
 "modules": [{"id": "M01", "name": "powder_doser", "title": "Powder doser", "kind": "new" | "existing" | "manual",
              "needs_cad": true, "role": "process" | "carrier" | "utility", "static": false,
              "requirements": ["R01"], "realizes": ["F01-A"], "purpose": "...", "principle": "...",
              "method": {"summary": "...",
                         "conditions": [{"name": "stirring speed", "value": "...", "basis": B, "evidence": ["E02"]}],
                         "quality": [{"name": "...", "target": "...", "check": "<how it is measured>", "basis": B, "evidence": ["E02"]}]},
              "selection": {"criteria": ["..."], "why": "..."} | {"given": true, "why": "<the request names it>"},
              "alternatives": [{"what": "<another way to do the task>", "rejected": "<why it was not taken>", "evidence": ["E05"]}],
              "equipment": {"mode": "automatic" | "automated_manual" | "custom", "maker": "...", "model": "...", "why": "...",
                            "evidence": ["E03"], "automation": ["<what is added to run it without a person>"], "open": ["..."],
                            "fit": [{"for": "R03" | "M01-R02" | "<a condition or quality target of method>", "needs": "...",
                                     "gives": "...", "basis": B, "evidence": ["E03"]}]},
              "components": [{"id": "C01", "name": "...", "role": "...", "source": "buy" | "make" | "existing", "note": "...",
                              "kind": "<linear actuator, motor, balance ...>", "maker": "...", "model": "...", "candidate": true,
                              "shape": "box" | "cylinder", "size_mm": [w, d, h], "axis": "x" | "y" | "z",
                              "at": {"x": 0.20, "y": 0.25, "z": 0.02, "yaw_deg": 0}, "motion": "<name in motions>" | null,
                              "end": {"x": 0.20, "y": 0.35, "z": 0.02}, "sweep": {"size_mm": [w, d, h], "at": {...}},
                              "control": true, "why_here": "...", "basis": B, "evidence": ["E04"],
                              "provided_by": {"robot": "<id in robots/>", "part": "arm" | "tool", "tool": "<tool name>", "verified": true}}],
              "sequence": ["..."], "motions": [{"name": "...", "type": "prismatic" | "revolute" | "continuous" | "orbit" | "other",
                                                "axis": "...", "range": "...", "radius_mm": 2.0 (an orbit), "note": "..."}],
              "steps": [{"joint": "<a moving joint of the model>", "to": 0.02, "start_s": 0.0 | "after": 0, "wait_s": 0.5, "speed": null,
                         "operation": "O07", "wave": {...}, "basis": B, "evidence": [...], "note": "..."}] (a plan of an existing device: the motion sequence its model plays),
              "input_state": "...", "output_state": "...", "requires": [{"id": "M01-R01", "text": "...", "from": ["R01"]}],
              "size_m": [0.2, 0.2, 0.3], "place": {"x": 0.3, "y": 0.2, "yaw_deg": 0},
              "outside": "<where it stands>" (instead of place, for a module that is not in the space: not drawn, left out of the
                         checks of the space, which say so, and not in the scene),
              "asset": {"robot": "<id in robots/>", "at": {"x": 0.6, "y": 0.4, "z": 0.012, "yaw_deg": 0}},
              "seats": [{"id": "S01", "name": "cup", "item": "I01", "x": 0.3, "y": 0.22, "z": 0.085, "filled": false,
                         "grid": [4, 1], "pitch_mm": [35, 0]}],
              "power_w": 30, "cost": {"low": 0, "high": 0, "basis": "..."},
              "safety": ["..."], "sources": ["..."], "assumptions": ["..."], "open": ["..."]}],
 "connections": [{"id": "W01", "kind": "power" | "signal" | "air" | "vacuum" | "liquid" | "dust",
                  "from": {"module": "M06", "port": "24 V out"}, "to": {"module": "M02", "port": "motor driver"}, "note": "..."}],
 "items": [{"id": "I01", "name": "source_vial", "title": "20 mL source vial", "shape": "cylinder" | "box",
            "size_mm": [28, 61], "mass_g": 18, "count": 4, "file": "input/files/vial.step" | null, "basis": "...",
            "grip_below_top_mm": 15, "seats": [{"id": "S20", "name": "cap on the vial", "item": "I02", "at_mm": [0, 0, 48], "filled": true}]}],
 "links": [{"id": "L01", "from": "M01", "to": "M02", "item": "open 20 mL vial", "by": "M05", "note": "..."}],
 "workflow": [{"n": 1, "text": "<the step in the person's words>", "requirement": "R01", "module": "M01",
               "per": "sample" | "batch", "block": "<a name>" (optional)}],
 "batch": {"item": "I01", "count": 4, "ends": [{"item": "I01", "seat": "S07" | ["S07", "S08"]}, {"item": "I02", "seat": "S20"}]},
 "operations": [{"id": "O01", "step": 1, "kind": "transfer", "text": "...", "item": "I01", "from": "S06", "to": "S01", "by": "M05" | "operator",
                 "grip": "top" | "side", "motions": ["<motions of `by`, when a module moves the item with its own mechanism>"],
                 "seconds": 600, "wait_s": 60, "basis": B,
                 "evidence": [{"kind": "video", "t_s": 12.5 | [75, 77], "note": "..."}, {"kind": "description", "text": "...", "ref": "..."},
                              {"kind": "photo" | "cad", "file": "..."}, {"kind": "assumption", "text": "..."}] (a plan of an existing device)},
                {"id": "O02", "step": 1, "kind": "act", "text": "...", "module": "M02", "motions": ["carriage"], "item": "I01", "from": "S01"},
                {"id": "O03", "step": 4, "kind": "present", "text": "...", "item": "I03", "from": "S03", "to": "S03", "by": "M05", "grip": "side",
                 "at": {"seat": "S01", "above_mm": 5, "tilt_deg": 135, "hold_s": 2}}],
 "repeats": [{"id": "X01", "operations": ["O16", "O17"], "until": "<the condition in words>", "decided_by": "O17", "max": 6, "expect": 1,
              "basis": B, "else": "fail"}],
 "clearances": {"passing_mm": 2.0, "placing_mm": 1.0, "basis": B | "default", "why": "..."},
 "space": {"outline_m": [[0, 0], [1.2, 0], [1.2, 0.75], [0, 0.75]], "height_m": 0.9, "blocked": [], "surface": "..."},
 "checks": [{"id": "C01", "kind": "record" | "sum" | "geometry" | "process" | "motion" | "selection", "requirement": "R05" | null, "module": "M01" | null,
             "status": "pass" | "fail" | "unknown", "reason": "..."}],
 "process": {"samples": 4, "instances": [{"id": "I01.1", "kind": "I01", "start": "S06.1"}], "seats": {...every seat by its key...},
             "rows": [{"n": 1, "step": 1, "sample": 1, "operation": "O01", "kind": "transfer", "item": "I01.1", "from": "S06.1", "to": "S01",
                       "by": "M05", "module": "M05", "from_module": "M04", "to_module": "M02", "at_module": null, "motions": [], "at": null,
                       "grip": "top", "text": "...", "status": "pass" | "fail", "reason": null,
                       "motion": {"status": "pass" | "fail" | "unknown", "reason": "...", "meets": "<what>" | null, "turn_deg": 90}}],
             "end": [{"item": "I01.1", "wanted": "S07", "at": "S07.1", "ok": true}], "problems": [],
             "loops": [{"id": "X01", "operations": [..], "until": "...", "decided_by": "O17", "max": 6, "expect": 1, "played": 1, "met": true}],
             "stopped": null | {"loop": "X01", "row": 72, "why": "..."}},
 "rooms": {"S01": {"tool": "xArm Gripper", "arm": "M05", "fingers": [..], "body": [..], "closing": ["x", "y"],
                   "side": {...the room of the gripper beside the item..., "toward_deg": [90]}}},
 "totals": {"cost": {"low": 0, "high": 0, "unpriced": ["M04"], "limit": 15000000, "unit": "KRW"},
            "power_w": 0, "peak_w": 0, "power_limit_w": 1500, "time_s": {"stated": 660, "worst": 3960}},
 "questions": [{"id": "Q01", "text": "...", "why": "..."}]}
```

`B`, wherever a value says how far to trust it, is one of three words: `source` (taken from a document that is
named), `estimate` (the system's own estimate) and `open` (to be found out). The design starts from the experiment:
`method` holds the conditions and the quality targets of a step with the papers, standards or manuals they come from
(`evidence`; a paper of which only the abstract was read is marked so, and a value taken from it is not `source`),
`equipment` the device that does it (`automatic`: bought as an automatic device; `automated_manual`: a bench device
with what is added to run it without a person; `custom`: built). A component that is placed has the box or cylinder
around it (`size_mm`: [width, depth, height] or [diameter, length], `axis` of the cylinder) with the centre of its
bottom face at `at` in the coordinates of the space, where it stands at the end of its motion (`end`) or the room it
sweeps (`sweep`). Control parts (`control`) stand in one shared cabinet, the first module of role `utility`; one that
stands elsewhere says why (`why_here`). `connections` are the lines between modules, port to port. The checker adds
to `checks`: a method without evidence, a bought device without maker, model and evidence, a placed component or its
motion outside the module's envelope, control parts outside the cabinet, and a powered module nothing feeds.

A requirement says what counts as met (`accept`), how
and at which stage that is shown (`verify`: `check` = a check a tool runs on the records and the geometry, `replay` =
the batch replayed with the assets, positions only, `simulation` = a run in the physics simulator, `person` = a person
looks and says so, `test` = a test on the real device, which no stage here carries out) and, for a step of the
workflow, whether it is bound as the request writes it or only by its result (`binding`); a `must` requirement
without them is a check that stays `unknown`. A plan a tool decides (`check`, `replay`, `simulation`) names the checks
that test `accept` (`verify.checks`) out of a fixed list, each with its stage and what it compares: `cost_sum`,
`power_peak`, `space`, `batch`, `batch_end` (concept), `margin` (cad), `model` (sim), `layout`, `replay`, `end_state`,
`time` (system: the time the replay gives the operations in `verify.operations` against `limit` and `unit`, with
`verify.sense` `at_least` or `at_most`; `verify.span: "batch"` in place of the operations measures the whole replayed batch), `run` (isaac); what `accept` states and none of them compares goes into `verify.uncovered`. Only the named
checks decide the requirement later. The tool marks a plan it finds without a mark as written for the `accept` as it
stands (`verify.for`); a plan that keeps the mark of an earlier wording after `text`, `limit`, `accept` or `binding`
changed is a check that stays `unknown`, and its checks decide nothing until the plan is written again
(`concept --edit` with `verify`, or a change request). `unknowns` are the values nobody has fixed that a decision hangs on: a
requirement one of them names is not counted as met (a check `unknown` that says which value it rests on, also when a
value is assumed for now), and a `critical` one that is neither asked of the person nor assumed fails. A process
module says how its way of doing the task was chosen (`selection`: what the ways were compared on, or `given` when the
request fixes it) and which other ways were looked at and why they were not taken (`alternatives`); `equipment.fit`
sets what the task needs against what the device gives, row by row with its basis: every condition of `method` has a
row, and a row that is `open`, has no value, or calls a source without evidence leaves what it is for not shown.
`system.md` shows all four as tables, and the description of a module carries to stage 2 its safety notes with ids
(`M01-N1`) and the open values it rests on.

The record of a requirement has seven parts: its id; its statement (`text`, with `level`, `limit` and `unit`); where it
comes from (`source`, and `parent` when it refines another requirement); why it stands and what it takes for granted
(`rationale`, `assumptions`); how it is verified (`accept`, and `verify` with the conditions and the method); the
result with its evidence, which the later stages fill in (`system/verification.json`); and its management data (`rev`
and `history`, written by the tool: a new requirement starts at 1 and goes up by one whenever a field of its record
changes, with the time, who changed it and which fields). A `must` requirement without `source`, `rationale`, `accept`
or `verify` (or, for a step of the workflow, `binding`) is a check that stays `unknown`. What a module needs for a
requirement (`requires`: `{"id": "M01-R02", "text", "from": ["R03"], "rationale", "accept", "verify", "rev", "history"}`)
is versioned the same way. The descriptions of the modules do not carry the plan of a requirement, so a change of a
plan leaves the input of stage 2 as it is.

The chart of candidates (`functions`, `combinations`, `selection`) says how the ways of doing the tasks were found,
combined and chosen. A function is what must happen to the items, without a device in it; each has the candidates
that work on different principles, every one set against the requirements row by row (`meets`), with the conditions
under which it can be used, its sources and the open values it rests on. The tool writes how each stands (`screen`):
`dropped` with a `no` on a must requirement; `needs_person` when it would change the request (it does several steps
of the request as one, `merges`, or says so in `changes`) and the person has not allowed it (`agreed`); `open` when a
must requirement of its function has no row, a row is open, a `yes` is called a source without one that was read (an
abstract does not count), or a critical open value under it has no value assumed; else `kept`. Missing grounds are
never counted as met. A function with one candidate says why (`given`, `single`); the checker asks for no number of
candidates beyond that. A combination takes one candidate for every function and is examined on five points
(`checks`: the requirements no single function carries, the order of the steps, the hand-over of the items, the
interfaces, what is shared); the tool writes its `state`: `infeasible` with a dropped candidate or a conflict,
`needs_person` with a candidate that changes the request, `open` when a candidate or a row is open or a point was not
looked at, else `feasible`. Every candidate that stands is examined in a combination or says why it goes with nothing
(`unused`). The combinations without a conflict are compared on named criteria in words and numbers with units; the
checker refuses a score, a weight, a sum or a rank. One combination is recommended: one with a conflict or one that
changes the request fails the design, one that is open leaves a check `unknown`; the verdicts of the others must
agree with their states; every critical open value under a picked candidate is named among what would change the
recommendation (`depends_on`). The modules follow it: every picked candidate is carried out by a module (`realizes`)
and no module carries out another one. `morph` is the tool's summary, with what is left to confirm (`remaining`):
`possible` is how many combinations the candidates that stand allow (their numbers multiplied over the functions),
`examined` how many were looked at, `centre` the candidate that stands with the fewest open points for every function
(of equals the first), and `differs` how many picks each combination changes of the centre. The guidelines ask for
combinations that change one or two picks of the centre; the checker records the numbers and refuses nothing for them.
The order of the work is recorded, not asserted: the session runs `tools/concept.py chart` when the candidates are
set up and `tools/concept.py combine` when the combinations are examined, each run is a line of `logs/morph.jsonl`
with the number of modules designed by then, and the checker reports a chart that was first recorded after modules
existed, or that changed after its last record, as a check `unknown` (`morph.procedure`); a candidate added after the
first examination is marked `late`. A design without `functions` says in one check `unknown`
that its choices cannot be followed. The chosen candidates go on with the module: its description lists them as the
way of working to draw, `module.json` carries them (`ways`), the record of the CAD names the parts that carry each out
(`ways` of the trace) and the CAD check lists one without parts, and the verification table goes from a requirement
to its function, the candidate taken, the module and the parts.

`checks`, `totals`, `process` and `rooms` are written by the checker of stage 1 (`1_concept/concept.py`), not by the
agent. Lengths are metres; `place` is the centre of a module's footprint on the floor of the space, `yaw_deg` about
the up axis. `totals.cost.limit`, its `unit` and `power_limit_w` repeat the limits of the person's budget and power
requirements (`null` when the request gives no number). A check says what kind of look it is: `record` (the
statements are there and agree), `sum` (numbers added up), `geometry` (worked out from sizes and places), `process`
(the items followed through one batch) and `motion` (the way of the arm planned through the placed components as
boxes). None of them shows that a mechanism works.

`items` are the things the system handles (a vial, a cap, a rack): `size_mm` is [diameter, height] for a cylinder and
[width, depth, height] for a box; no module draws them. A seat is a place where an item stands: in a module (`x`, `y`,
`z`: the centre of the item's bottom face in the frame of the space; a row or grid counts its seats `S01.1`, `S01.2`,
... along x first), or on another item (`items[].seats`, `at_mm` from the centre of that item's bottom face; it
exists once for every such item: `S20.1` on `I01.1`, ...). `filled` says an item stands there when a batch starts;
the items of a kind are counted `I01.1`, `I01.2`, ... in the order of the seats. An item that stands on another goes
with it.

`batch` says what the sample is, how many a batch has, and where every kind of item must stand when the batch is over
(a seat, a row of seats, or a list of them). `operations` is everything that happens to the items in one batch, in
order, each under the workflow step it belongs to: a `transfer` (an item from seat to seat, by a robot arm, by the
operator, or by a module between its own seats with the motions it names), a `present` (an item held over a seat on
the way: a pour, a look by a camera; `to` may be the seat it came from) and an `act` (a module works, with the
motions it names, on the item on a seat when there is one). A seat reference is a key, the id of a row (the seat with
the number of the sample) or a list with one key per sample. A workflow step is done once `per` sample or once per
batch; steps done per sample that follow each other (with the same `block`, when they name one) are gone through for
the first sample, then the second. A link only says that two modules hand something over; an operation carries it
out.

The checker follows the whole batch (`process`: one row per operation and sample; `status` `fail` with the reason
when the item is not on the seat, the seat it goes to is taken or made for another item, or a module is asked to
carry between seats that are not its own) and compares the end with `batch.ends`. For every row a robot arm carries
out it plans the way with `flow/reach.py` (`motion`): the arm's links as boxes, its gripper and the item, from above
or from the side, past every placed component taken as a box and every other item where it stands; a component that
moves and stands over a seat of the move is taken to have moved away, and the result says so. Such a part gives way
only in an operation of its own module: one that stands over or beside the seat and whose motion no operation names
fails a check of the process (the opening before the arm comes and the closing after it are missing as `act`
operations); a part the seat lies in carries the item and need not give way. `rooms` is the room
the gripper needs over (or beside) every seat an arm serves; the description of the module carries it. An item is
held with the middle of the gripper's pad faces on its axis: `room_mm.pads` of the tool in `robots/<id>/robot.json`
(`above_grasp`: how far the faces reach up the fingers from the grasp line, the TCP; `across`: their width) puts that
middle half their length behind the TCP. From above the faces lie along the item's axis with their middle at the grasp
point, so the TCP lies that far below it (less for a low item: the finger tips do not pass its bottom), and the room over
the seat (`fingers`, `body`) is counted from there; from the side the TCP goes
that far past the axis, and the room beside the item (`side`: `past`, `back`) is counted from there. The plan of the
arm (`flow/arm.py`), the room of the concept and the pads of the Isaac job (`kinematics.tool.pads_mm`) read the same
entry. A tool that states no pads is held with its TCP on the axis, and the plan says so under `not_checked`.
Times, waits and repeats are fields, never words alone. An operation that takes a fixed time says so in `seconds`, one that
waits before it acts in `wait_s`. A `repeat` names consecutive operations that are gone through again until a condition is
met: `decided_by` is the operation whose result decides, `max` the most rounds, `expect` the rounds a normal batch takes, and
after `max` rounds without it the batch fails (`else`). `walk(d, outcomes)` of the checker writes the rows of a repeat once
per round (`loop`, `round`; the deciding row carries `decides: {loop, met, assumed: true}`), by default `expect` rounds;
`outcomes` `{"X01": 3}` plays three, `{"X01": "never"}` plays `max`, stops there (`stopped`) and writes no later row.
`totals.time_s` adds up the stated times of one normal batch (`stated`) and of one with every repeat at its `max` (`worst`).
`clearances.passing_mm` is how far a moving part must stay from an item it passes and does not hold (2 mm when the design
gives none); `clearances.placing_mm` is how far off an item may be when something puts it into a place (above 0; 1 mm
when the design gives none): the design is for the device as it is built and run, so every place leaves its item that
much room and stage 2 is held to it (`fit_mm` of the seats); `process.seats[key]` carries `stack_mm` and `riders` where something stands on the item of a seat at some
moment of the batch, so that heights count the whole stack. A component that the robot asset of its module already
contains (the arm, its gripper) says so with `provided_by`; the checker looks it up in `robots/<id>/robot.json` (the tool
is listed, its joints and mesh files are there) and writes `verified`; such a component is not drawn in stage 2.

With `status` `infeasible` (the budget, the space or the power is far too short) the agent proposes no design and
`infeasible` says why in one line; the person changes the request with a reply.

### modules/M../(model)/work/trace.json (`cadtwin.trace.v3`)

```
{"schema": "cadtwin.trace.v3", "module": "M01",
 "parts": [{"id": "P01", "name": "<the part's name in the STEP file>", "source": "buy" | "reuse" | "modify" | "make",
            "function": "<one sentence>", "label": "<two or three words>" | null, "requirements": ["M01-R01"], "reason": "...",
            "method": "...", "reference": "...", "maker": "...", "product": "...", "part_number": "...", "url": "...",
            "checked": "2026-11-15", "model": "official" | "generated" | "library" | "designed", "terms": "<licence or terms of use>",
            "confirmed": ["<sizes taken from the page>"], "estimated": ["<sizes that are estimates>"], "evidence": ["M01-E01"],
            "component": "C01" | null, "simplified": "<what is not drawn as it is built>" | null, "mass_g": 120 | null,
            "material": "..." | null, "box_m": [[x, y, z], [x, y, z]]}],
 "evidence": [{"id": "M01-E01", ...as in design.json...}],
 "routes": [{"id": "W01", "kind": "power" | "signal" | "air" | "vacuum" | "liquid" | "dust",
             "from": {"part": "P07", "port": "..."}, "to": {"part": "P12", "port": "..."} | {"module": "M06", "port": "..."},
             "part": "P31" | null, "parts": ["P70", "P71"] (when it is drawn as several solids), "path_mm": [[x, y, z], ...], "path_m": [[x, y, z], ...], "diameter_mm": 6,
             "moving": false, "slack": "..." | null, "connection": "W01" | null, "note": "..." (optional)}],
 "explain": {"summary": "<two or three sentences: how the module works>",
             "steps": [{"n": 1, "text": "...", "parts": ["P03"], "motion": "lid_slide" | null, "to": 0.08 | null, "to_cad": 80,
                        "seconds": 60 | null, "operation": "O03" | null}],
             "motions": [{"name": "lid_slide", "type": "prismatic" | "revolute" | "continuous" | "orbit" | "other", "parts": ["P03", "P04"],
                          "axis": [0, 1, 0], "point_m": [x, y, z], "range": [0, 0.1] | null, "unit": "m" | "rad",
                          "radius_mm": 2.0, "frequency_hz": 25 (an orbit), "wave": {"amplitude": ..., "frequency_hz": ...} (a vibration),
                          "with": "<the motion it moves together with>" (only for such a motion),
                          "drive": {"force_n" | "torque_nm": ..., "speed": ..., "basis": B, "evidence": [...]} | null,
                          "basis": B, "evidence": ["M01-E01"], "note": "...", "cad": {...the agent's values in the CAD's own frame...}}]},
 "openings": [{"id": "H01", "what": "<what passes>", "part": "P05", "from_mm": [x, y, z], "to_mm": [x, y, z], "from_m": [...], "to_m": [...],
               "diameter_mm": 10, "diameter_m": 0.01, "closed_by": ["P09"]}],
 "margins": [{"requirement": "M01-R03", "what": "<what is compared>", "needs": 2.0, "has": 2.6, "unit": "N m", "sense": "at_least" | "at_most",
              "basis": B, "evidence": [...], "part": "P11" | null}],
 "cautions": [{"id": "K01", "part": "P03", "position_m": [x, y, z], "kind": "wiring" | "electrical" | "safety" | "access",
               "condition": "...", "problem": "...", "action": "...", "basis": "...",
               "status": "unreviewed" | "resolved" | "needs_check", "resolution": "..."}],
 "unresolved": [{"requirement": "M01-R04", "why": "..."}],
 "parts_not_in_cad": ["<name of a part of the trace that the STEP file does not have>"]}
```

A rotation without ends (`continuous`) has `range` `null`, also under `cad`. A slide (`prismatic`) may have no point
(`point_m` `null`): its axis is a direction only. An `orbit` is a part that goes round a small circle without turning
(the table of an orbital shaker): `axis` is the normal of the circle, with `radius_mm` and `frequency_hz` and no
range; stage 3 makes its parts a body of their own on a fixed joint that carries the motion's name, and the system
level moves that body on the circle. A motion of type `other` is neither of these (a vibration): it has no axis,
point or range, its `note` says what it is, a viewer lists it without a control, and stage 3 makes no joint of it.
A step says how far its motion goes (`to`, in the motion's unit; `to_cad` keeps the agent's number) and which
operation of the concept it carries out (`operation`); `seconds` is given when the task fixes a time. A later session
may change a range or a target in either form: the tool keeps what the last finish left in `work/trace_view.json` and
takes the one that changed (when both changed, the one written for the CAD).
`openings` are the ways that must be free for the task (powder into a hopper, a tip into a vial) with the parts that
close them on purpose; `margins` are the numbers the design must reach, each with what the chosen part gives. A motion with `with` always moves together
with the motion it names, over the same share of its range (the second jaw of a gripper): a viewer moves both with
one control. `component` names the component of the concept (`C03`) a part is or belongs to, `null` when the
description gave no ids. `parts_not_in_cad` is written by the tool, as `box_m` is.

Stage 2 is the embodiment design, drawn as a detailed CAD for review and simulation: bought parts with maker, part
number and the page they come from, made parts, and the cables and hoses drawn as solids from port to port. It is not
a design released for manufacture: tolerance classes of made parts, surface finishes, drawings, fastener sizes and torques, and
assembly and inspection instructions are not part of it (`detail_scope` of the check says so for every module). `model` says where a bought part's shape comes from:
`official` (the maker's CAD, used only when its terms clearly allow it; `terms` quotes them), `library` (the CAD
library of this repository), `generated` (a simplified model drawn from the public sizes; not the maker's CAD) or
`designed` (our own part). An evidence id is looked up in the trace's own list (`M01-E01`) and in the concept's
(`E01`). `path_m`, and `axis`, `point_m`, `range` and `unit` of a motion, are written by the tool in the coordinates
of the review page (metres, radians, up = +Z) from what the agent gave in the CAD's own frame (`path_mm`; `cad`).
`work/parts_data.js` (`cad.parts`) holds one mesh per part name of the STEP file for a viewer: `window.CADTWIN_PARTS =
{"parts": [{"name": "<the part's name in the STEP file>", "visual": {p, i, it, n}}]}`, the mesh form and the coordinates
of `review_data.js`; a part of the trace is found by its `name`.
`work/cad_check.json` lists beside the overlaps and loose parts: bought parts without their source, official models
without terms, routes without an end or without the connection of the concept, motions nobody explained, and for
every motion the places where a moving part meets one that stays (`motion_overlaps`: `{motion, at, a, b,
volume_mm3, at_mm, at_m}`) or leaves the module's envelope (`motion_outside_envelope`: `{motion, at, part, by_mm}`),
at five places of its range (a rotation without ends and an orbit at twelve of one turn). `motion_checks` has one row
per motion: `{motion, type, status: "checked", solids, against, places}` or `{..., status: "not_checked", why}`; a
motion that was not looked at is listed in `motions_not_checked` and is never a pass. The check reads a motion as the
agent wrote it (the values under `cad`), also after the tool rewrote the trace for the viewer. Further lists:
`openings_blocked` (`{opening, what, at_mm, part}`: the first solid in the way of an opening) and
`openings_unreadable`, `margins_short` and `margins_unreadable`, `made_parts_simplified`, and against the concept
`operations_without_step`, `steps_of_unknown_operation`, `steps_without_target`, `steps_out_of_range` and
`components_without_part` (`components_from_asset` lists those the robot asset provides instead), `steps_time_mismatch`
(`{operation, concept_seconds, steps_seconds}`: the steps of an operation do not add up to the time the concept states),
`steps_repeated` (an operation of a repeat explained more than once: a repeat is the concept's and each operation is
explained once), and for the seats `seats_blocked` (with the riders' room) and `seats_tight` (`{seat, part, gap_mm,
clearance_mm}`: a part that does not move stands nearer than the clearance to the stack on a seat without holding it;
a part that moves is judged at the system level, where the sequence is known), `seats_snug` (`{seat, part, fit_mm,
volume_mm3}`: a part stands beside the item nearer than the placing allowance, measured as its overlap with the item
made wider by `fit_mm` on every side from that far above its bottom; nothing puts an item down exactly, so such a
place cannot be loaded; only the parts of the motions the record names under `fits[].closes`, as jaws and a clamp,
may be nearer, and without a word of the record every part a motion moves) and `seats_without_fit` (a seat the record
says nothing about). The record states for every seat what carries, locates or holds the item there: `fits`
`[{seat, parts, closes, room_mm, lead_in_mm, how}]`. The prompt of stage 2 asks for a device that works as it is built:
places with that room and a lead-in, jaws that open that much wider, an item that must stand exactly centred or clamped
by a part that moves, no travel planned at a gap of zero, parts guided and fastened, made parts drawn as their process
makes them. `logs/fixes.json` (`cad.fix_log`) keeps for every `--fix` what was asked and, for the
items that name a check, whether the check found them again afterwards.

A module whose description comes from a v5 concept is also held against what a review of an embodiment design asks.
Its trace has `safety` (`[{"note": "M01-N1", "parts": ["P07"], "caution": "K02" | null, "how": "..."}]`: every safety
note of the description answered by the parts that take it up or by a caution that names it) and `access`
(`{"assembly": "<the order it is put together in, and what must be reachable>", "maintenance": [{"what", "part", "how"}],
"not_looked_at": [...]}`). The check lists `safety_not_answered` (the ids of the notes with neither) and
`access_not_stated`; both count as problems of the CAD. `criteria` rolls every finding up under eight questions, one
row each: `{"id": "function" | "motion" | "layout" | "interfaces" | "drive" | "safety" | "access" | "simplification",
"asks": "...", "status": "pass" | "fail" | "unknown" | "stated", "found": {"<list of the check>": <how many>}, "note"}`.
`fail`: a finding under it is a problem; `unknown`: the check could not decide one, or the record does not carry what
the question needs (a powered motion without its `drive`); `stated`: the record answers it and no tool looks at it
(safety, access). `detail_scope` is `{"covered": [...], "not_covered": [...], "note"}`: what the CAD holds as a
detailed CAD for review and simulation, and what it leaves to a manufacturing design. `cad.criteria` in project.json
is `{"function": "pass", ...}`, `null` for a module without it.

`box_m` is added by the tool from the CAD, in the coordinates of the review page (metres, up = +Z), and
`position_m` of a caution is the middle of its part's box unless the agent gave a place. `bom.csv` is
written from `parts`. A caution marks a place the person should look at; it does not say the problem is solved.
After a fix (`--fix`) a caution is `resolved` when the CAD now answers it, and `needs_check` when no change of the
CAD can settle it or it was left as it was; `resolution` says what was changed and what the real device must still
confirm, and `round0/review_before/` keeps the page as it was.

`requests` of the trace is what a part of this module needs of another module and the concept does not give:
`[{"id": "Q01", "of": "M05", "connection": "W09" | null, "what": "...", "why": "...", "part": "P49" | null, "caution": "K06" | null}]`.
A session cannot change another module or a connection of the concept, and a caution in words reaches nobody, so the
tool carries the request (`flow/change_requests.py`). `requests.json` in the project folder (`cadtwin.requests.v1`)
keeps each one as `{"key": "M03:Q01", "from", "of", "connection", "what", "why", "part", "caution", "seen": {"time",
"concept", "connection", "between", "cad"}, "now": {"concept", "of", "from", "of_changed"}, "answer", "answered":
{"answer", "time", "cad"}, "at", "status", "reason"}`. `seen` is what stood when the request was first read (`status` reads the records after every command). It
is answered at three places: the connection it names has changed in the concept (or a new connection joins the two
modules: `answer`), the module that is asked has changed its CAD after that (`answered` keeps its CAD as it was when
the answer was first seen; a change it made before does not count) and draws a route of that connection, and the
module that asks draws one too. One of them alone leaves it `open` (`reason` says what is still as it was), all three make it
`ready`, and `system` sets it `closed` when `connection_ends` and `connection_kind` pass for that connection with the
CADs standing together; it stays closed while the connection and the two CADs are those it was closed on (`at`). A
request that left its record is `withdrawn`. Every request that stands is a check of the system level
(`change_request`, with `request`, `modules`, `connection` and `redo`: failed until closed) and so a problem of
`verification.json`: it goes back to the concept while the connection is as it was, then to the module that has not
followed, with the other places under `also`. While it is open or ready, `status` lists a todo `review` for the
concept or for the module that has not followed (`request`: its key): what was accepted there stands on a design that
is asked to change. The sessions cannot read the ledger or the record of another module, so the words of the person
carry the requests with them: `concept --reply "..."` gives the concept every open request whose connection is as it
was, and `cad M05 --reply "..."` gives that module the requests the concept has answered and it has not followed,
each in full (key, the two modules, the connection, what and why) with what makes it count as answered. The words
of the person decide which of them are taken up; the agent says for each what it did. Only the two modules and the
connection are named; the other modules keep what they have. A request ends in one of two ways: closed as above, or
`withdrawn` because the module that asks took it out of its record. One that the design already meets (a module
drawn anew may repeat a request its description already answers), or one that is about no connection (a strip to
keep free), ends the second way: `cad M04 --reply "..."` to the module that asks. The ledger reads results (a
connection changed, a CAD changed after the answer, a route is there); whether the content of a request was taken up
it cannot see: that is for the check of the connection and for the person who reviews.

### The stage 3 questionnaire as a review

Stage 3 does not interview the person: it proposes, and the person reviews. Every question of `kinematics.json` and
`dynamics.json` comes with the system's own answer:

```
"proposed": {"answer": <in the form of `answer`> | null, "text": "...", "basis": B, "from": "<where it comes from>",
             "evidence": [{"id": "E03" | "M02-E01" | null, "title": "...", "url": "...", "page": "..."}]},
"joint": "<the joint the question is about>" | null,
"answer": <the proposal, filled in>, "answered_by": "proposal"
```

A program that shows the questionnaire lets the person move the joints, writes `"seen": true` into a question the
person opened or whose joint they moved, and when the person changes an answer writes the new `answer` and an
`answered_by` other than `proposal`. A question whose proposal is `null` must be answered (`"unknown"` is an answer);
`sim --submit` by the person waits while a kinematics question is empty.
`sim --submit` applies the questionnaire; while a proposal stands untouched the command waits for it. What was
looked at and left is applied as the person's answer. A proposal nobody looked at is applied as a design value, and
where the answer would confirm a grouping, a joint, the up axis or the motion sequence it is kept as inferred
(status `kept` in `round<t>/applied.json`): nothing is called confirmed that nobody saw. With `--by NAME` no person
is there: `received.json` names the sender, an empty answer is marked `answered_by` `unattended` (a kinematics one is
filled in as `"unknown"`, a dynamics one stays empty: status `skipped`), and none of the answers counts as a person's. After every round the tool takes a row of the contract
back to `inferred` when it is called confirmed without an answer a person gave or looked at (`logs/demoted.json`).

A question that was shown before and could not be applied comes back with `asked_before` (`rejected`, `kept` or
`unknown`) and `before` (`{answer, why}`), so that the person sees what became of it. In the review the number of
questions is not capped (`question_cap: 0` in module.json); the values of mass, effort, velocity and acceleration
are asked again with the system's value while no person has confirmed them. The motion sequence is one of the
questions: its steps `{joint, to, start_s | after, wait_s, speed, operation, wave: {amplitude, frequency_hz,
seconds}}` name the operation of the concept each belongs to, and the system level plays exactly these.

What the CAD record decides is written into the contract by the tool, not left to the agent (`rigid/couple.py`, from
`work/documents.json`, the digest of the trace): a motion that moves `with` another makes its joint a follower, `"mimic":
{"joint": <leader>, "multiplier", "offset"}` (ratio and sign from the two ranges and axes; the URDF has `<mimic>`, the
follower gets no question, no step and no drive of its own; `"mimic": false` is the person's word that it is not coupled),
and an orbit becomes a joint of type `orbit` with `"orbit": {"radius_m", "frequency_hz"}`, which the build writes as two
slides in series, `"<name> (u)"` and `"<name> (v)"` (limits -+ radius * 1.05) through a light link `"<child>__orbit"`: the
body keeps its direction and goes round when the two swing a quarter period apart. `report.json` lists them in `orbits`
(`{name, body, joints, radius_m, frequency_hz, normal}`), the joints carry `mimic` and `orbit`, and the build fails
(`checks_failed`: `coupling: ...`, `orbit: ...`) while the contract lacks what the record says.

A follower is of the kind of its leader: a slide follows a slide and a rotation a rotation. A motion the record couples
to one of the other kind (a jaw that a crank pushes) therefore does not become a follower. The tool leaves its joint on
its own: no `mimic`, `actuated`, the speed and the force of its drive from the leader's through the ratio of the two
ranges (an ideal transmission: speed times the ratio, force the torque over it), and in the motion sequence a step of
its own behind every step of the leader, to the place the record gives it there. The joint's evidence says so, and the
build fails (`sequence: ...`) while the sequence gives the leader a step in an operation and the joint none. Three
things this leaves out: the two joints move one after the other and not together; the drive of the joint stands in for
the linkage, which is not simulated; and a joint the person says is not coupled (`"mimic": false`) gets none of this.

`report.json` `dynamics` says for every mass and every drive value where it comes from: `{"bodies": {name: {"mass_kg",
"basis", "from"}}, "joints": {name: {"effort" | "velocity" | "acceleration": {"value", "used", "basis", "from"}}}, "counts"}`,
`basis` one of `source` (a document, or the person), `estimate`, `calculated` (mass from the parts' materials; acceleration =
effort / moved mass or torque / moved inertia) and `assumed` (the value the model uses in its place, written out; also
a value someone who is not the person filled in, `--by`: its evidence carries `"basis": "assumed"` until the person or a
measurement gives it). The
dynamics questions come with these values as proposals (`proposed.label` carries the four-word basis).

A submit whose answers are all plain (numbers, choices, steps, the proposals as they stand) is applied by the tool
itself, without an agent session (`logs/apply_round<t>_run.json` has `tool: true` and cost 0); anything in the person's
own words, a "no", a deferred question or a failed check goes to the session as before. So does a submit with a note
(`--note "..."`, the box beside Approve): the note is the person's words about the model, the session is given it and
says what it did about it. And so does a choice the agent asked with no patch for any of its answers: applied by the
tool it would change nothing, so the session acts on the answer, also when it is the one the agent proposed.

`result/review_record.json` (`cadtwin.review_record.v2`) keeps for every question `proposed`, `basis`, `final`,
`seen`, `changed`, `answered_by`, `by_person`, `status` and `why`, with `submitted` (`[{round, by, time}]`),
`demoted` and the counts. `result/open_values.json` (`cadtwin.open_values.v1`) lists every value of the final model
that no person confirmed, one row each with what the model uses in its place: `{what, field, state, value, used,
text, question, why}`, `state` being `rejected` (the answer could not be applied), `unknown`, `kept`,
`unseen_proposal`, `never_asked` or `assumed` (the tool's default), with their counts.

### system/scene.json and system/workflow.json

```
{"schema": "cadtwin.scene.v3", "units": "metres, up = +Z", "space": {...as in design.json...},
 "draft": false, "version": V, "from": {"concept": V, "cad": V, "sim": V, "tools": V}, "clearance_mm": 2.0,
 "routes": [{"module": "M01", ...a route of that module's trace, `path_m` in the coordinates of the space...}],
 "modules": [{"id": "M01", "name": "powder_doser", "kind": "new", "size_m": [w, d, h],
              "place": {"x": 0.2, "y": 0.2, "yaw_deg": 0}, "box_m": [[x, y, z], [x, y, z]] | null,
              "pose": [[...4x4, package coordinates to space coordinates...]],
              "package": "modules/.../result/package" | null, "review_data": "modules/.../review/review_data.js" | null,
              "urdf": ["robot.urdf"], "detachable": ["<body>"],
              "asset": {"robot": "ufactory_xarm6", "name": "...", "pose": [[...4x4...]], "reach_m": 0.7,
                        "tool": "xArm Gripper", "review_data": "system/arm/M01_review_data.js",
                        "usd": "...", "urdf": "...", "cad": null} | null}],
 "item_types": [{"id": "I01", "name": "source_vial", "title": "20 mL source vial", "shape": "cylinder" | "box",
                 "size_mm": [28, 61], "mass_g": 20, "review_data": "system/items/I01_review_data.js" (only with a drawing)}],
 "items": [{"id": "I01.1", "type": "I01", "seat": "S03.1", "pose": [[...4x4, the centre of its bottom face...]], "on": "I01.1" (an item it stands on)}],
 "seats": {"S01": {"module": "M02", "body": "carriage"}, "S08": {"module": "M02", "body": "jaw", "holds": true}, "S20.1": {"item": "I01.1"}},
 "checks": [{"id": "S01", "check": "inside_space" | "under_height_limit" | "clear_of_each_other" | "moving_clear" | "seat_room" | "arm_ways" | "transfer"
                                   | "operation" | "clearance" | "grip_on_rider" | "end_state" | "workflow_shown" | "workflow_complete",
             "modules": ["M01"], "status": "pass" | "fail" | "unknown", "reason": "...", "level": "kinematic",
             "scope": "record" | "static" | "poses" | "path", "checked": 12,
             "select": {"row": 5, "t": 31.2, "module": "M02", "body": "lid", "item": "I01.1"} | {"module": "M01"} | null,
             "at_m": [x, y, z] | null}]}
{"schema": "cadtwin.workflow.v3", "seconds": 470.2, "samples": 4,
 "verification": {"level": "kinematic", "note": "...", "values": {"M02": {"source": 3, "estimate": 20, "calculated": 14, "assumed": 2}}},
 "scenario": null | {"X01": 3}, "loops": [...as process.loops...], "stopped": null | {"loop": "X01", "row": 72, "why": "..."},
 "steps": [{"n": 1, "label": "vial 1 · step 1 · O01", "step": 1, "sample": 1, "operation": "O01", "kind": "transfer" | "present" | "act",
            "text": "...", "module": "M05", "by": "M05" | "operator" | null, "item": "I01.1", "from_seat": "S06.1", "to_seat": "S01",
            "start_s": 0.0, "seconds": 16.0, "wait_s": 60 (inside seconds), "timed": "stated" | "moves" | "default",
            "loop": "X01", "round": 1, "decides": {"loop": "X01", "met": true, "assumed": true} (a row of a repeat), "tight": true (a clearance failed),
            "state": "shown" | "collides" | "missing", "why": "..." | null, "check": "S24" | null,
            "cause": "concept" | "arm" | "no_model" | "no_step" | "target" | "apart" (a missing row: what is missing, see verification.json `problems`),
            "meets": "M02 lid" (only when it collides),
            "arm": {"grip": "top" | "side", "turn_deg": 90, "path": "straight", "approach": "folded, the other way round", "t_at": [t0, t1],
                    "pads": {"closes_on": [{"item": "I04.1", "wide_mm": 29, "over_mm": 14}] (`passes` when it is locked on the item),
                             "item_wide_mm": 28, "above_top_mm": 9, "on_item_mm": 6, "of_mm": 30} (only when the pad faces do not lie on the item alone)}
                   (a row the arm carries out),
            "nearest": {"mm": 0.4, "item": "I02.1", "module": "M02", "body": "lift", "t": 23.7} (a body that passes an item closely),
            "moves": [{"module": "M02", "joint": "carriage_slide", "from": 0.0, "to": 0.22, "start_s": 0.0, "seconds": 2.0},
                      {"module": "M02", "joint": "tap", "wave": {"amplitude": 0.001, "frequency_hz": 20}, "start_s": 2.0, "seconds": 3.0},
                      {"module": "M04", "joint": "shake (u)", "wave": {"amplitude": 0.002, "frequency_hz": 25, "phase_deg": 90, "ramp_s": 0.5},
                       "start_s": 0.0, "seconds": 600} (and the same for "shake (v)" with phase_deg 0),
                      {"module": "M04", "body": "table", "orbit": {"radius_m": 0.002, "frequency_hz": 25, "normal": [0, 0, 1]},
                       "start_s": 0.0, "seconds": 60} (only for an old package whose orbit has no joints)]}],
 "missing": [{"row": 37, "step": 7, "operation": "O10", "why": "..."}],
 "end_state": [{"item": "I01.1", "wanted": "S07", "at": "S07.1", "ok": true}],
 "carries": [{"row": 2, "operation": "O02", "item": "I01.1", "by": {"module": "M02", "body": "finger_left"} | {"arm": "M05", "body": "..."} | {"set": true},
              "t0": 31.2, "t1": 38.9 | null, "from_seat": "S04", "to_seat": "S05", "pose": [[...4x4 where it is set down...]]}],
 "tracks": {"I01.1": [{"t": 0.0, "on": {"module": "M04", "body": "base"} | {"arm": "M05", "body": "xarm_gripper_base_link"}
                                      | {"item": "I01.1"} | {"world": true}, "held": true (that body carries it),
                       "pose": [[...4x4 in the space at t...]], "rel": [[...4x4 on what `on` names...]]}]},
 "arm": {"module": "M05", "joints": ["joint1", ..., "drive_joint"], "frames": [[t, q1, ..., q6, gripper], ...]},
 "holds": [{"item": "I01.1", "body": "xarm_gripper_base_link", "t0": 4.2, "t1": 9.9, "pose": [[...4x4...]]}]}
```

Both files are written by `system.py` from the concept and the packages, without an agent session. A module without
a package has `package: null`: one whose stage 3 is not finished is shown by its CAD (`review_data`, the meshes of
its newest review page) at `pose`, one without CAD (existing equipment) as the box `size_m` at `place`. `box_m` is
the box of the module's CAD in package coordinates. `pose` is the identity when the CAD was drawn in the coordinates
of the space (the middle of `box_m` lies inside the declared footprint at `place`); otherwise it sets the middle of
that box on `place` and its lowest point on the floor.

A module moves only in its own operations. When the way of the arm meets a body that a joint of its module moves, the
row and its `transfer` check carry `blocked_by` (`[{module, body, joint, follows, how: "driven" | "mimic" | "passive",
operations, unbound, at}]`): the operations of the batch that move that joint and where it stands, or that none does
(the process lacks the action that frees the seat; `unbound` counts the steps of the module's motion sequence that
move it and name no operation), or that it moves by contact only, which the replay does not play (not supported).
`unplayed` of workflow.json lists, per module and joint, the steps of its sequence that name no operation.
In the problem list a row whose shown way meets such a body that no operation moves is `transfer_blocked`: it goes back
to stage 1 for the missing action (`confirmed`), with the CAD of that module under `also`. A body an operation does
move, one met only on another way that was tried, and one that moves by contact only stay an ordinary `transfer`
problem (layout and order, a candidate). The check of a CAD says it
earlier, from the record alone: in a module others hand items to (`handovers` of module.json), a motion that only
steps without an operation move is listed as `motions_never_played`, which leaves the `motion` criterion open.

The items of the concept stand in the scene one per seat that is filled when a batch starts, a seat on an item
included (`on`). A kind whose `file` in the concept is a STEP drawing in the project (`input/files/...`) also has
`review_data` in `item_types` (`system/items/<id>_review_data.js`, one body, as drawn, lengths read as mm, the
middle of the bottom of its box on the seat). Any other kind is shown as the cylinder or box of its `size_mm`; in
Isaac Sim every item is that simple shape. `seats` says what each seat is on: the body of its module right under the
item (an item on it goes with that body when a joint moves it), or the item that carries the seat. A seat with
nothing of its own module under it names the body of another module that stands there by the same test (`module`
is then not the seat's module: the clip of a rack that a pusher of its neighbour sets a part into); such a seat
stays where it is in the space and does not go with that body. `holds` marks a
seat where that body has no surface under the item's bottom face: the item does not stand there, the body holds it
(a cap in the jaws of a capping head); its track is `held` while it is there and `carries` has a row for it.

The workflow is one whole batch, row by row, as `process` of the concept lists it. Every row is carried out with
what the assets have and with nothing else, and its `state` says how far that went:

- `shown`: the joints, the arm and the items of the assets carry the row out.
- `collides`: they do, and run into something (`meets`, `why`); the motion is shown all the same.
- `missing`: nothing in the assets carries the row out (`why`; also listed in `missing`). The item is then set on
  its next seat, so that the rest of the batch can be followed.

Who carries a row out:

- The operator: the item is set from seat to seat; no check.
- The robot arm of a module (`robots/<id>/robot.json` has `kinematics`): `arm.py` plans the way, from above or from
  the side as the operation says; for a `present` it is held over the place, turned by `tilt_deg` for `hold_s`. In
  the way stand the bodies of every module at the joint values they have at that moment (points about 3 mm apart on
  their surfaces, from the data of the newest review page), the placed components of a module without a model as
  boxes, and every other item where it stands; the pocket of the item's own seats is left out of boxes and items.
  The arm from its second link on (each link's mesh as eight boxes), its gripper as wide as on the approach and the
  item in it must meet none of them on the ways to the item, with it, and back to rest. When every way that was tried
  (turns of the gripper, straight or around the base, several heights) meets something, the first is shown and the
  check names what each met. The empty arm comes to the item straight in joint space; when that meets something,
  folded to its home pose (`kinematics.home` of its record), turned and out again; when that does too, the same with its first joint going round the
  other way; when every one of them does, and on the way back to rest too, over what is in the way: at the height of
  the higher end to the other end, then straight down (`arm.approach` names the way when it is not the straight one).
  Only the first robot arm of a design is planned; the arm against itself is not checked.
  Where the pad faces of the gripper lie on the item is planned, not tested: a row says so when they do not lie on
  the item alone (`arm.pads`, and in the words of its check). `closes_on`: something that stands on the item, is
  wider than it along the line the fingers close along and reaches into the height of the faces, so the pads meet
  it before the item (how wide, and how much of the faces it takes). `above_top_mm`: the middle of the faces, the
  point the plan holds an item with, lies above the item's top (a low item whose bottom the finger tips do not pass),
  with `on_item_mm` of the `of_mm` of the faces on it. Lengths are compared as they are and nothing is decided: the
  check of the row stays what its path makes it, and whether the grip holds is seen in Isaac Sim. A grip that fails
  there carries this sentence of its row in the trace (`problems`).
  One thing is decided, in a check of its own (`grip_on_rider`, one for an item, what stands on it and the seat it
  stands on, with the rows): pad faces that close on something wider that stands on the item do not hold the item, so
  the check fails and goes back to the concept, unless the design says that the thing is locked on the item there
  (`locked` of the seat on the item: a screwed cap). Then the two are taken as one (`passes` instead of `closes_on`,
  the check passes), the tracks and the job say so (`on.locked`, `attach[].to.locked`), and the runner keeps the
  gripper from colliding with what is locked on for as long as it is, so that the pads close on the item under it.
  Three things this does not show: the weight of what is locked on is not in the grip (it is set where the item
  under it stands, as everything that stands on an item is); pad faces that lie on the locked thing alone hold
  nothing (`on_item_mm` 0 in the row); and while it is locked on, a collision of the arm with the locked thing is
  not seen.
- A module: the steps of the package's motion sequence that name the operation, in their order, each joint from where
  it stands to the step's `to` (the step's `speed`, else the joint's velocity limit, else 2 s), then its `wave`. A
  joint whose motion the CAD's explanation says moves `with` the step's motion, and that the sequence never names,
  goes along by the same value at the same time (the second finger of a gripper; its own entry in `moves`). An
  orbit the CAD explains for the operation moves the body the contract joins by a fixed joint of the motion's name
  (`moves[].orbit`; a viewer draws it, the model has no joint for it). An item the module hands from one of its seats
  to another goes over at the last moment it is nearest its new seat; the two must come within 5 mm. When they never
  do, a body of the module may carry the item: one that stands to the item at one moment as it stands to the new
  seat at a later one, and is within 5 mm of the item's surface when it takes it (of several: the nearest to the
  surface, then the nearest fit, then the longest carry). The item's track then names that body from the moment it
  takes the item to the moment it sets it down; when nothing is under the new seat, of this module or of another (a
  place where the item is held), the item stays on that body until a later row takes it on; when only a body of
  another module stands under the seat, the item is let go there and stays at that place in the space (in Isaac Sim
  a loose body) until a later row takes it. Else the row is `missing`. The CAD explains such a
  carry once, for the first seat of a row or grid of seats; for the n-th seat the slide of the module that runs along
  the row ends that much further where the item is taken or set down (the move carries `for_seat: true`, the row
  `for_seat` with what was changed, and the row's note says the target was worked out from the places of the seats);
  when no slide of the operation runs along the row, or its range does not reach, the row stays `missing` and says so.
  Every joint move is looked at every 5 mm (0.05 rad) of its travel, at least at five places: there no body of the
  module may reach more than 1 mm into an item standing in it (the body it stands on, the
  one that carries it and the one it goes to aside), else the row `collides`. A row that passes carries `nearest`
  `{mm, item, module, body, t}` when a body that only passes an item comes within 10 mm of it (nearer on the way
  than when the row starts and ends; not one that touches the item as it is taken or set down).

No joint moves that no step names: a lid over a seat stays shut until an operation opens it. A replay starts a move
at its row's `start_s` plus its own `start_s` and interpolates the joint from `from` to `to` over its `seconds`; a
`wave` swings the joint about where it stands: value + amplitude * env * sin(2 pi f tau + phase_deg), tau from the
start of the move, env rising from 0 to 1 over `ramp_s` and falling again at the end (1 without `ramp_s`). A joint that
follows another (`mimic` in the joints of the review data and of the report) has no move of its own: it goes where its
leader's value puts it. An orbit is the two waves of its slides, a quarter period apart, with the radius and frequency of
the model (`report.orbits`) and the time the concept states for the operation (else the time of the CAD's step); a step
of the CAD's explanation that states the same orbit again for the operation is not played again.

Time. A row waits `wait_s` (the concept's) before it acts and lasts at least the `seconds` the concept states; `timed`
says where its length comes from: `stated`, its `moves`, or a `default` of 2 s when neither is known. The rows of a repeat
are played round by round as the checker walks them (`loops`); whether a condition is met cannot be decided by the assets,
so the outcome is an assumption that is written out (`decides.assumed`, `scenario`), by default the `expect` of each repeat.
With an outcome that is never met the batch stops after `max` rounds: no later row is carried out, `stopped` says where,
and the checks `workflow_complete` and `end_state` fail. `system --scenario X01=3` replays the batch with another outcome
into `system/scenarios/<tag>.json` (the same form with its `checks`), leaving the result of the project as it is.

Carries. `carries` has one row for every time something takes an item: the arm (`by.arm`), a body of a module (`by.module`,
`by.body`), or nothing (`by.set`: the operator, or a row that is missing), with the moment it takes it (`t0`), the moment
it sets it down (`t1`, `null` while it still holds it when the batch ends) and where (`pose`). The tracks say the same per
item, `held` marking the time a body carries it.

Clearance. A body that passes an item it does not hold nearer than `clearance_mm` fails the check `clearance` of that row
(`tight`); when the body works on what stands on that item (it takes a cap off a vial) the check is `unknown`, because the
item is only its simple shape here.

`tracks` says where every item is: from each `t` on it keeps the pose `rel` on what `on` names (a body of a module
or of the arm as the viewer draws it at joint values zero, another item, or the space); `pose` is where it is in the
space at that `t`. `arm.frames` are rows `[t, joint values in the order of joints, gripper drive value]` over the
whole batch, to be joined by straight lines; the arm stands at home between its rows. A hold says that the item goes
with the body `body` of the arm from `t0` to `t1` and stands at `pose` after. The names of bodies and joints of the
arm are those of `asset.review_data`, a file of the same form as a review page's data: `bodies[{name, visual}]` with
the meshes at joint values zero in the frame of the arm's base, and `joints[{name, type, parent, child, axis, origin,
lower, upper, mimic}]`; `asset.pose` puts that frame in the space.

Every check of the scene is of `level` `kinematic`: places and paths only. Nothing here says that a drive is strong
enough, that a grip holds or that an item stays where it is set down; that is `dynamic`, and comes only from Isaac Sim.

`checks` say what was looked at (`scope`: `record` = statements compared, `static` = placed boxes, `poses` = single
poses, `path` = a planned way; `checked`: how many things) and where to look (`select`: the row and time, the module,
the body, the item; `at_m`). The first compare the placed boxes with the space and each other; `moving_clear`
repeats the stage 2 check of a module's own motions and stays `unknown` when that check could not look at one;
`seat_room` sets the simple shape of every item on its seat against the collision pieces of the module's package, the
joints as drawn, and fails for a seat a piece reaches more than 0.5 mm into (a simulator stands the item on the
collision pieces, not on the drawn shape, so such an item does not go down to where the replay puts it; level
`dynamic`); every
row has its `transfer` or `operation` check; `end_state` compares where the items stand at the end with the batch;
`workflow_shown` fails while a row is not `shown`. Forces, friction, timing and what happens to powder and liquid
are not looked at here.

`system/isaac/report.json` (`cadtwin.isaac.v1`) is written from what the Isaac Sim run brought back:
`{"of": <the system version it tested>, "runner": <the runner that moved and judged it>, "current": true, "windows": [[t0, t1]] (a job cut
out of the plan), "seconds": ..., "noise_mm": 1.0, "counts": {"ran", "skipped", "events", "released", "failed", "hard_failures"},
"compare": {"of", "applicable", "note", "counts"} (from system/isaac/compare.json of the same version, when it is there: the run against the real device's video),
"ran": [{"what": "...", "result": "...", "level": "kinematic" | "dynamic"}],
"skipped": [{"what": "...", "why": "...", "kind": "partial", "module": "M01", "row": 12, "joint": "...", "asked": ..., "ran": ...}],
"events": [{"id": "E01", "what": "...", "why": "...", "kind": ..., <the measured facts>, "review": {"verdict": "violation" | "not_a_violation" | null, "reason", "record"}}],
"released": [<events the review agent found no violation, with `released`>],
"failed": [{"what": "...", "why": "...", "level": ..., "kind": "entry" | "run" | "blowup" | "contact_report" | "carrier_filter" | "joint_not_found" | "hold" |
"attach" | "expect" | "move" | "wave" | "mimic" | "command" | "contact" | "arm_track" | "loose_part", "module": "M01" | null, "unmapped": true,
"entry": "<entry of the job>", "articulation": "<its URDF in that entry>", "joint": "...", "row": 12, "operation": "O05", "item": "I01.1", "with": "I02.1"}]}`
(`kind` and what it names tie a row to the design element it speaks about). Every row of the runner goes by its `ok`
alone: the runner holds no thresholds and no special cases beyond the simulator's position
noise (`NOISE_M`, 1 mm; an angle counts by what it moves at the extent of what turns), so `ok` True is `ran`, `ok`
False a failure of the run or the stage (`failed`: an entry that did not end, a body that flew off, a contact report not
read, an item, body or joint the stage does not have, a move not run; no review releases these), and `ok` None with
`event` what the code noticed above the noise with its facts (a contact pair with depth, force, time and the plan row;
a move that stopped short with what its body touched meanwhile; a held item that shifted or was set down off its place;
a loose part that moved; a wave off its amplitude or cycles; the arm off its frames). The events go once to the review
agent (`review.py`, stage `isaac`, scope `system`; the record is kept under `review/`), which says for each whether it
shows an error of the design or the assets (`violation`: it stays under `failed` with the agent's reason) or an intended
or normal behaviour of the device such as a press or an intended contact (`not_a_violation`: it moves to `released`).
Without an answer (the review off, no model, a result that is not current) an event counts as failed. `counts` keeps
both numbers: what the code flagged (`events`) and what is left after the review (`failed`). A row about a hold, an
attach or a contact names the row of the batch its time lies in when the runner did not say it. The module of a row about a joint is the one the job
names for that articulation (`owners` of the entry, which the runner copies into its result), never a piece of the
articulation's name: the
articulation of every module run alone is called `base`. A row the job ties to no module is `unmapped` and has no
module. A `skipped` row of kind `partial` is something the job ran a part of (a long turn of which the replay and the
job play `LONG_S` seconds, `asked` against `ran`; a wave of a job cut out of the plan): the part that ran is listed
under `ran`, and it does not show the whole. A follower is judged against what its leader itself went in the same
time; where the leader was not recorded and the joint test asked it for more than its speed limit, or the leader
stood still, the row is `skipped` (it cannot tell). `dynamic` rows have forces in
them: an item the arm held by friction, an item left to gravity after it was set down (how far it lies from where the replay
puts it), a joint that reached its target within the effort limit of its model, a wave whose amplitude and frequency were
measured, a follower that went along with its leader. `kinematic` rows are places only: an item fixed to the body that
carries it, a joint held by test gains because its model has no effort.

`input/view.json` of a project (`{"eye": [x, y, z], "target": [x, y, z], "up", "focal_mm", "aperture_mm": [h, v]}`, metres in the
coordinates of the scene) is the camera of the Isaac recording and goes into the job as `view` (`new --view FILE` or `input --view FILE` puts the file
there); without it the runner frames the scene itself.
For Isaac Sim the entry `system` of `system/isaac/job/job.json` carries the whole batch: `owners` (`{articulation:
module}`, in every entry), `moves` and `waves` of the
modules' joints (every drive target with the `effort` and `velocity` of its model, their `basis`, and `mimic` for a
follower; each move and wave with its `module`, the `row` and the `operation` of the batch it belongs to, and a move
that plays a part of a longer turn with `turn_of`, the end of the whole turn), `items` (loose bodies), `attach` (`{item, to: {urdf, link} | {item, locked}, t0, t1}`: an item goes with the body of a
module that carries it, or with the item it stands on), `sets` (an item set over without a motion), `expect` (where an
item must be after the row that sets it down: an item taken in one row and held through the next ones is looked at
after the row that lets go of it), `apart` (`{urdf, link, item}`: contacts the simulator leaves out, because the body
works on an item that stands on this one and the simple shape the simulator gives the item cannot say whether they
meet; the replay lists the same pairs as not decided) and, with a robot arm, `arm` (the rows, the kinematics and the arm's own USD from
`robots/<id>/usd`, copied to `job/assets`) and `holds`. `3_sim/simulator/isaac_motion.py` drives the joints to the
moves and waves (within the effort limit of the model where it has one, else with test gains), leaves followers to
their PhysX coupling, draws the arm along its rows without simulating it and grips the items with two pads on its
fingers that are pressed on by springs (the closing force is reached when a pad is held back by its stall distance, so
the item stands in the middle of the fingers), so that friction carries the item; a joint without ends is driven by its
speed; an item that a module carries is set
where that body stands, kept from colliding with that module while it goes with it, and is left to gravity when it is set down. Its report says per hold
whether the item was carried, per `expect` how far the item lies from where the replay puts it, per move whether the
joint reached its target, per wave the amplitude and frequency measured, and per follower how far it went with its
leader. What the batch has beyond that (the orbit of an old package without joints, a row that is missing) is listed
in the entry's `left_out` and comes back as `skipped` in the report, and so does every contact of `apart`.

The video is drawn after the physics, from the record the verdicts were made of: one image for every recorded frame
(`--fps`), at `--width` x `--height`. A job may ask for a lighter one with `video` at the top of `job.json`,
`{"every": 3, "subframes": 2}`: every third recorded frame only, played at a third of the rate so that a second of the
video stays a second of the run, with 2 ray-traced subframes an image instead of 4. Physics, the record and its
verdicts do not read `video`, and the job's hash (`of.job`, of its entries) does not change with it. The result says
what was drawn (`settings.video`, and `video_frames` of the entry: shown, recorded, fps). A lighter video is for the
runs between two changes; the frames a diagnosis reads are 960 px wide, so a video narrower than that shows it less.

A joint without an actuator that another module presses (a clip lever under a finger, a flap) is passive in its
model (`actuated` false, effort empty) and may have a `spring` (stiffness and damping) for how it comes back. Its step
in the motion sequence carries `"passive": true` and goes to where the press takes it, in the operation of the press.
The system takes it as a step of that operation and its replay moves the joint there, so the body that presses it
does not run into it; the Isaac job does not send it to the joint but asks whether the press takes it there
(`joint_expect`: the joint, where to, and the row's time). The runner holds a passive joint only with its spring (or
a weak return when the model gives none) toward its home, and judges each `joint_expect` as a row of `pressed`: it
passes when the press took the joint within a tenth of the way to where the plan has it during the row and the joint
stood at its home again when the record ends; else it is an event.

The contact report is read after every physics step: every pair of bodies that touch, with its least separation and
its force (the impulses of its points times the rate). A job may ask for it less often with `contacts` at the top of
`job.json`, `{"every": 4}`: the first steps, how the pieces stood before anything moved, and then every fourth. That
is faster where many pieces touch all the time, but a contact shorter than four steps can go unseen, and the deepest
reach and the largest force of a pair are those of the steps that were read. Without it every step is read
(`settings.contacts` of the result says which).

### system/verification.json (`cadtwin.verification.v1`)

Written by `system` with the assets, and again when a report of Isaac Sim is read in. It sets every requirement of
the request against what was checked for it and says what that amounts to. This is verification: whether the design
agrees with the request as written. Validation, whether the system serves what the person wants, is the person's
judgement; the file lists the decisions that stand for it.

```
{"schema": "cadtwin.verification.v1", "time": "...",
 "of": {"system": V, "concept": V, "cad": {"M01": V}, "sim": {"M01": V}},
 "results": {...what each result means...}, "links": {...what each link status means...},
 "counts": {"pass": 3, "fail": 0, "error": 0, "not_run": 5, "inconclusive": 2}, "linked": {"linked": 6, "partly_linked": 1, "not_linked": 2, "no_cad": 1},
 "selection": {"recommended": "K01", "picks": {...}, "states": {...}, "remaining": 3, "chosen_by": "agent" | "person", "asked": null, "accepted": null},
 "requirements": [{"id": "R01", "text": "...", "group": "workflow", "level": "must", "rev": 2, "accept": "...",
                   "verify": {"by": "replay", "at": "system", "conditions": "...", "method": "...", "checks": ["replay"], "for": "<mark>"},
                   "binding": "as_written",
                   "checks": [{"name": "replay", "stage": "system", "tests": "<what it compares>", "status": "pass" | "fail" | "unknown" | "not_run"}],
                   "bound": true | false | null (no check named),
                   "link": {"status": "linked" | "partly_linked" | "not_linked" | "no_cad", "modules": ["M01"],
                            "derived": [{"id": "M01-R02", "module": "M01", "text": "...", "parts": ["P003"], "status": "linked" | "not_linked" |
                                         "unresolved", "why": "..." | null, "rev": 1}]},
                   "functions": [{"id": "F01", "text": "...", "candidates": 3, "chosen": {"id": "F01-A", "name": "...", "stands": "kept"} | null,
                                  "modules": ["M01"], "parts": ["P003"]}],
                   "result": "pass" | "fail" | "error" | "not_run" | "inconclusive", "how": "tool" | "person" | null,
                   "checked": "records" | "positions" | "forces" (a pass by a tool), "outside": true (only a test on the real device shows it),
                   "why": "...",
                   "judged": {"requirement": "<mark of its statement and plan>", "criterion": "<mark of what counts as met>", "rev": 2, "design": "<mark of the design>",
                              "cad": {"M01": V}, "sim": {"M01": V}, "system": V | null, "isaac": V | null},
                   "evidence": [{"stage": "concept" | "cad" | "sim" | "system" | "isaac", "module": "M01", "check": "C05" | "parts" | "margin" |
                                 "unresolved" | "check of the CAD" | "safety notes" | "model" | "S03" | "replay" | "run",
                                 "kind": "record" | "sum" | "geometry" | "process" | "motion" | "selection" | "cad" | "replay" | "simulation",
                                 "name": "replay" (the name a plan can call it by; a row without one decides nothing),
                                 "status": "pass" | "fail" | "unknown" | "stated" | "error", "version": V, "file": "<path in the project>",
                                 "needs": 2, "has": 2, "unit": "..." (a margin), "reason": "..."}],
                   "problems": ["PB01"]}],
 "batch": [{"check": "end_state" | "workflow_shown" | "workflow_complete", "id": "S14", "status": "...", "reason": "..."}],
 "links_file": "links.json",
 "problems": [{"id": "PB01", "key": "<stable mark>", "severity": "fail" | "error", "found_at": "concept" | "cad" | "system" | "isaac",
               "kind": "collides" | "clearance" | "seat_room" | "row_no_step" | "margin" | "review_layout" | "drive" | "set_down" | "grip" | ...,
               "origin": "design" | "tool" | "open", "follows": ["<a later row about an item that failed after this one>"],
               "reason": "...", "checks": ["S31", "S46"], "rows": [2, 17], "requirements": ["R02"],
               "elements": {"module": "M02", "body": "...", "joint": "...", "operation": "O02", "operations": ["O02", "O04"],
                            "related_operations": ["O05"] (those that use the seat, or that the joint carries out), "item": "I01.1",
                            "seat": "S03", "parts": ["P006"]},
               "chain": [{"kind": "requirement" | "function" | "candidate" | "module" | "need" | "operation" | "joint" | "body" | "part" | "seat" |
                          "item", "id": "...", "text": "...", "module": "M02" (what belongs to a module), "via": "seat" | "joint" (a related operation)}],
               "back_to": {"stage": "concept" | "cad" | "sim" | null, "module": "M02" | null, "name": "stage 2 (CAD)", "why": "...",
                           "cause": "confirmed" | "candidate" | null},
               "fix": {"stage": "cad", "module": "M02", "args": ["--reply"], "text": "<the words recommended>", "paid": true,
                       "then": ["cad M02 --proceed", "sim M02", "system"]} | null,
               "no_fix": "<why no change is recommended, and what to do>" | null,
               "also": [{"stage": "sim", "module": "M02", "how": "...", "why": "..."}],
               "sent": [{"time": "...", "by": "person", "stage": "cad", "module": "M02", "action": "reply", "result": "applied" | "no_change" | "failed",
                         "from": {...}, "of": {...}}],
               "found_again": false}],
 "isaac": {"of": V, "current": true, "ran": 0, "failed": 0} | {"of": V | null, "current": false, "note": "..."} | null,
 "validation": {"decisions": [{"stage": "concept" | "cad" | "sim", "module": "M01" | null, "action": "accept", "by": "person" | "<name>",
                               "time": "...", "of": {...}, "current": true}],
                "by_person": 0, "on_behalf": 0, "validated": false, "note": "..."}}
```

The evidence of a requirement: the checks of the concept that name it; for every module that carries it, the parts
of its CAD that name it or what the module needs for it (`requires`), the margins and the unresolved entries of its
trace, the open findings of its CAD check and, for a safety requirement, whether the safety notes are answered; the
checks of the placed boxes for a requirement of the space; the rows of the replay that belong to its workflow step,
with the checks of those rows; and, when its plan names Isaac Sim, what the report of the run on this version says
about the rows of its steps and the modules that carry it (not the run as a whole). Each row carries the version of
what it was made on and the file it can be read in. A row that tests something a plan can name carries that `name`
(`batch`, `margin`, `replay`, `run`, ...); the others (where it is carried, which parts name it) are records and
decide nothing.

Two things are said apart for every requirement. `link` says where it is in the CAD: what its modules need for it
(`derived`, the entries of `requires` that name it) and the parts that carry each of those; `linked` when every one has
parts, `partly_linked` when some have, `not_linked` when none has or the CAD is not made, `no_cad` when no module that
is drawn carries it. `result` says whether it is shown to be met, and a link alone never makes it a pass. `checks`
lists the checks its plan names, each with what it compares and how it went (`not_run` when nothing has run it yet),
and `bound` says whether the plan was written for what counts as met as it stands now. The result is `fail` when a
check that speaks to it failed; `error` when a check or a run that speaks to it did not finish (a CAD check that
could not read the model, a run in the simulator that left no report), which says nothing either way; `not_run` when
none of the checks its plan names has looked at it yet, or, with `outside`, when only a test on the real device shows
it; `inconclusive` when it cannot be decided: its plan names no check, or names checks for an earlier wording of
`accept`; something it rests on is unknown, open or only stated; a named check has not run yet; `accept` states
something no check covers (`verify.uncovered`); a number of the CAD was worked out before the CAD was accepted against
the criterion as it stands; or the stage was accepted in the person's place, on another version, or before what
counts as met was changed. It is `pass` only when the plan names checks, was written for the criterion as it stands,
every named check ran and passed and nothing is left uncovered (`how` `tool`, with `checked` saying how far that
goes: `records` = statements and sums, `positions` = geometry and the replay without forces, `forces` = a run in the
simulator), or when the person accepted that stage on the version judged here and against the criterion as it stands
(`how` `person`). A safety requirement is never passed on the word of a record: a module that says it takes the
constraint up, and a CAD that answers its safety notes, are `stated`. `judged` keeps what the result was made against,
and `requirements` of project.json compares it with what is there now (`stale`; `of.tools` is the version of the tools
that judged, and a verdict that rests on a check of the system stage is stale once they have changed). A run of the
simulator counts only for the version of the system its job was made from, as the result of the job and the runner as
they are now: the job carries that version, the runner writes it into its
report, and a report of another version, of an earlier job or of another runner is kept as what it is
(`isaac.current` false) and decides nothing. What ran or was replayed in part does not pass the whole: the time of a
row whose turn the replay shows in part is that of the whole turn (`time`), less than one turn of it does not show the
turn (`replay` is then not decided), and a requirement whose rows the simulator ran in part, or which lie outside the
windows of a job cut out of the plan, is not passed by the rows that ran (`run` is then not decided, its evidence has
`partial`).
`validation.validated` is true only when every stage the person is asked to accept (stage 1, and the CAD and the model
of every module) was accepted by the person on the versions judged here; `validation.missing` names the stages no
acceptance is recorded for. A candidate of the chart that changes the way the request writes counts as allowed only
when its `agreed` is found word for word in the request or in a reply (`screen.agreed_by`: `request`, `person` or the
name that replied in the person's place).

### links.json (`cadtwin.links.v1`) and the way from a problem back to its stage

`links.json` in the project folder follows every requirement through the stages, with the ids of the elements and what
each of them does. `status` writes it again whenever a stage has changed it.

```
{"schema": "cadtwin.links.v1", "of": {"concept": V, "cad": {"M01": V}, "sim": {"M01": V}, "system": V | null}, "note": "...",
 "requirements": [{"id": "R01", "text": "...", "group": "workflow",
   "function": [{"id": "F01", "text": "<what must happen>", "modules": ["M01"],
                 "candidate": {"id": "F01-A", "name": "...", "how": "<its working principle>", "stands": "kept"} | null}],
   "structure": [{"module": "M01", "name": "<its title>", "kind": "new" | "existing", "how": "<the principle of the module>",
                  "needs": [{"id": "M01-R02", "text": "...", "parts": [{"id": "P003", "name": "...", "does": "<its function>", "body": "<body of the model>"}]}],
                  "parts": [...the parts that name the requirement itself...],
                  "ways": [{"id": "F01-A", "parts": ["P003"], "how": "<how these parts carry the candidate out>"}]}],
   "behaviour": [{"step": 3, "text": "<the workflow step>", "module": "M01", "per": "sample" | "batch",
                  "operations": [{"id": "O05", "kind": "transfer" | "act", "text": "...", "by": "M01", "item": "I01", "from": "S01", "to": "S02", "seconds": 120,
                                  "motions": [{"name": "lift", "joint": "<joint of the model>", "body": "<the body it moves>", "parts": ["P001"]}],
                                  "cad_steps": [4, 5], "rows": [{"n": 12, "sample": 1, "state": "shown", "check": null, "why": null}]}]}]}],
 "index": {"rows": {"12": {"operation": "O05", "step": 3, "sample": 1, "requirement": "R01", "module": "M01"}},
           "bodies": {"M01": {"<body>": ["P001"]}}, "joints": {"M01": {"<joint>": {"motion": "lift", "body": "<body>", "type": "prismatic"}}}}}
```

`function` is what the requirement asks to happen and the candidate taken for it; `structure` is what each module needs
for it and the parts that provide that, with the body of the simulation model each part is in; `behaviour` is the
workflow step, its operations, the motions that carry each out with their joints, the steps of the CAD record and the
rows of the replay. `index` leads the other way, from a row, a body or a joint of the model back to them.

`problems` of `verification.json` is what the checks found wrong, each followed back through these links: a failed check
of the concept, a number the CAD does not reach (`margins`), a failed criterion or an unfinished check of a CAD, a failed
check of the system level, and a failed row of the report of Isaac Sim. Rows of the batch that fail in the same way, and
the operations in which the same body of a model fails in the same way, are one problem. `chain` lists the elements from
the requirement down to the part or the item, and keeps the way from the failed check to the requirements and the
operations it concerns: a finding of the CAD review with the operation or the requirement it names, a seat with the
operations that use it and a joint with the operations it carries out (`via`), an item that ends in the wrong place
with the operation that moved it last. `back_to` names the stage where the cause lies and says why, and `cause` says
how sure that is. It is `confirmed` when the check itself measures the fault in what that stage owns: a check of the
concept, a margin, a criterion of the CAD review, a CAD check that did not finish, a seat the collision pieces narrow,
a joint the simulator does not find, an operation without a step or a motion, operations that do not connect, a
module larger than its envelope. It is a `candidate` when the check shows that something fails and the stage is where
the cause most likely lies (a part that meets an item, a clearance, a way of the arm, wrong targets, the end of the
batch, a drive, an item that does not stay where it is set down); the words of the fix then tell the session to find
out first whether the cause lies there. An item that leaves its place in the simulator names a narrowed seat only
when the check found that seat narrowed for that kind of item, and only as a candidate: another fault of the same
module is not named as its cause.

| what was found | goes back to |
|---|---|
| a check of the concept fails; modules do not fit the space or overlap; the arm has no free way; the operations do not connect; items do not end where the batch says | stage 1 (concept) |
| a module is larger than its envelope; a moving part meets an item or passes it too closely; an operation has no step, no motion or the wrong targets; a margin is short; a criterion of the CAD review fails; a drive does not reach its target in the simulator | stage 2 (CAD) of that module |
| the collision pieces of a model narrow a seat; an item leaves its place after it is set down and such a check names the cause; the simulator does not find a joint | stage 3 (simulation model) of that module |
| the report ties a finding to no design element | no stage; `no_fix` says what to look at |

`fix` is the change recommended for that stage: the command (`stage`, `module`, `args`) and its words, which say what
failed and where, which element it concerns and what it serves, and what must change and nothing more. The person
sends them as they are or writes their own: `python flow/run.py <project> cad M02 --reply "<words>" --problem <key>`.
`then` lists what follows before the check runs again (accept, the model, `system`), and `paid` says that the command
runs an agent session. `fix` is `null` when the finding says nothing about the design (a check that did not finish) or
names no stage; `no_fix` then says what can be done. For a seat the collision pieces narrow, `fix` is a command of the
tool without a session (`sim M02 --rebuild`, `paid` false, `text` null): the build of stage 3 is given the seats of the
module (`tools/seats.json`) and keeps the place of every item free at its seat (`report.json` `seats`), so a package
that narrows one was built before that, or a part is drawn where the item stands. Where the drawn shape leaves the
item more room beside it (a pocket wider than its item), the pieces are cut back out to that room (`carved[].margin_m`),
so the place is as wide in the simulator as it is drawn. `also` lists other ways (a value of the model through `sim --set`, a single row through `cad --fix`,
the concept). `sent` lists the changes already sent for the problem with what came of each (`result`); the problem
stays until `system` has run again and no longer finds it, and `found_again` says that a change was applied, the
system was built again and the problem is still there. `origin` says what kind of problem it is, so that a run
of the simulator that fails leads back into the design: `design` when it is traced to a stage (the cycle of change,
build and run settles it), `tool` when a step of the tools did not do its work (a check that did not finish, a joint
the simulator did not find, a run that stopped: nothing of the design follows, the tool is repaired), `open` when
something fails and no check ties it to a design element yet (what is found by looking belongs in a check). A
command is made only for a module the design has: a finding that names another one, and a row of the simulator the
result ties to no module (kind `unmapped`, a matter of the tools), is listed with `no_fix` and without a stage. An
item that leaves its place in a run is a problem; what fails afterwards with the same item, or with an item that goes
with it, before a row about it passes again is listed under it (`follows`) and read again once it is settled. Another
item, and the same item after a row about it passed again, is a problem of its own (`at_s` is the time of its first
row: later in the run is an order, not a cause; `elements.items` lists the items of rows that fail in the same way).
Each is followed back to the place the item was set into (the row
is found by its number or by the time): when the check of the CAD of the module that owns the seat lists that place as
too tight for the placing allowance (`seats_snug`), that is the cause, confirmed, with the words for `cad M --reply`;
when the system check finds the collision pieces narrowing it, the model is the candidate (`sim M --rebuild`);
otherwise no stage is named and the reason says what the record gives the place (`fits`). An item the arm did not take
along is `grip`, not `set_down`. `stages.system.problems` in project.json counts them:
`{"count", "fail", "back_to": ["cad M02"], "sent": {"<key>": [{"time", "by", "stage", "module", "action", "result",
"from", "of"}]}}`; `sent` is read from `decisions.jsonl` at every
`status`, so a change that was sent shows at once, while the stages it started are still running and the system is
stale.

The stage is chosen by rule from the kind of finding, not by a diagnosis of the geometry: a part that meets an item
goes back to the CAD of its module although the cause may be a seat of the concept, which `also` names. What happened
in the run and why is the work of the diagnosis of the run (above): its entries name the problems by their keys, and
the viewer shows its request in place of these words.

# The module runner (stages 2 and 3)

`run_interview.py` runs the three rounds for one module at a time; `run.py` calls it for the modules of a project.
It starts one coding agent (Claude Code or the Codex CLI) with the prompts in `2_cad/prompts/` and `3_sim/prompts/`, asks the person the questionnaire in the
terminal, builds the review pages and the final package itself, and keeps a record of every session. The server
does not depend on it: the same rounds can be run by hand, see [CADTwin MCP](https://github.com/SDLPARK/cadtwin-mcp).

## Requirements

1. Windows 11. The tool uses Windows job objects, file locks and process priorities.
2. Python 3.12 and the cadtwin environment (`uv sync --extra cad` in the `3_sim` folder).
3. Claude Code or the Codex CLI, logged in. `opus` and `sonnet` run through Claude Code, `gpt` through Codex.

## Set-up

Copy `paths.example.json` to `paths.json` (not committed) and set what differs on your machine. A key that is
missing or `null` keeps its default; without the file every default applies.

| Key | Meaning | Default |
|---|---|---|
| `code` | cadtwin code root; its `src` goes on `PYTHONPATH` of the MCP server and the builds | `3_sim` of this repository |
| `python` | interpreter that runs the MCP server and the builds | the one that runs the tool |
| `agent_env` | Python environment the prompts name for the agent's own scripts | the environment of that interpreter |
| `agent_env_codex` | the same for Codex; its sandbox user cannot read your user profile, so keep it outside | `agent_env` |
| `claude_bin` | the Claude Code binary (`claude.exe`, not a `.cmd` shim) | `claude` on `PATH` |
| `codex_dir` | folder that holds `bin\codex.exe` | `codex` on `PATH` |
| `claude_version`, `codex_version` | the CLI versions you expect: a Claude Code session of another version is noted as a problem, the Codex one is recorded | none |
| `parallel` | how many modules of a stage run at once (`cad`, `sim` without a module) | 4 |
| `isaac_runner` | the command (a list) that runs an Isaac job and brings its results back; `{job}` and `{results}` stand for the two folders (`isaac --yes`) | none: `isaac` is `unavailable` |
| `ffmpeg` | ffmpeg, for the frames of a video the person gives (`video.py`) | the one on `PATH`, else none |
| `forbidden_places` | folders the agent must not read | `[]` |
| `forbidden_words` | words the agent must not use in a shell command or be shown | `[]` |

Beside `run.py` and `run_interview.py` there are three helpers: `review.py` starts one read-only
session of the project's model on the rule checks that failed (and the events of an Isaac run), at most `CAP_USD` per
review; `SHAPE_REVIEW=off` in the environment switches it off (the tests do). `video.py <video> <out folder>` samples
a video into frames and contact sheets (`run.py` calls it for `--video`). `compare.py <project>` sets the frames of the
Isaac video beside those of the real one, operation by operation, after `isaac --yes` (above, "Commands").

## A module folder

```
<root>\A01_gripper\            <ID>_<name>; the id is letters followed by digits
  cad\gripper.step             one STEP file, or
  text\description.txt         a written description: round 0 makes the CAD, or
  picture\*.jpg                photos: round 0 makes the CAD from them, or revises the STEP file
  module.json                  optional, see below
  opus\                        one result folder per model, made by the tool
    round0\ round1\ round1_1\ round2\    questionnaires, review\review.html, READY and DONE marks
    work\  logs\               the contract and its history; prompts, event streams, run records, audits
    result\package\            URDFs, meshes, scene.json, report.json, the review page; result\DONE
```

`module.json` may hold `step_file` and `step_sha256` (which STEP file, and a check on it), `create_from` (`"text"`
or `"photos"`: there is no CAD and round 0 makes it),
`reference` and `envelope_mm` (`[width, depth, height, x, y]`: the
room stage 1 gave the module; the CAD check lists parts that reach out of it), `clearance_mm`, `repeats`,
`handovers` (`[{id, step, by, item, seat, does: "takes" | "sets" | "shows", grip, after, before}]`: the operations in which
another module takes an item from a seat of this one, sets one on it or shows one over it, with this module's own operation
before and after each; nothing of the module moves in them, so a part that must free the seat does so in `after` and closes in `before`),
`components_from_asset` (`[{id, name, robot, part, tool}]`: not drawn, they come with the robot), `seats` (`[{id, item, shape,
size_mm, at_mm, stack_mm, riders, clearance_mm, fit_mm}]`: the items that stand in the module and are not drawn; the CAD check sets each on its seat and lists
`seats_blocked`, a part in the item's room, and `seats_unsupported`, nothing carries the item) and `asset` (a robot its maker
provides, from `robots/`: the module's CAD holds only what is built around it, and `reference\robots\<id>\` has the
maker's files). A folder `<root>\reference_r0\` with notes on the
platform (`README.md` first) is copied as `reference\` into a module that is made from a text or photos. If it
holds a CAD library (`library\LIBRARY.md`, one file that lists the STEP files under `library\components\` and
`library\devices\`), the agent is told to search it, to open the models it finds and to design its own parts
from them, that a component which is exactly the part needed may be brought in with the fewest changes, that
devices are only to look at, and to name the models it looked at or brought in.
`"platform_notes": false` in `module.json` says that the folder holds the library alone.

## Commands

Run the tool in the folder that holds the module folders, or name that folder with `--root`. A call runs the
steps it can and stops where the person is needed; the same command goes on from there. In PowerShell, for
`A01_gripper` with `text\description.txt` and a `module.json` of `{"create_from": "text"}`:

```
function ri { & C:\path\to\shape\3_sim\.venv\Scripts\python.exe -I C:\path\to\shape\flow\run_interview.py @args }
ri A01 --model opus --prepare   # round 0: the agent draws the CAD and the tool builds its review page
ri A01 --model opus             # type a change ("make the jaws 10 mm longer") or press Enter to go on;
                                # round 1: the agent writes the questionnaire, you answer it here, it applies the
                                # answers; round 2: say what to fix or press Enter; then the package is built
ri status                       # every module and model
```

Without a terminal the same steps take options: `--reply "..."` (one reply in round 0 or 2), `--proceed` (no more
change), `--note "..."` (the memo), `--photo-revise yes|no`. `--retry`
runs a failed step again, `--restart` starts a model over (the old folder moves to `_old\`), `--lane 2` (1 to 16) runs a
second module at the same time. `PAUSE.json` next to the tool, `{"from": "<ISO time>", "until": "<ISO time>"}`,
keeps anything new from starting inside that window. The CAD is Python code (`work/cad/build.py`): no CAD program runs, so nothing is
shared between two modules and the sessions of every stage run side by side. `run.py <project> cad` and `sim` without a
module start each module as a process of its own on a free lane, `"parallel"` of `paths.json` at a time (default 4;
`--serial` runs one after the other); each has its module folder, its session, its temporary folder and its log
(`logs\<cmd>_<module>.log`), `logs\<cmd>_parallel_<time>.json` records when each ran and which failed, and the same
command with `--retry` runs only the modules that failed. `USAGE.json` next to the tool, `{"stop_at": 0.9, "start_below": 0.8}`,
keeps Claude Code sessions inside the plan: a session is stopped when a window of the plan (five hours, seven days) is
used to `stop_at` or the service bills extra usage (`usage_limit` in its run file; round 0 goes on in the same session
with `--retry` after the reset), and none starts while the last reading (`usage_seen.json`) stands at `start_below` or more.

## The rounds and their limits

| Round | What happens | Limit |
|---|---|---|
| 0 | One session makes the CAD from the text or photos, or revises the STEP file from the photos; the review page lists the changes. Then one session per change you ask for, or per set of cautions and parts you chose (`--fix`: 150 turns, 15 USD; only those parts change). A STEP file without photos skips this round. | none; Enter or `--proceed` goes on |
| 1 | The agent drafts the contract and writes a questionnaire. The tool shows the questions about the CAD first, then kinematics, then dynamics; you answer; the same session applies the answers and is told which checks of the review page's package failed (a functional space filled by collision shapes), to change the collision of those bodies. A further questionnaire follows when the answers change the model or kinematics questions were not shown yet. | 25 questions per questionnaire; up to three (`round1`, `round1_1`, `round1_2`); what was never shown is listed in `result\never_asked.json` |
| 2 | You look at the review page and say what to fix, or go on; a fix rebuilds the page. Then the tool builds the final package. | 2 fixes, 8 replies |

A Claude Code session ends after 120 turns or 15 USD (one that draws the CAD after 600 turns or 40 USD, one of stage 1
after 300 turns or 30 USD). No session and no build has a time limit. A session that draws the CAD and stops at one of these limits, or at the usage limit of the plan,
or whose process goes away before its turn is over (stopped by hand, a crash, a power cut), is not lost: what it made is kept, `status` asks whether to go on (todo `resume`, `cad.stopped`), `--retry` lets the
same session go on where it stopped, and `--restart` starts the module over.
`run.py <project> pause` holds what runs in a project, and `resume` lets it go on: an agent session is stopped within
seconds with what it made and goes on as the same session (it is told that it was paused), a package build is suspended
and goes on, and a step of another kind ends first (the pause then holds before the next session). The command keeps
running meanwhile; `status` shows the request (`running.paused`), and the time between is not run time (`wall_sec` of
the run file leaves it out, `paused` says how often and how long). A session runs under a 10 GB memory
cap over the tool's process tree, and waits until 7 GB are free. These limits and the model ids are constants at
the top of `run_interview.py`. Optional steps:

1. `--correct "<what is wrong>"` on a finished run opens a correction round like round 2, for a model that was
   compared with the real device in the simulator. The old result is kept as `result_before_c1`.
2. `--measure <file>` on a finished run applies measured values through `rigid_questions` and `rigid_apply`. The file is
   a `measure_table.v1`: `module`, `source`, `reopen` and `answers`, each with `rule`, `joints` or `bodies`, `answer`, `text`.

Keep answers short: an option number, a value with its unit (`200mm`, `90deg`), `unknown` if you do not know, and
one line in your own words where it helps. [answer_guide_en.md](answer_guide_en.md) has the details.

## Isolation and audits

1. Claude Code runs with `--restricted`, without user settings, memory or skills, with six built-in tools (and the two
   web tools in a session that may search the web) and the session's MCP servers (each has 120 s to start), and with deny rules for the other modules and models, the forbidden places and words,
   parent paths and the commands that kill processes. Codex runs in its elevated Windows sandbox: a sandbox user
   that can write only in the model folder, without network, user configuration, rules or sub-agents, and with web
   search only in a session that may search the web.
2. After every session the path audit reads all tool calls. A call that names a path outside the model folder, a
   parent path or a forbidden word is recorded; if it got an answer, the run is marked `logs\CONTAMINATED.json` and
   goes no further until the module starts over (`cad M01 --restart`, the button "Start over"). A correction round of a
   finished model (`sim M01 --reply`) whose session is flagged can instead be taken back (`sim M01 --retry`, the button
   "Take back"): the result from before it is the result again and its contract the draft, what the round left goes to
   `work/round<c>_taken_back_<time>/`, the flag stays as `logs/CONTAMINATED_<c>.json` with `taken_back`, the decision
   is `take_back`, and the next words to the model's session first say that its last turn was not kept. A result too
   large to show that Claude Code saved in the session's own folder (`~/.claude/projects/<folder>/<session>/tool-results`)
   is the session's own: neither the notice nor an attempt to read it counts as a reach. The folder stays closed to the
   session like the rest of the Claude Code folder. The kill audit records every command that stops a process and whose it was.

On Windows this detects more than it prevents. The shell of Claude Code is not sandboxed, so a script can get
around a deny rule, and the Codex sandbox can read the whole disk. The audit reads command text and can miss a
path that a script puts together. Keep material the agent must not see off the machine.

## Test

`3_sim\.venv\Scripts\python.exe -I flow\tests\test_flow.py`, from the repository root, runs the whole module flow and a
project through `run.py` in a temporary folder with fake sessions, builds and inventories, and checks the settings. It starts no agent, CAD
program or network connection, so it does not show that a real session works. Beside it, `test_concept.py`,
`test_sim.py` and `test_system.py` check the times, repeats, carries and drive values that are handed from stage
to stage, and `test_method.py` what a design review asks: the acceptance of each requirement, open values, the ways
not taken, the fit of a device, the review criteria of a CAD and `verification.json`; `flow/tests/test_chart.py` for the
chart of candidates: how they stand, the combinations, the recommendation, the record of the order and the way to the CAD;
`flow/tests/test_links.py` for `links.json`, the problems, the stage each goes back to and the fix recommended.
`flow/tests/test_isaac.py` checks, without Isaac Sim, how the runner reads a recorded run (`judge` of
`3_sim/simulator/isaac_motion.py`, also reached with `--rejudge <entry>_timeline.json job.json`): a joint move is the
signed travel along its axis, followed turn by turn, so a lost turn, a wrong direction and a joint that stood still
are events with their shortfall and what the body touched meanwhile; a wave is read over its whole length (amplitude
and cycles, and two slides a quarter period apart as one circle with its radius and turns), and what a cut job did not
run is not passed (`planned_s`, `not_run_s`); an item that is carried is read by the change of its pose in the frame of
what holds it and by where it is set down; a row says whether it was read under forces or fixed to a body (`level`,
`held`); a command over the speed limit of a drive is an event of its own (`drives.infeasible`, kind `command` in the
report of the flow); a contact pair deeper than the noise is an event with its facts, while an item and the module
that carries it make no row for the time it is carried (what the two do before and after is a contact like any other),
nor do an item and the gripper that holds it or two stacked items; a body that flew off, a contact report not read or
without the arm (it was drawn and not simulated), a part of the run the runner could not judge, a run that stopped
before its plan ended, an attach of the plan that was never made and a joint the stage does not have are failures; and a run with a failed row ends with exit code 1, a run with events alone with 0. The plan gives a joint
move at least pi/2 times its travel over the speed limit, because the runner eases a move in and out, and an `attach`
row carries where the plan has the item then (`at`). `flow/tests/test_pycad.py` checks the CAD as Python code: a fake
session writes real code, the tool makes the CAD again from it, lists the parts and says which part is which after a
change, and the modules of a stage run side by side as processes of their own. `test_identity.py` tells which part
is which after a CAD was made again by the solids themselves, not their hashes; `test_motion.py` follows one place
of an item from the grip to the set-down through `arm.py`, the concept and the runner's pads, the rest pose and the
tool points the robot records state, and the actions a hand-over asks of the module that owns the seat; `test_requests.py` checks what the CAD of one module asks of
another (`change_requests.py`); `test_trace.py` what a failed run is traced to and what a result still stands for
(the module a row belongs to, failures that do not follow from each other, a run that covers a part of what was asked,
results made by other tools). `flow/tests/test_review.py` checks that the events of a run go
to the review agent once and come back as `released` or `failed`. `3_sim/tests/test_seats.py`
checks that a package built with the seats of its module keeps the place of every item free (`report.json` `seats`).
