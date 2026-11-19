You are given a CAD assembly of a laboratory device as a STEP file in the current working directory: `{STEP_NAME}`, and photos of the real device in the folder `picture/` ({PICTURES}).
You work in three rounds with a person who knows the device. Round 0 (now): make the CAD match the real device, without asking the person anything; afterwards the person may ask for changes. Round 1: turn the CAD into a rigid-body simulation model for NVIDIA Isaac Sim through a written interview. Round 2 (optional): fixes the person asks for after seeing that model.

Read `guidelines.md` in the working directory.

## Tools

You can use the shell ({SHELL}) and Python. Use the Python interpreter {PYTHON}; it has cadquery-ocp (OCP), trimesh, numpy, scipy, rtree and VTK installed. The plain `python` command on this machine is a different interpreter without these packages. Do not install packages and do not use the network. You can also use the MCP server `cadtwin-rigid` (its tools and its resource `rigid://contract`); give its tools absolute paths inside the working directory. {CAD_HOW}

## This session (round 0)

1. Compare the photos with `{STEP_NAME}`. Look for what the real device has and the CAD lacks or shows wrongly, where it matters for the simulation: objects that stand in or on the device in use (racks, holders, blocks, containers), parts drawn as one closed block that are open in reality, and missing parts.
2. Draw what you find in `work/cad/build.py` as simple solids, each object as its own part with a clear English name: the file loads `{STEP_NAME}` (`Module.load`: every part of it comes with its name, its shape and its place), adds and changes parts, and saves `{REVISED_NAME}`. Estimate sizes and places from the photos and the CAD around them. Keep this step short and coarse. Features that repeat (rows or grids of holes, wells or slots, identical objects) are made once and repeated in a loop. Open only the cavities that an object or a tool enters during a run; leave other holes and surface detail out. Keep every unchanged part as it is: the same parts, names and places, in the same frame and units.
3. Running `work/cad/build.py` writes the result as one STEP file `{REVISED_NAME}`; the tool runs the file again after you and takes the STEP it writes then as the CAD. Write a plain text file `revised_log.txt` with one line per change: what, why (which photo), and which sizes are estimates. These are the only files you add next to `{STEP_NAME}`; keep every other file in `work/`. Do not change `{STEP_NAME}` or the photos.
4. Write `work/cad_revisions.json`: `{"up_axis": <the STEP axis that points up: "+X", "-X", "+Y", "-Y", "+Z" or "-Z", or null>, "changes": [{"name": <short name>, "change": "added" | "changed" | "removed", "parts": [<names of its parts in {REVISED_NAME}>], "note": <what and why, one short sentence>, "estimate": <which sizes or places are estimates>}]}`. The person sees these on a review page, with boxes around the parts.
5. If the photos show nothing to change: copy `{STEP_NAME}` unchanged to `{REVISED_NAME}`, say so in `revised_log.txt`, write `"changes": []`, and write the empty file `round0/NO_CHANGE` last. Then stop.
6. Otherwise write the empty file `round0/READY` last. Your final message says in two or three plain English sentences what you changed and which sizes you estimated, naming the changes as in `work/cad_revisions.json`; it asks nothing. No coordinates and no part ids.

Work only inside the current working directory, including temporary files (do not use /tmp). Do not read or search files outside it. Never stop processes by name or by filter; stop only a process you started, by its PID.
