r"""Frames of a video the person gives (run.py new --video FILE, <project> input --video FILE). With ffmpeg (`ffmpeg` in
paths.json, else the one on PATH) the video is sampled into numbered frames and contact sheets under <project>/input/video/,
so that an agent session reads them with its image tool; without ffmpeg the video is kept and frames.json says so. The
sampling is fixed (one frame every `every_s`, chosen so that at most MAX_FRAMES come out of the whole video; width WIDTH;
JPEG quality QUALITY), so the same video gives the same frames.

    python video.py <video> <out folder> [--every S]

input/video/frames.json (`cadtwin.video.v1`): {video, sha256, bytes, time, ffmpeg, duration_s, every_s, width,
 frames: [{file: "frames/f_0001.jpg", t_s: 0.0}], sheets: [{file: "sheet_01.jpg", from_s, to_s, frames: [t_s, ...]}], note}
Paths in it are relative to the folder it lies in.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths as PATHS  # noqa: E402

SCHEMA = "cadtwin.video.v1"
WIDTH, QUALITY, MAX_FRAMES = 640, 4, 120
COLS, ROWS, TILE_W = 4, 3, 480
VIDEO_EXT = (".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v")
NO_FFMPEG = ("ffmpeg was not found: the video is kept, no frames were taken. Put ffmpeg on PATH or name it as `ffmpeg` in "
             "flow/paths.json, then run `<project> input --video <file>` again.")


def ffmpeg() -> Path | None:
    return PATHS.CFG.get("ffmpeg")


def run(cmd: list, timeout: int = 1800) -> subprocess.CompletedProcess:
    return subprocess.run([str(x) for x in cmd], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          stdin=subprocess.DEVNULL, timeout=timeout)


def duration(video: Path) -> float | None:
    try:
        r = run([ffmpeg(), "-hide_banner", "-i", video], timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr or "")
    return round(int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)), 3) if m else None


def frame_at(video: Path, t_s: float, out: Path, width: int = WIDTH) -> bool:
    if not ffmpeg():
        return False
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        run([ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{max(0.0, t_s):.3f}", "-i", video, "-frames:v", "1",
             "-vf", f"scale={width}:-2", "-q:v", str(QUALITY), out], timeout=300)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return out.is_file() and out.stat().st_size > 0


def sheet(rows: list[list[tuple[Path, str]]], out: Path, tile_w: int = TILE_W) -> bool:
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return False
    tiles = [(f, label) for row in rows for f, label in row if f and Path(f).is_file()]
    if not tiles:
        return False
    with Image.open(tiles[0][0]) as im:
        tile_h = max(1, round(tile_w * im.height / im.width))
    cols = max(len(r) for r in rows)
    page = Image.new("RGB", (cols * tile_w, len(rows) * tile_h), "black")
    for j, row in enumerate(rows):
        for i, (f, label) in enumerate(row):
            if not f or not Path(f).is_file():
                continue
            with Image.open(f) as im:
                tile = im.convert("RGB").resize((tile_w, tile_h))
            d = ImageDraw.Draw(tile)
            d.rectangle([0, 0, 9 + 7 * len(label), 18], fill="black")
            d.text((4, 3), label, fill="yellow")
            page.paste(tile, (i * tile_w, j * tile_h))
    out.parent.mkdir(parents=True, exist_ok=True)
    page.save(out, quality=82)
    return True


def frames(video: Path, out: Path, every_s: float | None = None, max_frames: int = MAX_FRAMES, width: int = WIDTH) -> dict:
    video, out = Path(video), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(out / "frames", ignore_errors=True)
    for old in out.glob("sheet_*.jpg"):
        old.unlink()
    doc = {"schema": SCHEMA, "video": video.name, "sha256": hashlib.sha256(video.read_bytes()).hexdigest(), "bytes": video.stat().st_size,
           "time": datetime.now().astimezone().isoformat(timespec="seconds"), "ffmpeg": str(ffmpeg()) if ffmpeg() else None,
           "duration_s": None, "every_s": None, "width": width, "frames": [], "sheets": [], "note": None}

    def done(note=None):
        doc["note"] = note
        (out / "frames.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
        return doc
    if not ffmpeg():
        return done(NO_FFMPEG)
    doc["duration_s"] = dur = duration(video)
    step = float(every_s) if every_s else (max(1.0, math.ceil(dur / max_frames)) if dur else 1.0)
    doc["every_s"] = step
    fd = out / "frames"
    fd.mkdir()
    try:
        r = run([ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-i", video, "-vf", f"fps=1/{step:g},scale={width}:-2",
                 "-q:v", str(QUALITY), "-frames:v", str(max_frames), fd / "f_%04d.jpg"])
        err = (r.stderr or "").strip()[-300:] if r.returncode else ""
    except (OSError, subprocess.TimeoutExpired) as e:
        err = f"{type(e).__name__}: {e}"
    files = sorted(fd.glob("f_*.jpg"))
    if not files:
        return done(f"ffmpeg took no frame out of the video ({err or 'no output'})")
    doc["frames"] = [{"file": f"frames/{f.name}", "t_s": round(k * step, 3)} for k, f in enumerate(files)]
    per = COLS * ROWS
    for n, k in enumerate(range(0, len(files), per), start=1):
        chunk = doc["frames"][k:k + per]
        tiles = [(fd / Path(x["file"]).name, f"{x['t_s']:g} s") for x in chunk]
        if sheet([tiles[i:i + COLS] for i in range(0, len(tiles), COLS)], out / f"sheet_{n:02d}.jpg"):
            doc["sheets"].append({"file": f"sheet_{n:02d}.jpg", "from_s": chunk[0]["t_s"], "to_s": chunk[-1]["t_s"], "frames": [x["t_s"] for x in chunk]})
    return done(None if doc["sheets"] else "Pillow is not installed: frames only, no contact sheets" + (f"; {err}" if err else ""))


def read(folder: Path) -> dict | None:
    try:
        return json.loads((Path(folder) / "frames.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    every = float(argv[argv.index("--every") + 1]) if "--every" in argv else None
    doc = frames(Path(argv[0]), Path(argv[1]), every)
    print(f"{len(doc['frames'])} frames, {len(doc['sheets'])} sheets" + (f"; {doc['note']}" if doc["note"] else "") + f"  ({Path(argv[1]) / 'frames.json'})")
    return 0 if doc["frames"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
