from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime
from pathlib import Path

TOOL = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOL))
import aflow as AF  # noqa: E402
import api_cost as AC  # noqa: E402
import change_requests as REQ  # noqa: E402
import diagnose as DG  # noqa: E402
import extensions as EXT  # noqa: E402
import keep as KEEP  # noqa: E402
import live as LIVE  # noqa: E402
import models as MD  # noqa: E402
import paths as PATHS  # noqa: E402
import run_interview as RI  # noqa: E402
import toolfix as TF  # noqa: E402
import video as VIDEO  # noqa: E402
from licence import why_private  # noqa: E402

REPO = TOOL.parent
STAGE1, LIBRARY, ROBOTS = REPO / "1_concept", REPO / "2_cad" / "library", REPO / "robots"
SCHEMA, MODEL = "cadtwin.project.v3", "opus"
GATE = "cad_gate.json"
STEP_KEYS = ("joint", "to", "start_s", "after", "wait_s", "speed", "operation", "wave")
CAD_STATES = ("new", "failed0", "chat0")
FETCHED = Path("work") / "vendor" / "fetched.json"
SET_ASIDE = "set_aside.json"
REF_INDEX = (" The folder `reference/` holds `LIBRARY.md`, the index of a library of CAD models of real laboratory devices "
             "and components: one line per model with what it is, its box size in mm and its source. Search it by keyword "
             "instead of reading it whole.\n")


REF_ROBOTS = (" `reference/ROBOTS.md` lists robot arms, grippers and mobile robots whose simulation models are to be had; such a "
              "robot is used as it is and is not drawn (see `asset` in the guidelines).\n")
REF_CHOICE = (" `input/robots.json` holds the robot arm, the mobile robot and the gripper the person chose for this design (their files in "
              "`input/robots/`): the design follows it, as the guidelines say under `asset`, and a gripper of the person's own is a module of "
              "role `tool`.\n")
REF_LAYOUT = (" `input/layout.json` is the equipment the person has already placed, with its sizes and places: it stays exactly there and the design is "
              "built around it, as the guidelines say under `device`.\n")


def robots() -> dict:
    out = {}
    for f in sorted(ROBOTS.glob("*/robot.json")) if ROBOTS.is_dir() else []:
        try:
            r = RI.read_json(f)
        except (OSError, ValueError):
            continue
        out[r.get("id") or f.parent.name] = {"name": f"{r.get('maker') or ''} {r.get('model') or ''}".strip() or f.parent.name,
                                             **({"kind": r["kind"]} if r.get("kind") not in (None, "arm") else {}), "share": why_private(r) is None,
                                             **{k: r.get(k) for k in ("dof", "reach_mm", "payload_kg", "mass_kg", "base", "files")},
                                             **{k: r[k] for k in ("size_mm", "top", "max_speed_mps", "max_accel_mps2") if k in r},
                                             "tools": [{k: x.get(k) for k in ("name", "opening_mm", "mass_kg", "grip_force_n", "room_mm")} for x in r.get("tools") or []],
                                             "kinematics": bool(r.get("kinematics"))}
    for f in sorted(x for x in ROBOTS.glob("_tools/*.json") if not x.name.endswith(".boxes.json")) if ROBOTS.is_dir() else []:
        try:
            t = RI.read_json(f)
        except (OSError, ValueError):
            continue
        if isinstance(t.get("tool"), dict) and t.get("listed") is not False:
            out[t.get("id") or f.stem] = {"name": t["tool"].get("name"), "kind": "gripper", "maker": t.get("maker"),
                                          **{k: t["tool"].get(k) for k in ("type", "opening_mm", "mass_kg", "grip_force_n", "payload_kg", "room_mm", "usd")},
                                          "kinematics": bool(t.get("kinematics"))}
    return out


def concept_tool():
    return AF.load_module("cadtwin_concept", STAGE1 / "concept.py")


def rel(p: Path, path: Path | None) -> str | None:
    return path.relative_to(p).as_posix() if path and path.exists() else None


def facts(p: Path) -> dict:
    f = p / "project.json"
    if not f.exists():
        raise SystemExit(f"{p} is not a project (no project.json). Make one with: run.py new <project> --model ...")
    return RI.read_json(f)


def plans(f: dict) -> bool:
    entry = f.get("entry", "workflow")
    return entry in ("cad", "photos") and (f.get("goal") or "twin") == "twin"


def save(p: Path, doc: dict) -> None:
    tmp = p / f"project.json.{os.getpid()}.tmp"
    RI.write_json(tmp, doc)
    for wait in (0, 0.1, 0.3, 1.0):
        time.sleep(wait)
        try:
            os.replace(tmp, p / "project.json")
            return
        except PermissionError:
            continue
    tmp.unlink(missing_ok=True)


def modules(p: Path) -> list[Path]:
    d = p / "modules"
    return sorted(m for m in d.iterdir() if m.is_dir() and RI.ID_RE.match(m.name)) if d.is_dir() else []


def design(p: Path) -> dict | None:
    try:
        return RI.read_json(p / "concept" / "design.json")
    except (OSError, ValueError):
        return None


def asked_now(p: Path, stage: str, module: str | None = None) -> str:
    d = design(p)
    if d:
        REQ.ledger(p, d, REQ.records(p, {"model": facts(p)["model"], "modules": [{"id": RI.module_id(m), "folder": rel(p, m)} for m in modules(p)]}))
    return REQ.brief(REQ.waiting(p, stage, module), stage)


def spent(L: Path, tags) -> tuple[float, float | None]:
    sec, cost, any_cost = 0.0, 0.0, False
    for f in L.glob("*_run.json") if L.is_dir() else []:
        try:
            r = RI.read_json(f)
        except (OSError, ValueError):
            continue
        if "_failed_" in f.name or not tags(str(r.get("tag") or "")):
            continue
        sec += r.get("wall_sec") or 0
        c = (r.get("result") or {}).get("round_cost_usd")
        if c is None and ((r.get("result") or {}).get("api_cost") or {}).get("why") == AC.NO_PRICE and MD.priced(r.get("model_id")):  # its price is known now
            c = (AC.add_to_run(f) or {}).get("usd")
        if c is not None:
            cost, any_cost = cost + c, True
    return round(sec, 1), round(cost, 4) if any_cost else None


def unpriced(L: Path, tags) -> list[str]:
    """The models of the sessions that used tokens and whose cost is not known."""
    seen = set()
    for f in L.glob("*_run.json") if L.is_dir() else []:
        try:
            r = RI.read_json(f)
        except (OSError, ValueError):
            continue
        x = r.get("result") or {}
        if "_failed_" not in f.name and tags(str(r.get("tag") or "")) and x.get("round_cost_usd") is None and (x.get("usage") or {}).get("output_tokens"):
            seen.add(str(r.get("model_id")))
    return sorted(seen)


def agents(L: Path, tags) -> list[str]:
    seen = []
    for f in sorted(L.glob("*_run.json"), key=lambda f: f.stat().st_mtime) if L.is_dir() else []:
        try:
            r = RI.read_json(f)
        except (OSError, ValueError):
            continue
        m = r.get("model_id")
        if m and "_failed_" not in f.name and tags(str(r.get("tag") or "")) and m not in seen:
            seen.append(m)
    return seen


def is_cad_tag(tag: str) -> bool:
    return tag.startswith(("round0", "chat0"))


def concept_state(p: Path) -> str:
    md = p / "concept"
    if (md / "DONE").exists():
        return "done"
    if not (md / "logs" / "session.json").exists():
        return "new"
    if (md / "logs" / "CONTAMINATED.json").exists():
        return "failed"
    return "ready" if (md / "READY").exists() else "failed"


def concept_session(md: Path, name: str, model: str, n: int, prompt: str, tag: str, log) -> dict:
    RI.check_pause()
    s = RI.read_json(md / "logs" / "session.json")
    sid, resume = s.get("session_id"), s.get("session_id") is not None
    if not resume and RI.HARNESS[model] == "claude":
        sid = str(uuid.uuid4())
    meta = RI.run_session(md, name, model, n, prompt, sid, resume, log, tag=tag, prev_tag=s.get("last_tag"))
    if not resume or meta.get("handover"):
        s["session_id"] = meta.get("session_id") or sid
    s["last_tag"] = tag
    RI.write_json(md / "logs" / "session.json", s)
    return meta


UNDONE_WORDS = ("Your last turn was not kept. Its session ran a program from outside this folder and the interpreter of this run, so the "
                "flow took the turn back: `design.json` and the documents stand as they were before it, and what you wrote then is not in "
                "them. Use only the files of this folder and the interpreter named for this run, and do the work of this message on the "
                "files as they are now.\n\n")


def flagged_reply(md: Path) -> int | None:
    try:
        tag = str(RI.read_json(md / "logs" / "CONTAMINATED.json").get("tag") or "")
    except (OSError, ValueError):
        return None
    n = int(tag[6:]) if tag.startswith("reply_") and tag[6:].isdigit() else None
    return n if n and (md / "logs" / f"design_before_reply_{n}.json").is_file() else None


def undo_reply(md: Path, n: int, by: str = "flow") -> None:
    L = md / "logs"
    if (md / "design.json").is_file():
        shutil.copy2(md / "design.json", L / f"design_not_accepted_reply_{n}.json")
    shutil.copy2(L / f"design_before_reply_{n}.json", md / "design.json")
    for f in md.glob("READY*"):
        f.replace(L / f"{f.name}_of_reply_{n}")
    for name in ("DONE", "READY"):
        mark = L / f"{name}_before_reply_{n}"
        if mark.exists():
            mark.rename(md / name)
    flag = L / f"CONTAMINATED_reply_{n}.json"
    try:
        (L / "CONTAMINATED.json").replace(flag)
        RI.write_json(flag, {**RI.read_json(flag), "taken_back": {"time": RI.now(), "by": by}})
    except (OSError, ValueError):
        pass
    try:
        C = concept_tool()
        C.render(C.read(md / "design.json"), md)
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        pass
    try:
        last = json.loads((L / "replies.jsonl").read_text(encoding="utf-8").strip().splitlines()[-1])
        note = RI.read_json(L / PLAN_AGAIN)
        if last.get("auto") and last.get("n") == n and note.get("result") in (None, "failed"):
            RI.write_json(L / PLAN_AGAIN, {**note, "result": "undone", "tries": note.get("tries") or 1})
    except (OSError, ValueError, IndexError):
        pass


def mend(p: Path, by: str) -> None:
    """A reply whose session was stopped before it ended (Stop, a crash) is taken back, so that the accepted concept is not lost with it."""
    md = p / "concept"
    n = max((int(m[1]) for f in (md / "logs").glob("design_before_reply_*.json") if (m := re.fullmatch(r"design_before_reply_(\d+)", f.stem))), default=0)
    if n and concept_state(p) == "failed" and not (md / "logs" / "CONTAMINATED.json").exists() \
            and any((md / "logs" / f"{k}_before_reply_{n}").exists() for k in ("DONE", "READY")):
        undo_reply(md, n, by)
        RI.Log(md)(f"The session of reply {n} was stopped before it ended: stage 1 stands as it was before it. The reply can be sent again.", show=False)


def design_before(md: Path) -> dict | None:
    old = sorted((md / "logs").glob("design_before_*.json"), key=lambda f: f.stat().st_mtime)
    try:
        return RI.read_json(old[-1]) if old else None
    except (OSError, ValueError):
        return None


def concept_review(p: Path, d: dict, log) -> None:
    import review as REV
    failed = [{"id": c["id"], "rule": c.get("test") or c.get("kind"), "reason": c.get("reason")} for c in (d.get("checks") or [])[1:] if c.get("status") == "fail"]
    model = facts(p).get("model")
    freed = REV.release(d.get("checks") or [], REV.review(p, "concept", "design", model, failed, ["concept/design.json", "input/workflow.md"], log),
                        REV.record_of(p, "concept", "design", model, failed)) if failed else []
    if freed and d.get("status") != "questions":
        d["status"] = "complete" if all(c["status"] == "pass" for c in d["checks"]) else "conditional"


def concept_finish(md: Path, log, by: str = "agent") -> None:
    if not (md / "READY").exists():
        log("Stage 1 did not finish (no READY). To try again: concept --retry")
        return
    with LIVE.doing("Checking the concept: tracing the items through the workflow, planning the arm motions and adding up cost and power", md):
        concept_checked(md, log, by)


def concept_checked(md: Path, log, by: str) -> None:
    ready = md / "READY"
    C = concept_tool()
    if (md.parent / "input" / "layout.json").is_file():  # only the person changes it
        shutil.copy2(md.parent / "input" / "layout.json", md / "input" / "layout.json")
    try:
        d = C.read(md / "design.json")
        C.bind(d)
        d = C.check(d, C.robots(md), md)
    except (OSError, ValueError, AttributeError, KeyError, TypeError) as e:
        ready.rename(md / f"READY_rejected_{AF.stamp()}")
        log(f"Stage 1 is not accepted: design.json cannot be read ({e}). To try again: concept --retry")
        return
    if d["checks"][0]["status"] == "fail":
        ready.rename(md / f"READY_rejected_{AF.stamp()}")
        log(f"Stage 1 is not accepted: {d['checks'][0]['reason']}. To try again: concept --retry")
        return
    concept_review(md.parent, d, log)
    C.stamp(d, design_before(md), by, RI.now())
    C.write(md / "design.json", d)
    C.render(d, md)
    bad = [c for c in d["checks"] if c["status"] != "pass"]
    if d["status"] == "infeasible":
        log(f"Stage 1 is ready: no design is proposed. {d['infeasible']}\n  Change the request with --reply \"...\".")
        return
    log(f"Stage 1 is ready: {len(d['modules'])} modules, status {d['status']}"
        + (f", {len({c['reason'] for c in bad})} checks not passed" if bad else "") + f".\n  Read {md / 'system.md'}\n"
        "  Ask for changes with --reply \"...\", or accept with --proceed.")


def concept_files(md: Path) -> bool:
    g = md / "guidelines.md"
    old = RI.sha256(g) if g.exists() else None
    shutil.copy2(STAGE1 / "concept.py", md / "tools" / "concept.py")
    for name in ("reach.py", "arm.py", "keep.py"):
        shutil.copy2(TOOL / name, md / "tools" / name)
    shutil.copy2(STAGE1 / "guidelines.md", g)
    (md / "reference").mkdir(exist_ok=True)
    if (LIBRARY / "LIBRARY.md").exists():
        shutil.copy2(LIBRARY / "LIBRARY.md", md / "reference" / "LIBRARY.md")
    if (ROBOTS / "ROBOTS.md").exists():
        own = AF.load_module("shape_add_robot", REPO / "robots" / "add_robot.py").own_lines(ROBOTS)
        (md / "reference" / "ROBOTS.md").write_text((ROBOTS / "ROBOTS.md").read_text(encoding="utf-8") + (
            "\n".join(["", "## Robots the person added", "", *own, ""]) if own else ""), encoding="utf-8", newline="\n")
        RI.write_json(md / "reference" / "robots.json", robots())
        for r in sorted(ROBOTS.glob("*/robot.json")):
            (md / "reference" / "robots" / r.parent.name).mkdir(parents=True, exist_ok=True)
            for src in (r, r.parent / "boxes.json"):
                if src.exists():
                    shutil.copy2(src, md / "reference" / "robots" / r.parent.name / src.name)
        for t in sorted(ROBOTS.glob("_tools/*.json")):
            (md / "reference" / "robots" / "_tools").mkdir(parents=True, exist_ok=True)
            shutil.copy2(t, md / "reference" / "robots" / "_tools" / t.name)
    return old not in (None, RI.sha256(g))


def given_list(md: Path, name: str) -> Path:
    return md / "reference" / AF.GIVEN / f"{name.replace('/', '_')}.tsv"


def given_lists(md: Path, new: bool = False) -> str:
    """The parts of every STEP file the person gave (`new`: only of those not listed before), numbered: the concept names those a component is,
    and their shapes are cut out for its CAD."""
    said = []
    for q in attached(md / "input"):
        if q.suffix.lower() not in STEP_EXT:
            continue
        f = given_list(md, q.relative_to(md / "input" / "files").as_posix())
        LIVE.say(f"Reading the parts of {q.name}")
        f.parent.mkdir(parents=True, exist_ok=True)
        rows = KEEP.kept("given_parts", (AF.CADKIT,), (q,), lambda q=q, o=f.with_suffix(".json"): AF.kit_says(o, "listed", q, o), bool)
        if rows:
            text = "n\tassembly\tname\tx0\ty0\tz0\tx1\ty1\tz1\n" + "".join(
                "\t".join(" ".join(str(v).split()) for v in (r["n"], r["in"], r["name"], *r["box_mm"])) + "\n" for r in rows)
            if new and f.is_file() and f.read_text(encoding="utf-8") == text:
                continue
            f.write_text(text, encoding="utf-8")
            said.append(f"{q.name} has {len(rows)} parts, listed in `reference/{AF.GIVEN}/{f.name}` (number, assembly, name, box in mm in the frame of the file)")
        else:
            print(f"{q.name} could not be read as a CAD file: its parts are not listed.")
    return "; ".join(said)


def cut_given(md: Path, dirs: dict, drawn: dict | None = None) -> None:
    """Cuts the shapes of the components that are parts of a file the person gave out of it, for the CAD of their module, and lays the drawings of
    its items beside them (`drawn`: {folder of the module: {item: name of its file}})."""
    todo = {}
    for mdir, m in dirs.items():
        want = {c["id"]: {"file": c["given"]["file"], "parts": c["given"]["parts"], "sha256": RI.sha256(md / "input" / "files" / c["given"]["file"])}
                for c in m.get("components") or [] if c.get("given") and c.get("id")}
        want |= {i: {"file": f, "sha256": RI.sha256(md / "input" / "files" / f)} for i, f in ((drawn or {}).get(mdir) or {}).items() if (md / "input" / "files" / f).is_file()}
        home, note = mdir / AF.GIVEN, mdir / AF.GIVEN / "cut.json"
        have = RI.read_json(note) if note.is_file() else {}
        for i in set(have) - set(want):
            (home / f"{i}.step").unlink(missing_ok=True)
        for i, w in want.items():
            if have.get(i) != w:
                (home / f"{i}.step").unlink(missing_ok=True)
            if not (home / f"{i}.step").is_file() and "parts" in w:
                todo.setdefault(w["file"], []).append((home / f"{i}.step", w["parts"]))
            elif not (home / f"{i}.step").is_file():
                home.mkdir(parents=True, exist_ok=True)
                shutil.copy2(md / "input" / "files" / w["file"], home / f"{i}.step")
        if want or have:
            home.mkdir(parents=True, exist_ok=True)
            RI.write_json(note, want)
    for name, rows in todo.items():
        LIVE.say(f"Cutting {len(rows)} components out of {name}")
        spec, out = md / "logs" / "cut_wanted.json", md / "logs" / "cut_done.json"
        RI.write_json(spec, [{"parts": n, "out": str(f)} for f, n in rows])
        done = AF.kit_says(out, "cut", md / "input" / "files" / name, spec, out)
        print(f"{name}: {len(done or {})} of {len(rows)} components were cut out for the CAD of their modules.")


def concept_setup(p: Path, md: Path, model: str) -> str:
    for sub in ("logs", "input", "tools"):
        (md / sub).mkdir(parents=True, exist_ok=True)
    src = p / "input"
    if not (src / "workflow.md").exists() or not (src / "workflow.md").read_text(encoding="utf-8").strip():
        raise SystemExit(f"Write the request first: {src / 'workflow.md'}")
    shutil.copytree(src, md / "input", dirs_exist_ok=True)
    files = sorted(q.name for q in (md / "input" / "files").iterdir()) if (md / "input" / "files").is_dir() else []
    concept_files(md)
    ref = (REF_INDEX if (md / "reference" / "LIBRARY.md").exists() else "") + (REF_ROBOTS if (md / "reference" / "ROBOTS.md").exists() else "") \
        + (REF_CHOICE if (md / "input" / "robots.json").is_file() else "") + (REF_LAYOUT if concept_tool().placed_layout(md) else "")
    web = facts(p).get("web") is not False
    RI.write_json(md / "logs" / "session.json", {
        "session_id": None, "project": p.name, "model": RI.MODELS[model], "harness": RI.HARNESS[model], "created": RI.now(),
        "tool_sha256": RI.tool_hashes(), "web": web,
        "input": {"workflow_sha256": RI.sha256(src / "workflow.md"), "files": files}})
    frames = VIDEO.read(src / "video")
    parts = given_lists(md)
    shown = (f"; attachments are in `input/files/` ({', '.join(files)})" if files else "") + (f"; {parts}" if parts else "") + (
        f"; the video {frames['video']} is sampled into {len(frames['frames'])} frames and {len(frames['sheets'])} contact sheets in `input/video/` "
        "(`frames.json` gives the second of each)" if frames and frames.get("frames") else "")
    return AF.prompt_file("concept.md").read_text(encoding="utf-8").replace("{FILES}", shown) \
        .replace("{REFERENCE}", ref).replace("{WEB}", AF.WEB_ON if web else AF.WEB_OFF)


def cad_shown(md: Path, mid: str, step: Path) -> dict:
    """What the CAD of a module without a model shows the agent that plans: its parts with their boxes, and pictures of it."""
    out, sha = md / "reference" / "cad" / mid, RI.sha256(step)
    try:
        doc = RI.read_json(out / "parts.json")
    except (OSError, ValueError):
        doc = {}
    if doc.get("sha256") != sha:
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        LIVE.note(what=f"Reading the CAD of {mid}")
        parts, boxes = {}, []
        with tempfile.TemporaryDirectory() as tmp:
            AF.mcp(md, AF.INVENTORY, step, Path(tmp) / "cad")
            try:
                rows = RI.read_json(Path(tmp) / "cad" / "inventory.json").get("occurrences") or []
            except (OSError, ValueError):
                return {}
        for o in rows:
            if (b := o.get("bbox_world_m")) and not o.get("is_assembly"):
                boxes.append([b["min"], b["max"]])
                parts.setdefault("/".join((o.get("names_path") or [o.get("name") or "?"])[-2:]), []).append([[round(v, 4) for v in c] for c in boxes[-1]])
        if not boxes:
            return {}
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):
            subprocess.run([str(RI.PY), str(LIBRARY / "tools" / "render_step.py"), str(step), str(out / "view"), "--views", "iso,iso3,front,side,top"],
                           capture_output=True, timeout=600)
        doc = {"sha256": sha, "note": "every part as [[lowest x, y, z], [highest x, y, z]] in metres, in the axes of the CAD file; parts of one name stand under it together",
               "box_m": [[round(f(b[k][i] for b in boxes), 4) for i in range(3)] for k, f in ((0, min), (1, max))], "parts": parts}
        lines = ",\n".join(f"  {json.dumps(k, ensure_ascii=False)}: {json.dumps(v)}" for k, v in parts.items())  # one line for each name
        (out / "parts.json").write_text(json.dumps({**doc, "parts": 0}, ensure_ascii=False)[:-2] + "{\n" + lines + "\n}}\n", encoding="utf-8")
    lo, hi = doc["box_m"]
    return {"box_m": doc["box_m"], "place": {"x": round((lo[0] + hi[0]) / 2, 4), "y": round((lo[1] + hi[1]) / 2, 4), "yaw_deg": 0},
            "size_m": [round(hi[i] - lo[i] + 0.01, 3) for i in range(3)], "parts": f"reference/cad/{mid}/parts.json",
            "pictures": sorted(f"reference/cad/{mid}/{f.name}" for f in out.glob("*.png"))}


def plan_module(p: Path, mdir: Path, model: str) -> dict:
    import system as SY
    md, mid = mdir / model, RI.module_id(mdir)
    info = RI.module_facts(mdir)
    try:
        step = cad_of(mdir, model) if given_cad(mdir) else None
    except SystemExit:
        step = None
    told = mdir / "text" / RI.TEXT_FILE
    out = {"id": mid, "name": mdir.name.split("_", 1)[-1], "folder": rel(p, mdir), "kind": "existing", "needs_cad": True,
           "cad": rel(p, step) if step else None, "photos": [rel(p, q) for q in RI.pictures(mdir)], "state": module_state(mdir, model),
           "description": told.read_text(encoding="utf-8", errors="replace").strip() if told.is_file() else None,
           "planned": {k: info[k] for k in ("steps", "operations") if info.get(k)}, "model": None}
    pkg = md / "result" / "package"
    if not (pkg / "report.json").is_file():
        return out | ({"shown": cad_shown(p / "concept", mid, step)} if step else {})
    try:
        rep = RI.read_json(pkg / "report.json")
        sc = RI.read_json(pkg / "scene.json") if (pkg / "scene.json").is_file() else {}
        con = RI.read_json(md / "result" / "contract.json") if (md / "result" / "contract.json").is_file() else {}
    except (OSError, ValueError):
        return out
    up = (sc.get("up_axis") or {}).get("axis") or "+Z"
    R = AF.UP.get(up, AF.UP["+Z"])

    def turn(v):
        return [round(sum(R[i][k] * v[k] for k in range(3)), 5) for i in range(3)] if isinstance(v, list) and len(v) == 3 else None
    try:
        box = SY.box_of(md, up) or SY.package_box(pkg, rep)
        box = [[round(v, 4) for v in corner] for corner in box] if box else None
    except Exception:  # noqa: BLE001
        box = None
    out["model"] = {"up": up, "box_m": box,
                    **({"place": {"x": round((box[0][0] + box[1][0]) / 2, 4), "y": round((box[0][1] + box[1][1]) / 2, 4), "yaw_deg": 0},
                        "size_m": [round(box[1][i] - box[0][i] + 0.01, 3) for i in range(3)]} if box else {}),
                    "joints": [{**{k: j.get(k) for k in ("name", "type", "parent", "child", "home", "mimic", "actuated", "driver", "status")}, "axis": turn(j.get("axis")),
                                "lower": (j.get("limits") or {}).get("lower"), "upper": (j.get("limits") or {}).get("upper"),
                                "unit": "m" if j.get("type") == "prismatic" else "rad"}
                               for j in rep.get("joints") or [] if isinstance(j, dict) and j.get("type") != "fixed"],
                    "bodies": sorted(rep.get("bodies") or {}) if isinstance(rep.get("bodies"), dict) else rep.get("bodies"),
                    "seats": rep.get("seats"),
                    "spaces": [{"name": s.get("name"), "body": s.get("body"), "shape": (s.get("shape") or {}).get("shape"),
                                "centre_m": turn((s.get("shape") or {}).get("center_m") or (s.get("shape") or {}).get("centre_m")),
                                **{k: (s.get("shape") or {}).get(k) for k in ("radius_m", "length_m", "size_m") if (s.get("shape") or {}).get(k) is not None}}
                               for s in con.get("functional_spaces") or [] if isinstance(s, dict)],
                    "motions": sc.get("motions") or []}
    return out


def plan_reference(p: Path, md: Path, model: str) -> list:
    mods = [plan_module(p, m, model) for m in modules(p)]
    (md / "reference").mkdir(parents=True, exist_ok=True)
    RI.write_json(md / "reference" / "modules.json", {"note": "the modules of the project as the flow knows them: keep id and name; `model` is the finished "
                                                             "simulation model where there is one (joints with limits, the body each moves, `child`, and the way that body "
                                                             "goes when the value grows, `axis`; bodies, seats, the motion sequence it plays "
                                                             "today, the box of its CAD), in metres and radians, up = +Z; `shown` is what the CAD of a module without a "
                                                             "model shows: its box, the list of its parts and pictures of it", "modules": mods})
    return mods


def plan_setup(p: Path, md: Path, model: str) -> str:
    for sub in ("logs", "input", "tools", "reference"):
        (md / sub).mkdir(parents=True, exist_ok=True)
    src = p / "input"
    if src.is_dir():
        shutil.copytree(src, md / "input", dirs_exist_ok=True)
    concept_files(md)
    mods = plan_reference(p, md, model)
    for m, mdir in zip(mods, modules(p), strict=True):
        for q in RI.pictures(mdir):
            (md / "input" / "photos" / m["id"]).mkdir(parents=True, exist_ok=True)
            shutil.copy2(q, md / "input" / "photos" / m["id"] / q.name)
    frames, desc = VIDEO.read(src / "video"), (src / "workflow.md").is_file() and bool((src / "workflow.md").read_text(encoding="utf-8").strip())
    photos = [m["id"] for m in mods if m["photos"]]
    ev = []
    if frames and frames.get("frames"):
        ev.append(f"- The video `input/files/{frames['video']}`" + (f" ({frames['duration_s']:g} s)" if frames.get("duration_s") else "")
                  + f", sampled one frame every {frames['every_s']:g} s into {len(frames['frames'])} frames (`input/video/frames/`, the second of each in "
                  f"`input/video/frames.json`) and {len(frames['sheets'])} contact sheets (`input/video/sheet_01.jpg` ...). Read the sheets in order first, "
                  "then single frames where you need detail.")
    elif frames:
        ev.append(f"- A video was given (`input/files/{frames['video']}`), but no frames could be taken from it: {frames.get('note')}. Plan without it.")
    if desc:
        ev.append("- The person's description of the device and its run: `input/workflow.md` (short sentences, each with its source; a value it calls "
                  "unknown is unknown).")
    if photos:
        ev.append(f"- Photos of the modules {', '.join(photos)}: `input/photos/<module id>/`.")
    other = [q.relative_to(src / "files").as_posix() for q in attached(src) if q.name != (frames or {}).get("video")]
    if other:
        ev.append(f"- Other files the person gave about the device, such as photos of the whole set-up, its control code, its configuration or notes: "
                  f"`input/files/` ({', '.join(other[:30])}{', ...' if len(other) > 30 else ''}). They can say what the device does and in which order; "
                  "read the ones that help, and name the file as the source of what you take from it.")
    ev.append("- The CAD of every module, and the joints, bodies and seats of its model where one exists: `reference/modules.json`.")
    if seen := [m["id"] for m in mods if m.get("shown")]:
        ev.append(f"- The CAD of {', '.join(seen)}, part by part with the box of each (`reference/cad/<module id>/parts.json`), and pictures of it from five sides "
                  "(`view_*.png` beside it): what the device is, where an item stands in it and what moves how far is read from these.")
    if len(ev) == 1:
        ev.append("No video, description or photos were given: plan from the CAD and the models by your own judgement, and give every operation and "
                  "step an assumption as its evidence.")
    files = sorted(q.name for q in (src / "files").iterdir()) if (src / "files").is_dir() else []
    web = facts(p).get("web") is not False
    RI.write_json(md / "logs" / "session.json", {
        "session_id": None, "project": p.name, "model": RI.MODELS[model], "harness": RI.HARNESS[model], "created": RI.now(),
        "tool_sha256": RI.tool_hashes(), "web": web,
        "input": {"workflow_sha256": RI.sha256(src / "workflow.md") if desc else None, "files": files, "video": (frames or {}).get("video"),
                  "frames": len((frames or {}).get("frames") or []), "modules": [m["id"] for m in mods]}})
    ref = (REF_INDEX if (md / "reference" / "LIBRARY.md").exists() else "") + (REF_ROBOTS if (md / "reference" / "ROBOTS.md").exists() else "")
    made = sum(1 for m in mods if m["model"])
    return AF.prompt_file("plan_twin.md").read_text(encoding="utf-8").replace("{EVIDENCE}", "\n".join(ev)) \
        .replace("{MODELS_NOTE}", f" and {made} of {len(mods)} a finished simulation model" if made else "") \
        .replace("{REFERENCE}", ref).replace("{WEB}", AF.WEB_ON if web else AF.WEB_OFF)


EDIT = {"top": ("source", "parent", "rationale", "assumptions", "accept", "verify", "binding"), "derived": ("rationale", "accept", "verify")}


def concept_edit(p: Path, a, log) -> int:
    md, st = p / "concept", concept_state(p)
    if st not in ("ready", "done"):
        raise SystemExit(f"--edit changes the records of a finished concept; stage 1 is at: {st}.")
    try:
        doc = RI.read_json(Path(a.edit))
        rows = doc.get("requirements")
    except (OSError, ValueError, AttributeError) as e:
        raise SystemExit(f"--edit: {a.edit} cannot be read ({e}).") from None
    if doc.get("places"):
        return concept_move(p, a, doc["places"], st, log)
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) and r.get("id") for r in rows):
        raise SystemExit("--edit: the file needs {\"requirements\": [{\"id\": ..., <fields>}]} with at least one requirement.")
    C = concept_tool()
    d = C.read(md / "design.json")
    top = {r["id"]: (r, "top") for r in d["requirements"]}
    top |= {q["id"]: (q, "derived") for m in d["modules"] for q in m.get("requires") or [] if isinstance(q, dict) and q.get("id")}
    bad = [str(r["id"]) for r in rows if r["id"] not in top]
    if bad:
        raise SystemExit(f"--edit: the concept has no requirement {', '.join(bad)}.")
    fixed = sorted({f"{r['id']}.{k}" for r in rows for k in r if k != "id" and k not in EDIT[top[r["id"]][1]]})
    if fixed:
        raise SystemExit(f"--edit does not change {', '.join(fixed)}: the statement, the level and the limit of a requirement are changed with "
                         "--reply, so that the design follows; here: " + ", ".join(EDIT["top"]) + ".")
    n = len(list((md / "logs").glob("design_before_edit_*.json"))) + 1
    (md / "logs").mkdir(exist_ok=True)
    shutil.copy2(md / "design.json", md / "logs" / f"design_before_edit_{n}.json")
    was = C.read(md / "design.json")
    for r in rows:
        top[r["id"]][0].update({k: v for k, v in r.items() if k != "id"})
    C.bind(d)
    d = C.check(d, C.robots(md), md)
    if d["checks"][0]["status"] == "fail":
        raise SystemExit(f"--edit: not applied: {d['checks'][0]['reason']}")
    concept_review(p, d, log)
    before = seen(p, "concept")
    changed = C.stamp(d, was, who(a), RI.now())
    C.write(md / "design.json", d)
    C.render(d, md)
    if st == "done" and (p / "modules" / AF.REFERENCE).is_dir():
        reference(p)
    decide(p, "concept", None, "edit", a, seen(p, "concept"), before, "applied" if changed else "no_change",
           {"requirements": {i: h for i, h in stands(p).items() if i in changed}})
    log(f"The records of {len(rows)} requirements were written ({', '.join(changed) or 'nothing differs'}). Results made for a requirement whose "
        "plan changed are marked for another verification; run `system` to judge them again.")
    return 0


def concept_move(p: Path, a, places: list, st: str, log) -> int:
    """The person moved modules on the layout: the design has them at their new places, and every CAD stays and goes there."""
    md, model, C = p / "concept", facts(p)["model"], concept_tool()
    was, laid = C.read(md / "design.json"), None
    try:
        d = C.relocate(was, places)
        laid = C.relaid(C.placed_layout(md), d, {x["id"] for x in places})
        d = C.check(d, C.robots(md), md, laid)
    except (ValueError, KeyError, TypeError) as e:
        raise SystemExit(f"--edit: not applied: {e}") from None
    if d["checks"][0]["status"] == "fail":
        raise SystemExit(f"--edit: not applied: {d['checks'][0]['reason']}")
    even = {m.name for m in modules(p) if RI.module_id(m) in {x["id"] for x in places} and not AF.changed_since(m)}
    for mdir in modules(p):
        drawn_at(p, mdir, model)
    (md / "logs").mkdir(exist_ok=True)
    shutil.copy2(md / "design.json", md / "logs" / f"design_before_edit_{len(list((md / 'logs').glob('design_before_edit_*.json'))) + 1}.json")
    before = seen(p, "concept")
    for home in (p, md) if laid else ():
        RI.write_json(home / "input" / "layout.json", laid)
    C.stamp(d, was, who(a), RI.now())
    C.write(md / "design.json", d)
    C.render(d, md)
    concept_review(p, d, log)
    for mdir in modules(p) if st == "done" else []:  # a CAD that followed its description still does: it goes to the new place as it is
        if mdir.name in even and (mdir / "text" / RI.TEXT_FILE).is_file() and not given_cad(mdir):
            (mdir / "text" / AF.DESCRIBED).unlink(missing_ok=True)
            shutil.copy2(md / "descriptions" / f"{mdir.name}.txt", mdir / "text" / RI.TEXT_FILE)
    rc = concept_accept(p, log, {RI.module_id(m) for m in modules(p)}, a) if st == "done" else 0
    decide(p, "concept", None, "edit", a, seen(p, "concept"), before, "failed" if rc else "applied", {"places": places})
    log(f"Moved on the layout: {', '.join(x['id'] for x in places)}. The CADs stay as they are and go with their modules"
        + ("; run `system` to check the new layout with them." if st == "done" else "."))
    return rc


def select_words(p: Path, a) -> tuple[str, dict]:
    d = concept_tool().read(p / "concept" / "design.json")
    funcs = {f["id"]: {c["id"] for c in f.get("candidates") or []} for f in d.get("functions") or []}
    combos = {k["id"]: k for k in d.get("combinations") or []}
    if not funcs:
        raise SystemExit("--select needs a concept with a chart of candidates (functions).")
    if len(a.select) == 1 and a.select[0] in combos:
        picks, name = dict(combos[a.select[0]]["picks"]), f"combination {a.select[0]}"
    else:
        pairs = dict(x.split("=", 1) for x in a.select if "=" in x)
        every = set().union(*funcs.values())
        bad = [x for x in a.select if "=" not in x] + [f"{f}={c}" for f, c in pairs.items() if f not in funcs or c not in every]
        if bad:
            raise SystemExit(f"--select: unknown {', '.join(bad)}. Give the id of a combination ({', '.join(combos) or 'none yet'}) or pairs "
                             "FUNCTION=CANDIDATE (F02=F02-B).")
        now = next((k["picks"] for k in combos.values() if k["id"] == (d.get("selection") or {}).get("recommended")), {})
        picks, name = {**now, **pairs}, "these candidates"
    return (f"I looked at the chart of candidates and I take {name}: " + ", ".join(f"{c} for {f}" for f, c in picks.items()) + ".", {"picks": picks})


def concept(p: Path, a, log) -> int:
    md, model = p / "concept", facts(p)["model"]
    st = concept_state(p)
    if getattr(a, "confirm", False):
        return confirm(p, "concept", None, a)
    if getattr(a, "edit", None):
        return concept_edit(p, a, log)
    chose = None
    if getattr(a, "select", None):
        if st not in ("ready", "done"):
            raise SystemExit(f"--select changes the selection of a finished concept; stage 1 is at: {st}.")
        words, chose = select_words(p, a)
        a.reply = words + (f" {a.reply}" if a.reply else "")
    if st == "done" and getattr(a, "keep", None) and not a.reply and not a.proceed:
        return concept_keep(p, {x.strip().upper() for x in a.keep.split(",") if x.strip()}, a, log)
    if st == "done" and not a.reply:
        print(f"Stage 1 is done: {md / 'system.md'}. A change request (--reply \"...\") opens it again.")
        return 0
    if a.proceed:
        if st != "ready":
            raise SystemExit(f"--proceed accepts a finished concept; stage 1 is at: {st}.")
        rc = concept_accept(p, log, {x.strip().upper() for x in (a.keep or "").split(",") if x.strip()}, a)
        decide(p, "concept", None, "accept", a, seen(p, "concept"), None, "failed" if rc else "applied", {"requirements": stands(p)})
        return rc
    if st == "ready" and not a.reply:
        print("Stage 1 is ready. Ask for changes with --reply \"...\", or accept with --proceed.")
        return 0
    if st == "failed" and not (a.retry or a.reply):
        print("Stage 1 failed; see concept\\logs. Add --retry to run it again.")
        return 1
    said, asked, before = "agent", None, None
    lock = RI.RunLock(f"{p.name} concept", RI.lane(a.lane))
    lock.take(wait=True)
    RI.below_normal()
    cap = RI.MemCap(RI.mem_cap_gb())
    cap.assign_self()
    try:
        RI.wait_free(log)
        if st == "failed" and a.retry and not a.reply and (n := flagged_reply(md)):
            undo_reply(md, n, who(a))
            log(f"The session of reply {n} reached material outside its folder: that reply is taken back (asked by {who(a)}), and stage 1 stands as "
                f"it was before it (logs\\CONTAMINATED_reply_{n}.json keeps what it reached). The reply can be sent again.")
            return 0
        if st == "failed" and a.retry and a.reply:  # the first concept was stopped and goes on with what the person asks for
            asked, before, t0, n = "reply", seen(p, "concept"), time.time(), 0
        if st == "failed" and a.retry and AF.at_limit(md) and not (md / "logs" / "CONTAMINATED.json").exists():
            more = len(list((md / "logs").glob("concept_more_*_run.json"))) + 1
            concept_session(md, p.name, model, 0, AF.MORE0.replace("round0/READY", "READY") + AF.asked_too(a.reply), f"concept_more_{more}", log)
        elif st == "new" or (st == "failed" and a.retry):
            if st == "failed":
                RI.move_aside(md, p / "_old" / f"concept_failed_{AF.stamp()}")
            prompt = plan_setup(p, md, model) if plans(facts(p)) else concept_setup(p, md, model)
            concept_session(md, p.name, model, 0, prompt + AF.asked_too(a.reply), "concept", log)
        else:
            n, auto = len(list((md / "logs").glob("reply_*_run.json"))) + 1, bool(getattr(a, "plan_again", False))
            if st == "done":
                (md / "DONE").rename(md / "logs" / f"DONE_before_reply_{n}")
            for f in md.glob("READY*"):
                f.rename(md / "logs" / f"{f.name}_before_reply_{n}")
            with open(md / "logs" / "replies.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"time": RI.now(), "n": n, "text": a.reply, "by": who(a), **({"auto": True} if auto else {})}, ensure_ascii=False) + "\n")
            asked, before, t0 = "select" if chose else "reply", seen(p, "concept"), time.time()
            if (md / "design.json").is_file():
                shutil.copy2(md / "design.json", md / "logs" / f"design_before_reply_{n}.json")
                for mdir in modules(p):
                    drawn_at(p, mdir, model)
            said = "agent, asked by the flow once the models were finished" if auto else f"agent, on the reply of {who(a)}"
            words = AF.prompt_file("plan_twin_again.md" if auto else "plan_twin_reply.md" if plans(facts(p)) else "concept_reply.md").read_text(
                encoding="utf-8").replace("{REPLY}", a.reply)
            if concept_files(md):
                words = "`guidelines.md` has changed since you read it: read it again first.\n\n" + words
            if not plans(facts(p)) and (parts := given_lists(md, new=True)):
                words = f"New since you began: {parts}.\n\n" + words
            if (md / "logs" / f"CONTAMINATED_reply_{n - 1}.json").exists():
                words = UNDONE_WORDS + words
            if asked_here := asked_now(p, "concept"):
                words += "\n\n" + asked_here
            if plans(facts(p)):
                plan_reference(p, md, model)
                if told := plan_told(plan_left(p, model), reply=not auto):
                    words += "\n\n" + told
            concept_session(md, p.name, model, n, words, f"reply_{n}", log)
        if (md / "logs" / "CONTAMINATED.json").exists():
            if asked and st in ("done", "ready") and flagged_reply(md) == n:
                undo_reply(md, n)
                decide(p, "concept", None, asked, a, {**seen(p, "concept"), **(chose or {})}, before, "failed")
                log(f"The session of this reply reached material outside its folder: the reply is taken back, and stage 1 stands as it was before it "
                    f"(logs\\CONTAMINATED_reply_{n}.json keeps what it reached). The reply can be sent again.")
                return 1
            log("Stage 1 touched material outside its folder (logs\\CONTAMINATED.json). Run it again with --retry.")
            return 1
        concept_finish(md, log, said)
        took = (md / "READY").exists()
        if asked:
            now = seen(p, "concept")
            same = took and now == before
            decide(p, "concept", None, asked, a, {**now, **(chose or {})}, before, "failed" if not took else "no_change" if same else "applied",
                   last_words(md, t0) if same else None)
            kept = md / "logs" / f"design_before_reply_{n}.json"
            if not took and st in ("done", "ready") and kept.is_file():
                if (md / "design.json").is_file():
                    shutil.copy2(md / "design.json", md / "logs" / f"design_not_accepted_reply_{n}.json")
                shutil.copy2(kept, md / "design.json")
                for name in ("DONE", "READY"):
                    mark = md / "logs" / f"{name}_before_reply_{n}"
                    if mark.exists() and not (md / name).exists():
                        mark.rename(md / name)
                log(f"The change did not go through. Stage 1 is kept as it was before the request; what the session left is in logs\\design_not_accepted_reply_{n}.json.")
        return 0 if took else 1
    finally:
        lock.release()


def envelope(m: dict) -> list | None:
    s, pl = m.get("size_m"), m.get("place") or {}
    yaw = pl.get("yaw_deg") or 0
    if not s or "x" not in pl or yaw % 90:
        return None
    return [round(1000 * v, 1) for v in (*(s[:2] if yaw % 180 == 0 else s[1::-1]), s[2], pl["x"], pl["y"])]


def seats_of(d: dict, mid: str) -> list[dict]:
    C = concept_tool()
    items = {x["id"]: x for x in d.get("items") or []}
    tall, gap = (d.get("process") or {}).get("seats") or {}, (d.get("clearances") or {}).get("passing_mm")
    hands = {k: {"closing": r["closing"] or ["x", "y"], "fingers": r["fingers"], "body": r["body"], **({"at_mm": r["at_mm"]} if r.get("at_mm") else {})}
             for k, r in (d.get("rooms") or {}).items() if "closing" in r}
    return [{"id": k, "item": s["item"], "shape": items[s["item"]]["shape"], "size_mm": items[s["item"]]["size_mm"],
             **({"round": items[s["item"]]["round"]} if items[s["item"]].get("round") else {}),
             "at_mm": [round(1000 * s[a], 2) for a in "xyz"],
             **({x: tall[k][x] for x in ("stack_mm", "riders")} if (tall.get(k) or {}).get("stack_mm") else {}),
             **({"clearance_mm": gap} if isinstance(gap, (int, float)) else {}), "fit_mm": C.placing(d), **({"hand": hands[k]} if k in hands else {})}
            for k, s in C.seats(d).items() if s["module"] == mid]


def times_of(d: dict, mid: str) -> tuple[list, list]:
    loop = {i: x for x in d.get("repeats") or [] for i in x["operations"]}
    ops = [{**{k: o.get(k) for k in ("id", "step", "kind", "item", "from", "to", "by", "motions", "at", "text")},
            **{k: o[k] for k in ("seconds", "wait_s", "drop_mm") if o.get(k) is not None}, **({"repeat": loop[o["id"]]["id"]} if o["id"] in loop else {})}
           for o in d.get("operations") or [] if mid in (o.get("module"), o.get("by"))]
    mine = {o["repeat"] for o in ops if o.get("repeat")}
    return ops, [{k: x.get(k) for k in ("id", "operations", "until", "decided_by", "max", "expect")} for x in d.get("repeats") or [] if x["id"] in mine]


def handovers_of(d: dict, mid: str) -> list:
    own = {t["id"] for m in d.get("modules") or [] if m["id"] == mid for t in m.get("seats") or []}
    ops, out = d.get("operations") or [], []
    mine = [i for i, o in enumerate(ops) if mid in (o.get("module"), o.get("by"))]

    def seat(ref):
        return next((s for s in (str(x).split(".")[0] for x in (ref if isinstance(ref, list) else [ref]) if x is not None) if s in own), None)
    for i, o in enumerate(ops):
        if o.get("kind") == "act" or mid in (o.get("module"), o.get("by")):
            continue
        for does, ref in (("takes", o.get("from")), ("shows", (o.get("at") or {}).get("seat")), ("sets", o.get("to") or o.get("from"))):
            if seat(ref):
                out.append({"id": o["id"], "step": o.get("step"), "by": o.get("by"), "item": o.get("item"), "seat": seat(ref), "does": does,
                            "grip": o.get("grip") or "top", "after": next((ops[k]["id"] for k in reversed(mine) if k < i), None),
                            "before": next((ops[k]["id"] for k in mine if k > i), None)})
    return out


def plan_guard(p: Path, d: dict) -> None:
    have = {RI.module_id(m): m.name for m in modules(p)}
    listed = {m["id"]: m for m in d["modules"]}
    bad = [f"{i} ({have[i]}) is not in the plan" for i in have if i not in listed]
    bad += [f"{i} is {have[i]}, the plan calls it {i}_{listed[i]['name']}" for i in listed if i in have and have[i] != f"{i}_{listed[i]['name']}"]
    bad += [f"{i} needs CAD but the project has no folder for it (a robot used as its maker provides it has needs_cad false)"
            for i, m in listed.items() if i not in have and m.get("needs_cad")]
    if bad:
        raise SystemExit("The plan must keep the modules of the project as they are: " + "; ".join(bad) + ". Ask for the correction with --reply \"...\".")


def tool_step(md: Path, mdir: Path, m: dict) -> None:
    """A gripper of the person's own given as a STEP: the file goes into the module's cad/, so that stage 2 takes it as given."""
    f = md / "input" / "robots" / str((m.get("tool") or {}).get("step") or "-")
    if m.get("role") != "tool" or not f.is_file() or RI.module_facts(mdir).get("step_sha256") == RI.sha256(f):
        return
    (mdir / "cad").mkdir(parents=True, exist_ok=True)
    shutil.copy2(f, mdir / "cad" / f.name)
    RI.write_json(RI.module_info(mdir), {**{k: v for k, v in RI.module_facts(mdir).items() if k != "create_from"},
                                         "step_file": f.name, "step_sha256": RI.sha256(f), "question_cap": 0})


def grown(md: Path, m: dict) -> None:
    """A module whose envelope changed its size has another middle without having moved: its parts tell how far it went."""
    f = md / "work" / "drawn_at.json"
    try:
        was = RI.read_json(f)
        at, new = was["parts"], {c["id"]: c["at"] for c in m.get("components") or [] if c.get("id") and isinstance(c.get("at"), dict)}
        if was.get("size_m") == m.get("size_m") or (was["place"].get("yaw_deg") or 0) != (m["place"].get("yaw_deg") or 0) or not set(at) & set(new):
            return
        went = [sorted(new[i][k] - at[i][n] for i in at if i in new) for n, k in enumerate("xy")]
        dx, dy = (w[len(w) // 2] if len(w) % 2 else min(w[len(w) // 2 - 1:len(w) // 2 + 1], key=abs) for w in went)
        RI.write_json(f, {**was, "place": {**was["place"], "x": round(m["place"]["x"] - dx, 6), "y": round(m["place"]["y"] - dy, 6)}, "size_m": m.get("size_m")})
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass


def turned_before(md: Path) -> bool:
    try:
        return bool(RI.read_json(md / "work" / "drawn_at.json")["place"].get("yaw_deg"))
    except (OSError, ValueError, KeyError, AttributeError):
        return False


def checked_again(dirs: list[Path]) -> None:
    """The CADs that stay are held against the concept as it is now, a few at a time."""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(AF.concept_again, dirs))


def concept_accept(p: Path, log, keep: set = frozenset(), a=None) -> int:
    md, model = p / "concept", facts(p)["model"]
    d = design(p)
    if d.get("status") == "questions":
        raise SystemExit("The concept still has questions to the person: answer them with --reply \"...\".")
    if d.get("status") == "infeasible":
        raise SystemExit(f"No design is proposed: {d.get('infeasible')} Change the request with --reply \"...\".")
    tw = plans(facts(p))
    if tw:
        plan_guard(p, d)
    need = {f"{m['id']}_{m['name']}": m for m in d["modules"] if m.get("needs_cad")}
    again, kept, changed, C, aside = [], [], [], concept_tool(), {}
    if a is not None and who(a) == UNATTENDED:  # nobody is there to choose: every CAD stays and is brought to what changed
        keep = {RI.module_id(m) for m in modules(p)}
    for mdir in modules(p):
        if mdir.name not in need:
            RI.move_aside(mdir, p / "_old" / f"{mdir.name}_{AF.stamp()}")
    for name, m in need.items():
        mdir = p / "modules" / name
        tool_step(md, mdir, m)
        own = mdir.is_dir() and given_cad(mdir)
        text, new = mdir / "text" / RI.TEXT_FILE, (md / "descriptions" / f"{name}.txt").read_bytes()
        if text.exists() and text.read_bytes() != new and (mdir / model).exists() and not own:
            if RI.module_id(mdir) in keep:
                kept.append(mdir.name)
            else:
                aside[mdir.name] = f"{model}_{AF.stamp()}"
                RI.move_aside(mdir / model, mdir / "_old" / aside[mdir.name])
                again.append(mdir.name)
        (mdir / "text").mkdir(parents=True, exist_ok=True)
        if text.exists() and text.read_bytes() != new and not own and not (mdir / "text" / AF.DESCRIBED).exists():
            facts_ = RI.module_facts(mdir)
            RI.write_json(mdir / "text" / AF.DESCRIBED, {"text": text.read_text(encoding="utf-8"), **{k: facts_[k] for k in ("envelope_mm", "yaw_deg") if k in facts_}})
        text.write_bytes(new)
        if (mdir / model).exists():
            grown(mdir / model, m)
        was = RI.module_info(mdir).read_bytes() if RI.module_info(mdir).exists() else None
        ops, loops = times_of(d, m["id"])
        given = [{"id": c["id"], "name": c.get("name"), **{k: c["provided_by"].get(k) for k in ("robot", "part", "tool")}}
                 for c in m.get("components") or [] if c.get("id") and (c.get("provided_by") or {}).get("verified")]
        RI.write_json(RI.module_info(mdir), {**({} if own else {"create_from": "text"}),
                                             **{k: v for k, v in RI.module_facts(mdir).items() if k not in ("cad_tool", "steps", "given")},
                                             **({"steps": m["steps"]} if tw and m.get("steps") else {}),
                                             "envelope_mm": envelope(m), "seats": seats_of(d, m["id"]),
                                             **({"yaw_deg": turn} if (turn := (m.get("place") or {}).get("yaw_deg") or 0) or turned_before(mdir / model) else {}),
                                             "static": bool(m.get("static")), "web": facts(p).get("web") is not False,
                                             "question_cap": 0,
                                             "motions": [{k: mo.get(k) for k in ("name", "type", "axis", "range", "radius_mm")} for mo in m.get("motions") or []],
                                             "handovers": handovers_of(d, m["id"]),
                                             "operations": ops, "repeats": loops, "clearance_mm": (d.get("clearances") or {}).get("passing_mm"),
                                             "components": [c["id"] for c in m.get("components") or [] if c.get("id") and c["id"] not in {g["id"] for g in given}],
                                             "components_from_asset": given,
                                             **({"reaches_out": sorted({x for v in served.values() for x in v})} if (served := C.reaches(d, m["id"])) else {}),
                                             **({"given": shapes} if (shapes := {c["id"]: c["given"] for c in m.get("components") or [] if c.get("given") and c.get("id")}) else {}),
                                             "safety": C.notes(m),
                                             "unknowns": [u for u in d.get("unknowns") or [] if m["id"] in (u.get("modules") or [])],
                                             "ways": C.chosen(d, m),
                                             "connections": [w.get("id") for w in d.get("connections") or []
                                                             if m["id"] in (w["from"]["module"], w["to"]["module"]) and w.get("id")],
                                             "asset": {**m["asset"], "name": robots().get(m["asset"]["robot"], {}).get("name")} if m.get("asset") else None,
                                             **({"tool": m["tool"]} if m.get("role") == "tool" else {})})
        if mdir.name not in again and not own and (mdir.name in kept or (was is not None and was != RI.module_info(mdir).read_bytes())):
            changed.append(mdir / model)
    files = {x["id"]: f for x in d.get("items") or [] if (f := C.item_drawing(x))}
    cut_given(md, {p / "modules" / name: m for name, m in need.items()},
              {p / "modules" / name: {i: files[i] for i in C.items_at(d, m["id"]) if i in files} for name, m in need.items()})
    checked_again(changed)
    reference(p)
    if (p / "system").exists():
        import motion as MOTION
        if MOTION.forget(p):
            log("The motion script of the design as it was is deleted: the system is built anew from the accepted concept.")
        RI.move_aside(p / "system", p / "_old" / f"system_{AF.stamp()}")
    at = RI.now()
    RI.write_json(md / "logs" / SET_ASIDE, {"time": at, "modules": aside})
    (md / "DONE").write_text(f"accepted by the person {at}", encoding="utf-8")
    went = {}
    for mdir in modules(p) if tw else []:
        r = apply_plan(p, mdir, model, a, log)
        if r:
            went[RI.module_id(mdir)] = r
    log(f"Stage 1 accepted. Module folders: {', '.join(need) or 'none'}."
        + (f" The description changed, the CAD starts over: {', '.join(again)}." if again else "")
        + (f" The description changed, the CAD is kept as the person asked: {', '.join(kept)}." if kept else "")
        + (" The planned motion steps: " + ", ".join(f"{k} {v}" for k, v in went.items()) + "." if went else "")
        + (" Next: sim (a CAD that waits to be revised from its photos or the video: cad first; the gate before stage 3 checks every other "
           "given CAD)" if tw else " Next: cad"))
    return 0


def set_aside(p: Path, model: str) -> dict:
    md = p / "concept"
    try:
        at = (md / "DONE").read_text(encoding="utf-8").split()[-1]
        when = datetime.fromisoformat(at).astimezone().replace(tzinfo=None)
    except (OSError, ValueError, IndexError):
        return {}
    try:
        rec = RI.read_json(md / "logs" / SET_ASIDE)
        named = rec["modules"] if rec.get("time") == at else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        named = None
    out = {}
    for mdir in modules(p):
        if (mdir / model).exists() or given_cad(mdir) or not (mdir / "_old").is_dir():
            continue
        if named is not None:
            old = mdir / "_old" / named[mdir.name] if mdir.name in named else None
        else:
            near = [q for q in (mdir / "_old").iterdir() if (x := re.fullmatch(rf"{re.escape(model)}_(\d{{8}}T\d{{6}})", q.name))
                    and 0 <= (when - datetime.strptime(x.group(1), "%Y%m%dT%H%M%S")).total_seconds() <= 120]
            old = max(near, key=lambda q: q.name, default=None)
        if old is not None and old.is_dir():
            out[mdir.name] = old
    return out


def concept_keep(p: Path, keep: set, a, log) -> int:
    if not keep:
        raise SystemExit("--keep names the modules whose CAD comes back (M01,M02).")
    model = facts(p)["model"]
    back = {RI.module_id(p / "modules" / n): (n, old) for n, old in set_aside(p, model).items()}
    if bad := sorted(k for k in keep if k not in back):
        raise SystemExit(f"--keep: {', '.join(bad)} has no CAD that the last acceptance of stage 1 moved aside, or its module has started a new "
                         "CAD since. " + (f"Those that can come back: {', '.join(sorted(back))}." if back else "No CAD can come back."))
    names, went = [], {}
    try:
        for k in sorted(keep):
            name, old = back[k]
            RI.move_aside(old, p / "modules" / name / model)
            names.append(name)
        checked_again([p / "modules" / n / model for n in names])
        for k in sorted(keep):
            name = back[k][0]
            if plans(facts(p)) and (r := apply_plan(p, p / "modules" / name, model, a, log)):
                went[k] = r
    finally:
        if names:
            decide(p, "concept", None, "keep", a, seen(p, "concept"), None, "applied", {"modules": [RI.module_id(p / "modules" / n) for n in names]})
            log(f"The description changed, the CAD is kept as the person asked: {', '.join(names)}. Each came back from where the acceptance of "
                "stage 1 had moved it and is checked against the concept as it is now."
                + (" The planned motion steps: " + ", ".join(f"{k} {v}" for k, v in went.items()) + "." if went else ""))
    return 0


def apply_plan(p: Path, mdir: Path, model: str, a, log) -> str | None:
    f = RI.module_facts(mdir)
    steps = f.get("steps") or []
    mark, tried = REQ.digest(steps), f.get("steps_applied") or {}
    if not steps or (tried.get("steps") == mark and not try_again(mdir / model, tried)) or module_state(mdir, model) != "done":
        return None
    mid, md = RI.module_id(mdir), mdir / model
    table = md / "logs" / f"plan_{AF.stamp()}.json"
    RI.write_json(table, {"schema": AF.MEASURE_SCHEMA, "module": mdir.name, "source": f"the motion steps planned in stage 1, accepted by {who(a)}",
                          "reopen": ["motions"], "change": True,
                          "answers": [{"rule": "motions", "answer": [{k: s[k] for k in STEP_KEYS if s.get(k) is not None} for s in steps],
                                       "text": "the motion sequence planned in stage 1 from the evidence of the existing device",
                                       "answered_by": "unattended" if getattr(a, "by", None) else "person"}]})
    was, rounds = seen(p, "sim", mdir), len(AF.measurements(md))
    why = ""
    r = module_run(p, mdir, model, ["--measure", str(table)], getattr(a, "lane", 1) or 1)
    if len(AF.measurements(md)) > rounds:
        built = not r and module_state(mdir, model) == "done"
        result = "applied" if built else "failed"
        decide(p, "sim", mid, "set", a, seen(p, "sim", mdir), was, result, {"plan": mark})
    else:
        said = STOPPED.get(mdir.name) or ""
        result, stopped = "refused", not said.startswith("Nothing was changed.")
        why = said.removeprefix("Nothing was changed. ").strip()
    RI.write_json(RI.module_info(mdir), {**RI.module_facts(mdir), "steps_applied": {"steps": mark, "result": result, "time": RI.now(), "table": rel(p, table),
                                                                                     **({"why": why} if result == "refused" and why else {}),
                                                                                     **({"stopped": True} if result == "refused" and stopped else {})}})
    log(f"{mdir.name}: the planned motion steps ({len(steps)}) " + (
        f"were not tried: the command stopped before the model took them ({why or 'no words'}); they are tried again at the next sim {mid}"
        if result == "refused" and stopped else
        {"applied": "are in the model and the package is built again",
         "failed": "went into the model, but the package was not built (logs\\build_result.json)",
         "refused": f"did not fit the model and were refused ({why or plan_why(md, steps)}); change them with sim {mid} --set, or reply to the "
                    "plan (concept --reply): it then reads the joints of the model"}[result]) + ".")
    return result


def try_again(md: Path, tried: dict) -> bool:
    if tried.get("result") != "refused":
        return False
    if tried.get("stopped"):
        return True
    try:
        return str(RI.read_json(md / "logs" / "build_result.json")["end"]) > str(tried["time"])
    except (OSError, ValueError, KeyError, TypeError):
        return False


def plan_left(p: Path, model: str) -> dict:
    out = {"refused": [], "waiting": []}
    for mdir in modules(p) if plans(facts(p)) else []:
        f = RI.module_facts(mdir)
        steps, tried = f.get("steps") or [], f.get("steps_applied") or {}
        if not steps:
            continue
        if module_state(mdir, model) != "done":
            out["waiting"].append(RI.module_id(mdir))
        elif tried.get("result") == "refused" and tried.get("steps") == REQ.digest(steps):
            mid = RI.module_id(mdir)
            out["refused"].append({"module": mid, "steps": len(steps), **(
                {"why": f"not tried, the command stopped ({tried.get('why') or 'no words'}): sim {mid} tries them again", "again": True}
                if tried.get("stopped") else
                {"why": f"refused before the model was built again ({tried.get('why') or 'no words'}): sim {mid} tries them again", "again": True}
                if try_again(mdir / model, tried) else {"why": tried.get("why") or plan_why(mdir / model, steps)})})
    return out


def plan_why(md: Path, steps: list) -> str:
    try:
        have = sorted(j["name"] for j in RI.read_json(md / "result" / "package" / "report.json").get("joints") or []
                      if isinstance(j, dict) and j.get("name") and j.get("type") != "fixed")
    except (OSError, ValueError, TypeError):
        return "the model did not take them"
    off = sorted({str(s.get("joint")) for s in steps if isinstance(s, dict)} - set(have))
    return f"the model has no moving joint {', '.join(off)} (it has: {', '.join(have) or 'none'})" if off else "the model did not take them"


def plan_told(left: dict, reply: bool = True) -> str:
    left = {**left, "refused": [x for x in left["refused"] if not x.get("again")]}
    if not left["refused"]:
        return ""
    return ("The flow tried the motion steps of the plan on the models that are finished now. These did not fit and are not in the model:\n"
            + "\n".join(f"- {x['module']} ({x['steps']} steps): {x['why']}" for x in left["refused"])
            + "\n`reference/modules.json` is written anew: it lists the moving joints of every finished model (name, type, unit, limits, home, `axis`: the way the body goes when the value grows) and "
            "the motion sequence the model plays today. The steps of these modules cannot be played as they are: write them again with the "
            "joints of their models, each target in the unit of its joint and within its limits, and keep what the steps show (the order, how "
            "far, the moves back)." + (" What the reply says about a step comes first." if reply else "")
            + (f" The models of {', '.join(left['waiting'])} are not finished: their steps stay as they are." if left["waiting"] else ""))


PLAN_AGAIN = "plan_again.json"
PLAN_AGAIN_WORDS = "Every model is finished: write the motion steps that did not fit them again with the joints of the models."


def plan_again(p: Path, a) -> int | None:
    f = facts(p)
    md, model = p / "concept", f["model"]
    try:
        old = RI.read_json(md / "logs" / PLAN_AGAIN)
    except (OSError, ValueError):
        old = {} if (md / "logs" / PLAN_AGAIN).exists() else None
    again = old is not None and old.get("result") == "undone" and (old.get("tries") or 1) < 2
    if not plans(f) or (old is not None and not again) or concept_state(p) != "done":
        return None
    if any(module_state(m, model) != "done" for m in modules(p)):
        return None
    left = plan_left(p, model)
    left["refused"] = [x for x in left["refused"] if not x.get("again")]
    if not left["refused"]:
        return None
    note = {"time": RI.now(), "refused": left["refused"], "after": {"stage": getattr(a, "second", None), "module": getattr(a, "module", None)},
            **({"tries": 2, "first": {k: old.get(k) for k in ("time", "ended")}} if again else {})}
    RI.write_json(md / "logs" / PLAN_AGAIN, note)
    print("Every model is finished and the motion steps the plan gave " + ", ".join(x["module"] for x in left["refused"]) + " did not fit: the plan "
          "session writes them again from the joints of the models (once, by the flow itself). The plan then waits to be read and accepted.")
    if (f.get("running") or {}).get("pid") == os.getpid():
        f["running"] = {"stage": "concept", "module": None, "since": RI.now(), "pid": os.getpid(), "log": "concept/logs/run.log"}
        save(p, f)
    b = argparse.Namespace(**{**vars(a), "reply": PLAN_AGAIN_WORDS, "by": "flow", "plan_again": True, "module": None, "proceed": False, "retry": False,
                              "select": None, "edit": None, "confirm": False, "keep": None, "note": None, "problem": None, "diagnosis": None})
    rc = concept(p, b, RI.Log(md))
    undone = bool(rc) and (md / "logs" / f"CONTAMINATED_reply_{len(list((md / 'logs').glob('reply_*_run.json')))}.json").exists()
    RI.write_json(md / "logs" / PLAN_AGAIN, {**note, "result": "undone" if undone else "failed" if rc else "written",
                                             **({"tries": note.get("tries") or 1} if undone else {}), "ended": RI.now()})
    return rc


def plan_auto(md: Path) -> dict | None:
    try:
        last = json.loads((md / "logs" / "replies.jsonl").read_text(encoding="utf-8").strip().splitlines()[-1])
        return RI.read_json(md / "logs" / PLAN_AGAIN) if last.get("auto") else None
    except (OSError, ValueError, IndexError):
        return None


def gate_check(step: Path, out: Path) -> None:
    subprocess.run([str(RI.PY), "-I", str(AF.CHECK_CAD), str(step), "--json", str(out)], env=RI.clean_env(), capture_output=True, timeout=1200,
                   stdin=subprocess.DEVNULL)


GATE_ABOUT = ("the CAD of an existing device goes to stage 3 (its simulation model) only when it is complete and free of problems: every "
              "part of the device is in the file, no two parts run into each other where they should not, and the parts that move can be told "
              "from the parts that stay. G0 asks exactly that of the whole CAD; the other rows are what the geometry check found. Read the "
              "check (the names of the parts, the solids, the overlaps, the loose parts), the module file and the photos of the module, if any, under picture/.")


def cad_gate(p: Path, mdir: Path, model: str, log=print) -> dict:
    import review as REV
    md, mid = mdir / model, RI.module_id(mdir)
    step = RI.module_step(mdir)
    v, tool, out, rec = ver(step), ver(AF.CHECK_CAD), md / "work" / "cad_check.json", md / "work" / GATE
    try:
        g = RI.read_json(rec)
    except (OSError, ValueError):
        g = {}
    if g.get("cad") == v and (g.get("verdict") == "pass" or g.get("tool") == tool or cad_accepted(p, mdir)):  # what a newer check may settle is looked at again
        return g
    (md / "work").mkdir(parents=True, exist_ok=True)
    log(f"{mdir.name}: the gate before stage 3: the geometry check of {step.name}, then a review of the CAD.")
    try:
        gate_check(step, out)
    except (OSError, subprocess.TimeoutExpired) as e:
        RI.write_json(out, {"reads": None, "problems": [f"the check did not finish: {e}"]})
    try:
        found = RI.read_json(out)
    except (OSError, ValueError):
        found = {"problems": ["the geometry check wrote no result"]}
    probs = [x for x in found.get("problems") or [] if isinstance(x, str)]
    failed = [{"id": "G0", "rule": "CAD gate", "reason": f"not shown that the CAD of {mid} ({step.name}) is complete and free of problems: every part "
                                                        "present, no interference, the moving parts identifiable"}] \
        + [{"id": f"P{i + 1}", "rule": "geometry check of the CAD", "reason": x} for i, x in enumerate(probs)]
    files = [rel(p, q) for q in (out, step, RI.module_info(mdir), *RI.pictures(mdir)) if q.is_file()]
    verdicts = REV.review(p, "cad", f"{mid}_gate", model, failed, files, log, about=GATE_ABOUT)
    bad = [c for c in failed if (verdicts.get(c["id"]) or {}).get("verdict") != "not_a_violation"] if verdicts else [c for c in failed if c["id"] != "G0"]
    g = {"time": RI.now(), "cad": v, "tool": tool, "step": rel(p, step), "check": rel(p, out), "problems": probs, "reviewed": bool(verdicts),
         "review": REV.record_of(p, "cad", f"{mid}_gate", model, failed) if verdicts else None,
         "verdict": "fail" if bad else "pass", "reasons": [(verdicts.get(c["id"]) or {}).get("reason") or c["reason"] for c in bad]}
    RI.write_json(rec, g)
    log(f"{mdir.name}: the gate {'passes' if not bad else 'fails'}" + (" (the rule alone: no review ran)" if not verdicts else "")
        + (": " + "; ".join(g["reasons"][:3]) if bad else "") + ".")
    return g


def cad_accepted(p: Path, mdir: Path) -> bool:
    try:
        acc = standing(decision_rows(p), "cad", RI.module_id(mdir), ver(RI.module_step(mdir)))
    except SystemExit:
        return False
    return bool(acc and acc["current"])


def library_here(lib: Path) -> str:
    """Which of the models LIBRARY.md lists are on this computer: the ones that may not be shared are not in a copy from GitHub."""
    listed = {m[1] for m in re.finditer(r"(?m)(?:^|\| )([^|\n]+\.(?:step|stp)) \|", (lib / "LIBRARY.md").read_text(encoding="utf-8"))}
    here = {f for f in listed if (lib / f).is_file()}
    if here == listed:
        return ""
    where = ", ".join(f"`library/{d}/`" for d in sorted({f.split("/")[0] for f in here}))
    return (f" {len(here)} of the {len(listed)} are on this computer{f', in {where}' if where else ''}; of the others the list still gives the size "
            "and, at its end, the source: do not look for their files.")


def reference(p: Path) -> None:
    ref = p / "modules" / AF.REFERENCE
    ref.mkdir(parents=True, exist_ok=True)
    system = p / "concept" / "system.md"
    notes = ("# The system this module belongs to\n\nThe module you draw is one of several that carry out one laboratory "
             "workflow together. `system.md` describes the whole system: the modules, the hand-overs between them, the "
             "layout and the limits of the space. Use it for the sizes and places your module must fit, and for what "
             "its neighbours need from it.\n")
    if system.exists():
        (ref / "system.md").unlink(missing_ok=True)
        shutil.copy2(system, ref / "system.md")
    lib = ref / "library"
    if (LIBRARY / "LIBRARY.md").exists() and not lib.exists():
        AF.junction(lib, LIBRARY)
        notes += "\n`library/` is a library of CAD models; `library/LIBRARY.md` lists them." + library_here(LIBRARY) + "\n"
    if not (ref / "README.md").exists():
        (ref / "README.md").write_bytes(notes.encode("utf-8"))


STOPPED: dict = {}


def module_run(p: Path, mdir: Path, model: str, extra: list[str], lane: int = 1) -> int:
    keep = sys.argv
    STOPPED.pop(mdir.name, None)
    sys.argv = ["run_interview.py", mdir.name, "--model", model, "--root", str(p / "modules"), "--lane", str(lane), *extra]
    try:
        return RI.main() or 0
    except SystemExit as e:
        if e.code not in (None, 0):
            STOPPED[mdir.name] = e.code if isinstance(e.code, str) else f"stopped ({e.code})"
            print(STOPPED[mdir.name])
        return 0 if e.code in (None, 0) else 1
    finally:
        sys.argv = keep


PARALLEL = max(1, min(int(os.environ.get("SHAPE_PARALLEL") or PATHS.CFG["parallel"]), RI.LANES))
CHILD = [sys.executable, str(Path(__file__).resolve())]
SIDE_POLL_S = 2.0
SIDE = ("proceed", "submit", "retry", "restart", "rebuild")


def free_lane(taken: set) -> int | None:
    for k in range(1, RI.LANES + 1):
        if k in taken:
            continue
        lock = RI.RunLock("looking for a free lane", RI.lane(k))
        if lock.take(wait=False):
            lock.release()
            return k
    return None


def fan_out(p: Path, a, cmd: str, mdirs: list) -> int | None:
    if (len(mdirs) < 2 or PARALLEL < 2 or getattr(a, "child", False) or getattr(a, "serial", False) or getattr(a, "confirm", False)
            or any(getattr(a, k, None) for k in ("reply", "fix", "set", "note"))):
        return None
    model, logs = facts(p)["model"], p / "logs"
    logs.mkdir(exist_ok=True)
    flags = [f"--{k}" for k in SIDE if getattr(a, k, False)] + (["--by", a.by] if getattr(a, "by", None) else []) \
        + (["--by-model", a.by_model] if getattr(a, "by", None) and getattr(a, "by_model", None) else [])
    todo, live, done, t0 = list(mdirs), {}, {}, time.time()
    print(f"{len(todo)} modules, {min(PARALLEL, len(todo))} at a time, each in its own process (logs\\{cmd}_<module>.log).", flush=True)
    LIVE.note(what=f"{'Drawing the CAD' if cmd == 'cad' else 'Making the simulation models'} of {len(todo)} modules, "
                   f"{min(PARALLEL, len(todo))} at a time, each in its own process", done=0, total=len(todo))
    while todo or live:
        while todo and len(live) < PARALLEL:
            k = free_lane({x["lane"] for x in live.values()})
            if k is None:
                break
            mdir = todo.pop(0)
            mid = RI.module_id(mdir)
            tmp = mdir / model / "work" / "tmp"
            env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
            if (mdir / model / "work").is_dir():
                tmp.mkdir(exist_ok=True)
                env |= {"TMP": str(tmp), "TEMP": str(tmp)}
            out = open(logs / f"{cmd}_{mid}.log", "a", encoding="utf-8")
            out.write(f"\n==== {RI.now()} {cmd} {mid} {' '.join(flags)} (lane {k}) ====\n")
            out.flush()
            proc = subprocess.Popen([*CHILD, str(p), cmd, mid, "--lane", str(k), "--child", *flags],
                                    stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env)
            live[mid] = {"proc": proc, "lane": k, "out": out, "start": time.time(), "mdir": mdir}
            print(f"  {mid} started (lane {k})", flush=True)
        for mid, x in list(live.items()):
            rc = x["proc"].poll()
            if rc is None:
                continue
            x["out"].close()
            done[mid] = {"rc": rc, "seconds": round(time.time() - x["start"], 1), "state": module_state(x["mdir"], model), "lane": x["lane"],
                         "from_s": round(x["start"] - t0, 2), "to_s": round(time.time() - t0, 2)}
            del live[mid]
            LIVE.count(len(done), len(done) + len(live) + len(todo))
            print(f"  {mid} ended after {done[mid]['seconds'] / 60:.1f} min: {'ok' if rc == 0 else f'failed ({rc})'}, now at {done[mid]['state']}", flush=True)
        if live:
            time.sleep(SIDE_POLL_S)
    bad = sorted(m for m, x in done.items() if x["rc"] != 0 or x["state"].startswith("failed") or x["state"] in ("contaminated",))
    RI.write_json(logs / f"{cmd}_parallel_{AF.stamp()}.json", {"time": RI.now(), "command": cmd, "flags": flags, "parallel": PARALLEL,
                                                               "seconds": round(time.time() - t0, 1), "modules": done, "failed": bad})
    print(f"{len(done)} modules in {(time.time() - t0) / 60:.1f} min (the sum of their own times: {sum(x['seconds'] for x in done.values()) / 60:.1f} min)."
          + (f" Failed: {', '.join(bad)}. Run only these again: {cmd} --retry (a module that is done is left as it is), or {cmd} {bad[0]} --retry."
             if bad else ""), flush=True)
    return 1 if bad else 0


def extensions_moved(p: Path, md: Path) -> tuple | None:
    """The extensions a finished model was made with and the ones of its project now, when they differ (None while none is installed)."""
    if not EXT.listed()[0] or not (md / "logs" / "session.json").is_file():
        return None
    try:
        was = RI.read_json(md / "result" / "DONE").get("extensions") or []
    except (OSError, ValueError, AttributeError):
        was = []
    now = EXT.ids(p, "sim")
    return (was, now) if was != now else None


def extension_words(was: list, now: list) -> str:
    names = {x["id"]: x["name"] for x in EXT.listed()[0]}
    on, off = " and ".join(names.get(i, i) for i in now if i not in was), " and ".join(names.get(i, i) for i in was if i not in now)
    return " ".join([*([f"The extension {on} was switched on after this model was made. Its instructions stand at the end of this message: bring the "
                        "model in line with them, as if they had been there from the start."] if on else []),
                     *([f"The extension {off} was switched off after this model was made: take out of the model what was put there for it, and model "
                        "those parts as you would without it."] if off else []), "Leave the rest of the model as it is."])


def module_state(mdir: Path, model: str) -> str:
    md = mdir / model
    return AF.state(md) if md.exists() else "new"


def given_cad(mdir: Path) -> bool:
    return not RI.create_from(mdir) and (mdir / "cad").is_dir()


def revised(mdir: Path, model: str) -> bool:
    return given_cad(mdir) and AF.revised_first(mdir / model)


def revisable(p: Path, mdir: Path, model: str) -> bool:
    return (given_cad(mdir) and module_state(mdir, model) == "new" and not AF.revised_first(mdir / model)
            and bool(RI.pictures(mdir) or AF.project_video(mdir)) and not cad_accepted(p, mdir))


def as_given(p: Path, mdir: Path, model: str) -> bool:
    return given_cad(mdir) and not revised(mdir, model) and not revisable(p, mdir, model)


def cad_of(mdir: Path, model: str) -> Path | None:
    md = mdir / model
    if given_cad(mdir) and not (revised(mdir, model) and RI.revised_path(md).exists()):
        return RI.module_step(mdir)
    return RI.revised_path(md) if (md / "logs" / "session.json").exists() else None


def evidence_words(mdir: Path) -> str:
    n = len(RI.pictures(mdir))
    return " and ".join([*([f"{n} photo{'s' if n > 1 else ''} of the module"] if n else []), *(["the video of the set-up"] if AF.project_video(mdir) else [])])


def pick(p: Path, key: str | None) -> list[Path]:
    mods = modules(p)
    if not mods:
        raise SystemExit("The project has no module folders yet. Finish stage 1 first (concept, then concept --proceed).")
    return [RI.find_module(p / "modules", key)] if key else mods


def person(a) -> list[str]:
    return (["--reply", a.reply] if a.reply else []) + (["--proceed"] if a.proceed else []) + (["--note", a.note] if a.note else []) \
        + (["--fix", a.fix] if getattr(a, "fix", None) else []) + (["--submit"] if getattr(a, "submit", False) else []) \
        + (["--by", a.by] if getattr(a, "by", None) and getattr(a, "submit", False) else [])


UNATTENDED = "autopilot"


def who(a) -> str:
    return (getattr(a, "by", None) or "").strip() or "person"


def pause(p: Path, a, on: bool) -> int:
    f, run = p / RI.PAUSE_FILE, facts(p).get("running")
    if not on:
        if f.is_file():
            f.unlink()
            print("Resumed: what was paused goes on.")
        else:
            print("This project is not paused.")
        return 0
    if not (run and pid_alive(run.get("pid"))):
        print("No command runs in this project: there is nothing to pause.")
        return 1
    if not f.is_file():
        RI.write_json(f, {"asked": RI.now(), "by": who(a)})
    print(f"Pause asked ({run.get('stage')}): an agent session or a package build stops within seconds and keeps what it made; "
          "a step of another kind ends first. Go on with: resume")
    return 0


def decide(p: Path, stage: str, module: str | None, action: str, a, of: dict | None = None, was: dict | None = None,
           result: str = "applied", more: dict | None = None) -> None:
    with open(p / "decisions.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"time": RI.now(), "stage": stage, "module": module, "action": action, "by": who(a),
                            **({"by_model": a.by_model} if getattr(a, "by_model", None) and who(a) != "person" else {}), **({"from": was} if was else {}),
                            **({"of": of} if of else {}), "result": result, **{k: v for k, v in (more or {}).items() if v},
                            **({"problem": a.problem} if getattr(a, "problem", None) else {}),
                            **({"diagnosis": DG.sent(p, a.diagnosis, a.reply)} if action == "reply" and getattr(a, "diagnosis", None) else {})},
                           ensure_ascii=False) + "\n")


def last_words(md: Path, t0: float) -> dict:
    """What the agent said at the end of the session since t0, for the record of a change that changed nothing."""
    got = [f for f in (md / "logs").glob("*_last_message.txt") if f.stat().st_mtime >= t0 - 1]
    text = " ".join(max(got, key=lambda f: f.stat().st_mtime).read_text(encoding="utf-8", errors="replace").split()) if got else ""
    return {"answer": text if len(text) <= 600 else text[:600] + " ..."}


def model_version(md: Path) -> str | None:
    return ver(md / "result" / "contract.json", md / "result" / "package" / "manifest.json")


def seen(p: Path, stage: str, mdir: Path | None = None) -> dict:
    if mdir is None:
        return {"concept": ver(p / "concept" / "design.json")}
    md = mdir / facts(p)["model"]
    step = RI.module_step(mdir) if given_cad(mdir) and not revised(mdir, md.name) else RI.revised_path(md)
    try:
        record = REQ.digest(RI.read_json(md / "work" / "trace.json"))
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        record = None
    out = {"cad": ver(step) if step else None, **({"record": record} if record else {})}
    if stage == "sim":
        out |= {"model": model_version(md) if (md / "result" / "contract.json").is_file() else None, "draft": ver(md / "work" / "contract.json")}
    return out


def stands(p: Path, mid: str | None = None) -> dict:
    d, C = design(p) or {}, concept_tool()
    if mid is None:
        return {r["id"]: C.crit_hash(r) for r in d.get("requirements") or []}
    m = next((m for m in d.get("modules") or [] if m.get("id") == mid), {})
    return {**{r["id"]: C.crit_hash(r) for r in d.get("requirements") or [] if r["id"] in (m.get("requirements") or [])},
            **{q["id"]: C.need_hash(q) for q in m.get("requires") or [] if isinstance(q, dict) and q.get("id")}}


def standing(rows: list, stage: str, module: str | None, now: str | None, stale: bool = False) -> dict | None:
    key = {"concept": "concept", "cad": "cad", "sim": "model"}[stage]
    mine = [x for x in rows if x.get("stage") == stage and x.get("module") == module and x.get("result", "applied") == "applied"]
    i = max((k for k, x in enumerate(mine) if x.get("action") == "accept"), default=None)
    if i is None:
        return None
    v, by, hashes = (mine[i].get("of") or {}).get(key), [mine[i].get("by")], dict(mine[i].get("requirements") or {})
    for x in mine[i + 1:]:
        if x.get("action") in ("edit", "set", "rebuild") and v is not None and (x.get("from") or {}).get(key) == v:
            v, by = (x.get("of") or {}).get(key), [*by, x.get("by")]
            hashes.update(x.get("requirements") or {})
    others = sorted({str(b) for b in by if b != "person"})
    return {"stage": stage, "module": module, "action": "accept", "by": ", ".join(others) if others else "person", "time": mine[i].get("time"),
            "of": mine[i].get("of") or None, "requirements": hashes, "current": v is not None and v == now and not stale}


def session_failed(md: Path, since: float, tags: tuple) -> bool:
    runs = [f for f in (md / "logs").glob("*_run.json") if f.stat().st_mtime >= since and f.name.startswith(tags)]
    if not runs:
        return True
    try:
        r = RI.read_json(max(runs, key=lambda f: f.stat().st_mtime))
    except (OSError, ValueError):
        return True
    return bool(r.get("exit") or r.get("interrupted") or r.get("usage_limit") or r.get("problems"))


def confirm(p: Path, stage: str, mdir: Path | None, a) -> int:
    name = mdir.name if mdir else "stage 1"
    done = concept_state(p) == "done" if mdir is None else ((given_cad(mdir) and not revised(mdir, facts(p)["model"]))
                                                           or module_state(mdir, facts(p)["model"]) not in CAD_STATES) \
        if stage == "cad" else module_state(mdir, facts(p)["model"]) == "done"
    if not done:
        print(f"{name}: --confirm is for a finished {stage}; finish it first.")
        return 1
    decide(p, stage, RI.module_id(mdir) if mdir else None, "accept", a, seen(p, stage, mdir), None, "applied",
           {"requirements": stands(p, RI.module_id(mdir) if mdir else None), "confirmed": True})
    print(f"{name}: the {stage} as it is now is accepted by {who(a)}.")
    return 0


def decision_rows(p: Path) -> list:
    return RI.read_rows(p / "decisions.jsonl")


def decisions(p: Path) -> dict:
    rows = decision_rows(p)
    return {"log": "decisions.jsonl" if rows else None, "by_person": sum(r.get("by") == "person" for r in rows),
            "on_behalf": sum(r.get("by") != "person" for r in rows)}


def verdict(made: bool, states: list, open_: list, freed: int = 0) -> dict:
    n = {k: sum(s == k for s in states) for k in ("pass", "fail", "unknown")}
    return {"made": bool(made), "verified": bool(made) and not n["fail"] and not n["unknown"] and not open_, "checks": {**n, **({"released": freed} if freed else {})}, "open": open_}


def fix_check(md: Path, path: str) -> None:
    try:
        items, t = RI.read_json(Path(path)).get("items"), RI.read_json(md / "work" / "trace.json")
    except (OSError, ValueError, AttributeError) as e:
        raise SystemExit(f"--fix: {path} or work\\trace.json cannot be read ({e}).") from None
    cautions = {c.get("id") for c in t.get("cautions") or []}
    parts = {x for p in t.get("parts") or [] for x in (p.get("id"), p.get("name"))}
    try:
        found = RI.read_json(md / "work" / "cad_check.json")
    except (OSError, ValueError):
        found = {}
    if not isinstance(items, list) or not items:
        raise SystemExit("--fix: the file needs {\"items\": [...]} with at least one caution, part or check.")
    for it in items:
        if not isinstance(it, dict) or sum(bool(it.get(k)) for k in ("caution", "part", "check")) != 1:
            raise SystemExit("--fix: each item names one caution, one part or one row of the geometry check.")
        if it.get("caution") and it["caution"] not in cautions:
            raise SystemExit(f"--fix: the trace has no caution {it['caution']}.")
        if it.get("check"):
            key, _, ref = str(it["check"]).partition(":")
            if not any(AF.check_id(r) == ref for r in found.get(key) or [] if isinstance(found.get(key), list)):
                raise SystemExit(f"--fix: the geometry check has no row {it['check']} (\"<list of cad_check.json>:<its name>\").")
        if it.get("part") and (it["part"] not in parts or not str(it.get("how") or "").strip()):
            raise SystemExit(f"--fix: {it['part']} is not a part of the trace, or the item does not say what to change (how).")


def drawn_at(p: Path, mdir: Path, model: str) -> None:
    note = mdir / model / "work" / "drawn_at.json"
    m = next((x for x in (design(p) or {}).get("modules") or [] if x.get("id") == RI.module_id(mdir)), None)
    if m and m.get("place") and note.parent.is_dir() and not note.exists():
        RI.write_json(note, {"place": m["place"], "size_m": m.get("size_m"), "time": RI.now(), "parts": {
            c["id"]: [c["at"]["x"], c["at"]["y"]] for c in m.get("components") or [] if c.get("id") and isinstance(c.get("at"), dict) and "x" in c["at"] and "y" in c["at"]}})


def cad(p: Path, a) -> int:
    model, rc = facts(p)["model"], 0
    if not getattr(a, "child", False):
        import system as SY
        SY.arm_pages(p, design(p) or {})
    side = fan_out(p, a, "cad", [m for m in pick(p, a.module) if not as_given(p, m, model)]) if not a.module else None
    if side is not None:
        return side
    for mdir in pick(p, a.module):
        st = module_state(mdir, model)
        if getattr(a, "confirm", False):
            rc |= confirm(p, "cad", mdir, a)
            continue
        given = as_given(p, mdir, model)
        if not given and st not in CAD_STATES and st not in ("old", "contaminated") and (getattr(a, "fix", None) or a.reply):
            if getattr(a, "fix", None):
                fix_check(mdir / model, a.fix)
            AF.reopen_cad(mdir / model, print)
            st = module_state(mdir, model)
        asked = bool(a.reply or getattr(a, "fix", None))
        again = bool(a.restart and a.module and not getattr(a, "child", False))
        if given and again:
            rc |= sim(p, a)
            continue
        if given or (st not in CAD_STATES and not again):
            if asked:
                rc |= 1
                print(f"{mdir.name}: nothing was changed. " + (
                    "Its CAD is given, not drawn in stage 2, so stage 2 takes no change for it: the CAD of a given device is corrected in the review "
                    f"of stage 3 (sim {RI.module_id(mdir)} --reply \"...\"); a finished model takes the words in a correction round (the same "
                    f"command) and values without a session (sim {RI.module_id(mdir)} --set FILE)." if given else f"The module is at {st}, where stage 2 takes no change."))
            elif given and st == "new":
                g = cad_gate(p, mdir, model, print)
                if g["verdict"] != "pass" and not cad_accepted(p, mdir):
                    rc |= 1
                    print(f"{mdir.name}: the CAD does not pass the gate before stage 3. Fix the CAD file (the gate runs again), or accept it as it is "
                          f"(cad {RI.module_id(mdir)} --confirm).")
                else:
                    print(f"{mdir.name}: the CAD is given and passes the gate; next: sim {RI.module_id(mdir)}")
            else:
                print(f"{mdir.name}: the CAD is {'given' if given else 'accepted'}; next: sim {RI.module_id(mdir)}")
            continue
        if getattr(a, "fix", None) and st != "chat0":
            rc |= 1
            print(f"{mdir.name}: nothing was changed. --fix is for a CAD that is drawn.")
            continue
        if st == "chat0" and not (a.reply or a.proceed or a.restart or getattr(a, "fix", None)):
            print(f"{mdir.name}: the CAD is ready. Ask for changes with --reply \"...\", fix chosen cautions or parts with "
                  "--fix <file>, or accept with --proceed.")
            continue
        before = None
        more = bool(st == "failed0" and a.retry and a.reply)  # the first drawing was stopped and goes on with what the person asks for
        acts = [what for said, what in ((getattr(a, "fix", None), "fix"), (a.reply, "reply"), (a.proceed, "accept")) if said] if st == "chat0" else ["reply"] * more
        was, t0 = seen(p, "cad", mdir) if acts else None, time.time()
        if getattr(a, "fix", None):
            fix_check(mdir / model, a.fix)
            try:
                before = {**RI.read_json(mdir / model / "work" / "cad_check.json"), "_version": RI.sha256(RI.revised_path(mdir / model))[:12]}
            except (OSError, ValueError):
                before = {}
        extra = ["--until", "cad", *(["--restart", "--yes", "--prepare"] if a.restart else
                                    person(a) if st == "chat0" else ["--prepare", *(["--retry"] if a.retry else []), *(["--reply", a.reply] if more else [])]),
                 *(["--photo-revise", "yes"] if given_cad(mdir) else [])]
        told = mdir / model / "work" / AF.ASKED
        if a.reply and told.parent.is_dir() and (asked_here := "\n\n".join(x for x in (AF.changed_words(mdir), asked_now(p, "cad", RI.module_id(mdir))) if x)):
            told.write_text(asked_here, encoding="utf-8")
        if st in ("new", "failed0"):  # drawn from the description as it is
            (mdir / "text" / AF.DESCRIBED).unlink(missing_ok=True)
        LIVE.say(f"Drawing the CAD of {RI.module_id(mdir)}", mdir)
        r = module_run(p, mdir, model, extra, a.lane)
        told.unlink(missing_ok=True)
        rc |= r
        AF.trace_finish(mdir / model)
        drawn_at(p, mdir, model)
        now, after = seen(p, "cad", mdir) if acts else None, module_state(mdir, model)
        for what in acts:
            if what == "accept":
                took = "applied" if after not in CAD_STATES else "failed"
            else:
                took = "failed" if r or after != "chat0" or session_failed(mdir / model, t0, ("round0",) if more else ("chat0",)) else "applied" if now != was else "no_change"
            if (what, took) == ("accept", "applied"):
                (mdir / "text" / AF.DESCRIBED).unlink(missing_ok=True)
            decide(p, "cad", RI.module_id(mdir), what, a, now, was, took, {"requirements": stands(p, RI.module_id(mdir))} if (what, took) == ("accept", "applied") else
                   last_words(mdir / model, t0) if took == "no_change" else None)
            if took != "applied":
                print(f"{mdir.name}: the {'acceptance' if what == 'accept' else 'change'} " + ("did not go through (see the log of the module)." if took == "failed" else
                                                                                     "ran and changed neither the CAD nor its record."))
                rc |= took == "failed"
        if a.proceed and st == "chat0" and module_state(mdir, model) != "chat0" and any((mdir / model / "logs").glob("reopen_f*.json")):
            if AF.carry_over(mdir / model, print) is False:
                AF.reset_sim(mdir / model, "before_fix", print)
        if before is not None:
            AF.fix_log(mdir / model, RI.read_json(Path(a.fix)).get("items") or [], before, who(a))
    return rc


def set_table(mdir: Path, model: str, a) -> Path:
    rows = []
    if getattr(a, "set", None):
        try:
            given = RI.read_json(Path(a.set)).get("values")
        except (OSError, ValueError, AttributeError) as e:
            raise SystemExit(f"--set: {a.set} cannot be read ({e}).") from None
        if not isinstance(given, list) or not given:
            raise SystemExit("--set: the file needs {\"values\": [{\"rule\": ..., \"joint\" | \"body\": ..., \"answer\": ...}]}.")
        for v in given:
            if not isinstance(v, dict) or not v.get("rule") or "answer" not in v:
                raise SystemExit("--set: each value names its rule and gives an answer (and the joint or the body the rule is about).")
            rows.append({"rule": v["rule"], **({"joints": [v["joint"]]} if v.get("joint") else {}), **({"bodies": [v["body"]]} if v.get("body") else {}),
                         "answer": v["answer"], "text": str(v.get("text") or ""), "answered_by": "unattended" if getattr(a, "by", None) else "person"})
    out = mdir / model / "logs" / f"set_{AF.stamp()}.json"
    RI.write_json(out, {"schema": AF.MEASURE_SCHEMA, "module": mdir.name, "source": f"values changed by {who(a)}" if rows else "built again, nothing changed",
                        "reopen": sorted({r["rule"] for r in rows}), "change": bool(rows), "answers": rows})
    return out


def sim(p: Path, a) -> int:
    model, rc = facts(p)["model"], 0
    side = fan_out(p, a, "sim", pick(p, a.module)) if not a.module else None
    if side is not None:
        return side
    for mdir in pick(p, a.module):
        st = module_state(mdir, model)
        if getattr(a, "confirm", False):
            rc |= confirm(p, "sim", mdir, a)
            continue
        if a.restart and a.module and not getattr(a, "child", False):
            if not given_cad(mdir) or revised(mdir, model):
                rc |= 1
                print(f"{mdir.name}: nothing was changed. Its CAD is made in stage 2, so the module starts over there (cad {RI.module_id(mdir)} --restart).")
                continue
            if (mdir / model).exists():
                old = mdir / "_old" / f"{model}_{AF.stamp()}"
                while old.exists():
                    old = old.with_name(old.name + "_")
                RI.move_aside(mdir / model, old)
                print(f"{mdir.name}: the module starts over from the CAD that was given; what was made is kept in {rel(p, old)}.")
            st = module_state(mdir, model)
        moved = extensions_moved(p, mdir / model) if st == "done" and not any(getattr(a, k, None) for k in ("set", "rebuild", "proceed", "submit")) else None
        if moved and (told := extension_words(*moved)) not in (a.reply or ""):
            rc |= sim(p, argparse.Namespace(**{**vars(a), "module": RI.module_id(mdir), "reply": "\n\n".join(x for x in (a.reply, told) if x)}))
            continue
        if st == "contaminated" and a.retry and (c := AF.flagged_correction(mdir / model)):
            was = seen(p, "sim", mdir)
            away = AF.take_back_correction(mdir / model, c, who(a))
            decide(p, "sim", RI.module_id(mdir), "take_back", a, seen(p, "sim", mdir), was, "applied", {"correction": c})
            print(f"{mdir.name}: the session of correction round {c} reached material outside its folder: that round is taken back (asked by "
                  f"{who(a)}), and the model stands as it was before it; what the round left is kept in {rel(p, away)}. The words can be sent "
                  f"again (sim {RI.module_id(mdir)} --reply \"...\").")
            continue
        if getattr(a, "set", None) or getattr(a, "rebuild", False):
            if st != "done":
                print(f"{mdir.name}: --set and --rebuild are for a finished model; this one is at: {st}.")
                rc |= 1
                continue
            was, rounds = seen(p, "sim", mdir), len(AF.measurements(mdir / model))
            r = module_run(p, mdir, model, ["--measure", str(set_table(mdir, model, a))], a.lane)
            if len(AF.measurements(mdir / model)) > rounds:
                built = not r and module_state(mdir, model) == "done"
                decide(p, "sim", RI.module_id(mdir), "set" if a.set else "rebuild", a, seen(p, "sim", mdir), was, "applied" if built else "failed")
                if not built:
                    print(f"{mdir.name}: the values went into the model but the package was not built again (logs\\build_result.json); the result "
                          f"from before is kept in {AF.measure_record(mdir / model)[-1].get('result_before')}. Run sim {RI.module_id(mdir)} to build it.")
                    r = 1
            rc |= r
            continue
        if st in CAD_STATES and (not given_cad(mdir) or revised(mdir, model)):
            print(f"{mdir.name}: accept the CAD first (cad {RI.module_id(mdir)} --proceed).")
            continue
        if given_cad(mdir) and st == "new":
            g = cad_gate(p, mdir, model, print)
            if g["verdict"] != "pass" and not cad_accepted(p, mdir):
                rc |= 1
                print(f"{mdir.name}: stage 3 waits: the CAD does not pass the gate ({'; '.join(g['reasons'][:3])}). Fix the CAD file, or accept it "
                      f"as it is (cad {RI.module_id(mdir)} --confirm).")
                continue
        if AF.model_ready(mdir / model, st) and not (a.reply or a.proceed):
            print(f"{mdir.name}: the model is ready to look at. Say what to fix with --reply \"...\", or finish with --proceed.")
            continue
        corr = bool(a.reply) and (st == "done" or st.startswith("chatc"))
        if corr and st == "done" and not (mdir / model / "logs" / "session.json").is_file():
            rc |= 1
            print(f"{mdir.name}: nothing was changed. The finished model keeps no record of its sessions (logs\\session.json), "
                  "so a correction round cannot go on from it.")
            continue
        acts = [what for said, what in ((getattr(a, "submit", False) and st.startswith("answer"), "submit"), (a.reply and (st == "chat2" or corr), "reply"),
                                        (a.proceed and AF.model_ready(mdir / model, st), "accept")) if said]
        was, t0 = seen(p, "sim", mdir) if acts else None, time.time()
        words = ["--correct", a.reply, *(["--note", a.note] if a.note else [])] if corr and st == "done" else person(a)
        LIVE.say(f"Making the simulation model of {RI.module_id(mdir)}", mdir)
        r = module_run(p, mdir, model, [*words, *(["--retry"] if a.retry else []), *(["--photo-revise", "no"] if st == "new" else [])], a.lane)
        rc |= r
        after, now = module_state(mdir, model), seen(p, "sim", mdir) if acts else None
        for what in acts:
            if what == "reply":
                ok = after == "done" or after.startswith("chatc") if corr else after == "chat2"
                moved = any(now.get(k) != was.get(k) for k in ("cad", "record", "draft", *(("model",) if after == "done" else ())))
                took = "failed" if r or not ok or session_failed(mdir / model, t0, ("chatc",) if corr else ("chat2",)) else "applied" if moved else "no_change"
            else:
                took = "applied" if not r and not after.startswith("failed") and (after == "done" if what == "accept" else after != st) else "failed"
            decide(p, "sim", RI.module_id(mdir), what, a, now, was, took,
                   {"requirements": stands(p, RI.module_id(mdir))} if (what, took) == ("accept", "applied") else
                   {**({"correction": AF.correction_open(mdir / model) or (AF.corrections(mdir / model) or [None])[-1]} if corr else {}),
                    **(last_words(mdir / model, t0) if took == "no_change" else {})})
            rc |= took == "failed"
        if after == "done":
            table = AF.record_table(mdir / model, who(a), print)
            if table:
                r = module_run(p, mdir, model, ["--measure", str(table)], a.lane)
                if not r and module_state(mdir, model) == "done":
                    AF.took_over(mdir / model, table, print)
                rc |= r
            rc |= apply_plan(p, mdir, model, a, print) == "failed"
        if step := None if rc else goes_on(st, after, a):
            rc |= sim(p, argparse.Namespace(**{**vars(a), "submit": step == "submit", "proceed": step == "proceed", "retry": False, "restart": False}))
    return rc


def goes_on(st: str, after: str, a) -> str | None:
    """What the page would press next for a module when no person is there: done now, the module does not wait until all the others are ready,
    and its session is still in the cache."""
    if after == st or not getattr(a, "child", False) or who(a) != UNATTENDED:
        return None
    return "submit" if after.startswith("answer") else "proceed" if after.startswith(("chat2", "chatc")) else None


def last_said(log: Path, n: int = 4) -> list:
    try:
        lines = [x.split(" ", 1)[-1] for x in log.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
    except OSError:
        return []
    return [x for x in lines if not x.startswith(("command:", "peak memory"))][-n:]


def module_status(p: Path, mdir: Path, model: str, info: dict) -> tuple[dict, dict | None]:
    md, mid = mdir / model, RI.module_id(mdir)
    st = module_state(mdir, model)
    L = md / "logs"
    given, waits = as_given(p, mdir, model), revisable(p, mdir, model)
    todo = None
    cs = "done" if given or st not in CAD_STATES else {"new": "idle", "failed0": "failed", "chat0": "waiting"}[st]
    if st in ("contaminated", "old"):
        cs = "failed"
    step = cad_of(mdir, model)
    sec, cost = spent(L, is_cad_tag)
    try:
        own = AF.session(md).get("cad_extensions")
    except (OSError, ValueError):
        own = None
    c = {"status": cs, "step": rel(p, step), "bom": rel(p, md / "bom.csv"), "trace": rel(p, md / "work" / "trace.json"), "check": rel(p, md / "work" / "cad_check.json"),
         "parts": rel(p, md / "work" / AF.PARTS), "fetched": rel(p, md / FETCHED),
         "review": rel(p, md / "round0" / "review" / "review.html"), "log": rel(p, L / "run.log"), "seconds": sec, "cost_usd": cost, "cost_unknown": unpriced(L, is_cad_tag),
         "agents": agents(L, is_cad_tag), **({"extensions": own} if own else {})}
    if cs == "failed":
        c["said"] = last_said(L / "run.log")
    try:
        marks = [x.get("status") or "unreviewed" for x in RI.read_json(md / "work" / "trace.json").get("cautions") or []] if c["trace"] else []
    except (OSError, ValueError, AttributeError):
        marks = []
    c["cautions"] = {k: marks.count(k) for k in ("unreviewed", "resolved", "needs_check")} if marks else None
    try:
        found = RI.read_json(md / "work" / "cad_check.json") if c["check"] else {}
    except (OSError, ValueError):
        found = {}
    left = [x for x in ("unreviewed", "needs_check") if marks.count(x)]
    c["criteria"] = {r["id"]: r["status"] for r in found.get("criteria") or [] if isinstance(r, dict)} or None
    c["verdict"] = verdict(bool(step and Path(step).exists()),
                           ["fail"] * len(found.get("problems") or []) + ["unknown"] * len(found.get("not_checked") or [])
                           + (["pass"] if c["check"] and not found.get("problems") else []) + ([] if c["check"] or given or waits else ["unknown"]),
                           [*(found.get("problems") or []), *(f"not checked: {x}" for x in found.get("not_checked") or []),
                            *(f"{marks.count(x)} cautions {'not looked at' if x == 'unreviewed' else 'that only the real device can settle'}" for x in left)])
    c["fix_log"] = rel(p, L / "fixes.json")
    dv, used = ver(mdir / "text" / RI.TEXT_FILE), ver(md / "input" / RI.TEXT_FILE)
    try:
        seen = RI.read_json(md / "work" / "cad_check_for.json").get("description")
    except (OSError, ValueError, AttributeError):
        seen = None
    c |= {"version": ver(step) if step else None, "from": {"concept": used, **({"checked_for": seen} if seen and seen != used else {})},
          "stale": bool(dv and used and dv != used and seen != dv)}
    c["gate"] = None
    if given or waits:
        try:
            g = RI.read_json(md / "work" / GATE)
        except (OSError, ValueError):
            g = {}
        if g.get("cad") and g["cad"] == c["version"]:
            ok = g.get("verdict") == "pass" or cad_accepted(p, mdir)
            c["gate"] = {"verdict": g.get("verdict"), "reviewed": bool(g.get("reviewed")), "accepted": bool(ok and g.get("verdict") != "pass"),
                         "file": rel(p, md / "work" / GATE), "review": g.get("review")}
            if not ok:
                cs = c["status"] = "waiting"
                todo = {"kind": "checks", "stage": "cad", "module": mid, "failed": g.get("reasons") or [],
                        "text": f"The CAD of {mid} did not pass the gate before stage 3: " + "; ".join(g.get("reasons") or [])[:600]
                        + ". Fix the CAD file (the gate runs again), " + (f"have it revised from {evidence_words(mdir)} (cad {mid}), " if waits else "")
                        + f"or accept it as it is (cad {mid} --confirm).",
                        "files": {"check": c["check"], "gate": c["gate"]["file"], "review": g.get("review"), "step": c["step"]}}
    c["revise"] = {"photos": [rel(p, q) for q in RI.pictures(mdir)], "video": bool(AF.project_video(mdir))} if waits or revised(mdir, model) else None
    if waits and not todo:
        todo = {"kind": "revise", "stage": "cad", "module": mid,
                "text": f"The CAD of {mid} came as a file. Have it revised from {evidence_words(mdir)} (cad {mid}), or take it as it is (cad {mid} --confirm).",
                "files": {"step": c["step"], "photos": c["revise"]["photos"]}}
    if cs == "waiting" and not todo:
        todo = {"kind": "proceed", "stage": "cad", "module": mid, "text": "Look at the CAD; fix chosen cautions or parts (--fix), ask for a change (--reply) or accept it (--proceed).",
                "files": {"review": c["review"], "step": c["step"]}}
    c["stopped"] = AF.at_limit(md) if st == "failed0" else None
    if c["stopped"]:
        hit = (AF.usage_limit(L, is_cad_tag) or {}) if c["stopped"] == "usage" else {}
        todo = {"kind": "resume", "stage": "cad", "module": mid, "limit": c["stopped"], **hit,
                "text": f"The CAD session of {mid} {AF.limit_text(c['stopped'])}{AF.resets_text(hit)} before the CAD was finished. What it made is kept. "
                        "Go on with the same session (--retry)" + (" after the reset" if c["stopped"] == "usage" else "") + ", or start the module over (--restart)?",
                "files": {"log": c["log"]}}
    ready = RI.ready_dirs(md) if md.exists() else []
    t = ready[-1] if ready else None
    built = None
    if st == "build":
        try:
            built = RI.read_json(L / "build_result.json")
            built = bool(built.get("ok") or built.get("package_written"))
        except (OSError, ValueError, AttributeError):
            built = None
    if cs != "done" or st == "prep1":
        ss = "idle"
    elif st == "done":
        ss = "done"
    elif built is False:
        ss = "failed"
    elif st.startswith("answer"):
        ss = "waiting"
    elif AF.model_ready(md, st):
        ss = "waiting"
    elif st.startswith("failed") or st in ("contaminated", "old"):
        ss = "failed"
    else:
        ss = "idle"
    pages = sorted(md.glob("round*/review/review.html"), key=lambda f: f.stat().st_mtime) if md.exists() else []
    pkg = md / "result" / "package"
    sec, cost = spent(L, lambda tag: not is_cad_tag(tag))
    s = {"status": ss, "round": t, "kinematics": rel(p, md / f"round{t}" / "kinematics.json") if t else None,
         "dynamics": rel(p, md / f"round{t}" / "dynamics.json") if t else None,
         "review": rel(p, pkg / "review" / "review.html") or (rel(p, pages[-1]) if pages else None),
         "package": rel(p, pkg), "report": rel(p, pkg / "report.json"), "video": rel(p, md / "result" / "isaac" / "motion.mp4"),
         "record": rel(p, md / "result" / "review_record.json"),
         "log": rel(p, L / "run.log"), "seconds": sec, "cost_usd": cost, "cost_unknown": unpriced(L, lambda tag: not is_cad_tag(tag)),
         "agents": agents(L, lambda tag: not is_cad_tag(tag))}
    if ss == "failed":
        s["said"] = last_said(L / "run.log")
    try:
        bound = str(RI.read_json(md / "result" / "contract.json").get("step_sha256") or "")[:12] or None
    except (OSError, ValueError, AttributeError):
        bound = None
    s |= {"version": model_version(md) if st == "done" else None, "from": {"cad": bound},
          "stale": bool(bound and c["version"] and bound != c["version"])}
    if st == "done" and extensions_moved(p, md):
        s["extension_stale"] = True  # the model itself stands, and so does its acceptance
    s |= {"open": rel(p, md / "result" / "open_values.json"), "never_asked": rel(p, md / "result" / "never_asked.json"),
          "deferred": rel(p, md / f"round{t}" / "deferred.json") if t else None}
    try:
        rep, opened = RI.read_json(pkg / "report.json") if s["report"] else {}, RI.read_json(md / "result" / "open_values.json") if s["open"] else {}
        sent = (RI.read_json(md / "result" / "review_record.json").get("submitted") or []) if s["record"] else []
    except (OSError, ValueError, AttributeError):
        rep, opened, sent = {}, {}, []
    counts, stand = opened.get("counts") or {}, sorted({x.get("by") for x in sent if x.get("by") not in (None, "person")})
    try:
        took = RI.read_json(md / "work" / AF.CARRIED)
        took = took if took.get("step_after") == bound and (took.get("joints") or took.get("spaces") or took.get("unknown")) else {}
    except (OSError, ValueError, AttributeError):
        took = {}
    s["carried_over"] = rel(p, md / "work" / AF.CARRIED) if took else None
    s["verdict"] = verdict(st == "done", ["pass"] * (rep.get("checks_passed") is True) + ["fail"] * len(rep.get("checks_failed") or []),
                           [*(f"check failed: {x}" for x in rep.get("checks_failed") or []),
                            *([f"{sum(counts.values())} values no person confirmed (" + ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in counts.items()) + ")"]
                              if counts else []),
                            *([f"the answers were sent by {', '.join(stand)} in the person's place: no person looked at them"] if stand else []),
                            *([f"the CAD was fixed after this model was made ({len(took.get('parts') or [])} parts changed): {len(took.get('joints') or [])} joints and "
                               f"{len(took.get('spaces') or [])} spaces sit on them and keep the numbers they had" if not took.get("unknown") else
                               "the CAD was fixed after this model was made, and what changed could not be compared"] if took else []),
                            *(["not run in Isaac Sim"] if st == "done" and not rep.get("isaac_runtime_tested") else [])])
    if ss == "waiting" and st.startswith("answer"):
        k = st[6:]
        todo = {"kind": "answers", "stage": "sim", "module": mid,
                "text": "Look at the proposed answers on the review page, change what is wrong and fill what is empty, then submit (sim --submit).",
                "files": {"kinematics": rel(p, md / f"round{k}" / "kinematics.json"), "dynamics": rel(p, md / f"round{k}" / "dynamics.json"),
                          "review": rel(p, md / f"round{k}" / "review" / "review.html")}}
    elif ss == "waiting":
        todo = {"kind": "proceed", "stage": "sim", "module": mid, "text": "Look at the model; say what to fix (--reply) or finish (--proceed).",
                "files": {"review": s["review"]}}
    elif st == "contaminated" and (cr := AF.flagged_correction(md)):
        todo = {"kind": "takeback", "stage": "sim", "module": mid, "round": cr,
                "text": f"The session of correction round {cr} of {mid} reached material outside its folder, so the model went no further. Take "
                        f"that round back: the model stands as it was before it, and the words can be sent again (sim {mid} --retry); or start "
                        f"the model over (sim {mid} --restart).", "files": {"flag": rel(p, md / "logs" / "CONTAMINATED.json")}}
    elif ss == "failed" and (hit := AF.usage_limit(L, lambda tag: not is_cad_tag(tag))):
        todo = {"kind": "resume", "stage": "sim", "module": mid, **hit, "text": f"The session of the model of {mid} {AF.limit_text('usage')}{AF.resets_text(hit)}. "
                "What it made is kept. Go on (--retry) after the reset.", "files": {"log": s["log"]}}
    row = {"id": mid, "name": mdir.name.split("_", 1)[-1], "kind": info.get("kind", "new"), "needs_cad": True,
           "role": info.get("role") or "process", "static": AF.is_static(mdir, md),
           "folder": rel(p, mdir), "description": rel(p, mdir / "text" / RI.TEXT_FILE), "description_version": dv,
           "state": st, "cad": c, "sim": s}
    return row, todo


def rollup(rows: list[dict], key: str) -> dict:
    parts = [r[key] for r in rows if r[key]]
    states, costs = [x["status"] for x in parts], [x["cost_usd"] for x in parts if x["cost_usd"] is not None]
    status = next((s for s in ("running", "failed", "waiting") if s in states), "done" if states and all(s == "done" for s in states) else "idle")
    vs = [(r["id"], r[key]["verdict"]) for r in rows if r[key] and r[key].get("verdict")]
    return {"status": status, "seconds": round(sum(x["seconds"] or 0 for x in parts), 1), "cost_usd": round(sum(costs), 4) if costs else None,
            "cost_unknown": sorted({m for x in parts for m in x.get("cost_unknown") or []}),
            "verdict": {"made": bool(vs) and all(v["made"] for _, v in vs), "verified": bool(vs) and all(v["verified"] for _, v in vs),
                        "checks": {k: sum(v["checks"][k] for _, v in vs) for k in ("pass", "fail", "unknown")},
                        "open": [f"{i}: {x}" for i, v in vs for x in v["open"]]}}


def verified(p: Path) -> str | None:
    try:
        return (RI.read_json(p / "system" / "verification.json").get("of") or {}).get("system")
    except (OSError, ValueError, AttributeError):
        return None


def found_problems(p: Path, said: list) -> dict:
    found = RI.read_json(p / "system" / "verification.json").get("problems") or []
    keys, sent = {q.get("key") for q in found}, {}
    for x in said:
        for key in keys & set(str(x.get("problem") or "").split("+")):
            sent.setdefault(key, []).append({k: x.get(k) for k in ("time", "by", "stage", "module", "action", "result", "from", "of")})
    return {"count": len(found), "fail": sum(q.get("severity") == "fail" for q in found),
            "back_to": sorted({" ".join(str(b[k]) for k in ("stage", "module") if b.get(k)) for b in ((q.get("back_to") or {}) for q in found) if b.get("stage")}),
            "sent": sent}


def is_received(p: Path) -> bool:
    """A project that came in a .shape file is for looking only: its files can hold code, and words for the agents, of whoever sent it."""
    return (p / "received.json").is_file()


def is_example(p: Path) -> bool:
    return p.resolve() == (REPO / "projects" / "example").resolve()


def as_shipped(p: Path, doc: dict) -> dict | None:
    """The record the example came with, while nothing in it was made again; None when something was."""
    def work(x):
        st = x["stages"]
        return (x["input"]["version"], st["concept"]["version"], st["system"]["version"], st["system"]["stale"], st["system"]["isaac"]["status"],
                st["system"]["isaac"]["version"], [(m["id"], *((m.get(k) or {}).get("version") for k in ("cad", "sim"))) for m in x["modules"]], x["decisions"])
    try:
        kept = RI.read_json(p / "project.json")
        return kept if work(kept) == work(doc) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def status(p: Path) -> dict:
    f = facts(p)
    if is_received(p):
        return f
    model = f["model"]
    d = design(p)
    cst = concept_state(p)
    md = p / "concept"
    todos = []
    sec, cost = spent(md / "logs", lambda tag: True)
    skipped = f.get("entry") != "workflow" and not plans(f)
    c = {"status": "done" if skipped else {"new": "idle", "ready": "waiting", "done": "done", "failed": "failed"}[cst],
         "design": rel(p, md / "design.json"), "system": rel(p, md / "system.md"), "log": rel(p, md / "logs" / "run.log"),
         "fetched": rel(p, md / FETCHED),
         "seconds": sec, "cost_usd": cost, "cost_unknown": unpriced(md / "logs", lambda tag: True), "agents": agents(md / "logs", lambda tag: True), **({"skipped": True} if skipped else {})}
    iv, used = given(p / "input"), given(md / "input")
    c |= {"version": ver(md / "design.json"), "from": {"input": used}, "stale": bool(iv and used and iv != used)}
    marks = {}
    for x in (d or {}).get("checks") or []:  # what is said of several requirements counts once
        if isinstance(x, dict):
            marks.setdefault((x.get("status"), x.get("reason")), x)
    marks = list(marks.values())
    c["verdict"] = verdict(bool(d) and cst in ("ready", "done"), [x.get("status") for x in marks],
                           [f"{x.get('id')} ({x.get('kind') or 'check'}, {x.get('status')}): {str(x.get('reason'))[:200]}" for x in marks if x.get("status") != "pass"], sum(bool(x.get("released")) for x in marks))
    if c["status"] == "waiting":
        asks, none = bool(d and d.get("status") == "questions"), bool(d and d.get("status") == "infeasible")
        c["infeasible"] = d.get("infeasible") if none else None
        if asks and d.get("unlisted_robots"):
            c["unlisted_robots"] = d["unlisted_robots"]
        auto = plan_auto(md) if plans(f) and not (asks or none) else None
        todos.append({"kind": "reply" if asks or none else "proceed", "stage": "concept", "module": None,
                      "text": "; ".join(f"{q.get('id')}: {q.get('text')}" for q in d["questions"]) if asks else
                      f"No design is proposed: {d.get('infeasible')} Change the request (--reply)." if none else
                      "Every model is finished, and the flow had the motion steps the plan gave "
                      + ", ".join(str(x.get("module")) for x in auto.get("refused") or []) + " written again from the joints of the models (they had not "
                      "fitted; nobody replied). Read the plan; accept it (--proceed) or ask for a change (--reply)." if auto else
                      "Read the concept; ask for a change (--reply) or accept it (--proceed).",
                      "files": {"system": c["system"], "design": c["design"]}, **({"plan_again": True} if auto else {})})
    if c["status"] == "failed" and (hit := AF.usage_limit(md / "logs")):
        todos.append({"kind": "resume", "stage": "concept", "module": None, **hit, "text": f"The session of the concept {AF.limit_text('usage')}{AF.resets_text(hit)}. "
                      "Run it again (--retry) after the reset.", "files": {"log": c["log"]}})
    by_id = {m["id"]: m for m in (d or {}).get("modules") or []}
    rows = []
    for mdir in modules(p):
        row, todo = module_status(p, mdir, model, by_id.get(RI.module_id(mdir), {}))
        rows.append(row)
        if todo and (c["status"] == "done" or (plans(f) and todo["stage"] == "cad")):
            todos.append(todo)
    for name, old in set_aside(p, model).items() if c["status"] == "done" else ():
        mid = RI.module_id(p / "modules" / name)
        todos.append({"kind": "keep", "stage": "cad", "module": mid,
                      "text": f"The acceptance of stage 1 moved the CAD of {mid} aside because its description changed ({rel(p, old)}). Keep it: it "
                              f"comes back as it was and is checked against the concept as it is now (concept --keep {mid}); or design it anew (cad {mid}).",
                      "files": {}})
    listed = {r["id"] for r in rows}
    for m in (d or {}).get("modules") or []:
        if m["id"] not in listed:
            rows.append({"id": m["id"], "name": m["name"], "kind": m["kind"], "needs_cad": bool(m.get("needs_cad")),
                         "role": m.get("role") or "process", "static": False, "folder": None, "description": rel(p, md / "descriptions" / f"{m['id']}_{m['name']}.txt"),
                         "description_version": None, "state": None, "cad": None, "sim": None})
    rows.sort(key=lambda r: r["id"])
    said = decision_rows(p)
    for r in rows if c["status"] == "done" else []:
        mdir = p / r["folder"] if r.get("folder") else None
        for key in ("cad", "sim") if mdir else ():
            x = r[key] or {}
            acc = standing(said, key, r["id"], x.get("version"), bool(x.get("stale")) if key == "sim" else False) if x.get("status") == "done" else None
            x["accepted"] = {k: acc[k] for k in ("by", "time", "current")} if acc else None
            if not acc or not acc["requirements"]:
                continue
            moved = sorted(i for i, h in stands(p, r["id"]).items() if acc["requirements"].get(i) != h) if acc["current"] else []
            note = None
            if key == "sim" and not acc["current"]:
                try:
                    over = next((RI.read_json(f).get("taken_over") or {} for f in sorted((mdir / model / "logs").glob("reopen_f*.json"), reverse=True)), {})
                except (OSError, ValueError):
                    over = {}
                note = "the model changed after it was accepted" + (f" (taken over from the fixed CAD: {'; '.join(over['took'][:4])})" if over.get("took") else "") \
                    + (f"; not taken over, to be settled by the person: {'; '.join(over['left'][:4])}" if over.get("left") else "")
            elif key == "cad" and not acc["current"]:
                note = "the CAD changed after it was accepted"
            elif moved:
                note = f"what counts as met changed for {', '.join(moved[:8])} after it was accepted"
            if note:
                x["accepted"]["note"] = note
                todos.append({"kind": "review", "stage": key, "module": r["id"],
                              "text": f"Look at the {'CAD' if key == 'cad' else 'model'} of {r['id']} again: {note}. Accept it as it is "
                                      f"({key} {r['id']} --confirm)" + (", change a value (sim --set)" if key == "sim" else "") + " or ask for a change (--reply).",
                              "files": {"review": x.get("review")}})
    if c["status"] == "done" and d:
        if not is_example(p):  # the example stays as it came
            REQ.ledger(p, d, REQ.records(p, {"model": model, "modules": rows}))
        todos += REQ.todos(p)
    left = plan_left(p, model) if c["status"] == "done" else {"refused": [], "waiting": []}
    for x in [x for x in left["refused"] if x.get("again")]:
        todos.append({"kind": "again", "stage": "sim", "module": x["module"], "plan": [x["module"]],
                      "text": f"The motion steps the plan gave {x['module']} are not in its model: {x['why']} (sim {x['module']}).", "files": {}})
    if refused := [x for x in left["refused"] if not x.get("again")]:
        ids = [x["module"] for x in refused]
        todos.append({"kind": "review", "stage": "concept", "module": None, "plan": ids,
                      "text": f"The motion steps the plan gave {', '.join(ids)} did not fit the finished model and are not in it ("
                              + "; ".join(f"{x['module']}: {x['why']}" for x in refused[:6]) + "). The plan named those joints "
                              "before the models existed. Reply to the plan: it then reads the joints of the models and writes the steps for them "
                              f"(concept --reply), or set the steps of a module yourself (sim {ids[0]} --set)."
                              + (f" Not finished yet, their steps are tried when they are: {', '.join(left['waiting'])}." if left["waiting"] else ""),
                      "files": {}})
    scene = p / "system" / "scene.json"
    try:
        sc = RI.read_json(scene)
    except (OSError, ValueError):
        sc = {}
    draft, made = bool(sc.get("draft")), sc.get("from")
    of_now = system_from(c, rows, p) if made else {}
    if made and is_example(p):  # the example shows a finished run: newer tools do not put it out of date
        of_now["tools"] = made.get("tools")
    system = {"status": "done" if scene.exists() and not draft else "idle", "scene": rel(p, scene),
              "stale_why": [k for k in ("concept", "cad", "sim", "tools", "motion") if made and made.get(k) != of_now.get(k)],
              "workflow": None if draft else rel(p, p / "system" / "workflow.json"),
              "video": rel(p, p / "system" / "isaac" / "workflow.mp4"), "assets": None if draft else rel(p, p / "system" / "assets.zip"),
              "verification": None if draft else rel(p, p / "system" / "verification.json"),
              "version": sc.get("version"), "from": made or {}, "stale": bool(made) and made != of_now,
              "scenarios": [{"tag": f.stem, "workflow": rel(p, f)} for f in sorted((p / "system" / "scenarios").glob("*.json"))]}
    system["isaac"] = isaac_state(p, system["version"])
    marks = [x for x in sc.get("checks") or [] if isinstance(x, dict)]
    try:
        wf = RI.read_json(p / "system" / "workflow.json") if system["workflow"] else {}
    except (OSError, ValueError):
        wf = {}
    gone, late = wf.get("missing") or [], [e for e in wf.get("end_state") or [] if not e.get("ok")]
    system["verdict"] = verdict(system["status"] == "done", [x.get("status") for x in marks],
                                [*(f"{x.get('id')} ({x.get('status')}): {str(x.get('reason'))[:200]}" for x in marks if x.get("status") != "pass"),
                                 *([f"{len(gone)} rows of the workflow are not shown: nothing in the assets carries them out"] if gone else []),
                                 *([f"{len(late)} items do not end where the batch says"] if late else []),
                                 *(["the motion was replayed from the joints; contact, force and timing were not run in Isaac Sim"]
                                   if system["isaac"]["status"] != "done" else [])], sum(bool(x.get("released")) for x in marks))
    bad = [x.get("id") for x in marks if x.get("status") == "fail"]
    if system["status"] == "done" and not system["stale"] and c["status"] == "done" and (bad or gone or late):
        todos.append({"kind": "checks", "stage": "system", "module": None, "failed": bad,
                      "text": f"{len(bad)} checks of the system failed" + (f", {len(gone)} rows of the workflow are not shown" if gone else "")
                      + (f", {len(late)} items do not end where they should" if late else "") + ": look at them before the assets are used.",
                      "files": {"scene": system["scene"], "workflow": system["workflow"]}})
    if system["status"] == "done" and not system["stale"] and c["status"] == "done" and (system["isaac"]["status"] == "idle" or system["isaac"]["stale"]):
        todos.append({"kind": "isaac", "stage": "system", "module": None,
                      "text": ("The result of Isaac Sim was made from another version of the assets and does not count for them. "
                               if system["isaac"]["stale"] and system["isaac"]["status"] in ("done", "failed") else
                               "The assets are made. ") + "Test them in Isaac Sim (isaac --yes), or keep the assets only (isaac --no).",
                      "files": {"assets": system["assets"], "scene": system["scene"]}})
    running = f.get("running")
    if running and not pid_alive(running.get("pid")):
        running = None
    if running:
        try:
            running = {**running, "paused": RI.read_json(p / RI.PAUSE_FILE)}
        except (OSError, ValueError):
            running = {**running, "paused": None}
    entry = f.get("entry", "workflow")
    doc = {"schema": SCHEMA, "name": f["name"], **({"title": f["title"]} if f.get("title") else {}), "model": model, "entry": entry, "created": f.get("created"),
           "goal": f.get("goal") or ("twin" if entry in ("cad", "photos") else "build"), "web": f.get("web") is not False,
           "updated": RI.now(), "code": f.get("code"),
           "input": {"workflow": rel(p, p / "input" / "workflow.md"), "version": iv,
                     "files": sorted(rel(p, q) for q in (p / "input" / "files").glob("*")) if (p / "input" / "files").is_dir() else [],
                     "video": video_state(p)},
           "stages": {"concept": c,
                      "cad": rollup(rows, "cad"), "sim": rollup(rows, "sim"), "system": system},
           "modules": rows, "todo": todos[0] if todos else None, "todos": todos, "running": running, "decisions": decisions(p)}
    if own := extension_states(p, system["version"]):
        doc["extensions"] = own
    if d and d.get("requirements") and c["status"] != "idle":
        try:
            import system as SY
            doc["requirements"] = SY.requirement_states(p, d, doc)
            c["selection"] = SY.selection_state(p, d, c["version"])
            doc["requirements"]["links"] = SY.write_links(p, d, doc)
        except Exception as e:  # noqa: BLE001
            doc["requirements"] = {"file": None, "rows": [], "error": f"{type(e).__name__}: {e}"}
    if (system["status"] == "done" and not system["stale"] and not running and d and not d.get("requirements")
            and verified(p) != system["version"]):
        try:
            import system as SY
            SY.verification(p, d, doc, RI.read_json(p / "system" / "scene.json").get("checks") or [],
                            RI.read_json(p / "system" / "workflow.json").get("steps") or [], system["version"])
        except Exception:  # noqa: BLE001
            pass
        system["verification"] = rel(p, p / "system" / "verification.json")
    if system["verification"] and doc.get("requirements", {}).get("error") is None:
        try:
            system["problems"] = found_problems(p, said)
        except (OSError, ValueError):
            pass
    if running:
        key, mid = running.get("stage"), str(running.get("module") or "").split("_")[0].upper()
        stage = doc["stages"].get(key)
        if stage:
            stage["status"] = "running"
        now = [r for r in rows if r.get(key) and (r["id"].upper() == mid or (not mid and r[key]["status"] == "idle"))] if key in ("cad", "sim") else []
        if now:
            now[0][key]["status"] = "running"
    if is_example(p) and not running and (kept := as_shipped(p, doc)):
        return kept
    save(p, doc)
    return doc


def video_state(p: Path) -> dict | None:
    fr = VIDEO.read(p / "input" / "video")
    if not fr:
        return None
    return {"file": rel(p, p / "input" / "files" / str(fr.get("video") or "")), "frames": rel(p, p / "input" / "video" / "frames.json"),
            "count": len(fr.get("frames") or []), "sheets": len(fr.get("sheets") or []), "note": fr.get("note")}


def pid_alive(pid) -> bool:
    if not pid:
        return False
    try:
        import psutil
        return psutil.pid_exists(int(pid))
    except Exception:
        return False


def show(doc: dict) -> None:
    st = doc["stages"]
    print(f"{doc['name']} ({doc['model']}): concept {st['concept']['status']} | cad {st['cad']['status']} | "
          f"sim {st['sim']['status']} | system {st['system']['status']}")
    if (doc.get("running") or {}).get("paused"):
        print(f"  paused (asked {doc['running']['paused'].get('asked')}): go on with resume")
    if plans(doc) and st["concept"]["status"] == "idle":
        waits = [t["module"] for t in doc.get("todos") or [] if t.get("kind") == "revise"]
        print("  next: " + (f"cad (the CAD of {', '.join(waits)} waits to be revised from its photos or the video, or taken as it is), then " if waits else "")
              + "concept (the plan of the existing device: its workflow, operations and motion steps from the CAD, the video and the description)")
    for m in doc["modules"]:
        if m["cad"]:
            print(f"  {m['id']} {m['name']:<24} cad {m['cad']['status']:<8} sim {m['sim']['status']:<8} ({m['state']})")
        else:
            print(f"  {m['id']} {m['name']:<24} {m['kind']}, no CAD")
    if st["system"]["status"] == "done" and st["system"]["stale"]:
        print(f"  system: out of date ({stale_words(st['system'])}). Its checks, its verification and any result of Isaac Sim "
              "do not count for what is there now. Run: system")
    for t in doc["todos"]:
        print(f"  to do [{t['stage']}{' ' + t['module'] if t['module'] else ''}]: {t['text']}")


STALE = {"concept": "the concept", "cad": "a CAD", "sim": "a model", "tools": "the tools that make and judge the system",
         "motion": "the design's motion script"}


def stale_words(system: dict) -> str:
    return "changed since it was made: " + ", ".join(STALE[k] for k in system.get("stale_why") or []) if system.get("stale_why") else "made from an earlier state"


def word(*parts) -> str | None:
    parts = [str(x) for x in parts if x]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:12] if parts else None


def ver(*files) -> str | None:
    found = [Path(f) for f in files if f and Path(f).is_file()]
    if len(found) == 1:
        return RI.sha256(found[0])[:12]
    return word(*[f"{f.name}:{RI.sha256(f)}" for f in found])


def attached(folder: Path) -> list[Path]:
    return sorted(q for q in (folder / "files").rglob("*") if q.is_file()) if (folder / "files").is_dir() else []


def given(folder: Path) -> str | None:
    return ver(folder / "workflow.md", *attached(folder))


def system_from(c: dict, rows: list[dict], p: Path | None = None) -> dict:
    import motion as MOTION
    import system as SY
    script = MOTION.active(p) if p else None
    return {"concept": c.get("version"),
            **{k: word(*[f"{r['id']}:{r[k]['version']}" for r in rows if (r.get(k) or {}).get("version")]) for k in ("cad", "sim")},
            "tools": SY.tools_version(robots=ROBOTS), **({"motion": script} if script else {})}


def isaac_state(p: Path, version: str | None) -> dict:
    home = p / "system" / "isaac"
    try:
        s = RI.read_json(home / "state.json")
    except (OSError, ValueError):
        s = {}
    st, note = ("declined" if s.get("answer") == "no" else s.get("status") or "idle"), s.get("note")
    if st == "running" and not pid_alive(s.get("pid")):
        st, note = "failed", "the run stopped without a result (system/isaac/runner.log)"
    made = (s.get("from") or {}).get("system")
    ran = st in ("done", "failed") and s.get("answer") == "yes"
    old = p / ISAAC_OLD
    return {"status": st, "video": rel(p, home / "workflow.mp4"), "report": rel(p, home / "report.json"), "note": note,
            "version": ver(home / "report.json"), "from": {"system": made}, "diagnosis": DG.state(p),
            "stale": bool(version and ((made and made != version) or (ran and not made))),
            "earlier": [rel(p, x) for x in sorted(old.iterdir(), key=lambda x: x.stat().st_mtime)] if old.is_dir() else [],
            **({"toolfix": TF.state(p)} if TF.enabled() or (p / TF.HOME).is_dir() else {})}


def rigid_versions(p: Path, version: str | None) -> dict:
    return {"system": version, "isaac": ver(p / "system" / "isaac" / "report.json")}


def extension_state(p: Path, x: dict) -> dict:
    try:
        return RI.read_json(p / "system" / x["id"] / "state.json")
    except (OSError, ValueError):
        return {}


def extension_states(p: Path, version: str | None) -> list:
    """The extensions that are on, and what their last run made: out of date when the system, the Isaac Sim result or the extension changed since."""
    out = []
    for x in EXT.active(p):
        if x["stages"] == ["cad"]:  # it gives the agent a tool, and runs nothing of its own
            continue
        s = extension_state(p, x)
        st, note, of, plan = s.get("status") or "idle", s.get("note") or None, s.get("of") or {}, s.get("plan") or {}
        if st == "running" and not pid_alive(s.get("pid")):
            st, note = "failed", "the run stopped without a result"
        why = [k for k, v in rigid_versions(p, version).items() if (k in of or k == "system") and of.get(k) != v] \
            + ["extension"] * (s.get("extension") not in (None, x["version"])) if st in ("done", "failed") else []
        report = rel(p, p / s["report"]) if st == "done" and s.get("report") else None
        videos = [f for f in s.get("videos") or [] if (p / f).is_file()] if report else []
        out.append({"id": x["id"], "name": x["name"], "status": st, "stale": bool(why), **({"stale_why": why} if why else {}), "note": note,
                    "report": report, "video": videos[0] if videos else None, **({"videos": videos} if len(videos) > 1 else {}),
                    **({"open": plan["open"]} if plan.get("open") else {}), **({"plan": plan["file"]} if "system" in x["stages"] and plan.get("file") else {})})
    return out


def extension_plan(p: Path, x: dict, model: str, words: str | None, was: dict, version: str, say) -> tuple[dict, dict]:
    """The plan of an extension, as the extension checked it, and what the project keeps of it. An agent writes it, once for each version of the
    system and again when the person asks for a change. Without an agent the extension plans what it finds by itself."""
    home, there = p / "system" / x["id"], bool(was.get("file")) and (p / was["file"]).is_file()

    def plan(*answer) -> dict:
        return EXT.call(x, "plan", p, *answer, say=say)

    def kept(r: dict, **more) -> tuple[dict, dict]:
        return r, {"file": r.get("plan") or was.get("file"), "open": [str(t) for t in r.get("open") or []], **more}
    if "system" not in x["stages"] or (was.get("system") == version and not words and (there or not was.get("file"))):
        return kept(plan(), **{k: v for k, v in was.items() if k == "system"})
    told = EXT.call(x, "prompt", p, "--stage", "system")
    text, why, r, said = str(told.get("text") or "").strip(), None if told["ok"] else told["why"], None, ""
    if text and words:
        text += f"\n\nThe person asks: {words}" + (f"\nThe plan as it stands is {was['file']}. Answer with the whole plan, changed as asked." if there else "")
    for _ in range(2 if text and told["ok"] else 0):
        n = len(list(home.glob("session_*.json"))) + 1
        print(f"{x['name']}: a new {model} session plans what is computed (at most {DG.CAP_USD:g} USD)")
        with LIVE.doing(f"{x['name']}: an agent plans what to simulate", p):
            try:
                answer, cost, why = DG.ask(p, model, text + said, home / f"session_{n}.json")
            except SystemExit as e:  # the usage limit
                answer, cost, why = None, None, str(e)
        RI.write_json(home / f"session_{n}.json", {"time": RI.now(), "model": RI.MODELS.get(model), "cost_usd": cost, "error": why, "prompt": text + said, "answer": answer})
        if not answer:
            why = why or "it gave no answer"
            break
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "answer.txt"
            f.write_text(answer, encoding="utf-8")
            got = plan("--answer", str(f))
        r, why = (got, None) if got["ok"] else (r and plan(), got["why"])
        if not (left := got.get("open") if got["ok"] else [why]):
            break
        said = f"\n\nYour answer before this one:\n{answer}\n\nWhat is wrong with it or still open:\n" + "\n".join(f"- {t}" for t in left) \
            + "\nAnswer with the whole plan again, with that mended."
    if r or (told["ok"] and not text):
        return kept(r or plan(), system=version)
    if words:
        raise SystemExit(f"{x['name']}: nothing changed because no agent planned the simulation ({why}).")
    return kept(plan(), note=f"No agent planned the simulation ({why}). The extension uses " + ("the existing plan and what it detects automatically." if there
                       else "only what it detects automatically."))


def extension(p: Path, a) -> int:
    x = next((x for x in EXT.active(p) if x["id"] == a.module), None)
    if not x:
        raise SystemExit(f"The extension {a.module or '(none named)'} is not on in this project. On: {', '.join(EXT.on(p)) or 'none'}. "
                         f"Installed: {', '.join(x['id'] for x in EXT.listed()[0]) or 'none'}.")
    if a.action not in ("plan", "run"):
        raise SystemExit("extension <id> plan: what it would compute; extension <id> run: compute it.")
    st = status(p)["stages"]["system"]
    if st["status"] != "done" or st["stale"]:
        raise SystemExit("This extension needs a completed system. The system " + (f"is out of date ({stale_words(st)})" if st["stale"] else "has not been built yet")
                         + ". Run: system")
    home, was, told = p / "system" / x["id"], extension_state(p, x), [0.0]
    now = {"of": rigid_versions(p, st["version"]), "extension": x["version"], "plan": was.get("plan") or {}}
    home.mkdir(parents=True, exist_ok=True)

    def keep(doc: dict, **more) -> None:
        RI.write_json(home / "state.json", {**doc, **more})

    def say(at: dict) -> None:
        if time.time() - told[0] >= 1:
            told[0] = time.time()
            LIVE.note(what=f"{x['name']}: " + (", ".join([*(str(at[k]) for k in ("scene", "text") if at.get(k)),
                                                          *([f"{100 * at['done']:.0f} %"] if isinstance(at.get("done"), (int, float)) else [])]) or a.action))
    if a.action == "run":
        keep(now, status="running", pid=os.getpid(), note="")
    try:
        r, now["plan"] = extension_plan(p, x, facts(p).get("model") or MODEL, a.reply, now["plan"], st["version"], say)
    except SystemExit:
        keep(was)
        raise
    if a.reply:
        decide(p, "system", None, "extension_reply", a, {"system": st["version"]}, more={"extension": x["id"], "note": a.reply})
    if a.action == "plan":
        keep(was, plan=now["plan"])
        print(f"{x['name']}: {json.dumps(r, ensure_ascii=False)}")
        return 0 if r["ok"] else 1
    keep(now, status="running", pid=os.getpid(), note="")
    f, none, bad = home / "results" / "report.json", r["ok"] and r.get("scenes") == [], []
    before = f.stat().st_mtime_ns if f.is_file() else None
    if r["ok"] and not none:
        r = EXT.call(x, "run", p, say=say)
        if f.is_file() and f.stat().st_mtime_ns != before:
            scenes = {str(s.get("id")): s.get("status") for s in RI.read_json(f).get("scenes") or []}
            bad = [i for i, s in scenes.items() if s == "failed"]
            r["ok"] = r["ok"] or 0 < len(bad) < len(scenes)  # what the other scenes gave stands, and the page says what is wrong with these
            now |= {"report": rel(p, f), "videos": sorted(rel(p, v) for v in f.parent.rglob("*.mp4")
                                                          if not scenes or scenes.get(v.relative_to(f.parent).parts[0], "failed") != "failed")}
        elif r["ok"]:
            r = {"ok": False, "why": f"the run produced no report ({f.relative_to(p).as_posix()})"}
    notes = (now["plan"].get("note"), "The plan contains no scenes, so there is nothing to simulate." if none else extension_state(p, x).get("note") if r["ok"] else r["why"])
    keep(now, status="done" if r["ok"] else "failed", note=" ".join(t for t in notes if t))
    if not r["ok"]:
        raise SystemExit(f"{x['name']}: {r['why']}")
    print(f"{x['name']}: " + ("nothing to compute." if none else f"done. Report: {f}" + (f" (failed: {', '.join(bad)})" if bad else "")))
    return 0


ISAAC_OLD = Path("system") / "_isaac_old"
RUN_FILES = ("state.json", "runner.log", "report.json", "compare.json", "compare", "results", "workflow.mp4", "ran_on")


def isaac_old(p: Path, version: str | None) -> Path:
    name = str(version or "unknown")
    dst = p / ISAAC_OLD / name
    return dst.with_name(f"{name}_{AF.stamp()}") if dst.exists() else dst


def isaac_set_aside(p: Path, keep_results: bool = False) -> Path | None:
    home = p / "system" / "isaac"
    try:
        s = RI.read_json(home / "state.json")
    except (OSError, ValueError):
        s = {}
    if s.get("status") == "running" and pid_alive(s.get("pid")):
        return None
    names = [n for n in RUN_FILES if (home / n).exists() and not (keep_results and n == "results")]
    if not any(n not in ("state.json", "results") or (n == "results" and any((home / n).iterdir())) for n in names):
        return None
    try:
        version = RI.read_json(home / "report.json").get("of")
    except (OSError, ValueError, AttributeError):
        version = None
    dst = isaac_old(p, version or (s.get("from") or {}).get("system"))
    for n in names:
        keep_aside(home / n, dst / n)
    return dst


def keep_aside(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.rename(src, dst)
    except OSError:
        shutil.copytree(src, dst) if src.is_dir() else shutil.copy2(src, dst)


def refresh(p: Path) -> None:
    f = facts(p)
    if (f.get("entry", "workflow") == "workflow" or plans(f)) and concept_state(p) != "done":
        return
    st = status(p)["stages"]["system"]
    if st["scene"] and not st["stale"]:
        return
    try:
        import system as SY
        with contextlib.redirect_stdout(io.StringIO()):
            SY.run(p)
    except Exception as e:  # noqa: BLE001
        print(f"Note: the system scene was not written ({type(e).__name__}: {e}). To see why: system")


def isaac(p: Path, a) -> int:
    import system as SY
    st, home = status(p)["stages"]["system"], p / "system" / "isaac"
    back = not (a.yes or a.no) and set(st.get("stale_why") or []) <= {"tools"} and (home / "results" / "motion_report.json").is_file()
    if st["status"] == "done" and st["stale"] and not back:
        raise SystemExit(f"The system is out of date ({stale_words(st)}): its Isaac job, and a result of that job, are not of the assets "
                         "as they are now. Run: system, then the job it writes")
    if st["status"] != "done":
        raise SystemExit("Isaac Sim tests the finished assets: every module needs its package, then run: system")
    state = {"time": RI.now(), "from": {"system": st["version"]}}
    if a.no or a.yes:
        decide(p, "system", None, "isaac_yes" if a.yes else "isaac_no", a, {"system": st["version"]})
    if a.no:
        RI.write_json(home / "state.json", {**state, "answer": "no", "note": "the assets are kept without a test in Isaac Sim"})
        print("Isaac Sim is left out; the assets stay as they are (system\\assets.zip). To test them later: isaac --yes")
        return 0
    rc = None
    if a.yes:
        if TF.enabled() and DG.REV.enabled() and not (p / ISAAC_OLD).is_dir() and not (home / "results" / "motion_report.json").is_file():
            toolfix_run(p, facts(p)["model"], first=True)
        if gone := isaac_set_aside(p):
            print(f"The run of Isaac Sim before this one is kept in {rel(p, gone)}.")
        if note := SY.runner_update(p):
            print(f"Isaac Sim: {note}.")
        if (jf := home / "job" / "job.json").is_file():
            job = RI.read_json(jf)
            shutil.copyfile(SY.runner_of(p), home / "job" / "isaac_motion.py")
            RI.write_json(jf, {**job, "skip_idle": not a.full_replay, "of": {**(job.get("of") or {}), "runner": SY.code_version(SY.runner_of(p))}})
        if not (home / "job" / "job.json").is_file():
            raise SystemExit("There is no Isaac job to run: the system stage wrote none and its last lines say why (a gripper the replay "
                             "shows but Isaac Sim does not take yet, or no module with a package). Run: system")
        runner = PATHS.CFG.get("isaac_runner")
        if not runner:
            note = ("No Isaac Sim runner is set up on this machine (isaac_runner in paths.json). The job is ready in system/isaac/job. "
                    "Run it on a machine with Isaac Sim, copy the output to system/isaac/results, then run isaac here.")
            RI.write_json(home / "state.json", {**state, "answer": "yes", "status": "unavailable", "note": note})
            print(note)
            return 0
        state["physics"] = "full replay" if a.full_replay else "still stretches skipped"
        (home / "results").mkdir(exist_ok=True)
        RI.write_json(home / "state.json", {**state, "answer": "yes", "status": "running", "pid": os.getpid(), "note": "the job runs"})
        try:
            with LIVE.doing("Isaac Sim runs the assets: waiting for its result", p):
                r = subprocess.run([x.replace("{job}", str(home / "job")).replace("{results}", str(home / "results")) for x in runner],
                                   capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
            rc, text = r.returncode, f"{r.stdout[-20000:]}\n--- stderr ---\n{r.stderr[-20000:]}"
        except OSError as e:
            rc, text = 1, f"{type(e).__name__}: {e}"
        (home / "runner.log").write_text(text, encoding="utf-8")
    else:
        try:
            came = (RI.read_json(home / "results" / "motion_report.json").get("of") or {}).get("system")
            had = RI.read_json(home / "report.json").get("of")
        except (OSError, ValueError, AttributeError):
            came = had = None
        if came and had and came != had and (gone := isaac_set_aside(p, keep_results=True)):
            print(f"The run of Isaac Sim before this one is kept in {rel(p, gone)}.")
    try:
        if again := SY.rejudge(p):
            print(f"Isaac Sim: the runner changed since this run; its recordings were judged again with the runner as it is ({', '.join(again)}).")
    except (OSError, ValueError, RuntimeError) as e:
        print(f"Isaac Sim: the recordings could not be judged again with the runner as it is ({e}).")
    rep = SY.report(p, st["version"])
    if rep is None:
        if rc is None:
            print("Nothing has come back yet: system\\isaac\\results has no motion_report.json.")
            return 0
        RI.write_json(home / "state.json", {**state, "answer": "yes", "status": "failed",
                                            "note": f"the runner ended with code {rc} and left no motion_report.json (system/isaac/runner.log)"})
        print("The Isaac Sim run left no report; see system\\isaac\\runner.log.")
        return 1
    if not rep["current"]:
        RI.write_json(home / "state.json", {**state, "from": {"system": rep["of"]}, "answer": "yes", "status": "failed", "note": rep["note"]})
        print(f"Isaac Sim: {rep['note']}. It does not count for the assets as they are now.")
        return 1
    try:
        SY.verification(p, design(p) or {}, status(p), RI.read_json(p / "system" / "scene.json").get("checks") or [],
                        RI.read_json(p / "system" / "workflow.json").get("steps") or [], st["version"])
    except (OSError, ValueError):
        pass
    bad = bool(rep["failed"]) or not rep["ran"]
    n = rep.get("counts") or {}
    note = f"{len(rep['ran'])} ran, {len(rep['skipped'])} skipped, {n.get('events', 0)} events, {len(rep['failed'])} failed after review"
    cmp_ = compare_run(p, st["version"], facts(p)["model"])
    (home / "ran_on").mkdir(exist_ok=True)
    for name in ("scene.json", "workflow.json", "verification.json"):
        if (p / "system" / name).is_file():
            shutil.copy2(p / "system" / name, home / "ran_on" / name)
    RI.write_json(home / "state.json", {**state, "answer": "yes", "status": "failed" if bad else "done", "note": note,
                                        "counts": {k: n.get(k, 0) for k in ("events", "released", "failed", "hard_failures")}, **({"compare": cmp_} if cmp_ else {})})
    print(f"Isaac Sim: {note}. Report: {home / 'report.json'}" + (f"\n  Against the real device: {cmp_['summary']}" if cmp_ else ""))
    diagnosis_run(p, facts(p)["model"])
    return 0


def diagnosis_run(p: Path, model: str, again: bool = False) -> dict | None:
    try:
        if not again and (not DG.REV.enabled() or (DG.state(p) or {}).get("current")):
            return None
        doc = DG.run(p, model, print)
    except Exception as e:  # noqa: BLE001
        print(f"Note: the run was not diagnosed ({type(e).__name__}: {e}).")
        return None
    if doc and TF.enabled() and DG.REV.enabled() and TF.tool_entries(doc, set()):
        toolfix_run(p, model)
    return doc


def dismissed(p: Path) -> set:
    of = DG.ran(p)
    return {i for r in decision_rows(p) if r.get("action") == "diagnosis_dismiss" and (r.get("diagnosis") or {}).get("of") == of
            for i in (r.get("diagnosis") or {}).get("entries") or []}


def toolfix_run(p: Path, model: str, problems: list | None = None, note: str | None = None, first: bool = False) -> dict | None:
    try:
        return TF.run(p, model, dismissed(p), print, problems=problems, note=note, first=first)
    except Exception as e:  # noqa: BLE001
        print(f"Note: the tools were not fixed ({type(e).__name__}: {e}).")
        return None


def toolfix(p: Path, a) -> int:
    if not TF.enabled():
        raise SystemExit("The tool fix add-on is off: set SHAPE_TOOLFIX=on, in a copy of the code made for it.")
    keys = [k for k in str(getattr(a, "problem", None) or "").split("+") if k]
    if keys:  # problems of the system check that the person places in the tools
        if not (a.note or "").strip():
            raise SystemExit("toolfix --problem KEY takes the reason the cause lies in the tools: --note \"...\"")
        known = {q.get("key") for q in DG.read(p / "system" / "verification.json").get("problems") or []}
        if bad := [k for k in keys if k not in known]:
            raise SystemExit(f"--problem: the checks of the system have no problem {', '.join(bad)}.")
        r = toolfix_run(p, facts(p)["model"], keys, a.note.strip())
        decide(p, "system", None, "toolfix", a, {"system": status(p)["stages"]["system"].get("version")},
               result="applied" if r and r.get("result") == "merged" else "no_change" if r and r.get("result") == "no_change" else "failed",
               more={"problems": keys, "note": a.note.strip(), "toolfix": r and r.get("result")})
        return 0 if r and r.get("result") in ("merged", "no_change") else 1
    if not (DG.state(p) or {}).get("current"):
        raise SystemExit("The tool fix reads the diagnosis of the run that lies in the project, and there is none: run diagnose first.")
    r = toolfix_run(p, facts(p)["model"])
    if r is None:
        print("Tool fix: the diagnosis names no cause in the tools that is not set aside.")
    return 0 if r and r.get("result") in ("merged", "no_change") or r is None else 1


def motion(p: Path, a) -> int:
    import motion as MOTION
    import system as SY
    if not MOTION.enabled():
        raise SystemExit("The motion add-on is off (experimental): set SHAPE_MOTION=on to use the design's motion script.")
    if not a.reply:
        raise SystemExit("motion takes the change as words: motion --reply \"...\"")
    was = MOTION.version(p)
    why = MOTION.fix(p, a.reply, facts(p)["model"], print)
    if why:
        decide(p, "motion", None, "reply", a, {"motion": was}, result="failed")
        print(f"The motion script was not written again: {why}.")
        return 1
    rc = SY.run(p, a)
    decide(p, "motion", None, "reply", a, {"motion": MOTION.version(p)}, {"motion": was}, result="applied" if MOTION.version(p) != was else "no_change")
    return rc


def diagnose(p: Path, a) -> int:
    isa = status(p)["stages"]["system"].get("isaac") or {}
    if isa.get("status") not in ("done", "failed") or isa.get("stale") or not isa.get("report"):
        raise SystemExit("The diagnosis reads a run of Isaac Sim of the assets as they are now, and there is none: run isaac --yes first.")
    of = {"system": DG.ran(p)}
    if a.dismiss or a.reply:
        if not (isa.get("diagnosis") or {}).get("current"):
            raise SystemExit("There is no diagnosis of this run yet: run diagnose first.")
        if a.dismiss:
            ids = sorted(DG.entries(p, a.dismiss))
            if not ids:
                raise SystemExit(f"--dismiss: the diagnosis has no entry {a.dismiss}.")
            decide(p, "system", None, "diagnosis_dismiss", a, of, more={"diagnosis": {"of": of["system"], "entries": ids}, "note": a.note})
            print(f"Diagnosis: {', '.join(ids)} set aside by {who(a)}.")
            return 0
        try:
            given = json.loads(a.reply)
        except ValueError:
            given = None
        took = DG.answer(p, given, who(a)) if isinstance(given, dict) else []
        if not took:
            raise SystemExit("diagnose --reply takes the answers as JSON, {\"<question id>\": \"<answer>\"}, for questions of the diagnosis.")
        decide(p, "system", None, "diagnosis_answer", a, of, more={"diagnosis": {"of": of["system"], "questions": took}})
        print(f"Diagnosis: {len(took)} answers kept ({', '.join(took)}). They ride with the requests that are sent; to have the diagnosis "
              "made again with them: diagnose")
        return 0
    doc = diagnosis_run(p, facts(p)["model"], again=True)
    return 0 if doc and not doc.get("error") else 1


def compare_run(p: Path, version: str | None, model: str) -> dict | None:
    try:
        import compare as CMP
        doc = CMP.run(p, version, model, print)
    except Exception as e:  # noqa: BLE001
        print(f"Note: the comparison with the real device was not made ({type(e).__name__}: {e}).")
        return None
    return {"file": rel(p, p / "system" / "isaac" / "compare.json"), "summary": CMP.summary(doc), "counts": doc.get("counts") or {},
            "applicable": bool(doc.get("applicable"))}


def put_input(p: Path, video=None, description=None, photos=(), view=None, more=()) -> list[str]:
    files, said = p / "input" / "files", []
    files.mkdir(parents=True, exist_ok=True)
    gone = [str(q) for q in more or () if not Path(q).exists()]
    if gone:
        raise SystemExit(f"--files takes files and folders; not there: {', '.join(gone)}")
    for q in map(Path, more or ()):
        if q.is_dir():
            shutil.copytree(q, files / q.name, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", ".git"))
        else:
            shutil.copy2(q, files / q.name)
    if more:
        said.append(f"{len(attached(p / 'input'))} files are in input/files/")
    if description:
        if not Path(description).is_file():
            raise SystemExit(f"--description: {description} is not a file.")
        shutil.copy2(description, p / "input" / "workflow.md")
        said.append("the description is in input/workflow.md")
    bad = [f for f in photos or [] if Path(f).suffix.lower() not in RI.PICTURE_EXT or not Path(f).is_file()]
    if bad:
        raise SystemExit(f"--photos takes picture files ({', '.join(RI.PICTURE_EXT)}); not usable: {', '.join(bad)}")
    for q in photos or []:
        shutil.copy2(q, files / Path(q).name)
    if photos:
        said.append(f"{len(photos)} photos are in input/files/")
    if view:
        try:
            cam = RI.read_json(Path(view))
            cam = cam["view"] if isinstance(cam.get("view"), dict) else cam
            usable = bool(cam.get("eye") and cam.get("target"))
        except (OSError, ValueError, AttributeError, TypeError):
            usable = False
        if not usable:
            raise SystemExit("--view takes a JSON file with the camera of the recording, {\"eye\": [x, y, z], \"target\": [x, y, z], \"up\", "
                             f"\"focal_mm\", \"aperture_mm\": [h, v]}} (also under a key `view`); not usable: {view}")
        shutil.copy2(view, p / "input" / "view.json")
        said.append("the camera of the Isaac recording is in input/view.json")
    if video:
        v = Path(video)
        if v.suffix.lower() not in VIDEO.VIDEO_EXT or not v.is_file():
            raise SystemExit(f"--video takes a video file ({', '.join(VIDEO.VIDEO_EXT)}); not usable: {video}")
        shutil.copy2(v, files / v.name)
        doc = VIDEO.frames(files / v.name, p / "input" / "video")
        said.append(f"the video {v.name} is in input/files/, {len(doc['frames'])} frames and {len(doc['sheets'])} contact sheets in input/video/"
                    + (f" ({doc['note']})" if doc["note"] else ""))
    return said


STEP_EXT = (".step", ".stp")
PHOTO_DIRS = ("photos", "picture", "pictures")


def step_modules(given: list, name: str | None) -> list[dict]:
    def folder(d: Path) -> dict:
        steps = [f for f in sorted(d.iterdir()) if f.is_file() and f.suffix.lower() in STEP_EXT]
        if len(steps) != 1:
            raise SystemExit(f"--step: {d} must hold exactly one STEP file (now {len(steps)}).")
        pics = [f for sub in (d, *(d / s for s in PHOTO_DIRS)) if sub.is_dir() for f in sorted(sub.iterdir())
                if f.is_file() and f.suffix.lower() in RI.PICTURE_EXT]
        m = RI.ID_RE.match(d.name) if "_" in d.name else None
        return {"step": steps[0], "photos": pics, "text": d / RI.TEXT_FILE if (d / RI.TEXT_FILE).is_file() else None,
                "id": m.group(1) if m else None, "name": d.name.split("_", 1)[1] if m else d.name}
    found = []
    for g in given:
        q = Path(g)
        if q.is_file() and q.suffix.lower() in STEP_EXT:
            found.append({"step": q, "photos": [], "text": None, "id": None, "name": q.stem})
        elif q.is_dir() and any(f.is_file() and f.suffix.lower() in STEP_EXT for f in q.iterdir()):
            found.append(folder(q))
        elif q.is_dir() and any(d.is_dir() for d in q.iterdir()):
            found += [folder(d) for d in sorted(q.iterdir()) if d.is_dir()]
        else:
            raise SystemExit(f"--step takes STEP files ({', '.join(STEP_EXT)}), a folder that holds one, or a folder of such folders; not usable: {g}")
    if name and len(found) == 1:
        found[0]["name"] = name
    taken, n = [m["id"] for m in found if m["id"]], 0
    if len(taken) != len(set(taken)):
        raise SystemExit(f"--step: two module folders have the same id ({', '.join(sorted(i for i in set(taken) if taken.count(i) > 1))}).")
    for m in found:
        m["name"] = "".join(ch if ch.isalnum() else "_" for ch in m["name"]).strip("_").lower() or "module"
        while not m["id"]:
            n += 1
            if f"M{n:02d}" not in taken:
                m["id"] = f"M{n:02d}"
                taken.append(m["id"])
    return found


def module_input(mdir: Path, photos=(), text=None) -> list[str]:
    said = []
    if photos:
        (mdir / "picture").mkdir(parents=True, exist_ok=True)
        for q in photos:
            shutil.copy2(q, mdir / "picture" / Path(q).name)
        said.append(f"{len(photos)} photos are in {mdir.name}/picture/")
    if text:
        if not Path(text).is_file():
            raise SystemExit(f"--description: {text} is not a file.")
        (mdir / "text").mkdir(parents=True, exist_ok=True)
        shutil.copy2(text, mdir / "text" / RI.TEXT_FILE)
        said.append(f"the description is in {mdir.name}/text/{RI.TEXT_FILE}")
    return said


def add_input(p: Path, a) -> int:
    if not (a.video or a.description or a.photos or a.view or a.files):
        raise SystemExit("input takes --video FILE, --description FILE, --photos A B .., --files A B .. or --view FILE")
    if a.module:
        if a.video or a.view or a.files:
            raise SystemExit("A video shows the whole set-up, the camera of the recording looks at it, and files about the device are read for its plan: "
                             "give them to the project (input --video FILE | --view FILE | --files A B .., without a module).")
        mdir = RI.find_module(p / "modules", a.module)
        bad = [f for f in a.photos or [] if Path(f).suffix.lower() not in RI.PICTURE_EXT or not Path(f).is_file()]
        if bad:
            raise SystemExit(f"--photos takes picture files ({', '.join(RI.PICTURE_EXT)}); not usable: {', '.join(bad)}")
        said = module_input(mdir, a.photos or (), a.description)
        print("; ".join(said) + "." + ("" if module_state(mdir, facts(p)["model"]) == "new" else
                                       f" The module is under way already: its CAD takes them when it starts over (cad {RI.module_id(mdir)} --restart)."))
        return 0
    said = put_input(p, a.video, a.description, a.photos, a.view, a.files)
    print("; ".join(said) + "." + (" Stage 1 was made from the input as it was (`stale` in status says so): ask for it to take the new input with "
                                   "concept --reply \"...\"." if concept_state(p) in ("ready", "done") else ""))
    return 0


def new(a) -> int:
    p = a.project.resolve()
    if (p / "project.json").exists():
        raise SystemExit(f"{p} is a project already.")
    told = a.description if a.description and (a.step or a.photos) else None
    if sum(bool(x) for x in (a.workflow, a.description and not told, a.step, a.photos and not a.step)) > 1:
        raise SystemExit("Give one of --workflow, --description, --step, --photos (--description beside --step or --photos is the description of the "
                         "existing device, for its plan; --photos beside --step are photos of that device).")
    bad = [f for f in a.photos or [] if Path(f).suffix.lower() not in RI.PICTURE_EXT or not Path(f).is_file()]
    if bad:
        raise SystemExit(f"--photos takes picture files ({', '.join(RI.PICTURE_EXT)}); not usable: {', '.join(bad)}")
    entry = "cad" if a.step else "photos" if a.photos else "description" if a.description else "workflow"
    (p / "input" / "files").mkdir(parents=True, exist_ok=True)
    if a.workflow:
        shutil.copy2(a.workflow, p / "input" / "workflow.md")
    mods = step_modules(a.step, a.name) if a.step else []
    for m in mods:
        mdir = p / "modules" / f"{m['id']}_{m['name']}"
        (mdir / "cad").mkdir(parents=True)
        shutil.copy2(m["step"], mdir / "cad" / m["step"].name)
        module_input(mdir, [*m["photos"], *(a.photos or [] if len(mods) == 1 else [])], m["text"])
        RI.write_json(RI.module_info(mdir), {"step_file": m["step"].name, "step_sha256": RI.sha256(m["step"]), "question_cap": 0})
    if entry in ("photos", "description"):
        src = Path(a.description or a.photos[0])
        name = "".join(ch if ch.isalnum() else "_" for ch in (a.name or src.stem)).strip("_").lower() or "module"
        mdir = p / "modules" / f"M01_{name}"
        if a.photos:
            module_input(mdir, a.photos)
            RI.write_json(RI.module_info(mdir), {"create_from": "photos", "question_cap": 0})
        else:
            module_input(mdir, text=src)
            RI.write_json(RI.module_info(mdir), {"create_from": "text", "question_cap": 0})
        reference(p)
    said = put_input(p, getattr(a, "video", None), told, a.photos if len(mods) > 1 else (), getattr(a, "view", None), getattr(a, "files", None))
    RI.write_json(p / "project.json", {"schema": SCHEMA, "name": p.name, **({"title": a.title} if a.title else {}), "model": RI.MD.key_of(RI.MODELS[a.model or MODEL]), "entry": entry, "created": RI.now(),
                                       "goal": a.goal or ("twin" if entry in ("cad", "photos") else "build"), "web": not a.no_web,
                                       "code": {"commit": RI.code_commit(RI.CODE), "tool_sha256": RI.sha256(Path(__file__))}})
    for x in EXT.with_model(RI.MODELS[a.model or MODEL], entry):
        EXT.switch(p, x["id"], True)
    status(p)
    model = facts(p)["model"]
    fix = [RI.module_id(m) for m in modules(p) if revisable(p, m, model)] if mods else []
    nxt = {"workflow": "write input\\workflow.md if it is not there, then: concept", "description": "cad", "photos": "cad",
           "cad": f"cad (round 0 revises the CAD of {', '.join(fix)} from its photos and the video of the set-up), then sim" if fix else "sim"}[entry]
    if plans(facts(p)):
        plan = "concept (the plan of the existing device from its CAD" + (", the video" if getattr(a, "video", None) else "") + (", the description" if told else "") + ")"
        nxt = f"{plan}, then cad" if entry == "photos" else f"{nxt.rsplit(', then sim', 1)[0]}, then {plan}, then sim" if fix else f"{plan}, then sim"
    print(f"Project {p} made (entry: {entry}). " + "".join(f"{s[0].upper()}{s[1:]}. " for s in said) + f"Next: {nxt}")
    return 0


DOING = {"concept": "Designing the concept from the request", "cad": "Drawing the CAD of {of}", "sim": "Making the simulation model of {of}",
         "system": "Building the system: placing the modules, replaying the workflow with the arm motions and packing the assets",
         "motion": "Writing the motion script of the design again", "isaac": "Testing the assets in Isaac Sim",
         "diagnose": "Diagnosing the Isaac Sim run", "toolfix": "Fixing the tools that the diagnosis named", "extension": "Running the extension {of}"}


ELSEWHERE = ("concept", "cad", "sim", "system", "motion")


def run_elsewhere(p: Path, f: dict, cmd: str, a) -> int | None:
    """A project whose model has a runner (flow/models.local.json) runs this stage through it, on another machine: the runner
    gets the project folder and the words of this call, runs `run.py` there and puts what the stage made back into the folder.
    None: the stage runs here."""
    model_id = RI.MODELS[f.get("model") or MODEL]
    away = None if cmd not in ELSEWHERE or a.child or os.environ.get("SHAPE_RUNNER_HERE") else RI.MD.runner(model_id)
    if not away:
        return None
    words = [x for x in sys.argv[2:] if x != "--json"]
    line = [y for x in away for y in (words if x == "{args}" else [x.replace("{project}", str(p))])]
    try:
        with LIVE.doing(f"{DOING[cmd].format(of=a.module or 'the modules')} on another machine ({model_id}): waiting for it", p):
            r = subprocess.run(line, input=(a.reply or "") if a.reply_stdin else None, stdin=None if a.reply_stdin else subprocess.DEVNULL,
                               text=True, encoding="utf-8", errors="replace")
    except OSError as e:
        raise SystemExit(f"The runner of {model_id} could not start ({type(e).__name__}: {e}); see runner in flow/models.local.json") from None
    return r.returncode


def main() -> int:
    try:
        sys.stdout.reconfigure(errors="replace")
    except AttributeError:
        pass
    ap = argparse.ArgumentParser(description="cadtwin flow: workflow -> description -> CAD -> simulation asset, one step per call")
    ap.add_argument("first", help="'new', or the project folder")
    ap.add_argument("second", help="with new: the project folder; else: status | concept | cad | sim | system | motion | isaac | extension | input | pause | resume")
    ap.add_argument("module", nargs="?", help="cad, sim: one module (M01); without it every module. input: the module the photos or the description are of")
    ap.add_argument("action", nargs="?", help="extension <id>: plan or run; with --reply an agent plans it again as the person asks")
    ap.add_argument("--model", choices=RI.MODELS, help=f"new: the model of this project (default {MODEL})")
    ap.add_argument("--workflow", help="new: the written request; copied to input\\workflow.md")
    ap.add_argument("--description", help="new: start at stage 2 with one module description; beside --step or --photos (and with `input`): the "
                                          "written description of the existing device, for its plan (input\\workflow.md)")
    ap.add_argument("--step", nargs="+", help="new: start with the CAD of an existing device: STEP files, one module each; or a folder that holds one "
                    "STEP file with photos (in it or in photos\\) and description.txt, or a folder of such folders (a folder <id>_<name> keeps its id)")
    ap.add_argument("--photos", nargs="+", help="new: start at stage 2 with photos of one device the person has (no CAD), or beside --step photos of "
                    "that device; input: more photos of the set-up (input\\files), with a module (input M03 --photos ..) photos of that module")
    ap.add_argument("--files", nargs="+", help="new, input: files and folders about the set-up or the request (control code, configuration, documents); kept in "
                                              "input\\files, a folder as it is, and read by stage 1")
    ap.add_argument("--video", help="new, input: a video of the existing device; sampled into frames and contact sheets (input\\video) for the plan")
    ap.add_argument("--view", help="new, input: a JSON file with the camera of the Isaac recording (eye, target, up, focal_mm, aperture_mm); kept as input\view.json")
    ap.add_argument("--name", help="new, with --description, --step or --photos: the module's name")
    ap.add_argument("--title", help="new: the name shown for the project, in any language (default: the name of its folder)")
    ap.add_argument("--goal", choices=("build", "twin"), help="new: design a new set-up, or turn an existing one into simulation assets")
    ap.add_argument("--no-web", action="store_true", help="new: the agent sessions of this project do not search the web")
    ap.add_argument("--reply", help="the person's words: a change request, or the answers to the agent's questions; sim on a finished "
                                    "model: what the simulation showed and what to fix, in a correction round")
    ap.add_argument("--reply-stdin", action="store_true", help="the words of --reply come on stdin (the viewer sends long words so)")
    ap.add_argument("--fix", help="cad: a JSON file of what to fix, {\"items\": [{\"caution\": \"K01\" | \"part\": name | \"check\": \"<list of cad_check.json>:<name>\", \"how\": \"...\"}]}")
    ap.add_argument("--proceed", action="store_true", help="accept what the stage made and go on")
    ap.add_argument("--submit", action="store_true", help="sim: submit the questionnaire as it stands (proposed answers, and what the person changed)")
    ap.add_argument("--note", help="sim: the one-line note that goes with the answers")
    ap.add_argument("--set", help="sim, a finished model: a JSON file of the values the person changed, {\"values\": [{\"rule\": \"limits\", "
                    "\"joint\": name, \"answer\": [lower, upper], \"text\": \"...\"}]}; the tool applies them and builds the package again, no agent session")
    ap.add_argument("--rebuild", action="store_true", help="sim, a finished model: build the package again with the tool as it is now")
    ap.add_argument("--by", help="who makes this decision when it is not the person (a run without a person): recorded in decisions.jsonl, "
                                 "and answers sent with it count as not looked at")
    ap.add_argument("--by-model", help="with --by: the model that decided in the person's place (the helper of the viewer); kept in decisions.jsonl")
    ap.add_argument("--scenario", nargs="+", metavar="REPEAT=ROUNDS", help="system: replay the batch with another outcome of its repeats "
                    "(X01=3: the condition of X01 is met in round 3; X01=never), written to system/scenarios beside the result")
    ap.add_argument("--yes", action="store_true", help="isaac: test the finished assets in Isaac Sim")
    ap.add_argument("--no", action="store_true", help="isaac: keep the assets without a test in Isaac Sim")
    ap.add_argument("--full-replay", action="store_true", help="isaac --yes: step the physics through every second, the stretches where nothing moves too (by default they are skipped once every body rests)")
    ap.add_argument("--retry", action="store_true", help="run a failed step again")
    ap.add_argument("--restart", action="store_true", help="cad, sim: start the module over (the old folder moves to _old); a module whose CAD is given "
                                                           "starts over at its model")
    ap.add_argument("--keep", help="concept --proceed: modules (M01,M03) whose CAD stays although their description changed; concept on an "
                    "accepted concept: their CADs that the acceptance moved aside come back, checked against the concept")
    ap.add_argument("--confirm", action="store_true", help="concept, cad, sim: the person has looked at the finished result of the stage as it "
                    "is now and accepts it, without a step (after a tool changed it, or after what counts as met was changed)")
    ap.add_argument("--problem", help="with --reply, --fix or --set: the key of the problem of system/verification.json this change answers; kept "
                    "in decisions.jsonl")
    ap.add_argument("--diagnosis", metavar="D01[+D02]", help="with --reply: the entries of the diagnosis whose request these words are; "
                    "decisions.jsonl keeps whether they went as drafted or changed")
    ap.add_argument("--dismiss", metavar="D01[+D02]", help="diagnose: the person sets entries of the diagnosis aside")
    ap.add_argument("--select", nargs="+", metavar="K02 | F02=F02-B", help="concept: the person takes another combination of the chart of "
                    "candidates, or other candidates for some functions; the concept session examines it and designs it")
    ap.add_argument("--edit", help="concept: a JSON file of the places of modules the person moved, {\"places\": [{\"id\": \"M01\", \"x\": 0.6, \"y\": "
                    "0.4, \"yaw_deg\": 90}]}, or of requirement records the person changed, {\"requirements\": [{\"id\": \"R03\", "
                    "\"accept\": \"...\", \"verify\": {...}, \"rationale\": \"...\"}]}; written at once, no agent session")
    ap.add_argument("--lane", type=int, choices=range(1, RI.LANES + 1), default=1, metavar=f"1-{RI.LANES}", help="one agent session at a time in a lane")
    ap.add_argument("--serial", action="store_true", help="cad, sim without a module: one module after the other instead of side by side")
    ap.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--json", action="store_true", help="the last line printed is a JSON result")
    a = ap.parse_args()
    if a.action and a.second != "extension":
        ap.error(f"unrecognized arguments: {a.action}")
    if a.reply_stdin:
        a.reply = sys.stdin.buffer.read().decode("utf-8")
    if a.first == "new":
        a.project = Path(a.second)
        return new(a)
    p, cmd = Path(a.first).resolve(), a.second
    if cmd not in ("status", "concept", "cad", "sim", "system", "motion", "isaac", "diagnose", "toolfix", "extension", "input", "pause", "resume"):
        raise SystemExit(f"Unknown command {cmd}: status, concept, cad, sim, system, motion, isaac, diagnose, toolfix, extension, input, pause or resume.")
    f = facts(p)
    RI.MD.bind(p, f.get("model") or MODEL)
    EXT.bind(p)
    if is_received(p) and cmd != "status":
        raise SystemExit(f"{p.name} came in a .shape file: it is for looking only, so nothing in it runs here.")
    rc, message = 0, ""
    try:
        idle = not pid_alive((f.get("running") or {}).get("pid"))
        if idle and not a.child and not is_received(p):
            mend(p, who(a))
        if cmd not in ("status", "input", "pause", "resume") and not a.child:
            if idle:
                (p / RI.PAUSE_FILE).unlink(missing_ok=True)
            f["running"] = {"stage": cmd, "module": a.module, "since": RI.now(), "pid": os.getpid(),
                            "log": "concept/logs/run.log" if cmd == "concept" else None}
            save(p, f)
        if cmd in ("cad", "sim", "system", "motion", "isaac") and modules(p) and f.get("entry", "workflow") == "workflow" and concept_state(p) != "done":
            raise SystemExit("Stage 1 is open again after a change request: accept it first (concept --proceed).")
        if cmd in ("system", "motion", "isaac") and plans(f) and concept_state(p) != "done":
            raise SystemExit("The plan of the existing device (stage 1) is not accepted yet: the system reads it. Run concept, then concept --proceed.")
        if cmd == "system" and plans(f) and (left := plan_left(p, f["model"]))["refused"]:
            raise SystemExit("The motion steps of the plan are not in the model of " + ", ".join(x["module"] for x in left["refused"])
                             + " (they did not fit: " + "; ".join(f"{x['module']}: {x['why']}" for x in left["refused"][:6])
                             + "), so the system would play nothing for them. Reply to the plan (concept --reply \"...\") or set the steps "
                             "(sim M --set), then run system.")
        if cmd in DOING:
            LIVE.say("Accepting the concept and writing the descriptions of the modules" if cmd == "concept" and a.proceed else
                     "Planning what the existing equipment does" if cmd == "concept" and plans(f) else DOING[cmd].format(of=a.module or "the modules"), p)
        if cmd == "concept" and who(a) == UNATTENDED:
            RI.CACHE_TTL = "1h"
        if cmd in ("concept", "cad", "sim") and not a.child:  # another viewer may be using this lane
            a.lane = free_lane(set(range(1, a.lane))) or free_lane(set()) or a.lane
        away = run_elsewhere(p, f, cmd, a)
        if away is not None:
            rc = away
        elif cmd == "input":
            rc = add_input(p, a)
        elif cmd in ("pause", "resume"):
            rc = pause(p, a, cmd == "pause")
        elif cmd == "concept":
            rc = concept(p, a, RI.Log(p / "concept"))
        elif cmd == "cad":
            rc = cad(p, a)
        elif cmd == "sim":
            rc = sim(p, a)
        elif cmd == "system":
            import system as SY
            rc = SY.run(p, a)
        elif cmd == "isaac":
            rc = isaac(p, a)
        elif cmd == "motion":
            rc = motion(p, a)
        elif cmd == "diagnose":
            rc = diagnose(p, a)
        elif cmd == "toolfix":
            rc = toolfix(p, a)
        elif cmd == "extension":
            rc = extension(p, a)
        if away is None and rc == 0 and cmd == "concept" and a.retry and not a.child and plan_again(p, a):
            rc = 1
        if away is None and (rc == 0 or (cmd in ("cad", "sim") and not a.module)) and not a.child and (cmd in ("cad", "sim") or (cmd == "concept" and a.proceed)):
            if cmd == "sim" and plan_again(p, a):
                rc = 1
            refresh(p)
    except SystemExit as e:
        rc, message = (0, "") if e.code in (None, 0) else (1, str(e.code))
        if message:
            print(message)
    finally:
        LIVE.done()
        f = facts(p)
        if (f.get("running") or {}).get("pid") == os.getpid():
            f.pop("running")
            save(p, f)
        doc = status(p)
    if cmd == "status" and not a.json:
        show(doc)
    if a.json:
        print(json.dumps({"ok": rc == 0, "message": message, "todo": doc["todo"],
                          "stages": {k: v["status"] for k, v in doc["stages"].items()}}, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    sys.exit(main())
