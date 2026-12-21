"""Whether the licence of a robot's files lets a project that uses the robot be shared in public."""
from __future__ import annotations

import re

OPEN = re.compile(r"(Apache|BSD|MIT|CC0|CC[ -]BY|L?GPL|MPL)\b", re.I)
NONE = ("none", "not ", "unknown")


def why_private(robot: dict) -> str | None:
    """None when every licence robot.json records for the maker's description files (`license`, and `mesh_license` where the meshes have one of
    their own) is a known one that lets them be passed on; else why the robot is for private use only. What is not known counts as private."""
    files = [s for s in robot.get("sources") or [] if isinstance(s, dict) and "description" in str(s.get("what") or "")]
    said = [str(s.get(k) or "").strip() for s in files for k in ("license", "mesh_license") if k == "license" or k in s]
    if not said or any(not x or x.lower().startswith(NONE) for x in said):
        return "the maker's files carry no licence"
    return None if all(OPEN.match(x) for x in said) else "the maker's files carry no licence known to allow public sharing"
