"""Pack a SHAPE project folder into one .shape file, check such a file, or open it as a new project.

    python ui/bundle.py pack  <project folder> [--out FILE] [--title T] [--summary S] [--thumb PNG] [--word NAME ...] [--with-third-party]
    python ui/bundle.py check <file.shape>
    python ui/bundle.py open  <file.shape> <folder that holds project folders> [--name NAME]

The project folder is only read; the paths of this computer are replaced in the copies inside the file. A project opened from such a
file is for looking only (`received.json`).
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import lzma
import os
import re
import shutil
import sys
import tempfile
import warnings
import zipfile
import zlib
from itertools import islice
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

FORMAT, RECEIVED = 2, "received.json"
SKIP_DIRS = {"_old", "__pycache__", "node_modules"}
SKIP_DIR_START = ("_old", "result_before_")
SKIP_FILES = {"received.json", "sdll.json", "autopilot.json", "paths.json", "thumbs.db"}
SKIP_ENDS = ("_stream.jsonl", "_prompt.txt", "_build.log", ".lock", ".tmp")
THIRD_PARTY_DIRS = {"vendor", "community"}
THIRD_PARTY_KEEP = {"fetched.json"}
STORED = {".zip", ".png", ".jpg", ".jpeg", ".webp", ".mp4", ".gz", ".usdz", ".glb"}
WORDS = {".json", ".jsonl", ".md", ".txt", ".csv", ".log", ".yaml", ".yml", ".toml", ".ini", ".py", ".html", ".svg", ".xml", ""}  # what a person may have written
WORDS_MOST, PACK_MOST = 4 * 1024 ** 2, 1024 ** 3
ALIKE = {".step": "step", ".stp": "step", ".js": "js", ".stl": "stl"}
PICTURES = {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".gif"}
REBUILT = "system/assets.zip"
NOT_OPENED = re.compile(r"(?i)(?:claude(?:\.local)?|agents(?:\.override)?|gemini)\.md|desktop\.ini|.*\.(?:lnk|url|scf|library-ms|searchconnector-ms)")  # agents and the desktop read these by themselves
AUTHOR = re.compile(rb"<(?:dc:creator|cp:lastModifiedBy)>([^<]{1,80})<")
CLOSED = {b"%PDF-": "PDF", b"7z\xbc\xaf": "7z", b"Rar!": "rar", b"\xd0\xcf\x11\xe0": "old Office or HWP"}
INSIDE, DEEP = " inside a file that stays as it is", 3
OLD_REVIEW = re.compile(r"review_build_[^/]*_old_.*")
SQUEEZE = [{"id": lzma.FILTER_LZMA2, "preset": 3, "dict_size": 64 * 1024 ** 2}]
UNSQUEEZE_MEMORY = 80 * 1024 ** 2
DATA = {"", ".json", ".jsonl", ".txt", ".md", ".csv", ".log", ".step", ".stp", ".png", ".jpg", ".jpeg", ".webp", ".mp4", ".urdf", ".stl", ".glb", ".obj",
        ".mtl", ".brep", ".pdf", ".zip", ".usda", ".usdc", ".usd", ".usdz", ".yaml", ".yml", ".xml", ".npz", ".dae", ".xacro"}
SEP = r"(?:\\{1,4}|/)"
MAX_FILES, MAX_FILE, MAX_RAW, MAX_JSON, MAX_CARD, MAX_THUMB = 300_000, 2 * 1024 ** 3, 20 * 1024 ** 3, 64 * 1024 ** 2, 64 * 1024, 2 * 1024 ** 2
MAX_PATH, MAX_DEPTH, CHUNK, MAX_PEEK = 240, 20, 1024 ** 2, 512 * 1024 ** 2
SHA = re.compile(r"[0-9a-f]{64}")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_\-]{0,63}")
RESERVED = re.compile(r"(?i)(con|prn|aux|nul|conin\$|conout\$|com[\d\u00b9\u00b2\u00b3]|lpt[\d\u00b9\u00b2\u00b3])(\..*)?")
KEY = re.compile(rb"(?<![A-Za-z0-9])(?:sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|glpat-[A-Za-z0-9_-]{16,}|hf_[A-Za-z0-9]{24,}"
                 rb"|npm_[A-Za-z0-9]{30,}|ctx7sk-[A-Za-z0-9-]{16,}|sdll_[a-z2-9]{40}|(?:AKIA|ASIA)[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35}|xox[abprs]-[0-9A-Za-z-]{20,}"
                 rb"|eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}|https://hooks\.slack\.com/[A-Za-z0-9/]{20,}|-----BEGIN [A-Z ]{0,30}PRIVATE KEY-----)")
SECRET = re.compile(rb"(?i)(?:authorization[\"']?\s{0,3}:\s{0,3}[\"']?(?:bearer|basic)\s{1,3}[A-Za-z0-9._~+/=-]{8,}|://[^\s/:@\"'<>]{1,64}:[^\s/@\"'<>]{3,64}@"
                    rb"|(?:password|passwd|secret|api[_-]?key|access[_-]?key|auth[_-]?token)[\"']?\s{0,3}[=:]\s{0,3}[\"']?(?=[^\s\"',}]{0,80}\d)[^\s\"',}<]{8,})")
EMAIL = re.compile(rb"(?:(?<![A-Za-z0-9._%+\\-])|(?<=\\[nrt]))[A-Za-z0-9._%+-]{2,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){0,3}\.[A-Za-z]{2,12}(?![A-Za-z0-9])")
# An absolute path says whose computer it was. Paths below a home or a store folder, of a drive and of a file server are hidden in the copies: what is
# left is the name of the file. Paths that are nobody's (/usr, /opt, /tmp, the folders of Windows), the prim paths of a USD, addresses of the web and
# relative paths stay. A path goes on with the separator it began with (one backslash, or as many as the text around it needs), and never ends in one.
_SEG = rb"[^\s\\/\"'`<>|*?:;,@(){}\[\]]+"
_MID, _NAMED = _SEG + rb"(?: " + _SEG + rb"){0,3}", rb"(?:(?: " + _SEG + rb"){0,3} [^\s\\/\"'`<>|*?:;,@(){}\[\]]*\.[A-Za-z0-9]{1,5}(?=\\*[\"']|\Z))?"
_LAST = _SEG + _NAMED
_OPEN = rb"(?:(?<![^\s\"'`=(\[>@;])|(?<=\\[nrt]))"  # after a line end that is written out (\n), too
_LETTER = rb"(?:(?<![A-Za-z0-9])|(?<=\\[nrt]))"
_NOT = rb"(?!(?i:windows|program ?files|programdata)(?![A-Za-z0-9]))"
_TOKENS = b"".join(b"(?<!<" + x + b">)" for x in (b"home", b"repo", b"project", b"folder", b"user", b"email"))
HERE = (re.compile(_LETTER + rb"[A-Za-z]:(?P<s>\\{2,8}|\\(?=" + _MID + rb"[\\/]))(?!\\)" + _NOT + rb"(?:" + _MID + rb"(?:(?P=s)(?!\\)|/(?!/)))*" + _LAST),
        re.compile(rb"(?:" + _OPEN + rb"|(?<=file:///)|(?<=file://))[A-Za-z](?::|%3A)/(?!/)" + _NOT + rb"(?:" + _MID + rb"/)*[^\s\\/\"'`<>|*?:;,@(){}\[\]]{2,}" + _NAMED),
        re.compile(rb"(?<![^\s\"'`=(\[@;])(?P<s>\\{1,4})(?P=s)(?!\\)[A-Za-z0-9][A-Za-z0-9._$-]{1,60}(?P=s)(?!\\)(?:" + _MID + rb"(?:(?P=s)(?!\\)|/(?!/)))*" + _LAST),
        re.compile(rb"(?<![^\s\"'`=(;])//[A-Za-z][A-Za-z0-9_-]{1,60}/(?:" + _MID + rb"/)+" + _LAST),
        re.compile(rb"(?:(?<=file://)|(?<=\\[nrt])|(?<![\w.\-/<\\~$})\]*])" + _TOKENS + rb")(?:/[a-z]|/export|/private|/host)?/(?:(?:home[0-9]*|Users|backup[0-9]*|scratch[0-9]*|Volumes)/|"
                   rb"(?:data[0-9]*|mnt|work[0-9]*|nfs[0-9]*|srv|media|gpfs[0-9]*|lustre[0-9]*)/" + _MID + rb"/)(?:" + _MID + rb"/)*" + _LAST),
        re.compile(rb"<home>(?P<s>\\{1,8}|/)(?!\\)(?:" + _MID + rb"(?:(?P=s)(?!\\)|/(?!/)))*" + _LAST))  # what is left of a path of this computer
LOGIN = re.compile(rb"(?<![\w.%+-])[A-Za-z_][\w.-]{0,31}@(?:(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?![\w.])|[A-Za-z][\w-]*(?:\.[\w-]+)*(?=:[/~]))")
OWNED = re.compile(rb"(?i)(?:home[0-9]*|users|backup[0-9]*|scratch[0-9]*)")
HERE_SIGNS = (b"/home", b"/users", b"/backup", b"/data", b"/mnt/", b"/scratch", b"/work", b"/nfs", b"/srv/", b"/media/", b"/volumes/", b"/gpfs", b"/lustre",
              b":\\", b":/", b"%3a/", b"\\\\", b"//", b"<home>", b"@")
LEFT = re.compile(rb"(?:" + _LETTER + rb"[A-Za-z]:)?(?<![\w./+%-])\\{1,4}(?i:users)\\{1,4}[A-Za-z0-9._-]+|" + _LETTER + rb"[A-Za-z]:(?:/(?i:users)/[A-Za-z0-9._-]+|\\{1,4}" + _NOT
                  + rb"[^\s\\/:*?\"'<>|,;]{2,60}\\{1,4}[^\s\\/:*?\"'<>|,;]{1,60})|(?:(?<=\\[nrt])|(?<![\w./+%-]))/(?:Users|home\d*|mnt|backup\d*|Volumes|scratch\d*)/[A-Za-z0-9._-]+")
MARKS = rb"home|repo|project|folder|user|email|computer"
TAGGED = {".urdf", ".xml", ".xacro", ".dae", ".sdf", ".svg", ".html", ".htm"}  # here <folder> would be a tag: [folder]
STRING = re.compile(rb'"(?:[^"\\]|\\.)*"', re.S)
ANYBODY = {"public", "shared", "share", "data", "user", "users", "admin", "administrator", "root", "guest", "home", "backup", "default", "ubuntu", "student", "students",
           "test", "temp", "work", "project", "projects", "common", "local", "server", "storage", "scratch", "software", "shape", "robot", "robots", "isaac", "simulation"}
LOOK_FOR = (("key", KEY), ("password or token", SECRET),
            ("email", EMAIL), ("folder of a computer", LEFT))
QUIET = {"key", "password or token"}
COSTS = [(re.compile(rb'(?i)("[a-z_]*(?:cost_?usd|budget_usd)[a-z_]*"\s*:\s*)-?[0-9][0-9.eE+-]*'), rb"\1null"),
         (re.compile(rb'(?i)("[a-z_]*tokens"\s*:\s*)[0-9]+'), rb"\1null"),
         (re.compile(rb'("--max-budget-usd",\s*)"[0-9.]+"'), rb'\1"-"'),
         (re.compile(rb"(this round cost )\$[0-9.]+"), rb"\1-"),
         (re.compile(rb", [0-9]+(?:\.[0-9]+)? USD(?= \()"), b""),
         (re.compile(rb", at most [0-9.]+ USD each"), b"")]  # what the sessions of a project cost, as its records and logs write it


def long_path(p: Path) -> str:
    s = str(p.resolve())
    return "\\\\?\\" + s if os.name == "nt" and not s.startswith("\\\\") else s


def path_rx(path: Path) -> re.Pattern:
    parts = [x for x in re.split(r"[\\/]+", str(path)) if x]
    drive = re.fullmatch(r"([A-Za-z]):", parts[0])
    head = (rf"(?:{drive[1]}:|/(?:mnt/)?{drive[1]}(?=/))" if drive else SEP + re.escape(parts[0])) + SEP
    return re.compile((head + SEP.join(re.escape(x) for x in parts[1:]) + r"(?![\w-])").encode(), re.I)


KIND = re.compile(rb"[\x20-\x7e\xa9]{4}")
STILLS = re.compile(rb"hei[cxms]|hev[cxms]|mif1|msf1|avi[fs]")  # HEIC and AVIF keep their EXIF among the pixels


def said_in(data: bytes) -> tuple[bytes, bool]:
    """What a picture or a film says beside its pixels (text, EXIF, XMP, profile), and whether all of it was looked at. From where it cannot be
    taken apart on, it is taken whole."""
    out, i, n, room, seen = [], 0, len(data), 4 * WORDS_MOST, True

    def unpack(b: bytes) -> None:
        nonlocal room, seen
        d = zlib.decompressobj()
        try:
            got = d.decompress(b, min(WORDS_MOST, room)) if room > 0 else b""
        except zlib.error:
            got = b""
        out.append(got)
        room -= len(got)
        seen = seen and d.eof

    if data[:8] == b"\x89PNG\r\n\x1a\n":
        i, kind = 8, b""
        while i < n and kind != b"IEND":
            size, kind = int.from_bytes(data[i:i + 4], "big"), data[i + 4:i + 8]
            if i + 12 + size > n or not KIND.fullmatch(kind):
                break
            b = data[i + 8:i + 8 + size] if kind not in (b"IDAT", b"fdAT") else b""
            i += 12 + size
            if b:
                out.append(b)
            if kind in (b"zTXt", b"iCCP"):
                unpack(b.partition(b"\0")[2][1:])
            elif kind == b"iTXt" and b.partition(b"\0")[2][:1] == b"\1":
                unpack(b.partition(b"\0")[2][2:].split(b"\0", 2)[-1])
    elif data[:2] == b"\xff\xd8":
        while data[i:i + 2] == b"\xff\xd8":  # a phone may put one picture behind another
            i += 2
            while data[i:i + 1] == b"\xff" and data[i + 1:i + 2] != b"\xd9" and i + 1 < n:
                mark = data[i + 1]
                if mark == 0xFF or mark == 1 or 0xD0 <= mark <= 0xD7:
                    i += 1 if mark == 0xFF else 2
                    continue
                size = int.from_bytes(data[i + 2:i + 4], "big")
                if size < 2 or i + 2 + size > n:
                    break
                if 0xE0 <= mark <= 0xEF or mark == 0xFE:
                    out.append(data[i + 4:i + 2 + size])
                i += 2 + size
                if mark == 0xDA:
                    after = AFTER_SCAN.search(data, i)
                    i = after.start() if after else n
            if data[i:i + 2] != b"\xff\xd9":
                break
            i += 2
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        i, end = 12, 8 + int.from_bytes(data[4:8], "little")
        while i < min(n, end):
            size, kind = int.from_bytes(data[i + 4:i + 8], "little"), data[i:i + 4]
            if i + 8 + size > n or not KIND.fullmatch(kind):
                break
            if size and kind not in (b"VP8 ", b"VP8L", b"ALPH", b"ANMF"):
                out.append(data[i + 8:i + 8 + size])
            i += 8 + size + size % 2
    elif data[4:8] == b"ftyp" and not STILLS.search(data[8:min(256, int.from_bytes(data[:4], "big"))]):
        while i < n:
            size, kind, head = int.from_bytes(data[i:i + 4], "big"), data[i + 4:i + 8], 8
            if size == 1:
                size, head = int.from_bytes(data[i + 8:i + 16], "big"), 16
            size = size or n - i
            if size < head or i + size > n or not KIND.fullmatch(kind):
                break
            if size > head and kind != b"mdat":
                out.append(data[i + head:i + size])
            i += size
    out.append(data[i:])
    said = b"\n".join(out)
    return b"\n".join([said, *(x.replace(b"\0", b"") for x in WIDE.findall(said))]), seen


AFTER_SCAN = re.compile(rb"\xff[^\x00\xd0-\xd7\xff]")
WIDE = re.compile(rb"(?:[\x20-\x7e]\0){4,}")  # EXIF may write two bytes a letter
XMP_PLACE = re.compile(rb"(<[\w.-]{1,30}:G(?:PS|ps)[A-Za-z]{1,30}>|\s[\w.-]{1,30}:G(?:PS|ps)[A-Za-z]{1,30}\s{0,9}=\s{0,9}[\"'])([^<\"']{1,200})")  # not behind a closing tag
FILM_PLACE = re.compile(rb"\xa9xyz....[+-][0-9.]{0,12}[1-9]|\xa9xyz....[+-][0.]{1,12}[+-][0-9.]{0,12}[1-9]|location\.ISO6709"
                        rb"|loci.{6}[^\0]{0,200}\0.(?!\0{8}).{8}", re.S)  # 0, 0 is what a phone writes that may not say where it is
CELL = re.compile(rb"[^,\r\n]*[\\/@][^,\r\n]*")
SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8}  # the bytes of a number in EXIF, by its type


def is_picture(data: bytes, where: str) -> bool:
    return PurePosixPath(where).suffix.lower() in PICTURES or data[4:8] == b"ftyp" or data[:4] == b"RIFF" and data[8:12] == b"WEBP" \
        or data.startswith((b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"II*\0", b"MM\0*"))


def without_place(data: bytes) -> bytes:
    """The same picture without where it was taken: these numbers are written over in place, nothing else changes. A film stays as it is."""
    if data[4:8] == b"ftyp" and not STILLS.search(data[8:256]):
        return data
    b = bytearray(XMP_PLACE.sub(lambda m: m[1] + b"0" * len(m[2]), data))
    for m in islice(re.finditer(rb"II\*\0|MM\0\*", data), 50):
        t, order = m.start(), "little" if m.group()[:1] == b"I" else "big"

        def num(at: int, k: int) -> int:
            return int.from_bytes(b[t + at:t + at + k], order)

        def rows(at: int) -> list:  # tag, type, count and place of each entry of a table
            return [(num(e, 2), num(e + 2, 2), num(e + 4, 4), e) for e in range(at + 2, at + 2 + 12 * num(at, 2), 12)] if 8 <= at and num(at, 2) <= 300 else []
        for tag, _, _, e in rows(num(4, 4)):
            table = num(e + 8, 4) if tag == 0x8825 else 0
            for _, kind, count, g in rows(table) if t + table + 2 < len(b) else ():
                size, far = SIZES.get(kind, 0) * count, t + num(g + 8, 4)
                if 4 < size <= 4096 and far + size <= len(b):
                    b[far:far + size] = bytes(size)
                if t + g + 12 <= len(b):
                    b[t + g:t + g + 12] = bytes(12)
            if table and t + table + 2 < len(b):
                b[t + table:t + table + 2] = bytes(2)
    if data[:8] == b"\x89PNG\r\n\x1a\n" and b != data:
        i = 8
        while i + 12 <= len(b) and (end := i + 8 + int.from_bytes(b[i:i + 4], "big")) + 4 <= len(b):
            b[end:end + 4] = zlib.crc32(b[i + 4:end]).to_bytes(4, "big") if b[i:end] != data[i:end] else b[end:end + 4]
            i = end + 4
    return bytes(b)


def says_place(said: bytes) -> bool:
    return bool(FILM_PLACE.search(said)) or any(m[2].strip(b"0") for m in XMP_PLACE.finditer(said))


def left_out_because(rel: str, folder: bool) -> str | None:
    """Why a path never belongs in a bundle. pack leaves it out, open refuses it."""
    parts = rel.lower().split("/")
    for i, x in enumerate(parts):
        is_dir = folder or i < len(parts) - 1
        if x.startswith("."):
            return "hidden"
        if is_dir and (x in SKIP_DIRS or x.startswith(SKIP_DIR_START) or (x == "reference" and parts[0] == "modules") or OLD_REVIEW.fullmatch(x)):
            return "made again or old"
    if parts[:3] == ["system", "isaac", "job"]:
        return "made again or old"
    if not folder and (parts[-1] in SKIP_FILES or parts[-1].endswith(SKIP_ENDS)):
        return "log or local setting"
    return None


def acts_alone(rel: str) -> bool:
    return bool(NOT_OPENED.fullmatch(rel.rpartition("/")[2]))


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
                yield r, "read by agents or the desktop by itself" if acts_alone(r) else None if good_path(r) else "name or depth not allowed"
    yield from visit(long_path(root), "")


class Cleaner:
    """Replaces this PC's paths in text and remembers what a person should look at before sending."""

    def __init__(self, rules, words, wipe=(), emails=True, accounts=None):
        self.rules, self.words, self.wipe, self.emails, self.accounts, self.found, self.hid, self.names = rules, words, wipe, emails, accounts, {}, {}, set()
        self.keys = {}  # a key of a JSON text after the hiding -> what was there: two of them stay two

    def hide(self, what: str, n: int) -> None:
        if n:
            self.hid[what] = self.hid.get(what, 0) + n

    def path(self, m: re.Match) -> bytes:
        """An absolute path without whose it was: <folder>/<the name of the file>."""
        self.hide("folders", 1)
        said = m.group().rstrip(b".")
        parts = [x for x in re.split(rb"[\\/]+|%3A", said) if x]
        for a, b in zip(parts, parts[1:]):
            if OWNED.fullmatch(a):
                name = b.decode("utf-8", "replace")
                for x in (name, re.sub(r"[_-][a-z]+$", "", name) if re.search(r"[0-9]", name) else name):
                    if len(x) > 4 and x.lower() not in ANYBODY and x.lower() != Path.home().name.lower() and "." not in x:
                        self.names.add(x)
                break
        last, end = parts[-1], m.group()[len(said):]
        return (b"<folder>/" + last if re.fullmatch(rb"[^.\s][^.]*(?:\.[A-Za-z0-9]{1,8}){1,2}", last) and len(parts) > (1 if parts[0] == b"<home>" else 2)
                else b"<folder>") + end

    def note(self, what: str, hits: list, where: str) -> None:
        f = self.found.setdefault(what, {"count": 0, "files": [], "examples": []})
        f["count"] += len(hits)
        if where not in f["files"]:
            f["files"].append(where)
        for h in hits:
            h = h.decode("utf-8", "replace")[:70]
            if what.removesuffix(INSIDE) not in QUIET and h not in f["examples"] and len(f["examples"]) < 12:
                f["examples"].append(h)

    def merge(self, found: dict, hid: dict | None = None) -> None:
        for what, n in (hid or {}).items():
            self.hide(what, n)
        for what, x in found.items():
            f = self.found.setdefault(what, {"count": 0, "files": [], "examples": []})
            f["count"] += x["count"]
            f["files"] += [w for w in x["files"] if w not in f["files"]]
            f["examples"] = (f["examples"] + [e for e in x["examples"] if e not in f["examples"]])[:12]

    def look(self, data: bytes, where: str, mark: str = "") -> None:
        for what, rx in (*LOOK_FOR, *((f"word {w}", rx) for w, rx in self.words)):
            hits = [m.group() for m in rx.finditer(data)]
            if hits:
                self.note(what + mark, hits, where)

    def plain(self, data: bytes) -> bytes:
        """A piece of text without the folders, the accounts and the addresses in it."""
        if self.to_hide(data):
            for rx in HERE:
                data = rx.sub(self.path, data)
            data, n = LOGIN.subn(b"<user>@<computer>", data)
            self.hide("names of computers", n)
            if self.emails:
                data, n = EMAIL.subn(b"<email>", data)
                self.hide("email addresses", n)
            if self.accounts:
                data = self.accounts.sub(b"<user>", data)
        return data

    def to_hide(self, data: bytes) -> bool:
        low = data.lower()
        return any(x in low for x in HERE_SIGNS) or bool(self.accounts and self.accounts.search(data))

    def strings(self, data: bytes) -> bytes:
        """The same with every string of a JSON text read, cleaned and written again, so that what it escapes stays right; JSON in a string too."""
        def one(m: re.Match) -> bytes:
            if not self.to_hide(m.group()):
                return m.group()
            was = json.loads(m.group(), strict=False)
            raw = was.encode("utf-8", "surrogatepass")
            now = (self.strings(raw) if was.lstrip()[:1] in ("{", "[") and reads(raw, ".json") else self.plain(raw)).decode("utf-8", "surrogatepass")
            if now != was and data[m.end():m.end() + 9].lstrip()[:1] == b":":
                said = self.keys.setdefault(now, [])
                said += [was] if was not in said else []
                now += f" ({said.index(was) + 1})" if said.index(was) else ""
            return m.group() if now == was else json.dumps(now, ensure_ascii=m.group().isascii()).encode("utf-8")
        return STRING.sub(one, data)

    def text(self, data: bytes, where: str) -> bytes:
        was, kind, self.keys = data, PurePosixPath(where).suffix.lower(), {}
        if kind in TAGGED:
            data = re.sub(rb"<(/?(?:" + MARKS + rb"))>", b"\x01\\1\x02", data)
        for rx, to in (*self.rules, *self.wipe):
            data = rx.sub(to, data)
        if self.to_hide(data):
            script = re.match(rb"window\.[\w.]+ ?= ?(?=[{\[])", data) if kind == ".js" else None
            body = data[script.end():].rstrip().rstrip(b";") if script else data
            data = self.strings(data) if (kind in (".json", ".jsonl") or script) and reads(body, ".json" if script else kind) else \
                self.plain(CELL.sub(lambda m: self.plain(m[0]), data) if kind == ".csv" else data)
        if kind in TAGGED:
            data = re.sub(rb"\x01(/?(?:" + MARKS + rb"))\x02", rb"<\1>", re.sub(rb"<(" + MARKS + rb")>", rb"[\1]", data))
        if data != was and kind in (".json", ".jsonl", ".py", *TAGGED) and reads(was, kind) and not reads(data, kind):
            self.note("file that stays as it is: it could not be read any more without its folders", [PurePosixPath(where).name.encode("utf-8")], where)
            data = was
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
        if data[:4] == b"PK\x03\x04" or data[:2] == b"\x1f\x8b":
            self.peek(data, where)
            return data
        for head, kind in CLOSED.items():
            if data.startswith(head):
                self.note(f"file whose inside was not looked at ({kind})", [], where)
                self.found[f"file whose inside was not looked at ({kind})"]["count"] += 1
        if b"\0" not in data[:8192]:
            return self.text(data, where)
        binary = [m.group() for rx, _ in self.rules for m in rx.finditer(data)] + [b"a key" for _ in KEY.finditer(data)]
        user = Path.home().name.encode("utf-16-le")
        if len(user) > 6 and user in data:
            binary.append(Path.home().name.encode())
        picture, was = is_picture(data, where), data
        if picture:
            data = without_place(data)
            self.hide("places where a picture was taken", int(data != was))
        said, seen = said_in(data) if picture else (data, True)  # a few letters come up by chance among the pixels
        if not seen:
            self.note("file whose inside was not looked at (picture)", [], where)
            self.found["file whose inside was not looked at (picture)"]["count"] += 1
        if picture and says_place(said):
            binary.append(b"the place where it was taken")
        for w, rx in self.words:
            if rx.search(said) or picture and any(w.encode(x) in said for x in ("utf-16-le", "utf-16-be")):
                binary.append(w.encode("utf-8"))
        binary += list(dict.fromkeys(m.group()[:60] for rx in (LEFT, EMAIL)[:1 + picture] for m in rx.finditer(said)))[:20]
        if binary:
            self.note("found in a file that is not text and stays as it is", binary, where)
        return data

    def peek(self, data: bytes, where: str, deep: int = 1) -> None:
        """Say what lies inside an archive under another name (.docx, .usdz, .npz, .gz, a zip in a zip), which is sent as it is."""
        try:
            if deep > DEEP:
                raise zipfile.BadZipFile("too deep")
            if data[:2] == b"\x1f\x8b":
                z = zlib.decompressobj(31)
                inner = [("", z.decompress(data, MAX_PEEK))]
                if z.unconsumed_tail:
                    raise zipfile.BadZipFile("too large")
            else:
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    if sum(i.file_size for i in z.infolist()) > MAX_PEEK:
                        raise zipfile.BadZipFile("too large")
                    inner = [(f" > {i.filename}", z.read(i)) for i in z.infolist() if not i.is_dir()]
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, zlib.error, OSError):
            self.note("file whose inside was not looked at (archive)", [], where)
            self.found["file whose inside was not looked at (archive)"]["count"] += 1
            return
        for name, x in inner:
            if x[:4] == b"PK\x03\x04" or x[:2] == b"\x1f\x8b":
                self.peek(x, where + name, deep + 1)
                continue
            if x[:2] in (b"\xff\xfe", b"\xfe\xff"):
                x = x.decode("utf-16", "replace").encode("utf-8")
            picture = is_picture(x, name)
            said, seen = said_in(x) if picture else (x, True)
            self.look(said, where, INSIDE)
            if not seen:
                self.note("file whose inside was not looked at (picture)", [name[3:].encode("utf-8")], where)
            if picture and (without_place(x) != x or says_place(said)):
                self.note("place where a picture was taken" + INSIDE, [name[3:].encode("utf-8")], where)
            if hits := [m.group(1) for m in AUTHOR.finditer(x)]:
                self.note("author's name" + INSIDE, hits, where)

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


def reads(data: bytes, kind: str) -> bool:
    """Whether a file of this kind can be read."""
    try:
        if kind == ".json":
            json.loads(data.decode("utf-8-sig"))
        elif kind == ".jsonl":
            for x in data.decode("utf-8-sig").splitlines():
                x.strip() and json.loads(x)
        elif kind == ".py":
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                ast.parse(data)
        elif kind in TAGGED and kind not in (".html", ".htm"):
            ElementTree.fromstring(data)
    except (ValueError, SyntaxError, RecursionError, MemoryError):
        return False
    return True


def at_rest(data: bytes) -> bytes:
    """project.json as it goes into the file: what runs on this computer does not run on the other."""
    index = json.loads(data.decode("utf-8"))
    stages = [x for x in [*(index.get("stages") or {}).values(), *(m.get(k) for m in index.get("modules") or [] for k in ("cad", "sim"))]
              if isinstance(x, dict) and x.get("status") == "running"]
    isaac = ((index.get("stages") or {}).get("system") or {}).get("isaac")
    stages += [isaac] if isinstance(isaac, dict) and isaac.get("status") == "running" else []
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
            "shape_commit": (index.get("code") or {}).get("commit"),
            "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "stage": {k: stages.get(k) or "none" for k in ("concept", "cad", "sim", "system")}, "modules": modules,
            "counts": {"modules": len(modules), "files": files}, "bundle_bytes_raw": raw, "third_party": third_party}


WORK: tuple = ()


def start(*work) -> None:
    global WORK
    WORK = work


def clean_one(job: tuple) -> tuple:
    """Read one file, clean it and say what it is now: (sha256, size, whether a cleaned copy lies in the spool, why it is left out, what to look
    at, and for an archive that is built again from its members the list of them)."""
    (rel, path), (rules, words, wipe, emails, accounts, spool) = job, WORK
    try:
        if os.path.getsize(path) > MAX_FILE:
            return None, 0, False, "larger than 2 GB", {}, None, {}, set()
        data = Path(path).read_bytes()
    except OSError as e:
        return None, 0, False, f"in use: {e.strerror}", {}, None, {}, set()
    c, inside = Cleaner(rules, words, wipe, emails, accounts), None
    new = c.clean(at_rest(data) if rel == "project.json" else data, rel)
    digest = hashlib.sha256(new).hexdigest()
    if rel == REBUILT:
        try:
            with zipfile.ZipFile(io.BytesIO(new)) as z:
                inside = [[i.filename, hashlib.sha256(b).hexdigest(), i.file_size, list(i.date_time), i.compress_type]
                          for i in z.infolist() for b in [z.read(i)]]
        except (zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError):
            inside = None
        if inside and not (all(good_path(m[0]) and m[4] in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) for m in inside) and len({m[0].lower() for m in inside}) == len(inside)):
            inside = None
    changed = new != data or inside is not None
    if changed and not (spool / digest).exists():
        part = spool / f"{digest}.{os.getpid()}"
        part.write_bytes(new)
        os.replace(part, spool / digest)
    return digest, len(new), changed, None, c.found, inside, c.hid, c.names


def has_name(job: tuple) -> bool:
    (path, why), (names,) = job, WORK
    if why:
        return False
    data = Path(path).read_bytes()
    if data[:4] == b"PK\x03\x04" or data[:2] == b"\x1f\x8b":
        return True  # its inside is not readable like this
    data = data.lower()
    return any(n in data for n in names)


def on_cores(work, jobs: list, *given) -> list:
    """work(job) of every job, in their order, on several cores when there are many."""
    if len(jobs) > 200:
        try:
            with ProcessPoolExecutor(max(1, min(12, (os.cpu_count() or 2) - 1)), initializer=start, initargs=given) as pool:
                return list(pool.map(work, jobs, chunksize=16))
        except (OSError, RuntimeError):  # no processes to be had here
            pass
    start(*given)
    return [work(j) for j in jobs]


def cleaned(jobs: list, *given) -> list:
    return on_cores(clean_one, jobs, *given)


def squeeze(digests: list, where: dict, dest: Path, stored: bool) -> tuple[list, list]:
    """Put contents one behind the other into one pack, compressed as one when they are not compressed already: files that are alike take little room."""
    c, kept, lost = None if stored else lzma.LZMACompressor(lzma.FORMAT_XZ, lzma.CHECK_CRC32, filters=SQUEEZE), [], []
    with open(dest, "wb") as out:
        for d in digests:
            try:
                data = Path(where[d]).read_bytes()
            except OSError:
                data = b""
            if hashlib.sha256(data).hexdigest() != d:
                lost.append(d)
                continue
            out.write(c.compress(data) if c else data)
            kept.append([d, len(data)])
        out.write(c.flush() if c else b"")
    return kept, lost


def pack(root: Path, out: Path, title: str = "", summary: str = "", words=(), repo=(), thumb: Path | None = None, third_party: bool = False,
         private_only: bool = False, costs: bool = True, emails: bool = True) -> dict:
    """Write the project into the file `out` (with costs=False without what its sessions cost; with emails the addresses are hidden). Returns how much went in, what was left out and what a person should look at before sending it."""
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
    cleaner, files, zips, left_out, raw, third = Cleaner(rules, words, [] if costs else COSTS, emails), [], [], [], 0, False
    tmp, base = out.with_name(out.name + ".part"), long_path(root) + os.sep
    spool = Path(tempfile.mkdtemp(prefix=".packing_", dir=out.parent))
    try:
        rows = list(walk(root, third_party))
        left_out += [{"path": rel, "reason": why} for rel, why in rows if why]
        jobs, where, sizes, members = [(rel, base + rel.replace("/", os.sep)) for rel, why in rows if not why], {}, {}, []
        wipe = [] if costs else COSTS
        got = cleaned(jobs, rules, words, wipe, emails, None, spool)
        names = sorted({n for x in got for n in x[7]}, key=lambda n: (-len(n), n))
        if names:  # an account seen in a path is hidden everywhere else too
            rx = re.compile(rb"(?i)(?:(?<![A-Za-z0-9])|(?<=\\[nrt]))(?:" + b"|".join(re.escape(n.encode("utf-8")) for n in names) + rb")(?![A-Za-z0-9])")
            again = [n for n, yes in enumerate(on_cores(has_name, [(p if not x[2] else str(spool / x[0]), x[3]) for (_, p), x in zip(jobs, got, strict=True)],
                                                        [n.lower().encode("utf-8") for n in names])) if yes]
            for n, x in zip(again, cleaned([jobs[n] for n in again], rules, words, wipe, emails, rx, spool), strict=True):
                got[n] = x
        plain_name = (lambda t: re.sub("(?i)" + "|".join(map(re.escape, names)), "user", t)) if names else (lambda t: t)
        for (rel, path), (digest, size, changed, why, found, inside, hid, _) in zip(jobs, got, strict=True):
            if why:
                left_out.append({"path": rel, "reason": why})
                continue
            cleaner.merge(found, hid)
            rel = plain_name(rel)
            for w, rx in words:
                if rx.search(rel.encode("utf-8")):
                    cleaner.note(f"word {w} in a file name", [w.encode("utf-8")], rel)
            parts = rel.lower().split("/")
            third |= bool(THIRD_PARTY_DIRS & set(parts)) and parts[-1] not in THIRD_PARTY_KEEP
            raw += size
            if inside is not None:
                zips.append({"path": rel, "size": size, "members": inside})
                members.append((spool / digest, inside))
                continue
            if digest not in where or changed:
                where[digest], sizes[digest] = (str(spool / digest) if changed else path), size
            files.append({"path": rel, "sha256": digest, "size": size})
        for made, inside in members:  # what only the archive holds
            with zipfile.ZipFile(made) as z:
                for name, digest, size, *_ in inside:
                    if digest not in where:
                        (spool / digest).write_bytes(z.read(name))
                        where[digest], sizes[digest] = str(spool / digest), size
        first = {f["sha256"]: f["path"] for f in reversed(files)}
        groups, words_, order = {}, [], []
        for digest in where:
            name = PurePosixPath(first.get(digest) or "x.bin")
            end = name.suffix.lower()
            if end in WORDS and sizes[digest] <= WORDS_MOST:  # what a person may have written stays readable on its own
                words_.append(digest)
            else:
                groups.setdefault("stored" if end in STORED else ALIKE.get(end, "rest"), []).append((re.sub(r"\d", "", name.name), str(name), digest))
        for kind, v in sorted(groups.items(), key=lambda g: -sum(sizes[d] for *_, d in g[1])):
            room = 0
            for *_, d in sorted(v):
                if not room or sizes[d] > room:
                    order.append((kind, []))
                    room = PACK_MOST
                order[-1][1].append(d)
                room -= sizes[d]
        with ThreadPoolExecutor(min(8, len(order)) or 1) as pool:
            packs = list(pool.map(lambda n: squeeze(order[n][1], where, spool / f"{n}.pack", order[n][0] == "stored"), range(len(order))))
        gone, texts = {d for _, lost in packs for d in lost}, []
        for d in words_:
            try:
                data = Path(where[d]).read_bytes()
            except OSError:
                data = b""
            if hashlib.sha256(data).hexdigest() == d:
                texts.append((d, data))
            else:
                gone.add(d)
        if gone:  # written again while it was read: the project runs
            left_out += [{"path": f["path"], "reason": "in use: changed while it was read"} for f in files if f["sha256"] in gone]
            left_out += [{"path": x["path"], "reason": "in use: changed while it was read"} for x in zips if any(m[1] in gone for m in x["members"])]
            files, zips = [f for f in files if f["sha256"] not in gone], [x for x in zips if not any(m[1] in gone for m in x["members"])]
        listed = [{"name": f"packs/{n}.{'bin' if order[n][0] == 'stored' else 'xz'}", "size": sum(b[1] for b in kept), "blobs": kept}
                  for n, (kept, _) in enumerate(packs)]
        card = make_card(root, title, summary, len(files) + len(zips), raw, "private_only" if private_only else "share_only" if third else "none")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            z.writestr("card.json", cleaner.text(json.dumps(card, ensure_ascii=False, indent=1).encode("utf-8"), "card.json"))
            user = re.compile(rf"(?<![A-Za-z0-9]){re.escape(Path.home().name)}(?![A-Za-z0-9])", re.I)
            z.writestr("manifest.json", json.dumps({"format": FORMAT, "files": files, "zips": zips, "packs": listed, "left_out": [
                {**x, "path": user.sub("<user>", plain_name(x["path"]))} for x in left_out]}, ensure_ascii=False, separators=(",", ":")))
            if thumb:
                z.writestr("thumb" + thumb.suffix.lower(), without_place(thumb.read_bytes()), zipfile.ZIP_STORED)
            for d, data in texts:
                z.writestr(zipfile.ZipInfo(f"blobs/{d}", (2026, 1, 1, 0, 0, 0)), data, zipfile.ZIP_DEFLATED)
            for n, x in enumerate(listed):
                z.write(spool / f"{n}.pack", x["name"], zipfile.ZIP_STORED)
        os.replace(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)
        shutil.rmtree(spool, ignore_errors=True)
    reasons = {}
    for x in left_out:
        reasons[x["reason"]] = reasons.get(x["reason"], 0) + 1
    return {"hidden": cleaner.hid, "accounts": len(names), "files": len(files) + len(zips), "raw": raw, "size": out.stat().st_size, "left_out": reasons, "sharing": card["third_party"],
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
        if i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise ValueError("a member is compressed in a way that is not used here")
        if not re.fullmatch(r"manifest\.json|card\.json|thumb\.(webp|png|jpg)|blobs/[0-9a-f]{64}|packs/[0-9]{1,2}\.(xz|bin)", i.filename):
            raise ValueError(f"a member that does not belong here: {plain(i.filename)}")
        members[i.filename] = i
    for n, most in (("manifest.json", MAX_JSON), ("card.json", MAX_CARD)):
        if n not in members or members[n].file_size > most:
            raise ValueError(f"{n} is missing or too large")
    manifest, card = json.loads(z.read("manifest.json")), json.loads(z.read("card.json"))
    form = manifest.get("format")
    if type(form) is not int or form not in (1, FORMAT):
        raise ValueError(f"format {plain(form)} is not known here: update SHAPE")

    def good_blob(digest, n) -> bool:
        return bool(SHA.fullmatch(str(digest))) and type(n) is int and 0 <= n <= MAX_FILE
    have = {n[6:]: i.file_size for n, i in members.items() if n.startswith("blobs/")}
    if form == 1:
        manifest["zips"], manifest["packs"] = [], []
    if sorted(n for n in members if n.startswith("packs/")) != sorted(x["name"] for x in manifest["packs"]):
        raise ValueError("content that the list does not name")
    for x in manifest["packs"]:
        for digest, n in x["blobs"]:
            if not good_blob(digest, n) or digest in have:
                raise ValueError(f"bad entry: {plain(digest)}")
            have[digest] = n
        if x["size"] != sum(n for _, n in x["blobs"]) or x["size"] > PACK_MOST + MAX_FILE or members[x["name"]].compress_type != zipfile.ZIP_STORED:
            raise ValueError(f"bad entry: {plain(x['name'])}")
    files, zips, seen, folders, used, total = manifest["files"], manifest["zips"], set(), set(), set(), 0
    if not isinstance(files, list) or not isinstance(zips, list) or len(files) + len(zips) + sum(len(x["members"]) for x in zips) > MAX_FILES:
        raise ValueError("too many files")
    for f in [*files, *zips]:
        if not good_path(f["path"]) or ("members" not in f and not good_blob(f["sha256"], f["size"])):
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
        inside = f.get("members")
        if inside is not None:
            if not low or not f["path"].lower().endswith(".zip") or len({str(m[0]).lower() for m in inside}) != len(inside) or not all(
                    len(m) == 5 and good_path(m[0]) and good_blob(m[1], m[2]) and m[4] in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                    and isinstance(m[3], list) and len(m[3]) == 6 and all(type(v) is int and lo <= v <= hi for v, lo, hi in zip(m[3], (1980, 1, 1, 0, 0, 0), (2107, 12, 31, 23, 59, 59)))
                    for m in inside):
                raise ValueError(f"bad entry: {plain(f['path'])}")
        for digest, n in [(f["sha256"], f["size"])] if inside is None else [(m[1], m[2]) for m in inside]:
            if have.get(digest) != n:
                raise ValueError(f"missing, or its size does not match: {plain(f['path'])}")
            used.add(digest)
            total += n
    if seen & folders:
        raise ValueError(f"a file and a folder have the same name: {plain(min(seen & folders))}")
    if set(have) - used:
        raise ValueError("content that the list does not name")
    if total > min(MAX_RAW, 100 * 1024 ** 2 + (50 if form == 1 else 100) * size):
        raise ValueError(f"too large when opened: {total / 1e6:.0f} MB from a file of {size / 1e6:.1f} MB")
    if "project.json" not in seen:
        raise ValueError("no project.json inside")
    return manifest, card


class Pack:
    """The contents of one pack, one behind the other, read piece by piece."""

    def __init__(self, f, squeezed: bool):
        self.f, self.x = f, lzma.LZMADecompressor(lzma.FORMAT_XZ, memlimit=UNSQUEEZE_MEMORY) if squeezed else None

    def read(self, n: int) -> bytes:
        if self.x is None:
            return self.f.read(n)
        while not self.x.eof:
            more = self.f.read(CHUNK) if self.x.needs_input else b""
            if self.x.needs_input and not more:
                raise ValueError("a pack ends too early")
            if got := self.x.decompress(more, n):
                return got
        return b""


def copy_blob(s, digest: str, size: int, out) -> None:
    """Write one content piece by piece and check its size and hash on the way."""
    h, n = hashlib.sha256(), 0
    while n < size and (piece := s.read(min(CHUNK, size - n))):
        n += len(piece)
        h.update(piece)
        if out:
            out.write(piece)
    if n != size or h.hexdigest() != digest:
        raise ValueError(f"content does not match: {digest[:12]}")


def pour(file: Path, manifest: dict, target) -> None:
    """Every content of the file, checked, into the path that target(sha256) names (None: only checked); the packs side by side."""
    def one(digest, size, s):
        p = target(digest)
        if p is None:
            return copy_blob(s, digest, size, None)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "xb") as o:
            copy_blob(s, digest, size, o)

    def many(x):
        with zipfile.ZipFile(file) as z, z.open(x["name"]) as f:
            s = Pack(f, x["name"].endswith(".xz"))
            for digest, size in x["blobs"]:
                one(digest, size, s)
            if s.read(1) or (s.x and s.x.unused_data) or f.read(1):
                raise ValueError("content that the list does not name")

    def few(names):
        with zipfile.ZipFile(file) as z:
            for n in names:
                with z.open(n) as s:
                    one(n[6:], z.getinfo(n).file_size, s)
                    if s.read(1):
                        raise ValueError(f"content does not match: {n[6:18]}")
    with zipfile.ZipFile(file) as z:
        alone = [n for n in z.namelist() if n.startswith("blobs/")]
    with ThreadPoolExecutor(8) as pool:
        jobs = [pool.submit(many, x) for x in manifest["packs"]] + [pool.submit(few, alone[k::8]) for k in range(8)]
        for j in jobs:
            j.result()


def programs(manifest: dict) -> list[str]:
    return [f["path"] for f in manifest["files"] if PurePosixPath(f["path"]).suffix.lower() not in DATA]


def file_sha(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def size_of(manifest: dict) -> int:
    return sum(f["size"] for f in manifest["files"]) + sum(m[2] for x in manifest["zips"] for m in x["members"])


def check(file: Path) -> dict:
    with zipfile.ZipFile(file) as z:
        manifest, card = read_manifest(z, file.stat().st_size)
    pour(file, manifest, lambda _: None)
    return {"title": plain(card.get("title")), "files": len(manifest["files"]) + len(manifest["zips"]), "raw": size_of(manifest),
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
        total, free = size_of(manifest), shutil.disk_usage(dest.parent).free
        if total + 1024 ** 3 > free:
            raise ValueError(f"not enough room: the project needs {total / 1e9:.1f} GB and 1 GB must stay free")
        work = Path(tempfile.mkdtemp(prefix=".opening_", dir=dest.parent))
        try:
            base, first, again = long_path(work), {}, []
            for f in manifest["files"]:
                if acts_alone(f["path"]):
                    continue
                p = os.path.join(base, *f["path"].split("/"))
                if first.setdefault(f["sha256"], p) != p:
                    again.append((f["sha256"], p))
            spare = os.path.join(base, ".members")  # what only an archive holds
            pour(file, manifest, lambda d: first.get(d) or os.path.join(spare, d))
            for d, p in again:
                os.makedirs(os.path.dirname(p), exist_ok=True)
                shutil.copyfile(first[d], p)
            for x in manifest["zips"]:
                p = os.path.join(base, *x["path"].split("/"))
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with zipfile.ZipFile(p, "x", zipfile.ZIP_DEFLATED) as o:
                    for name, d, _, date, method in x["members"]:
                        i = zipfile.ZipInfo(name, tuple(date))
                        i.external_attr = 0o644 << 16
                        i.compress_type = method
                        with open(first.get(d) or os.path.join(spare, d), "rb") as a, o.open(i, "w") as b:
                            shutil.copyfileobj(a, b, CHUNK)
            shutil.rmtree(spare, ignore_errors=True)
            with open(os.path.join(base, RECEIVED), "w", encoding="utf-8") as o:
                json.dump({"file": plain(shown or file.name), "sha256": file_sha(file), "title": plain(card.get("title")), "summary": str(card.get("summary") or "")[:4000],
                           "opened": datetime.now(timezone.utc).isoformat(timespec="seconds"), "programs": programs(manifest),
                           "not_opened": [plain(f["path"]) for f in manifest["files"] if acts_alone(f["path"])]}, o, ensure_ascii=False, indent=1)
            os.rename(work, dest)
        except BaseException:
            shutil.rmtree(long_path(work), ignore_errors=True)
            raise
    return dest


BAD = (ValueError, KeyError, TypeError, AttributeError, zipfile.BadZipFile, zlib.error, lzma.LZMAError, IndexError, RuntimeError, NotImplementedError, EOFError, MemoryError)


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
    p.add_argument("--keep-emails", action="store_true", help="do not hide email addresses")
    p.add_argument("--without-costs", action="store_true", help="leave out what the sessions of the project cost; questions and answers stay")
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
            r = pack(a.project, out, a.title or "", a.summary or "", a.word, a.repo, a.thumb, a.with_third_party, a.private_only, not a.without_costs, not a.keep_emails)
            print(f"{out}\n{r['files']} files, {r['raw'] / 1e6:.1f} MB -> {r['size'] / 1e6:.1f} MB\nleft out: {r['left_out']}\nsharing: {r['sharing']}\nhidden: {r['hidden']}, accounts {r['accounts']}")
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
