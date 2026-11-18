<p align="center">
  <img src="docs/images/banner.png" width="100%" alt="SDLForge">
</p>

<p align="center"><strong>Coding agents that take a self-driving lab from a written workflow<br>to a hardware design that has been tested in simulation.</strong></p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/agents-Claude%20Code%20%7C%20Codex-E0582A" alt="Claude Code and Codex">
  <img src="https://img.shields.io/badge/CAD-Python%20%2B%20OpenCASCADE-1C1B18" alt="CAD as Python code">
  <img src="https://img.shields.io/badge/Isaac%20Sim-6.1-76B900?logo=nvidia&logoColor=white" alt="Isaac Sim 6.1">
  <img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT licence">
</p>

<p align="center">
  <a href="#how-it-works">How it works</a> ·
  <a href="#quickstart">Quickstart</a> ·
  <a href="#using-the-workflow">Using the workflow</a> ·
  <a href="#repository-layout">Layout</a> ·
  <a href="flow/README.md">Runner reference</a> ·
  <a href="https://github.com/SDLPARK/cadtwin-mcp">CADTwin MCP</a>
</p>

<p align="center">
  <a href="docs/media/sdlforge.mp4"><img src="docs/media/sdlforge_preview.webp" width="100%" alt="SDLForge in 14 seconds: a typed request, the concept, the CAD, the simulation assets, the Isaac Sim test, the trace back by ID and the final design"></a>
  <br><sub>▶ <a href="docs/media/sdlforge.mp4">Watch the 78-second film</a> · a vial-preparation cell designed with Claude Opus, tested in Isaac Sim 6.1</sub>
</p>

> [!IMPORTANT]
> Research preview. This is the workflow as it is used for the experiments of our paper (in preparation). File
> formats and commands may still change before the public release.

## How it works

You write what the lab must do: the steps of the experiment, the space, the budget, the power and the safety rules.
SDLForge runs one coding agent per stage, and you look at each result before the next stage starts.

| | Stage | The agent | You | What comes out |
|---|---|---|---|---|
| 1 | **Concept** | turns the request into requirements, functions, candidate solutions and a module layout | accept, or ask for a change | `concept/design.json`, `system.md`, one description per module |
| 2 | **Detailed design** | draws every module as Python CAD, with real parts, makers and sources | accept each CAD, or pick cautions to fix | STEP, bill of materials, requirement-to-part trace |
| 3 | **Simulation assets** | finds the rigid bodies and joints with [CADTwin MCP](https://github.com/SDLPARK/cadtwin-mcp) and proposes every value it needs | review the proposed answers on a page and submit | URDF, meshes, collision shapes, a report of what is still assumed |
| – | **System** | places the modules, plans the robot arm, replays a whole batch and checks it | read the problems | scene, workflow replay, verification, `assets.zip` |
| – | **Isaac Sim** | runs the replay with physics, only when you say yes | `isaac --yes` | videos and a report per row |

Every result keeps its id from stage to stage: requirement `R12`, function `F06`, module `M05`, what that module needs
`M05-R01`, operation `O13`, part `P11`, and the body and joint the part ends up in. When the system check or Isaac Sim
finds a problem (`PB05`: *the arm meets the spring pusher of M05*), the problem names that chain, the stage to go back
to and a proposed fix. You send the fix with one command; the stage is run again and the system is checked again.

## Quickstart

SDLForge runs on Windows 11 with Python 3.12, [uv](https://docs.astral.sh/uv/) and a logged-in
[Claude Code](https://claude.com/claude-code) (models `opus`, `sonnet`) or Codex CLI (`gpt`). Isaac Sim runs on a
separate Linux GPU machine and is optional.

```powershell
git clone --recursive https://github.com/SDLPARK/sdlforge.git
cd sdlforge
cd 3_sim; uv sync --extra cad --extra eval --extra web; cd ..
copy flow\paths.example.json flow\paths.json     # set claude_bin / codex_dir if they are not on PATH
$py = ".\3_sim\.venv\Scripts\python.exe"
```

Start a project from the example request and open the interface:

```powershell
& $py flow\run.py new projects\vial --workflow examples\vial_solution\workflow.md     # Claude Opus; --model sonnet or gpt
& $py flow\run.py projects\vial concept
& $py ui\app.py --projects projects                                                   # http://127.0.0.1:8765/
```

Every button of the interface runs one command of `flow/run.py`, so the same project can be driven from either.

## Using the workflow

A call runs every step it can and stops where you are needed; `status` tells you what that is.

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

You can also start later in the chain: `new <project> --description FILE` starts at stage 2 with one module,
`--step FILE` at stage 3 with an existing CAD, and `--photos A.jpg B.jpg` draws the CAD of a device you have from
photos. Decisions made without you (an unattended run with `--by NAME`) are recorded as such and never counted as
reviewed by a person.

The full command list, the project folder and every file format are in [flow/README.md](flow/README.md). How the
agent writes CAD as Python code is in [2_cad/README.md](2_cad/README.md); how the simulation assets are made is in
the [CADTwin MCP](https://github.com/SDLPARK/cadtwin-mcp) repository, mounted here as `3_sim/`.

## Repository layout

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

Not in the repository: the makers' robot files (`robots/ROBOTS.md` says where to get them), the STEP files of the
reference CAD library (`2_cad/library/LIBRARY.md` lists them) and `flow/paths.json`.

## Limits

The result is a design to review, not a verified machine. Stage 1 checks its own statements (tasks, footprints, cost
and power sums), stage 2 checks the drawn pose and the motions it was given, `system` checks the arm at the seats and
along each transfer, and only a run in Isaac Sim steps the assets with physics. No CAD program is used: the CAD is
Python code on the OpenCASCADE kernel, so free-form surfaces, drawing sheets and native CAD files are outside what the
tool makes or reads. The command lines are those of Claude Code 2.1.301 and Codex CLI 0.164.0.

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

MIT, see [LICENSE](LICENSE). Third-party software, the robot makers' files and the models of the reference library
keep their own licences.
