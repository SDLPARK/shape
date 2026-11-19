<p align="center">
  <img src="docs/images/banner.png" width="100%" alt="SDLForma">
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
  <a href="docs/media/sdlforma.mp4"><img src="docs/media/sdlforma_preview.webp" width="49%" alt="SDLForma highlights: a typed request, the concept, the CAD, the simulation assets, the Isaac Sim test, the trace back by ID and the final design"></a>
  <a href="docs/media/sdlforma_guide.mp4"><img src="docs/media/sdlforma_guide_preview.webp" width="49%" alt="Viewer guide: the screens of each stage, with what to enter and what to check"></a>
  <br><sub>▶ <a href="docs/media/sdlforma.mp4">The film (3 min 15 s)</a>: a vial-preparation cell designed with Claude Opus, tested in Isaac Sim 6.1 · 
    ▶ <a href="docs/media/sdlforma_guide.mp4">Viewer guide (1 min 27 s)</a>: what to enter and what to check at each stage</sub>
</p>

> [!IMPORTANT]
> Research preview. This workflow is used in the experiments for our paper (in preparation). File formats and commands may change before the public release.

## Overview

SDLForma converts a written experimental workflow into a hardware design and simulation assets. The input specifies the experimental steps and constraints on space, budget, power and safety. A coding agent handles each stage, with user review before proceeding to the next.

| | Stage | The agent | You | What comes out |
|---|---|---|---|---|
| 1 | **Concept** | turns the request into requirements, functions, candidate solutions and a module layout | accept, or ask for a change | `concept/design.json`, `system.md`, one description per module |
| 2 | **Detailed design** | draws every module as Python CAD, with real parts, makers and sources | accept each CAD, or pick cautions to fix | STEP, bill of materials, requirement-to-part trace |
| 3 | **Simulation assets** | finds the rigid bodies and joints with [CADTwin MCP](https://github.com/SDLPARK/cadtwin-mcp) and proposes every value it needs | review the proposed answers on a page and submit | URDF, meshes, collision shapes, a report of what is still assumed |
| – | **System** | places the modules, plans the robot arm, replays a whole batch and checks it | read the problems | scene, workflow replay, verification, `assets.zip` |
| – | **Isaac Sim** | runs the replay with physics, only when you say yes | `isaac --yes` | videos and a report per row |

SDLForma maintains identifiers across stages, linking requirements (`R12`), functions (`F06`), modules (`M05`), module requirements (`M05-R01`), operations (`O13`), parts (`P11`), and their corresponding rigid bodies and joints. If a system check or Isaac Sim detects a problem (`PB05`: *the arm meets the spring pusher of M05*), the report identifies the related elements, the stage requiring revision and a proposed fix. The fix can be submitted with one command, after which the affected stage and system checks are rerun.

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

**3. Get SDLForma.** Python and its packages stay inside `C:\sdlforma`, where the Codex sandbox can read them.

```powershell
cd C:\; git clone --recursive https://github.com/SDLPARK/sdlforma.git; cd C:\sdlforma
$env:UV_PYTHON_INSTALL_DIR = "C:\sdlforma\.runtime\python"; $env:UV_LINK_MODE = "copy"
cd 3_sim; uv sync --managed-python --extra cad --extra eval --extra web; cd ..
$py = ".\3_sim\.venv\Scripts\python.exe"
```

**4. Open the interface.** The example from the film is listed at the top; press **New** to start your own project. The [viewer guide](docs/media/sdlforma_guide.mp4) walks through each stage.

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
| Isaac Sim | `isaac --yes` or `isaac --no` | the job is in `system/isaac/job/`; run it where Isaac Sim is and put the output in `system/isaac/results/` |
| Fix a problem | `cad M05 --reply "..." --problem PB05` | or `concept --reply ... --problem ...`, as the problem says; then `system` again |

Projects can also start at later stages. `new <project> --description FILE` starts at stage 2 with a single module, `--step FILE` starts at stage 3 with existing CAD, and `--photos A.jpg B.jpg` generates CAD for an existing device from photographs. Decisions made during unattended runs (`--by NAME`) are recorded separately and are not counted as human review.

See [flow/README.md](flow/README.md) for commands, project structure and file formats; [2_cad/README.md](2_cad/README.md) for Python-based CAD generation; and [CADTwin MCP](https://github.com/SDLPARK/cadtwin-mcp), included as `3_sim/`, for simulation asset generation.

## Repository Layout

```
flow/        the runner: one command per step, agent sessions with their limits and audits, the project file
1_concept/   stage 1: prompt, guidelines and checker of the concept
2_cad/       stage 2: prompts, the Python CAD kit, the CAD check, the check of the modules together
3_sim/       stage 3: CADTwin MCP (git submodule): MCP server, interview prompts, Isaac Sim scripts
robots/      robot arms as their makers provide them (xArm 6, UR5e, Franka FR3): used as they are, never drawn
ui/          the browser interface over the runner
examples/    the request of the vial-preparation cell shown in the film
projects/    example: the run of that request shown in the film, listed first in the interface; your own projects go here (not tracked)
docs/        banner, the film, the viewer guide and their previews
```

The repository does not include the robot makers' files (see `robots/ROBOTS.md`; the example carries the xArm 6 meshes under their BSD licence, see `projects/example/NOTICE.md`), the STEP files of the reference CAD library (see `2_cad/library/LIBRARY.md`), or `flow/paths.json`.

## Limitations

The output is a design for review, not a verified physical system. Stage 1 checks its own statements, including tasks, footprints, cost and power sums. Stage 2 checks the drawn pose and specified motions. The `system` stage checks robot-arm clearance at module seats and along each transfer. Only Isaac Sim evaluates the assets through physics simulation.

CAD is generated as Python code using the OpenCASCADE kernel, without a CAD program. Free-form surfaces, drawing sheets and native CAD files are outside the supported input and output formats. The command lines correspond to Claude Code 2.1.301 and Codex CLI 0.164.0.

## Citation

A paper is in preparation. Until then, please cite the software:

```bibtex
@software{sdlforma_2026,
  title  = {SDLForma: agentic hardware design for self-driving labs, from a written workflow to tested simulation assets},
  author = {{SDLForma contributors}},
  year   = {2026},
  url    = {https://github.com/SDLPARK/sdlforma}
}
```

## License

MIT, see [LICENSE](LICENSE). Third-party software, the robot makers' files and the models of the reference library keep their own licences.
