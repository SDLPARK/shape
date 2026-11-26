from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cadkit import bbox as box  # noqa: E402
from check_cad import load  # noqa: E402


def placed(shape, pose):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Trsf

    t = gp_Trsf()
    t.SetValues(*[float(v) for row in pose[:3] for v in row])
    return BRepBuilderAPI_Transform(shape, t, True).Shape()


def apart(a: list, b: list, gap: float = 0.0) -> bool:
    return any(a[i] > b[i + 3] + gap or b[i] > a[i + 3] + gap for i in range(3))


def shared(a, b) -> float:
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    c = BRepAlgoAPI_Common(a, b)
    if not c.IsDone():
        raise RuntimeError("the common volume was not found")
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(c.Shape(), g)
    return g.Mass()


def routes(trace: Path | None) -> list:
    try:
        return [r for r in json.loads(Path(trace).read_text(encoding="utf-8")).get("routes") or [] if isinstance(r, dict)] if trace else []
    except (OSError, ValueError):
        return []


def run(spec: dict) -> dict:
    tol, out, parts, unread = float(spec.get("tolerance_mm3", 1.0)), [], {}, []

    def add(check, modules, status, reason, **more):
        out.append({"id": f"A{len(out) + 1:02d}", "check": check, "modules": modules, "status": status, "reason": reason, **more})

    for m in spec["modules"]:
        got = load(Path(m["step"])) if m.get("step") and Path(m["step"]).exists() else None
        if got is None:
            unread.append(m["id"])
            continue
        rows = []
        for name, shape in got:
            s = placed(shape, m["pose"])
            rows.append((name, s, box(s)))
        lo = [min(r[2][i] for r in rows) for i in range(3)]
        hi = [max(r[2][i + 3] for r in rows) for i in range(3)]
        parts[m["id"]] = {"rows": rows, "box": lo + hi}
    ids = [m["id"] for m in spec["modules"]]
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if a in unread or b in unread:
                add("solids_clear", [a, b], "unknown", f"the CAD of {' and '.join(x for x in (a, b) if x in unread)} could not be read")
                continue
            if apart(parts[a]["box"], parts[b]["box"]):
                add("solids_clear", [a, b], "pass", "the boxes of the two CADs do not meet", looked_at=0)
                continue
            hits, looked, failed = [], 0, 0
            for na, sa, ba in parts[a]["rows"]:
                if apart(ba, parts[b]["box"]):
                    continue
                for nb, sb, bb in parts[b]["rows"]:
                    if apart(ba, bb):
                        continue
                    looked += 1
                    try:
                        v = shared(sa, sb)
                    except Exception:  # noqa: BLE001
                        failed += 1
                        continue
                    if v > tol:
                        hits.append({"a": na, "b": nb, "volume_mm3": round(v, 1)})
            if hits:
                worst = max(hits, key=lambda h: h["volume_mm3"])
                add("solids_clear", [a, b], "fail", f"{len(hits)} pairs of solids of {a} and {b} share volume; the largest: {worst['a']} ({a}) and "
                    f"{worst['b']} ({b}), {worst['volume_mm3']} mm3", looked_at=looked, overlaps=sorted(hits, key=lambda h: -h["volume_mm3"])[:20])
            elif failed:
                add("solids_clear", [a, b], "unknown", f"{failed} of {looked} pairs of solids could not be compared", looked_at=looked)
            else:
                add("solids_clear", [a, b], "pass", f"{looked} pairs of solids whose boxes meet share no volume", looked_at=looked)
    drawn = {m["id"]: routes(m.get("trace")) for m in spec["modules"]}
    has_trace = {m["id"] for m in spec["modules"] if m.get("trace") and Path(m["trace"]).exists()}
    for c in spec.get("connections") or []:
        ends = [e.get("module") for e in (c.get("from") or {}, c.get("to") or {})]
        if len(ends) != 2 or not all(e in ids for e in ends) or ends[0] == ends[1]:
            continue
        seen = {e: [r for r in drawn[e] if r.get("connection") == c["id"]] for e in ends}
        no_record = [e for e in ends if e not in has_trace]
        missing = [e for e in ends if e in has_trace and not seen[e]]
        if missing:
            add("connection_ends", ends, "fail", f"{c['id']} ({c.get('kind')}, {ends[0]} to {ends[1]}) is not drawn as a route in {' and '.join(missing)}",
                connection=c["id"], redo=missing)
        elif no_record:
            add("connection_ends", ends, "unknown", f"{c['id']}: {' and '.join(no_record)} has no record of its lines", connection=c["id"])
        else:
            add("connection_ends", ends, "pass", f"{c['id']} is drawn in both modules", connection=c["id"])
            kinds = {e: sorted({str(r.get("kind")) for r in seen[e]}) for e in ends}
            wrong = [e for e in ends if c.get("kind") and c["kind"] not in kinds[e]]
            if wrong:
                add("connection_kind", ends, "fail", f"{c['id']} is a {c['kind']} line in the concept; " +
                    "; ".join(f"{e} draws it as {', '.join(kinds[e])}" for e in wrong), connection=c["id"], redo=wrong)
    redo = sorted({m for c in out if c["status"] == "fail" for m in (c.get("redo") or c["modules"])})
    return {"schema": "cadtwin.integration.v1", "checks": out, "failed": sum(c["status"] == "fail" for c in out),
            "unknown": sum(c["status"] == "unknown" for c in out), "modules_to_look_at": redo,
            "not_checked": ["a moving part of one module against another module (the system stage looks at motions)",
                            "whether the two ends of a connection can be plugged together (port types are words, not geometry)"]}


def main(argv) -> int:
    spec = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    res = run(spec)
    if len(argv) > 1:
        Path(argv[1]).write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(res['checks'])} checks across the modules: {res['failed']} failed, {res['unknown']} unknown"
          + (f"; to look at: {', '.join(res['modules_to_look_at'])}" if res["modules_to_look_at"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
