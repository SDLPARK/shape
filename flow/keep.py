"""What was worked out once is taken again when nothing it came from has changed: one file per result under .runtime/kept, named by the hash of
its inputs and of the code that made it. SHAPE_KEPT=off works everything out anew."""
import hashlib
import json
import os
import pickle
import time
from pathlib import Path

NEVER = object()  # an input that cannot be told apart from another: nothing is kept
HOME = Path(__file__).resolve().parents[1] / ".runtime" / "kept" if Path(__file__).resolve().parent.name == "flow" else \
    Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache") / "shape" / "kept"  # a copy of this file lies beside the tools of an agent
ROOM = 2 * 1024 ** 3
try:
    import live as LIVE  # the viewer is told how many arm motions are planned; beside an agent's tools there is no viewer
except ImportError:
    LIVE = None
_ASKED, _DONE = set(), set()


def tally(name: str, key: str, done: bool) -> None:
    """Counts the arm motions this process looks for and has (kept or planned now), for the viewer."""
    if name != "motion" or LIVE is None:
        return
    _ASKED.add(key)
    if done:
        _DONE.add(key)
    LIVE.note(done=len(_DONE), total=len(_ASKED), **({} if LIVE.told("unit") else {"unit": "arm motions"}))


def mark(*things) -> str:
    """The hash of files (their content), arrays and plain values."""
    h = hashlib.sha256()
    for x in things:
        if isinstance(x, Path):
            h.update(b"file" + hashlib.sha256(x.read_bytes()).digest() if x.is_file() else b"none")
        elif hasattr(x, "tobytes"):
            h.update(f"array{x.shape}{x.dtype}".encode() + x.tobytes())
        else:
            h.update(b"json" + json.dumps(x, sort_keys=True, default=lambda v: v.tolist() if hasattr(v, "tolist") else repr(v)).encode("utf-8"))
        h.update(b"|")
    return h.hexdigest()


def off() -> bool:
    return os.environ.get("SHAPE_KEPT", "on").lower() == "off"


def find(name: str, key: str):
    """(True, what is kept under this name) or (False, None)."""
    f = HOME / f"{name}_{key}.pickle"
    try:
        with open(f, "rb") as s:
            got = pickle.load(s)
        os.utime(f)
        tally(name, key, True)
        return True, got
    except (OSError, EOFError, pickle.UnpicklingError, AttributeError, ImportError, IndexError):
        tally(name, key, False)
        return False, None


def store(name: str, key: str, got) -> None:
    tally(name, key, True)
    f = HOME / f"{name}_{key}.pickle"
    try:
        HOME.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(f".{os.getpid()}.tmp")
        with open(tmp, "wb") as s:
            pickle.dump(got, s, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, f)
        sweep()
    except (OSError, pickle.PicklingError, TypeError):
        pass


def kept(name: str, code: tuple, on: tuple, make, good=lambda got: True):
    """make(), or what it gave when `on` and the files `code` were the same; only what is good is kept."""
    if off() or any(x is NEVER or (isinstance(x, Path) and not x.is_file()) for x in on):
        return make()
    key = mark(*code, *on)
    there, got = find(name, key)
    if not there:
        got = make()
        if good(got):
            store(name, key, got)
    return got


def sweep() -> None:
    """Now and then: the oldest go when they take more than ROOM."""
    last = HOME / ".swept"
    if last.is_file() and time.time() - last.stat().st_mtime < 3600:
        return
    last.write_text("", encoding="utf-8")
    rows = sorted(((x.stat().st_mtime, x.stat().st_size, x) for x in HOME.glob("*.pickle")), reverse=True)
    total = 0
    for _, size, x in rows:
        total += size
        if total > ROOM:
            x.unlink(missing_ok=True)
