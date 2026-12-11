"""One item of the person's CAD library from a STEP file: <folder>/<folder name>.step and picture.png.

    python ui/library_part.py <step> <item folder> [--only <part name> ...] [--as-is]
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def up_of(step: Path) -> str:
    for d in list(step.resolve().parents)[:4]:
        f = d / "work" / "cad_revisions.json"
        if f.is_file():
            try:
                up = json.loads(f.read_text(encoding="utf-8")).get("up_axis")
            except (OSError, ValueError):
                return "Z"
            return "Y" if isinstance(up, str) and up.upper().endswith("Y") else "Z"
    return "Z"


def picture(step: Path, out: Path, up: str = "Z") -> bool:
    try:
        r = subprocess.run([sys.executable, str(REPO / "2_cad" / "library" / "tools" / "render_step.py"), str(step), str(out.with_suffix("")),
                            "--size", "640", "--up", up], capture_output=True, timeout=300)
        made = out.with_name(out.stem + "_iso.png")
        if r.returncode or not made.is_file():
            return False
        made.replace(out)
        return True
    except (OSError, subprocess.TimeoutExpired):
        return False


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("step", type=Path)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--only", nargs="+", help="the parts to keep (names in the STEP); all when left out")
    ap.add_argument("--as-is", action="store_true", help="keep the file as it is")
    ap.add_argument("--up", choices=["Y", "Z"], help="the file's up axis; read from the module's cad_revisions.json when left out")
    a = ap.parse_args()
    a.folder.mkdir(parents=True, exist_ok=True)
    out = a.folder / f"{a.folder.name}.step"
    if a.as_is:
        shutil.copyfile(a.step, out)
        taken = None
    else:
        sys.path.insert(0, str(REPO / "2_cad"))
        import cadkit
        m = cadkit.Module(a.folder.name)
        taken = m.load(a.step, only=set(a.only) if a.only else None)
        m.save(out, manifest=a.folder / "parts.json", strict=False)
    print(json.dumps({"step": out.name, "parts": taken, "picture": picture(out, a.folder / "picture.png", a.up or up_of(a.step))}))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
