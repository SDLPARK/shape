"""What runs now: the free memory a step waits for, the guard that stops an agent session that hangs (and not one whose programs work),
the steps of a session read from its record, the status files the flow keeps for the viewer, and what the viewer sends of them."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psutil

TOOL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOL))
import aflow as AF  # noqa: E402
import live as LIVE  # noqa: E402
import run_interview as RI  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="shape_progress_")).resolve()
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def tree_kill(p):
    for q in [*psutil.Process(p.pid).children(recursive=True), psutil.Process(p.pid)]:
        with contextlib.suppress(psutil.Error):
            q.kill()
    p.wait()


check("memory: a run starts with 7 GB free, or with 30 % of the memory of a computer where that is less; one that is going on needs half of it, "
      "and nothing starts with less than 2 GB",
      [LIVE.need_gb(x) for x in (64, 40, 24, 16, 8, 4)] == [7.0, 7.0, 7.0, 4.8, 2.4, 2.0]
      and [LIVE.need_gb(x, True) for x in (64, 40, 24, 16, 8, 4)] == [3.5, 3.5, 3.5, 2.4, 2.0, 2.0], [LIVE.need_gb(x) for x in (64, 40, 24, 16, 8, 4)])
cases = [((89.9, 0.0), False), ((90, 0.0), True), ((120, 59.9), True), ((120, 60.0), False), ((600, 5000.0), False), ((95, None), True), ((10, None), False)]
check("guard: a session stops only when its record has not grown for 90 min and its programs used under 60 s of CPU in that time; "
      "where the CPU cannot be read, the record alone decides", all(LIVE.stalled(*a) is b for a, b in cases), [(a, LIVE.stalled(*a)) for a, _ in cases])

root = TMP / "lab x" / "proj"
(root / "concept" / "logs").mkdir(parents=True)
(root / "project.json").write_text("{}")
p_ = root.as_posix()
bash = "/" + p_[0].lower() + p_[2:] if p_[1:2] == ":" else p_
EVENTS = [{"type": "system", "subtype": "init", "tools": []},
          {"type": "assistant", "message": {"content": [{"type": "text", "text": "\n  I read the request first.\nThen the guidelines."}]}},
          {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash",
                                                         "input": {"command": f'"C:/Program Files/Py thon/python.exe" {p_}/concept/tools/concept.py check'}}]}},
          {"type": "user", "message": {"content": [{"type": "tool_result", "content": "ok"}]}},
          {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Write", "input": {"file_path": str(root / "concept" / "design.json"), "content": "{}"}}]}},
          {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "mcp__cadtwin-rigid__inventory",
                                                         "input": {"step_path": f"{bash}/modules/M01_a/opus/x.step"}}]}},
          {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Read", "input": {"file_path": "/usr/share/doc/readme.txt"}}]}},
          {"type": "result", "result": "done"}]
WANT = ["I read the request first.", "Bash: python.exe concept/tools/concept.py check", "Write: concept/design.json",
        "cadtwin-rigid inventory: modules/M01_a/opus/x.step", "Read: readme.txt"]
got = LIVE.activity(EVENTS, root)
check("activity: each tool call with its target, or the first line of a message; paths in the project from the project folder, other paths "
      "by their last part", got == WANT, got)
CX_EVENTS = [{"type": "thread.started", "thread_id": "t"},
             {"type": "item.started", "item": {"id": "i1", "type": "command_execution", "command": "python tools/concept.py check"}},
             {"type": "item.completed", "item": {"id": "i1", "type": "command_execution", "command": "python tools/concept.py check", "exit_code": 0}},
             {"type": "item.completed", "item": {"id": "i2", "type": "file_change", "changes": [{"path": str(root / "concept" / "design.json"), "kind": "update"}]}},
             {"type": "item.completed", "item": {"id": "i3", "type": "agent_message", "text": "The concept is ready."}}]
got_cx = LIVE.activity(CX_EVENTS, root)
long = LIVE.short("Bash: " + "x" * 300)
check("activity: a Codex record reads the same (a command once, though it starts and ends); a line is cut at 120 characters",
      got_cx == ["Bash: python tools/concept.py check", "Edit: concept/design.json", "The concept is ready."] and len(long) == 120 and long.endswith("…"), (got_cx, len(long)))

PS = '"C:\\\\WINDOWS\\\\System32\\\\WindowsPowerShell\\\\v1.0\\\\powershell.exe" -Command '
SET = "$py='\"'C:/x/python.exe'; \"'$env:PYTHONUTF8=\"1\"; [Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "
got = [LIVE.plain_command(x) for x in (PS + "'" + SET + "Get-Content guidelines.md'", PS + "'" + SET + "& $py tools/concept.py check'",
                                       PS + "'" + SET + "@'\"'\nimport json\n'\"'@ | Set-Content -Encoding utf8 work/cad/build.py; & $py work/cad/build.py'",
                                       PS + "'" + SET + "@'\"'\nimport json\n'\"'@ | & $py -'", "/bin/zsh -lc 'ls input'", "python a.py")]
check("activity: a command is told without the shell it is handed to and the settings before it; a script typed in by the file it goes to",
      got == ["Get-Content guidelines.md", "python tools/concept.py check", "script work/cad/build.py", "inline script", "ls input", "python a.py"], got)
got = LIVE.activity([{"type": "item.started", "item": {"id": "i1", "type": "web_search", "query": ""}},
                     {"type": "item.completed", "item": {"id": "i1", "type": "web_search", "query": "stroke of the jaw"}}], root)
check("activity: a search is told once its words are known", got == ["WebSearch: stroke of the jaw"], got)

rec = root / "concept" / "logs" / "concept_stream.jsonl"
big = {"type": "user", "message": {"content": [{"type": "tool_result", "content": "y" * 100000}]}}
rec.write_text("\n".join(json.dumps(e) for e in [big, *EVENTS]) + "\n", encoding="utf-8")
rec2 = TMP / "late_big.jsonl"
rec2.write_text("\n".join(json.dumps(e) for e in [*EVENTS, big]) + "\n", encoding="utf-8")
t1, t2 = LIVE.tail(rec), LIVE.tail(rec2)
check("tail: the steps come from the last bytes of the record only; when its last event is longer than that, a longer tail is read",
      LIVE.activity(t1, root) == WANT and len(t1) == len(EVENTS) and t2 and t2[-1]["type"] == "user", (len(t1), len(t2)))

now_dir, mine = root / "logs" / "now", root / "logs" / "now" / f"{os.getpid()}.json"
now_dir.mkdir(parents=True)
(now_dir / "999999.json").write_text(json.dumps({"pid": 999999, "started": 1.0}))
LIVE.say("Designing the concept from the request", root / "concept")
first = json.loads(mine.read_text(encoding="utf-8"))
with LIVE.doing("Drawing the CAD of M01", root / "modules" / "M01_arm" / "opus"):
    time.sleep(1.05)
    LIVE.count(3, 87)
    inner = LIVE.running(root)
after = LIVE.running(root)
check("status: each flow process writes logs/now/<pid>.json (the files of ended processes are swept away); a phase says what, for which "
      "module and how far, and the phase before comes back when it ends",
      not (now_dir / "999999.json").exists() and first["what"] == "Designing the concept from the request" and first["module"] is None
      and [(x["what"], x["module"], x.get("done"), x.get("total")) for x in inner] == [("Drawing the CAD of M01", "M01", 3, 87)]
      and [(x["what"], x["module"], x.get("done")) for x in after] == [("Designing the concept from the request", None, None)], (first, inner, after))

with LIVE.doing(None, root / "concept"):
    watch = LIVE.Watch(os.getpid(), rec, "concept")
    s = LIVE.running(root)[0]
watch.close()
gone_after = LIVE.running(root)[0]
check("status: an agent session shows its record, elapsed time, the seconds since the record grew and its last steps, under the sentence of "
      "the phase it runs in; when it ends it is no longer shown",
      s["what"] == "Designing the concept from the request" and s["session"]["tag"] == "concept"
      and s["session"]["record"] == "concept/logs/concept_stream.jsonl" and s["session"]["steps"] == WANT[-LIVE.STEPS:]
      and s["session"]["elapsed_s"] < 5 and s["session"]["quiet_s"] < 60 and "session" not in gone_after, (s, gone_after))
LIVE.done()
check("status: a process that is done leaves no file; a file of a process that ended, or of a new process with the same number, does not count",
      not mine.exists() and LIVE.running(root) == [] and LIVE.alive({"pid": os.getpid(), "started": LIVE._STARTED})
      and not LIVE.alive({"pid": os.getpid(), "started": 5.0}) and not LIVE.alive({"pid": 999999}))

was = LIVE.STALL_MIN, LIVE.CPU_POLL_S, LIVE.BUSY_CPU_S, RI.PAUSE_POLL_S
LIVE.STALL_MIN, LIVE.CPU_POLL_S, LIVE.BUSY_CPU_S, RI.PAUSE_POLL_S = 0.03, 0.3, 0.5, 0.5
BUSY = "import time\nt = time.time()\nwhile time.time() - t < 4: pass"
procs = {k: subprocess.Popen([sys.executable, "-c", f"import subprocess, sys; subprocess.run([sys.executable, '-c', {code!r}])"])
         for k, code in (("busy", BUSY), ("idle", "import time; time.sleep(4)"))}
quiet_rec = TMP / "quiet.jsonl"
quiet_rec.write_text("{}\n")
watches = {k: LIVE.Watch(p.pid, quiet_rec, k) for k, p in procs.items()}
said, t0 = {"busy": [], "idle": []}, time.time()
try:
    while time.time() - t0 < 2.8:
        for k, w in watches.items():
            said[k].append(w.stalled())
        time.sleep(0.3)
finally:
    for p in procs.values():
        tree_kill(p)
busy = watches["busy"].busy or {}
check("guard: with the record quiet, a session whose program works is not stopped and the page names the program, its minutes and its CPU; "
      "one whose programs sleep is stopped once the CPU readings cover the whole stretch",
      not any(said["busy"]) and said["idle"][-1] and not said["idle"][0] and busy.get("cpu", 0) >= 40 and "python" in busy.get("what", "")
      and (watches["busy"].window() or 0) > 0.5, (said, watches["busy"].busy, watches["busy"].window(), watches["idle"].window()))

CODE = TOOL.parent / "3_sim"
RI.CODE, RI.LOCKS, RI.PAUSE = CODE, TMP / "locks", TMP / "PAUSE.json"
RI.USAGE, RI.USAGE_SEEN = TMP / "USAGE.json", TMP / "usage_seen.json"
RI.FORBIDDEN_PLACES, RI.FORBIDDEN_WORDS = [], []
md = root / "modules" / "M02_rig" / "opus"
(md / "logs").mkdir(parents=True)
fake = TMP / "fake_claude.py"
fake.write_text("import json, subprocess, sys, time\n"
                "print(json.dumps({'type': 'system', 'subtype': 'init', 'tools': [], 'mcp_servers': [], 'model': 'fixture'}), flush=True)\n"
                "if sys.argv[1] == 'busy':\n"
                "    subprocess.run([sys.executable, '-c', 'import time\\nt = time.time()\\nwhile time.time() - t < 3: pass'])\n"
                "else:\n    time.sleep(60)\n")
RI.write_json(md / "logs" / "session.json", {"flow": "kept"})
real_cmd, metas = RI.session_cmd, {}
try:
    for mode in ("idle", "busy"):
        RI.session_cmd = lambda *a, mode=mode, **k: [sys.executable, str(fake), mode]
        t = time.time()
        with contextlib.redirect_stdout(io.StringIO()):
            metas[mode] = (RI.run_session(md, "M02", "opus", 0, "p", f"sid-{mode}", False, RI.Log(md), tag=f"round0_{mode}"), time.time() - t)
finally:
    RI.session_cmd = real_cmd
    LIVE.STALL_MIN, LIVE.CPU_POLL_S, LIVE.BUSY_CPU_S, RI.PAUSE_POLL_S = was
(mi, ti), (mb, tb) = metas["idle"], metas["busy"]
logged = (md / "logs" / "run.log").read_text(encoding="utf-8")
check("guard in the flow: a session that writes nothing while its programs are idle is stopped, recorded as stalled (minutes, record size, CPU) "
      "and logged with the way on (--retry); a session whose program works runs to its end",
      mi.get("stalled") and set(mi["stalled"]) == {"minutes", "record_kb", "cpu_s"} and "stalled" in mi["problems"] and mi["exit"] != 0 and ti < 20
      and "wrote nothing for" in logged and "--retry" in logged and "stalled" not in mb and mb["exit"] == 0 and "stalled" not in mb["problems"]
      and not mine.exists(), (mi.get("stalled"), mi.get("problems"), mi.get("exit"), ti, mb.get("exit"), mb.get("problems"), tb))
noted = AF.session(md)
RI.write_json(md / "logs" / "session.json", {**noted, "last_tag": "round0_lost"})
here = AF.at_limit(md)
RI.write_json(md / "logs" / "session.json", {**noted, "last_tag": "round0_lost", "by": {"pid": 999999}})
check("a first session is written down while it runs: when its process is lost with the computer, the step says that it was cut off and can go on",
      noted["flow"] == "kept" and noted["session_id"] == "sid-busy" and noted["last_tag"] == "round0_busy" and LIVE.alive(noted["by"])
      and here is None and AF.at_limit(md) == "stop", (noted, here, AF.at_limit(md)))
RI.write_json(md / "logs" / "session.json", {"session_id": "sid-idle", "last_tag": "round0_idle"})
check("guard in the flow: the to-do of a stopped CAD session says why it stopped and offers to go on",
      AF.at_limit(md) == "stall" and "wrote nothing for 90 min" in AF.limit_text("stall"), AF.at_limit(md))

REAL = RI.memory_gb, RI.free_gb, RI.FREE_WAIT_S, RI.time.sleep, LIVE.others_working, LIVE.at_ease


def waits(total, free, going=None, others=lambda at: False, ease=False, most=1800):
    """What wait_free logs with these readings of the free memory (one more each time it looks again), and what it leaves for the next step."""
    said, left, clock = [], iter(free[1:]), [0.0]
    os.environ.pop("SHAPE_GOING", None)
    if going is not None:
        os.environ["SHAPE_GOING"] = going
    RI.memory_gb, RI.free_gb, RI.FREE_WAIT_S = (lambda: (free[0], total)), (lambda: next(left)), most
    RI.time.sleep, LIVE.others_working, LIVE.at_ease = (lambda s: None), others, (lambda: ease)
    try:
        return RI.wait_free(said.append), said, os.environ.get("SHAPE_GOING")
    finally:
        RI.memory_gb, RI.free_gb, RI.FREE_WAIT_S, RI.time.sleep, LIVE.others_working, LIVE.at_ease = REAL
        os.environ.pop("SHAPE_GOING", None)


check("memory: a 40 GB machine with 7 GB free and a 16 GB machine with 5 GB free start at once", waits(40.0, [7.0]) == (7.0, [], "1") and waits(16.0, [5.0]) == (5.0, [], "1"))
low = waits(40.0, [6.3, 6.6, 7.1])
check("memory: a run waits before it starts until there is enough", low[0] == 7.1 and len(low[1]) == 2 and "until 7.0 GB is free" in low[1][0] and low[2] == "1", low)
check("memory: a run that has started does not stop for the memory it uses itself, nor does a module while another one of the project works",
      waits(40.0, [4.0], "1") == (4.0, [], "1") and waits(40.0, [4.0], others=lambda at: True) == (4.0, [], "1")
      and len(waits(40.0, [3.0, 3.6], "1")[1]) == 1)
short_of = waits(40.0, [1.0], most=0)
check("memory: with too little free memory the wait ends after its time with one warning line, and the later steps of the run do not wait again",
      short_of[0] == 1.0 and len(short_of[1]) == 1 and "Going on with little free memory" in short_of[1][0] and "7.0 GB wanted" in short_of[1][0]
      and short_of[2] == "0" and waits(40.0, [1.0], "0") == (1.0, [], "0"), short_of)
check("memory: on macOS the system's own word that memory is not short is enough", waits(24.0, [4.6], ease=True) == (4.6, [], "1") and (sys.platform == "darwin" or not LIVE.at_ease()))
real_platform, real_run, asked = LIVE.sys.platform, LIVE.subprocess.run, []
try:
    LIVE.sys.platform = "darwin"
    LIVE.subprocess.run = lambda cmd, **k: asked.append(cmd) or subprocess.CompletedProcess(cmd, 0, said_level, "")
    levels = []
    for said_level in ("1\n", "2\n", "4\n", ""):
        levels.append(LIVE.at_ease())
finally:
    LIVE.sys.platform, LIVE.subprocess.run = real_platform, real_run
check("memory: macOS says 1 when memory is not short, 2 or 4 when it is", levels == [True, False, False, False] and asked[0][1:] == ["-n", "kern.memorystatus_vm_pressure_level"], (levels, asked))
RI.memory_gb = lambda: (30.0, 40.0)
wide = RI.mem_cap_gb()
RI.memory_gb = lambda: (8.0, 40.0)
narrow = RI.mem_cap_gb()
RI.memory_gb = REAL[0]
check("memory: the programs of a step may take 10 GB together, and more where more is free", (wide, narrow) == (23.0, 10.0), (wide, narrow))

check("modules at once: about one per 8 GB of memory when the person has not said, at least one and at most six",
      [LIVE.parallel_for(g) for g in (4, 7.8, 15.9, 31.8, 39.8, 64)] == [1, 1, 2, 4, 5, 6])

busy = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
try:
    (root / "logs" / "now").mkdir(parents=True, exist_ok=True)
    other = root / "logs" / "now" / f"{busy.pid}.json"
    doc = {"pid": busy.pid, "started": psutil.Process(busy.pid).create_time(), "what": "Drawing the CAD of M02", "since": time.time()}
    other.write_text(json.dumps(doc), encoding="utf-8")
    idle_other = LIVE.others_working(root / "modules" / "M01_a" / "logs" / "run.log")
    other.write_text(json.dumps({**doc, "session": {"started": time.time(), "record": None}}), encoding="utf-8")
    session_other = LIVE.others_working(root / "modules" / "M01_a" / "logs" / "run.log")
    seen = iter([True] * 5 + [False] * 5)
    held = waits(16.0, [1.0] * 4, others=lambda at: next(seen), most=0)[1]
    other.unlink(missing_ok=True)
finally:
    busy.kill()
check("memory: a module waits on while another module of the project runs an agent session (its memory comes back) and goes on only "
      "after its time with none running",
      not idle_other and session_other and len(held) > 1 and all("one runs now" in x for x in held[:-1]) and "Going on with little free memory" in held[-1], held)

import keep as KEEP  # noqa: E402
home = KEEP.HOME
KEEP.HOME = TMP / "kept"
try:
    LIVE.say("Building the system: replaying the workflow with the arm motions", root)
    KEEP.find("motion", "a")
    KEEP.find("motion", "b")
    KEEP.store("motion", "a", {"frames": []})
    KEEP.find("motion", "a")
    KEEP.store("joints", "j", {})
    counted = {k: LIVE.told(k) for k in ("done", "total", "unit")}
    LIVE.done()
finally:
    KEEP.HOME = home
check("planning: the arm motions looked for and those kept or planned are counted for the page, in a file the system's tools version does "
      "not hash", counted == {"done": 1, "total": 2, "unit": "arm motions"} and "keep.py" not in (TOOL / "system.py").read_text(encoding="utf-8")
      .split("TOOLS = ", 1)[1].split("\n\n", 1)[0], counted)

(TMP / "linger.py").write_text(f"""import sys, threading
sys.path.insert(0, {str(TOOL)!r})
import live
from concurrent.futures import ProcessPoolExecutor

def linger(x):
    threading.Thread(target=threading.Event().wait).start()
    return x

if __name__ == "__main__":
    live.POOL_QUIET_S = 2
    with ProcessPoolExecutor(1) as pool:
        print(list(pool.map(linger, [7])))
""", encoding="utf-8")
p, t = subprocess.Popen([sys.executable, str(TMP / "linger.py")], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True), time.time()
try:
    out, err = p.communicate(timeout=120)
except subprocess.TimeoutExpired:
    tree_kill(p)
    out, err = "", "still waiting after 120 s"
check("pool: a worker that does not end after all its work is done is ended, and the step goes on with the results",
      p.returncode == 0 and out.strip() == "[7]" and "did not end" in err, (p.returncode, out, err[-300:], round(time.time() - t)))

spec = importlib.util.spec_from_file_location("shape_app", TOOL.parent / "ui" / "app.py")
APP = importlib.util.module_from_spec(spec)
spec.loader.exec_module(APP)
APP.CFG.runner = TOOL / "run.py"
LIVE.say("Building the system: placing the modules", root)
shown, m = APP.live_of(root), APP.machine()
LIVE.done()
check("viewer: the project's poll carries what runs (with the limits the page names) and the memory and CPU of this computer, with the free "
      "memory a step waits for",
      [x["what"] for x in shown["running"]] == ["Building the system: placing the modules"] and shown["stall_min"] == 90 and shown["quiet_min"] == 15
      and set(m) == {"total_gb", "used_gb", "free_gb", "need_gb", "low", "cpu"} and m["need_gb"] == LIVE.need_gb(m["total_gb"]), (shown, m))

teller = TMP / "teller.py"
teller.write_text("import os\nprint(os.environ.get('SHAPE_GOING'))\n", encoding="utf-8")
APP.CFG.python, APP.CFG.runner, APP.CFG.lane, APP.CFG.by = sys.executable, teller, 1, None
job, told_ = APP.Job(), []
for name, late in (("one", 0), ("one", 0), ("two", 0), ("two", APP.GOING_S + 1)):
    job.over = (job.over[0], job.over[1] - late)
    job.start(TMP / name, "cad", None, [])
    job.reader.join(30)
    told_.append(job.lines[-1])
check("viewer: a command that follows the last one of its project goes on with the same run; one of another project or a later one starts anew",
      told_ == ["None", "1", "None", "None"], told_)

shutil.rmtree(TMP, ignore_errors=True)
print(json.dumps({"passed": sum(ok), "total": len(ok)}))
sys.exit(0 if all(ok) else 1)
