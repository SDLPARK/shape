"""Geometry check of one STEP assembly, for the agent while it draws and for the tool afterwards. Needs OCP.

    python check_cad.py model.step [trace.json] [--envelope W,D,H[,X,Y]] [--seats seats.json] [--concept concept.json] [--json out.json]

It reports what can be read off the drawn pose: solids that are not valid, solids that overlap, parts that touch
nothing, part names used twice, with a trace file parts and requirements the trace leaves out, and with --envelope
parts that reach out of the room the module may fill (mm: width, depth, height and the centre of its footprint; the
up axis is read from cad_revisions.json next to the trace, else +Z). With --seats (a list of {id, shape, size_mm,
at_mm}: an item that is not drawn, standing upright with the centre of its bottom at at_mm, +Z up; `riders` [{item,
shape, size_mm, at_mm}]: what stands on it at some moment, at_mm from the centre of its bottom; `clearance_mm`; `fit_mm`) it sets
each item on its seat with what stands on it and reports seats where a part is in their place, seats with nothing
under or around the item, parts no motion moves that are nearer to them than the clearance without touching, and
parts no motion moves that stand beside the item nearer than the placing allowance (`fit_mm`: how far off the item
may be when it is put there; 1 mm when the seat gives none): nothing puts an item down exactly, so such a place
cannot be loaded. With a trace it lists the seats `fits` says nothing about (`fits`: [{seat, parts, closes, room_mm,
lead_in_mm, how}], what carries, locates or holds the item there; `closes` names the motions that close parts on the
item and open them again, as jaws and clamps do: only their parts may stand nearer than the allowance; `pose` says where
the motions stand while the item is there when a motion brings what carries it, and the seat is looked at with the parts
there; `on` names the seat whose item it stands on).
A seat with `hand` ({closing, fingers, body}: the directions a gripper may close along, and [along, across, from, to] of
its fingers and of its body, from the item's top, in mm) is one an arm takes from above: parts that stay there are listed.
With a trace it also reads what the trace says beyond the parts: a bought part without its maker, number and page, a
route (cable, hose) that names a part the CAD does not have, a route that hangs in the air (`lines_in_the_air`: a stretch
longer than FREE_SPAN_MM where its centre line is farther than its radius and REST_MM from every solid that is not a
line, or longer than FREE_SHEATH_MM where only its own jacket, conduit or carrier lies there), a route that does not end at the
part it names (`lines_off_their_port`) or is too short for a motion between its ends (`lines_too_short`), and for every motion of `explain.motions` (parts, axis,
point_mm, range in mm or deg from the drawn pose, all in the coordinates of the STEP file) it moves those parts to the
ends and the middle of the range and reports where they then overlap a part that stays, or leave the envelope. With
--concept (`{"motions": [names], "connections": [ids], "operations": [{id, seconds, wait_s, repeat, ...}], "components":
[ids], "components_from_asset": [{id, ...}]}`, what stage 1 gave the module) it lists the motions the trace does not
explain, the connections no route carries, the operations no step of the explanation carries out, the steps that move
a part without a target, the components no part belongs to (one that comes with the module's robot asset is listed
apart and not missed), the operations whose steps do not state the time the concept fixes for them (seconds + wait_s),
and the operations of a repeat that the explanation carries out more than once. When the concept carries `safety`
([{id, text}], the safety notes of the description) it lists the notes that the record does not answer (`safety` of the
trace: {note, parts or caution, how}) and a missing statement of `access` ({assembly, maintenance}). When it carries `ways`
([{id, name, principle}], the ways of working the concept chose for the module) it lists those that no parts of the record
carry out (`ways` of the trace: {id, parts, how}). `criteria` rolls the
findings up under what a review of an embodiment design asks (function, motion, layout, interfaces, drive, safety, access,
simplification), and `detail_scope` says what the CAD covers and what it leaves to a manufacturing design. It reads `openings` (a way through the module that must be free: {id, what, from_mm, to_mm, diameter_mm,
closed_by}) and lists those a solid blocks, and `margins` (a requirement with a number: {requirement, what, needs, has,
unit, sense "at_least" | "at_most"}) and lists those the design falls short of. `motion_checks` says for every motion
what was looked at; a motion that could not be looked at is listed under `not_checked`, never counted as free.
`scope` says what the check covers. It says nothing about strength or fabrication.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import math
import sys
from collections import Counter
from pathlib import Path

TOUCH_MM = 0.5  # two solids closer than this count as touching
FIT_MM = 1.0
REST_MM, FREE_SPAN_MM, LINE_STEP_MM, BEND_MM = 3.0, 50.0, 10.0, 30.0
FREE_SHEATH_MM = 500.0  # what a line may cross in a jacket or a conduit that nothing else holds
POSES, TURN = 5, 12
STRIDE = 15.0
SCOPE = ["as drawn: every pair of solids for overlap, every part for contact with another, every part against the module's envelope",
         f"each motion alone, the other parts as drawn, at {POSES} places of its range (both ends and between; a rotation without ends "
         f"and an orbit at {TURN} places of one turn); a motion named in `with` moves with the one it names",
         f"the steps in their order, with each motion starting where the previous steps left it and simultaneous steps (`beside`) running together, at intervals of {STRIDE:g} mm or degrees along each step",
         "each opening: points along its line and on a ring around it against every solid that does not close it",
         f"each cable and hose as drawn: points every {LINE_STEP_MM:g} mm of its route against every solid that is not a line; a stretch "
         f"longer than {FREE_SPAN_MM:g} mm farther than {REST_MM:g} mm beyond its radius from all of them hangs in the air, and so does one longer than {FREE_SHEATH_MM:g} mm that only its own jacket, conduit or carrier holds; a tie that "
         "only lines hold is no support. Its two ends against the parts they name, and its length against how far those go apart at the "
         "ends of the motions between them",
         "each margin: the number the design reaches against the number the requirement needs, as the trace states them",
         "each seat: the item and whatever stands on it at some point during the batch, checked against every solid, either as drawn or with "
         "motions in the positions `fits` gives for that moment. The check flags any part that no motion moves if it comes closer to them than "
         "the clearance allows without touching them. How close a moving part passes to an item is checked at the system level, where the tool "
         "knows which body holds which item and when",
         "each seat: the item wider by the placing allowance on every side, from that far above its bottom up, against every part no "
         "motion moves: a place that leaves the item less room cannot be loaded by what puts the item there. A part that stays and lies on top of an "
         "item with another place to go is listed; one that `goes_with` the item is taken to be away with it. The lead-in at the mouth "
         "of a place and how wide jaws open are stated in `fits`, not measured",
         "each seat an arm takes from above: the room of the gripper's fingers and of its body round the item (`hand`), along the closing direction "
         "that meets least, against every part no motion moves",
         "not looked at: the places between those of a motion, two motions away from the drawn pose at once, a motion of type other, "
         "cables and hoses that bend, strength, the tolerances of made parts and how a part is made"]
MODELS = ("official", "supplied", "library", "generated", "designed")  # where the shape of a part comes from
OVERLAP_MM3, OVERLAP_SHARE = 1.0, 0.005
UP = {"+Z": ((1, 0, 0), (0, 1, 0), (0, 0, 1)), "-Z": ((1, 0, 0), (0, -1, 0), (0, 0, -1)),
      "+Y": ((1, 0, 0), (0, 0, -1), (0, 1, 0)), "-Y": ((1, 0, 0), (0, 0, 1), (0, -1, 0)),
      "+X": ((0, 0, -1), (0, 1, 0), (1, 0, 0)), "-X": ((0, 0, 1), (0, 1, 0), (-1, 0, 0))}


def outside(boxes: list, env: list, up: str = "+Z", room: list | None = None) -> tuple[list, list]:
    """(room, parts that reach out of it)."""
    m = UP.get(up, UP["+Z"])
    turned = []
    for name, b in boxes:
        c = [[sum(m[r][k] * b[k + 3 * i] for k in range(3)) for r in range(3)] for i in (0, 1)]
        turned.append((name, [min(c[0][k], c[1][k]) for k in range(3)] + [max(c[0][k], c[1][k]) for k in range(3)]))
    lo, hi = [min(b[k] for _, b in turned) for k in range(3)], [max(b[k + 3] for _, b in turned) for k in range(3)]
    w, d, h = env[:3]
    x, y, z = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]
    if len(env) >= 5 and ((abs(x - env[3]) <= w / 2 and abs(y - env[4]) <= d / 2) or all(  # drawn in its place; a line may reach far out of it
            lo[k] <= at - r / 2 + 5 and hi[k] >= at + r / 2 - 5 for k, (at, r) in enumerate(((env[3], w), (env[4], d))))):
        x, y, z = env[3], env[4], 0.0
    room = room or [x - w / 2, y - d / 2, z, x + w / 2, y + d / 2, z + h]
    out = {}
    for name, b in turned:
        over = [room[k] - b[k] for k in range(3)] + [b[k + 3] - room[k + 3] for k in range(3)]
        for side, v in zip(("-x", "-y", "-z", "+x", "+y", "+z"), over, strict=True):
            if v > TOUCH_MM:
                out.setdefault(name, {})[side] = max(round(v, 1), out.get(name, {}).get(side, 0))
    return [round(v, 1) for v in room], [{"part": k, "by_mm": v} for k, v in sorted(out.items())]


def load(path: Path):
    """[(part name, located shape)] of the leaves of the assembly, or None when the file cannot be read."""
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPCAFControl import STEPCAFControl_Reader
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDataStd import TDataStd_Name
    from OCP.TDF import TDF_Label, TDF_LabelSequence
    from OCP.TDocStd import TDocStd_Document
    from OCP.TopLoc import TopLoc_Location
    from OCP.XCAFDoc import XCAFDoc_DocumentTool

    def name_of(label) -> str:
        attr = TDataStd_Name()
        return attr.Get().ToExtString() if label.FindAttribute(TDataStd_Name.GetID_s(), attr) else ""

    doc = TDocStd_Document(TCollection_ExtendedString("check"))
    reader = STEPCAFControl_Reader()
    reader.SetNameMode(True)
    if reader.ReadFile(str(path)) != IFSelect_RetDone or not reader.Transfer(doc):
        return None
    tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    leaves = []

    def walk(label, loc) -> None:
        ref = TDF_Label()
        target = ref if tool.IsReference_s(label) and tool.GetReferredShape_s(label, ref) else label
        here = loc.Multiplied(tool.GetLocation_s(label)) if tool.IsReference_s(label) else loc
        if tool.IsAssembly_s(target):
            kids = TDF_LabelSequence()
            tool.GetComponents_s(target, kids)
            for i in range(1, kids.Length() + 1):
                walk(kids.Value(i), here)
        else:
            shape = tool.GetShape_s(target)
            if not shape.IsNull():
                leaves.append((name_of(target) or name_of(label), shape.Moved(here)))

    free = TDF_LabelSequence()
    tool.GetFreeShapes(free)
    for i in range(1, free.Length() + 1):
        walk(free.Value(i), TopLoc_Location())
    return leaves


def told(t: dict, names: list, concept: dict | None) -> dict:
    """What the trace says beyond the list of parts: bought parts, routes and the explanation."""
    parts = [p for p in t.get("parts") or [] if isinstance(p, dict)]
    ids = {p.get("id") for p in parts}
    out = {"bought_without_source": sorted(p.get("name") or "" for p in parts if p.get("source") == "buy" and not (
        p.get("maker") and (p.get("part_number") or p.get("product")) and p.get("url") and p.get("model") in MODELS)),
        "official_without_terms": sorted(p.get("name") or "" for p in parts if p.get("model") == "official" and not p.get("terms")),
        "generated_without_confirmed_size": sorted(p.get("name") or "" for p in parts if p.get("model") == "generated" and not p.get("confirmed"))}
    routes = [r for r in t.get("routes") or [] if isinstance(r, dict)]
    out["routes"] = len(routes)
    out["routes_with_unknown_end"] = sorted(str(r.get("id")) for r in routes if any(
        not isinstance(r.get(k), dict) or not r[k].get("port") or (r[k].get("part") not in ids and not r[k].get("module")) for k in ("from", "to"))
        or (r.get("part") and r["part"] not in ids))
    ex = t.get("explain") if isinstance(t.get("explain"), dict) else {}
    out["explanation_missing"] = [] if ex.get("summary") and ex.get("steps") else ["explain needs summary and steps"]
    moves = [m for m in ex.get("motions") or [] if isinstance(m, dict)]
    out["motions_with_unknown_part"] = sorted(str(m.get("name")) for m in moves if not m.get("parts") or any(i not in ids for i in m["parts"]))
    out["made_parts_simplified"] = sorted(p.get("name") or "" for p in parts if p.get("source") == "make" and str(p.get("simplified") or "").strip())
    if concept:
        out["motions_not_explained"] = sorted(set(concept.get("motions") or []) - {m.get("name") for m in moves})
        out["connections_without_route"] = sorted(set(concept.get("connections") or []) - {r.get("connection") for r in routes})
        steps = [s for s in ex.get("steps") or [] if isinstance(s, dict)]
        ops = [o for o in concept.get("operations") or [] if isinstance(o, dict) and o.get("id")]
        if ops:
            ranged = {m.get("name"): as_drawn(m).get("range") for m in moves if m.get("type") in ("prismatic", "revolute")}
            done = {s.get("operation") for s in steps}
            out["operations_without_step"] = sorted(o["id"] for o in ops if o["id"] not in done)
            out["steps_of_unknown_operation"] = sorted(str(s.get("n")) for s in steps if s.get("operation") and s["operation"] not in {o["id"] for o in ops})
            to = {id(s): s["to_cad"] if "to_cad" in s else s.get("to") for s in steps}  # as the agent wrote it (mm, deg)
            out["steps_without_target"] = sorted(str(s.get("n")) for s in steps if s.get("motion") in ranged and not number(to[id(s)]))
            out["steps_out_of_range"] = sorted(str(s.get("n")) for s in steps if s.get("motion") in ranged and isinstance(to[id(s)], (int, float))
                                               and isinstance(ranged[s["motion"]], list) and len(ranged[s["motion"]]) == 2
                                               and not min(ranged[s["motion"]]) - 1e-6 <= to[id(s)] <= max(ranged[s["motion"]]) + 1e-6)
            timed = {o["id"]: (o.get("seconds") or 0) + (o.get("wait_s") or 0) for o in ops if number(o.get("seconds")) or number(o.get("wait_s"))}
            said = {i: sum(s["seconds"] for s in steps if s.get("operation") == i and number(s.get("seconds")) and s.get("beside") is None) for i in timed}
            out["steps_time_mismatch"] = [{"operation": i, "concept_seconds": timed[i], "steps_seconds": said[i]}
                                          for i in sorted(timed) if abs(said[i] - timed[i]) > 0.5]
            out["steps_repeated"] = rounds(steps, ops)
            out["motions_never_played"] = sorted({str(s["motion"]) for s in steps if s.get("motion") and not s.get("operation")}
                                                 - {str(s.get("motion")) for s in steps if s.get("operation")}) if concept.get("handovers") else []
        given = {c.get("id") for c in concept.get("components_from_asset") or [] if isinstance(c, dict)}
        if concept.get("components") or given:
            out["components_without_part"] = sorted(set(concept.get("components") or []) - {p.get("component") for p in parts} - given)
            out["components_from_asset"] = sorted(given)
        out["given_not_used"] = sorted(set(concept.get("given") or []) - {p.get("component") for p in parts if p.get("model") == "supplied"})
        if "safety" in concept:
            said = {x.get("note"): x for x in t.get("safety") or [] if isinstance(x, dict)}
            marks = {c.get("id") for c in t.get("cautions") or [] if isinstance(c, dict)} - {None}
            out["safety_not_answered"] = sorted(str(n.get("id")) for n in concept["safety"] or [] if isinstance(n, dict) and not (
                (said.get(n.get("id"), {}).get("parts") and all(i in ids for i in said[n["id"]]["parts"])) or said.get(n.get("id"), {}).get("caution") in marks))
            ac = t.get("access") if isinstance(t.get("access"), dict) else {}
            out["access_not_stated"] = [] if str(ac.get("assembly") or "").strip() and isinstance(ac.get("maintenance"), list) else [
                "access needs assembly (how it is put together) and maintenance (what must be reached later, and how)"]
        if concept.get("ways"):
            done = {x.get("id"): x for x in t.get("ways") or [] if isinstance(x, dict)}
            out["ways_not_answered"] = sorted(str(w.get("id")) for w in concept["ways"] if isinstance(w, dict) and not (
                done.get(w.get("id"), {}).get("parts") and all(i in ids for i in done[w["id"]]["parts"])))
    return out


CRITERIA = (
    ("function", "every operation, component and requirement of the description is carried out by parts of the CAD, and the numbers it needs are reached",
     ("operations_without_step", "steps_of_unknown_operation", "components_without_part", "given_not_used", "unresolved_requirements", "parts_without_requirement",
      "openings_blocked", "margins_short", "steps_time_mismatch", "steps_repeated", "explanation_missing", "ways_not_answered"),
     ("openings_unreadable", "margins_unreadable")),
    ("motion", "every motion of the description is explained, with its parts, its range and where each step leaves it, and meets no part that stays",
     ("motions_not_explained", "motions_with_unknown_part", "steps_without_target", "steps_out_of_range", "motion_overlaps", "pose_overlaps"), ("motions_not_checked", "motions_never_played")),
    ("layout", "the parts are valid solids that touch and do not overlap, stay in the envelope in every position, leave the items their room and "
     "clearance, and the cables and hoses rest on what holds them and reach the parts they join",
     ("invalid", "without_solid", "overlaps", "touching_nothing", "outside_envelope", "motion_outside_envelope", "seats_blocked", "seats_unsupported",
      "seats_tight", "seats_snug", "seats_no_hand", "seats_covered", "goes_with_unknown", "seats_without_fit", "lines_in_the_air", "lines_off_their_port", "lines_too_short"), ("lines_unreadable",)),
    ("interfaces", "every line to another module has its route and its ports", ("connections_without_route", "routes_with_unknown_end"), ()),
    ("drive", "every powered motion states what drives it, with force or torque, speed and where the numbers come from", (), ("motions_without_drive", "drives_without_part")),
    ("safety", "every safety note of the description is answered by parts or by a caution (stated, not verified)", ("safety_not_answered",), ()),
    ("access", "how the module is put together and what must be reached later is stated; no tool looks at it", ("access_not_stated",), ()),
    ("simplification", "what is drawn simpler than it is built is declared, bought parts name their source, and the record lists the parts of the CAD",
     ("bought_without_source", "official_without_terms", "generated_without_confirmed_size", "parts_missing_in_trace",
      "trace_parts_not_in_cad", "names_used_twice"), ()),
)
NOT_DETAILED = ["tolerance classes of made parts", "surface finish and treatment", "manufacturing drawings", "fasteners with their sizes and torques",
                "assembly and inspection instructions", "strength and stiffness"]


def review(out: dict, t: dict | None) -> tuple[list, dict]:
    t = t if isinstance(t, dict) else {}
    parts = [p for p in t.get("parts") or [] if isinstance(p, dict)]
    moves = [as_drawn(m) for m in (t.get("explain") or {}).get("motions") or [] if isinstance(m, dict)] if isinstance(t.get("explain"), dict) else []
    bare = sorted(str(m.get("name")) for m in moves if m.get("type") != "other" and not m.get("with") and not (
        isinstance(m.get("drive"), dict) and m["drive"].get("basis") in ("source", "estimate")))
    nobody = sorted(str(m.get("name")) for m in moves if isinstance(m.get("drive"), dict) and not m.get("with") and str(m.get("name")) not in bare
                    and m["drive"].get("part") not in {p.get("id") for p in parts})
    found = {**out, "motions_without_drive": bare, "drives_without_part": nobody}
    rows = []
    for key, asks, fails, opens in CRITERIA:
        seen = [k for k in (*fails, *opens) if k in found]
        bad, soft = {k: found[k] for k in fails if found.get(k)}, {k: found[k] for k in opens if found.get(k)}
        state = "fail" if bad else "unknown" if soft or not seen else "stated" if key in ("safety", "access") or key == "simplification" and found.get("made_parts_simplified") else "pass"
        rows.append({"id": key, "asks": asks, "status": state, "found": {k: len(v) for k, v in {**bad, **soft}.items()},
                     **({"note": "not looked at: the record of the CAD or the description does not carry what this needs"} if not seen else
                        {"note": "; ".join([*([f"without a stated drive: {', '.join(bare)} (a motion moved by hand has none)"] if bare else []),
                                            *([f"no part is identified as driving these motions (`drive.part`): {', '.join(nobody)}"] if nobody else [])])}
                        if key == "drive" and (bare or nobody) else {})})
    made = [p for p in parts if p.get("source") == "make"]
    scope = {"covered": [f"the shape of every part that carries a function ({len(parts)} parts)",
                         f"interfaces: {len(t.get('routes') or [])} routes with their ports, {len(t.get('openings') or [])} openings, the mounting faces "
                         "and holes of the bought parts as their pages give them",
                         f"a bill of materials ({sum(p.get('source') == 'buy' for p in parts)} bought parts with maker and number, {len(made)} made parts)",
                         f"material and way of making for {sum(bool(p.get('material') and p.get('method')) for p in made)} of {len(made)} made parts"],
             "not_covered": NOT_DETAILED + ([f"details listed as omitted from {n} made parts (`simplified`)"] if (n := len(found.get("made_parts_simplified") or [])) else []),
             "note": "a detailed CAD for review and simulation, not a design released for manufacture"}
    return rows, scope


def number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def rounds(steps: list, ops: list) -> list:
    out = []
    for o in ops:
        at = [k for k, s in enumerate(steps) if s.get("operation") == o["id"]] if o.get("repeat") else []
        moves = [(steps[k].get("motion"), steps[k].get("to_cad", steps[k].get("to"))) for k in at if steps[k].get("motion")]
        back = any(steps[k].get("operation") not in (None, o["id"]) for a, b in zip(at, at[1:], strict=False) for k in range(a + 1, b))
        again = any(len(moves) % n == 0 and moves == moves[:n] * (len(moves) // n) for n in range(1, len(moves) // 2 + 1))
        if back or again:
            out.append({"repeat": o["repeat"], "operation": o["id"], "steps": [steps[k].get("n") for k in at]})
    return out


def as_drawn(m) -> dict:
    return {**m, **(m.get("cad") or {})} if isinstance(m, dict) else {}


def num3(v) -> bool:
    return isinstance(v, list) and len(v) == 3 and all(number(x) for x in v)


def across(axis: list) -> tuple[list, list]:
    """Two unit directions across a unit axis, at right angles to it and to each other."""
    a = [1.0, 0.0, 0.0] if abs(axis[0]) < 0.9 else [0.0, 1.0, 0.0]
    u = [a[1] * axis[2] - a[2] * axis[1], a[2] * axis[0] - a[0] * axis[2], a[0] * axis[1] - a[1] * axis[0]]
    n = math.sqrt(sum(v * v for v in u))
    u = [v / n for v in u]
    return u, [axis[1] * u[2] - axis[2] * u[1], axis[2] * u[0] - axis[0] * u[2], axis[0] * u[1] - axis[1] * u[0]]


def box_gap(a, b) -> float:
    """How far apart two boxes (x0, y0, z0, x1, y1, z1) are; below 0 they reach into each other along every axis."""
    return max(a[0] - b[3], b[0] - a[3], a[1] - b[4], b[1] - a[4], a[2] - b[5], b[2] - a[5])


def shared(a, b) -> tuple | None:
    """The volume two shapes have in common and its centre; None when it cannot be told. Boxes that lie along the faces, not along the axes of the file,
    tell most faces apart: the same volume, much sooner."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.TopTools import TopTools_ListOfShape

    c, ends = BRepAlgoAPI_Common(), (TopTools_ListOfShape(), TopTools_ListOfShape())
    for shape, end in zip((a, b), ends, strict=True):
        end.Append(shape)
    try:
        c.SetArguments(ends[0])
        c.SetTools(ends[1])
        c.SetUseOBB(True)
        c.Build()
        g = GProp_GProps()
        BRepGProp.VolumeProperties_s(c.Shape(), g)
        return (g.Mass(), g.CentreOfMass()) if c.IsDone() else None
    except Exception:  # noqa: BLE001
        return None


def skins(solid) -> list:
    """The faces of a solid, each with its box and the box that lies along it: [(box, face, box along it)]."""
    from OCP.Bnd import Bnd_Box, Bnd_OBB
    from OCP.BRepBndLib import BRepBndLib
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer

    out, ex = [], TopExp_Explorer(solid, TopAbs_FACE)
    while ex.More():
        b, o = Bnd_Box(), Bnd_OBB()
        BRepBndLib.Add_s(ex.Current(), b, False)
        BRepBndLib.AddOBB_s(ex.Current(), o, False, False, False)
        o.Enlarge(TOUCH_MM)
        out.append((b.Get(), ex.Current(), o))
        ex.Next()
    return out


def touching(a: list, b: list) -> bool:
    """Whether two solids that do not reach into each other touch; each is given as its faces (`skins`). Only faces that lie near each other are
    measured, and only until two of them touch."""
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape

    def close(p, q) -> bool:
        d = BRepExtrema_DistShapeShape(p, q)
        return d.IsDone() and d.Value() <= TOUCH_MM
    return any(box_gap(p, q) <= TOUCH_MM and not o.IsOut(u) and close(f, g) for p, f, o in a for q, g, u in b)


def moved(solids: list, t: dict, env: list | None, room: list | None, up: str, reaches_out=()) -> tuple[list, list, list]:
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

    name_of = {p.get("id"): p.get("name") for p in t.get("parts") or [] if isinstance(p, dict)}
    motions = [as_drawn(m) for m in (t.get("explain") or {}).get("motions") or [] if isinstance(m, dict)]
    hits, out, looked = [], [], []

    def shares(m) -> tuple[list, str | None]:
        """The places of a motion as (share of its range, transform); else why it cannot be looked at."""
        ax, rng, kind = m.get("axis"), m.get("range"), m.get("type")
        if kind == "other":
            return [], "a motion of type other has no axis and no range: the room it sweeps is not looked at"
        if not (num3(ax) and any(ax)):
            return [], "no axis is given"
        norm = math.sqrt(sum(v * v for v in ax))
        unit = [v / norm for v in ax]
        if kind == "orbit":
            r = m.get("radius_mm")
            if not (isinstance(r, (int, float)) and r > 0):
                return [], "an orbit needs radius_mm"
            u, w = across(unit)
            rows = []
            for k in range(TURN):
                c, s = math.cos(2 * math.pi * k / TURN), math.sin(2 * math.pi * k / TURN)
                tr = gp_Trsf()
                tr.SetTranslation(gp_Vec(*(r * (c * u[i] + s * w[i]) for i in range(3))))
                rows.append((round(360 * k / TURN, 1), None, tr))
            return rows, None
        turn = m.get("unit") == "deg" or (m.get("unit") is None and kind in ("revolute", "continuous"))
        if turn and not num3(m.get("point_mm")):
            return [], "a rotation needs a point on its axis (point_mm)"
        if isinstance(rng, list) and len(rng) == 2 and all(number(v) for v in rng):
            places = [(rng[0] + (rng[1] - rng[0]) * k / (POSES - 1), k / (POSES - 1)) for k in range(POSES)]
        elif kind == "continuous" and turn:
            places = [(360 * k / TURN, None) for k in range(1, TURN)]
        else:
            return [], "no range is given"
        rows = []
        for q, share in places:
            if abs(q) < 1e-9:
                continue  # the drawn pose: the check of the CAD as drawn looks at it
            tr = gp_Trsf()
            if turn:
                tr.SetRotation(gp_Ax1(gp_Pnt(*m["point_mm"]), gp_Dir(*unit)), math.radians(q))
            else:
                tr.SetTranslation(gp_Vec(*(v * q for v in unit)))
            rows.append((round(q, 4), share, tr))
        return rows, None if rows else "its range is the drawn pose only"

    for m in motions:
        row = {"motion": m.get("name"), "type": m.get("type")}
        lead = next((x for x in motions if x.get("name") == m.get("with") and x is not m), None) if m.get("with") else None
        if lead is not None:
            looked.append({**row, "status": None, "moves_with": lead.get("name")})
            continue
        places, why = shares(m)
        mine = {name_of.get(i) for i in m.get("parts") or []} - {None}
        go = [s for s in solids if s[0] in mine]
        if not why and not go:
            why = "none of its parts is a solid of the CAD" if mine else "it names no part"
        if why:
            looked.append({**row, "status": "not_checked", "why": why})
            continue
        ride = []
        for f in motions:
            if f.get("with") == m.get("name") and f is not m:
                fp, _ = shares(f)
                fs = [s for s in solids if s[0] in {name_of.get(i) for i in f.get("parts") or []}]
                if fp and fs:
                    ride.append(({q_share: tr for _, q_share, tr in fp}, fs, f.get("name")))
        riding = {id(s[1]) for _, fs, _ in ride for s in fs}
        stay = [s for s in solids if s[0] not in mine and id(s[1]) not in riding]
        for q, share, tr in places:
            group = [(s, tr) for s in go] + [(s, by[share]) for by, fs, _ in ride if share in by for s in fs]
            for (name, solid, _, vol, _), how in group:
                s = BRepBuilderAPI_Transform(solid, how, True).Shape()
                b = Bnd_Box()
                BRepBndLib.Add_s(s, b, False)
                a = b.Get()
                if room and m.get("name") not in reaches_out:  # what carries items to the seats of another module leaves its own room
                    far = outside([(name, a)], env, up, room)[1]
                    if far:
                        out.append({"motion": m.get("name"), "at": q, "part": name, "by_mm": far[0]["by_mm"]})
                for other, solid2, c, vol2, _ in stay:
                    if box_gap(a, c) > -1e-6:
                        continue
                    v, at = shared(s, solid2) or (0.0, None)
                    if v > max(OVERLAP_MM3, OVERLAP_SHARE * min(vol, vol2)):
                        hits.append({"motion": m.get("name"), "at": q, "a": name, "b": other, "volume_mm3": round(v, 1),
                                     "at_mm": [round(at.X(), 2), round(at.Y(), 2), round(at.Z(), 2)] if at else None})
        looked.append({**row, "status": "checked", "solids": len(go) + sum(len(fs) for _, fs, _ in ride), "against": len(stay),
                       "places": [q for q, _, _ in places], **({"with": [n for _, _, n in ride]} if ride else {})})
    by_name = {r["motion"]: r for r in looked if r["status"]}
    for r in looked:
        if r["status"] is None:
            lead = by_name.get(r["moves_with"]) or {}
            took = r["motion"] in (lead.get("with") or [])
            r.update(status="checked" if took else "not_checked",
                     why=f"looked at together with {r['moves_with']}" if took else
                     f"{r['moves_with']}, which it moves with, was not looked at" + (f" ({lead['why']})" if lead.get("why") else ""))
    return hits, out, looked


def poser(t: dict) -> tuple:
    """What moves which part: (motions by name, the ends of their ranges, {motion: the motion it moves with}, the motions that carry a part by its
    name, outermost first, and the place of what those carry when every motion stands at q)."""
    import numpy as np

    ex = t.get("explain") or {}
    name_of = {p.get("id"): p.get("name") for p in t.get("parts") or [] if isinstance(p, dict)}
    motions = {m.get("name"): m for m in map(as_drawn, ex.get("motions") or []) if num3(m.get("axis")) and any(m["axis"]) and m.get("type") not in ("orbit", "other")}
    ends = {k: m["range"] for k, m in motions.items() if isinstance(m.get("range"), list) and len(m["range"]) == 2 and all(map(number, m["range"]))}
    turns = {k for k, m in motions.items() if m.get("unit") == "deg" or (m.get("unit") is None and m.get("type") in ("revolute", "continuous"))}
    parts = {k: {name_of.get(i) for i in m.get("parts") or []} for k, m in motions.items() if k not in turns or num3(m.get("point_mm"))}
    leads = {k: m["with"] for k, m in motions.items() if m.get("with") in ends and m["with"] != k and k in ends}
    outer = sorted(parts, key=lambda k: -len(parts[k]))  # what carries another motion moves all of its parts too

    def place(g, q):
        T = np.eye(4)
        for k in g:
            u, M = np.array(motions[k]["axis"], float), np.eye(4)
            u /= np.linalg.norm(u)
            if k in turns:
                a, K, p = math.radians(q[k]), np.array([[0, -u[2], u[1]], [u[2], 0, -u[0]], [-u[1], u[0], 0]]), np.array(motions[k]["point_mm"], float)
                M[:3, :3] += math.sin(a) * K + (1 - math.cos(a)) * K @ K
                M[:3, 3] = p - M[:3, :3] @ p
            else:
                M[:3, 3] = u * q[k]
            T = T @ M
        return T
    return motions, ends, leads, lambda name: tuple(k for k in outer if name in parts[k]), place


def places(seats: list) -> dict:
    """{seat: (item, the centre of its bottom)}, with the places an item has on another one."""
    out = {q["id"]: (q["item"], q["at_mm"]) for q in seats or []}
    for q in seats or []:
        for r in q.get("riders") or []:
            out.setdefault(f"{r['item']} on {q['id']}", (r["item"], [a + b for a, b in zip(q["at_mm"], r["at_mm"])]))
    return out


def handled(t: dict, seats: list) -> dict:
    """The record with what is fastened to an item (`goes_with`: the seat the item stands at as drawn) as motions of its own: from there to the
    other places of the item, of a row of places to the one with the same number, else the nearest."""
    at, out = places(seats), []
    for s in dict.fromkeys(p["goes_with"] for p in t.get("parts") or [] if isinstance(p, dict) and p.get("goes_with") in at):
        (item, a), (row, _, n), to = at[s], s.partition("."), {}
        for k, (i, b) in at.items():
            r, _, m = k.partition(".")
            if i == item and r != row:
                to[r] = min(to.get(r, (True, math.inf)), (m != n, math.dist(a, b), k, b))
        out += [{"name": k if " on " in k else f"{item} at {k}", "type": "prismatic", "item": s, "axis": [v - u for u, v in zip(a, b)], "range": [0, round(far, 1)], "unit": "mm",
                 "parts": [p["id"] for p in t["parts"] if isinstance(p, dict) and p.get("goes_with") == s]} for _, far, k, b in to.values() if far > TOUCH_MM]
    ex = t.get("explain") if isinstance(t.get("explain"), dict) else {}
    return {**t, "explain": {**ex, "motions": [*(ex.get("motions") or []), *out]}} if out else t


def led(q: dict, k: str, ends: dict, leads: dict) -> dict:
    """The places of all motions with those that move with `k` taken along."""
    out = dict(q)
    for r in (r for r, lead in leads.items() if lead == k):
        (a, b), (c, d) = ends[k], ends[r]
        out[r] = c + (q[k] - a) / (b - a) * (d - c) if b != a else 0.0
    return out


def put(shape, T):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Trsf

    tr = gp_Trsf()
    tr.SetValues(*(float(v) for v in T[:3].ravel()))
    return BRepBuilderAPI_Transform(shape, tr, True).Shape()


def played(solids: list, t: dict, known: set) -> list:
    """The pairs of parts that meet where two or more motions stand away from the drawn pose, as the steps leave them one after the other
    (`moved` looks at one motion alone); a step with `beside` goes along with the step it names. Each pair is given once, at the first place."""
    import numpy as np

    motions, ends, leads, carried, place = poser(t)
    groups = {}
    for x in solids:
        groups.setdefault(carried(x[0]), []).append(x)
    box = {g: np.array([x[2] for x in xs], float) for g, xs in groups.items()}

    def reach(B, T):
        c, h = (B[:, :3] + B[:, 3:]) / 2, (B[:, 3:] - B[:, :3]) / 2
        c, h = c @ T[:3, :3].T + T[:3, 3], h @ np.abs(T[:3, :3]).T
        return c - h, c + h

    q, hits, seen, known, moves = dict.fromkeys(motions, 0.0), [], set(), {frozenset(k) for k in known}, []
    for s in (t.get("explain") or {}).get("steps") or []:
        k, to = (s.get("motion"), s["to_cad"] if "to_cad" in s else s.get("to")) if isinstance(s, dict) else (None, None)
        if k not in motions or not number(to):
            continue
        if moves and s.get("beside") is not None and s["beside"] in moves[-1][1]:
            moves[-1][1].append(s.get("n"))
            moves[-1][2][k] = to
        else:
            moves.append((s, [s.get("n")], {k: to}))
    for s, _, to in moves:
        start = {k: q[k] for k in to if to[k] != q[k]}
        if not start:
            continue
        k = next(iter(start))
        go, n = [*start, *(r for r, lead in leads.items() if lead in start)], max(1, *(math.ceil(abs(to[m] - q[m]) / STRIDE) for m in start))
        for i in range(1, n + 1):
            for m in start:
                q = led({**q, m: start[m] + (to[m] - start[m]) * i / n}, m, ends, leads)
            for g in groups:
                for o in groups:
                    apart = [m for m in dict.fromkeys(g + o) if (m in g) != (m in o) and abs(q[m]) > 1e-6]
                    if not set(go) & (set(g) - set(o)) or len({leads.get(m, m) for m in apart}) < 2:
                        continue
                    key = (g, o, tuple((m, round(q[m], 3)) for m in apart))
                    if key in seen or (o, g, key[2]) in seen:
                        continue
                    seen.add(key)
                    T = np.linalg.inv(place(o, q)) @ place(g, q)
                    lo, hi = reach(box[g], T)
                    for x, y in np.argwhere(((lo[:, None] < box[o][None, :, 3:]) & (hi[:, None] > box[o][None, :, :3])).all(2)):
                        a, b = groups[g][x], groups[o][y]
                        if a[0] == b[0] or frozenset((a[0], b[0])) in known:
                            continue
                        v, at = shared(put(a[1], T), b[1]) or (0.0, None)
                        if v > max(OVERLAP_MM3, OVERLAP_SHARE * min(a[3], b[3])):
                            known.add(frozenset((a[0], b[0])))
                            spot = place(o, q) @ [at.X(), at.Y(), at.Z(), 1.0]
                            hits.append({"step": s.get("n"), "motion": k, "at": round(q[k], 2), "a": a[0], "b": b[0], "volume_mm3": round(v, 1),
                                         "at_mm": [round(float(c), 2) for c in spot[:3]], "pose": {m: round(v, 2) for m, v in q.items() if abs(v) > 1e-6}})
    return hits


def passages(solids: list, t: dict) -> tuple[list, list]:
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_IN

    name_of = {p.get("id"): p.get("name") for p in t.get("parts") or [] if isinstance(p, dict)}
    blocked, unread = [], []
    for o in t.get("openings") or []:
        a, b, d = (o.get("from_mm"), o.get("to_mm"), o.get("diameter_mm")) if isinstance(o, dict) else (None, None, None)
        if not (num3(a) and num3(b) and isinstance(d, (int, float)) and d > 0 and a != b):
            unread.append(str(o.get("id") if isinstance(o, dict) else o))
            continue
        shut = {name_of.get(i, i) for i in o.get("closed_by") or []}
        ax = [b[i] - a[i] for i in range(3)]
        length = math.sqrt(sum(v * v for v in ax))
        ax = [v / length for v in ax]
        u, w = across(ax)
        r, found = 0.35 * d, None
        for k in range(max(2, int(length / 2) + 1)):
            c = [a[i] + ax[i] * length * k / max(1, int(length / 2)) for i in range(3)]
            for du, dw in ((0, 0), (r, 0), (-r, 0), (0, r), (0, -r)):
                p = [c[i] + du * u[i] + dw * w[i] for i in range(3)]
                for name, solid, box, _, _ in solids:
                    if name in shut or any(p[i] < box[i] - 1e-6 or p[i] > box[i + 3] + 1e-6 for i in range(3)):
                        continue
                    if BRepClass3d_SolidClassifier(solid, gp_Pnt(*p), 1e-6).State() == TopAbs_IN:
                        found = {"opening": o.get("id"), "what": o.get("what"), "at_mm": [round(v, 2) for v in p], "part": name}
                        break
                if found:
                    break
            if found:
                break
        if found:
            blocked.append(found)
    return blocked, unread


def lines(solids: list, t: dict, up: str = "+Z") -> dict:
    """What holds each cable and hose: the stretches that hang in the air, the ends that are not at the part they name, and the lines that are too
    short for a motion between their ends. A solid that lies along a line (its jacket, a conduit, a cable carrier) holds it for a short way only,
    and one that nothing but lines holds (a tie round a bundle in the air) not at all; what stands on the floor of the module is held. `lines_held` says how a line whose end moves goes along:
    the part (none: what stays) that holds it at each length, and the parts that lie along it or hang on it."""
    import numpy as np
    from OCP.BRep import BRep_Tool
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_VERTEX
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    name_of = {p.get("id"): p.get("name") for p in t.get("parts") or [] if isinstance(p, dict)}
    fastened = {p.get("name") for p in t.get("parts") or [] if isinstance(p, dict) and p.get("goes_with")}
    out = {"lines_in_the_air": [], "lines_off_their_port": [], "lines_too_short": [], "lines_held": {}, "lines_unreadable": []}
    ways, own = [], set()
    for r in t.get("routes") or []:
        if not isinstance(r, dict):
            continue
        parts = [name_of.get(x, x) for x in [r.get("part"), *(r.get("parts") or [])] if isinstance(x, str)]
        own.update(parts)
        path, d = r.get("path_mm") if isinstance(r.get("path_mm"), list) else [], r.get("diameter_mm")
        if len(path) < 2 or not all(num3(q) for q in path) or not number(d):
            out["lines_unreadable"].append(str(r.get("id")))
            continue
        P = np.array(path, float)
        ways.append({"r": r, "parts": parts, "path": P, "at": np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]), "reach": d / 2 + REST_MM})

    def beside(q, w) -> tuple:
        """How far a point is from a line, and at which length of it."""
        a, v = w["path"][:-1], np.diff(w["path"], axis=0)
        k = np.clip(((q - a) * v).sum(1) / np.maximum((v * v).sum(1), 1e-12), 0, 1)
        far = np.linalg.norm(q - a - k[:, None] * v, axis=1)
        i = int(far.argmin())
        return float(far[i]), float(w["at"][i] + k[i] * (w["at"][i + 1] - w["at"][i]))

    def near(q, reach, among) -> list:
        v, on = BRepBuilderAPI_MakeVertex(gp_Pnt(*map(float, q))).Vertex(), []
        for i in among:
            b = solids[i][2]
            if max(b[0] - q[0], q[0] - b[3], b[1] - q[1], q[1] - b[4], b[2] - q[2], q[2] - b[5]) <= reach:
                d = BRepExtrema_DistShapeShape(v, solids[i][1])
                if d.IsDone() and d.Value() <= reach:
                    on.append(i)
        return on

    motions, ends, leads, carried, place = poser(t)
    of = {}
    for i, x in enumerate(solids):
        of.setdefault(x[0], []).append(i)
    pieces = [[i] for i in range(len(solids))] + [x for x in of.values() if len(x) > 1]  # each solid, and a part of several (a cable carrier drawn as walls) as one
    corners, along = {}, {}  # `along`: the solids that lie along a line, each with how near and the line it lies nearest to
    for w in ways:
        w["port"] = {e: name_of.get((w["r"].get(e) or {}).get("part")) if isinstance(w["r"].get(e), dict) else None for e in ("from", "to")}
        apart = carried(w["port"]["from"]) != carried(w["port"]["to"])
        room, go = BEND_MM if apart else 2 * w["reach"], np.diff(w["path"], axis=0)
        go /= np.maximum(np.linalg.norm(go, axis=1), 1e-9)[:, None]
        lo, hi, w["sheath"], w["inside"] = w["path"].min(0) - room, w["path"].max(0) + room, [], []
        for piece in pieces:
            b = [f(solids[i][2][k] for i in piece) for f, ks in ((min, range(3)), (max, range(3, 6))) for k in ks]
            if solids[piece[0]][0] in own or any(b[k] < lo[k] or b[k + 3] > hi[k] for k in range(3)):
                continue
            for i in piece:
                if i not in corners:
                    corners[i], ex = [], TopExp_Explorer(solids[i][1], TopAbs_VERTEX)
                    while ex.More():
                        v = BRep_Tool.Pnt_s(TopoDS.Vertex_s(ex.Current()))
                        corners[i].append((v.X(), v.Y(), v.Z()))
                        ex.Next()
            at = [beside(np.array(q), w) for i in piece for q in corners[i]]  # at a bend the solid cuts the corner of the route
            far = np.ptp([x for _, x in at]) if at else 0.0
            if far <= FREE_SPAN_MM or max(at)[0] > BEND_MM:
                continue
            first, last = (max(0, int(np.searchsorted(w["at"], f(x for _, x in at))) - 1) for f in (min, max))
            chain = (apart and 3 * far > w["at"][-1] and go[first] @ go[last] < 0.5  # it turns with the line for a good part of its way
                     and sum(solids[i][3] for i in piece) < 0.5 * math.prod(b[k + 3] - b[k] for k in range(3)))
            if chain:
                w["inside"].append((min(x for _, x in at), max(x for _, x in at)))
            if chain or len(piece) == 1 and 2 * sum(gap <= w["reach"] for gap, _ in at) > len(at):
                w["sheath"] += [i for i in piece if i not in w["sheath"]]
                along |= {i: min(along.get(i, (math.inf, None)), (sum(gap for gap, _ in at) / len(at), w["r"].get("id")), key=lambda x: x[0]) for i in piece}
    rest = [i for i, x in enumerate(solids) if x[0] not in own and i not in along]
    for w in ways:
        w["rows"] = []
        for i, (a, b) in enumerate(zip(w["path"], w["path"][1:])):
            n = max(1, math.ceil(np.linalg.norm(b - a) / LINE_STEP_MM))
            w["rows"] += [(float(w["at"][i] + (w["at"][i + 1] - w["at"][i]) * k / n), q, near(q, w["reach"], rest), near(q, w["reach"], w["sheath"]))
                          for k in range(1 if i else 0, n + 1) for q in [a + (b - a) * k / n]]
    beside_line, skin, loose_ = {i for w in ways for row in w["rows"] for i in row[2]}, {}, {}
    largest = max(rest, key=lambda i: solids[i][3], default=None)
    foot = [sum(min(k * b[i], k * b[i + 3]) for i, k in enumerate(UP.get(up, UP["+Z"])[2])) for _, _, b, _, _ in solids]

    def meets(i, j) -> bool:
        if box_gap(solids[i][2], solids[j][2]) > TOUCH_MM:
            return False
        for k in (i, j):
            skin[k] = skin.get(k) or skins(solids[k][1])
        return touching(skin[i], skin[j]) or (shared(solids[i][1], solids[j][1]) or (0.0,))[0] > OVERLAP_MM3

    def loose(i) -> bool:
        """Whether nothing but lines holds a part: neither it nor what it touches reaches a part away from every line."""
        if i not in loose_:
            seen, todo, free = {i}, [i], True
            while todo and free:
                k = todo.pop()
                free = k != largest and foot[k] > min(foot) + REST_MM and loose_.get(k) is not False
                for j in rest if free else []:
                    if j not in seen and meets(k, j):
                        seen.add(j)
                        todo.append(j)
                        if j not in beside_line:
                            free = False
                            break
            loose_.update(dict.fromkeys(seen, True) if free else {i: False})
        return loose_[i]

    tied = set()
    for w in ways:
        r, rows, long, port = w["r"], w["rows"], float(w["at"][-1]), w["port"]
        A, B, at = carried(port["from"]), carried(port["to"]), np.array([row[0] for row in rows])
        what = {"part": w["parts"][0] if w["parts"] else str(r.get("id")), "route": r.get("id"), "kind": r.get("kind"), "moving": bool(r.get("moving"))}
        on = [{i for i in row[2] if not loose(i)} for row in rows]
        free = []  # the longest stretch that nothing holds, and the longest one that only what lies along it does (a carrier may, where the ends move apart)
        for most, held in ((FREE_SPAN_MM, [bool(x or row[3] or any(a <= row[0] <= b for a, b in w["inside"])) for x, row in zip(on, rows)]),
                           (FREE_SHEATH_MM if A == B else math.inf, [bool(x) for x in on])):
            start, longest, there = None, 0.0, None
            for (x, q, *_), h in zip(rows, held):
                start = None if h else start or (x, q)
                if start and x - start[0] > longest:
                    longest, there = x - start[0], start[1]
            if longest > most:
                free.append({"free_mm": round(longest, 1), "from_mm": [round(float(v), 1) for v in there]})
        if free and not any((x["part"], x["from_mm"]) == (what["part"], free[-1]["from_mm"]) for x in out["lines_in_the_air"]):  # a trunk of several lines
            out["lines_in_the_air"].append({**what, **free[-1]})
        for end, q, x in (("from", rows[0][1], on[0]), ("to", rows[-1][1], on[-1])):
            among = [i for i, s in enumerate(solids) if s[0] == port[end]]
            if among and not x and not near(q, w["reach"], among):  # nor at a plug or a terminal of it
                v = BRepBuilderAPI_MakeVertex(gp_Pnt(*map(float, q))).Vertex()
                out["lines_off_their_port"].append({**what, "end": end, "port": port[end], "at_mm": [round(float(x), 1) for x in q],
                                                    "gap_mm": round(min(BRepExtrema_DistShapeShape(v, solids[i][1]).Value() for i in among), 1)})
        if not (A or B) or w["parts"] and fastened.issuperset(w["parts"]):  # nor does a tube that goes with an item as a whole bend
            continue
        # a line goes from what carries its one end over what stays to what carries its other: `i` and `j` are where it changes over
        by, last = [{carried(solids[i][0]) for i in x} for x in on], len(rows) - 1
        n = [np.concatenate([[0], np.cumsum([g in x for x in by])]) for g in (A, (), B)]
        _, i, j = max((n[0][i] + n[1][j] - n[1][i] + n[2][-1] - n[2][j], i, j) for i in range(last + 2) for j in range(i, last + 2))
        held = [np.array(sorted({k for k in range(a, b) if g in by[k]} | more), int) for g, a, b, more in ((A, 0, i, {0}), ((), i, j, set()), (B, j, last + 1, {last}))]
        q0, named = dict.fromkeys(motions, 0.0), [k for k in dict.fromkeys(A + B) if k in ends and (k in A) != (k in B)]
        qs = []
        for q in itertools.product(*(ends[k] for k in named)):
            q = {**q0, **dict(zip(named, q))}
            away = [motions[k]["item"] for k in named if q[k] and motions[k].get("item")]
            if len(away) > len(set(away)):  # an item is at one place at a time
                continue
            for k in named:
                q = led(q, k, ends, leads)
            qs.append(q)
        pts = np.array([row[1] for row in rows], float)
        X = [np.array([pts @ T[:3, :3].T + T[:3, 3] for q in [q0, *qs] for T in [place(g, q)]]) for g in (A, (), B)]

        def between(g, h, a, b):
            """The nearest two places where parts `g` and `h` may hold a line that is long enough between them wherever they stand."""
            far = np.linalg.norm(X[g][:, a][:, :, None] - X[h][:, b][:, None], axis=3).max(0)
            free = at[b][None] - at[a][:, None]
            free = np.where((far <= free + w["reach"]) & (free >= 0), free, np.inf)
            return (a[np.unravel_index(free.argmin(), free.shape)[0]], b[np.unravel_index(free.argmin(), free.shape)[1]]) if np.isfinite(free).any() else None
        one = between(0, 1, held[0], held[1]) if len(held[1]) else None
        two = between(1, 2, held[1][held[1] >= one[1]], held[2]) if one else None
        if two:
            holds = [(0, port["from"]), (one[0], port["from"]), (one[1], None), (two[0], None), (two[1], port["to"]), (last, port["to"])]
        elif A == B:
            holds = [(0, port["from"]), (last, port["to"])]
        else:
            one = between(0, 2, held[0], held[2])
            if one is None:
                far = np.linalg.norm(X[0][:, 0] - X[2][:, last], axis=1)
                q = [q0, *qs][int(far.argmax())]
                out["lines_too_short"].append({**what, "ends": [port["from"], port["to"]], "at": {k: q[k] for k in named},
                                               "apart_mm": round(float(far.max()), 1), "length_mm": round(long, 1)})
            i, j = one or (0, last)
            holds = [(0, port["from"]), (i, port["from"]), (j, port["to"]), (last, port["to"])]
        ties = {i: [row[0] for row in rows if i in row[2]] for row in rows for i in row[2] if loose(i) and i not in tied}
        tied.update(ties)
        out["lines_held"][str(r.get("id"))] = {"length_mm": round(long, 1), "holds": [[round(float(at[k]), 1), part] for k, part in dict.fromkeys(holds)],
                                               "with": [[n, None] for n in dict.fromkeys(w["parts"] + [solids[i][0] for i in w["sheath"] if along[i][1] == r.get("id")])]
                                               + [[solids[i][0], round((x[0] + x[-1]) / 2, 1)] for i, x in ties.items()]}
    return out


def numbers(t: dict) -> tuple[list, list]:
    short, unread = [], []
    for m in t.get("margins") or []:
        need, has, sense = (m.get("needs"), m.get("has"), m.get("sense")) if isinstance(m, dict) else (None, None, None)
        if not all(number(v) for v in (need, has)) or sense not in ("at_least", "at_most"):
            unread.append(str(m.get("requirement") if isinstance(m, dict) else m))
        elif (has < need) if sense == "at_least" else (has > need):
            short.append({k: m.get(k) for k in ("requirement", "what", "needs", "has", "unit", "sense", "part")})
    return short, unread


class Memo:
    """What an earlier check of the same inputs worked out (a JSON file): every part is kept under the hash of what it depends on."""

    def __init__(self, path: Path | None, *base: Path):
        self.path, self.rows, self.new = path, {}, {}
        self.base = [hashlib.sha256(f.read_bytes()).hexdigest() for f in base] if path else []
        try:
            self.rows = json.loads(path.read_text(encoding="utf-8")) if path and path.is_file() else {}
        except (OSError, ValueError):
            pass

    def get(self, name: str, on, make):
        if not self.path:
            return make()
        key = hashlib.sha256(json.dumps([self.base, on], sort_keys=True).encode("utf-8")).hexdigest()
        row = self.rows.get(name) if isinstance(self.rows, dict) else None
        if not isinstance(row, dict) or row.get("key") != key:
            row = {"key": key, "value": json.loads(json.dumps(make()))}
        self.new[name] = row
        return row["value"]

    def save(self) -> None:
        if self.path:
            self.path.write_text(json.dumps(self.new), encoding="utf-8")


def check(step: Path, trace: Path | None = None, envelope: list | None = None, seats: list | None = None, concept: dict | None = None,
          memo: Path | None = None, only_lines: bool = False) -> dict:
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer

    def volume(shape) -> float:
        g = GProp_GProps()
        BRepGProp.VolumeProperties_s(shape, g)
        return g.Mass()

    kept, read = Memo(memo, step, Path(__file__)), {}

    def shapes() -> list:
        """The solids of the parts as they lie in the file, read once and only when something has to look at them."""
        if "rows" not in read:
            read["leaves"], read["rows"] = load(step), []
            for name, shape in read["leaves"] or []:
                ex = TopExp_Explorer(shape, TopAbs_SOLID)
                while ex.More():
                    read["rows"].append((name, ex.Current()))
                    ex.Next()
        return read["rows"]

    def measured():
        rows = shapes()
        if read["leaves"] is None:
            return None
        out = []
        for _, s in rows:
            b = Bnd_Box()
            BRepBndLib.Add_s(s, b, False)
            out.append((b.Get(), volume(s), BRepCheck_Analyzer(s).IsValid()))
        have = Counter(name for name, _ in rows)
        return {"names": [name for name, _ in read["leaves"]], "of": [name for name, _ in rows], "solids": out,
                "empty": [name for name, shape in read["leaves"] if not TopExp_Explorer(shape, TopAbs_SOLID).More()], "n": sum(have.values())}

    whole = kept.get("parts", None, measured)
    if whole is None:
        return {"reads": False, "problems": [f"{step.name} cannot be read as a STEP assembly"]}
    flat = [(name, None, tuple(b), v, valid) for name, (b, v, valid) in zip(whole["of"], whole["solids"], strict=True)]  # (part name, solid, box, volume, valid)

    def full() -> list:
        return [(name, s, *row[2:]) for (name, s), row in zip(shapes(), flat, strict=True)]
    try:
        up = json.loads((trace.parent / "cad_revisions.json").read_text(encoding="utf-8")).get("up_axis") if trace else None
    except (OSError, ValueError, AttributeError):
        up = None
    if only_lines:
        return {"reads": True, **lines(full(), handled(json.loads(trace.read_text(encoding="utf-8")), seats), up or "+Z")}
    empty, n = whole["empty"], len(flat)

    def pairs():
        solids, faces = full(), {}

        def skin(i, box) -> list:
            if i not in faces:
                faces[i] = skins(solids[i][1])
            return [x for x in faces[i] if box_gap(x[0], box) <= TOUCH_MM]
        overlaps, touched, near = [], [False] * n, []
        for i in range(n):
            a = solids[i][2]
            for j in range(i + 1, n):
                b = solids[j][2]
                gap, v = box_gap(a, b), 0.0
                if gap > TOUCH_MM:
                    continue
                if gap < -1e-6:
                    v = (shared(solids[i][1], solids[j][1]) or (0.0,))[0]
                    if v > max(OVERLAP_MM3, OVERLAP_SHARE * min(solids[i][3], solids[j][3])):
                        overlaps.append({"a": solids[i][0], "b": solids[j][0], "volume_mm3": round(v, 1)})
                        touched[i] = touched[j] = True
                        continue
                if v > 0:
                    touched[i] = touched[j] = True
                else:
                    near.append((i, j))
        near = [(len(p) * len(q), i, j) for i, j in near if not (touched[i] and touched[j])
                for p, q in [(skin(i, solids[j][2]), skin(j, solids[i][2]))]]
        for _, i, j in sorted(near):  # the pairs with few faces first: a pair whose parts both touch something by then is not measured
            if not (touched[i] and touched[j]) and touching(skin(i, solids[j][2]), skin(j, solids[i][2])):
                touched[i] = touched[j] = True
        return overlaps, touched
    overlaps, touched = kept.get("pairs", None, pairs)
    solids = flat
    names = whole["names"]
    lo = [min(s[2][k] for s in solids) for k in range(3)] if solids else [0, 0, 0]
    hi = [max(s[2][k + 3] for s in solids) for k in range(3)] if solids else [0, 0, 0]
    out = {"reads": True, "parts": len(names), "solids": n, "box_mm": [round(hi[k] - lo[k], 1) for k in range(3)],
           "invalid": sorted({s[0] for s in solids if not s[4] or s[3] <= 0}), "without_solid": empty,
           "overlaps": overlaps, "touching_nothing": sorted({solids[i][0] for i in range(n) if not touched[i]}) if n > 1 else [],
           "unnamed": sum(1 for x in names if not x.strip()),
           "names_used_twice": sorted(k for k, v in Counter(names).items() if v > 1 and k.strip()),
           **({} if trace else {"part_names": dict(Counter(names))})}  # a CAD that came as a file has no record that tells its parts
    if trace and trace.exists():
        try:
            t = json.loads(trace.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            t = None
            out["trace_error"] = str(e)
        if isinstance(t, dict):
            listed = [p.get("name") for p in t.get("parts") or [] if isinstance(p, dict)]
            out["parts_missing_in_trace"] = sorted(set(names) - set(listed))
            out["trace_parts_not_in_cad"] = sorted(x for x in set(listed) - set(names) if x)
            out["parts_without_requirement"] = sorted(p.get("name") or "" for p in t.get("parts") or []
                                                      if isinstance(p, dict) and not p.get("requirements"))
            out["unresolved_requirements"] = [u.get("requirement") for u in t.get("unresolved") or [] if isinstance(u, dict)]
            out |= told(t, names, concept)
    if envelope and solids:
        out["envelope_mm"], out["outside_envelope"] = outside([(s[0], s[2]) for s in solids], envelope, up or "+Z")
    if trace and trace.exists() and isinstance(t, dict) and solids:
        out["motion_overlaps"], out["motion_outside_envelope"], out["motion_checks"] = kept.get(
            "motions", [t, envelope, out.get("envelope_mm"), up, *(goes := (concept or {}).get("reaches_out") or [])],
            lambda: moved(full(), t, envelope, out.get("envelope_mm"), up or "+Z", goes))
        met = {(o["a"], o["b"]) for k in ("overlaps", "motion_overlaps") for o in out.get(k) or []}
        out["pose_overlaps"] = kept.get("poses", [t, sorted(map(sorted, met))], lambda: played(full(), t, met))
        out["motions_not_checked"] = [r["motion"] for r in out["motion_checks"] if r["status"] != "checked"]
        out["openings"] = len(t.get("openings") or [])
        out["openings_blocked"], out["openings_unreadable"] = kept.get("openings", t, lambda: passages(full(), t))
        out["margins"] = len(t.get("margins") or [])
        out["margins_short"], out["margins_unreadable"] = numbers(t)
        borne = handled(t, seats)
        out |= kept.get("lines", [borne, up], lambda: lines(full(), borne, up or "+Z"))
    out["scope"] = SCOPE

    def seated() -> dict:
        out, solids = {}, full()
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
        from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

        def upright(shape, s, at):
            (x, y, z), (w, dp, h) = at, (s[0], s[0], s[1]) if shape == "cylinder" else s
            solid = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x, y, z), gp_Dir(0, 0, 1)), w / 2, h).Shape() if shape == "cylinder" \
                else BRepPrimAPI_MakeBox(gp_Pnt(x - w / 2, y - dp / 2, z), w, dp, h).Shape()
            return solid, (x - w / 2, y - dp / 2, z, x + w / 2, y + dp / 2, z + h)

        told_ = t if trace and trace.exists() and isinstance(t, dict) else None
        ids = {p.get("id"): p.get("name") for p in (told_ or {}).get("parts") or [] if isinstance(p, dict)}
        moving = {ids.get(i) for m in ((told_ or {}).get("explain") or {}).get("motions") or [] if isinstance(m, dict) for i in m.get("parts") or []}
        out["seats"], out["seats_blocked"], out["seats_unsupported"], out["seats_tight"], out["seats_snug"] = len(seats), [], [], [], []
        out["seats_no_hand"], out["seats_covered"], at = [], [], places(seats)
        away = {p.get("name"): p["goes_with"] for p in (told_ or {}).get("parts") or [] if isinstance(p, dict) and p.get("goes_with")}
        out["goes_with_unknown"] = sorted(n for n, s in away.items() if s not in at)
        solids = [s for s in solids if away.get(s[0]) not in at]
        fits = {f.get("seat"): f for f in (told_ or {}).get("fits") or [] if isinstance(f, dict) and (f.get("parts") or f.get("on"))}
        if told_ is not None:
            out["seats_without_fit"] = sorted(str(q["id"]) for q in seats if q["id"] not in fits)
        drawn, (motions, ends, leads, carried, place) = solids, poser(told_ or {})

        def standing(pose) -> list:
            """The solids with each motion where the record says it stands while the item is there."""
            at, rows = dict.fromkeys(motions, 0.0), []
            for k, v in (pose if isinstance(pose, dict) else {}).items():
                if k not in motions or not number(v) or k in ends and not min(ends[k]) - 1e-6 <= v <= max(ends[k]) + 1e-6:
                    return drawn
                at = led({**at, k: v}, k, ends, leads)
            for x in drawn if any(at.values()) else ():
                if any(at[k] for k in carried(x[0])):
                    solid, b = put(x[1], place(carried(x[0]), at)), Bnd_Box()
                    BRepBndLib.Add_s(solid, b, False)
                    x = (x[0], solid, b.Get(), *x[3:])
                rows.append(x)
            return rows or drawn
        for q in seats:
            solids = standing(fits.get(q["id"], {}).get("pose"))
            room = q.get("clearance_mm", (concept or {}).get("clearance_mm"))
            room = room if number(room) and told_ is not None else 0.0  # without a trace nothing says which parts stay
            fit = q.get("fit_mm", FIT_MM)
            fit = fit if number(fit) and fit > 0 and told_ is not None and q["size_mm"][-1] > fit else 0.0
            if fit:
                wide, wb = upright(q["shape"], [*(v + 2 * fit for v in q["size_mm"][:-1]), q["size_mm"][-1] - fit],
                                   [*q["at_mm"][:2], q["at_mm"][2] + fit])
                closes = fits[q["id"]].get("closes") if q["id"] in fits else None  # without a word of the record: every part a motion moves
                opening = moving if not isinstance(closes, list) else {ids.get(i) for m in (told_.get("explain") or {}).get("motions") or []
                                                                         if isinstance(m, dict) and m.get("name") in closes for i in m.get("parts") or []}
                for name, solid, b, _, _ in solids:
                    if name in opening or box_gap(wb, b) > 0:
                        continue
                    v = (shared(wide, solid) or (0.0,))[0]
                    if v > OVERLAP_MM3:
                        out["seats_snug"].append({"seat": q["id"], "part": name, "fit_mm": fit, "volume_mm3": round(v, 1)})
            if q.get("hand") and told_ is not None:  # the gripper comes straight down round the item: the closing direction that meets least
                top, ways = q["at_mm"][2] + q["size_mm"][-1], []
                for axis in q["hand"]["closing"]:
                    met = {}
                    for along, across, low, high in (q["hand"]["fingers"], q["hand"]["body"]):
                        zone, zb = upright("box", [along, across, high - low] if axis == "x" else [across, along, high - low], [*q["at_mm"][:2], top + low])
                        for name, solid, b, _, _ in solids:
                            if name in moving or box_gap(zb, b) > -1e-6:
                                continue
                            v = (shared(zone, solid) or (0.0,))[0]
                            if v > OVERLAP_MM3:
                                met[name] = max(met.get(name, 0.0), b[5] - max(zb[2], b[2]))
                    ways.append((sum(met.values()), axis, met))
                _, axis, met = min(ways, key=lambda x: x[0])
                out["seats_no_hand"] += [{"seat": q["id"], "part": name, "closing": axis, "too_high_mm": round(v, 1)} for name, v in met.items()]
            stack = [(None, *upright(q["shape"], q["size_mm"], q["at_mm"]))] + [
                (r["item"], *upright(r["shape"], r["size_mm"], [q["at_mm"][i] + r["at_mm"][i] for i in range(3)])) for r in q.get("riders") or []]
            held, near, on, leaves = False, {}, {}, len({k.partition(".")[0] for k, (i, _) in at.items() if i == q["item"]}) > 1
            for name, solid, b, _, _ in solids:
                for rider, item, a in stack:
                    gap = box_gap(a, b)
                    if gap > max(TOUCH_MM, room):
                        continue
                    v = (shared(item, solid) or (0.0,))[0] if gap < -1e-6 else 0.0
                    try:
                        d = BRepExtrema_DistShapeShape(item, solid)
                        far = d.Value() if d.IsDone() else None
                    except Exception:  # noqa: BLE001
                        far = None
                    if rider is None:
                        held = held or v > OVERLAP_MM3 or (far is not None and far <= TOUCH_MM)
                        if v <= OVERLAP_MM3 and far is not None and far <= TOUCH_MM:
                            on[name] = b[2] >= a[5] - TOUCH_MM
                    if v > OVERLAP_MM3:
                        out["seats_blocked"].append({"seat": q["id"], "part": name, "volume_mm3": round(v, 1), **({"rider": rider} if rider else {})})
                    if far is not None and far < near.get(name, (math.inf,))[0]:
                        near[name] = (far, rider)
            for o in seats if not held else ():  # it stands on the item of another seat
                if o["id"] == fits.get(q["id"], {}).get("on") and o is not q:
                    d = BRepExtrema_DistShapeShape(stack[0][1], upright(o["shape"], o["size_mm"], o["at_mm"])[0])
                    held = d.IsDone() and d.Value() <= TOUCH_MM
            if not held:
                out["seats_unsupported"].append(q["id"])
            if leaves and told_ is not None and not all(on.values()):
                out["seats_covered"] += [{"seat": q["id"], "item": q["item"], "part": name} for name, top in on.items() if top and name not in moving]
            out["seats_tight"] += [{"seat": q["id"], "part": name, "gap_mm": round(far, 2), "clearance_mm": room, **({"rider": rider} if rider else {})}
                                   for name, (far, rider) in sorted(near.items()) if name not in moving and TOUCH_MM < far < room - 1e-6]
        return out
    if seats and solids:
        out |= kept.get("seats", [seats, concept.get("clearance_mm") if concept else None, t if trace and trace.exists() else None], seated)
    kept.save()
    problems = []
    for key, text in (("invalid", "solids that are not valid"), ("without_solid", "parts without a solid"),
                      ("overlaps", "pairs of solids that overlap"), ("touching_nothing", "parts that touch no other part"),
                      ("names_used_twice", "part names used more than once"), ("parts_missing_in_trace", "parts the trace does not list"),
                      ("trace_parts_not_in_cad", "trace parts the CAD does not have"),
                      ("outside_envelope", "parts that reach out of the module's envelope"),
                      ("motion_overlaps", "places where a moving part meets a part that stays, somewhere along its motion"),
                      ("pose_overlaps", "pairs of parts that meet when the steps are played in their order, with several motions away from the drawn pose"),
                      ("motion_outside_envelope", "moving parts that leave the module's envelope along their motion"),
                      ("bought_without_source", "bought parts without maker, part number, page or the kind of their model"),
                      ("official_without_terms", "maker's models used without their terms named"),
                      ("generated_without_confirmed_size", "models drawn from a data sheet without the sizes taken from it"),
                      ("routes_with_unknown_end", "routes that name a part the trace does not have, or no port"),
                      ("lines_in_the_air", "cables and hoses with a stretch that hangs in the air (no plate, frame, wall, duct, carrier "
                                           "or clip under or beside it)"),
                      ("lines_off_their_port", "ends of cables and hoses in the air, away from the part they name"),
                      ("lines_too_short", "cables and hoses shorter than the way between their ends when a motion stands at an end of its range"),
                      ("explanation_missing", "missing explanation of how the module works"),
                      ("motions_with_unknown_part", "motions of the explanation without parts of the trace"),
                      ("motions_not_explained", "motions of the description the explanation leaves out"),
                      ("connections_without_route", "connections of the description no route carries"),
                      ("seats_blocked", "places where a part is in the room of an item on its seat"),
                      ("seats_unsupported", "seats where nothing carries the item"),
                      ("seats_tight", "parts that stay nearer to an item on its seat than the clearance without holding it"),
                      ("seats_snug", "parts that stay and leave an item less room beside it than the placing allowance: the place cannot be loaded"),
                      ("seats_no_hand", "parts that stay in the room of the gripper that comes down round the item on its seat (`hand`)"),
                      ("seats_covered", "parts that remain in place on top of an item that must leave its seat"),
                      ("goes_with_unknown", "parts that move with an item at a seat missing from the description"),
                      ("seats_without_fit", "seats the record says nothing about (`fits`: what carries, locates or holds the item there)"),
                      ("steps_time_mismatch", "operations whose steps do not state the time the description fixes for them"),
                      ("steps_repeated", "operations of a repeat that the explanation carries out more than once"),
                      ("openings_blocked", "openings that a solid blocks"),
                      ("margins_short", "requirements with a number that the design does not reach"),
                      ("unresolved_requirements", "requirements the trace calls unresolved"),
                      ("operations_without_step", "operations of the description that no step of the explanation carries out"),
                      ("steps_of_unknown_operation", "steps that name an operation the description does not have"),
                      ("steps_without_target", "steps that move a part without saying how far (to)"),
                      ("steps_out_of_range", "steps whose target lies outside the range of their motion"),
                      ("components_without_part", "components of the description that no part is or belongs to"),
                      ("given_not_used", "components whose shape the person gave (input/given) and no supplied part of the record brings in"),
                      ("safety_not_answered", "safety notes of the description that neither parts nor a caution of the record answer"),
                      ("access_not_stated", "missing statement of how the module is put together and reached for maintenance"),
                      ("ways_not_answered", "ways of working chosen in the concept that no parts of the record carry out")):
        if out.get(key):
            problems.append(f"{len(out[key])} {text}")
    if out["unnamed"]:
        problems.append(f"{out['unnamed']} parts without a name")
    out["problems"] = problems
    out["not_checked"] = [f"{len(out[key])} {text}" for key, text in (
        ("motions_not_checked", "motions the check could not look at"),
        ("motions_never_played", "motions that only steps without an operation move, in a module others hand items to (the replay and the "
                                 "simulator play the steps of operations only, so a part that must free a seat for a hand-over stays where it is drawn)"),
        ("openings_unreadable", "openings without two points and a diameter"),
        ("lines_unreadable", "cables and hoses without the points of their route (path_mm) or a diameter"),
        ("margins_unreadable", "margins without two numbers and a sense")) if out.get(key)]
    if trace and trace.exists() and isinstance(t, dict):
        out["criteria"], out["detail_scope"] = review(out, t)
    return out


def main(argv: list[str]) -> int:
    opt, args = {}, [a for a in argv if a != "--lines"]
    for key in ("--json", "--envelope", "--seats", "--concept", "--memo"):
        if key in args:
            i = args.index(key)
            opt[key] = args[i + 1]
            del args[i:i + 2]
    if not args:
        print(__doc__)
        return 2
    env = [float(v) for v in opt["--envelope"].split(",")] if opt.get("--envelope") else None
    seats = json.loads(Path(opt["--seats"]).read_text(encoding="utf-8")) if opt.get("--seats") else None
    concept = json.loads(Path(opt["--concept"]).read_text(encoding="utf-8")) if opt.get("--concept") else None
    out = check(Path(args[0]), Path(args[1]) if len(args) > 1 else None, env, seats, concept,
                Path(opt["--memo"]) if opt.get("--memo") else None, only_lines="--lines" in argv)
    if "--json" in opt:
        Path(opt["--json"]).write_bytes(json.dumps(out, ensure_ascii=False, indent=1).encode("utf-8"))
    if not out["reads"]:
        print(out["problems"][0])
        return 1
    if "--lines" in argv:
        return 0
    print(f"{out['parts']} parts, {out['solids']} solids, box {out['box_mm']} mm")
    for o in out["overlaps"]:
        print(f"overlap: {o['a']} and {o['b']} share {o['volume_mm3']} mm3")
    for o in out.get("outside_envelope") or []:
        print(f"outside the envelope: {o['part']} by " + ", ".join(f"{v} mm ({s})" for s, v in o["by_mm"].items()))
    for o in out.get("motion_overlaps") or []:
        print(f"overlap along {o['motion']} at {o['at']:g}: {o['a']} and {o['b']} share {o['volume_mm3']} mm3")
    for o in out.get("pose_overlaps") or []:
        print(f"overlap in step {o['step']} ({', '.join(f'{m} at {v:g}' for m, v in o['pose'].items())}): {o['a']} and {o['b']} share {o['volume_mm3']} mm3")
    if out.get("pose_overlaps"):
        print("(where two motions go at the same time, say so in the later step: `beside`)")
    for o in out.get("motion_outside_envelope") or []:
        print(f"outside the envelope along {o['motion']} at {o['at']:g}: {o['part']} by " + ", ".join(f"{v} mm ({s})" for s, v in o["by_mm"].items()))
    for o in out.get("seats_blocked") or []:
        print(f"in the room of the item on seat {o['seat']}" + (f" (of {o['rider']}, which stands on it)" if o.get("rider") else "")
              + f": {o['part']} ({o['volume_mm3']} mm3)")
    for o in out.get("seats_tight") or []:
        print(f"nearer than {o['clearance_mm']:g} mm to the item on seat {o['seat']}" + (f" (to {o['rider']}, which stands on it)" if o.get("rider") else "")
              + f" without touching it: {o['part']} ({o['gap_mm']:g} mm)")
    for o in out.get("seats_snug") or []:
        print(f"less than {o['fit_mm']:g} mm of room beside the item on seat {o['seat']}: {o['part']} stays there ({o['volume_mm3']} mm3 of the "
              "room the item needs to be put in); widen the place and give it a lead-in, and centre or clamp the item with a part that moves "
              "where it must stand exactly")
    for o in out.get("seats_no_hand") or []:
        print(f"in the room of the gripper at seat {o['seat']} (its fingers closing along {o['closing']}): {o['part']} stays there and reaches "
              f"{o['too_high_mm']:g} mm above the lowest the gripper comes")
    for o in out.get("seats_covered") or []:
        print(f"{o['part']} remains in place on top of the item in seat {o['seat']}, but {o['item']} must leave that seat. For a part fastened to the "
              f"item that moves with it (such as a tube, hose union, or cable on a cap or probe), set `goes_with` to `\"{o['seat']}\"` in `parts`")
    for o in out.get("seats_unsupported") or []:
        print(f"seat {o}: nothing carries the item there. Where a motion brings what carries it, `fits` says where the motions stand while the item is "
              "there (`pose`); where it stands on the item of another seat, `on` names that seat")
    for o in out.get("seats_without_fit") or []:
        print(f"seat {o}: `fits` of the record does not say what carries, locates or holds the item there")
    for o in out.get("steps_time_mismatch") or []:
        print(f"time of {o['operation']}: the description fixes {o['concept_seconds']:g} s, its steps state {o['steps_seconds']:g} s")
    for o in out.get("steps_repeated") or []:
        print(f"{o['operation']} belongs to repeat {o['repeat']} and is explained more than once (steps {', '.join(map(str, o['steps']))}): "
              "explain it once, the repeat is carried out by the control")
    for o in out.get("lines_in_the_air") or []:
        print(f"in the air: {o['route']} {o['part']}, {o['free_mm']:g} mm from {o['from_mm']} on")
    for o in out.get("lines_off_their_port") or []:
        print(f"line {o['route']} {o['part']}: its end `{o['end']}` at {o['at_mm']} is {o['gap_mm']:g} mm from {o['port']}, which it names")
    for o in out.get("lines_too_short") or []:
        print(f"line {o['route']} {o['part']} is {o['length_mm']:g} mm long; {' and '.join(map(str, o['ends']))} are {o['apart_mm']:g} mm apart with "
              + ", ".join(f"{k} at {v:g}" for k, v in o["at"].items()))
    for o in out.get("openings_blocked") or []:
        print(f"opening {o['opening']} ({o.get('what') or 'no name'}) is blocked by {o['part']} at {o['at_mm']} mm")
    for o in out.get("margins_short") or []:
        print(f"margin {o['requirement']} ({o.get('what') or ''}): needs {'at least' if o['sense'] == 'at_least' else 'at most'} "
              f"{o['needs']:g} {o.get('unit') or ''}, the design reaches {o['has']:g}")
    for r in out.get("motion_checks") or []:
        print(f"motion {r['motion']}: " + (f"looked at {r['solids']} solids against {r['against']} at {r['places']}" if r.get("places") else
                                           r.get("why") or r["status"]) + ("" if r["status"] == "checked" else " (not looked at)"))
    for key in ("invalid", "without_solid", "touching_nothing", "names_used_twice", "parts_missing_in_trace",
                "trace_parts_not_in_cad", "parts_without_requirement", "unresolved_requirements", "bought_without_source",
                "official_without_terms", "generated_without_confirmed_size", "routes_with_unknown_end", "explanation_missing",
                "motions_with_unknown_part", "motions_not_explained", "connections_without_route", "operations_without_step",
                "steps_of_unknown_operation", "goes_with_unknown", "steps_without_target", "steps_out_of_range", "motions_never_played", "components_without_part",
                "given_not_used", "components_from_asset", "made_parts_simplified", "openings_unreadable", "margins_unreadable", "safety_not_answered", "access_not_stated", "ways_not_answered"):
        if out.get(key):
            print(f"{key.replace('_', ' ')}: {', '.join(map(str, out[key]))}")
    for r in out.get("criteria") or []:
        print(f"review, {r['id']}: {r['status']}" + (" (" + ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in r["found"].items()) + ")" if r["found"] else "")
              + (f"; {r['note']}" if r.get("note") else ""))
    print("no problem found" if not out["problems"] else "to look at: " + "; ".join(out["problems"]))
    if out["not_checked"]:
        print("not decided by this check: " + "; ".join(out["not_checked"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
