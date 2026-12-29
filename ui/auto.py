"""Autopilot: the viewer's server takes each step of a project for the person.

It accepts what the agents propose, submits the proposed answers, starts the next stage, tests in Isaac Sim where it can, and sends the
recommended fixes. Words that only a person could write come from a stand-in agent (flow/proxy.py). Every command it starts is recorded as
by "autopilot". It goes on when the page is closed or shows another project; the projects of one viewer take turns, one command at a time.
<project>/autopilot.json holds what the person chose and, in `run`, how far it is, so it goes on from there when the viewer starts again.
With `once` it takes one round only: it sends the fixes of the problems found, takes the steps up to the next check of the system, and stops.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

try:
    import msvcrt
except ImportError:
    import fcntl
    msvcrt = None

NAME, FILE, DID, CHANGES = "autopilot", "autopilot.json", "autopilot_did.jsonl", "change_queue.json"  # CHANGES: the queue of changes.py
EVERY_S, LOOK_S, WAIT_S, SAME = 2, 60, 1800, 4
CAD_WAIT_H = 12  # how long it waits for the maker's CAD files that only a person can download
ORDER = {"concept": 0, "sim": 1, "cad": 2, "motion": 3}
FACTS = "Facts the person gave:"
AFTER = ("This change was written before the concept changed in this same round. Look first at what the concept gives this module now "
         "(`tools/concept.json`: its motions, connections, operations and components; `tools/seats.json`: the items that stand in it; each where "
         "it is there). Where what is asked here (a connection, a seat, an operation) is no longer in the concept, do not make it: take what "
         "your record says of it out, and say so.\n\n")
ELSEWHERE = "Autopilot runs in the viewer where it was turned on. Turn it on here to go on."
LIMIT = re.compile(r"usage limit of the plan(?: until (\d+))?")


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def later(a, b) -> bool:
    """Whether the time `a` is after `b`; both as they stand in the records."""
    try:
        return datetime.fromisoformat(str(a)).timestamp() > datetime.fromisoformat(str(b)).timestamp()
    except ValueError:
        return False


class Project:
    """One project as the page shows it."""

    def __init__(self, host, root):
        self.host, self.root, self.P = host, root, host.read_json(root / "project.json")
        self.entry, self.modules = self.P.get("entry") or "workflow", self.P.get("modules") or []
        self.todos = self.P.get("todos") or []

    def stage(self, key: str) -> dict:
        return (self.P.get("stages") or {}).get(key) or {"status": "idle"}

    def status(self, key: str) -> str:
        return self.stage(key).get("status") or "idle"

    def plans(self) -> bool:
        return self.entry in ("cad", "photos") and (self.P.get("goal") or "twin") == "twin"

    def applies(self, key: str) -> bool:
        if self.entry == "workflow":
            return True
        if key == "concept":
            return self.plans()
        return key != "cad" or self.entry != "cad" or any(m.get("cad") and (m["cad"].get("revise") or m["cad"].get("status") != "done") for m in self.modules)

    def held(self, t: dict) -> bool:
        return bool(t.get("request")) and t.get("stage") == "concept" and any(self.applies(k) and self.status(k) != "done" for k in ("cad", "sim"))

    def spent(self) -> float:
        return sum((x or {}).get("cost_usd") or 0 for x in [self.stage("concept"), *(m.get(k) for m in self.modules for k in ("cad", "sim"))])

    def refuses(self, stage: str) -> str:
        opened = self.status("concept") != "done"
        if stage != "concept" and self.entry == "workflow" and opened and any(m.get("cad") or m.get("sim") for m in self.modules):
            return "stage 1 is open again"
        if stage in ("system", "isaac") and self.plans() and opened:
            return "the plan of the equipment (stage 1) is not accepted yet"
        if stage == "system" and any(t.get("plan") for t in self.todos):
            return "the motion steps of the plan are not in every model yet"
        return ""

    def read(self, rel: str | None) -> dict:
        try:
            return self.host.read_json(self.root / rel) if rel else {}
        except (OSError, ValueError):
            return {}

    def decisions(self) -> list[dict]:
        try:
            return [json.loads(x) for x in (self.root / "decisions.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        except (OSError, ValueError):
            return []


class Fixes:
    """The problems the checks of the system found, and one round of changes for them: what the Problems page sends with Send all fixes."""

    def __init__(self, p: Project):
        system = p.stage("system")
        found = p.read(system.get("verification"))
        self.rows, self.made, self.said = found.get("problems") or [], found.get("time"), p.decisions()
        self.sent = (system.get("problems") or {}).get("sent") or {}
        info = (system.get("isaac") or {}).get("diagnosis") or {}
        self.doc = p.read(info.get("file")) if info.get("current") else {}
        kept = p.read(info["file"].rsplit("/", 1)[0] + "/answers.json") if self.doc else {}
        self.answers = {x.get("question"): str(x.get("text") or "").strip() for x in kept.get("answers") or []}
        mine = [d for d in self.said if (d.get("diagnosis") or {}).get("of") == (self.doc.get("of") or {}).get("system") and str(d.get("time")) >= str(self.doc.get("time"))]
        self.aside = {i for d in mine if d.get("action") == "diagnosis_dismiss" for i in d["diagnosis"].get("entries") or []}

    def fix(self, q: dict) -> dict | None:
        entry = next((e for e in self.doc.get("entries") or [] if q.get("key") and q["key"] in (e.get("problems") or [])), None)
        if not entry:
            return q.get("fix")
        ask, lead = entry.get("request"), entry["problems"][0] == q["key"]
        if entry["id"] in self.aside or (entry.get("cause") or {}).get("origin") == "tool" or (ask and not lead):
            return None
        return {"stage": ask["stage"], "module": ask.get("module"), "text": ask.get("text"), "diagnosis": entry["id"], "keys": entry["problems"],
                "facts": [f"- {x['text']} {self.answers[x['id']]}" for x in entry.get("questions") or [] if self.answers.get(x["id"])]} if ask else q.get("fix")

    def fresh(self, q: dict) -> list[dict]:
        key = q.get("key")
        rows = (self.sent.get(key) or q.get("sent") or []) + [d for d in self.said if "+" in str(d.get("problem") or "") and key in str(d["problem"]).split("+")]
        return [x for x in rows if not self.made or later(x.get("time"), self.made)]

    def plan(self) -> list[dict]:
        groups: dict = {}

        def add(stage, module, q, text, fix=None):
            g = groups.setdefault((stage, module), {"stage": stage, "module": module, "parts": {}, "keys": [], "entries": []})
            g["parts"].setdefault(q.get("id") or q.get("key"), text)
            for key in ((fix.get("keys") or [q["key"]] * bool(q.get("key"))) if fix else []) + ([q["key"]] if not fix and q.get("key") else []):
                if key not in g["keys"]:
                    g["keys"].append(key)
            if fix and fix.get("diagnosis") and fix["diagnosis"] not in g["entries"]:
                g["entries"].append(fix["diagnosis"])

        def ends(q):
            for m in [x["module"] for x in q.get("also") or [] if x.get("stage") == "cad" and x.get("module")]:
                add("cad", m, q, f"The concept changes in this same round for problem {q.get('id') or q.get('key')}: {str(q.get('reason') or '').strip()} "
                    f"When the concept gives the connection anew, draw the end of {m} as it stands there now; when the concept no longer has the connection, "
                    f"take the end of {m} and what its record says of the connection out. Change only what this needs and keep everything else as it is.")
        for q in self.rows:
            f = self.fix(q)
            if f and f.get("paid") is not False and f.get("stage") in ORDER and (f.get("text") or "").strip() and not self.fresh(q):
                text = f["text"].strip()
                add(f["stage"], f.get("module"), q, text + (f"\n\n{FACTS}\n" + "\n".join(f["facts"]) if f.get("facts") and FACTS not in text else ""), f)
                if f["stage"] == "concept" and q.get("kind") == "change_request":
                    ends(q)
        for q in self.rows:
            if q.get("kind") == "change_request" and (q.get("fix") or {}).get("stage") == "concept":
                stages = {x.get("stage") for x in self.fresh(q)}
                if "concept" in stages and "cad" not in stages:
                    ends(q)
        for q in self.rows:  # a fix without words (the model built again) costs no session; a change of the same step does it too
            f = self.fix(q)
            if f and f.get("paid") is False and f.get("args") and f.get("stage") in ORDER and not self.fresh(q):
                g = groups.setdefault((f["stage"], f.get("module")), {"stage": f["stage"], "module": f.get("module"), "parts": {}, "keys": [], "entries": [], "args": f["args"]})
                if "args" in g:
                    g["parts"][q.get("id") or q.get("key")] = ""
        # The model of a module whose CAD changes, and the motion script, read what changes in this round: they are left for the next one.
        go = [g for (stage, module), g in groups.items() if not (stage == "sim" and ("cad", module) in groups)
              and not (stage == "motion" and any(s in ("cad", "sim") for s, _ in groups))]
        out = []
        for g in sorted(go, key=lambda g: ORDER[g["stage"]]):
            parts = list(g["parts"].items())
            text = parts[0][1] if len(parts) == 1 else (f"This change answers {len(parts)} problems of the system check at once: make one change that settles all of them.\n\n"
                                                        + "\n\n".join(f"{i}. Problem {k}: {v}" for i, (k, v) in enumerate(parts, 1)))
            out.append({"ids": list(g["parts"]), "stage": g["stage"], "module": g["module"], "state": "waiting",
                        "args": g.get("args") or ["--reply", text, *(["--problem", "+".join(g["keys"])] if g["keys"] else []), *(["--diagnosis", "+".join(g["entries"])] if g["entries"] else [])]})
        return out


class Autopilot:

    def __init__(self, host):
        self.host, self.lock, self.acted, self.quiet, self.held = host, threading.RLock(), {}, {}, None

    # ---- autopilot.json ----
    def home(self) -> str:
        return str(self.host.CFG.projects)

    def kept(self, root) -> dict:
        try:
            kept = self.host.read_json(root / FILE)
        except (OSError, ValueError):
            kept = {}
        return {"on": False, "cycles": 3, "used": 0, "cad_wait_h": CAD_WAIT_H, **kept}

    def here(self, doc: dict) -> bool:
        return doc["on"] and doc.get("at") == self.home()

    def shown(self, root) -> dict:
        """What the page shows: without the words of the changes it sends."""
        doc = self.kept(root)
        run, mine = doc.pop("run", None) or {}, self.here(doc)
        if doc["on"] and not mine:
            doc |= {"on": False, "why": ELSEWHERE}
        if later := [x for x in doc.pop("later", None) or [] if x["at"] == self.home()]:
            doc["later"] = later
        batch = run.get("batch")
        return {**doc, **({"until": run["until"]} if mine and run.get("until") else {}), **({"cad_until": self.patience(root, doc, run)} if mine and run.get("asked") else {}),
                **({"batch": {**batch, "active": mine and batch["active"], "items": [{k: x.get(k) for k in ("ids", "stage", "module", "state")} for x in batch["items"]]}} if batch else {})}

    def write(self, root, doc: dict) -> None:
        self.host.write_atomic(root / FILE, json.dumps(doc, ensure_ascii=False).encode("utf-8"))

    def change(self, root, data: dict) -> dict:
        """What the person set on the page; turning it on starts a new count."""
        with self.lock:
            doc = self.kept(root)
            was = self.here(doc)
            for key, most in (("cycles", 20), ("parallel", 16), ("cad_wait_h", 168)):
                if isinstance(data.get(key), (int, float)):
                    doc[key] = max(0, min(int(data[key]), most))
            if self.host.flow_models().valid(data.get("model")):
                doc["model"] = data["model"]
            if "effort" in data:
                doc["effort"] = data["effort"] if data["effort"] in self.host.flow_models().EFFORTS else None
            if "cap_usd" in data:
                doc.pop("cap_usd", None)
                if isinstance(data["cap_usd"], (int, float)) and data["cap_usd"] > 0:
                    doc["cap_usd"] = round(float(data["cap_usd"]), 2)
            if "on" in data:
                doc["on"] = bool(data["on"])
            if "on" in data and doc["on"]:
                doc = {k: v for k, v in doc.items() if k not in ("why", "time", "once")} | {"at": self.home()} | ({"once": True} if data.get("once") else {}) | ({} if was else {"used": 0, "run": {}})
                self.quiet.pop(root.name, None)
            elif data.get("why") and not doc["on"]:
                doc |= {"why": str(data["why"])[:400], "time": now()}
            self.write(root, doc)
        return self.shown(root)

    def put_off(self, root, data: dict) -> dict:
        """A step the usage limit stopped, to go on with by itself when the limit is over; without `until`, the word is taken back."""
        stage, module = data.get("stage"), data.get("module")
        if stage not in ("concept", "cad", "sim") or module is not None and not re.fullmatch(r"M\d{2}", str(module)):
            raise ValueError("bad step")
        with self.lock:
            doc = self.kept(root)
            later = [x for x in doc.pop("later", None) or [] if (x["stage"], x["module"]) != (stage, module)]
            if data.get("until"):
                later.append({"stage": stage, "module": module, "until": float(data["until"]), "at": self.home()})
            self.write(root, {**doc, **({"later": later} if later else {})})
        return self.shown(root)

    def go_on(self, root, later: dict) -> bool:
        """Goes on with a step that was put off, when the limit is still what it waits for."""
        self.host.fresh_status(root)
        step = {k: later[k] for k in ("stage", "module")}
        waits = any(t.get("kind") == "resume" and t.get("limit") == "usage" and (t.get("resets") or 0) <= time.time() and step.items() <= t.items()
                    for t in self.host.read_json(root / "project.json").get("todos") or [])
        if waits:
            try:
                self.host.JOB.start(root, *step.values(), ["--retry"])
            except RuntimeError:
                return False
        self.put_off(root, step)
        return waits

    def wake(self, root) -> None:
        """Another agent has its own limit: the wait for the old one is over."""
        if (self.kept(root).get("run") or {}).get("until"):
            self.note(root, until=None)

    def note(self, root, **run) -> None:
        with self.lock:
            doc = self.kept(root)
            doc["run"] = {k: v for k, v in {**(doc.get("run") or {}), **run}.items() if v is not None}
            self.write(root, doc)

    def did(self, root, **row) -> None:
        (root / "logs").mkdir(exist_ok=True)
        with open(root / "logs" / DID, "a", encoding="utf-8") as f:
            f.write(json.dumps({"time": now(), **row}, ensure_ascii=False) + "\n")

    def told(self, root) -> list[dict]:
        """The last things it did, for the alerts of the page."""
        try:
            return [json.loads(x) for x in (root / "logs" / DID).read_text(encoding="utf-8").splitlines()[-20:]]
        except (OSError, ValueError):
            return []

    def stop(self, root, why: str) -> bool:
        with self.lock:
            self.write(root, {**self.kept(root), "on": False, "why": why[:400], "time": now()})
        return True

    # ---- the loop ----
    def loop(self) -> None:
        while True:
            time.sleep(EVERY_S)
            try:
                self.turn()
            except Exception as e:  # noqa: BLE001  one bad file does not end it for the other projects
                print(f"Autopilot: {type(e).__name__}: {e}", flush=True)

    def drives(self) -> bool:
        """Of several viewers of one folder, the first one takes the steps, for as long as it runs."""
        if not self.held:
            f = open(Path(tempfile.gettempdir()) / f"shape_autopilot_{hashlib.sha256(self.home().lower().encode()).hexdigest()[:16]}.lock", "a+b")
            try:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1) if msvcrt else fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.held = f
            except OSError:
                f.close()
        return bool(self.held)

    def turn(self) -> bool:
        """One step of the project that waited longest; nothing while a command of this viewer runs."""
        if self.host.JOB.busy():
            return False
        roots = {f.parent for name in (FILE, CHANGES) for f in self.host.CFG.projects.glob(f"*/{name}") if (f.parent / "project.json").is_file()}
        if not roots or not self.drives():
            return False
        for root in sorted(roots, key=lambda r: self.acted.get(r.name, 0)):
            doc = self.kept(root)
            put = None if self.here(doc) else next((x for x in doc.get("later") or [] if x["at"] == self.home() and time.time() >= x["until"] + 60), None)
            queued = (root / CHANGES).is_file()
            if not (self.here(doc) or put or queued) or self.host.received(root) or self.host.is_example(root):
                continue
            try:
                done = queued and self.host.QUEUE.step(root) or (self.go_on(root, put) if put else self.here(doc) and self.step(root, doc.get("run") or {}))
            except (OSError, ValueError, LookupError, TypeError, AttributeError, subprocess.SubprocessError) as e:
                done = self.stop(root, f"it could not go on: {type(e).__name__}: {e}")
            if done:
                self.acted[root.name] = time.time()
                return True
        return False

    def mark(self, root) -> tuple:
        return tuple((root / f).stat().st_mtime if (root / f).is_file() else 0 for f in ("project.json", FILE, self.host.GET_FILE))

    def step(self, root, run: dict) -> bool:
        if run.get("now"):
            return self.ended(root, run)
        if run.get("until"):
            if time.time() < run["until"]:
                return False
            self.note(root, until=None)
        seen = self.quiet.get(root.name)
        if seen and seen[0] == self.mark(root) and time.time() - seen[1] < LOOK_S:
            return False
        self.host.fresh_status(root)
        p = Project(self.host, root)
        if not p.P.get("running") and self.next(p, self.kept(root)):
            return True
        self.quiet[root.name] = (self.mark(root), time.time())
        return False

    def ended(self, root, run: dict) -> bool:
        """The command it started has ended: how it went, for a round of changes and for what comes next."""
        job, end, batch = run["now"], self.host.JOB.ended.pop(root.name, None), run.get("batch")
        if not end or end["since"] != job["since"]:  # the viewer was started again meanwhile
            self.host.fresh_status(root)
            if self.host.read_json(root / "project.json").get("running"):
                return False
            end = {"exit": 0, "result": None, "tail": [], **self.outcome(root, job)}
        hit = self.limit(root, job["since"], end["tail"])
        ok = end["exit"] == 0 and (end["result"] or {}).get("ok") is not False
        if job.get("item") is not None and batch:
            x = batch["items"][job["item"]]
            x["state"] = "waiting" if hit or end.get("cut") else "sent" if ok else "failed"
            if x["state"] == "failed":
                batch |= {"active": False, "why": f"The change for {', '.join(x['ids'])} did not end well: see its log."}
            elif all(y["state"] == "sent" for y in batch["items"]):
                batch["active"] = False
        self.note(root, now=None, batch=batch)
        if hit:
            return self.wait(root, hit["resets"], hit["harness"])
        if end["exit"] and job["stage"] not in ("cad", "sim"):
            return self.stop(root, f"{job['stage']} ended with exit {end['exit']}: see its log.")
        return True

    def outcome(self, root, job: dict) -> dict:
        """How a command ended that no viewer saw ending: the flow writes a change down when it is through. Without that it was cut off."""
        row = self.decided(root, job)
        return {"exit": int(row.get("result") == "failed")} if row else {"cut": True}

    def decided(self, root, job: dict) -> dict | None:
        """What the flow wrote down last of the step of a command since it began."""
        f, since = root / "decisions.jsonl", datetime.fromisoformat(job["since"])
        rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()] if f.is_file() else []
        return next((r for r in reversed(rows) if (r.get("stage"), r.get("module")) == (job["stage"], job["module"]) and datetime.fromisoformat(r["time"]) >= since), None)

    def limit(self, root, since: str, tail: list) -> dict | None:
        """Whether a session of the command that ran since then was stopped by the usage limit of the plan, and when that is over."""
        at, hits = datetime.fromisoformat(since).timestamp() - 1, []
        for f in [*root.glob("concept/logs/*_run.json"), *root.glob("modules/*/*/logs/*_run.json")]:
            if f.stat().st_mtime >= at:
                r = self.host.read_json(f)
                if r.get("usage_limit"):
                    hits.append((r.get("usage_resets") or 0, r.get("harness")))
        if any("No session starts:" in x for x in tail):
            hits.append((0, "claude"))
        return dict(zip(("resets", "harness"), max(hits, key=lambda x: x[0]))) if hits else None

    def wait(self, root, resets: float | None, harness: str | None = None) -> bool:
        until = self.over(resets)
        self.note(root, until=until, tried=None)
        self.did(root, wait=until, known=bool(resets and resets > time.time()), harness=harness)
        return True

    def over(self, resets: float | None) -> float:
        """Go on a minute after the limit is over; where that is not known, look again in half an hour."""
        return resets + 60 if resets and resets > time.time() else time.time() + WAIT_S

    def pending(self, root) -> bool:
        """Whether a command it started has ended and it has not looked at that yet."""
        doc = self.kept(root)
        return self.here(doc) and bool((doc.get("run") or {}).get("now"))

    def cut(self, root) -> None:
        """Its command is stopped for the queue of changes (changes.py): that is no failure, and a change of its round is sent again."""
        batch, job = (run := self.kept(root).get("run") or {}).get("batch"), run.get("now")
        if job:
            if batch and job.get("item") is not None:
                batch["items"][job["item"]]["state"] = "waiting"
            self.note(root, now=None, batch=batch)

    def run(self, p: Project, doc: dict, stage: str, module: str | None = None, args: list | None = None, item: int | None = None) -> bool:
        """Starts a command; whether it started."""
        kept, args, why = self.kept(p.root), args or [], p.refuses(stage)
        if not self.here(kept):  # turned off meanwhile
            return False
        if not why:
            try:
                side = doc.get("parallel") or self.host.default_parallel() if stage in ("cad", "sim") and not module else None
                job = self.host.JOB.start(p.root, stage, module, args, NAME, side, doc.get("model"))
                self.note(p.root, now={"stage": stage, "module": module, "since": job["since"], "item": item}, refused=None, asked=None)
                return True
            except (RuntimeError, OSError) as e:
                why = str(e)
        n = (kept.get("run") or {}).get("refused", 0) + 1
        if n >= 3:
            self.stop(p.root, f"could not start {' '.join(str(x) for x in (stage, module, *args) if x)[:200]}: {why}.")
        else:
            self.note(p.root, refused=n)
        return False

    def once(self, root, key: str) -> bool:
        tried = (self.kept(root).get("run") or {}).get("tried") or []
        if key not in tried:
            self.note(root, tried=[*tried, key])
        return key not in tried

    def again(self, p: Project, doc: dict, stage: str, module: str | None, args: list, key: str, why: str) -> bool:
        if not self.once(p.root, key):
            return self.stop(p.root, why)
        if self.run(p, doc, stage, module, args):
            self.did(p.root, stage=stage, module=module, args=["--retry"])
        return True

    def stand(self, p: Project, doc: dict, t: dict) -> bool:
        """Words that only a person could write, from the stand-in agent."""
        host, model = self.host, doc.get("model")
        done = subprocess.run([host.CFG.python, str(host.CFG.runner.with_name("proxy.py")), str(p.root), *(["--model", model] if host.flow_models().valid(model) else []),
                               *(["--effort", doc["effort"]] if doc.get("effort") else [])],
                              input=json.dumps(t, ensure_ascii=False), capture_output=True, timeout=900, **(host.POPEN | {"stdin": None}))
        try:
            d = json.loads((done.stdout.strip().splitlines() or ["{}"])[-1])
        except ValueError:
            d = {"error": done.stderr[-300:]}
        if d.get("error") or not d.get("args"):
            hit = LIMIT.search(str(d.get("error") or ""))
            return self.wait(p.root, int(hit[1] or 0), host.flow_models().HARNESS.get(model) if model else self.harness(p.root)) if hit else \
                self.stop(p.root, f"the stand-in could not answer {' '.join(str(t[k]) for k in ('stage', 'module', 'kind') if t.get(k))}: {d.get('error') or 'no answer'}")
        if self.run(p, doc, d["stage"], d.get("module"), d["args"]):
            self.did(p.root, todo=t, stage=d["stage"], module=d.get("module"), args=d["args"])
        return True

    def harness(self, root) -> str | None:
        return self.host.flow_models().HARNESS.get(self.host.agent_of(root)["id"])

    def answer(self, p: Project, doc: dict, t: dict) -> bool:
        kind, stage, module, usage = t.get("kind"), t.get("stage"), t.get("module"), t.get("limit") == "usage"
        if kind in ("reply", "review", "checks"):
            sig = "|".join(str(x) for x in (kind, stage, module, t.get("request"), p.stage("concept").get("version")))
            seen = (self.kept(p.root).get("run") or {}).get("seen") or {}
            if seen.get(sig, 0) >= SAME:
                return self.stop(p.root, f"the same step came back {SAME} times without being settled: {' '.join(str(x) for x in (stage, module, kind, t.get('request')) if x)}.")
            self.note(p.root, seen={**seen, sig: seen.get(sig, 0) + 1})
        if usage and (t.get("resets") or 0) > time.time() and t.get("harness") in (None, self.harness(p.root)):
            return self.wait(p.root, t["resets"], t.get("harness"))
        if kind == "reply" or (kind == "review" and t.get("request")) or (kind == "checks" and stage == "cad"):
            return self.stand(p, doc, t)
        if kind == "review" and t.get("plan"):
            return self.stop(p.root, f"a step it cannot take: {t.get('text')}")
        if kind in ("resume", "again", "takeback") and not usage and not self.once(p.root, f"{kind} {stage} {module}"):
            return self.stop(p.root, str(t.get("text")))
        if usage and stage == "cad" and sum(x.get("limit") == "usage" and x.get("stage") == "cad" for x in p.todos) > 1:
            module = None  # every CAD the limit stopped goes on side by side
        isaac = p.stage("system").get("isaac") or {}
        act = {"proceed": (stage, module, ["--proceed"]), "review": (stage, module, ["--confirm"]), "revise": ("cad", module, []), "resume": (stage, module, ["--retry"]),
               "keep": ("concept", None, ["--keep", module]), "answers": ("sim", module, ["--submit"]), "again": ("sim", module, []), "takeback": ("sim", module, ["--retry"]),
               "isaac": ("isaac", None, ["--no" if isaac.get("status") == "unavailable" else "--yes"])}.get(kind)
        if not act:
            return self.stop(p.root, f"a step it cannot take: {kind} {t.get('text') or ''}")
        if self.run(p, doc, *act):
            self.did(p.root, todo=t, stage=act[0], module=act[1], args=act[2])
        return True

    def files(self, p: Project, doc: dict) -> str:
        """The maker's CAD files only a person can download. Those the person said to use go to the CAD agent of their module ("sent"); the
        simulation models wait ("wait") while a product that moves, or a file that was added, has no word of the person yet."""
        groups: dict = {}
        for x in self.host.to_get(p.root)["parts"]:
            if x["state"] != "sent":
                groups.setdefault(x["group"], []).append(x)
        live = [g for g in groups.values() if any(not x["late"] and x["state"] != "similar" for x in g)]
        queued = [x for g in groups.values() for x in g if x["state"] == "queued"]
        tries = (self.kept(p.root).get("run") or {}).get("files") or {}
        if queued and tries.get(queued[0]["module"], 0) < 3:
            m, rows = queued[0]["module"], {}
            for x in queued:
                if x["module"] == m:
                    rows.setdefault(x["group"], []).append(x)
            words = "; ".join(f"{' '.join(y for y in (g[0]['maker'], g[0]['number'] or g[0]['product']) if y) or g[0]['name']} (drawn as {', '.join(x['part'] for x in g)}): {g[0]['file']}"
                              for g in rows.values())
            self.note(p.root, files={**tries, m: tries.get(m, 0) + 1})
            if self.run(p, doc, "cad", m, ["--reply", "The maker's CAD files for these bought products are now in input/vendor/: " + words
                                           + ". Use each file as it is as the model of that product, in place of the parts drawn for it."]):
                self.host.settle_get(p.root, sent=[x["key"] for g in rows.values() for x in g])
                self.note(p.root, files={**tries, m: 0})
            return "sent"
        blind = [g[0]["group"] for g in live if g[0]["core"] and not g[0]["file"] and (not g[0]["page"] or g[0]["page"] == "maker" and not g[0].get("direct"))]
        if blind:
            self.host.find_pages(p.root, blind, "en")
        return "wait" if any((g[0]["core"] and g[0]["page"] != "none") or any(x["file"] for x in g) for g in live) else ""

    def patience(self, root, doc: dict, run: dict) -> float:
        """Until when it waits for the maker's CAD files. A file that is added starts the time again: the person is at it."""
        return max([run["asked"], *(f.stat().st_mtime for f in (root / self.host.VENDOR).glob("*"))]) + doc["cad_wait_h"] * 3600

    def overdue(self, p: Project, doc: dict) -> bool:
        """Nobody said what to do about the maker's CAD files in time: it goes on as Continue does. The files that are there are used, the
        other products keep the similar shapes the CAD agent drew; their record still has `get`, so a file given later replaces them."""
        run = self.kept(p.root).get("run") or {}
        if not run.get("asked"):
            run["asked"] = time.time()
            self.note(p.root, asked=run["asked"])
        if time.time() < self.patience(p.root, doc, run):
            return False
        rows = [x for x in self.host.to_get(p.root)["parts"] if x["state"] in ("open", "added")]
        now_ = {x["group"] for x in rows if not x["late"]}
        use, similar = ([x for x in rows if x["group"] in now_ and bool(x["file"]) is given] for given in (True, False))
        self.host.settle_get(p.root, use=[x["key"] for x in use], similar=[x["key"] for x in similar])
        self.note(p.root, asked=None)
        self.did(p.root, similar=len({x["group"] for x in similar}), files=len({x["group"] for x in use}), hours=doc["cad_wait_h"])
        return True

    def send(self, p: Project, doc: dict, batch: dict) -> bool:
        """The next change of the round that is under way."""
        items, begun = batch["items"], {k for x in batch["items"] if x["state"] == "sent" for k in x["ids"]}
        if "tools" in (p.stage("system").get("stale_why") or []):  # newer tools judge the problems nothing was sent for anew
            items = [x for x in items if begun & set(x["ids"])]
        i = next((batch["items"].index(x) for x in items if x["state"] != "sent"), None)
        if i is None:
            self.note(p.root, batch={**batch, "active": False})
            return True
        x = batch["items"][i]
        if x["stage"] != "concept" and p.applies("concept") and p.status("concept") != "done":
            return False
        args = x["args"]
        if args[0] == "--reply" and x["stage"] != "concept" and any(y["stage"] == "concept" and y["state"] == "sent" for y in batch["items"]):
            args = ["--reply", AFTER + args[1], *args[2:]]
        if self.run(p, doc, x["stage"], x["module"], args, i):
            x["state"] = "running"
            self.note(p.root, batch=batch)
        return True

    def fixes(self, p: Project, doc: dict) -> bool:
        found, cycles = Fixes(p), 1 if doc.get("once") else doc["cycles"]
        n, items = len(found.rows), [x for x in found.plan() if x["args"][0] == "--reply" or self.once(p.root, f"{x['stage']} {x['module']} {x['args']}")]
        if not n:
            return self.stop(p.root, "done, no problem left.")
        if doc["used"] >= cycles:
            return self.stop(p.root, f"done, {cycles} round{'s' * (cycles != 1)} of fixes sent; {n} problem{'s' * (n != 1)} left.")
        if not items:
            return self.stop(p.root, f"done, {n} problem{'s' * (n != 1)} left without a fix to send.")
        with self.lock:
            kept = self.kept(p.root)
            self.write(p.root, {**kept, "used": kept["used"] + 1, "run": {**(kept.get("run") or {}), "batch": {"active": True, "items": items}}})
        self.did(p.root, fixes=n, round=doc["used"] + 1, of=cycles)
        return True

    def next(self, p: Project, doc: dict) -> bool:
        """Takes the next step of the project; False when there is nothing to do now."""
        if doc.get("cap_usd") and p.spent() >= doc["cap_usd"]:
            return self.stop(p.root, f"project spending (${p.spent():.2f}) has reached the cap of ${doc['cap_usd']:.2f}.")
        batch, made, concept = (doc.get("run") or {}).get("batch") or {}, p.stage("system"), p.status("concept")
        whole = made.get("status") == "done" and not made.get("stale")
        # What one module asks of another stands among the problems of the system and goes with their round of fixes: once every model is made, that comes first.
        ready = all(p.status(k) == "done" for k in ("concept", "cad", "sim") if p.applies(k))
        todos = [t for t in p.todos if not p.held(t) and not (t.get("request") and ready) and not (doc.get("once") and t.get("kind") == "isaac")]
        first = next((t for t in todos if t.get("stage") == "concept"), None)
        if not first and not batch.get("active"):
            first = next((t for t in todos if not (t.get("kind") == "checks" and t.get("stage") == "system")), None)
        if first:
            return self.answer(p, doc, first)
        if concept == "failed":
            return self.again(p, doc, "concept", None, ["--retry"], "concept", "the concept failed: see its log.")
        if batch.get("active"):
            return self.send(p, doc, batch)
        if concept == "idle" and p.plans():  # the plan of existing equipment needs no choice of the person first
            return self.run(p, doc, "concept") or True
        if concept != "done":
            return False

        def state(m: dict, k: str) -> str:
            return (m.get(k) or {}).get("status") or "idle"
        cads, sims = [m for m in p.modules if m.get("needs_cad")], [m for m in p.modules if m.get("sim")]
        if any(state(m, "cad") == "idle" for m in cads):
            return self.run(p, doc, "cad") or True
        if bad := ",".join(m["id"] for m in cads if state(m, "cad") == "failed"):
            return self.again(p, doc, "cad", None, ["--retry"], f"cad {bad}", f"the CAD of {bad} failed.")
        if any(state(m, "cad") != "done" for m in cads):
            return False
        files = self.files(p, doc)
        if files == "sent":
            return True
        if any(state(m, "sim") == "idle" for m in sims):
            return self.overdue(p, doc) if files == "wait" else self.run(p, doc, "sim") or True
        if bad := next((m["id"] for m in sims if state(m, "sim") == "failed"), None):
            return self.again(p, doc, "sim", bad, ["--retry"], f"sim {bad}", f"the model of {bad} failed.")
        if any(state(m, "sim") != "done" for m in sims):
            return False
        if made.get("status") == "failed":
            return self.again(p, doc, "system", None, [], "system", "the system failed: see its log.")
        if not whole:
            return self.run(p, doc, "system") or True
        if doc.get("once"):
            return self.fixes(p, doc)
        isaac = made.get("isaac") or {}
        if isaac.get("status") in ("done", "failed") and not isaac.get("stale"):
            if not (isaac.get("diagnosis") or {}).get("current") and (made.get("problems") or {}).get("count") \
                    and self.once(p.root, f"diagnose {made.get('version')} {isaac.get('report')}"):
                return self.run(p, doc, "diagnose") or True
        elif isaac.get("status") not in ("declined", "unavailable"):
            return False
        return self.fixes(p, doc)
