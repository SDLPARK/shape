"""The CAD stage asks for the words the agent gets."""
import json
import sys
from pathlib import Path

if sys.argv[1:2] == ["prompt"]:
    print(json.dumps({"ok": True, "text": (Path(__file__).parent / "prompt.md").read_text(encoding="utf-8")}))
else:
    print(json.dumps({"ok": False, "why": "this extension only gives the CAD agent a tool"}))
    sys.exit(1)
