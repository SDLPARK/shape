"""The CAD file itself on a maker's page (ui/cadfile.py), against made-up sites: which file is for a part number, how it is asked for, and
what is said when there is none or SHAPE is not let in. No internet."""
import io
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "ui"), str(ROOT / "flow")]
import cadfile as C  # noqa: E402

ok = []


def check(name, good, seen=""):
    ok.append(bool(good))
    print(("PASS " if good else "FAIL ") + name + ("" if good else f"  {seen}"))


def packed(*names):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n in names:
            z.writestr(n, "x" * 40)
    return b.getvalue()


STEP, DRAWING = b"ISO-10303-21;\nHEADER;", packed("a.dxf")
page = lambda body, title="": f"<!DOCTYPE html><html><head><title>{title}</title><style>.cad{{}}</style></head><body>{body}</body></html>".encode()  # noqa: E731
WEB = {
    "https://pump.example/n84": page('<h2>Downloads</h2><a href="/cad/N84.3_MI.step">CAD</a> <a href="/cad/N840_MI.step">CAD</a><a href="/n84.pdf">3D PDF</a>', "N 84"),
    "https://pump.example/cad/N84.3_MI.step": STEP, "https://pump.example/cad/N840_MI.step": STEP,
    "https://drive.example/p/AX-200": page('<a href="/dl?id=1&amp;f=2d.zip">2D drawing</a> <a href="/p/AX-200/downloads">Downloads and CAD</a>', "AX-200 drive"),
    "https://drive.example/dl?id=1&f=2d.zip": DRAWING,
    "https://drive.example/p/AX-200/downloads": page('AX-200 3D model <a href="/f/77.zip">Download</a>'),
    "https://drive.example/f/77.zip": packed("ax200.stp", "read.txt"),
    "https://arm.example/downloads": page('<a href="/u/1.STEP">Arm 6 (A6-1305)</a><a href="/u/2.STEP">Control Box Pro (MC1300)</a>'),
    "https://arm.example/u/1.STEP": STEP, "https://arm.example/u/2.STEP": STEP,
    "https://rail.example/RX-12": page('<script>var cad = "Download CAD"</script>RX-12 rail <a href="/login?f=RX-12.step">RX-12 STEP</a> <button>Laser 3D profiler</button> <button>CAD files</button>'),
    "https://valve.example/VQ-20": page('VQ-20 <a href="https://webapi.partcommunity.com/x?part=VQ-20">3D CAD</a>'),
    "https://shut.example/robots.txt": b"User-agent: *\nDisallow: /cad/",
    "https://front.example/": page("welcome"),
}
asked = []


def get(url, part=None, most=0):
    asked.append((url, part))
    if url not in WEB:
        return (403 if "refuse" in url else 404), url, b""
    text = WEB[url]
    return (206, url, text[-65536:] if part.startswith("bytes=-") else text[:2048]) if part else (200, url, text)


find = lambda url, number: C.find(C.Site(get), url, number)  # noqa: E731
got = find("https://pump.example/n84", "N 84.3 DC-B")
check("the file of the product is told from that of a longer number beside it, and said to be the closest, not the very one",
      (got["state"], got["file"], got["name"], got["exact"]) == ("file", "https://pump.example/cad/N84.3_MI.step", "N84.3_MI.step", False), got)
got = find("https://drive.example/p/AX-200", "AX-200")
check("a drawing in a zip is no CAD model: the downloads page of the product is read next and its file is found",
      (got["state"], got["file"]) == ("file", "https://drive.example/f/77.zip"), got)
check("a file is only asked for by its first and last bytes", all(p for u, p in asked if u.rsplit(".", 1)[-1].lower() in ("zip", "step")), asked)
got = find("https://arm.example/downloads", "AC1300")
check("a list whose files carry another number gives no file, and is not a page of the product", got["state"] == "far" and not got["file"], got)
got = find("https://rail.example/RX-12", "RX-12")
check("a file behind a login is left to the person: the page opens at its CAD button, not at another word with 3D in it",
      got["state"] == "page" and got["press"] == "CAD files" and got["url"].endswith("#:~:text=CAD%20files") and not any("login" in u for u, _ in asked), got)
got = find("https://valve.example/VQ-20", "VQ-20")
check("the maker's link to its part in the CAD portal is handed on, and the portal is not opened",
      got["state"] == "portal" and got["file"].startswith("https://webapi.partcommunity.com/") and not any("partcommunity" in u for u, _ in asked), got)
n = len(asked)
states = [find(u, "X-1")["state"] for u in ("https://shut.example/cad/x-1", "https://refuse.example/x-1", "https://pump.example/old", "https://front.example/", "https://3dfindit.com/x-1")]
check("what robots.txt closes and what refuses is said to be closed, a page that is not there and the front page of a site to be gone",
      states == ["closed", "closed", "gone", "gone", "closed"] and ("https://shut.example/cad/x-1", None) not in asked[n:], (states, asked[n:]))
site, before = C.Site(get), len(asked)
for i in range(6):
    C.find(site, f"https://refuse.example/{i}", "X-1")
check("a site that refuses is left alone after two tries", len(asked) - before == 3, asked[before:])
out = {}
C.look([{"id": i, "url": u, "number": x} for i, (u, x) in enumerate((("https://pump.example/n84", "N84.3"), ("https://valve.example/VQ-20", "VQ-20"), ("https://pump.example/old", "N1")))],
       out.__setitem__, get)
check("several products are looked up together, each with its own answer", {i: x["state"] for i, x in out.items()} == {0: "file", 1: "portal", 2: "gone"}, out)
print(json.dumps({"passed": sum(ok), "total": len(ok)}))
sys.exit(0 if all(ok) else 1)
