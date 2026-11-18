# library: reference CAD for stage 2

A library of STEP files that the agent may consult while it designs a new device: 72 complete machines in
`devices/` and 6,730 parts, sub-assemblies and labware in `components/`, with one description file. Robot arms are not here: `robots/` at the top of the repository
holds the models their makers publish, and those are used as they are.

```
LIBRARY.md       one line per file: path | what it is | box size in mm | source key; the sources are listed at the end
SNAPSHOT.json    size and sha256 of every file
devices/         complete machines, one file each (liquid handlers, gantries, instruments, ...)
components/      motors, linear guides, bearings, profiles, grippers, labware, parts of published devices, ...
tools/           inspect_step.py (solids, part names, box size), render_step.py (PNG views with one camera rule)
```

## How the agent uses it

The harness copies a folder `reference_r0/` into a module that is made from a text or photos. When that folder
holds `library/LIBRARY.md`, the agent is told to search the file by keyword instead of reading it whole, to open
the models it finds, and to design its own parts from what it sees there (sizes, proportions, how something is
fastened). A component that is exactly the part needed may be brought in with the fewest changes. Devices are
only to look at. The agent names the models it looked at and the ones it brought in
(`revised_log.txt`, `work/cad_revisions.json`). The wording is in `flow/aflow.py`.

To use the library, place or link this folder as `<root>/reference_r0/library/` next to your module folders.

## What was registered

1. Only models whose licence allows use and change, or CAD of our own laboratory; every source key at the end of
   `LIBRARY.md` gives the maker, the licence, whether it may be passed on, and the link.
2. Vendor and journal CAD counts as CAD of something that works. Other models were taken only with evidence
   that the device or part exists and works (a paper, a video, the maker's documentation).
3. Vendor CAD whose terms forbid changing it or passing it on is not in the library.

## Getting the STEP files

The STEP files are not tracked in git. `SNAPSHOT.json` lists them with sizes and sha256 so that a copy can be
checked. Twelve files under `devices/albatross_platform/` and the parts derived from them are CAD of our
laboratory; the remaining files come from the public sources named in `LIBRARY.md`.

A CAD session gets the library inside its own folder as hard links (`reference/library/`), not as a copy. Keep the
STEP files read-only (`attrib +R *.step /S`), so that a session cannot change an original through its link.
