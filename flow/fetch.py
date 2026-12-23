"""Save a PDF from the web into the session's folder, so that the agent can read it as a file."""
from __future__ import annotations

import hashlib
import http.client
import ipaddress
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

MAX_BYTES, TIMEOUT_S, HOPS = 40 * 1024 * 1024, 60, 5
MAX_PAGES, TEXT_S = 400, 90  # the text of at most this many pages, within this time
OUT = Path("work") / "vendor"
DESK, DESK_S = "asked", 240  # the folder is there while the session has no network of its own: the program that runs the session saves the PDF
AGENT = "Mozilla/5.0 (compatible; cadtwin-fetch)"


class Refused(Exception):
    pass


def public(url: str) -> str:
    """The URL when it may be asked: http(s), no user name, the usual port, and every address of its host is public."""
    u = urllib.parse.urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
        raise Refused("only http and https addresses without a user name")
    if u.port not in (None, 80, 443):
        raise Refused(f"port {u.port} is not the usual port of the web")
    try:
        found = {a[4][0] for a in socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80), proto=socket.IPPROTO_TCP)}
    except OSError as e:
        raise Refused(f"the host {u.hostname} is not found ({e})") from None
    for a in found:
        if not ipaddress.ip_address(a.split("%")[0]).is_global:
            raise Refused(f"{u.hostname} is not a public address")
    return url


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # every hop is checked by fetch() before it is followed
        return None


def text_of(pdf: Path) -> dict:
    """Writes the text of the PDF as <name>.txt, page by page; says how many pages it has and how many gave no text."""
    try:
        from pypdf import PdfReader
    except ImportError:
        return {"text": None, "note": "this Python environment has no PDF text reader (pypdf)"}
    try:
        pages = PdfReader(str(pdf)).pages
        blocks, empty, t0 = [], 0, time.monotonic()
        for i, page in enumerate(pages[:MAX_PAGES], 1):
            if time.monotonic() - t0 > TEXT_S:
                break
            try:
                words = (page.extract_text() or "").strip()
            except Exception:  # noqa: BLE001 - one page that cannot be read does not stop the others
                words = ""
            empty += not words
            blocks.append(f"=== page {i} ===\n{words}\n")
    except Exception as e:  # noqa: BLE001 - a PDF the reader cannot open is still saved
        return {"text": None, "note": f"the text could not be taken out ({type(e).__name__})"}
    f = pdf.with_suffix(".txt")
    f.write_text("\n".join(blocks), encoding="utf-8")
    return {"text": f.as_posix(), "pages": len(pages), "pages_in_text": len(blocks), "pages_without_text": empty}


def download(url: str) -> tuple[bytes, str]:
    opener = urllib.request.build_opener(NoRedirect)
    for _ in range(HOPS + 1):
        req = urllib.request.Request(public(url), headers={"User-Agent": AGENT, "Accept": "application/pdf,*/*;q=0.5"})
        try:
            with opener.open(req, timeout=TIMEOUT_S) as r:
                data = r.read(MAX_BYTES + 1)
            break
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
                url = urllib.parse.urljoin(url, e.headers["Location"])
                continue
            raise Refused(f"the server answered {e.code}") from None
        except (OSError, http.client.HTTPException) as e:
            raise Refused(f"no answer ({getattr(e, 'reason', e)})") from None
    else:
        raise Refused(f"more than {HOPS} redirects")
    if len(data) > MAX_BYTES:
        raise Refused(f"the file is larger than {MAX_BYTES // 1024 // 1024} MB")
    if not data.startswith(b"%PDF-"):
        raise Refused("the address does not give a PDF file (a page that is not a PDF is read with the web tools)")
    return data, url


def put(f: Path, data: bytes) -> None:
    new = f.with_name(f"{uuid.uuid4().hex}.new")
    with open(new, "xb") as h:
        h.write(data)
    os.replace(new, f)


def ask(url: str, desk: Path) -> tuple[bytes, str]:
    q = desk / f"{uuid.uuid4().hex}.json"
    said, pdf, t0 = q.with_suffix(".said"), q.with_suffix(".pdf"), time.monotonic()
    put(q, json.dumps({"url": url}).encode("utf-8"))
    while not said.exists():
        if time.monotonic() - t0 > DESK_S:
            q.unlink(missing_ok=True)
            raise Refused(f"no answer in {DESK_S} s")
        time.sleep(0.3)
    got = json.loads(said.read_text(encoding="utf-8"))
    said.unlink()
    if got.get("error"):
        raise Refused(got["error"])
    data = pdf.read_bytes()
    pdf.unlink()
    return data, got["from"]


def serve(work: Path) -> None:
    """Answers what a session without a network asks for (`ask`), under the same rules: a public address, a PDF, the size."""
    desk = work / OUT / DESK
    if not desk.is_dir() or not desk.resolve().is_relative_to(work.resolve()):
        return
    for q in desk.glob("*.json"):
        try:
            data, source = download(str(json.loads(q.read_text(encoding="utf-8"))["url"]))
            put(q.with_suffix(".pdf"), data)
            got = {"from": source}
        except (Refused, OSError, ValueError, KeyError, TypeError) as e:
            got = {"error": str(e)}
        q.unlink(missing_ok=True)
        put(q.with_suffix(".said"), json.dumps(got).encode("utf-8"))


def fetch(url: str, name: str | None = None, out: Path = OUT) -> dict:
    asked = url
    data, url = ask(url, out / DESK) if (out / DESK).is_dir() else download(url)
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", name or Path(urllib.parse.urlsplit(url).path).stem or "file").strip("._")[:80] or "file"
    stem = stem[:-4] if stem.lower().endswith(".pdf") else stem
    out.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(data).hexdigest()
    f = out / f"{stem}.pdf"
    if f.exists() and hashlib.sha256(f.read_bytes()).hexdigest() != digest:
        f = out / f"{stem}_{digest[:8]}.pdf"
    f.write_bytes(data)
    row = {"file": f.as_posix(), "url": asked, "from": url, "bytes": len(data), "sha256": digest, "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
           **text_of(f)}
    log = out / "fetched.json"
    try:
        rows = json.loads(log.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        rows = []
    log.write_text(json.dumps([*rows, row], indent=1), encoding="utf-8")
    return row


def main(argv: list[str]) -> int:
    if not 1 <= len(argv) <= 2:
        print(json.dumps({"ok": False, "error": "usage: fetch.py <url> [name]"}))
        return 2
    try:
        row = fetch(argv[0], argv[1] if len(argv) > 1 else None)
    except Refused as e:
        print(json.dumps({"ok": False, "error": str(e)}))
        return 1
    print(json.dumps({"ok": True, **{k: v for k, v in row.items() if k not in ("url", "from", "time")},
                      "next": "read the text file (search it for what you need; one block per page). A page without text is a picture: "
                              "what stands only there you have not read." if row.get("text") else
                              "the PDF is saved, but its text could not be taken out: what it says you have not read."}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
