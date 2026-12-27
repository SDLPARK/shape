"""python take.py <home> <artifact-type folder> <sha256 of cli.mjs>: checks the files of 3D Builds that Claude Code saved from the person's account, draws one
part with them and puts them where the CAD stage finds them. None of these files is in the repository of SHAPE."""
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PART = 'partdown 2\npart "Trial" {\n  body = tube(along: [[0, 0, 0], [0, 0, 20]], d: 6, wall: 1)\n}\n'


def main(home: Path, folder: Path, sha: str) -> None:
    rows = [x.split() for x in (folder / "cli-files.txt").read_text(encoding="utf-8").splitlines() if x.strip()]
    want = {r[2].removeprefix("artifact-type/"): r[0] for r in rows if not re.search(r"/(solver|physics)/", r[2])}
    if want.get("cli.mjs") != sha.lower():
        raise SystemExit("cli-files.txt is not of the release whose SHA-256 was given")
    if bad := [f for f, s in want.items() if not (folder / f).is_file() or hashlib.sha256((folder / f).read_bytes()).hexdigest() != s]:
        raise SystemExit("missing or wrong: " + ", ".join(f"artifact-type/{f}" for f in bad))
    node = shutil.which("node")
    said = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip() if node else ""
    least = json.loads(Path(__file__).with_name("extension.json").read_text(encoding="utf-8"))["needs"]["node"]
    if not said or int(said.lstrip("v").split(".")[0]) < least:
        raise SystemExit(f"Node {least} or newer is needed (https://nodejs.org), found {said or 'none'}")
    home.mkdir(parents=True, exist_ok=True)
    (home / "ready.json").unlink(missing_ok=True)
    new = home / "engine" / sha[:12]
    for f in want:
        (new / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(folder / f, new / f)
    with tempfile.TemporaryDirectory(dir=home) as d:
        (Path(d) / "p").mkdir()
        (Path(d) / "p" / "main.part.txt").write_text(PART, encoding="utf-8")
        r = subprocess.run([node, str(new / "cli.mjs"), str(Path(d) / "p"), "--manifest", "new", "--step", str(Path(d) / "trial.step")],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, stdin=subprocess.DEVNULL)
        if not (Path(d) / "trial.step").is_file():
            raise SystemExit("the engine drew no part: " + (r.stdout + r.stderr).strip()[-1500:])
    (home / "tools").mkdir(exist_ok=True)
    shutil.copy2(new / "kernel" / "partdown.md", home / "tools" / "partdown.md")
    (home / "tools" / "builds3d.json").write_text(json.dumps({"engine": (new / "cli.mjs").as_posix(), "sha256": sha.lower(), "node": Path(node).as_posix()}), encoding="utf-8")
    (home / "ready.json").write_text(json.dumps({"cli": sha.lower()}), encoding="utf-8")
    for old in (home / "engine").iterdir():
        if old != new:
            shutil.rmtree(old, ignore_errors=True)
    print("ready")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
