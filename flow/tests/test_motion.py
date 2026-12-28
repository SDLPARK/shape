import os as _os; _os.environ.setdefault("SHAPE_REVIEW", "off"); _os.environ.setdefault("SHAPE_KEPT", "off")
import base64
import importlib.util
import json
import math
import sys
import tempfile
from pathlib import Path

import numpy as np
import trimesh

TOOL = Path(__file__).resolve().parents[1]
ROOT = TOOL.parent
sys.path.insert(0, str(TOOL))
import arm as ARM  # noqa: E402
import reach as REACH  # noqa: E402
import run as FLOW  # noqa: E402
import system as SY  # noqa: E402

C = FLOW.concept_tool()
spec = importlib.util.spec_from_file_location("isaac_motion", ROOT / "3_sim" / "simulator" / "isaac_motion.py")
IM = importlib.util.module_from_spec(spec)
spec.loader.exec_module(IM)
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


ROBOT = json.loads((ROOT / "robots" / "ufactory_xarm6" / "robot.json").read_text(encoding="utf-8"))
BARE = {k: v for k, v in ROBOT.items() if k != "tools"}
GRIPPER = ROBOT["tools"][0]
arm, bare = ARM.load(ROBOT), ARM.load(BARE)
check("tool: the middle of the pad faces comes from the tool's entry in the list (room_mm.pads), behind the TCP along the tool axis; a tool that "
      "states no pads holds with its TCP; another tool's entry is not taken",
      arm["pad"] == GRIPPER["room_mm"]["pads"]["above_grasp"] / 2000 == 0.015 and bare["pad"] == 0.0 and bare["pads"] == {}
      and ARM.load({**ROBOT, "tools": [{**GRIPPER, "name": "another gripper"}]})["pad"] == 0.0 and C.pad_centre(GRIPPER) == 15 and C.pad_centre(None) == 0,
      (arm["pad"], bare["pad"]))
LAB = json.loads((ROOT / "robots" / "ufactory_xarm6_lab" / "robot.json").read_text(encoding="utf-8"))
lab = ARM.load(LAB)
check("rest: the pose an arm rests in is its record's (`kinematics.home`): the xArm 6 with joints 2, 3 and 5 at -45, -45 and 90 deg, its tool "
      "pointing straight down, and the same arm with the laboratory's tool alike; a record that states none rests with every joint at zero",
      arm["home"] == ROBOT["kinematics"]["home"] == lab["home"] == [0.0, -math.pi / 4, -math.pi / 4, 0.0, math.pi / 2, 0.0]
      and abs(ARM.fk(arm, arm["home"])["tcp"][2][2] + 1) < 1e-9
      and ARM.load({**ROBOT, "kinematics": {k: v for k, v in ROBOT["kinematics"].items() if k != "home"}})["home"] == [0.0] * 6, (arm["home"], lab["home"]))
PART = {"item": "I04.1", "shape": "cylinder", "size_m": [0.02, 0.012], "from": [0.35, 0.10, 0.02], "to": [0.30, -0.20, 0.05]}
held = {g: ARM.plan(lab, np.eye(4), [{**PART, "grip": g}])["holds"][0] for g in ("top", "side", "suction", "rods")}
CUP, SHEET = ARM.robot_of(ROOT / "robots", {"robot": "ufactory_lite_6", "gripper": "ufactory_vacuum_gripper_lite"}), []
CUP_BOXES, TABLE = REACH.link_boxes(ROOT / "robots" / "ufactory_lite_6", "ufactory_vacuum_gripper_lite"), REACH.box_points([0.5, 0.6, 0.1], {"x": 0.0, "y": -0.3, "z": -0.1})
for high in (0.00002, 0.03):
    for grip in ("top", None, "suction"):
        got = ARM.plan(ARM.load(CUP), np.eye(4), [{"item": "I01.1", "shape": "box", "size_m": [0.1, 0.08, high], "from": [-0.1, -0.25, 0.0], "to": [0.1, -0.25, 0.0], **({"grip": grip} if grip else {})}],
                       hits=REACH.tester([("the table", TABLE)], CUP_BOXES))
        h, f = got["holds"][0], next(f for f in got["frames"] if f[0] >= got["holds"][0]["t0"] - 1e-6)
        SHEET.append((h.get("by"), got["moves"][0]["grip"], got["moves"][0].get("meets"), round(float(ARM.fk(ARM.load(CUP), f[1:-1], f[-1])["tcp"][2][3]) - high, 3)))
check("a tool with a cup and no fingers holds with the cup on the top of the item, whatever the move names, and takes a sheet thinner than the margin of "
      "its boxes from a table without touching the table", SHEET == [("suction", "suction", None, 0.001)] * 3 + [("suction", "suction", None, 0.0)] * 3, SHEET)
LAB_BOXES = REACH.link_boxes(ROOT / "robots" / "ufactory_xarm6_lab")
check("tool points: a tool whose record has a vacuum cup and rods (`kinematics.tool.suction`, `.rods`) holds an item with them, and the hold "
      "names the point (`by`), which the system level takes as an item that goes with the tool; a hold of the fingers names none, and the "
      "maker's gripper has neither point. The boxes of a tool link the maker's USD does not have (`kinematics.usd.links` null) are what "
      "the Isaac job carries as `tool_boxes`: those of the laboratory's tool, none for the maker's gripper",
      {g: h.get("by") for g, h in held.items()} == {"top": None, "side": None, "suction": "suction", "rods": "rods"}
      and {h["link"] for h in held.values()} == {LAB["kinematics"]["tool"]["mount"]["child"]}
      and [ARM.plan(arm, np.eye(4), [{**PART, "grip": g}])["problems"] for g in ("suction", "rods")] == [
          ["I04.1: the tool has no vacuum cup (`kinematics.tool.suction`)"], ["I04.1: the tool has no rods (`kinematics.tool.rods`)"]]
      and [k for k, v in LAB["kinematics"]["usd"]["links"].items() if v is None] == ["lab_tool"]
      and SY.tool_boxes(LAB, LAB_BOXES) == [[lo.tolist(), hi.tolist()] for lo, hi in LAB_BOXES["lab_tool"]] and len(SY.tool_boxes(LAB, LAB_BOXES)) == 20
      and SY.tool_boxes(ROBOT, REACH.link_boxes(ROOT / "robots" / "ufactory_xarm6")) == [] and SY.tool_boxes({}, {}) == [],
      ({g: (h.get("by"), h["link"]) for g, h in held.items()}, len(SY.tool_boxes(LAB, LAB_BOXES))))


def pad_in_item(T, G, pad):
    return (np.linalg.inv(T @ G) @ T @ [0, 0, -pad, 1])[:3]


off = {}
for side in (False, True):
    for turn in (0, 30, 135, 270):
        G = ARM._hand(turn, [0, 0, 0.045], side, arm["pad"])
        T = ARM._down(np.eye(4), [0.3, -0.1, 0.2], turn, side, arm["pad"])
        lean = ARM._lean(np.eye(4), G, [0.4, 0.0, 0.3], 0.06, math.radians(turn), math.radians(120))
        off[(side, turn)] = [pad_in_item(X, G, arm["pad"]) for X in (T, lean)]
        off[(side, turn)].append((T @ G)[:3, 3] - [0.3, -0.1, 0.2 - 0.045])
check("frames: in a grip from above and in one from the side, at every turn, the middle of the pad faces is on the item's axis at the height "
      "it is gripped, the same when the item is carried and when it is turned for a pour, and the item stands where the grasp point says",
      all(np.hypot(*v[0][:2]) < 1e-9 and np.hypot(*v[1][:2]) < 1e-9 and np.abs(v[2]).max() < 1e-9 for v in off.values())
      and all(abs(v[0][2] - 0.045) < 1e-9 and abs(v[1][2] - 0.045) < 1e-9 for v in off.values()), {k: [x.round(5).tolist() for x in v] for k, v in off.items()})

corners = np.array([[i, j, k] for i in (0, 1) for j in (0, 1) for k in (0, 1)], float)
LINKS = [j["child"] for j in [ROBOT["kinematics"]["tool"]["mount"], *ROBOT["kinematics"]["tool"]["joints"]]]
BOXES = REACH.link_boxes(ROOT / "robots" / "ufactory_xarm6")


def at_time(model, got, t, grip=None):
    F = np.array(got["frames"])
    row = [float(np.interp(t, F[:, 0], F[:, k])) for k in range(1, F.shape[1])]
    return {k: np.array(v) for k, v in ARM.fk(model, row[:-1], row[-1] if grip is None else grip).items()}


def carried(model, move):
    got = ARM.plan(model, np.eye(4), [move])
    if got["problems"]:
        return {"problems": got["problems"]}
    h, mv, g = got["holds"][0], got["moves"][0], ARM.grasp_height(move)
    P0, P1 = at_time(model, got, h["t0"]), at_time(model, got, h["t1"])
    item0 = np.array(SY.spot(*move["from"]), float)
    rel = np.linalg.inv(P0["tcp"]) @ item0
    end = P1["tcp"] @ rel
    u = np.array([math.cos(math.radians(mv["turn_deg"])), math.sin(math.radians(mv["turn_deg"])), 0.0])
    v, wide = np.cross([0, 0, 1.0], u), ARM.grip_value(model, min(move["size_m"][:-1]) + 0.02)
    X = np.vstack([(lo + (hi - lo) * corners) @ P[ln][:3, :3].T + P[ln][:3, 3] for P in (P0, at_time(model, got, h["t0"], wide))
                   for ln in LINKS for lo, hi in BOXES.get(ln, [])]) - (item0[:3, 3] + [0, 0, g])
    out = {"pad": (np.linalg.inv(item0) @ P0["tcp"] @ [0, 0, -model["pad"], 1])[:3] - [0, 0, g], "end": end[:3, 3] - np.array(move["to"]),
           "upright": float(end[2, 2]), "past": float((X @ u).max()) * 1000, "back": float(-(X @ u).min()) * 1000, "low": float(-X[:, 2].min()) * 1000,
           "wide": float(np.abs(X @ v).max()) * 2000, "got": got, "hold": h, "rel": rel, "turn": mv["turn_deg"]}
    if mv.get("t_at"):
        mid = at_time(model, got, sum(mv["t_at"]) / 2)["tcp"] @ rel
        out["shown"] = {"top": mid[:3, 3] + mid[:3, 2] * move["size_m"][-1], "tilt_deg": math.degrees(math.acos(max(-1.0, min(1.0, mid[2, 2]))))}
    return out


VESSEL = {"item": "I03.1", "shape": "cylinder", "size_m": [0.03, 0.06], "from": [0.35, 0.10, 0.02], "to": [0.30, -0.20, 0.05]}
top, side_, old = carried(arm, {**VESSEL, "grip": "top"}), carried(arm, {**VESSEL, "grip": "side"}), carried(bare, {**VESSEL, "grip": "side"})
check("plan: a move from above and one from the side grip the item with the pad middle on its axis and set it down upright 1 mm over its "
      "place; the same tool without stated pads holds it from the side with its tips: the pad middle then lies its half length off the axis",
      all(np.hypot(*x["pad"][:2]) < 5e-4 and np.abs(x["end"] - [0, 0, 0.001]).max() < 5e-4 and x["upright"] > 1 - 1e-6 for x in (top, side_))
      and abs(side_["pad"][2]) < 5e-4 and abs(top["pad"][2]) < 5e-4 and np.hypot(*old["pad"][:2]) < 5e-4
      and abs(np.hypot(*(np.linalg.inv(np.array(SY.spot(*VESSEL["from"]), float)) @ at_time(bare, old["got"], old["hold"]["t0"])["tcp"] @ [0, 0, -0.015, 1])[:2]) - 0.015) < 5e-4,
      {k: v.get("pad") for k, v in (("top", top), ("side", side_), ("old", old))})

# A dish with a tray (66 x 46 x 12 mm, its rim wider than its walls) and a handle at one end (20 x 20 x 22 mm), held at the handle and pushed into two slots.
DISH = {"item": "I05.1", "shape": "box", "size_m": [0.086, 0.046, 0.022], "from": [0.45, -0.15, 0.10], "to": [0.50, 0.10, 0.25], "grip_below_top": 0.011}
HELD = {**DISH, "grip_at": {"at": [-0.042, 0.0], "wide": 0.02, "along": "y"}}
at_end = {t["grip"]: ARM.plan(arm, np.eye(4), [t]) for t in ({**HELD, "grip": "top"}, {**HELD, "grip": "side"})}
where = {k: at_time(arm, v, v["holds"][0]["t0"])["tcp"] for k, v in at_end.items()}
check("plan: an item that names the part it is held by (`grip_at`) is taken there and not at its middle, the fingers closing on the width of that part in the "
      "direction it gives; from the side the tool comes from that end, not over the rest of the item",
      not any(v["problems"] for v in at_end.values()) and np.abs(where["top"][:2, 3] - [0.408, -0.15]).max() < 5e-4 and abs(where["top"][0, 1]) < 1e-6
      and abs((where["side"] @ [0, 0, -arm["pad"], 1])[0] - 0.408) < 5e-4 and at_end["side"]["moves"][0]["turn_deg"] == 0
      and all(min(abs(np.array(v["frames"])[:, 7] - ARM.grip_value(arm, 0.02))) < 1e-6 for v in at_end.values())
      and np.abs(at_time(arm, ARM.plan(arm, np.eye(4), [DISH]), ARM.plan(arm, np.eye(4), [DISH])["holds"][0]["t0"])["tcp"][:2, 3] - DISH["from"][:2]).max() < 5e-4,
      {k: (v["problems"], v["moves"], where[k].round(4).tolist()) for k, v in at_end.items()})
mesh = trimesh.util.concatenate([trimesh.creation.box(bounds=b) for b in (
    ([-0.043, -0.010, 0], [-0.023, 0.010, 0.022]), ([-0.024, -0.019, 0], [0.043, 0.019, 0.010]), ([-0.024, -0.023, 0.0099], [0.043, 0.023, 0.012]))])
drawing = Path(tempfile.mkdtemp(prefix="cadtwin_motion_")) / "I05_review_data.js"
drawing.write_text("window.CADTWIN_REVIEW = " + json.dumps({"bodies": [{"visual": {
    "p": base64.b64encode(mesh.vertices.astype("<f4").tobytes()).decode(), "i": base64.b64encode(mesh.faces.astype("<u4").tobytes()).decode(), "it": "u32"}}]}) + ";\n", encoding="utf-8")
dish = SY.item_solid(drawing, DISH["size_m"])
rails = trimesh.util.concatenate([trimesh.creation.box(bounds=[[-0.024, y - w, a], [0.045, y + w, b]]) for s in (-1, 1) for y, w, a, b in (
    (s * 0.0225, 0.0025, 0.0, 0.0093), (s * 0.0225, 0.0025, 0.0127, 0.018), (s * 0.026, 0.001, 0.0, 0.018))])
SLOTS = [("the slots", trimesh.sample.sample_surface(rails, 6000, seed=0)[0] + DISH["to"])]
into = {k: ARM.plan(arm, np.eye(4), [{**x, "grip": "top"}], hits=REACH.tester(SLOTS, BOXES))["moves"][0] for k, x in (
    ("box", HELD), ("drawn", {**HELD, "solid": dish}))}
rider = {**DISH, "size_m": [0.086, 0.046, 0.05], "solid": dish}
stands = REACH.tester([("post", np.array([[0.03, 0.02, 0.005], [0.03, 0.021, 0.005], [-0.035, 0.015, 0.015]]))], {}), REACH.tester([("post", np.array([[-0.035, 0.015, 0.03]]))], {})
check("plan: an item with a drawing meets what its drawing meets and not what its outer box would: held at its handle, a dish goes level into two slots that are "
      "open at that end, and does not come through them from above; what stands on the item is a box as before; a drawing of another size is not used",
      into["box"].get("meets") == "the slots" and "meets" not in into["drawn"] and "in from the side (180 deg from x, 0 mm" in json.dumps(into["drawn"])
      and stands[0]({}, np.eye(4), {**DISH, "solid": dish}) is None and stands[0]({}, np.eye(4), DISH) == "post" and stands[1]({}, np.eye(4), rider) == "post"
      and SY.item_solid(drawing, [0.086, 0.046, 0.03]) is None, into)
checks = []
for at, wide in ((-42, 20), (-20, 20), (-42, 30)):
    SY.grip_checks(drawing.parent, [{"by": "M05", "kind": "I05", "grip": "top", "grip_at": True}], {"M05": {"robot": ROBOT}},
                   {"I05": {"name": "dish", "shape": "box", "size_mm": [86, 46, 22], "grip_at": {"at_mm": [at, 0], "wide_mm": wide, "along": "y"}}}, {"I05": drawing.name}, C, checks)
check("system: the part an item says it is held by is looked at in its drawing: a point where the fingers would meet the rest of the item, or a wrong width, fails",
      [c["status"] for c in checks] == ["pass", "fail", "fail"], checks)

POUR = {**VESSEL, "grip": "side", "to": VESSEL["from"], "at": {"over": [0.30, -0.15, 0.08], "above": 0.01, "tilt_deg": 120, "hold_s": 2}}
pour = carried(arm, POUR)
check("plan: a pour from the side turns the item about the same grip: the centre of its top comes over the place it is shown at, it leans by the "
      "angle asked, and it comes back upright to the place it was taken from",
      not pour.get("problems") and np.abs(pour["shown"]["top"] - [0.30, -0.15, 0.09]).max() < 1e-3 and abs(pour["shown"]["tilt_deg"] - 120) < 0.1
      and np.abs(pour["end"] - [0, 0, 0.001]).max() < 5e-4 and pour["upright"] > 1 - 1e-6 and np.hypot(*pour["pad"][:2]) < 5e-4, pour.get("shown"))



def worked(move):
    """Where the middle of the item's top is along its path (every 0.05 s), how far it leans there, and how fast it goes on the longest stretch of even speed."""
    got = carried(arm, move)
    t0, t1 = got["got"]["moves"][0]["t_at"]
    T = [at_time(arm, got["got"], t)["tcp"] @ got["rel"] for t in np.arange(t0, t1 + 1e-6, 0.05)]
    top_ = np.array([x[:3, 3] + x[:3, 2] * move["size_m"][-1] for x in T])
    lean = [math.degrees(math.acos(max(-1.0, min(1.0, x[2, 2])))) for x in T]
    return got, top_, lean, t1 - t0, np.linalg.norm(np.diff(top_, axis=0), axis=1) / 0.05


BRUSH = {**VESSEL, "grip": "top", "to": VESSEL["from"], "at": {"over": [0.30, -0.15, 0.08], "above": 0.059, "hold_s": 10,
                                                               "path": [[-0.02, 0, 0], [0.02, 0, 0], [-0.02, 0, 0], [0.02, 0, 0]]}}
LINE = {**POUR, "at": {**POUR["at"], "hold_s": 4, "path": [[0, -0.03, 0], [0, 0.03, 0.01]]}}
b_, bt, bl, bs, bv = worked(BRUSH)
l_, lt, ll, ls, _ = worked(LINE)
check("plan: an item is worked along a path over the place: it comes down over the first point, goes through the others in straight lines at an even "
      "speed in the time the path is given, held as it is (upright, or leaning for a pour), leaves from the last and comes back to where it was taken from",
      all(np.abs(bt[k] - [0.30 + x, -0.15, 0.139]).max() < 1e-3 for k, x in ((0, -0.02), (len(bt) // 2, 0.0), (-1, 0.02))) and np.ptp(bt[:, 1:], axis=0).max() < 1e-3
      and sum(np.diff(np.sign(np.diff(bt[:, 0])[np.abs(np.diff(bt[:, 0])) > 1e-5])) != 0) == 2 and abs(bs - 10) < 0.2 and max(bl) < 0.1
      and 0.012 < np.median(bv) < 0.0135 and bv.max() < 0.0145
      and np.abs(lt[0] - [0.30, -0.18, 0.09]).max() < 1e-3 and np.abs(lt[-1] - [0.30, -0.12, 0.10]).max() < 1e-3 and abs(ls - 4) < 0.1 and np.abs(np.array(ll) - 120).max() < 0.2
      and all(np.abs(x["end"] - [0, 0, 0.001]).max() < 5e-4 and x["upright"] > 1 - 1e-6 for x in (b_, l_)),
      (bt[[0, len(bt) // 2, -1]].round(4).tolist(), bs, max(bl), float(np.median(bv)), float(bv.max()), lt[[0, -1]].round(4).tolist(), ls, ll[:3]))

room = C.side_room(GRIPPER, {"shape": "cylinder", "size_mm": [30, 60]})
check("plan: a tool that states no pad faces is not given any: a grip from the side is planned with its TCP on the axis and the plan says "
      "that this was not checked; with the pads stated, or from above, it does not",
      ARM.NO_PADS in old["got"]["not_checked"] and ARM.NO_PADS not in side_["got"]["not_checked"]
      and ARM.NO_PADS not in ARM.plan(bare, np.eye(4), [{**VESSEL, "grip": "top"}])["not_checked"], old["got"]["not_checked"])

check("room: what the concept keeps free beside an item held from the side holds the tool as the plan places it, measured on the boxes of its "
      "links: past the item's axis, on the body's side, below the grasp line and across; without the pad middle on the axis the same room "
      "would end at the finger tips",
      side_["past"] <= room["past"] and side_["back"] <= room["back"] and side_["low"] <= room["low"] and side_["wide"] <= room["wide"]
      and room["past"] - side_["past"] < 2 and room["past"] == 19 and room["back"] == 180
      and C.side_room({**GRIPPER, "room_mm": {k: v for k, v in GRIPPER["room_mm"].items() if k != "pads"}}, {"shape": "cylinder", "size_mm": [30, 60]})["past"] == 4
      and old["past"] <= 4, ({k: round(side_[k], 1) for k in ("past", "back", "low", "wide")}, room))

CAP = {"item": "I02.1", "shape": "cylinder", "size_m": [0.026, 0.013], "from": [0.35, 0.10, 0.02], "to": [0.30, -0.20, 0.05], "grip": "top"}
cap, top_bare = carried(arm, CAP), carried(bare, {**VESSEL, "grip": "top"})
room_top, room_cap = (C.tool_room(GRIPPER, {"shape": "cylinder", "size_mm": s}) for s in ([30, 60], [26, 13]))
room_bare = C.tool_room({**GRIPPER, "room_mm": {k: v for k, v in GRIPPER["room_mm"].items() if k != "pads"}}, {"shape": "cylinder", "size_mm": [30, 60]})
check("from above: the TCP lies the pad's half length below the grasp point, so the whole pad face is on the item (15 mm below its top: "
      "faces from the top down to 30 mm); for an item lower than that the TCP stops where the finger tips reach its bottom; a tool that "
      "states no pads holds with its TCP at the grasp point as before; the room the concept keeps free over a seat goes down with it and "
      "holds the tool as the plan places it",
      arm["tip"] == 0.004 and bare["tip"] == 0.0 and ARM.top_pad(arm, 0.045, {}) == 0.015 and abs(ARM.top_pad(arm, 0.0065, {}) - 0.0025) < 1e-12
      and ARM.top_pad(bare, 0.045, {}) == 0.0 and ARM.top_pad(arm, 0.003, {}) == 0.0
      and abs(cap["pad"][2] - 0.0125) < 5e-4 and np.hypot(*cap["pad"][:2]) < 5e-4 and cap["low"] <= 6.5 + 0.5 and np.abs(cap["end"] - [0, 0, 0.001]).max() < 5e-4
      and abs(top_bare["pad"][2]) < 5e-4 and top["low"] <= 19 and top_bare["low"] <= 4
      and room_top["fingers"][2:] == [-34, 0] and room_top["body"][2:] == [0, 165] and room_bare["fingers"][2:] == [-19, 15] and room_bare["body"][2:] == [15, 180]
      and room_cap["fingers"][2:] == [-13, 21] and room_cap["body"][2:] == [21, 186] and room_top["fingers"][:2] == room_bare["fingers"][:2],
      ({k: (v.get("pad"), v.get("low")) for k, v in (("top", top), ("cap", cap), ("bare", top_bare))}, room_top, room_cap, room_bare))

FLAT = {"item": "I05.1", "shape": "box", "size_m": [0.05, 0.04, 0.02], "from": [0.35, 0.10, 0.02], "to": [0.30, -0.20, 0.02], "grip": "top"}
apart_ = lambda P: float(np.linalg.norm(np.asarray(P["left_finger"])[:3, 3] - np.asarray(P["right_finger"])[:3, 3]))  # noqa: E731
shut_ = apart_(ARM.fk(arm, arm["home"], ARM.grip_value(arm, 0.04)))
rim_ = lambda high: lambda P, item, m: "a rim" if item is None and abs(apart_(P) - shut_) < 1e-4 and P["tcp"][2, 3] < high else None  # noqa: E731
plain_, over_, deep_ = (ARM.plan(arm, np.eye(4), [FLAT], hits=rim_(z)) for z in (0.0, 0.0265, 0.2))
z_of = lambda got: at_time(arm, got, got["holds"][0]["t0"])["tcp"][2, 3]  # noqa: E731
check("plan: the grip goes up by whole millimetres until the closed fingers clear what stands round the item, no further; it stays when no height helps",
      "raised_m" not in plain_["moves"][0] and abs(z_of(plain_) - 0.024) < 1e-3 and abs(over_["moves"][0].get("raised_m", 0) - 0.003) < 1e-9
      and abs(z_of(over_) - z_of(plain_) - 0.003) < 1e-4 and "raised_m" not in deep_["moves"][0], [(x["moves"], z_of(x)) for x in (plain_, over_, deep_)])

STACK = {"shape": "cylinder", "size_m": [0.028, 0.065], "grip": "top", "grip_below_top": 0.014}
LOW = {"shape": "box", "size_m": [0.05, 0.04, 0.01], "grip": "top", "grip_below_top": 0.015}
wide_, slim_ = (ARM.pads_on(arm, STACK, [0.028, 0.061], [["I04.1", w, 0.051, 0.014]]) for w in (0.029, 0.028))
low_ = ARM.pads_on(arm, LOW, [0.04, 0.01], [])
span_top, span_side = ARM.pad_span(arm, STACK), ARM.pad_span(arm, {**STACK, "grip": "side"})
check("pad faces: the plan says when they close on something that stands on the item and is wider than it (which, how wide, how much of the "
      "faces), and when their middle lies above a low item (how far, how much of them is on it); a rider that is not wider, an item alone, "
      "a grip with the cup or the rods and a tool without pad faces say nothing; from the side the faces are as high as they are wide",
      wide_ == {"closes_on": [{"item": "I04.1", "wide_mm": 29.0, "over_mm": 14.0}], "item_wide_mm": 28.0, "of_mm": 30.0} and slim_ is None
      and low_ == {"above_top_mm": 9.0, "on_item_mm": 6.0, "of_mm": 30.0} and ARM.pads_on(arm, STACK, [0.028, 0.061], []) is None
      and all(ARM.pads_on(arm, {**STACK, "grip": g}, [0.028, 0.061], [["I04.1", 0.029, 0.051, 0.014]]) is None for g in ("suction", "rods"))
      and ARM.pads_on(bare, STACK, [0.028, 0.061], [["I04.1", 0.029, 0.051, 0.014]]) is None
      and abs(span_top[0] - 0.036) < 1e-9 and abs(span_top[1] - 0.066) < 1e-9 and abs(span_side[0] - 0.041) < 1e-9 and abs(span_side[1] - 0.061) < 1e-9
      and "close on I04.1 (29 mm wide, 14 of their 30 mm)" in ARM.pads_words(wide_) and "9 mm above the top of the item: 6 of their 30 mm" in ARM.pads_words(low_)
      and ARM.pads_words(None) == "", (wide_, slim_, low_, span_top, span_side))
LONG = {"item": "I07.1", "shape": "box", "size_m": [0.04, 0.115, 0.03], "grip": "side", "grip_below_top": 0.012, "from": [0.4, 0.0, 0.2], "to": [0.45, 0.1, 0.2]}
long_, short_ = ARM.side_pad(arm, LONG), ARM.side_pad(arm, {**LONG, "size_m": [0.03, 0.02, 0.03]})
got_ = ARM.plan(arm, np.eye(4), [LONG])
tcp_ = at_time(arm, got_, got_["holds"][0]["t0"])["tcp"] if got_["holds"] else np.eye(4)
check("a grip from the side: the middle of the pads on the middle of a short item; a box so long that its end would reach the linkage is held by that "
      "end, as far in as the fingers are deep",
      short_ == arm["pad"] and abs(0.115 / 2 + long_ - arm["depth_m"]) < 1e-12 and arm["depth_m"] > 0 and not got_["problems"]
      and abs(abs((tcp_[:3, 3] - LONG["from"]) @ tcp_[:3, 2]) - abs(long_)) < 1e-3, (long_, short_, arm["depth_m"], got_["problems"]))
T_ = ARM._down(np.eye(4), [0.35, 0.1, 0.3], 0, True, arm["pad"])
seed_ = ARM.ik(arm, T_, ARM._toward(arm, np.eye(4), [0.35, 0.1, 0.3]))
ways_ = list(ARM._postures(arm, T_, seed_, True))
check("a blocked move from the side is tried in the other postures of the arm too: each puts the tool at the same place, the plain one comes first, "
      "and a move that is not blocked is planned in that one alone",
      list(ARM._postures(arm, T_, seed_, False)) == [seed_] and ways_[0] == seed_ and len(ways_) > 2
      and all(np.abs(np.array(ARM.fk(arm, q)["tcp"]) - T_).max() < 2e-2 for q in ways_) and ways_ == list(ARM._postures(arm, T_, seed_, True)), len(ways_))
fast_ = ARM.pads_on(arm, STACK, [0.028, 0.061], [["I04.1", 0.029, 0.051, 0.014, True]])
only_ = ARM.pads_on(arm, {**STACK, "size_m": [0.028, 0.105], "grip_below_top": 0.015}, [0.028, 0.061], [["I04.1", 0.029, 0.061, 0.044, True]])
check("pad faces: a wider rider the design says is locked on the item is passed, not closed on (the two are one body for the gripper), with how "
      "much of the faces is on the item itself; faces that lie on the locked rider alone hold nothing, and the row says so; a rider that is "
      "not locked reads as before",
      fast_ == {"passes": [{"item": "I04.1", "wide_mm": 29.0, "over_mm": 14.0}], "item_wide_mm": 28.0, "on_item_mm": 25.0, "of_mm": 30.0}
      and "pass I04.1 (29 mm wide), which is locked on the item, and close on the item under it (28 mm wide): 25 of their 30 mm are on the item"
      in ARM.pads_words(fast_) and "closes_on" not in fast_
      and only_["on_item_mm"] == 0.0 and only_["passes"][0]["over_mm"] == 30.0 and "so nothing of them holds it" in ARM.pads_words(only_)
      and ARM.pads_on(arm, STACK, [0.028, 0.061], [["I04.1", 0.029, 0.051, 0.014, False]]) == wide_, (fast_, only_))


def self_test(model, robot, x, move):
    kin = robot["kinematics"]
    kin = {**kin, "tool": {**kin["tool"], "pads_mm": model["pads"]}} if model["pads"] else kin
    entry = {"name": "system", "arm": {"kinematics": kin, "joints": x["got"]["joints"], "frames": x["got"]["frames"], "pose_m": np.eye(4).tolist()},
             "items": [{"id": move["item"], "shape": move["shape"], "size_m": move["size_m"], "pose_m": SY.spot(*move["from"])}],
             "holds": [{"item": move["item"], "link": x["hold"]["link"], "t0": x["hold"]["t0"], "t1": x["hold"]["t1"], "pose": x["hold"]["pose"]}]}
    return IM.selftest(entry)


s_side, s_top, s_old = (self_test(m, r, x, {**VESSEL, "grip": g}) for m, r, x, g in ((arm, ROBOT, side_, "side"), (arm, ROBOT, top, "top"), (bare, BARE, old, "side")))
check("runner: the pads the simulator gives the fingers are those of the tool, and its test before a run finds the item between them on its "
      "axis, from above and from the side; the plan that holds from the side with the tips is named by the same test (the counterexample "
      "of the dropped vessel)",
      IM.arm_model({"kinematics": {**ROBOT["kinematics"], "tool": {**ROBOT["kinematics"]["tool"], "pads_mm": {"above_grasp": 24, "across": 10}}},
                    "joints": side_["got"]["joints"], "frames": side_["got"]["frames"], "pose_m": np.eye(4).tolist()})["grasp"]["pad_size_m"][1:] == [0.01, 0.024]
      and s_side["grips"][0]["off_axis_mm"] < 0.5 and s_top["grips"][0]["off_axis_mm"] < 0.5 and not s_side["problems"] and not s_top["problems"]
      and abs(s_old["grips"][0]["off_axis_mm"] - 15) < 0.5 and any("off the item's axis" in w for w in s_old["problems"]),
      (s_side["grips"], s_side["problems"], s_old["grips"], s_old["problems"]))

MODS = [{"id": "M01", "name": "station", "needs_cad": True, "seats": [{"id": "S01", "item": "I01"}, {"id": "S02", "item": "I01"}]},
        {"id": "M02", "name": "arm", "asset": {"robot": "ufactory_xarm6", "at": {"x": 0.0, "y": 0.0, "z": 0.0}}, "seats": [{"id": "S09", "item": "I01"}]}]


def op(i, kind, **more):
    return {"id": f"O{i:02d}", "step": i, "kind": kind, "text": "", **more}


WHOLE = [op(1, "act", module="M01", motions=["clamp"]), op(2, "transfer", by="M02", item="I01", **{"from": "S09", "to": "S01"}),
         op(3, "act", module="M01", motions=["clamp"]), op(4, "act", module="M01", item="I01", **{"from": "S01"}, motions=["shake"]),
         op(5, "act", module="M01", motions=["clamp"]), op(6, "transfer", by="M02", item="I01", **{"from": "S01", "to": "S09"})]
d_whole, d_bare = {"modules": MODS, "operations": WHOLE}, {"modules": MODS, "operations": [WHOLE[1], WHOLE[3], WHOLE[5]]}
hw, hb = FLOW.handovers_of(d_whole, "M01"), FLOW.handovers_of(d_bare, "M01")
check("contract: open, transfer, close, work, open, retrieve: the module that owns the seat gets its own operations as before and, beside them, "
      "the hand-overs of the arm at its seats with the operation of its own before and after each; without the opening and the closing the "
      "hand-over stands with no operation of the module before it; the arm's module and a module without such a seat get none",
      [o["id"] for o in FLOW.times_of(d_whole, "M01")[0]] == ["O01", "O03", "O04", "O05"] and [o["id"] for o in FLOW.times_of(d_whole, "M02")[0]] == ["O02", "O06"]
      and [(h["id"], h["does"], h["seat"], h["by"], h["after"], h["before"]) for h in hw] == [("O02", "sets", "S01", "M02", "O01", "O03"), ("O06", "takes", "S01", "M02", "O05", None)]
      and [(h["id"], h["after"], h["before"]) for h in hb] == [("O02", None, "O04"), ("O06", "O04", None)]
      and [h["id"] for h in FLOW.handovers_of(d_whole, "M02")] == [] and FLOW.handovers_of({"modules": MODS, "operations": [WHOLE[3]]}, "M01") == [], (hw, hb))

PLACED = {"modules": [{"id": "M01", "components": [
    {"id": "C01", "name": "holder", "shape": "box", "size_mm": [80, 80, 40], "at": {"x": 0.40, "y": 0.10, "z": 0.0}, "motion": "shake"},
    {"id": "C02", "name": "clamp jaw", "shape": "box", "size_mm": [10, 30, 30], "at": {"x": 0.40, "y": 0.135, "z": 0.04}, "motion": "clamp"},
    {"id": "C03", "name": "cover", "shape": "box", "size_mm": [60, 60, 5], "at": {"x": 0.40, "y": 0.10, "z": 0.15}, "motion": "cover slide"},
    {"id": "C05", "name": "hood", "shape": "box", "size_mm": [120, 120, 200], "at": {"x": 0.40, "y": 0.10, "z": 0.0}, "motion": "hood slide"},
    {"id": "C04", "name": "post", "shape": "box", "size_mm": [20, 20, 60], "at": {"x": 0.20, "y": -0.30, "z": 0.0}}]}, MODS[1]]}
MOVE = {"n": 1, "by": "M02", "item": "I01.1", "shape": "cylinder", "size_m": [0.028, 0.061], "grip": "top", "grip_below_top": 0.015,
        "from": [0.30, -0.20, 0.0], "to": [0.40, 0.10, 0.02], "others": []}
got = REACH.plan_concept(PLACED, [MOVE], ROOT / "robots")
away = {a["component"]: a for a in got["rows"][0].get("away") or []}
ways = [("O02", got["rows"][0])]
check("stage 1: the planner says for every row which moving parts it took as moved out of the way, and which of them only carries the seat; a "
      "part that must give way and that no operation of its module moves is a missing action; with the operations that open it, or for a "
      "part that carries the seat, nothing is missing; a part that does not move is never taken away",
      set(away) == {"C01", "C02", "C03", "C05"} and away["C01"]["carries"] and not away["C02"]["carries"] and not away["C03"]["carries"]
      and not away["C05"]["carries"] and ("M01 C05 hood", "M01", "hood slide") in C.unfreed({"operations": WHOLE}, ways)
      and away["C02"] == {"name": "M01 C02 clamp jaw", "module": "M01", "component": "C02", "motion": "clamp", "carries": False}
      and set(C.unfreed({"operations": [WHOLE[1], WHOLE[3]]}, ways)) == {("M01 C02 clamp jaw", "M01", "clamp"), ("M01 C03 cover", "M01", "cover slide"), ("M01 C05 hood", "M01", "hood slide")}
      and C.unfreed({"operations": WHOLE}, ways)[("M01 C03 cover", "M01", "cover slide")] == ["O02"] and len(C.unfreed({"operations": WHOLE}, ways)) == 2
      and C.unfreed({"operations": [*WHOLE, op(7, "act", module="M01", motions=["cover slide", "hood slide"])]}, ways) == {}
      and len(C.unfreed({"operations": [*WHOLE, op(7, "act", module="M09", motions=["cover slide", "hood slide"])]}, ways)) == 2, (got["rows"], got["away"]))

MODEL = {"joints": {"clamp_rod": {"name": "clamp release", "type": "prismatic", "parent": "base", "child": "clamp_rod"},
                    "vial_clamp": {"name": "vial clamp", "type": "prismatic", "parent": "table", "child": "vial_clamp"},
                    "pin": {"name": "pin slide", "type": "prismatic", "parent": "table", "child": "pin"},
                    "table": {"name": "table mount", "type": "fixed", "parent": "base", "child": "table"},
                    "pad": {"name": "pad mount", "type": "fixed", "parent": "vial_clamp", "child": "pad"}}}
KNOWN = {"clamp release": {"actuated": True}, "vial clamp": {"actuated": True, "mimic": {"joint": "clamp release", "multiplier": 0.39}},
         "pin slide": {"actuated": False}}
LOOSE = [{"joint": "clamp release", "to": 0.0155, "start_s": 0.0}, {"joint": "clamp release", "to": 0.0, "after": 0}]
BOUND = [{"joint": "clamp release", "to": 0.0155, "operation": "O01"}, {"joint": "clamp release", "to": 0.0, "operation": "O03"}]
g_loose, g_bound = SY.gives_way(MODEL, KNOWN, LOOSE, "vial_clamp"), SY.gives_way(MODEL, KNOWN, BOUND, "pad")
g_pin, g_rod = SY.gives_way(MODEL, KNOWN, BOUND, "pin"), SY.gives_way(MODEL, KNOWN, BOUND, "clamp_rod")
w_loose = SY.blocked_words({"module": "M04", "body": "vial_clamp", **g_loose, "at": 0.0}, "O14")
w_bound = SY.blocked_words({"module": "M04", "body": "pad", **g_bound, "at": 0.0}, "O14")
w_pin = SY.blocked_words({"module": "M04", "body": "pin", **g_pin, "at": 0.0}, "O14")
check("system: of a body in the way of another module's operation the replay says how it comes to move: driven by a joint of its module, "
      "coupled to one (mimic), or by contact only; with the operations that move it, or that none does and how many steps of the module's "
      "sequence name no operation (never played); a body no joint moves is not one that gives way",
      g_loose == {"joint": "vial clamp", "follows": "clamp release", "how": "mimic", "operations": [], "unbound": 2}
      and g_bound == {"joint": "vial clamp", "follows": "clamp release", "how": "mimic", "operations": ["O01", "O03"], "unbound": 0}
      and g_rod == {"joint": "clamp release", "how": "driven", "operations": ["O01", "O03"], "unbound": 0}
      and g_pin == {"joint": "pin slide", "how": "passive", "operations": [], "unbound": 0}
      and SY.gives_way(MODEL, KNOWN, BOUND, "table") is None and SY.gives_way(MODEL, KNOWN, BOUND, "base") is None
      and "no operation of the batch moves that joint (2 steps of the motion sequence of M04 move it and name no operation: they are never played)" in w_loose
      and "the process lacks the operation of M04 that frees the seat before O14" in w_loose
      and "the batch moves in O01, O03" in w_bound and "must come before O14" in w_bound
      and "moves by contact only" in w_pin and "not supported" in w_pin, (g_loose, g_bound, g_pin, g_rod, w_loose))

import tempfile  # noqa: E402

AF, RI = FLOW.AF, FLOW.RI
md = Path(tempfile.mkdtemp(prefix="cadtwin_motion_")).resolve() / "M01_clamp" / "opus"
(md / "work").mkdir(parents=True)
(md / "logs").mkdir()
RI.write_json(md / "work" / "contract.json", {"schema": "rigid_contract.v2"})
table = md / "logs" / "set_1.json"
RI.write_json(table, {"schema": AF.MEASURE_SCHEMA, "module": "M01_clamp", "reopen": ["actuated"], "change": True,
                      "answers": [{"rule": "actuated", "joints": ["pin slide"], "answer": "passive", "text": "", "answered_by": "person"}]})


def asked(code, args, env):
    for part in ("kinematics", "dynamics"):
        RI.write_json(Path(args[2]) / f"{part}.json", {"questions": [{"id": "D01", "rule": "actuated", "targets": ["pin slide", "lid"]}] if part == "dynamics" else []})
    return {"files": []}


keep = AF._mcp, RI.build_inventory
AF._mcp, RI.build_inventory = asked, lambda md_, contract: (md_ / "work" / "inventory.json", None)
try:
    AF.start_measure(md, table, lambda *a, **k: None)
    said = ""
except SystemExit as e:
    said = str(e)
AF._mcp, RI.build_inventory = keep
check("set: whether a joint is driven is not a value `sim --set` changes; the command stops with nothing changed, names the supported way "
      "(`sim <module> --reply`), leaves no measurement round behind and so writes no decision",
      said.startswith("Nothing was changed. No value of the model answers to: actuated of pin slide") and "is not a value --set changes" in said
      and "sim <module> --reply" in said and AF.measurements(md) == [] and not (md / "roundm1").exists()
      and len(list((md / "work").glob("roundm1_not_applied_*"))) == 1, said)

md2 = Path(tempfile.mkdtemp(prefix="cadtwin_motion_")).resolve() / "M03_post" / "opus"
for d in ("work", "logs", "result", "result_before_m1", "roundm1"):
    (md2 / d).mkdir(parents=True)
RI.write_json(md2 / "work" / "contract.json", {"schema": "rigid_contract.v2"})
RI.write_json(md2 / "logs" / "set_2.json", {"schema": AF.MEASURE_SCHEMA, "module": "M03_post", "reopen": ["limits"],
                                            "answers": [{"rule": "limits", "joints": ["plunger"], "answer": [-0.004, 0.0], "text": "", "answered_by": "document"}]})


def asked2(code, args, env):
    if code == AF.MCP_QUESTIONS:
        for part in ("kinematics", "dynamics"):
            RI.write_json(Path(args[2]) / f"{part}.json", {"questions": [{"id": "K01", "rule": "limits", "targets": ["plunger"]}] if part == "kinematics" else []})
        return {"files": []}
    return {"applied": 1, "rejected": 0}


keep = AF._mcp, RI.build_inventory, RI.move_aside
AF._mcp, RI.build_inventory = asked2, lambda md_, contract: (md_ / "work" / "inventory.json", None)
try:
    got2 = AF.start_measure(md2, md2 / "logs" / "set_2.json", lambda *a, **k: None)
    RI.move_aside = lambda src, dst: (_ for _ in ()).throw(SystemExit(f"Could not move {src}: in use"))
    (md2 / "result").mkdir()
    try:
        AF.start_measure(md2, md2 / "logs" / "set_2.json", lambda *a, **k: None)
        said3 = ""
    except SystemExit as e:
        said3 = str(e)
finally:
    AF._mcp, RI.build_inventory, RI.move_aside = keep
src, dst = md2 / "result", md2 / "result_before_m1"
try:
    RI.move_aside(src, dst)
    said4 = ""
except SystemExit as e:
    said4 = str(e)
check("measure: the round takes the next number no log and no folder of the model has (m2 beside a kept result_before_m1 and a "
      "roundm1 left half way); a round whose result could not move goes aside whole; a name that is taken is said as such",
      got2 == "m2" and AF.measurements(md2) == ["m2"] and (md2 / "roundm2" / "DONE").exists() and (md2 / "result_before_m2").is_dir()
      and (md2 / "result_before_m1").is_dir() and (md2 / "roundm1").is_dir()
      and said3.startswith("Could not move") and not (md2 / "roundm3").exists() and len(list((md2 / "work").glob("roundm3_not_applied_*"))) == 1
      and AF.measurements(md2) == ["m2"] and (md2 / "result").is_dir()
      and "is there already" in said4 and "in use" not in said4 and src.is_dir()
      and AF.next_round(md2, "c", AF.corrections(md2)) == "c1" and AF.next_round(md2 / "none", "c", []) == "c1"
      and AF.next_round(md2, "m", []) == "m3", (got2, said3, said4))

spec = importlib.util.spec_from_file_location("check_cad", ROOT / "2_cad" / "check_cad.py")
CC = importlib.util.module_from_spec(spec)
spec.loader.exec_module(CC)
T8 = {"parts": [{"id": "P001", "name": "jaw"}], "explain": {"summary": "s", "motions": [{"name": "clamp", "type": "prismatic", "parts": ["P001"]},
                                                                                         {"name": "orbit", "type": "other", "parts": ["P001"]}],
      "steps": [{"n": 1, "operation": None, "motion": "clamp", "to": 5}, {"n": 2, "operation": "O15", "motion": "orbit"},
                {"n": 3, "operation": None, "motion": "clamp", "to": 0}]}}
K8 = {"motions": ["clamp", "orbit"], "operations": [{"id": "O15"}], "handovers": [{"id": "O14", "by": "M06", "seat": "S04", "does": "sets"}]}


def never(t=T8, k=K8):
    out = CC.told(t, ["jaw"], k)
    return out["motions_never_played"], next(r for r in CC.review(out, t)[0] if r["id"] == "motion")["status"]


bound = {**T8, "explain": {**T8["explain"], "steps": [{**s, "operation": "O15"} if s["n"] == 1 else s for s in T8["explain"]["steps"]]}}
check("CAD check: in a module others hand items to, a motion that only steps without an operation move is listed as never played and leaves the "
      "motion criterion open (not failed); once a step of an operation moves it, or when nobody hands an item to the module, it is not listed",
      never() == (["clamp"], "unknown") and never(bound)[0] == [] and never(k={**K8, "handovers": []})[0] == [], (never(), never(bound)))

import video as VIDEO  # noqa: E402

E9 = {"moves": [{"start_s": 10.0, "seconds": 2.0}, {"start_s": 3600.0, "seconds": 5.0}], "expect": [{"t": 1800.0}], "items": [{"id": "I01"}], "seconds": 3700.0}
A9 = {"t": [0.0, 20.0, 21.0, 3000.0], "q": [[0.0, 0.0], [0.0, 0.0], [0.5, 0.0], [0.5, 0.0]]}
q9 = IM.quiet_spans(E9, [A9], t_end=IM.REST + 3700.0 + IM.END_REST)
R9, B9, F9 = IM.REST, IM.IDLE["before_s"], IM.IDLE["after_s"]
want9 = [(21.0 + R9 + F9, 1800.0 + R9 - B9), (1800.0 + R9 + IM.SET_WAIT_S + F9, 3600.0 + R9 - B9)]
check("idle skip: the stretches between moves, arm motions and expected places (a margin after each, a shorter one before the next) are quiet, "
      "a pose the arm holds without change included; no quiet stretch holds a move, an arm motion or an expected place; a short gap is not quiet",
      all(any(abs(a - x) < 1e-9 and abs(b - y) < 1e-9 for a, b in q9) for x, y in want9)
      and not any(a < R9 + e < b for a, b in q9 for e in (10.0, 12.0, 20.0, 21.0, 1800.0, 3600.0, 3605.0))
      and IM.quiet_spans({"moves": [{"start_s": 1.0, "seconds": 1.0}, {"start_s": 6.0, "seconds": 1.0}]}) == [], q9)
P9, end9 = IM.schedule([{"name": n, **({"played": True} if n == "slide" else {})} for n in ("slide", *"abcdefghi")])
check("the test of a module moves each joint alone, without those the batch moves, and none of that time is skipped as idle",
      [[m["name"] for m in g] for _, g in P9] == [[n] for n in "abcdefghi"] and IM.quiet_spans({}, t_end=end9) != [] and IM.quiet_spans({}, t_end=end9, plan=P9) == [], (P9, end9))


def plates(*boxes):  # one mesh of boxes, each its own piece
    V = np.array([[(lo, hi)[k >> 2 & 1][0], (lo, hi)[k >> 1 & 1][1], (lo, hi)[k & 1][2]] for lo, hi in boxes for k in range(8)], float)
    F = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
    return V, np.concatenate([F + 8 * k for k in range(len(boxes))])


CARRIAGE, EYE, DEVICE = [(np.array([0.4, 0.4, 0.4]), np.array([0.6, 0.6, 0.6]))], np.array([0.5, -3.0, 0.5]), np.ones(3)
V10, F10 = plates(((0, 0, 0), (1, 0.01, 1)), ((0, 0.02, 0.47), (1, 0.05, 0.53)), ((0, 0.99, 0), (1, 1, 1)), ((0.35, 0.1, 0.35), (0.65, 0.2, 0.65)))
C10 = IM.covers(V10, F10, CARRIAGE, EYE, DEVICE).reshape(4, 12)
V11, F11 = plates(((0, 0, 0), (1, 1, 1)))
C11 = IM.covers(V11, F11, CARRIAGE, EYE, DEVICE)
check("covers: of what stands before a carriage only the wide panel is left out of the picture, not a beam, a motor or the panel behind it; of a housing in one "
      "piece the side the camera looks through; nothing when nothing moves in it",
      C10.all(axis=1).tolist() == [False] * 4 and C10[0].any() and not C10[1:].any() and C11.sum() == 2 and np.allclose(V11[F11[C11]][..., 1], 0)
      and not IM.covers(V10, F10, [], EYE, DEVICE).any(), (C10.sum(axis=1).tolist(), C11.tolist()))


def seen(lo, hi, aspect):  # how far out in the picture the corners of a box are: 1 is its edge
    eye, at = IM.framing(np.array(lo), np.array(hi), aspect)
    f = (at - eye) / np.linalg.norm(at - eye)
    r = np.cross(f, [0, 0, 1]) / np.linalg.norm(f[:2])
    P = np.array([[a, b, c] for a in (lo[0], hi[0]) for b in (lo[1], hi[1]) for c in (lo[2], hi[2])]) - eye
    return max(np.abs(P @ r / (P @ f)).max() / 0.6, np.abs(P @ np.cross(r, f) / (P @ f)).max() * aspect / 0.6)


SEEN = [seen(*x) for x in (((-0.1, -0.1, 0), (0.6, 0.6, 0.9), 16 / 9), ((0, 0, 0), (4, 1, 0.3), 16 / 9), ((0, 0, 0), (0.1, 0.1, 3), 4 / 3))]
check("view: the camera takes in the whole of a tall cabinet, of a long table and of a column, and fills the picture with it", all(abs(x - 0.85) < 0.001 for x in SEEN), SEEN)
I4 = np.eye(4).tolist()
M4 = np.eye(4)
M4[0, 3] = 0.01
check("idle skip: a body that still moved between the last two frames keeps the physics stepping; bodies that did not move let it skip",
      IM.at_rest({"a": [I4, I4], "b": [I4]}, 15) and not IM.at_rest({"a": [I4, M4.tolist()]}, 15))
check("idle skip: a time of the run maps into its video without the skipped stretches (inside one, to where it began)",
      VIDEO.shown_s(100.0, [[10.0, 40.0], [50.0, 60.0]]) == 60.0 and VIDEO.shown_s(30.0, [[10.0, 40.0]]) == 10.0 and VIDEO.shown_s(5.0, [[10.0, 40.0]]) == 5.0
      and VIDEO.shown_s(5.0, None) == 5.0)

HANG = ARM.base_pose({"x": 0.0, "y": 0.0, "z": 0.75, "roll_deg": 180})
ON = {"item": "I06.1", "shape": "cylinder", "size_m": [0.028, 0.061], "from": [0.30, 0.10, 0.0], "to": [0.25, -0.25, 0.0]}
hung, upright = ARM.plan(arm, HANG, [ON]), ARM.plan(arm, ARM.base_pose({"x": 0.0, "y": 0.0, "z": 0.75}), [ON])
f_hung = next(f for f in hung["frames"] if f[0] >= hung["holds"][0]["t0"]) if hung["holds"] else None
T_hung = np.asarray(HANG) @ np.asarray(ARM.fk(arm, f_hung[1:-1], f_hung[-1])["tcp"]) if f_hung else np.eye(4)
check("asset: the base of an arm that hangs from a beam is turned about its own x axis (`roll_deg` 180) before its yaw; planned from there, "
      "the arm 0.75 m over the bench takes an item from the bench with its tool pointing down, which the same arm standing upright there cannot",
      np.allclose(HANG, [[1, 0, 0, 0], [0, -1, 0, 0], [0, 0, -1, 0.75], [0, 0, 0, 1]])
      and np.allclose(ARM.base_pose({"x": 1, "y": 2, "z": 3, "yaw_deg": 90, "roll_deg": 180})[:3], [[0, 1, 0, 1], [1, 0, 0, 2], [0, 0, -1, 3]])
      and hung["problems"] == [] and abs(T_hung[2, 2] + 1) < 1e-6 and np.allclose(T_hung[:2, 3], ON["from"][:2], atol=1e-3)
      and upright["problems"] != [], (hung["problems"], upright["problems"], T_hung.round(3)))


def link_of_three():
    import tempfile
    import xml.etree.ElementTree as ET

    import trimesh
    AR = SY.add_robot()
    with tempfile.TemporaryDirectory() as tmp:
        top = Path(tmp)
        for n, z in enumerate((0.0, 0.3, 0.6)):
            trimesh.creation.box((0.1, 0.1, 0.3)).apply_translation((0, 0, z + 0.15)).export(top / f"p{n}.stl")
        def link(k):
            return ET.fromstring("<link name='a'>" + "".join(f"<visual><geometry><mesh filename='p{n}.stl'/></geometry></visual>" for n in range(k)) + "</link>")
        one, three = (AR.visual(link(k), top, top / "x.urdf", {}) for k in (1, 3))
        carried = ARM.with_tool({"kinematics": {"flange": "f"}}, {"id": "g", "folder": "", "tool": {"name": "g"}, "kinematics": {"mount": {}, "meshes": {"a": three}}})
        return one, three, [ARM.link_mesh(top, m)[0] for m in (one, three, carried["kinematics"]["tool"]["meshes"]["a"])], REACH.slabs(top, {"a": three})["a"]


one_, three_, pts_, slabs_ = link_of_three()
check("link: one the maker draws with several meshes keeps all of them (`more`), in its picture, in its boxes and on a gripper; one drawn with a "
      "single mesh has its record as before",
      "more" not in one_ and [x["file"] for x in ARM.mesh_rows(three_)] == ["p0.stl", "p1.stl", "p2.stl"]
      and [round(float(np.ptp(P[:, 2])), 3) for P in pts_] == [0.3, 0.9, 0.9]
      and abs(max(hi[2] for _, hi in slabs_) - min(lo[2] for lo, _ in slabs_) - 0.902) < 1e-3, (one_, three_, slabs_))
TALL = ARM.load(json.loads((ROOT / "robots" / "doosan_robotics_m1013" / "robot.json").read_text(encoding="utf-8")))
TALL_BOXES, AT_ = REACH.link_boxes(ROOT / "robots" / "doosan_robotics_m1013"), ARM.base_pose({"x": 1.0, "y": 1.0, "z": 0.95, "yaw_deg": 90})
high_, low_, none_ = (REACH.rest(TALL, AT_, TALL_BOXES, [], z) for z in (None, 2.3, 1.0))
top_ = max(float(X[:, 2].max()) for X in REACH.arm_points(TALL, AT_, TALL_BOXES, low_[0]).values()) if low_[0] else 9.0
check("rest: an arm whose record states no rest pose stands straight up with every joint at zero; where that reaches through the ceiling of the "
      "space it waits folded, its tool straight down, under the ceiling; with no ceiling it keeps its own pose, and where nothing fits it says why",
      high_ == (None, None) and "above the space (2300 mm)" in low_[1] and top_ <= 2.301
      and abs((np.asarray(AT_) @ np.asarray(ARM.fk(TALL, low_[0])["tcp"]))[2, 2] + 1) < 1e-3
      and none_[0] is None and "above the space (1000 mm)" in none_[1], (high_, low_, none_, top_))


def arm_entry(name, module, base, got):
    kin = {**ROBOT["kinematics"], "tool": {**ROBOT["kinematics"]["tool"], "pads_mm": arm["pads"]}}
    return {"name": name, "module": module, "kinematics": kin, "joints": got["joints"], "frames": got["frames"], "pose_m": np.asarray(base).tolist()}


BESIDE = ARM.base_pose({"x": 1.0, "y": 0.0, "z": 0.0, "yaw_deg": 90})
ON2 = {**ON, "item": "I06.2", "from": [1.0 - 0.10, 0.30, 0.0], "to": [1.0 + 0.25, 0.25, 0.0]}
other = ARM.plan(arm, BESIDE, [ON2])
GB_ = ROBOT["kinematics"]["tool"]["mount"]["child"]
two = {"name": "system", "arms": [arm_entry("M04_x6", "M04", HANG, hung), arm_entry("M07_x6", "M07", BESIDE, other)],
       "items": [{"id": m["item"], "shape": m["shape"], "size_m": m["size_m"], "pose_m": SY.spot(*m["from"])} for m in (ON, ON2)],
       "holds": [{**{k: g["holds"][0][k] for k in ("item", "link", "t0", "t1", "pose")}, "arm": n} for g, n in ((hung, "M04_x6"), (other, "M07_x6"))]}
s_two = IM.selftest(two)
check("runner: an entry with several arms tests each along its own frames, from its own base (one hanging, one turned on the bench), with its "
      "own holds: every item is found between the pads of its own arm and carried to its place; the labels of each arm carry its module",
      other["problems"] == [] and set(s_two.get("arms") or {}) == {"M04_x6", "M07_x6"} and s_two["problems"] == []
      and all(len(v["grips"]) == 1 and v["grips"][0]["off_axis_mm"] < 0.5 and [h["result"] for h in v["holds"]] == ["carried"]
              for v in s_two["arms"].values())
      and [IM.arm_tag(two, a) for a in two["arms"]] == ["M04/", "M07/"] and [IM.hold_label(two, h) for h in two["holds"]] == [f"arm:M04/{GB_}", f"arm:M07/{GB_}"]
      and IM.plantest(two)["problems"] == [] and IM.plantest({**two, "holds": [{**two["holds"][0], "arm": "M99_x6"}]})["problems"] == ["hold of I06.1: no arm M99_x6"],
      (other["problems"], s_two.get("problems"), {k: (v["grips"], v["holds"]) for k, v in (s_two.get("arms") or {}).items()}))

EXT = {"pad_offset_mm": 22, "pads": {"above_grasp": 40, "across": 20}, "below_grasp_mm": 30,
       "boxes": [{"link": "left_finger", "lo_mm": [-10, 0, 10], "hi_mm": [10, 20, 100]}, {"link": "right_finger", "lo_mm": [-10, -20, 10], "hi_mm": [10, 0, 100]}]}
PLATE_ = {"item": "I01.1", "shape": "box", "size_m": [0.1278, 0.0855, 0.02], "from": [0.35, 0.10, 0.0], "to": [0.30, -0.20, 0.0]}
R_EXT = ARM.extend(ROBOT, EXT)
wide = ARM.load(R_EXT)
made = ARM.plan(wide, np.eye(4), [PLATE_])
kin_w = {**R_EXT["kinematics"], "tool": {**R_EXT["kinematics"]["tool"], "pads_mm": arm["pads"]}}
kin_b = {**ROBOT["kinematics"], "tool": {**ROBOT["kinematics"]["tool"], "pads_mm": arm["pads"]}}
ia, ib = (IM.arm_model({"kinematics": k, "joints": [*arm["names"], arm["drive"]], "frames": [[0.0, *arm["home"], 0.0]], "pose_m": np.eye(4).tolist()})
          for k in (kin_b, kin_w))
shift = {f: float(np.linalg.norm(ib["pads"][f][:3, 3] - ia["pads"][f][:3, 3])) for f in ia["pads"]}
check("tool parts: what the design fixes to the tool (`tool_part` of a component: pad offset, pads, finger tip, boxes on the finger links) is taken by "
      "the planner as built: the opening grows by twice the offset, the drive closes further on the same item, the pads and tips are the part's, the "
      "bodies are collision boxes of the finger links, and the 85.5 mm plate is planned; the robot's own record is not changed. The runner's pads "
      "stand that much further out from the fingers",
      abs(wide["opening_m"][0] - 0.1329) < 1e-9 and abs(wide["opening_m"][1] - 0.0456) < 1e-9 and wide["pad"] == 0.02 and wide["tip"] == 0.03
      and abs(ARM.grip_value(wide, 0.0855) - 0.85 * (0.1329 - 0.0855) / (0.1329 - 0.0456)) < 1e-9
      and arm["opening_m"][0] == 0.0889 and ROBOT["kinematics"]["tool"]["opening_mm"]["at_open"] == 88.9 and "finger_boxes" not in ROBOT["kinematics"]["tool"]
      and sorted(ARM.part_boxes(R_EXT)) == ["left_finger", "right_finger"] and ARM.part_boxes(R_EXT)["left_finger"][0][1].tolist() == [0.01, 0.02, 0.1]
      and ARM.extend(ROBOT, None) is ROBOT and ARM.extend(ROBOT, {}) is ROBOT and made["problems"] == [] and len(made["moves"]) == 1
      and all(abs(v - 0.022) < 1e-6 for v in shift.values()) and len(shift) == 2,
      (wide["opening_m"], made["problems"], shift))
DESIGN = {"modules": [{"id": "M02", "components": [{"id": "C01", "source": "existing", "kind": "robot arm"},
                                                  {"id": "C03", "name": "Finger extenders", "source": "make", "kind": "gripper finger extension"}]}]}
STATED = {"modules": [{"id": "M02", "components": [*DESIGN["modules"][0]["components"], {"id": "C04", "tool_part": EXT},
                                                  {"id": "C05", "tool_part": {"boxes": [{"link": "left_finger", "lo_mm": [0, 0, 0], "hi_mm": [1, 1, 1]}]}}]}]}
check("tool parts of a design: the module's components state them (`tool_part`, boxes add up); a made part for the tool that states none is named in the "
      "words of the arm that finds no motion, with what to state, so that it is seen before Isaac Sim; a module without such a part adds nothing",
      SY.tool_parts(DESIGN, "M02") is None and SY.tool_parts(STATED, "M02")["pad_offset_mm"] == 22 and len(SY.tool_parts(STATED, "M02")["boxes"]) == 3
      and SY.tool_parts(STATED, "M09") is None and "C03 Finger extenders" in SY.tool_words(DESIGN, "M02") and "tool_part" in SY.tool_words(DESIGN, "M02")
      and SY.tool_words(STATED, "M02") == "" and SY.tool_words({"modules": [{"id": "M02", "components": [{"id": "C01", "kind": "robot arm"}]}]}, "M02") == "",
      SY.tool_words(DESIGN, "M02"))

from scipy.spatial import ConvexHull  # noqa: E402


def hull_of(lo, hi):
    V = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])], float)
    return V.min(0), V.max(0), ConvexHull(V).equations


ext, cable, screw = hull_of([0.1, 0.1, 0.4], [0.125, 0.113, 0.434]), hull_of([0.0, 0.0, 0.0], [0.3, 0.01, 0.01]), hull_of([0.2, 0.2, 0.4], [0.204, 0.204, 0.41])
tool_box = [(np.array([-0.0125, -0.016, 0.071]), np.array([0.0125, -0.003, 0.105]))]
mine = REACH.tool_pieces([ext, cable, screw, None], tool_box)
cloud = np.array([[0.11, 0.105, 0.42], [0.1255, 0.105, 0.42], [0.15, 0.105, 0.42], [0.15, 0.005, 0.005]])
check("system: a part of the tool that the module's CAD draws where it stood (a collision piece the size of a `tool_part` body) is not an obstacle "
      "for the arm that carries it; a cable, a screw and the points outside it stay",
      len(mine) == 1 and mine[0] is ext and REACH.without_pieces(cloud, mine).tolist() == cloud[2:].tolist()
      and REACH.without_pieces(cloud, []).shape == cloud.shape)

import trimesh  # noqa: E402

with tempfile.TemporaryDirectory() as tmp_:
    proj_ = Path(tmp_)
    pkg_ = proj_ / "modules" / "M02_arm" / "model" / "result" / "package"
    (pkg_ / "meshes").mkdir(parents=True)
    for n_, b_ in {"ext": [[0.1, 0.1, 0.4], [0.125, 0.113, 0.471]], "cable": [[0.0, 0.0, 0.0], [0.3, 0.01, 0.01]]}.items():
        trimesh.creation.box(bounds=b_).export(pkg_ / "meshes" / f"{n_}.stl")
    (pkg_ / "m02.urdf").write_text('<robot name="m02"><link name="base">' + "".join(f'<collision><geometry><mesh filename="meshes/{n_}.stl"/></geometry></collision>'
                                                                                   for n_ in ("ext", "cable")) + "</link></robot>", encoding="utf-8")
    rep_ = {"bodies": {"base": {"frame_origin_world_m": [0.0, 0.0, 0.0], "collision_method": "convex_hull_per_leaf"}}}
    (pkg_ / "report.json").write_text(json.dumps(rep_), encoding="utf-8")
    (pkg_ / "grouping.json").write_text(json.dumps({"bodies": [{"name": "base", "parts": ["asm/ext", "asm/cable"]}]}), encoding="utf-8")
    (pkg_.parents[1] / "work").mkdir()
    (pkg_.parents[1] / "work" / "trace.json").write_text(json.dumps({"parts": [{"name": "ext", "component": "C04"}, {"name": "cable", "component": "C01"}]}),
                                                         encoding="utf-8")
    row_ = {"id": "M02", "package": pkg_.relative_to(proj_).as_posix()}

    def part_of(hi_mm):
        return {"modules": [{"id": "M02", "components": [{"id": "C04", "tool_part": {"boxes": [{"link": "left_finger", "lo_mm": [0, 0, 0], "hi_mm": hi_mm}]}}]}]}
    by_record = SY.tool_ghosts(proj_, row_, rep_, part_of([25, 13, 34]))
    (pkg_ / "grouping.json").unlink()
    by_size, by_size2, no_part = (SY.tool_ghosts(proj_, row_, rep_, x) for x in (part_of([25, 13, 34]), part_of([25, 13, 71]), DESIGN))
check("system: the drawn tool parts are told by the CAD record (one collision piece per CAD part, in grouping order, of a `tool_part` component), "
      "the 71 mm extender too, which its 34 mm box does not match; without the record the sizes decide; a module without `tool_part` has none",
      list(by_record) == ["base"] and len(by_record["base"][1]) == 1 and np.allclose(by_record["base"][1][0][1], [0.125, 0.113, 0.471])
      and by_size == {} and list(by_size2) == ["base"] and len(by_size2["base"][1]) == 1 and no_part == {},
      (by_record, by_size, by_size2))

with tempfile.TemporaryDirectory() as tmp_:
    proj_ = Path(tmp_)
    pkg_ = proj_ / "modules" / "M01_arm" / "model" / "result" / "package"
    (pkg_ / "meshes").mkdir(parents=True)
    for n_, b_ in {"bracket": [[0.1, 0.1, 0.4], [0.12, 0.11, 0.45]], "pad": [[0.1, 0.11, 0.4], [0.12, 0.115, 0.41]], "deck": [[0.0, 0.0, 0.0], [0.3, 0.3, 0.01]],
                   "pin": [[0.2, 0.2, 0.01], [0.21, 0.21, 0.03]]}.items():
        trimesh.creation.box(bounds=b_).export(pkg_ / "meshes" / f"{n_}.stl")
    (pkg_ / "m01.urdf").write_text('<robot name="m01">' + "".join(f'<link name="{ln_}">' + "".join(f'<collision><geometry><mesh filename="meshes/{n_}.stl"/></geometry></collision>' for n_ in ms_)
                                                               + "</link>" for ln_, ms_ in (("finger", ("bracket", "pad")), ("base", ("deck", "pin")))) + "</robot>", encoding="utf-8")
    rep_ = {"bodies": {b_: {"frame_origin_world_m": [0.0, 0.0, 0.0], "collision_method": "convex_decomposition"} for b_ in ("finger", "base")}}
    (pkg_ / "report.json").write_text(json.dumps(rep_), encoding="utf-8")
    (pkg_ / "grouping.json").write_text(json.dumps({"bodies": [{"name": "finger", "parts": ["asm/Finger bracket", "asm/Finger pad"]},
                                                              {"name": "base", "parts": ["asm/Deck", "asm/Pin"]}]}), encoding="utf-8")
    (pkg_.parents[1] / "work").mkdir()
    (pkg_.parents[1] / "work" / "trace.json").write_text(json.dumps({"parts": [{"name": "Finger bracket", "component": "C03"}, {"name": "Finger pad", "component": "C03"},
                                                                                {"name": "Deck", "component": "C01"}, {"name": "Pin", "component": "C03"}]}), encoding="utf-8")
    no_boxes = {"modules": [{"id": "M01", "components": [{"id": "C03", "tool_part": {"pad_offset_mm": 15, "pads": {"above_grasp": 6, "across": 20}}}]}]}
    named_ = SY.drawn_tool_parts(pkg_, no_boxes, "M01")
    ghosts_ = SY.tool_ghosts(proj_, {"id": "M01", "package": pkg_.relative_to(proj_).as_posix()}, rep_, no_boxes)
check("system: a body made only of parts of a `tool_part` component is a drawn tool part as a whole, whatever its collision pieces, and without "
      "`boxes` too; a body that mixes them with other parts, without one piece per part, is not told apart",
      named_ == {"finger": [True, True]} and list(ghosts_) == ["finger"] and len(ghosts_["finger"][1]) == 2, (named_, ghosts_))

print(f"\n{sum(ok)} of {len(ok)} checks passed")
sys.exit(0 if all(ok) else 1)
