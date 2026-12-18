"""The helper of the viewer: it answers the person's questions about SHAPE and the project, helps to write the request, and
explains a failed step. On a step that waits for the person it does what the person tells it, as they would on the page: it writes
the words and gives back the command, which the viewer starts as the person's. It changes no file itself.
usage: chat.py [<project>]   (stdin: {"text", "lang", "model", "mode", "history", "state", "fields", "topic", "notes", "todo"};
stdout: {"answer", "go", "do", ...})"""
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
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
words. When the fields hold enough to start, put the full text of every field you would change in "fields", keeping the
person's own words where they wrote them, and say that they can take it into the request."""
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
          "interview": '{"answer": "...", "fields": {"workflow": "...", "...": "..."} or null}'}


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


def history(rows) -> str:
    out = []
    for r in (rows or [])[-8:]:
        if isinstance(r, dict) and r.get("text"):
            out.append(("Person: " if r.get("who") == "person" else "Helper: ") + str(r["text"])[:1200])
    return "\n".join(out) or "(nothing yet)"


def main() -> None:
    project = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else None
    data = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
    model, mode = data.get("model"), data.get("mode") if data.get("mode") in SHAPES else "ask"
    if not MD.valid(model):
        print(json.dumps({"error": "choose a model for the helper first"}))
        return
    text = str(data.get("text") or "").strip()[:4000]
    if not text and mode == "ask":
        print(json.dumps({"error": "nothing was asked"}))
        return
    home = project if project and (project / "project.json").is_file() else ROOT
    where = (f"The project folder is the current folder: project.json, input/ (the request), concept/, modules/, system/ and logs/."
             if home is project else "No project is open. The current folder is SHAPE itself: README.md, flow/README.md, "
             "2_cad/library/LIBRARY.md (the CAD library) and robots/ROBOTS.md (the robots).")
    fields = data.get("fields") if isinstance(data.get("fields"), dict) else {}
    task = {"ask": ASK.format(views=", ".join(VIEWS)),
            "failed": FAILED.format(log=re.sub(r"[^\w./\\-]", "", str(data.get("log") or "logs/"))[:200]), "explain": EXPLAIN,
            "interview": INTERVIEW.format(fields="\n".join(f"- {k}: {v}" for k, v in FIELDS.items()),
                                          written="\n".join(f"[{k}]\n{str(fields.get(k) or '').strip()[:3000] or '(empty)'}" for k in FIELDS))}[mode]
    topic = str(data.get("topic") or "").strip()[:2000]
    notes = [str(n).strip()[:500] for n in (data.get("notes") or []) if str(n).strip()][:8] if isinstance(data.get("notes"), list) else []
    about = (ABOUT.format(topic=topic) if topic else "") + (NOTES.format(notes="\n".join("- " + n for n in notes)) if notes else "")
    todo = {k: data["todo"].get(k) for k in ("kind", "stage", "module", "request", "plan", "text")} if isinstance(data.get("todo"), dict) else {}
    acts = actions(todo, project) if mode == "ask" and todo.get("kind") and home is project else {}
    if acts:
        task += ACT.format(where=" ".join(str(x) for x in (todo["stage"], todo["module"], todo["kind"]) if x), text=str(todo["text"] or "")[:1500],
                           acts="\n".join(f'- "{k}": {v[0]}' + (" (needs words)" if v[3] is None else "") for k, v in acts.items()))
    prompt = PROMPT.format(where=where, lang=LANG.get(data.get("lang"), "English"), style=", in the polite 합니다 style" if data.get("lang") == "ko" else "", most={"explain": 5, "failed": 4}.get(mode, 3),
                           state=json.dumps(data.get("state") or {}, ensure_ascii=False)[:6000], task=task, about=about,
                           history=history(data.get("history")), text=text or "(start)", run="" if acts else " and do not run anything",
                           shape=SHAPES[mode] if not acts else '{"answer": "...", "go": {"view": "...", "module": null} or null, "do": "<id>" or null, "say": "..." or null}')
    keep = ROOT / ".runtime" / "chat"
    keep.mkdir(parents=True, exist_ok=True)
    rec = keep / f"{time.strftime('%Y%m%d_%H%M%S')}_{mode}.json"
    try:
        answer, cost, err = RV._ask(home, model, prompt, rec, CAP_USD, TURNS)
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
    if mode == "interview" and isinstance(doc.get("fields"), dict):
        out["fields"] = {k: str(v).strip()[:8000] for k, v in doc["fields"].items() if k in FIELDS and str(v or "").strip()}
    pick = doc.get("do")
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
    rec.write_text(json.dumps({"time": RI.now(), "mode": mode, "model": MD.MODELS[model], "cost_usd": cost, "error": err,
                               "project": project.name if project else None}, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
