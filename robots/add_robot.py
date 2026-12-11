"""Add a robot arm or a mobile robot to the robot list from its maker's description files.

  python robots/add_robot.py fetch <id>...    get the files robot.json names (its "description files" source) into robots/<id>/urdf;
                                              a gripper of robots/_tools/<id>.json into robots/_tools/<id>
  python robots/add_robot.py build <id>...    expand its URDF; write the kinematics into robot.json and the link boxes into boxes.json
  python robots/add_robot.py new <id> --urdf <file> --maker <maker> --model <model> [--kind arm|mobile] [--dof N] [--usd <file>]
                                              a robot of your own: its description folder is copied to robots/<id>/urdf, then built
  python robots/add_robot.py index            write ROBOTS.md from every robot.json

A xacro file needs the xacro package: uv pip install --python <the flow's python> xacro
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROBOTS = Path(__file__).resolve().parent
TOOLS = ROBOTS / "_tools"
sys.path[:0] = [x for x in (str(ROBOTS.parent / "flow"),) if x not in sys.path]
MESH = (".stl", ".obj", ".dae", ".ply", ".glb")
FLANGE = re.compile(r"(^|_)(tool0|flange|link_eef|ee_link|eef|end_effector)$")
NOT_ARM = re.compile(r"finger|knuckle|gripper|hand|jaw|pad|wheel|caster", re.I)


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write(path: Path, doc: dict) -> None:
    path.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def described(r: dict) -> dict | None:
    return next((s for s in r.get("sources") or [] if s.get("what") == "description files" and s.get("url")), None)


def fetch(rid: str) -> str:
    """A robot's description files into robots/<id>/urdf; a tool's (robots/_tools/<id>.json) into robots/_tools/<id>."""
    tool = TOOLS / f"{rid}.json"
    if tool.is_file():
        folder, s = TOOLS, described(read(tool))
        dst = TOOLS / rid
    else:
        folder, s = ROBOTS / rid, described(read(ROBOTS / rid / "robot.json"))
        dst = folder / "urdf"
    if not s or not s.get("commit"):
        return f"{rid}: no description files with a commit are named"
    mark = dst / ".fetched"
    if mark.is_file() and mark.read_text(encoding="utf-8").strip() == s["commit"]:
        return f"{rid}: up to date ({s['commit'][:8]})"
    shutil.rmtree(dst, ignore_errors=True)
    dst.mkdir(parents=True)
    paths = [x.strip() for x in str(s.get("path") or "").split(",") if x.strip()]

    def git(*a):
        subprocess.run(["git", "-C", str(dst), *a], check=True, capture_output=True, text=True)
    git("init", "-q")
    git("remote", "add", "origin", s["url"])
    if paths:
        git("sparse-checkout", "set", "--no-cone", "package.xml", *[f"/{p.strip('/')}/" if "." not in Path(p).name else f"/{p}" for p in paths])
    git("fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", s["commit"])
    git("checkout", "-q", "FETCH_HEAD")
    shutil.rmtree(dst / ".git", onerror=lambda f, path, _: (Path(path).chmod(0o700), f(path)))
    mark.write_text(s["commit"] + "\n", encoding="utf-8")
    return f"{rid}: {s['url']} at {s['commit'][:8]} -> {dst.relative_to(ROBOTS.parent).as_posix()}"


def packages(top: Path) -> dict:
    out = {}
    for x in top.rglob("package.xml"):
        try:
            out.setdefault(ET.parse(x).getroot().findtext("name").strip(), x.parent)
        except (ET.ParseError, AttributeError):
            continue
    return out


def expand(folder: Path, r: dict) -> Path:
    src = folder / r["files"]["urdf"]
    if src.suffix != ".xacro":
        return src
    try:
        import xacro
        import xacro.substitution_args as SA
    except ImportError:
        raise SystemExit("this robot's description is xacro: uv pip install --python <the flow's python> xacro") from None
    pk = packages(folder / "urdf")
    SA._eval_find = lambda name: str(pk.get(name, folder / "urdf"))  # noqa: SLF001 - no ROS here: a package is a folder with package.xml
    args = r.get("xacro_args") or {}
    if isinstance(args, str):
        args = dict(a.split(":=", 1) for a in args.split())
    doc = xacro.process_file(str(src), mappings={k: str(v) for k, v in args.items()})
    out = folder / "urdf" / f"{folder.name}.urdf"
    out.write_text(doc.toprettyxml(indent=" "), encoding="utf-8")
    return out


def mesh_path(uri: str, folder: Path, urdf: Path, pk: dict) -> str | None:
    if uri.startswith("package://"):
        name, _, rest = uri[len("package://"):].partition("/")
        p = pk.get(name, folder / "urdf") / rest
    elif uri.startswith("file://"):
        p = Path(uri[len("file://"):])
    else:
        p = (urdf.parent / uri)
    p = p.resolve()
    try:
        return p.relative_to(folder.resolve()).as_posix() if p.is_file() else None
    except ValueError:
        return None


def nums(text, n=3, default=0.0) -> list:
    return [float(v) for v in text.split()] if text else [default] * n


def chain(root: ET.Element, dof: int | None, base: str | None, flange: str | None) -> tuple[str, list, str]:
    joints = {j.get("name"): j for j in root.findall("joint")}
    kids = {j.find("child").get("link"): j for j in joints.values()}
    under: dict[str, list] = {}
    for j in joints.values():
        under.setdefault(j.find("parent").get("link"), []).append(j)
    links = [x.get("name") for x in root.findall("link")]
    base = base or next(x for x in links if x not in kids)

    def moving(j):
        return j.get("type") not in ("fixed", "floating", "planar") and j.find("mimic") is None and not NOT_ARM.search(j.get("name"))

    def depth(link):
        return max((moving(j) + depth(j.find("child").get("link")) for j in under.get(link, []) if not NOT_ARM.search(j.find("child").get("link"))), default=0)
    if flange:
        path, link = [], flange
        while link != base:
            path.insert(0, kids[link])
            link = kids[link].find("parent").get("link")
        return base, path, flange
    path, link, n = [], base, 0
    while under.get(link) and (dof is None or n < dof):
        j = max((j for j in under[link] if not NOT_ARM.search(j.find("child").get("link"))),
                key=lambda j: moving(j) + depth(j.find("child").get("link")), default=None)
        if j is None or (moving(j) + depth(j.find("child").get("link"))) == 0:
            break
        path.append(j)
        n += moving(j)
        link = j.find("child").get("link")
    ends = [j for j in under.get(link, []) if j.get("type") == "fixed" and FLANGE.search(j.find("child").get("link"))]
    while ends:
        path.append(ends[0])
        link = ends[0].find("child").get("link")
        ends = [j for j in under.get(link, []) if j.get("type") == "fixed" and FLANGE.search(j.find("child").get("link"))]
    return base, path, link


def joint_row(j: ET.Element) -> dict:
    o, lim, a = j.find("origin"), j.find("limit"), j.find("axis")
    kind = "revolute" if j.get("type") == "continuous" else j.get("type")
    row = {"name": j.get("name"), "type": kind, "parent": j.find("parent").get("link"), "child": j.find("child").get("link"),
           "xyz": nums(o.get("xyz") if o is not None else None), "rpy": nums(o.get("rpy") if o is not None else None)}
    if kind != "fixed":
        row["axis"] = nums(a.get("xyz") if a is not None else "1 0 0")
        cont = j.get("type") == "continuous"
        for k in ("lower", "upper", "velocity", "effort"):
            v = lim.get(k) if lim is not None else None
            row[k] = None if v is None or (cont and k in ("lower", "upper")) else float(v)
    return row


def visual(link: ET.Element, folder: Path, urdf: Path, pk: dict) -> dict | None:
    best = None
    for tag in ("visual", "collision"):
        for v in link.findall(tag):
            m = v.find("geometry/mesh")
            if m is None:
                continue
            f = mesh_path(m.get("filename"), folder, urdf, pk)
            if not f or Path(f).suffix.lower() not in MESH:
                continue
            o = v.find("origin")
            row = {"file": f, "xyz": nums(o.get("xyz") if o is not None else None), "rpy": nums(o.get("rpy") if o is not None else None),
                   "scale": nums(m.get("scale"), 3, 1.0) if m.get("scale") else [1.0, 1.0, 1.0]}
            if Path(f).suffix.lower() in (".stl", ".obj", ".ply"):
                return row
            best = best or row
    return best


def shapes(link: ET.Element) -> list:
    """The boxes, cylinders and spheres a link is drawn with (its collision shapes when it has no drawing)."""
    for tag in ("visual", "collision"):
        out = []
        for v in link.findall(tag):
            o, g = v.find("origin"), v.find("geometry")
            for kind in ("box", "cylinder", "sphere"):
                x = g.find(kind) if g is not None else None
                if x is not None:
                    out.append({"type": kind, "size": nums(x.get("size")) if kind == "box" else [float(x.get(k) or 0) for k in ("radius", "length")][:1 + (kind == "cylinder")],
                                "xyz": nums(o.get("xyz") if o is not None else None), "rpy": nums(o.get("rpy") if o is not None else None)})
        if out:
            return out
    return []


def attach(r: dict, k: dict) -> None:
    import arm as ARM
    got = ARM.with_tool({**r, "kinematics": k}, ARM.gripper(ROBOTS, r.get("gripper")))
    k.update(got["kinematics"])
    r["tools"] = got["tools"]


def build(rid: str) -> str:
    folder = ROBOTS / rid
    r = read(folder / "robot.json")
    if not (r.get("files") or {}).get("urdf") or not (folder / r["files"]["urdf"]).is_file():
        return f"{rid}: no description files here (fetch first)"
    urdf = expand(folder, r)
    root, pk = ET.parse(urdf).getroot(), packages(folder / "urdf")
    hint = r.get("chain") or {}
    base, path, flange = chain(root, None if r.get("kind") == "mobile" else r.get("dof"), hint.get("base"), hint.get("flange"))
    links = {x.get("name"): x for x in root.findall("link")}
    rows = [joint_row(j) for j in path]
    meshes = {n: m for n in [base, *(j["child"] for j in rows)] if (m := visual(links[n], folder, urdf, pk))}
    if r.get("kind") == "mobile":
        every = {n: m for n, x in links.items() if (m := visual(x, folder, urdf, pk))}
        tree = [joint_row(j) for j in root.findall("joint")]
        r["kinematics"] = {"base": base, "joints": tree, "meshes": every, "shapes": {n: v for n, x in links.items() if (v := shapes(x))}, "top": hint.get("top"),
                           "source": f"Read from {urdf.relative_to(folder).as_posix()} by robots/add_robot.py."}
        write(folder / "robot.json", r)
        return f"{rid}: mobile robot, {len(every)} link meshes, base {base}"
    moving = [j for j in rows if j["type"] != "fixed"]
    if r.get("dof") and len(moving) != r["dof"]:
        return f"{rid}: found {len(moving)} moving joints from {base} to {flange}, robot.json says dof {r['dof']}: give chain.base and chain.flange"
    home = r.get("home") or [min(max(0.0, j["lower"] if j["lower"] is not None else -math.inf), j["upper"] if j["upper"] is not None else math.inf)
                             for j in moving]
    k = {"base": base, "flange": flange, "joints": rows, "meshes": meshes, "home": home,
         "source": f"Read from {urdf.relative_to(folder).as_posix()} by robots/add_robot.py"
                   + (f" (xacro {r['files']['urdf']} with {r.get('xacro_args')})" if r["files"]["urdf"].endswith(".xacro") else "")
                   + ". Units m, rad; each joint origin is the child frame in the parent frame; the axis is in the child frame."}
    attach(r, k)
    r["kinematics"] = k
    write(folder / "robot.json", r)
    import arm as ARM
    import reach as REACH
    if ARM.load(r) is None:
        return f"{rid}: the kinematics do not load"
    doc = REACH.measure_boxes(folder)
    return f"{rid}: {len(moving)} joints {base} -> {flange}, {len(meshes)} link meshes, {len(doc['links'])} link boxes" + (
        f", tool {k['tool']['name']}" if k.get("tool") else ", no tool")


def new(a) -> str:
    folder = ROBOTS / a.id
    if (folder / "robot.json").exists():
        raise SystemExit(f"robots/{a.id} is there already")
    src = Path(a.urdf).resolve()
    top = src.parent if src.is_file() else src
    shutil.copytree(top, folder / "urdf")
    main = src.name if src.is_file() else next((p.relative_to(top).as_posix() for p in sorted(top.rglob("*.urdf*"))), None)
    if not main:
        raise SystemExit(f"no URDF in {src}")
    write(folder / "robot.json", {"id": a.id, "maker": a.maker, "model": a.model, "kind": a.kind, "dof": a.dof,
                                  "files": {"urdf": f"urdf/{main}", "usd": a.usd}, "tools": [], "gripper": a.gripper,
                                  "sources": [{"what": "description files", "url": None, "path": str(src), "license": "the person's own"}],
                                  "notes": "Added by the person with robots/add_robot.py new.", "kinematics": None})
    return build(a.id)


def line(r: dict) -> str:
    if r.get("summary"):
        return r["summary"]
    f, words = r.get("files") or {}, [r["id"], f"{r.get('maker') or ''} {r.get('model') or ''}".strip()]
    if r.get("kind") == "mobile":
        words += [f"{r.get('drive') or 'drive ?'}", "size " + " x ".join(f"{v:g}" for v in r.get("size_mm") or []) + " mm" if r.get("size_mm") else "size ?",
                  f"payload {r['payload_kg']:g} kg" if r.get("payload_kg") is not None else "payload ?",
                  f"speed {r['max_speed_mps']:g} m/s" if r.get("max_speed_mps") is not None else "speed ?",
                  f"top: {r['top']}" if r.get("top") else "top: ?"]
    else:
        words += [f"{r.get('dof') or '?'} axes", f"reach {r['reach_mm']:g} mm" if r.get("reach_mm") else "reach ?",
                  f"payload {r['payload_kg']:g} kg" if r.get("payload_kg") is not None else "payload ?",
                  f"mass {r['mass_kg']:g} kg" if r.get("mass_kg") is not None else "mass ?",
                  "base " + (r["base"].get("bolts") or r["base"].get("shape") or "?") if r.get("base") else "base ?"]
    tool = next((t["name"] for t in r.get("tools") or []), None)
    if r.get("kind") != "mobile" and r.get("base"):
        b, z = r["base"], (r["base"].get("size_mm") or [])
        shape = f"round Ø{z[0]:g} mm" if b.get("shape") == "round" and z else ("outline " + " x ".join(f"{v:g}" for v in z) + " mm") if z else ""
        words[-1] = "base " + ", ".join(x for x in (shape, b.get("bolts")) if x)
    words += [f"files: urdf {'yes' if f.get('urdf') else 'no'}, usd {'yes' if f.get('usd') else 'no'}, motion {'yes' if r.get('kinematics') else 'no'}"]
    if r.get("kind") != "mobile":
        words.append(f"gripper: {tool}" if tool else "gripper: none listed")
    return " | ".join(words)


def index() -> str:
    every = [r for f in sorted(ROBOTS.glob("*/robot.json")) if (r := read(f)).get("listed", True)]
    head = (ROBOTS / "ROBOTS.md").read_text(encoding="utf-8").split("\n## Robot arms", 1)[0].rstrip() if (ROBOTS / "ROBOTS.md").is_file() else "# Robots"
    body = [head, "", "## Robot arms", ""] + [line(r) for r in every if r.get("kind", "arm") == "arm"]
    grip = [grip_line(t) for f in sorted(TOOLS.glob("*.json")) if not f.name.endswith(".boxes.json")
            and isinstance((t := read(f)).get("tool"), dict) and t.get("listed", True)]
    if grip:
        body += ["", "## Grippers", "", "An arm carries the gripper its line names; `asset.gripper` puts one of these on it instead.", ""] + grip
    mob = [line(r) for r in every if r.get("kind") == "mobile"]
    if mob:
        body += ["", "## Mobile robots", ""] + mob
    (ROBOTS / "ROBOTS.md").write_text("\n".join(body) + "\n", encoding="utf-8", newline="\n")
    return f"ROBOTS.md: {len(every)} robots, {len(grip)} grippers"


def grip_line(t: dict) -> str:
    x, o = t["tool"], t["tool"].get("opening_mm")
    return " | ".join([t["id"], x.get("name") or t["id"], x.get("type") or "parallel",
                       f"opening {o[0]:g} to {o[1]:g} mm" if isinstance(o, list) else "opening ?",
                       f"force {x['grip_force_n']:g} N" if isinstance(x.get("grip_force_n"), (int, float)) else "force ?",
                       f"mass {x['mass_kg']:g} kg" if x.get("mass_kg") is not None else "mass ?",
                       f"files: urdf {'yes' if x.get('urdf') else 'no'}, usd {'yes' if x.get('usd') else 'no'}, motion {'yes' if t.get('kinematics') else 'no'}"])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("fetch", "build"):
        sub.add_parser(c).add_argument("ids", nargs="+")
    n = sub.add_parser("new")
    n.add_argument("id")
    n.add_argument("--urdf", required=True)
    n.add_argument("--maker", required=True)
    n.add_argument("--model", required=True)
    n.add_argument("--kind", choices=("arm", "mobile"), default="arm")
    n.add_argument("--dof", type=int)
    n.add_argument("--usd")
    n.add_argument("--gripper")
    sub.add_parser("index")
    a = ap.parse_args()
    if a.cmd == "index":
        print(index())
    elif a.cmd == "new":
        print(new(a))
        print(index())
    else:
        for rid in a.ids:
            try:
                print(fetch(rid) if a.cmd == "fetch" else build(rid))
            except (subprocess.CalledProcessError, OSError, KeyError, ValueError, ET.ParseError) as e:
                print(f"{rid}: {type(e).__name__}: {getattr(e, 'stderr', '') or e}")
        if a.cmd == "build":
            print(index())


if __name__ == "__main__":
    main()
