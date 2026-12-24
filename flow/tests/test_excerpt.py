"""Only the chosen modules of a project go into the file for somebody who helps: a word planted in every other place must not come out of it."""
import csv
import io
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "ui")]
import bundle as B  # noqa: E402
import excerpt as X  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="shape_excerpt_")).resolve()
SECRET = "zebrafinch"  # stands in every place that is not of the chosen module
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def write(p, text):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text if isinstance(text, str) else json.dumps(text, ensure_ascii=False), encoding="utf-8")


def module(root, i, name, parts, step, extra):
    base = f"modules/{i}_{name}/opus"
    write(root / base / f"{i}_{name}.step", f"ISO-10303-21;\nDATA;\n#1=PRODUCT('{step}','{step}','',(#2));\nENDSEC;\nEND-ISO-10303-21;\n")
    write(root / base / "work/trace.json", {"schema": "cadtwin.trace.v3", "module": i, "parts": parts, "routes": [{"to": {"module": "M02", "port": f"{SECRET} port"}}], "explain": SECRET, **extra})
    out = io.StringIO()
    table = csv.DictWriter(out, ["id", "name", "function", "part_number", "reason"], lineterminator="\n")
    table.writeheader()
    table.writerows({k: p.get(k, "") for k in ("id", "name", "function", "part_number", "reason")} for p in parts)
    write(root / base / "bom.csv", out.getvalue())
    write(root / base / "work/parts_data.js", "window.CADTWIN_PARTS = " + json.dumps({"schema": "p", "units": "m", "note": SECRET, "parts": [{"name": p["name"], "visual": {"v": "AAAA"}, "of": SECRET} for p in parts]}) + ";\n")
    write(root / base / "session.log", SECRET)
    write(root / base / f"notes_{SECRET}.md", SECRET)
    return {"id": i, "name": name, "folder": f"modules/{i}_{name}", "state": "done", "kind": "new", "requirements": [SECRET], "sim": {"status": "done", "usd": f"{base}/{SECRET}.usd"},
            "cad": {"status": "done", "step": f"{base}/{i}_{name}.step", "trace": f"{base}/work/trace.json", "bom": f"{base}/bom.csv", "parts": f"{base}/work/parts_data.js", "report": SECRET, "cost_usd": 3}}


def project(name="bird_cell"):
    root = TMP / name
    shutil.rmtree(root, ignore_errors=True)
    gripper = {"id": "P01", "name": "Jaw", "function": "Closes on the cap that the feather_dryer brings through M02", "part_number": "JW-1", "reason": SECRET, "evidence": [SECRET]}
    screw = {"id": "P02", "name": "Screw", "function": "Holds the capper on the frame, away from the Plume Booth", "part_number": "SC-1"}
    dryer = {"id": "P01", "name": f"{SECRET} heat shield", "function": SECRET, "part_number": "FD-7781", "reason": SECRET}
    mods = [module(root, "M01", "capper", [gripper, screw], "Jaw for the feather dryer", {"cautions": [SECRET]}), module(root, "M02", "feather_dryer", [dryer], SECRET, {})]
    write(root / "project.json", {"schema": "shape.project.v1", "name": name, "title": f"{SECRET} line", "modules": mods, "input": {"workflow": SECRET}, "decisions": [SECRET], "costs": {"usd": 1},
                                  "stages": {"concept": {"status": "done", "design": "concept/design.json"}}})
    write(root / "concept/design.json", {"modules": [{"id": "M01", "device": "D02"}, {"id": "M02", "title": "Feather dryer with heat shield", "device": "D01"}], "goal": SECRET})
    write(root / "input/layout.json", {"space": {"size_m": [3, 2, None]}, "devices": [{"id": "D01", "name": "Plume Booth"}, {"id": "D02", "name": "Frame"}]})
    write(root / "input/workflow.md", f"Dry each {SECRET} feather with ethanol, then cap the feather jar.")
    write(root / "chat/log.json", [SECRET])
    write(root / f"system/{SECRET}.json", {"x": SECRET})
    return root


def make(root, name="a.shape", chosen=("M01",), title="Jaw grip", ask="Which jaw is best?", **more):
    out = TMP / name
    out.unlink(missing_ok=True)
    return out, X.make(root, out, list(chosen), title, ask, "solve", **more)


def refused(run):
    try:
        run()
    except ValueError as e:
        return str(e)
    return ""


def everything(file):
    return "\n".join(name + "\n" + data.decode("utf-8", "replace") for name, data in X.contents(file))


def main():
    root = project()
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    file, got = make(root)
    text = everything(file)
    check("the planted word is nowhere in the file, its names, its card and its list", SECRET not in text.lower())
    check("nor the other module, its parts and the project", not any(w in text.lower() for w in ("feather", "m02", "fd-7781", "bird_cell", "heat shield", "plume booth")) and "on the frame" in text, text[:600])
    check("the zip itself does not hold it either", SECRET.encode() not in file.read_bytes() and not any(SECRET in n for n in zipfile.ZipFile(file).namelist()))
    names = sorted(n for n, _ in X.contents(file) if n.startswith(("modules/", "project", "request")))
    check("only the files named in excerpt.py are in it", names == ["modules/M01_capper/opus/M01.step", "modules/M01_capper/opus/bom.csv", "modules/M01_capper/opus/work/parts_data.js", "modules/M01_capper/opus/work/trace.json",
                                                                 "project.json", "request.md"], str(names))
    check("the text that goes along keeps what it says of the module", "Closes on the cap that the [hidden] brings through [hidden]" in text and "Which jaw is best?" in text)
    check("the owner is told what was hidden", {w for w, _, _ in got["hid"]} >= {"feather_dryer", "m02"}, str(got["hid"]))
    check("the project itself is as it was", before == {p: p.read_bytes() for p in root.rglob("*") if p.is_file()})
    with zipfile.ZipFile(file) as z:
        card = json.loads(z.read("card.json"))
    check("the card says that it is an excerpt", card.get("excerpt") == {"modules": ["M01"]} and [m["id"] for m in card["modules"]] == ["M01"], str(card))
    opened = B.unpack(file, TMP / "opened")
    check("it opens as a project with its STEP", (opened / json.loads((opened / "project.json").read_text(encoding="utf-8"))["modules"][0]["cad"]["step"]).is_file())
    check("the check of a finished file finds nothing in a good one", X.leaks(file, root, ["M01"]) == [])

    whole = TMP / "whole.shape"
    whole.unlink(missing_ok=True)
    B.pack(root, whole, "x", "", [], [])
    found = X.leaks(whole, root, ["M01"], [SECRET])
    check("and it finds the rest in the file of the whole project", any("a copy of" in x for x in found) and any(SECRET in x for x in found) and any("feather" in x for x in found), str(found[:5]))

    allowed, X.PART = X.PART, X.PART + ("reason",)  # a field too many, as a later change of the code could add
    said = refused(lambda: make(root, "b.shape", hide=[SECRET]))
    veiled, X.Veil.of = X.Veil.of, lambda self, v: v  # and a text that is not looked through
    said_2 = refused(lambda: make(root, "b.shape", hide=[SECRET]))
    X.PART, X.Veil.of = allowed, veiled
    check("when a text is not looked through, the file is refused and deleted", said == "" and "rest of the project" in said_2 and not (TMP / "b.shape").exists(), said_2)

    _, own = make(root, "c.shape", ask="Does the feather dryer burn the cap?", hide=["closes on"])
    check("the question of the owner stays as written, and the owner is told what it names", own["asked"] == ["feather dryer"] and "burn the cap" in everything(TMP / "c.shape"), str(own["asked"]))
    check("a word the owner adds is hidden too", "closes on" not in everything(TMP / "c.shape").lower())
    step = X.Veil({"heat shield": "x"}).step(r"#1=PRODUCT('\X2\00480065\X0\at_shield','it''s','',(#2));")
    check("a name written in codes in the STEP is found", step == "#1=PRODUCT('[hidden]','it''s','',(#2));", step)
    step, bom = root / "modules/M01_capper/opus/M01_capper.step", root / "modules/M01_capper/opus/bom.csv"
    was, ko = step.read_bytes(), "리튬"
    twice = ko.encode().decode("latin-1").encode()
    for how, raw in {"UTF-8": ko.encode(), "CP949": ko.encode("cp949"), "both in one file": ko.encode() + b"'\n#8=PRODUCT('" + ko.encode("cp949"), "UTF-8 taken for Latin letters": twice, "codes": b"\\X2\\B9ACD2AC\\X0\\"}.items():
        step.write_bytes(was + b"#9=PRODUCT('" + raw + b" tray','','',(#2));\n")
        data = next(d for n, d in X.contents(make(root, "ko.shape", hide=[ko])[0]) if n.endswith(".step"))
        check(f"a Korean name in the STEP is hidden: {how}", not any(x in data for x in (ko.encode(), ko.encode("cp949"), twice, ko.encode("cp949").decode("latin-1").encode(), b"B9ACD2AC")) and b"[hidden] tray" in data, data[-200:])
    step.write_bytes(was)
    rows = bom.read_text(encoding="utf-8")
    bom.write_text(rows + f"P09,{ko}이온 통,탄산{ko}을 xArm6으로 vials 옮김,,\n", encoding="utf-8")
    file, got = make(root, "ko.shape", hide=[ko, "xArm6", "vial"])
    trace = root / "modules/M01_capper/opus/work/trace.json"
    check("a word is hidden with the Korean ending or word beside it", ko not in everything(file) and "xarm6" not in everything(file).lower(), everything(file)[-600:])
    bom.write_text(rows, encoding="utf-8")
    old = trace.read_text(encoding="utf-8")
    trace.write_text(old.replace("Closes on the cap", "Closes on the capped vials"), encoding="utf-8")
    check("another form of a hidden word is told", make(root, "ko.shape", hide=["vial"])[1]["near"] == ["vials"])
    trace.write_text(old, encoding="utf-8")
    index = json.loads((root / "project.json").read_text(encoding="utf-8"))
    (TMP / "private.txt").write_text("private", encoding="utf-8")
    for what, change in {"step": {"cad": {**index["modules"][0]["cad"], "step": "../private.txt"}}, "whole path": {"cad": {**index["modules"][0]["cad"], "bom": str(TMP / "private.txt")}}, "folder": {"folder": "../x"}}.items():
        write(root / "project.json", {**index, "modules": [{**index["modules"][0], **change}, index["modules"][1]]})
        check(f"a module that points out of the project is refused: {what}", "outside the project folder" in refused(lambda: make(root, "out.shape")))
    write(root / "project.json", index)
    check("a title that mentions something hidden is refused", "the title mentions" in refused(lambda: make(root, "d.shape", title="For the feather dryer")))
    for what, chosen in (("no module", []), ("a module that is not there", ["M09"]), ("all modules", ["M01", "M02"])):
        check(f"{what} is refused", bool(refused(lambda: make(root, "d.shape", chosen))) and not (TMP / "d.shape").exists())
    shutil.rmtree(TMP, ignore_errors=True)
    print(f"{sum(ok)} of {len(ok)} passed")
    return 0 if all(ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())
