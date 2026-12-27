## Made parts in Partdown

This project draws its made parts in Partdown, a text language for parts with named sizes, built by a CAD engine on this computer into exact solids. `tools/partdown.md` explains the language (read "Partdown" to "Features", "Frames" and "What builds well" first; its assemblies, checks of motion and STEP import are not needed here), and `tools/builds3d.py` builds the files (read its head).

- Every part with `source` "make" that you draw or change from now on is a file `work/cad/<name>.part`. Its sizes that a person may want to change are `param` lines with a range and a label; the others are formulas of them. Parts that differ only in sizes share one file. A comment above a feature says what it is for.
- `work/cad/build.py` stays the one file that makes the CAD: it calls `parts({...})` of `tools/builds3d.py` once for all the made parts, gives the sizes that several parts share as params from its names at the top, puts each solid in its place with `moved` or `rotated` of `tools/cadkit.py`, and adds it with `Module.add`.
- Bought parts, cables, hoses and the parts of a STEP file are drawn with `tools/cadkit.py` as before. So is a made part that Partdown cannot build after a second try: say which and why in `revised_log.txt`.
- Look at one file with `tools/builds3d.py work/cad/<name>.part --picture work/tmp/<name>.png`. Put `check min_wall >= <mm>` into the file of a part whose thinnest wall matters; this command runs the checks.
- A part that exists already and does not change stays as it is.
- Only the two tools above are yours to use: do not look for the engine itself.
