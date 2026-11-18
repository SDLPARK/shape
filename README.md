<p align="center">
  <img src="docs/images/banner.png" width="100%" alt="SDLForge">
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
  <a href="docs/media/sdlforge.mp4"><img src="docs/media/sdlforge_preview.webp" width="100%" alt="SDLForge highlights: a typed request, the concept, the CAD, the simulation assets, the Isaac Sim test, the trace back by ID and the final design"></a>
  <br><sub>▶ <a href="docs/media/sdlforge.mp4">Watch the film (1 min 51 s)</a> · a vial-preparation cell designed with Claude Opus, tested in Isaac Sim 6.1</sub>
</p>

> [!IMPORTANT]
> Research preview. This workflow is used in the experiments for our paper (in preparation). File formats and commands may change before the public release.

## Overview

SDLForge converts a written experimental workflow into a hardware design and simulation assets. The input specifies the experimental steps and constraints on space, budget, power and safety. A coding agent handles each stage, with user review before proceeding to the next.

| | Stage | The agent | You | What comes out |
|---|---|---|---|---|
| 1 | **Concept** | turns the request into requirements, functions, candidate solutions and a module layout | accept, or ask for a change | `concept/design.json`, `system.md`, one description per module |
| 2 | **Detailed design** | draws every module as Python CAD, with real parts, makers and sources | accept each CAD, or pick cautions to fix | STEP, bill of materials, requirement-to-part trace |
| 3 | **Simulation assets** | finds the rigid bodies and joints with [CADTwin MCP](https://github.com/SDLPARK/cadtwin-mcp) and proposes every value it needs | review the proposed answers on a page and submit | URDF, meshes, collision shapes, a report of what is still assumed |
| – | **System** | places the modules, plans the robot arm, replays a whole batch and checks it | read the problems | scene, workflow replay, verification, `assets.zip` |
| – | **Isaac Sim** | runs the replay with physics, only when you say yes | `isaac --yes` | videos and a report per row |

SDLForge maintains identifiers across stages, linking requirements (`R12`), functions (`F06`), modules (`M05`), module requirements (`M05-R01`), operations (`O13`), parts (`P11`), and their corresponding rigid bodies and joints. If a system check or Isaac Sim detects a problem (`PB05`: *the arm meets the spring pusher of M05*), the report identifies the related elements, the stage requiring revision and a proposed fix. The fix can be submitted with one command, after which the affected stage and system checks are rerun.

## Quickstart

SDLForge runs on Windows 11 with Python 3.12, [uv](https://docs.astral.sh/uv/) and a logged-in [Claude Code](https://claude.com/claude-code) (models `opus`, `sonnet`) or Codex CLI (`gpt`). Isaac Sim is optional and runs on a separate Linux GPU machine.

```powershell
git clone --recursive https://github.com/SDLPARK/sdlforge.git
cd sdlforge
cd 3_sim; uv sync --extra cad --extra eval --extra web; cd ..
copy flow\paths.example.json flow\paths.json     # set claude_bin / codex_dir if they are not on PATH
$py = ".\3_sim\.venv\Scripts\python.exe"
```

Create a project from the example workflow and open the interface:

```powershell
& $py flow\run.py new projects\vial --workflow examples\vial_solution\workflow.md     # Claude Opus; --model sonnet or gpt
& $py flow\run.py projects\vial concept
& $py ui\app.py --projects projects                                                   # http://127.0.0.1:8765/
```

The interface and command line use the same `flow/run.py` commands and project files.

## Usage

Each command runs until user input is required. Use `status` to check the current stage.

```powershell
& $py flow\run.py projects\vial status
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
docs/        banner, film and preview
```

The repository does not include the robot makers' files (see `robots/ROBOTS.md`), the STEP files of the reference CAD library (see `2_cad/library/LIBRARY.md`), or `flow/paths.json`.

## Limitations

The output is a design for review, not a verified physical system. Stage 1 checks its own statements, including tasks, footprints, cost and power sums. Stage 2 checks the drawn pose and specified motions. The `system` stage checks robot-arm clearance at module seats and along each transfer. Only Isaac Sim evaluates the assets through physics simulation.

CAD is generated as Python code using the OpenCASCADE kernel, without a CAD program. Free-form surfaces, drawing sheets and native CAD files are outside the supported input and output formats. The command lines correspond to Claude Code 2.1.301 and Codex CLI 0.164.0.

## Citation

A paper is in preparation. Until then, please cite the software:

```bibtex
@software{sdlforge_2026,
  title  = {SDLForge: agentic hardware design for self-driving labs, from a written workflow to tested simulation assets},
  author = {{SDLForge contributors}},
  year   = {2026},
  url    = {https://github.com/SDLPARK/sdlforge}
}
```

## License

MIT, see [LICENSE](LICENSE). Third-party software, the robot makers' files and the models of the reference library keep their own licences.
