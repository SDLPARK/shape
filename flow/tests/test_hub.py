import http.client
import json
import shutil
import socket
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ui"))
import shape as SH  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="shape_hub_")).resolve()
SH.HOME = TMP / "home"
ok = []
STUB = '''import argparse, json, os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
ap = argparse.ArgumentParser()
for k in ("--projects", "--port", "--lane", "--hub"):
    ap.add_argument(k)
ap.add_argument("--no-browser", action="store_true")
a = ap.parse_args()
class H(BaseHTTPRequestHandler):
    def log_message(self, *x):
        pass
    def do_GET(self):
        b = json.dumps({"running": False} if self.path == "/api/job" else {"projects": a.projects, "pid": os.getpid(), "hub": a.hub}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)
ThreadingHTTPServer(("127.0.0.1", int(a.port)), H).serve_forever()
'''


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def refused(fn):
    try:
        fn()
    except ValueError as e:
        return str(e)
    return ""


def free() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


stub = TMP / "old"
(stub / "ui").mkdir(parents=True)
(stub / "ui" / "app.py").write_text(STUB, encoding="utf-8")
reg = SH.load()
first = reg["workspaces"][0]
check("the first time there is one workspace: the projects folder of this SHAPE, on lane 1",
      len(reg["workspaces"]) == 1 and first["id"] == 1 and Path(first["projects"]) == ROOT / "projects" and first["lane"] == 1
      and (SH.HOME / "workspaces.json").is_file(), reg)
two = SH.add(reg, TMP / "two", " Second   one ", home=stub)
check("a new workspace gets the next number, and an address and a lane no other has",
      two["id"] == 2 and two["name"] == "Second one" and two["port"] not in (first["port"], reg["hub"]) and two["lane"] == 2
      and Path(two["home"]) == stub, two)
check("a folder that is a workspace already, a path that is not whole, a folder with nothing above it, a taken lane and a folder with no SHAPE "
      "are refused",
      "already" in refused(lambda: SH.add(reg, TMP / "two")) and "whole path" in refused(lambda: SH.add(reg, "three"))
      and "does not exist" in refused(lambda: SH.add(reg, TMP / "no" / "three")) and "address or lane" in refused(lambda: SH.add(reg, TMP / "three", lane=2))
      and "no SHAPE" in refused(lambda: SH.add(reg, TMP / "three", home=TMP)) and len(reg["workspaces"]) == 2)
check("a workspace is found by its number or its name", SH.find(reg, "2") is two and SH.find(reg, "second ONE") is two and SH.find(reg, 1) is first
      and "no workspace" in refused(lambda: SH.find(reg, "9")))
reg["hub"] = free()
two["port"] = free()
SH.save(reg)
server = ThreadingHTTPServer(("127.0.0.1", 0), SH.Hub)
threading.Thread(target=server.serve_forever, daemon=True).start()


def ask(method, path, body=None, host=None):
    c = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=120)
    c.request(method, path, None if body is None else json.dumps(body), {"Host": host} if host else {})
    r = c.getresponse()
    data = r.read()
    return r.status, (json.loads(data) if "json" in r.headers.get("Content-Type", "") else data)


page, listed = ask("GET", "/"), ask("GET", "/api/workspaces")[1]["workspaces"]
check("the first screen: the page, and every workspace with its folder, its address and whether its viewer runs",
      page[0] == 200 and b"Workspaces" in page[1] and [w["id"] for w in listed] == [1, 2] and listed[1]["running"] is False
      and listed[1]["url"] == f"http://127.0.0.1:{two['port']}/" and listed[0]["count"] >= 1, listed)
check("the first screen answers this computer only", ask("GET", "/api/workspaces", host="shape.example")[0] == 403)
opened = ask("POST", "/api/workspaces/2/open", {})
now = SH.state(two)
check("opening a workspace starts its viewer with its folder, its address and the first screen to go back to; opening it again starts no second one",
      opened[0] == 200 and opened[1]["url"] == f"http://127.0.0.1:{two['port']}/" and now["running"] and not now["other"] and (TMP / "two").is_dir()
      and SH.get(opened[1]["url"] + "api/where")["hub"] == f"http://127.0.0.1:{reg['hub']}/"
      and ask("POST", "/api/workspaces/2/open", {})[0] == 200 and SH.state(two)["pid"] == now["pid"], (opened, now))
real = SH.state
SH.state = lambda w: {**real(w), "busy": True, "project": "lab"}
check("a workspace is not deleted while a job runs in it", ask("DELETE", "/api/workspaces/2")[0] == 400 and [w["id"] for w in SH.load()["workspaces"]] == [1, 2] and real(two)["running"])
SH.state = real
stopped, end = ask("POST", "/api/workspaces/2/stop", {}), time.time() + 15
while SH.state(two)["running"] and time.time() < end:
    time.sleep(0.3)
gone = ask("DELETE", "/api/workspaces/2")
check("stopping closes the viewer; then the workspace can leave the list, and its folder stays",
      stopped[0] == 200 and not SH.state(two)["running"] and gone[0] == 200 and [w["id"] for w in SH.load()["workspaces"]] == [1]
      and (TMP / "two").is_dir(), (stopped, gone))
kept = ask("GET", "/api/workspaces")[1]["deleted"]
back = ask("POST", "/api/workspaces", {"name": kept[0]["name"], "projects": kept[0]["projects"]})
check("a deleted workspace is listed apart and comes back with its name, address and lane", [w["projects"] for w in kept] == [str(TMP / "two")]
      and {k: back[1][k] for k in ("id", "name", "port", "lane", "home")} == {k: two[k] for k in ("id", "name", "port", "lane", "home")}
      and ask("GET", "/api/workspaces")[1]["deleted"] == [], (kept, back))
ask("POST", "/api/workspaces/2/open", {})
end, ran, gone = time.time() + 15, SH.state(two)["running"], ask("DELETE", "/api/workspaces/2")
while SH.state(two)["running"] and time.time() < end:
    time.sleep(0.3)
check("deleting a workspace whose viewer is open closes the viewer first", ran and gone[0] == 200 and not SH.state(two)["running"] and (TMP / "two").is_dir(), (ran, gone))
made = ask("POST", "/api/workspaces", {"name": "Third", "projects": str(TMP / "three")})
check("a workspace made on the first screen is kept, and one with no folder is refused",
      made[0] == 200 and made[1]["id"] == 2 and SH.find(SH.load(), "third")["projects"] == str(TMP / "three")
      and ask("POST", "/api/workspaces", {"name": "x"})[0] == 400, made)
renamed = ask("PUT", "/api/workspaces/2", {"name": "  Slurry   test "})
check("a workspace takes a new name and keeps its number, folder and address; a name another one has, an empty one and a bare number are refused",
      renamed[0] == 200 and renamed[1]["name"] == "Slurry test" and renamed[1]["id"] == 2 and renamed[1]["projects"] == str(TMP / "three")
      and SH.find(SH.load(), "slurry test")["id"] == 2 and ask("PUT", "/api/workspaces/2", {"name": "projects"})[0] == 400
      and ask("PUT", "/api/workspaces/2", {"name": " "})[0] == 400 and ask("PUT", "/api/workspaces/2", {"name": "7"})[0] == 400
      and ask("PUT", "/api/workspaces/2", {"name": "slurry TEST"})[0] == 200 and SH.main(["rename", "1", "All", "work"]) == 0
      and [w["name"] for w in SH.load()["workspaces"]] == ["All work", "slurry TEST"], renamed)
server.shutdown()
shutil.rmtree(TMP, ignore_errors=True)
print(json.dumps({"passed": sum(ok), "total": len(ok)}))
sys.exit(0 if all(ok) else 1)
