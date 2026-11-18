r"""Terminal questionnaire: the questions of kinematics.json and dynamics.json, one by one, in this window.

- The files keep their shape (rigid_interview.v1). Only `answer` and `text` of a question are written, right after each
  answer, so an interrupted interview goes on where it stopped. A file filled by hand is read the same way.
- Numbers are written as JSON numbers: the MCP rejects "0" or "[0, 0.2]" written as strings.
- A value may carry a unit (mm, cm, deg, °, g ...); it is turned into the question's unit and shown before it is kept.
- Numbering runs 1, 2, 3 ... over the round: kinematics first (all needed), then dynamics (optional).
- What was typed and the time on each question go to logs\terminal_round<k>.jsonl (not into the questionnaire).
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import textwrap
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

PARTS = ("kinematics", "dynamics")
YES = {"y", "yes"}
NO = {"n", "no"}
UNKNOWN = "unknown"
UNKNOWN_WORDS = {"unknown"}
QUIT = {"q", "quit"}
BACK = {"b", "back"}
CLEAR = {"-", "skip"}
PART_TEXT = {"kinematics": "kinematics · required", "dynamics": "dynamics · optional"}
STATUS_TEXT = {"inferred": "inferred by the agent", "pending": "unknown, not decided yet", "confirmed": "confirmed", "assumed": "assumed"}
TYPE_TEXT = {"prismatic": "linear (prismatic)", "revolute": "rotating (revolute)", "continuous": "endless rotation (continuous)",
           "fixed": "fixed"}
CTX_TEXT = {"model": "whole model", "leaves": "part count", "leaf_names": "part names (some)", "part_names": "part names (some)",
          "bbox_size_m": "size", "count": "how many", "names": "names", "type": "joint type", "parent": "parent body",
          "child": "child body", "children": "child bodies", "axis": "axis (STEP frame)", "origin_m": "point on the axis (m)",
          "origins_m": "point on the axis (m)", "bodies": "bodies"}
# the question's unit -> {unit typed after a number: factor}
CONV = {"m": {"m": 1.0, "mm": 1e-3, "cm": 1e-2},
        "rad": {"rad": 1.0, "deg": math.pi / 180, "°": math.pi / 180},
        "kg": {"kg": 1.0, "g": 1e-3},
        "kg/m^3": {"kg/m^3": 1.0, "kg/m3": 1.0, "g/cm^3": 1000.0, "g/cm3": 1000.0},
        "N": {"N": 1.0}, "N*m": {"N*m": 1.0, "Nm": 1.0, "N·m": 1.0},
        "m/s": {"m/s": 1.0, "mm/s": 1e-3}, "rad/s": {"rad/s": 1.0, "deg/s": math.pi / 180, "°/s": math.pi / 180}}
NUM = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
UNIT = r"g/cm\^?3|kg/m\^?3|mm/s|m/s|deg/s|°/s|rad/s|N\*m|N·m|Nm|mm|cm|deg|rad|kg|°|m|g|N"
TOKEN = re.compile(rf"({NUM})\s*({UNIT})?(?![A-Za-z])")
UNIT_HINT = {"m": "you may add mm or cm, e.g. 200mm", "rad": "for degrees add deg or °, e.g. 90deg", "kg": "you may add g, e.g. 250g"}


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def width() -> int:
    try:
        return max(72, min(118, shutil.get_terminal_size((100, 30)).columns - 2))
    except (OSError, ValueError):
        return 100


def dw(s: str) -> int:
    """display width in a console (wide characters take two columns)"""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def pad(s: str, w: int) -> str:
    return s + " " * max(0, w - dw(s))


def ask_line(prompt: str) -> str | None:
    """input(); None when the input ends (closed window, no console) or on Ctrl+C"""
    try:
        return input(prompt)
    except (EOFError, KeyboardInterrupt):
        print()
        return None


def fmt(v) -> str:
    if isinstance(v, bool):
        return "true (yes)" if v else "false (no)"
    if isinstance(v, float):
        return f"{v:.6g}"
    if isinstance(v, int):
        return str(v)
    if v is None:
        return "none"
    if isinstance(v, list):
        if all(isinstance(x, (int, float)) and not isinstance(x, bool) or x is None for x in v):
            return "[" + ", ".join(fmt(x) for x in v) + "]"
        return ", ".join(fmt(x) for x in v)
    if isinstance(v, dict):
        return ", ".join(f"{k} {fmt(x)}" for k, x in v.items())
    return str(v)


def has_answer(q: dict) -> bool:
    a = q.get("answer")
    if not (a is None or (isinstance(a, str) and not a.strip()) or (isinstance(a, list) and not a)):
        return True
    return q.get("kind") == "text" and bool(str(q.get("text") or "").strip())


def targets(q: dict) -> list:
    return list(q.get("targets") or ([q["target"]] if q.get("target") else []))


# ---------------- showing a question ----------------
def context_rows(ctx: dict) -> list[tuple[str, str]]:
    if not isinstance(ctx, dict):  # an agent question may give its context as a list: show item by item
        rows = []
        for i, val in enumerate(ctx if isinstance(ctx, list) else [ctx], 1):
            rows.append((f"item {i}", "" if isinstance(val, dict) else fmt(val)))
            if isinstance(val, dict):
                rows += [("  " + k2, v2) for k2, v2 in context_rows(val)]
        return rows
    rows = []
    names, origins = ctx.get("names"), ctx.get("origins_m")
    paired = isinstance(names, list) and isinstance(origins, list) and len(names) == len(origins) and len(names) > 1
    for key, val in ctx.items():
        label = CTX_TEXT.get(key, key)
        if key == "type":
            rows.append((label, TYPE_TEXT.get(val, str(val))))
        elif key == "bbox_size_m" and isinstance(val, list):
            rows.append((label, " × ".join(fmt(x) for x in val) + " m"))
        elif key == "origins_m" and paired:
            rows.append((label, "   ".join(f"{n} {fmt(o)}" for n, o in zip(names, origins, strict=False))))
        elif isinstance(val, dict):
            rows.append((label, ""))
            rows += [("  " + k2, v2) for k2, v2 in context_rows(val)]
        else:
            rows.append((label, fmt(val)))
    return rows


def answer_form(q: dict) -> str:
    kind, unit = q.get("kind"), q.get("unit")
    if kind == "number":
        h = UNIT_HINT.get(unit)
        return f"one number, unit {unit}" + (f" ({h})" if h else "")
    if kind == "numbers":
        fields = q.get("fields") or []
        ex = {"limits": "e.g. -0.1 0.2   (in mm: -100mm 200mm)" if unit == "m" else "e.g. -0.5 1.2   (in degrees: -30deg 70deg)",
              "effort_velocity": "e.g. 20 0.1"}.get(q.get("rule"), "")
        return f"{len(fields)} numbers in this order: {', '.join(fields)} (unit {unit}). {ex}".strip()
    if kind == "text":
        return "free text (write in English)"
    return ""


def show(q: dict, n: int, total: int, part: str) -> None:
    w = width()
    bar = "=" * w
    print("\n" + bar)
    print(f"INTERVIEW QUESTION {n}/{total} ({PART_TEXT.get(part, part)}) :")
    for line in textwrap.wrap(q.get("question") or "", w - 2) or [""]:
        print("  " + line)
    print(bar)
    rows: list[tuple[str, str]] = []
    if q.get("kind") in ("choice", "confirm"):
        opts = q.get("options") or ["yes", "no"]
        rows.append(("options", "    ".join(f"{i}) {o}" for i, o in enumerate(opts, 1))))
    else:
        rows.append(("answer form", answer_form(q)))
    cur = q.get("current")
    if isinstance(cur, dict) and ("value" in cur or "status" in cur):
        rows.append(("current value", f"{fmt(cur.get('value'))}   · status: {STATUS_TEXT.get(cur.get('status'), cur.get('status'))}"))
    if targets(q):
        rows.append(("target", ", ".join(str(t) for t in targets(q))))
    ctx = context_rows(q.get("context") or {})
    if ctx:
        rows.append(("context", ""))
        rows += [("  " + k, v) for k, v in ctx]
    if q.get("why"):
        rows.append(("why asked", q["why"]))
    rows.append(("asked by", f"MCP rule ({q.get('rule')})" if q.get("asked_by") == "mcp" else "a question written by the agent"))
    rows.append(("question id", str(q.get("id"))))
    if has_answer(q):
        rows.append(("current answer", fmt(q.get("answer")) + (f'   note: "{q["text"]}"' if q.get("text") else "")))
    lw = 18
    for label, val in rows:
        lines = textwrap.wrap(str(val), max(30, w - lw - 2)) or [""]
        print("  " + pad(label, lw - 1) + " " + lines[0])
        for more in lines[1:]:
            print("  " + " " * lw + more)


# ---------------- reading an answer ----------------
def numbers(raw: str, unit: str | None, n: int, names: list[str]) -> tuple[list[float], bool]:
    s = raw.replace("−", "-").replace("~", " ").replace("–", " ")
    units = [u.strip() for u in (unit or "").split(",")] if unit else [""]
    if len(units) == 1:
        units = units * n
    vals, used, pos = [], [], 0
    for mt in TOKEN.finditer(s):
        gap = s[pos:mt.start()]
        if gap.strip(" ,;[]()/"):
            raise ValueError(f"cannot understand this part: '{gap.strip()}'")
        vals.append(float(mt.group(1)))
        used.append(mt.group(2) or "")
        pos = mt.end()
    if s[pos:].strip(" ,;[]()"):
        raise ValueError(f"cannot understand this part: '{s[pos:].strip()}'")
    if len(vals) != n:
        what = f"{n} numbers ({', '.join(names)})" if n > 1 else "one number"
        raise ValueError(f"{what} needed; got {len(vals)}.")
    if n > 1 and used[-1] and not any(used[:-1]) and len(set(units)) == 1:
        used = [used[-1]] * n  # "0 200 mm": the unit after the last number counts for all
    out, converted = [], False
    for v, u, want in zip(vals, used, units, strict=False):
        if u and u != want:
            f = CONV.get(want, {}).get(u)
            if f is None:
                raise ValueError(f"unit {u} cannot be used here (this field uses {want}).")
            v *= f
            converted = True
        v = round(v, 10)
        out.append(int(v) if v.is_integer() and abs(v) < 1e12 and not converted else v)
    return out, converted


def parse(q: dict, raw: str, items: list[tuple[str, dict]]):
    """(value to write into `answer`, how it is shown); ValueError with an English message when it cannot be used"""
    r = raw.strip()
    kind, rule, unit = q.get("kind"), q.get("rule"), q.get("unit")
    if r.lower() in UNKNOWN_WORDS or r == "?":
        return UNKNOWN, '"unknown" (this value stays open and is not asked again)'
    if kind in ("choice", "confirm"):
        opts = q.get("options") or ["yes", "no"]
        if r.isdigit() and 1 <= int(r) <= len(opts):
            return opts[int(r) - 1], f'"{opts[int(r) - 1]}"'
        low = r.lower().replace(" ", "")
        for o in opts:
            if low == str(o).lower().replace(" ", ""):
                return o, f'"{o}"'
        if kind == "confirm" and low in YES:
            return "yes", '"yes"'
        if kind == "confirm" and low in NO:
            return "no", '"no"'
        raise ValueError("choose one of the options: " + "   ".join(f"{i}) {o}" for i, o in enumerate(opts, 1)))
    if kind == "number":
        (v,), conv = numbers(r, unit, 1, ["value"])
        if rule in ("mass", "density") and v <= 0:
            raise ValueError("the value must be greater than 0.")
        if rule == "home":
            lim = limits_answer(q, items)
            if lim and not lim[0] <= v <= lim[1]:
                raise ValueError(f"the home position must lie inside the range answered in this round [{fmt(lim[0])}, {fmt(lim[1])}] (the MCP would reject it).")
        return v, f"{fmt(v)} {unit or ''}".strip() + (f"   (input '{r}' converted to {unit})" if conv else "")
    if kind == "numbers":
        fields = q.get("fields") or []
        vals, conv = numbers(r, unit, len(fields), fields)
        if rule == "limits" and not vals[0] < vals[1]:
            raise ValueError(f"{fields[0]} must be smaller than {fields[1]}.")
        if rule == "effort_velocity" and min(vals) <= 0:
            raise ValueError("both values must be greater than 0 (write unknown if you do not know).")
        return vals, f"{fmt(vals)} {unit or ''}".strip() + (f"   (input '{r}' converted to {unit})" if conv else "")
    if kind == "text":
        return r, f'"{r}"'
    raise ValueError(f"this tool does not know the question kind ({kind}). Write the answer into the questionnaire file by hand.")


def limits_answer(q: dict, items: list[tuple[str, dict]]):
    """the numeric limits answered in this round for the same joints as this home question, if any"""
    tg = set(targets(q))
    for _, o in items:
        if o.get("rule") == "limits" and set(targets(o)) == tg and isinstance(o.get("answer"), list) and len(o["answer"]) == 2 \
                and all(isinstance(x, (int, float)) for x in o["answer"]):
            return o["answer"]
    return None


def doubt(q: dict, value) -> str | None:
    """a value that is allowed but often a slip of the unit"""
    vals = value if isinstance(value, list) else [value]
    if not all(isinstance(x, (int, float)) for x in vals):
        return None
    unit = q.get("unit") or ""
    if unit.startswith("rad") and any(abs(x) > 2 * math.pi + 1e-6 for x in vals) and q.get("rule") in ("limits", "home"):
        return f"The angle unit is rad. {fmt(vals)} rad is {', '.join(f'{x * 180 / math.pi:.0f}°' for x in vals)} (for degrees write e.g. 90deg)."
    if unit == "m" and any(abs(x) > 3 for x in vals) and q.get("rule") in ("limits", "home"):
        return f"The length unit is m. Is {fmt(vals)} m what you mean? (for mm write e.g. 200mm)"
    return None


# ---------------- the round ----------------
class Round:
    def __init__(self, md: Path, k: int):
        self.md, self.k = md, k
        self.rd = md / f"round{k}"
        self.files = {p: self.rd / f"{p}.json" for p in PARTS}
        self.docs = {p: json.loads(f.read_text(encoding="utf-8")) for p, f in self.files.items()}
        self.items = [(p, q) for p in PARTS for q in self.docs[p].get("questions") or []]
        self.logf = md / "logs" / f"terminal_round{k}.jsonl"
        # a sub-round reuses what is unchanged: dynamics questions the person left empty in an earlier interview of this
        # model, asked again with the same words, stay empty here (run_interview writes carried_skips.json)
        cf = self.rd / "carried_skips.json"
        self.carried = set(json.loads(cf.read_text(encoding="utf-8")).get("ids") or []) if cf.exists() else set()

    def save(self, part: str) -> None:
        f = self.files[part]
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_bytes(json.dumps(self.docs[part], ensure_ascii=False, indent=1).encode("utf-8"))
        os.replace(tmp, f)

    def log(self, **row) -> None:
        self.logf.parent.mkdir(parents=True, exist_ok=True)
        with open(self.logf, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"time": now(), "round": self.k, **row}, ensure_ascii=False) + "\n")

    def logged(self, event: str) -> bool:
        if not self.logf.exists():
            return False
        return any(json.loads(ln).get("event") == event for ln in self.logf.read_text(encoding="utf-8").splitlines() if ln.strip())

    def open_ids(self, part: str) -> list[int]:
        return [i for i, (p, q) in enumerate(self.items) if p == part and not has_answer(q)
                and not (p == "dynamics" and q.get("id") in self.carried)]

    def one(self, i: int, edit: bool) -> str:
        """ask question i; 'ok', 'back' or 'quit'"""
        part, q = self.items[i]
        total = len(self.items)
        show(q, i + 1, total, part)
        tips = ["unknown if you do not know", "b = previous question", "q = quit, answers are saved"]
        if has_answer(q):
            tips.insert(0, "Enter = keep the current answer")
        elif part == "dynamics":
            tips.insert(0, "Enter = skip")
        if part == "dynamics" and has_answer(q):
            tips.append("- = clear the answer")
        print("  [" + " · ".join(tips) + "]")
        t0 = time.time()
        while True:
            raw = ask_line("  answer > ")
            if raw is None:
                return "quit"
            r = raw.strip()
            if r.lower() in QUIT:
                return "quit"
            if r.lower() in BACK:
                return "back"
            if not r:
                if has_answer(q):
                    value, shown, kept = q.get("answer"), fmt(q.get("answer")), True
                    break
                if part == "dynamics":
                    self.log(event="skipped", n=i + 1, id=q.get("id"), part=part, sec=round(time.time() - t0, 1), edit=edit)
                    print("  → skipped (left empty)")
                    return "ok"
                print("  A kinematics question needs an answer. If you do not know, write unknown.")
                continue
            if part == "dynamics" and r.lower() in CLEAR:
                q["answer"], q["text"] = "", ""
                self.save(part)
                self.log(event="cleared", n=i + 1, id=q.get("id"), part=part, sec=round(time.time() - t0, 1), edit=edit)
                print("  → answer cleared (skipped)")
                return "ok"
            try:
                value, shown = parse(q, r, self.items)
            except ValueError as e:
                print(f"  please write it again: {e}")
                continue
            if (d := doubt(q, value)):
                again = ask_line(f"  check: {d} Keep it as typed? (y = keep · Enter = write again) > ")
                if again is None:
                    return "quit"
                if again.strip().lower() not in YES:
                    continue
            kept = False
            break
        print(f"  → answer = {shown}")
        if q.get("kind") == "text":
            text = value if isinstance(value, str) and value != UNKNOWN else (q.get("text") or "")
        else:
            before = q.get("text") or ""
            t = ask_line("  note (in your own words · optional · Enter = " + ("keep the current note" if before else "leave empty") + ") > ")
            if t is None:
                t = ""
            text = t.strip() or before
        if kept and text == (q.get("text") or ""):
            return "ok"
        q["answer"], q["text"] = value, text
        self.save(part)
        self.log(event="answer", n=i + 1, id=q.get("id"), part=part, raw=raw, answer=value, text=text,
                 sec=round(time.time() - t0, 1), edit=edit)
        return "ok"

    def walk(self, ids: list[int], edit: bool = False) -> bool:
        """ask the questions in ids in order (b goes back); False when the person stops"""
        j = 0
        while j < len(ids):
            res = self.one(ids[j], edit)
            if res == "quit":
                return False
            j = max(0, j - 1) if res == "back" else j + 1
        return True

    def summary(self) -> None:
        w = width()
        print("\n" + "=" * w)
        print(f"Round {self.k} answers · {len(self.items)} questions (K = kinematics, D = dynamics)")
        print("=" * w)
        for i, (p, q) in enumerate(self.items, 1):
            ans = fmt(q.get("answer")) if has_answer(q) and q.get("answer") not in ("", None) else \
                (f'"{q.get("text")}"' if has_answer(q) else ("(skipped earlier)" if q.get("id") in self.carried else
                                                         "(skipped)" if p == "dynamics" else "(blank)"))
            line = f"{i:>3} {'K' if p == 'kinematics' else 'D'}  {pad(str(q.get('id'))[:46], 46)}  {ans}"
            if q.get("text") and q.get("kind") != "text":
                line += f'   "{q["text"][:max(10, w - dw(line) - 6)]}"'
            print(line)
        print("-" * w)


def pick(raw: str, total: int) -> list[int]:
    """'3', '3,5', '3-5' -> zero-based indices; ValueError otherwise"""
    out = []
    for part in re.split(r"[,\s]+", raw.strip()):
        if not part:
            continue
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not m:
            raise ValueError(part)
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        if not (1 <= a <= b <= total):
            raise ValueError(part)
        out += list(range(a - 1, b))
    return out


def ask_round(md: Path, k: int, who: str) -> bool:
    """The terminal interview of round k. True when the person submits (every kinematics question has an answer);
    False when they stop (answers so far are saved in the files) or a file cannot be read."""
    try:
        R = Round(md, k)
    except json.JSONDecodeError as e:
        print(f"Cannot read the questionnaire (JSON error at line {e.lineno} column {e.colno}: {e.msg}). Fix the file and run the same command again.")
        return False
    nk = sum(1 for p, _ in R.items if p == "kinematics")
    nd = len(R.items) - nk
    w = width()
    print("\n" + "#" * w)
    print(f"Round {k} interview · {who} · {nk} kinematics questions (answer all) + {nd} dynamics questions (optional)")
    if (R.rd / "deferred.json").exists():
        cut = json.loads((R.rd / "deferred.json").read_text(encoding="utf-8"))
        print(f"  {len(cut.get('deferred') or [])} more questions come in a later questionnaire "
              f"(at most {cut.get('cap')} per questionnaire, the most important first).")
    print(f"  Review page (keep it open in a browser): {R.rd / 'review' / 'review.html'}")
    print(f"  Answers are saved right into these files: {R.files['kinematics'].name}, {R.files['dynamics'].name} ({R.rd})")
    print("  Type an option number or a value and press Enter. Then you may give your reason in the 'note' line (optional).")
    print("  unknown if you do not know · b = previous question · q = quit (answers are saved; run the same command to continue)")
    print("#" * w)
    R.log(event="start", who=who, open_kinematics=len(R.open_ids("kinematics")), open_dynamics=len(R.open_ids("dynamics")))
    if not R.walk(R.open_ids("kinematics")):
        R.log(event="stopped")
        print("\nStopped. Answers so far are saved. Run the same command to continue.")
        return False
    dyn = R.open_ids("dynamics")
    if dyn and not R.logged("dynamics_declined"):
        r = ask_line(f"\n{len(dyn)} dynamics questions are optional. "
                     "Answer them one by one now? (y = answer · Enter = leave all empty) > ")
        if r is None:
            R.log(event="stopped")
            return False
        if r.strip().lower() in YES:
            if not R.walk(dyn):
                R.log(event="stopped")
                print("\nStopped. Answers so far are saved. Run the same command to continue.")
                return False
        else:
            R.log(event="dynamics_declined", open_dynamics=len(dyn))
    while True:
        R.summary()
        missing = R.open_ids("kinematics")
        if missing:
            print(f"{len(missing)} blank kinematics questions: " + ", ".join(str(i + 1) for i in missing))
        r = ask_line("Number to edit (e.g. 3 or 2,5) · Enter = submit as it is · q = quit (saved) > ")
        if r is None or r.strip().lower() in QUIT:
            R.log(event="stopped")
            print("\nStopped. Answers so far are saved. Run the same command to continue.")
            return False
        if not r.strip():
            if missing:
                if not R.walk(missing):
                    R.log(event="stopped")
                    return False
                continue
            secs = 0.0
            if R.logf.exists():
                for ln in R.logf.read_text(encoding="utf-8").splitlines():
                    row = json.loads(ln) if ln.strip() else {}
                    secs += float(row.get("sec") or 0)
            R.log(event="submitted", answers=sum(1 for _, q in R.items if has_answer(q)), seconds_on_questions=round(secs, 1))
            print(f"\nSubmitting. About {secs / 60:.0f} minutes spent on the questions.")
            return True
        try:
            ids = pick(r, len(R.items))
        except ValueError:
            print(f"Cannot read the number: '{r.strip()}' (1-{len(R.items)})")
            continue
        if not R.walk(ids, edit=True):
            R.log(event="stopped")
            print("\nStopped. Answers so far are saved. Run the same command to continue.")
            return False


def terminal_seconds(md: Path, k: int) -> dict | None:
    """what the terminal log says about round k (for logs\\answers_round<k>\\received.json)"""
    f = md / "logs" / f"terminal_round{k}.jsonl"
    if not f.exists():
        return None
    rows = [json.loads(ln) for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip()]
    ans = [r for r in rows if r.get("event") == "answer"]
    return {"log": f.name, "answers_typed": len(ans), "edits": sum(1 for r in ans if r.get("edit")),
            "seconds_on_questions": round(sum(float(r.get("sec") or 0) for r in rows), 1),
            "submitted": any(r.get("event") == "submitted" for r in rows)}
