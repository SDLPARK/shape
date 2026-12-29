"""A problem report for the developers of SHAPE: the state, logs and records of a project in one zip, with the folders of this
computer, its account name, email addresses and keys hidden. The request of the project goes in only when the person says so."""
from __future__ import annotations

import io
import json
import os
import platform
import re
import zipfile
from datetime import datetime
from pathlib import Path

import bundle as B

MAX_FILE, MAX_ALL = 2 * 1024 ** 2, 40 * 1024 ** 2
PICK = ("project.json", "decisions.jsonl", "autopilot.json", "change_queue.json", "agent.json", "requests.json", "logs/*.log", "logs/*.jsonl",
        "concept/logs/*.json", "concept/logs/*.log", "concept/logs/*_last_message.txt", "modules/*/*/logs/*_run.json",
        "modules/*/*/logs/*.log", "modules/*/*/logs/session.json", "modules/*/*/state.json", "system/*.json", "system/logs/*.log",
        "system/diagnosis/*.json")
REQUEST = ("input/workflow.md", "input/*.md", "input/*.txt")


def mask(data: bytes) -> bytes:
    home = str(Path.home())
    for h in {home, home.replace("\\", "/"), home.replace("\\", "\\\\")}:
        data = data.replace(h.encode("utf-8"), b"<home>")
    data = B.EMAIL.sub(b"<email>", data)
    data = B.KEY.sub(b"<key>", data)
    data = B.SECRET.sub(b"<secret>", data)
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    if len(user) > 2:
        data = re.sub(rb"(?<![A-Za-z0-9])" + re.escape(user.encode("utf-8")) + rb"(?![A-Za-z0-9])", b"<user>", data)
    return data


def make(root: Path, out_dir: Path, request: bool, extra: dict) -> dict:
    picked, size = [], 0
    for pattern in PICK + (REQUEST if request else ()):
        for f in sorted(root.glob(pattern)):
            rel = f.relative_to(root).as_posix()
            if not f.is_file() or rel in (r for r, _ in picked) or "/_old" in rel:
                continue
            data = f.read_bytes()
            if len(data) > MAX_FILE:
                data = b"(only the end of the file)\n" + data[-MAX_FILE:]
            if size + len(data) > MAX_ALL:
                break
            picked.append((rel, mask(data)))
            size += len(data)
    about = {"time": datetime.now().astimezone().isoformat(timespec="seconds"), "project": root.name, "system": platform.platform(),
             "python": platform.python_version(), "request_included": request, **extra}
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"SHAPE_problem_{root.name}_{datetime.now():%Y%m%d_%H%M%S}.zip"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("report.json", mask(json.dumps(about, ensure_ascii=False, indent=1).encode("utf-8")))
        for rel, data in picked:
            z.writestr(f"{root.name}/{rel}", data)
    out.write_bytes(buf.getvalue())
    return {"file": str(out), "files": len(picked) + 1, "size": out.stat().st_size}
