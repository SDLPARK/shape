r"""Diagnosis of a run of Isaac Sim: what went wrong physically, why, and what to change at which stage.

After a run the report says what failed (system/isaac/report.json), and the verification follows every failure through the
identifier links to the design elements it names and to a stage (`problems` of system/verification.json, the trace).
Neither says what happened in the run, or why. A diagnosis agent (a new, read-only session of the project's model with
its image tool, at most CAP_USD, no time limit) reads for every finding the measured rows of the run, frames of the
simulation video before, at and after it, how the joints, bodies and items in it moved (the runner's record of every
frame, when it lies in the results), its row of the batch, the records of the model and of the CAD it leads to and, for
an existing device, what the person gave of it (photos, frames of its video, its description). It answers with one
entry per cause: what happened, how the model differs from the reference, the cause (a stage of the design, the tools,
or unknown; confirmed only with files that show it), for a cause in the design the change request to the agent of that
stage, and the questions to the person about facts no file shows. The findings are the problems the run found and the
operations the comparison with the real device says the simulation does not reproduce (compare.py). The trace stays
the backbone: an entry names the problems it is about by their keys, and adds the cause and the words.

    python diagnose.py <project>

system/diagnosis/<version of the system the run was made from>/
  evidence.json    what the session is given: per finding the rows of the run, the trace, the motion and the frames; once for all the rows of
                   the batch, the operations and the records of the modules
  frames/          per finding the single frames and one contact sheet (the simulation above, the real device below)
  run_video/       the whole simulation video as frames and contact sheets (video.py)
  diagnosis.json   (`cadtwin.diagnosis.v1`) {time, of: {system, report}, model, cost_usd, error, session, entries: [{id, title,
                   problems: [keys], findings: [ids], what: {text, rows, operations, modules, frames, sheets}, reference:
                   {text, differs} | null, cause: {origin: design | tool | unknown, stage, module, tool, certainty: confirmed |
                   candidate, why, evidence: [{file, says}]}, request: {stage, module, args, text} | null, no_request,
                   questions: [{id, text, why}], trace: [{problem, stage, module, agrees}]}], tools: [ids], questions: n}
  diagnosis.md     the same for reading
  diagnosis_<n>.json, session_<n>.json   an earlier diagnosis of the same run, and the record of every session
  answers.json     the person's answers to the questions; the next diagnosis of this run reads them
Nothing here is a decision: the person forwards a request as drafted, changes it or dismisses it, and that is recorded
as the person's in decisions.jsonl (run.py).
"""
from __future__ import annotations

import bisect
import json
import math
import os
import re
import sys
from pathlib import Path

TOOL = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOL))
import compare as CMP  # noqa: E402
import motion as MOTIONS  # noqa: E402
import review as REV  # noqa: E402
import run_interview as RI  # noqa: E402
import video as VIDEO  # noqa: E402

SCHEMA, FILE = "cadtwin.diagnosis.v1", "diagnosis.json"
CAP_USD, TURNS = 5.0, 150
AT_MAX, REAL_MAX, PER_ROW, WIDTH = 4, 8, 3, 960
STAGES = {"requirements": "concept", "concept": "concept", "plan": "concept", "cad": "cad", "sim": "sim", "motion": "motion"}
TOOLS = ("runner", "physics", "planner", "build", "other")
ROW = ("n", "operation", "text", "module", "by", "item", "from_seat", "to_seat", "start_s", "seconds", "state", "why", "check", "moves", "generated")
OPERATION = ("id", "text", "kind", "by", "item", "from", "to", "motions", "seconds", "basis", "evidence")
CLOSE = " Change only what this needs and keep everything else as it is."
CANDIDATE = ("The cause named here is a candidate, not a confirmed one: check it against your own records first, and if it lies "
             "elsewhere change nothing and say where it lies. ")
FACTS = "Facts the person gave:"
PROMPT = """You diagnose one run of a laboratory set-up in a physics simulator (Isaac Sim) for SHAPE, a flow that designs laboratory
automation and turns it into simulation assets in stages: the requirements and the concept (stage 1: modules, layout, items,
seats, operations and their order; for an existing device, the plan of its operations and motion steps, taken from its CAD,
its video and its description), the CAD of each module with its record (stage 2: parts, motions, drives, step targets, fits),
the simulation model of each module (stage 3: bodies, joints, limits, collision pieces, values marked assumed or inferred),
then the system (the modules in the space, the batch replayed row by row) and its run in the simulator.

The run is over. Code has listed what failed and has followed every failure through the identifiers to the design elements
it names and to a stage (the trace). The trace knows what failed and where the identifiers lead. It does not know what
happened physically, or why: that is your work. {about}

Read {evidence} first. For every finding it holds the measured rows of the run, its rows of the batch and their operations
(`rows` and `operations` hold them once), the joints and bodies in it (`modules` holds what the model of each module says
of them, where its records are, and what it left open or assumed), what the trace says, {motion}and frames of the simulation
video: one contact sheet per finding (the start of its row of the batch, the moments of the event, the end of the row{real}),
with the single frames listed beside it; `run` names contact sheets of the whole simulation video. Every second given is a
second of the report; the whole video begins `lead_s` (in `run`) earlier, so on those sheets second t of the report is
at t + lead_s. Read images with your image tool. Then read what you need of the files listed at the end. Do not change
any file and do not run anything.

For each finding decide:
1. What happened, where and when: which bodies, parts and items, at which row of the batch and second, as the frames and
   the measured rows show it. Name the frames that show it. Look at where the things involved stood just before: what
   fails at one second often began earlier.
2. {task}
3. The cause. Either a stage of the design, the earliest one whose record holds the fault: "requirements", "concept", "plan"
   (the plan of an existing device), "cad" (a part, a fit, a motion, a drive or a step target of a module's CAD and its
   record){sim_join} "sim" (a value or a collision piece of a module's simulation model that its CAD record does not ask for){stage_motion}; or
   the tools ("tool": the runner of the simulator, an artifact of its physics, the planner of the arm, the build that
   makes a model's collision pieces from its CAD, another tool of the flow), when the design is in order and a tool
   mishandles it; or "unknown". A cause is "confirmed" only when files you name show it (the file and what it says);
   what you conclude without such a file is a "candidate".
4. For a cause in the design: the change request to the agent of that stage (and module). That agent has not seen this
   run: say what was observed, with the measured facts, what in its record causes it, what to change and what must stay
   as it is. Ask for the result and leave the way to it to that agent, unless the evidence fixes the way. Do not name
   the reader in the request: the flow addresses it. Stage 2 draws nothing for a module whose CAD the person gave
   (`cad_given` in `modules`): a request about its CAD is read by the agent of its model, where a given CAD is corrected.
5. Questions for the person: a fact the change needs that no file shows (a dimension or a behaviour of the real device,
   which of two readings is meant). One line each: what you ask, and why the change needs it. Do not guess such a fact,
   and do not ask what the files answer.
Findings with one cause are one entry; a finding that only follows from another one (an item displaced earlier, a row
that fails because the one before it failed) joins the entry of its cause. A cause in the tools gets no request: it is
listed apart and never sent to a design agent. The other open problems of the project and the events the review released
(`context`) are not yours to diagnose; say so in `why` when one of them shares the cause of an entry.

This session may cost at most {cap:g} USD. Begin with the findings that stop the batch earliest and answer before the
budget runs out: a finding you could not look into gets an entry of its own with the cause "unknown".

Answer with JSON only, in this form:
{{"entries": [{{"findings": ["<id>"], "title": "<a few words>",
  "what": {{"text": "<what happened, where and when>", "frames": ["<path of a frame or a sheet>"]}},
  "reference": {{"text": "<what the reference shows at this step: the photo, the second of the video, the sentence>", "differs": "<how the model differs>"}} or null,
  "cause": {{"origin": "design" or "tool" or "unknown", "stage": "requirements" or "concept" or "plan" or "cad" or "sim"{or_motion} or null,
            "module": "<id of the module>" or null, "tool": "runner" or "physics" or "planner" or "build" or "other" or null,
            "certainty": "confirmed" or "candidate", "why": "<the reasoning, in a few sentences>",
            "evidence": [{{"file": "<path from the project folder>", "says": "<what it says>"}}]}},
  "request": "<the change request>" or null,
  "questions": [{{"text": "<the question>", "why": "<why the change needs it>"}}]}}]}}
Every finding below belongs to exactly one entry.

Findings:
{findings}
{answers}
Files of the project (paths from the project folder):
{files}
"""
MOTION = ("how the joints, bodies and items in it moved in the run (`motion`, from the runner's record of every frame, which is too large to read: "
          "each at the moments of the frames and where it stood farthest from its place; for an item also `off_plan_mm`, how far it is from where "
          "the plan has it on what carries it then, `plan_on`), ")
TWIN = ("The set-up is an existing device: the person gave {sources} of it (`reference` in the evidence).",
        "; below them frames of the real video at the seconds the plan took the operation from, and on to where the next operation begins",
        "What the reference shows at the matching step (the photo, the second of the real video, the sentence of the description) and how "
        "the model differs from it: which part or tool does the step, from which side, how far, in which order, and where the items are "
        "before and after. A model that fails may do the step another way than the device does, and what the plan says of the video is a "
        "reading of it that can be wrong: look at the single frames of the real video of the step yourself (they are larger than the tiles of "
        "the sheet). null when the reference does not show the step.")
BUILD = ("The set-up is a new design: there is no real device to compare it with.", "",
         "Leave `reference` null: there is no real device.")


def read(f: Path) -> dict:
    try:
        doc = RI.read_json(f)
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def folder(p: Path, version) -> Path:
    return p / "system" / "diagnosis" / str(version)


def inside(p: Path, rel) -> bool:
    try:
        f = (p / str(rel)).resolve()
        return bool(rel) and f.is_relative_to(p.resolve()) and f.is_file()
    except (OSError, ValueError):
        return False


def run_s(t, cuts):
    if not isinstance(t, (int, float)):
        return None
    if not cuts:
        return round(float(t), 3)
    at = 0.0
    for a, b in cuts:
        if a - 1e-6 <= t <= b + 1e-6:
            return round(at + t - a, 3)
        at += b - a
    return None


def plan_s(t: float, cuts) -> float:
    at = 0.0
    for a, b in cuts or []:
        if t <= at + b - a + 1e-6:
            return a + max(0.0, t - at)
        at += b - a
    return cuts[-1][1] if cuts else float(t)


def rows_at(steps: list, t) -> list:
    return [s["n"] for s in steps if isinstance(t, (int, float)) and s["start_s"] - 1e-6 <= t <= s["start_s"] + s["seconds"] + 1e-6][-1:]


def names(sub: dict, owners: dict, seats: dict) -> tuple[dict, dict, set]:
    joints, bodies, el = {}, {}, sub["elements"]
    for x in sub["events"]:
        if x.get("module") and x.get("joint"):
            joints.setdefault(x["module"], set()).add(str(x["joint"]))
        for y in [x.get("a"), x.get("b"), *(t.get("body") for t in x.get("touched") or [] if isinstance(t, dict))]:
            art, _, link = str(y or "").partition("/")
            if link and owners.get(art):
                bodies.setdefault(owners[art], set()).add(link)
    if el.get("module"):
        joints.setdefault(el["module"], set()).update([str(el["joint"])] if el.get("joint") else [])
        bodies.setdefault(el["module"], set()).update([str(el["body"])] if el.get("body") else [])
    for m in (m for row in sub["plan"] for m in row.get("moves") or [] if isinstance(m, dict) and m.get("module") and m.get("joint")):
        joints.setdefault(m["module"], set()).add(str(m["joint"]))
    for c in (seats.get(str(row[k]).split(".")[0]) or {} for row in sub["plan"] for k in ("from_seat", "to_seat") if row.get(k)):
        if c.get("module") and c.get("body"):
            bodies.setdefault(c["module"], set()).add(str(c["body"]))
    return joints, bodies, {str(x["articulation"]) for x in sub["events"] if x.get("kind") == "loose_part" and x.get("articulation")}


def given_cad(p: Path, mods: dict) -> set:
    return {i for i, m in mods.items() if m.get("folder") and not RI.create_from(p / m["folder"]) and (p / m["folder"] / "cad").is_dir()}


def model_of(p: Path, mods: dict, joints: dict, bodies: dict) -> dict:
    given = given_cad(p, mods)
    out = {}
    for mid in sorted({*joints, *bodies}):
        m = mods.get(mid) or {}
        sim, cad = m.get("sim") or {}, m.get("cad") or {}
        rep = read(p / sim["report"]) if sim.get("report") else {}
        dyn = (rep.get("dynamics") or {}).get("joints") or {}
        out[mid] = {"name": m.get("name"), "model": sim.get("report"), "cad_record": cad.get("trace"), "cad_given": mid in given,
                    "joints": [{**{k: j.get(k) for k in ("name", "type", "parent", "child", "limits", "home", "status")}, "values": dyn.get(j["name"])}
                               for j in rep.get("joints") or [] if isinstance(j, dict) and (j.get("name") in joints.get(mid, ()) or j.get("child") in bodies.get(mid, ()))],
                    "bodies": {b: {"parts": len(v.get("leaf_names") or []), "part_names": (v.get("leaf_names") or [])[:12], "status": v.get("status")}
                               for b, v in (rep.get("bodies") or {}).items() if b in bodies.get(mid, ()) and isinstance(v, dict)},
                    "pending": rep.get("pending") or [], "assumptions": rep.get("assumptions") or []}
    return out


def _turn(A: list, B: list) -> float:
    tr = sum(A[i][k] * B[i][k] for i in range(3) for k in range(3))
    return round(math.degrees(math.acos(max(-1.0, min(1.0, (tr - 1) / 2)))), 2)


def _mul(A: list, B: list) -> list:
    return [[sum(A[i][k] * B[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def _back(A: list) -> list:
    R = [[A[j][i] for j in range(3)] for i in range(3)]
    return [[*R[i], -sum(R[i][k] * A[k][3] for k in range(3))] for i in range(3)] + [[0.0, 0.0, 0.0, 1.0]]


def planned(T: dict, way: list, owners: dict, cuts):
    ts, poses = T["t"], T.get("poses") or {}
    of_body = {(owners.get(str(path).split("/")[2]), label.split(".")[-1]): label for label, path in (T.get("bodies") or {}).items() if str(path).split("/")[2:3]}
    parts = []
    for s in way if isinstance(way, list) else []:
        on, t0 = s.get("on") or {}, run_s(s.get("t"), cuts)
        key = f"item:{on['item']}" if on.get("item") else f"arm:{on.get('body')}" if on.get("arm") else of_body.get((on.get("module"), on.get("body")))
        C = poses.get(key) if t0 is not None and s.get("pose") else None
        if isinstance(s.get("t"), (int, float)) and on.get("world") and s.get("pose"):
            parts.append((s["t"], None, s["pose"], "the world"))
        elif isinstance(s.get("t"), (int, float)):
            parts.append((s["t"], C, _mul(_back(C[min(len(ts) - 1, bisect.bisect_left(ts, t0))]), s["pose"]) if C else None,
                          f"item {on['item']}" if on.get("item") else " ".join(str(on[k]) for k in ("arm", "module", "body") if on.get(k))))

    def at(k: int):
        t = plan_s(ts[k], cuts)
        part = next((x for x in reversed(parts) if x[0] <= t + 1e-6), None)
        if not part or not part[2]:
            return None
        return (_mul(part[1][k], part[2]) if part[1] else part[2]), part[3]
    return at if parts else None


def track(T: dict, poses: list, times: list, joint: dict | None = None, plan=None) -> list:
    ts, P0 = T["t"], poses[0]
    ks = sorted({min(len(ts) - 1, bisect.bisect_left(ts, t)) for t in times})

    def off(k):
        got = plan(k) if plan else None
        return (round(1000 * math.dist([poses[k][i][3] for i in range(3)], [got[0][i][3] for i in range(3)]), 2), _turn(poses[k], got[0]), got[1]) if got else None

    def far(k, k0):
        return math.dist([poses[k][i][3] for i in range(3)], [poses[k0][i][3] for i in range(3)]) + _turn(poses[k], poses[k0]) / 1000

    def at(k):
        P, d = poses[k], [poses[k][i][3] - P0[i][3] for i in range(3)]
        if joint:
            turns = joint.get("type") in ("revolute", "continuous")
            return {"t_s": round(ts[k], 2), "travel": _turn(P, P0) if turns else round(1000 * sum(d[i] * a for i, a in enumerate(joint.get("axis") or [0, 0, 0])), 2),
                    "unit": "deg" if turns else "mm"}
        o = off(k)
        return {"t_s": round(ts[k], 2), "at_m": [round(P[i][3], 4) for i in range(3)], "moved_mm": round(1000 * math.hypot(*d), 2),
                "tilt_deg": round(math.degrees(math.acos(max(-1.0, min(1.0, sum(P[i][2] * P0[i][2] for i in range(3)))))), 2),
                **({"off_plan_mm": o[0], "off_plan_tilt_deg": o[1], "plan_on": o[2]} if o else {})}
    span = range(ks[0], ks[-1] + 1)
    worst = [max(span, key=lambda k: (off(k) or (-1.0,))[0])] if plan and not joint else []
    return [at(k) for k in sorted({*ks, max(span, key=lambda k: far(k, ks[0])), *worst})]


def motion(T: dict | None, sub: dict, owners: dict, joints: dict, bodies: dict, loose: set, times: list, ways: dict | None = None, cuts=None) -> dict | None:
    if not T or not times:
        return None
    arts = {mid: [a for a, m in owners.items() if m == mid] for mid in {*joints, *bodies}}
    items = {str(x.get("item")) for x in [*sub["events"], *sub["plan"], sub["elements"]] if x.get("item")} | {str(i) for i in sub["elements"].get("items") or []}
    out = {"joints": {}, "bodies": {}, "items": {}}
    for key, j in sorted((T.get("joints") or {}).items()):
        art, _, name = key.partition("/")
        mid = owners.get(art)
        if key in T.get("rel", {}) and (name in joints.get(mid, ()) or j.get("child") in bodies.get(mid, ())):
            out["joints"][f"{mid} {name}"] = track(T, T["rel"][key], times, j)
    for mid, names_ in bodies.items():
        for label, path in (T.get("bodies") or {}).items():
            if label.split(".")[-1] in names_ and str(path).split("/")[2:3] and str(path).split("/")[2] in arts[mid] and label in T.get("poses", {}):
                out["bodies"][f"{mid} {label.split('.')[-1]}"] = track(T, T["poses"][label], times)
    for label, path in (T.get("bodies") or {}).items():
        if str(path).split("/")[2:3] and str(path).split("/")[2] in loose and label in T.get("poses", {}):
            out["bodies"][f"{owners.get(str(path).split('/')[2]) or ''} {label} (loose)".strip()] = track(T, T["poses"][label], times)
    for i in sorted(items):
        if f"item:{i}" in T.get("poses", {}):
            out["items"][i] = track(T, T["poses"][f"item:{i}"], times, plan=planned(T, (ways or {}).get(i) or [], owners, cuts))
    return out if any(out.values()) else None


def findings(rep: dict, ver: dict, cmp_: dict, steps: list, d: dict) -> tuple[list, list]:
    rows = {s["n"]: s for s in steps}
    ops = {o["id"]: o for o in d.get("operations") or [] if isinstance(o, dict) and o.get("id")}
    failed, taken, out = rep.get("failed") or [], set(), []

    def plan(ns, also=()):
        ids = list(dict.fromkeys(i for i in [*also, *(rows[n].get("operation") for n in ns)] if i in ops))
        return {"rows": ns, "plan": [{k: rows[n].get(k) for k in ROW if rows[n].get(k) is not None} for n in ns],
                "operations": [{k: ops[i].get(k) for k in OPERATION if ops[i].get(k) is not None} for i in ids]}

    def of_rows(ev, named=()):
        return sorted({*(n for n in named if n in rows), *(x["row"] for x in ev if x.get("row") in rows),
                       *(n for x in ev if x.get("row") not in rows for n in rows_at(steps, x.get("t")))})
    current = (ver.get("isaac") or {}).get("current") and (ver.get("isaac") or {}).get("of") == rep.get("of")
    probs = [q for q in (ver.get("problems") or []) if q.get("found_at") == "isaac"] if current else []
    mine = {}
    for q in probs:
        said = " ".join(map(str, [q.get("reason"), *(q.get("follows") or [])]))
        mine[q["id"]] = [k for k, x in enumerate(failed) if k not in taken and x.get("what") and str(x["what"]) in said]
        taken.update(mine[q["id"]])
    for k, x in enumerate(failed):
        q = next((q for q in probs if k not in taken and x.get("row") in (q.get("rows") or [])
                  and x.get("module") == (q.get("elements") or {}).get("module")), None)
        if q:
            mine[q["id"]].append(k)
            taken.add(k)
    for q in probs:
        el, ev, back = q.get("elements") or {}, [failed[k] for k in sorted(mine[q["id"]])], q.get("back_to") or {}
        out.append({"id": q["id"], "key": q.get("key"), "kind": q.get("kind"), "severity": q.get("severity"), "reason": q.get("reason"), "elements": el,
                    "requirements": q.get("requirements") or [], **({"at_s": q["at_s"]} if q.get("at_s") is not None else {}),
                    "trace": {"origin": q.get("origin"), "stage": back.get("stage"), "module": back.get("module"), "why": back.get("why"), "cause": back.get("cause"),
                              "words": (q.get("fix") or {}).get("text") or q.get("no_fix"), "sent": q.get("sent") or [], "found_again": bool(q.get("found_again"))},
                    "events": ev, **plan(of_rows(ev, q.get("rows") or []), el.get("operations") or [el.get("operation")])})
    left = [x for k, x in enumerate(failed) if k not in taken]
    for k, x in enumerate(left if not current else [], 1):
        out.append({"id": f"R{k:02d}", "key": None, "kind": x.get("kind"), "severity": "fail", "reason": f"{x.get('what')}: {x.get('why')}",
                    "elements": {k_: x[k_] for k_ in ("module", "joint", "item", "operation") if x.get(k_)}, "requirements": [], "trace": None,
                    "events": [x], **plan(of_rows([x]), [x.get("operation")])})
    same = cmp_.get("applicable") and (cmp_.get("of") or {}).get("system") == rep.get("of")
    for o in (cmp_.get("operations") or []) if same else []:
        if isinstance(o, dict) and o.get("verdict") == "no" and o.get("id"):
            ns = [s["n"] for s in steps if s.get("operation") == o["id"]]
            out.append({"id": f"CMP:{o['id']}", "key": None, "kind": "differs_from_reference", "severity": "fail",
                        "reason": f"the comparison with the real device says the simulation does not reproduce {o['id']} ({o.get('text')}): {o.get('reason')}",
                        "elements": {"operation": o["id"]}, "requirements": [], "trace": None, "events": [],
                        "compare": {k: o.get(k) for k in ("sheet", "sim_t_s", "real_t_s", "evidence")}, **plan(ns[:1], [o["id"]])})
    return out, left if current else []


def moments(sub: dict, rows: dict, cuts) -> list[tuple[float, str]]:
    mine = [rows[n] for n in sub["rows"] if n in rows]
    at = sorted({round(t, 2) for x in sub["events"] for t in (run_s(x.get("t"), cuts), x.get("first_s"), x.get("deepest_s")) if isinstance(t, (int, float))}
                | {round(t, 2) for t in (run_s(v, cuts) for v in (sub.get("compare") or {}).get("sim_t_s") or []) if t is not None})
    if len(at) > AT_MAX:
        at = [at[round(k * (len(at) - 1) / (AT_MAX - 1))] for k in range(AT_MAX)]
    out = {}
    if mine:
        ends = ((run_s(mine[0]["start_s"], cuts), f"row {mine[0]['n']} starts"), (run_s(mine[-1]["start_s"] + mine[-1]["seconds"], cuts), f"row {mine[-1]['n']} ends"))
        out.update({round(t, 2): f"sim {t:g} s, {word}" for t, word in ends if t is not None})
    out.update({t: f"sim {t:g} s" for t in at})
    return sorted(out.items())


def real_times(ops: list, order: list) -> list:
    first = [(o.get("id"), ts[0]) for o in order if isinstance(o, dict) for ts in [CMP.times_of_real(o)] if ts]
    out = []
    for o in ops:
        ts = CMP.times_of_real(o)
        nxt = next((t for (i, _), (_, t) in zip(first, first[1:]) if i == o["id"]), None) if ts else None
        out += ts + ([round((ts[-1] + nxt) / 2, 2), nxt] if nxt is not None and nxt > ts[-1] else [])
    return list(dict.fromkeys(out))[:REAL_MAX]


def lead_s(home_i: Path, T: dict | None) -> float:
    if T and isinstance(T.get("rest"), (int, float)):
        return float(T["rest"])
    for e in (read(home_i / "results" / "motion_report.json").get("entries") or {}).values():
        if isinstance(e, dict) and isinstance((e.get("transfer") or {}).get("rest_s"), (int, float)):
            return float(e["transfer"]["rest_s"])
    return 0.0


def shots(p: Path, home: Path, sub: dict, sim: Path | None, real: Path | None, rows: dict, cuts, order: list, lead: float = 0.0) -> dict:
    name, fd = re.sub(r"[^A-Za-z0-9]+", "_", sub["id"]), home / "frames"
    sims = [(f, t, label) for k, (t, label) in enumerate(moments(sub, rows, cuts) if sim else []) for f in [fd / f"{name}_sim_{k}.jpg"]
            if VIDEO.frame_at(sim, t + lead, f, WIDTH)]
    ts = real_times(sub["operations"], order) if real else []
    reals = [(f, t, f"real {t:g} s") for k, t in enumerate(ts) for f in [fd / f"{name}_real_{k}.jpg"] if VIDEO.frame_at(real, t, f, WIDTH)]
    tiles = [[(f, label) for f, _, label in part[k:k + PER_ROW]] for part in (sims, reals) for k in range(0, len(part), PER_ROW)]
    sheet = fd / f"{name}.jpg"
    made = bool(tiles) and VIDEO.sheet(tiles, sheet)
    return {"sheet": sheet.relative_to(p).as_posix() if made else None,
            **{key: [{"file": f.relative_to(p).as_posix(), "t_s": t, "label": label} for f, t, label in part] for key, part in (("sim", sims), ("real", reals))}}


def overview(p: Path, home: Path, sim: Path) -> dict | None:
    out = home / "run_video"
    fr = VIDEO.read(out) or {}
    if fr.get("sha256") != RI.sha256(sim) or not fr.get("frames"):
        fr = VIDEO.frames(sim, out)
    rel = out.relative_to(p).as_posix()
    return {"frames": f"{rel}/frames.json", "every_s": fr.get("every_s"), "seconds": fr.get("duration_s"), "sheets": [f"{rel}/{s['file']}" for s in fr.get("sheets") or []],
            **({"note": fr["note"]} if fr.get("note") else {})} if fr.get("frames") else None


def reference(p: Path, doc: dict) -> dict | None:
    if doc.get("goal") != "twin":
        return None
    fr, desc = VIDEO.read(p / "input" / "video") or {}, p / "input" / "workflow.md"
    pics = [f for d in [p / "input" / "files", *(p / m["folder"] / "picture" for m in doc.get("modules") or [] if m.get("folder"))] if d.is_dir()
            for f in sorted(d.glob("*")) if f.suffix.lower() in RI.PICTURE_EXT]
    out = {"description": "input/workflow.md" if desc.is_file() and desc.read_text(encoding="utf-8").strip() else None,
           "video": {"file": f"input/files/{fr['video']}", "frames": "input/video/frames.json", "every_s": fr.get("every_s"),
                     "sheets": [f"input/video/{s['file']}" for s in fr.get("sheets") or []]} if fr.get("frames") else None,
           "pictures": [f.relative_to(p).as_posix() for f in pics]}
    return out if any(out.values()) else None


def answers(home: Path) -> list:
    return [a for a in read(home / "answers.json").get("answers") or [] if isinstance(a, dict) and a.get("text")]


def evidence(p: Path) -> dict:
    doc, home_i = read(p / "project.json"), p / "system" / "isaac"
    rep, job = read(home_i / "report.json"), read(home_i / "job" / "job.json")
    out = {"schema": "cadtwin.diagnosis.evidence.v1", "time": RI.now(), "of": {"system": rep.get("of"), "report": None}, "goal": doc.get("goal"), "findings": [], "note": None}
    if not rep or rep.get("of") is None:
        return {**out, "note": "no report of a run of Isaac Sim that says which system it ran (system/isaac/report.json)"}
    out["of"]["report"] = RI.sha256(home_i / "report.json")[:12]
    steps = [s for s in read(p / "system" / "workflow.json").get("steps") or []
             if isinstance(s.get("start_s"), (int, float)) and isinstance(s.get("seconds"), (int, float)) and s.get("n") is not None]
    d, ver, cmp_ = read(p / "concept" / "design.json"), read(p / "system" / "verification.json"), read(home_i / "compare.json")
    subs, left = findings(rep, ver, cmp_, steps, d)
    if not subs:
        return {**out, "note": "the run has no failed row and the comparison no operation it does not reproduce"}
    home = folder(p, rep["of"])
    home.mkdir(parents=True, exist_ok=True)
    mods = {m["id"]: m for m in doc.get("modules") or [] if isinstance(m, dict) and m.get("id")}
    owners = {art: mid for e in job.get("entries") or [] for art, mid in (e.get("owners") or {}).items()}
    ref, cuts, rows = reference(p, doc), rep.get("windows") or [], {s["n"]: s for s in steps}
    seats = {k: v for k, v in (read(p / "system" / "scene.json").get("seats") or {}).items() if isinstance(v, dict)}
    sim = next((f for f in (home_i / "workflow.mp4", home_i / "results" / "system.mp4") if f.is_file()), None) if VIDEO.ffmpeg() else None
    real = p / ref["video"]["file"] if ref and ref.get("video") and VIDEO.ffmpeg() else None
    record = home_i / "results" / "system_timeline.json"
    T = read(record) if record.is_file() else None
    lead = lead_s(home_i, T)
    if T:
        T["t"] = [t - lead for t in T["t"]]
    ways = read(p / "system" / "workflow.json").get("tracks") or {}
    for s in subs:
        named = names(s, owners, seats)
        s["model"] = model_of(p, mods, *named[:2])
        s["motion"] = motion(T, s, owners, *named, [t for t, _ in moments(s, rows, cuts)], ways, cuts)
        s["frames"] = shots(p, home, s, sim, real if real and real.is_file() else None, rows, cuts, d.get("operations") or [], lead)
    T = None
    earlier = sorted(f.relative_to(p).as_posix() for f in (p / "system" / "diagnosis").glob(f"*/{FILE}") if f.parent != home)
    out |= {"noise_mm": rep.get("noise_mm"), "counts": rep.get("counts"),
            "run": {"video": sim.relative_to(p).as_posix() if sim else None, "windows": cuts or None, "overview": overview(p, home, sim) if sim else None,
                    "frame_record": record.relative_to(p).as_posix() if record.is_file() else None, "lead_s": lead,
                    "note": None if sim else VIDEO.NO_FFMPEG if not VIDEO.ffmpeg() else "the run left no video (the runner renders one only when asked): no frames"},
            "reference": ref, "findings": subs,
            "context": {"released": [{"id": x.get("id"), "kind": x.get("kind"), "what": x.get("what"), "row": x.get("row"),
                                      "review": (x.get("released") or {}).get("reason")} for x in rep.get("released") or []],
                        "problems": [{"id": q.get("id"), "found_at": q.get("found_at"), "kind": q.get("kind"), "reason": str(q.get("reason"))[:400],
                                      "back_to": {k: (q.get("back_to") or {}).get(k) for k in ("stage", "module")}}
                                     for q in ver.get("problems") or [] if q.get("found_at") != "isaac"],
                        "failed_rows_without_a_problem": left, "skipped": len(rep.get("skipped") or [])},
            "earlier_diagnoses": earlier, "answers": answers(home),
            "files": ["concept/design.json (requirements, modules, seats, items, operations" + (", the plan and its evidence)" if ref else ")"),
                      "system/workflow.json (the batch row by row: `steps`, the tracks of the items, the arm)", "system/scene.json (the modules in the space, the checks)",
                      "system/verification.json (`problems`: the trace)", "system/isaac/report.json (ran, skipped, events, released, failed)",
                      "system/isaac/results/motion_report.json (the runner's rows: `drives`, `carries`, `collisions`, `loose` of each entry)",
                      "system/isaac/job/job.json (what the run was asked)",
                      *(["system/motion/motion.py (the design's own motion script: the steps of the rows marked `generated`)",
                         "system/motion/checked.json (what of its steps was used)"] if MOTIONS.active(p) else []),
                      *(f"{m[k][f]} ({word} of {m['id']})" for m in mods.values() for k, f, word in (("cad", "trace", "the CAD record"), ("sim", "report", "the model"))
                        if (m.get(k) or {}).get(f)), *earlier]}
    text = json.dumps(shared(out), ensure_ascii=False, indent=1)
    (home / "evidence.json").write_text(re.sub(r"\[\s+((?:-?[\d.e+-]+,\s+)*-?[\d.e+-]+)\s+\]", lambda m: "[" + " ".join(m.group(1).split()) + "]", text), encoding="utf-8")
    return out


def shared(ev: dict) -> dict:
    subs, mods = ev["findings"], {}
    for s in subs:
        for mid, m in s["model"].items():
            x = mods.setdefault(mid, {**{k: m[k] for k in ("name", "model", "cad_record", "cad_given", "pending", "assumptions")}, "joints": {}, "bodies": {}})
            x["joints"].update({j["name"]: j for j in m["joints"]})
            x["bodies"].update(m["bodies"])

    def short(s):
        said = str(s.get("reason") or "").rstrip(".")
        t = s.get("trace")
        return {**{k: v for k, v in s.items() if k not in ("plan", "operations")}, "reason": said[:300] + (" ..." if len(said) > 300 else ""),
                "operations": [o["id"] for o in s["operations"]], "events": [{k: v for k, v in x.items() if k != "review"} for x in s["events"]],
                "model": {mid: {"joints": [j["name"] for j in m["joints"]], "bodies": list(m["bodies"])} for mid, m in s["model"].items()},
                "trace": t and {**t, "words": str(t["words"]).replace(said, "(the finding)") if said and t.get("words") else t.get("words")}}
    ctx = ev["context"]
    return {**{k: v for k, v in ev.items() if k not in ("findings", "context")}, "modules": mods, "operations": {o["id"]: o for s in subs for o in s["operations"]},
            "rows": {r["n"]: r for s in subs for r in s["plan"]}, "findings": [short(s) for s in subs],
            "context": {**ctx, "released": [{**x, "review": str(x.get("review") or "")[:200]} for x in ctx["released"]]}}


def ask(project: Path, model: str, prompt: str, rec: Path) -> tuple[str | None, float | None, str | None]:
    if not REV.enabled() or model not in RI.MODELS:
        return None, None, "the review agents are off (SHAPE_REVIEW)" if not REV.enabled() else f"unknown model {model}"
    return REV._ask(project, model, prompt, rec, cap=CAP_USD, turns=TURNS)


def stage_words() -> dict:
    if not MOTIONS.enabled():
        return {"sim_join": " or", "stage_motion": "", "or_motion": ""}
    return {"sim_join": ",", "or_motion": ' or "motion"',
            "stage_motion": " or\n   \"motion\" (the design's own motion script, system/motion/motion.py: the steps it gives a row "
                            "marked `generated`, whose\n   module's own sequence has none, when the module's joints are in order and "
                            "the steps the script gives them are wrong)"}


def target(stage: str, module, mods: dict, given: set) -> tuple[tuple | None, str | None]:
    cmd = STAGES[stage]
    if cmd in ("concept", "motion"):
        return (cmd, None), None
    if module not in mods:
        return None, "the cause names no module of the design: no change can be sent for it"
    return ("sim" if module in given else cmd, module), None


def entry(p: Path, x: dict, subs: list, mods: dict, given: set, n: int) -> dict:
    c = x.get("cause") if isinstance(x.get("cause"), dict) else {}
    origin = c.get("origin") if c.get("origin") in ("design", "tool", "unknown") else "unknown"
    stage = c.get("stage") if origin == "design" and c.get("stage") in STAGES else None
    origin = "unknown" if origin == "design" and stage is None else origin
    shown = [{"file": str(e["file"]), "says": str(e.get("says") or "")[:600]} for e in c.get("evidence") or [] if isinstance(e, dict) and inside(p, e.get("file"))]
    sure = origin != "unknown" and c.get("certainty") == "confirmed" and bool(shown)
    words = str(x.get("request") or "").strip() if origin == "design" and isinstance(x.get("request"), str) else ""
    cmd, why_not = target(stage, c.get("module"), mods, given) if words else (None, None)
    what, ref = x.get("what") if isinstance(x.get("what"), dict) else {}, x.get("reference") if isinstance(x.get("reference"), dict) else None
    eid = f"D{n:02d}"
    request = {"stage": cmd[0], "module": cmd[1], "args": ["--reply"],
               "text": ("" if sure else CANDIDATE) + words + ("" if words[-1] in ".!?" else ".") + CLOSE} if cmd else None
    return {"id": eid, "title": str(x.get("title") or subs[0]["reason"])[:160], "findings": [s["id"] for s in subs], "problems": [s["key"] for s in subs if s.get("key")],
            "what": {"text": str(what.get("text") or "")[:3000], "rows": sorted({n_ for s in subs for n_ in s["rows"]}),
                     "operations": list(dict.fromkeys(o["id"] for s in subs for o in s["operations"])),
                     "modules": sorted({m for s in subs for m in [s["elements"].get("module"), *s.get("model", {})] if m}),
                     "frames": [str(f) for f in what.get("frames") or [] if inside(p, f)], "sheets": [s["frames"]["sheet"] for s in subs if (s.get("frames") or {}).get("sheet")]},
            "reference": {"text": str(ref.get("text") or "")[:2000], "differs": str(ref.get("differs") or "")[:2000]} if ref and (ref.get("text") or ref.get("differs")) else None,
            "cause": {"origin": origin, "stage": stage, "module": c.get("module") if c.get("module") in mods else None,
                      "tool": (c.get("tool") if c.get("tool") in TOOLS else "other") if origin == "tool" else None,
                      "certainty": "confirmed" if sure else "candidate", "why": str(c.get("why") or "")[:3000], "evidence": shown},
            "request": request, "no_request": None if request else why_not if why_not else
            "a cause in the tools is not sent to a design agent" if origin == "tool" else "no cause in the design was found" if origin == "unknown" else "the session wrote no request",
            "questions": [{"id": f"{eid}.Q{k}", "text": str(q["text"])[:600], "why": str(q.get("why") or "")[:600]}
                          for k, q in enumerate((q for q in x.get("questions") or [] if isinstance(q, dict) and q.get("text")), 1)],
            "trace": [{"problem": s["id"], "stage": s["trace"].get("stage"), "module": s["trace"].get("module"),
                       "agrees": bool(cmd) and (s["trace"].get("stage"), s["trace"].get("module")) == cmd} for s in subs if s.get("trace")]}


def parse(p: Path, text: str | None, ev: dict, mods: dict, given: set) -> list[dict]:
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        got = json.loads(m.group(0)) if m else {}
    except ValueError:
        got = {}
    subs = {s["id"]: s for s in ev["findings"]}
    alias = {**{s["key"]: s["id"] for s in subs.values() if s.get("key")}, **{i: i for i in subs}}
    out, seen = [], set()
    for x in (got.get("entries") or []) if isinstance(got, dict) else []:
        ids = list(dict.fromkeys(alias[str(i)] for i in (x.get("findings") or [] if isinstance(x, dict) else []) if str(i) in alias and alias[str(i)] not in seen))
        if ids:
            seen.update(ids)
            out.append(entry(p, x, [subs[i] for i in ids], mods, given, len(out) + 1))
    for s in subs.values():
        if s["id"] not in seen:
            out.append({**entry(p, {"cause": {"origin": "unknown", "why": "the diagnosis session gave no entry for this finding"}}, [s], mods, given, len(out) + 1),
                        "not_diagnosed": True})
    return out


def page(doc: dict) -> str:
    L = [f"# Diagnosis of the Isaac Sim run of system {doc['of']['system']}", "",
         f"{doc['time']}, {doc.get('model')}, " + (f"{doc['cost_usd']:.2f} USD" if isinstance(doc.get("cost_usd"), (int, float)) else "cost not known")
         + (f"; {doc['error']}" if doc.get("error") else "") + (f". {doc['note']}" if doc.get("note") else "."), ""]
    for e in doc["entries"]:
        c = e["cause"]
        where = f"{c['stage']}" + (f" of {c['module']}" if c.get("module") else "") if c["origin"] == "design" else f"the tools ({c['tool']})" if c["origin"] == "tool" else "unknown"
        L += [f"## {e['id']} {e['title']}", "", f"Findings: {', '.join(e['findings'])}" + (f"; rows {', '.join(map(str, e['what']['rows']))}" if e["what"]["rows"] else ""), "",
              e["what"]["text"] or "(no description)", *(f"![{f}]({'../../../' + f})" for f in e["what"]["sheets"]), ""]
        if e["reference"]:
            L += [f"Reference: {e['reference']['text']}", "", f"The model differs: {e['reference']['differs']}", ""]
        L += [f"Cause ({c['certainty']}): {where}. {c['why']}", *(f"- `{x['file']}`: {x['says']}" for x in c["evidence"]), ""]
        L += [f"Request to `{e['request']['stage']}" + (f" {e['request']['module']}" if e["request"]["module"] else "") + "`:", "", "> " + e["request"]["text"].replace("\n", "\n> "), ""] \
            if e["request"] else [f"No request: {e['no_request']}.", ""]
        L += [*(f"- Question {q['id']}: {q['text']} ({q['why']})" for q in e["questions"]), ""] if e["questions"] else []
    return "\n".join(L)


def run(p: Path, model: str, log=print) -> dict | None:
    ev = evidence(p)
    if not ev["findings"]:
        log(f"Diagnosis: nothing to diagnose ({ev['note']}).")
        return None
    home, doc, ref = folder(p, ev["of"]["system"]), read(p / "project.json"), ev.get("reference")
    mods = {m["id"]: m for m in doc.get("modules") or [] if isinstance(m, dict) and m.get("id") and m.get("folder")}
    given = given_cad(p, mods)
    about, real, task = TWIN if ref else BUILD
    told = "".join(f"- {a.get('question')}: {a.get('asked') or ''} The person answered: {a['text']}\n" for a in ev["answers"])
    prompt = PROMPT.format(about=about.format(sources=", ".join(k for k in ("description", "video", "pictures") if ref.get(k))) if ref else about,
                           real=real if ref and ref.get("video") else "", task=task, evidence=(home / "evidence.json").relative_to(p).as_posix(), cap=CAP_USD,
                           motion=MOTION if ev["run"].get("frame_record") else "", **stage_words(),
                           findings="\n".join(f"- {s['id']} ({s['kind']}" + (f", rows {', '.join(map(str, s['rows']))}" if s["rows"] else "") + f"): {str(s['reason'])[:500]}"
                                              + (f" Sheet: {s['frames']['sheet']}" if s["frames"]["sheet"] else "") for s in ev["findings"]),
                           answers=("\nAnswers of the person to questions of an earlier diagnosis of this run (facts: use them):\n" + told) if told else "",
                           files="\n".join(f"- {f}" for f in ev["files"]))
    n = len(list(home.glob("session_*.json"))) + 1
    log(f"Diagnosis of {len(ev['findings'])} findings of the Isaac Sim run by a new {model} session, at most {CAP_USD:g} USD, no time limit")
    text, cost, err = ask(p, model, prompt, home / f"session_{n}.json")
    entries = parse(p, text, ev, mods, given)
    out = {"schema": SCHEMA, "time": RI.now(), "of": ev["of"], "model": RI.MODELS.get(model), "cost_usd": cost, "error": err, "session": f"session_{n}.json",
           "note": None if ev["run"]["video"] else ev["run"]["note"], "evidence": "evidence.json", "entries": entries,
           "tools": [e["id"] for e in entries if e["cause"]["origin"] == "tool"], "questions": sum(len(e["questions"]) for e in entries),
           "answers": [a.get("question") for a in ev["answers"]]}
    RI.write_json(home / f"session_{n}.json", {"time": out["time"], "model": out["model"], "cost_usd": cost, "error": err, "prompt": prompt, "answer": text})
    if (home / FILE).is_file():
        os.replace(home / FILE, home / f"diagnosis_{n - 1}.json")
    RI.write_json(home / FILE, out)
    (home / "diagnosis.md").write_text(page(out), encoding="utf-8")
    sent = sum(bool(e["request"]) for e in entries)
    log(f"Diagnosis: {len(entries)} entries for {len(ev['findings'])} findings, {sent} with a change request, {len(out['tools'])} in the tools, "
        f"{out['questions']} question{'s' * (out['questions'] != 1)}" + (f", {cost:.2f} USD" if isinstance(cost, (int, float)) else "") + (f"; {err}" if err else "") + f" ({(home / FILE).relative_to(p).as_posix()})")
    return out


def ran(p: Path):
    return read(p / "system" / "isaac" / "report.json").get("of")


def state(p: Path) -> dict | None:
    version = ran(p)
    f = folder(p, version) / FILE
    doc = read(f) if version else {}
    if not doc.get("entries"):
        return None
    try:
        now = RI.sha256(p / "system" / "isaac" / "report.json")[:12]
    except OSError:
        now = None
    e = doc["entries"]
    return {"file": f.relative_to(p).as_posix(), "time": doc.get("time"), "of": doc.get("of"), "current": (doc.get("of") or {}).get("report") == now,
            "entries": len(e), "requests": sum(bool(x.get("request")) for x in e), "tools": len(doc.get("tools") or []), "questions": doc.get("questions") or 0,
            "cost_usd": doc.get("cost_usd"), "error": doc.get("error")}


def answer(p: Path, given: dict, by: str) -> list[str]:
    home = folder(p, ran(p))
    asked = {q["id"]: q for e in read(home / FILE).get("entries") or [] for q in e.get("questions") or []}
    rows = {a.get("question"): a for a in answers(home)}
    took = [k for k, v in given.items() if k in asked and str(v or "").strip()]
    rows.update({k: {"question": k, "asked": asked[k]["text"], "text": str(given[k]).strip(), "by": by, "time": RI.now()} for k in took})
    if took:
        RI.write_json(home / "answers.json", {"answers": list(rows.values())})
    return took


def entries(p: Path, ids: str) -> dict:
    by_id = {e["id"]: e for e in read(folder(p, ran(p)) / FILE).get("entries") or []}
    return {i: by_id[i] for i in str(ids).split("+") if i in by_id}


def diagnosed(p: Path) -> Path:
    if (p / "system" / "isaac" / "report.json").is_file() or not (p / "_old").is_dir():
        return p / "system"
    old = sorted((q for q in (p / "_old").glob("system_*") if (q / "isaac" / "report.json").is_file()), key=lambda q: q.name)
    return old[-1] if old else p / "system"


def sent(p: Path, ids: str, words: str) -> dict:
    home = diagnosed(p)
    version = read(home / "isaac" / "report.json").get("of")
    by_id = {e["id"]: e for e in read(home / "diagnosis" / str(version) / FILE).get("entries") or []}
    by_id = {i: by_id[i] for i in str(ids).split("+") if i in by_id}
    flat = " ".join(str(words or "").split())
    return {"of": version, "entries": {i: ("as_drafted" if (e.get("request") or {}).get("text") and " ".join(e["request"]["text"].split()) in flat else "edited")
                                       for i, e in by_id.items()}, **({"answers": True} if FACTS in flat else {})}


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    p = Path(argv[0]).resolve()
    doc = run(p, read(p / "project.json").get("model") or "opus")
    return 0 if doc and not doc.get("error") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
