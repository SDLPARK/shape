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

> [!NOTE]
> Research preview; paper in preparation. Commands and file formats may change.

## Overview

SHAPE turns a written experimental workflow into a simulation-tested hardware design. Coding agents handle each stage; you review the results.

1. **Requirements and concept**: requirements, functions, working principles and module layout.
2. **Detailed design**: Python CAD models with purchased components and sources.
3. **Simulation assets**: rigid bodies, joints and URDF packages with [CADTwin MCP](https://github.com/SDLPARK/cadtwin-mcp).
4. **Simulation and revision**: kinematic replay of the whole batch, physics simulation in Isaac Sim, and a diagnosis that traces each failure back to the stage to revise.

Identifiers link requirements (`R12`), modules (`M05`), parts (`P11`) and problems (`PB05`) to trace failures back to design decisions.

## Quickstart

Windows 11 and PowerShell. Isaac Sim is optional and runs on a separate Linux GPU machine.

```powershell
winget install -e --id Git.Git --accept-source-agreements --accept-package-agreements; winget install -e --id astral-sh.uv
& ([scriptblock]::Create((irm https://claude.ai/install.ps1))) 2.1.301
```

Open a new PowerShell window, then:

```powershell
claude auth login
cd C:\; git clone --recursive https://github.com/SDLPARK/shape.git; cd C:\shape
$env:UV_PYTHON_INSTALL_DIR = "C:\shape\.runtime\python"; $env:UV_LINK_MODE = "copy"
cd 3_sim; uv sync --managed-python --extra cad --extra eval --extra web; cd ..
$py = ".\3_sim\.venv\Scripts\python.exe"
& $py ui\app.py --projects projects     # http://127.0.0.1:8765/
```

The interface opens with **SolPrep**, a benchtop solution-preparation cell: the paper’s final design after three rounds of simulation-guided revision, with its simulation assets. Press **New** for your own project; follow the [viewer guide](docs/media/shape_guide.mp4) for each stage.

Alternatively, use Codex CLI 0.164.0 (`--model gpt`; sign in with `codex login`).

## Usage

Run the same stages from the command line. Commands pause for review; `status` shows what comes next.

```powershell
& $py flow\run.py new projects\my_lab --workflow my_workflow.md
& $py flow\run.py projects\my_lab concept      # then cad, sim and system
& $py flow\run.py projects\my_lab status
```

Existing equipment can start from its CAD (`new --step`), photographs (`--photos`) and a video (`--video`). See [flow/README.md](flow/README.md) for commands, project layout and file formats.

## Isaac Sim

`system` writes a job to `<project>\system\isaac\job\`. Copy the job folder to a Linux machine with Isaac Sim 6.1 and run:

```bash
<Isaac Sim folder>/python.sh job/isaac_motion.py --job job/job.json --out results --ffmpeg <ffmpeg>
```

Copy `results` to `<project>\system\isaac\results\` and run `isaac`: failed rows come back as problems, with the stage to revise when the cause lies in the design.

## Optional add-on: motion scripts (experimental)

Off by default; the paper's runs were made without it. When a module has no motion step for an operation of the batch (a mobile robot driving between stations, for example), an agent can write a motion script for that design alone ([flow/README.md](flow/README.md#the-designs-own-motion-script)). To turn it on, set this in the window before you start the viewer or run the commands:

```powershell
$env:SHAPE_MOTION = "on"
```

Still open: floor moves of a mobile base are not yet tested in Isaac Sim, a missing step whose cause lies in a module's simulation model can be sent back to the CAD stage more than once, and a robot arm on a moving base is not supported.

## Repository layout

```
flow/       the runner: commands, agent sessions, checks and diagnosis
1_concept/  requirements and concept: prompt, guidelines and checker
2_cad/      detailed design: prompts, Python CAD kit and CAD checks
3_sim/      CADTwin MCP (git submodule): asset generation and the Isaac Sim runner
ui/         the browser interface
projects/   the SolPrep example; your own projects go here
```

The robot makers' files and the STEP files of the reference CAD library are not included (see `robots/ROBOTS.md` and `2_cad/library/LIBRARY.md`); the example carries the xArm 6 meshes under their BSD licence (`projects/example/NOTICE.md`). Liquid and powder behaviour is not simulated.

## Citation

Paper in preparation. Please cite the software:

```bibtex
@software{shape_2026,
  title  = {SHAPE: Self-driving laboratory Hardware design through an Agentic Planning and Evaluation framework},
  author = {{SHAPE contributors}},
  year   = {2026},
  url    = {https://github.com/SDLPARK/shape}
}
```

## License

MIT, see [LICENSE](LICENSE). Third-party software, robot manufacturer files and reference library models retain their own licences.
