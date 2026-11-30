r"""After a run of Isaac Sim of a project that was planned from a video or a description of the existing device (goal twin):
does the simulation reproduce the real motion, operation by operation? For every operation of the batch the frames of the
simulation video (system/isaac/results/system.mp4, the runner renders it only when asked) at the times the replay gives the
operation (system/workflow.json) are set beside the frames of the real video at the seconds the plan took the operation
from (`evidence` of kind video in concept/design.json), as one contact sheet per operation (system/isaac/compare/<id>.jpg,
the simulation above, the device below, every frame with its second). A review-style agent session (review.py: a new,
read-only session of the project's model, at most its cap, several operations per session) reads the sheets and says
for each operation yes, no or cannot_tell with its reason. Without a video the sheets show the simulation alone and
the sentences of the description the operation rests on are put to the agent instead.

    python compare.py <project>          (the system version is read from the Isaac state)

system/isaac/compare.json (`cadtwin.compare.v1`): {time, of: {system}, applicable, note, sim_video, real_video, description,
 operations: [{id, text, verdict: "yes" | "no" | "cannot_tell", reason, sheet, sim_t_s, real_t_s, evidence}],
 counts: {yes, no, cannot_tell}, cost_usd, records: [<the records of the sessions>]}
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

TOOL = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOL))
import review as REV  # noqa: E402
import run_interview as RI  # noqa: E402
import video as VIDEO  # noqa: E402

SCHEMA = "cadtwin.compare.v1"
BATCH = 6
SHARES = (0.15, 0.5, 0.85)
VERDICTS = ("yes", "no", "cannot_tell")
PROMPT = """You compare a simulation of an existing laboratory device with the device itself, operation by operation. The simulation was
built from the device's CAD and a plan of its motions; the plan was made from {sources}. For every operation below there is one
contact sheet (a jpg; read it with your image tool): the top row shows frames of the simulation video at the times the replay
gives the operation (labels `sim <t> s`){real_note}. Judge for each operation whether the simulation reproduces the real motion:
the same part of the same module moves, the same way, to about the same extent, and the items end where they end in reality.
Differences of colour, camera angle, lighting, speed and items drawn as simple shapes do not count. Do not change any file and
do not run anything.

Answer with JSON only, in this form:
{{"operations": [{{"id": "<id>", "verdict": "yes" or "no" or "cannot_tell", "reason": "<one or two sentences: what the frames show>"}}]}}

Say "yes" only when the frames show it; "no" when they show something else or nothing where a motion should be; "cannot_tell"
when the frames do not let you decide. Give every operation one entry.

Operations:
{rows}
"""


def times_of_sim(steps: list, op: str) -> list[float]:
    row = next((s for s in steps if s.get("operation") == op and s.get("state") != "missing"), None) or \
        next((s for s in steps if s.get("operation") == op), None)
    if not row:
        return []
    t0, dt = float(row.get("start_s") or 0.0), float(row.get("seconds") or 0.0)
    return sorted({round(t0 + k * dt, 2) for k in SHARES}) if dt > 0 else [round(t0, 2)]


def lead_s(home: Path) -> float:
    for name, seen in (("motion_report.json", lambda d: [(e.get("transfer") or {}).get("rest_s") for e in (d.get("entries") or {}).values() if isinstance(e, dict)]),
                       ("system_timeline.json", lambda d: [d.get("rest")])):
        try:
            got = [x for x in seen(RI.read_json(home / "results" / name)) if isinstance(x, (int, float)) and not isinstance(x, bool)]
        except (OSError, ValueError, AttributeError, TypeError):
            got = []
        if got:
            return float(got[0])
    return 0.0


def times_of_real(o: dict) -> list[float]:
    out = []
    for e in o.get("evidence") or []:
        t = e.get("t_s") if isinstance(e, dict) and e.get("kind") == "video" else None
        if isinstance(t, list) and len(t) == 2:
            out += [float(t[0]), round((float(t[0]) + float(t[1])) / 2, 2), float(t[1])]
        elif isinstance(t, (int, float)):
            out.append(float(t))
    return sorted(dict.fromkeys(out))[:6]


def said_of(o: dict) -> list[str]:
    return [str(e.get("text")).strip() for e in o.get("evidence") or [] if isinstance(e, dict) and e.get("kind") == "description" and e.get("text")]


def ask(project: Path, model: str, prompt: str, rec: Path) -> tuple[str | None, float | None, str | None]:
    if not REV.enabled() or model not in RI.MODELS:
        return None, None, "review off" if not REV.enabled() else f"unknown model {model}"
    return REV._ask(project, model, prompt, rec)


def parse(text: str, ids: set) -> dict:
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        doc = json.loads(m.group(0)) if m else {}
    except ValueError:
        return {}
    return {str(x["id"]): {"verdict": x["verdict"], "reason": str(x.get("reason") or "")[:600]}
            for x in (doc.get("operations") or [] if isinstance(doc, dict) else []) if isinstance(x, dict) and str(x.get("id")) in ids and x.get("verdict") in VERDICTS}


def summary(doc: dict) -> str:
    if not doc.get("applicable"):
        return f"not compared: {doc.get('note')}"
    c = doc.get("counts") or {}
    return f"{c.get('yes', 0)} yes, {c.get('no', 0)} no, {c.get('cannot_tell', 0)} cannot tell, of {len(doc.get('operations') or [])} operations"


def run(p: Path, version: str | None, model: str, log=print) -> dict:
    home = p / "system" / "isaac"
    out = home / "compare.json"
    try:
        was = (RI.read_json(out).get("of") or {}).get("system")
    except (OSError, ValueError, AttributeError):
        was = None
    if was and was != version:
        import run as FLOW
        dst = FLOW.isaac_old(p, was)
        for f in (out, home / "compare"):
            if f.exists():
                FLOW.keep_aside(f, dst / f.name)
    doc = {"schema": SCHEMA, "time": RI.now(), "of": {"system": version}, "applicable": False, "note": None, "sim_video": None, "sim_lead_s": None, "real_video": None,
           "description": None, "sources": [], "operations": [], "counts": {}, "cost_usd": None, "records": []}

    def done(note=None):
        doc["note"] = note
        home.mkdir(parents=True, exist_ok=True)
        RI.write_json(out, doc)
        return doc
    try:
        d = RI.read_json(p / "concept" / "design.json")
        steps = RI.read_json(p / "system" / "workflow.json").get("steps") or []
    except (OSError, ValueError):
        return done("the project has no accepted plan or no replay of the batch (concept/design.json, system/workflow.json)")
    fr = VIDEO.read(p / "input" / "video") or {}
    real = p / "input" / "files" / str(fr.get("video") or "") if fr.get("video") else None
    real = real if real and real.is_file() else None
    desc = p / "input" / "workflow.md"
    desc = desc if desc.is_file() and desc.read_text(encoding="utf-8").strip() else None
    doc |= {"real_video": real.relative_to(p).as_posix() if real else None, "description": desc.relative_to(p).as_posix() if desc else None,
            "sources": [s for s, have in (("video", real), ("description", desc)) if have]}
    if not real and not desc:
        return done("the project has no video and no description of the real device to compare the simulation with")
    sim = next((f for f in (home / "workflow.mp4", home / "results" / "system.mp4") if f.is_file()), None)
    if not sim:
        return done("no video of the simulation (system/isaac/results/system.mp4): the runner renders one only when asked")
    lead = lead_s(home)
    doc |= {"sim_video": sim.relative_to(p).as_posix(), "sim_lead_s": lead}
    if not VIDEO.ffmpeg():
        return done(VIDEO.NO_FFMPEG)
    folder = home / "compare"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    ops = [o for o in d.get("operations") or [] if isinstance(o, dict) and o.get("id") and any(s.get("operation") == o["id"] for s in steps)]
    rows = []
    for o in ops:
        st, rt = times_of_sim(steps, o["id"]), times_of_real(o) if real else []
        sims = [(f, f"sim {t:g} s") for k, t in enumerate(st) for f in [folder / f"{o['id']}_sim_{k}.jpg"] if VIDEO.frame_at(sim, t + lead, f)]
        reals = [(f, f"real {t:g} s") for k, t in enumerate(rt) for f in [folder / f"{o['id']}_real_{k}.jpg"] if VIDEO.frame_at(real, t, f)]
        sheet = folder / f"{o['id']}.jpg"
        made = VIDEO.sheet([x for x in (sims, reals) if x], sheet) if sims else False
        rows.append({"id": o["id"], "text": o.get("text"), "verdict": "cannot_tell",
                     "reason": None if made else "no frame of the simulation video at the times of this operation" if not sims else "no contact sheet (Pillow is needed)",
                     "sheet": sheet.relative_to(p).as_posix() if made else None, "sim_t_s": st, "real_t_s": [t for _, t in zip(reals, rt, strict=False)],
                     "evidence": said_of(o)})
    doc["applicable"] = True
    asked = [r for r in rows if r["sheet"]]
    cost, n = 0.0, 0
    for k in range(0, len(asked), BATCH):
        batch, n = asked[k:k + BATCH], n + 1
        shown = "\n".join(f"- {r['id']}: {r['text']} Sheet: {r['sheet']}" + (f" The description says: {' '.join(r['evidence'])}" if r["evidence"] else "")
                          + ("" if r["real_t_s"] else " (no frame of the real video for this operation)") for r in batch)
        real_note = ("; the bottom row frames of the real video at the seconds the plan took the operation from (labels `real <t> s`)" if real else
                     "; the device itself is known from the sentences of its description quoted with each operation")
        prompt = PROMPT.format(sources=", ".join(doc["sources"]), real_note=real_note, rows=shown)
        rec = folder / f"review_{n}.json"
        log(f"Comparison of {len(batch)} operations with the real device by a new {model} session, at most {REV.CAP_USD:g} USD")
        text, c, err = ask(p, model, prompt, rec)
        got = parse(text or "", {r["id"] for r in batch})
        RI.write_json(rec, {"time": RI.now(), "model": RI.MODELS.get(model), "operations": [r["id"] for r in batch], "cost_usd": c, "error": err,
                            "verdicts": got, "answer": text})
        doc["records"].append(rec.relative_to(p).as_posix())
        cost += c or 0.0
        for r in batch:
            v = got.get(r["id"])
            r["verdict"], r["reason"] = (v["verdict"], v["reason"]) if v else ("cannot_tell", f"no answer of the review session ({err or 'nothing came back'})")
    doc["operations"], doc["cost_usd"] = rows, round(cost, 4) if asked else None
    doc["counts"] = {v: sum(r["verdict"] == v for r in rows) for v in VERDICTS}
    log(f"Compared with the real device: {summary(doc)} ({out.relative_to(p).as_posix()})")
    return done(None)


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    import run as FLOW
    p = Path(argv[0]).resolve()
    st = FLOW.status(p)
    doc = run(p, st["stages"]["system"].get("version"), st["model"])
    print(summary(doc))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
