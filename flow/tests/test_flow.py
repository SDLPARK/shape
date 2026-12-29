import os as _os; _os.environ.setdefault("SHAPE_REVIEW", "off"); _os.environ.setdefault("SHAPE_KEPT", "off")
import argparse
import base64
import contextlib
import http.server
import fnmatch
import importlib.util
import io
import json
import math
import re
import shutil
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

import numpy as np

TOOL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOL))
import aflow as AF  # noqa: E402
import arm as ARM  # noqa: E402
import ask as ASK  # noqa: E402
import codex_harness as CX  # noqa: E402
import path_audit as PA  # noqa: E402
import paths as P  # noqa: E402
import reach as REACH  # noqa: E402
import run as FLOW  # noqa: E402
import run_interview as RI  # noqa: E402
import system as SY  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="cadtwin_interview_test_")).resolve()
IN_TOOL = {p.name for p in TOOL.iterdir()}
ok, FEED = [], []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


class NoCap:
    def __init__(self, gb):
        pass

    def assign_self(self):
        pass

    def report(self):
        return {}


def qs(n, part="kinematics"):
    return [{"id": f"{part[0]}{i}", "rule": "body", "asked_by": "mcp", "part": part, "kind": "confirm",
             "question": f"Q {i}?", "target": "base", "answer": "", "text": ""} for i in range(n)]


def interview(md, t, kin, dyn=(), sha="c" * 64):
    d = md / f"round{t}"
    d.mkdir(parents=True, exist_ok=True)
    for part, q in (("kinematics", kin), ("dynamics", list(dyn))):
        RI.write_json(d / f"{part}.json", {"schema": "rigid_interview.v1", "part": part, "round": 0,
                                           "contract_sha256": sha, "questions": q})
    (d / "READY").write_text("")


def say(md, tag, text):
    (md / "logs" / f"{tag}_last_message.txt").write_text(text, encoding="utf-8")


def fake_build(md, contract, out, label, log, extras=None):
    (out / "contract" / "review").mkdir(parents=True)
    (out / "contract" / "review" / "review.html").write_text(json.dumps(extras or {}))
    return {"ok": True, "package_written": True, "checks_failed": [], "label": label}


def fake_mcp(md, code, *args):
    if code == AF.INVENTORY:
        out = Path(args[1])
        out.mkdir(parents=True, exist_ok=True)
        RI.write_json(out / "inventory.json", {"source": {"sha256": RI.sha256(Path(args[0]))}, "occurrences": []})
    elif code == AF.VIEW:
        RI.write_json(Path(args[1]), {"view": True, "up": args[2]})
    elif code == AF.STATIC:
        RI.write_json(Path(args[1]), {"bodies": [], "up_axis": {"axis": args[2]}})
    return {"ok": True}


def answer_all(m, t):
    f = m / f"round{t}" / "kinematics.json"
    doc = RI.read_json(f)
    for q in doc["questions"]:
        if q.get("answered_by") != "proposal":
            q["answer"] = "yes"
    RI.write_json(f, doc)


def quiet():
    return contextlib.redirect_stdout(io.StringIO())


def run(root, *args, tty=False, model="gpt"):
    sys.stdin = io.StringIO()
    sys.argv = ["run_interview.py", *args, "--model", model, "--root", str(root)]
    keep, RI.console = RI.console, (lambda stream: tty)
    try:
        return RI.main()
    finally:
        RI.console = keep


def main(root, *args, **kw):
    with quiet():
        return run(root, *args, **kw)


def run_out(root, *args, **kw):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            rc = run(root, *args, **kw)
        except SystemExit as e:
            rc = e.code
    return rc, buf.getvalue()


REAL_SESSION, REAL_BUILD = RI.run_session, RI.build
CODE = TOOL.parent / "3_sim"
RI.CODE = CODE
RI.LOCKS, RI.PAUSE = TMP / "locks", TMP / "PAUSE.json"
RI.USAGE, RI.USAGE_SEEN = TMP / "USAGE.json", TMP / "usage_seen.json"
RI.FORBIDDEN_PLACES, RI.FORBIDDEN_WORDS = [], []
REAL_CAD_BUILT, REAL_CAD_PARTS = AF.cad_built, AF.parts_of
AF.cad_built, AF.parts_of = (lambda md, tag, log: True), (lambda md, step, out: None)
RI.MemCap, RI.below_normal, RI.wait_free = NoCap, (lambda: None), (lambda log: 99.0)
RI.build, AF.mcp = fake_build, fake_mcp
REAL_PARTS, AF.part_meshes = AF.part_meshes, (lambda md, R: None)
ASK.ask_line = lambda prompt: FEED.pop(0) if FEED else None
N = iter(range(10 ** 6))
AF.stamp = lambda: f"t{next(N):06d}"

root = TMP / "from_text"
SEEN = []


def session_1(md, mid, model, rnd, prompt, sid, resume, log, tag=None, prev_tag=None):
    SEEN.append((md.parent.name[:3], tag, prompt))
    W = md / "work"
    text = ""
    if tag == "round0":
        RI.revised_path(md).write_bytes(b"made v1")
        (md / "revised_log.txt").write_text("plate\n")
        RI.write_json(W / "cad_revisions.json", {"up_axis": "+Z", "changes": [
            {"name": "plate", "change": "added", "parts": ["plate"], "note": "sentence 1"}]})
        (md / "round0" / "READY").write_text("")
        text = "I drew a plate on a base; the plate height is my estimate."
    elif tag.startswith("chat0"):
        RI.revised_path(md).write_bytes(b"made " + tag.encode())
        text = "Made the plate bigger."
    elif tag == "prep1":
        RI.write_json(W / "contract.json", {"bodies": []})
        interview(md, "1", qs(3))
    elif tag == "apply_round1":
        (W / "ROUND1_DONE").write_text("")
    else:
        text = "unexpected"
    say(md, tag, text)
    meta = {"tag": tag, "session_id": "thread-1", "problems": []}
    RI.write_json(md / "logs" / f"{tag}_run.json", meta)
    return meta


def text_module(name, **info):
    mdir = root / name
    (mdir / "text").mkdir(parents=True)
    (mdir / "text" / RI.TEXT_FILE).write_text("A plate on a base. The plate turns.\n", encoding="utf-8")
    RI.write_json(mdir / "module.json", {"create_from": "text", **info})
    return mdir


def sessions(mid, start):
    return [t for m, t, _ in SEEN if m == mid and t.startswith(start)]


RI.run_session = session_1
(root / "reference_r0" / "cad").mkdir(parents=True)
(root / "reference_r0" / "README.md").write_text("platform notes\n", encoding="utf-8")
(root / "reference_r0" / "cad" / "x.step").write_bytes(b"ISO-10303-21;")
mdir = text_module("A77_new")
md = mdir / "gpt"
main(root, "A77", "--prepare")
p0 = next(p for m, t, p in SEEN if t == "round0")
check("round 0 made the CAD and waits", AF.state(md) == "chat0" and (md / "round0" / "review" / "review.html").exists())
check("round 0 prompt: no interview, reference folder", "without asking the person anything" in p0
      and "reference/README.md" in p0 and "live interview" not in p0 and "{REFERENCE}" not in p0)
ref = AF.session(md)["revision_mode"]["reference"]
check("reference folder copied and recorded", (md / "reference" / "cad" / "x.step").exists()
      and sorted(r["name"] for r in ref) == ["README.md", "cad/x.step"] and all(len(r["sha256"]) == 64 for r in ref))
notes = AF.ref_note([{"name": "README.md"}])
check("the prompt speaks of reference CAD only when the folder holds CAD", "and CAD of related devices" in p0
      and "{CAD}" not in p0 and "{USE}" not in p0 and AF.ref_note([]) == "" and notes == (
          " The folder `reference/` holds material on the laboratory platform the device is for: read "
          "`reference/README.md` first and use it for sizes, interfaces and usual shapes. Draw every part yourself as a "
          "simple solid; do not copy a reference device."), notes)
lib = AF.ref_note([{"name": n} for n in ("README.md", "library/LIBRARY.md", "library/components/motors/m.step")])
check("a CAD library: search it, open what is found, design your own parts; an exact component may be brought in",
      "and a library of CAD models" in lib and "Search `reference/library/LIBRARY.md` for each kind of part" in lib
      and "Draw the parts yourself" in lib and "is exactly the part you need, bring it into your CAD with the fewest" in lib
      and "`reference/library/devices/` is only to look at" in lib and "labware" not in lib
      and "name for each part the library models you looked at" in lib and "CAD of related" not in lib and "{" not in lib, lib)
only = AF.ref_note([{"name": n} for n in ("README.md", "library/LIBRARY.md")], False)
check("a CAD library without platform notes (\"platform_notes\": false in the module file)",
      only.startswith(" The folder `reference/` holds a library of CAD models: read `reference/README.md` first. Search")
      and "laboratory platform" not in only and only.endswith(lib[lib.index(" Search `reference"):]), only)
for _ in range(AF.CHAT_TURNS + 1):
    main(root, "A77", "--reply", "make the plate bigger")
rows = AF.chat_rows(md, "0")
check("round 0: changes on request, no turn limit", AF.state(md) == "chat0"
      and sum(r["who"] == "person" for r in rows) == AF.CHAT_TURNS + 1 and rows[-1].get("page_rebuilt")
      and len(sessions("A77", "chat0")) == AF.CHAT_TURNS + 1)
pc = next(p for m, t, p in SEEN if t.startswith("chat0"))
check("round 0 change prompt asks nothing", "Ask nothing" in pc and "may ask for more changes" in pc
      and "{" not in pc.split("replied:")[0])
n = len(SEEN)
main(root, "A77", "--proceed")
check("--proceed ends round 0 without a session and prepares round 1", AF.state(md) == "answer1"
      and (md / "round0" / "DONE").read_text() == AF.ENDED and [t for _, t, _ in SEEN[n:]] == ["prep1"])
check("round 1 prompt names round 0 without a check", "(made in round 0 from the person's request)" in SEEN[-1][2])
check("--proceed outside rounds 0 and 2 stops", main(root, "A77", "--proceed") == 1)
answer_all(md, "1")
main(root, "A77", "--note", "memo")
check("round 1 applied: round 2 waits with the optional opener", AF.state(md) == "chat2"
      and "optional" in AF.chat_rows(md, "2")[0]["text"])
n = len(SEEN)
main(root, "A77", "--proceed")
check("--proceed skips round 2: final build, no session", AF.state(md) == "done" and len(SEEN) == n
      and (md / "round2" / "DONE").read_text() == AF.ENDED)
md2 = text_module("A76_term", reference=False) / "gpt"
main(root, "A76", "--prepare")
check("reference: false in the module file gives no reference folder", not (md2 / "reference").exists()
      and AF.session(md2)["revision_mode"]["reference"] == [] and "reference/" not in SEEN[-1][2])
FEED[:] = ["", "memo round 0"]
main(root, "A76", tty=True)
check("terminal: Enter ends round 0", (md2 / "round0" / "DONE").read_text() == AF.ENDED
      and not sessions("A76", "chat0") and AF.state(md2) == "answer1")

ms = text_module("A73_still", reference=False, static=True) / "gpt"
main(root, "A73", "--prepare")
n = len(SEEN)
main(root, "A73", "--proceed")
check("a module in which nothing moves: no questionnaire and no session; the tool drafts the contract and the final build follows",
      AF.state(ms) == "done" and len(SEEN) == n and not (ms / "round1" / "kinematics.json").exists()
      and RI.read_json(ms / "work" / "contract.json")["up_axis"]["axis"] == "+Z" and RI.read_json(ms / "logs" / "prep1_run.json")["static"]
      and (ms / "result" / "package").is_dir() and not (ms / "result" / "review_record.json").exists(), AF.state(ms))

KIN = {"A75": [30, 30, 30], "A74": [30, 3]}


def session_left(md, mid, model, rnd, prompt, sid, resume, log, tag=None, prev_tag=None):
    name = md.parent.name[:3]
    if name not in KIN or tag == "round0":
        return session_1(md, mid, model, rnd, prompt, sid, resume, log, tag=tag, prev_tag=prev_tag)
    SEEN.append((name, tag, prompt))
    W, seq = md / "work", ["1", "1_1", "1_2"]
    if tag == "prep1":
        RI.write_json(W / "contract.json", {"bodies": []})
        interview(md, "1", qs(KIN[name][0]))
    else:
        k = seq.index(tag[len("apply_round"):])
        if "so a sub-round follows" in prompt and k + 1 < len(KIN[name]):
            interview(md, seq[k + 1], qs(KIN[name][k + 1]))
        else:
            (W / "ROUND1_DONE").write_text("")
    say(md, tag, "")
    meta = {"tag": tag, "session_id": "thread-1", "problems": []}
    RI.write_json(md / "logs" / f"{tag}_run.json", meta)
    return meta


def to_round1(mid, folder):
    m = text_module(folder, reference=False) / "gpt"
    main(root, mid, "--prepare")
    main(root, mid, "--proceed")
    return m


RI.run_session = session_left
m3 = to_round1("A75", "A75_many")
answer_all(m3, "1")
main(root, "A75", "--note", "m")
p1 = next(p for m, t, p in SEEN if m == "A75" and t == "apply_round1")
check("5 kinematics questions over the cap: the apply prompt asks for a sub-round",
      "5 kinematics questions of this interview were not shown" in p1 and "`round1_1`" in p1
      and AF.state(m3) == "answer1_1", AF.state(m3))
answer_all(m3, "1_1")
main(root, "A75", "--note", "m")
answer_all(m3, "1_2")
main(root, "A75", "--note", "m")
p3 = next(p for m, t, p in SEEN if m == "A75" and t == "apply_round1_2")
check("after the third questionnaire round 1 ends although questions are left", "No sub-round is left" in p3
      and AF.state(m3) == "chat2" and len(RI.read_json(m3 / "round1_2" / "deferred.json")["deferred"]) == 5, AF.state(m3))
m4 = to_round1("A74", "A74_few")
RI.write_json(m4 / "logs" / "build_review_1.json", {"ok": False, "package_written": True, "checks_failed": ["seat_S01", "slot"]})
answer_all(m4, "1")
main(root, "A74", "--note", "m")
p4 = next(p for m, t, p in SEEN if m == "A74" and t == "apply_round1")
check("checks that failed in the review build of an interview are named in its apply prompt; without them the line is not there",
      "these checks of that package failed: `seat_S01`, `slot` (`work/review_build_1/package/contract/report.json`" in p4
      and "Change the `collision` of those bodies" in p4 and "checks of that package failed" not in p1 and "{CHECKS}" not in p1 + p4, p4[:600])
answer_all(m4, "1_1")
main(root, "A74", "--note", "m")
p2 = next(p for m, t, p in SEEN if m == "A74" and t == "apply_round1_1")
check("nothing left after the second questionnaire: the usual rule, round 1 ends",
      "If the answers call for a change the person should confirm" in p2 and "were not shown" not in p2
      and AF.state(m4) == "chat2", AF.state(m4))

root = TMP / "from_step"
TAGS, BY = [], {}


def person(prompt):
    return prompt.split("replied:", 1)[1].split("\n\n- ", 1)[0]


def session_2(md, mid, model, rnd, prompt, sid, resume, log, tag=None, prev_tag=None):
    TAGS.append((tag, resume, prompt))
    name = md.parent.name[:3]
    BY.setdefault(name, []).append((tag, resume, prompt))
    W = md / "work"
    if tag.startswith("chatc"):
        RI.write_json(W / "contract.json", {"bodies": [{"name": "lid", "corrected": True}]})
        (md / f"round{tag[4:tag.rindex('_')]}" / "DONE").write_text("")
        say(md, tag, "The lid now opens the other way.")
    elif tag == "round0":
        RI.revised_path(md).write_bytes(b"revised v1")
        (md / "revised_log.txt").write_text("added rack\n")
        RI.write_json(W / "cad_revisions.json", {"up_axis": "+Y", "changes": [
            {"name": "rack", "change": "added", "parts": ["rack"], "note": "from photo"}]})
        (md / "round0" / "READY").write_text("")
        say(md, tag, "I added a rack; its height is my estimate.")
    elif tag.startswith("chat0"):
        RI.revised_path(md).write_bytes(b"revised v2")
        say(md, tag, "Made the rack bigger.")
    elif tag == "prep1":
        RI.write_json(W / "contract.json", {"bodies": []})
        interview(md, "1", qs(30), qs(5, "dynamics"))
    elif tag == "apply_round1" and name in ("A98", "A99"):
        RI.write_json(W / "contract.json", {"bodies": [{"name": "lid"}]})
        if name == "A98":
            rev = RI.revised_path(md)
            rev.write_bytes(b"revised: duct removed")
            (md / "revised_log.txt").write_text("removed the duct\n")
            RI.write_json(W / "cad_revisions.json", {"changes": [{"name": "duct", "change": "removed", "parts": []}]})
            RI.write_json(W / "inventory" / "inventory.json", {"source": {"sha256": RI.sha256(rev)}, "occurrences": []})
        interview(md, "1_1", qs(3))
    elif tag in ("apply_round1", "apply_round1_1"):
        (W / "ROUND1_DONE").write_text("")
    elif tag.startswith("chat2"):
        if "axis" in person(prompt):
            RI.write_json(W / "contract.json", {"bodies": [{"name": "lid", "fixed": True}]})
            say(md, tag, "I turned the lid axis. Please check.")
        else:
            (W / "FINAL").write_text("")
            (md / "round2" / "DONE").write_text("")
            say(md, tag, "Done.")
    meta = {"tag": tag, "session_id": "thread-1", "problems": []}
    RI.write_json(md / "logs" / f"{tag}_run.json", meta)
    return meta


def step_module(name, photos=True, **info):
    mdir = root / name
    (mdir / "cad").mkdir(parents=True)
    (mdir / "cad" / f"{name}.step").write_bytes(b"ISO-10303-21; original " + name.encode())
    if photos:
        (mdir / "picture").mkdir()
        (mdir / "picture" / "a.jpg").write_bytes(b"jpg")
    if info:
        RI.write_json(mdir / "module.json", info)
    return mdir


def tagged(name, tag):
    return next(p for t, _, p in BY[name] if t == tag)


RI.run_session = session_2
mdir = step_module("A99_test")
md = mdir / "gpt"
check("BUILD_CODE_X carries extras", RI.BUILD_CODE_X != RI.BUILD_CODE and "sys.argv[4]" in RI.BUILD_CODE_X)
main(root, "A99", "--prepare", "--photo-revise", "yes")
check("prepare: round 0 revised, page built, round 0 waits", AF.state(md) == "chat0"
      and (md / "round0" / "review" / "review.html").exists() and AF.chat_rows(md, "0")[0]["who"] == "agent")
check("session marks the flow and the photo answer", AF.session(md)["flow"] == AF.FLOW
      and AF.session(md)["revision_mode"]["photo_question"]["answer"] == "yes")
check("round 0 prompt: the CAD is Python code written with tools/cadkit.py, no CAD program; the revisions file", "work/cad_revisions.json" in TAGS[0][2]
      and "`work/cad/build.py`" in TAGS[0][2] and "`tools/cadkit.py`" in TAGS[0][2] and "no CAD program is used" in TAGS[0][2]
      and "MCP server `" not in TAGS[0][2].replace("MCP server `cadtwin-rigid`", "") and "{CAD" not in TAGS[0][2] and not TAGS[0][1]
      and (md / "tools" / "cadkit.py").read_bytes() == AF.CADKIT.read_bytes())
check("photos only with round 0", RI.session_pictures(md, "round0") and RI.session_pictures(md, "chat0_1")
      and not RI.session_pictures(md, "prep1") and not RI.session_pictures(md, "chat2_1"))
pv = TMP / "with_video"
(pv / "input" / "video" / "frames").mkdir(parents=True)
(pv / "input" / "video" / "sheet_01.jpg").write_bytes(b"jpg")
RI.write_json(pv / "input" / "video" / "frames.json", {"video": "run.mp4", "frames": [{"file": "frames/f_0001.jpg", "t_s": 0.0}], "sheets": [{"file": "sheet_01.jpg"}]})
keep_root, root = root, pv / "modules"
mv = step_module("A97_seen", photos=False) / "gpt"
main(root, "A97", "--prepare", "--photo-revise", "yes")
root = keep_root
first_v = tagged("A97", "round0").split("\n")[0]
check("round 0 of a CAD that came as a file: with photos the prompt names them as it did; with a video of the set-up and no photos it names the frames, "
      "which lie in the folder of the session, and the CAD is revised from them",
      "`A99_test.step`, and photos of the real device in the folder `picture/` (1 files: a.jpg" in TAGS[0][2] and "video" not in TAGS[0][2].split("\n")[0]
      and AF.state(mv) == "chat0" and AF.session(mv)["revision_mode"]["video"] is True and AF.session(mv)["revision_mode"]["cad_revision_before_round0"]
      and AF.session(md)["revision_mode"]["video"] is False and (mv / "video" / "sheet_01.jpg").is_file() and not (mv / "picture").exists()
      and "`A97_seen.step`, and frames of a video of the whole set-up at work" in first_v and "photos of the real device in the folder" not in first_v
      and "{" not in first_v, first_v)
FEED[:] = ["make the rack bigger", "", "memo round 0"]
main(root, "A99", tty=True)
rows = AF.chat_rows(md, "0")
check("round 0 in the terminal: a change rebuilds the page, Enter goes on",
      [r["who"] for r in rows] == ["agent", "person", "agent"] and rows[2].get("page_rebuilt")
      and (md / "round0" / "DONE").read_text() == AF.ENDED and (md / "round0" / "chat.txt").exists())
check("change turns resume the same thread", all(r for t, r, _ in TAGS if t.startswith("chat0")))
check("round 1 prepared after round 0, cut to 25", AF.state(md) == "answer1"
      and len(RI.read_json(md / "round1" / "kinematics.json")["questions"]) == 25
      and json.loads((md / "round1" / "review" / "review.html").read_text())["interview_dir"].endswith("round1"))
check("round 1 prompt: cap 25, short questions, targets", "at most 25 questions" in tagged("A99", "prep1")
      and "`targets`" in tagged("A99", "prep1") and "(revised from photos in round 0)" in tagged("A99", "prep1"))
answer_all(md, "1")
main(root, "A99", "--note", "memo round 1")
check("round 1 applied: sub-round 1_1 ready", AF.state(md) == "answer1_1"
      and (md / "round1_1" / "review" / "review.html").exists())
check("apply prompt offers sub-round 1_1 and the CAD revision", "`round1_1`" in tagged("A99", "apply_round1")
      and "make it in `work/cad/build.py`" in tagged("A99", "apply_round1"))
answer_all(md, "1_1")
main(root, "A99")
check("answers sent without a note where there is no terminal go on, with an empty note in the record (the memo is asked in a terminal only)",
      RI.read_json(md / "logs" / "answers_round1_1" / "received.json")["note"] == "" and AF.state(md) != "answer1_1", AF.state(md))
check("after 1_1 round 1 ends, the round 2 page and opener are ready", AF.state(md) == "chat2"
      and AF.chat_rows(md, "2")[0]["tag"] == "opener" and (md / "round2" / "review" / "review.html").exists())
FEED[:] = ["the lid axis is wrong", "looks fine now", "memo round 2"]
main(root, "A99", tty=True)
rows2 = AF.chat_rows(md, "2")
check("round 2: the fix is sub-round 2_1 with a rebuilt page", rows2[2].get("fix") == "2_1"
      and (md / "round2_1" / "review").exists())
check("final build after round 2", AF.state(md) == "done" and (md / "result" / "DONE").exists(), AF.state(md))
check("within the cap at the end: nothing is recorded as never asked", "never_asked" not in RI.read_json(md / "result" / "DONE")
      and not (md / "result" / "never_asked.json").exists())

mno = step_module("A98_no")
mdn = mno / "gpt"
TAGS.clear()
main(root, "A98", "--prepare", "--photo-revise", "no")
check("photo no: no round 0, round 1 prepared at once", AF.state(mdn) == "answer1" and TAGS[0][0] == "prep1"
      and not TAGS[0][1] and not (mdn / "round0").exists())
check("photo no: the session that prepares round 1 is told not to change the CAD", "Do not change the CAD geometry" in TAGS[0][2]
      and "{CAD" not in TAGS[0][2])
one = " ".join(RI.codex_cmd(mdn, "gpt", None, False, "apply_round1"))
check("without a round 0 that made the CAD only the sessions that can fix a CAD part may change it; no session has a server of a CAD program",
      not RI.cad_edit(mdn, "prep1") and RI.cad_edit(mdn, "apply_round1") and RI.cad_edit(mdn, "chat2_1") and RI.cad_edit(md, "prep1")
      and one.count("mcp_servers.") == 1 and "mcp_servers.cadtwin-rigid" in one, one)
check("only the sessions of stage 3 have to call the server: a Codex session of stage 1 or of the CAD code is not marked for not calling it",
      all(RI.needs_server(t) for t in ("prep1", "apply_round1", "chat2_1"))
      and not any(RI.needs_server(t) for t in ("concept", "reply_1", "round0", "round0_more_2", "chat0_1", "chat0fix_1")))
answer_all(mdn, "1")
main(root, "A98", "--note", "memo")
html = json.loads((mdn / "round1_1" / "review" / "review.html").read_text())
check("photo no: a sub-round revises the CAD, the page compares it with the original", AF.state(mdn) == "answer1_1"
      and RI.base_step(mdn).name.endswith("_revised.step") and "revisions_path" in html
      and html.get("compare_inventory_path", "").endswith("inventory.json")
      and "cad_revisions.json` (`{\"changes\"" in tagged("A98", "apply_round1"), AF.state(mdn))
check("a CAD that came as a file: the session that may change it finds cadkit and a copy of the CAD for its code to load",
      (mdn / "tools" / "cadkit.py").exists() and (mdn / "work" / "cad" / "base.step").read_bytes() == (mno / "cad" / "A98_no.step").read_bytes()
      and "loads `work/cad/base.step`" in tagged("A98", "apply_round1"))
mold = step_module("A97_old")
(mold / "gpt" / "logs").mkdir(parents=True)
RI.write_json(mold / "gpt" / "logs" / "session.json", {"session_id": "x"})
check("a folder of another flow asks for --restart", AF.state(mold / "gpt") == "old")
check("the limits", AF.CHAT_TURNS == 8 and AF.FIXES == 2 and RI.QUESTION_CAP == AF.CAP == 25 and RI.SUBS == 2
      and AF.QUESTIONNAIRES == ("1", "1_1", "1_2"))


def opts(**kw):
    return argparse.Namespace(**{"photo_revise": None, **kw})


FEED[:] = ["maybe", "y"]
with quiet():
    t = RI.photo_answers(mdir, opts(), True)
check("photo question in the terminal: yes or no, and no question about a CAD program", t["answer"] == "yes" and "cad_tool" not in t
      and t["via"] == "terminal" and not FEED)
held = root / "A96_lock" / "gpt"
(held / "logs").mkdir(parents=True)
fh = open(held / "open_in_cad.par", "w")
RI.BUSY_WAIT_S = 0.05
try:
    RI.move_aside(held, root / "A96_lock" / "_old" / "gpt_x")
    why = "moved"
except SystemExit as e:
    why = str(e)
fh.close()
check("a folder with an open file is not half-moved", "in use" in why and (held / "open_in_cad.par").exists()
      and not (root / "A96_lock" / "_old" / "gpt_x").exists() if _os.name == "nt" else
      why == "moved" and (root / "A96_lock" / "_old" / "gpt_x" / "open_in_cad.par").exists(), why)
(root / "A97_copied" / "gpt").mkdir(parents=True)
fh = open(root / "A97_copied" / "gpt" / "being_copied.step", "w")
threading.Timer(0.2, fh.close).start()
RI.move_aside(root / "A97_copied" / "gpt", root / "A97_copied" / "_old")
check("a file that is only held for a moment, by a copy or a backup, does not stop a stage", (root / "A97_copied" / "_old" / "being_copied.step").exists())
(mdn / "#EGE-001.stp.par").write_bytes(b"x")
AF.tidy(mdn, RI.Log(mdn))
check("stray files leave the model folder", not (mdn / "#EGE-001.stp.par").exists()
      and (mdn / "work" / "_moved_extras" / "#EGE-001.stp.par").exists() and (mdn / RI.step_link(mdn).name).exists())

mm = step_module("M98_plain", photos=False, cad_tool="none", extra_rounds=False)
mmd = mm / "opus"
main(root, "M98", "--prepare", model="opus")
(c_prep, j_prep), (c_fix, j_fix) = ((RI.session_cmd(mmd, "opus", "p", "sid", False, tag),
                                     RI.read_json(mmd / "logs" / "mcp.json")) for tag in ("prep1", "apply_round1"))
check("a module file of the time a CAD program was named still runs; the only MCP server of a session is cadtwin-rigid", AF.state(mmd) == "answer1"
      and list(j_prep["mcpServers"]) == list(j_fix["mcpServers"]) == ["cadtwin-rigid"] and not any("mcp__solidedge__" in x for x in c_fix + c_prep)
      and RI.cad_edit(mmd, "chat2_1") and not RI.cad_edit(mmd, "prep1"))
check("the MCP server of a session runs on the configured code root and interpreter",
      j_prep["mcpServers"]["cadtwin-rigid"]["env"]["PYTHONPATH"] == str(CODE / "src")
      and j_prep["mcpServers"]["cadtwin-rigid"]["command"] == str(RI.PY) and c_prep[0] == str(RI.CLAUDE_BIN))
check("--reply outside rounds 0 and 2 stops", main(root, "M98", "--reply", "hello", model="opus") == 1
      and AF.state(mmd) == "answer1")
answer_all(mmd, "1")
main(root, "M98", "--note", "memo round 1", model="opus")
check("round 1 applied: the round 2 opener waits for a reply", AF.state(mmd) == "chat2"
      and AF.chat_rows(mmd, "2")[-1]["tag"] == "opener")
main(root, "M98", "--reply", "it looks right", "--note", "memo round 2", model="opus")
rows3 = AF.chat_rows(mmd, "2")
check("--reply gives one person reply, the agent answers, round 2 ends and the model is built", AF.state(mmd) == "done"
      and [r["who"] for r in rows3] == ["agent", "person", "agent"] and rows3[1].get("via") == "--reply"
      and "memo round 2" in (mmd / "notes.txt").read_text(encoding="utf-8"), [r["who"] for r in rows3])
done_m = RI.read_json(mmd / "result" / "DONE")
check("over the cap: the questions no questionnaire showed are recorded as never asked",
      done_m.get("never_asked", {}).get("count") == 10 and (mmd / "result" / "never_asked.json").exists(), done_m.get("never_asked"))


def to_round2(name):
    m = step_module(name, photos=False) / "gpt"
    main(root, name[:3], "--prepare")
    answer_all(m, "1")
    main(root, name[:3], "--note", "memo 1")
    return m


mt = to_round2("A88_term")
FEED[:] = ["looks right", "memo 2"]
rc, out = run_out(root, "A88", tty=True)
d8 = RI.read_json(mt / "result" / "DONE")
check("terminal: round 2 ends and the model is built; never_asked comes from the last questionnaire shown",
      AF.state(mt) == "done" and not FEED
      and d8["never_asked"] == {"file": str(Path("round1/deferred.json")), "count": 10}, (AF.state(mt), FEED))

before = RI.read_json(md / "result" / "DONE")["contract_sha256"]
check("--correct is for a finished run", main(root, "A98", "--correct", "the lid opens the wrong way") == 1)
rc, out = run_out(root, "A99", "--correct", "the lid opens the wrong way", "--note", "memo c1")
dc = RI.read_json(md / "result" / "DONE")
cc = next(p for t, _, p in BY["A99"] if t.startswith("chatc1"))
check("--correct: the old result is kept, the correction round runs in the same thread, the final build runs again",
      rc == 0 and AF.state(md) == "done" and (md / "result_before_c1" / "DONE").exists()
      and dc["contract_sha256"] != before and dc["corrections"][0]["text"] == "the lid opens the wrong way"
      and dc["corrections"][0]["done"] and "Correction round after the simulation check (round c1)" in cc
      and "the lid opens the wrong way" in cc and [r["who"] for r in AF.chat_rows(md, "c1")] == ["agent", "person", "agent"]
      and all(r for t, r, _ in BY["A99"] if t.startswith("chatc1")), (rc, AF.state(md), out[-300:]))
n = len(BY["A88"])
main(root, "A88", "--restart", "--yes", "--prepare")
check("--restart moves the old folder to _old and starts the model again", AF.state(mt) == "answer1"
      and len(list((mt.parent / "_old").glob("gpt_*"))) == 1 and (next((mt.parent / "_old").glob("gpt_*")) / "result" / "DONE").exists()
      and [t for t, _, _ in BY["A88"][n:]] == ["prep1"] and not (mt / "result" / "DONE").exists(), AF.state(mt))

pause = RI.PAUSE
mp = step_module("A95_pause", photos=False) / "gpt"
RI.write_json(pause, {"from": "2020-01-01T00:00:00+00:00", "until": "2099-01-01T00:00:00+00:00", "why": "test"})
try:
    main(root, "A95", "--prepare")
    why = ""
except SystemExit as e:
    why = str(e)
check("inside the pause window no session starts", why.startswith("Paused") and AF.state(mp) == "prep1"
      and not (mp / "logs" / "prep1_run.json").exists(), why)
RI.write_json(pause, {"from": "2020-01-01T00:00:00+00:00", "until": "2020-01-01T01:00:00+00:00"})
main(root, "A95", "--prepare")
pause.unlink()
check("after the window the same command goes on", AF.state(mp) == "answer1")
edges = ""
try:
    RI.write_json(pause, {"from": "2030-01-01T08:15:00+00:00", "until": "2030-01-01T18:00:00+00:00"})
    RI.check_pause(RI.datetime.fromisoformat("2030-01-01T08:14:59+00:00"))
    RI.check_pause(RI.datetime.fromisoformat("2030-01-01T18:00:00+00:00"))
    edges = "open"
    RI.check_pause(RI.datetime.fromisoformat("2030-01-01T08:15:00+00:00"))
except SystemExit:
    edges += " paused"
finally:
    pause.unlink()
check("the window runs from its start up to, not including, its end", edges == "open paused", edges)


RI.POLL_S = 0.05
lanes = [RI.RunLock("a", RI.lane()), RI.RunLock("b", RI.lane(2)), RI.RunLock("c", RI.lane(3)), RI.RunLock("d", RI.lane(2))]
took = [lk.take() for lk in lanes]
for lk in lanes:
    lk.release()
check("lanes lock apart, one run at a time in each", [RI.lane(), RI.lane(2), RI.lane(3)] == ["", ".2", ".3"]
      and took == [True, True, True, False] and (RI.LOCKS / ".run.lock.2").exists(), took)
held = RI.RunLock("other lane", f".{mno.name}.gpt", RI.LOCKS / ".model_locks")
held.take()
try:
    main(root, "A98", "--lane", "2", "--note", "x")
    why = ""
except SystemExit as e:
    why = str(e)
held.release()
st_before = AF.state(mdn)
main(root, "A98", "--lane", "2")
again = RI.RunLock("t", f".{mno.name}.gpt", RI.LOCKS / ".model_locks")
free_after = again.take()
again.release()
check("one run of a model at a time over lanes; the model lock is let go when the run ends",
      why.startswith(f"Another run is in progress for {mno.name} / gpt") and AF.state(mdn) == st_before and free_after
      and not RI.HELD, why)
s1, s2 = RI.RunLock("b1", ".build1"), RI.RunLock("b2", ".build2")
s1.take()
lk, n = RI.build_slot("t")
lk.release()
s2.take()
box = []
th = threading.Thread(target=lambda: box.append(RI.build_slot("t")))
with quiet():
    th.start()
    time.sleep(0.5)
    waited = th.is_alive()
    s1.release()
    th.join(5)
box[0][0].release()
s2.release()
RI._build, keep_b = (lambda *a, **k: {"ok": True}), RI._build
rec = REAL_BUILD(mdn, mdn / "work" / "contract.json", mdn / "work" / "x", "t", RI.Log(mdn))
RI._build = keep_b
s3 = RI.RunLock("t", ".build1")
check("two builds at a time: a third waits for a free slot, a build lets its slot go",
      n == 2 and waited and box and box[0][1] == 1 and rec == {"ok": True, "build_slot": 1} and s3.take(),
      (n, waited, box, rec))
s3.release()
with open(_os.devnull) as nul:
    check("NUL is not a terminal", (nul.isatty() or _os.name != "nt") and not RI.console(nul) and not RI.console(None))

env = Path(sys.executable).parent.parent
d = P.load(TMP / "no_such_paths.json")
check("without paths.json: the repository, this interpreter and its environment, the CLIs by name, as many modules at once as the "
      "memory carries, empty lists",
      d["code"] == CODE and d["python"] == Path(sys.executable)
      and d["agent_env"] == d["agent_env_codex"] == env and d["claude_bin"].stem == "claude" and not d["claude_bin_set"]
      and d["codex_bin"].stem == "codex" and d["parallel"] == __import__("live").default_parallel() and d["claude_version"] is None
      and d["forbidden_places"] == [] and d["forbidden_words"] == [], d)
RI.write_json(TMP / "paths.json", {"code": str(TMP / "code"), "agent_env": str(TMP / "env"), "python": None,
                                   "claude_bin": str(TMP / "cli" / "claude.exe"), "codex_dir": str(TMP / "codex"), "parallel": 2,
                                   "forbidden_places": [str(TMP / "private")], "forbidden_words": ["Answer_Key"]})
d = P.load(TMP / "paths.json")
check("paths.json sets a key; a null or missing key keeps its default", d["code"] == TMP / "code"
      and d["agent_env"] == d["agent_env_codex"] == TMP / "env" and d["python"] == Path(sys.executable)
      and d["claude_bin"] == TMP / "cli" / "claude.exe" and d["claude_bin_set"]
      and d["codex_bin"] == TMP / "codex" / "bin" / ("codex.exe" if _os.name == "nt" else "codex") and d["parallel"] == 2
      and d["forbidden_places"] == [TMP / "private"] and d["forbidden_words"] == ["Answer_Key"], d)
RI.write_json(TMP / "paths_typo.json", {"agent_envv": "x"})
try:
    P.load(TMP / "paths_typo.json")
    why = ""
except SystemExit as e:
    why = str(e)
check("an unknown key in paths.json stops with the list of keys", "agent_envv" in why and "agent_env_codex" in why, why)
example = json.loads((TOOL / "paths.example.json").read_text(encoding="utf-8"))
check("paths.example.json lists every key and changes nothing", tuple(example) == P.KEYS
      and P.load(TOOL / "paths.example.json") == P.load(TMP / "no_such_paths.json"))

texts = {f.name: f.read_text(encoding="utf-8") for d in AF.PROMPT_DIRS for f in sorted(d.glob("*.md"))}
tools = [n for n, t in texts.items() if "{PYTHON}" in t]
keep_env = RI.AGENT_ENV, CX.AGENT_ENV_CODEX
NT = _os.name == "nt"
RI.AGENT_ENV, CX.AGENT_ENV_CODEX = (Path("C:/tools/agent-env"), Path("C:/tools/agent-env-codex")) if NT else \
    (Path("/opt/agent-env"), Path("/opt/agent-env-codex"))
pcl, pcx = RI.claude_prompt(p0), CX.codex_prompt(p0)
RI.AGENT_ENV, CX.AGENT_ENV_CODEX = keep_env
check("the prompts name no interpreter: a placeholder stands for the shell and the agent's Python",
      sorted(tools) == ["concept.md", "plan_twin.md", "round0.md", "round0_create.md", "round1.md"] and len(texts) == 13 and "{SHELL}" in p0 and "{PYTHON}" in p0
      and not any(re.search(r"(?<![A-Za-z])[A-Za-z]:[\\/]", t) for t in texts.values()))
check("Claude Code gets Bash and the interpreter of the agent's environment in both spellings (one on macOS and Linux)",
      ("You can use the shell (Bash) and Python. Use the Python interpreter `C:/tools/agent-env/Scripts/python.exe` "
       "(in Bash: `/c/tools/agent-env/Scripts/python.exe`); it has" if NT else
       "You can use the shell (Bash) and Python. Use the Python interpreter `/opt/agent-env/bin/python`; it has") in pcl
      and "{" not in pcl.split("## This session")[0])
check("Codex gets PowerShell (Bash on macOS and Linux) and the interpreter of its own environment",
      ("You can use the shell (PowerShell) and Python. Use the Python interpreter `C:/tools/agent-env-codex/Scripts/python.exe`; it has" if NT else
       "You can use the shell (Bash) and Python. Use the Python interpreter `/opt/agent-env-codex/bin/python`; it has") in pcx
      and ("Bash" not in pcx.split("; it has")[0]) == NT and "{" not in pcx.split("## This session")[0])

buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    RI.status(root)
row = next(ln for ln in buf.getvalue().splitlines() if ln.startswith("A99_test"))
check("status lists the modules with their states", "done" in row and "not started" in row
      and any(ln.startswith("M98_plain") for ln in buf.getvalue().splitlines()), row)

two = step_module("A71_two", photos=False, step_file="b.step")
(two / "cad" / "b.step").write_bytes(b"ISO-10303-21; b")
picked = RI.module_step(two)
(two / "module.json").unlink()
try:
    RI.module_step(two)
    why = ""
except SystemExit as e:
    why = str(e)
check("module facts come from module.json in the module folder only", RI.module_info(two) == two / "module.json"
      and picked == two / "cad" / "b.step" and "exactly one STEP file" in why and RI.create_from(two) is None
      and RI.find_module(root, "a71") == two, why)
hashes = RI.tool_hashes()
check("the session record names the tool's files", {"run_interview.py", "aflow.py", "paths.py", "3_sim/prompts/round1.md",
                                                    "answer_guide_en.md"} <= set(hashes) and len(hashes["aflow.py"]) == 64)
(TMP / "archive").mkdir()
(TMP / "archive" / "COMMIT.txt").write_text("abc1234\n", encoding="utf-8")
head = RI.code_commit(TOOL.parent)
check("the code root's commit is read from COMMIT.txt or from the checkout", RI.code_commit(TMP / "archive") == "abc1234"
      and (head is None or re.fullmatch(r"[0-9a-f]{40}", head)) and RI.code_commit(TMP / "no_such_code") is None, head)

_os.environ["MCP_TIMEOUT"], _os.environ["MCP_ANY"] = "5", "x"
env0 = RI.clean_env()
del _os.environ["MCP_TIMEOUT"], _os.environ["MCP_ANY"]
check("a session's MCP servers get ten minutes to start, whatever the caller's environment says",
      env0.get("MCP_TIMEOUT") == "600000" and "MCP_ANY" not in env0 and RI.CX.MCP_START_S == 600, {k: v for k, v in env0.items() if k.startswith("MCP_")})

RI.FORBIDDEN_PLACES, RI.FORBIDDEN_WORDS = [TMP / "private"], ["Answer_Key"]
rules = RI.isolation_rules(mmd)
RI.FORBIDDEN_PLACES, RI.FORBIDDEN_WORDS = [], []
plain = RI.isolation_rules(mmd)
private = RI.posix(TMP / "private")
check("forbidden places and words of paths.json become deny rules, next to the other modules and the module's own CAD",
      {f"Read({private})", f"Read({private}/**)", "Bash(*Answer_Key*)"} <= set(rules)
      and not {f"Read({private})", "Bash(*Answer_Key*)"} & set(plain)
      and {f"Read({RI.posix(mdir)}/**)", f"Read({RI.posix(mm / 'cad')}/**)", "Bash(*A99_test*)", "Bash(*claude*)",
           "Bash(*../*)", "Read(~/.claude/**)"} <= set(plain), [r for r in rules if "rivate" in r])
shell = [r[5:-1] for r in plain if r.startswith("Bash(")]
own, given_ = f'python "{RI.posix(mmd)}/work/cad/build.py"', f'cat "{RI.posix(mm)}/cad/part.step"'
check("the shell rules keep the session out of the module's given CAD folder and still let it run the code of its own CAD, whose path "
      "holds the same word further down",
      f"*{mm.name}/cad*" in shell and any(fnmatch.fnmatchcase(given_, r) for r in shell) and not any(fnmatch.fnmatchcase(own, r) for r in shell),
      [r for r in shell if fnmatch.fnmatchcase(own, r)])
opus = mmd.parent / "claude-opus-5-6"
barred = lambda c: any(fnmatch.fnmatchcase(c, r[5:-1]) for r in RI.isolation_rules(opus) if r.startswith("Bash("))  # noqa: E731
check("a session in the folder of a model with claude in its key runs its own code by the full path, and still not Claude Code or its folder",
      not any(barred(c) for c in (f'cd "{RI.posix(opus)}"', f"python {RI.posix(opus)}/work/cad/build.py", f"python {opus}\\work\\cad\\build.py"))
      and all(barred(c) for c in ("claude", "claude -p hello", "claude.exe -p x", "C:/Users/a/.local/bin/claude.exe", '"C:/a/claude" -p x', "ls ~/.claude", "cat /c/Users/a/.claude/settings.json",
                                  "cat ~/.claude.json", "npx @anthropic-ai/claude-code", "echo $CLAUDE_CONFIG_DIR", "ls AppData/Local/Claude/x", f"cd {RI.posix(opus)} && claude -p x")),
      [c for c in ("claude", "claude -p hello", "ls ~/.claude") if not barred(c)])


def stream(*calls):
    rows = []
    for i, (name, inp, result, err) in enumerate(calls):
        rows.append({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": f"u{i}", "name": name, "input": inp}]}})
        rows.append({"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": f"u{i}", "content": result, "is_error": err}]}})
    f = TMP / "stream.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    return PA.audit_stream(f, AUDITED or mmd)


AUDITED = None


keep_pa = PA.REF_WORDS, PA.ALLOWED
outside = f"{TMP.drive}/zz_no_such_folder/notes.txt" if _os.name == "nt" else "/home/zz_no_such_folder/notes.txt"
PA.REF_WORDS, PA.ALLOWED = [PA.norm("Answer_Key"), "/.claude"], [PA.norm(str(TMP / "env"))]
a1 = stream(("Read", {"file_path": str(mmd / "work" / "contract.json")}, "{}", False),
            ("Bash", {"command": f"{TMP / 'env' / 'Scripts' / 'python.exe'} work/check.py"}, "ok", False))
a2 = stream(("Read", {"file_path": outside}, "refused", True))
a3 = stream(("Bash", {"command": "type work\\ANSWER_key.txt"}, "the values", False))
a4 = stream(("Bash", {"command": "dir"}, "answer_key.txt  contract.json", False))
a5 = stream(("Read", {"file_path": outside}, "some text", False))
PA.REF_WORDS = ["/.claude"]
a6 = stream(("Bash", {"command": "type work\\ANSWER_key.txt"}, "the values", False))
a11 = stream(("Bash", {"command": f"{TMP / 'env' / 'Scripts' / 'python.exe'} tools/fetch.py https://maker.example/c/docs/a/sheet.pdf ezs"},
              '{"ok": true, "file": "work/vendor/ezs.pdf"}', False))
FAR = TMP if _os.name == "nt" else Path("/home") / TMP.name
AUDITED = FAR / "two words" / "B01_x" / "opus"
if _os.name == "nt":
    (AUDITED / "work").mkdir(parents=True)
PA.ALLOWED = [PA.norm(str(FAR / "two words" / "env"))]
a7 = stream(("Read", {"file_path": str(AUDITED / "work" / "contract.json")}, "{}", False),
            ("Bash", {"command": f'& "{FAR / "two words" / "env" / "Scripts" / "python.exe"}" "work/my check.py"'}, "ok", False))
a8 = stream(("Read", {"file_path": str(FAR / "two words" / "B01_x" / "cad" / "x.step")}, "some text", False))
AUDITED = None
PA.REF_WORDS, PA.ALLOWED = keep_pa
slug_w = re.sub(r"[^A-Za-z0-9]", "-", str(mmd.resolve()))
saved_w = "[Binary content (application/pdf, 2.2MB) also saved to C:\\Users\\me\\.claude\\projects\\{}\\0a1b\\tool-results\\webfetch-1.pdf]"
a9 = stream(("WebFetch", {"url": "https://maker.example/sheet.pdf", "prompt": "the size"}, "No readable text.\n\n" + saved_w.format(slug_w), False))
a10 = stream(("WebFetch", {"url": "https://maker.example/sheet.pdf", "prompt": "the size"}, "No readable text.\n\n" + saved_w.format("C--other-project"), False))
check("path audit: the notice that a fetched PDF was saved in the session's own records is not a reach; another session's folder is",
      not a9["contaminated"] and not a9["results_showing_reference"] and a10["contaminated"], (a9, a10))
check("path audit: saving a PDF from a web address with tools/fetch.py is not a path outside the folder", not a11["flagged"] and not a11["contaminated"], a11)


def stream_s(sid, *calls):
    rows = [{"type": "system", "subtype": "init", "session_id": sid}]
    for i, (name, inp, result, err) in enumerate(calls):
        rows += [{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": f"s{i}", "name": name, "input": inp}]}},
                 {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": f"s{i}", "content": result, "is_error": err}]}}]
    f = TMP / "stream_s.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    return PA.audit_stream(f, mmd)


sid_w = "3cc47c6f-45e0-4b79-9d81-d23c2e31e26e"
own_w = "C:\\Users\\me\\.claude\\projects\\" + slug_w + "\\" + sid_w + "\\tool-results\\mcp-cadtwin-rigid-rigid_contract-1.txt"
note_w = "Error: result (111,644 characters) exceeds maximum allowed tokens. Output has been saved to " + own_w + ".\nFormat: JSON with schema"
a12 = stream_s(sid_w, ("mcp__cadtwin-rigid__rigid_contract", {"action": "check"}, note_w, False),
               ("Read", {"file_path": own_w, "offset": 1, "limit": 200}, '{"status": "ok"}', False),
               ("Bash", {"command": "python -c \"import json; json.load(open(r'" + own_w + "'))\""}, "", True))
a13 = stream_s("another-session", ("mcp__cadtwin-rigid__rigid_contract", {"action": "check"}, note_w, False))
a14 = stream_s(sid_w, ("Read", {"file_path": own_w.replace(sid_w, "0a1b2c3d")}, "the results of another session", False))
check("path audit: a result too large to show, which Claude Code saved in the session's own tool-results folder, is the session's own: the "
      "notice and reading it are no reach; the notice in another session, or reading another session's results, is",
      not a12["contaminated"] and not a12["flagged"] and a13["contaminated"] and a14["contaminated"], (a12, a13["reached"], a14["reached"]))
t_pic = time.time()
a15 = stream_s(sid_w, ("Read", {"file_path": str(mmd / "work" / "view.png")}, [{"type": "image", "source": {"type": "base64", "data": "ab/d+" * 60000}}], False))
check("path audit: a picture an agent looked at, one word of 300,000 letters in the record, is read in seconds and is no reach",
      time.time() - t_pic < 10 and not a15["contaminated"], (round(time.time() - t_pic, 1), a15["reached"]))


def said(**more):
    f = TMP / "stream.jsonl"
    f.write_text(json.dumps({"type": "user", "message": {"content": [{"type": "text", "text": "This session is being continued from a previous "
                                                                                    "conversation that ran out of context."}]}, **more}), encoding="utf-8")
    return PA.audit_stream(f, mmd)


check("path audit: the summary Claude Code writes when a long session goes on is the session's own; a text from somebody else is not",
      not said(isSynthetic=True)["contaminated"] and said()["contaminated"] and said()["inbound_messages"][0]["why"] == "user text outside the prompt",
      (said(isSynthetic=True), said()))


def tiny_pdf(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in at)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)


class PdfServer(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = {"/sheet.pdf": b"%PDF-1.4 data sheet", "/page": b"<html>not a pdf</html>", "/real.pdf": tiny_pdf("Holding torque 4 N m")}.get(self.path)
        if self.path == "/moved":
            self.send_response(302)
            self.send_header("Location", "/sheet.pdf")
            self.end_headers()
        elif self.path == "/odd":
            self.wfile.write(b"no status line\r\n\r\n")
        elif body is None:
            self.send_error(404)
        else:
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    def log_message(self, *a):
        pass


def refused(*a, **k):
    try:
        FT.fetch(*a, **k)
        return ""
    except FT.Refused as e:
        return str(e)


FS = importlib.util.spec_from_file_location("cadtwin_fetch", TOOL / "fetch.py")
FT = importlib.util.module_from_spec(FS)
FS.loader.exec_module(FT)
srv = http.server.HTTPServer(("127.0.0.1", 0), PdfServer)
threading.Thread(target=srv.serve_forever, daemon=True).start()
web_f, out_f = f"http://127.0.0.1:{srv.server_port}", TMP / "fetched" / "work" / "vendor"
real_public, FT.public = FT.public, (lambda url: url)
r_f = FT.fetch(web_f + "/moved", "EZS data sheet.pdf", out_f)
t_f = FT.fetch(web_f + "/real.pdf", None, TMP / "fetched_text")
no_local = (refused(web_f + "/page", None, out_f), refused(web_f + "/gone.pdf", None, out_f))
FT.public = real_public
no_f = (*no_local, refused(web_f + "/sheet.pdf", None, out_f), refused("http://127.0.0.1/sheet.pdf", None, out_f),
        refused("http://10.1.2.3/sheet.pdf", None, out_f), refused("file:///c:/x.pdf", None, out_f))
md_k = TMP / "desk" / "gpt"
out_k, real_load = md_k / RI.FE.OUT, FT.download


def no_net(url):
    raise FT.Refused("no answer (no network)")


FT.download = no_net
with RI.fetch_desk(md_k, True):
    k_no = refused(web_f + "/sheet.pdf", None, out_k)
    RI.FE.public, keep_k = (lambda url: url), RI.FE.public
    k_odd, k_row, k_page = refused(web_f + "/odd", None, out_k), FT.fetch(web_f + "/moved", "held", out_k), refused(web_f + "/page", None, out_k)
    RI.FE.public = keep_k
k_off = refused(web_f + "/sheet.pdf", None, out_k)
FT.download = real_load
srv.shutdown()
check("the PDF tool in a session without a network (Codex): the program that runs the session saves the PDF for it, under the same rules, and only "
      "while the session runs",
      k_row["file"].endswith("vendor/held.pdf") and (out_k / "held.pdf").read_bytes() == b"%PDF-1.4 data sheet" and k_row["from"].endswith("/sheet.pdf")
      and "usual port" in k_no and k_odd.startswith("no answer (") and "does not give a PDF" in k_page and "no network" in k_off
      and sorted(q.name for q in out_k.iterdir()) == ["fetched.json", "held.pdf"], (k_row, k_odd, k_no, k_page, k_off))
check("the PDF tool: a PDF is saved with its address and hash, also after a redirect; a page that is no PDF, a missing file, "
      "another port, a local or private address and a file address are refused",
      r_f["file"].endswith("vendor/EZS_data_sheet.pdf") and (out_f / "EZS_data_sheet.pdf").read_bytes() == b"%PDF-1.4 data sheet"
      and r_f["url"].endswith("/moved") and r_f["from"].endswith("/sheet.pdf") and RI.read_json(out_f / "fetched.json") == [r_f]
      and r_f["text"] is None and "could not be taken out" in r_f["note"]
      and "does not give a PDF" in no_f[0] and "404" in no_f[1] and "usual port" in no_f[2] and "not a public address" in no_f[3]
      and "not a public address" in no_f[4] and "only http" in no_f[5] and sorted(q.name for q in out_f.iterdir()) == ["EZS_data_sheet.pdf", "fetched.json"], (r_f, no_f))
words_f = Path(t_f["text"]).read_text(encoding="utf-8") if t_f.get("text") else ""
check("the PDF tool writes the text of the PDF beside it, one block per page (where the environment has pypdf)",
      (t_f["text"].endswith("fetched_text/real.txt") and words_f.startswith("=== page 1 ===") and "Holding torque 4 N m" in words_f
       and (t_f["pages"], t_f["pages_in_text"], t_f["pages_without_text"]) == (1, 1, 0))
      if importlib.util.find_spec("pypdf") else (t_f["text"] is None and "pypdf" in t_f["note"]), t_f)
fmd = TMP / "fetchmods" / "F01_x" / "gpt"
(fmd / "logs").mkdir(parents=True)
RI.fetch_tool(fmd, "round0")
had_f = (fmd / "tools" / "fetch.py").read_bytes() == (TOOL / "fetch.py").read_bytes()
RI.fetch_tool(fmd, "prep1")
gone_f = not (fmd / "tools" / "fetch.py").exists()
RI.write_json(RI.module_info(fmd.parent), {"web": False})
RI.fetch_tool(fmd, "round0")
check("the PDF tool is in a session's tools only where the web is on: stage 1 and the CAD sessions, not stage 3, not a module without web",
      had_f and gone_f and not (fmd / "tools" / "fetch.py").exists() and "tools/fetch.py" in AF.WEB_ON and "fetch" not in AF.WEB_OFF)
check("path audit: a model folder and an environment with a blank in their paths pass, the folder next to them does not",
      not a7["flagged"] and a8["contaminated"], (a7, a8))
check("path audit: the model folder and the agent's environment pass, a refused outside path is only counted",
      not a1["contaminated"] and not a1["flagged"] and not a2["contaminated"] and a2["attempts_blocked"] == 1, (a1, a2))
check("path audit: a forbidden word in a call or in a result, or an outside path that was read, contaminates",
      a3["contaminated"] and a4["contaminated"] and a4["results_showing_reference"] and a5["contaminated"]
      and "outside" in a5["flagged"][0]["why"][0] and not a6["contaminated"], (a3, a4, a5, a6))
root = TMP / "more"


def session_more(md, mid, model, rnd, prompt, sid, resume, log, tag=None, prev_tag=None):
    SEEN.append(("A70", tag, prompt))
    meta = {"tag": tag, "session_id": "thread-1", "problems": [], "result": {"subtype": "error_max_turns" if tag == "round0" else "success"}}
    if tag != "round0":
        RI.revised_path(md).write_bytes(b"made v1")
        (md / "revised_log.txt").write_text("plate")
        RI.write_json(md / "work" / "cad_revisions.json", {"up_axis": "+Z", "changes": []})
        (md / "round0" / "READY").write_text("")
    say(md, tag, "finished after the limit" if tag != "round0" else "")
    RI.write_json(md / "logs" / f"{tag}_run.json", meta)
    return meta


RI.run_session = session_more
mo = text_module("A70_more", reference=False) / "gpt"
main(root, "A70", "--prepare")
st1 = AF.state(mo)
main(root, "A70", "--prepare", "--retry")
check("round 0 that stops at the turn or cost limit goes on in the same session instead of starting over",
      st1 == "failed0" and AF.state(mo) == "chat0" and [t for m, t, _ in SEEN if m == "A70"] == ["round0", "round0_more_1"]
      and "reached a limit" in SEEN[-1][2] and not (mo.parent / "_old").exists()
      and AF.chat_rows(mo, "0")[0]["text"] == "finished after the limit", (st1, AF.state(mo)))
def session_usage(md, mid, model, rnd, prompt, sid, resume, log, tag=None, prev_tag=None):
    SEEN.append(("A71", tag, prompt))
    meta = {"tag": tag, "session_id": "thread-1", "problems": ["usage_limit"] if tag == "round0" else [], "usage_limit": tag == "round0",
            "result": {"subtype": None if tag == "round0" else "success"}}
    if tag != "round0":
        RI.revised_path(md).write_bytes(b"made v1")
        (md / "revised_log.txt").write_text("plate")
        RI.write_json(md / "work" / "cad_revisions.json", {"up_axis": "+Z", "changes": []})
        (md / "round0" / "READY").write_text("")
    say(md, tag, "finished after the reset" if tag != "round0" else "")
    RI.write_json(md / "logs" / f"{tag}_run.json", meta)
    return meta


RI.run_session = session_usage
mu = text_module("A71_usage", reference=False) / "gpt"
main(root, "A71", "--prepare")
su1 = AF.state(mu)
main(root, "A71", "--prepare", "--retry")
check("round 0 that stops at the usage limit of the plan goes on in the same session after the reset",
      su1 == "failed0" and AF.state(mu) == "chat0" and [t for m, t, _ in SEEN if m == "A71"] == ["round0", "round0_more_1"]
      and not (mu.parent / "_old").exists(), (su1, AF.state(mu)))


def session_time(md, mid, model, rnd, prompt, sid, resume, log, tag=None, prev_tag=None):
    SEEN.append(("A72", tag, prompt))
    WENT.append((sid, resume))
    meta = {"tag": tag, "session_id": "thread-2", "problems": [], "result": {"subtype": "error_max_budget_usd"} if tag == "round0" else {}}
    if tag == "round0":
        (md / "work" / "cad").mkdir(parents=True, exist_ok=True)
        (md / "work" / "cad" / "half.txt").write_text("half made")
    else:
        RI.revised_path(md).write_bytes(b"made v1")
        (md / "revised_log.txt").write_text("plate")
        RI.write_json(md / "work" / "cad_revisions.json", {"up_axis": "+Z", "changes": []})
        (md / "round0" / "READY").write_text("")
    say(md, tag, "finished after the cost limit" if tag != "round0" else "")
    RI.write_json(md / "logs" / f"{tag}_run.json", meta)
    return meta


WENT = []
RI.run_session = session_time
mt = text_module("A72_time", reference=False) / "gpt"
main(root, "A72", "--prepare")
st_t, lim_t = AF.state(mt), AF.at_limit(mt)
row_t, todo_t = FLOW.module_status(root, mt.parent, "gpt", {})
sid_t = AF.session(mt).get("session_id")
RI.write_json(mt / "logs" / "session.json", {**AF.session(mt), "session_id": None})
lost_t = AF.at_limit(mt)
RI.write_json(mt / "logs" / "session.json", {**AF.session(mt), "session_id": sid_t})
main(root, "A72", "--prepare", "--retry")
check("round 0 that stops at its cost limit goes on in the same session, with what it made, instead of starting over",
      st_t == "failed0" and lim_t == "cost" and lost_t is None and AF.state(mt) == "chat0"
      and [t for m, t, _ in SEEN if m == "A72"] == ["round0", "round0_more_1"] and WENT == [(None, False), ("thread-2", True)]
      and "reached a limit" in SEEN[-1][2] and not (mt.parent / "_old").exists() and (mt / "work" / "cad" / "half.txt").exists(),
      (st_t, lim_t, lost_t, AF.state(mt), WENT))
check("status asks whether a CAD session that stopped at a limit goes on or starts over, and stops asking once it went on",
      row_t["cad"]["status"] == "failed" and row_t["cad"]["stopped"] == "cost" and todo_t["kind"] == "resume" and todo_t["module"] == "A72"
      and "cost limit" in todo_t["text"] and "--retry" in todo_t["text"] and "--restart" in todo_t["text"]
      and FLOW.module_status(root, mt.parent, "gpt", {})[0]["cad"]["stopped"] is None, (row_t["cad"], todo_t))
log_t = TMP / "said.log"
log_t.write_text("\n".join(f"2026-01-01T10:00:0{n}+00:00 {x}" for n, x in enumerate(
    ("Session ended: round0", "one", "two", "three", "Round 0 is not accepted: the reason", "command: A72 --prepare | state failed0", "peak memory 2 GB"))) + "\n\n", encoding="utf-8")
check("a step that failed carries the last lines of its log for the page (no time, not the line of the command or of the memory); a step that did not fail carries none",
      FLOW.last_said(log_t) == ["one", "two", "three", "Round 0 is not accepted: the reason"] and FLOW.last_said(TMP / "no_such.log") == []
      and row_t["cad"]["said"] and all(not x[:4].isdigit() and not x.startswith("command:") for x in row_t["cad"]["said"]) and len(row_t["cad"]["said"]) <= 4
      and "said" not in FLOW.module_status(root, mt.parent, "gpt", {})[0]["cad"], row_t["cad"].get("said"))


def session_cut(md, mid, model, rnd, prompt, sid, resume, log, tag=None, prev_tag=None):
    SEEN.append(("A79", tag, prompt))
    first_run = tag == "round0"
    meta = {"tag": tag, "session_id": "thread-3", "problems": [], "exit": 1 if first_run else 0, "interrupted": False,
            "result": {"num_turns": 0 if first_run else 1, "subtype": "success"}}
    if not first_run:
        RI.revised_path(md).write_bytes(b"made v1")
        (md / "revised_log.txt").write_text("plate")
        RI.write_json(md / "work" / "cad_revisions.json", {"up_axis": "+Z", "changes": []})
        (md / "round0" / "READY").write_text("")
    say(md, tag, "finished after the stop" if not first_run else "")
    RI.write_json(md / "logs" / f"{tag}_run.json", meta)
    return meta


RI.run_session = session_cut
mc = text_module("A79_cut", reference=False) / "gpt"
main(root, "A79", "--prepare")
st_c, lim_c = AF.state(mc), AF.at_limit(mc)
RI.write_json(mc / "logs" / "round0_run.json", {**RI.read_json(mc / "logs" / "round0_run.json"), "result": {"num_turns": 0, "subtype": "error"}})
err_c = AF.at_limit(mc)
RI.write_json(mc / "logs" / "round0_run.json", {**RI.read_json(mc / "logs" / "round0_run.json"), "result": {"num_turns": 0, "subtype": "success"}})
main(root, "A79", "--prepare", "--retry")
check("round 0 whose process was cut off (stopped by hand, lost) goes on in the same session; one that ended with its own error does not",
      st_c == "failed0" and lim_c == "stop" and err_c is None and AF.state(mc) == "chat0"
      and [t for m, t, _ in SEEN if m == "A79"] == ["round0", "round0_more_1"] and not (mc.parent / "_old").exists(), (st_c, lim_c, err_c, AF.state(mc), [t for m, t, _ in SEEN if m == "A79"], (mc.parent / "_old").exists()))
mc2 = text_module("A69_words", reference=False) / "gpt"
n_c = len(SEEN)
main(root, "A69", "--prepare")
main(root, "A69", "--prepare", "--retry", "--reply", "Use a belt instead.")
says_c = [(r["who"], r["text"]) for r in AF.chat_rows(mc2, "0")]
check("words the person stopped the first drawing for go to the session that goes on, and are kept in the talk before its answer",
      AF.state(mc2) == "chat0" and [t for _, t, _ in SEEN[n_c:]] == ["round0", "round0_more_1"] and SEEN[-1][2].endswith("Use a belt instead.")
      and says_c == [("person", "Use a belt instead."), ("agent", "finished after the stop")], (AF.state(mc2), SEEN[-1], says_c))


class Lost(BaseException):
    pass


def lost(md, tag, prompt, seen):
    """The process of the flow is gone in the middle of its first session: no line of it runs after that."""
    seen.append((tag, prompt))
    RI.begun(md / "logs", tag, "thread-5")
    RI.write_json(md / "logs" / "session.json", {**AF.session(md), "by": {"pid": 999999}})
    raise Lost


def session_lost(md, mid, model, rnd, prompt, sid, resume, log, tag=None, prev_tag=None):
    if tag == "round0":
        lost(md, tag, prompt, LOST)
    LOST.append((tag, sid, resume))
    return session_cut(md, mid, model, rnd, prompt, sid, resume, log, tag, prev_tag)


LOST = []
RI.run_session = session_lost
ml = text_module("A78_lost", reference=False) / "gpt"
try:
    main(root, "A78", "--prepare")
except Lost:
    pass
st_l, row_l, todo_l = AF.state(ml), *FLOW.module_status(root, ml.parent, "gpt", {})
main(root, "A78", "--prepare", "--retry")
check("round 0 whose whole process was lost (memory, power) before it could write its end goes on in the same session too",
      st_l == "failed0" and row_l["cad"]["stopped"] == "stop" and todo_l["kind"] == "resume" and AF.state(ml) == "chat0"
      and LOST[1:] == [("round0_more_1", "thread-5", True)] and not (ml.parent / "_old").exists() and "by" not in AF.session(ml), (st_l, row_l["cad"], todo_l, LOST[1:]))


def rate(five, week=0.3, extra=False):
    return {"type": "rate_limit_event", "rate_limit_info": {
        "status": "allowed_warning", "rateLimitType": "overage", "utilization": 0.77, "isUsingOverage": extra,
        "unifiedWindows": {"five_hour": {"utilization": five, "resetsAt": time.time() + 3600},
                           "seven_day": {"utilization": week, "resetsAt": time.time() + 90000}}}}


def reading(*a, **k):
    return RI.usage_reading(rate(*a, **k)["rate_limit_info"])


u1, u2 = reading(0.5), RI.usage_reading({"rateLimitType": "five_hour", "utilization": 0.95, "resetsAt": 1, "status": "allowed_warning"})
check("usage: a reading holds the windows of the plan and extra usage; nothing runs on a window at the limit or on extra usage; a window that has reset is not counted",
      u1["windows"]["five_hour"]["utilization"] == 0.5 and u1["extra"] is False and u1["extra_used"] == 0.77
      and RI.usage_over(u1, 0.9) is None and "five_hour" in RI.usage_over(u1, 0.5) and "seven_day" in RI.usage_over(reading(0.1, 0.96), 0.9)
      and "extra usage" in RI.usage_over(reading(0.1, extra=True), 0.9) and "five_hour" in RI.usage_over(u2, 0.9)
      and RI.usage_over(u2, 0.9, time.time()) is None and RI.usage_over(None, 0.9) is None, (u1, u2))
RI.write_json(RI.USAGE_SEEN, {"time": RI.now(), **reading(0.85)})
no_rule = RI.usage_rule() is None and RI.check_usage() is None
RI.write_json(RI.USAGE, {"stop_at": 0.9, "start_below": 0.8})
try:
    RI.check_usage()
    held = ""
except SystemExit as e:
    held = str(e)
RI.write_json(RI.USAGE_SEEN, {"time": RI.now(), **reading(0.5)})
check("usage: without USAGE.json there is no rule; with it no session starts on a last reading at start_below or more",
      no_rule and RI.usage_rule() == {"stop_at": 0.9, "start_below": 0.8} and "five_hour" in held and "0.85" in held and RI.check_usage() is None, held)
fake, fed = TMP / "fake_claude.py", TMP / "fake_claude.jsonl"
fake.write_text("import sys, time\nfor line in open(sys.argv[1], encoding='utf-8'):\n    print(line.strip(), flush=True)\ntime.sleep(float(sys.argv[2]))\n")


def fake_session(tag, nap, *events):
    fed.write_text("\n".join(json.dumps(e) for e in ({"type": "system", "subtype": "init", "tools": [], "mcp_servers": [], "model": "fixture"}, *events)))
    RI.session_cmd = lambda *a, **k: [sys.executable, str(fake), str(fed), str(nap)]
    t = time.time()
    with quiet():
        meta = REAL_SESSION(mu, "A71", "opus", 9, "p", f"sid-{tag}", False, RI.Log(mu), tag=tag)
    return meta, time.time() - t


real_cmd, RI.USAGE_POLL_S = RI.session_cmd, 0.3
try:
    g1, s1 = fake_session("usage_1", 60, rate(0.5), rate(0.93))
    try:
        fake_session("usage_2", 0.2)
        held2 = ""
    except SystemExit as e:
        held2 = str(e)
    RI.USAGE_SEEN.unlink()
    g3, s3 = fake_session("usage_3", 60, rate(0.2, extra=True))
    RI.USAGE_SEEN.unlink()
    g4, s4 = fake_session("usage_4", 1.0, rate(0.5))
    RI.USAGE.unlink()
    g5, s5 = fake_session("usage_5", 1.0, rate(0.99, extra=True))
finally:
    RI.session_cmd, RI.USAGE_POLL_S = real_cmd, 15
    for f in (RI.USAGE, RI.USAGE_SEEN):
        f.unlink(missing_ok=True)
check("usage: a running session is stopped when a window reaches stop_at or the service bills extra usage, recorded as a usage limit; "
      "the next session does not start; below the limit, or without the rule, a session runs to its end",
      "five_hour" in g1["usage_stop"] and g1["usage_limit"] and "usage_limit" in g1["problems"]
      and g1["usage"]["windows"]["five_hour"]["utilization"] == 0.93 and "0.93" in held2 and not (mu / "logs" / "usage_2_stream.jsonl").exists()
      and "extra usage" in g3["usage_stop"] and g3["usage_limit"]
      and "usage_stop" not in g4 and not g4["usage_limit"] and g4["exit"] == 0 and g4["usage"]["windows"]["five_hour"]["utilization"] == 0.5
      and "usage_stop" not in g5 and "usage" not in g5 and g5["exit"] == 0,
      (g1.get("usage_stop"), held2, g3.get("usage_stop"), g4.get("usage_stop"), g4.get("usage_limit"), g5.get("usage_stop"), s1, s3))
TOLD, real_conv = [], RI.CONVERSATIONS
RI.CONVERSATIONS = TMP / "claude_projects"
(RI.CONVERSATIONS / "C--here").mkdir(parents=True, exist_ok=True)
(RI.CONVERSATIONS / "C--here" / "sid-here.jsonl").write_text("{}")
fed.write_text(json.dumps({"type": "system", "subtype": "init", "tools": [], "mcp_servers": [], "model": "fixture"}))
RI.session_cmd = lambda md, model, prompt, sid, resume, tg=None: (TOLD.append((prompt, sid, resume)), [sys.executable, str(fake), str(fed), "0.1"])[1]
try:
    with quiet():
        here = REAL_SESSION(mu, "A71", "opus", 9, "p", "sid-here", True, RI.Log(mu), tag="conv_here")
        away = REAL_SESSION(mu, "A71", "opus", 9, "p", "sid-away", True, RI.Log(mu), tag="conv_away")
finally:
    RI.session_cmd, RI.CONVERSATIONS = real_cmd, real_conv
check("session: a session whose conversation is on this computer goes on in it; one whose conversation is not here (the project came from "
      "another computer) starts a new session that reads the folder first, and the new session is the one kept",
      TOLD[0][1:] == ("sid-here", True) and "handover" not in here and TOLD[1][2] is False and TOLD[1][1] not in ("sid-away", None)
      and RI.HANDOVER in TOLD[1][0] and away["session_id"] == TOLD[1][1] and away["handover"]["from"] and not RI.conversation_here("sid-away")
      and RI.conversation_here(None), (TOLD, here.get("handover"), away.get("handover")))
(root / "project.json").write_text("{}")
ask_p, CALLS = root / RI.PAUSE_FILE, []


def paused_session(tag, *events):
    fed.write_text("\n".join(json.dumps(e) for e in ({"type": "system", "subtype": "init", "tools": [], "mcp_servers": [], "model": "fixture"}, *events)))
    CALLS.clear()

    def cmd(md, model, prompt, sid, resume, tg=None):
        CALLS.append((prompt, sid, resume))
        return [sys.executable, str(fake), str(fed), "60" if len(CALLS) == 1 else "0.2"]
    RI.session_cmd = cmd
    log_p = mu / "logs" / "run.log"
    seen = log_p.read_text(encoding="utf-8").count("Paused (") if log_p.exists() else 0

    def person():
        time.sleep(0.8)
        RI.write_json(ask_p, {"asked": RI.now()})
        for _ in range(600):
            if log_p.exists() and log_p.read_text(encoding="utf-8").count("Paused (") > seen:
                break
            time.sleep(0.05)
        time.sleep(1.2)
        ask_p.unlink()
    threading.Thread(target=person, daemon=True).start()
    t = time.time()
    with quiet():
        meta = REAL_SESSION(mu, "A71", "opus", 9, "p", f"sid-{tag}", False, RI.Log(mu), tag=tag)
    return meta, time.time() - t, list(CALLS), sum(e.get("subtype") == "init" for e in RI.records(mu / "logs" / f"{tag}_stream.jsonl"))


real_cmd, RI.PAUSE_POLL_S = RI.session_cmd, 0.2
try:
    h1, s_h1, c_h1, n_h1 = paused_session("pause_1", {"type": "assistant", "message": {"content": []}})
    h2, s_h2, c_h2, n_h2 = paused_session("pause_2")
finally:
    RI.session_cmd, RI.PAUSE_POLL_S = real_cmd, 2
    ask_p.unlink(missing_ok=True)
    (root / "project.json").unlink()
check("pause: the running session is stopped and waits; after resume the same session goes on with the words that say so, in the same "
      "record; the time between is not run time; a session that had said nothing yet starts again under a new id",
      c_h1 == [("p", "sid-pause_1", False), (RI.GO_ON, "sid-pause_1", True)] and h1["paused"]["times"] == 1 and h1["paused"]["seconds"] >= 1.0
      and h1["wall_sec"] <= s_h1 - h1["paused"]["seconds"] + 0.3 and h1["exit"] == 0 and not h1["interrupted"] and n_h1 == 2
      and h1["session_id"] == "sid-pause_1" and c_h2[1][0] == "p" and c_h2[1][2] is False and c_h2[1][1] not in (None, "sid-pause_2")
      and h2["session_id"] == c_h2[1][1] and "paused" not in g4, (c_h1, h1.get("paused"), h1.get("wall_sec"), s_h1, n_h1, c_h2))
c1 = RI.session_cmd(mo, "opus", "p", "sid", False, tag="round0")
c2 = RI.session_cmd(mo, "opus", "p", "sid", False, tag="prep1")
c3 = RI.session_cmd(mo, "opus", "p", "sid", False, tag="chat0fix_1")
check("a session that draws the CAD gets its own turn and cost limits, one that fixes chosen parts lower ones, the others the usual ones",
      [c1[c1.index(k) + 1] for k in ("--max-turns", "--max-budget-usd")] == ["600", "40.0"]
      and [c2[c2.index(k) + 1] for k in ("--max-turns", "--max-budget-usd")] == ["120", "15.0"]
      and [c3[c3.index(k) + 1] for k in ("--max-turns", "--max-budget-usd")] == ["150", "15.0"] and not [k for k in RI.LIMITS if "time" in k], c1)

proj, LIB = TMP / "project", TMP / "library"
LIB.mkdir()
(LIB / "LIBRARY.md").write_text("# index\nmotor 42 x 42 x 40 mm\n", encoding="utf-8")
FLOW.LIBRARY = LIB
DESIGN = {"schema": "cadtwin.concept.v5", "requirements": [
    {"id": "R01", "text": "put powder into a vial", "group": "workflow", "level": "must"},
    {"id": "R02", "text": "at most KRW 5,000,000", "group": "budget", "level": "must", "limit": 5000000, "unit": "KRW"}],
    "modules": [
        {"id": "M01", "name": "doser", "kind": "new", "needs_cad": True, "requirements": ["R01"], "purpose": "Doses powder.",
         "principle": "An auger over a vial.", "components": [{"name": "plate", "role": "holds the vial", "source": "make"}],
         "sequence": ["the lid opens", "the auger turns"], "motions": [{"name": "lid", "type": "revolute"}],
         "input_state": "empty vial", "output_state": "vial with powder",
         "requires": [{"id": "M01-R01", "text": "holds one vial upright", "from": ["R01"]}],
         "size_m": [0.2, 0.1, 0.4], "place": {"x": 0.3, "y": 0.2, "yaw_deg": 0}, "power_w": 40,
         "cost": {"low": 1000000, "high": 2000000},
         "seats": [{"id": "S01", "name": "cup", "item": "I01", "x": 0.3, "y": 0.2, "z": 0.05, "filled": True}]},
        {"id": "M02", "name": "arm", "kind": "existing", "needs_cad": False, "requirements": [], "size_m": [0.2, 0.2, 0.8],
         "place": {"x": 0.8, "y": 0.4, "yaw_deg": 0}, "power_w": 400, "cost": {"excluded": True},
         "seats": [{"id": "S02", "name": "tray", "item": "I01", "x": 0.8, "y": 0.4, "z": 0.0}]}],
    "items": [{"id": "I01", "name": "vial", "title": "20 mL vial", "shape": "cylinder", "size_mm": [28, 61], "mass_g": 18, "count": 1}],
    "batch": {"item": "I01", "count": 1, "ends": [{"item": "I01", "seat": "S02"}]},
    "operations": [
        {"id": "O01", "step": 1, "kind": "act", "text": "The lid opens, the auger doses into the vial, the lid closes.", "module": "M01",
         "item": "I01", "from": "S01", "motions": ["lid"]},
        {"id": "O02", "step": 2, "kind": "transfer", "text": "The vial is taken to the tray.", "item": "I01", "from": "S01", "to": "S02", "by": "operator"}],
    "links": [{"id": "L01", "from": "M01", "to": "M02", "item": "vial with powder", "by": "M02"}],
    "workflow": [{"n": 1, "text": "Powder dispensing", "requirement": "R01", "module": "M01", "per": "sample"},
                 {"n": 2, "text": "Take the vial away", "requirement": "R01", "module": "M02", "per": "sample"}],
    "space": {"outline_m": [[0, 0], [1.2, 0], [1.2, 0.75], [0, 0.75]], "height_m": 0.9, "blocked": []}}
SEEN4, SUB4, MODE4 = [], [], {}


def session_4(md, mid, model, rnd, prompt, sid, resume, log, tag=None, prev_tag=None):
    SEEN4.append((tag, prompt))
    W = md / "work"
    if tag == "concept" or tag.startswith("reply_"):
        d = json.loads(json.dumps(DESIGN))
        d["modules"][0]["size_m"][2] = {"concept": 0.4, "reply_4": 0.25}.get(tag, 0.3)
        if tag == "reply_3":
            d["modules"][0]["purpose"] = "Doses powder slowly."
        if MODE4.get("reply") == "broken":
            d = {"schema": d["schema"], "requirements": "none"}
        RI.write_json(md / "design.json", d)
        (md / "READY").write_text("")
    elif tag == "round0":
        RI.revised_path(md).write_bytes(b"made v1")
        (md / "revised_log.txt").write_text("plate\n")
        RI.write_json(W / "cad_revisions.json", {"up_axis": "+Z", "changes": [
            {"name": "plate", "change": "added", "parts": ["plate"], "note": "M01-R01"}]})
        RI.write_json(W / "trace.json", {"schema": "cadtwin.trace.v1", "module": "M01", "parts": [
            {"id": "P01", "name": "plate", "source": "make", "requirements": ["M01-R01"], "reason": "holds the vial"},
            {"id": "P02", "name": "ghost", "source": "buy", "requirements": [], "reason": "listed, not drawn"}],
            "cautions": [{"id": "K01", "part": "P01", "kind": "access", "problem": "a finger can be caught"},
                         {"id": "K02", "part": "P02", "kind": "wiring", "problem": "no room for the plug"}], "unresolved": []})
        (md / "round0" / "READY").write_text("")
    elif tag.startswith("chat0") and MODE4.get("chat0") == "record":
        RI.write_json(W / "trace.json", {**RI.read_json(W / "trace.json"), "fits": [
            {"seat": "S01", "parts": ["P01"], "closes": [], "room_mm": 1.5, "lead_in_mm": 1.0, "how": "a well with a chamfered mouth"}]})
    elif tag.startswith("chat0") and MODE4.get("chat0"):
        pass
    elif tag.startswith("chat0"):
        RI.revised_path(md).write_bytes(b"made " + tag.encode())
    elif tag == "prep1":
        RI.write_json(W / "contract.json", {"bodies": [], "joints": [{"name": "lid", "status": "inferred", "evidence": [
            {"kind": "document", "ref": "lid", "text": "the lid opens 86 degrees", "basis": "source", "url": "https://maker.example/lid"}]}]})
        interview(md, "1", qs(2) + [{"id": "joints[lid].limits", "rule": "limits", "asked_by": "mcp", "part": "kinematics", "kind": "numbers",
                                     "question": "Limits of lid?", "target": "lid", "current": {"value": [0.0, 1.5], "status": "inferred"},
                                     "answer": "", "text": ""}])
    elif tag == "apply_round1" and SUB4:
        SUB4.clear()
        interview(md, "1_1", [{"id": "joints[lid].home", "rule": "home", "asked_by": "mcp", "part": "kinematics", "kind": "number",
                               "question": "Home of lid?", "target": "lid", "current": {"value": 0.0, "status": "inferred"},
                               "answer": "", "text": ""}])
    elif tag in ("apply_round1", "apply_round1_1"):
        (W / "ROUND1_DONE").write_text("")
    elif tag.startswith("chatc"):
        RI.write_json(W / "contract.json", {**RI.read_json(W / "contract.json"), "corrected": tag})
        if MODE4.get("chatc") == "end":
            (md / f"round{tag[4:tag.rindex('_')]}" / "DONE").write_text("")
        if MODE4.get("chatc") == "outside":
            RI.write_json(md / "logs" / "CONTAMINATED.json", {"round": rnd, "tag": tag, "time": RI.now(), "reached": [{"tool": "Read"}], "note": "x"})
    say(md, tag, "ok")
    meta = {"tag": tag, "session_id": "thread-4", "problems": [], "wall_sec": 2.0, "result": {"round_cost_usd": 0.5},
            **({"interrupted": True} if tag.startswith("chat0") and MODE4.get("chat0") == "stopped" else {})}
    RI.write_json(md / "logs" / f"{tag}_run.json", meta)
    return meta


def box6(lo, hi):
    V = np.array([[x, y, z] for z in (lo[2], hi[2]) for y in (lo[1], hi[1]) for x in (lo[0], hi[0])], "<f4")
    F = np.array([[0, 2, 1], [1, 2, 3], [4, 5, 6], [5, 7, 6], [0, 1, 4], [1, 5, 4], [2, 6, 3], [3, 6, 7], [0, 4, 2], [2, 4, 6], [1, 3, 5], [3, 7, 5]], "<u2")
    return {"p": base64.b64encode(V.tobytes()).decode(), "i": base64.b64encode(F.tobytes()).decode(), "it": "u16", "n": 12}


def build_4(md, contract, out, label, log, extras=None):
    rec = fake_build(md, contract, out, label, log, extras)
    (out / "contract" / "review" / "review_data.js").write_text("window.CADTWIN_REVIEW = " + json.dumps({
        "bodies": [{"name": "base", "visual": box6([0.0, 0.0, 0.0], [0.2, 0.1, 0.05])}, {"name": "lid", "visual": box6([0.05, 0.0, 0.2], [0.15, 0.1, 0.205])}],
        "joints": [{"name": "lid", "type": "revolute", "parent": "base", "child": "lid", "axis": [0, 1, 0], "origin": [0.2, 0, 0.2]}]}) + ";\n", encoding="utf-8")
    RI.write_json(out / "contract" / "report.json", {"joints": [
        {"name": "lid", "type": "revolute", "limits": {"lower": 0.0, "upper": 1.5}, "home": 0.0, "actuated": True},
        {"name": "free", "type": "revolute", "limits": {}, "home": 0.0}], "counts": {},
        "seats": [{"id": "S01", "passed": True}]})
    RI.write_json(out / "contract" / "scene.json", {"up_axis": {"axis": "+Z"}, "articulations": [
        {"name": "robot", "urdf": "robot.urdf", "fixed_base": True, "bodies": ["base", "lid"],
         "pose_m": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0.01], [0, 0, 0, 1]]}],
        "motions": [{"joint": "lid", "to": 1.5, "start_s": 0.0, "operation": "O01"}, {"joint": "lid", "to": 0.0, "after": 0, "operation": "O01"}]})
    (out / "contract" / "meshes").mkdir()
    (out / "contract" / "robot.urdf").write_text(
        '<robot name="robot"><link name="base"/><link name="lid"/><joint name="lid" type="revolute"><parent link="base"/>'
        '<child link="lid"/><limit lower="0" upper="1.5"/></joint></robot>', encoding="utf-8")
    return rec


def mcp_4(md, code, *args):
    if code == AF.INVENTORY:
        out = Path(args[1])
        out.mkdir(parents=True, exist_ok=True)
        RI.write_json(out / "inventory.json", {"source": {"sha256": RI.sha256(Path(args[0]))}, "occurrences": [
            {"name": "plate", "parent_id": None, "bbox_world_m": {"min": [0, 0, 0], "max": [0.2, 0.1, 0.05]}}]})
        return {"ok": True}
    return fake_mcp(md, code, *args)


def flow(*args):
    keep, sys.stdin = sys.argv, io.StringIO()
    sys.argv, buf = ["run.py", *map(str, args), "--json"], io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            rc = FLOW.main()
    finally:
        sys.argv = keep
    return rc, json.loads(buf.getvalue().strip().splitlines()[-1]), RI.read_json(proj / "project.json")


RI.run_session, RI.build, AF.mcp = session_4, build_4, mcp_4


def checked_4(md):
    RI.write_json(md / "work" / "cad_check.json", {"problems": []})
    text = md.parent / "text" / RI.TEXT_FILE
    RI.write_json(md / "work" / "cad_check_for.json", {"description": RI.sha256(text)[:12] if text.is_file() else None})


AF.geometry_check = checked_4
wf = TMP / "request.md"
wf.write_text("# Workflow\nPut powder into a vial.\n", encoding="utf-8")
with quiet():
    sys.argv = ["run.py", "new", str(proj), "--model", "gpt", "--workflow", str(wf)]
    FLOW.main()
doc = RI.read_json(proj / "project.json")
check("project: new makes the folder and project.json, nothing to do yet", doc["schema"] == "cadtwin.project.v3"
      and doc["entry"] == "workflow" and doc["stages"]["concept"]["status"] == "idle" and doc["todo"] is None
      and doc["input"]["workflow"] == "input/workflow.md", doc)
pl = TMP / "lost"
shutil.copytree(proj, pl)
gone, kept_4 = [], RI.run_session
RI.run_session = lambda md, mid, model, rnd, prompt, sid, resume, log, tag=None, prev_tag=None: lost(md, tag, prompt, gone)
try:
    flow(pl, "concept")
except Lost:
    pass


def session_on(md, mid, model, rnd, prompt, sid, resume, log, tag=None, prev_tag=None):
    gone.append((tag, prompt, sid, resume))
    RI.write_json(md / "design.json", DESIGN)
    (md / "READY").write_text("")
    return {"session_id": sid}


RI.run_session = session_on
st_pl = FLOW.concept_state(pl)
flow(pl, "concept", "--retry")
RI.run_session = kept_4
check("stage 1 whose process was lost in its first session goes on in that session, with what it made, instead of starting over",
      st_pl == "failed" and FLOW.concept_state(pl) == "ready" and [(g[0], *g[2:]) for g in gone] == [("concept",), ("concept_more_1", "thread-5", True)]
      and "write `READY` last" in gone[1][1] and not (pl / "_old").exists(), (st_pl, FLOW.concept_state(pl), [(g[0], *g[2:]) for g in gone]))
for n_w, going in enumerate((True, False)):  # its session goes on, or it left none and the concept starts over
    pw = TMP / f"lost_words_{n_w}"
    shutil.copytree(proj, pw)
    gone = []
    RI.run_session = lambda md, mid, model, rnd, prompt, sid, resume, log, tag=None, prev_tag=None: lost(md, tag, prompt, gone)
    try:
        flow(pw, "concept")
    except Lost:
        pass
    if not going:
        RI.write_json(pw / "concept" / "logs" / "concept_run.json", {"tag": "concept", "session_id": None, "problems": ["error"], "result": {"subtype": "error"}})
        (pw / "concept" / "logs" / "concept_start.json").unlink(missing_ok=True)
    RI.run_session = session_on
    rc_w, last_w, _ = flow(pw, "concept", "--retry", "--reply", "Only one arm.")
    RI.run_session = kept_4
    row_w = [json.loads(x) for x in (pw / "decisions.jsonl").read_text(encoding="utf-8").splitlines()][-1]
    check("stage 1 stopped in its first session takes what the person asks for" + (" in that session" if going else ", also when it has to start over"),
          rc_w == 0 and len(gone) == 2 and gone[1][0] == ("concept_more_1" if going else "concept") and gone[1][1].endswith("Only one arm.")
          and FLOW.concept_state(pw) == "ready" and (row_w["action"], row_w["result"]) == ("reply", "applied"), (rc_w, last_w, [(g[0], g[1][-60:]) for g in gone], row_w))
rc, last, doc = flow(proj, "concept")
cm = proj / "concept"
d4 = RI.read_json(cm / "design.json")
check("stage 1: the session gets the checker, the guidelines and the library index; the tool checks and writes the documents",
      rc == 0 and (cm / "tools" / "concept.py").exists() and (cm / "guidelines.md").exists()
      and (cm / "reference" / "LIBRARY.md").exists() and "reference/" in SEEN4[0][1] and "{" not in SEEN4[0][1].split("\n")[0]
      and d4["checks"] and d4["totals"]["cost"]["limit"] == 5000000 and d4["totals"]["cost"]["unit"] == "KRW"
      and (cm / "system.md").exists() and (cm / "descriptions" / "M01_doser.txt").exists(), d4.get("checks"))
CT = FLOW.concept_tool()


def split4(g, **kv):
    d = json.loads(json.dumps(DESIGN))
    d["requirements"] += [{"id": "R03", "text": "the arm is not part of it", "group": g, "level": "must", **kv}]
    for r in d["requirements"]:
        r.update(source="request", rationale="asked for", accept="it is so", verify={"by": "person", "at": "system"},
                 **({"binding": "result"} if r["group"] == "workflow" else {}))
    return {c["requirement"]: c["status"] for c in CT.check(d)["checks"] if c["requirement"]}


check("stage 1 checker: a budget or power sentence without a number is not checked beside one that has it; alone it is unknown",
      split4("budget") == {"R01": "pass", "R02": "pass"} and split4("power")["R03"] == "unknown"
      and split4("power", limit=1500, unit="W") == {"R01": "pass", "R02": "pass", "R03": "pass"}, split4("budget"))
d_o = json.loads(json.dumps(DESIGN))
d_o["modules"][0]["motions"] += [{"name": "shake", "type": "orbit", "radius_mm": 2, "note": "the table goes round without turning"},
                                 {"name": "tap", "type": "other", "note": "a vibration"}]
check("stage 1 checker: a motion that is neither a slide nor a turn (an orbit, a vibration) is a type of its own and needs no range",
      CT.check(d_o)["checks"][0]["status"] != "fail" and {"other", "orbit"} <= set(CT.MOTIONS), CT.check(d_o)["checks"][0])
check("stage 1 waits for the person: todo proceed, --json repeats it", doc["stages"]["concept"]["status"] == "waiting"
      and doc["todo"]["kind"] == "proceed" and doc["todo"]["files"]["system"] == "concept/system.md"
      and last["ok"] and last["todo"] == doc["todo"] and doc["todos"] == [doc["todo"]] and doc["running"] is None, doc["todo"])
mark = {**RI.read_json(proj / "project.json"), "running": {"stage": "cad", "module": None, "since": "t", "pid": 999999999, "log": None}}
RI.write_json(proj / "project.json", mark)
alive, FLOW.pid_alive = FLOW.pid_alive, (lambda pid: True)
rc, last, doc = flow(proj, "status")
FLOW.pid_alive = alive
check("a status call beside a running command keeps its mark and shows the stage as running",
      doc["running"] == {**mark["running"], "paused": None} and doc["stages"]["cad"]["status"] == "running" and last["stages"]["cad"] == "running"
      and flow(proj, "status")[2]["running"] is None and not list(proj.glob("project.json.*")), doc["running"])
RI.write_json(proj / "project.json", mark)
FLOW.pid_alive = lambda pid: True
rc_p, _, doc_p = flow(proj, "pause")
rc_p2 = flow(proj, "pause")[0]
rc_r, _, doc_r = flow(proj, "resume")
FLOW.pid_alive = alive
rc_p3 = flow(proj, "pause")[0]
RI.write_json(proj / RI.PAUSE_FILE, {"asked": "left behind"})
rc, last, doc = flow(proj, "concept", "--reply", "make the doser lower")
check("pause and resume: the request is written while a command runs and status shows it, resume takes it away; with nothing running "
      "there is nothing to pause, and a request left behind is gone when the next command starts",
      (rc_p, rc_p2, rc_r, rc_p3) == (0, 0, 0, 1) and doc_p["running"]["paused"]["by"] == "person" and doc_p["running"]["stage"] == "cad"
      and doc_r["running"]["paused"] is None and not (proj / RI.PAUSE_FILE).exists(), (rc_p, rc_p2, rc_r, rc_p3, doc_p["running"], doc_r["running"]))
check("stage 1 reply: the same session goes on, the words are recorded, the documents are written again",
      [t for t, _ in SEEN4] == ["concept", "reply_1"] and "make the doser lower" in SEEN4[-1][1]
      and json.loads((cm / "logs" / "replies.jsonl").read_text(encoding="utf-8"))["text"] == "make the doser lower"
      and RI.read_json(cm / "design.json")["modules"][0]["size_m"][2] == 0.3 and "300 mm" in (cm / "descriptions" / "M01_doser.txt").read_text(encoding="utf-8")
      and doc["stages"]["concept"]["seconds"] == 4.0 and doc["stages"]["concept"]["cost_usd"] == 1.0)
rc, last, doc = flow(proj, "concept", "--proceed")
m1 = proj / "modules" / "M01_doser"
ref4 = proj / "modules" / AF.REFERENCE
check("stage 1 accepted: a module folder with the description for each module that needs CAD, the system and the library as reference",
      (cm / "DONE").exists() and (m1 / "text" / RI.TEXT_FILE).exists() and RI.module_facts(m1)["create_from"] == "text"
      and not (proj / "modules" / "M02_arm").exists() and (ref4 / "system.md").exists()
      and (ref4 / "library" / "LIBRARY.md").exists() and doc["stages"]["concept"]["status"] == "done"
      and [(m["id"], m["folder"], (m["cad"] or {}).get("status")) for m in doc["modules"]]
      == [("M01", "modules/M01_doser", "idle"), ("M02", None, None)], doc["modules"])
some = TMP / "some_library"
for n in ("community/a/a.step", "components/motors/m.step"):
    (some / n).parent.mkdir(parents=True)
(some / "community/a/a.step").write_text("x", encoding="utf-8")
(some / "LIBRARY.md").write_text("post | holds | community/a/a.step | 1 x 1 x 1 | S1\n\n## components/motors (1)\ncomponents/motors/m.step | motor | 1 x 1 x 1 | S2\n", encoding="utf-8")
told_some = FLOW.library_here(some)
(some / "components/motors/m.step").write_text("x", encoding="utf-8")
check("a copy that lacks some of the listed models says which are there; one that has them all says nothing",
      "1 of the 2 are on this computer, in `library/community/`" in told_some and FLOW.library_here(some) == "", told_some)
sc0, y4 = RI.read_json(proj / "system" / "scene.json"), doc["stages"]["system"]
check("the scene is there as soon as the concept is accepted: a draft with every module as a box; the system stage waits for the packages",
      sc0["draft"] and [m["package"] for m in sc0["modules"]] == [None, None] and y4["status"] == "idle"
      and y4["scene"] == "system/scene.json" and y4["workflow"] is None and y4["assets"] is None
      and not (proj / "system" / "workflow.json").exists() and y4["isaac"]["status"] == "idle" and doc["todo"] is None
      and doc["stages"]["concept"]["version"] == RI.sha256(cm / "design.json")[:12] and not doc["stages"]["concept"]["stale"]
      and doc["input"]["version"] == doc["stages"]["concept"]["from"]["input"] == RI.sha256(proj / "input" / "workflow.md")[:12], y4)
rc, last, doc = flow(proj, "cad")
g4 = m1 / "gpt"
t4 = RI.read_json(g4 / "work" / "trace.json")
p4 = next(p for t, p in SEEN4 if t == "round0")
check("stage 2: the CAD session reads the description and the system; the tool adds the boxes, the missing parts and the bill of materials",
      AF.state(g4) == "chat0" and "reference/" in p4 and (g4 / "reference" / "system.md").exists()
      and "work/trace.json --envelope 200,100,300,300,200 --seats tools/seats.json --concept tools/concept.json`" in p4
      and RI.read_json(g4 / "tools" / "concept.json") == {"motions": ["lid"], "connections": [], "components": [], "safety": [], "operations": [
          {"id": "O01", "kind": "act", "motions": ["lid"], "text": "The lid opens, the auger doses into the vial, the lid closes."}],
          **({"handovers": RI.module_facts(m1)["handovers"]} if RI.module_facts(m1).get("handovers") else {})}
      and "every part stays inside it" in p4
      and (g4 / "reference" / "library" / "LIBRARY.md").samefile(LIB / "LIBRARY.md") and not (g4 / "reference" / "library").is_junction()
      and (g4 / "tools" / "check_cad.py").exists() and t4["parts"][0]["box_m"] == [[0, 0, 0], [0.2, 0.1, 0.05]]
      and t4["parts_not_in_cad"] == ["ghost"] and [c["position_m"] for c in t4["cautions"]] == [[0.1, 0.05, 0.025], None] and "P01,plate,make" in (g4 / "bom.csv").read_text(encoding="utf-8-sig"), t4)
c4 = doc["modules"][0]["cad"]
sc1 = RI.read_json(proj / "system" / "scene.json")
check("the draft scene follows a CAD that waits to be accepted: its box and its version are in the scene",
      sc1["draft"] and sc1["modules"][0]["box_m"] == [[0, 0, 0], [0.2, 0.1, 0.05]] and sc1["version"] != sc0["version"]
      and sc1["from"]["cad"] and not doc["stages"]["system"]["stale"] and doc["stages"]["system"]["status"] == "idle", sc1["modules"][0])
(g4 / "work" / "vendor").mkdir(parents=True, exist_ok=True)
RI.write_json(g4 / "work" / "vendor" / "fetched.json", [])
f4 = flow(proj, "status")[2]
check("the list of PDFs a session saved is named in project.json once it is there",
      c4["fetched"] is None and doc["stages"]["concept"]["fetched"] is None
      and f4["modules"][0]["cad"]["fetched"] == "modules/M01_doser/gpt/work/vendor/fetched.json", f4["modules"][0]["cad"])
check("stage 2 waits: the CAD, its trace, check and review page are named", c4["status"] == "waiting"
      and c4["bom"].endswith("gpt/bom.csv") and c4["trace"].endswith("work/trace.json") and c4["check"].endswith("work/cad_check.json")
      and c4["review"].endswith("round0/review/review.html") and doc["todo"] == {**doc["todo"], "kind": "proceed", "stage": "cad", "module": "M01"}, c4)
(g4 / "tools" / "check_cad.py").write_text("# the check as it was when the CAD was drawn", encoding="utf-8")
flow(proj, "cad", "--reply", "make the plate bigger")
check("stage 2: a session that changes the CAD on a reply works with the check the flow runs after it, not with the copy made when the CAD was drawn",
      (g4 / "tools" / "check_cad.py").read_bytes() == AF.CHECK_CAD.read_bytes())
n4 = len(SEEN4)
rc, last, doc = flow(proj, "cad", "M01", "--proceed")
check("stage 2: a change on request, then --proceed ends it without starting the interview",
      [t for t, _ in SEEN4[n4 - 1:]] == ["chat0_1"] and AF.state(g4) == "prep1" and doc["stages"]["cad"]["status"] == "done"
      and doc["modules"][0]["sim"]["status"] == "idle" and doc["todo"] is None, AF.state(g4))
again4 = TMP / "starts_over"
shutil.copytree(proj, again4)
ga4, n4 = again4 / g4.relative_to(proj), len(SEEN4)
old4 = ga4.parent / "_old"
had4 = len(list(old4.iterdir())) if old4.exists() else 0
rc_all = flow(again4, "cad", "--restart")[0]
left4 = (AF.state(ga4), len(SEEN4) - n4, len(list(old4.iterdir())) if old4.exists() else 0)
rc_one = flow(again4, "cad", "M01", "--restart")[0]
went4 = (AF.state(ga4), [t for t, _ in SEEN4[n4:]], len(list(old4.iterdir())) if old4.exists() else 0)
real_asked = FLOW.asked_now
FLOW.asked_now = lambda p, stage, module=None: f"WAITING HERE: {stage} {module}"
flow(again4, "cad", "M01", "--reply", "draw what the other module asks")
told_cad = SEEN4[-1]
flow(again4, "concept", "--reply", "take up the request of M02")
told_concept = SEEN4[-1]
FLOW.asked_now = real_asked
said4 = [json.loads(x)["text"] for x in (again4 / "concept" / "logs" / "replies.jsonl").read_text(encoding="utf-8").splitlines()]
check("a reply of the person reaches the agent together with the requests between modules that wait there: after the person's words, for that session only; "
      "the record of the person's words holds the person's words only",
      told_cad[0] == "chat0_1" and "draw what the other module asks" in told_cad[1] and told_cad[1].rstrip().endswith("WAITING HERE: cad M01")
      and not (ga4 / "work" / AF.ASKED).exists() and told_concept[0].startswith("reply_") and "take up the request of M02" in told_concept[1]
      and told_concept[1].rstrip().endswith("WAITING HERE: concept None") and said4[-1] == "take up the request of M02", (told_cad[1][-300:], told_concept[1][-300:]))
rq4 = TMP / "asks"
W4 = {"id": "W03", "kind": "water", "from": {"module": "M01", "port": "outlet"}, "to": {"module": "M02", "port": "rinse valve"}}
RI.write_json(rq4 / "project.json", {"schema": "cadtwin.project.v3", "model": "gpt"})
RI.write_json(rq4 / "concept" / "design.json", {"connections": [W4]})
for i4, t4 in (("M01", {"routes": [{"connection": "W03"}]}),
               ("M02", {"routes": [{"connection": "W03"}], "requests": [{"id": "Q01", "of": "M01", "connection": "W03", "what": "a second outlet for the rinse line",
                                                                         "why": "the rinse valve is new"}]})):
    RI.write_json(rq4 / "modules" / f"{i4}_x" / "gpt" / "work" / "trace.json", t4)
    RI.write_json(rq4 / "modules" / f"{i4}_x" / "gpt" / "logs" / "session.json", {"step": f"{i4}.step"})
    (rq4 / "modules" / f"{i4}_x" / "gpt" / f"{i4}_revised.step").write_text(i4, encoding="utf-8")
first4, none4 = FLOW.asked_now(rq4, "concept"), FLOW.asked_now(rq4, "cad", "M01")
RI.write_json(rq4 / "concept" / "design.json", {"connections": [{**W4, "from": {"module": "M01", "port": "outlet 2"}}]})
second4, then4, own4 = FLOW.asked_now(rq4, "concept"), FLOW.asked_now(rq4, "cad", "M01"), FLOW.asked_now(rq4, "cad", "M02")
check("the concept is told a request in full while its connection is as it was; once the concept has changed that connection a second reply no longer carries it, "
      "and it goes to the module that has not followed, with the connection it was answered with",
      "- M02:Q01: M02 asks of M01, connection W03: a second outlet for the rinse line Why: the rinse valve is new" in first4 and none4 == "" and second4 == ""
      and "- M02:Q01: M02 asks of M01, connection W03 (the concept answered it with connection W03): a second outlet for the rinse line" in then4 and own4 == "",
      (first4[-300:], second4, then4[-300:], own4))
del SEEN4[n4:]
check("stage 2: a module whose CAD is accepted starts over when the person names it (the folder is moved aside, round 0 runs again and waits); "
      "the command for every module leaves an accepted CAD alone",
      left4 == ("prep1", 0, had4) and went4 == ("chat0", ["round0"], had4 + 1) and rc_one == 0
      and RI.read_json(again4 / "project.json")["modules"][0]["cad"]["status"] == "waiting" and AF.state(g4) == "prep1", (left4, went4, rc_all, rc_one))
rc, last, doc = flow(proj, "sim")
p4 = next(p for t, p in SEEN4 if t == "prep1")
check("stage 3: the interview prompt takes the documents as the proposal the person reviews; the questionnaire waits",
      "as `inferred` with evidence of kind `document`" in p4 and "work/trace.json" in p4 and AF.state(g4) == "answer1"
      and doc["todo"]["kind"] == "answers" and doc["todo"]["files"]["kinematics"].endswith("round1/kinematics.json"), doc["todo"])
td4 = TMP / "tidy_mod" / "gpt"
RI.write_json(td4 / "logs" / "session.json", {"step": "m.step"})
for name4 in ("bom.csv", "left_over.txt", "notes.txt", "m.step", "m_revised.step"):
    (td4 / name4).write_text("x", encoding="utf-8")
AF.tidy(td4, lambda *a, **k: None)
check("stage 3: when a session's leftovers are tidied away the bill of materials of stage 2 stays in the module's folder",
      sorted(f.name for f in td4.iterdir() if f.is_file()) == ["bom.csv", "m.step", "m_revised.step", "notes.txt"]
      and (td4 / "work" / "_moved_extras" / "left_over.txt").exists(),
      sorted(f.name for f in td4.iterdir()))
k4 = RI.read_json(g4 / "round1" / "kinematics.json")["questions"]
check("stage 3: what the contract holds comes as the proposed answer with its basis and source; the rest stays empty",
      k4[2]["proposed"]["answer"] == [0.0, 1.5] and k4[2]["proposed"]["basis"] == "source" and k4[2]["answer"] == [0.0, 1.5]
      and k4[2]["answered_by"] == "proposal" and k4[2]["joint"] == "lid"
      and k4[2]["proposed"]["evidence"] == [{"id": None, "title": "the lid opens 86 degrees", "url": "https://maker.example/lid", "page": None}]
      and k4[0]["proposed"]["answer"] is None and k4[0]["proposed"]["basis"] == "open" and k4[0]["answer"] == ""
      and "answered_by" not in k4[0], k4)
answer_all(g4, "1")
rc, last, doc = flow(proj, "sim", "--note", "memo")
check("stage 3: a proposal left as it is waits until the person submits", AF.state(g4) == "answer1" and len(SEEN4) == n4 + 1
      and doc["todo"]["kind"] == "answers" and "--submit" in doc["todo"]["text"], doc["todo"])
SUB4.append(1)
rc, last, doc = flow(proj, "sim", "--submit", "--note", "memo")
check("stage 3: one submit covers one questionnaire; the sub-round that session wrote waits with its own proposals",
      rc == 0 and last["ok"] and AF.state(g4) == "answer1_1" and doc["todo"]["kind"] == "answers"
      and doc["todo"]["files"]["kinematics"].endswith("round1_1/kinematics.json") and not (g4 / "logs" / "answers_round1_1").exists()
      and RI.read_json(g4 / "round1_1" / "kinematics.json")["questions"][0]["answered_by"] == "proposal", (rc, last, AF.state(g4)))
q11 = RI.read_json(g4 / "round1_1" / "kinematics.json")
q11["questions"][0].update(answer="", answered_by="user")
RI.write_json(g4 / "round1_1" / "kinematics.json", q11)
flow(proj, "sim", "--submit", "--note", "memo of the sub-round", "--by", "9e")
rr = RI.read_json(g4 / "result" / "review_record.json")
check("stage 3: sent in the person's place, a questionnaire with an empty answer goes through and the empty answer goes as unknown",
      AF.state(g4) == "chat2" and [(r["id"], r["final"], r["answered_by"], r["by_person"]) for r in rr["questions"]][3]
      == ("joints[lid].home", "unknown", "unattended", False), (AF.state(g4), rr["questions"][3]))
check("stage 3: the review record says what was proposed, what was submitted, what nobody looked at and who sent each questionnaire",
      rr["counts"] == {"questions": 4, "proposed": 2, "seen": 0, "changed": 1, "left_without_a_look": 1, "by_person": 2, "unattended": 1, "kept": 0,
                       "unknown": 0, "skipped": 0, "rejected": 0, "conflict": 0, "demoted": 0}
      and rr["schema"] == "cadtwin.review_record.v2" and [(x["round"], x["by"]) for x in rr["submitted"]] == [("1", "person"), ("1_1", "9e")]
      and [q["by_person"] for q in rr["questions"]] == [True, True, False, False]
      and RI.read_json(g4 / "logs" / "answers_round1_1" / "received.json")["by"] == "9e"
      and [(r["id"], r["proposed"], r["final"], r["answered_by"]) for r in rr["questions"]][2] == ("joints[lid].limits", [0.0, 1.5], [0.0, 1.5], "proposal"), rr["counts"])
rc, last, doc = flow(proj, "sim")
check("stage 3: after the answers the model waits for a look", AF.state(g4) == "chat2" and doc["todo"]["stage"] == "sim"
      and doc["todo"]["kind"] == "proceed" and len(SEEN4) == n4 + 3, AF.state(g4))
rc, last, doc = flow(proj, "sim", "--proceed")
check("stage 3 done: the package is named, the times and costs are split between the stages", AF.state(g4) == "done"
      and doc["modules"][0]["sim"]["package"].endswith("result/package") and doc["stages"]["sim"]["status"] == "done"
      and doc["modules"][0]["sim"]["record"].endswith("result/review_record.json")
      and doc["modules"][0]["cad"]["cost_usd"] == 1.0 and doc["modules"][0]["sim"]["cost_usd"] == 1.5
      and {k: doc["stages"]["cad"][k] for k in ("status", "seconds", "cost_usd")} == {"status": "done", "seconds": 4.0, "cost_usd": 1.0}
      and doc["stages"]["sim"]["seconds"] == 6.0, doc["modules"][0])
v4, ov4 = doc["modules"][0]["sim"]["verdict"], RI.read_json(proj / doc["modules"][0]["sim"]["open"])
dl4 = [json.loads(x) for x in (proj / "decisions.jsonl").read_text(encoding="utf-8").splitlines()]
check("made is not verified: every stage and module says what was checked and what is still open; the values no person confirmed are "
      "listed, and every decision is logged with who made it",
      v4["made"] and not v4["verified"] and v4["open"] == ["1 values no person confirmed (1 assumed)",
                                                         "the answers were sent by 9e in the person's place: no person looked at them", "not run in Isaac Sim"]
      and ov4["schema"] == "cadtwin.open_values.v1" and ov4["counts"] == {"assumed": 1} and ov4["values"][0]["what"] == "up_axis"
      and doc["modules"][0]["cad"]["verdict"] == {"made": True, "verified": False, "checks": {"pass": 1, "fail": 0, "unknown": 0}, "open": ["2 cautions not looked at"]}
      and doc["stages"]["cad"]["verdict"]["open"] == ["M01: 2 cautions not looked at"]
      and doc["stages"]["concept"]["verdict"]["checks"] == {"pass": 10, "fail": 0, "unknown": 10}
      and "C06 (record, unknown): link L01: missing M02.input_state" in doc["stages"]["concept"]["verdict"]["open"]
      and doc["stages"]["system"]["verdict"]["made"] and not doc["stages"]["system"]["verdict"]["verified"]
      and "not run in Isaac Sim" in doc["stages"]["system"]["verdict"]["open"][-1]
      and doc["decisions"] == {"log": "decisions.jsonl", "by_person": 6, "on_behalf": 1}
      and [(x["stage"], x["module"], x["action"], x["by"]) for x in dl4] == [
          ("concept", None, "reply", "person"), ("concept", None, "accept", "person"), ("cad", "M01", "reply", "person"), ("cad", "M01", "accept", "person"),
          ("sim", "M01", "submit", "person"), ("sim", "M01", "submit", "9e"), ("sim", "M01", "accept", "person")],
      (v4, ov4, doc["decisions"], doc["stages"]["concept"]["verdict"], doc["modules"][0]["cad"]["verdict"]))
y4, names4 = doc["stages"]["system"], zipfile.ZipFile(proj / "system" / "assets.zip").namelist()
check("with every package made, the scene, the workflow and the assets bundle are written without a call; the person is asked about Isaac Sim",
      y4["status"] == "done" and not y4["stale"] and y4["assets"] == "system/assets.zip" and y4["version"] and y4["from"]["sim"]
      and {"README.txt", "scene.json", "workflow.json", "modules/M01_doser/report.json"} <= set(names4)
      and y4["isaac"]["status"] == "idle" and doc["todo"]["kind"] == "isaac"
      and doc["modules"][0]["sim"]["version"] == RI.sha256(g4 / "result" / "contract.json")[:12]
      and doc["modules"][0]["cad"]["version"] == RI.sha256(RI.revised_path(g4))[:12] and not doc["modules"][0]["cad"]["stale"], y4)
rc, last, doc = flow(proj, "system")
sc, wk = RI.read_json(proj / "system" / "scene.json"), RI.read_json(proj / "system" / "workflow.json")
shutil.copytree(proj / doc["modules"][0]["sim"]["package"], TMP / "package_kept")
a4, b4 = sc["modules"]
check("system: every module stands at its place, with its package or as a box",
      doc["stages"]["system"]["status"] == "done" and a4["package"].endswith("result/package") and a4["urdf"] == ["robot.urdf"]
      and [round(a4["pose"][i][3], 6) for i in range(3)] == [0.2, 0.15, 0.0] and b4["package"] is None
      and b4["size_m"] == [0.2, 0.2, 0.8] and b4["place"]["x"] == 0.8 and sc["space"]["height_m"] == 0.9, sc["modules"])
sk = {(c["check"], *c["modules"]): c["status"] for c in sc["checks"][:5]}
check("system: the placed boxes are checked against the space and each other (CAD box, else the declared size)",
      sk == {("inside_space", "M01"): "pass", ("under_height_limit", "M01"): "pass", ("inside_space", "M02"): "pass",
             ("under_height_limit", "M02"): "pass", ("clear_of_each_other", "M01", "M02"): "pass"}
      and "CAD box" in sc["checks"][0]["reason"] and "declared size: top at 800 mm, limit 900 mm" in sc["checks"][3]["reason"]
      and [c["status"] for c in SY.box_checks({"outline_m": [[0, 0], [0.35, 0], [0.35, 1], [0, 1]], "height_m": 0.04},
                                                [a4, {**b4, "place": a4["place"], "pose": a4["pose"]}], FLOW.concept_tool())]
      == ["fail", "fail", "pass", "fail", "fail"], sc["checks"])
drawn = [[0.395, -0.02, -0.045], [0.805, 0.69, 0.617]]
check("system: a CAD drawn in the coordinates of the space keeps them; any other is centred on its place and set on the floor",
      SY.pose({"x": 0.6, "y": 0.38, "yaw_deg": 0}, drawn, [0.38, 0.62, 0.9]) == SY.I4
      and [round(r[3], 3) for r in SY.pose({"x": 1.6, "y": 0.38, "yaw_deg": 0}, drawn, [0.38, 0.62, 0.9])[:3]] == [1.0, 0.045, 0.045]
      and [round(r[3], 3) for r in SY.pose({"x": 0.6, "y": 0.38}, drawn)[:3]] == [0.0, 0.045, 0.045])
s1, s2 = wk["steps"]
tk = wk["tracks"]["I01.1"]
ck = {c["id"]: c for c in sc["checks"]}
check("system: one batch, row by row: a module moves the joints its motion sequence names for the operation; the operator's move is shown "
      "from seat to seat; every item has its track and the batch ends where the concept says",
      wk["schema"] == "cadtwin.workflow.v3" and sc["schema"] == "cadtwin.scene.v3" and wk["samples"] == 1
      and wk["verification"]["level"] == "kinematic" and all(c["level"] == ("dynamic" if c["check"] == "seat_room" else "kinematic") for c in sc["checks"]) and sc["clearance_mm"] == 2.0
      and [(c["row"], c["item"], c["by"], c["from_seat"], c["to_seat"]) for c in wk["carries"]] == [(2, "I01.1", {"set": True}, "S01", "S02")]
      and [(s["n"], s["operation"], s["kind"], s["state"], s["item"], s["from_seat"], s["to_seat"]) for s in (s1, s2)]
      == [(1, "O01", "act", "shown", "I01.1", "S01", "S01"), (2, "O02", "transfer", "shown", "I01.1", "S01", "S02")]
      and [(m["joint"], m["from"], m["to"], m["start_s"], m["seconds"]) for m in s1["moves"]] == [("lid", 0.0, 1.5, 0.0, 2.0), ("lid", 1.5, 0.0, 2.0, 2.0)]
      and s1["seconds"] == 4.0 and s1["label"] == "vial 1 \u00b7 step 1 \u00b7 O01" and s2["start_s"] == 4.0 and s2["moves"] == [] and s2["seconds"] == 3.0
      and "moved by the operator" in s2["why"] and wk["seconds"] == 7.0 and wk["missing"] == []
      and wk["end_state"] == [{"item": "I01.1", "wanted": "S02", "at": "S02", "ok": True}]
      and [(r["t"], r["on"], [row[3] for row in r["pose"][:3]]) for r in tk]
      == [(0.0, {"module": "M01", "body": "base"}, [0.3, 0.2, 0.05]), (7.0, {"world": True}, [0.8, 0.4, 0.0])]
      and [round(v, 6) for v in (tk[0]["rel"][0][3], tk[0]["rel"][1][3], tk[0]["rel"][2][3])] == [0.3, 0.2, 0.05]
      and sc["seats"] == {"S01": {"module": "M01", "body": "base"}}
      and [(i["id"], i["seat"]) for i in sc["items"]] == [("I01.1", "S01")], (wk["steps"], tk, sc["seats"]))
check("system: every row has its check with what was looked at and where to look; the end of the batch and the share of rows the assets carry "
      "out are checks of their own",
      ck[s1["check"]]["status"] == "pass" and ck[s1["check"]]["scope"] == "poses" and ck[s1["check"]]["checked"] == 60
      and ck[s1["check"]]["select"] == {"row": 1, "t": 0.0, "module": "M01", "body": None, "item": "I01.1"}
      and "2 moves of M01 (lid); none of its bodies reaches into an item standing in M01, at 60 places" in ck[s1["check"]]["reason"]
      and [(c["status"], c["checked"]) for c in sc["checks"] if c["check"] == "seat_room"] == [("pass", 1)]
      and s2["check"] is None and [(c["check"], c["status"], c["scope"], c["checked"]) for c in sc["checks"][-2:]]
      == [("end_state", "pass", "record", 1), ("workflow_shown", "pass", "record", 2)]
      and all(c["scope"] == "static" and c["checked"] == 1 for c in sc["checks"][:5]), sc["checks"][-4:])
ij = RI.read_json(proj / "system" / "isaac" / "job" / "job.json")
e1, e2 = ij["entries"]
check("system: the Isaac job has the joint test of each package and the whole system with the moves of the workflow",
      e1["name"] == "M01__module" and e2["name"] == "system" and e2["urdfs"][0]["name"] == "M01_robot"
      and [round(e2["urdfs"][0]["pose_m"][i][3], 6) for i in range(3)] == [0.2, 0.15, 0.01]
      and [(b["name"], b["size_m"], [row[3] for row in b["pose_m"][:3]]) for b in e2["boxes"]] == [("M02", [0.2, 0.2, 0.8], [0.8, 0.4, 0.4])]
      and [(m["urdf"], m["joint"], m["to"], m["start_s"]) for m in e2["moves"]] == [("M01_robot", "lid", 1.5, 0.0), ("M01_robot", "lid", 0.0, 2.0)]
      and (proj / "system" / "isaac" / "job" / "isaac_motion.py").exists() and (proj / "system" / "isaac" / "job" / e2["urdfs"][0]["urdf"]).exists(), ij["entries"])
pq = TMP / "stopped"
shutil.copytree(proj, pq)
cq = pq / "concept"
for mark in ("DONE", "READY"):
    (cq / mark).rename(cq / "logs" / f"{mark}_before_reply_7")
shutil.copy2(cq / "design.json", cq / "logs" / "design_before_reply_7.json")
RI.write_json(cq / "design.json", {**RI.read_json(cq / "design.json"), "half": True})
cut = FLOW.concept_state(pq)
rc_q, _, doc_q = flow(pq, "status")
check("a change of an accepted concept whose session was stopped is taken back by the next command: the concept is accepted as before, not failed, and what the session left is kept",
      cut == "failed" and rc_q == 0 and doc_q["stages"]["concept"]["status"] == "done" and "half" not in RI.read_json(cq / "design.json")
      and RI.read_json(cq / "logs" / "design_not_accepted_reply_7.json")["half"] and not (pq / "_old").exists(), (cut, rc_q, doc_q["stages"]["concept"]))
pw = TMP / "swings"
shutil.copytree(proj, pw)
fw = pw / doc["modules"][0]["sim"]["package"] / "scene.json"
RI.write_json(fw, {**RI.read_json(fw), "motions": [{"joint": "lid", "to": 0.0, "start_s": 0.0, "operation": "O01", "wave": {"amplitude": 0.2, "frequency_hz": 5.0, "seconds": 2.0}}]})
with contextlib.redirect_stdout(io.StringIO()):
    SY.run(pw)
cw = next(c for c in RI.read_json(pw / "system" / "scene.json")["checks"] if c["check"] == "operation")
check("system: a motion that goes to and fro is looked at where it stands furthest out, and is no longer left untold",
      cw["status"] == "pass" and cw["checked"] == 3 and "at 3 places of the moves" in cw["reason"], cw)
RI.write_json(proj / "input" / "view.json", {"view": {"eye": [1, -1, 1], "target": [0, 0, 0], "focal_mm": 30.0, "aperture_mm": [36.0, 20.25]}, "how": "as the video"})
v_in = SY.fixed_view(proj)
cam_f = TMP / "cam.json"
RI.write_json(cam_f, {"eye": [0, -2, 1], "target": [0, 0, 0], "up": [0, 0, 1], "what": "from the door"})
said_v = FLOW.put_input(proj, view=cam_f)
v_cmd = SY.fixed_view(proj)
try:
    FLOW.put_input(proj, view=wf)
    v_no = ""
except SystemExit as e:
    v_no = str(e.code)
RI.write_json(proj / "input" / "view.json", {"eye": [1, -1, 1]})
v_half = SY.fixed_view(proj)
(proj / "input" / "view.json").unlink()
check("system: input/view.json is the camera of the Isaac recording (eye and target, also under `view`); half of one, or no file, leaves the framing to the runner",
      v_in == {"eye": [1, -1, 1], "target": [0, 0, 0], "focal_mm": 30.0, "aperture_mm": [36.0, 20.25]} and v_half is None and SY.fixed_view(proj) is None
      and "view" not in ij and "input/view.json" in said_v[0] and v_cmd == {"eye": [0, -2, 1], "target": [0, 0, 0], "up": [0, 0, 1]}
      and "--view takes a JSON file" in v_no, (v_in, v_half, said_v, v_cmd, v_no))
back = proj / "system" / "isaac" / "results"
back.mkdir()
for n4 in ("M01__module", "system"):
    (back / f"{n4}.mp4").write_bytes(b"video")
rc, last, doc = flow(proj, "system")
check("system: videos that came back from Isaac Sim are put where project.json names them",
      doc["stages"]["system"]["video"] == "system/isaac/workflow.mp4" and doc["modules"][0]["sim"]["video"].endswith("gpt/result/isaac/motion.mp4"), doc["stages"]["system"])
rc, last, doc = flow(proj, "isaac")
keep_runner = FLOW.PATHS.CFG.get("isaac_runner")
FLOW.PATHS.CFG["isaac_runner"] = None
i4 = flow(proj, "isaac", "--yes")[2]["stages"]["system"]["isaac"]
n4 = flow(proj, "isaac", "--no")[2]
check("isaac: nothing is run before the person says yes; without a runner on this machine yes is unavailable and names the job; no is recorded",
      doc["stages"]["system"]["isaac"]["status"] == "idle" and i4["status"] == "unavailable" and "system/isaac/job" in i4["note"]
      and i4["from"]["system"] == doc["stages"]["system"]["version"] and n4["stages"]["system"]["isaac"]["status"] == "declined"
      and n4["todo"] is None, i4)
RUNNER = ("import json, sys, pathlib\n"
          "job, out = json.loads(pathlib.Path(sys.argv[1], 'job.json').read_text(encoding='utf-8')), pathlib.Path(sys.argv[2])\n"
          "a, b = [e['name'] for e in job['entries']]\n"
          "last = {'status': 'failed', 'exception': 'Traceback\\nValueError: no stage'} if sys.argv[3] == 'bad' else "
          "{'status': 'complete', 'transfer': {'holds': [{'item': 'I01.1', 'link': 'link6', 'result': 'carried', 'slip_mm': 0.3, 'ok': True}]}}\n"
          "(out / 'motion_report.json').write_text(json.dumps({'status': 'complete', 'of': job.get('of'), 'runner': job['of'].get('runner'), 'wall_s': 3.5, 'entries': {"
          "a: {'status': 'complete', 'moving': ['lid'], 'video': 'x.mp4'}, b: last}}))\n")
FLOW.PATHS.CFG["isaac_runner"] = [sys.executable, "-c", RUNNER, "{job}", "{results}", "bad"]
b4 = flow(proj, "isaac", "--yes")[2]["stages"]["system"]["isaac"]
FLOW.PATHS.CFG["isaac_runner"][-1] = "good"
rc, last, doc = flow(proj, "isaac", "--yes")
skip4 = RI.read_json(proj / "system" / "isaac" / "job" / "job.json").get("skip_idle")
FLOW.PATHS.CFG["isaac_runner"] = keep_runner
r4, i4 = RI.read_json(proj / "system" / "isaac" / "report.json"), doc["stages"]["system"]["isaac"]
check("isaac --yes with a runner: the job runs, the report says per entry what ran and what failed, and names the version it tested",
      b4["status"] == "failed" and b4["note"] == "1 ran, 0 skipped, 0 events, 1 failed after review" and i4["status"] == "done" and not i4["stale"]
      and i4["report"] == "system/isaac/report.json" and i4["video"] is None
      and r4["schema"] == "cadtwin.isaac.v1" and r4["of"] == doc["stages"]["system"]["version"] and r4["seconds"] == 3.5
      and [(x["result"], x["level"]) for x in r4["ran"]] == [("complete", "kinematic"), ("carried, slip 0.3 mm", "dynamic")] and r4["failed"] == []
      and r4["skipped"] == [] and [x["item"] for x in RI.read_json(proj / "system" / "isaac" / "job" / "job.json")["entries"][-1]["sets"]] == ["I01.1"],
      (b4, i4, r4))
check("isaac --yes: the job skips the stretches where nothing moves unless the person asks for a full replay (--full-replay)",
      skip4 is True and b4.get("from") is not None, skip4)
v4, iso4 = doc["stages"]["system"]["version"], proj / "system" / "_isaac_old"
old4i = sorted(iso4.iterdir(), key=lambda x: x.stat().st_mtime)
check("a new run of Isaac Sim never overwrites the one before: what it left (state, log, report, comparison, results, video) moves to "
      "system/_isaac_old/<version of its system>/ with the scene, workflow and verification it was judged against; a version that ran twice takes a new name",
      [x.name for x in old4i] == ["unknown", v4] and i4["earlier"] == [f"system/_isaac_old/{x.name}" for x in old4i]
      and (old4i[0] / "results" / "system.mp4").is_file() and (old4i[0] / "workflow.mp4").is_file() and not (old4i[0] / "report.json").exists()
      and RI.read_json(old4i[1] / "report.json")["failed"] and RI.read_json(old4i[1] / "state.json")["status"] == "failed"
      and (old4i[1] / "results" / "motion_report.json").is_file() and (old4i[1] / "runner.log").is_file() and (old4i[1] / "compare.json").is_file()
      and RI.read_json(old4i[1] / "ran_on" / "workflow.json") == RI.read_json(proj / "system" / "workflow.json")
      and (proj / "system" / "isaac" / "ran_on" / "verification.json").is_file() and not (proj / "system" / "isaac" / "results" / "system.mp4").exists()
      and FLOW.isaac_old(proj, v4).name.startswith(f"{v4}_") and FLOW.isaac_old(proj, "fedcba987654").name == "fedcba987654",
      ([x.name for x in old4i], i4["earlier"]))
ka4 = TMP / "keep_aside"
(ka4 / "results").mkdir(parents=True)
(ka4 / "results" / "system.mp4").write_bytes(b"video")
with open(ka4 / "results" / "system.mp4", "rb"):
    FLOW.keep_aside(ka4 / "results", ka4 / "old" / "results")
check("what cannot move while a file in it is open is copied aside instead and stays: the command goes on and nothing has only one copy",
      (ka4 / "old" / "results" / "system.mp4").read_bytes() == b"video" and (ka4 / "results" / "system.mp4").is_file() == (_os.name == "nt"),
      list(ka4.rglob("*")))
got4 = RI.read_json(proj / "system" / "isaac" / "results" / "motion_report.json")
RI.write_json(proj / "system" / "isaac" / "results" / "motion_report.json", {**got4, "of": {**got4["of"], "system": "0123456789ab"}})
rc_h4, _, doc_h4 = flow(proj, "isaac")
hand4 = sorted(iso4.iterdir(), key=lambda x: x.stat().st_mtime)[-1]
check("results of another system put in by hand: the run before goes aside first, what came back stays where it is and is read as of that other system",
      rc_h4 == 1 and hand4.name.startswith(f"{v4}_") and (hand4 / "report.json").is_file() and (hand4 / "ran_on").is_dir() and not (hand4 / "results").exists()
      and (proj / "system" / "isaac" / "results" / "motion_report.json").is_file() and doc_h4["stages"]["system"]["isaac"]["stale"], (rc_h4, hand4.name))
FLOW.PATHS.CFG["isaac_runner"] = [sys.executable, "-c", RUNNER, "{job}", "{results}", "good"]
flow(proj, "isaac", "--yes")
FLOW.PATHS.CFG["isaac_runner"] = keep_runner
wf_in = proj / "input" / "workflow.md"
keep_in = wf_in.read_bytes()
wf_in.write_text("# Workflow\nPut salt into a vial.\n", encoding="utf-8")
late4 = flow(proj, "status")[2]
wf_in.write_bytes(keep_in)
check("a changed input marks the concept as made from an older one",
      late4["stages"]["concept"]["stale"] and late4["input"]["version"] != late4["stages"]["concept"]["from"]["input"]
      and not flow(proj, "status")[2]["stages"]["concept"]["stale"], late4["stages"]["concept"])
(cm / "guidelines.md").write_text("an older text", encoding="utf-8")
rc, last, doc = flow(proj, "concept", "--reply", "say it once more")
late = flow(proj, "cad")[1]
check("a change request opens an accepted concept again: the same session, the guidelines of today, the later stages wait",
      SEEN4[-1][0] == "reply_2" and SEEN4[-1][1].startswith("`guidelines.md` has changed") and not (cm / "DONE").exists()
      and (cm / "guidelines.md").read_bytes() == (FLOW.STAGE1 / "guidelines.md").read_bytes()
      and doc["stages"]["concept"]["status"] == "waiting" and doc["todo"]["stage"] == "concept"
      and not late["ok"] and "open again" in late["message"], (doc["todo"], late))
(proj / "system" / "motion").mkdir(parents=True, exist_ok=True)
(proj / "system" / "motion" / "motion.py").write_text("print(1)", encoding="utf-8")
rc, last, doc = flow(proj, "concept", "--proceed")
check("an acceptance of the concept deletes the design's motion script: not in the new system, not in the one moved to _old",
      not (proj / "system" / "motion").exists() and not any((x / "motion").exists() for x in (proj / "_old").glob("system_*")))
check("accepted again with the same description: the module keeps its CAD and its package; the system files are made anew",
      AF.state(g4) == "done" and RI.module_facts(m1)["envelope_mm"] == [200.0, 100.0, 300.0, 300.0, 200.0]
      and RI.module_facts(m1)["create_from"] == "text" and doc["stages"]["system"]["status"] == "done"
      and not doc["stages"]["system"]["stale"] and not (proj / "system" / "isaac" / "state.json").exists()
      and len(list((proj / "_old").glob("system_*"))) == 1, doc["stages"]["system"])
flow(proj, "concept", "--reply", "say that the doser doses slowly")
again4, keep_again = [], AF.concept_again
AF.concept_again = lambda md: (again4.append(md.parent.name), keep_again(md))[1]
rc, last, doc = flow(proj, "concept", "--proceed", "--keep", "M01")
AF.concept_again = keep_again
check("accepted with a description of which only the words changed, the CAD kept as the person asked: the CAD stays and is checked against the "
      "description as it is now, so it does not stand as made from an older one",
      AF.state(g4) == "done" and again4 == [m1.name] and "slowly" in (m1 / "text" / RI.TEXT_FILE).read_text(encoding="utf-8")
      and not list((m1 / "_old").glob("gpt_*")) and doc["modules"][0]["cad"]["stale"] is False
      and doc["modules"][0]["cad"]["from"].get("checked_for") == RI.sha256(m1 / "text" / RI.TEXT_FILE)[:12], (again4, doc["modules"][0]["cad"]))
flow(proj, "concept", "--reply", "make the doser lower still")
rc, last, doc = flow(proj, "concept", "--proceed")
check("accepted with a changed description: the CAD of that module starts over, the old one is kept in _old",
      not g4.exists() and len(list((m1 / "_old").glob("gpt_*"))) == 1 and "250 mm" in (m1 / "text" / RI.TEXT_FILE).read_text(encoding="utf-8")
      and doc["modules"][0]["cad"]["status"] == "idle" and doc["stages"]["cad"]["status"] == "idle", doc["modules"][0])
mid4, old4k = doc["modules"][0]["id"], next((m1 / "_old").glob("gpt_*"))
k4, rec4 = [t for t in doc["todos"] if t["kind"] == "keep"], cm / "logs" / FLOW.SET_ASIDE
check("a CAD the acceptance moved aside is a to-do at its module (keep it, or draw it anew), and the acceptance writes down what it moved",
      [(t["stage"], t["module"]) for t in k4] == [("cad", mid4)] and f"concept --keep {mid4}" in k4[0]["text"] and f"cad {mid4}" in k4[0]["text"]
      and RI.read_json(rec4) == {"time": (cm / "DONE").read_text(encoding="utf-8").split()[-1], "modules": {m1.name: old4k.name}}, (k4, RI.read_json(rec4)))
held4 = rec4.read_bytes()
from datetime import datetime as DT4, timedelta as TD4  # noqa: E402
rec4.unlink()
when4 = DT4.fromisoformat((cm / "DONE").read_text(encoding="utf-8").split()[-1]).astimezone().replace(tzinfo=None)
near4, far4 = (old4k.with_name(f"{g4.name}_{when4 - TD4(seconds=s):%Y%m%dT%H%M%S}") for s in (30, 3600))
_os.rename(old4k, near4)
fb4 = FLOW.set_aside(proj, g4.name)
_os.rename(near4, far4)
fb4b = FLOW.set_aside(proj, g4.name)
_os.rename(far4, old4k)
rec4.write_bytes(held4)
check("an acceptance made before it wrote down what it moved: the folder named with its time, or up to two minutes before, is the one; an older one is not",
      fb4 == {m1.name: near4} and fb4b == {}, (fb4, fb4b))
bad4k = flow(proj, "concept", "--keep", "M09")[1]
again4k = []
AF.concept_again = lambda md: (again4k.append(md.parent.name), keep_again(md))[1]
rc, last, doc = flow(proj, "concept", "--keep", mid4)
AF.concept_again = keep_again
twice4k = flow(proj, "concept", "--keep", mid4)[1]
check("concept --keep on the accepted concept: the CAD that acceptance moved aside comes back as it was and is checked against the concept as it "
      "is now, as if it had been kept at the acceptance; the to-do goes and the decision is kept; a module with nothing to bring back is refused",
      not bad4k["ok"] and "M09 has no CAD that the last acceptance" in bad4k["message"] and f"can come back: {mid4}" in bad4k["message"]
      and rc == 0 and AF.state(g4) == "done" and not old4k.exists() and again4k == [m1.name]
      and not [t for t in doc["todos"] if t["kind"] == "keep"] and doc["modules"][0]["cad"]["status"] == "done"
      and doc["modules"][0]["cad"]["stale"] is False and {k: FLOW.decision_rows(proj)[-1].get(k) for k in ("stage", "action", "modules", "result")}
      == {"stage": "concept", "action": "keep", "modules": [mid4], "result": "applied"}
      and not twice4k["ok"] and "No CAD can come back" in twice4k["message"], (bad4k, last, again4k, doc["modules"][0]["cad"], twice4k))
_os.rename(g4, old4k)
check("the room of a module for the CAD check: a quarter turn swaps width and depth, another angle gives none",
      FLOW.envelope({"size_m": [0.2, 0.1, 0.4], "place": {"x": 0.3, "y": 0.2, "yaw_deg": 90}}) == [100.0, 200.0, 400.0, 300.0, 200.0]
      and FLOW.envelope({"size_m": [0.2, 0.1, 0.4], "place": {"x": 0.3, "y": 0.2, "yaw_deg": 30}}) is None and FLOW.envelope({}) is None)
CC = importlib.util.spec_from_file_location("check_cad", AF.CHECK_CAD)
cc = importlib.util.module_from_spec(CC)
CC.loader.exec_module(cc)
room, far = cc.outside([("tray", (410, 70, 0, 790, 690, 12)), ("strip", (395, 110, 8, 420, 610, 13.5)), ("clamp", (410, -20, -45, 450, 40, 12))],
                       [380, 620, 900, 600, 380])
check("stage 2 check: parts that reach out of the room of the module are listed with the side and the distance; a CAD drawn "
      "somewhere else is compared by size, and the up axis is turned to +Z",
      room == [410.0, 70.0, 0.0, 790.0, 690.0, 900.0]
      and far == [{"part": "clamp", "by_mm": {"-y": 90.0, "-z": 45.0}}, {"part": "strip", "by_mm": {"-x": 15.0}}]
      and cc.outside([("a", (0, 0, 0, 380, 620, 900))], [380, 620, 900, 600, 380]) == ([0.0, 0.0, 0.0, 380.0, 620.0, 900.0], [])
      and cc.outside([("a", (0, 0, 0, 380, 900, 620))], [380, 620, 900], "+Y")[1] == []
      and cc.outside([("a", (0, 0, 0, 400, 620, 900))], [380, 620, 900])[1] == [{"part": "a", "by_mm": {"-x": 10.0, "+x": 10.0}}], (room, far))
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox  # noqa: E402
from OCP.gp import gp_Pnt as Pnt7  # noqa: E402
from OCP.STEPCAFControl import STEPCAFControl_Writer  # noqa: E402
from OCP.STEPControl import STEPControl_AsIs as AsIs7  # noqa: E402
from OCP.TCollection import TCollection_ExtendedString  # noqa: E402
from OCP.TDataStd import TDataStd_Name  # noqa: E402
from OCP.TDocStd import TDocStd_Document  # noqa: E402
from OCP.XCAFDoc import XCAFDoc_DocumentTool  # noqa: E402

c7 = TMP / "cad7"
c7.mkdir()
doc7 = TDocStd_Document(TCollection_ExtendedString("t"))
tool7 = XCAFDoc_DocumentTool.ShapeTool_s(doc7.Main())
for nm, (x, y, z, w, dp, h) in {"base": (0, 0, 0, 100, 100, 10), "slider": (10, 40, 10, 20, 20, 20), "stop": (70, 40, 10, 20, 20, 20)}.items():
    TDataStd_Name.Set_s(tool7.AddShape(BRepPrimAPI_MakeBox(Pnt7(x, y, z), w, dp, h).Shape(), False), TCollection_ExtendedString(nm))
wr7 = STEPCAFControl_Writer()
wr7.Transfer(doc7, AsIs7)
with quiet():
    wr7.Write(str(c7 / "m.step"))
m7 = c7 / "gpt"
(m7 / "work").mkdir(parents=True)
keep7, RI.base_step = RI.base_step, (lambda md: c7 / "m.step")
REAL_PARTS(m7, AF.UP["+Z"])
old7 = (m7 / "work" / AF.PARTS).stat().st_mtime_ns
REAL_PARTS(m7, AF.UP["+Z"])
RI.base_step = keep7
tx7 = (m7 / "work" / AF.PARTS).read_text(encoding="utf-8")
pd7 = {x["name"]: np.frombuffer(base64.b64decode(x["visual"]["p"]), "<f4").reshape(-1, 3) for x in json.loads(tx7[tx7.index("{"):].rstrip().rstrip(";"))["parts"]}
check("stage 2: the parts of the CAD are written as one mesh each for the viewer, in metres; an unchanged CAD is not meshed again",
      sorted(pd7) == ["base", "slider", "stop"] and [round(float(v), 4) for v in pd7["base"].max(0)] == [0.1, 0.1, 0.01]
      and [round(float(v), 4) for v in pd7["slider"].min(0)] == [0.01, 0.04, 0.01] and (m7 / "work" / AF.PARTS).stat().st_mtime_ns == old7, sorted(pd7))
tr7 = {"schema": "cadtwin.trace.v2", "module": "M01", "parts": [
    {"id": "P01", "name": "base", "source": "make", "requirements": ["M01-R01"]},
    {"id": "P02", "name": "slider", "source": "buy", "requirements": ["M01-R01"], "maker": "Maker", "part_number": "S-1", "url": "https://maker.example/s1",
     "model": "generated", "confirmed": ["20 mm wide"]},
    {"id": "P03", "name": "stop", "source": "buy", "requirements": ["M01-R01"]}],
    "routes": [{"id": "W01", "kind": "power", "from": {"part": "P02", "port": "plug"}, "to": {"module": "M06", "port": "24 V"}, "connection": "W01",
                "path_mm": [[10, 50, 20], [0, 50, 20]]},
               {"id": "W02", "kind": "signal", "from": {"part": "P09", "port": "x"}, "to": {"part": "P02", "port": "y"}}],
    "explain": {"summary": "A slider.", "steps": [{"n": 1, "text": "slides", "parts": ["P02"], "motion": "slide"}],
                "motions": [{"name": "slide", "type": "prismatic", "parts": ["P02"], "axis": [1, 0, 0], "range": [0, 60], "unit": "mm"}]}}
RI.write_json(c7 / "trace.json", tr7)
o7 = cc.check(c7 / "m.step", c7 / "trace.json", [100, 100, 100], None, {"motions": ["slide", "lid"], "connections": ["W01", "W03"]})
tr7["explain"]["motions"][0]["range"] = [-30, 40]
RI.write_json(c7 / "trace.json", tr7)
o7b = cc.check(c7 / "m.step", c7 / "trace.json", [100, 100, 100])
check("stage 2 check: a moving part is taken to five places of its motion: where it meets a part that stays (with the place), and where it "
      "leaves the envelope; the check says which motions it looked at; a bought part needs its maker, number and page, a route its ends, and "
      "the motions and connections of stage 1 must be carried",
      [(o["motion"], o["at"], o["a"], o["b"]) for o in o7["motion_overlaps"]] == [("slide", 45.0, "slider", "stop"), ("slide", 60.0, "slider", "stop")]
      and o7["motion_overlaps"][1]["at_mm"] == [80.0, 50.0, 20.0] and o7["overlaps"] == [] and o7["motions_not_checked"] == []
      and o7["motion_checks"] == [{"motion": "slide", "type": "prismatic", "status": "checked", "solids": 1, "against": 2, "places": [15.0, 30.0, 45.0, 60.0]}]
      and o7["bought_without_source"] == ["stop"] and o7["routes_with_unknown_end"] == ["W02"] and o7["motions_not_explained"] == ["lid"]
      and o7["connections_without_route"] == ["W03"] and o7["explanation_missing"] == [] and len(o7["problems"]) == 5
      and o7b["motion_overlaps"] == [] and [(o["motion"], o["at"], o["by_mm"]) for o in o7b["motion_outside_envelope"]]
      == [("slide", -30.0, {"-x": 20.0}), ("slide", -12.5, {"-x": 2.5})]
      and "motions_not_explained" not in o7b, (o7, o7b))
t8 = json.loads(json.dumps(tr7))
t8["parts"][0]["component"] = "C01"
t8["explain"]["motions"][0]["range"] = [0, 60]
t8["explain"]["motions"] += [{"name": "tap", "type": "other", "parts": ["P02"], "note": "a vibration"},
                             {"name": "shake", "type": "orbit", "parts": ["P02"], "axis": [0, 0, 1], "radius_mm": 45, "frequency_hz": 5}]
t8["explain"]["steps"] = [{"n": 1, "text": "slides", "parts": ["P02"], "motion": "slide", "to": 80, "operation": "O01"},
                          {"n": 2, "text": "slides on", "parts": ["P02"], "motion": "slide", "operation": "O09"}]
t8["openings"] = [{"id": "G01", "what": "powder falls on the stop", "from_mm": [80, 50, 60], "to_mm": [80, 50, 15], "diameter_mm": 10},
                  {"id": "G02", "what": "the same way with the stop as its gate", "from_mm": [80, 50, 60], "to_mm": [80, 50, 15], "diameter_mm": 10, "closed_by": ["P03"]},
                  {"id": "G03", "what": "no line"}]
t8["margins"] = [{"requirement": "M01-R01", "what": "stroke", "needs": 60, "has": 50, "unit": "mm", "sense": "at_least", "part": "P02"},
                 {"requirement": "M01-R02", "what": "mass", "needs": 2, "has": 1.5, "unit": "kg", "sense": "at_most"}, {"requirement": "M01-R03", "what": "torque"}]
AF.to_view(t8, AF.UP["+Z"])
RI.write_json(c7 / "trace8.json", t8)
o8 = cc.check(c7 / "m.step", c7 / "trace8.json", [100, 100, 100], None, {"motions": ["slide"], "connections": [], "components": ["C01", "C02"], "operations": [
    {"id": "O01", "kind": "act", "motions": ["slide"]}, {"id": "O02", "kind": "act", "motions": ["slide"]}]})
mc8 = {r["motion"]: r for r in o8["motion_checks"]}
check("stage 2 check: a trace the tool rewrote for the viewer is read as the agent wrote it; a motion that cannot be looked at is said so and "
      "is no pass; an orbit is taken round its circle; an opening that a solid blocks, a margin the design does not reach, an operation without "
      "a step, a step without its target or beyond the range, and a component no part belongs to are listed",
      [(o["motion"], o["at"]) for o in o8["motion_overlaps"] if o["motion"] == "slide"] == [("slide", 45.0), ("slide", 60.0)]
      and mc8["slide"]["status"] == "checked" and mc8["tap"]["status"] == "not_checked" and "no axis and no range" in mc8["tap"]["why"]
      and o8["motions_not_checked"] == ["tap"] and mc8["shake"]["status"] == "checked" and len(mc8["shake"]["places"]) == 12
      and any(o["motion"] == "shake" and o["b"] == "stop" for o in o8["motion_overlaps"])
      and any(o["motion"] == "shake" and "-x" in o["by_mm"] for o in o8["motion_outside_envelope"])
      and [(o["opening"], o["part"], o["at_mm"][2] <= 30.0) for o in o8["openings_blocked"]] == [("G01", "stop", True)] and o8["openings_unreadable"] == ["G03"]
      and o8["margins_short"] == [{"requirement": "M01-R01", "what": "stroke", "needs": 60, "has": 50, "unit": "mm", "sense": "at_least", "part": "P02"}]
      and o8["margins_unreadable"] == ["M01-R03"] and o8["operations_without_step"] == ["O02"] and o8["steps_of_unknown_operation"] == ["2"]
      and o8["steps_without_target"] == ["2"] and o8["steps_out_of_range"] == ["1"] and o8["components_without_part"] == ["C02"], o8)
t7 = json.loads(json.dumps(tr7))
t7["explain"]["motions"].append({"name": "tilt", "type": "revolute", "parts": ["P02"], "axis": [0, 1, 0], "point_mm": [10, 0, 10], "range": [0, 90], "unit": "deg"})
AF.to_view(t7, AF.UP["+Y"])
m7, again7 = t7["explain"]["motions"], json.loads(json.dumps(t7))
AF.to_view(again7, AF.UP["+Y"])
check("stage 2: the tool gives the motions and routes of the trace to the viewer in metres and radians, turned so that up is +Z, and keeps what "
      "the agent wrote; a second call changes nothing",
      m7[0]["axis"] == [1.0, 0.0, 0.0] and m7[0]["range"] == [-0.03, 0.04] and m7[0]["unit"] == "m" and m7[0]["cad"]["range"] == [-30, 40]
      and m7[1]["axis"] == [0.0, 0.0, 1.0] and m7[1]["point_m"] == [0.01, -0.01, 0.0] and m7[1]["unit"] == "rad" and abs(m7[1]["range"][1] - 1.570796) < 1e-6
      and t7["routes"][0]["path_m"] == [[0.01, -0.02, 0.05], [0.0, -0.02, 0.05]] and again7 == t7, m7)
rob = TMP / "robots"
(rob / "r1").mkdir(parents=True)
RI.write_json(rob / "r1" / "robot.json", {"id": "r1", "maker": "Maker", "model": "Arm 1", "dof": 6, "reach_mm": 500,
                                          "files": {"usd": "Maker/arm1/arm1.usd", "urdf": None, "cad": None}})
(rob / "ROBOTS.md").write_text("# Robots\nr1 | Maker Arm 1 | reach 500 mm\n", encoding="utf-8")
FLOW.ROBOTS = AF.ROBOTS = rob
da = json.loads(json.dumps(DESIGN))
da["modules"][1]["asset"] = {"robot": "r1", "at": {"x": 0.8, "y": 0.4, "z": 0.01, "yaw_deg": 90}}


def reach4(known):
    return [c["status"] for c in CT.check(json.loads(json.dumps(da)), known)["checks"] if c["module"] == "M02"]


check("stage 1: a robot its maker provides must be in the list and reach the modules it serves (pass, no motion data, out of reach, not listed)",
      FLOW.robots()["r1"]["name"] == "Maker Arm 1" and reach4({"r1": {"reach_mm": 600}}) == ["pass"] and reach4(FLOW.robots()) == ["fail", "unknown"]
      and reach4({"r1": {"reach_mm": 300}}) == ["fail"] and reach4({}) == ["fail"] and reach4(None) == []
      and "Provided by its maker (not drawn)" in CT.description(da, da["modules"][1]) and "r1, base at x 0.8" in CT.system(CT.check(da, FLOW.robots())),
      reach4(FLOW.robots()))
di = json.loads(json.dumps(da))
di["items"][0]["count"] = 2
di["modules"][0]["seats"] = [{"id": "S01", "name": "cup", "item": "I01", "x": 0.3, "y": 0.2, "z": 0.05},
                             {"id": "S02", "name": "rack", "item": "I01", "x": 0.23, "y": 0.17, "z": 0.02, "grid": [2, 1], "pitch_mm": [35, 0], "filled": True}]
di["modules"][1]["seats"] = [{"id": "S03", "name": "tray", "item": "I01", "x": 0.75, "y": 0.35, "z": 0.0, "grid": [2, 1], "pitch_mm": [40, 0]}]
di["batch"] = {"item": "I01", "count": 2, "ends": [{"item": "I01", "seat": "S03"}]}
di["operations"] = [
    {"id": "O01", "step": 1, "kind": "transfer", "text": "The arm sets the vial into the cup.", "item": "I01", "from": "S02", "to": "S01", "by": "M02"},
    {"id": "O02", "step": 1, "kind": "act", "text": "The auger doses.", "module": "M01", "item": "I01", "from": "S01", "motions": ["lid"]},
    {"id": "O03", "step": 2, "kind": "transfer", "text": "The arm takes the vial to the tray.", "item": "I01", "from": "S01", "to": "S03", "by": "M02"}]


def items4(change=None, known=None):
    d = json.loads(json.dumps(di))
    (change or (lambda x: None))(d)
    d = CT.check(d, {"r1": {"reach_mm": 650, "name": "Arm 1", "tools": [{"name": "Grip", "opening_mm": [0, 85]}]}} if known is None else known)
    return d, [c["status"] for c in d["checks"] if "seat" in c["reason"] or "grip" in c["reason"]]


d4, ok4 = items4()
t4 = CT.description(d4, d4["modules"][0])
check("stage 1: items stand on seats inside their modules; the operations take one batch through, sample by sample; the arm reaches the "
      "seats it serves and can grip the item",
      ok4 == ["pass", "pass", "pass", "pass", "pass", "unknown", "pass"] and sorted(CT.seats(d4)) == ["S01", "S02.1", "S02.2", "S03.1", "S03.2"]
      and round(CT.seats(d4)["S02.2"]["x"], 3) == 0.265 and CT.seats(d4)["S02.2"]["filled"] and CT.seats(d4)["S02.2"]["holds"] == "I01.2"
      and [(r["sample"], r["operation"], r["item"], r["from"], r["to"], r["status"]) for r in d4["process"]["rows"]] == [
          (1, "O01", "I01.1", "S02.1", "S01", "pass"), (1, "O02", "I01.1", "S01", "S01", "pass"), (1, "O03", "I01.1", "S01", "S03.1", "pass"),
          (2, "O01", "I01.2", "S02.2", "S01", "pass"), (2, "O02", "I01.2", "S01", "S01", "pass"), (2, "O03", "I01.2", "S01", "S03.2", "pass")]
      and d4["process"]["rows"][0]["motion"]["status"] == "unknown" and "motion" not in d4["process"]["rows"][1]
      and [(e["item"], e["at"], e["ok"]) for e in d4["process"]["end"]] == [("I01.1", "S03.1", True), ("I01.2", "S03.2", True)]
      and items4(lambda d: d["modules"][0]["seats"][0].update(x=0.45))[1][0] == "fail"
      and items4(lambda d: d["modules"][0]["seats"][0].update(z=0.36))[1][0] == "fail"
      and [c["status"] for c in items4(lambda d: d["operations"][0].update({"from": "S01"}))[0]["checks"] if c["kind"] == "process"][1] == "fail"
      and items4(lambda d: d["items"][0].update(size_mm=[90, 61]))[1][4] == "fail"
      and items4(known={"r1": {"reach_mm": 300}})[1][3:] == ["fail", "unknown", "unknown", "pass"]
      and "seat S02.2 (rack): one I01 stands upright with the centre of its bottom at x 265 mm, y 170 mm, z 20 mm in the space, there when a batch starts" in t4
      and "20 mL vial (I01): cylinder, diameter 28 mm, height 61 mm, 18 g" in t4
      and "- O01 (step 1, once per sample): the arm of M02 moves one I01 from seat S02 to seat S01. The arm sets the vial into the cup." in t4
      and "- O02 (step 1, once per sample): M01 works on the I01 on seat S01 with lid. The auger doses." in t4
      and "The items are not drawn" in t4 and "| S02.1 | M01 | rack | I01 | 0.23, 0.17, 0.02 | yes |" in CT.system(d4)
      and "A batch is 2 of I01. When it ends: every I01 on S03." in CT.system(d4)
      and "| O03 | 2 | transfer | I01 | S01 | S03 | M02 |  |  | The arm takes the vial to the tray. |" in CT.system(d4), (ok4, t4[-900:]))
de = json.loads(json.dumps(di))
de["operations"][2]["to"] = "S01"
de["batch"]["ends"] = [{"item": "I01", "seat": ["S02", "S03"]}]
check("stage 1: a batch whose items do not end where it says fails, and an end may be any of several seats",
      [c["status"] for c in CT.check(de)["checks"] if "ends on" in c["reason"]] == ["fail"]
      and [c["status"] for c in CT.check(dict(json.loads(json.dumps(di)), batch={"item": "I01", "count": 2, "ends": [{"item": "I01", "seat": ["S01", "S03"]}]}))["checks"]
           if "when the batch ends" in c["reason"]] == ["pass"]
      and [c["status"] for c in CT.check(dict(json.loads(json.dumps(di)), batch=None))["checks"] if c["kind"] == "process"][0] == "fail", CT.check(de)["checks"][:9])
dc = json.loads(json.dumps(di))
dc["items"] += [{"id": "I02", "name": "cap", "title": "screw cap", "shape": "cylinder", "size_mm": [25, 13], "mass_g": 3, "count": 2}]
dc["items"][0]["seats"] = [{"id": "S20", "name": "cap on the vial", "item": "I02", "at_mm": [0, 0, 48], "filled": True}]
dc["modules"][0]["seats"] += [{"id": "S04", "name": "cap holder", "item": "I02", "x": 0.3, "y": 0.2, "z": 0.2}]
dc["batch"]["ends"] += [{"item": "I02", "seat": "S20"}]
dc["operations"][1:2] = [
    {"id": "O02", "step": 1, "kind": "transfer", "text": "The doser takes the cap off.", "item": "I02", "from": "S20", "to": "S04", "by": "M01", "motions": ["lid"]},
    {"id": "O04", "step": 1, "kind": "present", "text": "The arm holds the open vial under the camera and sets it back.", "item": "I01", "from": "S01", "by": "M02",
     "grip": "side", "at": {"seat": "S03", "above_mm": 30, "tilt_deg": 0, "hold_s": 2}},
    {"id": "O05", "step": 1, "kind": "transfer", "text": "The doser puts the cap back on.", "item": "I02", "from": "S04", "to": "S20", "by": "M01", "motions": ["lid"]}]
dc["modules"][1]["input_state"] = "vial with powder"
dc = CT.check(dc, {"r1": {"reach_mm": 650, "name": "Arm 1", "tools": [{"name": "Grip", "opening_mm": [0, 85]}]}})
rc4, sp4 = dc["process"]["rows"], CT.seats(dc)
check("stage 1: an item may carry a seat (a cap on a vial): it exists once per item, its item goes with the one that carries it, a module "
      "moves an item between its own seats with the motions it names, and an item held over a place on the way realises the hand-over there",
      dc["checks"][0]["status"] == "pass" and [k for k, v in sp4.items() if v["on"]] == ["S20.1", "S20.2"] and sp4["S20.2"]["on"] == "I01.2"
      and sp4["S20.2"]["holds"] == "I02.2" and [(r["operation"], r["item"], r["from"], r["to"], r["status"]) for r in rc4[:5]] == [
          ("O01", "I01.1", "S02.1", "S01", "pass"), ("O02", "I02.1", "S20.1", "S04", "pass"), ("O04", "I01.1", "S01", "S01", "pass"),
          ("O05", "I02.1", "S04", "S20.1", "pass"), ("O03", "I01.1", "S01", "S03.1", "pass")]
      and rc4[2]["at"] == {"seat": "S03.1", "above_mm": 30, "tilt_deg": 0, "hold_s": 2} and rc4[2]["at_module"] == "M02" and rc4[2]["grip"] == "side"
      and all(e["ok"] for e in dc["process"]["end"]) and len(dc["process"]["end"]) == 4
      and [c["status"] for c in dc["checks"] if c["reason"].startswith("link L01")] == ["pass"]
      and "carried out by O03, O04" in [c["reason"] for c in dc["checks"] if c["reason"].startswith("link L01")][0], ([r["status"] for r in rc4], dc["checks"][:9]))
dw = json.loads(json.dumps(dc))
ow = next(o for o in dw["operations"] if o["id"] == "O04")
ow["at"]["path_mm"] = [[-20, 0], [20, 0, 5]]
dw = CT.check(dw, {"r1": {"reach_mm": 650, "name": "Arm 1", "tools": [{"name": "Grip", "opening_mm": [0, 85]}]}})
errs_w = [CT.format_errors({**json.loads(json.dumps(dc)), "operations": [{**o, "at": {**o["at"], **x}} if o["id"] == "O04" else o for o in dc["operations"]]})
          for x in ({"path_mm": [[0, 0], [5, 0]]}, {"path_mm": [[0, 0]]}, {"path_mm": [[0, 0], [5, 0]], "hold_s": 0}, {"path_mm": [[0, 0], [5]]})]
check("stage 1: the path an item is moved along over a place goes with the operation into the rows and into the words for the CAD; a path of one "
      "point, one without its seconds and a point without two numbers are named",
      dw["process"]["rows"][2]["at"]["path_mm"] == [[-20, 0], [20, 0, 5]] and CT.along(ow["at"]) == ", moved meanwhile in straight lines through (-20, 0), (20, 0, 5) mm from there"
      and [any("at.path_mm is a list" in e for e in x) for x in errs_w] == [False, True, True, True], (dw["process"]["rows"][2], errs_w))
ROOM4 = {"approach_wider": 20, "grasp_below_top": 15, "fingers": {"along_plus_opening": 33, "across": 34, "below_grasp": 21, "above_grasp": 30},
         "body": {"along": 136, "along_per_opening": 0.45, "across": 77, "above_grasp": 195}}
kn4 = {"r1": {"reach_mm": 600, "name": "Arm 1", "tools": [{"name": "Grip", "opening_mm": [0, 85], "room_mm": ROOM4}]}}


def room4(grid, pitch):
    def change(d):
        d["modules"][0]["seats"][0].update(x=0.36)
        d["modules"][0]["seats"][1].update(grid=grid, pitch_mm=pitch)
    return items4(change, kn4)


dr4, okr4 = room4([2, 1], [35, 0])
tr4, cr4 = CT.description(dr4, dr4["modules"][0]), [c for c in dr4["checks"] if "around the item on each seat" in c["reason"]][0]
db4 = room4([2, 2], [35, 35])[0]
check("stage 1: the room of the arm's gripper over each seat it serves comes from the gripper's outer size in the list; the description "
      "gives it in numbers with the closing direction the neighbouring items leave free, and a seat shut in both directions fails",
      CT.tool_room({"name": "Grip", "room_mm": ROOM4}, dr4["items"][0]) == {"tool": "Grip", "fingers": [81, 34, -36, 15], "body": [158, 77, 15, 180]}
      and CT.tool_room({"room_mm": ROOM4}, {"shape": "cylinder", "size_mm": [12, 20]})["fingers"] == [65, 34, -31, 20]
      and CT.tool_room({"name": "Grip"}, dr4["items"][0]) is None and okr4[-1] == "pass" and cr4["status"] == "pass"
      and "closing along x or y at S01; y at S02.1; y at S02.2; y at S03.1; y at S03.2" in cr4["reason"]
      and sorted(dr4["rooms"]) == ["S01", "S02.1", "S02.2", "S03.1", "S03.2"]
      and "seat S02.2: the arm of M02 (Grip) sets the item down and takes it straight from above, its fingers closing along y of the space. "
          "Keep free, centred on the item's axis: 81 mm along the closing direction x 34 mm across from 36 mm below the item's top to 15 mm "
          "above it (the fingers), and 158 x 77 mm from 15 mm to 180 mm above the item's top (the linkage and the body). The gripper comes "
          "straight down, so nothing may stand over these rooms either; a lid, a door or a cover over the seat must move clear of them." in tr4
      and "seat S01: the arm of M02 (Grip) sets the item down and takes it straight from above, its fingers closing along x or y of the space "
          "(either way: the CAD keeps one free and says which)" in tr4 and "Keep free" not in t4
      and [c["status"] for c in db4["checks"] if "around the item on each seat" in c["reason"]] == ["fail"]
      and "no room for the gripper at: S02.1, S02.2, S02.3, S02.4" in [c["reason"] for c in db4["checks"] if "around the item" in c["reason"]][0]
      and FLOW.robots()["r1"]["tools"] == [], (cr4, tr4[-1500:]))
check("stage 1: the operator may move an item; an operation that moves one must say who carries it",
      items4(lambda d: [o.update(by="operator") for o in d["operations"] if o["kind"] == "transfer"])[1] == ["pass", "pass", "pass", "pass", "pass"]
      and any(c["status"] == "fail" and 'or "operator"' in c["reason"] for c in items4(lambda d: d["operations"][0].update(by=None))[0]["checks"]),
      items4(lambda d: [o.update(by="operator") for o in d["operations"] if o["kind"] == "transfer"])[1])
dn = CT.check({"schema": "cadtwin.concept.v5", "status": "infeasible", "infeasible": "Budget 1,000,000 KRW is below the price of\nany arm (from 9,000,000 KRW).",
               "requirements": DESIGN["requirements"], "modules": [], "links": [], "workflow": [], "space": {}})
check("stage 1: a request far out of reach is not designed: the status says so with one line of reason",
      dn["status"] == "infeasible" and len(dn["checks"]) == 1 and dn["infeasible"] == "Budget 1,000,000 KRW is below the price of any arm (from 9,000,000 KRW)."
      and "Status: infeasible. No design is proposed: Budget 1,000,000 KRW" in CT.system(dn)
      and CT.check(dict(dn, infeasible=" "))["status"] == "conditional", dn)
dv = json.loads(json.dumps(DESIGN))
dv["evidence"] = [{"id": "E01", "kind": "paper", "title": "Mixing of two powders", "doi": "10.1/x", "read": "abstract"},
                  {"id": "E02", "kind": "catalogue", "title": "Auger doser D1", "url": "https://maker.example/d1", "read": "page"}]
dv["modules"][0].update(
    method={"summary": "An auger doses by turns.", "conditions": [{"name": "speed", "value": "30 rpm", "basis": "source", "evidence": ["E02"]},
                                                                  {"name": "fill", "value": "40 %", "basis": "open"}],
            "quality": [{"name": "mass error", "target": "1 %", "check": "balance", "basis": "estimate"}]},
    equipment={"mode": "automated_manual", "maker": "Maker", "model": "D1", "why": "doses 0.1 to 5 g", "evidence": ["E02"], "automation": ["lid actuator"]},
    components=[{"id": "C01", "name": "doser", "role": "doses", "source": "buy", "kind": "powder doser", "maker": "Maker", "model": "D1", "candidate": True,
                 "shape": "box", "size_mm": [80, 60, 200], "at": {"x": 0.3, "y": 0.2, "z": 0.05}, "basis": "source", "evidence": ["E02"]},
                {"id": "C02", "name": "lid slide", "role": "opens the lid", "source": "buy", "kind": "linear actuator", "shape": "box",
                 "size_mm": [40, 20, 20], "at": {"x": 0.25, "y": 0.2, "z": 0.3}, "motion": "lid", "end": {"x": 0.35, "y": 0.2, "z": 0.3}}])
dv["modules"].append({"id": "M03", "name": "cabinet", "kind": "new", "needs_cad": True, "role": "utility", "requirements": [], "purpose": "Power and control.",
                      "principle": "One box.", "components": [{"name": "24 V supply", "role": "feeds the doser", "source": "buy", "control": True,
                                                               "shape": "box", "size_mm": [100, 50, 100], "at": {"x": 1.0, "y": 0.1, "z": 0.0}}],
                      "sequence": ["on"], "input_state": "-", "output_state": "-", "requires": [{"id": "M03-R01", "text": "holds the supply", "from": []}],
                      "size_m": [0.2, 0.2, 0.3], "place": {"x": 1.0, "y": 0.1, "yaw_deg": 0}, "power_w": 10, "cost": {"low": 1, "high": 2}})
dv["connections"] = [{"id": "W01", "kind": "power", "from": {"module": "M03", "port": "24 V out"}, "to": {"module": "M01", "port": "driver"}}]


def v2(change=None):
    d = json.loads(json.dumps(dv))
    if change:
        change(d)
    d = CT.check(d)
    return d, {(c["module"], c["reason"].split(":")[0].split(" ")[0]): c["status"] for c in d["checks"] if c["module"] or c["reason"].startswith(("power and", "no shared"))}


d5, s5 = v2()
t5 = CT.description(d5, d5["modules"][0])
check("stage 1: a method says where each condition comes from, a device is named with its evidence, placed components stay in the envelope also "
      "at the end of their motion, power and control parts stand in one cabinet that feeds the module; the description carries all of it",
      s5[("M01", "method")] == "pass" and s5[("M01", "equipment")] == "pass" and s5[("M01", "2")] == "pass" and s5[(None, "power")] == "pass"
      and d5["modules"][0]["static"] is False and d5["modules"][2]["static"] is True and d5["modules"][2]["role"] == "utility" and d5["modules"][1]["role"] == "carrier"
      and "speed: 30 rpm [source] [E02]" in t5 and "automated_manual: Maker D1 [E02]. doses 0.1 to 5 g" in t5 and "added to run it without a person: lid actuator" in t5
      and "Maker D1 (candidate), box 80 x 60 x 200 mm, the centre of its bottom at x 300, y 200, z 50 mm" in t5 and "at the end of lid at x 350" in t5
      and "W01: power from M03 (24 V out) to M01 (driver)" in t5 and "E02: Auger doser D1 (catalogue, read: page) https://maker.example/d1" in t5
      and "## Methods and equipment" in CT.system(d5) and "## Connections" in CT.system(d5) and "## Evidence" in CT.system(d5), (s5, t5[-1500:]))
check("stage 1: a value called a source without evidence fails, one whose paper was read as an abstract only is not decided; a bought device "
      "needs maker, model and evidence; a component past the envelope at the end of its motion fails; a motion no component shows is not decided",
      v2(lambda d: d["modules"][0]["method"]["conditions"][0].pop("evidence"))[1][("M01", "method")] == "fail"
      and v2(lambda d: d["modules"][0]["method"]["conditions"][0].update(evidence=["E01"]))[1][("M01", "method")] == "unknown"
      and v2(lambda d: d["modules"][0].pop("method"))[1][("M01", "no")] == "unknown"
      and v2(lambda d: d["modules"][0]["equipment"].pop("model"))[1][("M01", "equipment")] == "fail"
      and v2(lambda d: d["modules"][0]["components"][1]["end"].update(x=0.45))[1][("M01", "2")] == "fail"
      and v2(lambda d: d["modules"][0]["components"][1].pop("end"))[1][("M01", "2")] == "unknown"
      and "unknown evidence E09" in v2(lambda d: d["modules"][0]["equipment"].update(evidence=["E09"]))[0]["checks"][0]["reason"], s5)
check("stage 1: a power or control part outside the cabinet needs a reason; without a cabinet or without a power line the check is not decided",
      v2(lambda d: d["modules"][0]["components"].append({"name": "driver", "source": "buy", "control": True}))[1][(None, "power")] == "fail"
      and v2(lambda d: d["modules"][0]["components"].append({"name": "driver", "source": "buy", "control": True, "why_here": "built in"}))[1][(None, "power")] == "pass"
      and v2(lambda d: d["modules"].pop())[0]["checks"][0]["status"] == "fail"
      and v2(lambda d: d.update(connections=[]))[1][(None, "power")] == "unknown"
      and v2(lambda d: d["modules"][2].update(role="process"))[1][(None, "power")] == "fail"
      and v2(lambda d: d["modules"][2]["components"][0].pop("control"))[1][(None, "no")] == "unknown", s5)
sa = SY.asset_of(da["modules"][1], FLOW.robots())
check("system: a provided robot is carried with its pose, its reach and the maker's files",
      [[round(v, 6) for v in row] for row in sa["pose"][:3]] == [[0.0, -1.0, 0.0, 0.8], [1.0, 0.0, 0.0, 0.4], [0.0, 0.0, 1.0, 0.01]]
      and sa["reach_m"] == 0.5 and sa["usd"] == "Maker/arm1/arm1.usd" and sa["name"] == "Maker Arm 1" and SY.asset_of({}, {}) is None, sa)
m9 = TMP / "mods" / "M09_base"
(m9 / "gpt").mkdir(parents=True)
RI.write_json(RI.module_info(m9), {"create_from": "text", "asset": {"robot": "r1", "name": "Maker Arm 1", "at": {"x": 0.8, "y": 0.4}}})
got9 = AF.robot_files(m9, m9 / "gpt")
check("stage 2: a module built around a provided robot is told not to draw it and gets the maker's files as links",
      "Maker Arm 1" in AF.provided(m9) and "reference/robots/r1/" in AF.provided(m9) and AF.provided(m1) == ""
      and (m9 / "gpt" / "reference" / "robots" / "r1" / "robot.json").samefile(rob / "r1" / "robot.json")
      and got9[0]["name"] == "robots/r1/robot.json" and AF.robot_files(m1, m9 / "gpt") == [], got9)
flow(proj, "cad")
fx = TMP / "fix.json"
RI.write_json(fx, {"items": [{"caution": "K09", "how": ""}]})
bad4 = flow(proj, "cad", "M01", "--fix", fx)[1]
RI.write_json(fx, {"items": [{"caution": "K01", "how": ""}, {"part": "plate", "how": "make it  longer"}]})
n4 = len(SEEN4)
rc, last, doc = flow(proj, "cad", "M01", "--fix", fx)
tag4, p4 = SEEN4[-1]
row4 = AF.chat_rows(g4, "0")[-2]
check("stage 2: chosen cautions and parts are fixed in one short session that changes only those; the page before is kept",
      not bad4["ok"] and "no caution K09" in bad4["message"] and len(SEEN4) == n4 + 1 and tag4 == "chat0fix_1"
      and "1. Caution K01 (access, part `plate`): a finger can be caught. No way is given" in p4
      and '2. Part `plate`: the person asks: "make it longer"' in p4 and "--envelope 200,100,250,300,200" in p4
      and "{" not in p4.split("- Change only")[0].replace('{"items"', "") and row4["via"] == "--fix" and len(row4["items"]) == 2
      and (g4 / "round0" / "review_before" / "review.html").exists() and AF.state(g4) == "chat0"
      and doc["modules"][0]["cad"]["cautions"] == {"unreviewed": 2, "resolved": 0, "needs_check": 0} and doc["modules"][0]["cad"]["seconds"] == 4.0,
      (bad4, tag4, p4[:300], doc["modules"][0]["cad"]))


def said4():
    return [json.loads(x) for x in (proj / "decisions.jsonl").read_text(encoding="utf-8").splitlines()]


fix4 = said4()[-1]
MODE4["chat0"] = "stopped"
rc_b, last_b, doc_b = flow(proj, "cad", "M01", "--reply", "make it wider")
row_b = said4()[-1]
flow(proj, "cad", "M01", "--reply", "make it wider, and lower")
told_b = SEEN4[-1][1]
MODE4["chat0"] = "same"
rc_s, last_s, doc_s = flow(proj, "cad", "M01", "--reply", "make it wider")
row_s = said4()[-1]
MODE4["chat0"] = "record"
rc_w, last_w, doc_w = flow(proj, "cad", "M01", "--reply", "say what holds the vial at its place")
row_w = said4()[-1]
MODE4.clear()
check("decisions: a session that changes only the record of the CAD, outside the ranges and the step targets, has changed it: the version of "
      "the record is that of the whole record",
      (row_w["action"], row_w["result"], rc_w) == ("reply", "applied", 0) and row_w["from"]["cad"] == row_w["of"]["cad"]
      and row_w["from"]["record"] != row_w["of"]["record"], row_w)
check("other words sent after a change was cut off take its place", "make it wider, and lower" in told_b, told_b[-300:])
check("decisions: a change is recorded after its session with the versions before and after; a session that was cut off is recorded as failed and "
      "the command fails; one that changed nothing is recorded as that",
      (fix4["action"], fix4["result"]) == ("fix", "applied") and fix4["from"]["cad"] != fix4["of"]["cad"]
      and (row_b["action"], row_b["result"], rc_b) == ("reply", "failed", 1) and row_b["from"] == row_b["of"] and not last_b["ok"]
      and (row_s["action"], row_s["result"], rc_s) == ("reply", "no_change", 0) and AF.state(g4) == "chat0", (fix4, row_b, row_s, rc_b, rc_s, last_b))
rc, last, doc = flow(proj, "cad", "M01", "--proceed")
acc4 = said4()[-1]
check("decisions: an acceptance keeps the version it was made on and what counted as met for the requirements the module carries",
      (acc4["action"], acc4["result"]) == ("accept", "applied") and acc4["of"]["cad"] == doc["modules"][0]["cad"]["version"]
      and acc4["requirements"] == FLOW.stands(proj, "M01") and set(acc4["requirements"]) >= {"R01", "M01-R01"}
      and doc["modules"][0]["cad"]["accepted"] == {"by": "person", "time": acc4["time"], "current": True}, (acc4, doc["modules"][0]["cad"]))
flow(proj, "sim")
answer_all(g4, "1")
sub4 = flow(proj, "sim", "--submit", "--note", "memo")
rc, last, doc = flow(proj, "sim", "--proceed")
ok4a = doc["modules"][0]["sim"]["accepted"]
mf4 = g4 / "result" / "package" / "manifest.json"
mf4.parent.mkdir(parents=True, exist_ok=True)
RI.write_json(mf4, {**(RI.read_json(mf4) if mf4.exists() else {}), "built_again": True})
doc = flow(proj, "status")[2]
sim4 = doc["modules"][0]["sim"]
look4 = [t for t in doc["todos"] if t["kind"] == "review"]
check("versions: the version of a model covers its package; a model that changed after it was accepted is not covered by that acceptance, and the "
      "person is asked to look at it again",
      AF.state(g4) == "done" and ok4a["current"] is True and sim4["accepted"]["current"] is False
      and "the model changed after it was accepted" in sim4["accepted"]["note"]
      and [(t["stage"], t["module"]) for t in look4] == [("sim", "M01")] and "sim M01 --confirm" in look4[0]["text"], (sub4[:2], AF.state(g4), ok4a, sim4, doc["todos"]))
rc_c, last_c, doc = flow(proj, "sim", "M01", "--confirm")
conf4 = said4()[-1]
check("versions: --confirm records that the person accepts the finished model as it is now; the acceptance then stands for this version",
      rc_c == 0 and (conf4["action"], conf4["confirmed"], conf4["of"]["model"]) == ("accept", True, doc["modules"][0]["sim"]["version"])
      and doc["modules"][0]["sim"]["accepted"]["current"] is True and not [t for t in doc["todos"] if t["kind"] == "review"], (conf4, doc["todos"]))
ses4 = g4 / "logs" / "session.json"
ses4.rename(ses4.with_name("session_aside.json"))
rc_k0, last_k0, _ = flow(proj, "sim", "M01", "--reply", "the lid hits the vial when it closes")
ses4.with_name("session_aside.json").rename(ses4)
check("correction: a finished model whose sessions left no record takes no words; nothing changes and the command fails",
      rc_k0 == 1 and not last_k0["ok"] and AF.state(g4) == "done" and (g4 / "result" / "DONE").exists() and said4()[-1] == conf4, (rc_k0, last_k0))
MODE4["chatc"] = "open"
rc_k1, _, _ = flow(proj, "sim", "M01", "--reply", "In the simulation the lid hits the vial when it closes; let it stop higher")
row_k1, st_k1 = said4()[-1], AF.state(g4)
MODE4["chatc"] = "end"
rc_k2, _, doc_k2 = flow(proj, "sim", "M01", "--reply", "That is right, finish")
row_k2 = said4()[-1]
MODE4.clear()
check("correction: words on a finished model open a correction round of stage 3 in the same session, a further reply goes on in it, and when the "
      "agent ends it the package is built again; each reply is a decision with its round, and the model is to be accepted again",
      (rc_k1, st_k1, row_k1["action"], row_k1["result"], row_k1["correction"]) == (0, "chatc1", "reply", "applied", "c1")
      and (rc_k2, row_k2["action"], row_k2["result"], row_k2["correction"]) == (0, "reply", "applied", "c1")
      and AF.state(g4) == "done" and (g4 / "result_before_c1" / "DONE").exists()
      and RI.read_json(g4 / "result" / "DONE")["corrections"][0]["done"] is True
      and doc_k2["modules"][0]["sim"]["accepted"]["current"] is False, (rc_k1, st_k1, row_k1, rc_k2, row_k2, AF.state(g4)))
v_c1 = doc_k2["modules"][0]["sim"]["version"]
MODE4["chatc"] = "outside"
rc_t1, _, doc_t1 = flow(proj, "sim", "M01", "--reply", "Let the lid stop 2 mm higher")
MODE4.clear()
st_t1, tk = AF.state(g4), [t for t in doc_t1["todos"] if t["kind"] == "takeback"]
rc_t2, last_t2, doc_t2 = flow(proj, "sim", "M01", "--retry")
flag_t = g4 / "logs" / "CONTAMINATED_c2.json"
check("correction: a round whose session reached outside its folder is a to-do of the module (take it back, or start over); sim --retry takes "
      "it back: the model stands as before it with its contract as the draft, the round is kept aside, the flag stays with who took it back, "
      "and the take-back is a decision",
      st_t1 == "contaminated" and [(t["stage"], t["module"], t["round"]) for t in tk] == [("sim", "M01", "c2")] and "sim M01 --retry" in tk[0]["text"]
      and rc_t2 == 0 and AF.state(g4) == "done" and doc_t2["modules"][0]["sim"]["version"] == v_c1 and not (g4 / "result_before_c2").exists()
      and not (g4 / "logs" / "CONTAMINATED.json").exists() and RI.read_json(flag_t)["taken_back"]["by"] == "person"
      and len(list((g4 / "work").glob("roundc2_taken_back_*/roundc2"))) == 1 and RI.read_json(g4 / "logs" / "correct_c2.json").get("taken_back")
      and RI.read_json(g4 / "work" / "contract.json") == RI.read_json(g4 / "result" / "contract.json")
      and (said4()[-1]["action"], said4()[-1]["correction"], said4()[-1]["result"]) == ("take_back", "c2", "applied")
      and not [t for t in doc_t2["todos"] if t["kind"] == "takeback"], (st_t1, tk, rc_t2, last_t2, AF.state(g4), said4()[-1]))
MODE4["chatc"] = "open"
flow(proj, "sim", "M01", "--reply", "Let the lid stop 2 mm higher")
told_t = SEEN4[-1]
MODE4["chatc"] = "end"
flow(proj, "sim", "M01", "--reply", "That is right, finish")
MODE4.clear()
check("correction: after a take-back the next round takes the next number (c3), and its session is told once, first, that its last turn was not kept",
      told_t[0] == "chatc3_1" and told_t[1].startswith("Your last correction round (c2) was not kept")
      and SEEN4[-1][0] == "chatc3_2" and not SEEN4[-1][1].startswith("Your last correction round") and AF.state(g4) == "done"
      and RI.read_json(flag_t).get("told"), (told_t[0], told_t[1][:80], SEEN4[-1][0], AF.state(g4)))
MODE4["chatc"] = "open"
_, _, doc_a = flow(proj, "sim", "M01", "--reply", "Let the lid stop 3 mm higher")
MODE4.clear()
wait_a, n_a = [t for t in doc_a["todos"] if (t["stage"], t["module"], t["kind"]) == ("sim", "M01", "proceed")], len(SEEN4)
rc_a, _, doc_b = flow(proj, "sim", "M01", "--proceed")
check("correction: when the agent has answered, the model waits for the person, who asks for more or accepts it without another session; it is then built and accepted",
      doc_a["modules"][0]["sim"]["status"] == "waiting" and len(wait_a) == 1 and wait_a[0]["files"]["review"].endswith("review/review.html")
      and rc_a == 0 and len(SEEN4) == n_a and AF.state(g4) == "done" and doc_b["modules"][0]["sim"]["accepted"]["current"] is True
      and (said4()[-1]["action"], said4()[-1]["result"]) == ("accept", "applied"), (doc_a["modules"][0]["sim"]["status"], wait_a, rc_a, AF.state(g4), said4()[-1]))
flow(proj, "sim", "M01", "--confirm")
rc_n, last_n, _ = flow(proj, "concept", "--confirm")
check("versions: --confirm on stage 1 accepts the design as it is now with what counts as met for every requirement",
      rc_n == 0 and said4()[-1]["requirements"] == FLOW.stands(proj) and said4()[-1]["stage"] == "concept", said4()[-1])
rc, last, doc = flow(proj, "system")
back4 = proj / "system" / "isaac" / "results"
back4.mkdir(parents=True, exist_ok=True)
RI.write_json(back4 / "motion_report.json", {"status": "complete", "of": {"system": "an earlier one"}, "wall_s": 1.0, "entries": {}})
rc_i, last_i, doc = flow(proj, "isaac")
is4 = doc["stages"]["system"]["isaac"]
check("versions: a result of the simulator that names another version of the system is not taken as a result for these assets: it is stale, and "
      "the person is asked again",
      doc["stages"]["system"]["status"] == "done" and rc_i == 1 and not last_i["ok"] and "run the job again" in is4["note"] and is4["status"] == "failed" and is4["stale"] is True
      and is4["from"]["system"] == "an earlier one" and any(t["kind"] == "isaac" and "another version of the assets" in t["text"] for t in doc["todos"]),
      (rc_i, last_i, is4, doc["todos"]))
cv4, d4b = doc["stages"]["concept"]["version"], (proj / "concept" / "design.json").read_bytes()
MODE4["reply"] = "broken"
rc_r, last_r, doc = flow(proj, "concept", "--reply", "turn it upside down")
MODE4.clear()
row_r = said4()[-1]
check("decisions: a change request of stage 1 whose design is not accepted is recorded as failed, the command fails, and the accepted design stays "
      "as it was: nothing after it is moved",
      rc_r == 1 and (row_r["action"], row_r["result"]) == ("reply", "failed") and FLOW.concept_state(proj) == "done"
      and (proj / "concept" / "design.json").read_bytes() == d4b and doc["stages"]["concept"]["version"] == cv4
      and doc["stages"]["concept"]["status"] == "done" and doc["modules"][0]["sim"]["status"] == "done"
      and len(list((proj / "concept" / "logs").glob("design_not_accepted_reply_*.json"))) == 1, (rc_r, row_r, doc["stages"]["concept"]))
proj2 = TMP / "from_description"
with quiet():
    sys.argv = ["run.py", "new", str(proj2), "--model", "gpt", "--description", str(m1 / "text" / RI.TEXT_FILE), "--name", "My doser"]
    FLOW.main()
doc = RI.read_json(proj2 / "project.json")
check("a project that starts from a description: stage 1 is skipped, one module waits for stage 2",
      doc["entry"] == "description" and doc["stages"]["concept"] == {**doc["stages"]["concept"], "status": "done", "skipped": True}
      and [m["folder"] for m in doc["modules"]] == ["modules/M01_my_doser"] and doc["modules"][0]["cad"]["status"] == "idle", doc)
proj3, shots = TMP / "from_photos", [TMP / "front.jpg", TMP / "side.png"]
for q in shots:
    q.write_bytes(b"picture")
with quiet():
    sys.argv = ["run.py", "new", str(proj3), "--model", "gpt", "--photos", *map(str, shots), "--name", "Hot plate"]
    FLOW.main()
doc = RI.read_json(proj3 / "project.json")
try:
    sys.argv = ["run.py", "new", str(TMP / "from_text_file"), "--photos", str(wf)]
    with quiet():
        FLOW.main()
    refused = False
except SystemExit as e:
    refused = "picture files" in str(e.code)
check("a project that starts from photos of a device the person has: stage 1 is the plan of the device (not skipped, not started), the module is drawn "
      "from the photos; another file is refused",
      doc["entry"] == "photos" and doc["goal"] == "twin" and "skipped" not in doc["stages"]["concept"] and doc["stages"]["concept"]["status"] == "idle"
      and FLOW.plans(doc) and doc["todo"] is None
      and [m["folder"] for m in doc["modules"]] == ["modules/M01_hot_plate"] and doc["modules"][0]["cad"]["status"] == "idle"
      and RI.create_from(proj3 / "modules" / "M01_hot_plate") == {"kind": "photos"}
      and [q.name for q in RI.pictures(proj3 / "modules" / "M01_hot_plate")] == ["front.jpg", "side.png"] and refused, doc)
bundle, proj5, loose = TMP / "bundle", TMP / "from_folders", TMP / "stand.step"
for name, pics in (("M03_press", ["a.jpg"]), ("M07_feeder", [])):
    (bundle / name / "photos").mkdir(parents=True)
    (bundle / name / f"{name}.step").write_bytes(b"ISO-10303-21; " + name.encode())
    (bundle / name / "description.txt").write_text(f"What {name} does.\n", encoding="utf-8")
    for q in pics:
        (bundle / name / "photos" / q).write_bytes(b"picture")
loose.write_bytes(b"ISO-10303-21; stand")
with quiet():
    sys.argv = ["run.py", "new", str(proj5), "--model", "gpt", "--step", str(bundle), str(loose), "--photos", *map(str, shots)]
    FLOW.main()
doc = RI.read_json(proj5 / "project.json")
m5 = {m["id"]: m for m in doc["modules"]}
try:
    FLOW.step_modules([str(bundle), str(bundle / "M03_press")], None)
    twice = ""
except SystemExit as e:
    twice = str(e.code)
check("a project from the CADs of an existing set-up: a folder of module folders gives one module each, with the id and name of its folder, its photos "
      "and its description; a STEP file beside them takes the next free id; photos beside several CADs show the set-up; stage 3 asks every question; a "
      "module with photos waits for the choice to have its CAD revised, one without is taken as it is; the plan gets what is written about a module",
      doc["entry"] == "cad" and sorted(m5) == ["M01", "M03", "M07"] and m5["M03"]["folder"] == "modules/M03_press" and m5["M01"]["folder"] == "modules/M01_stand"
      and [q.name for q in RI.pictures(proj5 / "modules" / "M03_press")] == ["a.jpg"] and not RI.pictures(proj5 / "modules" / "M07_feeder")
      and (proj5 / "modules" / "M07_feeder" / "text" / RI.TEXT_FILE).read_text(encoding="utf-8") == "What M07_feeder does.\n"
      and sorted(q.name for q in (proj5 / "input" / "files").iterdir()) == ["front.jpg", "side.png"]
      and all(RI.module_facts(proj5 / "modules" / x)["question_cap"] == 0 for x in ("M01_stand", "M03_press", "M07_feeder"))
      and m5["M03"]["cad"]["status"] == "idle" and m5["M03"]["cad"]["revise"] == {"photos": ["modules/M03_press/picture/a.jpg"], "video": False}
      and m5["M07"]["cad"]["status"] == "done" and m5["M07"]["cad"]["revise"] is None and [(x["kind"], x["module"]) for x in doc["todos"]] == [("revise", "M03")]
      and FLOW.module_status(proj5, proj5 / "modules" / "M03_press", "gpt", {})[1]["kind"] == "revise"
      and FLOW.module_status(proj5, proj5 / "modules" / "M07_feeder", "gpt", {})[1] is None
      and FLOW.plan_module(proj5, proj5 / "modules" / "M07_feeder", "gpt")["description"] == "What M07_feeder does." and "the same id (M03)" in twice,
      (doc["modules"], doc["todos"], twice))
code_d, note_f = TMP / "repo", TMP / "notes.txt"
(code_d / "drivers" / "__pycache__").mkdir(parents=True)
(code_d / "drivers" / "plc.py").write_text("OPEN = 1\n", encoding="utf-8")
(code_d / "drivers" / "__pycache__" / "plc.pyc").write_bytes(b"x")
(code_d / "README.md").write_text("how the device is run\n", encoding="utf-8")
note_f.write_text("the lid opens before the arm comes\n", encoding="utf-8")
before_f = FLOW.given(proj5 / "input")
said_f = FLOW.put_input(proj5, more=[code_d, note_f])
plan_f = FLOW.plan_setup(proj5, proj5 / "concept", "gpt")
ev_f = next(x for x in plan_f.splitlines() if x.startswith("- Other files"))
names_f = sorted(q.relative_to(proj5 / "input" / "files").as_posix() for q in FLOW.attached(proj5 / "input"))
try:
    FLOW.put_input(proj5, more=[TMP / "not_there.txt"])
    gone_f = ""
except SystemExit as e:
    gone_f = str(e.code)
keep_f, buf_f = sys.argv, io.StringIO()
sys.argv = ["run.py", str(proj5), "input", "M03", "--files", str(note_f), "--json"]
with contextlib.redirect_stdout(buf_f):
    rc_f = FLOW.main()
sys.argv = keep_f
last_f = json.loads(buf_f.getvalue().strip().splitlines()[-1])["message"]
check("files about the set-up (--files): a file and a folder as it is go into input/files without caches, the input counts as changed, the session of "
      "the plan gets them and its prompt names each one beside the photos of the set-up; a path that is not there is refused, and so are files for one module",
      names_f == ["front.jpg", "notes.txt", "repo/README.md", "repo/drivers/plc.py", "side.png"] and "5 files are in input/files/" in said_f[0]
      and FLOW.given(proj5 / "input") != before_f and (proj5 / "concept" / "input" / "files" / "repo" / "drivers" / "plc.py").is_file()
      and all(x in ev_f for x in names_f) and "not there:" in gone_f and rc_f == 1
      and "without a module" in last_f, (said_f, ev_f, gone_f, rc_f, last_f))
import subprocess  # noqa: E402

import compare as CMP  # noqa: E402
import video as VIDEO  # noqa: E402
from PIL import Image  # noqa: E402

projt = TMP / "twin"
stp, vid, desc = TMP / "device.step", TMP / "device.mp4", TMP / "device.md"
stp.write_bytes(b"ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n")
vid.write_bytes(b"not really a video")
desc.write_text("1. The lid opens and closes again. (video 3-6 s)\n2. The speed of the lid: unknown.\n", encoding="utf-8")


def flow_t(*args):
    keep, sys.stdin = sys.argv, io.StringIO()
    sys.argv, buf = ["run.py", *map(str, args), "--json"], io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            rc = FLOW.main()
    finally:
        sys.argv = keep
    return rc, json.loads(buf.getvalue().strip().splitlines()[-1]), RI.read_json(projt / "project.json")


VIDEO.PATHS.CFG["ffmpeg"] = None
with quiet():
    sys.argv = ["run.py", "new", str(projt), "--model", "gpt", "--step", str(stp), "--video", str(vid), "--description", str(desc), "--name", "Lid station"]
    FLOW.main()
doc = RI.read_json(projt / "project.json")
fr0 = RI.read_json(projt / "input" / "video" / "frames.json")
check("an existing device with a video and a description: stage 1 is the plan, not skipped; the video lies in input/files, the description is input/workflow.md; "
      "without ffmpeg no frame is taken and frames.json says so",
      doc["entry"] == "cad" and doc["goal"] == "twin" and doc["stages"]["concept"]["status"] == "idle" and "skipped" not in doc["stages"]["concept"]
      and FLOW.plans(doc) and (projt / "input" / "files" / "device.mp4").is_file() and doc["input"]["workflow"] == "input/workflow.md"
      and doc["input"]["video"] == {"file": "input/files/device.mp4", "frames": "input/video/frames.json", "count": 0, "sheets": 0, "note": VIDEO.NO_FFMPEG}
      and fr0["frames"] == [] and fr0["ffmpeg"] is None and doc["modules"][0]["folder"] == "modules/M01_lid_station" and doc["todo"] is None, (doc["input"], fr0))


def fake_ffmpeg(cmd, timeout=0):
    cmd = [str(x) for x in cmd]
    if "-vf" in cmd and cmd[cmd.index("-vf") + 1].startswith("fps="):
        step, n, pattern = float(cmd[cmd.index("-vf") + 1].split("/")[1].split(",")[0]), int(cmd[cmd.index("-frames:v") + 1]), cmd[-1]
        for k in range(min(n, int(9 / step) + 1)):
            Image.new("RGB", (64, 36), (k * 20 % 255, 80, 120)).save(pattern % (k + 1))
        return subprocess.CompletedProcess(cmd, 0, "", "")
    if "-frames:v" in cmd:
        Image.new("RGB", (64, 36), (200, 100, 50)).save(cmd[-1])
        return subprocess.CompletedProcess(cmd, 0, "", "")
    return subprocess.CompletedProcess(cmd, 1, "", "Input #0\n  Duration: 00:00:09.00, start: 0.0\n")


VIDEO.PATHS.CFG["ffmpeg"], real_run_v = TMP / "ffmpeg.exe", VIDEO.run
VIDEO.run = fake_ffmpeg
try:
    v0 = doc["input"]["version"]
    rc_i, last_i, doc = flow_t(projt, "input", "--video", str(vid))
finally:
    VIDEO.run = real_run_v
fr1 = RI.read_json(projt / "input" / "video" / "frames.json")
check("input --video with ffmpeg: one frame a second (the length allows it) with its second in frames.json, one contact sheet of twelve, listed in project.json; "
      "the same video leaves the input version as it was",
      rc_i == 0 and len(fr1["frames"]) == 10 and fr1["frames"][3] == {"file": "frames/f_0004.jpg", "t_s": 3.0} and fr1["every_s"] == 1.0 and fr1["duration_s"] == 9.0
      and [s["file"] for s in fr1["sheets"]] == ["sheet_01.jpg"] and fr1["sheets"][0]["frames"][-1] == 9.0 and (projt / "input" / "video" / "sheet_01.jpg").is_file()
      and doc["input"]["video"]["count"] == 10 and doc["input"]["video"]["note"] is None and doc["input"]["version"] == v0, (rc_i, last_i, fr1.get("note")))
PLAN_T = {"schema": "cadtwin.concept.v5", "status": "complete", "requirements": [], "unknowns": [], "evidence": [],
          "plan": {"of": "existing", "sources": ["cad", "video", "description"], "assumptions": ["the lid closes again after the video ends"], "open": []},
          "modules": [{"id": "M01", "name": "lid_station", "kind": "existing", "needs_cad": True, "requirements": [], "purpose": "A station with a lid.",
                       "size_m": [0.4, 0.3, 0.3], "place": {"x": 0.2, "y": 0.15, "yaw_deg": 0}, "motions": [{"name": "lid", "type": "revolute"}],
                       "seats": [{"id": "S01", "name": "work place", "item": "I01", "x": 0.25, "y": 0.15, "z": 0.02, "filled": True}],
                       "steps": [{"joint": "lid", "to": 1.2, "start_s": 0.0, "operation": "O01", "basis": "source", "evidence": [{"kind": "video", "t_s": [3, 5]}]},
                                 {"joint": "lid", "to": 0.0, "after": 0, "wait_s": 0.5, "operation": "O01", "basis": "open",
                                  "evidence": [{"kind": "assumption", "text": "it closes again"}]}]}],
          "items": [{"id": "I01", "name": "jar", "shape": "cylinder", "size_mm": [30, 50]}],
          "batch": {"item": "I01", "count": 1, "ends": [{"item": "I01", "seat": "S01"}]}, "links": [],
          "space": {"outline_m": [[0, 0], [1, 0], [1, 0.5], [0, 0.5]], "height_m": 0.5},
          "workflow": [{"n": 1, "text": "the lid opens and closes", "requirement": None, "module": "M01", "per": "sample"}],
          "operations": [{"id": "O01", "step": 1, "kind": "act", "module": "M01", "motions": ["lid"], "item": "I01", "from": "S01", "text": "The lid opens and closes.",
                          "basis": "source", "evidence": [{"kind": "video", "t_s": [3, 6]}, {"kind": "description", "text": "The lid opens.", "ref": "device.md:1"}]},
                         {"id": "O02", "step": 1, "kind": "act", "module": "M01", "motions": [], "text": "A camera looks.", "basis": "open",
                          "evidence": [{"kind": "assumption", "text": "a look takes 2 s"}], "seconds": 2}]}
SEEN_T = []


def session_t(md, mid, model, rnd, prompt, sid, resume, log, tag=None, prev_tag=None):
    SEEN_T.append((tag, prompt))
    d = json.loads(json.dumps(PLAN_T))
    if tag == "concept":
        d.update(status="questions", questions=[{"id": "Q01", "text": "Does the lid close again?"}])
    RI.write_json(md / "design.json", d)
    (md / "READY").write_text("")
    say(md, tag, "ok")
    meta = {"tag": tag, "session_id": "thread-t", "problems": [], "wall_sec": 1.0, "result": {"round_cost_usd": 0.1}}
    RI.write_json(md / "logs" / f"{tag}_run.json", meta)
    return meta


RI.run_session = session_t
try:
    rc_p, last_p, doc = flow_t(projt, "concept")
    dp = RI.read_json(projt / "concept" / "design.json")
    refm = RI.read_json(projt / "concept" / "reference" / "modules.json")["modules"]
    prompt_t = SEEN_T[0][1]
    check("the plan session: it gets the modules with their CAD (reference/modules.json), the frames and sheets of the video, the description and the plan prompt "
          "(the evidence kinds, no questions); its questions become open points, the evidence and the steps stay through the finish, and the plan waits for the "
          "person to accept it (not for an answer)",
          rc_p == 0 and SEEN_T[0][0] == "concept" and refm[0]["id"] == "M01" and refm[0]["name"] == "lid_station" and refm[0]["cad"] == "modules/M01_lid_station/cad/device.step"
          and refm[0]["model"] is None and (projt / "concept" / "input" / "video" / "sheet_01.jpg").is_file() and (projt / "concept" / "input" / "workflow.md").is_file()
          and "10 frames" in prompt_t and "input/video/sheet_01.jpg" in prompt_t and "input/workflow.md" in prompt_t and "reference/modules.json" in prompt_t
          and '{"kind": "video", "t_s": 12.5}' in prompt_t and '"kind": "description"' in prompt_t and '"kind": "assumption"' in prompt_t
          and "does not stop for questions" in prompt_t and "{" not in prompt_t.split("\n")[0]
          and dp["status"] == "conditional" and dp["questions"] == [] and dp["plan"]["open"] == ["Q01: Does the lid close again?"]
          and dp["operations"][0]["evidence"][1] == {"kind": "description", "text": "The lid opens.", "ref": "device.md:1"} and dp["modules"][0]["steps"] == PLAN_T["modules"][0]["steps"]
          and doc["stages"]["concept"]["status"] == "waiting" and doc["todo"]["kind"] == "proceed" and doc["todo"]["stage"] == "concept"
          and "Plan of the existing device" in (projt / "concept" / "system.md").read_text(encoding="utf-8"), (rc_p, last_p, dp.get("status"), dp.get("plan"), doc.get("todo")))
    rc_r, last_r, doc = flow_t(projt, "concept", "--reply", "The lid closes after 2 s.")
    check("a reply to the plan goes to the session with the plan's reply prompt (a fact becomes evidence, nothing is designed, no questions)",
          rc_r == 0 and SEEN_T[1][0] == "reply_1" and "The lid closes after 2 s." in SEEN_T[1][1] and "design nothing" in SEEN_T[1][1]
          and "do not set `status` to" in SEEN_T[1][1] and doc["stages"]["concept"]["status"] == "waiting", (rc_r, last_r))
    rc_a, last_a, doc = flow_t(projt, "concept", "--proceed")
    info_t = RI.module_facts(projt / "modules" / "M01_lid_station")
    try:
        FLOW.plan_guard(projt, {"modules": [{"id": "M01", "name": "lid", "needs_cad": True}, {"id": "M02", "name": "arm", "needs_cad": True}]})
        guard = ""
    except SystemExit as e:
        guard = str(e)
    check("accepting the plan: the given CAD is neither restarted nor marked as drawn from text, the module file carries the planned steps, stage 1 is done; "
          "the CAD came as a file and the project has a video, so the person is asked whether round 0 revises it or it stays as it is; a plan that renames "
          "a module or adds one that needs CAD is refused",
          rc_a == 0 and doc["stages"]["concept"]["status"] == "done" and FLOW.given_cad(projt / "modules" / "M01_lid_station") and "create_from" not in info_t
          and info_t["step_file"] == "device.step" and info_t["steps"] == PLAN_T["modules"][0]["steps"] and info_t["operations"][0]["id"] == "O01"
          and doc["modules"][0]["cad"]["status"] == "idle" and doc["modules"][0]["sim"]["status"] == "idle" and doc["modules"][0]["cad"]["gate"] is None
          and doc["modules"][0]["cad"]["revise"] == {"photos": [], "video": True} and doc["todo"]["kind"] == "revise" and doc["todo"]["module"] == "M01"
          and "the video of the set-up" in doc["todo"]["text"] and info_t["question_cap"] == 0
          and "M01 is M01_lid_station, the plan calls it M01_lid" in guard and "M02 needs CAD but the project has no folder" in guard, (rc_a, last_a, guard))
finally:
    RI.run_session = session_4
GATE_T = {"problems": ["solids overlap: lid and base (12 mm3)"]}
RUNS_T = []


def fake_gate(step, out):
    RI.write_json(out, {"reads": {"solids": 2}, "problems": list(GATE_T["problems"])})


LANES_T = []


def run_t(p, mdir, model, extra, lane=1):
    RUNS_T.append(extra)
    LANES_T.append(lane)
    return 0


FLOW.gate_check, FLOW.module_run, real_gate, real_mr = fake_gate, run_t, FLOW.gate_check, FLOW.module_run
try:
    rc_s, last_s, doc = flow_t(projt, "sim", "M01")
    mdir_t = projt / "modules" / "M01_lid_station"
    g = RI.read_json(mdir_t / "gpt" / "work" / "cad_gate.json")
    check("the gate before stage 3 of a given CAD: the geometry check runs on the STEP file, a problem it finds fails the gate (no review in the tests: the rule "
          "alone decides), sim does not start, the module waits with a todo of kind checks",
          rc_s == 1 and RUNS_T == [] and g["verdict"] == "fail" and g["reviewed"] is False and g["problems"] == GATE_T["problems"] and g["cad"] == doc["modules"][0]["cad"]["version"]
          and g["check"] == "modules/M01_lid_station/gpt/work/cad_check.json" and doc["modules"][0]["cad"]["status"] == "waiting"
          and doc["modules"][0]["cad"]["gate"]["verdict"] == "fail" and doc["todo"]["kind"] == "checks" and doc["todo"]["stage"] == "cad" and doc["todo"]["module"] == "M01"
          and "did not pass the gate" in doc["todo"]["text"] and "have it revised from the video of the set-up (cad M01)" in doc["todo"]["text"]
          and doc["modules"][0]["sim"]["status"] == "idle", (rc_s, last_s, g, doc.get("todo")))
    older = lambda: RI.write_json(mdir_t / "gpt" / "work" / "cad_gate.json", {**g, "tool": "an older check"}) or flow_t(projt, "sim", "M01")  # noqa: E731
    tool = lambda: RI.read_json(mdir_t / "gpt" / "work" / "cad_gate.json")["tool"]  # noqa: E731
    again = (older(), tool())[1]
    rc_c, last_c, doc = flow_t(projt, "cad", "M01", "--confirm")
    rc_s2, last_s2, doc2 = flow_t(projt, "sim", "M01")
    check("the person accepts the CAD as it is (cad --confirm): the acceptance stands for this version of the STEP file, the gate is passed and sim starts",
          rc_c == 0 and doc["modules"][0]["cad"]["gate"]["accepted"] is True and doc["modules"][0]["cad"]["status"] == "done" and doc["todo"] is None
          and rc_s2 == 0 and len(RUNS_T) == 1 and FLOW.cad_accepted(projt, mdir_t), (rc_c, doc["modules"][0]["cad"]["gate"], rc_s2, RUNS_T))
    busy = RI.RunLock("another viewer", RI.lane(1))
    busy.take()
    flow_t(projt, "sim", "M01")
    busy.release()
    flow_t(projt, "sim", "M01")
    check("a lane that another viewer uses is left alone: the run takes the next free one", LANES_T[-2:] == [2, 1], LANES_T)
    older()
    check("a CAD that failed the gate is looked at again when the check has changed since, one that the person accepted is not", again == g["tool"] and tool() == "an older check", (again, tool()))
    RUNS_T[1:] = []
    GATE_T["problems"] = []
    stp2 = mdir_t / "cad" / "device.step"
    stp2.write_bytes(stp2.read_bytes() + b"\n")
    RI.write_json(RI.module_info(mdir_t), {**RI.module_facts(mdir_t), "step_sha256": RI.sha256(stp2)})
    rc_g, last_g, doc = flow_t(projt, "sim", "M01")
    check("a changed STEP file is gated again: with nothing found the gate passes by the rule and sim goes on with the CAD as it is; the earlier acceptance "
          "was for the earlier version, so the question whether to revise it is open again",
          rc_g == 0 and len(RUNS_T) == 2 and RUNS_T[-1][-2:] == ["--photo-revise", "no"]
          and doc["modules"][0]["cad"]["gate"] == {"verdict": "pass", "reviewed": False, "accepted": False,
                                                    "file": "modules/M01_lid_station/gpt/work/cad_gate.json", "review": None}
          and not FLOW.cad_accepted(projt, mdir_t) and doc["todo"]["kind"] == "revise", (rc_g, last_g, RUNS_T, doc["modules"][0]["cad"]["gate"], doc.get("todo")))
    rc_v, last_v, doc = flow_t(projt, "cad", "M01")
    shot = TMP / "lid_open.jpg"
    shot.write_bytes(b"picture")
    rc_ph, _, doc_ph = flow_t(projt, "input", "M01", "--photos", shot)
    rc_nv, last_nv, _ = flow_t(projt, "input", "M01", "--video", vid)
    no_v = last_nv["message"]
    check("cad on a CAD that came as a file and can be revised starts round 0 with the revision asked for; input M01 --photos puts photos of one module "
          "into its picture folder, and a video belongs to the project",
          rc_v == 0 and RUNS_T[-1] == ["--until", "cad", "--prepare", "--photo-revise", "yes"] and rc_ph == 0
          and (mdir_t / "picture" / "lid_open.jpg").is_file()
          and doc_ph["modules"][0]["cad"]["revise"] == {"photos": ["modules/M01_lid_station/picture/lid_open.jpg"], "video": True}
          and "1 photo of the module and the video of the set-up" in doc_ph["todo"]["text"] and rc_nv == 1 and "A video shows the whole set-up" in no_v,
          (rc_v, RUNS_T[-1], rc_ph, doc_ph["modules"][0]["cad"].get("revise"), doc_ph.get("todo"), no_v))
    (mdir_t / "picture" / "lid_open.jpg").unlink()
    (mdir_t / "gpt" / "result").mkdir(parents=True, exist_ok=True)
    (mdir_t / "gpt" / "result" / "DONE").write_text("")
    (mdir_t / "gpt" / "logs").mkdir(exist_ok=True)

    def run_m(p, mdir, model, extra, lane=1):
        RUNS_T.append(extra)
        RI.write_json(mdir / model / "logs" / "measure_m1.json", {"table": extra[1], "answers": RI.read_json(Path(extra[1]))["answers"]})
        return 0
    FLOW.module_run = run_m
    ns = argparse.Namespace(by=None, lane=1, problem=None)
    r1 = FLOW.apply_plan(projt, mdir_t, "gpt", ns, lambda *a: None)
    r2 = FLOW.apply_plan(projt, mdir_t, "gpt", ns, lambda *a: None)
    tbl, info_t = RI.read_json(Path(RUNS_T[-1][1])), RI.module_facts(mdir_t)
    rows_t = [json.loads(x) for x in (projt / "decisions.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    check("the planned motion steps go into a finished model as sim --set with rule motions would: one measure table with the steps stripped to the model's "
          "fields, a decision set that names the plan, steps_applied in the module file; the same steps are not applied twice",
          r1 == "applied" and r2 is None and RUNS_T[-1][0] == "--measure" and tbl["schema"] == AF.MEASURE_SCHEMA and tbl["answers"][0]["rule"] == "motions"
          and tbl["answers"][0]["answered_by"] == "person"
          and tbl["answers"][0]["answer"] == [{"joint": "lid", "to": 1.2, "start_s": 0.0, "operation": "O01"}, {"joint": "lid", "to": 0.0, "after": 0, "wait_s": 0.5, "operation": "O01"}]
          and info_t["steps_applied"]["result"] == "applied" and rows_t[-1]["action"] == "set" and rows_t[-1]["stage"] == "sim" and rows_t[-1]["module"] == "M01"
          and rows_t[-1]["plan"] == info_t["steps_applied"]["steps"], (r1, r2, tbl.get("answers"), info_t.get("steps_applied"), rows_t[-1]))
    pkg_t = mdir_t / "gpt" / "result" / "package"
    pkg_t.mkdir(parents=True, exist_ok=True)
    RI.write_json(pkg_t / "report.json", {"joints": [{"name": "lid_hinge", "type": "revolute", "parent": "base", "child": "lid", "limits": {"lower": 0.0, "upper": 1.5}}],
                                          "bodies": {"base": {}, "lid": {}}})
    RI.write_json(pkg_t / "scene.json", {"up_axis": {"axis": "+Z"}, "motions": []})
    REFUSAL = "motions: step 0: joint must be one of the moving joints"

    def run_no(p, mdir, model, extra, lane=1):
        FLOW.STOPPED[mdir.name] = "Nothing was changed. " + REFUSAL
        return 1

    def run_m2(p, mdir, model, extra, lane=1):
        k = len(AF.measurements(mdir / model)) + 1
        RI.write_json(mdir / model / "logs" / f"measure_m{k}.json", {"table": extra[1]})
        return 0

    def plan_steps(joint):
        RI.write_json(RI.module_info(mdir_t), {**RI.module_facts(mdir_t), "steps": [{"joint": joint, "to": 1.2, "start_s": 0.0, "operation": "O01"}]})
    plan_steps("cover")
    FLOW.module_run = run_no
    r3 = FLOW.apply_plan(projt, mdir_t, "gpt", ns, lambda *a: None)
    tried = RI.module_facts(mdir_t)["steps_applied"]
    _, _, doc_l = flow_t(projt, "status")
    todo_l = [t for t in doc_l["todos"] if t.get("plan")]
    rc_sy, last_sy, _ = flow_t(projt, "system")
    check("planned steps that do not fit the finished model: refused with the words of the refusal kept, a to-do at stage 1 that names the module, why and "
          "both ways on, and system does not start",
          r3 == "refused" and tried["result"] == "refused" and tried["why"] == REFUSAL and FLOW.plan_left(projt, "gpt")["refused"] == [{"module": "M01", "steps": 1, "why": REFUSAL}]
          and len(todo_l) == 1 and todo_l[0]["plan"] == ["M01"] and todo_l[0]["stage"] == "concept" and todo_l[0]["kind"] == "review" and todo_l[0]["module"] is None
          and "M01: " + REFUSAL in todo_l[0]["text"] and "concept --reply" in todo_l[0]["text"] and "sim M01 --set" in todo_l[0]["text"]
          and rc_sy == 1 and "The motion steps of the plan are not in the model of M01" in last_sy["message"] and REFUSAL in last_sy["message"],
          (r3, tried, todo_l, rc_sy, last_sy))
    bres = mdir_t / "gpt" / "logs" / "build_result.json"
    RI.write_json(bres, {"end": "2026-11-28T20:24:44+09:00"})
    again_t = [FLOW.try_again(mdir_t / "gpt", t) for t in ({"result": "refused", "time": "2026-11-28T09:46:53+09:00"}, {"result": "refused", "time": "2026-11-28T21:00:00+09:00"},
                                                           {"result": "refused", "stopped": True, "time": "2026-11-28T21:00:00+09:00"}, {"result": "applied", "time": "2026-11-28T09:00:00+09:00"})]
    bres.unlink()

    def run_stop(p, mdir, model, extra, lane=1):
        FLOW.STOPPED[mdir.name] = "Could not move result to result_before_m1: a folder of that name is there already (left by an earlier run); nothing was moved."
        return 1
    RI.write_json(RI.module_info(mdir_t), {**RI.module_facts(mdir_t), "steps": [{"joint": "lid_hinge", "to": 1.0, "start_s": 0.0, "operation": "O01"}]})
    FLOW.module_run = run_stop
    r3s = FLOW.apply_plan(projt, mdir_t, "gpt", ns, lambda *a: None)
    tried_s, left_s = RI.module_facts(mdir_t)["steps_applied"], FLOW.plan_left(projt, "gpt")
    _, _, doc_s = flow_t(projt, "status")
    todo_s = [t for t in doc_s["todos"] if t.get("plan")]
    rc_ss, last_ss, _ = flow_t(projt, "system")
    RI.write_json(RI.module_info(mdir_t), {**RI.module_facts(mdir_t), "steps_applied": {**tried_s, "stopped": None, "time": "2026-11-28T09:46:53+09:00"}})
    RI.write_json(bres, {"end": "2026-11-28T20:24:44+09:00"})
    left_b = FLOW.plan_left(projt, "gpt")
    _, _, doc_b = flow_t(projt, "status")
    todo_b = [t for t in doc_b["todos"] if t.get("plan")]
    FLOW.module_run = run_m2
    r3a = FLOW.apply_plan(projt, mdir_t, "gpt", ns, lambda *a: None)
    bres.unlink()
    check("planned steps a command stopped (a folder that could not move) are kept as stopped, not as steps that did not fit: the to-do is at the "
          "module (Try again), the plan is not asked, system waits, and the next sim tries them again; so is a refusal once the model was built after it",
          r3s == "refused" and tried_s.get("stopped") is True and "there already" in tried_s.get("why", "") and left_s["refused"][0].get("again") is True
          and "not tried, the command stopped" in left_s["refused"][0]["why"] and FLOW.plan_told(left_s) == ""
          and len(todo_s) == 1 and todo_s[0]["kind"] == "again" and todo_s[0]["stage"] == "sim" and todo_s[0]["module"] == "M01" and "sim M01" in todo_s[0]["text"]
          and rc_ss == 1 and "not tried, the command stopped" in last_ss["message"]
          and left_b["refused"][0].get("again") is True and "refused before the model was built again" in left_b["refused"][0]["why"]
          and len(todo_b) == 1 and todo_b[0]["kind"] == "again" and todo_b[0]["module"] == "M01"
          and r3a == "applied" and "stopped" not in RI.module_facts(mdir_t)["steps_applied"] and again_t == [True, False, True, False],
          (r3s, tried_s, left_s, todo_s, rc_ss, last_ss, left_b, todo_b, r3a, again_t))
    plan_steps("lid_hinge")
    FLOW.module_run = run_m2
    r4 = FLOW.apply_plan(projt, mdir_t, "gpt", ns, lambda *a: None)
    _, _, doc_g = flow_t(projt, "status")
    check("once the steps are in the model nothing is left of it: no to-do, nothing a reply would carry",
          r4 == "applied" and "why" not in RI.module_facts(mdir_t)["steps_applied"] and FLOW.plan_left(projt, "gpt") == {"refused": [], "waiting": []}
          and not [t for t in doc_g["todos"] if t.get("plan")] and FLOW.plan_told(FLOW.plan_left(projt, "gpt")) == ""
          and FLOW.plan_why(mdir_t / "gpt", [{"joint": "cover"}, {"joint": "lid_hinge"}]) == "the model has no moving joint cover (it has: lid_hinge)"
          and FLOW.plan_why(mdir_t / "gpt", [{"joint": "lid_hinge"}]) == "the model did not take them", (r4, doc_g["todos"]))
    plan_steps("cover")
    FLOW.module_run = run_no
    r5 = FLOW.apply_plan(projt, mdir_t, "gpt", ns, lambda *a: None)
    RI.run_session, n_seen = session_t, len(SEEN_T)
    try:
        rc_rp, last_rp, doc_rp = flow_t(projt, "concept", "--reply", "Fit the steps to the model.")
    finally:
        RI.run_session = session_4
    refm2 = RI.read_json(projt / "concept" / "reference" / "modules.json")["modules"]
    said_rp = SEEN_T[-1][1]
    checks_rp = [c for c in RI.read_json(projt / "concept" / "design.json").get("checks") or [] if "moving joint" in str(c.get("reason"))]
    kept_rp = json.loads((projt / "concept" / "logs" / "replies.jsonl").read_text(encoding="utf-8").splitlines()[-1])["text"]
    check("a reply to the plan after the model exists: reference/modules.json is written anew with the joints of the model, the session gets the person's "
          "words and after them which steps did not fit and why, the record of replies keeps the person's words only, and the checker holds the steps of "
          "the plan against the joints of the model (the fake session wrote the old joint name: the check fails and names the joint the model has)",
          r5 == "refused" and rc_rp == 0 and len(SEEN_T) == n_seen + 1 and SEEN_T[-1][0].startswith("reply_")
          and refm2[0]["model"] is not None and [(j["name"], j["unit"], j["lower"], j["upper"]) for j in refm2[0]["model"]["joints"]] == [("lid_hinge", "rad", 0.0, 1.5)]
          and "Fit the steps to the model." in said_rp and "These did not fit and are not in the model" in said_rp and f"- M01 (1 steps): {REFUSAL}" in said_rp
          and said_rp.index("Fit the steps to the model.") < said_rp.index("These did not fit") and "`reference/modules.json` is written anew" in said_rp
          and kept_rp == "Fit the steps to the model."
          and len(checks_rp) == 1 and checks_rp[0]["status"] == "fail" and "the model of M01 has no moving joint lid (it has: lid_hinge)" in checks_rp[0]["reason"],
          (r5, rc_rp, last_rp, refm2[0].get("model"), said_rp[-900:], kept_rp, checks_rp))
    mark_a = projt / "concept" / "logs" / FLOW.PLAN_AGAIN
    rc_ac, _, _ = flow_t(projt, "concept", "--proceed")
    left_a = FLOW.plan_left(projt, "gpt")["refused"]
    (mdir_t / "gpt" / "result" / "DONE").unlink()
    none_a = FLOW.plan_again(projt, argparse.Namespace(second="sim", module="M01", by=None, lane=1))
    (mdir_t / "gpt" / "result" / "DONE").write_text("")
    none_d = FLOW.plan_again(proj, argparse.Namespace(second="sim", module="M01", by=None, lane=1))
    FLOW.module_run, RI.run_session, n_seen = run_m2, session_t, len(SEEN_T)
    try:
        rc_ag, last_ag, doc_ag = flow_t(projt, "sim", "M01", "--rebuild")
        said_ag, note_ag = SEEN_T[-1], RI.read_json(mark_a) if mark_a.is_file() else {}
        line_ag = json.loads((projt / "concept" / "logs" / "replies.jsonl").read_text(encoding="utf-8").splitlines()[-1])
        dec_ag = [json.loads(x) for x in (projt / "decisions.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        dec_ag = [x for x in dec_ag if x["stage"] == "concept"][-1]
        todo_ag = [t for t in doc_ag["todos"] if t["stage"] == "concept"]
        st_ag = FLOW.concept_state(projt)
        rc_a2, _, _ = flow_t(projt, "concept", "--proceed")
        FLOW.module_run = run_no
        FLOW.apply_plan(projt, mdir_t, "gpt", ns, lambda *a: None)
        FLOW.module_run = run_m2
        n_once = len(SEEN_T)
        rc_a3, _, doc_a3 = flow_t(projt, "sim", "M01", "--rebuild")
    finally:
        RI.run_session = session_4
    check("an existing device, every model finished, steps of the plan refused: the sim command that ends so has the plan session write the steps "
          "again, by the flow itself (its own prompt, the refusals, no word of a reply), recorded as the flow's and not the person's; the plan waits "
          "for the person and the to-do says who wrote it; it happens once per project, not for a design, and not while a model is unfinished",
          rc_ac == 0 and [x["module"] for x in left_a] == ["M01"] and none_a is None and none_d is None and not (proj / "concept" / "logs" / FLOW.PLAN_AGAIN).exists()
          and rc_ag == 0 and len(SEEN_T) >= n_seen + 1 and said_ag[0].startswith("reply_") and said_ag[1].startswith("Nobody replied.")
          and "These did not fit and are not in the model" in said_ag[1] and "- M01 (2 steps)" in said_ag[1] and "What the reply says" not in said_ag[1]
          and line_ag["by"] == "flow" and line_ag["auto"] is True and line_ag["text"] == FLOW.PLAN_AGAIN_WORDS
          and dec_ag["action"] == "reply" and dec_ag["by"] == "flow"
          and note_ag["result"] == "written" and [x["module"] for x in note_ag["refused"]] == ["M01"] and note_ag["after"] == {"stage": "sim", "module": "M01"}
          and st_ag == "ready" and len(todo_ag) == 1 and todo_ag[0]["kind"] == "proceed" and todo_ag[0].get("plan_again") is True
          and "nobody replied" in todo_ag[0]["text"] and "M01" in todo_ag[0]["text"]
          and rc_a2 == 0 and FLOW.plan_left(projt, "gpt")["refused"] and rc_a3 == 0 and len(SEEN_T) == n_once
          and not [t for t in doc_a3["todos"] if t.get("plan_again")],
          (rc_ac, left_a, none_a, none_d, rc_ag, said_ag[0], said_ag[1][:200], line_ag, dec_ag, note_ag, st_ag, todo_ag, rc_a2, rc_a3, len(SEEN_T), n_once))
    def session_flag(md, mid, model, rnd, prompt, sid, resume, log, tag=None, prev_tag=None):
        meta = session_t(md, mid, model, rnd, prompt, sid, resume, log, tag=tag, prev_tag=prev_tag)
        RI.write_json(md / "design.json", {**RI.read_json(md / "design.json"), "flagged_note": "kept"})
        RI.write_json(md / "logs" / "CONTAMINATED.json", {"round": rnd, "tag": tag, "reached": [{"tool": "Bash", "outcome": "reached"}]})
        return meta

    cl, ns_sim = projt / "concept" / "logs", argparse.Namespace(second="sim", module="M01", by=None, lane=1)
    FLOW.module_run = run_no
    FLOW.apply_plan(projt, mdir_t, "gpt", ns, lambda *a: None)
    FLOW.module_run = run_m2
    left_f, st_f0, n_f0 = FLOW.plan_left(projt, "gpt")["refused"], FLOW.concept_state(projt), len(SEEN_T)
    RI.write_json(mark_a, {"result": "undone", "tries": 2})
    none_3 = FLOW.plan_again(projt, ns_sim)
    mark_a.unlink()
    keep_undo, FLOW.undo_reply = FLOW.undo_reply, lambda md, n, by="flow": None
    RI.run_session = session_flag
    try:
        rc_f1, _, _ = flow_t(projt, "sim", "M01", "--rebuild")
        FLOW.undo_reply = keep_undo
        st_f1, note_f1, n_f1 = FLOW.concept_state(projt), RI.read_json(mark_a), FLOW.flagged_reply(projt / "concept")
        olds_f = {x.name for x in (projt / "_old").iterdir()} if (projt / "_old").is_dir() else set()
        RI.run_session, n_f2 = session_t, len(SEEN_T)
        rc_f2, _, doc_f2 = flow_t(projt, "concept", "--retry", "--by", "environment")
        note_f2, st_f2, said_f2, seen_f2 = RI.read_json(mark_a), FLOW.concept_state(projt), SEEN_T[-1], len(SEEN_T) - n_f2
        olds_f2 = ({x.name for x in (projt / "_old").iterdir()} if (projt / "_old").is_dir() else set()) - olds_f
        flag_f2 = [(cl / "CONTAMINATED.json").exists(), RI.read_json(cl / f"CONTAMINATED_reply_{n_f1}.json")["taken_back"]["by"],
                   RI.read_json(cl / f"design_not_accepted_reply_{n_f1}.json").get("flagged_note")]
        by_f2 = [json.loads(x) for x in (projt / "decisions.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()][-1]["by"]
        line_f2 = json.loads((cl / "replies.jsonl").read_text(encoding="utf-8").splitlines()[-1])
        todo_f2 = [t for t in doc_f2["todos"] if t.get("plan_again")]
        RI.run_session, n_f3, ready_f = session_flag, len(SEEN_T), (projt / "concept" / "design.json").read_bytes()
        rc_f3, _, _ = flow_t(projt, "concept", "--reply", "Move the rack.")
        n_f4 = len(list(cl.glob("reply_*_run.json")))
        dec_f = [json.loads(x) for x in (projt / "decisions.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()][-1]
        st_f3, same_f3 = FLOW.concept_state(projt), (projt / "concept" / "design.json").read_bytes() == ready_f
        flag_f3 = [(cl / "CONTAMINATED.json").exists(), RI.read_json(cl / f"CONTAMINATED_reply_{n_f4}.json")["taken_back"]["by"], (cl / f"READY_of_reply_{n_f4}").is_file(),
                   RI.read_json(cl / f"design_not_accepted_reply_{n_f4}.json").get("flagged_note")]
    finally:
        RI.run_session, FLOW.undo_reply = session_4, keep_undo
    check("a reply whose session reached material outside its folder is taken back, not the whole stage: the design and the marks stand as before "
          "the reply, what the session wrote and the flag stay in logs, and the request counts as failed; a stage left failed by such a reply is "
          "taken back by --retry (nothing is moved aside, no plan is started over; the flag says who asked), the flow's own reply is then asked "
          "once more under the flow's name, told that its last turn was not kept, and not a third time",
          left_f and st_f0 == "done" and none_3 is None and len(SEEN_T) >= n_f0
          and rc_f1 == 1 and st_f1 == "failed" and note_f1["result"] == "failed" and n_f1
          and rc_f2 == 0 and seen_f2 == 1 and said_f2[0] == f"reply_{n_f1 + 1}" and said_f2[1].startswith(FLOW.UNDONE_WORDS) and "Nobody replied." in said_f2[1]
          and not [x for x in olds_f2 if x.startswith("concept_failed")] and flag_f2 == [False, "environment", "kept"]
          and by_f2 == "flow" and line_f2["by"] == "flow" and line_f2["auto"] is True
          and st_f2 == "ready" and note_f2["result"] == "written" and note_f2["tries"] == 2 and note_f2["first"]["time"] == note_f1["time"] and len(todo_f2) == 1
          and rc_f3 == 1 and len(SEEN_T) == n_f3 + 1 and not SEEN_T[-1][1].startswith(FLOW.UNDONE_WORDS) and st_f3 == "ready" and same_f3
          and flag_f3 == [False, "flow", True, "kept"] and dec_f["action"] == "reply" and dec_f["by"] == "person" and dec_f["result"] == "failed" and dec_f["stage"] == "concept",
          (left_f, st_f0, none_3, rc_f1, st_f1, note_f1.get("result"), n_f1, rc_f2, seen_f2, said_f2[0], said_f2[1][:120], olds_f2, flag_f2, st_f2,
           {k: note_f2.get(k) for k in ("result", "tries", "first")}, len(todo_f2), rc_f3, st_f3, same_f3, flag_f3, dec_f))
    RI.write_json(cl / "t_told_run.json", {"python": "C:/a/python.exe"})
    check("a session that goes on is told the interpreter of this run again when the record of its last turn does not show it (another "
          "environment, or a record from before the records kept it); a first prompt and an unchanged interpreter get nothing",
          RI.python_again("go on", True, None, "C:/a/python.exe") == RI.PYTHON_AGAIN + "go on"
          and RI.python_again("go on", True, "C:/b/python.exe", "C:/a/python.exe") == RI.PYTHON_AGAIN + "go on"
          and RI.python_again("go on", True, "C:/a/python.exe", "C:/a/python.exe") == "go on" and RI.python_again("start", False, None, "C:/a/python.exe") == "start"
          and RI.told_python(cl, "t_told") == "C:/a/python.exe" and RI.told_python(cl, "no_such_turn") is None
          and "{PYTHON}" in RI.PYTHON_AGAIN and "{PYTHON}" not in RI.claude_prompt(RI.PYTHON_AGAIN) and Path(CX.python_exe(RI.AGENT_ENV)).name in RI.claude_prompt(RI.PYTHON_AGAIN),
          RI.claude_prompt(RI.PYTHON_AGAIN))
    (cl / "t_told_run.json").unlink()
    FLOW.module_run = run_no
    (mdir_t / "gpt" / "result" / "DONE").unlink()
    RI.write_json(mdir_t / "gpt" / "logs" / "CONTAMINATED.json", {"tag": "prep1"})
    FLOW.module_run, n_runs = run_t, len(RUNS_T)
    olds0 = {x.name for x in (mdir_t / "_old").iterdir()} if (mdir_t / "_old").is_dir() else set()
    st_c = FLOW.module_state(mdir_t, "gpt")
    rc_ro, last_ro, _ = flow_t(projt, "sim", "M01", "--restart")
    olds1 = {x.name for x in (mdir_t / "_old").iterdir()} - olds0
    kept_ro = [(mdir_t / "_old" / o / "logs" / "CONTAMINATED.json").is_file() for o in olds1]
    st_ro, run_ro = FLOW.module_state(mdir_t, "gpt"), RUNS_T[n_runs:]
    (mdir_t / "gpt" / "logs").mkdir(parents=True, exist_ok=True)
    RI.write_json(mdir_t / "gpt" / "logs" / "CONTAMINATED.json", {"tag": "round0"})
    rc_rc, last_rc, _ = flow_t(projt, "cad", "M01", "--restart")
    olds2 = {x.name for x in (mdir_t / "_old").iterdir()} - olds0 - olds1
    drawn = next((proj / "modules").glob("M01_*"))
    was_rd = (FLOW.module_state(drawn, "gpt"), sorted(x.name for x in drawn.iterdir()))
    rc_rd, last_rd, _ = flow(proj, "sim", "M01", "--restart")
    now_rd = (FLOW.module_state(drawn, "gpt"), sorted(x.name for x in drawn.iterdir()))
    check("sim M01 --restart on a module whose CAD is given: what was made moves to _old (the stopped session with it), the gate before stage 3 is made "
          "anew and the module runs as a first start does; cad M01 --restart hands the same module to that step; a module whose CAD stage 2 makes is "
          "left as it is and the command fails",
          st_c == "contaminated" and rc_ro == 0 and len(olds1) == 1 and kept_ro == [True] and st_ro == "new" and run_ro == [["--photo-revise", "no"]]
          and (mdir_t / "gpt" / "work" / "cad_gate.json").is_file()
          and rc_rc == 0 and len(olds2) == 1 and RUNS_T[-1] == ["--photo-revise", "no"] and len(RUNS_T) == n_runs + 2
          and rc_rd == 1 and not FLOW.given_cad(drawn) and now_rd == was_rd,
          (st_c, rc_ro, olds1, kept_ro, st_ro, run_ro, rc_rc, olds2, RUNS_T[n_runs:], rc_rd, was_rd, now_rd))
finally:
    FLOW.gate_check, FLOW.module_run = real_gate, real_mr
projc = TMP / "compare"
for sub in ("concept", "system/isaac/results", "input/video", "input/files"):
    (projc / sub).mkdir(parents=True)
RI.write_json(projc / "concept" / "design.json", PLAN_T)
RI.write_json(projc / "system" / "workflow.json", {"steps": [{"n": 1, "operation": "O01", "start_s": 0.0, "seconds": 4.0, "state": "shown"},
                                                            {"n": 2, "operation": "O02", "start_s": 4.0, "seconds": 2.0, "state": "missing"}]})
(projc / "system" / "isaac" / "results" / "system.mp4").write_bytes(b"sim")
(projc / "input" / "files" / "device.mp4").write_bytes(b"real")
(projc / "input" / "workflow.md").write_text("The lid opens. (video 3-6 s)\n", encoding="utf-8")
RI.write_json(projc / "input" / "video" / "frames.json", {"schema": "cadtwin.video.v1", "video": "device.mp4", "frames": [{"file": "frames/f_0001.jpg", "t_s": 0.0}]})
ANSWER_T = '{"operations": [{"id": "O01", "verdict": "yes", "reason": "the lid swings up and back"}, {"id": "O02", "verdict": "no", "reason": "nothing moves"}]}'
VIDEO.PATHS.CFG["ffmpeg"], VIDEO.run, real_ask = TMP / "ffmpeg.exe", fake_ffmpeg, CMP.ask
CMP.ask = lambda p, model, prompt, rec: (ANSWER_T, 0.21, None)
SEEKS = []


def seeking_ffmpeg(cmd, timeout=0):
    cmd = [str(x) for x in cmd]
    if "-ss" in cmd and cmd[cmd.index("-i") + 1].endswith(("system.mp4", "workflow.mp4")):
        SEEKS.append(float(cmd[cmd.index("-ss") + 1]))
    return fake_ffmpeg(cmd, timeout)


VIDEO.run = seeking_ffmpeg
try:
    c1 = CMP.run(projc, "abc123def456", "gpt", lambda *a: None)
    seek1 = SEEKS[:]
    RI.write_json(projc / "system" / "isaac" / "results" / "system_timeline.json", {"rest": 1.0, "t": [0.0]})
    lead_t = CMP.lead_s(projc / "system" / "isaac")
    RI.write_json(projc / "system" / "isaac" / "results" / "motion_report.json", {"entries": {"M01__module": {}, "system": {"transfer": {"rest_s": 1.5}}}})
    del SEEKS[:]
    c1b = CMP.run(projc, "abc123def456", "gpt", lambda *a: None)
    seek2 = SEEKS[:]
    RI.write_json(projc / "system" / "isaac" / "results" / "system_timeline.json", {"rest": 1.0, "t": [0.0], "skipped": [[1.0, 1.8]]})
    (projc / "system" / "isaac" / "workflow.mp4").write_bytes(b"sim")
    del SEEKS[:]
    CMP.run(projc, "abc123def456", "gpt", lambda *a: None)
    seek3 = SEEKS[:]
    (projc / "system" / "isaac" / "workflow.mp4").unlink()
    for name in ("system_timeline.json", "motion_report.json"):
        (projc / "system" / "isaac" / "results" / name).unlink()
    CMP.ask = real_ask
    c2 = CMP.run(projc, "abc123def456", "gpt", lambda *a: None)
finally:
    CMP.ask, VIDEO.run, VIDEO.PATHS.CFG["ffmpeg"] = real_ask, real_run_v, None
check("the comparison reads the simulation video later by the rest the runner records before the plan begins (its report for an entry with an arm, else its "
      "frame record); the seconds it names stay those of the plan; without either the video is read at the plan's seconds",
      seek1[:3] == [0.6, 2.0, 3.4] and c1["sim_lead_s"] == 0.0 and lead_t == 1.0 and seek2[:3] == [2.1, 3.5, 4.9] and c1b["sim_lead_s"] == 1.5
      and c1b["operations"][0]["sim_t_s"] == [0.6, 2.0, 3.4], (seek1, lead_t, seek2, c1b.get("sim_lead_s")))
check("the stretches the run skipped are left out of the seconds read from its video, also from the copy the viewer shows", seek3[:3] == [2.1, 2.7, 4.1], seek3)
projn = TMP / "compare_none"
shutil.copytree(projc, projn, ignore=shutil.ignore_patterns("input"))
c3 = CMP.run(projn, "abc123def456", "gpt", lambda *a: None)
(projn / "system" / "isaac" / "compare").mkdir(exist_ok=True)
(projn / "system" / "isaac" / "compare" / "O01.jpg").write_bytes(b"sheet")
c3b = CMP.run(projn, "0123456789ab", "gpt", lambda *a: None)
check("compare: the comparison of another system's run goes to system/_isaac_old, not away; only the system's own is made anew",
      RI.read_json(projn / "system" / "_isaac_old" / "abc123def456" / "compare.json")["of"] == {"system": "abc123def456"}
      and (projn / "system" / "_isaac_old" / "abc123def456" / "compare" / "O01.jpg").read_bytes() == b"sheet"
      and RI.read_json(projn / "system" / "isaac" / "compare.json")["of"] == {"system": "0123456789ab"} and c3b["of"] == {"system": "0123456789ab"},
      [x.name for x in (projn / "system").iterdir()])
o1, o2 = c1["operations"]
check("the comparison after an Isaac run: one sheet per operation (the simulation at three moments of its row over the real video at the seconds of the plan's "
      "evidence), one review session for the batch with its verdict and reason per operation, the counts and the cost; without an answer every operation is "
      "cannot_tell; without a video and a description it is not applicable",
      c1["applicable"] and c1["of"] == {"system": "abc123def456"} and c1["sources"] == ["video", "description"] and c1["sim_video"] == "system/isaac/results/system.mp4"
      and c1["real_video"] == "input/files/device.mp4" and o1["id"] == "O01" and o1["sim_t_s"] == [0.6, 2.0, 3.4] and o1["real_t_s"] == [3.0, 4.5, 6.0]
      and o1["sheet"] == "system/isaac/compare/O01.jpg" and (projc / o1["sheet"]).is_file() and o1["evidence"] == ["The lid opens."]
      and (o1["verdict"], o1["reason"]) == ("yes", "the lid swings up and back") and (o2["verdict"], o2["real_t_s"], o2["evidence"]) == ("no", [], [])
      and c1["counts"] == {"yes": 1, "no": 1, "cannot_tell": 0} and c1["cost_usd"] == 0.21 and c1["records"] == ["system/isaac/compare/review_1.json"]
      and CMP.summary(c1) == "1 yes, 1 no, 0 cannot tell, of 2 operations" and RI.read_json(projc / "system" / "isaac" / "compare.json")["counts"] == c2["counts"]
      and c2["counts"] == {"yes": 0, "no": 0, "cannot_tell": 2} and "review off" in c2["operations"][0]["reason"]
      and c3["applicable"] is False and "no video and no description" in c3["note"] and CMP.summary(c3).startswith("not compared: the project has no video"),
      (c1.get("note"), [(o["id"], o["verdict"], o["sim_t_s"], o["real_t_s"]) for o in c1["operations"]], c2.get("counts"), c3.get("note")))

PI2, GB, MESH = 2 * math.pi, "xarm_gripper_base_link", "urdf/xarm_description/meshes"
ARM6 = [([0, 0, 0.267], 0, -PI2, PI2, 163.2), ([0, 0, 0], -1.5708, -2.059, 2.0944, 163.2), ([0.0535, -0.2845, 0], 0, -3.927, 0.19198, 81.6),
        ([0.0775, 0.3425, 0], -1.5708, -PI2, PI2, 81.6), ([0, 0, 0], 1.5708, -1.69297, math.pi, 30.6), ([0.076, 0.097, 0], -1.5708, -PI2, PI2, 30.6)]
GRIP6 = [("drive_joint", GB, "left_outer_knuckle", [0, 0.035, 0.059098], 1), ("left_finger_joint", "left_outer_knuckle", "left_finger", [0, 0.035465, 0.042039], -1),
         ("left_inner_knuckle_joint", GB, "left_inner_knuckle", [0, 0.02, 0.074098], 1), ("right_outer_knuckle_joint", GB, "right_outer_knuckle", [0, -0.035, 0.059098], -1),
         ("right_finger_joint", "right_outer_knuckle", "right_finger", [0, -0.035465, 0.042039], 1),
         ("right_inner_knuckle_joint", GB, "right_inner_knuckle", [0, -0.02, 0.074098], -1)]
USD_AT = {"link1": [0, 0, 0.267], "link2": [0, 0, 0.267], "link3": [0.0535, 0, 0.5515], "link4": [0.131, 0, 0.209], "link5": [0.131, 0, 0.209],
          "link6": [0.207, 0, 0.112], GB: [0.207, 0, 0.112], "left_outer_knuckle": [0.207, -0.035, 0.0529], "left_finger": [0.207, -0.07046, 0.01086],
          "left_inner_knuckle": [0.207, -0.02, 0.0379], "right_inner_knuckle": [0.207, 0.02, 0.0379], "right_outer_knuckle": [0.207, 0.035, 0.0529],
          "right_finger": [0.207, 0.07046, 0.01086], "tcp": [0.207, 0, -0.06]}
USD_JOINTS = [([0, 0, 0.2669999897480011], 0), ([0, 0, 0], -1), ([0.05350000038743019, -0.28450000286102295, 0], 0),
              ([0.07750000059604645, 0.3425000011920929, 0], -1), ([0, 0, 0], 1), ([0.07599999755620956, 0.09700000286102295, 0], -1)]


def kin6():
    links = ["link_base", *(f"link{i}" for i in range(1, 7))]

    def mesh(path):
        return {"file": f"{MESH}/{path}.stl", "xyz": [0, 0, 0], "rpy": [0, 0, 0], "scale": [1, 1, 1]}

    arm = [{"name": f"joint{i + 1}", "type": "revolute", "parent": links[i], "child": links[i + 1], "xyz": xyz, "rpy": [roll, 0, 0], "axis": [0, 0, 1],
            "lower": lo, "upper": hi, "velocity": 3.14, "effort": effort} for i, (xyz, roll, lo, hi, effort) in enumerate(ARM6)]
    eef = {"name": "joint_eef", "type": "fixed", "parent": "link6", "child": "link_eef", "xyz": [0, 0, 0], "rpy": [0, 0, 0],
           "axis": None, "lower": None, "upper": None, "velocity": None, "effort": None}
    grip = [{"name": n, "type": "revolute", "parent": p, "child": c, "xyz": xyz, "rpy": [0, 0, 0], "axis": [x, 0, 0], "lower": 0, "upper": 0.85,
             "velocity": 2, "effort": 50, **({"mimic": {"joint": "drive_joint", "multiplier": 1, "offset": 0}} if i else {})}
            for i, (n, p, c, xyz, x) in enumerate(GRIP6)]
    return {"base": "link_base", "flange": "link_eef", "joints": [*arm, eef], "meshes": {n: mesh(f"xarm6/visual/{n}") for n in links},
            "tool": {"name": "xArm Gripper", "mount": {"parent": "link_eef", "child": GB, "xyz": [0, 0, 0], "rpy": [0, 0, 0]}, "joints": grip,
                     "meshes": {c: mesh(f"gripper/xarm/{'base_link' if c == GB else c}") for c in [GB, *(g[2] for g in GRIP6)]},
                     "drive": "drive_joint", "open": 0.0, "closed": 0.85, "tcp": {"parent": GB, "xyz": [0, 0, 0.172], "rpy": [0, 0, 0]},
                     "opening_mm": {"at_open": 88.9, "at_closed": 1.6}}}


def usd_fk(q):
    T, out, quarter = np.eye(4), {}, 2 * math.atan2(0.7071080803871155, 0.7071055173873901)
    for i, ((pos, sign), v) in enumerate(zip(USD_JOINTS, q, strict=True), 1):
        c, s, cq, sq = math.cos(sign * quarter), math.sin(sign * quarter), math.cos(v), math.sin(v)
        T = T @ [[1, 0, 0, pos[0]], [0, c, -s, pos[1]], [0, s, c, pos[2]], [0, 0, 0, 1]] @ np.array([[cq, -sq, 0, 0], [sq, cq, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]])
        out[f"link{i}"] = T
    return {**out, "tcp": T @ [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0.172], [0, 0, 0, 1]]}


ROBOT6 = {"id": "ufactory_xarm6", "kinematics": {**kin6(), "home": [0.0, -math.pi / 4, -math.pi / 4, 0.0, math.pi / 2, 0.0]}}
arm6 = ARM.load(ROBOT6)
z6, g6 = ARM.fk(arm6, [0] * 6), ARM.fk(arm6, [0] * 6, 0.5)
d0 = max(float(np.linalg.norm(np.array(z6[k])[:3, 3] - v)) for k, v in USD_AT.items()) * 1000
d1 = [np.abs(np.array(ARM.fk(arm6, q)[k]) - v) for q in ([0.3, -0.5, -0.9, 0.7, 1.1, -0.4], [-2.0, 0.8, -2.2, -1.3, -0.9, 2.5]) for k, v in usd_fk(q).items()]
dp, dr = max(float(d[:3, 3].max()) for d in d1) * 1000, max(float(d[:3, :3].max()) for d in d1)
fy, fz = 0.035 + 0.035465 * math.cos(0.5) - 0.042039 * math.sin(0.5), 0.059098 + 0.035465 * math.sin(0.5) + 0.042039 * math.cos(0.5)
df = max(float(np.abs(np.linalg.inv(g6[GB]) @ g6[f"{side}_finger"] - [[1, 0, 0, 0], [0, 1, 0, y], [0, 0, 1, fz], [0, 0, 0, 1]]).max())
         for side, y in (("left", fy), ("right", -fy)))
check("arm: no kinematics, no arm; at the zero pose every link is where the Isaac asset has it (0.02 mm), at two other poses where the asset's "
      "joint frames put it (0.01 mm), and the fingers follow the drive joint and stay parallel",
      ARM.load({"id": "r1"}) is None and arm6["names"] == [f"joint{i}" for i in range(1, 7)] and set(z6) == {"link_base", "link_eef", *USD_AT}
      and np.allclose(z6["tcp"], [[1, 0, 0, 0.207], [0, -1, 0, 0], [0, 0, -1, -0.06], [0, 0, 0, 1]], atol=1e-5)
      and d0 < 0.02 and dp < 0.01 and dr < 1e-5 and df < 1e-12, {"zero_mm": d0, "poses_mm": dp, "poses_rotation": dr, "fingers": df})
rng6, lo6, hi6, e6 = np.random.default_rng(6), arm6["lower"], arm6["upper"], []
for _ in range(25):
    r, a, z, turn = rng6.uniform([0.25, -math.pi, 0.05, -math.pi], [0.55, math.pi, 0.30, math.pi])
    T = np.array([[math.cos(turn), math.sin(turn), 0, r * math.cos(a)], [math.sin(turn), -math.cos(turn), 0, r * math.sin(a)], [0, 0, -1, z], [0, 0, 0, 1]])
    q = ARM.ik(arm6, T, [a, *arm6["home"][1:]])
    G = np.array(ARM.fk(arm6, q)["tcp"])
    back = ARM.ik(arm6, G, np.clip(q + rng6.uniform(-0.3, 0.3, 6), lo6, hi6))
    e6.append([float(np.linalg.norm(G[:3, 3] - T[:3, 3])) * 1000, math.degrees(math.acos(min(1.0, (np.trace(G[:3, :3].T @ T[:3, :3]) - 1) / 2))),
               float(np.abs(np.subtract(back, q)).max()), float(max((lo6 - q).max(), (q - hi6).max()))])
e6 = np.array(e6).max(axis=0).tolist()
over6 = ARM.ik(arm6, ARM.fk(arm6, [0, 0.3, 0.25, 0, -0.55, 0])["tcp"], [0, 0.3, 0.19, 0, -0.55, 0])
one = ARM.load({"id": "one", "kinematics": {"base": "b", "flange": "tip", "joints": [
    {"name": "j", "type": "revolute", "parent": "b", "child": "l", "xyz": [0, 0, 0.1], "rpy": [0, 0, 0], "axis": [0, 0, 1], "lower": -3, "upper": 3},
    {"name": "f", "type": "fixed", "parent": "l", "child": "tip", "xyz": [0.3, 0, 0], "rpy": [0, 0, 0]}]}})


def missed(mm, deg):
    T, c, s = np.array(ARM.fk(one, [0.5])["tcp"]), math.cos(math.radians(deg)), math.sin(math.radians(deg))
    T[:3, 3] += T[:3, 0] * mm / 1000
    T[:3, :3] = T[:3, :3] @ [[1, 0, 0], [0, c, -s], [0, s, c]]
    return ARM.ik(one, T, [0.0]) is None


check("arm: ik puts the TCP on 25 random poses with the gripper pointing down (0.001 mm, 0.001 deg, within the limits), and ik of fk from a "
      "seed up to 0.3 rad away gives the same joint values back; no joint passes a limit; a pose missed by more than 0.5 mm or 0.5 deg gives none",
      e6[0] < 1e-3 and e6[1] < 1e-3 and e6[2] < 1e-6 and e6[3] <= 0 and (over6 is None or (over6 <= hi6).all())
      and ARM.ik(arm6, [[1, 0, 0, 1.2], [0, -1, 0, 0], [0, 0, -1, 0.1], [0, 0, 0, 1]], arm6["home"]) is None
      and [missed(0, 0), missed(0.4, 0), missed(0.6, 0), missed(0, 0.4), missed(0, 0.6)] == [False, False, True, False, True]
      and one["home"] == [0.0] and list(ARM.fk(one, [0.5])) == ["b", "l", "tip", "tcp"], (e6, over6))
B6 = np.array([[0.0, 1.0, 0.0, 0.6], [-1.0, 0.0, 0.0, 0.4], [0.0, 0.0, 1.0, 0.012], [0.0, 0.0, 0.0, 1.0]])
VIAL = {"shape": "cylinder", "size_m": [0.028, 0.061]}
M6 = [{"item": "I01.1", **VIAL, "from": [0.30, 0.45, 0.03], "to": [0.25, 0.30, 0.09]},
      {"item": "I01.2", **VIAL, "from": [0.95, 0.40, 0.02], "to": [0.90, 0.25, 0.05]}]


def carried(p, moves, grasps=(0.046, 0.046)):
    F, out = np.array(p["frames"]), []
    for m, grasp in zip(moves, grasps, strict=True):
        h, mv = (next((x for x in p[k] if x["item"] == m["item"]), None) for k in ("holds", "moves"))
        if not h or not mv:
            continue
        a, b = np.array(m["from"]), np.array(m["to"])
        i0, i1 = (int(np.argmin(np.abs(F[:, 0] - t))) for t in (h["t0"], h["t1"]))
        held = [B6 @ ARM.fk(arm6, r[1:7], r[7])["tcp"] for r in F[i0:i1 + 1]]
        across = [T[:3, 3] for T in held if min(np.linalg.norm(T[:2, 3] - a[:2]), np.linalg.norm(T[:2, 3] - b[:2])) > 0.001]
        out.append({"grasp": float(np.linalg.norm(held[0][:3, 3] - a - [0, 0, grasp])) * 1000, "over_to": float(held[-1][2, 3] - grasp - b[2]) * 1000,
                    "beside_to": float(np.linalg.norm(held[-1][:2, 3] - b[:2])) * 1000, "tilt": float(max(1 + T[2, 2] for T in held)),
                    "under_clear": float(max(mv["clear_z"] - x[2] for x in across)) * 1000, "rows_across": len(across),
                    "from_base": min(float(np.linalg.norm(x[:2] - B6[:2, 3])) for x in across), "fingers_along_x": float(abs(held[0][0, 1])),
                    "grip": [float(F[i, 7]) for i in (i0 - 16, i0 - 8, i0, i1, i1 + 8, i1 + 16)],
                    "grip_s": [round(float(F[j, 0] - F[i, 0]), 6) for i, j in ((i0 - 16, i0), (i0, i0 + 1), (i1, i1 + 16), (i1 + 16, i1 + 17))],
                    "arm_moved": float(np.abs(F[i0 - 16:i0 + 2, 1:7] - F[i0, 1:7]).max() + np.abs(F[i1:i1 + 18, 1:7] - F[i1, 1:7]).max()),
                    "times": [mv["t_start"], h["t0"], h["t1"], mv["t_end"]]})
    return out


def carried_well(c, width=0.028):
    g0, g1 = ARM.grip_value(arm6, width + 0.02), ARM.grip_value(arm6, width)
    return (c["grasp"] < 1 and 0 < c["over_to"] < 1.5 and c["beside_to"] < 1 and c["tilt"] < 1e-9 and c["under_clear"] < 0.01
            and c["rows_across"] > 5 and c["times"] == sorted(c["times"]) and c["grip_s"] == [0.8, 0.3, 0.8, 0.3] and c["arm_moved"] == 0
            and c["grip"] == [round(g, 6) for g in (g0, (g0 + g1) / 2, g1, g1, (g0 + g1) / 2, g0)])


p6 = ARM.plan(arm6, B6, M6)
F6, c6 = np.array(p6["frames"]), carried(p6, M6)
dt6, dq6 = np.diff(F6[:, 0]), np.abs(np.diff(F6[:, 1:], axis=0))
check("arm plan: two moves from home and back to home; no joint leaves its limits or turns faster than 60 deg/s between two rows, and rows "
      "are at most 0.1 s apart while something moves",
      p6["problems"] == [] and p6["joints"] == [*arm6["names"], "drive_joint"] and [m["item"] for m in p6["moves"]] == ["I01.1", "I01.2"]
      and F6[0, 0] == 0 and (dt6 > 0).all() and p6["seconds"] == F6[-1, 0] and (F6[:, 1:7] >= lo6 - 1e-6).all() and (F6[:, 1:7] <= hi6 + 1e-6).all()
      and (dq6[:, :6] / dt6[:, None]).max() <= math.radians(60) and dt6[dq6.max(axis=1) > 0].max() < 0.1 + 1e-9 and 0 <= F6[:, 7].min() <= F6[:, 7].max() <= 0.85
      and np.allclose(F6[0, 1:], [*arm6["home"], 0.0], atol=1e-6) and (F6[-1, 1:] == F6[0, 1:]).all(),
      (p6["problems"], math.degrees((dq6[:, :6] / dt6[:, None]).max()), dt6.max(), F6[0].tolist(), F6[-1].tolist()))
check("arm plan: the gripper closes from 20 mm wider than the item in 0.8 s with the arm still and rests 0.3 s; then the TCP is at the grasp "
      "point (15 mm under the item's top); the item's bottom is 1 mm over its target when the gripper starts to open; in between the tool "
      "points down and is never under the clear height on the way across",
      len(c6) == 2 and all(carried_well(c) for c in c6) and [m["clear_z"] for m in p6["moves"]] == [0.271, 0.231]
      and all(m["path"] == "straight" and m["turn_deg"] % 30 == 0 for m in p6["moves"]) and [h["link"] for h in p6["holds"]] == [GB, GB]
      and p6["holds"][1]["pose"] == [[1.0, 0.0, 0.0, 0.9], [0.0, 1.0, 0.0, 0.25], [0.0, 0.0, 1.0, 0.05], [0.0, 0.0, 0.0, 1.0]]
      and abs(ARM.grip_value(arm6, 0.0889)) < 1e-9 and ARM.grip_value(arm6, 0.2) == 0 and ARM.grip_value(arm6, 0.0) == 0.85, (c6, p6["moves"]))
M7 = [{"item": "I01.3", **VIAL, "from": [1.6, 0.4, 0.02], "to": [0.90, 0.25, 0.05]}, M6[0],
      {"item": "I01.4", **VIAL, "from": [1.26, 0.40, 0.10], "to": [1.05, 0.55, 0.02]}]
p7 = ARM.plan(arm6, B6, M7)
n7 = sum(r[0] <= p6["moves"][0]["t_end"] for r in p6["frames"])
z7 = (p7["moves"] or [{"clear_z": 0}])[-1]["clear_z"]
check("arm plan: a move out of reach is named in problems and left out, the others are planned as before; a clear height out of reach is "
      "lowered in steps of 10 mm",
      p7["problems"] == ["I01.3: the pick is out of reach at grasp height"] and [m["item"] for m in p7["moves"]] == ["I01.1", "I01.4"]
      and [h["item"] for h in p7["holds"]] == ["I01.1", "I01.4"] and p7["frames"][:n7] == p6["frames"][:n7] and p7["frames"][-1][1:] == p7["frames"][0][1:]
      and 0.186 <= z7 < 0.281 and abs((0.281 - z7) * 100 - round((0.281 - z7) * 100)) < 1e-6 and all(carried_well(c) for c in carried(p7, M7[1:])),
      (p7["problems"], p7["moves"], n7))
M8 = [{"item": "I01.1", **VIAL, "from": [0.25, 0.30, 0.09], "to": [0.95, 0.40, 0.02]},
      {"item": "I02.1", "shape": "box", "size_m": [0.04, 0.06, 0.05], "from": [0.90, 0.25, 0.05], "to": [0.30, 0.45, 0.03]}]
p8 = ARM.plan(arm6, B6, M8)
c8 = carried(p8, M8, (0.046, 0.035))
check("arm plan: a way across that would pass the arm's base goes around it at the clear height; a box is gripped across its smaller side",
      p8["problems"] == [] and [m["path"] for m in p8["moves"]] == ["around the base"] * 2 and p8["moves"][1]["turn_deg"] in (90, 270)
      and carried_well(c8[0]) and carried_well(c8[1], 0.04) and min(c["from_base"] for c in c8) > 0.29 and c8[1]["fingers_along_x"] > 0.999,
      (c8, p8["moves"], p8["problems"]))
turn6 = ARM.plan(arm6, B6, M6[:1])["moves"][0]["turn_deg"]
p9 = ARM.plan(arm6, B6, M6[:1], hits=lambda P, bottom, m: "M09 wall" if round(math.degrees(math.atan2(P["tcp"][1, 0], P["tcp"][0, 0]))) % 360 == turn6 else None)
wide6 = lambda free: ARM.grip_value(arm6, min(M6[0]["size_m"][:-1]) + free)  # noqa: E731
tight6 = ARM.plan(arm6, B6, M6[:1], hits=lambda P, item, m: "M09 wall" if m.get("spare_m") is None and P["tcp"][2, 3] < 0.1 else None)
check("arm: where the open fingers have no room, they open less far, and only there",
      "meets" not in tight6["moves"][0] and abs(tight6["frames"][-1][-1] - arm6["open"]) < 1e-6
      and any(abs(r[-1] - wide6(0.01)) < 1e-5 for r in tight6["frames"]) and not any(abs(r[-1] - wide6(0.02)) < 1e-5 for r in tight6["frames"][:20])
      and any(abs(r[-1] - wide6(0.02)) < 1e-5 for r in p6["frames"]) and p9["moves"][0].get("meets") is None, tight6["moves"])
p10 = ARM.plan(arm6, B6, M6[:1], clear_z=0.2, hits=lambda P, item, m: "M09 wall" if item is not None and item[2, 3] < 0.05 else None)
check("arm plan: with a collision test a turn of the gripper that meets something is not taken; when every way does, the move is still "
      "planned and carries what it meets, so that it can be shown",
      p9["problems"] == [] and p9["moves"][0]["turn_deg"] != turn6 and "meets" not in p9["moves"][0]
      and p10["problems"] == [] and p10["moves"][0]["meets"] == "M09 wall" and p10["moves"][0]["clear_z"] == 0.2
      and p10["moves"][0]["meets_all"] == [["M09 wall", "on the way down to the item"]]
      and ARM.met_words(p10["moves"][0]).endswith("on every way that was tried: M09 wall on the way down to the item") and p10["not_checked"] == ["the arm against itself"]
      and [h["item"] for h in p10["holds"]] == ["I01.1"] and len(p10["frames"]) > 10, (turn6, p9["moves"], p10["moves"], p10["problems"]))
M11 = [{"item": "I01.1", **VIAL, "from": [0.30, 0.40, 0.03], "to": [0.60, 0.72, 0.05]}]
p11 = ARM.plan(arm6, B6, M11, hits=lambda P, item, m: "M09 wall" if item is not None and item[2, 3] > 0.1
               and math.hypot(item[0, 3] - 0.45, item[1, 3] - 0.56) < 0.045 else None)
check("arm plan: a straight way across that meets something gives way to the way around the base",
      ARM.plan(arm6, B6, M11)["moves"][0]["path"] == "straight" and p11["problems"] == []
      and p11["moves"][0]["path"] == "around the base" and "meets" not in p11["moves"][0], p11["moves"])
post6 = lambda P, item, m, wedges=((-150, -120),): "M09 post" if item is None and any(  # noqa: E731
    lo < math.degrees(math.atan2(P["tcp"][1, 3] - 0.4, P["tcp"][0, 3] - 0.6)) < hi for lo, hi in wedges) else None
p12, p13 = ARM.plan(arm6, B6, M11, hits=post6), ARM.plan(arm6, B6, M11, hits=lambda P, item, m: post6(P, item, m, ((-150, -120), (30, 60))))
check("arm plan: when the straight way to the item and the folded one meet something, the empty arm comes round the other way and the rest "
      "of the move keeps that turn of its first joint; when that way meets something too, the move says what every way met",
      p12["problems"] == [] and p12["moves"][0].get("approach") == "folded, the other way round" and "meets" not in p12["moves"][0]
      and "approach" not in ARM.plan(arm6, B6, M11, hits=lambda P, item, m: None)["moves"][0]
      and max(abs(r[1]) for r in p12["frames"]) > math.pi and all(arm6["lower"][0] <= r[1] <= arm6["upper"][0] for r in p12["frames"])
      and p12["frames"][-1][1:] == p12["frames"][0][1:]
      and p13["moves"][0]["meets"] == "M09 post" and p13["moves"][0]["meets_at"] == "on the way to the item"
      and p13["moves"][0]["meets_all"] == [["M09 post", f"on the way to the item ({w})"] for w in ("straight", "folded", "folded, the other way round")],
      (p12["moves"], p13["moves"]))
at6 = lambda T: (math.degrees(math.atan2(T[1, 3] - 0.4, T[0, 3] - 0.6)), T[2, 3])  # noqa: E731
p14 = ARM.plan(arm6, B6, [{"item": "I01.1", **VIAL, "from": [0.294, 0.657, 0.03], "to": [0.946, 0.2, 0.05]}], clear_z=0.5,
               hits=lambda P, item, m: "M09 wall" if item is None and 90 < at6(P["tcp"])[0] < 130 and at6(P["tcp"])[1] < 0.46 else None)
F14 = np.array(p14["frames"])
b14 = [at6(B6 @ np.asarray(ARM.fk(arm6, r[1:7], r[7])["tcp"])) for r in F14[F14[:, 0] > p14["holds"][0]["t1"]]]
check("arm plan: a carry round the base can leave the first joint more than half a turn from home; when the straight and the folded way home "
      "then meet something lower than the carry, the empty arm keeps its height back round the base, over it, and comes down at home",
      p14["problems"] == [] and p14["moves"][0]["path"] == "around the base" and "meets" not in p14["moves"][0]
      and F14[:, 1].min() < -math.pi and p14["frames"][-1][1:] == p14["frames"][0][1:]
      and min([z for a, z in b14 if 90 < a < 130], default=0) > 0.46
      and (np.abs(np.diff(F14[:, 1:7], axis=0)) / np.diff(F14[:, 0])[:, None]).max() <= math.radians(60) + 1e-6,
      (p14["moves"], F14[:, 1].min(), [z for a, z in b14 if 90 < a < 130][:3]))
up = ARM.load(ARM.robot_of(TOOL.parent / "robots", {"robot": "mitsubishi_rv_2fr"}))
MU = {"item": "I01.1", **VIAL, "from": [0.25, 0.075, 0.03], "to": [0.25, -0.075, 0.03]}
at_u = [ARM._down(np.eye(4), np.array(MU["from"]) + [0, 0, ARM.grasp_height(MU)], t) for t in range(0, 360, 30)]
su, pu = ARM._sides(up, np.eye(4), MU["from"]), ARM.plan(up, np.eye(4), [MU])
check("arm plan: a home pose that stands upright has no side of its own: where the arm does not reach the item from the home pose turned "
      "toward it, it starts from the same half a turn on; an arm that reaches from the first starts from it as before",
      su[0] == ARM._toward(up, np.eye(4), MU["from"]) and abs(abs(su[1][0] - su[0][0]) - math.pi) < 1e-9 and su[1][1:] == su[0][1:]
      and [any(ARM.ik(up, T, q) for T in at_u) for q in su] == [False, True] and ARM._seed(up, np.eye(4), MU["from"], at_u) == su[1]
      and pu["problems"] == [] and len(pu["moves"]) == 1
      and ARM._seed(arm6, np.linalg.inv(B6), M6[0]["from"], [ARM._down(np.linalg.inv(B6), np.array(M6[0]["from"]) + [0, 0, ARM.grasp_height(M6[0])], t)
                                                             for t in range(0, 360, 30)]) == ARM._toward(arm6, np.linalg.inv(B6), M6[0]["from"]),
      (pu["problems"], su))
far = ARM.load(ARM.robot_of(TOOL.parent / "robots", {"robot": "mitsubishi_rv_4fr", "gripper": "schunk_egk_40"}))
MF = {"item": "I01.1", **VIAL, "from": [0.2572, 0.0772, 0.03], "to": [0.2572, -0.0772, 0.03]}
far_p = {**far, "pad": ARM.top_pad(far, ARM.grasp_height(MF), {})}
at_f = [ARM._down(np.eye(4), np.array(MF["from"]) + [0, 0, ARM.grasp_height(MF)], t, False, far_p["pad"]) for t in range(0, 360, 30)]
sf, qf, pf = ARM._sides(far_p, np.eye(4), MF["from"]), ARM._seed(far_p, np.eye(4), MF["from"], at_f), ARM.plan(far, np.eye(4), [MF])
check("arm plan: where the usual tries reach the item from neither side, the arm starts from the pose that twice the tries find for it, and "
      "the move is planned; a place nothing reaches is still out of reach",
      [any(ARM.ik(far_p, T, q) for T in at_f) for q in sf] == [False, False] and qf is not None and qf not in sf
      and any(np.allclose(ARM.fk(far_p, qf)["tcp"], T, atol=1e-3) for T in at_f) and pf["problems"] == [] and len(pf["moves"]) == 1
      and ARM._seed(far_p, np.eye(4), [3.0, 0.0, 0.03], [ARM._down(np.eye(4), [3.0, 0.0, 0.07], t) for t in range(0, 360, 30)]) is None,
      (pf["problems"], qf))
AR = SY.add_robot()
listed = {f.parent.name: r for f in sorted((TOOL.parent / "robots").glob("*/robot.json")) for r in [RI.read_json(f)]
          if r.get("kind", "arm") == "arm" and r.get("kinematics")}
looks = {n: AR.faces_out(r) for n, r in listed.items()}
dn = listed["agile_robots_diana_7"]["kinematics"]
check("robot list: no arm's flange has its z into the arm (a gripper would hang back through the wrist); a description with no frame on the "
      "mounting face gets one from chain.face, as its last fixed joint",
      len(looks) > 200 and [n for n, v in looks.items() if v is False] == [] and sum(v is True for v in looks.values()) > 180
      and all(looks[n] is True for n in ("agile_robots_diana_7", "comau_racer7_1_4", "dobot_cr5af", "kinova_gen3_6dof", "kinova_gen3_7dof",
                                         "kinova_link_6", "dobot_cr10af", "neuromeka_indy7", "kuka_lbr_iiwa_7_r800"))
      and listed["neuromeka_indy7"]["kinematics"]["joints"][-1]["xyz"] == [0.0, 0.0, 0.06]
      and listed["kuka_lbr_iiwa_7_r800"]["kinematics"]["flange"] == "lbr_link_ee"
      and dn["flange"] == "flange_face" and dn["joints"][-1] == {"name": "flange_face_fixed", "type": "fixed", "parent": "diana7_link7",
                                                                 "child": "flange_face", "xyz": [0.0, 0.0, 0.0], "rpy": [math.pi, 0.0, 0.0]}
      and dn["tool"]["mount"]["parent"] == "flange_face"
      and AR.faces_out({**listed["agile_robots_diana_7"], "kinematics": {**dn, "flange": "diana7_link7", "joints": dn["joints"][:-1],
                                                                          "tool": None}}) is False,
      [n for n, v in looks.items() if v is False])
AR.ROBOTS = TMP / "robots_built"
(AR.ROBOTS / "two" / "urdf").mkdir(parents=True)
(AR.ROBOTS / "two" / "urdf" / "two.urdf").write_text(
    '<robot name="two"><link name="base"/><link name="a"/><link name="b"/>' + "".join(
        f'<joint name="j{n}" type="revolute"><parent link="{p}"/><child link="{c}"/><origin xyz="0 0 {z}"/><axis xyz="{ax}"/>'
        '<limit lower="-3" upper="3" velocity="1" effort="1"/></joint>' for n, p, c, z, ax in ((1, "base", "a", 0.2, "0 0 1"), (2, "a", "b", 0.3, "0 1 0")))
    + "</robot>", encoding="utf-8")
built = []
for face in (None, {"xyz": [0, 0, 0.1], "rpy": [0, 0, 0], "basis": "test"}, {"xyz": [0, 0, 0.1], "rpy": [math.pi, 0, 0], "basis": "test"}):
    RI.write_json(AR.ROBOTS / "two" / "robot.json", {"id": "two", "maker": "Maker", "model": "Two", "dof": 2, "files": {"urdf": "urdf/two.urdf"},
                                                    "tools": [], "gripper": None, **({"chain": {"face": face}} if face else {})})
    built.append((AR.build("two"), RI.read_json(AR.ROBOTS / "two" / "robot.json")["kinematics"]))
two = AR.ROBOTS / "two" / "urdf" / "two.urdf"
two.write_text(two.read_text(encoding="utf-8").replace("</robot>", '<link name="tcp"/><joint name="tcp_fixed" type="fixed"><parent link="b"/>'
                                                                   '<child link="tcp"/><origin xyz="0 0 0.05"/></joint></robot>'), encoding="utf-8")
RI.write_json(AR.ROBOTS / "two" / "robot.json", {"id": "two", "maker": "Maker", "model": "Two", "dof": 2, "files": {"urdf": "urdf/two.urdf"},
                                                "tools": [], "gripper": None})
own_tcp = (AR.build("two"), RI.read_json(AR.ROBOTS / "two" / "robot.json")["kinematics"])
check("add_robot build: chain.face puts the mounting face behind the description's last link as the flange, and a flange whose z points "
      "into the arm is said in the answer; a description's own tcp frame behind the last link is the flange, under a name the flow's tool "
      "point does not take",
      built[0][1]["flange"] == "b" and len(built[0][1]["joints"]) == 2 and "into the arm" not in built[0][0]
      and all(k["flange"] == "flange_face" and k["joints"][-1] == {"name": "flange_face_fixed", "type": "fixed", "parent": "b", "child": "flange_face",
                                                                  "xyz": [0.0, 0.0, 0.1], "rpy": [float(v) for v in rpy]}
              for (_, k), rpy in zip(built[1:], ([0, 0, 0], [math.pi, 0, 0])))
      and "into the arm" not in built[1][0] and built[2][0].endswith("the z of flange_face points into the arm: give chain.flange or chain.face")
      and own_tcp[1]["flange"] == "flange_face" and own_tcp[1]["joints"][-1] == {"name": "flange_face_fixed", "type": "fixed", "parent": "b",
                                                                                "child": "flange_face", "xyz": [0.0, 0.0, 0.05], "rpy": [0.0, 0.0, 0.0]}
      and "tcp" not in {v for j in own_tcp[1]["joints"] for v in (j["name"], j["child"])}
      and np.allclose(ARM.fk(ARM.load({"kinematics": own_tcp[1]}), [0.0, 0.0])["tcp"], [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0.55], [0, 0, 0, 1]]),
      [x[0] for x in built] + [own_tcp[0]])
x6, pa = rob / "x6", TMP / "project_arm"
for rel6 in (f"{MESH}/xarm6/visual/link_base.stl", f"{MESH}/gripper/xarm/base_link.stl", "usd/Isaac/Robots/Ufactory/xarm6/xarm6.usd"):
    (x6 / rel6).parent.mkdir(parents=True, exist_ok=True)
    (x6 / rel6).write_text("solid a\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 0.1 0 0\nvertex 0 0.1 0\nendloop\nendfacet\nendsolid a\n")
RI.write_json(x6 / "robot.json", {"id": "x6", "maker": "Maker", "model": "X6", "reach_mm": 700, "kinematics": kin6(),
                                  "files": {"usd": "Ufactory/xarm6/xarm6.usd", "usd_local": "usd"}, "tools": [{"name": "xArm Gripper", "opening_mm": [0, 84]}]})
dj = json.loads(json.dumps(DESIGN))
dj["modules"][1]["asset"] = {"robot": "x6", "at": {"x": 0.6, "y": 0.4, "z": 0.0, "yaw_deg": -90}}
dj["items"] = [{"id": "I01", "name": "vial", "title": "20 mL vial", "shape": "cylinder", "size_mm": [28, 61], "mass_g": 18, "count": 1,
                "file": "input/files/vial.step"}]
(pa / "input" / "files").mkdir(parents=True)
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder  # noqa: E402
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt  # noqa: E402
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer  # noqa: E402

wr6 = STEPControl_Writer()
wr6.Transfer(BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(100, 50, 20), gp_Dir(0, 0, 1)), 14, 61).Shape(), STEPControl_AsIs)
wr6.Write(str(pa / "input" / "files" / "vial.step"))
dj["modules"][0]["seats"] = [{"id": "S01", "name": "cup", "item": "I01", "x": 0.45, "y": 0.1, "z": 0.04, "filled": True},
                             {"id": "S02", "name": "pad", "item": "I01", "x": 0.75, "y": 0.1, "z": 0.05},
                             {"id": "S03", "name": "spare", "item": "I01", "x": 0.75, "y": 0.2, "z": 0.05},
                             {"id": "S09", "name": "far", "item": "I01", "x": 3.0, "y": 3.0, "z": 0.0}]
dj["modules"][1]["seats"] = []
dj["batch"] = {"item": "I01", "count": 1, "ends": [{"item": "I01", "seat": "S01"}]}
dj["operations"] = [
    {"id": "O01", "step": 1, "kind": "act", "text": "The lid opens.", "module": "M01", "motions": ["lid"]},
    {"id": "O02", "step": 1, "kind": "transfer", "text": "The arm sets the vial on the pad.", "item": "I01", "from": "S01", "to": "S02", "by": "M02"},
    {"id": "O03", "step": 1, "kind": "transfer", "text": "The arm sets it back into the cup.", "item": "I01", "from": "S02", "to": "S01", "by": "M02"},
    {"id": "O04", "step": 1, "kind": "act", "text": "The lid shuts.", "module": "M01", "motions": ["lid"]},
    {"id": "O05", "step": 2, "kind": "transfer", "text": "The arm takes the vial from under the shut lid.", "item": "I01", "from": "S01", "to": "S02", "by": "M02"},
    {"id": "O06", "step": 2, "kind": "transfer", "text": "The arm takes it far away.", "item": "I01", "from": "S02", "to": "S09", "by": "M02"},
    {"id": "O07", "step": 2, "kind": "transfer", "text": "The operator brings it back.", "item": "I01", "from": "S09", "to": "S01", "by": "operator"},
    {"id": "O08", "step": 2, "kind": "transfer", "text": "The arm takes one from the empty spare.", "item": "I01", "from": "S03", "to": "S01", "by": "M02"},
    {"id": "O09", "step": 2, "kind": "act", "text": "The doser shakes.", "module": "M01", "motions": ["lid"]},
    {"id": "O10", "step": 2, "kind": "act", "text": "The powder settles.", "module": "M01", "motions": []}]
dj["links"] = [{"id": "L07", "from": "M01", "to": "M02", "item": "powder", "by": "operator"}]
shutil.copytree(TMP / "package_kept", pa / "pkg")


(pa / "pkg" / "review").mkdir(exist_ok=True)
(pa / "pkg" / "review" / "review_data.js").write_text("window.CADTWIN_REVIEW = " + json.dumps({
    "bodies": [{"name": "base", "visual": box6([0.05, -0.2, 0.0], [0.25, 0.0, 0.04])}, {"name": "lid", "visual": box6([0.1, -0.15, 0.1015], [0.2, -0.05, 0.1065])}],
    "joints": [{"name": "lid", "type": "prismatic", "parent": "base", "child": "lid", "axis": [0, 1, 0], "origin": [0, 0, 0]}]}) + ";\n", encoding="utf-8")
rp6 = {**RI.read_json(pa / "pkg" / "report.json"), "joints": [{"name": "lid", "type": "prismatic", "limits": {"lower": 0.0, "upper": 0.2}, "home": 0.0}]}
RI.write_json(pa / "pkg" / "report.json", rp6)
RI.write_json(pa / "pkg" / "scene.json", {**RI.read_json(pa / "pkg" / "scene.json"), "motions": [
    {"joint": "lid", "to": 0.2, "start_s": 0.0, "operation": "O01"}, {"joint": "lid", "to": 0.0, "after": 0, "operation": "O04"}]})
keep6 = FLOW.status, FLOW.design
FLOW.status = lambda p: {"model": "gpt", "modules": [{"id": "M01", "name": "doser", "kind": "new", "folder": None, "cad": None,
                                                      "sim": {"package": "pkg", "review": "pkg/review/review.html"}},
                                                      {"id": "M02", "name": "arm", "kind": "existing", "folder": None, "cad": None, "sim": None}]}
FLOW.design = lambda p: dj
with contextlib.redirect_stdout(io.StringIO()) as out6:
    SY.run(pa)
FLOW.status, FLOW.design = keep6
sc6, wk6 = RI.read_json(pa / "system" / "scene.json"), RI.read_json(pa / "system" / "workflow.json")
as6, st6 = sc6["modules"][1]["asset"], wk6["steps"]
tx6 = (pa / as6.get("review_data", "none")).read_text(encoding="utf-8") if as6.get("review_data") else "{}"
pg6 = json.loads(tx6[tx6.index("{"):].rstrip().rstrip(";"))
ti6 = (pa / "system" / "items" / "I01_review_data.js").read_text(encoding="utf-8") if (pa / "system" / "items" / "I01_review_data.js").exists() else "{}"
it6 = {"size_mm": [0, 0, 0], "bodies": [{"visual": {"n": 0}}], **json.loads(ti6[ti6.index("{"):].rstrip().rstrip(";"))}
jo6 = {j["child"]: j for j in pg6.get("joints") or []}
check("system: the items stand on their seats, one with a STEP drawing is shown by it; the arm is there for the viewer with its links at "
      "joint values zero and its joints",
      [(i["id"], i["type"], i["seat"], [row[3] for row in i["pose"][:3]]) for i in sc6["items"]] == [("I01.1", "I01", "S01", [0.45, 0.1, 0.04])]
      and sc6["item_types"] == [{"id": "I01", "name": "vial", "title": "20 mL vial", "shape": "cylinder", "size_mm": [28, 61], "mass_g": 18,
                                 "review_data": "system/items/I01_review_data.js"}]
      and [abs(a - b) < 0.2 for a, b in zip(it6["size_mm"], [28, 28, 61], strict=True)] == [True] * 3 and it6["bodies"][0]["visual"]["n"] > 20
      and as6["tool"] == "xArm Gripper" and as6["review_data"] == "system/arm/M02_review_data.js" and tx6.startswith("window.CADTWIN_REVIEW = ")
      and [(b["name"], b["visual"]["n"]) for b in pg6["bodies"]] == [("link_base", 1), (GB, 1)] and len(jo6) == 15
      and all(abs(jo6[k]["origin"][i] - v[i]) < 2e-4 for k, v in USD_AT.items() for i in range(3))
      and [round(v, 4) for v in jo6["link2"]["axis"]] == [0.0, 1.0, 0.0] and jo6["right_finger"]["mimic"]["joint"] == "drive_joint"
      and jo6["tcp"]["type"] == "fixed", (sc6["items"], as6, list(jo6)))
fr6, ho6, ck6 = wk6["arm"]["frames"], wk6["holds"], {c["id"]: c for c in sc6["checks"]}
why6 = [ck6[s["check"]]["reason"] if s["check"] else "" for s in st6]
check("system: the rows of the batch are carried out with what the assets have: a module moves only the joints its motion sequence names for "
      "the operation, the arm carries past the bodies where they stand at that moment; a way that meets something is shown and named; "
      "what nothing carries out is missing, and the item is set on so that the rest can be followed; a row that only waits has no check",
      [(s["operation"], s["state"]) for s in st6] == [("O01", "shown"), ("O02", "shown"), ("O03", "shown"), ("O04", "shown"), ("O05", "collides"),
                                                      ("O06", "missing"), ("O07", "shown"), ("O08", "missing"), ("O09", "missing"), ("O10", "shown")]
      and st6[0]["moves"] == [{"module": "M01", "joint": "lid", "from": 0.0, "to": 0.2, "start_s": 0.0, "seconds": 2.0}]
      and st6[3]["moves"] == [{"module": "M01", "joint": "lid", "from": 0.2, "to": 0.0, "start_s": 0.0, "seconds": 2.0}]
      and [(s["by"], s["item"], s["from_seat"], s["to_seat"]) for s in st6 if s["kind"] == "transfer"] == [
          ("M02", "I01.1", "S01", "S02"), ("M02", "I01.1", "S02", "S01"), ("M02", "I01.1", "S01", "S02"), ("M02", "I01.1", "S02", "S09"),
          ("operator", "I01.1", "S09", "S01"), ("M02", None, "S03", "S01")]
      and st6[0]["start_s"] == 0.0 and all(abs(b["start_s"] - a["start_s"] - a["seconds"]) < 0.011 for a, b in zip(st6[:-1], st6[1:], strict=True))
      and st6[1]["arm"]["grip"] == "top" and st6[1]["arm"]["path"] and st6[6]["seconds"] == 3.0 and "moved by the operator" in st6[6]["why"]
      and [(ck6[s["check"]]["status"], ck6[s["check"]]["scope"]) if s["check"] else None for s in st6] == [
          ("pass", "poses"), ("pass", "path"), ("pass", "path"), ("pass", "poses"), ("fail", "path"), ("fail", "record"), None, ("fail", "record"), ("fail", "record"), None]
      and "a motion was found" in why6[1] and "the arm against itself is not checked" in why6[1]
      and st6[4]["meets"] == "M01 lid" and "would meet something on every way that was tried: M01 lid" in why6[4] and "the motion shown is the first of them" in why6[4]
      and ck6[st6[4]["check"]]["select"] == {"row": 5, "t": st6[4]["start_s"], "module": "M01", "body": "lid", "item": "I01.1"}
      and "the arm finds no motion: the place is out of reach" in why6[5] and "no I01 stands on S03" in why6[7]
      and "the motion sequence of M01 has no step for O09 (the concept names: lid)" in why6[8]
      and [m["row"] for m in wk6["missing"]] == [6, 8, 9] and wk6["end_state"] == [{"item": "I01.1", "wanted": "S01", "at": "S01", "ok": True}]
      and [(c["check"], c["status"], c["checked"]) for c in sc6["checks"][-2:]] == [("end_state", "pass", 1), ("workflow_shown", "fail", 10)]
      and "6 of 10 rows" in sc6["checks"][-1]["reason"] and sc6["checks"][-1]["select"] == {"row": 5}, ([(s["operation"], s["state"], s["why"]) for s in st6], why6))
bl6 = next(c for c in sc6["checks"] if c["id"] == st6[4]["check"])
check("system: open, transfer, transfer back, close are replayed one after the other, each module moving only in its own operation; the "
      "transfer that follows under the shut lid names the joint of the other module that would have to free the seat, the operations that "
      "move it and where it stands, so that the missing action goes back to the process",
      [s["state"] for s in st6[:4]] == ["shown"] * 4 and st6[4]["state"] == "collides"
      and st6[4]["blocked_by"] == bl6["blocked_by"] == [{"module": "M01", "body": "lid", "joint": "lid", "how": "driven", "operations": ["O01", "O04"],
                                                          "unbound": 0, "at": 0.0}]
      and "lid of M01 is moved by its joint lid, which the batch moves in O01, O04; when this row starts it stands at 0, as the last of them left it: "
          "the operation of M01 that frees the seat must come before O05" in bl6["reason"] and wk6["unplayed"] == [], (st6[4].get("blocked_by"), bl6["reason"]))
tk6 = wk6["tracks"]["I01.1"]
check("system: the arm's rows run over the whole batch, at home between its carries; a hold names the body that carries the item and where "
      "the item stands after; the item's track says from when it goes with which body, with its pose there",
      wk6["arm"]["module"] == "M02" and wk6["arm"]["joints"] == [*arm6["names"], "drive_joint"] and fr6[0][0] == 0.0 and fr6[-1][0] == wk6["seconds"]
      and all(b[0] > a[0] for a, b in zip(fr6[:-1], fr6[1:], strict=True)) and fr6[0][1:] == fr6[-1][1:] == [0.0] * 7
      and [(h["item"], h["body"], [row[3] for row in h["pose"][:3]]) for h in ho6] == [
          ("I01.1", GB, [0.75, 0.1, 0.05]), ("I01.1", GB, [0.45, 0.1, 0.04]), ("I01.1", GB, [0.75, 0.1, 0.05])]
      and all(st6[i]["start_s"] < h["t0"] < h["t1"] < st6[i]["start_s"] + st6[i]["seconds"] for i, h in zip((1, 2, 4), ho6, strict=True))
      and [f[1:] for f in fr6 if f[0] <= st6[1]["start_s"]] == [fr6[0][1:]] * 2
      and [r["on"].get("arm") or r["on"].get("body") or "world" for r in tk6] == ["base", "M02", "world", "M02", "base", "M02", "world", "world", "base"]
      and [r["t"] for r in tk6] == sorted(r["t"] for r in tk6) and tk6[1]["on"] == {"arm": "M02", "body": GB} and tk6[1]["t"] == ho6[0]["t0"]
      and tk6[2]["t"] == ho6[0]["t1"] and [row[3] for row in tk6[1]["pose"][:3]] == [0.45, 0.1, 0.04]
      and [round(row[3], 6) for row in tk6[0]["rel"][:3]] == [0.45, 0.1, 0.04] and [row[3] for row in tk6[7]["pose"][:3]] == [3.0, 3.0, 0.0]
      and sc6["seats"] == {"S01": {"module": "M01", "body": "base"}}, (wk6["arm"]["joints"], ho6, tk6, fr6[:2], fr6[-2:]))
md6 = SY.solid(pa / "pkg" / "review" / "review_data.js", sc6["modules"][0]["pose"], rp6)
lid6, v6 = md6["bodies"]["lid"]["points"] @ SY.frames(md6, {})["lid"][:3, :3].T + SY.frames(md6, {})["lid"][:3, 3], {"size_m": [0.028, 0.061]}
hit6 = REACH.tester([("M01 lid", lid6)], {})
page6 = pa / "pkg" / "review" / "review_data.js"
data6 = json.loads(page6.read_text(encoding="utf-8").split("=", 1)[1].rstrip().rstrip(";"))
bent6 = page6.with_name("bent.js")
bent6.write_text("window.CADTWIN_REVIEW = " + json.dumps({**data6, "bodies": [*data6["bodies"], {**data6["bodies"][0], "name": "lead", "flexible": "wire"}]}) + ";\n", encoding="utf-8")
check("system: a wire of the review page is no solid: nothing rests on it and nothing runs into it",
      set(SY.solid(bent6, sc6["modules"][0]["pose"], rp6)["bodies"]) == set(md6["bodies"]))
check("system: the bodies of a module stand where its joints put them; the item in the gripper and the boxes of the tool meet a body they "
      "would pass through, an item is met only inside its own volume, and what stands in the way of a move leaves out the pocket of its seats",
      md6["home"] == {"lid": 0.0} and md6["zero"] == {"lid": 0.0} and "tries" not in md6
      and [round(float(SY.frames(md6, x)["lid"][1, 3]), 6) for x in ({}, {"lid": 0.2})] == [0.2, 0.4] and round(float(lid6[:, 2].min()), 4) == 0.1015
      and hit6({"tcp": np.array(SY.spot(0.45, 0.1, 0.3))}, np.array(SY.spot(0.45, 0.1, 0.1)), v6) == "M01 lid"
      and hit6({"tcp": np.array(SY.spot(0.45, 0.1, 0.3))}, np.array(SY.spot(0.45, 0.1, 0.16)), v6) is None
      and hit6({"tcp": np.array(SY.spot(0.45, 0.1, 0.3))}, None, v6) is None
      and REACH.tester([("M01 lid", lid6 + [0, 0.2, 0])], {GB: [(np.zeros(3), np.full(3, 0.1))]})(
          {"tcp": np.array(SY.spot(0.45, 0.3, 0.2)), GB: np.array(SY.spot(0.42, 0.27, 0.1))}, None, v6) == "M01 lid"
      and REACH.tester([], {GB: [(np.zeros(3), np.full(3, 0.1))]}, floor=0.0)({GB: np.array(SY.spot(0.4, 0.3, -0.05))}, None, v6) == "the bench"
      and (SY.off_item(np.array([[0.45, 0.1, 0.07], [0.45, 0.1, 0.0405], [0.47, 0.1, 0.07], [0.45, 0.1, 0.11]]), np.array(SY.spot(0.45, 0.1, 0.04)),
                       SY.form_of({"size_mm": [28, 61]})) < 0).tolist() == [True, False, False, False]
      and [(n, len(P)) for n, P in REACH.in_the_way([], {"size_m": [0.028, 0.061], "from": [0.45, 0.1, 0.04], "to": [0.75, 0.1, 0.05], "others": [
          ["I02.1 on S20", "cylinder", [0.025, 0.013], [0.45, 0.1, 0.09]], ["I01.2 on S03", "cylinder", [0.028, 0.061], [0.6, 0.3, 0.0]]]})[0]][0]
      == ("the item I02.1 on S20", 0), (md6["home"], st6[0].get("moves"), fr6[:2]))
bx6 = {"upper": [(np.zeros(3), np.full(3, 0.1))], "fore": [(np.zeros(3), np.full(3, 0.1))], "hand": [(np.zeros(3), np.full(3, 0.02))]}
own6, at6 = REACH.tester([], bx6, depth={"upper": 1, "fore": 3, "hand": 4}), lambda x, z=0.0: np.array(SY.spot(x, 0.0, z))
check("system: the arm is tested against itself: a link three joints or more further out, or the item in the gripper, inside a link "
      "names that link; links nearer to each other may stand in each other, and without the depths nothing of it is tested",
      own6({"upper": at6(0), "fore": at6(0.05), "hand": at6(0.5)}, None, v6) is None
      and own6({"upper": at6(0), "fore": at6(0.3), "hand": at6(0.05, 0.05)}, None, v6) == "the arm's own upper"
      and own6({"upper": at6(0), "fore": at6(0.3), "hand": at6(0.5)}, at6(0.05, 0.02), v6) == "the arm's own upper"
      and own6({"upper": at6(0), "fore": at6(0.3), "hand": at6(0.5)}, at6(0.5), v6) is None
      and own6({"upper": at6(0), "fore": at6(0.3), "hand": at6(0.1004, 0.05)}, None, v6) is None
      and REACH.tester([], bx6)({"upper": at6(0), "fore": at6(0.3), "hand": at6(0.05, 0.05)}, None, v6) is None)
low6 = REACH.tester([], bx6, depth={"base": 0, "upper": 1, "fore": 3, "hand": 4}, still={"base": [([0.0] * 3, [0.1] * 3)]})
clear6 = {"upper": at6(0.5), "fore": at6(0.7), "hand": at6(0.9)}
check("system: what an arm stands on is tested against its tool and the item in it, not against its other links, the bodies around or the bench",
      low6({"base": at6(0), **clear6}, None, v6) is None and low6({"base": at6(0), **clear6}, at6(0.05, 0.02), v6) == "the arm's own base"
      and low6({"base": at6(0), **clear6, "hand": at6(0.05, 0.05)}, None, v6) == "the arm's own base"
      and low6({"base": at6(0), **clear6, "fore": at6(0.05)}, None, v6) is None
      and REACH.tester([("M01 plate", np.zeros((1, 3)) + 0.05)], bx6, 0.0, {"base": 0, "hand": 4}, {"base": [([0.0] * 3, [0.1] * 3)]})(
          {"base": at6(0, -0.01), **clear6}, None, v6) is None)
side6 = lambda turn, deg, far=0.03, rise=0.002, **kw: ARM._brushes(  # noqa: E731
    {**arm6, "pad": 0.0}, {"size_m": [0.028, 0.033], **kw}, turn, np.array([math.cos(math.radians(deg)), math.sin(math.radians(deg)), 0.0]), far, rise)
check("arm plan: the open fingers leave an item sideways only past it: along their faces, or less than the room between them and the item",
      side6(75, 120) and side6(0, 90) and not side6(0, 0) and not side6(0, 180) and not side6(90, 90) and not side6(0, 90, far=0.008)
      and not side6(0, 90, rise=0.04) and not side6(0, 90, grip="suction"))
plays6 = [{"joint": "lid", "to": 0.2, "start_s": 0.0, "operation": "O01"}, {"joint": "lid", "to": 0.1, "after": 0, "operation": "O02", "wait_s": 1.0,
                                                                            "wave": {"amplitude": 0.01, "frequency_hz": 5.0, "seconds": 3.0}},
          {"joint": "ghost", "to": 0.1, "after": 1, "operation": "O02"}, {"joint": "lid", "to": 0.2, "after": 1, "operation": "O02", "wait_s": 2.0}]
tr6 = {"explain": {"motions": [{"name": "shake", "type": "orbit", "axis": [0, 0, 1], "radius_mm": 2.0, "frequency_hz": 25.0}, {"name": "lid", "type": "prismatic"}],
                   "steps": [{"n": 1, "motion": "lid", "operation": "O02"}, {"n": 2, "motion": "shake", "operation": "O02", "seconds": 60}]}}
check("system: the moves of an operation are the steps of the motion sequence that name it, with a swing where a step has one, and the orbit "
      "the CAD explains for it; a wait counts between two moves of one operation, not since an earlier operation, which is a row of its own; the orbit moves "
      "the body the contract joins by a fixed joint of that name",
      SY.sequence("O01", plays6, {"lid": {}}, {}) == [{"joint": "lid", "to": 0.2, "speed": None, "wait_s": 0.0}]
      and SY.sequence("O02", plays6, {"lid": {}}, tr6) == [
          {"joint": "lid", "to": 0.1, "speed": None, "wait_s": 0.0, "wave": {"amplitude": 0.01, "frequency_hz": 5.0, "seconds": 3.0}},
          {"motion": "shake", "orbit": {"radius_m": 0.002, "frequency_hz": 25.0, "normal": [0, 0, 1]}, "seconds": 60, "again": 0},
          {"joint": "lid", "to": 0.2, "speed": None, "wait_s": 2.0}]
      and SY.sequence("O02", plays6, {"lid": {}}, {"explain": {**tr6["explain"], "steps": tr6["explain"]["steps"] * 2}}, 15)[1] ==
      {"motion": "shake", "orbit": {"radius_m": 0.002, "frequency_hz": 25.0, "normal": [0, 0, 1]}, "seconds": 15, "again": 1}
      and SY.orbit_joints({"orbits": [{"name": "Shake", "joints": ["shake (u)", "shake (v)"], "radius_m": 0.002, "frequency_hz": 25.0}]}, "shake")["joints"]
      == ["shake (u)", "shake (v)"] and SY.orbit_joints({}, "shake") is None
      and SY.scenario(["X01=3", "X02=never"]) == {"X01": 3, "X02": "never"} and SY.scenario(None) == {}
      and SY.sequence("O03", plays6, {"lid": {}}, tr6) == []
      and SY.orbit_body({"joints": [{"name": "lid", "child": "lid"}, {"name": "Shake", "type": "fixed", "child": "table"}]}, "shake") == "table"
      and SY.orbit_body({"joints": [{"name": "table_fix", "child": "top", "evidence": [{"kind": "document", "ref": "shake"}]}]}, "shake") == "top"
      and SY.orbit_body({"joints": [{"name": "lid", "child": "lid"}]}, "shake") is None, SY.sequence("O02", plays6, {"lid": {}}, tr6))
tr7 = {"explain": {"motions": [{"name": "lid", "type": "prismatic"}, {"name": "lid (right)", "type": "prismatic", "with": "lid"},
                               {"name": "flap", "type": "revolute", "with": "lid"}], "steps": []}}
jo7 = {"lid": {}, "lid_right": {"type": "prismatic", "evidence": [{"kind": "document", "ref": "lid (right)"}]}, "flap": {"type": "fixed"}}
check("system: a joint whose motion the CAD says moves with another goes along with that joint's steps, unless the sequence names it itself "
      "or the contract made it a fixed joint",
      SY.sequence("O01", plays6, jo7, tr7) == [{"joint": "lid", "to": 0.2, "speed": None, "wait_s": 0.0, "along": ["lid_right"]}]
      and "along" not in SY.sequence("O01", [*plays6, {"joint": "lid_right", "to": 0.1, "operation": "O05"}], jo7, tr7)[0]
      and "along" not in SY.sequence("O01", plays6, {**jo7, "lid": {"type": "continuous"}}, tr7)[0]
      and SY.joint_of({"Lid Right": {}}, "lid-right") == "Lid Right" and SY.joint_of(jo7, "lid (right)") == "lid_right" and SY.joint_of(jo7, "door") is None,
      SY.sequence("O01", plays6, jo7, tr7))


tr8 = {"explain": {"motions": [{"name": "crank", "type": "continuous"}, {"name": "shake", "type": "orbit", "with": "crank", "radius_mm": 2.0, "frequency_hz": 5.0}],
                   "steps": [{"n": 1, "motion": "shake", "operation": "O01"}, {"n": 2, "motion": "crank", "operation": "O01"}]}}
jo8 = {"crank": {"type": "continuous"}, "shake (u)": {"type": "prismatic", "evidence": [{"kind": "document", "ref": "shake"}]}}
se8 = SY.sequence("O01", [{"joint": "crank", "to": 60.0, "start_s": 0.0, "operation": "O01"}], jo8, tr8)
check("system: a table that a crank drives goes round while the crank turns, and does not slide as far as the crank turns",
      [x.get("joint") or x.get("motion") for x in se8] == ["crank", "shake"] and se8[1]["with"] == "crank" and "along" not in se8[0], se8)


def at9(x, z):
    M = np.eye(4)
    M[:3, 3] = [x, 0.0, z]
    return M


ring9 = np.array([[0.014 * math.cos(a), 0.014 * math.sin(a), h] for a in np.linspace(0, 6.2, 12) for h in (0.02, 0.03)])
way9 = [(0.0, 0.05), (0.0, 0.0), (0.0, 0.05), (0.1, 0.05), (0.1, 0.0), (0.1, 0.05)]
F9 = [{"hand": at9(x, z), "rail": at9(x, 0.0)} for x, z in way9]
A9, D9, T9 = [at9(0.0, 0.0)] * 6, [at9(0.1, 0.0)] * 6, [0.0, 1.0, 2.0, 3.0, 4.0, 5.0]
bo9 = {"hand": ring9, "rail": np.array([[0.0, 0.0, 0.2]])}
got9 = SY.bearer(F9, A9, D9, bo9, {"size_mm": [28, 61]}, T9)
far9 = SY.bearer(F9, A9, D9, {**bo9, "hand": ring9 * [22 / 14, 22 / 14, 1]}, {"size_mm": [28, 61]}, T9)
check("system: a body carries an item to a seat when it stands to the item at one moment as it stands to the seat at a later one; of those "
      "the one nearest the item's surface when it takes it, then the longest carry; how far it is from the item comes with it",
      got9[:3] == ("hand", 1, 4) and got9[3] < 1e-9 and far9[:3] == ("hand", 1, 4) and abs(far9[3] - 0.008) < 1e-6
      and SY.bearer(F9, A9, D9, bo9, {"size_mm": [28, 61]}, T9, skip={"hand"})[:3] == ("rail", 0, 5)
      and SY.bearer(F9, A9, [at9(0.3, 0.0)] * 6, bo9, {"size_mm": [28, 61]}, T9) is None
      and np.allclose(SY.off_item(np.array([[0.014, 0, 0.03], [0.024, 0, 0.03], [0, 0, 0.071], [0.005, 0, 0.03]]), np.eye(4), SY.form_of({"size_mm": [28, 61]})), [0, 0.01, 0.01, -1])
      and np.allclose(SY.off_item(np.array([[0.02, 0.0, 0.005]]), np.eye(4), SY.form_of({"size_mm": [20, 40, 10]})), 0.01)
      and (SY.off_item(np.array([[0.45, 0.1, 0.1005], [0.45, 0.1, 0.099]]), np.array(SY.spot(0.45, 0.1, 0.04)), SY.form_of({"size_mm": [28, 61]})) < 0).tolist() == [False, True],
      (got9, far9))

pb, db = TMP / "project_hand", json.loads(json.dumps(DESIGN))
shutil.copytree(TMP / "package_kept", pb / "pkg")
(pb / "pkg" / "review").mkdir(exist_ok=True)
(pb / "pkg" / "review" / "review_data.js").write_text("window.CADTWIN_REVIEW = " + json.dumps({
    "bodies": [{"name": "base", "visual": box6([0.05, -0.2, 0.0], [0.25, 0.0, 0.04])}, {"name": "carriage", "visual": box6([0.08, -0.12, 0.2], [0.12, -0.08, 0.22])},
               {"name": "hand", "visual": box6([0.085, -0.115, 0.12], [0.115, -0.085, 0.2])},
               {"name": "finger_l", "visual": box6([0.076, -0.11, 0.06], [0.086, -0.09, 0.12])},
               {"name": "finger_r", "visual": box6([0.114, -0.11, 0.06], [0.124, -0.09, 0.12])}],
    "joints": [{"name": "travel", "type": "prismatic", "parent": "base", "child": "carriage", "axis": [1, 0, 0], "origin": [0, 0, 0]},
               {"name": "lift", "type": "prismatic", "parent": "carriage", "child": "hand", "axis": [0, 0, 1], "origin": [0, 0, 0]},
               {"name": "jaws", "type": "prismatic", "parent": "hand", "child": "finger_l", "axis": [-1, 0, 0], "origin": [0, 0, 0]},
               {"name": "jaws_r", "type": "prismatic", "parent": "hand", "child": "finger_r", "axis": [1, 0, 0], "origin": [0, 0, 0]}]}) + ";\n", encoding="utf-8")
RI.write_json(pb / "pkg" / "report.json", {**RI.read_json(pb / "pkg" / "report.json"), "joints": [
    {"name": "travel", "type": "prismatic", "limits": {"lower": 0.0, "upper": 0.1}, "home": 0.0},
    {"name": "lift", "type": "prismatic", "limits": {"lower": 0.0, "upper": 0.08}, "home": 0.08},
    {"name": "jaws", "type": "prismatic", "limits": {"lower": 0.0, "upper": 0.008}, "home": 0.008},
    {"name": "jaws_r", "type": "prismatic", "limits": {"lower": 0.0, "upper": 0.008}, "home": 0.008}]})
RI.write_json(pb / "pkg" / "scene.json", {**RI.read_json(pb / "pkg" / "scene.json"), "motions": [
    {"joint": j, "to": x, "operation": op} for op, steps in (
        ("O01", [("lift", 0.0), ("jaws", 0.0), ("lift", 0.08), ("travel", 0.1), ("lift", 0.0), ("jaws", 0.008), ("lift", 0.08)]),
        ("O02", [("lift", 0.0), ("lift", 0.08), ("travel", 0.0), ("lift", 0.0), ("lift", 0.08)]),
        ("O03", [("lift", 0.0), ("jaws", 0.0), ("lift", 0.06), ("travel", 0.05)]),
        ("O04", [("travel", 0.1), ("lift", 0.0), ("jaws", 0.008), ("lift", 0.08)])) for j, x in steps]})
RI.write_json(pb / "mb" / "gpt" / "work" / "trace.json", {"explain": {"steps": [], "motions": [
    {"name": "jaws", "type": "prismatic"}, {"name": "jaws_r", "type": "prismatic", "with": "jaws"}]}})
db["modules"][0]["motions"] = [{"name": n, "type": "prismatic"} for n in ("travel", "lift", "jaws", "jaws_r")]
db["modules"][0]["seats"] = [{"id": "S01", "name": "cup", "item": "I01", "x": 0.40, "y": 0.1, "z": 0.04, "filled": True},
                             {"id": "S02", "name": "pad", "item": "I01", "x": 0.50, "y": 0.1, "z": 0.04},
                             {"id": "S03", "name": "held in the air", "item": "I01", "x": 0.45, "y": 0.1, "z": 0.10}]
db["modules"][1]["seats"], db["links"] = [], []
db["batch"] = {"item": "I01", "count": 1, "ends": [{"item": "I01", "seat": "S02"}]}
db["operations"] = [{"id": f"O0{n}", "step": 1, "kind": "transfer", "text": text, "item": "I01", "from": a, "to": b, "by": "M01", "motions": ["travel", "lift", "jaws"]}
                    for n, (a, b, text) in enumerate((("S01", "S02", "The hand sets the vial on the pad."), ("S02", "S01", "The hand goes back with it."),
                                                      ("S01", "S03", "The hand holds it in the air."), ("S03", "S02", "The hand sets it on the pad.")), 1)]
db["workflow"] = db["workflow"][:1]
keep9 = FLOW.status, FLOW.design
FLOW.status = lambda p: {"model": "gpt", "modules": [{"id": "M01", "name": "doser", "kind": "new", "folder": "mb", "cad": None,
                                                      "sim": {"package": "pkg", "review": "pkg/review/review.html"}},
                                                     {"id": "M02", "name": "arm", "kind": "existing", "folder": None, "cad": None, "sim": None}]}
FLOW.design = lambda p: db
with contextlib.redirect_stdout(io.StringIO()):
    SY.run(pb)
FLOW.status, FLOW.design = keep9
wk9, sc9 = RI.read_json(pb / "system" / "workflow.json"), RI.read_json(pb / "system" / "scene.json")
st9, tk9, ck9 = wk9["steps"], wk9["tracks"]["I01.1"], {c["id"]: c for c in sc9["checks"]}
why9 = [ck9[x["check"]]["reason"] for x in st9]
check("system: a module that hands an item on by itself: the body that grips it carries it from seat to seat, the second finger goes along with "
      "the first, a seat with nothing under it keeps the item in the hold of that body, and from there it goes over when it comes to its seat; "
      "a hand that never closes on the item carries nothing",
      [(x["operation"], x["state"]) for x in st9] == [("O01", "shown"), ("O02", "missing"), ("O03", "shown"), ("O04", "shown")]
      and [(m["joint"], m["to"], m["start_s"]) for m in st9[0]["moves"]] == [
          ("lift", 0.0, 0.0), ("jaws", 0.0, 2.0), ("jaws_r", 0.0, 2.0), ("lift", 0.08, 4.0), ("travel", 0.1, 6.0), ("lift", 0.0, 8.0),
          ("jaws", 0.008, 10.0), ("jaws_r", 0.008, 10.0), ("lift", 0.08, 12.0)]
      and "finger_l of M01 takes I01.1 4.0 s into the operation (0.0 mm from its surface) and sets it on seat S02 at 10.0 s" in why9[0]
      and "never come together (they stay 100 mm apart)" in why9[1] and "finger_l goes that way but stays 8 mm from the item" in why9[1]
      and "holds it at seat S03 from" in why9[2] and "I01.1 comes within 0.0 mm of seat S02 and goes over" in why9[3]
      and [(r["on"].get("body") or "world", r["t"]) for r in tk9] == [
          ("base", 0.0), ("finger_l", 4.0), ("base", 10.0), ("base", st9[2]["start_s"]), ("finger_l", st9[2]["start_s"] + 4.0), ("base", st9[3]["start_s"] + 4.0)]
      and [round(row[3], 6) for row in tk9[2]["pose"][:3]] == [0.5, 0.1, 0.04] and [round(row[3], 6) for row in tk9[-1]["pose"][:3]] == [0.5, 0.1, 0.04]
      and sc9["seats"] == {"S01": {"module": "M01", "body": "base"}, "S02": {"module": "M01", "body": "base"}}
      and wk9["end_state"] == [{"item": "I01.1", "wanted": "S02", "at": "S02", "ok": True}] and [m["row"] for m in wk9["missing"]] == [2]
      and all("nearest" not in x for x in st9), ([(x["operation"], x["state"], x.get("nearest")) for x in st9], why9, tk9))
falls9 = []
for drop in (None, 30):
    pf, df = TMP / f"project_drop_{drop}", json.loads(json.dumps(db))
    shutil.copytree(pb, pf, ignore=shutil.ignore_patterns("system"))
    sf = RI.read_json(pf / "pkg" / "scene.json")
    for m in sf["motions"]:
        m["to"] = 0.03 if (m["operation"], m["joint"], m["to"]) == ("O04", "lift", 0.0) else m["to"]
    RI.write_json(pf / "pkg" / "scene.json", sf)
    df["operations"][3].update({"drop_mm": drop} if drop else {})
    FLOW.status = lambda p: {"model": "gpt", "modules": [{"id": "M01", "name": "doser", "kind": "new", "folder": "mb", "cad": None,
                                                          "sim": {"package": "pkg", "review": "pkg/review/review.html"}},
                                                         {"id": "M02", "name": "arm", "kind": "existing", "folder": None, "cad": None, "sim": None}]}
    FLOW.design = lambda p, df=df: df
    with contextlib.redirect_stdout(io.StringIO()):
        SY.run(pf)
    wf = RI.read_json(pf / "system" / "workflow.json")
    falls9.append((wf["steps"][3], {c["id"]: c["reason"] for c in RI.read_json(pf / "system" / "scene.json")["checks"]}[wf["steps"][3]["check"]], wf))
FLOW.status, FLOW.design = keep9
check("system: an item that is let go above its seat is not set down there, unless its operation says that it falls: then it lands on the seat",
      falls9[0][0]["state"] == "missing" and falls9[0][0]["cause"] == "drop" and "30 mm directly above seat S02" in falls9[0][1]
      and falls9[1][0]["state"] == "shown" and "is released 30 mm above seat S02 and drops onto it" in falls9[1][1]
      and [round(row[3], 6) for row in falls9[1][2]["tracks"]["I01.1"][-1]["pose"][:3]] == [0.5, 0.1, 0.04]
      and falls9[1][2]["tracks"]["I01.1"][-1]["on"].get("body") == "base" and falls9[1][2]["end_state"][0]["ok"], [x[:2] for x in falls9])
pr, dr = TMP / "project_row", json.loads(json.dumps(db))
shutil.copytree(pb, pr, ignore=shutil.ignore_patterns("system"))
wide = pr / "pkg" / "review" / "review_data.js"
page = json.loads(wide.read_text(encoding="utf-8").split(" = ", 1)[1].rstrip(";\n"))
page["bodies"][0]["visual"] = box6([0.05, -0.2, 0.0], [0.45, 0.0, 0.04])
wide.write_text("window.CADTWIN_REVIEW = " + json.dumps(page) + ";\n", encoding="utf-8")
rr = RI.read_json(pr / "pkg" / "report.json")
rr["joints"][0]["limits"]["upper"] = 0.3
RI.write_json(pr / "pkg" / "report.json", rr)
RI.write_json(pr / "pkg" / "scene.json", {**RI.read_json(pr / "pkg" / "scene.json"), "motions": [
    {"joint": j, "to": x, "operation": op} for op, steps in (
        ("O03", [("travel", 0.0), ("lift", 0.0), ("jaws", 0.0), ("lift", 0.06), ("travel", 0.1)]),
        ("O04", [("travel", 0.15), ("lift", 0.0), ("jaws", 0.008), ("lift", 0.08)])) for j, x in steps]})
dr["modules"][0]["seats"] = [{"id": "S01", "name": "cups", "item": "I01", "x": 0.40, "y": 0.1, "z": 0.04, "filled": True, "grid": [2, 1], "pitch_mm": [60, 60]},
                             {"id": "S02", "name": "pads", "item": "I01", "x": 0.55, "y": 0.1, "z": 0.04, "grid": [2, 1], "pitch_mm": [60, 60]},
                             {"id": "S03", "name": "held in the air", "item": "I01", "x": 0.50, "y": 0.1, "z": 0.10}]
dr["batch"], dr["operations"] = {"item": "I01", "count": 2, "ends": [{"item": "I01", "seat": "S02"}]}, dr["operations"][2:]
FLOW.status = lambda p: {"model": "gpt", "modules": [{"id": "M01", "name": "doser", "kind": "new", "folder": "mb", "cad": None,
                                                      "sim": {"package": "pkg", "review": "pkg/review/review.html"}},
                                                     {"id": "M02", "name": "arm", "kind": "existing", "folder": None, "cad": None, "sim": None}]}
FLOW.design = lambda p: dr
with contextlib.redirect_stdout(io.StringIO()):
    SY.run(pr)
FLOW.status, FLOW.design = keep9
wr = RI.read_json(pr / "system" / "workflow.json")
check("system: the steps the CAD explains for the first place of a row reach the next places of it, also when the item is in the hold of what carries it already",
      [(x["from_seat"], x["to_seat"], x["state"], x.get("for_seat")) for x in wr["steps"]] == [
          ("S01.1", "S03", "shown", None), ("S03", "S02.1", "shown", None),
          ("S01.2", "S03", "shown", "travel +60.0 mm at seat S01.2"), ("S03", "S02.2", "shown", "travel +60.0 mm at seat S02.2")]
      and all(e["ok"] for e in wr["end_state"]), [(x["from_seat"], x["to_seat"], x["state"], x.get("for_seat"), x["why"]) for x in wr["steps"]])
pn, dn = TMP / "project_strip", json.loads(json.dumps(db))
shutil.copytree(pb, pn, ignore=shutil.ignore_patterns("system"))
dn["items"].append({"id": "I08", "name": "strip", "shape": "box", "size_mm": [14, 24, 160], "mass_g": 5, "made_by": "O03"})
dn["modules"][0]["seats"].append({"id": "S08", "name": "where the strip comes out", "item": "I08", "x": 0.519, "y": 0.1, "z": 0.04, "filled": True})
FLOW.status = lambda p: {"model": "gpt", "modules": [{"id": "M01", "name": "doser", "kind": "new", "folder": "mb", "cad": None,
                                                      "sim": {"package": "pkg", "review": "pkg/review/review.html"}},
                                                     {"id": "M02", "name": "arm", "kind": "existing", "folder": None, "cad": None, "sim": None}]}
FLOW.design = lambda p: dn
with contextlib.redirect_stdout(io.StringIO()):
    SY.run(pn)
FLOW.status, FLOW.design = keep9
wkn = RI.read_json(pn / "system" / "workflow.json")
check("system: an item that an operation of the batch makes is there from the end of that operation on: before, nothing runs into it",
      [(x["operation"], x["state"]) for x in wkn["steps"]] == [("O01", "shown"), ("O02", "missing"), ("O03", "shown"), ("O04", "collides")]
      and wkn["made"] == {"I08.1": wkn["steps"][3]["start_s"]} and "made" not in wk9, ([(x["operation"], x["state"], x["why"]) for x in wkn["steps"]], wkn.get("made")))
pt, dt = TMP / "project_fan", json.loads(json.dumps(db))
shutil.copytree(pb, pt)
fan = pt / "pkg" / "review" / "review_data.js"
fan.write_text(fan.read_text(encoding="utf-8").replace('"travel", "type": "prismatic"', '"travel", "type": "continuous"'), encoding="utf-8")
RI.write_json(pt / "pkg" / "report.json", {**RI.read_json(pt / "pkg" / "report.json"),
                                           "joints": [{"name": "travel", "type": "continuous", "limits": {"velocity": 100.0}, "home": 0.0}]})
RI.write_json(pt / "pkg" / "scene.json", {**RI.read_json(pt / "pkg" / "scene.json"), "motions": [
    {"joint": "travel", "to": x, "operation": op, "speed": 100.0} for op, x in (("O01", 10000.0), ("O02", 30000.0), ("O03", 30000.0), ("O04", 30001.0), *(("O05", 30001.0 + k % 2) for k in range(1, 21)))]})
dt["batch"] = {"item": "I01", "count": 2, "ends": []}
dt["modules"][0]["motions"] = [{"name": "travel", "type": "revolute"}]
dt["operations"] = [{"id": f"O0{n}", "step": 1, "kind": "act", "text": "The fan blows.", "module": "M01", "motions": ["travel"], "seconds": sec}
                    for n, sec in enumerate((100, 200, 5, 5, 8), 1)]
FLOW.status = lambda p: {"model": "gpt", "modules": [{"id": "M01", "name": "doser", "kind": "new", "folder": None, "cad": None,
                                                      "sim": {"package": "pkg", "review": "pkg/review/review.html"}},
                                                     {"id": "M02", "name": "arm", "kind": "existing", "folder": None, "cad": None, "sim": None}]}
FLOW.design = lambda p: dt
with contextlib.redirect_stdout(io.StringIO()):
    SY.run(pt)
FLOW.status, FLOW.design = keep9
stt = RI.read_json(pt / "system" / "workflow.json")["steps"]
mt = [x["moves"][0] if x["moves"] else None for x in stt]
check("system: a long turn is shown without some of its full turns: it stops at the angle where the whole turn stops, the next target of the joint "
      "counts from there, a joint that is already at its target does not turn again, and the whole turn takes its angle at its speed; for the next "
      "sample the joint counts its turns from home again and does not turn them back; twenty quick strokes are not drawn out past the time of their row",
      len(stt) == 10 and all(x["state"] != "missing" for x in stt) and mt[2] is mt[7] is None
      and max(abs(x["seconds"] - sec) for x, sec in zip(stt, [100.0, 200.0, 5.0, 5.0, 8.0] * 2, strict=True)) < 0.04
      and max(abs(SY.whole_seconds(x) - sec) for x, sec in zip(stt, [100.0, 200.0, 5.0, 5.0, 8.0] * 2, strict=True)) < 0.04
      and abs(mt[5]["turn_of"] - mt[5]["from"] - 10000.0) <= math.pi and mt[5]["from"] == stt[4]["moves"][-1]["to"] and len(stt[4]["moves"]) == 20
      and all(abs(math.remainder(m["to"] - whole, math.tau)) < 1e-4 for m, whole in ((mt[0], 10000.0), (mt[1], 30000.0), (mt[3], 30001.0), (mt[5], 10000.0), (mt[6], 30000.0)))
      and mt[1]["from"] == mt[0]["to"] and abs(mt[1]["turn_of"] - mt[1]["from"] - 20000.0) < 1e-4 and abs(mt[3]["to"] - mt[3]["from"] - 1.0) < 1e-4
      and "turn_of" not in mt[3], [(x["seconds"], x["moves"], x["why"]) for x in stt])
dt["batch"]["count"], dt["repeats"] = 1, [{"id": "X01", "operations": ["O02"], "until": "it is dry", "decided_by": "O02", "max": 5, "expect": 3}]
FLOW.status = lambda p: {"model": "gpt", "modules": [{"id": "M01", "name": "doser", "kind": "new", "folder": None, "cad": None,
                                                      "sim": {"package": "pkg", "review": "pkg/review/review.html"}},
                                                     {"id": "M02", "name": "arm", "kind": "existing", "folder": None, "cad": None, "sim": None}]}
FLOW.design = lambda p: dt
with contextlib.redirect_stdout(io.StringIO()):
    SY.run(pt)
FLOW.status, FLOW.design = keep9
str_ = RI.read_json(pt / "system" / "workflow.json")["steps"]
check("system: every round of a repeated operation turns a joint without ends once more by the turn of that operation, not only the first round; the operation after it goes on from there",
      [x["operation"] for x in str_[:5]] == ["O01", "O02", "O02", "O02", "O03"] and str_[4]["moves"] == []
      and all(abs(x["moves"][0].get("turn_of", 0) - x["moves"][0]["from"] - 20000.0) <= math.pi and abs(x["seconds"] - 200) < 0.04 for x in str_[1:4]),
      [(x["operation"], x["moves"][:1], x["seconds"]) for x in str_])
tray9 = {"pose": np.eye(4), "bodies": {"base": {"points": np.array([[0.3, 0.45, 0.0], [0.9, 0.9, 0.03]]), "support": None},
                                       "tray": {"points": np.array([[0.3, 0.45, 0.028], [0.305, 0.45, 0.029]]), "support": None}},
         "joints": {}, "home": {}, "zero": {}}
check("system: the scene says what each seat is on: the body of its module right under the item, so that an item on the seat can go with "
      "that body, or the item that carries the seat; a seat with nothing under it, or of a module without a model, is left out",
      SY.seat_bodies({"M01": tray9}, {"S01": {"module": "M01", "on": None, "item": "I01", "x": 0.30, "y": 0.45, "z": 0.03},
                                      "S02": {"module": "M01", "on": None, "item": "I01", "x": 0.25, "y": 0.30, "z": 0.09},
                                      "S03": {"module": "M07", "on": None, "item": "I01", "x": 0.30, "y": 0.45, "z": 0.03},
                                      "S20": {"module": None, "on": "I01.1", "item": "I02", "at_mm": [0, 0, 48]}},
                     {"I01": {"size_mm": [28, 61], "shape": "cylinder"}}) == {"S01": {"module": "M01", "body": "tray"}, "S20": {"item": "I01.1"}}
      and sc6.get("seats") is not None, sc6.get("seats"))
rack9 = {**tray9, "bodies": {"shelf": {"points": np.array([[0.25, 0.30, 0.09], [0.251, 0.30, 0.088], [0.30, 0.45, 0.03], [0.301, 0.45, 0.03], [0.302, 0.45, 0.03]]),
                                       "support": None},
                             "jaw": {"points": np.array([[0.613, 0.30, 0.091], [0.6135, 0.30, 0.092]]), "support": None}}}
check("system: a seat with nothing of its own module under it names the body of another module that stands there, by the same test (`holds` "
      "when that body is only around the item); what its own module has under a seat comes first",
      SY.seat_bodies({"M01": tray9, "M05": rack9}, {"S01": {"module": "M01", "on": None, "item": "I01", "x": 0.30, "y": 0.45, "z": 0.03},
                                                    "S02": {"module": "M01", "on": None, "item": "I01", "x": 0.25, "y": 0.30, "z": 0.09},
                                                    "S04": {"module": "M01", "on": None, "item": "I01", "x": 0.60, "y": 0.30, "z": 0.09},
                                                    "S05": {"module": "M07", "on": None, "item": "I01", "x": 0.25, "y": 0.30, "z": 0.09}},
                     {"I01": {"size_mm": [28, 61], "shape": "cylinder"}})
      == {"S01": {"module": "M01", "body": "tray"}, "S02": {"module": "M05", "body": "shelf"}, "S04": {"module": "M05", "body": "jaw", "holds": True}})
reel9 = {**tray9, "bodies": {"roller": {"points": np.array([[0.30 + 0.004 * k, 0.45, 0.028] for k in range(-5, 6)]), "support": None},
                             "spindle": {"points": np.array([[0.30 + 0.004 * k, 0.45, 0.15 + dz] for k in range(-15, 16) for dz in (-0.038, 0.038)]), "support": None}}}
check("system: a roll that hangs on a spindle goes with the spindle in its bore, not with a roller below it that does not touch it",
      SY.seat_bodies({"M01": reel9}, {"S01": {"module": "M01", "on": None, "item": "I01", "x": 0.30, "y": 0.45, "z": 0.10}},
                     {"I01": {"size_mm": [250, 100, 100], "shape": "box", "round": "x"}})["S01"] == {"module": "M01", "body": "spindle", "holds": True})
check("system: a plate that hangs beside a cover as drawn is not on the cover: it stays with the jaws that brought it",
      SY.seat_bodies({"M01": {**tray9, "bodies": {"cover": {"points": np.array([[0.3005, 0.45, 0.10 + 0.004 * k] for k in range(5, 12)]), "support": None}}}},
                     {"S01": {"module": "M01", "on": None, "item": "I01", "x": 0.30, "y": 0.45, "z": 0.10}},
                     {"I01": {"size_mm": [1, 25, 75], "shape": "box"}}) == {})
low9 = ({"M01": {**tray9, "bodies": {"cover": {"points": np.array([[0.30 + 0.002 * k, 0.45, 0.094] for k in range(-5, 6)]), "support": None}}}},
        {"S01": {"module": "M01", "on": None, "item": "I01", "x": 0.30, "y": 0.45, "z": 0.10}}, {"I01": {"size_mm": [1, 25, 75], "shape": "box"}})
seat9 = lambda touching: {"M01": {"seats": [{"id": "S01", "touching": touching, "met": [{"joint": "jaw", "at": 0.036, "body": "tong", "depth_m": -1e-09}]}]}}  # noqa: E731
check("system: a plate the jaws hold 6 mm over a cover is not on the cover when the model has nothing else touch it there",
      SY.seat_bodies(*low9, seat9([])) == {} and SY.seat_bodies(*low9, seat9(["cover"]))["S01"]["body"] == "cover"
      and SY.seat_bodies(*low9)["S01"]["body"] == "cover")


def rolls9(axis=(1, 0, 0), z=0.15, size=(250, 100, 100), **said):
    mod = {**reel9, "joints": {"spindle": {"name": "turn", "parent": "frame", "child": "spindle", "type": "revolute", "axis": list(axis), "origin": [0.1, 0.45, z]}},
           "home": {"turn": 0.0}, "zero": {"turn": 0.0}}
    return SY.rolls({"M01": mod}, {"S01": {"module": "M01", "on": None, "item": "I01", "x": 0.30, "y": 0.45, "z": 0.10}},
                    {"I01": {"id": "I01", "size_mm": list(size), "shape": "box", **said}}, {"S01": {"module": "M01", "body": "spindle", "holds": True}})


check("system: a box with a square section that turns with its spindle about its own lying middle line is a roll; one that turns about another line or "
      "an upright one, has no square section or is said to be square stays the box it is",
      rolls9() == {"I01": {"axis": "x", "module": "M01", "body": "spindle"}}
      and [rolls9(z=0.155), rolls9(axis=(0, 0, 1)), rolls9(axis=(0, 1, 0)), rolls9(size=(250, 100, 80)), rolls9(round=False)] == [{}] * 5
      and rolls9(round=None) == rolls9(), rolls9())
one9 = np.array([[0.0, 0.049, 0.099], [0.0, 0.0, 0.099], [0.124, 0.0, 0.05]])
box9, roll9 = (SY.off_item(one9, np.eye(4), SY.form_of({"size_mm": [250, 100, 100], **r}), 0.0005) for r in ({}, {"round": "x"}))
check("system: an item that is round about its lying axis is met as a round body, not at the corners of its box",
      box9.tolist() == [-1, -1, -1] and np.allclose(roll9, [math.hypot(0.049, 0.049) - 0.05, -1, -1]), (box9, roll9))

pc, dc = TMP / "project_shelf", json.loads(json.dumps(db))
shutil.copytree(pb, pc, ignore=shutil.ignore_patterns("system"))
shutil.copytree(TMP / "package_kept", pc / "pkg2")
rp2 = {**RI.read_json(pc / "pkg2" / "report.json"), "joints": []}
RI.write_json(pc / "pkg2" / "report.json", rp2)
RI.write_json(pc / "pkg2" / "scene.json", {**RI.read_json(pc / "pkg2" / "scene.json"), "motions": []})
at2 = np.array(SY.pose(dc["modules"][1]["place"], SY.package_box(pc / "pkg2", rp2), dc["modules"][1]["size_m"]))[:3, 3]
(pc / "pkg2" / "review").mkdir(exist_ok=True)
(pc / "pkg2" / "review" / "review_data.js").write_text("window.CADTWIN_REVIEW = " + json.dumps({
    "bodies": [{"name": "shelf", "visual": box6((np.array([0.43, 0.08, 0.095]) - at2).tolist(), (np.array([0.47, 0.12, 0.10]) - at2).tolist())}],
    "joints": []}) + ";\n", encoding="utf-8")
FLOW.status = lambda p: {"model": "gpt", "modules": [{"id": "M01", "name": "doser", "kind": "new", "folder": "mb", "cad": None,
                                                      "sim": {"package": "pkg", "review": "pkg/review/review.html"}},
                                                     {"id": "M02", "name": "rack", "kind": "existing", "folder": None, "cad": None,
                                                      "sim": {"package": "pkg2", "review": "pkg2/review/review.html"}}]}
FLOW.design = lambda p: dc
with contextlib.redirect_stdout(io.StringIO()):
    SY.run(pc)
FLOW.status, FLOW.design = keep9
wkc, scc = RI.read_json(pc / "system" / "workflow.json"), RI.read_json(pc / "system" / "scene.json")
stc, tkc, ckc = wkc["steps"], wkc["tracks"]["I01.1"], {c["id"]: c for c in scc["checks"]}
whyc, t3c, t4c = [ckc[x["check"]]["reason"] for x in stc], stc[2]["start_s"], stc[3]["start_s"]
check("system: a body of a module that brings an item to a seat of its module under which only a body of another module stands lets it go "
      "there: the item stays at that place in the space, no longer with the body that brought it, and a later row takes it from there again",
      scc["seats"].get("S03") == {"module": "M02", "body": "shelf"}
      and [(x["operation"], x["state"]) for x in stc] == [("O01", "shown"), ("O02", "missing"), ("O03", "shown"), ("O04", "shown")]
      and f"sets it on seat S03 at {stc[2]['seconds']:.1f} s" in whyc[2] and "holds it at seat S03" not in whyc[2]
      and "shelf of M02 stands under seat S03: I01.1 is let go there" in whyc[2]
      and "finger_l of M01 takes I01.1 0.0 s into the operation" in whyc[3] and "sets it on seat S02 at" in whyc[3]
      and [(r["on"].get("body") or "world", bool(r.get("held")), r["t"]) for r in tkc[3:]] == [
          ("base", False, t3c), ("finger_l", True, t3c + 4.0), ("world", False, t3c + stc[2]["seconds"]), ("finger_l", True, t4c), ("base", False, t4c + 4.0)]
      and [round(row[3], 6) for row in tkc[5]["pose"][:3]] == [0.45, 0.1, 0.1]
      and [(c["by"].get("body"), c["t0"], c["t1"], c["pose"] and [round(row[3], 6) for row in c["pose"][:3]]) for c in wkc["carries"] if c["row"] >= 3] == [
          ("finger_l", t3c + 4.0, t3c + stc[2]["seconds"], [0.45, 0.1, 0.1]), ("finger_l", t4c, t4c + 4.0, [0.5, 0.1, 0.04])]
      and wkc["end_state"] == [{"item": "I01.1", "wanted": "S02", "at": "S02", "ok": True}],
      (scc["seats"], [(x["operation"], x["state"]) for x in stc], whyc[2:], tkc[3:], [c for c in wkc["carries"] if c["row"] >= 3]))
e6 = RI.read_json(pa / "system" / "isaac" / "job" / "job.json")["entries"][-1]
check("system: the Isaac job carries the arm with its rows and kinematics, the items just above their seats, the holds and the arm's files",
      e6["name"] == "system" and e6["assets"] == [] and e6["boxes"] == [] and e6["arm"]["name"] == "M02_x6" and e6["arm"]["usd"] == "Isaac/Robots/Ufactory/xarm6/xarm6.usd"
      and e6["arm"]["frames"] == fr6 and e6["arm"]["kinematics"]["base"] == "link_base" and e6["arm"]["pose_m"] == as6["pose"]
      and [(i["id"], i["shape"], i["size_m"], i["mass_kg"], round(i["pose_m"][2][3], 6)) for i in e6["items"]] == [("I01.1", "cylinder", [0.028, 0.061], 0.018, 0.0402)]
      and [(h["item"], h["link"], h["t0"]) for h in e6["holds"]] == [(h["item"], GB, h["t0"]) for h in ho6]
      and [(m["urdf"], m["joint"], m["to"], m["start_s"]) for m in e6["moves"]] == [("M01_robot", "lid", 0.2, 0.0), ("M01_robot", "lid", 0.0, st6[3]["start_s"])]
      and e6["left_out"] == ["row 6 (O06): nothing in the assets carries it out",
                             "row 8 (O08): nothing in the assets carries it out", "row 9 (O09): nothing in the assets carries it out"]
      and {x["item"] for x in e6["sets"]} == {"I01.1"} and e6["waves"] == [] and e6["seconds"] > 0
      and all(set(h) >= {"effort", "velocity", "basis"} for u in e6["urdfs"] for h in u["drive_hold_targets"])
      and (pa / "system" / "isaac" / "job" / "assets" / "Isaac" / "Robots" / "Ufactory" / "xarm6" / "xarm6.usd").exists()
      and "10 rows of one batch (6 shown, 1 run into something, 3 missing; 3 carries by the arm, " in out6.getvalue(), (e6.get("arm", {}).get("name"), out6.getvalue()))
import xml.etree.ElementTree as ET  # noqa: E402

import trimesh  # noqa: E402

mb, pm = rob / "mob", TMP / "project_mobile"
(mb / "urdf" / "meshes").mkdir(parents=True)
trimesh.creation.box(extents=[0.6, 0.4, 0.15], transform=np.array(SY.spot(0, 0, 0.075))).export(mb / "urdf" / "meshes" / "base.stl")
(mb / "urdf" / "mob.urdf").write_text(
    '<robot name="mob"><link name="base_footprint"/><link name="base_link"><inertial><mass value="50"/><inertia ixx="1" ixy="0" ixz="0" iyy="1" iyz="0" izz="1"/>'
    '</inertial><visual><geometry><mesh filename="meshes/base.stl"/></geometry></visual></link><link name="wheel_l"><visual><origin rpy="1.5707963 0 0"/>'
    '<geometry><cylinder radius="0.05" length="0.03"/></geometry></visual></link><joint name="base_joint" type="fixed"><parent link="base_footprint"/>'
    '<child link="base_link"/><origin xyz="0 0 0.03"/></joint><joint name="wheel_l_joint" type="continuous"><parent link="base_link"/><child link="wheel_l"/>'
    '<origin xyz="0 0.2 0"/><axis xyz="0 1 0"/></joint></robot>', encoding="utf-8")
RI.write_json(mb / "robot.json", {"id": "mob", "maker": "Maker", "model": "Mob", "kind": "mobile", "size_mm": [600, 400, 200], "max_speed_mps": 1.0, "top": "Profiles at 200 mm",
                                  "files": {"urdf": "urdf/mob.urdf"}, "kinematics": {"base": "base_footprint", "top": "base_link", "joints": [
                                      {"name": "base_joint", "type": "fixed", "parent": "base_footprint", "child": "base_link", "xyz": [0, 0, 0.03], "rpy": [0, 0, 0]},
                                      {"name": "wheel_l_joint", "type": "revolute", "parent": "base_link", "child": "wheel_l", "xyz": [0, 0.2, 0], "rpy": [0, 0, 0],
                                       "axis": [0, 1, 0], "lower": None, "upper": None}],
                                      "meshes": {"base_link": {"file": "urdf/meshes/base.stl", "xyz": [0, 0, 0], "rpy": [0, 0, 0], "scale": [1, 1, 1]}},
                                      "shapes": {"wheel_l": [{"type": "cylinder", "size": [0.05, 0.03], "xyz": [0, 0, 0], "rpy": [1.5707963, 0, 0]}]}}})
dm = {**json.loads(json.dumps(dj)), "space": {"outline_m": [[0, 0], [3.0, 0], [3.0, 1.5], [0, 1.5]], "height_m": 2.0, "blocked": []}, "links": [],
      "batch": {"item": "I01", "count": 1, "ends": [{"item": "I01", "seat": "S02"}]}}
dm["modules"] = [
    {"id": "M01", "name": "table", "kind": "existing", "needs_cad": False, "requirements": [], "size_m": [0.2, 0.2, 0.04], "place": {"x": 0.45, "y": 0.1, "yaw_deg": 0},
     "seats": [{"id": "S01", "name": "spot", "item": "I01", "x": 0.45, "y": 0.1, "z": 0.04, "filled": True}]},
    {"id": "M02", "name": "mobile", "kind": "existing", "needs_cad": True, "requirements": [], "size_m": [0.6, 0.4, 0.22], "place": {"x": 2.0, "y": 1.0, "yaw_deg": 0},
     "asset": {"robot": "mob", "at": {"x": 2.0, "y": 1.0, "yaw_deg": 0},
               "stops": [{"name": "dock", "x": 0.75, "y": 0.45, "yaw_deg": 180}, {"name": "away", "x": 2.4, "y": 0.4, "yaw_deg": 0}]},
     "seats": [{"id": "S02", "name": "tray", "item": "I01", "x": 1.85, "y": 1.0, "z": 0.22}]},
    {"id": "M03", "name": "arm", "kind": "existing", "needs_cad": False, "requirements": [], "size_m": [0.15, 0.15, 0.3], "place": {"x": 2.15, "y": 1.0, "yaw_deg": 0},
     "asset": {"robot": "x6", "at": {"x": 2.15, "y": 1.0, "z": 0.22, "yaw_deg": 0, "on": "M02"}}}]
dm["operations"] = [
    {"id": "O01", "step": 1, "kind": "act", "text": "The mobile robot drives to the table.", "module": "M02", "motions": ["to dock"]},
    {"id": "O02", "step": 1, "kind": "transfer", "text": "The arm on it sets the vial on its tray.", "item": "I01", "from": "S01", "to": "S02", "by": "M03"},
    {"id": "O03", "step": 1, "kind": "act", "text": "It drives the vial away.", "module": "M02", "motions": ["to away"], "item": "I01", "from": "S02"}]
shutil.copytree(TMP / "package_kept", pm / "rack")
rpm = {**RI.read_json(pm / "rack" / "report.json"), "joints": [], "seats": [{"id": "S02", "passed": True}]}
RI.write_json(pm / "rack" / "report.json", rpm)
RI.write_json(pm / "rack" / "scene.json", {**RI.read_json(pm / "rack" / "scene.json"), "motions": []})
atm = np.array(SY.pose(dm["modules"][1]["place"], SY.package_box(pm / "rack", rpm), dm["modules"][1]["size_m"]))[:3, 3]
(pm / "rack" / "review").mkdir(exist_ok=True)
(pm / "rack" / "review" / "review_data.js").write_text("window.CADTWIN_REVIEW = " + json.dumps({
    "bodies": [{"name": "tray", "visual": box6((np.array([1.7, 0.8, 0.2]) - atm).tolist(), (np.array([2.3, 1.2, 0.22]) - atm).tolist())}], "joints": []}) + ";\n",
    encoding="utf-8")
keepm = FLOW.status, FLOW.design
FLOW.status = lambda p: {"model": "gpt", "modules": [{"id": "M01", "name": "table", "kind": "existing", "folder": None, "cad": None, "sim": None},
                                                     {"id": "M02", "name": "mobile", "kind": "existing", "folder": None, "cad": None,
                                                      "sim": {"package": "rack", "review": "rack/review/review.html"}},
                                                     {"id": "M03", "name": "arm", "kind": "existing", "folder": None, "cad": None, "sim": None}]}
FLOW.design = lambda p: dm
with contextlib.redirect_stdout(io.StringIO()):
    SY.run(pm)
FLOW.status, FLOW.design = keepm
scm, wkm = RI.read_json(pm / "system" / "scene.json"), RI.read_json(pm / "system" / "workflow.json")
stm, ckm, asm = wkm["steps"], {c["id"]: c for c in scm["checks"]}, scm["modules"][1]["asset"]
pgm = (pm / asm.get("review_data", "-")).read_text(encoding="utf-8") if asm.get("review_data") else "{}"
w1 = math.atan2(0.55, 0.95)
ph = TMP / "project_raised"
shutil.copytree(pm, ph, ignore=shutil.ignore_patterns("system"))
high = ph / "rack" / "review" / "review_data.js"
high.write_text("window.CADTWIN_REVIEW = " + json.dumps({"bodies": [{"name": "tray", "visual": box6((np.array([1.7, 0.8, 0.22]) - atm).tolist(), (np.array([2.3, 1.2, 0.24]) - atm).tolist())}],
                                                         "joints": []}) + ";\n", encoding="utf-8")
FLOW.status, FLOW.design = (lambda p: {"model": "gpt", "modules": [
    {"id": "M01", "name": "table", "kind": "existing", "folder": None, "cad": None, "sim": None},
    {"id": "M02", "name": "mobile", "kind": "existing", "folder": None, "cad": None, "sim": {"package": "rack", "review": "rack/review/review.html"}},
    {"id": "M03", "name": "arm", "kind": "existing", "folder": None, "cad": None, "sim": None}]}), lambda p: dm
with contextlib.redirect_stdout(io.StringIO()):
    SY.run(ph)
bare = []
for needs in (False, True):  # the arm stands 300 mm above the tray: on nothing, or on the CAD of its module that is not made yet
    dh = {**dm, "modules": [*dm["modules"][:2], {**dm["modules"][2], "needs_cad": needs, "asset": {**dm["modules"][2]["asset"], "at": {**dm["modules"][2]["asset"]["at"], "z": 0.52}}}]}
    FLOW.design = lambda p, dh=dh: dh
    shutil.copytree(pm, TMP / f"project_bare_{needs}", ignore=shutil.ignore_patterns("system"))
    with contextlib.redirect_stdout(io.StringIO()):
        SY.run(TMP / f"project_bare_{needs}")
    bare.append([c["modules"] for c in RI.read_json(TMP / f"project_bare_{needs}" / "system" / "scene.json")["checks"] if c["check"] == "rests_on" and c["status"] == "fail"])
FLOW.status, FLOW.design = keepm
check("system: an arm that stands on nothing fails, one whose module waits for its CAD is not judged yet", bare == [[["M03"]], []], bare)
lm = [c for c in RI.read_json(ph / "system" / "scene.json")["checks"] if c["check"] == "rests_on"]
check("system: a part that stands above the end of a mobile robot's model is told with the maker's words on the robot's top, so that it is not lowered",
      [c["status"] for c in lm] == ["fail"] and "20 mm over base_link of M02" in lm[0]["reason"] and 'says of the top of this robot: "Profiles at 200 mm".' in lm[0]["reason"]
      and all(c["status"] == "pass" for c in scm["checks"] if c["check"] == "rests_on"), lm)
check("system: a mobile robot drives to a stop with its floor joints: it turns to the way (backwards here, the shorter turn), drives straight at "
      "its speed to 0.3 m in front of the stop, turns to the stop's heading and comes in along it; the arm on it works where it stands, the "
      "item on its tray goes with it; the viewer gets the maker's model with its lowest point on the floor",
      [(x["operation"], x["state"]) for x in stm] == [("O01", "shown"), ("O02", "shown"), ("O03", "shown")]
      and [(m["joint"], m["from"], m["to"]) for m in stm[0]["moves"]] == [
          ("floor_yaw", 0.0, round(w1, 6)), ("floor_x", 0.0, -0.95), ("floor_y", 0.0, -0.55), ("floor_yaw", round(w1, 6), round(math.pi, 6)),
          ("floor_x", -0.95, -1.25)]
      and stm[0]["moves"][1]["seconds"] == stm[0]["moves"][2]["seconds"] == round(max(math.pi / 2 * math.hypot(0.95, 0.55),
                                                                                        math.pi * math.sqrt(math.hypot(0.95, 0.55) / (2 * SY.MOTION.FLOOR_ACCEL["floor_x"]))), 3)
      and [(m["joint"], m["to"]) for m in stm[2]["moves"]][-3:] == [("floor_y", -0.6), ("floor_yaw", 0.0), ("floor_x", 0.4)]
      and [round(row[3], 6) for row in wkm["holds"][0]["pose"][:3]] == [0.9, 0.45, 0.22] and wkm["arm"]["module"] == "M03"
      and wkm["tracks"]["I01.1"][-1]["on"] == {"module": "M02", "body": "tray"} and wkm["end_state"][0]["ok"]
      and scm["modules"][1]["floor"]["centre"] == [2.0, 1.0] and scm["modules"][1]["floor"]["joints"]["floor_x"]["velocity"] == 1.0
      and asm["kind"] == "mobile" and asm["mount"] == asm["body"] == "base_link" and asm["lowest_m"] == -0.02
      and asm["review_data"] == "system/mobile/M02_review_data.js" and '"name": "wheel_l"' in pgm and '"name": "base_link"' in pgm
      and not [c for c in scm["checks"] if c["status"] == "fail"], ([(x["operation"], x["state"], x["why"], x["moves"]) for x in stm], asm,
                                                                     [c["reason"] for c in scm["checks"] if c["status"] == "fail"]))
em = RI.read_json(pm / "system" / "isaac" / "job" / "job.json")["entries"][-1]
um = next((u for u in em["urdfs"] if u["name"] == "M02_mob"), {})
xm = ET.parse(pm / "system" / "isaac" / "job" / um["urdf"]).getroot() if um else ET.Element("robot")
jm = {j.get("name"): j for j in xm.findall("joint")}
check("system: the Isaac job has the mobile robot as one URDF: the maker's model with every joint fixed, a floor chain floor_x, floor_y, floor_yaw "
      "with a real effort in front of its root, its lowest point on the floor, the rack fixed on the link that carries it; the moves drive the "
      "floor joints, and the arm rides on that link",
      um.get("pose_m") == SY.spot(2.0, 1.0, 0.0) and um["urdf"].endswith("_on_mob.urdf") and um["fixed_base"]
      and [(h["name"], h["effort"]) for h in um["drive_hold_targets"] if h["name"].startswith("floor")] == [("floor_x", 1000.0), ("floor_y", 1000.0), ("floor_yaw", 1000.0)]
      and [jm[n].get("type") for n in ("floor_x", "floor_y", "floor_yaw", "floor_fixed", "wheel_l_joint", "base_joint")] == [
          "prismatic", "prismatic", "revolute", "fixed", "fixed", "fixed"]
      and jm["floor_x"].find("limit").get("effort") == "1000" and jm["floor_x"].find("limit").get("velocity") == "1"
      and jm["floor_fixed"].find("child").get("link") == "base_footprint" and jm["floor_fixed"].find("origin").get("xyz") == "0 0 0.02"
      and any(j.find("parent").get("link") == "base_link" and n.startswith("base_link_carries_") for n, j in jm.items())
      and (pm / "system" / "isaac" / "job" / um["urdf"]).parent.joinpath(xm.find("link[@name='base_link']/visual/geometry/mesh").get("filename")).resolve().is_file()
      and [(m["urdf"], m["joint"], m["to"]) for m in em["moves"]][:4] == [
          ("M02_mob", "floor_yaw", round(w1, 6)), ("M02_mob", "floor_x", -0.95), ("M02_mob", "floor_y", -0.55), ("M02_mob", "floor_yaw", round(math.pi, 6))]
      and em["arm"]["mount"] == {"urdf": "M02_mob", "link": "base_link"} and em["arm"]["pose_m"] == scm["modules"][2]["asset"]["pose"]
      and [a["name"] for a in em["assets"]] == [] and [b["name"] for b in em["boxes"]] == ["M01"], (um, {n: j.attrib for n, j in jm.items()}, em.get("arm", {}).get("mount")))
p2 = TMP / "project_two_mobiles"
d2 = json.loads(json.dumps(dm))
d2["space"]["outline_m"] = [[0, 0], [3.0, 0], [3.0, 3.2], [0, 3.2]]
twin = json.loads(json.dumps(d2["modules"]))
for m, (mid, sid) in zip(twin, (("M11", "S11"), ("M12", "S12"), ("M13", None)), strict=True):  # the same table, robot and arm again, 1.7 m further
    m.update(id=mid, name=m["name"] + "2")
    m["place"]["y"] = round(m["place"]["y"] + 1.7, 6)
    for st_ in m.get("seats") or []:
        st_.update(id=sid, item="I02", y=round(st_["y"] + 1.7, 6))
    if m.get("asset"):
        m["asset"]["at"]["y"] = round(m["asset"]["at"]["y"] + 1.7, 6)
        for st_ in m["asset"].get("stops") or []:
            st_["y"] = round(st_["y"] + 1.7, 6)
        if m["asset"]["at"].get("on"):
            m["asset"]["at"]["on"] = "M12"
d2["modules"] += twin
d2["items"] = [*d2["items"], {**json.loads(json.dumps(d2["items"][0])), "id": "I02"}]
d2["batch"] = {"item": "I01", "count": 1, "ends": [{"item": "I01", "seat": "S02"}, {"item": "I02", "seat": "S12"}]}
ops2 = [{**o, "id": f"O1{o['id'][-1]}", "step": 2, **({"module": "M12"} if o.get("module") else {}), **({"by": "M13"} if o.get("by") else {}),
         **({"item": "I02"} if o.get("item") else {}), **({"from": "S11" if o.get("to") else "S12"} if o.get("from") else {}),
         **({"to": "S12"} if o.get("to") else {})} for o in dm["operations"]]
d2["operations"] = [*dm["operations"], *ops2]
shutil.copytree(pm / "rack", p2 / "rack")
keep2 = FLOW.status, FLOW.design
FLOW.status = lambda p: {"model": "gpt", "modules": [{"id": m["id"], "name": m["name"], "kind": "existing", "folder": None, "cad": None,
                                                      "sim": {"package": "rack", "review": "rack/review/review.html"} if m["id"] in ("M02", "M12") else None}
                                                     for m in d2["modules"]]}
FLOW.design = lambda p: d2
with contextlib.redirect_stdout(io.StringIO()):
    SY.run(p2)
FLOW.status, FLOW.design = keep2
w2 = RI.read_json(p2 / "system" / "workflow.json")
e2 = RI.read_json(p2 / "system" / "isaac" / "job" / "job.json")["entries"][-1]
check("system: two mobile robots, each with its own arm on it, work at two tables one after another: each drives its own floor joints, each arm "
      "carries with its own frames from its own base, and the Isaac job has two arms, each mounted on its own robot with its own holds",
      [(x["operation"], x["state"]) for x in w2["steps"]] == [("O01", "shown"), ("O02", "shown"), ("O03", "shown"), ("O11", "shown"), ("O12", "shown"), ("O13", "shown")]
      and [a["module"] for a in w2.get("arms") or []] == ["M03", "M13"] and [h["arm"] for h in w2["holds"]] == ["M03", "M13"]
      and [(a["name"], (a.get("mount") or {}).get("urdf")) for a in e2.get("arms") or []] == [("M03_x6", "M02_mob"), ("M13_x6", "M12_mob")]
      and [h["arm"] for h in e2["holds"]] == ["M03_x6", "M13_x6"]
      and {u["name"] for u in e2["urdfs"]} >= {"M02_mob", "M12_mob"} and {m["urdf"] for m in e2["moves"]} == {"M02_mob", "M12_mob"}
      and w2["tracks"]["I02.1"][-1]["on"] == {"module": "M12", "body": "tray"},
      ([(x["operation"], x["state"], x.get("why")) for x in w2["steps"]], [a.get("module") for a in w2.get("arms") or []],
       [(a["name"], a.get("mount")) for a in e2.get("arms") or []], [u["name"] for u in e2["urdfs"]], w2["tracks"].get("I02.1", [])[-1:]))
shipped = Path(__file__).resolve().parents[2] / "projects" / "example"
was = (shipped / "project.json").read_bytes()
shown = FLOW.status(shipped)
check("status: the example that comes with SHAPE stays as it was shipped: newer tools do not put its system or its results out of date, and "
      "looking at it does not write its record again",
      (shipped / "project.json").read_bytes() == was and shown["stages"]["system"]["stale"] is False
      and not any(r["stale"] for r in shown["requirements"]["rows"]), shown["stages"]["system"]["stale_why"])
(shipped / "project.json").write_bytes(was)
pg = TMP / "project_grip"
(pg / "concept" / "input" / "robots").mkdir(parents=True)
(pg / "concept" / "input" / "robots" / "grip.urdf").write_text(
    '<robot name="grip"><link name="palm"><visual><origin xyz="0 0 0.015"/><geometry><box size="0.08 0.03 0.03"/></geometry></visual></link>'
    '<link name="left"><visual><origin xyz="0 0 0.035"/><geometry><box size="0.01 0.02 0.05"/></geometry></visual></link>'
    '<link name="right"><visual><origin xyz="0 0 0.035"/><geometry><box size="0.01 0.02 0.05"/></geometry></visual></link>'
    '<joint name="fingers" type="prismatic"><parent link="palm"/><child link="left"/><origin xyz="-0.005 0 0.03"/><axis xyz="-1 0 0"/>'
    '<limit lower="0" upper="0.02" effort="20" velocity="0.1"/></joint><joint name="right_joint" type="prismatic"><parent link="palm"/>'
    '<child link="right"/><origin xyz="0.005 0 0.03"/><axis xyz="1 0 0"/><limit lower="0" upper="0.02" effort="20" velocity="0.1"/>'
    '<mimic joint="fingers" multiplier="1" offset="0"/></joint><transmission name="t"/></robot>', encoding="utf-8")
shutil.copytree(pa / "pkg", pg / "pkg")


def grip_run(parts=None, **tool):
    dg = json.loads(json.dumps(dj))
    dg["modules"][1]["asset"]["gripper"] = "M04"
    if parts:
        dg["modules"][1].setdefault("components", []).append({"id": "C09", "name": "finger pads", "source": "make", "kind": "gripper pad", "tool_part": parts})
    dg["modules"].append({"id": "M04", "name": "my_gripper", "title": "two-finger gripper", "kind": "new", "needs_cad": False, "role": "tool", "requirements": [],
                          "motions": [{"name": "fingers", "type": "prismatic"}],
                          "tool": {"opening_mm": [0, 40], "grasp_mm": 80, "closes": "fingers", "step": None, "urdf": "grip.urdf", **tool}})
    keep = FLOW.status, FLOW.design
    FLOW.status = lambda p: {"model": "gpt", "modules": [{"id": "M01", "name": "doser", "kind": "new", "folder": None, "cad": None,
                                                          "sim": {"package": "pkg", "review": "pkg/review/review.html"}},
                                                         {"id": "M02", "name": "arm", "kind": "existing", "folder": None, "cad": None, "sim": None},
                                                         {"id": "M04", "name": "my_gripper", "kind": "new", "folder": None, "cad": None, "sim": None}]}
    FLOW.design = lambda p: dg
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            SY.run(pg)
    finally:
        FLOW.status, FLOW.design = keep
    return RI.read_json(pg / "system" / "workflow.json"), {c["id"]: c for c in RI.read_json(pg / "system" / "scene.json")["checks"]}


wg, cg = grip_run()
eg = RI.read_json(pg / "system" / "isaac" / "job" / "job.json")["entries"][-1]
kg, jg = eg.get("arm", {}).get("kinematics", {}).get("tool", {}), pg / "system" / "isaac" / "job"
xg = ET.parse(jg / "tools" / "M04" / "M04.urdf").getroot() if (jg / "tools" / "M04" / "M04.urdf").is_file() else ET.Element("robot")
check("system: a gripper of the person's own given as a URDF is mounted on the arm's flange: its links and joints named <module>_<name>, the drive "
      "the joint of the motion that closes it, open where its fingers stand further apart, the TCP on its axis at the grasp line, its y axis "
      "along the closing; the arm carries with it, and the Isaac job takes its URDF and meshes in the job folder",
      [(s["operation"], s["state"]) for s in wg["steps"]][:4] == [("O01", "shown"), ("O02", "shown"), ("O03", "shown"), ("O04", "shown")]
      and wg["arm"]["joints"][-1] == "M04_fingers" and {h["body"] for h in wg["holds"]} == {"M04_palm"}
      and [m["id"] for m in RI.read_json(pg / "system" / "scene.json")["modules"]] == ["M01", "M02"]
      and RI.read_json(pg / "system" / "scene.json")["modules"][1]["asset"]["tool"] == "two-finger gripper (M04)"
      and eg["arm"]["tool"] == {"name": "two-finger gripper (M04)", "urdf": "tools/M04/M04.urdf",
                                "mount": {"parent": "link_eef", "child": "M04_palm", "xyz": [0.0] * 3, "rpy": [0.0] * 3}}
      and (kg.get("drive"), kg.get("open"), kg.get("closed"), kg.get("opening_mm")) == ("M04_fingers", 0.02, 0.0, {"at_open": 40.0, "at_closed": 0.0})
      and kg["tcp"]["xyz"] == [0.0, 0.0, 0.08] and abs(abs(kg["tcp"]["rpy"][2]) - math.pi / 2) < 1e-9
      and all((jg / x["file"]).is_file() for x in kg["meshes"].values()) and sorted(kg["meshes"]) == ["M04_left", "M04_palm", "M04_right"]
      and sorted(j.get("name") for j in xg.findall("joint")) == ["M04_fingers", "M04_right_joint"] and xg.find("transmission") is None
      and xg.find("joint[@name='M04_right_joint']/mimic").get("joint") == "M04_fingers"
      and not (pg / "concept" / "robots" / "M04" / "urdf" / "grip.urdf").read_text(encoding="utf-8").startswith("M04"),
      ([(s["operation"], s["state"], s["why"]) for s in wg["steps"]], eg.get("arm", {}).get("tool"), kg.get("tcp"), kg.get("drive")))
wm, cm = grip_run(opening_mm=None, grasp_mm=None, closes=None)
tm = next(c for c in cm.values() if c["check"] == "tool_opening")
km = RI.read_json(pg / "system" / "isaac" / "job" / "job.json")["entries"][-1].get("arm", {}).get("kinematics", {}).get("tool", {})
check("system: what the person did not give of their gripper is measured on its model: the joint that closes it, how far its fingers open and the line "
      "10 mm behind their tips; the arm carries with it, and a check says that these were measured",
      [(s["operation"], s["state"]) for s in wm["steps"]][:4] == [(s["operation"], s["state"]) for s in wg["steps"]][:4]
      and (km.get("drive"), km.get("open"), km.get("closed"), km.get("opening_mm")) == ("M04_fingers", 0.02, 0.0, {"at_open": 40.0, "at_closed": 0.0})
      and km["tcp"]["xyz"] == [0.0, 0.0, 0.08] and tm["status"] == "pass" and "measured on the model" in tm["reason"],
      ([(s["operation"], s["state"], s["why"]) for s in wm["steps"]], km.get("drive"), km.get("opening_mm"), km.get("tcp"), tm))
wc, cc = grip_run(opening_mm=None, grasp_mm=None, closes=None, suction=True)
kc = RI.read_json(pg / "system" / "isaac" / "job" / "job.json")["entries"][-1].get("arm", {}).get("kinematics", {}).get("tool", {})
check("system: a gripper of the person's own that holds with a vacuum cup needs no fingers and no motion: the face of its cup is measured on its model "
      "where it was not given, and every row of the arm is shown, held by the cup",
      [s["state"] for s in wc["steps"]][:4] == [s["state"] for s in wg["steps"]][:4] and {s["arm"]["grip"] for s in wc["steps"] if s.get("arm")} == {"suction"}
      and all(h.get("suction") for h in wc["holds"]) and kc.get("suction", {}).get("xyz") == kc["tcp"]["xyz"] == [0.0, 0.0, 0.09] and kc.get("drive") is None
      and not any(c["check"] == "tool_opening" for c in cc.values()),
      ([(s["operation"], s["state"], s["why"], s.get("arm")) for s in wc["steps"]], kc.get("suction"), kc.get("drive")))
own_ = {"id": "M04", "name": "cup", "needs_cad": True, "role": "tool", "motions": [], "tool": {"opening_mm": None, "grasp_mm": None, "closes": None, "step": "cup.step", "suction": True}}
check("concept: such a gripper is written with `suction` true, only the face of its cup can be missing, and an opening or a closing motion beside it is an error",
      CT.tool_errors(own_) == [] and CT.tool_open(own_) == ["the distance from its mounting face to its grasp line"] and CT.own_entry(own_)["type"] == "vacuum"
      and CT.tool_errors({**own_, "tool": {**own_["tool"], "opening_mm": [0, 40]}}) != [], (CT.tool_errors(own_), CT.tool_open(own_)))
source_ = SY.own_source
mine_, turned_ = {"id": "M04", "name": "my_gripper", "tool": {"opening_mm": None, "grasp_mm": 80, "closes": None}}, {}
straight_ = ET.parse(pg / "concept" / "input" / "robots" / "grip.urdf")
for axis_, R_ in {**AF.UP, "behind": AF.UP["-Z"]}.items():
    top_, U_ = TMP / f"turned_{axis_}", np.eye(4)
    top_.mkdir()
    U_[:3, :3] = R_
    x_ = ET.fromstring(ET.tostring(straight_.getroot()))
    for o_ in [x_.find("link[@name='palm']/visual/origin"), *(j.find("origin") for j in x_.findall("joint"))]:
        T_ = U_ @ ARM._pose([float(v) for v in o_.get("xyz").split()], [0.0] * 3)
        o_.set("xyz", " ".join(map(str, T_[:3, 3])))
        o_.set("rpy", " ".join(map(str, SY.rpy_of(T_))))
    ET.ElementTree(x_).write(top_ / "base.urdf")
    if axis_ != "behind":
        (top_ / "scene.json").write_text(json.dumps({"up_axis": {"axis": axis_, "rotation": U_.tolist()}}), encoding="utf-8")
    SY.own_source = lambda *a: (top_ / "base.urdf", top_, {}, None)
    try:
        g_, gap_ = SY.own_gripper(pg, mine_, {}, top_ / "out")
    finally:
        SY.own_source = source_
    turned_[axis_] = (gap_, g_["kinematics"].get("opening_mm"), [np.round(j["xyz"], 6).tolist() for j in g_["kinematics"]["joints"]])
check("system: a gripper whose model stage 3 turned (its up axis is not +z) is mounted as its STEP file has it, whichever axis that is; one whose fingers "
      "lie behind its mounting face is said to point the wrong way",
      all(turned_[k] == ([], {"at_open": 40.0, "at_closed": 0.0}, [[-0.005, 0.0, 0.03], [0.005, 0.0, 0.03]]) for k in AF.UP)
      and turned_["behind"][0] == ["the orientation of its model (its fingers are behind its mounting face)"], turned_)
SY.own_source = lambda *a: (*source_(*a)[:2], {"fingers": {"name": "fingers", "values": {"upper": {"status": "assumed", "basis": "slides clear"}}}}, None)
try:
    wa, ca = grip_run(opening_mm=None)
finally:
    SY.own_source = source_
ta = next(c for c in ca.values() if c["check"] == "tool_opening")
check("system: an opening measured on a travel that the model only assumes is not taken as settled: the arm carries with it, and the check asks for the range",
      [s["state"] for s in wa["steps"]][:4] == [s["state"] for s in wg["steps"]][:4] and ta["status"] == "unknown" and "slides clear" in ta["reason"]
      and "give the opening range" in ta["reason"], ta)
bare_, fresh_ = json.loads(json.dumps(dj)), pg / "system" / "arm" / "M02_review_data.js"
bare_["modules"][1]["asset"]["gripper"] = "M04"
bare_["modules"].append({"id": "M04", "name": "my_gripper", "role": "tool"})
fresh_.unlink()
SY.arm_pages(pg, bare_)
kept_ = fresh_.exists()
(pg / "system" / "scene.json").unlink()
with contextlib.redirect_stdout(io.StringIO()):
    SY.arm_pages(pg, bare_)
page_ = json.loads(fresh_.read_text(encoding="utf-8").strip().removeprefix("window.CADTWIN_REVIEW = ").rstrip(";"))
own_ = RI.read_json(FLOW.ROBOTS / bare_["modules"][1]["asset"]["robot"] / "robot.json")["kinematics"]
eef_ = ARM.fk(ARM.load({"id": "r", "kinematics": own_}), [0.0] * 6)["link_eef"]
check("cad: before the system is made, the CAD page gets the arm of the design where it stands, without a gripper when it carries the person's own, and "
      "the frame of its flange, on which that gripper is drawn; what the system stage made is left as it is",
      not kept_ and page_["pose"] == ARM.base_pose(bare_["modules"][1]["asset"]["at"]) and np.allclose(page_["flange"], eef_, atol=1e-6)
      and page_["bodies"] and {b["name"] for b in page_["bodies"]} <= set(own_["meshes"]), (kept_, page_.get("pose"), page_.get("flange")))
wl, cl = grip_run(closes="squeeze")
tl = next(c for c in cl.values() if c["check"] == "tool_opening")
check("system: when the model of the person's gripper calls its only joint with a drive otherwise than the concept, that joint closes it: the arm "
      "carries with it, and a check says that this was measured",
      [(s["operation"], s["state"]) for s in wl["steps"]][:4] == [(s["operation"], s["state"]) for s in wg["steps"]][:4]
      and "the motion fingers closes it" in tl["reason"], ([(s["operation"], s["state"], s["why"]) for s in wl["steps"]], tl))
two_ = pg / "concept" / "input" / "robots" / "grip2.urdf"
two_.write_text(re.sub(r"<mimic[^>]*/>", "", two_.with_name("grip.urdf").read_text(encoding="utf-8")), encoding="utf-8")
wo, co = grip_run(grasp_mm=None, closes="squeeze", urdf="grip2.urdf")
so = wo["steps"]
check("system: when the model of the person's gripper has two joints with a drive and neither is the motion that closes it, the arm's carries are not planned: "
      "their rows are open, each with an unknown check that names what is open",
      [(s["operation"], s["state"]) for s in so][1:3] == [("O02", "open"), ("O03", "open")] and "arm" not in wo
      and co[so[1]["check"]]["status"] == "unknown" and "no joint of its model is the motion squeeze that closes it" in so[1]["why"]
      and "two-finger gripper (M04), the person's own gripper" in so[1]["why"], [(s["operation"], s["state"], s["why"]) for s in so])
do_ = json.loads(json.dumps(dj))
do_["modules"][1]["asset"]["gripper"] = "M04"
own_ = {"id": "M04", "name": "my_gripper", "role": "tool"}


def open_rows(**tool):
    with_ = {**do_, "modules": [*do_["modules"], {**own_, **tool}]}
    return [q for q in SY.problems(pg, with_, list(co.values()), so, {"index": {}}, {}, {}, [], SY.REQ.digest) if q["kind"] == "row_open"]


drawn_, given_ = open_rows(), open_rows(needs_cad=False)
check("problems: rows that stay open because something of the person's gripper is not known are one problem: it goes back to the CAD of the gripper, or "
      "says what the person gives when the model was given as it is",
      len(drawn_) == len(given_) == 1 and len(drawn_[0]["rows"]) == sum(s["state"] == "open" for s in so) and drawn_[0]["fix"]["stage"] == "cad"
      and drawn_[0]["fix"]["module"] == "M04" and given_[0]["fix"] is None and "Enter the missing gripper values" in given_[0]["no_fix"], (drawn_, given_))
wt, _ = grip_run({"pad_offset_mm": 3, "boxes": [{"link": "M04_left", "lo_mm": [-5, -10, 10], "hi_mm": [5, 10, 60]}]})
kt = RI.read_json(pg / "system" / "isaac" / "job" / "job.json")["entries"][-1].get("arm", {}).get("kinematics", {}).get("tool", {})
check("system: the parts the design fixes to the arm's tool (`tool_part` of a component of the arm's module) go with the tool of each arm: its "
      "opening grows by twice the pad offset, their boxes ride on the finger link in the Isaac job, and the arm still carries out its rows",
      [(s["operation"], s["state"]) for s in wt["steps"]][:4] == [(s["operation"], s["state"]) for s in wg["steps"]][:4]
      and kt.get("opening_mm") == {"at_open": 46.0, "at_closed": 6.0} and kt.get("finger_boxes") == {"M04_left": [[[-0.005, -0.01, 0.01], [0.005, 0.01, 0.06]]]}
      and "finger_boxes" not in kg, ([(s["operation"], s["state"], s["why"]) for s in wt["steps"]], kt.get("opening_mm"), kt.get("finger_boxes")))
ws = SY.drive_ways({"x": 2.0, "y": 1.0, "yaw_deg": 0}, {"name": "dock", "x": 0.75, "y": 0.45, "yaw_deg": 180}, {"floor_x": -1.25, "floor_y": -0.55, "floor_yaw": math.pi},
                   SY.floor_joints({"outline_m": [[0, 0], [3.0, 0], [3.0, 1.5], [0, 1.5]]}, {"x": 2.0, "y": 1.0}),
                   [{"name": "dock", "x": 0.75, "y": 0.45, "yaw_deg": 180}])
w0 = SY.drive_ways({"x": 2.0, "y": 1.0, "yaw_deg": 0}, {"name": "away", "x": 2.4, "y": 0.4, "yaw_deg": 0}, {"floor_x": -1.25, "floor_y": -0.55, "floor_yaw": math.pi},
                   SY.floor_joints({"outline_m": [[0, 0], [3.0, 0], [3.0, 1.5], [0, 1.5]]}, {"x": 2.0, "y": 1.0}),
                   [{"name": "dock", "x": 0.75, "y": 0.45, "yaw_deg": 180}])
fx = SY.sweep_fixed([("M01 (bench)", "M01", np.array(SY.spot(0.45, 0.1, 0.225)), np.array([-0.1, -0.1, -0.225]), np.array([0.1, 0.1, 0.225]))], [])
check("system: a mobile robot's routes to a stop: it comes in along the stop's heading from 0.3, 0.6 and 1 m in front of it (only those inside "
      "its floor joints' range), after backing out of the stop it stands at the same way, and the straight route comes last; it drives only "
      "along its heading or turns where it stands; at the stop already, it stays; a box that comes within the clearance of a fixed box is a hit",
      [k for k, _ in w0] == [(0.3, 0.3), (0.3, 0.6), (0.6, 0.3), (0.6, 0.6), (0.3, 1.0), (1.0, 0.3), (0.6, 1.0), (1.0, 0.6), (1.0, 1.0), (0.0, 0.0)]
      and [(m["joint"], round(m["to"], 6), {k: round(v, 6) for k, v in (m.get("with") or {}).items()}) for m in w0[0][1]] == [
          ("floor_x", -0.95, {"floor_y": -0.55}), ("floor_yaw", round(math.pi + math.atan2(-0.05, 1.05), 6), {}),
          ("floor_x", 0.1, {"floor_y": -0.6}), ("floor_yaw", 0.0, {}), ("floor_x", 0.4, {"floor_y": -0.6})]
      and [k for k, _ in ws] == [(0.0, 0.0)] and len(ws[-1][1]) == 1
      and SY.sweep_hit([("box", np.array(SY.spot(0.45, 0.301, 0.2)), np.array([[-0.1, -0.1, -0.1]]), np.array([[0.1, 0.1, 0.1]]))], fx, 0.002)[1:3] == ("M01 (bench)", "M01")
      and SY.sweep_hit([("box", np.array(SY.spot(0.45, 0.301, 0.2)), np.array([[-0.1, -0.1, -0.1]]), np.array([[0.1, 0.1, 0.1]]))], fx, 0.0) is None,
      ([(k, [(m["joint"], m["to"], m.get("with")) for m in w]) for k, w in w0[:1]], [k for k, _ in ws]))
x6i = rob / "x6i"
shutil.copytree(x6, x6i)
RI.write_json(x6i / "robot.json", {**RI.read_json(x6 / "robot.json"), "id": "x6i",
                                   "kinematics": {**kin6(), "initial": {"q": [0.0, -0.4, -0.3, 0.0, 0.7, 0.0], "basis": "urdf/initial_positions.yaml: initial_positions"}}})


def mobile_run(name, dock, tall):
    """The mobile project of the test above with a bench `tall` m high and the dock at `dock`."""
    pr = TMP / name
    shutil.copytree(pm / "rack", pr / "rack")
    d2 = json.loads(json.dumps(dm))
    d2["modules"][0].update(size_m=[0.2, 0.2, tall], seats=[{**dm["modules"][0]["seats"][0], "z": tall}])
    d2["modules"][1]["asset"]["stops"][0].update(x=dock[0], y=dock[1])
    d2["modules"][2]["asset"]["robot"] = "x6i"
    keep = FLOW.status, FLOW.design
    FLOW.status = lambda p: {"model": "gpt", "modules": [{"id": "M01", "name": "bench", "kind": "existing", "folder": None, "cad": None, "sim": None},
                                                         {"id": "M02", "name": "mobile", "kind": "existing", "folder": None, "cad": None,
                                                          "sim": {"package": "rack", "review": "rack/review/review.html"}},
                                                         {"id": "M03", "name": "arm", "kind": "existing", "folder": None, "cad": None, "sim": None}]}
    FLOW.design = lambda p: d2
    with contextlib.redirect_stdout(io.StringIO()):
        SY.run(pr)
    FLOW.status, FLOW.design = keep
    return RI.read_json(pr / "system" / "workflow.json"), RI.read_json(pr / "system" / "scene.json")


wr, sr = mobile_run("project_mobile_route", (0.75, 0.45), 0.45)
sr_ = {c["id"]: c for c in sr["checks"]}
h1 = math.atan2(0.55, 0.95)
check("system: a mobile robot whose straight route would turn in place into a tall bench beside its stop comes in along the stop's heading "
      "from 0.3 m in front of it, backs out of the stop the same way when it leaves, and its riding arm holds the initial positions of its "
      "description while it drives; the rows say the base and the arm on it keep the clearance from the other modules",
      [(x["operation"], x["state"]) for x in wr["steps"]] == [("O01", "shown"), ("O02", "shown"), ("O03", "shown")]
      and [(m["joint"], m["from"], m["to"]) for m in wr["steps"][0]["moves"]] == [
          ("floor_yaw", 0.0, round(h1, 6)), ("floor_x", 0.0, -0.95), ("floor_y", 0.0, -0.55), ("floor_yaw", round(h1, 6), round(math.pi, 6)),
          ("floor_x", -0.95, -1.25)]
      and wr["steps"][0]["route"] == {"stop": "dock", "comes_in_m": 0.3, "clear": True}
      and wr["steps"][2]["route"] == {"stop": "away", "backs_out_m": 0.3, "comes_in_m": 0.3, "clear": True}
      and wr["steps"][2]["moves"][0]["joint"] == "floor_x" and wr["steps"][2]["moves"][0]["to"] == -0.95
      and wr["arm"]["stow"] == {"q": [0.0, -0.4, -0.3, 0.0, 0.7, 0.0], "from": "the initial positions of the maker's description (urdf/initial_positions.yaml: initial_positions)"}
      and wr["arm"]["frames"][0][1:7] == [0.0, -0.4, -0.3, 0.0, 0.7, 0.0] and wr["arm"]["frames"][-1][1:7] == [0.0, -0.4, -0.3, 0.0, 0.7, 0.0]
      and "comes in to stop dock along its heading from 0.3 m in front of it, and the boxes of its links and of the arms on it keep 2 mm" in sr_[wr["steps"][0]["check"]]["reason"],
      ([(x["operation"], x["state"], x["why"], x.get("route")) for x in wr["steps"]], [(m["joint"], m["from"], m["to"]) for m in wr["steps"][0]["moves"]],
       wr.get("arm", {}).get("stow"), sr_.get(wr["steps"][0]["check"], {}).get("reason")))
wc, sc = mobile_run("project_mobile_blocked", (0.75, 0.3), 0.45)
cc = {c["id"]: c for c in sc["checks"]}.get(wc["steps"][0]["check"]) or {}
check("system: when every route of a mobile robot to its stop comes within the clearance of another module (here the stop itself is in the "
      "bench), the straight route is kept and the row collides: the why names the module and the time, the check fails at that place",
      wc["steps"][0]["state"] == "collides" and "M01 (bench)" in wc["steps"][0]["why"] and " s into the operation" in wc["steps"][0]["why"]
      and wc["steps"][0]["route"] == {"stop": "dock", "straight": True, "clear": False} and wc["steps"][0]["meets"] == "M01 (bench)"
      and cc.get("status") == "fail" and cc["modules"][0] == "M01" and cc["select"]["t"] > 0 and cc["at_m"] is not None,
      ([(x["operation"], x["state"], x["why"], x.get("route")) for x in wc["steps"]], cc))
def two_arms(tag, roll, z):  # the arm of M02 on the bench and the arm of M03 hung from above (roll 180) or set upright
    d = json.loads(json.dumps(dj))
    d["modules"].append({**json.loads(json.dumps(dj["modules"][1])), "id": "M03", "name": "hang", "place": {"x": 1.05, "y": 0.15, "yaw_deg": 0},
                         "asset": {"robot": "x6", "at": {"x": 1.05, "y": 0.15, "z": z, "yaw_deg": 0, "roll_deg": roll}}})
    d["batch"] = {"item": "I01", "count": 1, "ends": [{"item": "I01", "seat": "S03"}]}
    d["operations"] = [{"id": "O01", "step": 1, "kind": "transfer", "text": "The bench arm sets the vial on the pad.", "item": "I01", "from": "S01", "to": "S02", "by": "M02"},
                       {"id": "O02", "step": 1, "kind": "transfer", "text": "The hanging arm sets it on the spare place.", "item": "I01", "from": "S02", "to": "S03", "by": "M03"}]
    q = TMP / f"project_arms_{tag}"
    shutil.copytree(pa / "pkg", q / "pkg")
    (q / "input" / "files").mkdir(parents=True)
    shutil.copy2(pa / "input" / "files" / "vial.step", q / "input" / "files" / "vial.step")
    keep = FLOW.status, FLOW.design
    FLOW.status = lambda p: {"model": "gpt", "modules": [{"id": "M01", "name": "doser", "kind": "new", "folder": None, "cad": None,
                                                          "sim": {"package": "pkg", "review": "pkg/review/review.html"}},
                                                         *({"id": m, "name": m, "kind": "existing", "folder": None, "cad": None, "sim": None} for m in ("M02", "M03"))]}
    FLOW.design = lambda p: d
    with contextlib.redirect_stdout(io.StringIO()):
        SY.run(q)
    FLOW.status, FLOW.design = keep
    return (RI.read_json(q / "system" / "scene.json"), RI.read_json(q / "system" / "workflow.json"),
            RI.read_json(q / "system" / "isaac" / "job" / "job.json")["entries"][-1])


sc7, wk7, e7 = two_arms("hung", 180, 0.55)
st7, ck7 = wk7["steps"], {c["id"]: c for c in sc7["checks"]}
rest7 = [c for c in sc7["checks"] if c["check"] == "arm_rest"]
check("system: every arm of a design carries the rows of its own module with its own frames: the arm of M02 and the arm of M03, hung from "
      "above (its base turned 180 deg about x), each plans its row with the other arm standing in its way at home, and the Isaac job carries both "
      "arms with their own holds; each arm at rest is checked against the modules, the other arm and the height of the space",
      [(s["operation"], s["by"], s["state"] in ("shown", "collides"), bool(s.get("arm"))) for s in st7] == [("O01", "M02", True, True), ("O02", "M03", True, True)]
      and "the arm finds no motion" not in " ".join(ck7[s["check"]]["reason"] for s in st7 if s["check"])
      and sc7["modules"][2]["asset"]["pose"][2][2] == -1.0
      and [a["module"] for a in wk7["arms"]] == ["M02", "M03"] and [h["arm"] for h in wk7["holds"]] == ["M02", "M03"]
      and [a["name"] for a in e7["arms"]] == ["M02_x6", "M03_x6"] and [h["arm"] for h in e7["holds"]] == ["M02_x6", "M03_x6"] and e7["assets"] == []
      and e7["arms"][1]["pose_m"] == sc7["modules"][2]["asset"]["pose"] and e7["arms"][1]["frames"] == wk7["arms"][1]["frames"]
      and [(c["modules"], c["status"]) for c in rest7] == [(["M02"], "pass"), (["M03"], "pass")] and "1 other arms at rest" in rest7[1]["reason"],
      ([(s["operation"], s["state"], s.get("why")) for s in st7], rest7, [a.get("module") for a in wk7.get("arms") or []]))
sc8, _, _ = two_arms("upright", 0, 0.85)
rest8 = {c["modules"][0]: c for c in sc8["checks"] if c["check"] == "arm_rest"}
check("system: an arm set upright under the ceiling reaches through it at home: its check fails before Isaac Sim and says to "
      "turn its base (roll_deg)", rest8["M03"]["status"] == "fail" and "above the space (900 mm)" in rest8["M03"]["reason"]
      and "roll_deg" in rest8["M03"]["reason"] and rest8["M02"]["status"] == "pass", rest8)

new = {p.name for p in TOOL.iterdir() if not p.name.startswith(".run.lock")} - IN_TOOL - {"__pycache__"}  # another run of the tool holds such a lock
check("the test wrote nothing into the tool folder", not new, new)

tw = TMP / "twin_problems"
(tw / "system").mkdir(parents=True)
(tw / "system" / "verification.json").write_text(json.dumps({"problems": [
    {"id": "PB01", "key": "k1", "severity": "fail", "back_to": {"stage": "cad", "module": "M03"}},
    {"id": "PB02", "key": "k2", "severity": "error", "back_to": {"stage": "concept"}}]}), encoding="utf-8")
fp = FLOW.found_problems(tw, [{"problem": "k1", "time": "t", "by": "person", "stage": "cad", "module": "M03", "action": "reply", "result": "applied"},
                              {"problem": "gone", "time": "t"}])
check("the problems the system found are given with or without requirements: how many, how many fail, where they lead back, what was sent for them",
      fp == {"count": 2, "fail": 1, "back_to": ["cad M03", "concept"], "sent": {"k1": [{"time": "t", "by": "person", "stage": "cad", "module": "M03",
                                                                                 "action": "reply", "result": "applied", "from": None, "of": None}]}}, fp)

kept = TMP / "kept_given" / "opus"
for sub in ("logs", "round0", "result", "work"):
    (kept / sub).mkdir(parents=True)
(kept / "logs" / "session.json").write_text(json.dumps({"flow": AF.FLOW, "step": "A10_given.step", "revision_mode": {"cad_revision_before_round0": True}}), encoding="utf-8")
(kept / "logs" / "round0_run.json").write_text("{}", encoding="utf-8")
(kept / "round0" / "NO_CHANGE").write_text("the given CAD stands", encoding="utf-8")
(kept / "result" / "DONE").write_text("", encoding="utf-8")
(kept / "A10_given.step").write_text("ISO-10303-21;", encoding="utf-8")
was_st = AF.state(kept)
k_ = AF.reopen_cad(kept, lambda *_: None)
check("a finished model whose given CAD round 0 kept as it was opens again as a CAD to review (chat0), so stage 2 takes the change asked for",
      was_st == "done" and AF.state(kept) == "chat0" and (kept / "round0" / f"NO_CHANGE_before_{k_}").exists()
      and (kept / f"result_before_{k_}").exists() and not (kept / "result").exists(), (was_st, AF.state(kept)))

print(json.dumps({"passed": sum(ok), "total": len(ok)}))
if all(ok):
    shutil.rmtree(TMP, ignore_errors=True)
else:
    print(f"fixture kept: {TMP}")
sys.exit(0 if all(ok) else 1)
