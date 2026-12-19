import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOL))
import attached as AT  # noqa: E402
import chat as CH  # noqa: E402

ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="shape_attached_")).resolve()
    files = tmp / "input" / "files"
    files.mkdir(parents=True)
    (files / "note.txt").write_text("kept", encoding="utf-8")
    with zipfile.ZipFile(files / "given.zip", "w") as z:
        z.writestr("top/request.txt", "## 1. Workflow\n\ncoat the foil\n")
        z.writestr("top/library/plate.step", "ISO-10303-21;")
        z.writestr("top/a/photo.png", b"one")
        z.writestr("top/b/photo.png", b"two")
        z.writestr("top/note.txt", "another note")
        z.writestr("top/.hidden", "x")
        z.writestr("__MACOSX/top/._request.txt", "x")
        z.writestr("../../outside.txt", "stays inside")
    got = AT.unpack(files)
    names = sorted(p.name for p in files.iterdir())
    check("an archive among the files of the request becomes its files beside the others and goes; a hidden file and the folder of "
          "another system are left out; two files of one name both stay, the later one under the name of its folder",
          len(got) == 1 and got[0]["zip"] == "given.zip" and not got[0].get("why")
          and names == sorted(["b_photo.png", "note.txt", "outside.txt", "photo.png", "plate.step", "request.txt", "top_note.txt"]), (got, names))
    check("a file the person had there keeps its text, and no file lands outside the folder",
          (files / "note.txt").read_text(encoding="utf-8") == "kept" and (files / "top_note.txt").read_text(encoding="utf-8") == "another note"
          and not (tmp / "outside.txt").exists() and not (tmp.parent / "outside.txt").exists() and (files / "photo.png").read_bytes() == b"one")
    check("each file is told with the path it had in the archive",
          {"name": "plate.step", "from": "top/library/plate.step"} in got[0]["files"] and {"name": "b_photo.png", "from": "top/b/photo.png"} in got[0]["files"])
    check("the text files are given in full, the others only by name and size",
          dict(AT.texts(files)).get("request.txt", "").startswith("## 1. Workflow") and "plate.step" not in dict(AT.texts(files))
          and {r["name"] for r in AT.listing(files)} == set(names))
    (files / "broken.zip").write_bytes(b"not an archive")
    with zipfile.ZipFile(files / "same.zip", "w") as z:
        z.writestr("request.txt", "## 1. Workflow\n\ncoat the foil\n")
    again = {g["zip"]: g for g in AT.unpack(files)}
    check("an archive that cannot be read stays as it is with the reason; a file that is there already with the same content is not written twice",
          (files / "broken.zip").is_file() and "could not be read" in again["broken.zip"]["why"] and not again["broken.zip"]["files"]
          and again["same.zip"]["files"] == [{"name": "request.txt", "from": "request.txt"}] and not (files / "same.zip").exists()
          and len(list(files.glob("*request*"))) == 1, again)
    info = zipfile.ZipInfo("메모.txt".encode("cp949").decode("cp437"))
    check("a name written in the local code page of an archive made on Windows is read as the person wrote it", AT.written(info) == "메모.txt", AT.written(info))
    a, b = tmp / "a.png", tmp / "b.jpg"
    a.write_bytes(b"x")
    b.write_bytes(b"y")
    told, pics = CH.shown({"pictures": [str(a), str(tmp / "gone.png"), str(files / "note.txt")],
                           "history": [{"who": "person", "text": "", "pics": [str(b)]}, {"who": "person", "text": "this", "pics": [str(a)]}]})
    check("the helper is told to open the pictures of this message, and the earlier ones of the talk only when asked; a picture that is gone "
          "or a file that is no picture is not named",
          pics == [a, b] and "a picture into the chat" in told and f"- {a}" in told and "gone.png" not in told and "note.txt" not in told
          and told.index(str(a)) < told.index("earlier in this conversation") < told.index(str(b)), told)
    check("a message with only a picture stays in the talk the helper reads, and a talk with no picture tells it nothing more",
          CH.history([{"who": "person", "text": "", "pics": [str(b)]}, {"who": "bot", "text": "It shows the rack."}])
          == "Person: (no words) (with a picture)\nHelper: It shows the rack." and CH.shown({"history": [{"who": "person", "text": "hi"}]}) == ("", []))
    shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps({"passed": sum(ok), "total": len(ok)}))
    return 0 if all(ok) else 1


if __name__ == "__main__":
    sys.exit(main())
