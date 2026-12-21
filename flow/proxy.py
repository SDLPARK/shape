"""The autopilot's stand-in for the person at a step that needs words: it reads the request and the project and answers as the
person would. usage: proxy.py <project> [--model <id>] [--effort <level>]   (stdin: the to-do as the viewer shows it; stdout: {"stage", "module", "args", ...})
--model and --effort are those of the viewer's helper, which drives the autopilot; without a model the project's agent answers."""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review as RV  # noqa: E402
import run_interview as RI  # noqa: E402

CAP_USD, TURNS = 1.0, 30
PROMPT = """You stand in for the person who asked SHAPE to design this laboratory; they turned on the autopilot and are not at the screen.
The flow stopped for the person at this step ({where}):

{text}

Their request is input/workflow.md (and the files in input/). Read what you need of the project (concept/system.md, concept/design.json,
modules/*/ and system/). Decide as that person would: keep to what they asked, take what the agents propose where the request says
nothing, and never ask back. Answer with one JSON object and nothing else:
{{"action": {actions}, "text": "the words to send (for reply), written to the agent that asked"}}
{notes}{before}"""


def request_of(project: Path, key: str) -> dict:
    try:
        return next((r for r in RI.read_json(project / "requests.json").get("requests") or [] if r.get("key") == key), {})
    except (OSError, ValueError, AttributeError):
        return {}


def choices(todo: dict, project: Path) -> tuple[dict, str]:
    kind, stage, module = todo.get("kind"), todo.get("stage"), todo.get("module")
    if kind == "reply":
        return {"reply": (stage, module)}, "reply: answer the questions"
    if kind == "checks" and stage == "cad":
        return {"confirm": (stage, module), "reply": (stage, module)}, "confirm: take the CAD as it is; reply: ask its agent to fix what the gate found"
    if kind == "review" and todo.get("request"):
        r = request_of(project, todo["request"])
        out = {"concept": ("concept", None)}
        if r.get("of"):
            out["of"] = ("cad", r["of"])
        if r.get("from"):
            out["from"] = ("cad", r["from"])
        return out, (f"concept: change the concept first; of: ask the CAD of {r.get('of')} for the change; "
                     f"from: tell the CAD of {r.get('from')}, which asked, that the design already gives it, so it takes the request out of its record")
    return {}, ""


def earlier(log: Path, todo: dict) -> str:
    same = []
    try:
        for line in log.read_text(encoding="utf-8").splitlines():
            x = json.loads(line)
            t = x.get("todo") or {}
            if all(t.get(k) == todo.get(k) for k in ("kind", "stage", "module", "request")) and x.get("decision", {}).get("stage"):
                d = x["decision"]
                same.append(f"- {d['stage']} {d.get('module') or ''}: {' '.join(d.get('args') or [])[:200]}")
    except (OSError, ValueError):
        return ""
    return ("\nYour earlier answers to this same step did not settle it; choose another way:\n" + "\n".join(same[-4:])) if same else ""


def main() -> None:
    project = Path(sys.argv[1]).resolve()
    todo = json.loads(sys.stdin.read() or "{}")
    can, notes = choices(todo, project)
    if not can:
        print(json.dumps({"error": f"no stand-in for a step of kind {todo.get('kind')}"}))
        return
    model = (RI.read_json(project / "project.json").get("model") or "opus") if (project / "project.json").is_file() else "opus"
    if "--model" in sys.argv[2:-1] and RI.MD.valid(sys.argv[sys.argv.index("--model") + 1]):
        model = sys.argv[sys.argv.index("--model") + 1]
    else:
        RI.MD.bind(project, model)
    effort = sys.argv[sys.argv.index("--effort") + 1] if "--effort" in sys.argv[2:-1] else None
    where = " ".join(x for x in (todo.get("stage"), todo.get("module"), todo.get("kind")) if x)
    log = project / "logs"
    log.mkdir(exist_ok=True)
    prompt = PROMPT.format(where=where, text=todo.get("text") or "", actions=" | ".join(f'"{k}"' for k in can), notes=notes,
                           before=earlier(log / "autopilot.jsonl", todo))
    try:
        text, cost, err = RV._ask(project, model, prompt, log / "proxy_answer.json", CAP_USD, TURNS, effort=effort)
    except SystemExit as e:
        text, cost, err = None, None, str(e)
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        doc = json.loads(m.group(0)) if m else {}
    except ValueError:
        doc = {}
    act, words = doc.get("action"), re.sub(r"^(?:-+[\w-]*\s*)+", "", str(doc.get("text") or "").strip()).strip()
    out = {"error": err or "the stand-in gave no usable answer"}
    if act in can and (act == "confirm" or words):
        stage, module = can[act]
        out = {"stage": stage, "module": module, "args": ["--confirm"] if act == "confirm" else ["--reply", words]}
    with open(log / "autopilot.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"time": RI.now(), "todo": {k: todo.get(k) for k in ("kind", "stage", "module", "request")}, "decision": out,
                            "model": RI.MODELS[model], "effort": effort, "cost_usd": cost}, ensure_ascii=False) + "\n")
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
