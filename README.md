<p align="center">
  <a href="https://shape-docs.shape-docs.workers.dev/shape/"><img src="docs/images/banner_clickme.png" width="100%" alt="SHAPE: click to open the SHAPE page"></a>
</p>

<p align="center"><strong>Agentic hardware design for self-driving laboratories, from a written request to CAD and simulation-tested assets.</strong></p>

<p align="center"><a href="https://shape-docs.shape-docs.workers.dev/install"><strong>Install guide</strong></a> | <a href="https://shape-docs.shape-docs.workers.dev"><strong>Documentation</strong></a></p>

<p align="center">
  <a href="https://shape-docs.shape-docs.workers.dev/media/shape.mp4"><img src="docs/media/shape_thumb.jpg" width="49%" alt="Play the overview (3 min 15 s)"></a>
  <a href="https://shape-docs.shape-docs.workers.dev/media/shape_guide.mp4"><img src="docs/media/shape_guide_thumb.jpg" width="49%" alt="Play the viewer guide (1 min 41 s)"></a>
</p>

## Install

Step by step: [install guide](https://shape-docs.shape-docs.workers.dev/install). The [command line](https://shape-docs.shape-docs.workers.dev/cli) and [Isaac Sim runs](https://shape-docs.shape-docs.workers.dev/isaac) are in the documentation.

## Citation

S. Park, H.-G. Lee, Y. Oh, J. Han and D.-H. Seo, SHAPE: An Agentic Framework for Intent-Guided Hardware Design with Simulation-Based Evaluation and Refinement for Self-Driving Laboratories, manuscript submitted.

## License

MIT ([LICENSE](LICENSE)). Third-party files keep their own licences. Robot makers' files and the STEP files of the CAD library are not included (`robots/ROBOTS.md`, `2_cad/library/LIBRARY.md`); the example carries the xArm 6 meshes under their BSD licence (`projects/example/NOTICE.md`).

<p align="center">
  <img src="docs/images/simulation_notes.png" width="100%" alt="Simulation notes: SHAPE adapts both the design and the simulation executor to your SDL over its cycles; errors are expected in early cycles. Without Isaac Sim, kinematic replay may miss physical issues, such as weak support for a robot arm; human-in-the-loop feedback corrects them. Community and feedback: help improve SHAPE by sharing CAD models of modules you have tested with the SHAPE community (Documentation &gt; Share modules). For questions or feedback, email 13park@kaist.ac.kr.">
</p>
