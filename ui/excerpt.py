"""Make one file of only some modules of a project, to ask somebody about them without giving the rest away.

    python ui/excerpt.py make  <project folder> --module M02 [--module M03 ...] --title T --ask TEXT [--hide WORD ...] [--direct | --simple [--keep M02:P03 ...]] --out FILE
    python ui/excerpt.py check <file.shape> --against <project folder> --module M02 [--hide WORD ...]

Nothing is taken out of the project: a new small project is built from what may go along (the STEP, the parts list, the record of the parts and
the drawing of the chosen modules, in the fields listed here), so what is not named here cannot be in the file. The names of the other modules
and of the project are hidden in the texts that go along. The finished file is read again as whoever gets it would, and it is deleted when
anything of the rest is still in it.

--direct makes a .zip for a company or a person it is sent to privately: the STEP files as they are, with the CAD of the manufacturers, and the parts
lists. Without it the file is a .shape for a website: a box stands in for each part that may not be shared, and with --simple the holes, pockets and
inside of the other parts are filled in and what is closed in by others is left out (flow/plain_shape.py), but for the parts that --keep names."""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bundle as B  # noqa: E402

PART = ("id", "name", "label", "source", "function", "maker", "product", "part_number", "model", "share", "terms", "url", "method", "material", "mass_g", "box_m")
ROW = ("id", "pieces", "name", "source", "function", "maker", "product", "part_number", "model", "share", "terms", "url", "to_get", "method")
LIST = ("id", "pieces", "name", "source", "function", "maker", "product", "part_number", "url", "method")  # of the parts list for a company
MODULE = ("id", "name", "kind", "needs_cad", "role", "static", "folder", "state")
ASK, KINDS, HIDDEN = "request.md", ("solve", "support", "review"), "[hidden]"
FLOW = Path(__file__).resolve().parents[1] / "flow"
GONE = {"": (), "hidden": (), "filled": ("method", "mass_g"), "boxes": ("method", "mass_g", "model", "share", "terms", "to_get")}  # what would tell the shape, or is of a file that is not here
NOT_DRAWN = {"filled": "holes, pockets and internal cavities (filled in for this file)", "boxes": "the original shape (shown as a box with the same outer dimensions)"}
STEP_TEXT, SCHEMA = re.compile(r"/\*.*?\*/|'((?:[^']|'')*)'", re.S), re.compile(r"FILE_SCHEMA\s*\([^;]*;")  # what kind of STEP file it is: other programs need it as it is
FOLDERS = re.compile(r"^(?:(?:[A-Za-z]:)?\\\\.*[\\/]|(?:file:|[A-Za-z]:(?!\\X)|/).*[\\/](?=[^\\/]+\.\d?[A-Za-z]\w{1,6}$))", re.S)  # before the name of a file
PRODUCT = re.compile(r"\bPRODUCT\s*\(\s*'((?:[^']|'')*)'")
STEP_CODE = re.compile(r"\\X([24])\\((?:[0-9A-Fa-f]{4})+)\\X0\\")
CJK = "\u3040-\u30ff\u3400-\u9fff가-힣"  # written without spaces: an ending or another word stands right beside a word
COMMON = set("about above after again against also another around because been before begin below between both bottom cannot could does done down each either every from front "
             "have here high into itself just kept keep leave left less like long made make many more most much must need needs next none only onto open other over part parts "
             "place same should side size some such take takes than that their them then there these they this those three through time together under until upper used uses "
             "using very what when where which while whole will with within without would your drawn module modules machine station table bench "
             "back base closed closes closing cover covers edge ends fixed flat holds inside limit line lines moves moving plate power return screw step steps torque wall "
             "work bolt frame motor rail sensor shaft speed stands start stops turn turned turns drive driven free full hand held hold lead load mass move outer inner target "
             "each height wide width deep level near range rate room round second single small large volume whether times empty finished given".split())  # say nothing of what it is for


def read(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def said(name) -> str:
    """A name as people write it: capping_station -> capping station."""
    return " ".join(re.split(r"[\s_]+", str(name or ""))).strip()


def codes(text: str) -> str:
    """The letters that a STEP file writes as codes."""
    text = STEP_CODE.sub(lambda c: bytes.fromhex(c[2]).decode("utf-16-be" if c[1] == "2" else "utf-32-be", "replace"), text)
    return re.sub(r"\\X\\([0-9A-Fa-f]{2})", lambda c: chr(int(c[1], 16)), text)


def readings(name: str) -> list[str]:
    """A name of a STEP file (read byte by byte, as Latin-1) in every way it can be meant: CAD programs write UTF-8 or the code page of the computer."""
    out = [codes(re.sub(r"\r?\n", "", name))]
    for t in out:  # it grows: a name can have been taken for Latin letters more than once
        for code in ("utf-8", "cp949"):
            try:
                new = t.encode("latin-1").decode(code)
            except UnicodeError:
                continue
            if new not in out:
                out.append(new)
    return [unicodedata.normalize("NFC", t) for t in out]


def records(root: Path, m: dict) -> list[dict]:
    parts = (read(root / str((m.get("cad") or {}).get("trace") or "-"), {}) or {}).get("parts")
    return [p for p in parts if isinstance(p, dict)] if isinstance(parts, list) else []


def split(root: Path, chosen: list[str]) -> tuple[dict, list[dict], list[dict]]:
    index = read(root / "project.json")
    if not isinstance(index, dict):
        raise ValueError(f"not a SHAPE project (no project.json): {root}")
    rows = [m for m in index.get("modules") or [] if isinstance(m, dict)]
    inside, rest = [m for m in rows if m.get("id") in chosen], [m for m in rows if m.get("id") not in chosen]
    if not chosen or len(inside) != len(set(chosen)):
        raise ValueError("choose one or more modules of this project")
    if not rest:
        raise ValueError("these are all modules of the project: save the whole project instead")
    inner = lambda p: ".." not in Path(str(p)).parts and (root / str(p)).resolve().is_relative_to(root.resolve())  # noqa: E731
    if not all(re.fullmatch(r"[\w-]{1,40}", str(m.get("id"))) and all(inner(p) for p in (m.get("folder"), *((m.get("cad") or {}).get(k) or "-" for k in ("step", "trace", "bom", "parts")))) for m in inside):
        raise ValueError("one of the selected modules uses a file outside the project folder")
    if not all((m.get("cad") or {}).get("status") == "done" and (root / str(m["cad"].get("step") or "-")).is_file() for m in inside):
        raise ValueError("the CAD model for one of the selected modules isn't complete yet")
    return index, inside, rest


def secrets(root: Path, chosen: list[str], hide=(), told: list | None = None) -> dict[str, str]:
    """The words that must not be in the file -> what they are of. told: gets the words that the names of the chosen modules give away."""
    index, inside, rest = split(root, chosen)
    design = read(root / "concept/design.json", {}) or {}
    titles = {m.get("id"): m.get("title") for m in design.get("modules") or [] if isinstance(m, dict)}
    out = {w: "a word of yours" for w in hide}
    for w in (index.get("name"), index.get("title"), root.name):
        out.setdefault(str(w or ""), "the project")
    for m in rest:
        for w in (m.get("id"), m.get("name"), said(m.get("name")), str(m.get("folder") or "").rpartition("/")[2], titles.get(m.get("id"))):
            out.setdefault(str(w or ""), "another module")
    own_devices = {m.get("device") for m in design.get("modules") or [] if isinstance(m, dict) and m.get("id") in chosen}
    for d in (read(root / "input/layout.json", {}) or {}).get("devices") or []:  # the equipment the person placed before the concept
        if d.get("id") not in own_devices:
            out.setdefault(str(d.get("name") or ""), "another module")
    ours = {str(p.get(k) or "").lower() for m in inside for p in records(root, m) for k in ("name", "product", "part_number")}
    for m in rest:
        for p in records(root, m):
            for k in ("name", "product", "part_number"):
                w = str(p.get(k) or "").strip()  # a name of two plain words ("cable duct") is in every design
                if w.lower() not in ours and (len(w.split()) > 2 or re.search(r"\d", w) and len(w) > 4 or k != "name" and len(w) > 4):
                    out.setdefault(w, "a part of another module")
    own = " ; ".join(str(x) for m in inside for x in (m.get("id"), m.get("name"), said(m.get("name"))))
    flat = lambda t: re.sub(r"[\s_]+", " ", t).lower()  # noqa: E731
    known = {w for w, why in out.items() if w and why != "a word of yours" and flat(w) in flat(own) and Veil({w: why}).rx.search(own)}
    if told is not None:
        told += sorted(known)
    return {w: why for w, why in out.items() if w and w not in known}


class Veil:
    """Hides the words in a text and counts them."""

    def __init__(self, words: dict[str, str]):
        self.why = {unicodedata.normalize("NFC", w).lower(): why for w, why in words.items()}
        by_length = sorted(self.why, key=lambda w: (-len(w), w))
        # M05 also begins M05-R03 and M05_cabinet, so a word ends where letters and digits end
        before, after, cjk = rf"(?-i:(?<![^\W_{CJK}]))", rf"(?-i:(?![^\W_{CJK}]))", re.compile(f"[{CJK}]")
        one = lambda w: re.escape(w).replace(r"\ ", r"[\s_]+") + ("" if cjk.match(w[-1]) else after)  # noqa: E731
        both = [(edge, [w for w in by_length if bool(cjk.match(w[0])) is not bool(edge)]) for edge in (before, "")]
        # the first letters and the look back once for all words: many times faster than with each word
        self.rx = re.compile("(?i)" + "|".join(f"(?=[{re.escape(''.join({w[0] for w in ws}))}]){edge}(?:{'|'.join(map(one, ws))})" for edge, ws in both if ws)) if by_length else None
        self.hits: dict[str, int] = {}

    def __call__(self, text: str) -> str:
        def hidden(m):
            w = m.group().lower()
            self.hits[w] = self.hits.get(w, 0) + 1
            return HIDDEN
        return self.rx.sub(hidden, unicodedata.normalize("NFC", text)) if self.rx else text

    def of(self, value):
        if isinstance(value, str):
            return self(value)
        if isinstance(value, dict):
            return {k: self.of(v) for k, v in value.items()}
        return [self.of(v) for v in value] if isinstance(value, list) else value

    def step(self, text: str) -> str:
        """The names in a STEP file, those of files without their folders, and no comments."""
        def one(m, head=False):
            if m[1] is None:
                return ""
            text = re.sub(r"^.*[\\/]", "", m[1], flags=re.S) if head else FOLDERS.sub("", m[1])
            new = next((new for t in readings(text) if (new := self(t)) != t), None)
            return f"'{text}'" if new is None else "'" + "".join(c if 31 < ord(c) < 127 else "_" for c in new) + "'"
        head, end, data = text.partition("ENDSEC;")
        if not end:
            head, data = "", text
        head = STEP_TEXT.sub(lambda m: "" if m[1] is None else m[0], head)
        kind = SCHEMA.search(head)
        head = [STEP_TEXT.sub(lambda m: one(m, True), x) for x in ((head[:kind.start()], head[kind.end():]) if kind else (head,))]
        return (kind[0] if kind else "").join(head) + end + STEP_TEXT.sub(one, data)


def hints(text: str, request: str, veil: Veil, ask: str) -> list[list]:
    """Words of the file that are words of the request too, and not of the question: they may tell what the laboratory is for."""
    words = lambda t: re.findall(r"[^\W\d_]{4,}", t.lower())  # noqa: E731
    theirs, asked, count = set(words(request)) - COMMON, set(words(ask)), {}
    for w in words(text):
        if w in theirs and w not in asked and w not in veil.why:
            count[w] = count.get(w, 0) + 1
    return sorted(([w, n] for w, n in count.items()), key=lambda x: (-x[1], x[0]))[:14]


def near(text: str, hide) -> list[str]:
    """Words of the file that hold a word the person wanted hidden and are not that word: vials for vial, LiCl for Li."""
    return sorted({x for x in re.findall(r"[^\W\d_]+", text) if any(w.lower() != x.lower() and (w.lower() in x.lower() if len(w) > 2 else x.startswith(w)) for w in hide)})[:14]


def unknown(step: str, parts: list[dict], own: tuple) -> bool:
    """Whether a STEP file has a part that no record speaks of, so that nothing says whether it may be shared. own: the id and names of the whole."""
    if "FACE" not in step:
        return False  # no shape in it
    known = {unicodedata.normalize("NFC", str(p.get("name"))) for p in parts if isinstance(p.get("id"), str)}
    names = [x.replace("''", "'") for x in PRODUCT.findall(step)]
    rest = [x for x in names if known.isdisjoint(readings(x))]
    whole = [x for x in rest if any(y in own or y.startswith(own[0]) for y in readings(x))]  # it can have a longer name: M04 Control cabinet
    return not known or not names or len(whole) > 1 or len(rest) > len(whole) or len(set(names)) < len(names)


def plain(root: Path, m: dict, parts: list[dict], held: set, keep: set | None, to: Path, python: str) -> dict:
    """The STEP file and the drawing of a module with other shapes: a box for each part in held, and unless keep is None the rest filled in but for the parts in keep."""
    step, name = root / m["cad"]["step"], {p["id"]: str(p.get("name")) for p in parts if isinstance(p.get("id"), str)}  # without an id nothing says whether it may be shared
    job = {"step": str(step), "out": str(to / f"{m['id']}.step"), "drawing": str(to / "work/parts_data.js"), "name": m["id"],
           "up": (read(step.parent / "work/cad_revisions.json", {}) or {}).get("up_axis") or "+Z",
           "known": list(name.values()), "box": [name[i] for i in held if i in name], "keep": None if keep is None else [name[i] for i in keep if i in name]}
    with tempfile.TemporaryDirectory(prefix="excerpt_job_") as t:
        (Path(t) / "job.json").write_text(json.dumps(job), encoding="utf-8")
        done = subprocess.run([python, str(FLOW / "plain_shape.py"), str(Path(t) / "job.json")], capture_output=True, stdin=subprocess.DEVNULL, timeout=1800,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        got = json.loads(done.stdout.decode("utf-8", "replace").strip().splitlines()[-1])
    except (IndexError, ValueError):
        got = {"error": (done.stderr.decode("utf-8", "replace").strip().splitlines() or ["the CAD tools did not run"])[-1]}
    if "error" in got:
        raise ValueError(f"we couldn't simplify the shapes in {m['id']}: {got['error'].replace(str(step), step.name)}")
    return got


def build(root: Path, to: Path, chosen: list[str], title: str, ask: str, kind: str, veil: Veil, direct: bool = False, keep: set | None = None, python: str = sys.executable) -> tuple[str, dict]:
    """The small project, from what may go along only. Returns all its texts, and which parts have another shape or are the manufacturers' own files."""
    index, inside, _ = split(root, chosen)
    texts, modules, shapes, all_words = [], [], {"filled": [], "boxes": [], "hidden": [], "open": [], "makers": []}, veil
    held = {(f"modules/{p['module']}/{p['model']}", p["part"]) for p in B.project_parts(root) if p["auto"]}
    put = lambda rel, text: ((to / rel).parent.mkdir(parents=True, exist_ok=True), (to / rel).write_text(text, encoding="utf-8", newline="\n"))  # noqa: E731
    for m in inside:
        cad, kept = m["cad"], {"status": "done"}
        base = f"{m['folder']}/{Path(str(cad['step'])).parent.name}"
        parts, ours = records(root, m), {i for at, i in held if at == base}
        (to / base / "work").mkdir(parents=True, exist_ok=True)
        step = (root / cad["step"]).read_bytes().decode("latin-1")
        other = not direct and (ours or keep is not None or unknown(step, parts, (m["id"], m.get("name"), Path(cad["step"]).stem)))
        got = plain(root, m, parts, ours, None if keep is None else {i for at, i in keep if at == m["id"]}, to / base, python) if other else None
        way = {p.get("name"): next((k for k in ("hidden", "filled", "boxes") if p.get("name") in got[k]), "") for p in parts} if got else {}
        of, record_of = {str(p.get("id")): way.get(p.get("name"), "") for p in parts}, {str(p.get("id")): p for p in parts}
        for k in ("filled", "boxes", "hidden", "open"):
            shapes[k] += (got or {}).get(k, [])
        names = lambda p: {str(p.get(k) or "").strip() for k in ("name", "product", "part_number")}  # noqa: E731
        stay = said("\n".join(w for p in parts if way.get(p.get("name")) != "hidden" for w in names(p))).lower()
        gone = {w for p in parts if way.get(p.get("name")) == "hidden" for w in names(p) if len(w) > 2 and said(w).lower() not in stay}
        veil = Veil({**all_words.why, **dict.fromkeys(gone, "a part that was left out")})
        veil.hits = all_words.hits
        shapes["makers"] += [str(p.get("name")) for p in parts if p.get("id") in ours] if direct else []
        record = {"schema": "cadtwin.trace.v3", "module": m["id"], "parts": [
            {**veil.of({k: p[k] for k in PART if k in p and k not in GONE[how]}), **({"simplified": NOT_DRAWN[how]} if how else {})}
            for p in parts if (how := way.get(p.get("name"), "")) != "hidden"]}
        put(f"{base}/work/trace.json", json.dumps(record, ensure_ascii=False, indent=1))
        kept["trace"] = f"{base}/work/trace.json"
        texts += [str(p.get(k) or "") for p in record["parts"] for k in ("name", "function", "method")]
        step = veil.step((to / base / f"{m['id']}.step").read_bytes().decode("latin-1") if got else step)
        (to / base / f"{m['id']}.step").write_bytes(step.encode("latin-1"))
        texts += sorted({t for name in set(STEP_TEXT.findall(step)) for t in readings(name)})
        kept["step"] = f"{base}/{m['id']}.step"
        if (bom := root / str(cad.get("bom") or "-")).is_file():
            rows, out = csv.DictReader(io.StringIO(bom.read_text(encoding="utf-8-sig"), newline=None)), io.StringIO()
            table = csv.DictWriter(out, [k for k in (LIST if direct else ROW) if k in (rows.fieldnames or [])], extrasaction="ignore", lineterminator="\n")
            table.writeheader()
            for r in rows:
                own = [x.strip() for x in str(r.get("pieces") or r.get("id") or "").split(";") if x.strip()]
                left = [x for x in own if of.get(x) != "hidden"]
                if own and not left or len(own) < 2 and way.get(r.get("name")) == "hidden":
                    continue
                if len(left) < len(own):  # the row speaks of the first part of it
                    r.update({k: str(record_of.get(left[0], {}).get(k) or "") for k in ("id", "name", "function", "method") if k in r}, pieces="; ".join(left))
                drop = {k for x in left for k in GONE[of.get(x, "")]}
                row = {k: veil(v) if isinstance(v, str) else v for k, v in r.items() if k in ROW and k not in drop}
                table.writerow({k: "'" + v if direct and isinstance(v, str) and v.startswith(("=", "+", "-", "@", "\t", "\r")) else v for k, v in row.items()})  # not a formula in Excel
            put(f"{base}/bom.csv", out.getvalue())
            kept["bom"] = f"{base}/bom.csv"
        if (page := to / base / "work/parts_data.js" if got else root / str(cad.get("parts") or "-")).is_file() and (got := B.drawn(page.read_bytes())):
            value = {"schema": got[1].get("schema"), "units": got[1].get("units"),
                     "parts": [{"name": veil(str(p.get("name") or "")), "visual": p.get("visual")} for p in got[1].get("parts") or [] if isinstance(p, dict)]}
            put(f"{base}/work/parts_data.js", f"window.{got[0]} = {json.dumps(value, ensure_ascii=False)};\n")
            kept["parts"] = f"{base}/work/parts_data.js"
        modules.append({**{k: m[k] for k in MODULE if k in m}, "cad": kept, "sim": {"status": "idle"}})
    put(ASK, ask.strip() + "\n")
    put("project.json", json.dumps({
        "schema": index.get("schema"), "name": title, "title": title, "goal": "build", "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "stages": {k: {"status": "idle"} for k in ("concept", "assets", "system")}, "modules": modules, "excerpt": {"kind": kind, "modules": [m["id"] for m in inside]}},
        ensure_ascii=False, indent=1))
    return "\n".join(texts), shapes


def loose(file: Path, out: Path, title: str) -> list[list]:
    """The modules of a finished .shape file as plain files in a .zip, for somebody without SHAPE. Returns their names and sizes."""
    shown = []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in contents(file):
            folder, end = name.split("/")[1].partition("_")[0] if name.startswith("modules/") else "", name.rpartition("/")[2]
            if name == ASK:
                name, data = "question.txt", f"{title}\n\n".encode() + data
            elif end == "bom.csv":
                name, data = f"{folder}/parts.csv", b"\xef\xbb\xbf" + data  # so that Excel reads the letters
            elif end.endswith(".step"):
                name = f"{folder}/{end}"
            else:
                continue
            z.writestr(name, data)
            shown.append([name, len(data)])
    return shown


def contents(file: Path):
    """Everything in a .shape file, as whoever gets it can read it: (name, bytes)."""
    with tempfile.TemporaryDirectory(prefix="excerpt_check_") as t:
        root = B.unpack(file, Path(t), "x")
        for f in sorted(p for p in root.rglob("*") if p.is_file() and p.name != B.RECEIVED):
            yield f.relative_to(root).as_posix(), f.read_bytes()
    with zipfile.ZipFile(file) as z:
        for name in ("card.json", "manifest.json"):
            yield name, z.read(name)
        yield "names in the zip", "\n".join(z.namelist()).encode()


def leaks(file: Path, root: Path, chosen: list[str], hide=(), seen: list | None = None) -> list[str]:
    """What of the rest of the project is in the file. The question of the person is theirs to write, so it is not looked at."""
    index, inside, rest = split(root, chosen)
    veil, out = Veil(secrets(root, chosen, hide)), []
    ours, other = {}, {}  # the size and hash of every file of the project
    for p in root.rglob("*"):
        if p.is_file() and p.stat().st_size > 64:
            rel = p.relative_to(root).as_posix()
            (ours if any(rel.startswith(str(m.get("folder")) + "/") for m in inside) else other).setdefault(p.stat().st_size, []).append(p)
    for name, data in contents(file):
        if seen is not None:
            seen.append([name, len(data)])
        if name == ASK:
            continue
        if (copy := next((p for p in other.get(len(data), []) if p.read_bytes() == data), None)) and not any(p.read_bytes() == data for p in ours.get(len(data), [])):
            out.append(f"{name}: a copy of {copy.relative_to(root).as_posix()}")
        text = data.decode("utf-8", errors="replace")
        if name.endswith(".step"):
            data = SCHEMA.sub("", data.decode("latin-1"), count=1).encode("latin-1")
            names = set(STEP_TEXT.findall(data.decode("latin-1")))
            whole = dict.fromkeys(codes(data.decode(code, "replace")) for code in ("utf-8", "cp949", "latin-1"))
            text = "\n".join([*whole, *sorted({t for x in names for t in readings(x)} - names)])
        if name.endswith(".js"):  # not inside the numbers of the drawing
            text = re.sub(r'"[A-Za-z0-9+/=]{200,}"', '""', text)
        veil.hits.clear()
        veil(re.sub(r"\b[0-9a-f]{64}\b", "", text))
        out += [f"{name}: “{w}” ({veil.why.get(w, 'hidden')}), {n} times" for w, n in sorted(veil.hits.items())]
    return out


def make(root: Path, out: Path, chosen: list[str], title: str, ask: str, kind: str = "review", hide=(), direct: bool = False, simple: bool = False, keep=(), python: str = sys.executable) -> dict:
    root, title, hide = root.resolve(), " ".join(title.split())[:120], [w.strip() for w in hide if w.strip()]
    if not title or not ask.strip():
        raise ValueError("a title and a question are needed")
    if kind not in KINDS:
        raise ValueError(f"the kind is one of {', '.join(KINDS)}")
    if len(hide) > 50 or any(re.fullmatch(r"[\x00-\x7f]", w) for w in hide):
        raise ValueError("please enter up to 50 words to hide, each at least two letters long")
    if out.exists():
        raise ValueError(f"already there: {out}")
    told: list = []
    veil = Veil(secrets(root, chosen, hide, told))
    if veil.rx and (m := veil.rx.search(title)):
        raise ValueError(f"the title mentions something you're not sharing: {m.group()}")
    work = Path(tempfile.mkdtemp(prefix="excerpt_"))
    try:
        texts, shapes = build(root, work / "p", chosen, title, ask, kind, veil, direct, {tuple(x.split(":", 1)) for x in keep if ":" in x} if simple else None, python)
        file = work / "direct.shape" if direct else out
        got = B.pack(work / "p", file, title, "", hide, [Path(__file__).resolve().parents[1]], costs=False, private=[] if direct else None)
        seen: list = []
        if found := leaks(file, root, chosen, hide, seen):
            raise ValueError("we didn't save the file because it still contained information from the rest of the project: " + "; ".join(found[:5]))
        if direct:
            seen = loose(file, out, title)
            got = {**got, "files": len(seen), "size": out.stat().st_size, "sharing": "none"}
        with_ask = [m.group() for m in veil.rx.finditer(ask)] if veil.rx else []
        request = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in sorted((root / "input").glob("*.md")))
        return {**got, "modules": chosen, "kind": kind, "direct": direct, "shapes": shapes, "hid": [[w, n, veil.why.get(w, "")] for w, n in sorted(veil.hits.items(), key=lambda x: -x[1])],
                "asked": sorted(set(with_ask)), "hints": hints(texts, request, veil, ask), "near": near(texts, hide), "told": told, "shown": [x for x in seen if x[0] != "names in the zip"]}
    except BaseException:
        out.unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    a, c = sub.add_parser("make"), sub.add_parser("check")
    a.add_argument("project", type=Path)
    a.add_argument("--title", required=True)
    a.add_argument("--ask", required=True)
    a.add_argument("--kind", choices=KINDS, default="review")
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--direct", action="store_true", help="a .zip for somebody it is sent to privately, with every shape as it is")
    a.add_argument("--simple", action="store_true", help="fill in the holes, pockets and inside of the parts")
    a.add_argument("--keep", action="append", default=[], metavar="MODULE:PART", help="a part that keeps its shape with --simple")
    c.add_argument("file", type=Path)
    c.add_argument("--against", type=Path, required=True)
    for x in (a, c):
        x.add_argument("--module", action="append", required=True)
        x.add_argument("--hide", action="append", default=[])
    x = p.parse_args()
    try:
        if x.cmd == "make":
            print(json.dumps(make(x.project, x.out, x.module, x.title, x.ask, x.kind, x.hide, x.direct, x.simple, x.keep), ensure_ascii=False, indent=1))
            return 0
        found = leaks(x.file, x.against.resolve(), x.module, x.hide)
        print("\n".join(found) or "nothing of the rest is in the file")
        return 1 if found else 0
    except B.BAD as e:
        print(f"error: {B.why(e)}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
