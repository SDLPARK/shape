"""The maker's CAD file itself, so that a person gets it with one click. SHAPE reads the maker's page once, as any visitor without a
login sees it, finds the link of the file for the product and asks for its first bytes to see that a STEP file or a ZIP answers. It
saves no file. What robots.txt closes, a login, terms to accept or a refusal end the search: the person then gets the page, at the
place where it speaks of CAD."""
from __future__ import annotations

import re
import sys
import time
import urllib.error
import urllib.request
import urllib.robotparser
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote, urldefrag, urljoin, urlsplit

import cadpage as CADPAGE

GET = None  # a test puts its own here
PAGE_BYTES, TIMEOUT_S, PAUSE_S = 3_000_000, 20, 0.5
HALF = 0.5  # a file or a page is for the product when it carries at least so much of its part number
PAGES, FILES, AT_ONCE = 3, 4, 4  # pages read and files asked for by their first bytes, for one product; sites side by side
REFUSED = 2  # a site that refuses or gives no answer so many times in a row is left alone
NAME = re.compile(r"\.(stp|step|stpz|zip)(?![a-z0-9])", re.I)
SAYS = re.compile(r"(?<![a-z0-9])(step|stp|3-?d|cad)(?![a-z0-9])", re.I)
MORE = re.compile(r"(?<![a-z0-9])(cad|3-?d|step|downloads?|resources|drawings?)(?![a-z0-9])", re.I)
SHUT = re.compile(r"log-?in|sign-?in|sign-?up|register|account", re.I)
OTHER = re.compile(r"\.(pdf|png|jpe?g|gif|svg|webp|css|js|xml|json|dwg|dxf|exe|docx?|xlsx?)$|^(mailto|tel|javascript):", re.I)


class Links(HTMLParser):
    """The links of a page with their words: their own, and those between the link before and this one."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows, self.words, self.title, self.on, self.off = [], [], "", None, 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.off += tag in ("script", "style")
        self.on = "title" if tag == "title" else self.on
        if tag in ("a", "button"):
            links = [a.get("href") if tag == "a" else None, *(v for k, v in attrs if k.startswith("data-") and v and NAME.search(unquote(v)) and "/" in v)]
            self.rows.append({"to": next((x for x in links if x), None), "own": " ".join(a.get(k) or "" for k in ("title", "aria-label", "download")),
                              "near": " ".join(" ".join(self.words).split())[-160:], "text": "", "bits": []})
            self.words, self.on = [], tag

    def handle_endtag(self, tag):
        self.off -= tag in ("script", "style") and self.off > 0
        self.on = None if tag == self.on else self.on

    def handle_data(self, data):
        if self.off:
            return
        if self.on == "title":
            self.title += data
        elif self.on:
            self.rows[-1]["text"] = " ".join((self.rows[-1]["text"] + " " + data).split())[:200]
            self.rows[-1]["bits"].append(" ".join(data.split()))
        else:
            self.words.append(data)


def fit(number: str, text: str) -> float:
    """How much of a part number a text carries, 0 to 1: its longest run of pieces ("N 84.3 DC-B" in "N84.3_MI.step" is n843, 0.57)."""
    t, most = re.findall(r"[a-z]+|[0-9]+", str(number).lower()), 0
    for i in range(len(t)):
        for j in range(i + 1, len(t) + 1):
            x = "".join(t[i:j])
            if len(x) > max(most, 3) and re.search(r"\d", x) and re.search(
                    r"(?<![a-z0-9])" + "[^a-z0-9]*".join(t[i:j]) + r"(?![0-9])" * x[-1].isdigit(), text.lower()):
                most = len(x)
    return most / max(len("".join(t)), 1)


def ask(url: str, part: str | None = None, most: int = PAGE_BYTES) -> tuple[int, str, bytes]:
    """(status, address after the redirects, first bytes) of a public address; `part` is a Range."""
    flow = str(CADPAGE.UI.parent / "flow")
    if flow not in sys.path:
        sys.path.append(flow)
    import fetch as F
    opener = urllib.request.build_opener(F.NoRedirect)
    for _ in range(F.HOPS + 1):
        try:
            head = {"User-Agent": F.AGENT, "Accept": "text/html,*/*;q=0.5", "Accept-Language": "en", **({"Range": part} if part else {})}
            with opener.open(urllib.request.Request(quote(F.public(url), safe="%/:=&?~#+!$,;'@()*[]|"), headers=head), timeout=TIMEOUT_S) as r:
                return r.status, url, r.read(most)
        except urllib.error.HTTPError as e:
            if e.code not in (301, 302, 303, 307, 308) or not e.headers.get("Location"):
                return e.code, url, b""
            url = urljoin(url, e.headers["Location"])
        except Exception:  # noqa: BLE001 - no answer, no public address, a broken one: the person tries the page themselves
            return 0, url, b""
    return 0, url, b""


class Site:
    """The requests to one site: as robots.txt allows, one after the other."""

    def __init__(self, get=None):
        self.get, self.rules, self.no = get or GET or ask, {}, 0

    def __call__(self, url: str, *a) -> tuple[int, str, bytes]:
        u = urlsplit(url)
        if closed(url) or self.no >= REFUSED:
            return 0, url, b""
        if u.netloc not in self.rules:
            code, _, text = self.get(f"{u.scheme}://{u.netloc}/robots.txt")
            rp = self.rules[u.netloc] = urllib.robotparser.RobotFileParser()
            rp.parse(text.decode("utf-8", "replace").splitlines() if code == 200 else [] if 400 <= code < 500 else ["User-agent: *", "Disallow: /"])
        if not self.rules[u.netloc].can_fetch("cadtwin-fetch", url):
            return 0, url, b""
        if self.get is ask:
            time.sleep(PAUSE_S)
        got = self.get(url, *a)
        self.no = self.no + 1 if got[0] in (0, 401, 403, 429) else 0
        return got


def told(words: str) -> int:
    """How clearly the words of a link or a button say that the CAD file is behind it."""
    w, cad = words.lower(), re.search(r"\bcad\b", words, re.I)
    file = re.search(r"\b(downloads?|data|files?|models?|drawings?|outline)\b", w)
    if len(words) > 60 or not (cad or re.search(r"\b(3-?d|step|stp)\b", w)) or re.search(r"print|step[- ]by|stepp|servo|library", w):
        return 0
    return 3 if cad and file else 2 if file or w.strip(" .") in ("step", "stp", "3d cad", "cad", "cad/3d", "3d/cad") else 0


def named(url: str, words: str, number: str) -> str:
    """What to call a file: its name in the address when it is a name of the product, else the words of its link."""
    name, words = unquote(urlsplit(url).path).rsplit("/", 1)[-1], " ".join(words.split())[:80]
    return name if not words or NAME.search(name) and fit(number, name) else words


def front(url: str) -> bool:
    """The front page of a site, where nothing says which product is meant."""
    u = urlsplit(url)
    return u.path.strip("/").lower() in ("", "index.html", "index.php", "en", "home") and not u.query and not u.fragment


def closed(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    return any(host == x or host.endswith("." + x) for x in CADPAGE.CLOSED)


def kind(site: Site, url: str) -> tuple[str | None, str]:
    """What an address gives, by its first bytes ("step", "zip" with a STEP file in it as far as its list of names tells, "page"), and where it led."""
    code, at, head = site(url, "bytes=0-2047", 2048)
    if code not in (200, 206) or SHUT.search(urlsplit(at).path):
        return None, at
    if b"ISO-10303-21" in head[:512]:
        return "step", at
    if head.startswith(b"PK\x03\x04"):
        code, _, tail = site(url, "bytes=-65536", 65536)
        return ("zip" if code != 206 or re.search(rb"\.(stp|step)", tail, re.I) else None), at
    return ("page" if re.search(rb"<(!doctype|html|head|body)", head, re.I) else None), at


def find(site: Site, url: str, number: str) -> dict:
    """{"state": "file" (its address in `file`), "portal" (the page leads to the maker's catalogue on 3Dfindit or PARTcommunity, in `file`), "page" (`url`
    is the page, at its words on CAD), "far" (the page does not name the product), "gone" (no such page, or the front page of the site) or "closed"
    (SHAPE is not let in), "name": what the file is called, "exact": False when only a part of the number led to it, "press": the words of
    the link or button on the page}."""
    plain, out = urldefrag(url)[0], {"state": "closed", "url": url, "file": None, "name": None, "exact": False, "press": None}
    if NAME.search(unquote(plain)) and (got := kind(site, plain))[0] in ("step", "zip"):
        return {**out, "state": "file", "file": plain, "name": named(plain, "", number), "exact": fit(number, unquote(plain)) >= 0.9}
    if front(url):
        return {**out, "state": "gone"}
    todo, seen, probed, portal = [plain], set(), 0, None
    for depth, page in enumerate(todo):
        if depth >= PAGES or page in seen:
            continue
        seen.add(page)
        code, at, text = site(page)
        if depth == 0 and (code in (404, 410) or code == 200 and front(at)):
            return {**out, "state": "gone"}
        if code != 200 or b"<" not in text[:4000]:
            continue
        p = Links()
        p.feed(text.decode("utf-8", "replace"))
        about, rows = fit(number, unquote(at) + " " + p.title), []
        for r in p.rows:
            to = urldefrag(urljoin(at, unescape(r["to"]).strip()))[0] if r["to"] else ""
            words = " ".join((r["text"], r["own"]))
            is_file, said = bool(NAME.search(unquote(to))), bool(SAYS.search(words + " " + unquote(to).replace("_", " ")))
            if to.startswith("http") and not SHUT.search(to) and not OTHER.search(urlsplit(to).path):
                rows.append({"to": to, "words": words, "file": is_file and (said or not re.search(r"\.zip", to, re.I) or bool(SAYS.search(r["near"]))), "said": said,
                             "fit": max(fit(number, unquote(to) + " " + words), fit(number, r["near"]) * 0.9)})
        if depth == 0:
            out["state"] = "page" if fit(number, unquote(at) + " " + re.sub(r"<[^>]*>", " ", text.decode("utf-8", "replace"))) >= HALF else "far"
            bits = [b for r in p.rows for b in r["bits"] if told(b) and (fit(number, b) or not re.search(r"\d", re.sub(r"[23]-?d\b", "", b.lower())))]
            out["press"] = max(bits, key=told) if bits else None
        files = list({r["to"]: r for r in sorted((r for r in rows if r["file"]), key=lambda r: r["fit"])}.values())[::-1]
        mine = [r for r in files if r["fit"] >= HALF] or (files if about >= HALF and len(files) <= 3 else [])
        mine.sort(key=lambda r: (-r["fit"], not re.search(r"step|stp", r["to"] + r["words"], re.I)))
        links = [r for r in rows if not r["file"] and not closed(r["to"])]
        for r in mine + [r for r in links if r["said"] and (r["fit"] >= HALF or about >= HALF) and not NAME.search(unquote(r["to"]))]:
            if probed >= FILES:
                break
            probed += 1
            what, _ = kind(site, r["to"])
            if what in ("step", "zip"):
                return {**out, "state": "file", "file": r["to"], "name": named(r["to"], r["words"], number), "exact": max(r["fit"], about if len(files) == 1 else 0) >= 0.9}
        portal = portal or next((r["to"] for r in rows if closed(r["to"]) and (r["fit"] >= HALF or about >= HALF and r["said"])), None)
        host = ".".join((urlsplit(at).hostname or "").split(".")[-2:])
        todo += [r["to"] for r in sorted(links, key=lambda r: -r["fit"]) if (urlsplit(r["to"]).hostname or "").endswith(host) and MORE.search(r["words"] + " " + urlsplit(r["to"]).path)
                 and (r["fit"] >= HALF or about >= HALF and r["said"])][:2]
    if portal:
        return {**out, "state": "portal", "file": portal}
    if out["state"] in ("page", "far") and out["press"]:
        out["url"] = plain + "#:~:text=" + quote(out["press"], safe="")
    return out


def look(rows: list, done, get=None) -> None:
    """find() for the products {"id", "url", "number"}, a few sites side by side; done(id, what was found) after each."""
    sites = {}
    for r in rows:
        sites.setdefault(urlsplit(r["url"]).hostname, []).append(r)

    def one(mine):
        site = Site(get)
        for r in mine:
            done(r["id"], find(site, r["url"], r["number"]))
    with ThreadPoolExecutor(AT_ONCE) as pool:
        list(pool.map(one, sites.values()))
