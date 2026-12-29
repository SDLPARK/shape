# flow

`run.py` takes a project from a written request to simulation assets, one step per call. Each stage is one coding agent (Claude Code or the Codex CLI) with the prompt of its stage folder.

```
concept   request -> requirements, concept, layout, module descriptions     (1_concept/)
cad       module description -> Python CAD, STEP, bill of materials, trace  (2_cad/)
sim       CAD -> rigid-body package through a questionnaire                 (3_sim/)
system    all modules -> scene, batch replay, verification, Isaac Sim job
isaac     Isaac Sim result -> report and diagnosis
```

`--goal build` designs a new set-up; `--goal twin` turns an existing one (`--step`, `--photos`, `--video`, `--description`) into simulation assets.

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
python flow/run.py <project> toolfix [--problem KEY --note "..."]   with SHAPE_TOOLFIX=on: an agent fixes the causes the diagnosis places in the tools; runner changes stay in <project>/runner
python flow/run.py <project> extension <id> plan|run   an extension that is on in the project: what it would compute, or its run on the finished system (below)
python flow/run.py <project> pause | resume     hold what runs in the project (an agent session, a package build), and let it go on
```

A call runs what it can and stops where the person is needed; `status` shows the to-do.

- `--reply "..."` a change request or an answer; `--proceed` accepts and goes on; `--retry` runs a failed step again. `--retry --reply "..."` goes on with a first concept or a first CAD that was stopped, with what the person asks for.
- `--fix FILE`: `{"items": [{"caution": "K01", "how": "..."}, {"part": "<name>", "how": "..."}, {"check": "<list>:<id>", "how": "..."}]}`.
- `sim --set FILE`: `{"values": [{"rule": "limits", "joint": "<name>", "answer": [lower, upper], "text": "..."}]}`; rules `limits`, `home`, `effort_velocity`, `acceleration`, `mass`, `motions`.
- `--problem KEY` ties a change to a problem of `system/verification.json`; `--diagnosis D01` marks a reply as the request of a diagnosis entry.
- `--by NAME` records that NAME, not the person, made the decision (`decisions.jsonl`).
- `concept --keep M01` keeps a module's CAD through a change of the concept.
- `--json`: the last line printed is `{"ok", "message", "todo", "stages"}`.
- `--no-web` turns off web search. PDFs are saved by the agent with `tools/fetch.py <address>` (needs `pypdf` in the agent environment).
- `--video FILE` is sampled with ffmpeg into `input/video/`.
- `SHAPE_MOTION=on` turns on the experimental motion scripts (`system/motion/`); `SHAPE_REVIEW=off` turns off the review sessions. `SHAPE_TOOLFIX=on` lets an agent fit the Isaac Sim runner to a design before its first run and fix it after a diagnosis (`.claude/skills/shape-runner/SKILL.md`).
- To stop a command, end its process tree (`taskkill /PID <pid> /T /F`, `running.pid` in project.json), then `--retry`.

## Extensions

An extension is a folder with an `extension.json` (`shape_extension.v1`: `id`, `name`, `title`, `version`, `entry`, and optionally `python`, `stages`, `env`, `tools`, `models`, `setup`, `needs`). `flow/extensions.local.json` lists the ones of this machine: `{"extensions": [{"path": "C:/.../shape-materials"}]}`; Claude 3D Builds (`flow/builds3d`) comes with SHAPE. `<project>/extensions.json` says which are on: `{"on": ["materials"]}`. An extension that names models in `models` (`["claude-opus-5-6"]`) works with these and their later versions only: it is on from the start in a new project on one of them, cannot be switched on under another agent, and goes off when the project changes to one.

**Claude 3D Builds** draws the made parts of the CAD stage. It works only with all of these: the project runs on Claude Opus 5.6, Sonnet 5.6 or later; your Claude plan is Pro, Max or Ultra (3D Builds is a [beta](https://support.claude.com/en/articles/19151300-get-started-with-claude-3d-builds) of these plans); Claude Code is 2.1.281 or newer and logged in with that plan; Node.js is 22 or newer. Switch it on in the CAD view (Detail, Extensions): the page checks these (`needs` in `extension.json`) and says what is missing. The first time, Claude Code opens in a window of its own and brings the CAD engine of 3D Builds from your own account to `~/.shape/extensions/builds3d`; this takes a few minutes and makes one private artifact in your account, "SHAPE engine". Agents of SHAPE run with `claude -p`, where Claude Code has no artifacts, so they use this copy and are told to by `prompt.md`. The files of the engine are not part of this repository. To bring a newer engine, delete that folder and switch it on again. `setup` in an `extension.json` names the words for Claude Code; they end with `take.py`, which checks what came and writes `ready.json`.

- SHAPE starts `<entry> prompt|plan|run --project <project>` as a process of its own. Lines `PROGRESS {"scene": "..", "done": 0.35, "text": ".."}` show how far it is; the last line is the result as one JSON object.
- While it is on, its `env` goes to the programs the stages start, and what `prompt --stage sim` answers goes to the end of the instructions of the simulation agent. A model made before it was switched on or off is out of date; `sim` opens a correction round for it.
- An extension with the stage `cad` gives the agent that draws the CAD a tool: the files it names in `tools` are copied beside `tools/cadkit.py` of the module, and what `prompt --stage cad` answers goes to the end of each instruction that draws or changes the CAD. It is switched in the CAD view, and used from the next drawing or change on; a finished CAD stays as it is.
- An extension with the stage `system` gets its plan from an agent: before the first run on a version of the system, a session that only reads answers `prompt --stage system`, and `plan --answer FILE` takes the answer and says in `open` what is wrong with it; the agent is asked once more for that. `--reply "..."` has it planned again as the person asks. Without an agent (`SHAPE_REVIEW=off`) `plan` finds by itself what it can. Each session is kept in `system/<id>/session_N.json`.
- Its run writes `system/<id>/results/report.json` (`measures`: `scene`, `name`, `value`, `unit`, `note`; `warnings`; `scenes`: `id`, `title`, `status`, `note`) and videos; `system/<id>/state.json` keeps what it was made from.

## Project folder

```
<project>/
  project.json                 index and state (below); rewritten by every command
  input/workflow.md            the request: the workflow, the space, the budget, the power, environment and safety (a twin: the description of the device)
  input/files/                 optional attachments (a sketch or a photo of the space, the video)
  input/video/                 the frames and contact sheets of the video, frames.json (made by flow/video.py)
  input/vendor/                CAD files a person downloaded for bought parts (the `to_get` column of bom.csv); every CAD session sees them in its input/vendor/ and uses them as they are; a .shape file leaves them out, as every vendor folder, and draws each part whose `share` is false as a box of its outer size
  concept/                     stage 1 (a twin: the plan; reference/modules.json lists the modules and their models)
    design.json                the one state of the concept: requirements, modules, links, layout, checks
    system.md                  written from design.json: the whole system on one page
    descriptions/M01_<name>.txt   written from design.json: one module, the input of stage 2
    logs/
  modules/M01_<name>/          one folder per module that needs CAD (a module folder of run_interview.py)
    text/description.txt       the description of stage 1, or the person's own
    <model>/round0/            stage 2: review page of the CAD
    <model>/<name>_revised.step, bom.csv (one row per bought product, with quantity and its CAD pieces), work/trace.json
    <model>/round1, round1_1, round2/   stage 3: questionnaires and review pages
    <model>/result/package/    stage 3: URDF files, meshes, scene.json, report.json, the review page
    <model>/result/review_record.json   stage 3: what was proposed, what the person looked at and changed
    <model>/result/open_values.json     stage 3: every value of the model that no person confirmed
    <model>/work/cad_gate.json          a given CAD: the verdict of the gate before stage 3 (with work/cad_check.json)
  extensions.json              the extensions that are on in this project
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

Ids are never renumbered: requirement `R01`, module `M01`, module requirement `M01-R01`, part `P01`.

| File | Schema |
|---|---|
| `project.json` | `cadtwin.project.v3` |
| `concept/design.json` | `cadtwin.concept.v5` |
| `modules/M../<model>/work/trace.json` | `cadtwin.trace.v3` |
| `system/scene.json`, `system/workflow.json` | `cadtwin.scene.v3`, `cadtwin.workflow.v3` |
| `system/verification.json` | `cadtwin.verification.v1` |
| `links.json` | `cadtwin.links.v1` |
| `system/diagnosis/<version>/diagnosis.json` | `cadtwin.diagnosis.v1` |
| `input/video/frames.json` | `cadtwin.video.v1` |

A requirement's verification names checks from a fixed list: `cost_sum`, `power_peak`, `space`, `batch`, `batch_end` (concept), `margin` (cad), `model` (sim), `layout`, `replay`, `end_state`, `time` (system), `run` (isaac).

## Module runner

`run_interview.py` runs stages 2 and 3 for one module; `run.py` calls it for every module of a project. Windows 11, Python 3.12 (`uv sync --extra cad` in `3_sim`), Claude Code or the Codex CLI logged in.

Copy `paths.example.json` to `paths.json` and set what differs on your machine:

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

```
function ri { & C:\path\to\shape\3_sim\.venv\Scripts\python.exe -I C:\path\to\shape\flow\run_interview.py @args }
ri A01 --model opus --prepare   # round 0: the agent draws the CAD and the tool builds its review page
ri A01 --model opus             # type a change ("make the jaws 10 mm longer") or press Enter to go on;
                                # round 1: the agent writes the questionnaire, you answer it here, it applies the
                                # answers; round 2: say what to fix or press Enter; then the package is built
ri status                       # every module and model
```

Without a terminal: `--reply "..."`, `--proceed`, `--note "..."`, `--photo-revise yes|no`, `--retry`, `--restart`, `--lane N` (1 to 16). A session ends after 120 turns or 15 USD (CAD drawing 600 turns or 40 USD, stage 1 300 turns or 30 USD). A session whose record has not grown for 90 min while the programs it started used almost no CPU is stopped, and the step fails so that `--retry` goes on with it; the viewer's Monitor shows what each session and step does now (`flow/live.py`, files in `<project>/logs/now/`). A run starts once 7 GB of memory is free (30 % of the memory where that is less, at least 2 GB) or after 30 min, and its later steps go on with half of that; on macOS it also starts while the system reports no memory pressure. [answer_guide_en.md](answer_guide_en.md) explains how to answer the questionnaire.

Claude Code runs with `--restricted`, without user settings or memory, and with deny rules for other modules; every session's tool calls are audited afterwards. This detects more than it prevents: keep material the agent must not see off the machine.

## Tests

```
3_sim\.venv\Scripts\python.exe -I flow\tests\test_flow.py
```

The other `flow/tests/test_*.py` and `2_cad/tests/test_cadkit.py` run the same way. No agent, CAD program or network is used.
