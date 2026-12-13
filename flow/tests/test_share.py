"""A project saved as one .shape file and opened again: what goes in, what a bad file does, and that an opened one is for looking only."""
import contextlib
import hashlib
import http.client
import importlib.util
import io
import json
import lzma
import shutil
import sys
import tempfile
import threading
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "flow"), str(ROOT / "ui")]
import bundle as B  # noqa: E402
import run as FLOW  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="shape_share_")).resolve()
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def write(p, text):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


mine = TMP / "projects" / "lab"
write(mine / "project.json", json.dumps({"name": "lab", "schema": "s", "running": {"stage": "cad", "pid": 1}, "stages": {
    "concept": {"status": "done"}, "cad": {"status": "running"}}, "modules": [{"id": "M01", "name": "a", "cad": {"status": "running"}}], "todos": []}))
write(mine / "concept" / "design.json", json.dumps({"made_in": str(mine / "concept"), "by": "a.person@example.org", "home": str(Path.home() / "x")}))
write(mine / "modules" / "M01_a" / "opus" / "part.step", "ISO-10303-21; same")
write(mine / "modules" / "M01_a" / "opus" / "copy.step", "ISO-10303-21; same")
write(mine / "modules" / "M01_a" / "opus" / "reference" / "big.step", "left out")
write(mine / "modules" / "M01_a" / "opus" / "page.html", "<script>alert(1)</script>")
write(mine / "_old" / "x.json", "{}")
write(mine / "modules" / "M01_a" / "opus" / "work" / "review_build_0_old_1213" / "x.json", "{}")
write(mine / "CLAUDE.md", "do this")
(mine / "system").mkdir()
with zipfile.ZipFile(mine / "system" / "assets.zip", "w", zipfile.ZIP_DEFLATED) as z:
    z.write(mine / "modules" / "M01_a" / "opus" / "part.step", "M01/part.step")
    z.writestr("only_here.bin", b"\0\1\2")
with zipfile.ZipFile(mine / "input.docx", "w") as z:
    z.writestr("docProps/core.xml", "<dc:creator>A. Person</dc:creator>")
write(mine / "autopilot.json", '{"on": true}')
before = {p: p.read_bytes() for p in mine.rglob("*") if p.is_file()}
made = B.pack(mine, TMP / "lab.shape", "My lab", "for a friend", ["Person", "nobody"])
names = zipfile.ZipFile(TMP / "lab.shape").namelist()
check("save: the project goes into one file, the same content once, without old folders, the library, the autopilot and words for agents; what a person "
      "may have written lies on its own, the rest in packs; the project itself is as it was",
      made["files"] == 7 and sum(n.startswith("blobs/") for n in names) == 3 and sum(n.startswith("packs/") for n in names) == 2 and before == {p: p.read_bytes() for p in mine.rglob("*") if p.is_file()}, (made, names))
seen = {x["what"]: x for x in made["look"]}
check("save: it says what to look at before sending: an email address and a name from the list; the paths of this computer are replaced, so none is left",
      seen.get("email", {}).get("count") == 1 and "word Person" in seen and "word nobody" not in seen and "home path" not in seen
      and seen["author's name" + B.INSIDE]["examples"] == ["A. Person"], seen)
got = B.unpack(TMP / "lab.shape", TMP / "projects", shown="sent.shape")
index, design = (json.loads((got / f).read_text(encoding="utf-8")) for f in ("project.json", "concept/design.json"))
with zipfile.ZipFile(got / "system" / "assets.zip") as a, zipfile.ZipFile(mine / "system" / "assets.zip") as b:
    same = [(i.filename, i.date_time, a.read(i)) for i in a.infolist()] == [(i.filename, i.date_time, b.read(i)) for i in b.infolist()]
check("open: the archive of the assets, which the file holds as a list of its members, is there again with the same members; the rest is byte for byte",
      same and not (got / "CLAUDE.md").exists() and not (got / ".members").exists()
      and all((got / f).read_bytes() == (mine / f).read_bytes() for f in ("input.docx", "modules/M01_a/opus/part.step", "modules/M01_a/opus/copy.step")))
check("open: a new folder beside the one that is there, nothing of the sender's running, the sender's paths gone, and a note that it was received",
      got.name == "lab_2" and "running" not in index and index["stages"]["cad"]["status"] == "idle" and index["modules"][0]["cad"]["status"] == "idle"
      and design["made_in"] == "<project>\\concept".replace("\\", design["made_in"][9]) and design["home"].startswith("<home>")
      and json.loads((got / B.RECEIVED).read_text(encoding="utf-8"))["file"] == "sent.shape", (got.name, index, design))


def bad(change):
    z, out = zipfile.ZipFile(TMP / "lab.shape"), io.BytesIO()
    parts = {n: z.read(n) for n in z.namelist()}
    doc = json.loads(parts["manifest.json"])
    change(parts, doc)
    parts["manifest.json"] = json.dumps(doc).encode()
    with zipfile.ZipFile(out, "w") as o:
        for n, v in parts.items():
            o.writestr(n, v)
    (TMP / "bad.shape").write_bytes(out.getvalue())
    try:
        B.unpack(TMP / "bad.shape", TMP / "projects")
    except B.BAD as e:
        return str(e)
    return None


def first(doc):
    return doc["files"][0]


said = [bad(lambda p, d: first(d).update(path=x)) for x in ("../out.json", "C:/x.json", "a/../../b", "/etc/x", "received.json", "modules/M01_a/opus/reference/x", "con")]
said += [bad(lambda p, d: p.update({f"blobs/{first(d)['sha256']}": b"x" * first(d)["size"]})), bad(lambda p, d: p.update({"evil.exe": b"x"})),
         bad(lambda p, d: p.update({"packs/0.xz": p["packs/0.xz"] + b"x"})), bad(lambda p, d: p.update({"packs/0.xz": p["packs/0.xz"][:-8]})),
         bad(lambda p, d: p.update({"packs/0.xz": lzma.compress(b"x" * sum(b[1] for b in d["packs"][0]["blobs"]))})),
         bad(lambda p, d: p.update({"packs/0.xz": lzma.compress(lzma.decompress(p["packs/0.xz"]) + b"x")})),
         bad(lambda p, d: d["zips"][0]["members"][0].__setitem__(3, [1970, 1, 1, 0, 0, 0])), bad(lambda p, d: d["zips"][0]["members"][0].__setitem__(3, [2026, 13, 1, 0, 0, 0])),
         bad(lambda p, d: p.update({"packs/0.xz": lzma.compress(lzma.decompress(p["packs/0.xz"]), filters=[{"id": lzma.FILTER_LZMA2, "preset": 1, "dict_size": 200 * 1024 ** 2}])})),
         bad(lambda p, d: d["packs"][0].update(size=1)), bad(lambda p, d: d["zips"][0]["members"][0].__setitem__(0, "../x")),
         bad(lambda p, d: d["zips"][0].update(path="project.json")), bad(lambda p, d: d["packs"].pop()),
         bad(lambda p, d: d.update(format=9)), bad(lambda p, d: d["files"].append(dict(first(d))))]
check("open: a path out of the folder, a name that is no file name, a changed content, a member that does not belong, an unknown format and a file named "
      "twice are refused, and nothing of them stays",
      all(said) and sorted(x.name for x in (TMP / "projects").iterdir()) == ["lab", "lab_2"] and not (TMP / "out.json").exists(), said)

one = {"format": 1, "files": [{"path": "project.json", "sha256": hashlib.sha256(b'{"name": "old"}').hexdigest(), "size": 15}], "left_out": []}
with zipfile.ZipFile(TMP / "one.shape", "w") as z:
    z.writestr("manifest.json", json.dumps(one))
    z.writestr("card.json", json.dumps({"format": 1, "name": "old"}))
    z.writestr(f"blobs/{one['files'][0]['sha256']}", b'{"name": "old"}')
was = B.unpack(TMP / "one.shape", TMP / "projects")
with zipfile.ZipFile(TMP / "odd.shape", "w", zipfile.ZIP_LZMA) as z:
    z.writestr("manifest.json", json.dumps(one))
    z.writestr("card.json", "{}")
try:
    odd = B.unpack(TMP / "odd.shape", TMP / "projects")
except B.BAD as e:
    odd = str(e)
check("open: a member compressed in another way than the two in use is refused", "not used here" in str(odd), odd)
hint = {"format": 1, "files": [*one["files"], {"path": "CLAUDE.md", "sha256": hashlib.sha256(b"do this").hexdigest(), "size": 7}], "left_out": []}
with zipfile.ZipFile(TMP / "hint.shape", "w") as z:
    z.writestr("manifest.json", json.dumps(hint))
    z.writestr("card.json", json.dumps({"format": 1, "name": "hint"}))
    z.writestr(f"blobs/{one['files'][0]['sha256']}", b'{"name": "old"}')
    z.writestr(f"blobs/{hint['files'][1]['sha256']}", b"do this")
told = B.unpack(TMP / "hint.shape", TMP / "projects")
check("open: words for agents stay in the file, and the project says so", not (told / "CLAUDE.md").exists()
      and json.loads((told / B.RECEIVED).read_text(encoding="utf-8"))["not_opened"] == ["CLAUDE.md"])
shutil.rmtree(told)
check("open: a file of the first format opens as before", was.name == "old" and (was / "project.json").read_bytes() == b'{"name": "old"}')
shutil.rmtree(was)

kept = (got / "project.json").read_bytes()
words = io.StringIO()
argv, sys.argv = sys.argv, ["run.py", str(got), "system"]
try:
    with contextlib.redirect_stdout(words):
        FLOW.main()
    stopped = ""
except SystemExit as e:
    stopped = str(e)
sys.argv = argv
check("flow: no stage of a received project runs, and looking at its status writes nothing", "for looking only" in stopped
      and FLOW.status(got)["name"] == "lab" and (got / "project.json").read_bytes() == kept, stopped)

spec = importlib.util.spec_from_file_location("shape_app", ROOT / "ui" / "app.py")
APP = importlib.util.module_from_spec(spec)
spec.loader.exec_module(APP)
APP.CFG.projects, APP.CFG.runner, APP.CFG.python, APP.CFG.read_only, APP.CFG.lane = TMP / "projects", ROOT / "flow" / "run.py", sys.executable, False, 1
APP.CFG.incoming, APP.CFG.library, APP.CFG.assets = TMP / "incoming", TMP / "mine", TMP
APP.CFG.incoming.mkdir()
APP.downloads = lambda: TMP / "Downloads"
server = APP.ThreadingHTTPServer(("127.0.0.1", 0), APP.Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()


def ask(method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=60)
    c.request(method, path, body)
    r = c.getresponse()
    data = r.read()
    return r.status, (json.loads(data) if "json" in r.headers.get("Content-Type", "") and data else data), r.headers


sent = ask("POST", "/api/open?name=lab.shape", (TMP / "lab.shape").read_bytes())
page = ask("GET", "/api/p/lab_3")[1]
check("viewer: a .shape file is opened as a project that says it was received; a file that is none is refused with a reason",
      sent[0] == 200 and sent[1] == {"name": "lab_3"} and page["received"]["title"] == "My lab" and page["autopilot"] is None
      and ask("POST", "/api/open?name=no.shape", b"hello")[0] == 400 and not list(APP.CFG.incoming.iterdir()), (sent[:2], page.get("received")))
refused = [ask(m, f"/api/p/lab_3/{w}", b"{}")[0] for m, w in (("POST", "run"), ("POST", "proxy"), ("POST", "resume"), ("PUT", "autopilot"), ("PUT", "input"), ("PUT", "answers"))]
html, own = (ask("GET", f"/f/{n}/modules/M01_a/opus/page.html")[2].get("Content-Security-Policy") for n in ("lab_3", "lab"))
check("viewer: nothing of a received project runs or changes, and a page in it is shown without its scripts; a page of one's own is as before",
      refused == [403] * 6 and html == "sandbox" and own is None and "script-src 'self'" in ask("GET", "/")[2]["Content-Security-Policy"], (refused, html, own))
one = ask("POST", "/api/p/lab/bundle", json.dumps({"title": "t", "words": "Person, "}))[1]
two = ask("POST", "/api/p/lab/bundle", json.dumps({"id": one["id"]}))
again = ask("POST", "/api/p/lab/bundle", b"{}")[1]
saved = ask("POST", "/api/p/lab/bundle", json.dumps({"id": again["id"], "save": True}))[1]
check("viewer: saving shows what goes in first; cancel leaves nothing, save puts the file into Downloads",
      one["files"] == 7 and two[0] == 200 and B.check(Path(saved["file"]))["files"] == 7 and Path(saved["file"]).parent == TMP / "Downloads"
      and not list(APP.CFG.incoming.iterdir()), (one, two, saved))
server.shutdown()
shutil.rmtree(TMP, ignore_errors=True)
print(json.dumps({"passed": sum(ok), "total": len(ok)}))
sys.exit(0 if all(ok) else 1)
