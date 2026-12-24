#!/usr/bin/env python3
"""SHAPE from anywhere. `shape` opens the first screen, where every workspace is a card; `shape 2` or `shape <name>` opens that one.
A workspace is a folder of projects with a viewer of its own (its own address and lane), so several run side by side.

usage: shape                         the first screen
       shape <number or name>        that workspace
       shape list
       shape add <folder> [--name N] [--port P] [--lane L] [--home <a SHAPE folder>]
       shape rename <number or name> <new name>
       shape stop [<number or name>] every viewer and the first screen, or one workspace
       shape install                 the `shape` command and a desktop icon on this computer"""
from __future__ import annotations

import argparse
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

UI = Path(__file__).resolve().parent
ROOT = UI.parent
HOME = Path(os.environ.get("SHAPE_HOME") or Path.home() / ".shape")
HUB, FIRST, LANES = 8760, 8761, 16
WINDOWS = os.name == "nt"
DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def load() -> dict:
    try:
        reg = json.loads((HOME / "workspaces.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        reg = {}
    reg.setdefault("hub", HUB)
    if not reg.setdefault("workspaces", []):
        add(reg, ROOT / "projects", "Projects")
        save(reg)
    return reg


def save(reg: dict) -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    tmp = HOME / "workspaces.json.tmp"
    tmp.write_text(json.dumps(reg, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, HOME / "workspaces.json")


BOT = {"lang": ("ko", "en"), "used": (True, False), "notify": (True, False), "icon": (True, False), "tutorial": (True, False), "model": re.compile(r"[A-Za-z0-9._-]{1,64}"),
       "effort": re.compile(r"[a-z]{1,16}")}
BOT_LOCK = threading.Lock()


def bot(change: dict | None = None) -> dict:
    """What the person chose for the helper and the pages, once for every viewer of this computer: <SHAPE_HOME or ~/.shape>/bot.json."""
    path = HOME / "bot.json"
    with BOT_LOCK:
        try:
            kept = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            kept = {}
        kept = {k: v for k, v in (kept if isinstance(kept, dict) else {}).items() if k in BOT}
        if change:
            for k, v in change.items():
                if k not in BOT or not (v in BOT[k] if isinstance(BOT[k], tuple) else isinstance(v, str) and BOT[k].fullmatch(v)):
                    raise ValueError(f"bad setting {k}")
                kept[k] = v
            HOME.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name("bot.json.tmp")
            tmp.write_text(json.dumps(kept), encoding="utf-8")
            os.replace(tmp, path)
    return kept


def page(name: str) -> bytes:
    """A page with the language the person chose, so that it opens in it. data-new: nobody has worked here yet, so the tutorial comes first."""
    own = bot()
    lang = own.get("lang")
    new = "" if own.get("used") or own.get("tutorial") else " data-new"
    text = (UI / "web" / name).read_text(encoding="utf-8")
    return text.replace('<html lang="en">', f'<html lang="{lang}" data-chosen{new}>' if lang else f'<html lang="en"{new}>', 1).encode("utf-8")


def tutorial(reg: dict) -> str:
    """The tutorial runs in a viewer of this copy: one that is open, else the first of the list. It changes nothing there."""
    mine = [w for w in reg["workspaces"] if Path(w["home"]) == ROOT]
    if not mine:
        raise ValueError("Add a workspace first: the tutorial opens in it.")
    now = next((w for w in mine if (s := state(w))["running"] and not s.get("other")), mine[0])
    return start(reg, now) + "?practice=1"


def listening(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def named(reg: dict, name, but: dict | None = None) -> str:
    """The name as it is kept: one that no other workspace has, and not a bare number, which would read as the number of a workspace."""
    name = " ".join(str(name or "").split())[:60]
    if not name or name.isdigit():
        raise ValueError("Enter a workspace name that isn't all numbers.")
    if any(w is not but and w["name"].lower() == name.lower() for w in reg["workspaces"]):
        raise ValueError(f"Another workspace is already named {name}.")
    return name


def add(reg: dict, folder, name: str | None = None, port: int | None = None, lane: int | None = None, home=None) -> dict:
    """A new workspace for this folder of projects, with an address and a lane no other workspace has. One that was deleted comes back as it was."""
    if not str(folder or "").strip() or not Path(folder).expanduser().is_absolute():
        raise ValueError("give the whole path of the folder")
    folder, rows = Path(folder).expanduser().resolve(), reg["workspaces"]
    if not folder.is_dir() and not folder.parent.is_dir():
        raise ValueError(f"{folder.parent} does not exist")
    if any(Path(w["projects"]) == folder for w in rows):
        raise ValueError(f"{folder} is a workspace already")
    ports, lanes = {w["port"] for w in rows} | {reg["hub"]}, {w["lane"] for w in rows}
    if port in ports or lane in lanes:
        raise ValueError("another workspace has this address or lane")
    old = next((w for w in reg.get("deleted", []) if Path(w["projects"]) == folder), None)
    if old:
        port = port or (old["port"] if old["port"] not in ports else None)
        lane = lane or (old["lane"] if old["lane"] not in lanes else None)
        home = home or (old["home"] if (Path(old["home"]) / "ui" / "app.py").is_file() else None)
    port = port or next(p for p in range(FIRST, FIRST + 400) if p not in ports and not listening(p))
    lane = lane or next((n for n in range(1, LANES + 1) if n not in lanes), None)
    if not lane or not 1 <= lane <= LANES:
        raise ValueError(f"a workspace needs one of the {LANES} lanes, and none is free: delete a workspace first")
    home = Path(home).expanduser().resolve() if home else ROOT
    if not (home / "ui" / "app.py").is_file():
        raise ValueError(f"no SHAPE in {home}")
    w = {"id": max([w["id"] for w in rows], default=0) + 1, "name": named(reg, name or folder.name),
         "projects": str(folder), "port": int(port), "lane": int(lane), "home": str(home)}
    rows.append(w)
    reg["deleted"] = [d for d in reg.get("deleted", []) if d is not old]
    return w


def delete(reg: dict, w: dict) -> None:
    """The viewer of the workspace closes and it leaves the list. Its folder stays as it is, and the last ten can be restored (add)."""
    if not state(w).get("other"):
        stop(w)
    reg["workspaces"].remove(w)
    reg["deleted"] = [w, *(d for d in reg.get("deleted", []) if d["projects"] != w["projects"])][:10]


def find(reg: dict, key) -> dict:
    key = str(key).strip().lower()
    for w in reg["workspaces"]:
        if key in (str(w["id"]), w["name"].lower()):
            return w
    raise ValueError(f"no workspace {key!r}: `shape list` shows them")


def get(url: str, data: dict | None = None, timeout: float = 3.0):
    try:
        body = None if data is None else json.dumps(data).encode()
        with DIRECT.open(urllib.request.Request(url, body, {"Content-Type": "application/json"} if body else {}), timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except (OSError, ValueError):
        return None


def state(w: dict) -> dict:
    """Whether the viewer of this workspace answers, what it runs, and whether the address is held by a viewer of another folder."""
    base = f"http://127.0.0.1:{w['port']}"
    job = get(base + "/api/job")
    if job is None:
        return {"running": False}
    where = get(base + "/api/where") or {}
    return {"running": True, "busy": bool(job.get("running")), "project": job.get("project") if job.get("running") else None, "pid": where.get("pid"),
            "other": bool(where.get("projects")) and Path(where["projects"]) != Path(w["projects"])}


def count(w: dict) -> int:
    try:
        return sum(1 for p in Path(w["projects"]).iterdir() if (p / "project.json").is_file())
    except OSError:
        return 0


def python_of(home: Path, windowed: bool = False) -> str:
    exe = "pythonw.exe" if windowed else "python.exe"
    for p in (home / "3_sim" / ".venv" / "Scripts" / exe, home / "3_sim" / ".venv" / "bin" / "python", Path(sys.executable).with_name(exe)):
        if p.is_file():
            return str(p)
    return sys.executable


def spawn(cmd: list, log: Path, cwd: Path) -> subprocess.Popen:
    """A process that goes on after this one ends, with what it prints in `log`."""
    log.parent.mkdir(parents=True, exist_ok=True)
    more = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW} if WINDOWS else {"start_new_session": True}
    with open(log, "ab") as out:
        return subprocess.Popen(cmd, cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, **more)


def last(log: Path) -> str:
    try:
        return " | ".join(log.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-3:])
    except OSError:
        return ""


def start(reg: dict, w: dict, wait: float = 90.0) -> str:
    url = f"http://127.0.0.1:{w['port']}/"
    now = state(w)
    if now.get("other"):
        raise ValueError(f"{url} is used by a viewer of another folder: close that one, or give this workspace another address")
    if now["running"]:
        return url
    home = Path(w["home"])
    app, log = home / "ui" / "app.py", HOME / "logs" / f"workspace_{w['id']}.log"
    if not app.is_file():
        raise ValueError(f"no SHAPE in {home}")
    Path(w["projects"]).mkdir(exist_ok=True)
    cmd = [python_of(home), "-u", str(app), "--projects", w["projects"], "--port", str(w["port"]), "--lane", str(w["lane"]), "--no-browser"]
    if "--hub" in app.read_text(encoding="utf-8", errors="replace"):  # an older SHAPE does not know the first screen
        cmd += ["--hub", f"http://127.0.0.1:{reg['hub']}/"]
    p, end = spawn(cmd, log, home), time.time() + wait
    while time.time() < end and p.poll() is None:
        if state(w)["running"]:
            return url
        time.sleep(0.5)
    raise ValueError(f"the viewer did not start ({log}): {last(log)}")


def stop(w: dict, force: bool = False) -> None:
    now = state(w)
    if not now["running"]:
        return
    if now["busy"] and not force:
        raise ValueError(f"a job is running in {now['project'] or 'this workspace'}: stop it in the viewer first")
    if now.get("other") or not now.get("pid"):
        raise ValueError("this viewer does not say which process it is (an older SHAPE): close it where it was started")
    if WINDOWS:
        subprocess.run(["taskkill", "/PID", str(int(now["pid"])), "/T", "/F"], capture_output=True)
    else:
        os.kill(int(now["pid"]), signal.SIGTERM)


def rows(reg: dict) -> list:
    return [dict(w, url=f"http://127.0.0.1:{w['port']}/", count=count(w), **state(w)) for w in reg["workspaces"]]


class Hub(BaseHTTPRequestHandler):
    server_version = "SHAPE"

    def log_message(self, *a) -> None:
        pass

    def out(self, code: int, body, kind: str = "application/json") -> None:
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def local(self) -> bool:
        host, origin = (self.headers.get("Host") or "").split(":")[0], self.headers.get("Origin")
        return host in ("127.0.0.1", "localhost") and (origin is None or urlsplit(origin).hostname in ("127.0.0.1", "localhost"))

    def data(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        got = json.loads(self.rfile.read(n) or b"{}") if 0 < n <= 65536 else {}
        return got if isinstance(got, dict) else {}

    def answer(self, method: str, parts: list):
        reg = load()
        if method in ("GET", "HEAD") and not parts:
            return page("hub.html")
        if method == "GET" and parts in (["web", "ko.js"], ["web", "ko_words.js"]):
            return page(parts[1])
        if method == "GET" and parts == ["api", "workspaces"]:
            return {"workspaces": rows(reg), "deleted": reg.get("deleted", []), "home": str(ROOT)}
        if parts == ["api", "bot"] and method in ("GET", "PUT"):
            return bot(self.data() if method == "PUT" else None)
        if method == "POST" and parts == ["api", "tutorial"]:
            return {"url": tutorial(reg)}
        if method == "POST" and parts == ["api", "workspaces"]:
            d = self.data()
            w = add(reg, d.get("projects"), d.get("name"))
            save(reg)
            return w
        if method == "POST" and len(parts) == 4 and parts[:2] == ["api", "workspaces"] and parts[3] in ("open", "stop"):
            w = find(reg, parts[2])
            if parts[3] == "open":
                return {"url": start(reg, w)}
            stop(w, bool(self.data().get("force")))
            return {}
        if method == "PUT" and len(parts) == 3 and parts[:2] == ["api", "workspaces"]:
            w = find(reg, parts[2])
            w["name"] = named(reg, self.data().get("name"), w)
            save(reg)
            return w
        if method == "DELETE" and len(parts) == 3 and parts[:2] == ["api", "workspaces"]:
            delete(reg, find(reg, parts[2]))
            save(reg)
            return {}
        if method == "POST" and parts == ["api", "quit"]:
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return {}
        return None

    def route(self) -> None:
        if not self.local():
            return self.out(403, {"error": "local use only"})
        try:
            got = self.answer(self.command, [unquote(p) for p in urlsplit(self.path).path.split("/") if p])
        except (ValueError, KeyError, StopIteration) as e:
            return self.out(400, {"error": str(e) or "not possible"})
        except OSError as e:
            return self.out(500, {"error": str(e)})
        if got is None:
            return self.out(404, {"error": "not found"})
        self.out(200, got, ("text/javascript" if self.path.startswith("/web/") else "text/html") if isinstance(got, bytes) else "application/json")

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = route


def hub_url(reg: dict) -> str:
    return f"http://127.0.0.1:{reg['hub']}/"


def ensure_hub(reg: dict) -> str:
    url = hub_url(reg)
    if get(url + "api/workspaces") is None:
        log = HOME / "logs" / "hub.log"
        p, end = spawn([sys.executable, "-u", str(Path(__file__).resolve()), "serve"], log, ROOT), time.time() + 20
        while get(url + "api/workspaces") is None:
            if time.time() > end or p.poll() is not None:
                raise ValueError(f"the first screen did not start ({log}): {last(log)}")
            time.sleep(0.3)
    return url


def command() -> Path:
    """Where `install` puts the `shape` command."""
    if WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Microsoft" / "WindowsApps" / "shape.cmd"
    return Path.home() / ".local" / "bin" / "shape"


def install() -> list:
    """The `shape` command for every terminal and an icon on the desktop, both for this copy of SHAPE."""
    me, made, cmd = Path(__file__).resolve(), [], command()
    if WINDOWS:
        cmd.parent.mkdir(parents=True, exist_ok=True)
        cmd.write_text(f'@echo off\r\n"{python_of(ROOT)}" "{me}" %*\r\n', encoding="utf-8")
        made.append(str(cmd))
        ps = ("$d = [Environment]::GetFolderPath('Desktop'); $s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'SHAPE.lnk')); "
              f"$s.TargetPath = '{python_of(ROOT, True)}'; $s.Arguments = '\"{me}\"'; $s.WorkingDirectory = '{ROOT}'; "
              f"$s.IconLocation = '{UI / 'web' / 'shape.ico'}'; $s.Description = 'SHAPE'; $s.Save(); Join-Path $d 'SHAPE.lnk'")
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
        made.append(r.stdout.strip() or f"no desktop icon: {r.stderr.strip()[:200]}")
        return made
    text = f'#!/bin/sh\nexec "{python_of(ROOT)}" "{me}" "$@"\n'
    targets = [cmd]
    if (Path.home() / "Desktop").is_dir():
        targets.append(Path.home() / "Desktop" / ("SHAPE.command" if sys.platform == "darwin" else "shape.sh"))
    for t in targets:
        t.parent.mkdir(parents=True, exist_ok=True)
        t.write_text(text, encoding="utf-8")
        t.chmod(0o755)
        made.append(str(t))
    if str(targets[0].parent) not in os.environ.get("PATH", "").split(os.pathsep):
        made.append(f"add {targets[0].parent} to PATH to type `shape` anywhere")
    return made


def main(argv: list | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    for out in (sys.stdout, sys.stderr):  # a name the terminal cannot show must not stop the command
        if out is not None and hasattr(out, "reconfigure"):
            out.reconfigure(errors="replace")
    what = args[0] if args else ""
    try:
        if what in ("-h", "--help", "help"):
            print(__doc__)
            return 0
        reg = load()
        if what == "serve":
            ThreadingHTTPServer.request_queue_size = 128
            server = ThreadingHTTPServer(("127.0.0.1", reg["hub"]), Hub)
            print(f"SHAPE {hub_url(reg)}", flush=True)
            server.serve_forever()
        elif what == "list":
            for w in rows(reg):
                mark = "running" + (f" ({w['project']})" if w.get("project") else "") if w["running"] else "stopped"
                print(f"{w['id']:>2}  {w['name']:<24} {mark:<22} {w['url']:<24} {w['projects']}")
        elif what == "add":
            ap = argparse.ArgumentParser(prog="shape add")
            ap.add_argument("folder")
            ap.add_argument("--name")
            ap.add_argument("--port", type=int)
            ap.add_argument("--lane", type=int)
            ap.add_argument("--home")
            a = ap.parse_args(args[1:])
            w = add(reg, Path(a.folder).expanduser().resolve(), a.name, a.port, a.lane, a.home)
            save(reg)
            print(f"workspace {w['id']} ({w['name']}): shape {w['id']}")
        elif what == "rename" and len(args) > 2:
            w = find(reg, args[1])
            w["name"] = named(reg, " ".join(args[2:]), w)
            save(reg)
            print(f"workspace {w['id']} is now {w['name']}")
        elif what == "stop":
            for w in ([find(reg, args[1])] if len(args) > 1 else reg["workspaces"]):
                try:
                    stop(w)
                except ValueError as e:
                    print(f"{w['id']} {w['name']}: {e}")
            if len(args) == 1:
                get(hub_url(reg) + "api/quit", {})
        elif what == "install":
            print("\n".join(install()))
        else:
            hub = ensure_hub(reg)
            webbrowser.open(start(reg, find(reg, what)) if what else hub)
        return 0
    except ValueError as e:
        print(e, file=sys.stderr)
        if sys.stderr is None or what == "":  # started from the icon: no terminal shows the reason
            (HOME / "logs").mkdir(parents=True, exist_ok=True)
            (HOME / "logs" / "last_error.txt").write_text(str(e), encoding="utf-8")
        return 1


if __name__ == "__main__":
    sys.exit(main())
