"""The files a person attaches to the request (input/files/). An archive among them is unpacked into its files there: the helper
and the agents read files, not archives."""
import os
import re
import zipfile
from pathlib import Path, PurePosixPath

NAME = re.compile(r"[^\\/:*?\"<>|\x00-\x1f]{1,120}")
MOST, ONE, ALL = 300, 200 * 1024 * 1024, 500 * 1024 * 1024
TEXT = (".txt", ".md", ".csv", ".tsv", ".json", ".yaml", ".yml", ".xml", ".html", ".htm", ".rst", ".log", ".ini", ".toml")
SKIP = ("thumbs.db", "desktop.ini")


def written(info: zipfile.ZipInfo) -> str:
    """The path of an entry as the person wrote it: an archive made on Windows may hold it in the local code page."""
    if not info.flag_bits & 0x800:
        for enc in ("utf-8", "cp949"):
            try:
                return info.filename.encode("cp437").decode(enc)
            except (UnicodeEncodeError, UnicodeDecodeError):
                continue
    return info.filename


def same(path: Path, z: zipfile.ZipFile, info: zipfile.ZipInfo) -> bool:
    if path.stat().st_size != info.file_size:
        return False
    with z.open(info) as a, open(path, "rb") as b:
        while True:
            x, y = a.read(1 << 20), b.read(1 << 20)
            if x != y:
                return False
            if not x:
                return True


def unpack_one(files: Path, src: Path) -> dict:
    out, made = {"zip": src.name, "files": []}, []
    try:
        with zipfile.ZipFile(src) as z:
            infos = [i for i in z.infolist() if not i.is_dir() and (i.external_attr >> 16) & 0o170000 != 0o120000]
            infos = [i for i in infos if "__MACOSX/" not in i.filename and not PurePosixPath(i.filename).name.startswith(".")
                     and PurePosixPath(i.filename).name.lower() not in SKIP]
            if not infos:
                return {**out, "why": "it holds no files"}
            if any(i.flag_bits & 0x1 for i in infos):
                return {**out, "why": "it is protected by a password"}
            if len(infos) > MOST or max(i.file_size for i in infos) > ONE or sum(i.file_size for i in infos) > ALL:
                return {**out, "why": f"it holds more than {MOST} files, a file over {ONE >> 20} MB or more than {ALL >> 20} MB in all"}
            taken = set()
            for info in infos:
                path = PurePosixPath(written(info).replace("\\", "/"))
                base = re.sub(r"[\\/:*?\"<>|\x00-\x1f]", "_", path.name).strip() or "file"
                base = base if len(base) <= 120 else base[:120 - len(path.suffix)] + path.suffix
                tries = [base, f"{path.parent.name}_{base}"[-120:] if path.parent.name else None] + [f"{src.stem[:60]}_{n}_{base}"[-120:] for n in range(1, 50)]
                for name in filter(None, tries):
                    target = files / name
                    if name.lower() in taken or name == src.name or not NAME.fullmatch(name):
                        continue
                    if target.exists() and not (target.is_file() and same(target, z, info)):
                        continue
                    break
                else:
                    raise ValueError(f"no free name for {path.name}")
                taken.add(name.lower())
                if not target.exists():
                    tmp, left = files / f".{name}.part", info.file_size
                    made.append(tmp)
                    with z.open(info) as a, open(tmp, "wb") as b:
                        while True:
                            x = a.read(1 << 20)
                            if not x:
                                break
                            left -= len(x)
                            if left < 0:
                                raise ValueError(f"{path.name} is larger than it says")
                            b.write(x)
                    os.replace(tmp, target)
                    made[-1] = target
                out["files"].append({"name": name, "from": path.as_posix()})
    except (OSError, ValueError, zipfile.BadZipFile, NotImplementedError, RuntimeError) as e:
        for p in made:
            try:
                p.unlink()
            except OSError:
                pass
        return {"zip": src.name, "files": [], "why": f"it could not be read ({type(e).__name__}: {str(e)[:120]})"}
    try:
        src.unlink()
    except OSError:
        pass
    return out


def unpack(files: Path) -> list[dict]:
    """Every .zip in the folder becomes its files beside the others, and goes: [{"zip", "files": [{"name", "from"}], "why"}].
    An archive that cannot be unpacked whole stays as it is, with why."""
    if not files.is_dir():
        return []
    return [unpack_one(files, p) for p in sorted(files.iterdir()) if p.is_file() and p.suffix.lower() == ".zip"]


def listing(files: Path) -> list[dict]:
    return [{"name": p.name, "kb": max(1, p.stat().st_size // 1024)} for p in sorted(files.iterdir()) if p.is_file() and not p.name.startswith(".")] if files.is_dir() else []


def texts(files: Path, each: int = 30000, total: int = 90000) -> list[tuple[str, str]]:
    """The attached files that are plain text, in full up to a limit: (name, text)."""
    out = []
    for row in listing(files):
        p = files / row["name"]
        if p.suffix.lower() not in TEXT or total <= 0:
            continue
        try:
            raw = p.read_bytes()[: each * 4]
        except OSError:
            continue
        for enc in ("utf-8-sig", "cp949", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        text = text.replace("\r\n", "\n").strip()[: min(each, total)]
        if text:
            out.append((row["name"], text))
            total -= len(text)
    return out
