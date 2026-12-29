"""The queue of changes: what the person wants changed, written down while the agents work.

When the step that runs ends, the queue goes before anything else: the concept first, then the CAD and the models, all changes of one stage and
module together as one revision that changes as little as it can. The person can also stop the running step so that the queue goes first; the
stopped step is taken up again afterwards. Changes written while nothing runs wait for Apply now or for the end of the next step.
<project>/change_queue.json holds the queue, so it goes on when the page is closed or the viewer starts again. The loop of auto.py calls `step`.
"""
from __future__ import annotations

import json
import re
import threading
import time

import auto

FILE, STAGES, KEEP, LONGEST = auto.CHANGES, ("concept", "cad", "sim"), 30, 6000
SMALL = "Make the smallest change that settles this. Keep everything it does not touch as it is: its name, its shape, its place and its numbers."
MANY = "The person asks for {n} changes. Make them together, in one revision:\n\n"
WORDS = ("--fix", "--set", "--rebuild", "--edit")  # what the person chose on the page: run again as it was


def again(stage: str, args: list) -> list | None:
    """What takes a stopped step up again. None: its words go back into the queue, or the person decides again."""
    if {"--reply", "--proceed", "--confirm", "--keep", "--select"} & set(args):
        return None
    args = [a for a in args if a != "--restart"]  # what was made since then is kept
    return args + ["--retry"] * (stage in STAGES and "--retry" not in args and not set(WORDS) & set(args))


def takes(p: auto.Project, stage: str, module: str | None, stop: bool = False) -> tuple[list | None, str]:
    """The options a change of this step goes with now (`stop`: once the running step is stopped), or None and what it waits for."""
    t = next((t for t in p.todos if t.get("stage") == stage and (not module or t.get("module") in (None, module))), {})
    m = next((m for m in p.modules if m.get("id") == module), {})
    x = p.stage("concept") if stage == "concept" else m.get(stage) or {}
    if stage != "concept":
        if not m:
            return None, "gone"
        if p.applies("concept") and p.status("concept") != "done":
            return None, "concept"
    if t.get("kind") in ("proceed", "review"):
        return [], ""
    if stage == "concept" and x.get("status") in ("failed", "running" if stop else "failed") or stage == "cad" and m.get("state") == "failed0":
        return (None, "limit") if (t.get("resets") or 0) > time.time() else (["--retry"], "")
    if t.get("kind") == "reply":
        return None, "asks"
    if x.get("status") != "done":
        return None, "failed" if x.get("status") == "failed" else "made"
    drawn = {"concept": lambda: x.get("design"), "cad": lambda: m.get("needs_cad") and x.get("step") and m.get("folder") and not x["step"].startswith(m["folder"] + "/cad/"),
             "sim": lambda: not m.get("static") or x.get("record") or x.get("kinematics")}[stage]()
    return ([], "") if drawn else (None, "given")


def goes_on(p: auto.Project, s: dict) -> bool | None:
    """Whether a stopped step can be taken up again now; None when nothing of it is left to do."""
    if s["stage"] != "concept" and p.applies("concept") and p.status("concept") != "done":
        return False
    if set(WORDS) & set(s["args"]):
        return True
    if s["stage"] == "concept":
        return p.status("concept") in ("failed", "idle") or None
    if s["stage"] in STAGES:
        mine = [m for m in p.modules if s["module"] in (None, m.get("id")) and (m.get("needs_cad") if s["stage"] == "cad" else m.get("sim"))]
        left = [m for m in mine if ((m.get(s["stage"]) or {}).get("status") or "idle") in ("idle", "failed", *(["waiting"] if "--submit" in s["args"] else []))]
        ready = s["stage"] == "cad" or all((m.get("cad") or {}).get("status") in (None, "done") for m in left)
        return ready if left else None
    made = p.stage("system")
    if s["stage"] != "system":
        return True if made.get("status") == "done" and not made.get("stale") else None
    return all(p.status(k) == "done" for k in STAGES if p.applies(k)) if made.get("status") != "done" or made.get("stale") else None


class Queue:

    def __init__(self, host):
        self.host, self.lock, self.quiet = host, threading.RLock(), {}

    # ---- change_queue.json ----
    def kept(self, root) -> dict:
        try:
            kept = self.host.read_json(root / FILE)
        except (OSError, ValueError):
            kept = {}
        return {"items": [], "go": False, **kept}

    def write(self, root, doc: dict) -> None:
        left = doc.get("stopped") or any(x["state"] in ("waiting", "running") for x in doc["items"])
        old = [x["id"] for x in doc["items"] if x["state"] == "done"][:-KEEP]
        doc = {**doc, "items": [x for x in doc["items"] if x["id"] not in old], "go": bool(doc["go"] and left)}
        self.host.write_atomic(root / FILE, json.dumps({k: v for k, v in doc.items() if v is not None}, ensure_ascii=False).encode("utf-8"))
        self.quiet.pop(root.name, None)

    def auto(self, root) -> bool:
        """Whether the autopilot of this viewer runs the project."""
        return self.host.AUTO.here(self.host.AUTO.kept(root))

    def runs(self, root) -> dict | None:
        """The command of this viewer that runs in the project."""
        job = self.host.JOB.state()
        return job if job["running"] and job.get("project") == root.name else None

    def shown(self, root) -> dict:
        """What the page shows: the changes, each with what it waits for, and whether stopping the running step lets one go first."""
        doc, job = self.kept(root), self.runs(root)
        waiting = [x for x in doc["items"] if x["state"] == "waiting"]
        out = {k: doc.get(k) for k in ("items", "go", "until", "stopped")}
        if waiting:
            p = auto.Project(self.host, root)
            for x in waiting:
                args, why = takes(p, x["stage"], x["module"], bool(job))
                x["wait"] = why if args is None else ""
            mine = next((x for x in doc["items"] if x["state"] == "running"), None)  # a revision of the queue is stopped only for what goes with it or before it
            out["first"] = bool(job) and any(not x["wait"] and (not mine or STAGES.index(x["stage"]) < STAGES.index(mine["stage"]) or
                                                                (x["stage"], x["module"]) == (mine["stage"], mine["module"])) for x in waiting)
        return out

    def change(self, root, data: dict) -> dict:
        """What the person does on the page."""
        if data.get("first"):
            return self.stop_first(root)
        with self.lock:
            doc = self.kept(root)
            x = next((x for x in doc["items"] if x["id"] == data.get("id")), None)
            text = str(data.get("text") or "").strip()[:LONGEST]
            if "add" in data:
                stage, module = data["add"].get("stage"), data["add"].get("module")
                if stage not in STAGES or (stage == "concept") != (module is None) or module is not None and not re.fullmatch(r"M\d{2}", str(module)):
                    raise ValueError("bad step")
                if not text:
                    raise ValueError("a change needs words")
                doc["items"].append(self.item(doc, stage, module, text))
                doc["go"] = doc["go"] or self.host.JOB.busy() or self.auto(root) or bool(self.host.read_json(root / "project.json").get("running"))
            elif data.get("go"):
                doc |= {"go": True, "until": None}
            elif data.get("drop"):
                doc["stopped"] = None
            elif data.get("clear"):
                doc["items"] = [x for x in doc["items"] if x["state"] != "done"]
            elif x and x["state"] == "running":
                raise ValueError("This change is being applied now.")
            elif x:
                if data.get("remove"):
                    doc["items"].remove(x)
                elif text:
                    doc["go"] = doc["go"] or x["state"] == "failed"
                    x |= {"text": text, "state": "waiting"}
                    x.pop("why", None)
            self.write(root, doc)
        return self.shown(root)

    def item(self, doc: dict, stage: str, module: str | None, text: str) -> dict:
        return {"id": max([x["id"] for x in doc["items"]], default=0) + 1, "stage": stage, "module": module, "text": text, "time": auto.now(), "state": "waiting"}

    def back(self, doc: dict) -> None:
        """The changes that are being made wait again."""
        for x in doc["items"]:
            if x["state"] == "running":
                x["state"] = "waiting"
        doc["now"] = None

    # ---- the step that runs ----
    def began(self, root, stage: str, args: list) -> None:
        """A step started: what waits goes when it ends. A stopped step the person took up again is not taken up twice."""
        with self.lock:
            doc = self.kept(root)
            twice = (doc.get("stopped") or {}).get("stage") == stage and again(stage, args) is not None
            if twice or not doc["go"] and (doc.get("stopped") or any(x["state"] == "waiting" for x in doc["items"])):
                self.write(root, {**doc, "go": True, **({"stopped": None} if twice else {})})

    def hold(self, root) -> None:
        """The person pressed Stop: nothing goes by itself until the next step or Apply now."""
        with self.lock:
            doc = self.kept(root)
            if doc["go"] or doc.get("now"):
                self.back(doc)
                self.write(root, {**doc, "go": False})

    def stop_first(self, root) -> dict:
        """Stops the running step, so that the queue goes first. Words that were on their way go back into the queue."""
        job, spec = self.runs(root), self.host.JOB.spec
        if not job:
            raise ValueError("The running step was not started from this page, so it cannot be stopped here.")
        with self.lock:
            doc, args = self.kept(root), spec["args"]
            mine, words = job.get("queue"), args[args.index("--reply") + 1] if "--reply" in args[:-1] else None
            self.back(doc)
            if not mine and not job.get("by") and words and job["stage"] in STAGES:
                doc["items"].insert(0, self.item(doc, job["stage"], job["module"], words))
            elif not mine and (args := again(job["stage"], args)) is not None and not (  # a first concept or CAD goes on with the change of it
                    job["stage"] in ("concept", "cad") and any(x["state"] == "waiting" and (x["stage"], x["module"]) == (job["stage"], job["module"]) for x in doc["items"])):
                doc["stopped"] = {"stage": job["stage"], "module": job["module"], "args": args, "parallel": spec["parallel"], "by_model": spec["by_model"]}
            self.write(root, {**doc, "go": True, "until": None})
        self.host.AUTO.cut(root)
        self.host.JOB.stop()
        self.host.fresh_status(root)
        return self.shown(root)

    # ---- called by the loop of the autopilot ----
    def mark(self, root) -> tuple:
        return tuple((root / f).stat().st_mtime if (root / f).is_file() else 0 for f in ("project.json", FILE))

    def step(self, root) -> bool:
        """Sends the next change of the queue, or takes the stopped step up again; whether it did something."""
        try:
            return self.turn(root)
        except (OSError, ValueError, LookupError, TypeError, AttributeError) as e:
            print(f"Queue of changes, {root.name}: {type(e).__name__}: {e}", flush=True)
            self.hold(root)
            return False

    def turn(self, root) -> bool:
        doc = self.kept(root)
        if doc.get("now"):
            return self.ended(root, doc)
        if not doc["go"] or time.time() < (doc.get("until") or 0) or self.host.AUTO.pending(root):
            return False
        seen = self.quiet.get(root.name)
        if seen and seen[0] == self.mark(root) and time.time() - seen[1] < auto.LOOK_S:
            return False
        self.host.fresh_status(root)
        p = auto.Project(self.host, root)
        if not p.P.get("running") and (self.send(p, doc) or self.take_up(p, doc)):
            return True
        self.quiet[root.name] = (self.mark(root), time.time())
        return False

    def send(self, p: auto.Project, doc: dict) -> bool:
        waiting = [x for x in doc["items"] if x["state"] == "waiting"]
        for stage, module in sorted({(x["stage"], x["module"]) for x in waiting}, key=lambda k: (STAGES.index(k[0]), k[1] or "")):
            if stage == "sim" and any((x["stage"], x["module"]) == ("cad", module) for x in waiting):
                continue
            args, _ = takes(p, stage, module)
            if args is not None:
                mine = [x for x in waiting if (x["stage"], x["module"]) == (stage, module)]
                return self.start(p.root, stage, module, [*args, "--reply", self.words(doc, mine)], [x["id"] for x in mine])
        return False

    def words(self, doc: dict, mine: list) -> str:
        text = mine[0]["text"] if len(mine) == 1 else MANY.format(n=len(mine)) + "\n".join(f"{i}. {x['text']}" for i, x in enumerate(mine, 1))
        moved = mine[0]["stage"] != "concept" and any(x["stage"] == "concept" and auto.later(x.get("sent"), mine[0]["time"]) for x in doc["items"])
        return (auto.AFTER if moved else "") + text + "\n\n" + SMALL

    def take_up(self, p: auto.Project, doc: dict) -> bool:
        s = doc.get("stopped")
        on = goes_on(p, s) if s else False
        if on:
            return self.start(p.root, s["stage"], s["module"], s["args"], [], s)
        if s and on is None:
            with self.lock:
                self.write(p.root, {**self.kept(p.root), "stopped": None})
        return False

    def start(self, root, stage: str, module: str | None, args: list, ids: list, s: dict | None = None) -> bool:
        by = auto.NAME if s and self.auto(root) else None
        with self.lock:
            try:
                job = self.host.JOB.start(root, stage, module, args, by, (s or {}).get("parallel"), (s or {}).get("by_model"), queue=True)
            except (RuntimeError, OSError):
                return False
            doc = self.kept(root)
            for x in doc["items"]:
                if x["id"] in ids:
                    x |= {"state": "running", "sent": job["since"]}
            self.write(root, {**doc, "now": {"stage": stage, "module": module, "since": job["since"]}, **({"stopped": None} if s else {})})
        return True

    def ended(self, root, doc: dict) -> bool:
        """The command it started has ended: how that went for the changes it carried."""
        A, job, end = self.host.AUTO, doc["now"], self.host.JOB.ended.pop(root.name, None)
        if not end or end["since"] != job["since"]:  # the viewer was started again meanwhile
            self.host.fresh_status(root)
            if self.host.read_json(root / "project.json").get("running"):
                return False
            end = {"exit": 0, "result": None, "tail": [], **A.outcome(root, job)}
        hit, row = A.limit(root, job["since"], end["tail"]), A.decided(root, job) or {}
        ok = end["exit"] == 0 and (end["result"] or {}).get("ok") is not False
        why = (end["result"] or {}).get("message") or next((x.strip() for x in reversed(end["tail"]) if x.strip() and not x.startswith("{")), "")
        with self.lock:
            doc = self.kept(root)
            for x in doc["items"]:
                if x["state"] == "running":
                    x["state"] = "waiting" if hit or end.get("cut") else "done" if ok else "failed"
                    x |= {"same": True, "answer": row.get("answer")} if ok and row.get("result") == "no_change" else {}
                    x |= {"why": why[:400]} if x["state"] == "failed" else {}
            self.write(root, {**doc, "now": None, "until": A.over(hit["resets"]) if hit else None})
        return True
