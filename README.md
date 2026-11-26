<p align="center">
  <img src="docs/images/banner.png" width="100%" alt="SHAPE">
</p>

<p align="center"><strong>An agentic workflow for self-driving laboratory hardware design,<br>from written requirements to CAD and simulation-tested assets.</strong></p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/agents-Claude%20Code%20%7C%20Codex-2B59E8" alt="Claude Code and Codex">
  <img src="https://img.shields.io/badge/CAD-Python%20%2B%20OpenCASCADE-1C1B18" alt="CAD as Python code">
  <img src="https://img.shields.io/badge/Isaac%20Sim-6.1-76B900?logo=nvidia&logoColor=white" alt="Isaac Sim 6.1">
  <img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT licence">
</p>

<p align="center">
  <a href="#overview">Overview</a> ·
  <a href="#quickstart">Quickstart</a> ·
  <a href="#usage">Usage</a> ·
  <a href="#repository-layout">Layout</a> ·
  <a href="flow/README.md">Runner reference</a> ·
  <a href="https://github.com/SDLPARK/cadtwin-mcp">CADTwin MCP</a>
</p>

<p align="center">
  <a href="docs/media/shape.mp4"><img src="docs/media/shape_preview.webp" width="49%" alt="SHAPE highlights: a typed request, the concept, the CAD, the simulation assets, the Isaac Sim test, the trace back by ID and the final design"></a>
  <a href="docs/media/shape_guide.mp4"><img src="docs/media/shape_guide_preview.webp" width="49%" alt="Viewer guide: the screens of each stage, with what to enter and what to check"></a>
  <br><sub>▶ <a href="docs/media/shape.mp4">The film (3 min 15 s)</a>: a vial-preparation cell designed with Claude Opus, tested in Isaac Sim 6.1 · 
    ▶ <a href="docs/media/shape_guide.mp4">Viewer guide (1 min 41 s)</a>: what to enter and what to check at each stage</sub>
</p>

> [!IMPORTANT]
> Research preview. This workflow is used in the experiments for our paper (in preparation). File formats and commands may change before the public release.

## Overview

SHAPE (Self-driving laboratory Hardware design through an Agentic Planning and Evaluation framework) converts a written experimental workflow into a hardware design and simulation assets. The input specifies the experimental steps and constraints on space, budget, power and safety. A coding agent handles each stage, with user review before proceeding to the next.

| | Stage | The agent | You | What comes out |
|---|---|---|---|---|
| 1 | **Concept** | turns the request into requirements, functions, candidate solutions and a module layout | accept, or ask for a change | `concept/design.json`, `system.md`, one description per module |
| 2 | **Detailed design** | draws every module as Python CAD, with real parts, makers and sources | accept each CAD, or pick cautions to fix | STEP, bill of materials, requirement-to-part trace |
| 3 | **Simulation assets** | finds the rigid bodies and joints with [CADTwin MCP](https://github.com/SDLPARK/cadtwin-mcp) and proposes every value it needs | review the proposed answers on a page and submit | URDF, meshes, collision shapes, a report of what is still assumed |
| – | **System** | places the modules, plans the robot arm, replays a whole batch and checks it | read the problems | scene, workflow replay, verification, `assets.zip` |
| – | **Isaac Sim** | runs the replay with physics, only when you say yes | `isaac --yes` | videos and a report per row |
| – | **Diagnosis** | after a run that left failures, reads the report and the frames of the simulation video (and of the real video, for existing equipment) and says what happened, why, and what to change at which stage | send its request as drafted or changed, or set it aside | `system/diagnosis/<version>/diagnosis.json`, shown in the Problems tab |

SHAPE maintains identifiers across stages, linking requirements (`R12`), functions (`F06`), modules (`M05`), module requirements (`M05-R01`), operations (`O13`), parts (`P11`), and their corresponding rigid bodies and joints. If a system check or Isaac Sim detects a problem (`PB05`: *the arm meets the spring pusher of M05*), the report identifies the related elements, the stage requiring revision and a proposed fix. The fix can be submitted with one command, after which the affected stage and system checks are rerun.

## Quickstart

Windows 11, starting from a new PowerShell window on a clean PC. Isaac Sim is optional and runs on a separate Linux GPU machine.

**1. Install Git, uv, Claude Code and Codex CLI** (the tested versions), then open a new PowerShell window.

```powershell
winget install -e --id Git.Git --accept-source-agreements --accept-package-agreements; winget install -e --id astral-sh.uv
& ([scriptblock]::Create((irm https://claude.ai/install.ps1))) 2.1.301
$env:CODEX_RELEASE = "0.164.0"; powershell -ExecutionPolicy ByPass -c "irm https://chatgpt.com/codex/install.ps1 | iex"
```

**2. Sign in to Claude Code and Codex.** `opus` and `sonnet` run through Claude Code, `gpt` through Codex.

```powershell
claude auth login
codex login
```

**3. Get SHAPE.** Python and its packages stay inside `C:\shape`, where the Codex sandbox can read them.

```powershell
cd C:\; git clone --recursive https://github.com/SDLPARK/shape.git; cd C:\shape
$env:UV_PYTHON_INSTALL_DIR = "C:\shape\.runtime\python"; $env:UV_LINK_MODE = "copy"
cd 3_sim; uv sync --managed-python --extra cad --extra eval --extra web; cd ..
$py = ".\3_sim\.venv\Scripts\python.exe"
```

**4. Open the interface.** The example from the film is listed at the top; press **New** to start your own project. The [viewer guide](docs/media/shape_guide.mp4) walks through each stage.

```powershell
& $py ui\app.py --projects projects     # http://127.0.0.1:8765/
```

## Usage

The same steps run from the command line. Each command runs until user input is required, and `status` shows the current stage.

```powershell
& $py flow\run.py new projects\my_lab --workflow my_workflow.md     # Claude Opus; --model sonnet or gpt
& $py flow\run.py projects\my_lab concept
& $py flow\run.py projects\my_lab status
```

| Step | Command | What you do |
|---|---|---|
| 1. Concept | `concept` | read `concept/system.md` or the Concept view; `concept --reply "..."` to change it, `concept --proceed` to accept |
| 2. CAD | `cad` | all modules are drawn side by side; per module `cad M03 --reply "..."`, `cad M03 --fix fix.json` or `cad M03 --proceed` |
| 3. Simulation assets | `sim` | the questionnaire comes with proposed answers (source, estimate or open); check them in the Simulation view, then `sim M03 --submit` and `sim M03 --proceed` |
| System | `system` | the scene, the replay of one batch and the checks; the Problems tab says where each failure goes back to |
| Isaac Sim | `isaac --yes` or `isaac --no` | the job is in `system/isaac/job/`; see [Isaac Sim](#isaac-sim) |
| Fix a problem | `cad M05 --reply "..." --problem PB05` | or `concept --reply ... --problem ...`, as the problem says; then `system` again |
| Diagnose a run | `diagnose` | starts by itself after an Isaac Sim run that left failures; read the entries in the Problems tab, send a request with `--diagnosis D01` on the `--reply`, or set one aside with `diagnose --dismiss D03` |
| Hold a run | `pause`, `resume` | an agent session or a package build stops within seconds and keeps its work; `resume` lets it go on, and the time in between is not counted |

Agent sessions have no time limit. Each is held by a cost limit and a turn limit; a module that stops there waits, and `status` says how to go on.

Projects can also start at later stages. `new <project> --description FILE` starts at stage 2 with a single module, and `--photos A.jpg B.jpg` generates CAD for an existing device from photographs. `--step` turns the CAD of existing equipment into simulation assets: give STEP files, or a folder with one folder per module (`M03_press/` with the STEP file, `photos/` and `description.txt`), and add `--video FILE` (needs ffmpeg), `--description FILE` and `--files A B ..` (its control code, configuration or documents, files or folders) when available. `cad` first revises each given CAD from the photos of its module and the frames of the video (`cad M03 --confirm` takes the file as it is), `concept` then plans the workflow and motions of the equipment from the CADs as they stand, and `sim` makes the assets; after an Isaac Sim run the replay is compared with the video, operation by operation. Decisions made during unattended runs (`--by NAME`) are recorded separately and are not counted as human review.

See [flow/README.md](flow/README.md) for commands, project structure and file formats, and [CADTwin MCP](https://github.com/SDLPARK/cadtwin-mcp), included as `3_sim/`, for simulation asset generation.

## Isaac Sim

`system` writes the job to `<project>\system\isaac\job\`: `job.json`, the packages and the runner `isaac_motion.py`. Tested with Isaac Sim 6.1 (headless) on a Linux GPU machine. Copy the job folder there and run:

```bash
<Isaac Sim folder>/python.sh job/isaac_motion.py --job job/job.json --out results --ffmpeg <ffmpeg>
```

Put what is in `results` into `<project>\system\isaac\results\` and run `isaac`: the report and the videos are read in, and a failed row comes back as a problem with the stage to fix. The arm's USD is taken from the Isaac Sim assets (`--assets-root`) unless `robots/<id>/usd` holds it (see `robots/ROBOTS.md`). Without `--ffmpeg` only the frames are kept; `--no-video` runs the physics alone. A camera file in the project (`new --view FILE` or `input --view FILE`, kept as `input/view.json`) fixes the camera of the recording, for example at the place a real video was taken from. To let `isaac --yes` run the job by itself, copy `flow\paths.example.json` to `flow\paths.json` and set `isaac_runner` to your command as a list, with `{job}` and `{results}` for the two folders.

## Repository Layout

```
flow/        the runner: one command per step, agent sessions with their limits and audits, the project file
1_concept/   stage 1: prompt, guidelines and checker of the concept
2_cad/       stage 2: prompts, the Python CAD kit, the CAD check, the check of the modules together
3_sim/       stage 3: CADTwin MCP (git submodule): MCP server, interview prompts, Isaac Sim scripts
robots/      robot arms as their makers provide them (xArm 6, UR5e, Franka FR3): used as they are, never drawn;
             ufactory_xarm6_lab is the xArm 6 with a laboratory-made tool (a suction cup and two rods), the arm of the
             existing platform in the paper and an example of a record with a tool of your own
ui/          the browser interface over the runner
examples/    the request of the vial-preparation cell shown in the film
projects/    example: the run of that request shown in the film, listed first in the interface; your own projects go here (not tracked)
docs/        banner, the film, the viewer guide and their previews
```

The repository does not include the robot makers' files (see `robots/ROBOTS.md`; the example carries the xArm 6 meshes under their BSD licence, see `projects/example/NOTICE.md`), the STEP files of the reference CAD library (see `2_cad/library/LIBRARY.md`), or `flow/paths.json`.

## Limitations

Simulation of liquid and powder behaviour is outside the scope of the current implementation.

CAD geometry is generated through Python scripts using OpenCASCADE, without operating a separate CAD application. The current implementation does not support free-form surface modelling, engineering drawings or application-specific native CAD files. Command-line instructions are based on Claude Code 2.1.301 and Codex CLI 0.164.0.

## Citation

A paper is in preparation. Until then, please cite the software:

```bibtex
@software{shape_2026,
  title  = {SHAPE: Self-driving laboratory Hardware design through an Agentic Planning and Evaluation framework},
  author = {{SHAPE contributors}},
  year   = {2026},
  url    = {https://github.com/SDLPARK/shape}
}
```

## License

MIT, see [LICENSE](LICENSE). Third-party software, the robot makers' files and the models of the reference library keep their own licences.
