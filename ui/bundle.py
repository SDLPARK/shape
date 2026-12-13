"""Pack a SHAPE project folder into one .shape file, check such a file, or open it as a new project.

    python ui/bundle.py pack  <project folder> [--out FILE] [--title T] [--summary S] [--thumb PNG] [--word NAME ...] [--with-third-party]
    python ui/bundle.py check <file.shape>
    python ui/bundle.py open  <file.shape> <folder that holds project folders> [--name NAME]

The project folder is only read; the paths of this computer are replaced in the copies inside the file. A project opened from such a
file is for looking only (`received.json`).
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile
import zlib
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

FORMAT, RECEIVED = 1, "received.json"
SKIP_DIRS = {"_old", "__pycache__", "node_modules"}
SKIP_DIR_START = ("_old", "result_before_")
SKIP_FILES = {"received.json", "sdll.json", "autopilot.json", "paths.json", "thumbs.db"}
SKIP_ENDS = ("_stream.jsonl", "_prompt.txt", "_build.log", ".lock", ".tmp")
THIRD_PARTY_DIRS = {"vendor", "community"}
THIRD_PARTY_KEEP = {"fetched.json"}
STORED = {".zip", ".png", ".jpg", ".jpeg", ".webp", ".mp4", ".gz", ".usdz", ".glb"}
DATA = {"", ".json", ".jsonl", ".txt", ".md", ".csv", ".log", ".step", ".stp", ".png", ".jpg", ".jpeg", ".webp", ".mp4", ".urdf", ".stl", ".glb", ".obj",
        ".mtl", ".brep", ".pdf", ".zip", ".usda", ".usdc", ".usd", ".usdz", ".yaml", ".yml", ".xml", ".npz", ".dae", ".xacro"}
SEP = r"(?:\\{1,4}|/)"
MAX_FILES, MAX_FILE, MAX_RAW, MAX_JSON, MAX_CARD, MAX_THUMB = 300_000, 2 * 1024 ** 3, 20 * 1024 ** 3, 64 * 1024 ** 2, 64 * 1024, 2 * 1024 ** 2
MAX_PATH, MAX_DEPTH, CHUNK = 240, 20, 1024 ** 2
SHA = re.compile(r"[0-9a-f]{64}")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_\-]{0,63}")
RESERVED = re.compile(r"(?i)(con|prn|aux|nul|conin\$|conout\$|com[\d\u00b9\u00b2\u00b3]|lpt[\d\u00b9\u00b2\u00b3])(\..*)?")
KEY = re.compile(rb"(?<![A-Za-z0-9])(?:sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|glpat-[A-Za-z0-9_-]{16,}|hf_[A-Za-z0-9]{24,}"
                 rb"|npm_[A-Za-z0-9]{30,}|ctx7sk-[A-Za-z0-9-]{16,}|(?:AKIA|ASIA)[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35}|xox[abprs]-[0-9A-Za-z-]{20,}"
                 rb"|eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}|https://hooks\.slack\.com/[A-Za-z0-9/]{20,}|-----BEGIN [A-Z ]{0,30}PRIVATE KEY-----)")
SECRET = re.compile(rb"(?i)(?:authorization[\"']?\s{0,3}:\s{0,3}[\"']?(?:bearer|basic)\s{1,3}[A-Za-z0-9._~+/=-]{8,}|://[^\s/:@\"'<>]{1,64}:[^\s/@\"'<>]{3,64}@"
                    rb"|(?:password|passwd|secret|api[_-]?key|access[_-]?key|auth[_-]?token)[\"']?\s{0,3}[=:]\s{0,3}[\"']?(?=[^\s\"',}]{0,80}\d)[^\s\"',}<]{8,})")
LOOK_FOR = (("key", KEY), ("password or token", SECRET),
            ("email", re.compile(rb"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]{2,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){0,3}\.[A-Za-z]{2,12}(?![A-Za-z0-9])")),
            ("home path", re.compile(rb"(?i)(?:(?<![a-z0-9])[a-z]:)?(?:\\{1,4}|/)(?:users|home\d*)(?:\\{1,4}|/)[a-z0-9._-]+")),
            ("other path", re.compile(rb"(?i)(?:(?<![a-z0-9])[a-z]:(?:\\{1,4}|/(?!/))[^\s\\/:*?\"'<>|,;]{2,60}(?:(?:\\{1,4}|/)[^\s\\/:*?\"'<>|,;]{1,60})?"
                                      rb"|(?<![\\a-z0-9:>])(?:\\\\\\\\[a-z0-9][a-z0-9._-]{2,60}\\\\|\\\\[a-z0-9][a-z0-9._-]{2,60}\\(?!\\))[a-z0-9$][a-z0-9$._-]{2,60}|(?<![a-z0-9./+])/(?:mnt|backup|volumes)/[a-z0-9._-]+)")))
QUIET = {"key", "password or token"}


def long_path(p: Path) -> str:
    s = str(p.resolve())
    return "\\\\?\\" + s if os.name == "nt" and not s.startswith("\\\\") else s


def path_rx(path: Path) -> re.Pattern:
    parts = [x for x in re.split(r"[\\/]+", str(path)) if x]
    drive = re.fullmatch(r"([A-Za-z]):", parts[0])
    head = (rf"(?:{drive[1]}:|/(?:mnt/)?{drive[1]}(?=/))" if drive else SEP + re.escape(parts[0])) + SEP
    return re.compile((head + SEP.join(re.escape(x) for x in parts[1:]) + r"(?![\w-])").encode(), re.I)


def left_out_because(rel: str, folder: bool) -> str | None:
    """Why a path never belongs in a bundle. pack leaves it out, open refuses it."""
    parts = rel.lower().split("/")
    for i, x in enumerate(parts):
        is_dir = folder or i < len(parts) - 1
        if x.startswith("."):
            return "hidden"
        if is_dir and (x in SKIP_DIRS or x.startswith(SKIP_DIR_START) or (x == "reference" and parts[0] == "modules")):
            return "made again or old"
    if parts[:3] == ["system", "isaac", "job"]:
        return "made again or old"
    if not folder and (parts[-1] in SKIP_FILES or parts[-1].endswith(SKIP_ENDS)):
        return "log or local setting"
    return None


def walk(root: Path, third_party: bool):
    """Yield (relative path, None) for a file to pack and (relative path, reason) for what is left out."""
    def visit(folder: str, rel: str):
        try:
            entries = sorted(os.scandir(folder), key=lambda e: e.name)
        except OSError as e:
            yield rel, f"not readable: {e.strerror}"
            return
        for e in entries:
            r = f"{rel}/{e.name}" if rel else e.name
            if e.is_symlink() or (os.name == "nt" and e.stat(follow_symlinks=False).st_file_attributes & 0x400):
                yield r, "link"
                continue
            folder_ = e.is_dir()
            why = left_out_because(r, folder_)
            if why:
                yield r, why
            elif folder_ and not third_party and e.name.lower() in THIRD_PARTY_DIRS:
                for f in sorted(THIRD_PARTY_KEEP):
                    if os.path.isfile(os.path.join(e.path, f)):
                        yield f"{r}/{f}", None
                yield r, "third party"
            elif folder_:
                yield from visit(e.path, r)
            else:
                yield r, None if good_path(r) else "name or depth not allowed"
    yield from visit(long_path(root), "")


class Cleaner:
    """Replaces this PC's paths in text and remembers what a person should look at before sending."""

    def __init__(self, rules, words):
        self.rules, self.words, self.found = rules, words, {}

    def note(self, what: str, hits: list, where: str) -> None:
        f = self.found.setdefault(what, {"count": 0, "files": [], "examples": []})
        f["count"] += len(hits)
        if where not in f["files"]:
            f["files"].append(where)
        for h in hits:
            h = h.decode("utf-8", "replace")[:70]
            if what.split(",")[0] not in QUIET and h not in f["examples"] and len(f["examples"]) < 12:
                f["examples"].append(h)

    def look(self, data: bytes, where: str, mark: str = "") -> None:
        for what, rx in (*LOOK_FOR, *((f"word {w}", rx) for w, rx in self.words)):
            hits = [m.group() for m in rx.finditer(data)]
            if hits:
                self.note(what + mark, hits, where)

    def text(self, data: bytes, where: str) -> bytes:
        for rx, to in self.rules:
            data = rx.sub(to, data)
        self.look(data, where)
        return data

    def clean(self, data: bytes, where: str, inside: bool = False) -> bytes:
        if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
            try:
                return self.text(data.decode("utf-16").encode("utf-8"), where).decode("utf-8").encode("utf-16")
            except UnicodeError:
                pass
        if data[:4] == b"PK\x03\x04" and where.lower().endswith(".zip") and not inside:
            return self.zip(data, where)
        if b"\0" not in data[:8192]:
            return self.text(data, where)
        binary = [m.group() for rx, _ in self.rules for m in rx.finditer(data)] + [b"a key" for _ in KEY.finditer(data)]
        user = Path.home().name.encode("utf-16-le")
        if len(user) > 6 and user in data:
            binary.append(Path.home().name.encode())
        for w, rx in self.words:
            if rx.search(data):
                binary.append(w.encode("utf-8"))
        if binary:
            self.note("found in a file that is not text and stays as it is", binary, where)
        return data

    def zip(self, data: bytes, where: str) -> bytes:
        out, changed = io.BytesIO(), False
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z, zipfile.ZipFile(out, "w") as o:
                if sum(i.file_size for i in z.infolist()) > MAX_FILE:
                    raise zipfile.BadZipFile("too large")
                for i in z.infolist():
                    old = z.read(i)
                    new = old if i.is_dir() else self.clean(old, f"{where} > {i.filename}", True)
                    changed |= new != old
                    o.writestr(i, new, i.compress_type)
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, zlib.error, OSError):
            self.note("zip that could not be read", [], where)
            return data
        return out.getvalue() if changed else data


def at_rest(data: bytes) -> bytes:
    """project.json as it goes into the file: what runs on this computer does not run on the other."""
    index = json.loads(data.decode("utf-8"))
    stages = [x for x in [*(index.get("stages") or {}).values(), *(m.get(k) for m in index.get("modules") or [] for k in ("cad", "sim"))]
              if isinstance(x, dict) and x.get("status") == "running"]
    if not index.pop("running", None) and not stages:
        return data
    for x in stages:
        x["status"] = "idle"
    return json.dumps(index, ensure_ascii=False, indent=1).encode("utf-8")


def make_card(root: Path, title: str, summary: str, files: int, raw: int, third_party: str) -> dict:
    index = json.loads(at_rest((root / "project.json").read_bytes()).decode("utf-8"))
    stages = {k: v.get("status") for k, v in (index.get("stages") or {}).items() if isinstance(v, dict)}
    modules = [{"id": m.get("id"), "name": m.get("name"), "role": m.get("role")} for m in index.get("modules") or [] if isinstance(m, dict)]
    return {"format": FORMAT, "name": index.get("name") or root.name, "title": title or index.get("name") or root.name, "summary": summary,
            "shape_version": str(index.get("schema") or ""), "shape_commit": (index.get("code") or {}).get("commit"),
            "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "stage": {k: stages.get(k) or "none" for k in ("concept", "cad", "sim", "system")}, "modules": modules,
            "counts": {"modules": len(modules), "files": files}, "bundle_bytes_raw": raw, "third_party": third_party}


def pack(root: Path, out: Path, title: str = "", summary: str = "", words=(), repo=(), thumb: Path | None = None, third_party: bool = False,
         private_only: bool = False) -> dict:
    """Write the project into the file `out`. Returns how much went in, what was left out and what a person should look at before sending it."""
    root, out = root.resolve(), out.resolve()
    if not (root / "project.json").is_file():
        raise ValueError(f"not a SHAPE project (no project.json): {root}")
    if out.is_relative_to(root):
        raise ValueError("the .shape file must be outside the project folder")
    if out.exists():
        raise ValueError(f"already there: {out}")
    if thumb and (thumb.suffix.lower() not in (".png", ".jpg", ".webp") or thumb.stat().st_size > MAX_THUMB):
        raise ValueError("the picture is a .png, .jpg or .webp file of 2 MB or less")
    rules = [(path_rx(root), b"<project>"), *((path_rx(Path(p).resolve()), b"<repo>") for p in repo), (path_rx(Path.home()), b"<home>")]
    # not inside base64 data, where three or four letters in a row mean nothing
    words = [(w, re.compile(rb"(?<![A-Za-z0-9+/=])" + re.escape(w).encode("utf-8") + rb"(?![A-Za-z0-9+/=])", re.I)) for w in words]
    cleaner, files, left_out, seen, raw, third = Cleaner(rules, words), [], [], set(), 0, False
    tmp = out.with_name(out.name + ".part")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for rel, why in walk(root, third_party):
                if why:
                    left_out.append({"path": rel, "reason": why})
                    continue
                path = long_path(root) + os.sep + rel.replace("/", os.sep)
                try:
                    if os.path.getsize(path) > MAX_FILE:
                        left_out.append({"path": rel, "reason": "larger than 2 GB"})
                        continue
                    data = Path(path).read_bytes()
                except OSError as e:
                    left_out.append({"path": rel, "reason": f"in use: {e.strerror}"})
                    continue
                data = cleaner.clean(at_rest(data) if rel == "project.json" else data, rel)
                for w, rx in words:
                    if rx.search(rel.encode("utf-8")):
                        cleaner.note(f"word {w} in a file name", [w.encode("utf-8")], rel)
                parts = rel.lower().split("/")
                third |= bool(THIRD_PARTY_DIRS & set(parts)) and parts[-1] not in THIRD_PARTY_KEEP
                digest = hashlib.sha256(data).hexdigest()
                if digest not in seen:
                    seen.add(digest)
                    z.writestr(zipfile.ZipInfo(f"blobs/{digest}", (2026, 1, 1, 0, 0, 0)), data,
                               zipfile.ZIP_STORED if PurePosixPath(rel).suffix.lower() in STORED else zipfile.ZIP_DEFLATED)
                files.append({"path": rel, "sha256": digest, "size": len(data)})
                raw += len(data)
            card = make_card(root, title, summary, len(files), raw, "private_only" if private_only else "share_only" if third else "none")
            z.writestr("manifest.json", json.dumps({"format": FORMAT, "files": files, "left_out": left_out}, ensure_ascii=False))
            z.writestr("card.json", cleaner.text(json.dumps(card, ensure_ascii=False, indent=1).encode("utf-8"), "card.json"))
            if thumb:
                z.write(thumb, "thumb" + thumb.suffix.lower(), zipfile.ZIP_STORED)
        os.replace(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)
    reasons = {}
    for x in left_out:
        reasons[x["reason"]] = reasons.get(x["reason"], 0) + 1
    return {"files": len(files), "raw": raw, "size": out.stat().st_size, "left_out": reasons, "sharing": card["third_party"],
            "look": [{"what": k, "count": f["count"], "files": len(f["files"]), "where": f["files"][:3], "examples": f["examples"]}
                     for k, f in sorted(cleaner.found.items())]}


def good_path(p) -> bool:
    if not isinstance(p, str) or not p or len(p) > MAX_PATH or p.count("/") >= MAX_DEPTH or re.search(r"[\\:*?\"<>|\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069]", p):
        return False
    return all(x not in ("", ".", "..") and not x.endswith((".", " ")) and not RESERVED.fullmatch(x) for x in p.split("/"))


def plain(x) -> str:
    return re.sub(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", " ", str(x))[:120]


def read_manifest(z: zipfile.ZipFile, size: int) -> tuple[dict, dict]:
    members = {}
    for i in z.infolist():
        if i.filename in members:
            raise ValueError("two members have the same name")
        if i.flag_bits & 1:
            raise ValueError("a member is encrypted")
        if not re.fullmatch(r"manifest\.json|card\.json|thumb\.(webp|png|jpg)|blobs/[0-9a-f]{64}", i.filename):
            raise ValueError(f"a member that does not belong here: {plain(i.filename)}")
        members[i.filename] = i
    for n, most in (("manifest.json", MAX_JSON), ("card.json", MAX_CARD)):
        if n not in members or members[n].file_size > most:
            raise ValueError(f"{n} is missing or too large")
    manifest, card = json.loads(z.read("manifest.json")), json.loads(z.read("card.json"))
    if manifest.get("format") != FORMAT:
        raise ValueError(f"format {plain(manifest.get('format'))} is not known here: update SHAPE")
    files, seen, folders, used, total = manifest["files"], set(), set(), set(), 0
    if not isinstance(files, list) or len(files) > MAX_FILES:
        raise ValueError("too many files")
    for f in files:
        if not good_path(f["path"]) or not SHA.fullmatch(str(f["sha256"])) or type(f["size"]) is not int or not 0 <= f["size"] <= MAX_FILE:
            raise ValueError(f"bad entry: {plain(f)}")
        why, low = left_out_because(f["path"], False), f["path"].lower()
        if why:
            raise ValueError(f"a file that a bundle never holds ({why}): {plain(f['path'])}")
        if low in seen:
            raise ValueError(f"named twice: {plain(f['path'])}")
        seen.add(low)
        while "/" in low:
            low = low.rpartition("/")[0]
            folders.add(low)
        used.add(f"blobs/{f['sha256']}")
        total += f["size"]
        if members.get(f"blobs/{f['sha256']}") is None or members[f"blobs/{f['sha256']}"].file_size != f["size"]:
            raise ValueError(f"missing, or its size does not match: {plain(f['path'])}")
    if seen & folders:
        raise ValueError(f"a file and a folder have the same name: {plain(min(seen & folders))}")
    if {n for n in members if n.startswith("blobs/")} - used:
        raise ValueError("content that the list does not name")
    if total > min(MAX_RAW, 100 * 1024 ** 2 + 50 * size):
        raise ValueError(f"too large when opened: {total / 1e6:.0f} MB from a file of {size / 1e6:.1f} MB")
    if "project.json" not in seen:
        raise ValueError("no project.json inside")
    return manifest, card


def copy_blob(z: zipfile.ZipFile, f: dict, out) -> None:
    """Write one blob piece by piece and check its size and hash on the way."""
    h, n = hashlib.sha256(), 0
    with z.open(f"blobs/{f['sha256']}") as s:
        while piece := s.read(CHUNK):
            n += len(piece)
            if n > f["size"]:
                break
            h.update(piece)
            if out:
                out.write(piece)
    if n != f["size"] or h.hexdigest() != f["sha256"]:
        raise ValueError(f"content does not match: {plain(f['path'])}")


def programs(manifest: dict) -> list[str]:
    return [f["path"] for f in manifest["files"] if PurePosixPath(f["path"]).suffix.lower() not in DATA]


def file_sha(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def check(file: Path) -> dict:
    with zipfile.ZipFile(file) as z:
        manifest, card = read_manifest(z, file.stat().st_size)
        for f in {f["sha256"]: f for f in manifest["files"]}.values():
            copy_blob(z, f, None)
    return {"title": plain(card.get("title")), "files": len(manifest["files"]), "raw": sum(f["size"] for f in manifest["files"]),
            "programs": len(programs(manifest))}


def unpack(file: Path, projects: Path, name: str | None = None, shown: str | None = None) -> Path:
    """Open a .shape file as a new folder under `projects`; every path, size and hash is checked and nothing that is there is written over."""
    with zipfile.ZipFile(file) as z:
        manifest, card = read_manifest(z, file.stat().st_size)
        given, name = name, name or re.sub(r"[^A-Za-z0-9_\-]+", "_", str(card.get("name") or "project")).strip("_-")[:56] or "project"
        if not given and RESERVED.fullmatch(name):
            name = f"project_{name}"
        if not NAME.fullmatch(name) or RESERVED.fullmatch(name):
            raise ValueError("a project name has letters, digits, _ and - only")
        dest, n = projects.resolve() / name, 2
        while dest.exists() and not given:
            dest, n = dest.with_name(f"{name}_{n}"), n + 1
        if dest.exists():
            raise ValueError(f"already there: {dest}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        total, free = sum(f["size"] for f in manifest["files"]), shutil.disk_usage(dest.parent).free
        if total + 1024 ** 3 > free:
            raise ValueError(f"not enough room: the project needs {total / 1e9:.1f} GB and 1 GB must stay free")
        work = Path(tempfile.mkdtemp(prefix=".opening_", dir=dest.parent))
        try:
            base, first = long_path(work), {}
            for f in manifest["files"]:
                p = os.path.join(base, *f["path"].split("/"))
                os.makedirs(os.path.dirname(p), exist_ok=True)
                if f["sha256"] in first:
                    shutil.copyfile(first[f["sha256"]], p)
                    continue
                with open(p, "xb") as o:
                    copy_blob(z, f, o)
                first[f["sha256"]] = p
            with open(os.path.join(base, RECEIVED), "w", encoding="utf-8") as o:
                json.dump({"file": plain(shown or file.name), "sha256": file_sha(file), "title": plain(card.get("title")), "summary": str(card.get("summary") or "")[:4000],
                           "opened": datetime.now(timezone.utc).isoformat(timespec="seconds"), "programs": programs(manifest)}, o, ensure_ascii=False, indent=1)
            os.rename(work, dest)
        except BaseException:
            shutil.rmtree(long_path(work), ignore_errors=True)
            raise
    return dest


BAD = (ValueError, KeyError, TypeError, AttributeError, zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError, EOFError)


def why(e: BaseException) -> str:
    return "the list inside is nested too deep" if isinstance(e, RecursionError) else plain(e) or type(e).__name__


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="do", required=True)
    p = sub.add_parser("pack")
    p.add_argument("project", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--title")
    p.add_argument("--summary")
    p.add_argument("--thumb", type=Path)
    p.add_argument("--repo", action="append", default=[], help="a SHAPE install folder whose path is replaced inside the files")
    p.add_argument("--word", action="append", default=[], help="a name to look for and report")
    p.add_argument("--with-third-party", action="store_true", help="keep fetched files of others; such a version can never be public")
    p.add_argument("--private-only", action="store_true", help="it holds files that may not be shared at all, for example from 3Dfindit")
    p = sub.add_parser("check")
    p.add_argument("file", type=Path)
    p = sub.add_parser("open")
    p.add_argument("file", type=Path)
    p.add_argument("projects", type=Path)
    p.add_argument("--name")
    a = ap.parse_args()
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="backslashreplace")
    try:
        if a.do == "check":
            r = check(a.file)
            print(f"good: {r['title']}, {r['files']} files, {r['raw'] / 1e6:.1f} MB when opened, {r['programs']} files that are not plain data")
        elif a.do == "open":
            print(unpack(a.file, a.projects, a.name))
        else:
            out = a.out or Path.home() / "Downloads" / f"{a.project.resolve().name}_{datetime.now():%Y%m%d_%H%M}.shape"
            r = pack(a.project, out, a.title or "", a.summary or "", a.word, a.repo, a.thumb, a.with_third_party, a.private_only)
            print(f"{out}\n{r['files']} files, {r['raw'] / 1e6:.1f} MB -> {r['size'] / 1e6:.1f} MB\nleft out: {r['left_out']}\nsharing: {r['sharing']}")
            for x in r["look"]:
                print(f"LOOK {x['what']}: {x['count']} in {x['files']} files, for example {x['where']} {x['examples']}")
        return 0
    except BAD as e:
        print(f"not a good .shape file: {why(e)}" if a.do != "pack" else f"failed: {why(e)}", file=sys.stderr)
    except OSError as e:
        print(f"could not read or write: {e.strerror or type(e).__name__}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
