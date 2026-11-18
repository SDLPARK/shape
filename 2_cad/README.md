# 2_cad: description to CAD

One agent session writes the CAD of one module from its description as Python code, asking nothing. No CAD
program and no MCP server of one is used; the modules of a project are made side by side, each in its own session. The person then looks at it and may ask for changes, or choose cautions and parts to fix: a short session
then changes only those and leaves the rest of the CAD as it is. A robot arm its maker provides (`robots/`) is not
drawn; the CAD holds what is built around it. The same round can revise an existing STEP file from photos of the
real device.

| The agent gets | Where |
|---|---|
| The description | `text/description.txt`; its lines `M01-R01: ...` are the requirements the geometry must meet |
| Its instructions | [`prompts/`](prompts/): `round0_create.md` (no CAD yet), `round0.md` (revise from photos), `chat0.md` (a change), `fix0.md` (chosen cautions and parts) |
| The system | `reference/system.md`: the other modules, hand-overs, layout, limits of the space |
| Reference CAD | [`library/`](library/README.md): 72 devices and 6,730 components with one index |
| The CAD kit | [`cadkit.py`](cadkit.py), copied to `tools/` of the session: named parts, STEP in and out, the list of parts with their hashes |
| A geometry check | [`check_cad.py`](check_cad.py): overlaps, parts that touch nothing, double names, gaps in the trace, parts outside the room stage 1 gave the module, the items on their seats with what stands on them and the clearance around them, the room each place leaves its item against the placing allowance (a place that only an exact placing could load is listed), the times and repeats of the operations, the safety notes of the description and the statement of access; its findings are rolled up under the questions of an embodiment review (`criteria`), and `detail_scope` says what the CAD covers and what it leaves to a manufacturing design |

```
work/cad/build.py          the code that makes the CAD; running it writes the STEP below
<name>_revised.step        the CAD: one assembly, each object its own named part
work/cad_parts.json        every part: name, colour, volume, size, a hash of its shape and of its shape in place
work/cad_identity.json     after a change: which part is the same, moved, changed, renamed, new or gone, as the solids
                           themselves say (the hashes only find candidates); `unsure` = could not be compared, counts as
                           changed; `ambiguous` = equal solids under other names, not followed
work/cad_before.step      the CAD as it stood before the last session, kept for that comparison
work/cad/base.step        a CAD that came as a file: the code loads it and never writes it (the tool keeps a copy in
                           logs/cad_versions/base.step and puts it back); the code may not read the STEP it writes
work/trace.json            each part: source (buy, reuse, modify, make), the requirements it serves, why;
                           cautions (wiring, electrical, safety, access); requirements not met yet
bom.csv                    the bill of materials, written from the trace
work/cad_check.json        the geometry check
round0/review/review.html  the review page
```

A caution marks a place to look at again; it does not say the problem is solved. The check reads the drawn pose
only, and says nothing about strength or fabrication.

## The CAD as code

`work/cad/build.py` is an ordinary Python file. It makes every part with [`cadkit.py`](cadkit.py) and saves the STEP:

```python
from cadkit import Module, box, cylinder, cut

m = Module("M01_station")                                               # millimetres, +Z up
plate = cut(box(300, 200, 12), cylinder(16, 12, at=(150, 100, 0)))     # a plate with a hole of 16 mm
m.add("base plate", plate, color=(0.6, 0.6, 0.6))
m.add("post", cylinder(20, 150, at=(40, 40, 12)))
m.save("M01_station_revised.step")                                      # also writes work/cad_parts.json
```

`cadkit` works on the OpenCASCADE kernel (`OCP`, the package `cadquery-ocp` that `3_sim` already installs), the same
kernel the server reads STEP files with. Its helpers (`box`, `cylinder`, `cone`, `sphere`, `prism`, `revolved`, `tube`,
`cut`, `fuse`, `common`, `hole`, `fillet`, `chamfer`, `moved`, `rotated`, `mirrored`) return kernel shapes, so the code
may also call the kernel directly, or use CadQuery when it is installed in the environment of the agent
(`uv pip install --python <agent env> cadquery==2.8.0`; it shares the kernel). The code is the source of the CAD: the
tool runs it again in a folder of its own after the session and takes the STEP only when the code gives the parts the
session left (a STEP that no code makes, or code that fails, is turned down and the step is run again).

| What | How |
|---|---|
| A change | the session changes `build.py` and runs it; parts that stay keep their names |
| A CAD that came as a file | the tool puts a copy at `work/cad/base.step`; `build.py` loads it (`Module.load`) and changes its parts (`get`, `replace`, `move`, `remove`, `rename`, `add`) |
| The same object across versions | a part keeps its name; `work/cad_identity.json` lists each part as same, moved, changed, renamed, added or removed, by its name and a comparison of the solids themselves (every face and edge with its place; the hashes only find candidates), and a rename the solids confirm is carried into the contract of stage 3; when a pair of names cannot be confirmed or equal solids cannot be told apart, the model of stage 3 is not taken over by itself |
| A piece cut from one solid | `part_step` writes the solid; the code cuts it (`read_step`, `cut`, `common`) and saves the piece (method `pieces`) |

What this path does not do: it reads STEP only (no native file of a CAD program, no IGES, no mesh as a solid); it
keeps no feature history, sketches, constraints or drawing sheets, so a dimension is changed in the code, not in a
feature tree; threads, knurls and free-form surfaces are drawn as simple solids; fillets and chamfers on a part that
came as a file work only where the kernel finds the edges.

## The modules together

Every module is drawn on its own. [`integrate.py`](integrate.py) sets the CADs of the modules together at their
places and checks what only shows there: no solid of one module shares volume with a solid of another
(`solids_clear`), and a connection the concept draws between two modules is drawn in both (`connection_ends`), as
the kind of line the concept gives it (`connection_kind`). `system` runs it and names the module to look at; only
that module is made again.
