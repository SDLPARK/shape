import os
import sys
import tempfile
from pathlib import Path

os.environ["SHAPE_REVIEW"] = "off"
TOOL = Path(__file__).resolve().parents[1]
ROOT = TOOL.parent
sys.path[:0] = [str(TOOL), str(ROOT / "2_cad")]
import argparse  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402

import numpy as np  # noqa: E402

import arm as ARM  # noqa: E402
import keep as KEEP  # noqa: E402
import reach as REACH  # noqa: E402

ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="shape_kept_")).resolve()
    KEEP.HOME = tmp / "kept"
    os.environ["SHAPE_KEPT"] = "on"

    # what is kept, and when it is worked out anew
    src, code, made = tmp / "in.txt", tmp / "code.py", []
    src.write_text("a")
    code.write_text("1")

    def ask(on=(src,), good=lambda got: True):
        return KEEP.kept("t", (code,), on, lambda: made.append(1) or {"n": len(made), "x": np.arange(3)}, good)
    first, again = ask(), ask()
    src.write_text("b")
    other = ask()
    src.write_text("a")
    back = ask()
    code.write_text("2")
    newer = ask()
    values = [ask((src, v))["n"] for v in (1, 2, np.arange(3), np.arange(3.0), 1)]
    n = len(made)
    never = [ask((KEEP.NEVER,)), ask((KEEP.NEVER,)), ask((tmp / "gone",)), ask((tmp / "gone",))]
    bad = [ask((src, "bad"), lambda got: False)["n"] for _ in range(2)]
    os.environ["SHAPE_KEPT"] = "off"
    off = ask()
    os.environ["SHAPE_KEPT"] = "on"
    next(KEEP.HOME.glob("t_*.pickle")).write_bytes(b"torn")
    check("kept: the same inputs and code give what was worked out before; another content of a file, another value or other code does not; an input "
          "that cannot be told, a missing file and a bad result are never kept; SHAPE_KEPT=off works it out; a torn file is worked out anew",
          [first["n"], again["n"], other["n"], back["n"], newer["n"]] == [1, 1, 2, 1, 3] and (first["x"] == again["x"]).all()
          and values == [4, 5, 6, 7, 4] and len({x["n"] for x in never}) == 4 and bad[0] != bad[1] and off["n"] > max(bad) and n == 7
          and isinstance(ask()["n"], int), (first, again, other, back, newer, values, n, bad))

    # motions planned ahead on several cores and one after the other
    robot = json.loads((ROOT / "robots" / "ufactory_xarm6" / "robot.json").read_text(encoding="utf-8"))
    model, boxes = ARM.load(robot), REACH.link_boxes(ROOT / "robots" / "ufactory_xarm6")
    post = np.array([[0.42, 0.02 * i, 0.01 * k] for i in range(-2, 3) for k in range(0, 30)], float)
    moves = [{"item": "I01.1", "shape": "cylinder", "size_m": [0.028, 0.061], "grip": "top", "grip_below_top": 0.015,
              "from": [0.35, -0.2, 0.05], "to": [x, 0.2, 0.05]} for x in (0.3, 0.35, 0.4)]

    def plan(workers, kept, collect):
        os.environ["SHAPE_PLAN_WORKERS"], os.environ["SHAPE_KEPT"] = str(workers), kept
        P, row, calls = REACH.Ahead({"post": post}), REACH._row, []
        REACH._row = lambda job: calls.append(1) or row(job)
        try:
            go = lambda: [P.plan(model, np.eye(4).tolist(), m, boxes, [("post", "post", np.eye(4))], [("a thing", post + [0.0, 0.6, 0.0])]) for m in moves]  # noqa: E731
            if collect:
                P.collect = True
                empty = go()
                REACH._row = row  # the workers take it by its name
                P.run()
                REACH._row = lambda job: calls.append(1) or row(job)
                assert all(g["problems"] for g in empty) and not P.collect
            got = go()
            got[0]["frames"] = []  # what a caller does with its copy
            return go(), len(calls)
        finally:
            REACH._row = row
    text = lambda got: json.dumps(got, default=float)  # noqa: E731
    one, n1 = plan(1, "off", False)
    many, n3 = plan(3, "off", True)
    shutil.rmtree(KEEP.HOME, ignore_errors=True)
    stored, ns = plan(3, "on", True)
    later, nl = plan(1, "on", False)
    check("motions: planned ahead on several cores they are the same to the last digit as planned one after the other, none is planned twice, and a "
          "later run takes them all from what is kept", text(one) == text(many) == text(stored) == text(later) and not one[1]["problems"]
          and one[0]["frames"] and (n1, n3, ns, nl) == (3, 0, 0, 0), (n1, n3, ns, nl, [g["problems"] for g in one]))

    # the arm against itself, all pairs of boxes at once and one after the other
    from scipy.spatial.transform import Rotation
    rng, wrong, met = np.random.default_rng(5), 0, 0
    for k in range(1500):
        sets = [(lo, lo + rng.uniform(0.005, 0.08, lo.shape)) for lo in (rng.uniform(-0.1, 0.1, (n, 3)) for n in rng.integers(1, 9, 2))]
        Ta, Tb = np.eye(4), np.eye(4)
        Ta[:3, :3] = Rotation.random(random_state=rng).as_matrix() if k % 3 else np.eye(3)
        Tb[:3, :3] = Rotation.random(random_state=rng).as_matrix() if k % 4 else Ta[:3, :3]
        Tb[:3, 3] = Ta[:3, :3] @ [sets[0][1][0][0] - sets[1][0][0][0], 0, 0] if k % 5 == 0 else rng.uniform(-0.18, 0.18, 3)  # every fifth: faces touch
        each = any(REACH._boxes_meet(Ta, la, ha, Tb, lb, hb) for la, ha in zip(*sets[0], strict=True) for lb, hb in zip(*sets[1], strict=True))
        wrong, met = wrong + (each != REACH._any_meet(Ta, sets[0], Tb, sets[1])), met + each
    check("the arm against itself: all pairs of boxes at once say what one pair after the other says, faces that touch too", wrong == 0 and 200 < met < 1300, (wrong, met))

    # a layout in which something else has moved: the joint values found before are taken, and the motion is the one planned from nothing
    wall = np.array([[0.1 + 0.01 * i, 0.0, 0.02 * j] for i in range(40) for j in range(40)], float)
    far, solved, once = wall + [0.0, 0.03, 0.0], ARM._ik, []
    ARM._ik = lambda *a: once.append(1) or solved(*a)
    try:
        def layout(things, kept):
            os.environ["SHAPE_KEPT"], n = kept, len(once)
            return REACH._plan_one((model, np.eye(4).tolist(), moves[1], [("a wall", things)], boxes)), len(once) - n
        shutil.rmtree(KEEP.HOME, ignore_errors=True)
        was_time, REACH.time = REACH.time, argparse.Namespace(monotonic=lambda t=[0.0]: t.__setitem__(0, t[0] + 10) or t[0])
        here, n_here = layout(wall, "on")
        there, n_there = layout(far, "on")
        same, n_same = layout(wall, "on")
        bare, n_bare = layout(far, "off")
        REACH.time = was_time
    finally:
        ARM._ik = solved
    check("motions: when something else has moved, what the solver found for the same move before is taken and the result is the one worked out from nothing",
          there == bare and here == same and n_same == 0 and n_there < n_bare and n_here > 0 and ARM.KNOWN is None, (here, there, bare, n_here, n_there, n_same, n_bare))

    # the geometry check with and without what an earlier one worked out
    import cadkit as CK
    import check_cad as K
    m = CK.Module("test")
    m.add("plate", CK.box(100, 80, 5))
    m.add("post", CK.box(10, 10, 50, at=(0, 0, 5)))
    m.add("loose", CK.box(10, 10, 10, at=(0, 0, 75)))
    step, memo = tmp / "m.step", tmp / "memo.json"
    m.save(step)
    plain = K.check(step)
    full = K.check(step, memo=memo)
    load, K.load = K.load, None  # nothing may read the STEP file again
    try:
        fast = K.check(step, memo=memo)
    finally:
        K.load = load
    far = CK.Module("touch")
    far.add("ball", CK.sphere(10, at=(0, 0, 0)))
    far.add("ball beside it", CK.sphere(10, at=(10.02, 0, 0)))
    far.add("ball in the corner of its box", CK.sphere(10, at=(-8, -8, 0)))
    far.add("speck inside the first", CK.box(0.5, 0.5, 0.5, at=(0, 0, 0)))
    far.save(tmp / "far.step", strict=False)
    check("geometry check: parts whose boxes meet touch only where their faces do; one that lies inside another touches it",
          K.check(tmp / "far.step")["touching_nothing"] == ["ball in the corner of its box"], K.check(tmp / "far.step")["touching_nothing"])
    m.add("foot", CK.box(10, 10, 20, at=(0, 0, 55)))
    m.save(step)
    moved = K.check(step, memo=memo)
    check("geometry check: with what an earlier check of the same CAD worked out it says the same and reads no solid; a changed CAD is looked at anew",
          json.dumps(plain) == json.dumps(full) == json.dumps(fast) and plain["touching_nothing"] == ["loose"] and moved["parts"] == 4
          and moved["touching_nothing"] == [], (plain["touching_nothing"], moved["touching_nothing"], json.dumps(plain) == json.dumps(full)))

    # what goes on by itself when no person is there
    import run as FLOW
    say = lambda st, after, **a: FLOW.goes_on(st, after, argparse.Namespace(**a))  # noqa: E731
    check("without a person a module goes on with the proposed answers and the next round at once; with a person, or run for one module by hand, it "
          "waits; a step that changed nothing is not taken again",
          say("new", "answer1", child=True, by="autopilot") == "submit" and say("answer1", "chat2", child=True, by="autopilot") == "proceed"
          and say("done", "chatc1", child=True, by="autopilot") == "proceed" and say("done", "chatc1", child=True, by=None) is None
          and {say("new", "answer1", child=True, by=None), say("new", "answer1", child=True, by="kim"), say("new", "answer1", by="autopilot"),
               say("answer1", "answer1", child=True, by="autopilot"), say("new", "done", child=True, by="autopilot")} == {None})

    md = tmp / "concept"
    (md / "tools").mkdir(parents=True)
    FLOW.concept_files(md)
    alone = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, 'tools'); import concept as C; R = C.reach_tool(); print(R.__file__)"], cwd=md,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    check("concept: the checker in the folder of its agent finds the planner of the arms beside it, with all it needs",
          Path(alone.stdout.strip() or ".").resolve() == (md / "tools" / "reach.py").resolve(), (alone.stdout[-300:], alone.stderr[-500:]))

    def made_by(by, child=True, breaks=None):
        """The steps the stage takes for one module, its sessions played by a list of states."""
        states, ran, kept_ = {"now": "prep1"}, [], {}
        after = {"prep1": "answer1", "answer1": "answer2", "answer2": "chat2", "chat2": "done"}

        def module_run(p, mdir, model, words, lane):
            ran.append((states["now"], [w for w in words if w in ("--submit", "--proceed", "--retry")]))
            if states["now"] == breaks:
                return 1
            states["now"] = after[states["now"]]
            return 0
        stubs = {"facts": lambda p: {"model": "opus"}, "pick": lambda p, m: [tmp / "M01_a"], "module_state": lambda *a: states["now"], "given_cad": lambda m: False,
                 "seen": lambda *a: {"n": len(ran)}, "module_run": module_run, "decide": lambda p, stage, mid, what, *a: kept_.setdefault("said", []).append(what),
                 "stands": lambda *a: {}, "apply_plan": lambda *a: "none"}
        was = {k: getattr(FLOW, k) for k in stubs}
        was_table, FLOW.AF.record_table = FLOW.AF.record_table, lambda *a: None
        try:
            for k, v in stubs.items():
                setattr(FLOW, k, v)
            rc = FLOW.sim(tmp, argparse.Namespace(module="M01", by=by, child=child, submit=False, reply=None, proceed=False, retry=False, restart=False, lane=None, note=None,
                                                  set=None, confirm=False, rebuild=False, photo_revise=None))
        finally:
            for k, v in was.items():
                setattr(FLOW, k, v)
            FLOW.AF.record_table = was_table
        return rc, ran, kept_.get("said", [])
    alone, person, broken = made_by("autopilot"), made_by(None), made_by("autopilot", breaks="answer2")
    check("the stage itself: without a person it goes from the first session to the finished model in one go, each answer and the acceptance on the "
          "record; with a person it stops at the questions; a session that fails ends it there",
          alone == (0, [("prep1", []), ("answer1", ["--submit"]), ("answer2", ["--submit"]), ("chat2", ["--proceed"])], ["submit", "submit", "accept"])
          and person == (0, [("prep1", [])], []) and broken[0] == 1 and broken[1][-1] == ("answer2", ["--submit"]) and len(broken[1]) == 3, (alone, person, broken))
    shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps({"passed": sum(ok), "total": len(ok)}))
    return 0 if all(ok) else 1


if __name__ == "__main__":
    sys.exit(main())
