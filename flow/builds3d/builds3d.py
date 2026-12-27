"""Made parts written in Partdown (`NAME.part` in work/cad), built as exact solids for `Module.add`.

    from builds3d import parts
    P = parts({"Base plate": "base_plate.part", "Left post": ("post.part", {"height": 120}), "Right post": ("post.part", {"height": 90})})
    m.add("Left post", moved(P["Left post"], x=-60, z=10))

Each solid stands in the axes of its own file, in millimetres. One call builds them all: give it every made part at once.
To look at one file: python tools/builds3d.py work/cad/post.part height=120 --picture work/tmp/post.png
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
APART = 10000.0
ORIGIN = "\n  frame file_origin = place(origin: [0, 0, 0], z: [0, 0, 1], x: [1, 0, 0])\n"
CHAT = re.compile(r"Names and words that come|Idea \{|\s*This wrote|If you have changes|"
                  r"WARNING (With any file|couldInjure|This exports|Sizes may have|The build's own|This wrote|The person|If they|design\.json|UNKNOWN whether the files' check)")


def _run(files: Path, main: str, *words) -> list:
    at = json.loads((HERE / "builds3d.json").read_text(encoding="utf-8"))
    if hashlib.sha256(Path(at["engine"]).read_bytes()).hexdigest() != at["sha256"]:
        raise RuntimeError("the engine of 3D Builds is not the one this tool was made for")
    work = Path("work/tmp")
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work, prefix="builds3d_") as d:
        home = Path(d).resolve()
        (home / "p").mkdir()
        for f in files.iterdir():
            if f.suffix == ".part":
                text, end, rest = f.read_text(encoding="utf-8-sig").rpartition("}")
                (home / "p" / f"{f.name}.txt").write_text(f"{text}{ORIGIN}{end}{rest}", encoding="utf-8", newline="\n")
        (home / "p" / "main.asm.txt").write_text(main, encoding="utf-8", newline="\n")
        env = {**os.environ, "USERPROFILE": str(home), "HOME": str(home), "TEMP": str(home), "TMP": str(home), "TMPDIR": str(home)}
        r = subprocess.run([shutil.which("node") or at["node"], at["engine"], str(home / "p"), "--manifest", "new", *map(str, words)], env=env,
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    said = [x for x in (r.stdout + "\n" + r.stderr).splitlines() if x.strip() and not CHAT.match(x)]
    if bad := [x for x in said if x.startswith("ERROR") and not x.startswith("ERROR [")] or [x for x in said if x.startswith("ERROR")]:
        raise ValueError("Partdown: " + "\n".join(dict.fromkeys(bad)))
    return said


def _asm(rows: list) -> str:
    out = ["partdown 2", 'assembly "parts" {']
    for i, (file, sizes) in enumerate(rows):
        out += [f'  use p{i} = part("{file}"{"".join(f", {k}: {v:g}" if isinstance(v, float) else f", {k}: {v}" for k, v in sizes.items())})',
                f"  frame f{i} = place(origin: [{i * APART:g}, 0, 0], z: [0, 0, 1], x: [1, 0, 0])", f"  joint j{i} = fixed(f{i}, p{i}.file_origin, same_way: true)"]
    return "\n".join([*out, "}", ""])


def parts(wanted: dict, folder="work/cad", quiet=False) -> dict:
    """{name: file or (file, {param: value})} -> {name: solid}."""
    sys.path.insert(0, str(HERE))
    from cadkit import bbox, fuse, moved, read_step
    rows = [(w, {}) if isinstance(w, str) else (w[0], dict(w[1])) for w in wanted.values()]
    same = list(dict.fromkeys(json.dumps(r) for r in rows))
    with tempfile.TemporaryDirectory(prefix="step_", dir=_tmp()) as d:
        step = Path(d).resolve() / "parts.step"
        said = _run(Path(folder), _asm([json.loads(x) for x in same]), "--step", step)
        got = {}
        for _, shape, _ in read_step(step):
            b = bbox(shape)
            got.setdefault(round((b[0] + b[3]) / 2 / APART), []).append(shape)
    if not quiet:
        print("\n".join(x for x in said if x.startswith("WARNING")))
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.TopLoc import TopLoc_Location
    built = {}
    for i, key in enumerate(same):
        if i not in got:
            raise ValueError(f"{json.loads(key)[0]} made no solid")
        s = moved(got[i][0] if len(got[i]) == 1 else fuse(*got[i]), x=-i * APART)
        built[key] = BRepBuilderAPI_Transform(s.Located(TopLoc_Location()), s.Location().Transformation(), True).Shape()  # no place of its own left
    return {n: built[json.dumps(r)] for n, r in zip(wanted, rows)}


def _tmp() -> Path:
    Path("work/tmp").mkdir(parents=True, exist_ok=True)
    return Path("work/tmp")


if __name__ == "__main__":
    f, rest = Path(sys.argv[1]), sys.argv[2:]
    pic = rest[rest.index("--picture") + 1] if "--picture" in rest else None
    sizes = {k: v for k, v in (x.split("=", 1) for x in rest if "=" in x)}
    try:
        print("\n".join(_run(f.parent, _asm([(f.name, sizes)]), *(["--picture", Path(pic).resolve()] if pic else []), "--check", "all")))
    except ValueError as e:
        raise SystemExit(str(e)) from None
