import io
import json
import shutil
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOL))
import chat as CH  # noqa: E402

ok = []


efforts, recs, insides = [], [], []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def ask(project: Path, data: dict, reply: dict) -> tuple[dict, str]:
    """One question to the helper with the agent's answer given: what the helper gives back, and what it told the agent."""
    told = []

    def fake(home, model, prompt, rec, cap, turns, dirs=(), effort=None, inside=False):
        told.append((prompt, dirs))
        efforts.append(effort)
        recs.append(rec)
        insides.append(inside)
        return json.dumps(reply), 0.01, None

    real, argv, stdin = CH.RV._ask, sys.argv, sys.stdin
    CH.RV._ask, sys.argv = fake, ["chat.py", str(project)]
    sys.stdin = type("In", (), {"buffer": io.BytesIO(json.dumps(data).encode("utf-8"))})()
    out = io.StringIO()
    try:
        with redirect_stdout(out):
            CH.main()
    finally:
        CH.RV._ask, sys.argv, sys.stdin = real, argv, stdin
    return json.loads(out.getvalue().strip().splitlines()[-1]), (told[0] if told else ("", ()))


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="shape_change_")).resolve()
    project, shots = tmp / "lab", tmp / "pictures"
    project.mkdir()
    shots.mkdir()
    (project / "project.json").write_text(json.dumps({"stages": {"concept": {"status": "done"}}}), encoding="utf-8")
    view, mine = shots / "view.jpg", shots / "mine.png"
    view.write_bytes(b"v")
    mine.write_bytes(b"m")
    model = next(iter(CH.MD.ALIASES))
    base = {"text": "Can the foil be fed without a stop? If not, write the change request.", "lang": "en", "model": model, "mode": "ask",
            "state": {"project": "lab", "view": "sim", "module": "M01"}, "page": "# Model\n[button] Start over\n[box] Ask for a change (the change box of this page): empty",
            "pictures": [str(mine), str(view)], "screen": "view.jpg",
            "changes": [{"stage": "concept", "module": None}, {"stage": "cad", "module": "M01"}, {"stage": "sim", "module": "M04"},
                        {"stage": "cad", "module": "../x"}, {"stage": "system", "module": None}, {"stage": "concept", "module": "M01"}]}
    spots = CH.places(base, {})
    check("a change can be asked for at the concept, the CAD of a module and the model of a module, as the viewer names them; another "
          "stage or a name that is no module is left out",
          list(spots) == ["concept", "cad:M01", "sim:M04"] and spots["cad:M01"][1:] == ("cad", "M01", None) and spots["concept"][1:] == ("concept", None, None), spots)
    check("the step that waits keeps its own way: it is not named a second time",
          list(CH.places(base, {"stage": "cad", "module": "M01", "kind": "proceed"})) == ["concept", "sim:M04"])
    told, pics = CH.shown(base)
    check("the picture the viewer took of the 3D view is not one the person put into the chat",
          CH.screen(base) == view and pics == [mine] and "a picture into the chat" in told and str(view) not in told, told)
    check("a question that comes with the view alone is not a message with a picture", CH.shown({**base, "pictures": [str(view)]}) == ("", []))
    out, (prompt, dirs) = ask(project, base, {"answer": "I wrote the request into the change box of the CAD of M01.", "go": None, "do": None, "say": None,
                                              "draft": {"at": "cad:M01", "text": "Add a second foil roll with a splice table."}})
    check("the helper is told what the page shows and where the picture of the 3D view is, and may open that folder",
          "[box] Ask for a change (the change box of this page): empty" in prompt and str(view) in prompt and shots in dirs
          and "Never say that you cannot see the page" in " ".join(prompt.split()) and "work/trace.json" in prompt, prompt[-3000:])
    check("the helper is told where a change can be asked for now", '- "cad:M01": the CAD of M01' in prompt and '- "sim:M04"' in prompt and '"draft"' in prompt)
    check("a change request it writes goes to the change box of that page, and nothing is sent",
          out.get("draft") == {"stage": "cad", "module": "M01", "text": "Add a second foil roll with a splice table."} and "do" not in out
          and not (project / "logs" / "helper.jsonl").exists(), out)
    out, _ = ask(project, base, {"answer": "Written.", "draft": {"at": "cad:M09", "text": "x"}})
    check("a request for a place where no change can be asked for is not written", "draft" not in out and out.get("answer") == "Written.", out)
    out, _ = ask(project, {**base, "text": "Send it now."}, {"answer": "I sent the change request for the CAD of M01.", "do": "cad:M01",
                                                              "say": "Add a second foil roll with a splice table.", "draft": None})
    row = json.loads((project / "logs" / "helper.jsonl").read_text(encoding="utf-8").splitlines()[-1]) if (project / "logs" / "helper.jsonl").exists() else {}
    check("when the person says to send it, it goes as their change request and is written down",
          out.get("do", {}).get("stage") == "cad" and out["do"]["module"] == "M01" and out["do"]["args"] == ["--reply", "Add a second foil roll with a splice table."]
          and "draft" not in out and (row.get("do") or {}).get("args") == out["do"]["args"], (out, row))
    out, (prompt, _) = ask(project, {k: v for k, v in base.items() if k not in ("changes", "page", "screen", "pictures")}, {"answer": "It can.", "go": None})
    check("with no place to change and no page given, the helper is told neither and runs nothing",
          "Where a change can be asked for now" not in " ".join(prompt.split()) and "You see the page" not in prompt and "do not run anything" in prompt and out == {"answer": "It can.", "cost_usd": 0.01}, out)
    out, (prompt, _) = ask(project, {**base, "todo": {"kind": "proceed", "stage": "cad", "module": "M01", "text": "Look at the CAD."}},
                           {"answer": "Accepted.", "do": "proceed", "say": None})
    check("a step that waits is still done as before, beside the places a change can be asked for",
          out.get("do", {}).get("args") == ["--proceed"] and '- "proceed": go on to the next step' in prompt and '- "cad:M01"' not in prompt and '- "concept"' in prompt, out)
    ask(project, {**base, "effort": "high"}, {"answer": "Yes."})
    check("the helper answers with the effort the person chose, and with the model's own while none is chosen", efforts[-1] == "high" and set(efforts[:-1]) == {None}, efforts)
    check("two answers that start in the same second keep their own records", len(set(recs)) == len(recs), recs)
    (project / "received.json").write_text("{}", encoding="utf-8")
    ask(project, base, {"answer": "Yes."})
    check("in a project that came as a file the helper reads nothing outside it", insides[-1] and not any(insides[:-1]), insides)
    shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps({"passed": sum(ok), "total": len(ok)}))
    return 0 if all(ok) else 1


if __name__ == "__main__":
    sys.exit(main())
