"""Stage 1 checker and writer for a concept design (design.json, cadtwin.concept.v5). Standard library only.

    python concept.py chart design.json          the functions and their candidates: which stand, what is missing; recorded in logs/morph.jsonl
    python concept.py combine design.json        the combinations of the candidates: which can be designed, what was not looked at; recorded too
    python concept.py check design.json          writes `checks`, `totals` and `status` into the file, prints them
    python concept.py render design.json OUT     writes OUT/system.md and OUT/descriptions/<id>_<name>.txt
    python concept.py move design.json [quick]   the design with modules at the places given on stdin, checked and printed, not written;
                                                 quick: without planning the ways of the arms

`chart` and `combine` are run before any module is designed: the candidates for every function are set up and screened
against the requirements, then combined and examined, and only then is one combination recommended and designed. `check`
reads from their record whether that order was kept.

The checks compare what the file states: every task has a module, every hand-over has a link, the footprints fit the
space, the cost and power sums stay under the limits, every safety constraint is taken up, every seat of an item lies
in its module, and a robot taken from reference/robots.json (next to the file) reaches the seats or modules it serves.
They also say whether every condition of a method names where it comes from, whether a device is chosen for every
process module, whether the placed components stay inside the envelope of their module at both ends of their motion,
whether power and control parts stand in one shared cabinet, and whether every powered module is connected.
They follow one batch operation by operation (`operations`): every item is where its operation takes it from, every
seat it goes to is free, and every item ends where the batch says. When reach.py lies next to this file (or in flow/
of the repository) and numpy and scipy are installed, the motions of a robot arm are planned through the placed
components as boxes. Every check says what kind it is: `record` (the statements are there and agree), `sum`
(numbers added up), `geometry` (worked out from sizes and places), `process` (the items followed through the batch)
or `motion` (the way of the arm planned).
Times and repeats are followed as the design states them: an operation's `seconds` and `wait_s`, and `repeats` (a run of
operations done again until a condition is met, at most `max` times); `walk` plays a repeat as often as it is told.
A component the module's robot asset already contains (`provided_by`) is looked up in that robot's files.
A pass says the statements agree with each other. It does not say that a mechanism works, is safe or can be built.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import sys
from pathlib import Path

SCHEMA = "cadtwin.concept.v5"
PLAN = True  # whether the ways of the arms are planned
METHODS = ("check", "replay", "simulation", "person", "test")  # how a requirement is shown to be met
STAGES = ("concept", "cad", "sim", "system", "isaac", "device")  # and where
TOOLED = ("check", "replay", "simulation")
TIME_UNITS, SENSES = {"s": 1, "min": 60, "h": 3600}, ("at_least", "at_most")  # of a requirement whose time the check `time` measures
CHECKS = {
    "cost_sum": ("concept", "the high cost estimates of the modules add up to at most the limit of the requirement"),
    "power_peak": ("concept", "the peak power of the modules is at most the limit of the requirement"),
    "space": ("concept", "the footprints of the modules, as the concept sizes and places them, lie inside the outline, do not overlap and stay "
                         "under the height limit"),
    "batch": ("concept", "one batch followed on paper for the steps of the requirement: every item stands on the seat its operation takes it "
                         "from, the seat it goes to is free and made for it, and every repeat can be played up to its limit"),
    "batch_end": ("concept", "followed on paper, every item ends the batch on the seat `batch.ends` names"),
    "margin": ("cad", "the numbers the CAD record works out for the requirement, or for what a module needs for it (`margins`: needs against has)"),
    "model": ("sim", "the simulation model of every module that carries the requirement is built and its own checks passed"),
    "layout": ("system", "the modules as drawn stand inside the space, under the height limit and clear of each other"),
    "replay": ("system", "the rows of the batch that carry out the steps of the requirement are played by the models: none is missing, none "
                         "runs into something, and the checks on those rows pass (positions only, no forces)"),
    "end_state": ("system", "in the replay every item ends the batch where `batch.ends` says"),
    "time": ("system", "the time the replay gives each operation the plan names in `verify.operations`, for every sample and round, against "
                       "the `limit` of the requirement (`unit` s, min or h; `verify.sense`: `at_least` or `at_most`); with "
                       "`verify.span: \"batch\"` in place of the operations, the time of the whole replayed batch, from its first row to the "
                       "end of its last"),
    "run": ("isaac", "what the physics simulator reports for the rows of its steps and for the modules that carry it: an item set down stays "
                     "where the replay puts it, the joints reach their targets"),
}
BINDINGS = ("as_written", "result")
DECIDERS = ("person", "test", "supplier", "cad")  # who settles an open value
RECORD = ("text", "level", "limit", "unit", "group", "source", "parent", "rationale", "assumptions", "accept", "verify", "binding")  # of a requirement
DERIVED = ("text", "from", "rationale", "accept", "verify")  # of what a module needs for one (requires)
JUDGED = ("text", "level", "limit", "unit", "accept", "verify", "binding")  # what a verification result was made against
ASPECTS = ("requirements", "order", "handover", "interface", "shared")  # what a combination of candidates is examined on
FITS = ("yes", "no", "open")  # a candidate against one requirement
STATES = ("feasible", "open", "needs_person", "infeasible")  # a combination after its examination
VERDICTS = ("recommended", "alternative", "rejected")
SCORES = ("score", "scores", "total", "weight", "weights", "rank", "points")  # a comparison is words and numbers with units, not a sum
GROUPS = ("workflow", "space", "budget", "power", "safety", "optional")
LEVELS = ("must", "prefer", "open")
KINDS = ("new", "existing", "manual")
MOTIONS = ("prismatic", "revolute", "continuous", "orbit", "other")  # orbit: a circle without turning; other: a vibration
OPS = ("transfer", "present", "act")
PERS = ("sample", "batch")
GRIPS = ("top", "side", "suction", "rods")
TEXT_FIELDS = ("purpose", "principle", "input_state", "output_state")
LIST_FIELDS = ("components", "sequence", "requires")
LENGTH_MM = {"mm": 1, "cm": 10, "m": 1000, "um": 0.001, "µm": 0.001, "μm": 0.001, "inch": 25.4, "inches": 25.4}
LENGTHS = re.compile(r"(\d+(?:\.\d+)?(?:\s*[x×*]\s*\d+(?:\.\d+)?)*)\s*\(?(mm|cm|µm|μm|um|inch(?:es)?|m)(?![a-z/])(\s*(?:\^?[23]|[²³]))?", re.I)
SHAPES = {"cylinder": 2, "box": 3}  # size_mm: [diameter, height] and [width, depth, height]
BASES = ("source", "estimate", "open")
ROLES = ("process", "carrier", "utility", "tool")  # tool: a gripper of the person's own that an arm carries (asset.gripper)
MODES = ("automatic", "automated_manual", "custom")
WIRES = ("power", "signal", "air", "vacuum", "liquid", "dust")
SAFEGUARDS = {"stop": "how a person stops every motion", "guard": "what keeps people away from what moves",
              "interlock": "what stops a machine when its door or cover is opened", "electrical": "how the mains and a fault current are handled"}
READS = ("abstract", "full text", "page")
PASSING_MM = 2.0
PLACING_MM = 1.0
AT_POINT_M = 0.05  # how near a seat lies to the point the person marked on their equipment
NEAR_M = 0.5  # the fixed things of the room a module's description names: those this near to its footprint
EVIDENCE = ("video", "description", "photo", "cad", "assumption")
SOURCES = ("cad", "video", "description", "photos")


def read(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(path, doc) -> None:
    Path(path).write_bytes(json.dumps(doc, ensure_ascii=False, indent=1).encode("utf-8"))


def num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def robots(folder) -> dict:
    """reference/robots.json next to the design: the robots whose makers provide their models, by id."""
    try:
        return json.loads((Path(folder) / "reference" / "robots.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def robot_choice(folder) -> dict | None:
    """input/robots.json next to the design: the robot arm, mobile robot and gripper the person chose before the concept (None without it)."""
    try:
        c = json.loads((Path(folder) / "input" / "robots.json").read_text(encoding="utf-8")) if folder else None
    except (OSError, ValueError):
        return None
    return c if isinstance(c, dict) else None


def placed_layout(folder) -> dict | None:
    """input/layout.json next to the design: the equipment the person placed before the concept (None without any)."""
    try:
        c = json.loads((Path(folder) / "input" / "layout.json").read_text(encoding="utf-8")) if folder else None
    except (OSError, ValueError):
        return None
    return c if isinstance(c, dict) and c.get("devices") else None


def alike(rows: dict, rid: str, n: int = 3) -> list[str]:
    """The robot arms with motion data nearest to one without: by reach, payload and number of joints; a shareable one goes before."""
    me = rows.get(rid) or {}

    def far(r):
        gap = sum(abs(math.log(r[k] / me[k])) if me.get(k) and r.get(k) else 0.5 for k in ("reach_mm", "payload_kg"))
        return gap + (r.get("dof") != me.get("dof")) + (r.get("share") is False)
    return sorted((i for i, r in rows.items() if r.get("kind") in (None, "arm") and r.get("kinematics") and i != rid), key=lambda i: (far(rows[i]), i))[:n]


def tools_of(d: dict) -> dict:
    """The modules that are a gripper of the person's own (role tool), by id."""
    return {m.get("id"): m for m in d.get("modules") or [] if isinstance(m, dict) and m.get("role") == "tool"}


def tool_open(m: dict) -> list[str]:
    """What the system stage needs of a gripper of the person's own and the person did not give: it measures that on the gripper's model."""
    t = m.get("tool") or {}
    return [w for k, w in (("opening_mm", "its opening range"), ("grasp_mm", "the distance from its mounting face to its grasp line"),
                           ("closes", "the motion that closes it")) if t.get(k) is None and (k == "grasp_mm" or not t.get("suction"))]


def own_entry(m: dict) -> dict:
    """A gripper of the person's own as the robot list gives a gripper (its opening only where the person gave it)."""
    o = (m.get("tool") or {}).get("opening_mm")
    return {"name": f"{m.get('title') or m['name']} ({m['id']}, the person's own)", "kind": "gripper", **({"opening_mm": o} if o else {}),
            **({"type": "vacuum"} if (m.get("tool") or {}).get("suction") else {})}


def tool_errors(m: dict) -> list[str]:
    t, names = m.get("tool"), {mo.get("name") for mo in m.get("motions") or [] if isinstance(mo, dict)}
    o = (t or {}).get("opening_mm") if isinstance(t, dict) else None
    ok = isinstance(t, dict) and (o is None or (isinstance(o, list) and len(o) == 2 and all(num(v) for v in o) and 0 <= o[0] < o[1])) \
        and (t.get("grasp_mm") is None or (num(t["grasp_mm"]) and t["grasp_mm"] > 0)) and (t.get("closes") is None or t["closes"] in names) \
        and all(t.get(k) is None or (isinstance(t[k], str) and t[k].strip()) for k in ("step", "urdf")) and not (t.get("step") and t.get("urdf")) \
        and t.get("suction") in (None, False, True) and not (t.get("suction") and (o or t.get("closes")))
    if ok and m.get("place") is None and m.get("asset") is None and not m.get("seats") and m.get("outside") is None and bool(m.get("needs_cad")) != bool(t.get("urdf")):
        return []
    return [f"module {m.get('id')}: a gripper of the person's own (role tool) rides on an arm: no place, asset, seats or outside; `tool` is "
            "{opening_mm: [min, max] | null, grasp_mm: <mounting face to grasp line> | null, closes: <a name of its motions> | null, "
            "suction: <true when it holds with a vacuum cup: opening_mm and closes are then null>, step: <file> | null, "
            "urdf: <file> | null} (not both files); needs_cad is false with a URDF, true otherwise"]


def choice_check(d: dict, c: dict, known: dict | None) -> tuple[str, str]:
    """Does the design use the robot arm, mobile robot and gripper the person chose in input/robots.json?"""
    known, tools, bad = known or {}, tools_of(d), []
    assets = [m for m in d["modules"] if isinstance(m.get("asset"), dict)]
    mobile = [m for m in assets if (known.get(m["asset"]["robot"]) or {}).get("kind") == "mobile" or m["asset"].get("stops") is not None]
    arms = [m for m in assets if m not in mobile]
    want = {"arm": c.get("arm") or "auto", "mobile": c.get("mobile") or "none", "gripper": c.get("gripper") or "default"}
    for key, mine, words in (("arm", arms, "robot arm"), ("mobile", mobile, "mobile robot")):
        if want[key] == "none" and mine:
            bad.append(f"the person chose no {words}, the design has {', '.join(m['id'] + ' ' + m['asset']['robot'] for m in mine)}"
                       + ("; if the request asks for one, ask the person (status questions)" if key == "mobile" else ""))
        elif want[key] not in ("auto", "none"):
            bad += [f"{m['id']} is {m['asset']['robot']}, the person chose {want[key]}" for m in mine if m["asset"]["robot"] != want[key]]
    g = want["gripper"]
    for m in arms:
        has = m["asset"].get("gripper")
        if (g == "default" and has) or (g == "own" and has not in tools) or (g not in ("auto", "default", "own") and has != g):
            bad.append(f"{m['id']} carries {has or 'its own gripper'}, the person chose " + {"default": "the arm's own gripper (no asset.gripper)",
                                                                                              "own": "a gripper of their own (asset.gripper names its module, of role tool)"}.get(g, g))
    o = c.get("own") if isinstance(c.get("own"), dict) else {}
    for t in tools.values():
        tl, given = t.get("tool") if isinstance(t.get("tool"), dict) else {}, "urdf" if o.get("urdf") else "step" if o.get("step") else None
        if g not in ("own", "auto"):
            bad.append(f"{t['id']} is a gripper of the person's own, but the person chose {g}")
        elif given == "urdf" and (tl.get("urdf") != o["urdf"] or t.get("needs_cad")):
            bad.append(f"{t['id']}: the person gave its URDF {o['urdf']}: tool.urdf names it and needs_cad is false")
        elif given == "step" and (tl.get("step") != o["step"] or tl.get("urdf") or not t.get("needs_cad")):
            bad.append(f"{t['id']}: the person gave its STEP {o['step']}: tool.step names it and needs_cad is true")
        elif not given and (tl.get("step") or tl.get("urdf") or not t.get("needs_cad")):
            bad.append(f"{t['id']}: the person described it in words: the CAD stage draws it (needs_cad true, no file)")
    return ("fail" if bad else "pass"), ("the design does not follow the robots the person chose (input/robots.json): " + "; ".join(bad) if bad else
                                         f"the design follows the robots the person chose (input/robots.json): arm {want['arm']}, mobile robot "
                                         f"{want['mobile']}, gripper {g}" + (f" ({', '.join(tools)})" if g in ("own", "auto") and tools else ""))


def stands(m: dict) -> dict | None:
    """Where a module stands on the layout: the base of its robot arm, or the middle of its footprint."""
    at = (m.get("asset") or {}).get("at") if isinstance(m.get("asset"), dict) else None
    at = at if isinstance(at, dict) else m.get("place")
    return {"x": at["x"], "y": at["y"], "yaw_deg": at.get("yaw_deg") or 0} if at else None


def layout_check(d: dict, c: dict) -> list[tuple[str, str, str | None]]:
    """Does the equipment the person placed stand where they put it, in the size they gave?"""
    def spot(p):
        return f"({p['x']:g}, {p['y']:g}) m, turned {p['yaw_deg'] % 360:g} degrees"

    ids, bad = {x["id"] for x in c["devices"]}, []
    bad += [(f"{m['id']} names {m['device']}, which is not in the person's layout", m["id"]) for m in d["modules"] if m.get("device") and m["device"] not in ids]
    for x in c["devices"]:
        mine, want, robot = [m for m in d["modules"] if m.get("device") == x["id"]], x["place"], x.get("robot")
        if len(mine) != 1:
            bad.append((f"{x['id']} ({x['name']}) of the person's layout is " + ("in no module (`device`)" if not mine else f"in {len(mine)} modules"), None))
            continue
        m, who = mine[0], f"{mine[0]['id']} ({x['name']})"
        at = stands(m)
        if m.get("kind") != "existing":
            bad.append((f"{who} is of kind {m.get('kind')}: what the person placed is there already (existing)", m["id"]))
        if robot and (m.get("asset") or {}).get("robot") != robot:
            bad.append((f"{who} is {(m.get('asset') or {}).get('robot') or 'no robot of the list'}, the person placed {robot}", m["id"]))
        if not at or math.dist((at["x"], at["y"]), (want["x"], want["y"])) > 0.001 or abs((at["yaw_deg"] - want["yaw_deg"] + 180) % 360 - 180) > 0.5:
            bad.append((f"{who} stands at {spot(at) if at else 'no place'}, the person placed it at {spot(want)}", m["id"]))
        if not robot and (not m.get("size_m") or any(abs(a - b) > 0.001 for a, b in zip(m["size_m"], x["size_m"]))):
            bad.append((f"{who} is {' x '.join(f'{v:g}' for v in m.get('size_m') or [0])} m, the person gave {' x '.join(f'{v:g}' for v in x['size_m'])} m", m["id"]))
        spots = [s for s in seats(d).values() if s["module"] == m["id"] and s["on"] is None]
        for q in x.get("points") or [] if at else []:
            p = turned((0, 0, 0), (at["x"], at["y"], at["yaw_deg"]), (q["x"], q["y"]))
            if not any(math.dist((s["x"], s["y"]), p) <= AT_POINT_M for s in spots):
                bad.append((f"{who} has no seat within {AT_POINT_M * 1000:g} mm of ({p[0]:.3f}, {p[1]:.3f}) m, where the person puts items in and takes them out", m["id"]))
    (w, dp, h), o = c["space"]["size_m"], d["space"].get("outline_m") or [[0, 0]]
    box = [f(p[k] for p in o) for f in (min, max) for k in (0, 1)]
    if any(abs(a - b) > 0.001 for a, b in zip(box, (0, 0, w, dp))) or (h and d["space"].get("height_m") != h):
        bad.append((f"the space is not the work area of the person's layout ({w:g} x {dp:g} m" + (f", {h:g} m high)" if h else ")"), None))
    return [("fail", *b) for b in bad] or [("pass", f"the equipment the person placed ({', '.join(x['name'] for x in c['devices'])}) stands where they put it", None)]


def relaid(c: dict | None, d: dict, moved: set) -> dict | None:
    """The person's layout once they moved modules (ids) of a design themselves: their equipment is placed where it now stands."""
    at = {m["device"]: stands(m) for m in d["modules"] if m.get("device") and m["id"] in moved}
    return {**c, "devices": [{**x, "place": at.get(x["id"]) or x["place"]} for x in c["devices"]]} if c else None


def share_check(d: dict, known: dict | None, c: dict | None, folder) -> list[tuple[str, str]]:
    """A robot the list marks `share: no` keeps the finished project private, so the design takes one only when the person asked for it."""
    home, out, unasked = Path(folder) if folder else None, [], "the person did not ask for it"
    old = sorted((home / "logs").glob("design_before_reply_*.json"), key=lambda f: f.stat().st_mtime) if home else []
    before = old[-1].read_text(encoding="utf-8", errors="replace") if old else ""
    for m in d["modules"] if not twin(d) else []:
        a = m.get("asset") or {}
        rb, quote = (known or {}).get(a.get("robot")) or {}, a.get("quote")
        if rb.get("share") is not False or m.get("kind") == "existing":
            continue
        who = f"{m['id']} is {a['robot']} ({rb.get('name')}), whose licence does not allow public sharing"
        if (c or {}).get("mobile" if rb.get("kind") == "mobile" else "arm") == a["robot"]:
            out.append(("pass", f"{who}: the person chose it"))
        elif quote and home and said_by(home, quote):
            out.append(("pass", f"{who}: the person asked for it (\"{quote}\")"))
        elif f'"robot": "{a["robot"]}"' in before and unasked not in before:
            out.append(("pass", f"{who}: the design had it before the reply"))
        elif quote and home and (home / "input" / "files").is_dir():
            out.append(("unknown", f"{who}: \"{quote}\" is not in the request or a reply; does an attached file say it?"))
        else:
            out.append(("fail", f"{who}, and {unasked}: take one the list marks `share: yes`, or give the person's own words "
                                "that name it (six letters or more) in `quote` of the asset"))
    return out


def amt(x) -> str:
    """A number the way a person writes it: 15,000,000 and 0.25, never 1.5e+07."""
    if not num(x):
        return "?"
    return f"{x:,.0f}" if abs(x) >= 1000 or float(x).is_integer() else f"{x:g}"


def seats(d: dict) -> dict:
    """Every seat of the design by its key, in order."""
    out, count = {}, {}

    def put(key, t, **where):
        out[key] = {"seat": t["id"], "name": t.get("name"), "item": t["item"], "filled": bool(t.get("filled")), **where, "holds": None}
        if t.get("filled"):
            count[t["item"]] = count.get(t["item"], 0) + 1
            out[key]["holds"] = f"{t['item']}.{count[t['item']]}"

    for m in d.get("modules") or []:
        for t in m.get("seats") or []:
            nx, ny = t.get("grid") or (1, 1)
            dx, dy = (v / 1000 for v in (t.get("pitch_mm") or (0, 0)))
            for j in range(ny):
                for i in range(nx):
                    put(t["id"] if nx * ny == 1 else f"{t['id']}.{(i * ny + j if t.get('first') == 'y' else j * nx + i) + 1}", t, module=m["id"], on=None,
                        x=t["x"] + i * dx, y=t["y"] + j * dy, z=t["z"])
    todo = [(x["id"], t) for x in d.get("items") or [] for t in x.get("seats") or []]
    while todo:
        ready = [(o, t) for o, t in todo if not any(t2["item"] == o for _, t2 in todo)]
        if not ready:
            break
        for owner, t in ready:
            n = count.get(owner, 0)
            for k in range(1, n + 1):
                put(t["id"] if n == 1 else f"{t['id']}.{k}", t, module=None, on=f"{owner}.{k}", at_mm=list(t["at_mm"]),
                    **({"locked": True} if t.get("locked") else {}))
        todo = [x for x in todo if x not in ready]
    return out


def seat_words(ref) -> str:
    return " or ".join(ref) if isinstance(ref, list) else str(ref)


def item_box(x: dict) -> tuple[float, float, float]:
    """Width, depth and height of an item in metres."""
    s = x["size_mm"]
    return (s[0] / 1000, s[0] / 1000, s[1] / 1000) if x["shape"] == "cylinder" else (s[0] / 1000, s[1] / 1000, s[2] / 1000)


def item_drawing(x: dict) -> str | None:
    """The STEP file of an item, by its name in input/files/."""
    f = str(x.get("file") or "").replace("\\", "/").removeprefix("input/files/")
    return f if f.lower().endswith((".step", ".stp")) else None


def items_at(d: dict, mid: str) -> list[str]:
    """The items that stand in a module or are moved by it, to it or from it."""
    return sorted({v["item"] for v in seats(d).values() if v["module"] == mid} | {
        r["item"].split(".")[0] for r in (d.get("process") or {}).get("rows") or [] if r.get("item") and mid in (r["module"], r["by"], r["from_module"], r["to_module"])})


def item_text(x: dict, drawing: str | None = None) -> str:
    s = x["size_mm"]
    return (f"{x.get('title') or x.get('name') or x['id']} ({x['id']}): "
            + (f"cylinder, diameter {s[0]:g} mm, height {s[1]:g} mm" if x["shape"] == "cylinder" else
               f"round about its lying {x['round']} axis, diameter {s[2]:g} mm, length {s['xy'.index(x['round'])]:g} mm" if x.get("round") else
               f"box {s[0]:g} x {s[1]:g} x {s[2]:g} mm")
            + (f", {x['mass_g']:g} g" if num(x.get("mass_g")) else "") + grip_text(x) + (f", drawing {drawing or x['file']}" if x.get("file") else "")
            + (f", unavailable until {x['made_by']} makes it" if x.get("made_by") else ""))


def pose_ok(a) -> bool:
    return isinstance(a, dict) and all(num(a.get(k)) for k in "xyz")


def stops_ok(stops) -> bool:
    return isinstance(stops, list) and all(isinstance(s, dict) and str(s.get("name") or "").strip() and num(s.get("x")) and num(s.get("y"))
                                           and (s.get("yaw_deg") is None or num(s["yaw_deg"])) for s in stops) and len({s["name"] for s in stops}) == len(stops)


def stops_of(m: dict) -> list | None:
    """The stops of a module whose asset is a mobile robot (None for any other module)."""
    a = m.get("asset")
    return a["stops"] if isinstance(a, dict) and isinstance(a.get("at"), dict) and stops_ok(a.get("stops")) else None


def turned(home: tuple, now: tuple, p) -> tuple:
    """A point given with a mobile robot at `home` (x, y, yaw_deg), where it is with the robot at `now`."""
    a, dx, dy = math.radians(now[2] - home[2]), p[0] - home[0], p[1] - home[1]
    return (now[0] + dx * math.cos(a) - dy * math.sin(a), now[1] + dx * math.sin(a) + dy * math.cos(a), *p[2:])


def relocate(d: dict, places: list) -> dict:
    """The design with modules at other places (`id`, `x`, `y`, `yaw_deg` of the middle of the footprint): what a module is made of, its robot and its
    seats go with it, and so do the arms that stand on a mobile robot. The stops of a mobile robot stay where they are."""
    d = json.loads(json.dumps(d))
    mods, todo = {m["id"]: m for m in d["modules"]}, []
    for p in places:
        m = mods.get(p.get("id"))
        if not m or not m.get("place") or not all(num(p.get(k)) for k in ("x", "y")):
            raise ValueError(f"{p.get('id')} has no place in the layout that can be changed")
        home = (m["place"]["x"], m["place"]["y"], m["place"].get("yaw_deg") or 0)
        now = (p["x"], p["y"], p["yaw_deg"] if num(p.get("yaw_deg")) else home[2])
        todo += [(x, home, now) for x in (m, *(r for r in d["modules"] if ((r.get("asset") or {}).get("at") or {}).get("on") == m["id"]
                                                  and r["id"] not in {x.get("id") for x in places}))]
    items = {x["id"]: x for x in d.get("items") or []}
    for m, home, now in todo:
        turn = round((now[2] - home[2]) % 360, 6)

        def go(at):
            if isinstance(at, dict) and num(at.get("x")) and num(at.get("y")):
                x, y = turned(home, now, (at["x"], at["y"]))
                at.update(x=round(x, 6), y=round(y, 6), **({"yaw_deg": round(((at.get("yaw_deg") or 0) + turn) % 360, 6)} if turn else {}))
        for s in m.get("seats") or []:
            x = items[s["item"]]
            w, h = (x["size_mm"][0], x["size_mm"][0]) if x["shape"] == "cylinder" else x["size_mm"][:2]
            step = 90 if x["shape"] != "cylinder" and w == h and not x.get("round") or x["shape"] == "cylinder" and s.get("grid") else 1 if x["shape"] == "cylinder" else 180
            if step > 1 and turn % step:
                raise ValueError(f"{m['id']} can only rotate in {step}° steps here. Items on {s['id']} align with the layout's x and y axes. "
                                 "For other angles, request a concept change.")
            s["x"], s["y"] = (round(v, 6) for v in turned(home, now, (s["x"], s["y"])))
            if s.get("grid") and turn:
                (nx, ny), (dx, dy) = s["grid"], s["pitch_mm"]
                if turn == 180:
                    s["pitch_mm"] = [-dx, -dy]
                else:
                    s.update(grid=[ny, nx], pitch_mm=[-dy, dx] if turn == 90 else [dy, -dx])
                    if s.pop("first", None) != "y":
                        s["first"] = "y"
        for at in ((m.get("asset") or {}).get("at"), *(x for c in m.get("components") or [] for x in (c.get("at"), c.get("end"), (c.get("sweep") or {}).get("at")))):
            go(at)
        mine = {s["id"] for s in m.get("seats") or []}
        for o in d.get("operations") or [] if turn else []:
            if (o.get("at") or {}).get("path_mm") and str(o["at"].get("seat")).split(".")[0] in mine:
                o["at"]["path_mm"] = [[round(v, 3) for v in turned((0, 0, 0), (0, 0, turn), q)] for q in o["at"]["path_mm"]]
        if m.get("place"):
            m.setdefault("moved_from", dict(m["place"]))
            go(m["place"])
    return d


def part_box(c: dict, at: dict) -> tuple[list, float, float]:
    """A placed component as its footprint (four corners, metres) and its bottom and top heights."""
    s, ax = [v / 1000 for v in c["size_mm"]], c.get("axis") or "z"
    w, dp, h = (s if c["shape"] == "box" else (s[0], s[0], s[1]) if ax == "z" else (s[1], s[0], s[0]) if ax == "x" else (s[0], s[1], s[0]))
    return footprint({"size_m": [w, dp, h], "place": {"x": at["x"], "y": at["y"], "yaw_deg": at.get("yaw_deg") or 0}}), at["z"], at["z"] + h


def cites(x: dict) -> str:
    return f" [{', '.join(x['evidence'])}]" if x.get("evidence") else ""


def role(d: dict, m: dict) -> str:
    return "carrier" if stops_of(m) is not None else m.get("role") or ("carrier" if m.get("asset") or any(k.get("by") == m["id"] for k in d.get("links") or []) else "process")


def tool_room(tool: dict, x: dict) -> dict | None:
    r = (tool or {}).get("room_mm")
    if not r:
        return None
    w, h, below = grip_width(x), item_box(x)[2] * 1000, grip_below(tool, x)
    gap, grasp = w + r["approach_wider"], below if h > 2 * below else h / 2
    f, b = r["fingers"], r["body"]
    grasp += min(pad_centre(tool), max(0.0, h - grasp - f["below_grasp"]))  # the grasp line under the item's top
    return {"tool": tool.get("name"),
            "fingers": [math.ceil(gap + f["along_plus_opening"]), f["across"], -round(grasp + f["below_grasp"]), round(f["above_grasp"] - grasp)],
            "body": [math.ceil(b["along"] + b["along_per_opening"] * gap), b["across"], round(f["above_grasp"] - grasp), round(b["above_grasp"] - grasp)]}


def grip_below(tool: dict | None, x: dict) -> float:
    """How far below its top an item is gripped, in mm: what the item says, else what the gripper's list says, else 15."""
    return x.get("grip_below_top_mm") or ((tool or {}).get("room_mm") or {}).get("grasp_below_top") or 15


def grip_width(x: dict) -> float:
    """How wide an item is where a gripper closes on it, in mm: the part it names, else its narrower side."""
    return (x.get("grip_at") or {}).get("wide_mm") or min(item_box(x)[:2]) * 1000


def grip_text(x: dict) -> str:
    g = x.get("grip_at")
    return (f", held by a part {g['wide_mm']:g} mm wide along {g['along']}, its middle {g['at_mm'][0]:g}, {g['at_mm'][1]:g} mm from the middle of the item"
            if g else "")


def pad_centre(tool: dict | None) -> float:
    return float((((tool or {}).get("room_mm") or {}).get("pads") or {}).get("above_grasp") or 0) / 2


def side_room(tool: dict, x: dict) -> dict | None:
    r = (tool or {}).get("room_mm")
    if not r:
        return None
    gap, c = grip_width(x) + r["approach_wider"], pad_centre(tool)
    return {"wide": math.ceil(r["body"]["along"] + r["body"]["along_per_opening"] * gap), "back": math.ceil(r["body"]["above_grasp"] - c),
            "past": math.ceil(r["fingers"]["below_grasp"] + c), "low": math.ceil(r["body"]["across"] / 2), "below_top": grip_below(tool, x)}


def room_text(r: dict) -> str:
    f, b = r["fingers"], r["body"]
    return (f"{f[0]:g} mm along the closing direction x {f[1]:g} mm across from {-f[2]:g} mm below the item's top to {f[3]:g} mm above it "
            f"(the fingers), and {b[0]:g} x {b[1]:g} mm from {b[2]:g} mm to {b[3]:g} mm above the item's top (the linkage and the body)")


def twin(d: dict) -> bool:
    """A plan of an existing device (goal twin, `plan` in the design): it reproduces what the evidence shows and designs nothing."""
    return isinstance(d.get("plan"), dict)


def shared(ops: list) -> dict:
    """Transfers that one movement of a module makes together (a turntable takes on all that stands on it): those after the first have the same
    motions and `seconds` 0. {operation: the first}"""
    out, lead = {}, {}
    for o in ops:
        mine = o.get("kind") == "transfer" and o.get("motions")
        if mine and lead and o.get("seconds") == 0 and (o.get("by"), mine) == (lead.get("by"), lead["motions"]):
            out[o["id"]] = lead["id"]
        else:
            lead = o if mine else {}
    return out


def reaches(d: dict, mid: str) -> dict:
    """The seats of other modules a module serves with its own mechanism (a gantry, a slide). {seat: the motions that go there}"""
    out = {}
    for r in (d.get("process") or {}).get("rows") or []:
        if r["kind"] != "act" and r["by"] == mid and not any(m["id"] == mid and m.get("asset") for m in d["modules"]):
            for key, home in ((r["from"], r["from_module"]), (r["to"], r["to_module"]), ((r.get("at") or {}).get("seat"), r["at_module"])):
                if key and home not in (None, mid):
                    out[key] = list(dict.fromkeys([*out.get(key, []), *r["motions"]]))
    return out


def spans(m: dict) -> list:
    """The modules that stand under the frame of this one (a gantry over the devices it serves)."""
    return m["over"]["modules"] if isinstance(m.get("over"), dict) else []


def along(at: dict) -> str:
    return (", moved meanwhile in straight lines through " + ", ".join("(" + ", ".join(f"{v:g}" for v in q) + ")" for q in at["path_mm"])
            + " mm from there") if at.get("path_mm") else ""


def evidence_text(e: dict) -> str:
    k, t = e.get("kind"), e.get("t_s")
    if k == "video":
        when = f"{t[0]:g}-{t[1]:g}" if isinstance(t, list) else f"{t:g}" if num(t) else "?"
        return f"video {when} s" + (f" ({e['note']})" if e.get("note") else "")
    if k in ("description", "assumption"):
        return ("assumed: " if k == "assumption" else "description: ") + f"\"{str(e.get('text') or '').strip()}\"" + (f" ({e['ref']})" if e.get("ref") else "")
    return f"{k} {e.get('file') or ''}".strip() + (f" ({e['note']})" if e.get("note") else "")


def evidence_errors(rows, where: str) -> list[str]:
    if not isinstance(rows, list) or not all(isinstance(e, dict) for e in rows):
        return [f"{where}: evidence is a list of {{kind, t_s | text | file, ref, note}}"]
    err = []
    for e in rows:
        k, t = e.get("kind"), e.get("t_s")
        if k not in EVIDENCE:
            err.append(f"{where}: evidence kind must be one of {EVIDENCE}")
        elif k == "video" and not (num(t) or (isinstance(t, list) and len(t) == 2 and all(num(v) for v in t))):
            err.append(f"{where}: a video evidence needs t_s (a second of the video, or [from, to])")
        elif k in ("description", "assumption") and not str(e.get("text") or "").strip():
            err.append(f"{where}: a {k} evidence needs text (the sentence)")
        elif k in ("photo", "cad") and not str(e.get("file") or "").strip():
            err.append(f"{where}: a {k} evidence needs file")
    return err


def plan_errors(d: dict) -> list[str]:
    err, p = [], d.get("plan")
    if p is not None and not (isinstance(p, dict) and p.get("of") == "existing" and isinstance(p.get("sources"), list) and p["sources"]
                              and set(p["sources"]) <= set(SOURCES) and all(isinstance(p.get(k) or [], list) for k in ("assumptions", "open"))):
        err.append(f"plan needs of \"existing\", sources (a list out of {SOURCES}) and the lists assumptions and open")
        d["plan"] = None
    oid = {o.get("id") for o in d.get("operations") or [] if isinstance(o, dict)}
    for o in d.get("operations") or []:
        if isinstance(o, dict) and o.get("evidence") is not None:
            err += evidence_errors(o["evidence"], f"operation {o.get('id')}")
    for m in d.get("modules") or []:
        steps = m.get("steps")
        if steps is None:
            continue
        if not isinstance(steps, list) or not all(isinstance(s, dict) for s in steps):
            err.append(f"module {m.get('id')}: steps is a list of {{joint, to, start_s | after, wait_s, speed, operation, wave, basis, evidence}}")
            m["steps"] = []
            continue
        for k, s in enumerate(steps):
            w = s.get("wave")
            if (not str(s.get("joint") or "").strip() or not num(s.get("to")) or (s.get("start_s") is None) == (s.get("after") is None)
                    or (s.get("after") is not None and not (isinstance(s["after"], int) and not isinstance(s["after"], bool) and 0 <= s["after"] < k))
                    or any(s.get(x) is not None and not (num(s[x]) and s[x] >= 0) for x in ("start_s", "wait_s", "speed"))
                    or s.get("operation") not in oid or s.get("basis") not in (None, *BASES)
                    or (w is not None and not (isinstance(w, dict) and all(num(w.get(x)) and w[x] > 0 for x in ("amplitude", "frequency_hz", "seconds"))))):
                err.append(f"module {m.get('id')} step {k}: needs joint, to (a number), start_s or after (the index of an earlier step) and operation (an id "
                           f"of operations); wait_s and speed are numbers of 0 or more, basis one of {BASES}, wave {{amplitude, frequency_hz, seconds}}")
            if s.get("evidence") is not None:
                err += evidence_errors(s["evidence"], f"module {m.get('id')} step {k}")
    return err


def format_errors(d: dict) -> list[str]:
    err = []
    if d.get("schema") != SCHEMA:
        err.append(f"schema must be {SCHEMA}")
    for key in ("requirements", "modules", "links", "workflow"):
        if not isinstance(d.get(key), list):
            err.append(f"{key} must be a list")
            d[key] = []
    if not isinstance(d.get("items") or [], list):
        err.append("items must be a list")
        d["items"] = []
    ur = d.get("unlisted_robots") or []
    if not (isinstance(ur, list) and all(isinstance(x, dict) and str(x.get("name") or "").strip() and x.get("kind") in ("arm", "mobile", "gripper")
                                         for x in ur)):
        err.append("unlisted_robots: each needs name and kind (\"arm\", \"mobile\" or \"gripper\")")
        d["unlisted_robots"] = []
    elif ur and not (d.get("status") == "questions" and d.get("questions")):
        err.append("unlisted_robots: a request that names a robot the list does not have stops with status \"questions\" and a question")
    items = {x.get("id"): x for x in d.get("items") or [] if isinstance(x, dict)}
    if len(items) != len(d.get("items") or []):
        err.append("item ids must be unique")
    sid = []
    for x in items.values():
        s = x.get("size_mm")
        if not (isinstance(x.get("id"), str) and x.get("shape") in SHAPES and isinstance(s, list) and len(s) == SHAPES[x["shape"]]
                and all(num(v) and v > 0 for v in s)):
            err.append(f"item {x.get('id')}: needs id, shape and size_mm (cylinder: [diameter, height]; box: [width, depth, height])")
        h = x.get("hollow")
        if h is not None and not (x.get("shape") == "cylinder" and isinstance(h, dict) and all(num(h.get(k)) and h[k] > 0 for k in ("wall_mm", "floor_mm"))
                                  and 2 * h["wall_mm"] < x["size_mm"][0] and h["floor_mm"] < x["size_mm"][1]):
            err.append(f"item {x.get('id')}: hollow ({{wall_mm, floor_mm}}, a cylinder open at its top: a cup) needs a cylinder, a wall and a floor thinner than the item")
        k = x.get("neck")
        if k is not None and not (x.get("shape") == "cylinder" and isinstance(k, dict) and all(num(k.get(v)) and k[v] > 0 for v in ("d_mm", "from_mm"))
                                  and k["d_mm"] < x["size_mm"][0] and k["from_mm"] < x["size_mm"][1]):
            err.append(f"item {x.get('id')}: neck ({{d_mm, from_mm}}, a cylinder that is narrower from that height up: a bottle) needs a cylinder, narrower and lower than the item")
        if x.get("axis") or x.get("round") not in (None, False) and not (x["round"] in ("x", "y") and x.get("shape") == "box" and isinstance(s, list) and len(s) == 3
                                                                and num(s[2]) and num(s["yx".index(x["round"])]) and abs(s[2] - s["yx".index(x["round"])]) < 0.01):
            err.append(f"item {x.get('id')}: an item that is round about a lying axis (a roll, a spool) is a box with `round`: \"x\" or \"y\", the axis it "
                       "lies along; its other two sizes are its diameter")
        if x.get("quote") is not None and not isinstance(x["quote"], str):
            err.append(f"item {x.get('id')}: `quote` is the words of the request that give its size, or null")
            x["quote"] = None
        if x.get("grip_below_top_mm") is not None and not (num(x["grip_below_top_mm"]) and x["grip_below_top_mm"] > 0):
            err.append(f"item {x.get('id')}: grip_below_top_mm must be a positive number")
        g = x.get("grip_at")
        if g is not None and not (isinstance(g, dict) and isinstance(g.get("at_mm"), list) and len(g["at_mm"]) == 2 and all(num(v) for v in g["at_mm"])
                                  and num(g.get("wide_mm")) and g["wide_mm"] > 0 and g.get("along") in ("x", "y")):
            err.append(f"item {x.get('id')}: grip_at (the part of the item a gripper holds, when it is not its middle) needs at_mm [x, y] from the middle of "
                       "the item, wide_mm (how wide the part is where the fingers close) and along \"x\" or \"y\" (the direction they close in)")
            x["grip_at"] = None
        for t in x.get("seats") or []:
            if not (isinstance(t, dict) and isinstance(t.get("id"), str) and t.get("item") in items and t["item"] != x.get("id")
                    and isinstance(t.get("at_mm"), list) and len(t["at_mm"]) == 3 and all(num(v) for v in t["at_mm"])):
                err.append(f"item {x.get('id')}: each seat on it needs id, item (another id of items) and at_mm [x, y, z] from the centre of its bottom")
                x["seats"] = []
                break
            if t.get("locked") is not None and not isinstance(t["locked"], bool):
                err.append(f"item {x.get('id')}: `locked` of seat {t.get('id')} is true or false (what stands on the seat is fastened to the item)")
                t.pop("locked")
            sid.append(t["id"])
    for key in ("evidence", "connections", "safeguards"):
        if not isinstance(d.get(key) or [], list):
            err.append(f"{key} must be a list")
            d[key] = []
    eid = [e.get("id") for e in d.get("evidence") or [] if isinstance(e, dict)]
    if len(set(eid)) != len(d.get("evidence") or []) or not all(isinstance(i, str) and i for i in eid):
        err.append("evidence ids must be unique, non-empty strings")
    for e in d.get("evidence") or []:
        if isinstance(e, dict) and not (str(e.get("title") or "").strip() and (e.get("url") or e.get("doi")) and e.get("read") in READS):
            err.append(f"evidence {e.get('id')}: needs title, url or doi, and read in {READS}")

    def known(x, where):
        for i in (x.get("evidence") or []) if isinstance(x, dict) else []:
            if i not in eid:
                err.append(f"{where}: unknown evidence {i}")
    if not isinstance(d.get("space"), dict):
        err.append("space must be an object")
        d["space"] = {}
    rid, mid = [r.get("id") for r in d["requirements"]], [m.get("id") for m in d["modules"]]
    for name, ids in (("requirement", rid), ("module", mid)):
        if len(set(ids)) != len(ids) or not all(isinstance(i, str) and i for i in ids):
            err.append(f"{name} ids must be unique, non-empty strings")
    for r in d["requirements"]:
        if r.get("group") not in GROUPS or r.get("level") not in LEVELS or not str(r.get("text") or "").strip():
            err.append(f"requirement {r.get('id')}: needs text, group in {GROUPS} and level in {LEVELS}")
        if "limit" in r and not num(r["limit"]):
            err.append(f"requirement {r.get('id')}: limit must be a number")
        v = r.get("verify")
        if (r.get("accept") is not None and not str(r["accept"]).strip()) or r.get("binding") not in (None, *BINDINGS) or (
                v is not None and not (isinstance(v, dict) and v.get("by") in METHODS and v.get("at") in STAGES)):
            err.append(f"requirement {r.get('id')}: accept is a sentence, verify is {{by in {METHODS}, at in {STAGES}}}, binding one of {BINDINGS}")
            r.pop("verify", None)
        v = r.get("verify") or {}
        if (v.get("checks") is not None and not (isinstance(v["checks"], list) and all(x in CHECKS for x in v["checks"]))) or not (
                isinstance(v.get("uncovered") or [], list) and all(isinstance(x, str) for x in v.get("uncovered") or [])):
            err.append(f"requirement {r.get('id')}: verify.checks is a list of names out of {tuple(CHECKS)}, verify.uncovered a list of sentences")
            v.pop("checks", None)
            v.pop("uncovered", None)
        if "time" in (v.get("checks") or []) and not (
                isinstance(r.get("limit"), (int, float)) and not isinstance(r.get("limit"), bool) and r.get("unit") in TIME_UNITS and v.get("sense") in SENSES
                and (v.get("span") == "batch" or (v.get("span") is None and isinstance(v.get("operations"), list) and v["operations"]
                                                  and all(isinstance(x, str) for x in v["operations"])))):
            err.append(f"requirement {r.get('id')}: the check `time` needs a numeric limit in one of {tuple(TIME_UNITS)}, verify.sense out of {SENSES} "
                       "and verify.operations (the ids of the operations whose time is meant) or verify.span \"batch\" (the whole batch)")
            v["checks"] = [x for x in v["checks"] if x != "time"]
        if r.get("parent") not in (None, *rid) or r.get("parent") == r.get("id") or not isinstance(r.get("assumptions") or [], list):
            err.append(f"requirement {r.get('id')}: parent is the id of another requirement, assumptions a list of sentences")
            r.pop("parent", None)
    if not isinstance(d.get("unknowns") or [], list) or not all(isinstance(u, dict) for u in d.get("unknowns") or []):
        err.append("unknowns must be a list of objects")
        d["unknowns"] = []
    uid = [u.get("id") for u in d.get("unknowns") or []]
    if len(set(uid)) != len(uid) or not all(isinstance(i, str) and i for i in uid):
        err.append("the ids of unknowns must be unique, non-empty strings")
    for u in d.get("unknowns") or []:
        if not (str(u.get("what") or "").strip() and str(u.get("needed_for") or "").strip() and u.get("decided_by") in DECIDERS
                and all(isinstance(u.get(k) or [], list) for k in ("modules", "requirements"))):
            err.append(f"unknown {u.get('id')}: needs what, needed_for (the decision that hangs on it), decided_by in {DECIDERS}, and lists "
                       "modules and requirements (what it touches)")
            u["modules"], u["requirements"] = [], []
        for i in u.get("modules") or []:
            if i not in mid:
                err.append(f"unknown {u.get('id')}: unknown module {i}")
        for i in u.get("requirements") or []:
            if i not in rid:
                err.append(f"unknown {u.get('id')}: unknown requirement {i}")
    err += morph_errors(d)
    ways = {c.get("id") for f in d.get("functions") or [] for c in (f.get("candidates") or [] if isinstance(f.get("candidates"), list) else [])
            if isinstance(c, dict)}
    for m in d["modules"]:
        i = m.get("id")
        if not (isinstance(m.get("realizes") or [], list) and set(m.get("realizes") or []) <= ways):
            err.append(f"module {i}: realizes lists the ids of the candidates of the chart (functions) that this module carries out")
            m["realizes"] = []
        if m.get("kind") not in KINDS or not str(m.get("name") or "").replace("_", "").isalnum():
            err.append(f"module {i}: needs kind in {KINDS} and a name of letters, digits and _")
        for r in m.get("requirements") or []:
            if r not in rid:
                err.append(f"module {i}: unknown requirement {r}")
        for q in m.get("requires") or []:
            if not (isinstance(q, dict) and str(q.get("id") or "").startswith(f"{i}-R") and q.get("text")):
                err.append(f"module {i}: each entry of requires needs id {i}-R<n> and text")
            for r in (q.get("from") or []) if isinstance(q, dict) else []:
                if r not in rid and str(r).split(":")[0] not in ({x.get("id") for x in d["modules"] if isinstance(x, dict)} if ":" in str(r) else ()):
                    err.append(f"module {i}: requires {q.get('id')} names unknown requirement {r}")
        for mo in m.get("motions") or []:
            if not isinstance(mo, dict) or mo.get("type") not in MOTIONS:
                err.append(f"module {i}: each motion needs type in {MOTIONS}")
        if m.get("asset") and stops_of(m) is None and not m.get("needs_cad") and m.get("motions"):
            err.append(f"module {i}: a robot arm works only through `transfer` and `present`, and each of them ends with the arm back in its rest pose. "
                       "Leave its `motions` empty, and the `motions` of an act that waits for the arm")
        if m.get("device") is not None and not isinstance(m["device"], str):
            err.append(f"module {i}: device is an id of input/layout.json")
        if m.get("role") is not None and m["role"] not in ROLES:
            err.append(f"module {i}: role must be one of {ROLES}")
        if m.get("role") == "tool":
            err += tool_errors(m)
        me, eq = m.get("method"), m.get("equipment")
        if me is not None and not isinstance(me, dict):
            err.append(f"module {i}: method must be an object")
            me = m["method"] = None
        for row in [*((me or {}).get("conditions") or []), *((me or {}).get("quality") or [])]:
            if not (isinstance(row, dict) and row.get("name") and row.get("basis") in BASES):
                err.append(f"module {i}: each condition and quality target of method needs name and basis in {BASES}")
                me["conditions"], me["quality"] = [], []
                break
            known(row, f"module {i} method")
        if eq is not None and not (isinstance(eq, dict) and eq.get("mode") in MODES):
            err.append(f"module {i}: equipment needs mode in {MODES}")
            eq = m["equipment"] = None
        known(eq, f"module {i} equipment")
        named = {q.get("id") for q in m.get("requires") or [] if isinstance(q, dict)} | set(rid) | {
            row.get("name") for row in [*((me or {}).get("conditions") or []), *((me or {}).get("quality") or [])] if isinstance(row, dict)}
        for row in (eq or {}).get("fit") or []:
            if not (isinstance(row, dict) and row.get("for") in named and str(row.get("needs") or "").strip() and row.get("basis") in BASES):
                err.append(f"module {i}: each row of equipment.fit needs for (a requirement id, an id of requires, or the name of a condition or "
                           f"quality target of method), needs, gives and basis in {BASES}")
                eq["fit"] = []
                break
            known(row, f"module {i} equipment.fit")
        alt, sel = m.get("alternatives"), m.get("selection")
        if alt is not None and not (isinstance(alt, list) and all(isinstance(x, dict) and x.get("what") and x.get("rejected") for x in alt)):
            err.append(f"module {i}: each entry of alternatives needs what (the other way to do the task) and rejected (why it was not chosen)")
            m["alternatives"] = []
        for x in m.get("alternatives") or []:
            known(x, f"module {i} alternatives")
        if sel is not None and not (isinstance(sel, dict) and str(sel.get("why") or "").strip()
                                    and (sel.get("given") is True or (isinstance(sel.get("criteria"), list) and sel["criteria"]))):
            err.append(f"module {i}: selection needs why and criteria (what the ways were compared on), or given: true when the request fixes the way")
            m["selection"] = None
        if not all(isinstance(c, dict) for c in m.get("components") or []):
            err.append(f"module {i}: each component must be an object")
            m["components"] = []
        for c in m.get("components") or []:
            known(c, f"module {i} component {c.get('name')}")
            if c.get("basis") is not None and c["basis"] not in BASES:
                err.append(f"module {i} component {c.get('name')}: basis must be one of {BASES}")
            pb = c.get("provided_by")
            if pb is not None and not (isinstance(pb, dict) and isinstance(pb.get("robot"), str) and pb.get("part") in ("arm", "tool")
                                       and (pb["part"] == "arm" or isinstance(pb.get("tool"), str))):
                err.append(f"module {i} component {c.get('name')}: provided_by needs robot (an id of reference/ROBOTS.md), part \"arm\" or "
                           "\"tool\" and, for a tool, tool (its name in that list)")
                c.pop("provided_by")
            gv = c.get("given")
            if gv is not None and not (isinstance(gv, dict) and isinstance(gv.get("file"), str) and isinstance(gv.get("parts"), list) and gv["parts"]
                                       and all(isinstance(n, int) and n > 0 for n in gv["parts"])):
                err.append(f"module {i} component {c.get('name')}: given needs file (a STEP file in input/files/) and parts (their numbers in its list)")
                c.pop("given")
            if c.get("size_mm") is None and c.get("at") is None:
                continue
            sz, sw = c.get("size_mm"), c.get("sweep")
            if not (c.get("shape") in SHAPES and isinstance(sz, list) and len(sz) == SHAPES[c["shape"]] and all(num(v) and v > 0 for v in sz)
                    and pose_ok(c.get("at")) and c.get("axis") in (None, "x", "y", "z") and (c.get("end") is None or pose_ok(c["end"]))
                    and (sw is None or (isinstance(sw, dict) and pose_ok(sw.get("at")) and isinstance(sw.get("size_mm"), list)
                                        and len(sw["size_mm"]) == 3 and all(num(v) and v > 0 for v in sw["size_mm"])))):
                err.append(f"module {i} component {c.get('name')}: a placed component needs shape, size_mm and at {{x, y, z}} in metres; "
                           "end is a pose, sweep is {size_mm [w, d, h], at}")
                c.pop("size_mm", None)
                c.pop("at", None)
        if m.get("size_m") is not None and not (isinstance(m["size_m"], list) and len(m["size_m"]) == 3
                                                and all(num(v) and v > 0 for v in m["size_m"])):
            err.append(f"module {i}: size_m must be three positive numbers in metres")
        p = m.get("place")
        if p is not None and not (isinstance(p, dict) and num(p.get("x")) and num(p.get("y"))):
            err.append(f"module {i}: place needs x and y in metres")
        if m.get("outside") is not None and (not isinstance(m["outside"], str) or not m["outside"].strip() or m.get("needs_cad") or p is not None):
            err.append(f"module {i}: outside says in words where a module stands that is not in the space; such a module has no place and is not drawn")
        o = m.get("over")
        if o is not None and not (isinstance(o, dict) and isinstance(o.get("modules"), list) and o["modules"] and set(o["modules"]) <= set(mid) - {i} and num(o.get("clear_m"))):
            err.append(f"module {i}: over needs modules (the ids of the modules under its frame) and clear_m (how high its frame leaves the room under it free)")
            m.pop("over")
        a = m.get("asset")
        if a is not None and not (isinstance(a, dict) and isinstance(a.get("robot"), str) and isinstance(a.get("at"), dict)
                                  and num(a["at"].get("x")) and num(a["at"].get("y"))
                                  and all(a["at"].get(k) is None or num(a["at"][k]) for k in ("z", "yaw_deg", "roll_deg"))):
            err.append(f"module {i}: asset needs robot (an id of reference/ROBOTS.md) and at with x and y in metres (z, yaw_deg and roll_deg are numbers)")
        elif a is not None and a.get("gripper") is not None and not (isinstance(a["gripper"], str) and a["gripper"].strip()):
            err.append(f"module {i}: asset gripper is the id of a gripper of reference/ROBOTS.md")
        elif a is not None and a["at"].get("on") is not None and (a["at"]["on"] == i or a["at"]["on"] not in mid):
            err.append(f"module {i}: at.on is the id of the module of the mobile robot the arm stands on")
        elif a is not None and a.get("stops") is not None and not stops_ok(a["stops"]):
            err.append(f"module {i}: stops is a list of {{name, x, y, yaw_deg}} with names that differ (where the mobile robot's middle stands and where it faces)")
            a["stops"] = []
        for s in m.get("seats") or []:
            g = s.get("grid") if isinstance(s, dict) else None
            if not (isinstance(s, dict) and isinstance(s.get("id"), str) and s.get("item") in items and all(num(s.get(k)) for k in "xyz")
                    and (g is None or (isinstance(g, list) and len(g) == 2 and all(isinstance(v, int) and v > 0 for v in g)
                                       and isinstance(s.get("pitch_mm"), list) and len(s["pitch_mm"]) == 2
                                       and all(num(v) for v in s["pitch_mm"])))):
                err.append(f"module {i}: each seat needs id, item (an id of items), x, y, z in metres and, with grid [nx, ny], pitch_mm [dx, dy]")
                m["seats"] = []
                break
            sid.append(s["id"])
    if len(set(sid)) != len(sid):
        err.append("seat ids must be unique in the design")
    for m in d["modules"]:
        g = m["asset"].get("gripper") if isinstance(m.get("asset"), dict) else None
        if g in mid and g not in tools_of(d):
            err.append(f"module {m.get('id')}: asset gripper {g} is a module of the design: it must be of role tool (a gripper of the person's own)")
    for k in d["links"]:
        if k.get("from") not in mid or k.get("to") not in mid or not k.get("item"):
            err.append(f"link {k.get('id')}: needs from and to (module ids) and item")
        if k.get("by") not in mid and k.get("by") not in ("operator", None):
            err.append(f"link {k.get('id')}: by must be a module id or \"operator\"")
    if not isinstance(d.get("operations") or [], list) or not all(isinstance(o, dict) for o in d.get("operations") or []):
        err.append("operations must be a list of objects")
        d["operations"] = []
    oid = [o.get("id") for o in d.get("operations") or []]
    if len(set(oid)) != len(oid) or not all(isinstance(i, str) and i for i in oid):
        err.append("operation ids must be unique, non-empty strings")
    steps = {w.get("n") for w in d["workflow"]}
    drives = {m.get("id"): [f"to {s['name']}" for s in m["asset"]["stops"]] for m in d["modules"] if stops_of(m) is not None}
    names = {m.get("id"): {mo.get("name") for mo in m.get("motions") or [] if isinstance(mo, dict)} | set(drives.get(m.get("id")) or ()) for m in d["modules"]}
    for o in d.get("operations") or []:
        i, kind, at = o.get("id"), o.get("kind"), o.get("at")

        def ref(v):
            return isinstance(v, str) or (isinstance(v, list) and v and all(isinstance(x, str) for x in v))
        if kind not in OPS or o.get("step") not in steps or not str(o.get("text") or "").strip():
            err.append(f"operation {i}: needs kind in {OPS}, step (the n of a workflow step) and text")
            continue
        if kind in ("transfer", "present") and not (o.get("item") in items and ref(o.get("from")) and (ref(o.get("to")) or kind == "present")
                                                    and (o.get("by") in mid or o.get("by") == "operator")):
            err.append(f"operation {i}: a {kind} needs item (an id of items), from and to (seats) and by (a module id or \"operator\")")
        if kind == "present" and not (isinstance(at, dict) and ref(at.get("seat")) and num(at.get("above_mm"))
                                      and all(at.get(x) is None or num(at[x]) for x in ("tilt_deg", "hold_s"))):
            err.append(f"operation {i}: a present needs at {{seat, above_mm, tilt_deg, hold_s}}")
        elif kind == "present" and at.get("path_mm") is not None and not (
                isinstance(at["path_mm"], list) and len(at["path_mm"]) > 1 and num(at.get("hold_s")) and at["hold_s"] > 0
                and all(isinstance(q, list) and len(q) in (2, 3) and all(map(num, q)) for q in at["path_mm"])):
            err.append(f"operation {i}: at.path_mm is a list of two or more points [dx, dy] or [dx, dy, dz] in mm and requires hold_s, the time in seconds to complete the entire path")
            at.pop("path_mm")
        if kind == "act" and not (o.get("module") in mid and isinstance(o.get("motions") or [], list)
                                  and (o.get("item") is None or (o["item"] in items and ref(o.get("from"))))):
            err.append(f"operation {i}: an act needs module (a module id), motions (names of its motions; may be empty) and, when it "
                       "works on an item, item and from (the seat the item is on)")
        if o.get("grip") is not None and o["grip"] not in GRIPS:
            err.append(f"operation {i}: grip must be one of {GRIPS}")
        if any(o.get(x) is not None and not (num(o[x]) and o[x] >= 0) for x in ("seconds", "wait_s")) or o.get("basis") not in (None, *BASES):
            err.append(f"operation {i}: seconds and wait_s are numbers of seconds (0 or more), basis one of {BASES}")
            o.pop("seconds", None)
            o.pop("wait_s", None)
        if o.get("drop_mm") is not None and not (kind == "transfer" and num(o["drop_mm"]) and o["drop_mm"] > 0
                                                 and any(m.get("id") == o.get("by") and not m.get("asset") for m in d["modules"])):
            err.append(f"operation {i}: drop_mm is a positive distance in millimeters for a transfer the module performs using its own mechanism")
            o.pop("drop_mm")
        who = o.get("module") if kind == "act" else o.get("by")
        for name in (o.get("motions") or []) if who in names else []:
            if name not in names[who]:
                err.append(f"operation {i}: {who} has no stop named {name[3:]} (its stops: {', '.join(n[3:] for n in drives[who]) or 'none'})"
                           if who in drives and str(name).startswith("to ") else f"operation {i}: {who} has no motion named {name}")
    for x in items.values():
        till = next((o for o in d.get("operations") or [] if x.get("made_by") in (o.get("id"), None) or o.get("item") == x.get("id")), {})
        if x.get("made_by") is not None and not (till.get("kind") == "act" and till.get("id") == x["made_by"]):
            err.append(f"item {x.get('id')}: made_by must be the id of the act that makes the item. No earlier operation has this item")
            x.pop("made_by")
    err += repeat_errors(d) + plan_errors(d)
    cl = d.get("clearances")
    if cl is not None and not (isinstance(cl, dict) and num(cl.get("passing_mm")) and cl["passing_mm"] >= 0 and cl.get("basis") in (*BASES, "default")):
        err.append(f"clearances needs passing_mm (a number of mm, 0 or more) and basis in {BASES}")
        d["clearances"] = None
    elif cl is not None and "placing_mm" in cl and not (num(cl["placing_mm"]) and cl["placing_mm"] > 0):
        err.append("clearances.placing_mm is a number of mm above 0: nothing puts an item down exactly")
        cl.pop("placing_mm")
    bt = d.get("batch")
    if bt is not None and not (isinstance(bt, dict) and bt.get("item") in items and isinstance(bt.get("count"), int) and bt["count"] > 0
                               and isinstance(bt.get("ends") or [], list)
                               and all(isinstance(e, dict) and e.get("item") in items and (isinstance(e.get("seat"), str) or (
                                   isinstance(e.get("seat"), list) and e["seat"] and all(isinstance(x, str) for x in e["seat"])))
                                       for e in bt.get("ends") or [])):
        err.append("batch needs item (the id of the sample's item), count (how many a batch has) and ends [{item, seat}] "
                   "(seat: a seat, the id of a row of seats, or a list of them)")
        d["batch"] = None
    for w in d.get("connections") or []:
        ends = [w.get(k) if isinstance(w, dict) else None for k in ("from", "to")]
        if not (isinstance(w, dict) and w.get("kind") in WIRES and all(isinstance(e, dict) and e.get("module") in mid and e.get("port") for e in ends)):
            err.append(f"connection {w.get('id') if isinstance(w, dict) else w}: needs kind in {WIRES}, and from and to with module and port")
            d["connections"] = []
            break
    wid, cid = {w.get("id") for w in d.get("connections") or [] if isinstance(w, dict)}, {(m.get("id"), c.get("id")) for m in d["modules"] for c in m.get("components") or [] if isinstance(c, dict)}
    for g in d.get("safeguards") or []:
        if not (isinstance(g, dict) and g.get("kind") in SAFEGUARDS and g.get("state") in ("designed", "person", "open", "none") and str(g.get("text") or "").strip()):
            err.append(f"safeguard {g.get('id') if isinstance(g, dict) else g}: needs kind in {tuple(SAFEGUARDS)}, state (designed, person, open or none) and text")
            d["safeguards"] = []
            break
        for at in g.get("components") or []:
            if not isinstance(at, dict) or (at.get("module"), at.get("id")) not in cid:
                err.append(f"safeguard {g.get('id')}: components are [{{module, id}}] of components of the modules")
                g["components"] = []
                break
        if set(g.get("modules") or []) - set(mid) or set(g.get("connections") or []) - wid:
            err.append(f"safeguard {g.get('id')}: modules and connections are ids of this design")
            g["modules"], g["connections"] = [], []
    if len(steps) != len(d["workflow"]):
        err.append("the n of the workflow steps must be unique")
    for s in d["workflow"]:
        if s.get("module") not in mid:
            err.append(f"workflow step {s.get('n')}: unknown module {s.get('module')}")
        if s.get("per") not in PERS:
            err.append(f"workflow step {s.get('n')}: per must be one of {PERS} (done for every sample, or once for the batch)")
        if s.get("requirement") is not None and s.get("requirement") not in rid:
            err.append(f"workflow step {s.get('n')}: unknown requirement {s.get('requirement')}")
    out = d["space"].get("outline_m")
    if out is not None and not (isinstance(out, list) and len(out) >= 3
                                and all(isinstance(p, list) and len(p) == 2 and all(num(v) for v in p) for p in out)):
        err.append("space.outline_m must be a list of at least three [x, y] points in metres")
    if not isinstance(d["space"].get("solids") or [], list):
        err.append("space.solids must be a list")
        d["space"]["solids"] = []
    for s in d["space"].get("solids") or []:
        err += solid_errors(s)
    return err


def morph_errors(d: dict) -> list[str]:
    """The format of the chart of functions and candidates, of their combinations and of the selection."""
    err = []
    for key in ("functions", "combinations"):
        if not (isinstance(d.get(key) or [], list) and all(isinstance(x, dict) for x in d.get(key) or [])):
            err.append(f"{key} must be a list of objects")
            d[key] = []
    sel = d.get("selection")
    if sel is not None and not isinstance(sel, dict):
        err.append("selection must be an object")
        sel = d["selection"] = None
    fs, combos = d.get("functions") or [], d.get("combinations") or []
    rid, eid, uid = ({x.get("id") for x in d.get(k) or [] if isinstance(x, dict)} for k in ("requirements", "evidence", "unknowns"))
    fid, kid = [f.get("id") for f in fs], [k.get("id") for k in combos]
    for name, ids in (("function", fid), ("combination", kid)):
        if len(set(ids)) != len(ids) or not all(isinstance(i, str) and i for i in ids):
            return [*err, f"{name} ids must be unique, non-empty strings"]

    def ids(x, key, known):
        v = x.get(key) or []
        return isinstance(v, list) and all(isinstance(i, str) and i in known for i in v)
    of = {}
    for f in fs:
        i, cs = f["id"], f.get("candidates")
        if not (str(f.get("text") or "").strip() and f.get("requirements") and ids(f, "requirements", rid) and isinstance(cs, list)
                and all(isinstance(c, dict) for c in cs)):
            err.append(f"function {i}: needs text (what must happen to the item, without naming a device), requirements (the ids it comes from) "
                       "and candidates (a list)")
            f["candidates"] = []
            continue
        for c in cs:
            k, rows = c.get("id"), c.get("meets") or []
            if not (isinstance(k, str) and k.startswith(f"{i}-") and k not in of and str(c.get("name") or "").strip()
                    and str(c.get("principle") or "").strip() and isinstance(rows, list)
                    and all(isinstance(x, dict) and x.get("requirement") in rid and x.get("status") in FITS and str(x.get("why") or "").strip()
                            and x.get("basis") in BASES and ids(x, "evidence", eid) for x in rows)
                    and isinstance(c.get("conditions") or [], list) and ids(c, "evidence", eid) and ids(c, "unknowns", uid)
                    and ids(c, "merges", set(fid) - {i})):
                err.append(f"candidate {k} of {i}: needs id {i}-<letter> (used once), name, principle (how it does it physically), meets [{{requirement, "
                           f"status in {FITS}, why, basis in {BASES}, evidence}}], and the lists conditions, evidence, unknowns (known ids) and "
                           "merges (ids of other functions it also does)")
                c["meets"], c["merges"], c["unknowns"], c["evidence"] = [], [], [], []
            of.setdefault(k, (i, c))
    crit = [c for c in (sel or {}).get("criteria") or []] if isinstance((sel or {}).get("criteria") or [], list) else None
    if sel is not None:
        if not (crit is not None and all(isinstance(c, dict) and isinstance(c.get("id"), str) and str(c.get("name") or "").strip()
                                         and (c.get("from") or str(c.get("why") or "").strip()) and ids(c, "from", rid) for c in crit)
                and len({c.get("id") for c in crit}) == len(crit)):
            err.append("selection.criteria: each needs id, name and where it comes from (from: ids of requirements, or why)")
            crit = None
        dep = sel.get("depends_on") or []
        if not (sel.get("recommended") in (None, *kid) and isinstance(dep, list) and isinstance(sel.get("confirm") or [], list)
                and all(isinstance(x, dict) and str(x.get("if") or "").strip() and x.get("unknown") in (None, *uid) and x.get("then") in (None, *kid)
                        for x in dep)):
            err.append("selection: recommended is the id of a combination; each row of depends_on needs if (the value or the finding that would "
                       "change the recommendation) and may name unknown (an id of unknowns) and then (the combination it would turn to); confirm is a list")
            sel["depends_on"], sel["confirm"] = [], []
    named = {c.get("id") for c in crit or []}
    for k in combos:
        i, picks, rows, comp = k["id"], k.get("picks"), k.get("checks") or [], k.get("compare") or []
        if not (isinstance(picks, dict) and set(picks) == set(fid) and all(
                c in of and (of[c][0] == f or f in (of[c][1].get("merges") or [])) for f, c in picks.items())):
            err.append(f"combination {i}: picks names one candidate for every function ({{\"F01\": \"F01-A\", ...}}): a candidate of that function, or "
                       "one of another function that also does it (its merges)")
            k["picks"] = {}
        if not (isinstance(rows, list) and all(isinstance(x, dict) and x.get("on") in ASPECTS and x.get("status") in ("ok", "conflict", "open")
                                               and str(x.get("why") or "").strip() and x.get("basis") in (None, *BASES) and ids(x, "evidence", eid)
                                               for x in rows)):
            err.append(f"combination {i}: each row of checks needs on in {ASPECTS}, status ok | conflict | open and why (basis in {BASES})")
            k["checks"] = []
        if not (isinstance(comp, list) and all(isinstance(x, dict) and x.get("criterion") in named and str(x.get("says") or "").strip()
                                               and x.get("basis") in BASES and ids(x, "evidence", eid) for x in comp)):
            err.append(f"combination {i}: each row of compare needs criterion (an id of selection.criteria), says and basis in {BASES}")
            k["compare"] = []
        if k.get("verdict") not in (None, *VERDICTS):
            err.append(f"combination {i}: verdict is one of {VERDICTS}")
    for where, x in [("selection", sel or {}), *((f"criterion {c.get('id')}", c) for c in crit or [] if isinstance(c, dict)),
                     *((f"combination {k['id']}", r) for k in combos for r in [k, *(k.get("compare") or [])] if isinstance(r, dict))]:
        if any(str(key).lower() in SCORES for key in x):
            err.append(f"{where}: no scores, weights or ranks: a comparison says in words, and in numbers with their units, how a combination "
                       "does on a criterion")
    return err


def chart_core(d: dict) -> list:
    """The chart as the session wrote it, without what the tool adds."""
    return [{**{k: v for k, v in f.items() if k != "candidates"},
             "candidates": [{k: v for k, v in c.items() if k != "screen"} for c in f.get("candidates") or [] if isinstance(c, dict)]}
            for f in d.get("functions") or [] if isinstance(f, dict)]


def combo_core(d: dict) -> list:
    """What the examination of the combinations consists of: which candidates each takes and what was found between them."""
    return [{k: x.get(k) for k in ("id", "picks", "checks")} for x in d.get("combinations") or [] if isinstance(x, dict)]


def procedure(d: dict, folder) -> dict:
    rows = []
    try:
        for x in (Path(folder) / "logs" / "morph.jsonl").read_text(encoding="utf-8").splitlines():
            if x.strip():
                rows.append(json.loads(x))
    except (OSError, ValueError):
        pass
    good = [r for r in rows if isinstance(r, dict) and r.get("ok")]
    comb = [r for r in good if r.get("gate") == "combine"]
    late = sorted({c["id"] for f in d.get("functions") or [] for c in f["candidates"]} - set(comb[0].get("candidates") or [])) if comb else []
    if not comb:
        status, why = "unknown", ("the candidates and their combinations were not recorded while the concept was made (`tools/concept.py chart` and "
                                  "`combine` never passed): nothing shows that they were set up before the design")
    elif good[0].get("modules") or comb[0].get("modules"):
        status, why = "unknown", (f"the candidates were first recorded when {good[0].get('modules')} modules were already designed, their combinations "
                                  f"when {comb[0].get('modules')} were: the chart cannot be shown to come before the design")
    elif good[-1].get("functions") != digest(chart_core(d)) or comb[-1].get("combinations") != digest(combo_core(d)):
        status, why = "unknown", ("the chart or the combinations changed after they were last recorded: run `tools/concept.py chart` and `combine` "
                                  "again")
    else:
        status, why = "pass", (f"the candidates were recorded ({good[0].get('time')}) and their combinations examined ({comb[0].get('time')}) before any "
                               "module was designed, and both are recorded as they stand now"
                               + (f"; added after the first examination: {', '.join(late)}" if late else ""))
    return {"status": status, "why": why, "chart": good[0].get("time") if good else None, "combine": comb[0].get("time") if comb else None,
            "runs": len(rows), "late": late}


def given_box(folder, g: dict):
    """The box of the parts of a given file in its own frame, or what is wrong with the choice."""
    f = Path(folder or ".") / "reference" / "given" / f"{g['file'].replace('/', '_')}.tsv"
    if not f.is_file():
        return f"{g['file']} has no list of parts in reference/given/"
    rows = {r[0]: [float(v) for v in r[-6:]] for r in (line.split("\t") for line in f.read_text(encoding="utf-8").splitlines()[1:])}
    if gone := [n for n in g["parts"] if str(n) not in rows]:
        return f"{g['file']} has no part number {', '.join(map(str, gone))}"
    boxes = [rows[str(n)] for n in g["parts"]]
    return [round((min if k < 3 else max)(b[k] for b in boxes), 2) for k in range(6)]


def said_by(folder, words) -> str | None:
    def flat(s):
        return " ".join(str(s).lower().split())
    w, md = flat(words), Path(folder)
    if len(w) < 6:
        return None
    for f in sorted((md / "input").glob("*.md")) if (md / "input").is_dir() else []:
        try:
            if w in flat(f.read_text(encoding="utf-8")):
                return "request"
        except OSError:
            pass
    try:
        rows = [json.loads(x) for x in (md / "logs" / "replies.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    except (OSError, ValueError):
        rows = []
    return next((str(r.get("by") or "person") for r in reversed(rows) if isinstance(r, dict) and w in flat(r.get("text"))), None)


def lengths(text) -> list[float]:
    """The lengths a text gives, in mm. "2x2 cm²" is two of 2 cm; an area or a volume in one number is none."""
    return [float(v) * LENGTH_MM[unit.lower()] for row, unit, power in LENGTHS.findall(re.sub(r"(?<=\d),(?=\d{3})", "", str(text)))
            for sides in [re.split(r"\s*[x×*]\s*", row, flags=re.I)] if len(sides) > 1 or not power for v in sides]


def differs(a: float, b: float) -> bool:
    return abs(a - b) > max(0.2, 0.1 * b)


def size_of(x: dict) -> list[float]:
    s = x["size_mm"]
    return sorted([s[0], s[0], s[1]] if x["shape"] == "cylinder" else s)


def times(now: list, want: list) -> str:
    """How many times larger or smaller, when that is one round number for every side: the sign of a wrong unit."""
    r = [a / b for a, b in zip(now, want) if b]
    k = next((k for k in (10, 100, 1000, 25.4) for r_ in (r, [1 / v for v in r]) if r_ and all(abs(v / k - 1) < 0.02 for v in r_)), None)
    return f" ({k:g} times {'larger' if r[0] > 1 else 'smaller'}: a wrong unit?)" if k else ""


def drawn_size(x: dict, box: list) -> str | None:
    """What is wrong when the drawing of an item is not of the size the design gives it (`box`: the sides of what is drawn, mm)."""
    have, want = sorted(box), size_of(x)
    if not any(differs(a, b) for a, b in zip(have, want)):
        return None
    return (f"{item_text(x)}: its drawing measures {' x '.join(f'{v:g}' for v in box)} mm{times(have, want)}. The size in the design and the "
            "drawing must be the same")


def size_checks(d: dict, folder) -> list[tuple[str, str]]:
    """Is every item of the size its drawing has and the request gives?"""
    out = []
    for x in d.get("items") or []:
        name = item_drawing(x) or ""
        listed = Path(folder or ".") / "reference" / "given" / f"{name.replace('/', '_')}.tsv"
        if folder and name and listed.is_file():
            n = [row.split("\t")[0] for row in listed.read_text(encoding="utf-8").splitlines()[1:]]
            b = given_box(folder, {"file": name, "parts": n})
            wrong = drawn_size(x, [round(b[k + 3] - b[k], 2) for k in range(3)])
            out.append(("fail", wrong + ": correct `size_mm`, or ask the person which one is right.") if wrong else ("pass", f"{x['id']} has the size of its drawing {name}"))
        if (quote := str(x.get("quote") or "").strip()) and folder:
            said, size = lengths(quote), size_of(x)
            gone = [v for v in said if not any(not differs(v, s) for s in size)]
            if not said_by(folder, quote):
                out.append(("unknown", f"{item_text(x)}: \"{quote}\" is not in the request or a reply; does an attached file say it?"))
            elif gone:
                slip = next((w for s in size for v in gone if (w := times([s], [v]))), "")
                out.append(("fail", f"{item_text(x)}: the request says \"{quote}\", so {' and '.join(f'{v:g} mm' for v in dict.fromkeys(gone))} should be a side of it{slip}"))
            elif said:
                out.append(("pass", f"{x['id']} has the size the request gives: \"{quote}\""))
    return out


def morph(d: dict, folder=None) -> dict | None:
    """The chart read by the tool."""
    fs = d.get("functions") or []
    if not fs:
        return None
    reqs = {r["id"]: r for r in d["requirements"]}
    ev = {e["id"]: e for e in d.get("evidence") or []}
    unk = {u["id"]: u for u in d.get("unknowns") or []}
    funcs = {f["id"]: f for f in fs}
    of = {c["id"]: (f, c) for f in fs for c in f["candidates"]}
    combos, sel = d.get("combinations") or [], d.get("selection") or {}
    asked = d.get("status") == "questions" and bool(d.get("questions"))
    find, todo = [], {"chart": [], "combine": []}

    def flag(status, reason, requirement=None, module=None, gate=None):
        find.append((status, reason, requirement, module))
        if gate:
            todo[gate].append(reason if requirement is None else f"{requirement}: {reason}")

    def tasks(f):
        return [r for r in f["requirements"] if reqs[r]["group"] == "workflow"]
    served = {r for f in fs for r in f["requirements"]}
    for r in reqs.values():
        if r["group"] == "workflow" and r["level"] == "must" and r["id"] not in served:
            flag("unknown", "no function is derived from it: the chart of candidates does not cover this step", r["id"], gate="chart")
    for f in fs:
        if len(f["candidates"]) < 2 and not (f["candidates"] and (str(f.get("given") or "").strip() or str(f.get("single") or "").strip())):
            flag("unknown", f"function {f['id']} ({f['text']}) has {len(f['candidates'])} candidate" + ("s" if not f["candidates"] else "")
                 + ": look for ways that work on another principle, or say why there is one (`given`: the words of the request that fix the way; "
                 "`single`: why no second way is worth looking at)", gate="chart")
        mine = tasks(f)
        for c in f["candidates"]:
            rows = {x["requirement"]: x for x in c.get("meets") or []}
            need = [r for g in (f["id"], *(c.get("merges") or [])) for r in funcs[g]["requirements"] if reqs[r]["level"] == "must"]
            gap = [r for r in dict.fromkeys(need) if r not in rows]
            no = [x for x in rows.values() if x["status"] == "no" and reqs[x["requirement"]]["level"] == "must"]
            thin = [x["requirement"] for x in rows.values() if x["status"] == "yes" and (x["basis"] == "open" or (x["basis"] == "source" and (
                not x.get("evidence") or all(ev[i].get("read") == "abstract" for i in x["evidence"]))))]
            soft = [x for x in rows.values() if x["status"] == "open"]
            loose = [u for u in c.get("unknowns") or [] if unk[u].get("critical") and not unk[u].get("assumed")]
            other = [r for g in c.get("merges") or [] for r in tasks(funcs[g]) if r not in mine]
            turns = ([f"it changes the way the request writes: {c['changes']}"] if str(c.get("changes") or "").strip() else []) + (
                [f"it does {', '.join(dict.fromkeys(mine + other))} as one step, which the request writes as separate steps"] if mine and other else [])
            bound = [r for r in dict.fromkeys(mine + other) if reqs[r].get("binding") == "as_written"]
            if gap:
                todo["chart"].append(f"candidate {c['id']} has no row of `meets` for {', '.join(gap)} (yes, no or open, each with its reason)")
            words = str(c.get("agreed") or "").strip()
            who = None if not (turns and words) else "not checked" if folder is None else said_by(folder, words)
            if no:
                status, why = "dropped", [f"does not meet {x['requirement']}: {x['why']}" for x in no]
            elif turns and not who:
                status, why = "needs_person", turns + ([f"{', '.join(bound)} " + ("is" if len(bound) == 1 else "are")
                                                         + " bound as the request writes"] if bound else []) + [
                    "`agreed` is found word for word neither in the request nor in a reply: only the person's own words allow that" if words else
                    "only the person can allow that"]
            else:
                why = ([f"nothing says whether it meets {', '.join(gap)}"] if gap else []) \
                    + ([f"called met without a source that was read: {', '.join(thin)}"] if thin else []) \
                    + [f"not decided for {x['requirement']}: {x['why']}" for x in soft] \
                    + ([f"rests on {', '.join(loose)}, for which no value is taken"] if loose else [])
                status = "open" if why else "kept"
            c["screen"] = {"status": status, "why": why, **({"agreed": words, "agreed_by": who} if turns and status in ("kept", "open") else {})}
    stand = [i for i, (_, c) in of.items() if c["screen"]["status"] in ("kept", "open")]
    possible = math.prod(max(1, sum(c["screen"]["status"] in ("kept", "open") for c in f["candidates"])) for f in fs)
    centre = {f["id"]: min(live, key=lambda c: len(c["screen"]["why"]))["id"] for f in fs
              if (live := [c for c in f["candidates"] if c["screen"]["status"] in ("kept", "open")])}
    differs = {k["id"]: sum(k["picks"].get(f) != c for f, c in centre.items()) for k in combos}
    used = {c for k in combos for c in k["picks"].values()}
    for k in combos:
        chosen, rows = [of[c][1] for c in dict.fromkeys(k["picks"].values())], k.get("checks") or []
        gone, clash = [c for c in chosen if c["screen"]["status"] == "dropped"], [x for x in rows if x["status"] == "conflict"]
        ask = [c for c in chosen if c["screen"]["status"] == "needs_person"]
        unseen = [a for a in ASPECTS if a not in {x["on"] for x in rows}]
        if gone or clash:
            st, why = "infeasible", [f"{c['id']}: {c['screen']['why'][0]}" for c in gone] + [f"{x['on']}: {x['why']}" for x in clash]
        elif ask:
            st, why = "needs_person", [f"{c['id']}: {'; '.join(c['screen']['why'])}" for c in ask]
        else:
            why = [f"{c['id']} is not decided: {'; '.join(c['screen']['why'])}" for c in chosen if c["screen"]["status"] == "open"] \
                + [f"{x['on']}: {x['why']}" for x in rows if x["status"] == "open" or x.get("basis") == "open"] \
                + ([f"not looked at: {', '.join(unseen)}"] if unseen else [])
            st = "open" if why else "feasible"
            if unseen:
                todo["combine"].append(f"combination {k['id']}: not looked at: {', '.join(unseen)} (one row of `checks` for each, also when it is ok)")
        k["state"] = {"status": st, "why": why}
    idle = [i for i in stand if i not in used and not str(of[i][1].get("unused") or "").strip()]
    if not combos:
        flag("unknown", "no combination of the candidates is examined (combinations)", gate="combine")
    elif idle:
        flag("unknown", f"candidates that stand and that no combination examines: {', '.join(idle)} (examine each in a combination, or say in its "
             "`unused` why it is combined with nothing)", gate="combine")
    rec = next((k for k in combos if k["id"] == sel.get("recommended")), None)
    crit = {c["id"]: c for c in sel.get("criteria") or []}
    picked = list(dict.fromkeys(rec["picks"].values())) if rec else []
    real = {}
    for m in d.get("modules") or []:
        for c in m.get("realizes") or []:
            real.setdefault(c, []).append(m["id"])
    if combos and rec is None:
        flag("unknown", "no combination is recommended (selection.recommended)")
    elif rec:
        st, live = rec["state"], [k for k in combos if k["state"]["status"] != "infeasible"]
        words = ", ".join(f"{f}: {c}" for f, c in rec["picks"].items())
        if st["status"] in ("infeasible", "needs_person") and not asked:
            flag("fail", f"the recommended combination {rec['id']} " + ("has a conflict" if st["status"] == "infeasible" else
                                                                         "changes the request without the person's agreement")
                 + f": {'; '.join(st['why'])}. Recommend one that stands; one that changes the request is put to the person as an alternative or a question")
        elif st["status"] == "open":
            flag("unknown", f"the recommended combination {rec['id']} ({words}) is not shown to be feasible: {'; '.join(st['why'])}")
        elif st["status"] == "feasible":
            flag("pass", f"recommended: {rec['id']} ({words}); {len(combos)} combinations were examined on {', '.join(ASPECTS)}: "
                 f"{sum(k['state']['status'] == 'feasible' for k in combos)} stand, "
                 f"{sum(k['state']['status'] == 'open' for k in combos)} are not decided, "
                 f"{sum(k['state']['status'] == 'infeasible' for k in combos)} have a conflict, "
                 f"{sum(k['state']['status'] == 'needs_person' for k in combos)} need the person (the candidates that stand allow {possible}; "
                 f"{sum(n <= 2 for n in differs.values())} of those examined change at most two picks of the centre)")
        odd = [k["id"] for k in combos if (k["id"] == rec["id"]) != (k.get("verdict") == "recommended") or k.get("verdict") is None
               or (k["state"]["status"] == "infeasible" and k["verdict"] != "rejected") or (k["id"] != rec["id"] and not str(k.get("why") or "").strip())]
        if odd:
            flag("fail", f"the verdicts do not agree with the examination: {', '.join(odd)} (only the recommended combination is `recommended`; one "
                 "with a conflict is `rejected`; every other one says in `why` when it would be taken, or why not)")
        bare = {k["id"]: [c for c in crit if c not in {x["criterion"] for x in k.get("compare") or []}] for k in live}
        if not crit or not str(sel.get("why") or "").strip():
            flag("unknown", "the recommendation does not say what the combinations were compared on (selection.criteria) and why this one is taken (why)")
        elif any(bare.values()):
            flag("unknown", "not compared: " + "; ".join(f"{i} on {', '.join(v)}" for i, v in bare.items() if v))
        else:
            flag("pass", f"{len(live)} combinations are compared on {len(crit)} criteria ({', '.join(c['name'] for c in crit.values())}), in words "
                 "and numbers with units, without a sum")
        hang = [u for u in dict.fromkeys(u for c in picked for u in of[c][1].get("unknowns") or []) if unk[u].get("critical")
                and u not in {x.get("unknown") for x in sel.get("depends_on") or []}]
        if hang:
            flag("unknown", f"the recommendation rests on {', '.join(hang)} and does not say what would change it (selection.depends_on)")
        lost = [c for c in picked if c not in real]
        stray = [f"{c} ({', '.join(ms)})" for c, ms in real.items() if c not in picked]
        if d.get("modules") and (lost or stray):
            flag("fail", "the modules do not follow the recommended combination"
                 + (f": no module carries out {', '.join(lost)} (`realizes` of the module that does)" if lost else "")
                 + (f": carried out but not picked: {', '.join(stray)}" if stray else ""))
        elif d.get("modules"):
            flag("pass", "every candidate of the recommended combination is carried out by a module: "
                 + "; ".join(f"{c} by {', '.join(real[c])}" for c in picked))
    proc = procedure(d, folder) if folder is not None else None
    if proc:
        flag(proc["status"], proc["why"])
        for i in proc["late"]:
            of[i][1]["screen"]["late"] = True
    left = []
    for c in (of[i][1] for i in picked):
        left += [{"kind": "candidate", "id": c["id"], "text": w} for w in c["screen"]["why"]] if c["screen"]["status"] == "open" else []
        left += [{"kind": "unknown", "id": u, "text": open_text(unk[u])} for u in c.get("unknowns") or [] if u not in {x["id"] for x in left}]
    left += [{"kind": "combination", "id": rec["id"], "text": w} for w in (rec["state"]["why"] if rec and rec["state"]["status"] == "open" else [])
             if not w.startswith(tuple(f"{c} is not decided" for c in picked))]
    left += [{"kind": "depends", "id": x.get("unknown"), "text": f"if {x['if']}: " + (f"turn to {x['then']}" if x.get("then") else
                                                                                       "look at the recommendation again")}
             for x in sel.get("depends_on") or []]
    left += [{"kind": "confirm", "id": None, "text": str(x)} for x in sel.get("confirm") or []]
    left += [{"kind": "person", "id": i, "text": "; ".join(c["screen"]["why"])} for i, (_, c) in of.items() if c["screen"]["status"] == "needs_person"]
    return {"functions": len(fs), "candidates": len(of), "standing": len(stand), "possible": possible, "examined": len(combos),
            "centre": centre, "differs": differs,
            "states": {s: sum(k["state"]["status"] == s for k in combos) for s in STATES},
            "recommended": rec["id"] if rec else None, "picks": rec["picks"] if rec else None, "realized_by": real, "remaining": left,
            "procedure": proc, "findings": find, "todo": todo}


def gate(d: dict, which: str, folder) -> tuple[bool, list[str]]:
    import datetime
    bad = [str(r.get("id") if isinstance(r, dict) else r) for r in d.get("requirements") or []
           if not (isinstance(r, dict) and isinstance(r.get("id"), str) and r.get("group") in GROUPS and r.get("level") in LEVELS)]
    todo = [f"requirements: each needs id, text, group in {GROUPS} and level in {LEVELS}" + (f" ({', '.join(bad)})" if bad else "")] \
        if bad or not isinstance(d.get("requirements"), list) or not d["requirements"] else []
    if not all(isinstance(x, dict) and isinstance(x.get("id"), str) for k in ("evidence", "unknowns") for x in d.get(k) or []):
        todo.append("evidence and unknowns are lists of objects with an id")
    todo = todo or morph_errors(d)
    if not todo and not d.get("functions"):
        todo = ["no functions: derive from the requirements what must happen to the items, and give each function its candidates"]
    if not todo:
        m = morph(d)
        todo = m["todo"]["chart"] + (m["todo"]["combine"] if which == "combine" else [])
    row = {"time": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "gate": which, "ok": not todo,
           "modules": sum(isinstance(m, dict) for m in d.get("modules") or []) if isinstance(d.get("modules") or [], list) else 0,
           "functions": digest(chart_core(d)), "combinations": digest(combo_core(d)),
           "candidates": [c.get("id") for f in chart_core(d) for c in f["candidates"]]}
    log = Path(folder) / "logs" / "morph.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return not todo, todo


def passes(d: dict) -> list[tuple]:
    """One batch as passes through the workflow: (sample number or None, [(step, operation), ...])."""
    steps = sorted(d.get("workflow") or [], key=lambda w: w.get("n") or 0)
    b = d.get("batch")
    count, ops, out, i = (b.get("count") or 0) if isinstance(b, dict) else 0, {}, [], 0
    for o in d.get("operations") or []:
        ops.setdefault(o.get("step"), []).append(o)
    while i < len(steps):
        j, each = i + 1, steps[i].get("per") == "sample"
        while j < len(steps) and (steps[j].get("per") == "sample") == each and (not each or steps[j].get("block") == steps[i].get("block")):
            j += 1
        seq = [(w, o) for w in steps[i:j] for o in ops.get(w.get("n")) or []]
        out += [(k, seq) for k in range(1, count + 1)] if each else [(None, seq)]
        i = j
    return out


def repeat_errors(d: dict) -> list[str]:
    reps, err = d.get("repeats") or [], []
    if not isinstance(reps, list) or not all(isinstance(x, dict) for x in reps):
        d["repeats"] = []
        return ["repeats must be a list of objects"]
    runs, taken, seen = [[o.get("id") for _, o in seq] for _, seq in passes({**d, "batch": {"count": 1}})], set(), set()
    for x in reps:
        i, ids = x.get("id"), x.get("operations")
        if not (isinstance(i, str) and i and isinstance(ids, list) and ids and all(isinstance(v, str) for v in ids)
                and str(x.get("until") or "").strip() and x.get("decided_by") in ids
                and isinstance(x.get("max"), int) and not isinstance(x["max"], bool) and x["max"] >= 1
                and (x.get("expect") is None or (isinstance(x["expect"], int) and not isinstance(x["expect"], bool) and 1 <= x["expect"] <= x["max"]))
                and x.get("else") in (None, "fail") and x.get("basis") in (None, *BASES)):
            err.append(f"repeat {i}: needs id, operations (ids), until (the condition in words), decided_by (one of its operations), "
                       "max (1 or more) and, when given, expect (1 to max), else \"fail\" and a basis")
        elif not any(run[k:k + len(ids)] == ids for run in runs for k in range(len(run))):
            err.append(f"repeat {i}: its operations must follow each other, in this order, in one pass of the workflow")
        elif taken & set(ids) or i in seen:
            err.append(f"repeat {i}: an operation belongs to one repeat only, and repeat ids are unique")
        seen.add(i)
        taken |= {v for v in (ids if isinstance(ids, list) else []) if isinstance(v, str)}
    if err:
        d["repeats"] = []
    return err


def footprint(m: dict) -> list[tuple[float, float]] | None:
    s, p = m.get("size_m"), m.get("place")
    if not s or not p:
        return None
    a, hx, hy = math.radians(p.get("yaw_deg") or 0), s[0] / 2, s[1] / 2
    c, n = math.cos(a), math.sin(a)
    return [(p["x"] + x * c - y * n, p["y"] + x * n + y * c) for x, y in ((-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy))]


def solid_errors(s) -> list[str]:
    """What is wrong with one fixed thing of the room (`space.solids`)."""
    if not isinstance(s, dict):
        return ["space.solids: each is an object"]
    out, size, at = s.get("outline_m"), s.get("size_m"), s.get("at")
    shaped = (isinstance(out, list) and len(out) >= 3 and all(isinstance(p, list) and len(p) == 2 and all(num(v) for v in p) for p in out)) or (
        out is None and isinstance(size, list) and len(size) == 2 and all(num(v) and v > 0 for v in size) and isinstance(at, dict)
        and num(at.get("x")) and num(at.get("y")) and (at.get("yaw_deg") is None or num(at["yaw_deg"])))
    if not (isinstance(s.get("id"), str) and s["id"] and shaped and num(s.get("top_m"))
            and (s.get("depth_m") is None or (num(s["depth_m"]) and 0 < s["depth_m"] <= s["top_m"]))):
        return [f"space.solids {s.get('id')}: needs id, outline_m [[x, y], ..] (or size_m [w, d] and at {{x, y, yaw_deg}}), top_m (the height "
                "of its top above the floor) and, when it does not reach down to the floor, depth_m (how far down from the top, above 0)"]
    return []


def space_solids(space: dict) -> list[dict]:
    out = []
    for s in (space or {}).get("solids") or []:
        if solid_errors(s):
            continue
        pts = s.get("outline_m") or footprint({"size_m": s["size_m"], "place": s["at"]})
        top = float(s["top_m"])
        out.append({"id": s["id"], "name": s.get("name") or s["id"], "outline_m": [[float(x), float(y)] for x, y in pts],
                    "z_m": [round(top - float(s.get("depth_m") or top), 6), top]})
    return out


def inside(pt, poly, eps=1e-9) -> bool:
    x, y, hit = pt[0], pt[1], False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1], strict=False):
        if abs((x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)) <= eps and min(x1, x2) - eps <= x <= max(x1, x2) + eps \
                and min(y1, y2) - eps <= y <= max(y1, y2) + eps:
            return True
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def crosses(a, b, c, e, eps=1e-9) -> bool:
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    d1, d2, d3, d4 = side(a, b, c), side(a, b, e), side(c, e, a), side(c, e, b)
    return (d1 > eps) != (d2 > eps) and (d1 < -eps) != (d2 < -eps) and (d3 > eps) != (d4 > eps) and (d3 < -eps) != (d4 < -eps)


def edges(poly):
    return list(zip(poly, poly[1:] + poly[:1], strict=False))


def overlap(p, q) -> bool:
    """Two polygons share area (touching edges do not count)."""
    if any(crosses(a, b, c, e) for a, b in edges(p) for c, e in edges(q)):
        return True
    cp = (sum(v[0] for v in p) / len(p), sum(v[1] for v in p) / len(p))
    cq = (sum(v[0] for v in q) / len(q), sum(v[1] for v in q) / len(q))
    return inside(cp, q, 0) or inside(cq, p, 0)


def off(v, a, b) -> float:
    """How far the point `v` lies from the line between `a` and `b`."""
    ux, uy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((v[0] - a[0]) * ux + (v[1] - a[1]) * uy) / ((ux * ux + uy * uy) or 1.0)))
    return math.hypot(v[0] - a[0] - t * ux, v[1] - a[1] - t * uy)


def near(p, q, tol: float) -> bool:
    """Two polygons share area or come within `tol` of each other."""
    return overlap(p, q) or any(off(v, a, b) <= tol for x, y in ((p, q), (q, p)) for v in x for a, b in edges(y))


def unheld_solids(d: dict, tol: float = 0.01) -> list[dict]:
    """The fixed things of the room (`space.solids`) that nothing carries down to the floor. One is carried when it reaches the floor, when the
    design says what of the building it is fixed to (`fixed_to`), when it touches another one that is carried, or when it lies on a component of
    a module that stands on the floor."""
    every = space_solids(d.get("space") or {})
    said = {s["id"] for s in (d.get("space") or {}).get("solids") or [] if isinstance(s, dict) and isinstance(s.get("fixed_to"), str) and s["fixed_to"].strip()}
    tops = []
    for m in d.get("modules") or []:
        parts = [] if m.get("outside") or m.get("role") == "tool" else [
            (footprint({"size_m": size[:2], "place": c["at"]}), c["at"].get("z") or 0.0, size[2])
            for c in m.get("components") or [] if c.get("size_mm") and isinstance(c.get("at"), dict) and c.get("shape") in ("box", "cylinder")
            for s, ax in [([v / 1000 for v in c["size_mm"]], c.get("axis") or "z")]
            for size in [s if c["shape"] == "box" else [s[0], s[0], s[1]] if ax == "z" else [s[1], s[0], s[0]] if ax == "x" else [s[0], s[1], s[0]]]]
        tops += [(f, z + h) for f, z, h in parts if f] if any(z <= tol for _, z, _ in parts) else []
    held = {s["id"] for s in every if s["z_m"][0] <= tol or s["id"] in said
            or any(abs(z - s["z_m"][0]) <= tol and near(f, s["outline_m"], 0.0) for f, z in tops)}
    while more := {s["id"] for s in every if s["id"] not in held and any(
            o["id"] in held and s["z_m"][0] <= o["z_m"][1] + tol and o["z_m"][0] <= s["z_m"][1] + tol and near(s["outline_m"], o["outline_m"], tol) for o in every)}:
        held |= more
    return [s for s in every if s["id"] not in held]


def area(p) -> float:
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in edges(p))) / 2


def feet_of(s: dict, every: list[dict], fixed: set, tol: float) -> list[dict] | None:
    """The solids of the room in which the load on `s` ends: they stand on the floor or on something much wider (a post on a table). Solids side by
    side and a narrower one below (a post under a beam) carry on. None when the building itself carries one of them (`fixed_to`)."""
    feet, seen, todo = [], {s["id"]}, [s]
    while todo:
        s = todo.pop()
        low, down = s["z_m"][0], []
        if s["id"] in fixed:
            return None
        for o in every if low > tol else ():
            if o["id"] == s["id"] or not near(s["outline_m"], o["outline_m"], tol):
                continue
            if abs(o["z_m"][1] - low) <= tol:
                down.append(o)
            elif min(s["z_m"][1], o["z_m"][1]) - max(low, o["z_m"][0]) > tol and o["id"] not in seen:
                seen.add(o["id"])
                todo.append(o)
        if low <= tol or any(area(o["outline_m"]) >= 4 * area(s["outline_m"]) for o in down):
            feet.append(s)
        else:
            todo += [o for o in down if o["id"] not in seen]
            seen |= {o["id"] for o in down}
    return feet


def bending(d: dict, known: dict, tol: float = 0.01) -> list[dict]:
    """How far the base of every arm that a solid of the room carries gives under twice the weight of the arm and its payload. Between its feet the
    solid is a beam on two supports with the load in the middle; a load outside them bends what hangs out and the posts behind it (the weaker
    section of the two): F a2 (a/3 + h) / (E I n), with a the overhang, h the height above the feet and n the feet."""
    every, out = space_solids(d.get("space") or {}), []
    given = {s["id"]: s for s in (d.get("space") or {}).get("solids") or [] if isinstance(s, dict) and s.get("id")}
    fixed = {i for i, s in given.items() if isinstance(s.get("fixed_to"), str) and s["fixed_to"].strip()}
    for m in d.get("modules") or []:
        a, rb = m.get("asset") or {}, (known or {}).get((m.get("asset") or {}).get("robot")) or {}
        at = a.get("at") or {}
        if m.get("outside") or rb.get("kind") == "mobile" or at.get("on") or not all(num(at.get(k)) for k in ("x", "y", "z")):
            continue
        hangs = abs((at.get("roll_deg") or 0) % 360 - 180) < 90
        if not hangs and any(((c.get("at") or {}).get("z") or 0) <= tol for c in m.get("components") or [] if isinstance(c.get("at"), dict)):
            continue  # the module stands on the floor itself
        pt = (at["x"], at["y"])
        on = [(s["z_m"][0] - at["z"] if hangs else at["z"] - s["z_m"][1], s) for s in every if inside(pt, s["outline_m"], 1e-6)]
        on = min(((gap, s["id"], s) for gap, s in on if gap >= -0.03), default=None)
        feet = sorted(feet_of(on[2], every, fixed, tol) or [], key=lambda f: f["id"]) if on else []
        if not feet or on[2] in feet:  # nothing of the room carries it, or a block that stands on the floor itself
            continue
        pts = sorted({tuple(v) for f in feet for v in f["outline_m"]})
        ring = convex(pts)
        free = 0.0 if inside(pt, ring, 1e-6) else min(off(pt, p, q) for p, q in edges(ring))
        high = max(0.0, at["z"] - min(f["z_m"][0] for f in feet))
        span = max(max(p[k] for p in pts) - min(p[k] for p in pts) for k in (0, 1))
        kg = sum(float(rb.get(k) or 0) for k in ("mass_kg", "payload_kg"))
        row = {"module": m["id"], "solid": on[1], "hangs": hangs, "free_m": free, "high_m": high, "span_m": span, "feet": [f["id"] for f in feet], "kg": kg}
        stiff = {i: x["e_gpa"] * x["i_cm4"] * 10 for i, x in ((i, given[i].get("section")) for i in (on[1], *row["feet"]))
                 if isinstance(x, dict) and all(num(x.get(k)) and x[k] > 0 for k in ("i_cm4", "e_gpa"))}  # N m2
        if kg and on[1] in stiff:
            ei, load = min(stiff.values()) if free else stiff[on[1]], 2 * kg * 9.81
            row["mm"] = 1000 * (load * free ** 2 * (free / 3 + high) / (ei * len(feet)) if free else load * span ** 3 / (48 * ei))
        out.append(row)
    return out


def convex(pts: list) -> list:
    """The convex hull of points sorted by x and y."""
    half = []
    for way in (pts, pts[::-1]):
        h = []
        for p in way:
            while len(h) > 1 and (h[-1][0] - h[-2][0]) * (p[1] - h[-2][1]) - (h[-1][1] - h[-2][1]) * (p[0] - h[-2][0]) <= 0:
                h.pop()
            h.append(p)
        half += h[:-1]
    return half


def within(p, outer) -> bool:
    return all(inside(v, outer, 1e-6) for v in p) and not any(crosses(a, b, c, e) for a, b in edges(p) for c, e in edges(outer))


def far(pt, poly) -> tuple[float, float]:
    """Horizontal distance from a point to a footprint: to its nearest point (0 inside) and to its centre."""
    def seg(a, b):
        dx, dy = b[0] - a[0], b[1] - a[1]
        t = max(0.0, min(1.0, ((pt[0] - a[0]) * dx + (pt[1] - a[1]) * dy) / ((dx * dx + dy * dy) or 1.0)))
        return math.hypot(pt[0] - a[0] - t * dx, pt[1] - a[1] - t * dy)
    c = (sum(v[0] for v in poly) / len(poly), sum(v[1] for v in poly) / len(poly))
    return (0.0 if inside(pt, poly) else min(seg(a, b) for a, b in edges(poly))), math.hypot(pt[0] - c[0], pt[1] - c[1])


def walk(d: dict, outcomes: dict | None = None) -> dict:
    """One batch as the design states it, row by row in the order things happen."""
    spots, items = seats(d), {x["id"]: x for x in d.get("items") or []}
    mods = {m["id"]: m for m in d.get("modules") or []}
    at = {t["holds"]: key for key, t in spots.items() if t["holds"]}
    b = d.get("batch") if isinstance(d.get("batch"), dict) else {}
    count, problems, rows, geo = b.get("count") or 0, [], [], []
    start = [{"id": i, "kind": i.split(".")[0], "start": key} for i, key in at.items()]
    if not b:
        problems.append("no batch: the design does not say what a sample is and how many a batch has")
    elif sum(x["kind"] == b["item"] for x in start) != count:
        problems.append(f"a batch has {count} of {b['item']}, but {sum(x['kind'] == b['item'] for x in start)} stand on seats when it starts")

    home = {mid: (m["asset"]["at"]["x"], m["asset"]["at"]["y"], m["asset"]["at"].get("yaw_deg") or 0) for mid, m in mods.items() if stops_of(m) is not None}
    stand = dict(home)  # where each mobile robot stands now: its `at`, then the stop it last drove to

    def on(key):
        return next((i for i, k in at.items() if k == key), None)

    def xyz(key, depth=0):
        t = spots.get(key)
        if t is None or depth > 8:
            return None
        if t["on"] is None:
            return turned(home[t["module"]], stand[t["module"]], (t["x"], t["y"], t["z"])) if t["module"] in stand else (t["x"], t["y"], t["z"])
        p = xyz(at.get(t["on"]), depth + 1)
        return None if p is None else tuple(p[i] + t["at_mm"][i] / 1000 for i in range(3))

    def module_of(key, depth=0):
        t = spots.get(key)
        return None if t is None or depth > 8 else t["module"] if t["on"] is None else module_of(at.get(t["on"]), depth + 1)

    def riders(inst):
        out = [i for i, k in at.items() if spots[k]["on"] == inst]
        return out + [r for i in out for r in riders(i)]

    def top(inst):  # the height of an item with what stands on it
        return max([item_box(items[inst.split(".")[0]])[2]]
                   + [spots[k]["at_mm"][2] / 1000 + top(i) for i, k in at.items() if spots[k]["on"] == inst])

    def pick(ref, k, want, what=None, leaving=None):
        if isinstance(ref, list):
            ref = ref[k - 1] if k and len(ref) >= k else ref[0] if len(ref) == 1 else None
        if ref is None or ref in spots:
            return ref
        row = [key for key, t in spots.items() if t["seat"] == ref]
        if k:
            return f"{ref}.{k}" if f"{ref}.{k}" in row else None
        if want == "holds":
            return next((key for key in row if on(key) and on(key).split(".")[0] == what), None)
        return next((key for key in row if want == "any" or on(key) in (None, leaving)), None)

    tall = {}

    def above(inst, base=(0.0, 0.0, 0.0)):
        out = []
        for i, k in at.items():
            if spots[k]["on"] == inst:
                x, p = items[i.split(".")[0]], [base[n] + spots[k]["at_mm"][n] for n in range(3)]
                out += [{"item": x["id"], "shape": x["shape"], "size_mm": list(x["size_mm"]), **({"round": x["round"]} if x.get("round") else {}), "at_mm": p}, *above(i, p)]
        return out

    together = {}

    def stacks():
        for i, k in at.items():
            if spots[k]["on"] is None and top(i) > tall.get(k, (item_box(items[i.split(".")[0]])[2] + 1e-9,))[0]:
                tall[k] = (top(i), above(i))
        filled = set(at.values())
        for k in filled:
            together.setdefault(k, set()).update(filled - {k})

    def play(w, o, k):
        kind, what, why = o["kind"], o.get("item"), []
        src = pick(o.get("from"), k, "holds", what) if o.get("from") is not None else None
        inst = on(src) if src else None
        r = {"n": len(rows) + 1, "step": w.get("n"), "sample": k, "operation": o["id"], "kind": kind, "item": inst, "from": src, "to": None,
             "by": o.get("by"), "module": o.get("module") or (o.get("by") if o.get("by") in mods else None) or w.get("module"),
             "from_module": module_of(src), "to_module": None, "at_module": None, "motions": list(o.get("motions") or []), "at": None,
             "grip": o.get("grip") if kind != "act" else None, "text": o.get("text"),
             **{x: o[x] for x in ("seconds", "wait_s", "drop_mm") if num(o.get(x))}}
        rows.append(r)
        if what is not None:
            if src is None:
                why.append(f"there is no seat {o.get('from')}" + (f" for sample {k}" if k else f" that holds {what}"))
            elif inst is None or inst.split(".")[0] != what:
                why.append(f"no {what} stands on {src} when the operation starts" + (f" ({inst} does)" if inst else ""))
        if kind == "act":
            for name in r["motions"] if r["module"] in stand else []:
                s = next((s for s in stops_of(mods[r["module"]]) if f"to {s['name']}" == name), None)
                if s:
                    stand[r["module"]], r["stop"] = (s["x"], s["y"], s.get("yaw_deg") or 0), s["name"]
            if src and not why and r["from_module"] != r["module"]:
                why.append(f"{inst} stands in {r['from_module']}, not in {r['module']}, when {r['module']} works on it")
            r["to"], r["to_module"] = src, r["from_module"]
        else:
            same = kind == "present" and o.get("to") in (None, o.get("from"))
            dst = src if same else pick(o.get("to"), k, "free", what, inst)
            r["to"], r["to_module"] = dst, module_of(dst)
            if dst is None:
                why.append(f"there is no seat {o.get('to')}" + (f" for sample {k}" if k else " that is free"))
            elif spots[dst]["item"] != what:
                why.append(f"seat {dst} is made for {spots[dst]['item']}, not for {what}")
            elif on(dst) not in (None, inst):
                why.append(f"seat {dst} still holds {on(dst)}")
            elif inst and (inst == spots[dst]["on"] or spots[dst]["on"] in riders(inst)):
                why.append(f"seat {dst} is on the item that is moved")
            by = mods.get(o.get("by"))
            if by is not None and stops_of(by) is not None:
                why.append(f"{by['id']} is a mobile robot: what stands on its seats goes with it when it drives (an act of {by['id']} with "
                           "\"to <stop>\"); an arm or a person moves an item between seats")
                by = None
            elif by is not None and not by.get("asset"):  # the module's own mechanism carries the item
                if not r["motions"]:
                    why.append(f"{by['id']} is no robot arm: the operation must name the motions of {by['id']} that carry the item")
            aim = None
            if kind == "present":
                aim = pick(o["at"].get("seat"), k, "any")
                r["at"], r["at_module"] = {"seat": aim, **{x: o["at"].get(x) for x in ("above_mm", "tilt_deg", "hold_s")},
                                           **({"path_mm": o["at"]["path_mm"]} if o["at"].get("path_mm") else {})}, module_of(aim)
                if aim is None or xyz(aim) is None:
                    why.append(f"there is no seat {o['at'].get('seat')} to hold it over")
            if not why:
                if by is not None and by.get("asset"):
                    x, p, q = items[what], xyz(src), xyz(dst)
                    own, high, below = item_box(x)[2], top(inst), (x.get("grip_below_top_mm") or 15) / 1000
                    over = xyz(aim) if aim else None
                    b0, ride = by["asset"]["at"], by["asset"]["at"].get("on")
                    base = {**b0, **dict(zip("xyz", turned(home[ride], stand[ride], (b0["x"], b0["y"], b0.get("z") or 0)), strict=True)),
                            "yaw_deg": (b0.get("yaw_deg") or 0) + stand[ride][2] - home[ride][2]} if ride in stand else None
                    away = {k: [*home[k], *v] for k, v in stand.items() if v != home[k]}
                    geo.append({"n": r["n"], "by": by["id"], "item": inst, "kind": what, "shape": x["shape"],
                                **({"base": base} if base else {}), **({"moved": away} if away else {}),
                                "size_m": [*(v / 1000 for v in x["size_mm"][:-1]), high], "grip": o.get("grip") or "top",
                                "grip_below_top": high - own + (below if own > 2 * below else own / 2),
                                **({"grip_at": {"at": [v / 1000 for v in x["grip_at"]["at_mm"]], "wide": x["grip_at"]["wide_mm"] / 1000,
                                                "along": x["grip_at"]["along"]}} if x.get("grip_at") else {}),
                                "from_seat": src, "to_seat": dst, "from": list(p), "to": list(q),
                                "at": {"over": [over[0], over[1], over[2] + (top(on(aim)) if on(aim) else 0)],
                                       "above": (o["at"].get("above_mm") or 0) / 1000, "tilt_deg": o["at"].get("tilt_deg") or 0,
                                       "hold_s": o["at"].get("hold_s") or 0,
                                       **({"path": [[v / 1000 for v in [*q, 0][:3]] for q in o["at"]["path_mm"]]} if o["at"].get("path_mm") else {})}
                                if over else None,
                                "others": [[f"{i} on {key}", items[i.split(".")[0]]["shape"], [v / 1000 for v in items[i.split(".")[0]]["size_mm"]],
                                            list(xyz(key))] for i, key in at.items() if i != inst and i not in riders(inst) and xyz(key)]})
                at[inst] = dst
                stacks()
        r["status"], r["reason"] = ("fail", "; ".join(why)) if why else ("pass", None)
        return r

    stacks()
    reps = [x for x in d.get("repeats") or [] if isinstance(x, dict) and x.get("operations")]
    first, state, stopped = {x["operations"][0]: x for x in reps}, {}, None
    for k, seq in passes(d):
        i = 0
        while i < len(seq) and not stopped:
            x = first.get(seq[i][1].get("id"))
            if x is None:
                play(*seq[i], k)
                i += 1
                continue
            n, want, last = len(x["operations"]), (outcomes or {}).get(x["id"], x.get("expect") or 1), None
            met = max(1, want) if isinstance(want, int) and not isinstance(want, bool) and want <= x["max"] else None
            for rnd in range(1, (met or x["max"]) + 1):
                for w, o in seq[i:i + n]:
                    r = play(w, o, k)
                    r.update(loop=x["id"], round=rnd)
                    if o["id"] == x["decided_by"]:
                        r["decides"], last = {"loop": x["id"], "met": rnd == met, "assumed": True}, r["n"]
            state[x["id"]] = {"played": met or x["max"], "met": met is not None}
            if met is None:
                stopped = {"loop": x["id"], "row": last, "why": f"not met after {x['max']} rounds: {x['until']}"}
            i += n
        if stopped:
            break
    end = ends(b, at, spots)
    return {"samples": count, "instances": start, "rows": rows, "end": end, "problems": problems, "geo": geo,
            "seats": {key: {**{x: v for x, v in t.items() if x != "holds"},
                            **({"stack_mm": round(tall[key][0] * 1000, 3), "riders": tall[key][1]} if key in tall else {}),
                            "together": sorted(together.get(key, ()))}
                      for key, t in spots.items()},
            "loops": [{**{x: r.get(x) for x in ("id", "operations", "until", "decided_by", "max")}, "expect": r.get("expect") or 1,
                       **state.get(r["id"], {"played": 0, "met": None})} for r in reps],
            "stopped": stopped}


def ends(batch: dict, at: dict, spots: dict) -> list[dict]:
    """Where every item the batch names stands (`at`: item -> seat key) against where it must stand when the batch is over."""
    out = []
    for e in batch.get("ends") or []:
        want = e["seat"] if isinstance(e["seat"], list) else [e["seat"]]
        out += [{"item": i, "wanted": " or ".join(want), "at": key, "ok": key in want or spots[key]["seat"] in want}
                for i, key in at.items() if i.split(".")[0] == e["item"]]
    return out


def provided(pb: dict, asset: dict | None, folder=None) -> tuple[bool, str]:
    """Does the robot a module is built around contain the component that names it in `provided_by`?"""
    rid = pb["robot"]
    if not asset or asset.get("robot") != rid:
        return False, f"it names {rid}, but " + (f"the module's asset is {asset['robot']}" if asset else "the module has no asset")
    homes = [p for p in ((Path(folder) / "reference" / "robots" / rid) if folder else None, Path(__file__).resolve().parents[1] / "robots" / rid)
             if p and (p / "robot.json").is_file()]
    if not homes:
        return False, f"robots/{rid}/robot.json is not here"
    rb = read(homes[0] / "robot.json")
    gf = homes[0].parent / "_tools" / f"{asset.get('gripper')}.json"
    apart = bool(asset.get("gripper")) and asset["gripper"] != rb.get("gripper")  # a gripper of the list: its files are fetched on their own
    if apart:
        if not gf.is_file():
            return False, f"the gripper {asset['gripper']} is not here (robots/_tools/{asset['gripper']}.json)"
        t = read(gf)
        tk = {**t["kinematics"], "meshes": {n: {**m, "file": f"../_tools/{asset['gripper']}/{m['file']}"} for n, m in (t["kinematics"].get("meshes") or {}).items()}}
        rb = {**rb, "tools": [t["tool"]], "kinematics": {**(rb.get("kinematics") or {}), "tool": {"name": t["tool"]["name"], **tk}}}
    kin, files = rb.get("kinematics") or {}, rb.get("files") or {}
    if pb["part"] == "arm":
        part, usd, what = kin, files.get("usd"), "the arm"
    else:
        listed = next((t for t in rb.get("tools") or [] if t.get("name") == pb.get("tool")), None)
        part, what = kin.get("tool") or {}, f"the tool {pb.get('tool')}"
        if not listed or part.get("name") != pb.get("tool"):
            return False, (f"{rid} lists no tool named {pb.get('tool')} (it lists: {', '.join(str(t.get('name')) for t in rb.get('tools') or []) or 'none'})"
                           if not listed else f"the kinematics of {rid} carry {part.get('name') or 'no tool'}, not {pb.get('tool')}")
        usd = listed.get("usd")
    joints = part.get("joints") or []
    meshes = {k: m["file"] for k, m in (part.get("meshes") or {}).items() if isinstance(m, dict) and m.get("file")}
    if not joints or not meshes:
        return False, f"the kinematics of {rid} have no joints or no meshes for {what}"
    every = [m["file"] for x in ((part,) if apart else (kin, kin.get("tool") or {})) for m in (x.get("meshes") or {}).values() if isinstance(m, dict) and m.get("file")]
    here = next((h for h in homes if any((h / m).is_file() for m in every)), None)  # where the maker's files lie
    gone = [m for m in meshes.values() if not (here / m).is_file()] if here else []
    if gone:
        return False, f"{len(gone)} of {len(meshes)} mesh files of {what} are missing in robots/{rid} ({gone[0]})"
    named = (kin.get("usd") or {}).get("links") or {}
    return True, (f"{what} is part of {rid}: {len(joints)} joints and {len(meshes)} link meshes in its kinematics"
                  + (f", mounted on {part['mount'].get('parent')}" if isinstance(part.get("mount"), dict) else "")
                  + (", the mesh files are there" if here else ", the mesh files are not looked at here (the maker's files are not in this folder)")
                  + (f", the arm's USD names {sum(k in named for k in meshes)} of its {len(meshes)} links" if pb["part"] == "tool" and named else "")
                  + (f", USD {usd} " + ("is there" if here and (here / (files.get("usd_local") or "usd") / "Isaac" / "Robots" / usd).is_file()
                                        else "is not in this folder") if usd else ", no USD file is named"))


def mobile_check(d: dict, m: dict, rb: dict) -> tuple[str, str]:
    """Where a mobile robot waits and every stop it drives to: its footprint inside the space and off the blocked areas."""
    a, name, sp = m["asset"], rb.get("name") or m["asset"]["robot"], d.get("space") or {}
    size, out = rb.get("size_mm"), sp.get("outline_m")
    if rb.get("kind") != "mobile":
        return "fail", f"{m['id']} gives stops, but {name} is no mobile robot of the list"
    if not (isinstance(size, list) and len(size) >= 2 and all(num(v) and v > 0 for v in size[:2])):
        return "unknown", f"the list gives no size for {name}: where it stands is not checked"
    bad, poses = [], [("where it waits (at)", a["at"]), *((f"stop {s['name']}", s) for s in stops_of(m) or [])]
    for words, s in poses:
        fp = footprint({"size_m": [size[0] / 1000, size[1] / 1000], "place": {"x": s["x"], "y": s["y"], "yaw_deg": s.get("yaw_deg") or 0}})
        if out and not within(fp, out):
            bad.append(f"{words}: its footprint reaches out of the space")
        bad += [f"{words}: it stands on a blocked area ({b.get('note') or 'blocked'})" for b in sp.get("blocked") or []
                if isinstance(b, dict) and b.get("outline_m") and overlap(fp, [tuple(p) for p in b["outline_m"]])]
    return ("fail" if bad else "unknown" if not out else "pass"), (
        f"{name} ({size[0]:g} x {size[1]:g} mm) " + ("; ".join(bad) if bad else "is not checked: the space has no outline" if not out else
                                                     f"stands inside the space and off the blocked areas where it waits and at its "
                                                     f"{len(poses) - 1} stops ({', '.join(s['name'] for s in stops_of(m) or []) or 'none'})"))


def unfreed(d: dict, ways: list) -> dict:
    moved = {(o.get("module") or o.get("by"), mo) for o in d.get("operations") or [] for mo in o.get("motions") or []}
    idle = {}
    for op, x in ways:
        for c in (x or {}).get("away") or []:
            if not c.get("carries") and (c["module"], c["motion"]) not in moved:
                idle.setdefault((c["name"], c["module"], c["motion"]), []).append(op)
    return idle


def reach_tool():
    for p in (Path(__file__).resolve().parent, Path(__file__).resolve().parents[1] / "flow"):
        if (p / "reach.py").is_file():
            sys.path[:0] = [x for x in (str(p),) if x not in sys.path]
            try:
                import reach
                return reach
            except ImportError:
                return None
    return None


def worst(states: list[str]) -> str:
    return "fail" if "fail" in states else "unknown" if "unknown" in states or not states else "pass"


def check(d: dict, known: dict | None = None, folder=None, layout: dict | None = None) -> dict:
    """Fills d["checks"], d["totals"], d["process"] and d["status"]; returns d."""
    out, n, reached = [], 0, []
    layout = layout or placed_layout(folder)
    d.pop("layout", None)

    def add(status, reason, requirement=None, module=None, kind="record", test=None, value=None):
        nonlocal n
        n += 1
        out.append({"id": f"C{n:02d}", "kind": kind, "requirement": requirement, "module": module, "status": status, "reason": reason,
                    **({"test": test} if test else {}), **({"value": value} if value is not None else {})})

    errs = format_errors(d)
    if not isinstance(d.get("clearances"), dict):
        d["clearances"] = {"passing_mm": PASSING_MM, "basis": "default"}
    d["rooms"] = rooms = {}
    d["process"] = None
    add("fail" if errs else "pass", "; ".join(errs) if errs else "the file has the fields and ids it needs")
    if d.get("unlisted_robots"):
        names = {" ".join(str(r.get("name") or k).lower().split()): k for k, r in (known or {}).items()}
        listed = [f"{x['name']} is in the list as {names[w]}" for x in d["unlisted_robots"] if (w := " ".join(x["name"].lower().split())) in names
                  and known[names[w]].get("kinematics") is not False]
        add("fail" if listed else "unknown",
            "the request names robots the robot list does not have: " + ", ".join(f"{x['name']} ({x['kind']})" for x in d["unlisted_robots"])
            + ("; but " + "; ".join(listed) if listed else ": add their simulation assets to robots/ or name robots of the list"))
    if errs:
        d["checks"], d["totals"] = out, {}
        d["status"] = "questions" if d.get("status") == "questions" and d.get("questions") else "conditional"
        return d
    if d.get("status") == "infeasible" and str(d.get("infeasible") or "").strip():  # the agent's own verdict: nothing to check
        d["infeasible"] = " ".join(str(d["infeasible"]).split())
        d["checks"], d["totals"] = out, {}
        return d
    mods = {m["id"]: m for m in d["modules"]}
    reqs = d["requirements"]
    tw = twin(d)
    pick, tools = robot_choice(folder), tools_of(d)
    if pick is not None:
        add(*choice_check(d, pick, known))
    for row in share_check(d, known, pick, folder):
        add(*row)
    for row in size_checks(d, folder):
        add(*row, kind="geometry")
    placed_rows = layout_check(d, layout) if layout else []
    for status, reason, m in placed_rows:
        add(status, reason, None, m, kind="geometry")

    def group(g):
        return [r for r in reqs if r["group"] == g]

    def numbered(g):
        return [r for r in group(g) if num(r.get("limit"))] or group(g)

    carried = {r for m in d["modules"] for r in m.get("requirements") or []}
    stepped = {s.get("requirement") for s in d["workflow"]}
    for r in group("workflow"):
        if r["id"] in carried:
            who = [m["id"] for m in d["modules"] if r["id"] in (m.get("requirements") or [])]
            manual = [i for i in who if mods[i]["kind"] == "manual"]
            add("pass", f"carried by {', '.join(who)}" + (f" ({', '.join(manual)} is manual work)" if manual else "")
                + ("" if r["id"] in stepped else "; no workflow step names it"), r["id"])
        else:
            add("fail" if r["level"] == "must" else "unknown", "no module carries this requirement", r["id"])
    bare = 0
    for r in reqs:  # what counts as met, and how and where that is shown
        gaps = [k for k in ("source", "rationale", "accept", "verify") if not r.get(k)] + (["binding"] if r["group"] == "workflow" and not r.get("binding") else [])
        v = r.get("verify") or {}
        if v.get("by") in TOOLED and not v.get("checks") and not v.get("uncovered"):
            gaps.append("verify.checks")
        if gaps and r["level"] == "must":
            bare += 1
            add("unknown", f"its record lacks: {', '.join(gaps)} (where it comes from, why it stands, what counts as met, how and at which "
                "stage that is shown" + (", and whether the step is bound as the request writes it or by its result" if "binding" in gaps else "")
                + (", and which checks of the tools test what counts as met, or what none of them covers" if "verify.checks" in gaps else "") + ")", r["id"])
        if v.get("checks") and v.get("for") not in (None, crit_hash(r)):
            add("unknown", "what counts as met was changed after its checks were chosen (verify.checks): say which checks test it as it stands "
                "now (concept --edit with `verify`, or a change request)", r["id"])
    if reqs and not bare:
        add("pass", f"every must requirement ({sum(r['level'] == 'must' for r in reqs)}) says where it comes from, why it stands, what counts as met "
                    "and how and where that is shown")
    asked = d.get("status") == "questions" and bool(d.get("questions"))
    for u in d.get("unknowns") or []:  # a value nobody has fixed: what rests on it is not met yet
        words = (f"{u['id']} ({u['what']}), needed for {u['needed_for']}: " + (f"taken as {u['assumed']} for now" if u.get("assumed") else "no value is assumed")
                 + f"; {u['decided_by']} decides")
        if u.get("critical") and not u.get("assumed") and not asked:
            add("fail", f"open value {words}. A device choice or a main dimension hangs on it: ask the person or state the value assumed",
                None, (u.get("modules") or [None])[0])
        for i in u.get("requirements") or [None]:
            add("unknown", ("rests on the open value " if i else "open value ") + words, i, None if i else (u.get("modules") or [None])[0])
    M = morph(d, folder) if not tw else None
    d.pop("morph", None)
    if M:
        for status, reason, r, m in M.pop("findings"):
            add(status, reason, r, m, kind="selection")
        M.pop("todo")
        d["morph"] = M
    elif not tw:
        add("unknown", "no chart of functions and candidates (functions): how the ways of doing the tasks were found, combined and chosen cannot "
            "be followed", kind="selection")
    ways = {c["id"]: (f, c) for f in d.get("functions") or [] for c in f["candidates"]} if M else {}
    steps = sorted(d["workflow"], key=lambda s: s.get("n") or 0)
    if not steps:
        add("fail", "the workflow has no steps")
    pairs = {(k["from"], k["to"]) for k in d["links"]}
    for a, b in zip(steps, steps[1:], strict=False) if not tw else []:
        if a["module"] != b["module"] and (a["module"], b["module"]) not in pairs:
            add("fail", f"step {a.get('n')} ({a['module']}) is followed by step {b.get('n')} ({b['module']}) but no link "
                        "hands the item over", b.get("requirement"))
    P = walk(d)
    geo = P.pop("geo")
    for k in d["links"]:
        src, dst = mods[k["from"]], mods[k["to"]]
        gaps = [f"{m['id']}.{f}" for m, f in ((src, "output_state"), (dst, "input_state")) if not str(m.get(f) or "").strip()]
        if not k.get("by"):
            gaps.append("by (who carries it)")
        ends = (k["from"], k["to"])
        done = [r["operation"] for r in P["rows"] if r["kind"] != "act" and (
            (r["from_module"], r["to_module"]) == ends or (r["at"] and ends in ((r["from_module"], r["at_module"]), (r["at_module"], r["to_module"]))))]
        add("fail" if not done and d.get("items") else "unknown" if gaps else "pass",
            f"link {k.get('id')}: no operation moves an item from a seat of {k['from']} to a seat of {k['to']}, or shows it there on its way"
            if not done and d.get("items") else
            f"link {k.get('id')}: missing {', '.join(gaps)}" if gaps else
            f"link {k.get('id')}: {k['item']} goes {k['from']} -> {k['to']} by {k['by']}; leaves as "
            f"\"{src['output_state']}\", arrives as \"{dst['input_state']}\"" + (f"; carried out by {', '.join(sorted(set(done)))}" if done else ""))
    # space
    sp = d["space"]
    outline, height = sp.get("outline_m"), sp.get("height_m")
    placed, results = {}, []
    away = [m["id"] for m in d["modules"] if m.get("outside")]
    for m in d["modules"]:
        if m["kind"] == "manual" or m.get("outside") or m["id"] in tools:
            continue
        fp = footprint(m)
        if fp is None:
            results.append(("unknown", f"{m['id']} has no size_m or place"))
            continue
        placed[m["id"]] = fp
        if outline and not within(fp, outline):
            results.append(("fail", f"{m['id']} does not lie inside the outline of the space"))
        if num(height) and m["size_m"][2] > height + 1e-9:
            results.append(("fail", f"{m['id']} is {m['size_m'][2]} m high, the limit is {height} m"))
        for b in sp.get("blocked") or []:
            if isinstance(b, dict) and b.get("outline_m") and overlap(fp, [tuple(p) for p in b["outline_m"]]):
                results.append(("fail", f"{m['id']} stands on a blocked area ({b.get('note') or 'blocked'})"))
    ids = sorted(placed)
    for i, a in enumerate(ids) if not tw else []:
        for b in ids[i + 1:]:
            top, low = (a, b) if b in spans(mods[a]) else (b, a) if a in spans(mods[b]) else (None, None)
            if top and mods[low]["size_m"][2] * 1000 + ((d.get("clearances") or {}).get("passing_mm") or 0) > mods[top]["over"]["clear_m"] * 1000:
                results.append(("fail", f"{low} is {mods[low]['size_m'][2]:g} m tall and sits under {top}, whose frame provides only {mods[top]['over']['clear_m']:g} m of clearance"))
            elif not top and overlap(placed[a], placed[b]) and not any(((mods[x].get("asset") or {}).get("at") or {}).get("on") == y for x, y in ((a, b), (b, a))):
                results.append(("fail", f"the footprints of {a} and {b} overlap"))
    if not outline:
        results.append(("unknown", "the space has no outline_m"))
    state = worst([s for s, _ in results] or ["pass"])
    why = ("; ".join(t for s, t in results if s != "pass") or
           f"{len(placed)} footprints lie inside the outline{', do not overlap' if not tw else ''} and stay under the height limit") \
        + ("; the footprints come from the CADs of the existing device and are not compared with each other" if tw else "") \
        + (f"; {', '.join(away)} stand{'s' if len(away) == 1 else ''} outside the space and {'is' if len(away) == 1 else 'are'} not checked here" if away else "") \
        + (f"; {', '.join(tools)} ride{'s' if len(tools) == 1 else ''} on an arm and {'has' if len(tools) == 1 else 'have'} no place" if tools else "")
    for r in group("space") or [{"id": None}]:
        add(state, why, r["id"], kind="geometry", test="space")
    if room := space_solids(sp):
        loose = unheld_solids(d)
        add("fail" if loose else "pass",
            "; ".join(f"{s['id']} ({s['name']}) hangs in the air: its underside is {s['z_m'][0] * 1000:g} mm above the floor and nothing under it or "
                      "beside it reaches the floor" for s in loose)
            + ": give its legs or its frame as solids of their own (`size_m`, `at`, `top_m` at its underside, no `depth_m`), or say in `fixed_to` which "
              "wall or ceiling carries it, or make it a module when it is to be built" if loose else
            f"the {len(room)} fixed things of the room (`space.solids`) are carried down to the floor", kind="geometry")
        for b in bending(d, known or {}) if not loose else ():
            sec, hung = next(s for s in sp["solids"] if s.get("id") == b["solid"]).get("section") or {}, b["free_m"] > 0
            where = (f"the arm of {b['module']} {'hangs from' if b['hangs'] else 'stands on'} {b['solid']}, " +
                     (f"{b['free_m'] * 1000:.0f} mm outside its supports ({', '.join(b['feet'])}) and {b['high_m'] * 1000:.0f} mm above their feet" if hung
                      else f"between its supports ({', '.join(b['feet'])}, {b['span_m'] * 1000:.0f} mm apart)"))
            better = " Put supports on both sides of the load, brace or tie it back, or take a stiffer section" if hung else " Take a stiffer section or supports nearer to the load"
            add("unknown" if not b["kg"] else "fail" if "mm" not in b or b["mm"] > placing(d) else "pass",
                f"{where}; how far it bends is not shown: " + ("the list of robots gives no weight of this arm" if not b["kg"] else
                                                                f"give the `section` of {b['solid']} (`what`, `i_cm4`, `e_gpa`)") if "mm" not in b else
                f"{where}: with {sec.get('what') or 'its section'} it gives about {b['mm']:.2g} mm under twice the weight of the arm and its payload "
                f"({b['kg']:g} kg), {'more than' if b['mm'] > placing(d) else 'within'} the {placing(d):g} mm of `placing_mm` (an estimate: one beam, rigid "
                f"joints; the simulation takes it as rigid)." + (better + "." if b["mm"] > placing(d) else ""), module=b["module"], kind="sum")
    # items and their seats
    items, spots = {x["id"]: x for x in d.get("items") or []}, seats(d)
    bad = [f"no seat holds {i}" for i in items if not any(s["item"] == i for s in spots.values())]
    for key, s in spots.items():
        if s["on"] is not None or tw:
            continue
        w, dp, h = item_box(items[s["item"]])
        high = (P["seats"][key].get("stack_mm") or 0) / 1000  # with what stands on it at some moment of the batch
        fp, size = placed.get(s["module"]), mods[s["module"]].get("size_m")
        if fp and not all(inside((s["x"] + a * w / 2, s["y"] + b * dp / 2), fp, 1e-6) for a in (-1, 1) for b in (-1, 1)):
            bad.append(f"seat {key}: the item reaches out of the footprint of {s['module']}")
        elif size and (s["z"] < -1e-9 or s["z"] + max(h, high) > size[2] + 1e-9):
            bad.append(f"seat {key}: the item" + (" with what stands on it" if high > h else "")
                       + f" stands from {s['z']:g} to {s['z'] + max(h, high):g} m, out of the envelope of {s['module']}")
    if items or spots:
        add("fail" if bad else "pass", "; ".join(bad) if bad else
            f"{sum(t['on'] is None for t in spots.values())} seats in the modules and {sum(t['on'] is not None for t in spots.values())} on items, "
            f"for {len(items)} kinds of item; " + ("the seats are measured on the CADs of the existing device and not compared with the envelopes" if tw else
                                                   "every seat of a module lies inside its envelope with the whole item"), kind="geometry")
    # one batch, operation by operation
    if items or d.get("operations"):
        bare = [str(w.get("n")) for w in steps if mods[w["module"]]["kind"] != "manual" and not any(o.get("step") == w.get("n") for o in d.get("operations") or [])]
        add("fail" if P["problems"] or bare else "pass", "; ".join(P["problems"] + ([f"no operation says what happens in step {', '.join(bare)}"] if bare else []))
            or f"a batch is {P['samples']} of {d['batch']['item']}; {len(P['instances'])} items stand on seats when it starts; every step of a "
               f"module has its operations ({len(d.get('operations') or [])})", kind="process")
        wrong = [r for r in P["rows"] if r["status"] == "fail"]
        add("fail" if wrong else "unknown" if not P["rows"] else "pass",
            "; ".join(f"row {r['n']} ({r['operation']}" + (f", sample {r['sample']}" if r["sample"] else "") + f"): {r['reason']}" for r in wrong[:4])
            + (f"; and {len(wrong) - 4} more rows" if len(wrong) > 4 else "") if wrong else "the batch has no rows" if not P["rows"] else
            f"{len(P['rows'])} rows for {P['samples']} samples: every item stands on the seat its operation takes it from, and every seat it "
            "goes to is free and made for it", kind="process")
        late = [e for e in P["end"] if not e["ok"]]
        add("fail" if late else "unknown" if not P["end"] or wrong else "pass",
            "; ".join(f"{e['item']} ends on {e['at']}, not on {e['wanted']}" for e in late[:6]) + (f"; and {len(late) - 6} more" if len(late) > 6 else "")
            if late else "the batch does not say where the items must stand when it ends (batch.ends)" if not P["end"] else
            "not decided: rows above fail" if wrong else
            f"when the batch ends, {len(P['end'])} items stand where it says: "
            + ", ".join(f"{e['item']} on {seat_words(e['seat'])}" for e in d["batch"]["ends"]), kind="process", test="batch_end")
    d["process"] = P
    # cost and power
    priced = [m for m in d["modules"] if isinstance(m.get("cost"), dict) and not m["cost"].get("excluded")]
    unpriced = [m["id"] for m in d["modules"] if m["kind"] == "new" and not (isinstance(m.get("cost"), dict)
                and (m["cost"].get("excluded") or (num(m["cost"].get("low")) and num(m["cost"].get("high")))))]
    low = sum(m["cost"]["low"] for m in priced if num(m["cost"].get("low")))
    high = sum(m["cost"]["high"] for m in priced if num(m["cost"].get("high")))
    for r in numbered("budget"):
        lim = r.get("limit")
        if not num(lim):
            add("unknown", "the budget requirement has no numeric limit", r["id"], kind="sum", test="cost_sum", value=high)
        elif low > lim:
            add("fail", f"the low estimates already add up to {amt(low)}, over the limit {amt(lim)}", r["id"], kind="sum", test="cost_sum", value=high)
        elif unpriced:
            add("unknown", f"no cost range for {', '.join(unpriced)}; the others add up to {amt(low)}..{amt(high)} of {amt(lim)}", r["id"], kind="sum", test="cost_sum", value=high)
        elif high > lim:
            add("unknown", f"the estimates add up to {amt(low)}..{amt(high)}; the high end is over the limit {amt(lim)}", r["id"], kind="sum", test="cost_sum", value=high)
        else:
            add("pass", f"the estimates add up to {amt(low)}..{amt(high)}, limit {amt(lim)}", r["id"], kind="sum", test="cost_sum", value=high)
    powered = [m for m in d["modules"] if m["kind"] != "manual"]
    nopower = [m["id"] for m in powered if not num(m.get("power_w"))]
    total = sum(m["power_w"] for m in powered if num(m.get("power_w")))
    plan = d.get("power_plan") if isinstance(d.get("power_plan"), dict) else {}
    peak = plan["peak_w"] if num(plan.get("peak_w")) else total
    for r in numbered("power"):
        lim = r.get("limit")
        if not num(lim):
            add("unknown", "the power requirement has no numeric limit in watts", r["id"], kind="sum", test="power_peak", value=peak)
        elif nopower:
            add("unknown", f"no power_w for {', '.join(nopower)}; the others add up to {total:g} W of {lim:g} W", r["id"], kind="sum", test="power_peak", value=peak)
        elif peak > lim:
            add("fail", f"the peak is {peak:g} W, over the limit {lim:g} W", r["id"], kind="sum", test="power_peak", value=peak)
        else:
            add("pass", f"the peak is {peak:g} W of {lim:g} W" + (f" (all modules at once would be {total:g} W; "
                f"{plan.get('basis') or 'no basis given for the lower peak'})" if peak < total else ""), r["id"], kind="sum", test="power_peak", value=peak)
    R, plan = None, None
    if geo and PLAN:
        R = reach_tool()
        here = Path(folder) if folder else None
        lib = next((p for p in ((here / "reference" / "robots") if here else None, Path(__file__).resolve().parents[1] / "robots") if p and p.is_dir()), None)
        try:
            plan = R.plan_concept(d, geo, lib, here / "tools" / "reach_cache.json" if here and (here / "tools").is_dir() else None) if R and lib else None
        except Exception as e:  # noqa: BLE001 - the planner is an extra: the other checks still count
            plan, R = None, f"{type(e).__name__}: {e}"
        for x in (plan or {}).get("rows") or []:
            P["rows"][x["n"] - 1]["motion"] = {k: x.get(k) for k in ("status", "reason", "meets", "turn_deg")}
    for m in d["modules"]:
        a = m.get("asset")
        if not a or known is None:
            continue
        own = tools.get(a.get("gripper"))
        rb, g = known.get(a["robot"]), (own_entry(own) if own else known.get(a.get("gripper"))) if a.get("gripper") else None
        if not rb or rb.get("kind") == "gripper":
            add("fail", f"the robot {a['robot']} is not in reference/ROBOTS.md", None, m["id"])
            continue
        if rb.get("kind") == "mobile" or a.get("stops") is not None:
            add(*mobile_check(d, m, rb), None, m["id"], kind="geometry")
            continue
        if rb.get("kinematics") is False:
            add("fail", f"{m['id']} is {a['robot']} ({rb.get('name')}), which has no motion data: it would stand still in the simulation. Take one that "
                        f"moves (the nearest: {', '.join(alike(known, a['robot']))}), or ask the person for its URDF", None, m["id"])
        ride = (known.get(((mods.get(a["at"]["on"]) or {}).get("asset") or {}).get("robot")) or {}) if a["at"].get("on") else None
        if ride is not None and ride.get("kind") != "mobile":
            add("fail", f"{m['id']} stands on {a['at']['on']}, whose asset is no mobile robot of the list", None, m["id"], kind="geometry")
        if a.get("gripper") and (not g or g.get("kind") != "gripper"):
            add("fail", f"the gripper {a['gripper']} is not in reference/ROBOTS.md", None, m["id"])
            continue
        cup = g.get("name") if g and g.get("type") == "vacuum" else None
        if g:
            rb = {**rb, "tools": [{"name": g.get("name"), **{k: g.get(k) for k in ("opening_mm", "mass_kg", "grip_force_n", "room_mm")}}]}
        reach = (rb.get("reach_mm") or 0) / 1000
        name = rb.get("name") or a["robot"]
        mine = [g for g in geo if g["by"] == m["id"]]
        dist = {}
        for g in mine:
            b = g.get("base") or a["at"]
            for key, p in ((g["from_seat"], g["from"]), (g["to_seat"], g["to"])):
                dist[key] = max(dist.get(key, 0.0), math.dist((b["x"], b["y"], b.get("z") or 0), (p[0], p[1], p[2] + g["size_m"][-1])))
        if reach and dist:
            out_of = sorted(key for key, v in dist.items() if v > reach)
            add("fail" if out_of else "pass", f"{name} (reach {reach:g} m) from its base to the top of the item on each seat it "
                f"serves: {', '.join(f'{key} {v:.2f}' for key, v in sorted(dist.items()))} (m, straight line)"
                + (f"; out of reach: {', '.join(out_of)}" if out_of else ""), None, m["id"], kind="geometry")
            reached.append(out[-1])
            wide = {g["kind"]: grip_width(items[g["kind"]]) for g in mine}
            tool = next((x for x in rb.get("tools") or [] if isinstance(x.get("opening_mm"), list)), None)
            off = next((float(c["tool_part"].get("pad_offset_mm") or 0) for c in reversed(m.get("components") or [])
                        if isinstance(c.get("tool_part"), dict) and c["tool_part"].get("pad_offset_mm") is not None), 0.0)
            if tool and off:  # parts the design fixes to the tool move each pad face out by `pad_offset_mm` (flow/arm.py extend)
                tool = {**tool, "name": f"{tool.get('name')} with the design's tool parts", "opening_mm": [v + 2 * off for v in tool["opening_mm"]]}
            over = sorted(i for i, v in wide.items() if tool and not tool["opening_mm"][0] <= v <= tool["opening_mm"][1])
            add("pass" if cup else "unknown" if not tool else "fail" if over else "pass",
                f"{cup} holds {', '.join(sorted(wide))} from above with its vacuum cup. It has no fingers to check for opening or clearance" if cup else
                (f"the opening of {own_entry(own)['name']}, the gripper of {name}, is open" if own else f"the list names no gripper with its opening for {name}") if not tool else
                f"{tool.get('name')} opens {tool['opening_mm'][0]:g} to {tool['opening_mm'][1]:g} mm; it grips "
                + ", ".join(f"{i} at {v:g} mm" for i, v in sorted(wide.items())) + (f"; does not fit: {', '.join(over)}" if over else ""),
                None, m["id"], kind="geometry")
            grips = {}  # seat of a module -> how the arm holds the item there
            for g in mine:
                for key in (g["from_seat"], g["to_seat"]):
                    if spots[key]["on"] is None:
                        grips.setdefault(spots[key]["seat"], set()).add(g["grip"])
            for key, s in spots.items() if tool and tool.get("room_mm") else []:
                if s["on"] is not None or "top" not in grips.get(s["seat"], ()):
                    continue
                r, top, free = tool_room(tool, items[s["item"]]), s["z"] * 1000 + item_box(items[s["item"]])[2] * 1000, []
                part = items[s["item"]].get("grip_at") or {"at_mm": [0, 0], "along": "xy"}
                for axis in part["along"]:
                    def hit(o, zone, axis=axis, s=s, top=top, off=part["at_mm"]):
                        w, dp, h = (v * 1000 for v in item_box(items[o["item"]]))
                        dx, dy = abs((o["x"] - s["x"]) * 1000 - off[0]), abs((o["y"] - s["y"]) * 1000 - off[1])
                        along, across = (dx, dy) if axis == "x" else (dy, dx)
                        mine, other = (w, dp) if axis == "x" else (dp, w)
                        return (along < (zone[0] + mine) / 2 - 0.5 and across < (zone[1] + other) / 2 - 0.5
                                and o["z"] * 1000 < top + zone[3] and o["z"] * 1000 + h > top + zone[2])
                    seen = P["seats"].get(key, {}).get("together") if P["rows"] else None
                    if not any(hit(o, zone) for k2, o in spots.items() if k2 != key and o["on"] is None and (seen is None or k2 in seen)
                               and math.dist((o["x"], o["y"]), (s["x"], s["y"])) > 0.001 for zone in (r["fingers"], r["body"])):
                        free.append(axis)
                rooms[key] = {**r, "arm": m["id"], "closing": free, **({"at_mm": part["at_mm"]} if any(part["at_mm"]) else {})}
            for key, s in spots.items() if tool and tool.get("room_mm") else []:  # held from the side: where the gripper's body lies
                if s["on"] is None and "side" in grips.get(s["seat"], ()):
                    turns = sorted({(x["turn_deg"] + 180) % 360 for g in mine if g["grip"] == "side" and key in (g["from_seat"], g["to_seat"])
                                    for x in (plan or {}).get("rows") or [] if x["n"] == g["n"] and x["status"] == "pass" and x.get("turn_deg") is not None})
                    rooms.setdefault(key, {"tool": tool.get("name"), "arm": m["id"]})["side"] = {**side_room(tool, items[s["item"]]), "toward_deg": turns}
            if tool and tool.get("room_mm"):
                shut = sorted(k for k, r in rooms.items() if r["arm"] == m["id"] and "closing" in r and not r["closing"])
                add("fail" if shut else "pass", f"{tool.get('name')} around the item on each seat {name} takes from above, clear of the items on the "
                    "other seats: closing along " + "; ".join(f"{' or '.join(r['closing']) or 'neither x nor y'} at {k}" for k, r in sorted(rooms.items())
                                                              if r["arm"] == m["id"] and "closing" in r)
                    + (f"; no room for the gripper at: {', '.join(shut)}" if shut else ""), None, m["id"], kind="geometry")
            elif not cup:
                add("unknown", f"the list gives no outer size for the gripper of {name}: the room over its seats is not worked out", None, m["id"],
                    kind="geometry")
            got = {x["n"]: x for x in (plan or {}).get("rows") or []}
            ways = [(g, got.get(g["n"])) for g in mine]
            bad = [(g, x) for g, x in ways if x and x["status"] == "fail"]
            notes = ((f"; taken to have moved out of the way: {', '.join(plan['away'])}" if plan and plan["away"] else "")
                     + (f"; not looked at, no component is placed: {', '.join(plan['blind'])}" if plan and plan["blind"] else "")
                     + "; the arm against itself is not checked")
            add("unknown" if plan is None or any(x is None or x["status"] == "unknown" for _, x in ways) else "fail" if bad else "pass",
                (f"the ways of {name} are not planned here: " + (R if isinstance(R, str) else "reach.py with numpy and scipy, and the arm's "
                 "kinematics and link boxes in reference/robots, are needed")) if plan is None else
                next((x["reason"] for _, x in ways if x and x["status"] == "unknown"), None) if any(x is None or x["status"] == "unknown" for _, x in ways) else
                "; ".join(f"row {g['n']} ({g['item']} from {g['from_seat']} to {g['to_seat']}): {x['reason']}" for g, x in bad[:4])
                + (f"; and {len(bad) - 4} more rows" if len(bad) > 4 else "") + notes if bad else
                f"{len(ways)} ways of {name} with its gripper and the item, planned from seat to seat through the placed components "
                f"taken as boxes and past the items on their seats, meet nothing" + notes, None, m["id"], kind="motion")
            idle = unfreed(d, [(P["rows"][g["n"] - 1]["operation"], x) for g, x in ways])
            if any((x or {}).get("away") for _, x in ways):
                add("fail" if idle else "pass", "; ".join(
                    f"{who} stands over or beside a seat {name} serves and is taken to have moved out of the way in {', '.join(dict.fromkeys(ops))}, but no "
                    f"operation of {mid_} moves it ({mo or 'it names no motion'}): the process lacks the operation of {mid_} that frees the seat before "
                    "the arm comes and the one that closes it again (an `act` of that module with the motion), or the part must stand clear"
                    for (who, mid_, mo), ops in sorted(idle.items(), key=str)) if idle else
                    f"every part taken to have moved out of the way of {name} is moved by an operation of its own module, or carries the seat", None, m["id"],
                    kind="process")
            continue
        served = sorted({x for k in d["links"] if k.get("by") == m["id"] for x in (k["from"], k["to"]) if x != m["id"] and x in placed})
        if not reach or not served:
            add("unknown", f"{name}: " + ("the list gives no reach" if not reach else "it carries no link between placed modules"), None, m["id"],
                kind="geometry")
            reached.append(out[-1])
            continue
        dist = {x: far((a["at"]["x"], a["at"]["y"]), placed[x]) for x in served}
        out_of = [x for x in served if dist[x][0] > reach]
        partly = [x for x in served if dist[x][0] <= reach < dist[x][1]]
        text = ", ".join(f"{x} {dist[x][0]:.2f} to its nearest point, {dist[x][1]:.2f} to its centre" for x in served)
        add("fail" if out_of else "unknown" if partly else "pass",
            f"{name} (reach {reach:g} m) from its base: {text} (m, horizontal; heights and the "
            f"direction of the gripper are not checked)" + (f"; out of reach: {', '.join(out_of)}" if out_of else "")
            + (f"; only partly within reach: {', '.join(partly)}" if partly and not out_of else ""), None, m["id"], kind="geometry")
        reached.append(out[-1])
    for r in group("safety"):
        who = [m for m in d["modules"] if r["id"] in (m.get("requirements") or [])]
        if not who:
            add("fail" if r["level"] == "must" else "unknown", "no module takes up this constraint", r["id"])
        elif not all(m.get("safety") for m in who):
            add("unknown", f"taken up by {', '.join(m['id'] for m in who)}, but "
                           f"{', '.join(m['id'] for m in who if not m.get('safety'))} does not say how", r["id"])
        else:
            add("pass", f"taken up by {', '.join(m['id'] for m in who)} (stated, not verified)", r["id"])
    for m in d["modules"]:
        if not m.get("needs_cad") or tw:
            continue
        gaps = [f for f in TEXT_FIELDS if not str(m.get(f) or "").strip() and not (m["id"] in tools and f.endswith("_state"))] + [f for f in LIST_FIELDS if not m.get(f)]
        gaps += ["size_m"] if not m.get("size_m") else []
        add("fail" if gaps else "pass", f"the description lacks {', '.join(gaps)}" if gaps else
            "the description has what the CAD stage reads", None, m["id"])
    for t in tools.values():
        on, gap, tl = [m["id"] for m in d["modules"] if isinstance(m.get("asset"), dict) and m["asset"].get("gripper") == t["id"]], tool_open(t), t["tool"]
        add("fail" if not on else "unknown" if gap else "pass",
            f"{t['id']} is a gripper of the person's own, but no arm carries it (asset.gripper)" if not on else
            f"{t['id']}, the person's own gripper, rides on the flange of {', '.join(on)}; "
            + ("its CAD is the person's URDF" if tl.get("urdf") else "the CAD stage takes the person's STEP" if tl.get("step") else "the CAD stage draws it from the description")
            + (f"; not given: {', '.join(gap)}: the system stage measures {'it' if len(gap) == 1 else 'them'} on the gripper's model" if gap else
               f"; it grips with a vacuum cup {tl['grasp_mm']:g} mm from its mounting face" if tl.get("suction") else
               f"; it opens {tl['opening_mm'][0]:g} to {tl['opening_mm'][1]:g} mm, grasps {tl['grasp_mm']:g} mm from its mounting face and closes with {tl['closes']}"),
            None, t["id"])
    ev = {e["id"]: e for e in d.get("evidence") or []}
    for m in d["modules"]:
        m["role"] = role(d, m)
        m["static"] = bool(m.get("needs_cad")) and not m.get("motions")
        if m["role"] != "process" or m["kind"] == "manual" or tw:
            continue
        me, eq = m.get("method") or {}, m.get("equipment") or {}
        rows = [*(me.get("conditions") or []), *(me.get("quality") or [])]
        bare = [r["name"] for r in rows if r["basis"] == "source" and not r.get("evidence")]
        thin = [r["name"] for r in rows if r["basis"] == "source" and r.get("evidence") and all(ev[i]["read"] == "abstract" for i in r["evidence"])]
        count = {b: sum(r["basis"] == b for r in rows) for b in BASES}
        add("unknown" if not rows else "fail" if bare else "unknown" if thin else "pass",
            "no method: the conditions the task needs and where they come from are not stated" if not rows else
            f"method: {len(me.get('conditions') or [])} conditions and {len(me.get('quality') or [])} quality targets; {count['source']} from a "
            f"source, {count['estimate']} estimated, {count['open']} to be confirmed"
            + (f"; called a source without evidence: {', '.join(bare)}" if bare else "")
            + (f"; only the abstract was read for: {', '.join(thin)} (read the method section before the value is used)" if thin else ""),
            None, m["id"])
        named = eq.get("maker") and eq.get("model") and eq.get("evidence")
        add("unknown" if not eq else "fail" if eq["mode"] != "custom" and not named else "unknown" if not eq.get("why") else "pass",
            "no equipment: which device does the task, or that it is built here, is not stated" if not eq else
            f"equipment ({eq['mode']}): " + (f"{eq.get('maker') or '?'} {eq.get('model') or '?'}" if eq["mode"] != "custom" else "built here on a known principle")
            + ("; a bought device needs maker, model and evidence" if eq["mode"] != "custom" and not named else "")
            + ("" if eq.get("why") else "; why it suits the conditions is not stated")
            + (f"; added to run it without a person: {', '.join(eq['automation'])}" if eq.get("automation") else ""), None, m["id"])
        sel, alt = m.get("selection") or {}, m.get("alternatives") or []
        mine = [ways[i] for i in m.get("realizes") or [] if i in ways]
        add("pass" if mine else "unknown" if not sel or (not sel.get("given") and not alt) else "pass",
            "its way of working is chosen in the chart of candidates: " + "; ".join(
                f"{c['id']} ({c['name']}) of {len(f['candidates'])} for {f['id']}" for f, c in mine) if mine else
            "how this way of doing the task was chosen is not stated (selection)" if not sel else
            f"the request fixes the way: {sel['why']}" if sel.get("given") else
            "no other way of doing the task is named (alternatives): the choice cannot be followed" if not alt else
            f"chosen over {len(alt)} other ways ({'; '.join(str(x['what']) for x in alt[:4])}) on {', '.join(map(str, sel['criteria']))}: {sel['why']}",
            None, m["id"])
        fit = eq.get("fit") or []
        lack = [r["name"] for r in me.get("conditions") or [] if r["name"] not in {x["for"] for x in fit}]
        soft = [x for x in fit if x["basis"] == "open" or not str(x.get("gives") or "").strip() or (x["basis"] == "source" and not x.get("evidence"))]
        if eq:
            add("unknown" if not fit or lack or soft else "pass",
                "nothing shows that the device gives what the task needs (equipment.fit has no rows)" if not fit else
                f"{len(fit)} rows set what the task needs against what the device gives"
                + (f"; no row for the conditions: {', '.join(lack)}" if lack else "")
                + (f"; not shown (open, no value, or called a source without evidence): {', '.join(x['for'] for x in soft)}" if soft else ""), None, m["id"])
        for x in soft:
            if x["for"] in {r["id"] for r in reqs}:
                add("unknown", f"the device of {m['id']} is not shown to meet it: needs {x['needs']}, gives {x.get('gives') or 'not stated'} [{x['basis']}]",
                    x["for"], m["id"])
    for m in d["modules"]:
        fp, size, bad = placed.get(m["id"]), m.get("size_m"), []
        shown = [c for c in m.get("components") or [] if c.get("size_mm") and c.get("at")]
        for c in shown if fp and size else []:
            poses = [("", c, c["at"])] + ([(" at the end of its motion", c, c["end"])] if c.get("end") else []) \
                + ([(" over its motion", {"shape": "box", "size_mm": c["sweep"]["size_mm"]}, c["sweep"]["at"])] if c.get("sweep") else [])
            for words, body, at in poses:
                box, z0, z1 = part_box(body, at)
                if not within(box, fp) or z0 < -1e-9 or z1 > size[2] + 1e-9:
                    bad.append(f"{c.get('name')}{words}")
        moving = {c.get("motion") for c in shown if c.get("motion") and (c.get("end") or c.get("sweep"))}
        loose = [mo.get("name") for mo in m.get("motions") or [] if mo["type"] in ("prismatic", "revolute") and mo.get("name") not in moving]
        if m.get("needs_cad") and not m.get("asset") and not tw and m["id"] not in tools:
            add("fail" if bad else "unknown" if not shown or loose else "pass",
                "no component is placed: the layout inside the module is not shown" if not shown else
                f"{len(shown)} placed components" + (f"; out of the envelope: {', '.join(bad)}" if bad else " stay inside the envelope")
                + (f"; no component shows where this motion ends: {', '.join(loose)}" if loose else
                   f", also at the end of {len(moving)} motions" if moving else ""), None, m["id"], kind="geometry")
    # power and control parts in one shared cabinet; every powered new module connected
    wires = d.get("connections") or []
    cabinets = [m["id"] for m in d["modules"] if m["role"] == "utility" and any(c.get("control") for c in m.get("components") or [])]
    spread = [f"{m['id']} {c.get('name')}" for m in d["modules"] if m["id"] not in cabinets[:1] for c in m.get("components") or []
              if c.get("control") and c.get("source") != "existing" and not c.get("why_here")]
    powered_new = [m["id"] for m in d["modules"] if m["kind"] == "new" and m["role"] != "utility" and num(m.get("power_w")) and m["power_w"] > 0]
    fed = {w[k]["module"] for w in wires if w["kind"] == "power" for k in ("from", "to")}
    unfed = [i for i in powered_new if i not in fed]
    if powered_new and not tw:
        add("fail" if spread else "unknown" if not cabinets or unfed else "pass",
            (f"power and control parts stand outside the shared cabinet without a reason: {', '.join(spread)}" if spread else
             "no shared cabinet: no module of role utility holds the power and control parts" if not cabinets else
             f"power and control parts stand in {cabinets[0]}")
            + (f"; no power connection for {', '.join(unfed)}" if unfed else f"; {len(wires)} connections reach every powered new module" if cabinets else ""))
    if not tw and not d.get("safeguards"):
        add("unknown", "the design does not say how a person stops it, what guards what moves, and how the mains are handled (`safeguards`)")
    elif not tw:
        for kind, what in SAFEGUARDS.items():
            told = [g for g in d.get("safeguards") or [] if g["kind"] == kind]
            bare = [g for g in told if g["state"] == "designed" and not (g.get("components") or g.get("connections"))]
            if not told or bare or any(g["state"] == "open" for g in told):
                add("unknown", f"{what}: " + ("the design does not say" if not told else "called designed, but no component or connection of the design does it" if bare
                                              else "; ".join(g["text"] for g in told if g["state"] == "open")))
            else:
                add("pass", f"{what}: {'; '.join(g['text'] for g in told)} (stated, not verified)")
    # a component the module's robot asset already contains
    for m in d["modules"]:
        a, comps = m.get("asset"), m.get("components") or []
        found = []
        for c in comps:
            if c.get("provided_by"):
                c["provided_by"]["verified"], why = provided(c["provided_by"], a, folder)
                found.append((c["provided_by"]["verified"], f"{c.get('id') or c.get('name')} {c.get('name') if c.get('id') else ''}".strip() + f": {why}"))
        loose = [c.get("id") or str(c.get("name")) for c in comps if a and c.get("source") == "existing" and not c.get("provided_by")]
        if found or loose:
            add("fail" if not all(ok for ok, _ in found) else "unknown" if loose else "pass",
                "; ".join(t for _, t in found)
                + ("; " if found and loose else "")
                + (f"components that are already there and not linked to the asset {a['robot']}: {', '.join(loose)} (one the asset contains names "
                   "it in provided_by; it is then not drawn and the CAD check does not miss it)" if loose else ""), None, m["id"])
    # a component whose shape the person gave
    for m in d["modules"]:
        said, bad = [], []
        for c in m.get("components") or []:
            if c.get("given"):
                box = given_box(folder, c["given"])
                c["given"].pop("box_mm", None)
                c["given"].update({"box_mm": box} if isinstance(box, list) else {})
                (said if isinstance(box, list) else bad).append(f"{c.get('id')} {c.get('name')}" + ("" if isinstance(box, list) else f": {box}"))
        if said or bad:
            add("fail" if bad else "pass", "; ".join(bad) if bad else f"the CAD takes the shape of {', '.join(said)} from the file the person gave", None, m["id"])
    # repeats and the times the design states
    full = walk(d, {x["id"]: x["max"] for x in P["loops"]}) if P["loops"] else P
    for x in P["loops"]:
        late = [r for r in full["rows"] if r.get("loop") == x["id"] and r["status"] == "fail" and r["round"] > x["played"]]
        add("fail" if late else "pass", f"repeat {x['id']}: {', '.join(x['operations'])} " + ("is" if len(x["operations"]) == 1 else "are")
            + f" done again until \"{x['until']}\" ({x['decided_by']} decides), at most {x['max']} rounds, {x['expect']} expected in a normal batch; "
            + (f"round {late[0]['round']} cannot be carried out as the round before leaves things: row {late[0]['n']} ({late[0]['operation']}): "
               f"{late[0]['reason']}" if late else "every round up to the last starts from where the round before ended"), kind="process")
    of_step = {w.get("n"): w.get("requirement") for w in steps}
    for r in group("workflow"):
        mine = [x for x in full["rows"] if of_step.get(x.get("step")) == r["id"]]
        wrong = [x for x in mine if x["status"] == "fail"]
        if mine:
            add("fail" if wrong else "pass",
                f"{len(wrong)} of the {len(mine)} rows of its steps cannot be carried out: row {wrong[0]['n']} ({wrong[0]['operation']}): {wrong[0]['reason']}"
                if wrong else f"{len(mine)} rows of one batch carry out its steps{', every repeat played to its limit' if d.get('repeats') else ''}: every item stands on the seat its "
                "operation takes it from, and every seat it goes to is free and made for it", r["id"], kind="process", test="batch")

    def took(rows):
        return round(sum((r.get("seconds") or 0) + (r.get("wait_s") or 0) for r in rows), 3)
    timed = [o["id"] for o in d.get("operations") or [] if num(o.get("seconds")) or num(o.get("wait_s"))]
    if timed:
        add("pass", f"{len(timed)} of {len(d['operations'])} operations state a time ({', '.join(timed[:8])}{', ...' if len(timed) > 8 else ''}): one normal "
            f"batch states {took(P['rows']):g} s of fixed durations and waits" + (f", {took(full['rows']):g} s with every repeat at its limit" if P["loops"] else "")
            + "; the moves themselves are not timed here", kind="sum")
    if tw:
        plan_checks(d, folder, add)
        if d.get("status") == "questions" and d.get("questions"):
            d["plan"]["open"] = [*(d["plan"].get("open") or []), *(f"{q.get('id')}: {q.get('text')}" for q in d["questions"])]
            d["questions"] = []
            add("unknown", "the plan asked questions; a plan of an existing device does not stop for them: they are kept as open points "
                "(plan.open), what rests on them is assumed, and the person corrects the model after the simulation")
    d["checks"] = out
    if layout:  # the four questions the person confirms the layout on
        four = {"placed": [{"status": s, "reason": r} for s, r, _ in placed_rows], "reach": reached,
                "overlap": [c for c in out if c.get("test") == "space"][:1], "paths": [c for c in out if c["kind"] == "motion"]}
        d["layout"] = {"rows": [{"key": k, "status": w, "reason": "; ".join(c["reason"] for c in rows if c["status"] == w)}
                                for k, rows in four.items() if rows for w in [worst([c["status"] for c in rows])]]}
    budget = next((r for r in group("budget") if num(r.get("limit"))), {})
    d["totals"] = {"cost": {"low": low, "high": high, "unpriced": unpriced, "limit": budget.get("limit"), "unit": budget.get("unit")},
                   "power_w": total, "peak_w": peak,
                   "power_limit_w": next((r["limit"] for r in group("power") if num(r.get("limit"))), None),
                   "time_s": {"stated": took(P["rows"]), "worst": took(full["rows"])}}
    if d.get("status") == "questions" and d.get("questions"):
        return d
    d["status"] = "complete" if all(c["status"] == "pass" for c in out) else "conditional"
    return d


def module_joints(folder) -> dict:
    try:
        doc = json.loads((Path(folder) / "reference" / "modules.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    return {m["id"]: {j["name"]: j for j in (m.get("model") or {}).get("joints") or [] if j.get("type") not in (None, "fixed") and not j.get("mimic")}
            for m in doc.get("modules") or [] if isinstance(m, dict) and (m.get("model") or {}).get("joints") is not None}


def plan_checks(d: dict, folder, add) -> None:
    p, ops = d["plan"], d.get("operations") or []
    add("pass", f"a plan of an existing device from {', '.join(p['sources'])}; {len(p.get('assumptions') or [])} assumptions"
        + (f", {len(p['open'])} open points" if p.get("open") else "") + "; nothing is designed, the motions reproduce the evidence")
    kinds = {o["id"]: sorted({e.get("kind") for e in o.get("evidence") or [] if isinstance(e, dict)}) for o in ops}
    none = [i for i, k in kinds.items() if not k]
    assumed = [i for i, k in kinds.items() if k == ["assumption"]]
    count = {k: sum(k in v for v in kinds.values()) for k in EVIDENCE}
    add("fail" if none else "unknown" if assumed else "pass",
        f"no evidence for {', '.join(none)}: every operation says what it was planned from (a second of the video, a sentence of the "
        "description, a photo, the CAD, or an assumption stated as such)" if none else
        f"{len(assumed)} of {len(ops)} operations rest on an assumption only ({', '.join(assumed[:8])}{', ...' if len(assumed) > 8 else ''}): "
        "to be confirmed by the person or corrected after the simulation" if assumed else
        f"{len(ops)} operations with evidence: " + ", ".join(f"{n} from the {k}" if k != "assumption" else f"{n} with an assumption"
                                                             for k, n in count.items() if n), kind="record")
    known = module_joints(folder)
    for m in d["modules"]:
        own = {o["id"] for o in ops if m["id"] in (o.get("module"), o.get("by"))}
        acts = [o["id"] for o in ops if o.get("kind") == "act" and o.get("module") == m["id"]]
        steps = m.get("steps") or []
        if not steps:
            if acts and m.get("needs_cad") and m.get("motions"):
                add("unknown", f"no motion steps are planned for {m['id']}: its model keeps the sequence it has, and {', '.join(acts[:6])} "
                    f"{'is' if len(acts) == 1 else 'are'} not shown by this plan", None, m["id"])
            continue
        wrong = [f"step {k}: {s['operation']} is not an operation of {m['id']}" for k, s in enumerate(steps) if s.get("operation") not in own]
        joints = known.get(m["id"])
        for k, s in enumerate(steps) if joints is not None else []:
            j = joints.get(s["joint"])
            if j is None:
                wrong.append(f"step {k}: the model of {m['id']} has no moving joint {s['joint']} (it has: {', '.join(sorted(joints)) or 'none'})")
            elif None not in (j.get("lower"), j.get("upper")) and not j["lower"] - 1e-9 <= s["to"] <= j["upper"] + 1e-9:
                wrong.append(f"step {k}: {s['joint']} to {s['to']:g} lies outside its limits [{j['lower']:g}, {j['upper']:g}]")
        guessed = sum(1 for s in steps if sorted({e.get("kind") for e in s.get("evidence") or [] if isinstance(e, dict)}) in ([], ["assumption"]))
        missing = sorted(set(acts) - {s["operation"] for s in steps})
        add("fail" if wrong else "pass", "; ".join(wrong[:6]) + (f"; and {len(wrong) - 6} more" if len(wrong) > 6 else "") if wrong else
            f"{len(steps)} motion steps for {len({s['operation'] for s in steps})} operations"
            + (", the joints and targets fit the model" if joints is not None else ", the model is not there yet: the joint names are checked when it is")
            + (f"; {guessed} steps rest on an assumption or name no evidence" if guessed else ""), None, m["id"], kind="record")
        if missing:
            add("unknown", f"no step of {m['id']} carries out {', '.join(missing)}: the replay shows nothing for {'it' if len(missing) == 1 else 'them'}",
                None, m["id"])


def lines(items, mark="- ") -> str:
    return "\n".join(f"{mark}{x}" for x in items) if items else f"{mark}none"


def notes(m: dict) -> list[dict]:
    """The safety notes of a module with the ids the CAD record answers them by: [{id, text}]."""
    return [{"id": f"{m['id']}-N{k}", "text": str(x)} for k, x in enumerate(m.get("safety") or [], 1)]


def shown(r: dict) -> str:
    """How a requirement is shown to be met, in words."""
    v = r.get("verify") or {}
    return (f"{v['by']} at {v['at']}" + (f" ({', '.join(v['checks'])})" if v.get("checks") else "")
            + (f"; not covered: {'; '.join(v['uncovered'])}" if v.get("uncovered") else "")) if v else "not stated"


def digest(x) -> str:
    return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]


def req_hash(r: dict) -> str:
    """What a verification result of a requirement was made against: its statement, its limit and its plan."""
    return digest({k: r.get(k) for k in JUDGED})


def need_hash(q: dict) -> str:
    """What a result for a thing a module needs was made against."""
    return digest({k: q.get(k) for k in DERIVED})


def placing(d: dict) -> float:
    """How far off an item may be when it is put into a place (mm): what the design states, else PLACING_MM."""
    v = (d.get("clearances") or {}).get("placing_mm")
    return float(v) if num(v) and v > 0 else PLACING_MM


def crit_hash(r: dict) -> str:
    """What counts as met for a requirement: its statement, its limit and its acceptance criterion, without the plan."""
    return digest({k: r.get(k) for k in ("text", "level", "limit", "unit", "accept", "binding")})


def bind(d: dict) -> None:
    def rows(x):
        return [r for r in x if isinstance(r, dict)] if isinstance(x, list) else []
    for r in [*rows(d.get("requirements")), *(q for m in rows(d.get("modules")) for q in rows(m.get("requires")))]:
        if isinstance(r.get("verify"), dict) and not r["verify"].get("for"):
            r["verify"]["for"] = crit_hash(r)


def core_hash(d: dict) -> str:
    made = ("checks", "totals", "rooms", "process", "layout", "status", "questions", "requirements", "morph", "functions", "combinations")
    return digest({**{k: v for k, v in d.items() if k not in made},
                   **({"functions": chart_core(d), "combinations": [{k: v for k, v in x.items() if k != "state"} for x in d.get("combinations") or []]}
                      if d.get("functions") else {}),
                   "requirements": [{k: r.get(k) for k in ("id", "text", "group", "level", "limit", "unit")} for r in d.get("requirements") or []]})


def stamp(d: dict, old: dict | None, by: str, when: str) -> list[str]:
    was = {r.get("id"): r for r in (old or {}).get("requirements") or []}
    was |= {q.get("id"): q for m in (old or {}).get("modules") or [] for q in m.get("requires") or [] if isinstance(q, dict)}
    out = []
    for r, keys in [(r, RECORD) for r in d.get("requirements") or []] + [(q, DERIVED) for m in d.get("modules") or [] for q in m.get("requires") or []
                                                                         if isinstance(q, dict)]:
        o = was.get(r.get("id"))
        diff = [k for k in keys if (o or {}).get(k) != r.get(k)]
        if o is None or not o.get("rev"):
            r["rev"], r["history"] = 1, [{"rev": 1, "time": when, "by": by, "change": "written"}]
        elif diff:
            r["rev"], r["history"] = o["rev"] + 1, [*(o.get("history") or []), {"rev": o["rev"] + 1, "time": when, "by": by, "change": "changed: " + ", ".join(diff)}]
            out.append(r["id"])
        else:
            r["rev"], r["history"] = o["rev"], o.get("history") or []
    return out


def chosen(d: dict, m: dict) -> list[dict]:
    """The candidates of the chart that a module carries out, as stage 2 gets them: [{id, function, text, name, principle, conditions}]."""
    of = {c["id"]: (f, c) for f in d.get("functions") or [] for c in f.get("candidates") or []}
    return [{"id": i, "function": of[i][0]["id"], "text": of[i][0]["text"], "name": of[i][1]["name"], "principle": of[i][1]["principle"],
             "conditions": of[i][1].get("conditions") or []} for i in m.get("realizes") or [] if i in of]


def morph_page(d: dict) -> list[str]:
    """The chart of candidates, the combinations and the selection, as sections of system.md."""
    M, sel, combos = d.get("morph") or {}, d.get("selection") or {}, d.get("combinations") or []
    live = [k for k in combos if (k.get("state") or {}).get("status") != "infeasible"]
    out = ["## Functions and candidates", "",
           "What must happen to the items, and for each the ways that were looked at before anything was designed. stands: kept = nothing "
           "speaks against it; open = something about it is not decided; needs_person = it would change the request; dropped = it does not "
           "meet a must requirement.", "",
           table(["function", "from", "candidate", "principle", "applies when", "rests on", "sources", "stands", "why"],
                 [[f"{f['id']} {f['text']}" + (f" (the request fixes the way: {f['given']})" if f.get("given") else ""), ", ".join(f["requirements"]),
                   f"{c['id']} {c['name']}", c["principle"], "; ".join(map(str, c.get("conditions") or [])), ", ".join(c.get("unknowns") or []),
                   ", ".join(c.get("evidence") or []), (c.get("screen") or {}).get("status"), "; ".join((c.get("screen") or {}).get("why") or [])]
                  for f in d["functions"] for c in f["candidates"]]), "",
           lines([f"{c['id']} against {x['requirement']}: {x['status']} [{x['basis']}]{cites(x)}. {x['why']}"
                  for f in d["functions"] for c in f["candidates"] for x in c.get("meets") or []]), ""]
    if combos:
        out += ["## Combinations", "",
                f"{M.get('examined')} combinations were examined (the candidates that stand allow {M.get('possible')}), each on the "
                "requirements no single function carries, the order of the steps, the hand-over of the items, the interfaces and what is "
                "shared. A finding without grounds stays open; it is not counted as met.", "",
                *([f"The centre takes for every function the candidate that stands with the fewest open points: {', '.join(M['centre'].values())}. "
                   "Picks each combination changes of it: " + ", ".join(f"{i} {n}" for i, n in (M.get("differs") or {}).items()) + ".", ""]
                  if M.get("centre") else []),
                table(["id", "name", "takes", "state", "found", "verdict", "why"],
                      [[k["id"], k.get("name"), ", ".join(dict.fromkeys(k["picks"].values())), (k.get("state") or {}).get("status"),
                        "; ".join(f"{x['on']}: {x['status']} ({x['why']})" for x in k.get("checks") or [])
                        or "; ".join((k.get("state") or {}).get("why") or []), k.get("verdict"), k.get("why")] for k in combos]), ""]
    if sel:
        out += ["## Selection", "",
                f"Recommended: {sel.get('recommended') or 'nothing yet'}. {sel.get('why') or ''} It is the one preferred among the combinations "
                "examined here, on the criteria below; nothing says that it is the best possible.", "",
                table(["criterion", "from", *[k["id"] for k in live]],
                      [[c["name"], ", ".join(c.get("from") or []) or c.get("why"),
                        *[next((f"{x['says']} [{x['basis']}]{cites(x)}" for x in k.get("compare") or [] if x["criterion"] == c["id"]), "not compared")
                          for k in live]] for c in sel.get("criteria") or []]), "",
                *(["What would change the recommendation", "",
                   lines([(f"{x['unknown']}: " if x.get("unknown") else "") + f"if {x['if']}: "
                          + (f"turn to {x['then']}" if x.get("then") else "look at the recommendation again") for x in sel["depends_on"]]), ""]
                  if sel.get("depends_on") else []),
                *(["Left to confirm", "", lines([f"{x['kind']}{' ' + x['id'] if x.get('id') else ''}: {x['text']}" for x in M["remaining"]]), ""]
                  if M.get("remaining") else []),
                *([f"Order of the work: {M['procedure']['why']}.", ""] if M.get("procedure") else [])]
    return out


def open_text(u: dict) -> str:
    return (f"{u['id']}: {u['what']}; needed for {u['needed_for']}; " + (f"taken as {u['assumed']} for now" if u.get("assumed") else "no value is assumed")
            + f"; {u['decided_by']} decides" + ("; a device choice or a main dimension hangs on it" if u.get("critical") else ""))


def description(d: dict, m: dict) -> str:
    """The text one module is designed from in stage 2."""
    mid = m["id"]
    ins = [k for k in d["links"] if k["to"] == mid]
    outs = [k for k in d["links"] if k["from"] == mid]
    carries = [k for k in d["links"] if k.get("by") == mid]
    names = {x["id"]: x.get("title") or x["name"] for x in d["modules"]}
    items, mine = {x["id"]: x for x in d.get("items") or []}, {k: v for k, v in seats(d).items() if v["module"] == mid}

    rows = [r for r in (d.get("process") or {}).get("rows") or [] if mid in (r["module"], r["by"], r["from_module"], r["to_module"])]
    tall = {k: v for k, v in ((d.get("process") or {}).get("seats") or {}).items() if v.get("stack_mm")}
    gap, fit = (d.get("clearances") or {}).get("passing_mm"), placing(d)
    here = items_at(d, mid)
    rooms = {k: r for k, r in (d.get("rooms") or {}).items() if k in mine}
    served, own_way = reaches(d, mid), {x["id"]: not x.get("asset") for x in d["modules"]}
    into = {k: x["id"] for x in d["modules"] if x["id"] != mid for k in reaches(d, x["id"]) if k in mine}

    def side(k, r):
        t = r["side"]
        return (f"seat {k}: the arm of {r['arm']} ({r['tool']}) {'also ' if 'closing' in r else ''}holds the item from the side, {t['below_top']:g} mm "
                "below its top: the gripper "
                "lies level with its fingers on both sides of the item and its body beside it, "
                + (f"toward {' or '.join(f'{a:g}' for a in t['toward_deg'])} deg from +x of the space (counter-clockwise seen from above)"
                   if t["toward_deg"] else "on a side the concept could not fix (keep one side free and say which)")
                + f". It comes straight down like that and leaves straight up. Keep free on that side: {t['wide']:g} mm wide across that "
                f"direction, from {t['past']:g} mm past the item's axis to {t['back']:g} mm on the body's side, from {t['low']:g} mm below the "
                "grasp line upward, with nothing over it.")
    held = ["Items and their seats",
            lines([item_text(items[i], item_drawing(items[i]) and f"`input/given/{i}.step` (what holds the item is shaped after it; the item is no part of the CAD)")
                   + "".join(f"; it carries seat {t['id']}" + (f" ({t['name']})" if t.get("name") else "") + f" for one {t['item']}, "
                                                 f"whose bottom centre is {t['at_mm'][0]:g}, {t['at_mm'][1]:g}, {t['at_mm'][2]:g} mm from the centre of its own "
                                                 "bottom" + (", there when a batch starts" if t.get("filled") else "") for t in items[i].get("seats") or [])
                   for i in here]),
            lines([f"seat {k}" + (f" ({v['name']})" if v.get("name") else "") + f": one {v['item']} stands upright with the centre of "
                   f"its bottom at x {v['x'] * 1000:g} mm, y {v['y'] * 1000:g} mm, z {v['z'] * 1000:g} mm in the space"
                   + (", there when a batch starts" if v["filled"] else "")
                   + (f"; at some moment of the batch {' and '.join(sorted({r['item'] for r in tall[k]['riders']}))} stands on it: together they "
                      f"are {tall[k]['stack_mm']:g} mm high, and that whole height is the item's room" if k in tall else "") for k, v in mine.items()]),
            *([lines([f"seat {k} of {v['module']}" + (f" ({v['name']})" if v.get("name") else "") + f": this module goes there with {', '.join(served[k])}; one "
                      f"{v['item']} stands upright with the centre of its bottom at x {v['x'] * 1000:g} mm, y {v['y'] * 1000:g} mm, z {v['z'] * 1000:g} mm in the space"
                      for k, v in seats(d).items() if k in served])] if served else []),
            *([f"The mechanism of {' and '.join(sorted(set(into.values())))} takes and sets the items on {', '.join(into)}: keep the room "
               "over these seats, and beside the item for its gripper, free."] if into else []),
            "The items are not drawn: the system stage sets them on these seats. The CAD carries each item at its seat and "
            "leaves its volume, and the room the requirements name above and around it, free.",
            *([f"Clearance: a moving part that passes an item it does not hold, or what stands on that item, stays at least {gap:g} mm from "
               "it. Set the travel heights and the shapes of the moving bodies accordingly, and count an item with what stands on it."]
              if num(gap) and mine else []),
            *([f"Placing allowance: an item is put into its place up to {fit:g} mm off. A place leaves the item that much room on every "
               "side and has a lead-in at its mouth; jaws and clamps open that much wider than the item on each side. Where an operation "
               "needs the item more exactly, a part that moves centres or clamps it."] if mine and "placing_mm" in (d.get("clearances") or {}) else []),
            *([lines([f"seat {k}: the arm of {r['arm']} ({r['tool']}) sets the item down and takes it straight from above, its fingers "
                      f"closing along {' or '.join(r['closing']) or 'x or y'} of the space" + (" (either way: the CAD keeps one free and says which)"
                                                                                                if len(r["closing"]) != 1 else "")
                      + ". Keep free, centred " + ("{:g}, {:g} mm (x, y of the space) from the item's axis".format(*r["at_mm"]) if r.get("at_mm") else "on the item's axis")
                      + f": {room_text(r)}. The gripper comes straight down, so nothing may stand "
                      "over these rooms either; a lid, a door or a cover over the seat must move clear of them."
                      for k, r in rooms.items() if "closing" in r] + [side(k, r) for k, r in rooms.items() if r.get("side")])] if rooms else []),
            ""] if mine or here else []
    ops = {o["id"]: o for o in d.get("operations") or []}
    per = {w.get("n"): w.get("per") for w in d["workflow"]}
    loop = {i: x for x in d.get("repeats") or [] for i in x["operations"]}
    joined = shared(d.get("operations") or [])

    def said(o):
        a, what = o.get("at") or {}, f"one {o.get('item')}"
        who = "this module, with its own mechanism" if o.get("by") == mid else "the operator" if o.get("by") == "operator" else \
            f"the {'mechanism' if own_way.get(o.get('by')) else 'arm'} of {o.get('by')}"
        how = " (" + ", then ".join(o["motions"]) + ")" if o.get("motions") else ""
        grip = ", holding it from the side" if o.get("grip") == "side" else ""
        return (f"{o['id']} (step {o['step']}, once per {per.get(o['step'])}): "
                + (f"{who}{how} moves {what} from seat {o['from']} to seat {o['to']}{grip}"
                   + (f", where it lets go {o['drop_mm']:g} mm above the seat and the item falls" if o.get("drop_mm") else "") if o["kind"] == "transfer" else
                   f"{who} takes {what} from seat {o['from']}{grip}, holds it over seat {a.get('seat')} with the centre of its top {a.get('above_mm'):g} mm "
                   f"above what stands there, turned {a.get('tilt_deg') or 0:g} deg from upright, for {a.get('hold_s') or 0:g} s{along(a)}, and sets it on seat "
                   f"{o.get('to') or o['from']}" if o["kind"] == "present" else
                   f"{o['module']} works" + (f" on the {o['item']} on seat {o['from']}" if o.get("item") else "")
                   + (f" with {', then '.join(o['motions'])}" if o.get("motions") else " (nothing of it moves)")) + f". {o['text']}"
                + (f" Fixed wait before it acts: {o['wait_s']:g} s." if num(o.get("wait_s")) else "")
                + (f" It goes along in the one movement of {joined[o['id']]}: give it no step of its own." if o["id"] in joined else
                   f" Fixed duration: {o['seconds']:g} s." if num(o.get("seconds")) else "")
                + (f" Part of repeat {loop[o['id']]['id']}." if o["id"] in loop else ""))
    mine_loops = [x for x in d.get("repeats") or [] if any(r["operation"] in x["operations"] for r in rows)]
    order = list(dict.fromkeys(r["operation"] for r in rows))
    own = [i for i in order if mid in (ops[i].get("module"), ops[i].get("by"))]
    others = [i for i in order if i not in own and ops[i]["kind"] != "act"]  # another module takes, sets or shows an item at a seat here

    def around(i):
        a = next((x for x in reversed(own) if order.index(x) < order.index(i)), None)
        b = next((x for x in own if order.index(x) > order.index(i)), None)
        return f"{i} (after {a or 'the start of the batch, the parts as drawn'}, before {b or 'the end of the batch'})"
    handed = ["While another module or the operator takes an item from a seat of this module, sets one on it or holds one over it, nothing of "
              "this module moves: " + "; ".join(around(i) for i in others) + ". The seat and the room of the gripper are then free as this "
              "module's last operation before it leaves its parts. A part that must open before such a hand-over or close after it (a clamp, a "
              "lid, a door, a cover) does so as a step of an operation of this module, naming that operation's id; a motion that belongs to no "
              "operation is never played. When the description gives this module no operation at that moment, do not add such a motion: "
              "make the seat free without one, or write the operation that is missing under `unresolved` (the concept must add it)."] if others and m.get("needs_cad") else []
    work = ["Operations", "What happens in and around this module in one batch, in order. An operation of this module itself is carried out by "
            "the steps of your explanation, each naming its id.",
            lines([said(ops[i]) for i in order]), *handed,
            *([lines([f"repeat {x['id']}: {', '.join(x['operations'])} " + ("is" if len(x["operations"]) == 1 else "are")
                      + f" done again, in this order, until \"{x['until']}\" ({x['decided_by']} decides), at most {x['max']} rounds in all. "
                      "The control carries the repeat out: explain the steps of each of these operations once, with the times given, and "
                      "do not write a further round as extra steps." for x in mine_loops])] if mine_loops else []), ""] if rows else []

    def bounds(x):
        fp = footprint(x)
        return (min(v[0] for v in fp), max(v[0] for v in fp), min(v[1] for v in fp), max(v[1] for v in fp)) if fp else None
    me, beside_ = bounds(m), []
    for x in d["modules"] if me else []:
        o = bounds(x) if x["id"] != mid else None
        if not o:
            continue
        dx, dy = max(o[0] - me[1], me[0] - o[1]), max(o[2] - me[3], me[2] - o[3])
        if x["id"] in spans(m) or mid in spans(x):
            beside_.append(f"{x['id']} {x.get('title') or x['name']}: envelope x {o[0] * 1000:g} to {o[1] * 1000:g} mm, y {o[2] * 1000:g} to {o[3] * 1000:g} mm, "
                           f"up to {x['size_m'][2] * 1000:g} mm; it " + (f"stands under the frame of this module, which leaves {m['over']['clear_m'] * 1000:g} mm "
                           "above the floor of the space free there" if x["id"] in spans(m) else f"reaches over this module and leaves {x['over']['clear_m'] * 1000:g} mm free"))
        elif max(dx, dy) < 0.25:
            where = ("+x" if o[0] >= me[1] - 1e-9 else "-x") if dx >= dy else ("+y" if o[2] >= me[3] - 1e-9 else "-y")
            beside_.append(f"{x['id']} {x.get('title') or x['name']}: envelope x {o[0] * 1000:g} to {o[1] * 1000:g} mm, y {o[2] * 1000:g} to {o[3] * 1000:g} mm, "
                        f"up to {x['size_m'][2] * 1000:g} mm; {max(dx, dy, 0) * 1000:g} mm away on the {where} side")
    beside = ["Neighbours (read only)", "What stands next to this module in the space. No part of this module reaches into these envelopes in any "
              "position of its motions, and a cable or a hose leaves through the gap or over the bench, not through a neighbour."
              + (" What carries the items is the one exception: it goes to the seats it serves there, crosses above all that stands there by the clearance and "
                 "comes down only over the seat." if served else ""), lines(beside_), ""] if near else []
    sp, p, s = d["space"], m.get("place") or {}, m.get("size_m")
    a = m.get("asset")
    given = ["Provided by its maker (not drawn)",
             f"{a['robot']}: a mobile robot; the maker's model is used as it is, and `reference/robots/{a['robot']}/` holds it. Its middle waits "
             f"at x {a['at']['x'] * 1000:g} mm, y {a['at']['y'] * 1000:g} mm, facing {a['at'].get('yaw_deg') or 0:g} deg, and drives to its stops: "
             + ("; ".join(f"{s['name']} at x {s['x'] * 1000:g} mm, y {s['y'] * 1000:g} mm, facing {s.get('yaw_deg') or 0:g} deg" for s in stops_of(m))
                or "none") + ". What stands on it goes with it. Do not draw the robot and do not bring it into the CAD: draw only the new parts "
             "built on its top (`reference/ROBOTS.md` gives its size and its top), placed as the robot waits, their bottom on its top face.",
             ""] if a and stops_of(m) is not None else ["Provided by its maker (not drawn)",
             f"{a['robot']}: the maker's CAD and simulation model are used as they are; `reference/robots/{a['robot']}/` holds "
             f"them. Its base stands at x {a['at']['x'] * 1000:g} mm, y {a['at']['y'] * 1000:g} mm in the space, on a face "
             f"{(a['at'].get('z') or 0) * 1000:g} mm above the floor of the space, turned {a['at'].get('yaw_deg') or 0:g} deg"
             + (f", its base turned {a['at']['roll_deg']:g} deg about its x axis (it hangs from the face)" if a["at"].get("roll_deg") else "") + ". "
             + (f"It stands on the mobile robot of {a['at']['on']} and goes with it; this place is with that robot where it waits. " if a["at"].get("on") else "")
             + "Do not draw it and do not bring it into the CAD: draw only the new parts below, with the face and the holes "
             "it mounts on."
             + "".join(f" {c.get('id') or c.get('name')} ({c.get('name')}) comes with it ("
                       + ("the arm itself" if c["provided_by"]["part"] == "arm" else f"its tool {c['provided_by'].get('tool')}")
                       + "): no part of the CAD is drawn for it." for c in m.get("components") or [] if (c.get("provided_by") or {}).get("verified")),
             ""] if a else []
    tl, on = m.get("tool") if isinstance(m.get("tool"), dict) else {}, [x["id"] for x in d["modules"] if (x.get("asset") or {}).get("gripper") == mid]
    rides = ["A gripper of the person's own",
             f"The arm of {', '.join(on) or 'no module'} carries it on its flange: it has no place in the space and no seats. "
             + (f"Its CAD is the person's STEP file ({tl['step']}), used as it is; the system stage takes the origin of its frame as the middle of "
                "its mounting face and +z as the way it points. " if tl.get("step") else
                "Draw it from this description. Draw it in its own frame: its mounting face, the face that is bolted to the arm's flange, on the "
                "plane z = 0 and centred on the origin, the gripper pointing along +z and its " + ("cup facing that way. " if tl.get("suction") else "fingers closing along x. "))
             + ("It holds with a vacuum cup and has no joints. The system stage mounts it on the arm. " if tl.get("suction") else
                "Give each finger the joint of the motion that moves it; its model is made with those joints and mounted on the arm by the system stage. ")
             + "What the system stage takes from the person: "
             + "; ".join(f"{w}: {v}" for w, v in (("opening", f"{tl['opening_mm'][0]:g} to {tl['opening_mm'][1]:g} mm" if tl.get("opening_mm") else "measured on the model"),
                                                  ("face of the cup" if tl.get("suction") else "grasp line",
                                                   f"{tl['grasp_mm']:g} mm from the mounting face" if tl.get("grasp_mm") else "measured on the model"),
                                                  ("closed by", tl.get("closes") or "found on the model")) if w == "face of the cup" or not tl.get("suction")) + ".", ""] if m.get("role") == "tool" else []
    me, eq = m.get("method") or {}, m.get("equipment") or {}
    ev = {e["id"]: e for e in d.get("evidence") or []}
    used = sorted({i for x in [eq, *(me.get("conditions") or []), *(me.get("quality") or []), *(m.get("components") or [])]
                   for i in x.get("evidence") or []})
    loose = [u for u in d.get("unknowns") or [] if mid in (u.get("modules") or [])]
    wires = [w for w in d.get("connections") or [] if mid in (w["from"]["module"], w["to"]["module"])]

    def spot(a):
        return f"x {a['x'] * 1000:g}, y {a['y'] * 1000:g}, z {a['z'] * 1000:g} mm" + (f", turned {a['yaw_deg']:g} deg" if a.get("yaw_deg") else "")

    def comp(c):
        sz = c.get("size_mm")
        return ((f"{c['id']} " if c.get("id") else "") + f"{c.get('name')}: {c.get('role') or ''} [{c.get('source') or 'source open'}"
                + (f", part of {c['provided_by']['robot']}, not drawn" if (c.get("provided_by") or {}).get("verified") else "") + "]"
                + (f" {c['kind']}" if c.get("kind") else "")
                + (f", {' '.join(x for x in (c.get('maker'), c.get('model')) if x)}" + (" (candidate)" if c.get("candidate") else "")
                   if c.get("maker") or c.get("model") else "")
                + ((f", cylinder diameter {sz[0]:g} x {sz[1]:g} mm along {c.get('axis') or 'z'}" if c["shape"] == "cylinder" else
                    f", box {sz[0]:g} x {sz[1]:g} x {sz[2]:g} mm") + f", the centre of its bottom at {spot(c['at'])} in the space"
                   + (f", at the end of {c.get('motion') or 'its motion'} at {spot(c['end'])}" if c.get("end") else "")
                   + (f" [{c['basis']}]" if c.get("basis") else "") if sz and c.get("at") else "")
                + cites(c) + (". Power or control part" + (f" kept here: {c['why_here']}" if c.get("why_here") else "") if c.get("control") else "")
                + (f". Its shape is given: load `input/given/{c['id']}.step`, do not draw it ({len(c['given']['parts'])} parts of {c['given']['file']}, where they "
                   f"stand in the frame of that file{given_at(c['given'].get('box_mm'))})" if c.get("given") and c.get("id") else "")
                + (f". {c['note']}" if c.get("note") else ""))

    def given_at(b):
        return ": " + ", ".join(f"{a} {b[k]:g} to {b[k + 3]:g}" for k, a in enumerate("xyz")) + " mm" if b else ""
    study = ["Method and conditions", me.get("summary") or "not stated",
             lines([f"{r['name']}: {r.get('value') or 'not decided'} [{r['basis']}]{cites(r)}" for r in me.get("conditions") or []]),
             "Quality targets",
             lines([f"{r['name']}: {r.get('target') or 'not decided'}" + (f"; checked by {r['check']}" if r.get("check") else "")
                    + f" [{r['basis']}]{cites(r)}" for r in me.get("quality") or []]), "",
             "Equipment",
             (f"{eq['mode']}: " + (" ".join(x for x in (eq.get("maker"), eq.get("model")) if x) or "built here") + cites(eq)
              + (f". {eq['why']}" if eq.get("why") else "") if eq else "not stated"),
             *([lines([f"added to run it without a person: {x}" for x in eq.get("automation") or []])] if eq.get("automation") else []),
             *([lines([f"open: {x}" for x in eq.get("open") or []])] if eq.get("open") else []), ""] if me or eq else []
    parts = [f"Module {mid}: {m.get('title') or m['name']}",
             f"Kind: {m['kind']} ({('a CAD model is needed for the new parts only' if a else 'a CAD model is needed') if m.get('needs_cad') else 'no new CAD'})", "",
             *given, *rides,
             "Purpose", m.get("purpose") or "not stated", "",
             "Working principle", m.get("principle") or "not stated", "",
             *(["Chosen way of working",
                "The concept compared several ways of doing each task and took these. Keep them: when the drawing shows that one cannot work as "
                "described, do not draw another principle; say so in the record. The record names the parts that carry each of them out "
                "(`ways` of the trace).",
                lines([f"{w['id']}, for {w['function']} ({w['text']}): {w['name']}. {w['principle']}"
                       + (" Applies when: " + "; ".join(map(str, w["conditions"])) + "." if w["conditions"] else "") for w in chosen(d, m)]), ""]
               if chosen(d, m) else []),
             *study,
             "Requirements of this module",
             lines([f"{q['id']}: {q['text']}" + (f" (from {', '.join(q['from'])})" if q.get("from") else "")
                    for q in m.get("requires") or []]), "",
             "Main components (a bought one is a candidate until the CAD stage fixes maker and part number)",
             lines([comp(c) for c in m.get("components") or []]), "",
             *(["Connections (power, signal, air, vacuum, liquid, dust)",
                lines([f"{w.get('id')}: {w['kind']} from {w['from']['module']} ({w['from']['port']}) to {w['to']['module']} ({w['to']['port']})"
                       + (f". {w['note']}" if w.get("note") else "") for w in wires]), ""] if wires else []),
             "What moves",
             lines([f"{mo.get('name')}: {mo['type']}" + (f", axis {mo['axis']}" if mo.get("axis") else "")
                    + (f", range {mo['range']}" if mo.get("range") else ", range not decided" if mo["type"] in ("prismatic", "revolute") else "")
                    + (f", radius {mo['radius_mm']:g} mm" if num(mo.get("radius_mm")) else "")
                    + (f". {mo['note']}" if mo.get("note") else "") for mo in m.get("motions") or []]), "",
             "One use, step by step", lines(m.get("sequence") or [], "1. ") if not m.get("sequence") else
             "\n".join(f"{i}. {x}" for i, x in enumerate(m["sequence"], 1)), "",
             "State of the item", f"Arrives: {m.get('input_state') or 'not stated'}",
             f"Leaves: {m.get('output_state') or 'not stated'}", "",
             "Hand-over with the other modules",
             lines([f"receives {k['item']} from {names[k['from']]} ({k['from']}), brought by {k.get('by') or 'not decided'}"
                    + (f". {k['note']}" if k.get("note") else "") for k in ins]
                   + [f"gives {k['item']} to {names[k['to']]} ({k['to']}), taken by {k.get('by') or 'not decided'}"
                      + (f". {k['note']}" if k.get("note") else "") for k in outs]
                   + [f"carries {k['item']} from {names[k['from']]} ({k['from']}) to {names[k['to']]} ({k['to']})"
                      for k in carries]), "",
             *work,
             *held,
             *beside,
             "Size and place",
             (f"Envelope {s[0] * 1000:g} x {s[1] * 1000:g} x {s[2] * 1000:g} mm (width x depth x height)." if s else
              "Envelope not decided.")
             + (f" Centre of the footprint at x {p['x'] * 1000:g} mm, y {p['y'] * 1000:g} mm in the space, turned "
                f"{p.get('yaw_deg') or 0:g} deg." if p else "")
             + (f" The person moved it there on the layout: it was designed at x {was['x'] * 1000:g} mm, y {was['y'] * 1000:g} mm, turned "
                f"{was.get('yaw_deg') or 0:g} deg. The numbers of the parts and the seats here are those of the new place; a coordinate inside a "
                "sentence may still be one of the old place." if p and (was := m.get("moved_from")) else "")
             + (f" Height limit of the space {sp['height_m'] * 1000:g} mm." if num(sp.get("height_m")) else "")
             + (f" Surface: {sp['surface']}." if sp.get("surface") else "")
             + "".join(f" Solid of the room {x['id']} ({x['name']}): outline {', '.join(f'({p[0]:g}, {p[1]:g})' for p in x['outline_m'])} m, "
                       f"from {x['z_m'][0] * 1000:g} to {x['z_m'][1] * 1000:g} mm above the floor; not drawn by a module, it is in the scene." for x in space_solids(sp)
                       if not (p and s) or near(x["outline_m"], footprint(m), NEAR_M)), "",

             "Power and cost",
             (f"{m['power_w']:g} W." if num(m.get("power_w")) else "Power not decided.")
             + ((" Cost " + (f"{amt(m['cost']['low'])} to {amt(m['cost']['high'])}" if num(m["cost"].get("low")) else "not estimated")
                 + (f" ({m['cost']['basis']})." if m["cost"].get("basis") else "."))
                if isinstance(m.get("cost"), dict) and not m["cost"].get("excluded") else ""), "",
             "Safety and environment to take up in the design",
             *(["Each note is answered in the record of the CAD (`safety` of the trace), by the parts that take it up or by a caution that names it."]
               if m.get("safety") else []),
             lines([f"{x['id']}: {x['text']}" for x in notes(m)]), "",
             *(["Open values this module rests on", "A value below is not fixed. Where one is taken for now, design with it, mark what rests on it "
                "as an estimate and name its id; do not treat it as confirmed.", lines([open_text(u) for u in loose]), ""] if loose else []),
             "Sources", lines(m.get("sources") or []), "",
             *(["Evidence", lines([f"{i}: {ev[i]['title']} ({ev[i].get('kind') or 'source'}, read: {ev[i]['read']}) "
                                   f"{ev[i].get('url') or 'doi:' + str(ev[i].get('doi'))}" + (f". {ev[i]['note']}" if ev[i].get("note") else "")
                                   for i in used]), ""] if used else []),
             "Assumptions", lines(m.get("assumptions") or []), "",
             "Not decided yet", lines(m.get("open") or [])]
    return "\n".join(parts) + "\n"


def table(head: list[str], rows: list[list]) -> str:
    def cell(x):
        return str("" if x is None else x).replace("|", "/").replace("\n", " ")
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
                     + ["| " + " | ".join(cell(c) for c in r) + " |" for r in rows])


def req_table(d: dict) -> str:
    full = any(r.get("accept") or r.get("verify") for r in d["requirements"])
    return table(["id", "group", "level", "requirement", "limit", *(["met when", "shown by", "bound", "from", "rev"] if full else [])],
                 [[r["id"], r["group"], r["level"], r["text"], f"{amt(r['limit'])} {r.get('unit') or ''}" if num(r.get("limit")) else "",
                   *([r.get("accept"), shown(r), {"as_written": "as written", "result": "result only"}.get(r.get("binding"), ""),
                      " / ".join(str(x) for x in (r.get("parent"), r.get("source")) if x), r.get("rev")] if full else [])]
                  for r in d["requirements"]])


def req_notes(d: dict) -> list[str]:
    """Why each requirement stands and under which conditions it is shown, one line each (those that say so)."""
    out = []
    for r in d["requirements"]:
        v = r.get("verify") or {}
        words = [x for x in (f"why: {r['rationale']}" if r.get("rationale") else "",
                             "assumes: " + "; ".join(map(str, r["assumptions"])) if r.get("assumptions") else "",
                             f"conditions: {v['conditions']}" if v.get("conditions") else "", f"measured by: {v['method']}" if v.get("method") else "") if x]
        if words:
            out.append(f"{r['id']}: " + ". ".join(words))
    return out


def system(d: dict) -> str:
    t, sp = d.get("totals") or {}, d["space"]
    cost = t.get("cost") or {}
    mm = [m for m in d["modules"]]
    spots, bt = seats(d), d.get("batch") if isinstance(d.get("batch"), dict) else None
    reps = d.get("repeats") or []
    timed = bool(reps) or any(num(o.get("seconds")) or num(o.get("wait_s")) for o in d.get("operations") or [])
    cl = d.get("clearances") or {}
    if d.get("status") == "infeasible":
        return "\n".join(["# System concept", "", f"Status: infeasible. No design is proposed: {d.get('infeasible')}", "",
                          "## Requirements", "", req_table(d)]) + "\n"
    p = d.get("plan") if twin(d) else None
    out = ["# System concept" if not p else "# Plan of the existing device", "",
           f"Status: {d.get('status')}. A conditional concept has checks that failed or could not be decided; they are "
           "listed below. The checks compare the statements of this concept with each other; they do not show that a "
           "mechanism works, is safe or can be built.", "",
           *([f"A plan of an existing device (goal twin), made from: {', '.join(p['sources'])}. Nothing here is designed: the workflow, the "
              "operations and the motion steps reproduce what the evidence shows, each with what it rests on; a value the evidence does "
              "not give is assumed and said so.", "",
              *(["Assumptions:", "", lines(p["assumptions"]), ""] if p.get("assumptions") else []),
              *(["Open points (not asked of anybody; the person corrects the model after the simulation):", "", lines(p["open"]), ""] if p.get("open") else [])]
             if p else []),
           "## Requirements", "", req_table(d), "",
           *(["shown by: check = a check a tool runs on the records and the geometry; replay = the batch replayed with the assets, positions "
              "only; simulation = a run in the physics simulator, with forces; person = a person looks and says so; test = a test on the real "
              "device, outside this project.", ""] if any(r.get("verify") for r in d["requirements"]) else []),
           *([lines(req_notes(d)), ""] if req_notes(d) else []),
           *(["## Open values", "",
              "Values nobody has fixed. What rests on one is not counted as met; a value taken for now is an assumption until the one named "
              "decides it.", "",
              table(["id", "what", "needed for", "taken as", "decides", "touches", "critical"],
                    [[u["id"], u["what"], u["needed_for"], u.get("assumed") or "nothing assumed", u["decided_by"],
                      ", ".join([*(u.get("modules") or []), *(u.get("requirements") or [])]), "yes" if u.get("critical") else ""]
                     for u in d["unknowns"]]), ""] if d.get("unknowns") else []),
           *(morph_page(d) if d.get("functions") else []),
           "## Modules", "",
           table(["id", "module", "kind", "CAD", "purpose", "requirements"],
                 [[m["id"], m.get("title") or m["name"], m["kind"], "yes" if m.get("needs_cad") else "no", m.get("purpose"),
                   ", ".join(m.get("requirements") or [])] for m in mm]), "",
           *(["## Models provided by their makers", "",
              lines([f"{m['id']}: {m['asset']['robot']}, base at x {m['asset']['at']['x']:g}, y {m['asset']['at']['y']:g}, "
                     f"z {m['asset']['at'].get('z') or 0:g} m, turned {m['asset']['at'].get('yaw_deg') or 0:g} deg"
                     + (f", base turned {m['asset']['at']['roll_deg']:g} deg about its x axis" if m["asset"]["at"].get("roll_deg") else "")
                     + (f", gripper {m['asset']['gripper']}" if m["asset"].get("gripper") else "")
                     + (f", on the mobile robot of {m['asset']['at']['on']}" if m["asset"]["at"].get("on") else "")
                     + ("; stops: " + (", ".join(f"{s['name']} (x {s['x']:g}, y {s['y']:g}, {s.get('yaw_deg') or 0:g} deg)" for s in stops_of(m)) or "none")
                        if stops_of(m) is not None else "")
                     + " (used as provided, not drawn)"
                     for m in mm if m.get("asset")]), ""] if any(m.get("asset") for m in mm) else []),
           *(["## Items and seats", "",
              lines([item_text(x) for x in d.get("items") or []]), "",
              table(["seat", "in", "what it is", "item", "x, y, z (m)", "filled at the start"],
                    [[k, v["module"] or f"on {v['on']}", v.get("name"), v["item"],
                      f"{v['x']:g}, {v['y']:g}, {v['z']:g}" if v["on"] is None else
                      "{:g}, {:g}, {:g} mm from its bottom".format(*v["at_mm"]) + (", locked on it" if v.get("locked") else ""),
                      "yes" if v["filled"] else ""] for k, v in spots.items()]), "",
              *([f"A batch is {bt['count']} of {bt['item']}. When it ends: "
                 + (", ".join(f"every {e['item']} on {seat_words(e['seat'])}" for e in bt.get("ends") or []) or "not stated") + ".", ""] if bt else [])]
             if d.get("items") or spots else []),
           *(["## Methods and equipment", "",
              table(["module", "role", "method", "conditions (source / estimate / open)", "equipment"],
                    [[m["id"], m.get("role"), (m.get("method") or {}).get("summary"),
                      "; ".join(f"{r['name']}: {r.get('value') or r.get('target') or '?'} [{r['basis']}]{cites(r)}"
                                for r in [*((m.get("method") or {}).get("conditions") or []), *((m.get("method") or {}).get("quality") or [])]),
                      (f"{m['equipment']['mode']}: " + (" ".join(x for x in (m["equipment"].get("maker"), m["equipment"].get("model")) if x) or "built here")
                       + cites(m["equipment"])) if m.get("equipment") else ""] for m in mm if m.get("method") or m.get("equipment")]), ""]
             if any(m.get("method") or m.get("equipment") for m in mm) else []),
           *(["## Ways considered", "",
              "For each task: the way chosen, the other ways looked at and why they were not taken. A comparison of statements, not a test.", "",
              table(["module", "chosen", "compared on", "why", "other way", "why not"],
                    [row for m in mm if m.get("selection") or m.get("alternatives")
                     for row in ([[m["id"], (m.get("method") or {}).get("summary") or m.get("principle"),
                                   "the request fixes it" if (m.get("selection") or {}).get("given") else ", ".join(map(str, (m.get("selection") or {}).get("criteria") or [])),
                                   (m.get("selection") or {}).get("why"), x.get("what"), str(x["rejected"]) + cites(x) if x.get("rejected") else ""]
                                  for x in m.get("alternatives") or [{}]])]), ""]
             if any(m.get("selection") or m.get("alternatives") for m in mm) else []),
           *(["## Equipment fit", "",
              "What the task needs set against what the chosen device gives, row by row, with where the number comes from.", "",
              table(["module", "for", "needs", "gives", "basis"],
                    [[m["id"], x["for"], x["needs"], x.get("gives") or "not stated", f"{x['basis']}{cites(x)}"]
                     for m in mm for x in (m.get("equipment") or {}).get("fit") or []]), ""]
             if any((m.get("equipment") or {}).get("fit") for m in mm) else []),
           *(["## Connections", "",
              table(["id", "kind", "from", "port", "to", "port", "note"],
                    [[w.get("id"), w["kind"], w["from"]["module"], w["from"]["port"], w["to"]["module"], w["to"]["port"], w.get("note")]
                     for w in d.get("connections") or []]), ""] if d.get("connections") else []),
           *(["## Safeguards", "", "Stated in the design. This does not replace a risk assessment.", "",
              table(["for", "state", "what", "why", "by"],
                    [[SAFEGUARDS[g["kind"]], g["state"], g["text"], g.get("why"), ", ".join([*(f"{x['module']} {x['id']}" for x in g.get("components") or []), *(g.get("connections") or [])])]
                     for g in d["safeguards"]]), ""] if d.get("safeguards") else []),
           "## Workflow", "",
           table(["step", "what happens", "module", "once per", "requirement"],
                 [[s.get("n"), s.get("text"), s.get("module"), s.get("per"), s.get("requirement")]
                  for s in sorted(d["workflow"], key=lambda s: s.get("n") or 0)]), "",
           *(["## Operations", "",
              "What happens to the items, in order. A step done once per sample is gone through for the first sample, then the next; "
              f"one batch is {len((d.get('process') or {}).get('rows') or [])} rows.", "",
              table(["id", "step", "kind", "item", "from", "to", "by", "motions", "held over", *(["wait (s)", "takes (s)", "repeat"] if timed else []),
                     "what happens", *(["basis", "evidence"] if p else [])],
                    [[o["id"], o["step"], o["kind"], o.get("item"), o.get("from"), f"{o['to']}, drops {o['drop_mm']:g} mm" if o.get("drop_mm") else o.get("to"),
                      o.get("by") or o.get("module"),
                      ", ".join(o.get("motions") or []),
                      (f"{o['at'].get('seat')}, {o['at'].get('above_mm')} mm above, turned {o['at'].get('tilt_deg') or 0} deg, "
                       f"{o['at'].get('hold_s') or 0} s{along(o['at'])}") if o.get("at") else "",
                      *([o.get("wait_s"), o.get("seconds"), next((x["id"] for x in reps if o["id"] in x["operations"]), "")] if timed else []),
                      o.get("text"), *([o.get("basis"), "; ".join(evidence_text(e) for e in o.get("evidence") or [] if isinstance(e, dict))] if p else [])]
                     for o in d.get("operations") or []]), "",
              *(["Motion steps planned for the modules (the motion sequence their models play; `to` in the joint's unit, from the CAD pose):", "",
                 table(["module", "n", "joint", "to", "starts", "wait (s)", "speed", "operation", "basis", "evidence"],
                       [[m["id"], k, s["joint"], s["to"], f"at {s['start_s']:g} s" if s.get("start_s") is not None else f"after step {s.get('after')}",
                         s.get("wait_s"), s.get("speed"), s.get("operation"), s.get("basis"),
                         "; ".join(evidence_text(e) for e in s.get("evidence") or [] if isinstance(e, dict))]
                        for m in mm for k, s in enumerate(m.get("steps") or [])]), ""] if any(m.get("steps") for m in mm) else []),
              *([lines([f"repeat {x['id']}: {', '.join(x['operations'])} again until \"{x['until']}\" ({x['decided_by']} decides), at most "
                        f"{x['max']} rounds, {x.get('expect') or 1} expected; if it is still not met the batch stops as failed" for x in reps]), ""]
                if reps else []),
              *([f"Stated times of one normal batch: {(t.get('time_s') or {}).get('stated', 0):g} s of fixed durations and waits"
                 + (f", {(t.get('time_s') or {}).get('worst', 0):g} s with every repeat at its limit" if reps else "") + ". Moves are not timed here.", ""]
                if timed else [])]
             if d.get("operations") else []),
           "## Hand-overs", "",
           table(["id", "item", "from", "to", "carried by", "note"],
                 [[k.get("id"), k["item"], k["from"], k["to"], k.get("by"), k.get("note")] for k in d["links"]]), "",
           "## Layout", "",
           f"Space outline (m): {sp.get('outline_m')}, height limit {sp.get('height_m')} m"
           + (f", surface: {sp['surface']}" if sp.get("surface") else "") + "."
           + (f" A moving part stays {cl['passing_mm']:g} mm from an item it passes and does not hold ({cl.get('basis')}"
              + (f": {cl['why']}" if cl.get("why") else "") + ")." if num(cl.get("passing_mm")) else ""), "",
           table(["module", "size w x d x h (m)", "centre x, y (m)", "turned (deg)", "power (W)", "cost low..high"],
                 [[m["id"], " x ".join(f"{v:g}" for v in m["size_m"]) if m.get("size_m") else "",
                   f"{m['place']['x']:g}, {m['place']['y']:g}" if m.get("place") else "", (m.get("place") or {}).get("yaw_deg", ""),
                   m.get("power_w"), "not counted" if (m.get("cost") or {}).get("excluded") else
                   f"{amt(m['cost'].get('low'))}..{amt(m['cost'].get('high'))}" if isinstance(m.get("cost"), dict) else ""] for m in mm]), "",
           f"Totals: cost {amt(cost.get('low'))}..{amt(cost.get('high'))}{' ' + cost['unit'] if cost.get('unit') else ''}"
           + (f" (no estimate for {', '.join(cost['unpriced'])})" if cost.get("unpriced") else "")
           + f"; power {t.get('power_w')} W with everything on, peak {t.get('peak_w')} W.", "",
           "## Checks", "",
           "Kinds: record = the statements are there and agree; sum = numbers added up; geometry = worked out from sizes and places; "
           "process = the items followed through one batch; motion = the way of the arm planned through the placed components as boxes; "
           "selection = the candidates, their combinations and the recommendation set against each other.", "",
           table(["id", "kind", "requirement", "module", "status", "reason"],
                 [[c["id"], c.get("kind"), c.get("requirement"), c.get("module"), c["status"], c["reason"]] for c in d.get("checks") or []]), "",
           "## Assumptions and open points", "",
           lines([f"{m['id']}: {x}" for m in mm for x in (m.get("assumptions") or [])]), "",
           lines([f"{m['id']} (open): {x}" for m in mm for x in (m.get("open") or [])])]
    if d.get("evidence"):
        out += ["", "## Evidence", "",
                table(["id", "kind", "title", "read", "where", "what was taken from it"],
                      [[e["id"], e.get("kind"), e["title"], e["read"], e.get("url") or f"doi:{e.get('doi')}", e.get("note")] for e in d["evidence"]])]
    if d.get("questions"):
        out += ["", "## Questions to the person", "", lines([f"{q.get('id')}: {q.get('text')}"
                                                              + (f" ({q['why']})" if q.get("why") else "") for q in d["questions"]])]
    return "\n".join(out) + "\n"


def render(d: dict, out: Path) -> list[Path]:
    out = Path(out)
    (out / "descriptions").mkdir(parents=True, exist_ok=True)
    files = [out / "system.md"]
    files[0].write_bytes(system(d).encode("utf-8"))
    for old in (out / "descriptions").glob("*.txt"):
        old.unlink()
    for m in d["modules"]:
        f = out / "descriptions" / f"{m['id']}_{m['name']}.txt"
        f.write_bytes(description(d, m).encode("utf-8"))
        files.append(f)
    return files


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] not in ("check", "render", "chart", "combine", "move"):
        print(__doc__)
        return 2
    try:
        d = read(argv[1])
    except (OSError, json.JSONDecodeError) as e:
        print(f"{argv[1]}: {e}")
        return 1
    if argv[0] == "move":  # the places to try come on stdin; nothing is written
        global PLAN
        folder, PLAN = Path(argv[1]).parent, argv[2:] != ["quick"]
        try:
            places = json.loads(sys.stdin.read())
            now = relocate(d, places)
        except (ValueError, KeyError, TypeError) as e:
            print(json.dumps({"error": str(e)}))
            return 1
        before = {(c["status"], c["reason"]) for c in check(d, robots(folder), folder)["checks"]}
        now = check(now, robots(folder), folder, relaid(placed_layout(folder), now, {p["id"] for p in places}))
        print(json.dumps({"design": now, "changed": [c for c in now["checks"] if (c["status"], c["reason"]) not in before]}))
        return 0
    if argv[0] in ("chart", "combine"):
        ok, todo = gate(d, argv[0], Path(argv[1]).parent)
        write(argv[1], d)
        for f in d.get("functions") or []:
            print(f"{f.get('id')} {f.get('text')}")
            for c in f.get("candidates") or []:
                s = c.get("screen") or {}
                print(f"  {s.get('status') or '?':<13}{c.get('id')} {c.get('name')}" + (": " + "; ".join(s["why"]) if s.get("why") else ""))
        for k in d.get("combinations") or [] if argv[0] == "combine" else []:
            s = k.get("state") or {}
            print(f"{s.get('status') or '?':<13}{k.get('id')} ({', '.join(dict.fromkeys((k.get('picks') or {}).values()))})"
                  + (": " + "; ".join(s["why"]) if s.get("why") else ""))
        soft = [c.get("id") for f in d.get("functions") or [] for c in f.get("candidates") or [] if (c.get("screen") or {}).get("status") == "open"] \
            + [k.get("id") for k in d.get("combinations") or [] if argv[0] == "combine" and (k.get("state") or {}).get("status") == "open"]
        if soft:
            print(f"not decided: {', '.join(soft)}. Where a source can settle one, look it up now and run this again; what stays open is said so, "
                  "not counted as met.")
        print("\n".join(["to do before going on:", *(f"- {x}" for x in todo)]) if todo else
              f"{argv[0]}: recorded. " + ("Next: combine the candidates and examine the combinations (combine)." if argv[0] == "chart" else
                                          "Next: compare the combinations that stand, recommend one, and only then design its modules."))
        return 0 if ok else 1
    check(d, robots(Path(argv[1]).parent), Path(argv[1]).parent)
    write(argv[1], d)
    if argv[0] == "render":
        if d["checks"][0]["status"] == "fail":
            print("not written: " + d["checks"][0]["reason"])
            return 1
        for f in render(d, Path(argv[2] if len(argv) > 2 else Path(argv[1]).parent)):
            print(f"wrote {f}")
        return 0
    for c in d["checks"]:
        print(f"{c['status']:<8}{c['id']} {c.get('kind') or '':<9}{c.get('requirement') or c.get('module') or '-':<6} {c['reason']}")
    print(f"status: {d['status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
