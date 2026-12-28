"""A project saved as one .shape file and opened again: what goes in, what a bad file does, and that an opened one is for looking only."""
import contextlib
import hashlib
import http.client
import importlib.util
import io
import json
import lzma
import os
import shutil
import sys
import tempfile
import threading
import time
import zipfile
import zlib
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
    "concept": {"status": "done"}, "cad": {"status": "running"}, "system": {"status": "done", "isaac": {"status": "running", "note": "x"}}}, "modules": [{"id": "M01", "name": "a", "cad": {"status": "running"}}], "todos": []}))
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
write(mine / "modules" / "M01_a" / "opus" / "logs" / "r_run.json", '{"result": {"round_cost_usd": 1.25, "n": 3}, "cost_usd": 7}')
write(mine / "modules" / "M01_a" / "opus" / "logs" / "run.log", "Session ended, this round cost $1.25\nReview: 1 of 2 released, 0.31 USD (x.json)")
B.pack(mine, TMP / "free.shape", costs=False)
free, log = B.unpack(TMP / "free.shape", TMP / "free") / "modules" / "M01_a" / "opus" / "logs", "Session ended, this round cost -\nReview: 1 of 2 released (x.json)"
check("save: what the sessions cost can be left out: the numbers are gone from the records and the logs, the rest stays; the project keeps them",
      json.loads((free / "r_run.json").read_text(encoding="utf-8")) == {"result": {"round_cost_usd": None, "n": 3}, "cost_usd": None}
      and (free / "run.log").read_text(encoding="utf-8") == log and "1.25" in (mine / "modules" / "M01_a" / "opus" / "logs" / "run.log").read_text(encoding="utf-8"))
shutil.rmtree(mine / "modules" / "M01_a" / "opus" / "logs")
made = B.pack(mine, TMP / "lab.shape", "My lab", "for a friend", ["Person", "nobody"])
names = zipfile.ZipFile(TMP / "lab.shape").namelist()
check("save: the project goes into one file, the same content once, without old folders, the library, the autopilot and words for agents; what a person "
      "may have written lies on its own, the rest in packs; the project itself is as it was",
      made["files"] == 7 and sum(n.startswith("blobs/") for n in names) == 3 and sum(n.startswith("packs/") for n in names) == 2 and before == {p: p.read_bytes() for p in mine.rglob("*") if p.is_file()}, (made, names))
seen = {x["what"]: x for x in made["look"]}
shown_ = B.pack(mine, TMP / "shown.shape", words=["Person"], emails=False)
check("save: email addresses are hidden, or shown among what to look at when they are to stay; a name from the list is found; the paths of this "
      "computer are replaced, so none is left",
      made["hidden"].get("email addresses") == 1 and "email" not in seen and {x["what"] for x in shown_["look"]} >= {"email", "word Person"} and "word Person" + B.INSIDE in seen and "word nobody" not in seen and "home path" not in seen
      and seen["author's name" + B.INSIDE]["examples"] == ["A. Person"], seen)
got = B.unpack(TMP / "lab.shape", TMP / "projects", shown="sent.shape")
index, design = (json.loads((got / f).read_text(encoding="utf-8")) for f in ("project.json", "concept/design.json"))
with zipfile.ZipFile(got / "system" / "assets.zip") as a, zipfile.ZipFile(mine / "system" / "assets.zip") as b:
    same = [(i.filename, i.date_time, a.read(i)) for i in a.infolist()] == [(i.filename, i.date_time, b.read(i)) for i in b.infolist()]
check("open: the archive of the assets, which the file holds as a list of its members, is there again with the same members; the rest is byte for byte",
      same and not (got / "CLAUDE.md").exists() and not (got / ".members").exists()
      and all((got / f).read_bytes() == (mine / f).read_bytes() for f in ("input.docx", "modules/M01_a/opus/part.step", "modules/M01_a/opus/copy.step")))
check("open: a new folder beside the one that is there, nothing of the sender's running, the sender's paths gone, and a note that it was received",
      got.name == "lab_2" and "running" not in index and index["stages"]["cad"]["status"] == "idle" and index["stages"]["system"]["isaac"]["status"] == "idle" and index["modules"][0]["cad"]["status"] == "idle"
      and design["made_in"] == "<project>\\concept".replace("\\", design["made_in"][9]) and design["home"].startswith("<folder>")
      and json.loads((got / B.RECEIVED).read_text(encoding="utf-8"))["file"] == "sent.shape", (got.name, index, design))


real = B.cleaned


def meanwhile(jobs, *given):  # the open page asks how the project stands, which writes project.json again
    out = real(jobs, *given)
    (got / "project.json").write_text(json.dumps({**index, "updated": "later"}), encoding="utf-8")
    return out


kept = (got / "project.json").read_bytes()
B.cleaned = meanwhile
B.pack(got, TMP / "busy.shape")
B.cleaned = real
(got / "project.json").write_bytes(kept)
check("save: project.json written again while the project is packed goes in as it was read, so the file opens",
      "project.json" in {f["path"] for f in json.loads(zipfile.ZipFile(TMP / "busy.shape").read("manifest.json"))["files"]})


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

far = TMP / "projects" / "far"
write(far / "project.json", json.dumps({"name": "far", "ran": "/backup/labuser77_sim/job/usd/base.usda", "who": "labuser77 ran it", "web": "https://example.org/data/x.html"}))
write(far / "usd" / "base.usda", '#usda 1.0\n( subLayers = [@/backup/labuser77/isaac/geo.usda@] )\nrel x = </root/joints/j1>\n')
write(far / "logs" / "labuser77.log", "D:\\jobs\\kim\\a.step then /usr/bin/python and C:\\Program Files\\x.exe, temp in C:\nnext")
write(far / "_old" / "labuser77" / "x", "")
hid = B.pack(far, TMP / "far.shape")
back = B.unpack(TMP / "far.shape", TMP / "out")
text = "".join(p.read_text(encoding="utf-8") for p in back.rglob("*") if p.is_file() and p.name != B.RECEIVED)
names = zipfile.ZipFile(TMP / "far.shape").read("manifest.json").decode() + " ".join(str(p) for p in back.rglob("*"))
check("save: folders of other computers are hidden too, and an account seen in one is hidden wherever it stands, in text, in names of files and in what "
      "was left out; paths that are nobody's, prim paths and addresses of the web stay",
      "labuser77" not in text + names and "backup" not in text and "kim" not in text and hid["accounts"] >= 1 and hid["hidden"]["folders"] == 3
      and "@<folder>/geo.usda@" in text and "</root/joints/j1>" in text and "https://example.org/data/x.html" in text and "/usr/bin/python" in text
      and "C:\\Program Files\\x.exe" in text and "temp in C:\nnext" in text and "<user> ran it" in text, (hid, text))
shutil.rmtree(far)

def hide(text, name):
    c = B.Cleaner([(B.path_rx(Path("C:/Users/mine")), b"<home>")], [])
    return c.clean(text.encode("utf-8"), name).decode("utf-8"), c
inner = {"p": "C:\\Users\\bob12\\x.py", "q": ["/home/bob12/a b.usd", "D:\\lab\\folder\\"], "e": 'File "D:\\lab\\x.py", line 3\nnext bob@x.org', "u": "\u00e9 \U0001f600"}
deep_, _ = hide(json.dumps({"a": json.dumps({"b": json.dumps(inner)}), "t": "/home/bob12/plan.md says that it needs 3 vials.", "n": 1.50}), "x.json")
got_ = json.loads(deep_)
xml, _ = hide("<r><user>x</user><uri>/home/bob12/a.stl</uri></r>", "x.urdf")
code, seen_ = hide("import os\nbob = 1\np = '/home/bob12/x.py'\nq = \"D:\\\\lab\\\\\"\nr = {'/root/joint1': '/Data/v1', 'u': '/users/me'}\n", "x.py")
two, _ = hide(json.dumps({"/home/a1/x.step": 1, "/home/b1/x.step": 2, "again": {"/home/b1/x.step": 3}}), "x.json")
line, _ = hide("s = 'a\\n/home/bob12/x.py\\nC:\\\\Users\\\\mine\\\\y.py\\nnext words'\n", "x.py")
broken, told_ = hide('{"a": 1}\n', "x.json")
asset, _ = hide("@/backup/bob12/geo.usda@ @C:/lab/x/geo.usda@;D:/bob12/y.usda;/home/bob12/z.usda", "x.usda")
check("save: hiding never breaks what it changes: the strings of a JSON text are read and written again at every depth, the words after a path and after "
      "a line end stay, a tag stays a tag, a script can still be run; prim paths and the routes of a page are nobody's folders",
      json.loads(json.loads(got_["a"])["b"]) == {"p": "<folder>/x.py", "q": ["<folder>/a b.usd", "<folder>\\"],
                                                 "e": 'File "<folder>/x.py", line 3\nnext <email>', "u": inner["u"]}
      and got_["t"] == "<folder>/plan.md says that it needs 3 vials." and '"n": 1.5' in deep_ and xml == "<r><user>x</user><uri>[folder]/a.stl</uri></r>"
      and code == "import os\nbob = 1\np = '<folder>/x.py'\nq = \"<folder>\\\\\"\nr = {'/root/joint1': '/Data/v1', 'u': '/users/me'}\n"
      and json.loads(two) == {"<folder>/x.step": 1, "<folder>/x.step (2)": 2, "again": {"<folder>/x.step (2)": 3}}
      and line == "s = 'a\\n<folder>/x.py\\n<folder>/y.py\\nnext words'\n" and asset == "@<folder>/geo.usda@ @<folder>/geo.usda@;<folder>/y.usda;<folder>/z.usda" and broken == '{"a": 1}\n' and not seen_.found, (deep_, xml, code, asset, two, line, seen_.found))

secret, chance = rb"C:\Users\bob12\lab\x.png", b"\0\1q:\\ab\\cd\0"
cell = lambda kind, b: len(b).to_bytes(4, "big") + kind + b + b"crc4"
riff = lambda kind, b: kind + len(b).to_bytes(4, "little") + b + b"\0" * (len(b) % 2)
png = lambda *more: b"\x89PNG\r\n\x1a\n" + cell(b"IHDR", b"\0" * 13) + b"".join(more) + cell(b"IDAT", chance) + cell(b"IEND", b"")
jpg = lambda b: b"\xff\xd8\xff\xe1" + (len(b) + 2).to_bytes(2, "big") + b + b"\xff\xda\0\2" + chance + b"\xff\xd9"
webp = lambda *more: riff(b"RIFF", b"WEBP" + riff(b"VP8 ", chance) + b"".join(more))
mp4 = lambda b: b"".join((len(x) + 8).to_bytes(4, "big") + k + x for k, x in ((b"ftyp", b"isom"), (b"mdat", chance), (b"moov", b + b"\0")))
loud = {"a.png": png(cell(b"tEXt", b"Source\0" + secret)), "b.png": png(cell(b"zTXt", b"Source\0\0" + zlib.compress(secret))), "c.jpg": jpg(b"Exif\0\0" + secret),
        "d.jpg": jpg(b"Exif\0\0" + secret.decode().encode("utf-16-le")), "e.webp": webp(riff(b"EXIF", secret)), "f.mp4": mp4(secret), "g.png": b"no picture\0" + secret,
        "i.jpg": jpg(b"Exif\0\0") + jpg(b"Exif\0\0" + secret), "j.jpg": jpg(b"Exif\0\0")[:-2] + jpg(b"")[2:6] + jpg(b"Exif\0\0" + secret)[6:],
        "k.webp": webp() + secret, "l.mp4": mp4(b"") + secret, "m.jpg": cell(b"ftyp", b"heic")[:-4] + (len(secret) + 8).to_bytes(4, "big") + b"mdat" + secret,
        "n.png": png(cell(b"zTXt", b"Source\0\0" + (lambda z: z.compress(secret) + z.flush())(zlib.compressobj(9, zlib.DEFLATED, 9)))),
        "o.mp4": mp4(b"udta\xa9xyz\0\x12\x15\xc7+36.37+127.36/"), "q.mp4": mp4(b"udta\xa9xyz\0\x12\x15\xc7+00.00+127.36/"),
        "r.mp4": mp4(b"udtaloci" + b"\0" * 8 + b"\0\x7f\5\1\0\x24\4\1"), "p.png": png(cell(b"iTXt", b"x\0\1\0\0\0" + zlib.compress(b'<x exif:GPSLatitude="36,22N"/>'))),
        "h.png": png(cell(b"iTXt", b"XML:com.adobe.xmp\0\0\0\0\0by bob@lab.example.org"))}
quiet = {"a.png": png(cell(b"tEXt", b"Software\0Matplotlib")), "c.jpg": jpg(b"Exif\0\0"), "e.webp": webp(), "f.mp4": mp4(b""),
         "o.mp4": mp4(b"udta\xa9xyz\0\x12\x15\xc7+00.0000+000.0000/"), "r.mp4": mp4(b"udtaloci" + b"\0" * 20)}


def noted(name, data):
    c = B.Cleaner([], [])
    return c.clean(data, name) == data and bool(c.found)


exif = lambda lat, at: (b"Exif\0\0MM\0*\0\0\0\x08\0\2\1\x12\0\3\0\0\0\1\0\6\0\0\x88\x25\0\4\0\0\0\1\0\0\0\x26\0\0\0\0"  # noqa: E731
                        + at + lat + b"\0\0\0\0Artist")
here, gone = (exif(b"\0\2\0\5\0\0\0\1\0\0\0\x38" + b"\0" * 4 + b"36.22567", b"\0\1"), exif(b"\0" * 24, b"\0\0"))
xmp = b'<x exif:GPSLatitude="%s" tiff:Orientation="6"><exif:GPSLongitude>%s</exif:GPSLongitude>'
real = lambda b: len(b).to_bytes(4, "big") + b"eXIf" + b + zlib.crc32(b"eXIf" + b).to_bytes(4, "big")  # noqa: E731
placed = {"a.jpg": (jpg(here), jpg(gone)), "b.png": (png(real(here)), png(real(gone))), "c.webp": (webp(riff(b"EXIF", here)), webp(riff(b"EXIF", gone))),
          "d.jpg": (jpg(xmp % (b"36,22.2N", b"127")), jpg(xmp % (b"0" * 8, b"000"))), "e.heic": (cell(b"ftyp", b"heic")[:-4] + here, cell(b"ftyp", b"heic")[:-4] + gone)}


def place_gone(name, data, want):
    c = B.Cleaner([], [])
    return c.clean(data, name) == want and c.hid == {"places where a picture was taken": 1} and not c.found and c.clean(want, name) == want


check("pack: where a picture was taken is written over in the copy, in place; how it is turned and all else stays",
      all(place_gone(n, *x) for n, x in placed.items()), [n for n, x in placed.items() if not place_gone(n, *x)])
word = io.BytesIO()
with zipfile.ZipFile(word, "w") as z_:
    z_.writestr("word/media/image1.jpeg", placed["a.jpg"][0])
told_ = B.Cleaner([], [])
check("pack: a picture in a file that stays as it is, and says where it was taken, is told",
      told_.clean(word.getvalue(), "a.docx") == word.getvalue() and [x["examples"] for x in told_.found.values()] == [["word/media/image1.jpeg"]], told_.found)
bomb = cell(b"zTXt", b"a\0\0" + zlib.compress(b"\0" * (40 * 1024 ** 2)))
check("pack: what is packed in a picture is opened only so far, and one that was not looked at to its end is named", not B.said_in(png(*[bomb] * 12))[1] and B.said_in(loud["b.png"])[1])
check("pack: a folder or an email in what a picture says about itself is told; bytes of its pixels that look like one are not",
      all(noted(*x) for x in loud.items()) and not any(noted(*x) for x in quiet.items()), ([x for x in loud if not noted(x, loud[x])], [x for x in quiet if noted(x, quiet[x])]))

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
made = APP.CFG.projects / "lab" / "modules" / "M09_z" / "opus"
for k, name in enumerate(("result_before_f1", "result_before_f2", "result")):
    (made / name / "review").mkdir(parents=True)
    if name != "result":
        (made / name / "review" / "page.txt").write_text(name, encoding="utf-8")
        os.utime(made / name / "review" / "page.txt", (1e9 + k, 1e9 + k))
seen = [ask("GET", "/f/lab/modules/M09_z/opus/result/review/page.txt")[:2]]
(made / "result" / "DONE").write_text("", encoding="utf-8")
seen.append(ask("GET", "/f/lab/modules/M09_z/opus/result/review/page.txt")[0])
shutil.rmtree(made.parent)
check("viewer: while the model of a module is being made again, the one the system was made from is still shown; a finished result is never mixed with it",
      seen == [(200, b"result_before_f2"), 404], seen)
one = ask("POST", "/api/p/lab/bundle", json.dumps({"title": "t", "words": "Person, "}))[1]
two = ask("POST", "/api/p/lab/bundle", json.dumps({"id": one["id"]}))
again = ask("POST", "/api/p/lab/bundle", b"{}")[1]
saved = ask("POST", "/api/p/lab/bundle", json.dumps({"id": again["id"], "save": True}))[1]
check("viewer: saving shows what goes in first; cancel leaves nothing, save puts the file into Downloads",
      one["files"] == 7 and two[0] == 200 and B.check(Path(saved["file"]))["files"] == 7 and Path(saved["file"]).parent == TMP / "Downloads"
      and not list(APP.CFG.incoming.iterdir()), (one, two, saved))
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40
kept_pic = ask("POST", "/api/chat/picture", PNG)
pic = kept_pic[1].get("picture", "") if kept_pic[0] == 200 else ""
shown_pic = ask("GET", "/api/chat/picture/" + pic)
check("viewer: a picture given to the helper in the chat is kept under a name of the viewer's own and shown back; a file that is not a picture "
      "is refused, and so is a name that is not one of those",
      APP.PICTURE.fullmatch(pic) and shown_pic[0] == 200 and shown_pic[1] == PNG and shown_pic[2].get("Content-Type") == "image/png"
      and ask("POST", "/api/chat/picture", b"<svg onload=1>")[0] == 400 and ask("GET", "/api/chat/picture/..%2Fproject.json")[0] == 404
      and [p.name for p in (APP.CFG.incoming / "pictures").iterdir()] == [pic], (kept_pic[:2], shown_pic[0]))
check("viewer: the helper is handed the kept pictures of a message as paths, and nothing for a name it does not keep",
      APP.pictures([pic, "../../project.json", "0" * 32 + ".png", 7]) == [str(APP.CFG.incoming / "pictures" / pic)] and APP.pictures("x") == []
      and [APP.picture_kind(b) for b in (b"\xff\xd8\xff\xe0", b"GIF89a..", b"RIFF0000WEBPVP8 ", b"BM0000", b"")] == ["jpg", "gif", "webp", None, None])
kept_at, link = TMP / "elsewhere" / "kept", APP.CFG.projects / "linked"
kept_at.mkdir(parents=True)
(kept_at / "project.json").write_text("{}", encoding="utf-8")
if sys.platform == "win32":
    __import__("_winapi").CreateJunction(str(kept_at), str(link))
else:
    link.symlink_to(kept_at, target_is_directory=True)
APP.remove_project(link)
check("viewer: a project that is only linked into the folder leaves by its link, and stays where it is kept",
      not link.exists() and (kept_at / "project.json").is_file() and not list((APP.CFG.projects / "_deleted").glob("linked*")))
late = APP.CFG.projects / "bought"
write(late / "project.json", json.dumps({"name": "bought", "schema": "s", "stages": {"cad": {"status": "done"}}, "modules": [
    {"id": "M01", "name": "a", "cad": {"status": "done", "trace": "modules/M01_a/trace.json"}, "sim": {"status": "done"}}], "todos": []}))
write(late / "modules" / "M01_a" / "trace.json", json.dumps({"parts": [{"id": "P05", "name": "Motor", "maker": "Maker", "get": {"url": "https://maker.example/cad", "why": "login"}}]}))
state = lambda r: [(p["state"], p["late"], p["file"]) for p in r[1]["parts"]]
steps = [state(ask("GET", "/api/p/bought/get")), state(ask("PUT", "/api/p/bought/get", json.dumps({"similar": ["M01:P05"]}))),
         state(ask("POST", "/api/p/bought/vendor?key=M01:P05&name=motor.step", b"ISO-10303-21;")), state(ask("PUT", "/api/p/bought/get", json.dumps({"use": ["M01:P05"]}))),
         state(ask("PUT", "/api/p/bought/get", json.dumps({"sent": ["M01:P05"]}))), state(ask("PUT", "/api/p/bought/get", json.dumps({"use": ["M01:P05"]}))),
         state(ask("PUT", "/api/p/bought/get", json.dumps({"similar": ["M01:P05"]})))]
check("viewer: a maker's file can still be given once the simulation of the module is made and after its drawn shape was kept; the later word wins, "
      "and a file given again goes to the CAD agent again", steps == [[("open", True, None)], [("similar", True, None)], [("similar", True, "M01_P05_motor.step")],
      [("queued", True, "M01_P05_motor.step")], [("sent", True, "M01_P05_motor.step")], [("queued", True, "M01_P05_motor.step")], [("similar", True, "M01_P05_motor.step")]]
      and (late / "input" / "vendor" / "M01_P05_motor.step").read_bytes() == b"ISO-10303-21;", steps)
kit, bought = APP.CFG.projects / "kit", lambda i, maker, number, **k: {"id": i, "name": number, "maker": maker, "part_number": number,
                                                                    "get": {"url": f"https://{maker.lower()}.example/{number}", "why": "login", **k}}
write(kit / "project.json", json.dumps({"name": "kit", "schema": "s", "stages": {"cad": {"status": "done"}}, "modules": [
    {"id": m, "name": "a", "cad": {"status": "done", "trace": f"modules/{m}_a/trace.json"}, "sim": {"status": "idle"}} for m in ("M01", "M02")], "todos": []}))
write(kit / "modules" / "M01_a" / "trace.json", json.dumps({"explain": {"motions": [{"id": "slide", "parts": ["P02", "X"]}]}, "parts": [
    bought("P01", "HIWIN", "MGN12H"), {**bought("P02", "HIWIN", "MGN12H"), "piece_of": "P01"}, bought("P03", "Festo", "DSNU-12"),
    bought("P04", "Zimmer", "GEP2016"), bought("P05", "Odd", "X-1"), bought("P06", "KNF", "N84", at="maker")]}))
write(kit / "modules" / "M02_a" / "trace.json", json.dumps({"parts": [bought("P01", "Hiwin", "MGN12H")]}))
rows = lambda r: {g: [p for p in r[1]["parts"] if p["group"] == g] for g in dict.fromkeys(p["group"] for p in r[1]["parts"])}
first = rows(ask("GET", "/api/p/kit/get"))
check("viewer: the pieces a CAD agent drew of one bought product, in every module, are one product of the list, and the product that moves "
      "with a motion of its module is the one the person is asked for", {g: (len(p), p[0]["core"]) for g, p in first.items()} ==
      {"hiwin|mgn12h": (3, True), "festo|dsnu-12": (1, False), "zimmer|gep2016": (1, False), "odd|x-1": (1, False), "knf|n84": (1, False)}, first)


def packed(names):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n in names:
            z.writestr(n, "ISO-10303-21;")
    return b.getvalue()


write(TMP / "Downloads" / "MGN12H_R200.step", "ISO-10303-21;")
(TMP / "Downloads" / "dsnu.zip").write_bytes(packed(["cad/DSNU-12.stp", "readme.txt"]))
(TMP / "Downloads" / "two.zip").write_bytes(packed(["a.step", "b.step"]))
(TMP / "Downloads" / "three.zip").write_bytes(packed(["GEP2010.step", "GEP2016.step", "read.txt"]))
new = [x["name"] for x in ask("GET", "/api/downloads?since=1")[1]["files"]]
taken = rows(ask("POST", "/api/p/kit/vendor?key=M02:P01&name=MGN12H_R200.step&from=downloads"))
inner = rows(ask("POST", "/api/p/kit/vendor?key=M01:P03&name=dsnu.zip&from=downloads"))
both = ask("POST", "/api/p/kit/vendor?key=M01:P04&name=two.zip&from=downloads")
one_of = rows(ask("POST", "/api/p/kit/vendor?key=M01:P04&name=three.zip&from=downloads"))["zimmer|gep2016"][0]["file"]
used = rows(ask("PUT", "/api/p/kit/get", json.dumps({"use": ["M01:P01"]})))
check("viewer: a maker's file is taken from the Downloads folder for every piece of its product, a zip gives the one STEP file in it or the one "
      "with the part number, a zip with two that do not say is refused, and the word to use the file holds for all pieces", {"MGN12H_R200.step", "dsnu.zip", "two.zip"} <= set(new)
      and [(p["state"], p["file"]) for p in taken["hiwin|mgn12h"]] == [("added", "hiwin_mgn12h_MGN12H_R200.step")] * 3
      and inner["festo|dsnu-12"][0]["file"] == "festo_dsnu_12_DSNU-12.stp" and both[0] == 400 and not inner["zimmer|gep2016"][0]["file"] and one_of == "zimmer_gep2016_GEP2016.step"
      and [p["state"] for p in used["hiwin|mgn12h"]] == ["queued"] * 3 and (kit / "input" / "vendor" / "festo_dsnu_12_DSNU-12.stp").is_file(), (new, taken, both))
SITE = {"https://hiwin.example/cad/mgn": b"<html>MGN12H <a href='/f/MGN12H.step'>STEP</a></html>", "https://hiwin.example/f/MGN12H.step": b"ISO-10303-21;"}
APP.CADFILE.GET = lambda url, part=None, most=0: (200 if url in SITE else 404, url, SITE.get(url, b""))
asked = []
APP.CADPAGE.ASK = lambda folder, model, prompt, rec, cap, turns: (asked.append(prompt), (json.dumps({
    "p1": {"at": "maker", "url": "https://hiwin.example/cad/mgn", "opened": False, "note": "CAD tab, login"}, "p2": {"at": "none", "url": None, "note": "no CAD on the site"},
    "p3": {"at": "3dfindit", "url": "https://elsewhere.example", "note": "catalogue"}, "p4": {"at": "maker", "url": "javascript:alert(1)", "note": ""}}), 0.0, None))[1]
ask("POST", "/api/p/kit/pages", json.dumps({"groups": list(first), "lang": "ko"}))
for _ in range(100):
    found = rows(ask("GET", "/api/p/kit/get"))
    if not any(p[0]["page"] == "finding" or p[0]["page"] == "maker" and (p[0]["direct"] or {"state": "looking"})["state"] == "looking" for p in found.values()):
        break
    time.sleep(0.05)
ask("POST", "/api/p/kit/pages", json.dumps({"groups": ["hiwin|mgn12h", "knf|n84"]}))
for _ in range(100):
    instead = rows(ask("GET", "/api/p/kit/get"))["knf|n84"][0]
    if instead["page"] == "maker" and (instead["direct"] or {}).get("state") not in (None, "looking"):
        break
    time.sleep(0.05)
check("viewer: each product leads to the page where its maker's CAD is downloaded: the one an agent with only the web tools found on the maker's site, "
      "a 3Dfindit search where the catalogue is there, a word that none was found, and none for a page the CAD agent noted that is not there any more; a "
      "page the agent could not open says so unless its file was found, an address that is none is not shown, and no product is looked up twice", {g: (p[0]["page"], p[0]["link"]) for g, p in found.items()} ==
      {"hiwin|mgn12h": ("maker", "https://hiwin.example/cad/mgn"), "festo|dsnu-12": ("none", None), "zimmer|gep2016": ("3dfindit", "https://www.3dfindit.com/en/search?q=Zimmer%20GEP2016"),
       "odd|x-1": ("failed", None), "knf|n84": (None, None)} and found["hiwin|mgn12h"][2]["note"] == "CAD tab, login" and [p[0]["unseen"] for p in found.values()] == [False] * 5
      and len(asked) == 2 and "N84" in asked[1] and "MGN12H" not in asked[1] and "MGN12H" in asked[0] and "Korean" in asked[0] and "N84" not in asked[0]
      and {"WebFetch(domain:3dfindit.com)", "WebFetch(domain:*.partcommunity.com)"} <= set(APP.CADPAGE.DENY) and APP.CADPAGE.WEB == ["WebSearch", "WebFetch"], (found, asked))
check("viewer: a page of the maker is read for the file itself, and the row gets its address", {g: (p[0]["direct"] or {}).get("file") for g, p in found.items() if p[0]["page"] == "maker"}
      == {"hiwin|mgn12h": "https://hiwin.example/f/MGN12H.step"} and APP.read_json(kit / "to_get.json")["direct"]["knf|n84"]["state"] in ("gone", "far"), found)
check("viewer: the page the lookup found stands in for the one that is gone, also after it was read", (instead["link"], instead["direct"]["state"]) == ("https://hiwin.example/cad/mgn", "far")
      and rows(ask("GET", "/api/p/kit/get"))["knf|n84"][0]["link"] == "https://hiwin.example/cad/mgn", instead)
read, ended = APP.get_doc, []


def ends(root):  # the lookup of a product ends just after its list was read from the file
    doc = read(root)
    ended.append(APP.FINDING[str(root)].pop("odd|x-1", None))
    return doc


for state in APP.FINDING.values():
    state["odd|x-1"] = "finding"
APP.get_doc = ends
between = rows(ask("GET", "/api/p/kit/get"))["odd|x-1"][0]["page"]
APP.get_doc = read
check("viewer: a lookup that ends while the list is read leaves the product as being looked up, so that the page reads the list again",
      ended[:1] == ["finding"] and between == "finding", (ended, between))
server.shutdown()
shutil.rmtree(TMP, ignore_errors=True)
print(json.dumps({"passed": sum(ok), "total": len(ok)}))
sys.exit(0 if all(ok) else 1)
