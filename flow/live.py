"""What runs in a project now, for the viewer.

Each flow process keeps one small file, <project>/logs/now/<pid>.json: one sentence on what it does and what for, how far it is, and while
an agent session runs, where the session's record is and what the programs it started do. The viewer reads these files and the tail of
the record. An agent session whose record does not grow for STALL_MIN minutes while the programs it started stay idle is stopped, and a
worker of a process pool that does not end once all its work is done is ended (`mind_pools`).
"""
from __future__ import annotations

import atexit
import json
import os
import re
import shlex
import subprocess
import sys
import threading
import time
from collections import deque
from contextlib import contextmanager
from pathlib import Path

FREE_GB, FREE_SHARE, FREE_LEAST = 7.0, 0.3, 2.0
STALL_MIN, BUSY_CPU_S, QUIET_MIN, CPU_POLL_S, BUSY_PCT = 90, 60.0, 15, 30, 10
TAIL, WIDE, STEPS = 1 << 16, 120, 6
POOL_QUIET_S = 60.0
TARGET = {"Bash": "command", "Read": "file_path", "Write": "file_path", "Edit": "file_path", "MultiEdit": "file_path",
          "NotebookEdit": "notebook_path", "Glob": "pattern", "Grep": "pattern", "WebFetch": "url", "WebSearch": "query"}
_NOW: dict = {"file": None, "root": None, "doc": None, "wrote": 0.0}
_MADE: set = set()
_SWEPT: set = set()
_LOCK = threading.RLock()


def need_gb(total_gb: float, going: bool = False) -> float:
    """The free memory a run waits for before it starts: FREE_GB, or 30 % of the memory of a computer where that is less. A run that is
    going on needs half of it, for it uses memory itself. At least 2 GB."""
    need = min(FREE_GB, FREE_SHARE * total_gb)
    return round(max(FREE_LEAST, need / 2 if going else need), 1)


def at_ease() -> bool:
    """macOS keeps little memory free on purpose and says itself whether it runs short: whether it says that it does not."""
    if sys.platform != "darwin":
        return False
    try:
        return subprocess.run(["/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level"], capture_output=True, text=True,
                              timeout=5).stdout.strip() == "1"
    except (OSError, subprocess.SubprocessError):
        return False


def parallel_for(total_gb: float) -> int:
    """Modules worked on side by side when the person has not said how many: one per 8 GB of memory, at most 6."""
    return max(1, min(6, round(total_gb / 8)))


def default_parallel() -> int:
    try:
        import psutil
        return parallel_for(psutil.virtual_memory().total / 2 ** 30)
    except Exception:  # noqa: BLE001
        return 6


def others_working(at) -> bool:
    """Whether another live flow process of the project that holds `at` runs an agent session now: its memory comes back when it ends."""
    root = project_of(at) if at else None
    return bool(root) and any(d.get("pid") != os.getpid() and isinstance(d.get("session"), dict) for d in running(root))


def stalled(quiet_min: float, cpu_s: float | None) -> bool:
    """An agent session hangs when its record has not grown for STALL_MIN minutes and the programs it started used less than BUSY_CPU_S
    seconds of CPU in the last STALL_MIN minutes. Where the CPU cannot be read at all, the record alone decides."""
    return quiet_min >= STALL_MIN and (cpu_s is None or cpu_s < BUSY_CPU_S)


def project_of(path) -> Path | None:
    p = Path(path).resolve()
    return next((d for d in (p, *p.parents) if (d / "project.json").is_file()), None)


def _born(pid: int | None = None) -> float | None:
    try:
        import psutil
        return psutil.Process(pid).create_time()
    except Exception:  # noqa: BLE001
        return None


def alive(doc: dict) -> bool:
    try:
        import psutil
    except ImportError:
        return True
    try:
        born = psutil.Process(int(doc["pid"])).create_time()
    except (psutil.Error, KeyError, TypeError, ValueError):
        return False
    return not doc.get("started") or abs(born - float(doc["started"])) < 2


def _sweep(folder: Path) -> None:
    _SWEPT.add(folder)
    for f in folder.glob("*.json") if folder.is_dir() else []:
        try:
            if not alive(json.loads(f.read_text(encoding="utf-8"))):
                f.unlink()
        except (OSError, ValueError, AttributeError):
            pass


def _gone() -> None:
    for f in _MADE:
        try:
            f.unlink(missing_ok=True)
        except OSError:
            pass


def _write(doc: dict | None) -> None:
    f = _NOW["file"]
    if f is None:
        return
    try:
        if doc is None:
            f.unlink(missing_ok=True)
            return
        if f.parent not in _SWEPT:
            _sweep(f.parent)
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f"{f.stem}.tmp")
        tmp.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        for _ in range(5):
            try:
                os.replace(tmp, f)
                break
            except PermissionError:  # the viewer is reading it
                time.sleep(0.05)
        if not _MADE:
            atexit.register(_gone)
        _MADE.add(f)
        _NOW["wrote"] = time.time()
    except OSError:
        pass


def say(what: str | None, at=None, **more) -> dict | None:
    """This process does `what` now: one sentence, what and what for (None: the sentence stands). `at` is a path in the project (needed
    at the first call); more: done and total, or the state of an agent session. Returns what it said before."""
    with _LOCK:
        was = _NOW["doc"]
        what, module = what or (was or {}).get("what") or "An agent session works", (was or {}).get("module")
        if at is not None:
            root = project_of(at)
            f = root / "logs" / "now" / f"{os.getpid()}.json" if root else None
            if f != _NOW["file"] and _NOW["file"] is not None and was is not None:
                _write(None)
            parts = Path(at).resolve().relative_to(root).parts if root else ()
            _NOW.update(file=f, root=root)
            module = parts[1].split("_")[0] if len(parts) > 1 and parts[0] == "modules" else None
        _NOW["doc"] = {"pid": os.getpid(), "started": _STARTED, "module": module, "what": what, "since": time.time(), **more}
        _write(_NOW["doc"])
        return was


def note(**fields) -> None:
    """Changes what this process said: how far it is (done, total), a new sentence (what), the state of its agent session (session)."""
    with _LOCK:
        doc = _NOW["doc"]
        if doc is None:
            return
        for k, v in fields.items():
            doc[k] = {**doc[k], **v} if k == "session" and isinstance(v, dict) and isinstance(doc.get(k), dict) else v
        if set(fields) - {"done", "total"} or time.time() - _NOW["wrote"] >= 1 or fields.get("done") == fields.get("total"):
            _write(doc)


def count(done: int, total: int) -> None:
    note(done=done, total=total)


def told(field: str):
    """What this process says now under `field` (None when it says nothing)."""
    with _LOCK:
        return (_NOW["doc"] or {}).get(field)


def done() -> None:
    """This process does nothing more that the page should show."""
    with _LOCK:
        _NOW["doc"] = None
        _write(None)


@contextmanager
def doing(what: str | None, at=None, **more):
    """A phase of the work; what was said before it comes back when it ends."""
    was = say(what, at, **more)
    try:
        yield
    finally:
        with _LOCK:
            _NOW["doc"] = was
            _write(was)


def command_words(cmd: list, root=None) -> str:
    if not cmd:
        return ""
    return short(" ".join([re.sub(r"\.exe$", "", Path(str(cmd[0])).name, flags=re.I), *map(str, cmd[1:])]), root)


class Watch:
    """An agent session as it runs: when its record last grew, the CPU the programs it started use, and what the page shows of it."""

    def __init__(self, pid: int, record: Path, tag: str, harness: str = "claude"):
        self.pid, self.record, self.size, self.grew, self.idle = pid, Path(record), -1, time.time(), 0.0
        self.cpu, self.total, self.samples, self.busy, self.checked, self.readable = {}, 0.0, deque(), None, 0.0, True
        root, self.started = _NOW["root"], self.grew
        try:
            rel = self.record.resolve().relative_to(root).as_posix() if root else None
        except ValueError:
            rel = None
        note(session={"tag": tag, "harness": harness, "record": rel, "started": self.started, "idle_s": 0.0, "grew": self.grew, "busy": None})

    def close(self) -> None:
        """The session has ended: the page no longer shows it (unless another session took its place)."""
        with _LOCK:
            if ((_NOW["doc"] or {}).get("session") or {}).get("started") == self.started:
                note(session=None)

    def window(self) -> float | None:
        """CPU seconds the programs of the session used in the last STALL_MIN minutes; None when they cannot be read."""
        if not self.readable or not self.samples:
            return None
        end, used = self.samples[-1]
        return round(used - next((c for t, c in reversed(self.samples) if t <= end - STALL_MIN * 60), self.samples[0][1]), 1)

    def sample(self, now: float) -> None:
        try:
            import psutil
        except ImportError:
            self.readable = False
            return
        try:
            kids = psutil.Process(self.pid).children(recursive=True)
        except psutil.Error:
            return
        dt, seen, top = now - (self.samples[-1][0] if self.samples else now), {}, (0.0, None, 0.0)
        for k in kids:
            try:
                with k.oneshot():
                    key, c = (k.pid, k.create_time()), k.cpu_times()
            except psutil.AccessDenied:  # a program that cannot be read counts as working
                self.total += CPU_POLL_S
                continue
            except psutil.Error:
                continue
            used = c.user + c.system
            new = used - self.cpu.get(key, 0.0)
            self.total, seen[key] = self.total + max(0.0, new), used
            pct = 100 * new / dt if key in self.cpu and dt > 0 else 100 * used / max(1.0, now - key[1])
            if pct > top[0]:
                top = (pct, k, key[1])
        self.cpu = seen
        self.samples.append((now, self.total))
        while len(self.samples) > 2 and self.samples[1][0] <= now - STALL_MIN * 60:
            self.samples.popleft()
        pct, k, born = top
        self.busy = None
        if k is not None and pct >= BUSY_PCT:
            try:
                what = command_words(k.cmdline(), _NOW["root"]) or k.name()
            except psutil.Error:
                what = "a program"
            self.busy = {"what": short(what, None, 80), "min": round((now - born) / 60), "cpu": round(pct)}

    def stalled(self) -> bool:
        """Looks at the session (the CPU at most every CPU_POLL_S seconds) and says whether it hangs."""
        now = time.time()
        try:
            size = self.record.stat().st_size
        except OSError:
            size = self.size
        if size != self.size:
            self.size, self.grew = size, now
        if now - self.checked >= CPU_POLL_S:
            self.checked = now
            self.sample(now)
            note(session={"grew": self.grew, "busy": self.busy, "idle_s": round(self.idle, 1), "cpu_s": self.window()})
        covered = not self.readable or (self.samples and self.samples[0][0] <= now - STALL_MIN * 60)
        return bool(covered) and stalled((now - self.grew) / 60, self.window())

    def resumed(self, pid: int, idle: float) -> None:
        """The session goes on in a new process after a pause: the time of the pause does not count."""
        self.pid, self.idle, self.grew, self.cpu, self.busy, self.checked = pid, self.idle + idle, time.time(), {}, None, 0.0
        self.samples.clear()
        note(session={"idle_s": round(self.idle, 1), "grew": self.grew, "busy": None})

    def said(self) -> dict:
        return {"minutes": round((time.time() - self.grew) / 60, 1), "record_kb": max(self.size, 0) // 1024, "cpu_s": self.window()}


def _forms(root: Path) -> list[str]:
    s, p = str(root), root.as_posix()
    out = {s, p} | ({"/" + p[0].lower() + p[2:]} if len(p) > 2 and p[1] == ":" else set())
    return sorted(out, key=len, reverse=True)


def short(text, root=None, wide: int = WIDE) -> str:
    """One line: paths in the project from the project folder, other absolute paths by their last part, at most `wide` characters."""
    s = " ".join(str(text or "").split())
    for r in _forms(Path(root)) if root else ():
        s = re.sub(re.escape(r) + r"[\\/]+([^\s\"'`]*)", lambda m: m.group(1).replace("\\", "/"), s, flags=re.I)
        s = re.sub(re.escape(r) + r"(?![\w.\\/-])", ".", s, flags=re.I)
    s = re.sub(r"([\"'])(?:[A-Za-z]:[\\/]|/)[^\"']*[\\/]([^\"'\\/]+)\1", r"\2", s)
    s = re.sub(r"(?<![\w.:/\\-])(?:[A-Za-z]:[\\/]|/)[^\s\"'`]*[\\/]([^\s\"'`\\/]+)", r"\1", s)
    return s if len(s) <= wide else s[:wide - 1].rstrip() + "…"


def first_line(text) -> str:
    return next((x.strip() for x in str(text or "").splitlines() if x.strip()), "")


SHELL = re.compile(r"(?:^|[\\/])(?:\w*sh|powershell|cmd)(?:\.exe)?$", re.I)
SETTINGS = re.compile(r"^(?:\s*(?:\$[\w:]+|\[[\w.]+\]::\w+)\s*=\s*[^;\r\n]*(?:[;\r\n]+|$))+")


def plain_command(command) -> str:
    """What a command does, without the shell it is handed to and the settings before it."""
    try:
        args = shlex.split(str(command or ""))
    except ValueError:
        args = []
    text = SETTINGS.sub("", args[-1] if len(args) > 2 and SHELL.search(args[0]) else str(command or "")).strip()
    if text[:2] in ("@'", '@"'):  # a script typed in: the file it goes to, when it goes to one
        file = re.search(r"['\"]@\s*\|\s*(?:Set-Content|Out-File)\b[^;|\r\n]*?([\w./\\-]+\.\w+)", text)
        return f"script {file.group(1)}" if file else "inline script"
    return re.sub(r"^& *\$py\b", "python", text)


def tool_words(name, given) -> str:
    name, given = str(name or "tool"), given if isinstance(given, dict) else {}
    if name.startswith("mcp__"):
        name = " ".join(x for x in name.split("__")[1:] if x)
    what = given.get(TARGET[name]) if name in TARGET else next((v for v in given.values() if isinstance(v, str) and v.strip()), "")
    return f"{name}: {first_line(what)}" if first_line(what) else name


def activity(events: list, root=None) -> list[str]:
    """What an agent session did, step by step, from its record (Claude stream-json or Codex events): each tool it called with its
    target, or the first line of what it wrote."""
    out, seen = [], set()
    for e in events:
        if not isinstance(e, dict):
            continue
        if e.get("type") == "assistant" and isinstance(e.get("message"), dict):
            for b in e["message"].get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    out.append(tool_words(b.get("name"), b.get("input")))
                elif isinstance(b, dict) and b.get("type") == "text":
                    out.append(first_line(b.get("text")))
        elif str(e.get("type")).startswith("item.") and isinstance(e.get("item"), dict):
            it = e["item"]
            if it.get("id") is not None and it.get("id") in seen:
                continue
            kind = it.get("type")
            words = (tool_words("Bash", {"command": plain_command(it.get("command"))}) if kind == "command_execution" else
                     tool_words("Edit", {"file_path": ", ".join(str(c.get("path")) for c in it.get("changes") or [] if isinstance(c, dict))})
                     if kind == "file_change" else
                     tool_words(f"mcp__{it.get('server')}__{it.get('tool')}", it.get("arguments")) if kind == "mcp_tool_call" else
                     tool_words("WebSearch", {"query": it["query"]}) if kind == "web_search" and it.get("query") else
                     first_line(it.get("text")) if kind == "agent_message" else "")
            if words:
                seen.add(it.get("id"))
                out.append(words)
    return [short(x, root) for x in out if x]


def tail(path: Path, size: int = TAIL) -> list[dict]:
    """The events at the end of a record of one JSON event a line, read from its last bytes only."""
    rows = []
    for n in (size, size * 16):
        try:
            with open(path, "rb") as fh:
                end = fh.seek(0, 2)
                fh.seek(max(0, end - n))
                lines = fh.read().decode("utf-8", "replace").splitlines()
        except OSError:
            return []
        rows = []
        for x in lines[1:] if end > n else lines:
            try:
                e = json.loads(x)
            except ValueError:
                continue
            if isinstance(e, dict):
                rows.append(e)
        if rows or end <= n:
            break
    return rows


def _inside(root: Path, rel) -> Path | None:
    if not rel:
        return None
    path = (root / str(rel)).resolve()
    return path if path.is_relative_to(root.resolve()) else None


def running(root: Path) -> list[dict]:
    """What the live flow processes of a project do, newest first; an agent session with its elapsed time, the seconds since its record
    last grew and its last steps."""
    now, out, folder = time.time(), [], root / "logs" / "now"
    for f in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict) or not alive(doc):
            continue
        doc["age_s"] = round(now - float(doc.get("since") or now))
        s = doc.get("session")
        if isinstance(s, dict):
            rec = _inside(root, s.get("record"))
            try:
                mtime = rec.stat().st_mtime if rec else 0.0
            except OSError:
                mtime = 0.0
            doc["session"] = {**s, "elapsed_s": round(now - float(s.get("started") or now) - float(s.get("idle_s") or 0)),
                              "quiet_s": round(now - max(mtime, float(s.get("grew") or 0))),
                              "steps": activity(tail(rec), root)[-STEPS:] if rec else []}
        out.append(doc)
    return sorted(out, key=lambda d: -float((d.get("session") or {}).get("started") or d.get("since") or 0))


_CPU = {"t": 0.0, "v": 0.0, "ease": False}


def machine() -> dict | None:
    """Memory and CPU load of this computer, the free memory a run waits for before it starts, and whether there is less now."""
    try:
        import psutil
        m = psutil.virtual_memory()
        if time.time() - _CPU["t"] >= 1:
            _CPU.update(t=time.time(), v=psutil.cpu_percent(), ease=at_ease())
    except Exception:  # noqa: BLE001
        return None
    total, free = m.total / 2 ** 30, m.available / 2 ** 30
    return {"total_gb": round(total, 1), "used_gb": round(total - free, 1), "free_gb": round(free, 1), "need_gb": need_gb(total),
            "low": free < need_gb(total) and not _CPU["ease"], "cpu": round(_CPU["v"])}


def mind_pools() -> None:
    """A pool that shuts down waits for its workers. Once all its work is done, workers still there after POOL_QUIET_S seconds are ended:
    one was seen waiting for ever on the lock of the pool's queue with all the arm motions planned, and the step waited with it."""
    import sys
    from concurrent.futures import process

    plain = process.ProcessPoolExecutor.shutdown
    if getattr(plain, "minded", False):
        return

    def shutdown(self, wait=True, *, cancel_futures=False):
        thread, procs, work = self._executor_manager_thread, dict(self._processes or {}), self._pending_work_items
        if not wait or thread is None:
            return plain(self, wait, cancel_futures=cancel_futures)
        over = threading.Event()

        def mind():
            quiet = 0.0
            while not over.wait(1.0):
                quiet = 0.0 if work else quiet + 1.0
                if quiet >= POOL_QUIET_S:
                    for p in procs.values():
                        if p.is_alive():
                            print(f"A worker of a process pool (pid {p.pid}) did not end {POOL_QUIET_S:.0f} s after all its work was done; "
                                  "it is ended.", file=sys.stderr, flush=True)
                            p.terminate()
                    return

        threading.Thread(target=mind, name="mind_pool", daemon=True).start()
        try:
            return plain(self, wait, cancel_futures=cancel_futures)
        finally:
            over.set()

    shutdown.minded = True
    process.ProcessPoolExecutor.shutdown = shutdown


_STARTED = _born()
mind_pools()
