"""Show me: the hand of the helper points at the box of a page that draws itself again while its files arrive, and stays on it (needs node)."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

CHAT = (Path(__file__).resolve().parents[2] / "ui" / "web" / "chat.js").read_text(encoding="utf-8")
CODE = CHAT[CHAT.index("  // ---- show the next button ----"):CHAT.index("  // ---- the maker's CAD files")]
JS = r"""
let time = 0, jobs = [], n = 0;
const at = (f, ms, every) => { jobs.push({ id: ++n, f: f, t: time + (ms || 0), every: every }); return n; };
const drop = (id) => { jobs = jobs.filter((j) => j.id !== id); };
const until = (end) => {
  for (;;) {
    const j = jobs.filter((x) => x.t <= end).sort((a, b) => a.t - b.t || a.id - b.id)[0];
    if (!j) break;
    time = j.t; drop(j.id);
    if (j.every) jobs.push(Object.assign(j, { t: time + j.every }));
    j.f();
  }
  time = end;
};
const el = (tag, name, x) => { const c = new Set(); return { tagName: tag, name: name, x: x, isConnected: true, offsetParent: {}, value: "", textContent: name, disabled: false, style: {},
  classList: { add: (k) => c.add(k), remove: (k) => c.delete(k), contains: (k) => c.has(k) }, focus() {}, scrollIntoView() {}, addEventListener() {}, remove() { hands = hands.filter((h) => h !== this); },
  getBoundingClientRect() { return this.isConnected ? { left: this.x, top: 100, bottom: 150, width: 40 } : { left: 0, top: 0, bottom: 0, width: 0 }; } }; };
let hands = [], shown = [], said = [];
const draw = (...els) => { shown.forEach((e) => { e.isConnected = false; }); shown = els; };
const root = { dataset: {} }, S0 = { view: "input", module: null };
const view = { querySelectorAll: (q) => q === "button" ? shown.filter((e) => e.tagName === "BUTTON") : [], querySelector: (q) => shown.filter((e) => e.tagName === "TEXTAREA")[0] || null };
const document = { documentElement: root, body: { appendChild: (h) => hands.push(h) }, getElementById: () => view,
  querySelectorAll: (q) => q === ".chat-point" ? shown.filter((e) => e.classList.contains("chat-point")) : hands.slice() };
let open = () => {};
const app = { go: (v, m) => { S0.view = v; S0.module = m; delete root.dataset.ready; draw(); open(); }, changeBox: () => shown.filter((e) => e.tagName === "TEXTAREA")[0] || null };
const LABELS = { proceed: ["Accept"], reply: ["Send"], review: ["Accept as it is", "Send"] };
const point = new Function("document", "S", "A", "LABELS", "U", "say", "w", "btn", "cubie", "setTimeout", "setInterval", "clearTimeout", "clearInterval", "requestAnimationFrame", "Date", CODE + "\nreturn point;")(
  document, () => S0, () => app, LABELS, { words: { label: (b) => b.textContent } }, (t) => said.push(t), (k) => k, el("BUTTON", "helper", 900), () => el("SPAN", "hand", 0), at, (f, ms) => at(f, ms, ms), drop, drop, (f) => f(), { now: () => time });
const now = () => { const e = shown.filter((x) => x.classList.contains("chat-point"))[0]; return e ? e.name + (hands.length === 1 && parseFloat(hands[0].style.left) === e.x + 20 - 14 ? "" : " without the hand") : null; };
const out = {};

open = () => { at(() => draw(el("TEXTAREA", "box 1", 10)), 250); at(() => draw(el("TEXTAREA", "box 2", 20)), 500); at(() => { draw(el("TEXTAREA", "box 3", 30)); root.dataset.ready = "cad"; }, 1300); };
point({ stage: "cad", module: "M01", kind: "change" });
until(3000); out.drawn = now();
draw(el("TEXTAREA", "box 4", 40)); until(5000); out.again = now();
until(14000); out.ended = [now(), hands.length, jobs.length];

open = () => { at(() => { draw(el("TEXTAREA", "late", 50)); root.dataset.ready = "cad"; }, 9000); };
point({ stage: "cad", module: "M02", kind: "change" }); until(time + 8000); out.waits = [now(), said.slice()];
until(time + 3000); out.late = now();
app.go("sim", null); until(time + 3000); out.left = [now(), said.slice()];

open = () => { at(() => { root.dataset.ready = "sim"; }, 300); };
point({ stage: "sim", module: "M01", kind: "change" }); until(time + 6000); out.none = said.slice();

said = []; open = () => { const other = el("BUTTON", "Play", 60); other.classList.add("primary"); at(() => draw(other), 100); at(() => { draw(other, el("BUTTON", "Accept", 70)); root.dataset.ready = "cad"; other.isConnected = true; }, 1500); };
point({ stage: "cad", module: "M03", kind: "proceed" }); until(time + 3500); out.button = now();

open = () => {}; draw(el("TEXTAREA", "box", 80)); S0.view = "cad"; S0.module = "M01"; root.dataset.ready = "cad";
point({ stage: "cad", module: "M01", kind: "change" }); until(time + 4000); point({ stage: "cad", module: "M01", kind: "change" }); until(time + 5000); out.twice = now();
until(time + 5000); point({ stage: "cad", module: "M01", kind: "change" }); S0.module = "M02"; until(time + 3000); out.module = now();
console.log(JSON.stringify(out));
"""
node = shutil.which("node")
if not node:
    print("SKIP node is not on this computer")
    print(json.dumps({"passed": 0, "total": 0}))
    sys.exit(0)
done = subprocess.run([node, "-"], input=f"const CODE = {json.dumps(CODE)};\n{JS}", capture_output=True, text=True, encoding="utf-8", timeout=60)
if done.returncode:
    sys.exit(done.stderr[-2000:])
got = json.loads(done.stdout)
CHECKS = [("on a page that draws itself three times, the hand ends on the box that is there", got["drawn"] == "box 3"),
          ("when the page is drawn again while the hand points, it goes to the new box", got["again"] == "box 4"),
          ("the pointing ends by itself and leaves nothing behind", got["ended"] == [None, 0, 0]),
          ("a page that takes long is waited for, without a word that the box is gone", got["waits"] == [None, []] and got["late"] == "late"),
          ("when the person opens another page meanwhile, it stops without a word", got["left"] == [None, []]),
          ("a page that is drawn and has no such box is told", got["none"] == ["typedGone"]),
          ("while the page still loads, the button of the step is waited for, not another one", got["button"] == "Accept"),
          ("asked twice, the box stays marked until the second pointing ends", got["twice"] == "box"),
          ("when the person opens another module meanwhile, nothing of that module is pointed at", got["module"] is None)]
passed = 0
for name, ok in CHECKS:
    passed += ok
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  got {got}"))
print(json.dumps({"passed": passed, "total": len(CHECKS)}))
sys.exit(0 if passed == len(CHECKS) else 1)
