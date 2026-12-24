"""Add a robot arm or a mobile robot to the robot list from its maker's description files.

  python robots/add_robot.py fetch <id>...    get the files robot.json names (its "description files" source) into robots/<id>/urdf;
                                              a gripper of robots/_tools/<id>.json into robots/_tools/<id>
  python robots/add_robot.py build <id>...    expand its URDF; write the kinematics into robot.json and the link boxes into boxes.json
  python robots/add_robot.py new <id> --urdf <file> --maker <maker> --model <model> [--kind arm|mobile] [--dof N] [--usd <file>]
                                              a robot of your own: its description folder (--top, else the folder of the URDF) is copied to
                                              robots/<id>/urdf, then built; ROBOTS.md does not name it, the concept is given its line
  python robots/add_robot.py index            write ROBOTS.md from every robot.json
  python robots/add_robot.py tool <id>...     a gripper of robots/_tools/<id>.json: fetch its description files, then measure its kinematics,
                                              tool.room_mm and <id>.boxes.json on the maker's meshes (run index afterwards for ROBOTS.md)

A gripper's tool file holds id, maker, model, sources (its "description files" with url, commit and path; a gripper of your own: its
files in robots/_tools/<id> and no commit), a note, and tool {name, type (parallel, adaptive or vacuum), urdf (a .urdf or .xacro under
robots/_tools/<id>), xacro_args, specs (opening_mm, mass_kg, grip_force_n, ...) and where needed root (the gripper's top link in a
description of arm and gripper), macro {name, args} (a xacro that only defines the gripper), mount {xyz, rpy, basis, mesh} (a coupling the
description leaves out; mesh {file, xyz, rpy}, in the flange's frame, is what it looks like), flange_link (the arm link the description puts it on)}. Values it cannot measure are null, and its notes say why.

What a robot.json can add for its description: more "description files" sources after the first (packages the description includes
from other repositories, each fetched into urdf/_deps/<repository>); xacro_args (a value may be $(find <package>)/<file>, as a launch
file passes it); macro {name, args} (a file that only defines the robot's macro, called once); chain {base, flange, dof} (the one arm a
robot of two arms is described by, and its joints; or the flange link where the description's own frame turns z into the arm); chain.face
{xyz, rpy, basis} (the mounting face in the flange link's frame, measured on the maker's mesh, where the description has no frame on it
with z leaving the arm). Its notes say where each value comes from.

ROBOTS.md marks an arm or a mobile robot `share: yes` when every licence of its "description files" (license, and mesh_license where the meshes come under
terms of their own) is a known open one (flow/licence.py). A robot added with `new` is `share: no` until its robot.json names such a licence.

A xacro file needs the xacro package: uv pip install --python <the flow's python> xacro
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from html import escape
from pathlib import Path

ROBOTS = Path(__file__).resolve().parent
TOOLS = ROBOTS / "_tools"
sys.path[:0] = [x for x in (str(ROBOTS.parent / "flow"),) if x not in sys.path]
from licence import why_private  # noqa: E402

MESH = (".stl", ".obj", ".dae", ".ply", ".glb")
FLANGE = re.compile(r"(^|_)(tool0|flange|link_eef|link_ee|ee_link|eef|end_effector(_link)?|tcp)$")
NOT_ARM = re.compile(r"finger|knuckle|gripper|hand|jaw|pad|wheel|caster", re.I)


def arm_link(name: str) -> bool:
    """A link the arm's chain may run through: not a gripper's or a wheel's, unless it is the flange (a hand_flange, say)."""
    return not NOT_ARM.search(name) or bool(FLANGE.search(name))


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write(path: Path, doc: dict) -> None:
    path.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def rmtree(p: Path) -> None:
    """Remove a folder, its read-only files (git's objects on Windows) too."""
    if p.exists():
        shutil.rmtree(p, **{"onexc" if sys.version_info >= (3, 12) else "onerror": lambda f, path, _: (Path(path).chmod(0o700), f(path))})


def descriptions(r: dict) -> list:
    """Every "description files" source: the first holds the robot's own description, the others the packages it includes from
    other repositories (each fetched into <the first's folder>/_deps/<repository>)."""
    return [s for s in r.get("sources") or [] if s.get("what") == "description files" and s.get("url")]


def described(r: dict) -> dict | None:
    return next(iter(descriptions(r)), None)


DEPS = "_deps"


def checkout(s: dict, dst: Path) -> None:
    """One repository at its commit into dst; with a path, only that path (and every package.xml)."""
    dst.mkdir(parents=True)
    paths = [x.strip() for x in str(s.get("path") or "").split(",") if x.strip()]

    def git(*a):
        subprocess.run(["git", "-C", str(dst), *a], check=True, capture_output=True, text=True)
    git("init", "-q")
    git("remote", "add", "origin", s["url"])
    if paths:
        git("sparse-checkout", "set", "--no-cone", "package.xml", *[f"/{p.strip('/')}/" if "." not in Path(p).name else f"/{p}" for p in paths])
    git("fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", s["commit"])
    try:
        git("checkout", "-q", "FETCH_HEAD")
    except subprocess.CalledProcessError as e:
        if not paths or "invalid path" not in e.stderr:
            raise
        # a file name Windows refuses (a colon, say) elsewhere in the repository: outside the sparse paths nothing is written
        git("-c", "core.protectNTFS=false", "checkout", "-q", "FETCH_HEAD")
    rmtree(dst / ".git")


def fetch(rid: str) -> str:
    """A robot's description files into robots/<id>/urdf; a tool's (robots/_tools/<id>.json) into robots/_tools/<id>."""
    tool = TOOLS / f"{rid}.json"
    r, dst = (read(tool), TOOLS / rid) if tool.is_file() else (read(ROBOTS / rid / "robot.json"), ROBOTS / rid / "urdf")
    every = descriptions(r)
    if not every or not all(s.get("commit") for s in every):
        return f"{rid}: no description files with a commit are named"
    want = " ".join(s["commit"] for s in every)
    mark, home = dst / ".fetched", dst if tool.is_file() else dst.parent
    own = [*((r.get("kinematics") or {}).get("meshes") or {}).values(), ((r.get("tool") or {}).get("mount") or {}).get("mesh")]
    drawn = [x["file"] for m in own if m for x in (m, *(m.get("more") or []))]
    if mark.is_file() and mark.read_text(encoding="utf-8").strip() == want and all((home / x).is_file() for x in drawn):
        return f"{rid}: up to date ({every[0]['commit'][:8]})"
    new = dst.with_name(f"{dst.name}.new")  # what an earlier fetch left stays until all of this one is here
    rmtree(new)
    try:
        for i, s in enumerate(every):
            checkout(s, new / DEPS / s["url"].rstrip("/").removesuffix(".git").rsplit("/", 1)[-1] if i else new)
        rmtree(dst)
        new.rename(dst)
    except BaseException:
        rmtree(new)
        raise
    mark.write_text(want + "\n", encoding="utf-8")
    return f"{rid}: " + ", ".join(f"{s['url']} at {s['commit'][:8]}" for s in every) + f" -> {dst.relative_to(ROBOTS.parent).as_posix()}"


def packages(top: Path) -> dict:
    """Package name -> folder; the robot's own repository before those under _deps."""
    out = {}
    for x in sorted(top.rglob("package.xml"), key=lambda x: DEPS in x.relative_to(top).parts):
        try:
            out.setdefault(ET.parse(x).getroot().findtext("name").strip(), x.parent)
        except (ET.ParseError, AttributeError):
            continue
    return out


def expand(folder: Path, r: dict, top: Path | None = None) -> Path:
    top = top or folder / "urdf"
    src = folder / r["files"]["urdf"]
    if src.suffix != ".xacro":
        return src
    try:
        import xacro
        import xacro.substitution_args as SA
    except ImportError:
        raise SystemExit("this robot's description is xacro: uv pip install --python <the flow's python> xacro") from None
    xacro.open = lambda f, *a, **k: open(f, *a, **({"encoding": "utf-8"} if "b" not in (a[0] if a else k.get("mode", "r")) else {}), **k)
    pk = packages(top)
    SA._eval_find = lambda name: find(pk, name, folder, top).as_posix()  # noqa: SLF001 - no ROS here: a package is a folder with package.xml
    if m := r.get("macro"):  # a file that only defines the robot's macro: call it once, as the maker's generator or launch file does
        call = top / f"{folder.name}.macro.xacro"
        call.write_text(f'<robot name="{folder.name}" xmlns:xacro="http://ros.org/wiki/xacro"><xacro:include filename="{src.as_posix()}"/>'
                        f'<xacro:{m["name"]} ' + " ".join(f'{k}="{escape(str(v))}"' for k, v in (m.get("args") or {}).items()) + "/></robot>\n", encoding="utf-8")
        src = call
    args = r.get("xacro_args") or {}
    if isinstance(args, str):
        args = dict(a.split(":=", 1) for a in args.split() if ":=" in a)
    # a value may name a file of a package as $(find <package>)/..., as the launch files pass them
    args, unset = {k: re.sub(r"\$\(find ([\w-]+)\)", lambda f: find(pk, f[1], folder, top).as_posix(), str(v)) for k, v in args.items()}, {}
    for _ in range(12):  # an argument the description leaves without a default: empty, or false where it is a switch
        try:
            doc = xacro.process_file(str(src), mappings={**args, **unset})
            break
        except Exception as e:  # noqa: BLE001 - xacro raises plain exceptions
            said = " ".join(str(x) for x in (e, getattr(e, "exc", None), e.__cause__, e.__context__) if x)
            m = re.search(r"Undefined substitution argument (\w+)|name '(\w+)' is not defined|evaluating expression '(\w+)'", said)
            name = next((g for g in m.groups() if g), None) if m else None
            if not name or name in unset:
                raise
            unset[name] = "false" if m[2] or m[3] else ""
    if unset:
        r["xacro_unset"] = unset
    out = top / f"{folder.name}.urdf"
    out.write_text(doc.toprettyxml(indent=" "), encoding="utf-8")
    return out


def find(pk: dict, name: str, folder: Path, top: Path | None = None) -> Path:
    """A package's folder: by its package.xml, else a folder of that name, else the top of the fetched files."""
    top = top or folder / "urdf"
    return pk.get(name) or next((d for d in sorted(top.rglob(name)) if d.is_dir()), top)


def mesh_path(uri: str, folder: Path, urdf: Path, pk: dict, top: Path | None = None) -> str | None:
    if uri.startswith("package://"):
        name, _, rest = uri[len("package://"):].partition("/")
        p = find(pk, name, folder, top) / rest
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
    base = base or next((x for x in links if x not in kids), None)
    if base is None:
        raise ValueError("the expanded description has no links: a file that only defines macros needs macro {name, args} in robot.json")

    def moving(j):
        return j.get("type") not in ("fixed", "floating", "planar") and j.find("mimic") is None and not NOT_ARM.search(j.get("name"))

    def depth(link):
        return max((moving(j) + depth(j.find("child").get("link")) for j in under.get(link, []) if arm_link(j.find("child").get("link"))), default=0)
    if flange:
        path, link = [], flange
        while link != base:
            path.insert(0, kids[link])
            link = kids[link].find("parent").get("link")
        return base, path, flange
    path, link, n = [], base, 0
    while under.get(link) and (dof is None or n < dof):
        j = max((j for j in under[link] if arm_link(j.find("child").get("link"))),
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
    """The mesh a link is drawn with; `more` holds the others when it is drawn with several."""
    best, every = None, {"visual": [], "collision": []}
    for tag in every:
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
            every[tag].append(row)
            if Path(f).suffix.lower() in (".stl", ".obj", ".ply") and (best is None or best[2]):
                best = (tag, row, False)
            best = best or (tag, row, True)
    if best is None:
        return None
    more = [x for x in every[best[0]] if x != best[1]]
    return {**best[1], **({"more": more} if more else {})}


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


def initial(folder: Path, urdf: Path, names: list) -> dict | None:
    """The positions the maker's description starts the arm's joints in for a simulation, {q, basis}, for every one of its moving joints or
    None: ros2_control's initial_value of each joint in the expanded URDF, or else the initial_positions a xacro file (a dict) or a yaml
    file of the description sets."""
    def fit(got):
        q = [got[n] if n in got else next((v for k, v in got.items() if n.endswith(k)), None) for n in names]
        return q if names and None not in q else None
    got = {}
    for rc in ET.parse(urdf).getroot().iter("ros2_control"):
        for j in rc.findall("joint"):
            x = next((p.text for s in j.findall("state_interface") if s.get("name") == "position" for p in s.findall("param")
                      if p.get("name") == "initial_value"), None)
            try:
                got[j.get("name")] = float(x)
            except (TypeError, ValueError):
                pass
    if q := fit(got):
        return {"q": q, "basis": f"{urdf.relative_to(folder).as_posix()}: initial_value of ros2_control"}
    num = r"(-?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?)"
    for f in sorted(x for x in (folder / "urdf").rglob("*") if x.suffix.lower() in (".xacro", ".urdf", ".yaml", ".yml") and x.is_file()):
        text = f.read_text(encoding="utf-8", errors="replace")
        if f.suffix.lower() in (".xacro", ".urdf"):
            rows = [dict((k, float(v)) for k, v in re.findall(rf"(\w+)\s*=\s*{num}", m)) for m in re.findall(r"initial_positions\s*:=\s*\$\{\s*dict\(([^)]*)\)", text)]
        else:
            rows = [{k: float(v) for k, v in re.findall(rf"^\s*(\w+)\s*:\s*{num}\s*$", text, re.M)}] if "initial_position" in f.name else []
        for got in rows:
            if q := fit(got):
                return {"q": q, "basis": f"{f.relative_to(folder).as_posix()}: initial_positions"}
    return None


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
    dof = hint.get("dof") or r.get("dof")  # chain.dof: the joints of the one arm a robot of two arms is described by
    base, path, flange = chain(root, None if r.get("kind") == "mobile" else dof, hint.get("base"), hint.get("flange"))
    links = {x.get("name"): x for x in root.findall("link")}
    rows = [joint_row(j) for j in path]
    meshes = {n: m for n in [base, *(j["child"] for j in rows)] if (m := visual(links[n], folder, urdf, pk))}
    if r.get("kind") != "mobile" and flange == "tcp":  # the flow names its own tool point tcp: the description's frame of that name is the mounting face
        rows[-1].update(name="flange_face_fixed", child="flange_face")
        flange = "flange_face"
    if r.get("kind") != "mobile" and hint.get("face"):
        rows.append({"name": "flange_face_fixed", "type": "fixed", "parent": flange, "child": "flange_face",
                     "xyz": [float(v) for v in hint["face"]["xyz"]], "rpy": [float(v) for v in hint["face"]["rpy"]]})
        flange = "flange_face"
    if r.get("kind") == "mobile":
        every = {n: m for n, x in links.items() if (m := visual(x, folder, urdf, pk))}
        tree = [joint_row(j) for j in root.findall("joint")]
        r["kinematics"] = {"base": base, "joints": tree, "meshes": every, "shapes": {n: v for n, x in links.items() if (v := shapes(x))}, "top": hint.get("top"),
                           "source": f"Read from {urdf.relative_to(folder).as_posix()} by robots/add_robot.py"
                                     + (f" (xacro {r['files']['urdf']}" + (f", its macro {r['macro']['name']} called once" if r.get("macro") else "")
                                        + (f" with {r['xacro_args']}" if r.get("xacro_args") else "") + ")" if r["files"]["urdf"].endswith(".xacro") else "") + "."}
        write(folder / "robot.json", r)
        return f"{rid}: mobile robot, {len(every)} link meshes, base {base}"
    moving = [j for j in rows if j["type"] != "fixed"]
    if dof and len(moving) != dof:
        return (f"{rid}: found {len(moving)} moving joints from {base} to {flange}, robot.json says {'chain.' * bool(hint.get('dof'))}dof {dof}: "
                "give chain.base and chain.flange")
    home = r.get("home") or [min(max(0.0, j["lower"] if j["lower"] is not None else -math.inf), j["upper"] if j["upper"] is not None else math.inf)
                             for j in moving]
    start = initial(folder, urdf, [j["name"] for j in moving])
    k = {"base": base, "flange": flange, "joints": rows, "meshes": meshes, "home": home, **({"initial": start} if start else {}),
         "source": f"Read from {urdf.relative_to(folder).as_posix()} by robots/add_robot.py"
                   + (f" (xacro {r['files']['urdf']}" + (f", its macro {r['macro']['name']} called once" if r.get("macro") else "")
                      + f" with {r.get('xacro_args')})" if r["files"]["urdf"].endswith(".xacro") else "")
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
        f", tool {k['tool']['name']}" if k.get("tool") else ", no tool") + (
        f"; the z of {flange} points into the arm: give chain.flange or chain.face" if faces_out(r) is False else "")


def faces_out(r: dict) -> bool | None:
    """Whether the flange's z leaves the arm at the home pose: True when it points away from the nearest link origin that is not at the
    flange, False when it points at it, None when that origin lies to the side (the frames alone do not tell)."""
    import numpy as np

    import arm as ARM
    a = ARM.load(r)
    P = {n: np.asarray(T, float) for n, T in ARM.fk(a, a["home"]).items()}
    link = r["kinematics"]["flange"]
    f = P[link]
    while link in a["by_child"]:
        link = a["by_child"][link]["parent"]
        d = f[:3, 3] - P[link][:3, 3]
        if np.linalg.norm(d) > 0.03:
            c = float(f[:3, 2] @ d / np.linalg.norm(d))
            return None if abs(c) < 0.5 else c > 0
    return None


def new(a) -> str:
    folder = ROBOTS / a.id
    if (folder / "robot.json").exists():
        raise SystemExit(f"robots/{a.id} is there already")
    src = Path(a.urdf).resolve()
    top = Path(a.top).resolve() if a.top else src.parent if src.is_file() else src
    shutil.copytree(top, folder / "urdf")
    main = src.relative_to(top).as_posix() if src.is_file() else next((p.relative_to(top).as_posix() for p in sorted(top.rglob("*.urdf*"))), None)
    if not main:
        raise SystemExit(f"no URDF in {src}")
    write(folder / "robot.json", {"id": a.id, "maker": a.maker, "model": a.model, "kind": a.kind, "own": True, "dof": a.dof,
                                  "reach_mm": a.reach, "payload_kg": a.payload,
                                  "files": {"urdf": f"urdf/{main}", "usd": a.usd}, "tools": [], "gripper": a.gripper,
                                  "sources": [{"what": "description files", "url": None, "path": str(src), "license": "the person's own"}],
                                  "notes": "Added by the person with robots/add_robot.py new.", "kinematics": None})
    said, r = build(a.id), read(folder / "robot.json")
    if a.kind == "arm" and r.get("kinematics"):
        r["dof"] = r["dof"] or sum(j["type"] != "fixed" for j in r["kinematics"]["joints"])
        if not r["reach_mm"]:
            r["reach_mm"] = reach_of(r)
            r["notes"] += " Its reach is measured on the description: how far the wrist gets from the axis of the base."
        write(folder / "robot.json", r)
    return said


def reach_of(r: dict) -> int:
    """How far from the axis of its base the wrist of an arm gets, mm: the farthest of many poses inside its joint limits. Makers give the
    reach to the wrist or to the flange; the shorter one is taken."""
    import random

    import arm as ARM
    a, rnd, far = ARM.load(r), random.Random(0), 0.0
    limits = [(max(-math.pi, j["lower"] if j["lower"] is not None else -math.pi), min(math.pi, j["upper"] if j["upper"] is not None else math.pi))
              if j["type"] != "prismatic" else (j["lower"] or 0.0, j["upper"] or 0.0) for j in r["kinematics"]["joints"] if j["type"] != "fixed"]
    best, wrist = list(a["home"]), [j for j in r["kinematics"]["joints"] if j["type"] != "fixed"][-2:][0]["child"]
    for n in range(6000):  # half of them near the farthest so far
        q = [rnd.uniform(lo, hi) if n % 2 else min(hi, max(lo, v + rnd.gauss(0, 0.2))) for v, (lo, hi) in zip(best, limits, strict=True)]
        T = ARM.fk(a, q)[wrist]
        if (d := math.hypot(T[0][3], T[1][3])) > far:
            far, best = d, q
    return int(far * 100) * 10


STEPS, SLAB, PAD = 41, 0.001, 0.010  # tool: drive values over the stroke, the margin of a slab box, the length of a finger tip


def geometry(link, folder, urdf, pk) -> tuple[dict, list]:
    """A link's meshes and primitives by kind (trimesh, in the link's frame), and its mesh files as (kind, file, origin, scale)."""
    import numpy as np
    import trimesh
    import arm as ARM
    out, files = {"visual": [], "collision": []}, []
    for tag in out:
        for v in link.findall(tag):
            g, o = v.find("geometry"), v.find("origin")
            e = g[0] if g is not None and len(g) else None
            if e is None:
                continue
            if e.tag == "mesh":
                f = mesh_path(e.get("filename"), folder, urdf, pk, folder)
                if not f or Path(f).suffix.lower() not in MESH:
                    continue
                m = trimesh.load(folder / f, force="mesh")
                m = trimesh.Trimesh(np.asarray(m.vertices, float) * nums(e.get("scale"), 3, 1.0), m.faces, process=False)
                files.append((tag, f, o, e.get("scale")))
            elif e.tag in ("box", "cylinder", "sphere"):
                m = (trimesh.creation.box(nums(e.get("size"))) if e.tag == "box" else trimesh.creation.icosphere(radius=float(e.get("radius")))
                     if e.tag == "sphere" else trimesh.creation.cylinder(float(e.get("radius")), float(e.get("length"))))
            else:
                continue
            m.apply_transform(ARM._pose(nums(o.get("xyz") if o is not None else None), nums(o.get("rpy") if o is not None else None)))
            out[tag].append(m)
    return out, files


def rpy_of(R) -> list:
    if abs(R[2, 0]) > 1 - 1e-9:  # pitched a quarter turn: no yaw, the roll from the first row
        s = -1.0 if R[2, 0] > 0 else 1.0
        rpy = (math.atan2(s * R[0, 1], s * R[0, 2]), s * math.pi / 2, 0.0)
    else:
        rpy = (math.atan2(R[2, 1], R[2, 2]), -math.asin(R[2, 0]), math.atan2(R[1, 0], R[0, 0]))
    return [round(v, 9) + 0.0 for v in rpy]


def onto_z(a):
    import numpy as np
    v = np.cross(a, [0.0, 0.0, 1.0])
    if np.linalg.norm(v) < 1e-9:
        return np.eye(3) if a[2] > 0 else np.diag([1.0, -1.0, -1.0])
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + K + K @ K / (1 + a[2])


def snap(v, deg=20.0) -> tuple:
    """v as a unit vector, put on the nearest axis of its frame when it lies within deg of it."""
    import numpy as np
    v = v / np.linalg.norm(v)
    i = int(np.argmax(np.abs(v)))
    return (np.eye(3)[i] * np.sign(v[i]), True) if abs(v[i]) >= math.cos(math.radians(deg)) else (v, False)


def words(v) -> str:
    import numpy as np
    i = int(np.argmax(np.abs(v)))
    return ("-" if v[i] < 0 else "+") + "xyz"[i] if abs(v[i]) > 0.999 else "(" + ", ".join(f"{u:.3f}" for u in v) + ")"


def arm_names() -> set:
    """The link and joint names of the arms of the list, and those every arm may have."""
    out = {"tcp", "world", "base", "base_link", "tool0", "flange"}
    for f in ROBOTS.glob("*/robot.json"):
        try:
            r = read(f)
        except (OSError, ValueError):
            continue
        k = (r.get("kinematics") or {}) if r.get("kind", "arm") == "arm" else {}
        out |= {k.get("base"), k.get("flange"), *(v for j in k.get("joints") or [] for v in (j["name"], j["parent"], j["child"]))}
    return out


def tool(rid: str) -> str:
    """robots/_tools/<id>.json: its kinematics, room_mm and notes measured on the maker's description, and <id>.boxes.json beside it."""
    import numpy as np
    import trimesh
    import arm as ARM
    import reach as REACH
    f, folder = TOOLS / f"{rid}.json", TOOLS / rid
    t = read(f)
    x, said = t["tool"], []
    if (s := described(t)) and s.get("commit"):
        fetch(rid)
    src = x["urdf"]
    if x.get("macro"):  # a file that only defines the gripper's macro: call it once
        m = x["macro"]
        (folder / f"{rid}.xacro").write_text(f'<robot name="{rid}" xmlns:xacro="http://ros.org/wiki/xacro"><xacro:include filename="'
                                             f'{(folder / src).as_posix()}"/><xacro:{m["name"]} '
                                             + " ".join(f'{k}="{v}"' for k, v in (m.get("args") or {}).items()) + "/></robot>\n", encoding="utf-8")
        src = f"{rid}.xacro"
    urdf = expand(folder, {"files": {"urdf": src}, "xacro_args": x.get("xacro_args")}, folder)
    doc, pk = ET.parse(urdf).getroot(), packages(folder)
    links, joints = {e.get("name"): e for e in doc.findall("link")}, doc.findall("joint")
    into = {j.find("child").get("link"): j for j in joints}

    def subtree(top_):
        out, todo = [], [top_]
        while todo:
            n = todo.pop(0)
            out += (got := [j for j in joints if j.find("parent").get("link") == n])
            todo += [j.find("child").get("link") for j in got]
        return out
    root = x.get("root") or max((n for n in links if n not in into or into[n].find("parent").get("link") not in links), key=lambda n: len(subtree(n)))
    if root == "world" and not x.get("root"):
        root = next(j.find("child").get("link") for j in joints if j.find("parent").get("link") == "world")
    tree = subtree(root)
    rows = {j.get("name"): joint_row(j) for j in tree}
    for j in tree:
        if (m := j.find("mimic")) is not None:
            rows[j.get("name")]["mimic"] = {"joint": m.get("joint"), "multiplier": float(m.get("multiplier") or 1), "offset": float(m.get("offset") or 0)}
    chained = {}
    for row in rows.values():  # a joint that follows one that follows another: straight to the first
        while (m := row.get("mimic")) and (up := rows.get(m["joint"], {}).get("mimic")):
            row["mimic"] = {"joint": up["joint"], "multiplier": m["multiplier"] * up["multiplier"], "offset": m["multiplier"] * up["offset"] + m["offset"]}
            chained.setdefault((m["joint"], up["joint"]), []).append(row["name"])
    said += [f"The joint{'s' * (len(v) > 1)} {', '.join(v)} follow{'s' * (len(v) == 1)} {k_[0]}, which follows {k_[1]}: here {'they follow' if len(v) > 1 else 'it follows'} {k_[1]} directly"
             for k_, v in chained.items()]
    names = [root, *(row["child"] for row in rows.values())]
    geo, used = {}, {}
    for n in names:
        geo[n], used[n] = geometry(links[n], folder, urdf, pk)
    kinds = [k for k in ("visual", "collision") if any(geo[n][k] for n in names)]
    pts = {k: {n: np.vstack([g.vertices, trimesh.sample.sample_surface(g, 20000, seed=0)[0]])
               for n in names if geo[n][k] and (g := trimesh.util.concatenate(geo[n][k]))} for k in kinds}
    pref = {n: pts[k][n] for k in reversed(kinds) for n in pts[k]}  # the visual meshes where a link has them
    pj = into.get(root)
    parent = pj.find("parent").get("link") if pj is not None else None
    on_flange = bool(parent and (FLANGE.search(parent) or parent == x.get("flange_link")))
    Rj = ARM._pose(*[nums(pj.find("origin").get(k)) if pj.find("origin") is not None else [0.0] * 3 for k in ("xyz", "rpy")]) if pj is not None else np.eye(4)
    vac = x.get("type") == "vacuum"
    free = [row for row in rows.values() if row["type"] != "fixed" and not row.get("mimic")]

    def below(row):
        out, todo_ = set(), [row["child"]]
        while todo_:
            out.add(n_ := todo_.pop())
            todo_ += [o["child"] for o in rows.values() if o["parent"] == n_]
        return out
    carries = [row for row in free if below(row) & set(pref)]
    drive = None if vac or not free else max(free, key=lambda o: (sum(r.get("mimic", {}).get("joint") == o["name"] for r in rows.values()),
                                                                   o in carries))["name"]

    def poses(q):
        T = {root: np.eye(4)}
        for row in rows.values():  # a parent before its children
            m_ = row.get("mimic")
            v = (q * m_["multiplier"] + m_["offset"] if m_["joint"] == drive else 0.0) if m_ else q if row["name"] == drive else 0.0
            ax = np.array(row.get("axis") or [1, 0, 0], float)
            T[row["child"]] = T[row["parent"]] @ ARM._pose(row["xyz"], row["rpy"]) @ ARM._motion(ax / np.linalg.norm(ax), row["type"], v)
        return T

    def at(n, T, P=None):
        P = pref[n] if P is None else P
        return P @ T[n][:3, :3].T + T[n][:3, 3]
    own = {n: at(n, poses(0.0)) for n in pref}
    if drive and None in (rows[drive]["lower"], rows[drive]["upper"]):
        said.append(f"The drive {drive} has no limits in the description, so open, closed and the stroke are not known")
        drive = None
    a = tips = None
    if drive:
        lo, hi = rows[drive]["lower"], rows[drive]["upper"]
        for o in [o for o in carries if o["name"] != drive]:  # a finger the description leaves apart from the drive: it follows the drive
            if o["type"] != rows[drive]["type"] or abs(abs(o["upper"] - o["lower"]) - abs(hi - lo)) > 1e-6:
                said.append(f"The joint {o['name']} moves on its own and its stroke differs from the drive's, so it stays at 0 here")
                continue
            ways = [{"joint": drive, "multiplier": 1.0, "offset": o["lower"] - lo}, {"joint": drive, "multiplier": -1.0, "offset": o["upper"] + lo}]

            def spread(w, o=o):
                o["mimic"] = w
                c_ = [np.mean([at(n, T).mean(0) for n in below(o) & set(pref)], axis=0) - np.mean([at(n, T).mean(0) for n in set(pref) - below(o) - {root}], axis=0)
                      for T in (poses(lo), poses(hi))]
                return abs(np.linalg.norm(c_[0]) - np.linalg.norm(c_[1]))
            o["mimic"] = max(ways, key=spread)
            said.append(f"The joint {o['name']} moves on its own in the description; here it follows {drive} (x {o['mimic']['multiplier']:g}) so that the "
                        "two fingers close together")
        Pl, Ph = poses(lo), poses(hi)
        moving = [n for n in pref if n != root and np.abs(Pl[n] - Ph[n]).max() > 2e-4]
        still = [n for n in pref if n not in moving]
        cen = {n: (at(n, Pl).mean(0), at(n, Ph).mean(0)) for n in moving}
        c = np.linalg.svd(np.array([v[1] - v[0] for v in cen.values()]))[2][0]
        reach_, rest_ = np.vstack([at(n, P) for n in moving for P in (Pl, Ph)]), np.vstack([own[n] for n in still]) if still else np.zeros((1, 3))
        u_ = np.linalg.svd(np.eye(3) - np.outer(c, c))[0][:, :2]  # the axis: the way, square to c, in which the fingers stand out most past the rest
        a, square = snap(max((u_ @ [math.cos(t_), math.sin(t_)] for t_ in np.radians(np.arange(0, 360))), key=lambda e: (reach_ @ e).max() - (rest_ @ e).max()))
        c = snap(c - (c @ a) * a, 5)[0]
        c = (c - (c @ a) * a) / np.linalg.norm(c - (c @ a) * a)
        c *= 1 if (e := np.cross(c, a))[np.argmax(np.abs(e))] > 0 else -1
        e_ = int(np.ptp([v[1] @ c for v in cen.values()]) > np.ptp([v[0] @ c for v in cen.values()]))  # the end where the fingers are farther apart
        mid = np.mean([v[e_] for v in cen.values()], axis=0)
        tips = {sg: max((n for n in moving if np.sign((cen[n][e_] - mid) @ c) == sg), default=None,
                        key=lambda n: max((at(n, P) @ a).max() for P in (Pl, Ph))) for sg in (1, -1)}
        if None in tips.values():
            said.append("The moving links do not lie on two sides of the gripper's axis, so the fingers could not be told apart")
            drive, a = None, None
        else:
            if not square:
                said.append(f"The gripper's axis {words(a)} is not along an axis of its own frame")
            fixed, grp = [(r_["parent"], r_["child"]) for r_ in rows.values() if r_["type"] == "fixed"], {}
            for sg, n in tips.items():  # a finger: its tip and the links fixed to it
                g_ = {n}
                while more := {q for p_, q_ in fixed if p_ in g_ or q_ in g_ for q in (p_, q_) if q != root and q not in still} - g_:
                    g_ |= more
                grp[sg] = [n, *sorted(g_ - {n} & set(pref))]
    if drive:
        top, b = max(((own[n] @ a).max() for n in still), default=-np.inf), np.cross(a, c)

        def faces(q):
            """The two finger tips over their last PAD along the axis: the least distance between them along c, and the point midway."""
            T = poses(q)
            P = [np.vstack([at(n, T) for n in g]) for g in grp.values()]
            zt = min((p @ a).max() for p in P)
            S = [[p[(p @ a >= u) & (p @ a < u + 0.001)] for p in P] for u in np.arange(zt - PAD, zt, 0.001)]
            S = [s_ for s_ in S if len(s_[0]) and len(s_[1])] or [P]
            g_ = [(s_[0] @ c).min() - (s_[1] @ c).max() for s_ in S]
            W = np.vstack([p[p @ a >= zt - PAD] for p in P])
            return float(min(g_)), np.mean([(s_[0] @ c).min() + (s_[1] @ c).max() for s_ in S]) / 2 * c + ((W @ b).min() + (W @ b).max()) / 2 * b

        def gap(q):
            return faces(q)[0]
        g_lo, g_hi = gap(lo), gap(hi)
        op, cl = (lo, hi) if g_lo >= g_hi else (hi, lo)
        ends = "its two limits"
        if min(g_lo, g_hi) < -0.001:  # the pads pass through each other before the limit: closed where they meet
            u, w = op, cl
            for _ in range(40):
                u, w = ((u + w) / 2, w) if gap((u + w) / 2) > 0 else (u, (u + w) / 2)
            said.append(f"At the drive's limit {cl:g} the pad faces of the description pass {-min(g_lo, g_hi) * 1000:.1f} mm through each other, "
                        f"so closed is where they meet, at {u:.5f}")
            cl, g_lo, g_hi, ends = round(u, 5), max(g_lo, g_hi), gap(round(u, 5)), "open at its limit, closed where the pads meet"
        Tc = poses(cl)
        Z = max(float((at(n, Tc) @ a).max()) for g in grp.values() for n in g)
        axis_at = faces(cl)[1]
        y_ = c
    elif vac or not free:
        allp = np.vstack(list(own.values()))
        a = (Rj[:3, :3].T @ [0, 0, 1]) if on_flange else max([*np.eye(3), *-np.eye(3)], key=lambda e: (allp @ e).max() + 1e-4 * e[2])
        if not on_flange:
            said.append(f"The gripper's axis is {words(a)} of {root}, the way the gripper reaches farthest from its root's origin")
        Z, y_ = float((allp @ a).max()), next(e for e in np.eye(3)[[1, 0, 2]] if abs(e @ a) < 0.5)
        ring = allp[allp @ a > Z - 0.002]
        axis_at = sum(((ring @ e).min() + (ring @ e).max()) / 2 * e for e in (y_, np.cross(y_, a)))
    if a is None:
        return f"{rid}: {'; '.join(said) or 'no moving joint, and not a vacuum gripper'}"
    tcp_at = (axis_at - (axis_at @ a) * a if np.linalg.norm(axis_at - (axis_at @ a) * a) > 0.001 else 0.0) + Z * a  # within 1 mm of the root's axis: on it
    if x.get("mount"):
        mount, how = {"child": root, "xyz": x["mount"]["xyz"], "rpy": x["mount"]["rpy"]}, x["mount"].get("basis") or "as the tool file states"
    elif on_flange and (Rj[:3, :3] @ a)[2] > -0.1:
        mount = {"child": root, "xyz": joint_row(pj)["xyz"], "rpy": joint_row(pj)["rpy"]}
        how = f"the joint {pj.get('name')} by which the maker's description puts the gripper on {parent}"
    else:
        Rm, h = onto_z(a), max(0.0, -float((own[root] @ a).min())) if root in own else 0.0
        mount = {"child": root, "xyz": [0.0, 0.0, 0.0], "rpy": rpy_of(Rm)}
        how = (f"the origin of the gripper's root link {root} on the flange" + (f", turned so that its axis ({words(a)}) is the flange's z" if not np.allclose(Rm, np.eye(3)) else "")
               + (f"; its meshes reach {h * 1000:.1f} mm behind that face, over or into the arm's flange" if h > 5e-4 else ""))
    M = ARM._pose(mount["xyz"], mount["rpy"])
    flange_h = Z + float(a @ (M[:3, :3].T @ M[:3, 3]))
    files = {}
    for n in names:
        if used[n]:
            e = max(used[n], key=lambda e: (Path(e[1]).suffix.lower() in (".stl", ".obj", ".ply"), e[0] == "visual", (folder / e[1]).stat().st_size))
            row, *more = ({"file": u[1], "xyz": nums(u[2].get("xyz") if u[2] is not None else None), "rpy": nums(u[2].get("rpy") if u[2] is not None else None),
                           "scale": nums(u[3], 3, 1.0) if u[3] else [1.0, 1.0, 1.0]} for u in [e, *(u for u in used[n] if u is not e and u[0] == e[0])])
            files[n] = {**row, **({"more": more} if more else {})}
    if c_ := (x.get("mount") or {}).get("mesh"):
        C_ = np.linalg.inv(M) @ ARM._pose(c_["xyz"], c_["rpy"])
        row = {"file": c_["file"], "xyz": [round(float(v), 9) + 0.0 for v in C_[:3, 3]], "rpy": rpy_of(C_[:3, :3]), "scale": c_.get("scale") or [1.0, 1.0, 1.0]}
        files[root] = {**files[root], "more": [*(files[root].get("more") or []), row]} if root in files else row
    tcp = {"parent": root, "xyz": [round(float(v), 5) + 0.0 for v in tcp_at], "rpy": rpy_of(np.column_stack([np.cross(y_, a), y_, a]))}
    k = {"name": x["name"], "mount": mount, "joints": list(rows.values()), "meshes": files}
    room = None
    if drive:
        k.update(drive=drive, open=op, closed=cl, tcp=tcp, opening_mm={"at_open": round(max(g_lo, g_hi) * 1000, 2), "at_closed": round(min(g_lo, g_hi) * 1000, 2) + 0.0})
        room = room_of(poses, pts, kinds, op, cl, grp, a, c, Z, flange_h, gap, at, geo, Tc, said, top)
    else:
        k.update(tcp=tcp, suction=dict(tcp))
        said.append("A vacuum gripper has no drive: drive, open, closed and opening_mm are left out and room_mm (the room the fingers take) is null; "
                    "the TCP and kinematics.suction lie on the face of the cup, the farthest point of the gripper along its axis")
    taken = arm_names()
    ren = {n: f"{rid}_{n}" for n in sorted({*names, *rows}) if n in taken}
    if ren:  # a name an arm uses too: arm and gripper make one tree
        for row in k["joints"]:
            row.update({y: ren.get(row[y], row[y]) for y in ("name", "parent", "child")})
            if row.get("mimic"):
                row["mimic"]["joint"] = ren.get(row["mimic"]["joint"], row["mimic"]["joint"])
        k["meshes"] = {ren.get(n, n): v for n, v in k["meshes"].items()}
        for y, end in (("mount", "child"), ("tcp", "parent"), ("suction", "parent")):
            if k.get(y):
                k[y][end] = ren.get(k[y][end], k[y][end])
        k["drive"] = ren.get(k.get("drive"), k.get("drive")) if drive else k.get("drive")
        said.append(f"In kinematics {', '.join(ren)} {'are' if len(ren) > 1 else 'is'} named {', '.join(ren.values())}, as arms of the list use "
                    f"the same name{'s' * (len(ren) > 1)}")
    x["meshes"] = Path(os.path.commonpath([str(Path(e["file"]).parent) for e in files.values()])).as_posix() if files else None
    x["room_mm"], t["kinematics"] = room, k
    t["notes"] = ((f"Read from {x['urdf']}" if urdf == folder / x["urdf"] else f"Read from {urdf.relative_to(folder).as_posix()}, expanded by robots/add_robot.py tool from {x['urdf']}")
                  + (f" (its macro {x['macro']['name']} called once)" if x.get("macro") else "") + (f" with {x['xacro_args']}" if x.get("xacro_args") else "")
                  + f": the gripper is the tree under {root}. Mount: {how}. "
                  + (f"Drive {drive}, open at {op:g} and closed at {cl:g} ({ends}), where the pad faces are {k['opening_mm']['at_open']:g} and "
                     f"{k['opening_mm']['at_closed']:g} mm apart. The TCP lies on the gripper's axis at the finger tips with the gripper closed, turned so "
                     "that its y axis is the closing direction. " if drive else "")
                  + "".join(s_ + ". " for s_ in said) + "tool.urdf and tool.meshes are relative to robots/_tools/" + rid
                  + ", like the mesh files under kinematics." + (f" {t['note']}" if t.get("note") else ""))
    write(f, t)
    boxes = REACH.measure_tool_boxes(TOOLS, rid)
    for n in names:  # a link drawn with primitives only: their box
        if n not in files and (g := geo[n]["collision"] or geo[n]["visual"]):
            b = trimesh.util.concatenate(g).bounds
            boxes["links"][ren.get(n, n)] = [[(b[0] - SLAB).round(5).tolist(), (b[1] + SLAB).round(5).tolist()]]
    (TOOLS / f"{rid}.boxes.json").write_text(json.dumps(boxes, indent=1), encoding="utf-8", newline="\n")
    return (f"{rid}: {len(rows)} joints under {root}" + (f", drive {drive}, pad faces {k['opening_mm']['at_closed']:g} to {k['opening_mm']['at_open']:g} mm"
                                                         if drive else ", vacuum") + f", TCP {tcp['xyz']}, {len(boxes['links'])} link boxes"
            + ("" if room or not drive else ", room_mm null"))


def room_of(poses, pts, kinds, op, cl, grp, a, c, Z, flange_h, gap, at, geo, Tc, said, top) -> dict | None:
    """room_mm as the Robotiq 2F-85's was measured: slab boxes of every link over the stroke, by the closing direction c and the axis a."""
    import numpy as np
    b_, qs = np.cross(a, c), np.linspace(op, cl, STEPS)
    d = np.array([gap(q) for q in qs])
    slabs = {}
    for k in kinds:
        for n, S in pts[k].items():
            i = int(np.argmax(np.ptp(S, axis=0)))
            cuts = np.linspace(S[:, i].min(), S[:, i].max(), 9)
            slabs[(k, n)] = [(s.min(0) - SLAB, s.max(0) + SLAB) for s in (S[(S[:, i] >= u) & (S[:, i] <= w)] for u, w in zip(cuts[:-1], cuts[1:], strict=True)) if len(s)]
    R_ = {}
    for i, q in enumerate(qs):
        T = poses(q)
        for k in kinds:
            R_[(k, i)] = [(n, (W @ c).min(), (W @ c).max(), (W @ b_).min(), (W @ b_).max(), Z - (W @ a).max(), Z - (W @ a).min())
                          for (k_, n), bs in slabs.items() if k_ == k for lo, hi in bs
                          for W in [np.array([[u, v, w] for u in (lo[0], hi[0]) for v in (lo[1], hi[1]) for w in (lo[2], hi[2])]) @ T[n][:3, :3].T + T[n][:3, 3]]]
    tip = {n for g in grp.values() for n in g}
    under = max(-min(r[5] for r in R) for R in R_.values())
    start = min(r[5] for R in R_.values() for r in R if r[0] not in tip)
    F = math.floor(start * 1000)
    if F <= 0:
        said.append(f"The rest of the gripper reaches {-start * 1000:.1f} mm below the grasp line over the stroke, so the fingers have no room of "
                    "their own and room_mm is null")
        return None
    fin = {key: [r for r in R if r[5] < F / 1000] or [(None, 0, 0, 0, 0, 0, 0)] for key, R in R_.items()}
    bod = {key: [r for r in R if r[6] > F / 1000] for key, R in R_.items()}
    along = max(max(r[2] for r in R) - min(r[1] for r in R) - d[key[1]] for key, R in fin.items())
    across = max(max(r[4] for r in R) - min(r[3] for r in R) for R in fin.values())
    body = np.array([max(max(r[2] for r in bod[(k, i)]) - min(r[1] for r in bod[(k, i)]) for k in kinds) for i in range(STEPS)])
    bacross = max(max(r[4] for r in R) - min(r[3] for r in R) for R in bod.values())
    tops = max(r[6] for R in R_.values() for r in R)
    slope = round(float(np.polyfit(d, body, 1)[0]), 2) if np.ptp(d) > 1e-4 else 0.0
    base = math.ceil(round(float((body - slope * d).max()) * 1000, 6))
    mm = lambda v: math.ceil(round(v * 1000, 6))  # noqa: E731
    rise = (Z - min(max(float((at(n, poses(q)) @ a).max()) for n in tip) for q in qs)) * 1000
    pad, area, kind = pads_of(geo, grp, Tc, a, c, b_, Z, top)
    if not pad:
        said.append("No flat inner face was found on the finger tips, so room_mm.pads is null")
    i = int(np.argmin(np.abs(d - d.mean())))
    return {"approach_wider": 20, "grasp_below_top": 15,
            "fingers": {"along_plus_opening": mm(along), "across": mm(across), "below_grasp": mm(under), "above_grasp": F},
            "body": {"along": base, "along_per_opening": slope, "across": mm(bacross), "above_grasp": mm(max(flange_h, tops))}, "pads": pad,
            "basis": (
                f"Measured by robots/add_robot.py tool on the {' and '.join(kinds)} meshes of the maker's description{' (the larger of the two)' * (len(kinds) > 1)} at {STEPS} "
                f"values of the drive from open to closed (pad distances {d[0] * 1000:.1f} to {d[-1] * 1000:.1f} mm): every link cut into 8 slices along "
                f"its length, each slice's box 1 mm larger all round (flow/system.py, arm_page). Heights are from the grasp line, the TCP of the "
                f"kinematics, which lies on the gripper's axis at the finger tips with the gripper closed ({Z * 1000:.2f} mm out along the axis from "
                f"the root link's origin); the finger tips rise up to {rise:.1f} mm above it over the stroke. Fingers ({' + '.join(grp[1])}; {' + '.join(grp[-1])}): pad "
                f"distance + {mm(along)} mm along the closing direction by {mm(across)} mm across, from {mm(under)} mm below the grasp line to {F} mm "
                f"above it, where the rest of the gripper begins. Linkage and body above them: {base} mm + {slope:g} x pad distance along the closing "
                f"direction ({body[i] * 1000:.0f} mm at {d[i] * 1000:.0f} mm, {body[0] * 1000:.0f} mm at {d[0] * 1000:.0f} mm; the measured widths lie "
                f"on or under this line) by {mm(bacross)} mm across, up to {mm(max(flange_h, tops))} mm above the grasp line (the arm's flange "
                f"{flange_h * 1000:.1f} mm, the top of the meshes {tops * 1000:.1f} mm). "
                + (f"pads are the flat inner faces of the two finger tips on the {kind} meshes ({area:.0f} mm2 on the smaller side) with the gripper "
                   f"closed: from the finger tip {pad['above_grasp']} mm up the fingers and {pad['across']} mm across. " if pad else "pads: none found. ")
                + "approach_wider and grasp_below_top are how this flow's planner uses the gripper (flow/arm.py): it comes down with the pads 20 mm "
                  "wider apart than the part and grips 15 mm below the part's top (at half height for a part 30 mm high or lower).")}


def pads_of(geo, grp, Tc, a, c, b_, Z, top) -> tuple:
    """The flat inner faces of the two finger tips with the gripper closed: {above_grasp, across} in mm, the smaller area in mm2, the meshes' kind."""
    import numpy as np
    import trimesh
    best = (None, 0.0, None)
    for kind in ("visual", "collision"):
        got = []
        for sg, g in grp.items():
            if not (ms := [m_.copy().apply_transform(Tc[n]) for n in g for m_ in geo[n][kind]]):
                break
            m = trimesh.util.concatenate(ms)
            inward, ctr = -sg * c, m.triangles_center
            end = ctr @ a > (ctr @ a).max() - PAD
            plane = (ctr[end] @ inward).max()
            ok = (ctr @ a > top) & (m.face_normals @ inward > 0.97) & (np.abs(ctr @ inward - plane) < 5e-4)
            got.append((float(m.area_faces[ok].sum()) * 1e6, m.triangles[ok].reshape(-1, 3)))
        if len(got) == 2 and (g := min(got, key=lambda g_: g_[0]))[0] > max(20.0, best[1]):
            best = ({"above_grasp": round(float(Z - (g[1] @ a).min()) * 1000), "across": round(float(np.ptp(g[1] @ b_)) * 1000)}, g[0], kind)
    return best


def g(v) -> str:
    return f"{v:g}" if isinstance(v, (int, float)) else "?"


def line(r: dict) -> str:
    share = "share: no" if why_private(r) else "share: yes"
    if r.get("summary"):
        return f"{r['summary']} | {share}"
    f, words = r.get("files") or {}, [r["id"], f"{r.get('maker') or ''} {r.get('model') or ''}".strip()]
    if r.get("kind") == "mobile":
        words += [f"{r.get('drive') or 'drive ?'}", "size " + " x ".join(g(v) for v in r.get("size_mm") or []) + " mm" if r.get("size_mm") else "size ?",
                  f"payload {g(r['payload_kg'])} kg" if r.get("payload_kg") is not None else "payload ?",
                  f"speed {g(r['max_speed_mps'])} m/s" if r.get("max_speed_mps") is not None else "speed ?",
                  f"top: {r['top']}" if r.get("top") else "top: ?"]
    else:
        words += [f"{r.get('dof') or '?'} axes", f"reach {g(r['reach_mm'])} mm" if r.get("reach_mm") else "reach ?",
                  f"payload {g(r['payload_kg'])} kg" if r.get("payload_kg") is not None else "payload ?",
                  f"mass {g(r['mass_kg'])} kg" if r.get("mass_kg") is not None else "mass ?",
                  "base " + (r["base"].get("bolts") or r["base"].get("shape") or "?") if r.get("base") else "base ?"]
    tool = next((t["name"] for t in r.get("tools") or []), None)
    if r.get("kind") != "mobile" and r.get("base"):
        b, z = r["base"], (r["base"].get("size_mm") or [])
        shape = f"round Ø{g(z[0])} mm" if b.get("shape") == "round" and z else ("outline " + " x ".join(g(v) for v in z) + " mm") if z else ""
        words[-1] = "base " + ", ".join(x for x in (shape, b.get("bolts")) if x)
    words += [f"files: urdf {'yes' if f.get('urdf') else 'no'}, usd {'yes' if f.get('usd') else 'no'}, motion {'yes' if r.get('kinematics') else 'no'}"]
    if r.get("kind") != "mobile":
        words.append(f"gripper: {tool}" if tool else "gripper: none listed")
    return " | ".join([*words, share])


def own_lines(robots: Path = ROBOTS) -> list[str]:
    """The lines of the robots the person added. The file of the list comes with SHAPE and stays as it is, so that an update can replace it."""
    return [line(r) for f in sorted(robots.glob("*/robot.json")) if (r := read(f)).get("own")]


def index() -> str:
    every = [r for f in sorted(ROBOTS.glob("*/robot.json")) if (r := read(f)).get("listed", True) and not r.get("own")]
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
                       f"opening {g(o[0])} to {g(o[1])} mm" if isinstance(o, list) else "opening ?",
                       f"force {g(x['grip_force_n'])} N" if isinstance(x.get("grip_force_n"), (int, float)) else "force ?",
                       f"mass {g(x['mass_kg'])} kg" if x.get("mass_kg") is not None else "mass ?",
                       f"files: urdf {'yes' if x.get('urdf') else 'no'}, usd {'yes' if x.get('usd') else 'no'}, motion {'yes' if t.get('kinematics') else 'no'}",
                       *(["replay only, not in Isaac Sim yet"] if t.get("replay_only") else [])])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("fetch", "build", "tool"):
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
    n.add_argument("--top", help="the folder to copy, when the meshes lie outside the folder of the URDF")
    n.add_argument("--reach", type=float, help="mm; measured on the description without it")
    n.add_argument("--payload", type=float, help="kg")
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
                print(fetch(rid) if a.cmd == "fetch" else build(rid) if a.cmd == "build" else tool(rid))
            except (subprocess.CalledProcessError, OSError, KeyError, ValueError, ET.ParseError) as e:
                print(f"{rid}: {type(e).__name__}: {getattr(e, 'stderr', '') or e}")
        if a.cmd == "build":
            print(index())


if __name__ == "__main__":
    main()
