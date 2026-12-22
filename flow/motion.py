from __future__ import annotations

import ast
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
from pathlib import Path

import review as REV
import run_interview as RI

HOME = Path("system") / "motion"
SCRIPT, SCHEMA = "motion.py", "shape.motion.v1"
CAP_USD, TURNS, TRIES, RUN_S = 3.0, 60, 2, 120
FLOOR = ("floor_x", "floor_y", "floor_yaw")
FLOOR_SPEED = {"floor_x": 0.5, "floor_y": 0.5, "floor_yaw": 0.5}
FLOOR_ACCEL = {"floor_x": 0.5, "floor_y": 0.5, "floor_yaw": 1.0}  # m/s², rad/s²: an estimate for a mobile base whose maker gives none
IMPORTS = {"__future__", "bisect", "collections", "copy", "dataclasses", "decimal", "enum", "fractions", "functools", "heapq", "itertools",
           "json", "math", "numbers", "numpy", "operator", "re", "statistics", "string", "sys", "textwrap", "typing"}
FORMAT = {
    "space": "the space of the design as the concept gives it (outline_m: its corners [x, y] in metres)",
    "modules": "id, name, place {x, y, yaw_deg}: the middle of its footprint; pose: 4x4 of its model in the space; box_m: [low, high] corners "
               "at rest; bodies [{name, box_m}]; joints [{name, type, axis, origin (in the space, at rest), lower, upper, velocity, home}]; "
               "steps: its own motion sequence [{operation, joint, to}]; floor_ok: true when it may move across the floor, else why not; "
               "floor_joints: the limits of its floor joints when it may",
    "seats": "key, module, body (the body it is on, or null), on (the item it is on, or null), at_m: its place in the space at rest",
    "items": "id, kind, shape, size_m, seat: where it stands when the batch starts",
    "rows": "the rows of the batch in order: n, operation, kind (move/act/...), text, by, module, item, from_seat, to_seat, motions, seconds",
    "need": "the operations to give moves: [{module, operation, rows, motions, joints}]; the steps of an operation are played at every one "
            "of its rows; motions: what the concept names for it; joints: the joints of the module that move and answer to those motions",
    "floor_joints": "floor_x, floor_y: metres along x and y of the space from where the module stands; floor_yaw: radians about the "
                    "vertical through its place; all start at 0",
}
PROMPT = """You write the motion of one laboratory design that its simulation assets do not carry out, for SHAPE, a flow that
designs laboratory automation and simulates it. The batch of the design has rows that a module with a model should carry
out, but the module's motion sequence has no step for them (`need` in the input). Write a Python script that gives those
rows their joint moves. The flow runs it every time the system is built and plays its steps like the module's own: the
same checks of collisions and of where every item ends up, the same Isaac Sim job. The script says what moves; it judges
nothing.

Read {input} (a path from the project folder; `format` in it says what each part holds) and the design files you need
(concept/design.json). Do not change any file and run nothing but commands that read files.

The script:
- Python 3.12, the standard library and numpy only (allowed imports: {imports}); it opens no file but its two arguments.
- `python motion.py input.json steps.json`: reads the first, writes the second.
- steps.json: {{"schema": "{schema}", "floor": [ids of the modules that move across the floor], "steps": [{{"module": "M03",
  "operation": "O07", "joint": "<joint>", "to": <metres or radians>, "speed": <m/s or rad/s, optional>, "wait_s": <optional>}}],
  "left": [{{"module": "M03", "operation": "O07", "why": "<why no joint of the module can carry it out>"}}]}}
- The steps of one operation run one after another in the order written, every time a row of it runs (`rows`); a joint
  goes from where it stands to `to`, then swings about `to` when the step has `wave` ({{"amplitude": <m or rad>,
  "frequency_hz": <Hz>, "seconds": <s>}}: a vibration, a shake). Give each operation of `need` its steps once. Use only
  joints the module has (not a fixed one), within their limits, and only for a module and operation of `need`. An
  operation that names motions (`motions`) may move only the joints listed with it (`joints`), and the floor joints of a
  module in `floor`: when that list is empty, the joint of its motion is fixed or missing, and no other joint stands in
  for it; such an operation goes into `left`.
- `floor`: only for a module that the design says moves across the space (a mobile robot, a cart, a shuttle) and whose
  `floor_ok` is true. It then has the joints floor_x, floor_y and floor_yaw (`floor_joints`); what stands on its seats goes
  with it.
- Work every target out from the input (the places of the seats, modules and joints), never from numbers of this case
  alone, so that the script still holds when a module is changed and the system is built again.
- A row that no joint of its module can carry out goes into `left` with the reason; do not invent a joint or a motion the
  design does not have.{feedback}

Answer with the script only, in one ```python block.
"""


def enabled() -> bool:
    return os.environ.get("SHAPE_MOTION", "off").strip().lower() in ("on", "1", "true", "yes")


def on() -> bool:
    return enabled() and REV.enabled()


def version(p: Path) -> str | None:
    f = Path(p) / HOME / SCRIPT
    return hashlib.sha256(f.read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:12] if f.is_file() else None


def active(p: Path) -> str | None:
    return version(p) if enabled() else None


def forget(p: Path) -> bool:
    home = Path(p) / HOME
    if not home.exists():
        return False
    shutil.rmtree(home)
    return True


def imports_ok(code: str) -> str | None:
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return f"syntax error, line {e.lineno}: {e.msg}"
    for n in ast.walk(tree):
        names = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""] if isinstance(n, ast.ImportFrom) else []
        bad = [x for x in names if x.split(".")[0] not in IMPORTS]
        if bad:
            return f"import of {', '.join(bad)} (allowed: {', '.join(sorted(IMPORTS))})"
        if isinstance(n, ast.Name) and n.id in ("eval", "exec", "compile", "__import__"):
            return f"{n.id} is not allowed"
    return None


def checked(doc, need: set, joints: dict, floor_ok: dict, named: dict | None = None) -> dict:
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        return {"floor": [], "steps": [], "left": [], "rejected": [], "error": f"steps.json is not a {SCHEMA} document"}
    floor, rejected = [], []
    for mid in doc.get("floor") or []:
        if floor_ok.get(mid) is True:
            floor.append(mid)
        else:
            rejected.append({"floor": mid, "why": floor_ok.get(mid) or f"{mid} is not a module with a model"})
    steps = []
    for s in doc.get("steps") or []:
        if not isinstance(s, dict):
            continue
        mid, op, name, to = s.get("module"), s.get("operation"), s.get("joint"), s.get("to")
        j = None if name in FLOOR and mid not in floor else (joints.get(mid) or {}).get(name)
        lim, room = (j or {}).get("limits") or {}, (named or {}).get((mid, op))
        speed, wait = s.get("speed"), s.get("wait_s")
        why = (f"{mid} {op} is not an operation to give moves" if (mid, op) not in need else
               f"{mid} has no joint {name}" if not j or (j.get("type") or "fixed") == "fixed" else
               (f"{op} names {', '.join(room['motions'])}, which " + (f"{', '.join(room['joints'])} carry" if room["joints"] else "no joint of the model that moves carries")
                + f"; {name} does not stand in for it (the operation goes into `left`)") if room and name not in room["joints"] and name not in FLOOR else
               "`to` is not a number" if not isinstance(to, (int, float)) or not math.isfinite(to) else
               f"{to:g} lies outside the limits of {name}" if j["type"] != "continuous" and any(
                   isinstance(v, (int, float)) and c(to, v) for v, c in ((lim.get("lower"), lambda a, b: a < b - 1e-9), (lim.get("upper"), lambda a, b: a > b + 1e-9))) else
               "`speed` must be a positive number" if speed is not None and not (isinstance(speed, (int, float)) and speed > 0) else
               "`wait_s` must be a number of seconds, 0 or more" if wait is not None and not (isinstance(wait, (int, float)) and wait >= 0) else
               wave_bad(s.get("wave"), to, lim, j["type"]) if s.get("wave") is not None else None)
        if why:
            rejected.append({"step": s, "why": why})
        else:
            steps.append({"module": mid, "operation": op, "joint": name, "to": float(to), **({"speed": float(speed)} if speed else {}),
                          **({"wait_s": float(wait)} if wait else {}),
                          **({"wave": {k: float(s["wave"][k]) for k in ("amplitude", "frequency_hz", "seconds")}} if s.get("wave") else {})})
    left = [{"module": x.get("module"), "operation": x.get("operation"), "why": str(x.get("why") or "")[:400]}
            for x in doc.get("left") or [] if isinstance(x, dict) and (x.get("module"), x.get("operation")) in need]
    return {"floor": floor, "steps": steps, "left": left, "rejected": rejected, "error": None}


def wave_bad(w, to, lim: dict, kind: str) -> str | None:
    if not isinstance(w, dict) or not all(isinstance(w.get(k), (int, float)) and math.isfinite(w[k]) and w[k] > 0 for k in ("amplitude", "frequency_hz", "seconds")):
        return "`wave` needs amplitude, frequency_hz and seconds, each a number above 0"
    lo, hi = lim.get("lower"), lim.get("upper")
    if kind != "continuous" and ((isinstance(lo, (int, float)) and to - w["amplitude"] < lo - 1e-9) or (isinstance(hi, (int, float)) and to + w["amplitude"] > hi + 1e-9)):
        return f"the wave of {w['amplitude']:g} about {to:g} leaves the limits of the joint"
    return None


def run_script(home: Path) -> tuple[dict | None, str | None]:
    code = (home / SCRIPT).read_text(encoding="utf-8")
    bad = imports_ok(code)
    if bad:
        return None, f"the script was not run: {bad}"
    out = home / "steps.json"
    out.unlink(missing_ok=True)
    try:
        r = subprocess.run([str(RI.PY), "-I", SCRIPT, "input.json", "steps.json"], cwd=str(home), env=RI.clean_env(), capture_output=True,
                           timeout=RUN_S, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, f"the script did not finish: {type(e).__name__}"
    if r.returncode:
        return None, f"the script ended with {r.returncode}: {r.stderr.decode('utf-8', 'replace').strip()[-800:]}"
    try:
        return json.loads(out.read_text(encoding="utf-8")), None
    except (OSError, ValueError) as e:
        return None, f"the script wrote no readable steps.json ({type(e).__name__})"


def uncovered(got: dict | None, need: set) -> list:
    done = {(s["module"], s["operation"]) for s in (got or {}).get("steps") or []} | {(x["module"], x["operation"]) for x in (got or {}).get("left") or []}
    return sorted(need - done)


def code_of(text: str | None) -> str | None:
    m = re.search(r"```python\s*\n(.*?)```", text or "", re.S)
    return m.group(1).strip() + "\n" if m else None


def session(p: Path, model: str, said: list, log=print) -> str | None:
    home = Path(p) / HOME
    prompt = PROMPT.format(input=HOME.joinpath("input.json").as_posix(), imports=", ".join(sorted(IMPORTS)), schema=SCHEMA,
                           feedback=("\n\nThe script of the last session (system/motion/motion.py) is to be fixed:\n- " + "\n- ".join(said)) if said else "")
    n = len(list(home.glob("session_*.json"))) + 1
    log(f"Motion script: a new {model} session writes system/motion/{SCRIPT} (at most {CAP_USD:g} USD)")
    answer, cost, err = REV._ask(p, model, prompt, home / f"session_{n}.json", cap=CAP_USD, turns=TURNS)
    code = code_of(answer)
    RI.write_json(home / f"session_{n}.json", {"time": RI.now(), "model": RI.MODELS.get(model), "cost_usd": cost, "error": err,
                                               "prompt": prompt, "answer": answer})
    if code:
        (home / SCRIPT).write_text(code, encoding="utf-8")
    return None if code else err or "the session's answer has no python block"


def told(got: dict | None, want: set) -> list:
    said = [f"The script that lies there failed: {got['error']}"] if got and got.get("error") else []
    if got and got.get("rejected"):
        said.append("Not used: " + "; ".join(f"{x.get('step') or x.get('floor')}: {x['why']}" for x in got["rejected"][:12]))
    rest = uncovered(got, want)
    if got and rest:
        said.append("Not covered (neither steps nor `left`): " + ", ".join(f"{m} {o}" for m, o in rest))
    return said


def fix(p: Path, words: str, model: str, log=print) -> str | None:
    home = Path(p) / HOME
    if not (home / "input.json").is_file():
        return "the design has no motion script and no operation that needs one: there is nothing to change"
    if not on() or model not in RI.MODELS:
        return ("the motion add-on is off (SHAPE_MOTION=on turns it on)" if not enabled() else "the review agents are off (SHAPE_REVIEW)"
                if not on() else f"unknown model {model}")
    try:
        last = RI.read_json(home / "checked.json")
    except (OSError, ValueError):
        last = None
    need = json.loads((home / "input.json").read_text(encoding="utf-8")).get("need") or []
    return session(p, model, [f"The person asks: {words.strip()}", *told(last, {(x["module"], x["operation"]) for x in need})], log)


def prepare(p: Path, data: dict, need: list, joints: dict, floor_ok: dict, model: str, log=print) -> dict | None:
    if not enabled():
        return None
    home, want = Path(p) / HOME, {(x["module"], x["operation"]) for x in need}
    named = {(x["module"], x["operation"]): x for x in need if x.get("motions")}
    if not (home / SCRIPT).is_file() and not (want and on() and model in RI.MODELS):
        return None
    home.mkdir(parents=True, exist_ok=True)
    text = json.dumps({**data, "need": need, "format": FORMAT}, indent=1, sort_keys=True, default=float)
    (home / "input.json").write_text(text, encoding="utf-8")
    key = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    try:
        st = RI.read_json(home / "state.json")
    except (OSError, ValueError):
        st = {}
    st = st if st.get("input") == key else {"input": key, "tries": 0}

    def once():
        raw, err = run_script(home) if (home / SCRIPT).is_file() else (None, None)
        return ({**checked(raw, want, joints, floor_ok, named), **({"error": err} if err else {})} if raw is not None or err else None)

    got = once()
    while uncovered(got, want) and on() and model in RI.MODELS and st["tries"] < TRIES:
        st["tries"] += 1
        RI.write_json(home / "state.json", st)
        log(f"Motion script: {len(uncovered(got, want))} operations of the batch have no step in their module's sequence (try {st['tries']} of {TRIES})")
        if session(p, model, told(got, want), log) is None:
            got = once()
    if got is None:
        return None
    got = {"schema": SCHEMA, "of": {"input": key, "script": version(p)}, **got, "uncovered": [{"module": m, "operation": o} for m, o in uncovered(got, want)]}
    RI.write_json(home / "checked.json", got)
    return got
