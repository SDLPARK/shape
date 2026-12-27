<p align="center">
  <a href="https://shape-docs.shape-docs.workers.dev/shape/"><img src="docs/images/banner_explore.png" width="100%" alt="SHAPE: click to explore"></a>
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: PolyForm Noncommercial 1.0.0" src="https://img.shields.io/badge/license-PolyForm%20Noncommercial-1fc071"></a>
  <a href="https://shape-docs.shape-docs.workers.dev/install"><img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-3776ab"></a>
  <a href="https://shape-docs.shape-docs.workers.dev/install"><img alt="Runs on Windows and macOS" src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS-3fb911"></a>
  <a href="https://shape-docs.shape-docs.workers.dev/install"><img alt="Agents: Claude Code or Codex CLI" src="https://img.shields.io/badge/agents-Claude%20Code%20%7C%20Codex-f7df1e"></a>
  <a href="https://shape-docs.shape-docs.workers.dev/isaac"><img alt="Simulation: Isaac Sim 6.1" src="https://img.shields.io/badge/simulation-Isaac%20Sim%206.1-7c4dff"></a>
</p>

<p align="center"><strong>Agentic hardware design for self-driving laboratories, from a written request to CAD and simulation-tested assets.</strong></p>

<p align="center"><a href="https://shape-docs.shape-docs.workers.dev/install"><strong>Install guide</strong></a> | <a href="https://shape-docs.shape-docs.workers.dev"><strong>Documentation</strong></a></p>

<p align="center">
  <a href="https://shape-docs.shape-docs.workers.dev/media/shape.mp4"><img src="docs/media/shape_thumb.jpg" width="49%" alt="Play the overview (3 min 15 s)"></a>
  <a href="https://shape-docs.shape-docs.workers.dev/media/shape_guide.mp4"><img src="docs/media/shape_guide_thumb.jpg" width="49%" alt="Play the viewer guide (2 min 8 s)"></a>
</p>

<p align="center">
  <a href="https://sdlhub.org/"><img src="docs/images/sdlhub_card.jpg" width="100%" alt="SDLHub: toward interoperable SDLs. Share your whole lab design in one file and find self-driving labs on a world map. Open sdlhub.org"></a>
</p>

## Install

Step by step: [install guide](https://shape-docs.shape-docs.workers.dev/install). The [command line](https://shape-docs.shape-docs.workers.dev/cli) and [Isaac Sim runs](https://shape-docs.shape-docs.workers.dev/isaac) are in the documentation.

**Computer:** Windows or macOS with 16 GB of memory at least and 32 GB recommended (CAD works on about one module per 8 GB at once, at most six; *Modules at once* changes it), about 4 GB of disk for SHAPE and its Python plus 2 to 11 GB per project, and an internet connection for Claude Code or Codex. Isaac Sim tests are optional and run on a separate NVIDIA RTX machine. We run SHAPE on a 6-core PC with 40 GB.

**Claude 3D Builds (optional):** SHAPE can draw the parts to be made with Claude 3D Builds. This works only with Claude Opus 5.6, Sonnet 5.6 or later as the agent, a Claude Pro, Max or Ultra plan, Claude Code 2.1.281 or later logged in with that plan, and Node.js 22 or later. Then switch it on in the CAD view under Detail; the first time, SHAPE brings it from your own Claude account.

## Citation

S. Park, H.-G. Lee, Y. Oh, J. Han and D.-H. Seo, SHAPE: An Agentic Framework for Intent-Guided Hardware Design with Simulation-Based Evaluation and Refinement for Self-Driving Laboratories, manuscript submitted.

## License

PolyForm Noncommercial 1.0.0 ([LICENSE](LICENSE)): free for research, teaching and other noncommercial use. Commercial use needs a separate licence: write to 13park@kaist.ac.kr. Releases up to the tag `paper-submission` stay under the MIT licence they came with. Third-party files keep their own licences. Robot makers' files and the STEP files of the CAD library are not included (`robots/ROBOTS.md`, `2_cad/library/LIBRARY.md`); the example carries the xArm 6 meshes under their BSD licence (`projects/example/NOTICE.md`).

<p align="center">
  <img src="docs/images/getting_started.png" width="100%" alt="Getting started: design your SDL with SHAPE, your way, using equipment you already have or ideas and models from the CAD library. For robot arms and mobile robots, see Documentation &gt; Robots; choose your robots and run the simulation with them. Community and feedback: help improve SHAPE by sharing CAD models of modules you have tested with the SHAPE community (Documentation &gt; Share modules). For questions or feedback, email 13park@kaist.ac.kr.">
</p>
