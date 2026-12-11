<p align="center">
  <img src="docs/images/banner.png" width="100%" alt="SHAPE">
</p>

<p align="center"><strong>Agentic hardware design for self-driving laboratories, from a written request to CAD and simulation-tested assets.</strong></p>

<p align="center"><a href="https://shape-docs.shape-docs.workers.dev/install"><strong>Install guide</strong></a> | <a href="https://shape-docs.shape-docs.workers.dev"><strong>Documentation</strong></a></p>

<p align="center">
  <a href="docs/media/shape.mp4"><img src="docs/media/shape_preview.webp" width="49%" alt="SHAPE overview"></a>
  <a href="docs/media/shape_guide.mp4"><img src="docs/media/shape_guide_preview.webp" width="49%" alt="Viewer guide"></a>
  <br><sub><a href="docs/media/shape.mp4">Overview (3 min 15 s)</a> | <a href="docs/media/shape_guide.mp4">Viewer guide (1 min 41 s)</a></sub>
</p>

## Install

Step by step: [install guide](https://shape-docs.shape-docs.workers.dev/install).

### Windows 11 (PowerShell)

```powershell
winget install -e --no-upgrade --id Git.Git --accept-source-agreements --accept-package-agreements; winget install -e --no-upgrade --id astral-sh.uv
& ([scriptblock]::Create((irm https://claude.ai/install.ps1))) 2.1.301
```

In a new PowerShell window:

```powershell
claude auth login
cd C:\; git clone --recursive https://github.com/SDLPARK/shape.git; cd C:\shape
$env:UV_PYTHON_INSTALL_DIR = "C:\shape\.runtime\python"; $env:UV_LINK_MODE = "copy"
cd 3_sim; uv sync --managed-python --extra cad --extra eval --extra web; cd ..
$py = ".\3_sim\.venv\Scripts\python.exe"
& $py ui\app.py --projects projects     # http://127.0.0.1:8765/
```

### macOS (Terminal)

```bash
xcode-select --install; curl -LsSf https://astral.sh/uv/install.sh | sh
curl -fsSL https://claude.ai/install.sh | bash -s 2.1.301
```

In a new Terminal window:

```bash
claude auth login
cd ~ && git clone --recursive https://github.com/SDLPARK/shape.git && cd shape
export UV_PYTHON_INSTALL_DIR="$PWD/.runtime/python"
(cd 3_sim && uv sync --managed-python --extra cad --extra eval --extra web)
py=3_sim/.venv/bin/python
$py ui/app.py --projects projects       # http://127.0.0.1:8765/
```

On both systems, the viewer opens with the SolPrep example shown in the paper's Movie S1, with its simulation assets. Press **New** for a project of your own. Codex CLI 0.164.0 also works (`--model gpt`, `codex login`).

## Command line

```powershell
& $py flow\run.py new projects\my_lab --workflow projects\example\input\workflow.md
& $py flow\run.py projects\my_lab concept      # then cad, sim and system
& $py flow\run.py projects\my_lab status
```

On macOS, write `$py flow/run.py ...` with forward slashes. All commands and file formats: [flow/README.md](flow/README.md). `$env:SHAPE_MOTION = "on"` turns on the experimental motion scripts (off in the paper's runs).

## Isaac Sim

`system` writes a job to `<project>\system\isaac\job\`. Copy the job folder to a Linux machine with Isaac Sim 6.1 and run:

```bash
<Isaac Sim folder>/python.sh job/isaac_motion.py --job job/job.json --out results --ffmpeg <ffmpeg>
```

Copy `results` to `<project>\system\isaac\results\` and run `& $py flow\run.py <project> isaac`.

## Layout

```
flow/       runner: commands, agent sessions, checks, diagnosis
1_concept/  requirements and concept
2_cad/      Python CAD kit and CAD checks
3_sim/      CADTwin MCP (submodule): simulation assets, Isaac Sim runner
ui/         viewer
projects/   the SolPrep example
```

Robot makers' files and the STEP files of the CAD library are not included (`robots/ROBOTS.md`, `2_cad/library/LIBRARY.md`). The example carries the xArm 6 meshes under their BSD licence (`projects/example/NOTICE.md`).

## Citation

S. Park, H.-G. Lee, Y. Oh, J. Han and D.-H. Seo, SHAPE: An Agentic Framework for Intent-Guided Hardware Design with Simulation-Based Evaluation and Refinement for Self-Driving Laboratories, manuscript submitted.

The code as submitted is tagged `paper-submission` in both repositories.

## License

MIT ([LICENSE](LICENSE)). Third-party files keep their own licences.

<p align="center">
  <img src="docs/images/simulation_notes.png" width="100%" alt="Simulation notes: SHAPE adapts both the design and the simulation executor to your SDL over its cycles; errors are expected in early cycles. Without Isaac Sim, kinematic replay may miss physical issues, such as weak support for a robot arm; human-in-the-loop feedback corrects them.">
</p>
