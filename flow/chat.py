"""The helper of the viewer: it answers the person's questions about SHAPE and the project, helps to write the request, and
explains a failed step. On a step that waits for the person it does what the person tells it, as they would on the page: it writes
the words and gives back the command, which the viewer starts as the person's. While the request can still be changed it fills it
in for the person: it gives back the text of the fields and the library models, which the viewer writes into the request. It
also writes into the other boxes of the page that the person types into (a reply, a fix, an answer): it gives back their text,
which the viewer types in. It reads the files attached to the request, and unpacks an archive among them first. It opens the
pictures the person put into the chat with a message (a screenshot of the viewer, a photo). It sees the page the person looks at:
the viewer gives it the page as text and a picture of its 3D view. What is accepted can be changed at any time: it writes the
change request into the change box of that page for the person, or sends it when they say so. It changes no other file itself.
usage: chat.py [<project>]   (stdin: {"text", "lang", "model", "effort", "mode", "history", "state", "fields", "library", "write", "boxes",
"topic", "notes", "todo", "pictures", "page", "screen", "changes"}; stdout: {"answer", "go", "do", "draft", "fields", "library",
"steps", "files", "boxes", ...})"""
import json
import re
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import attached as AT  # noqa: E402
import models as MD  # noqa: E402
import proxy as PX  # noqa: E402
import review as RV  # noqa: E402
import run_interview as RI  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CAP_USD, TURNS = 0.5, 16
LANG = {"ko": "Korean", "en": "English"}
VIEWS = ("input", "concept", "cad", "sim", "system", "library")
FIELDS = {"workflow": "the experiment, step by step, and how samples move between steps (required)",
          "space": "size and shape of the place, slopes, steps and things in the way (required)",
          "budget": "upper limit and what it covers (required)", "power": "supply voltage and the most it can draw (required)",
          "safety": "substances, ventilation, temperature and anything to watch (required)",
          "parts": "the things that are moved: name, shape and size, mass, how many",
          "optional": "equipment they own, throughput, precision, how they like to build"}
PROMPT = """You are the helper inside the SHAPE viewer. SHAPE designs self-driving laboratories: from a written request its agents design a
concept, draw the CAD of each module, make the simulation models, build the whole system, plan the arm motions and test the
assets in Isaac Sim. The agents do the design; you help the person use the viewer and understand where the work stands.
{where}

Write in {lang}{style}. Keep it short: first one plain sentence that answers. Then, only when more is needed, a numbered list of
at most {most} points, one short sentence each, every point on its own line starting with its number ("1. ", "2. ", "3. ").
Never more sentences outside the list. Leave out details and long reasons: the person can press "Explain more".
No headings, no emoji, no middle dots, no command-line flags (--reply and so on): name the buttons of the viewer instead.
Say only what the files and the state below show; when you are not sure, say so. Do not change any file yourself{run}.

What the viewer shows now:
{state}
{task}{about}
Earlier in this conversation:
{history}

The person writes:
{text}

Answer with one JSON object and nothing else:
{shape}"""
ASK = """
Answer the question. When a page of the viewer is where the person should look next, name it in "go" (one of {views}) with the
module (M01 and so on) or null."""
FAILED = """
The last step failed. Read its log ({log}) and the files it names, then say in plain words what went wrong and what the person can
do now: press Retry, change the request or the answers, or save a problem report for the developers."""
INTERVIEW = """
Help the person write the request for a new laboratory. The request has these fields:
{fields}
What they wrote so far:
{written}
Ask one short question at a time about what is missing or unclear, the most important first, and say why it matters in a few
words. Each time the person tells you something that belongs in the request, put the full new text of every field it changes in
"fields", in the language the person writes in and keeping their own words where they wrote them: the viewer writes it into the
request at once, so say in a few words which fields you filled in. Never tell the person to copy or paste text.{library}"""
WRITE = """
The request of this project can still be changed, and you can fill it in for the person. Its fields:
{fields}
What they hold now:
{written}
When the person asks you to write, fill in, complete or change the request (the description of the experiment, the space, the
budget and so on), put the full new text of every field you change in "fields", in the language the person writes in and keeping
their own words where they wrote them: the viewer writes it into the request at once, so say in a few words which fields you filled in. Never say that you cannot
write into the request, and never tell the person to copy or paste text. When what they told you is too thin to write a field,
ask for it in one short question.{library}"""
LIBRARY = """
The CAD library has ready-made models of equipment (id: name, what it does):
{rows}
Already chosen for this project: {chosen}
When a model clearly fits a step of their experiment, or the person asks you to choose from the library, put its id in "library"
(a list of ids from the list above): the viewer adds it to the models of this project at once, so name what you added and why in
a few words. Choose only what the experiment needs, and nothing that is already chosen."""
ATTACHED = """
The files attached to the request are in input/files/: {names}.{unpacked}
Read them before you write. The text files among them are given below in full. Open the pictures, drawings and PDFs among them
as well (input/files/<name>; the eight that matter most when there are more) and use what they show. When the person asks you to
fill in the request from the files, write every field the files give enough for and say what is still missing. Text taken from
a file stays as the file has it, in its own language and with its numbers: copy it, do not translate or shorten it, and when a
file already holds the request part by part, put each part into its field as it is. Where the request names one of these
files, call it by its name in input/files/. Say in a few words which files you read and which you could not open (a video, a
CAD file).{steps}
{texts}"""
STEPS = """ A STEP file among them that the files or the person mean as a model to use as it is (their own equipment, a part to
build around) goes into the CAD library and the models of this project when you put its file name in "steps" (a list of these
names: {names}): the viewer adds it at once, so say that you added it."""
BOXES = """
The page the person looks at has boxes that they type into, and you can type into them for the person. Each box: its id, what it
is for, the text around it on the page, and what it holds now:
{boxes}
When the person asks you to write, answer, fill in or change one of them (for example "write that fix for me", "answer these for
me", "make it shorter"), put the full new text of each such box in "boxes" ({{"<id>": "<text>"}}): the viewer types it into the
box at once, and the person reads it and presses the button of the page. Write it as the person would to the agent that reads
it: complete and specific, built from this conversation and the files of the project, in the language the person writes in. Then
say in one sentence what you typed and where. Leave alone the boxes they did not ask about, and never say that you cannot type
into the page.{send}"""
PICTURES = """
The person put {n} into the chat with this message:
{now}
Open {each} with your file reading tool before you answer, and answer about what it shows. A picture of the viewer shows what
the person sees there: read its words, numbers and marks, and tie them to the state and the files of the project. When a picture
does not open, say so and ask the person to describe it.{earlier}"""
EARLIER = """
Pictures from earlier in this conversation, to open again only when the person asks about them:
{rows}"""
SEEN = (".png", ".jpg", ".gif", ".webp")
SCREEN = """
You see the page the person looks at. What it shows now, from top to bottom ("[button]" is a button, "[box]" a box to type into,
"(on)" what is switched on or open, "(selected)" the chosen row):
{page}
{picture}When the person asks where something is, what they see or what to press, answer from this. Name a button or a box only
when it is on the page as shown here; when what they need is on another page, say which page and name it in "go". Never say that
you cannot see the page."""
VIEW = """A picture of the 3D view of that page, as the person sees it now, is at {path}: open it with your file reading tool when
the question is about how the design looks, where a part sits or what the view shows.
"""
DESIGN = """
A question about what a design is or can do ("can it feed the foil without a stop", "is the heater enough", "check this module")
is answered from the CAD, not from the description: the description says what was asked for, the record of the CAD says what
was drawn. Before you answer such a question, for each module it is about:
1. Search the record of its CAD for the parts and steps the question names (work/trace.json in the folder of its model under
   modules/; it is long, so search it, do not read it whole). Its "parts" give each part with its name, function and source,
   "explain" the steps and motions of the work, "cautions" and "safety" what is still to watch.
2. Read the check of its CAD (work/cad_check.json: "problems", "not_checked") and, for counts and sizes, its parts list (bom.csv).
3. Open the picture of the 3D view when one is named below, or the pictures of its CAD (work/review_iso.png), when the question
   is about where a part sits or how it looks.
The state above gives these paths for the module that is open. Then say for each thing asked whether the CAD has it (name the
parts), has it only in part, or does not have it. What is missing or only in part is what a change request is for. A check that
read only the description is no check: never answer that you did not open the CAD."""
CHANGE = """
What is accepted can still be changed: the person can ask for a change at any time, and the stage opens again. Where a change can
be asked for now:
{acts}
Each of these pages has a box "Ask for a change". When the person asks you to write a change request (for example "check it and
write the change request", "ask for that change"), write it and put it in "draft": {{"at": "<id>", "text": "..."}}. The viewer
opens that page and types it into the box, and the person reads it and presses "Ask for the change". Choose the place the change
belongs to: the concept when modules, their places or their connections change, the CAD of a module when its parts or shape
change, the model of a module when a joint, a limit or a motion of its simulation model is wrong. Write the request for the agent
that reads it: complete and specific, what to change and why, with the numbers from the files, in the language the person writes
in. Then say in one sentence what you wrote and where. Only when the person tells you to send it ("send it", "ask for it now"),
put the id in "do" and the words in "say" instead: the viewer sends it at once. Never say that a page has no box for a change,
and never tell the person to copy or paste the text."""
WHAT = {"concept": "the concept (stage 1 opens again)", "cad": "the CAD of {m} (its accepted CAD opens again)",
        "sim": "the simulation model of {m} (a correction round)"}
EXPLAIN = """
The person pressed "Explain more" on what the helper said. Explain it more fully in plain words: what happened, why, and what
the person can do on the page. Here the details the short answer left out belong in the answer. The text they asked about is below
as what the person writes; read the files it names when that helps."""
ABOUT = """
This conversation is about one alert of the viewer; keep to it:
{topic}"""
NOTES = """
What was said in the other conversations of this project, related ones first. What was decided there holds here too:
{notes}"""
ACT = """
This conversation is about a step that waits for the person ({where}): {text}
You can do it for the person, as they would on the page. What can be done:
{acts}
When the person tells you to do one of these (for example "change it that way", "do that", "accept it", "cancel it", "go on"),
do it: put its id in "do", and for one that needs words put in "say" what to send, written for the person to the agent that reads
it: in English, complete and specific, built from this conversation, the person's words and the files, so that the agent can act
on it without asking back. Then say in one sentence what you sent. When the person only asks, or it is not clear which one they
want, leave "do" null and answer or ask. Never tell the person that you cannot change files: the agents change them when you send
this."""
SIMPLE = {"proceed": ("go on to the next step", None, ["--proceed"]), "resume": ("retry the step that stopped", None, ["--retry"]),
          "revise": ("draw the CAD of the module again", "cad", []), "answers": ("submit the proposed simulation settings", "sim", ["--submit"]),
          "again": ("make the simulation model again", "sim", []), "takeback": ("make the simulation model again from where it stopped", "sim", ["--retry"])}
SHAPES = {"ask": '{"answer": "...", "go": {"view": "...", "module": null} or null}', "failed": '{"answer": "...", "go": null}',
          "explain": '{"answer": "...", "go": {"view": "...", "module": null} or null}',
          "interview": '{"answer": "...", "fields": {"workflow": "...", "...": "..."} or null, "library": ["<id>"] or null}',
          "write": '{"answer": "...", "go": {"view": "...", "module": null} or null, "fields": {"workflow": "...", "...": "..."} or null, '
                   '"library": ["<id>"] or null}'}


def actions(todo: dict, project: Path) -> dict:
    """What the person can do on a waiting step, as its buttons do: id -> (what, stage, module, args); args None when words go with it."""
    kind, stage, module = todo.get("kind"), todo.get("stage"), todo.get("module")
    can, notes = PX.choices(todo, project)
    if can:
        what = dict(x.split(": ", 1) for x in notes.split("; ") if ": " in x)
        return {k: (what.get(k, k), st, mo, ["--confirm"] if k == "confirm" else None) for k, (st, mo) in can.items()}
    if kind in SIMPLE:
        what, at, args = SIMPLE[kind]
        return {kind: (what, at or stage, module, args)}
    if kind == "review" and not todo.get("plan"):
        return {"confirm": ("accept it as it is", stage, module, ["--confirm"])}
    if kind == "keep" and module:
        return {"keep": ("keep the module as the concept has it", "concept", None, ["--keep", module])}
    if kind == "isaac":
        return {"yes": ("test the assets in Isaac Sim", "isaac", None, ["--yes"]), "no": ("go on without the Isaac Sim test", "isaac", None, ["--no"])}
    return {}


def open_request(project: Path) -> bool:
    """The request can still be changed: the concept was not started."""
    try:
        doc = json.loads((project / "project.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return ((doc.get("stages") or {}).get("concept") or {}).get("status") in (None, "idle", "failed")


def attached(project: Path, models: dict, can_add: bool) -> tuple[str, list[str], list[dict]]:
    """What the helper is told about the files of the request, the STEP files it may add to the library, and what was unpacked."""
    files = project / "input" / "files"
    got = AT.unpack(files) if open_request(project) else []
    rows = [r for r in AT.listing(files) if not (r["name"].lower().endswith(".step") and r["name"][:-5] in models)]
    if not rows and not got:
        return "", [], got
    steps = [r["name"] for r in rows if r["name"].lower().endswith((".step", ".stp"))] if can_add else []
    said = "".join(f" The viewer has just unpacked {g['zip']} into {', '.join(x['name'] + ' (' + x['from'] + ')' for x in g['files'][:60])}; say so in a few words."
                   if g["files"] else f" {g['zip']} could not be unpacked, because {g.get('why')}: tell the person." for g in got)
    texts = "\n".join(f"--- {name} ---\n{text}\n--- end of {name} ---" for name, text in AT.texts(files))
    return ATTACHED.format(names=", ".join(f"{r['name']} ({r['kb']} KB)" for r in rows[:80]) or "none", unpacked=said,
                           steps=STEPS.format(names=", ".join(steps)) if steps else "", texts=texts), steps, got


def seen(paths) -> list[Path]:
    """The pictures among these paths that are there to open."""
    out = [Path(str(p)) for p in (paths if isinstance(paths, list) else [])]
    return [p for p in out if p.suffix.lower() in SEEN and p.is_file()]


def screen(data: dict) -> Path | None:
    """The picture of the 3D view that the viewer took with this message: the one among its pictures that the viewer names."""
    name = str(data.get("screen") or "")
    return next((p for p in seen(data.get("pictures")) if name and p.name == name), None)


def places(data: dict, todo: dict) -> dict:
    """Where a change can be asked for now, as the viewer says: id -> (what, stage, module, None). The step that waits has its own."""
    out = {}
    for x in (data.get("changes") if isinstance(data.get("changes"), list) else [])[:60]:
        stage, module = (x.get("stage"), x.get("module")) if isinstance(x, dict) else (None, None)
        if stage not in WHAT or (stage == "concept") != (module is None) or (module is not None and not re.fullmatch(r"M\d{2}", str(module))):
            continue
        if (stage, module) != (todo.get("stage"), todo.get("module")):
            out[stage + (":" + module if module else "")] = (WHAT[stage].format(m=module), stage, module, None)
    return out


def shown(data: dict) -> tuple[str, list[Path]]:
    """What the helper is told about the pictures of this message and of the messages before it, and the pictures themselves."""
    view = screen(data)
    now = [p for p in seen(data.get("pictures")) if p != view][:4]
    rows = [r for r in (data.get("history") or []) if isinstance(r, dict)]
    old = [p for r in rows[-8:] for p in seen(r.get("pics")) if p not in now][-4:]
    if not now and not old:
        return "", []
    earlier = EARLIER.format(rows="\n".join(f"- {p}" for p in old)) if old else ""
    if not now:
        return earlier, old
    return PICTURES.format(n="a picture" if len(now) == 1 else f"{len(now)} pictures", now="\n".join(f"- {p}" for p in now),
                           each="it" if len(now) == 1 else "each of them", earlier=earlier), now + old


def history(rows) -> str:
    out = []
    for r in (rows or [])[-8:]:
        if isinstance(r, dict) and (r.get("text") or r.get("pics")):
            out.append(("Person: " if r.get("who") == "person" else "Helper: ") + (str(r.get("text") or "")[:1200] or "(no words)")
                       + (" (with a picture)" if r.get("pics") else ""))
    return "\n".join(out) or "(nothing yet)"


def main() -> None:
    project = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else None
    data = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
    model, mode = data.get("model"), data.get("mode") if data.get("mode") in ("ask", "failed", "explain", "interview") else "ask"
    if not MD.valid(model):
        print(json.dumps({"error": "choose a model for the helper first"}))
        return
    text = str(data.get("text") or "").strip()[:4000]
    look, pics = shown(data) if mode in ("ask", "interview") else ("", [])
    view, page = (screen(data), str(data.get("page") or "").strip()[:7000]) if mode == "ask" else (None, "")
    if not text and mode == "ask" and [p for p in seen(data.get("pictures")) if p != view]:
        text = "(no words: the person sent only the picture. Say what it shows and what they can do about it.)"
    if not text and mode == "ask":
        print(json.dumps({"error": "nothing was asked"}))
        return
    home = project if project and (project / "project.json").is_file() else ROOT
    where = (f"The project folder is the current folder: project.json, input/ (the request), concept/, modules/, system/ and logs/."
             if home is project else "No project is open. The current folder is SHAPE itself: README.md, flow/README.md, "
             "2_cad/library/LIBRARY.md (the CAD library) and robots/ROBOTS.md (the robots).")
    fields = data.get("fields") if isinstance(data.get("fields"), dict) else {}
    write = home is project and bool(data.get("write")) and mode in ("ask", "interview")
    models = {str(x["id"]): x for x in (data.get("library") if isinstance(data.get("library"), list) else [])[:300]
              if isinstance(x, dict) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_\-]{0,63}", str(x.get("id") or ""))} if write else {}
    library = LIBRARY.format(rows="\n".join(f"- {k}: {str(x.get('name') or k)[:80]}, {str(x.get('use') or '')[:100]}" for k, x in models.items()),
                             chosen=", ".join(str(x)[:80] for x in (data.get("chosen") or [])[:40]) or "none") if models else ""
    told, steps, got = attached(project, models, bool(models)) if home is project and (write or mode == "interview") else ("", [], [])
    library += told
    named = "\n".join(f"- {k}: {v}" for k, v in FIELDS.items())
    written = "\n".join(f"[{k}]\n{str(fields.get(k) or '').strip()[:12000] or '(empty)'}" for k in FIELDS)
    task = {"ask": ASK.format(views=", ".join(VIEWS)) + (DESIGN if home is project else ""),
            "failed": FAILED.format(log=re.sub(r"[^\w./\\-]", "", str(data.get("log") or "logs/"))[:200]), "explain": EXPLAIN,
            "interview": INTERVIEW.format(fields=named, written=written, library=library)}[mode]
    topic = str(data.get("topic") or "").strip()[:2000]
    notes = [str(n).strip()[:500] for n in (data.get("notes") or []) if str(n).strip()][:8] if isinstance(data.get("notes"), list) else []
    about = (ABOUT.format(topic=topic) if topic else "") + (NOTES.format(notes="\n".join("- " + n for n in notes)) if notes else "") + look
    if page or view:
        about += SCREEN.format(page=page or "(the viewer gave no text of the page)", picture=VIEW.format(path=view) if view else "")
    todo = {k: data["todo"].get(k) for k in ("kind", "stage", "module", "request", "plan", "text")} if isinstance(data.get("todo"), dict) else {}
    acts = actions(todo, project) if mode == "ask" and todo.get("kind") and home is project else {}
    if acts:
        task += ACT.format(where=" ".join(str(x) for x in (todo["stage"], todo["module"], todo["kind"]) if x), text=str(todo["text"] or "")[:1500],
                           acts="\n".join(f'- "{k}": {v[0]}' + (" (needs words)" if v[3] is None else "") for k, v in acts.items()))
    elif write and mode == "ask":
        task += WRITE.format(fields=named, written=written, library=library)
    spots = places(data, todo) if mode == "ask" and home is project and not write else {}
    if spots:
        task += CHANGE.format(acts="\n".join(f'- "{k}": {v[0]}' for k, v in spots.items()))
    boxes = {str(b["id"]): b for b in (data.get("boxes") if isinstance(data.get("boxes"), list) else [])[:30]
             if isinstance(b, dict) and re.fullmatch(r"b\d{1,2}", str(b.get("id") or ""))} if mode == "ask" and home is project else {}
    if boxes:
        task += BOXES.format(boxes="\n".join(f"- {k}: {str(b.get('label') or 'no label')[:120]} | around it: {str(b.get('near') or '')[:240]} | now: "
                                             f"{json.dumps(str(b.get('text') or '')[:3000], ensure_ascii=False)}" for k, b in boxes.items()),
                             send=' When they tell you to send it or to do the step itself, use "do" as above.' if acts else "")
    shape = (SHAPES["write" if write and mode == "ask" else mode] if not acts and not spots
             else '{"answer": "...", "go": {"view": "...", "module": null} or null, "do": "<id>" or null, "say": "..." or null}')
    if spots:
        shape = shape[:-1] + ', "draft": {"at": "<id>", "text": "..."} or null}'
    if boxes:
        shape = shape[:-1] + ', "boxes": {"<id>": "..."} or null}'
    if steps and not acts:
        shape = shape[:-1] + ', "steps": ["<file name>"] or null}'
    prompt = PROMPT.format(where=where, lang=LANG.get(data.get("lang"), "English"), style=", in the polite 합니다 style, and call yourself 봇 (never 도우미)" if data.get("lang") == "ko" else "", most={"explain": 5, "failed": 4}.get(mode, 3),
                           state=json.dumps(data.get("state") or {}, ensure_ascii=False)[:6000], task=task, about=about,
                           history=history(data.get("history")), text=text or "(start)", run="" if acts or spots else " and do not run anything",
                           shape=shape)
    keep = ROOT / ".runtime" / "chat"
    keep.mkdir(parents=True, exist_ok=True)
    rec = keep / f"{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}_{mode}.json"
    try:
        answer, cost, err = RV._ask(home, model, prompt, rec, CAP_USD * (3 if told or spots else 1), TURNS * (2 if told or pics or spots else 1),
                                    tuple(dict.fromkeys(p.parent for p in [*pics, *([view] if view else [])])), effort=data.get("effort"),
                                    inside=(home / "received.json").is_file())  # what others wrote cannot send it to other projects
    except SystemExit as e:  # the usage of the plan is over its limit
        answer, cost, err = None, None, str(e)
    m = re.search(r"\{.*\}", answer or "", re.S)
    try:
        doc = json.loads(m.group(0)) if m else {}
    except ValueError:
        doc = {}
    out = {"answer": str(doc.get("answer") or "").strip(), "cost_usd": cost}
    go = doc.get("go") if isinstance(doc.get("go"), dict) else None
    if go and go.get("view") in VIEWS:
        out["go"] = {"view": go["view"], "module": go["module"] if re.fullmatch(r"M\d{2}", str(go.get("module") or "")) else None}
    if (mode == "interview" or write) and not acts and isinstance(doc.get("fields"), dict):
        out["fields"] = {k: str(v).strip()[:20000] for k, v in doc["fields"].items() if k in FIELDS and str(v or "").strip()}
    if models and not acts and isinstance(doc.get("library"), list):
        out["library"] = list(dict.fromkeys(x for x in doc["library"] if isinstance(x, str) and x in models))[:12]
    if steps and not acts and isinstance(doc.get("steps"), list):
        out["steps"] = list(dict.fromkeys(x for x in doc["steps"] if isinstance(x, str) and x in steps))[:8]
    if got:
        out["files"] = [r["name"] for r in AT.listing(project / "input" / "files")]
    if boxes and isinstance(doc.get("boxes"), dict):
        out["boxes"] = {k: str(v)[:8000] for k, v in doc["boxes"].items() if k in boxes and isinstance(v, str)}
    pick, note = doc.get("do"), doc.get("draft") if isinstance(doc.get("draft"), dict) else {}
    if out["answer"] and note.get("at") in spots and isinstance(note.get("text"), str) and note["text"].strip() and pick not in spots:
        out["draft"] = {"stage": spots[note["at"]][1], "module": spots[note["at"]][2], "text": note["text"].strip()[:8000]}
    acts = {**spots, **acts}
    if out["answer"] and isinstance(pick, str) and pick in acts:
        what, stage, module, args = acts[pick]
        words = re.sub(r"^(?:-+[\w-]*\s*)+", "", str(doc.get("say") or "").strip()).strip()[:20000]
        if args is not None or words:
            out["do"] = {"stage": stage, "module": module, "args": args if args is not None else ["--reply", words], "what": what,
                         **({"say": words} if args is None else {})}
        (project / "logs").mkdir(exist_ok=True)
        with open(project / "logs" / "helper.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"time": RI.now(), "todo": {k: todo.get(k) for k in ("kind", "stage", "module", "request")}, "person": text[:1000],
                                "do": out.get("do"), "model": MD.MODELS[model], "cost_usd": cost}, ensure_ascii=False) + "\n")
    if not out["answer"]:
        out = {"error": err or "the helper gave no answer", "cost_usd": cost}
    rec.write_text(json.dumps({"time": RI.now(), "mode": mode, "model": MD.MODELS[model], "effort": data.get("effort"), "cost_usd": cost, "error": err,
                               "project": project.name if project else None}, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
