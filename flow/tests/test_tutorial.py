"""The tutorial, the Korean pages and the short view (needs node): every phrase of the pages has Korean, the lesson names buttons that exist,
the practice sends nothing that runs or writes, and the short view has the buttons that the full view has."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

WEB = Path(__file__).resolve().parents[2] / "ui" / "web"
JS = r"""
const fs = require("fs"), vm = require("vm"), web = process.argv[2], src = (f) => fs.readFileSync(web + "/" + f, "utf8"), sent = [];
function page(lang, search) {
  const store = () => { const d = {}; return { getItem: (k) => (k in d ? d[k] : null), setItem: (k, v) => { d[k] = String(v); }, removeItem: (k) => { delete d[k]; } }; };
  const root = { lang: lang, hasAttribute: () => false, dataset: {}, classList: { add() {}, toggle() {} } };
  const w = { console, URL, URLSearchParams, Response, navigator: { language: lang }, location: { search: search || "", href: "http://127.0.0.1/" + (search || ""), origin: "http://127.0.0.1" },
    localStorage: store(), sessionStorage: store(), document: { documentElement: root, addEventListener() {}, querySelectorAll: () => [], getElementById: () => null, createElement: () => ({}) },
    setTimeout: () => 0, setInterval: () => 0, clearInterval() {}, clearTimeout() {}, MutationObserver: class { observe() {} }, HTMLDialogElement: class {},
    fetch: async (to, o) => { sent.push(((o || {}).method || "GET") + " " + to); return new Response(JSON.stringify({ project: { modules: [], stages: {}, todos: [] }, robots: [] })); } };
  w.window = w;
  w.sessionStorage.setItem("shape.lang", lang);
  return vm.createContext(w);
}
const run = (w, ...files) => files.forEach((f) => vm.runInContext(src(f), w, { filename: f }));
(async () => {
  const out = {}, w = page("ko");
  run(w, "ko_words.js", "ko.js");
  const K = w.SHAPE_KO, ko = w.SHAPE_UI.words.ko;
  out.blanks = Object.keys(K).filter((k) => (K[k].match(/\{\d\}/g) || []).some((x) => +x[1] < 1 || +x[1] > k.split("{}").length - 1));
  const said = /(?:\b(?:text|title|placeholder|label|"aria-label"): |notify\(|new Error\()"((?:[^"\\]|\\.)*)"(?=\s*[,})])/g;
  out.english = [];
  ["app.js", "brief.js", "problems.js", "robots.js", "views3d.js", "sim.js", "requirements.js", "options.js", "diagnosis.js", "scene3d.js", "render.js", "layout.js", "excerpt.js", "wiring.js", "extensions.js"].forEach((f) => { for (const m of src(f).matchAll(said)) {
    const t = JSON.parse('"' + m[1] + '"'); if (/[A-Za-z]{2,}[ ,]+[A-Za-z]{2,}/.test(t) && !/[가-힣]/.test(t) && !/^(Claude|Isaac Sim$)/.test(t) && ko(t) === t) out.english.push(f + ": " + t); } });
  ["Each change costs one agent session. It stops at $50.", "It stops at $50.", "3 recommended fixes to send", "2 findings failed.", "The run starts once 3 GB of memory is free. Close other programs.", "One round of fixes", "One round of fixes, waits until 3:10 PM",
    "Autopilot 1/3, waits for CAD files until 3:10 PM", "This starts an agent session for the CAD of M01.", "Recording takes about 3 min.", "Move M01, M02", "Move 2", "x (m) of M02",
    "Planning arm paths…", "drops 5 mm onto its seat", "2 flagged but dismissed by the review agent", "COBOTTA PRO 1300 (Not shareable, No motion data)", "DENSO, 1304 mm reach, 12 kg payload, Isaac Sim",
    "M02, M03 and your question. 120 files, 12.3 MB.", "We've included the manufacturers' CAD files for these parts: Motor, Drive. Please share the file privately and don't post it online.",
    "We filled in the holes and internal cavities of 43 parts.", "We represented these parts as boxes: Motor.", "We left out these parts because they aren't visible from the outside: Spring. Other parts' descriptions may still mention them.", "We couldn't fill in all the holes in these parts: Tube.", "we couldn't simplify the shapes in M01: no", "We hid these words: xArm 6 (3), M01 (2).", "These names from other parts of your project also appear in the names of the modules you're sharing, so they'll stay in the file: Capper, Dryer.", "please enter up to 50 words to hide, each at least two letters long", "These words are still in the file and are similar to the ones you hid: vials, capped. To hide any of them, please go back and add them to the list of words to hide.", "Planning arm paths…", "drops 5 mm onto its seat", "2 flagged but dismissed by the review agent", "COBOTTA PRO 1300 (Not shareable, No motion data)", "DENSO, 1304 mm reach, 12 kg payload, Isaac Sim",
    "Look at the CAD of M01 again: the CAD changed after it was accepted. Accept it as it is or ask for a change."].forEach((t) => { if (/[A-Za-z]{3,} [a-z]{2,}/.test(ko(t).replace(/Isaac Sim/g, ""))) out.english.push(t + " -> " + ko(t)); });

  // a tooltip of thousands of letters, as the verdict of a System has it, is read at once
  w.LONG = "Made, not verified: " + "S51 (fail): M03 asks of M01: the seats (S10.1 to S10.4) and the pedestal (S11 of M02) are 0.5 mm apart; ".repeat(330) + "timing was not run";
  try { vm.runInContext("SHAPE_UI.words.ko(LONG)", w, { timeout: 5000 }); out.stuck = false; } catch (e) { out.stuck = true; }

  // the lesson: the buttons it names are words of the pages, and its Korean names them as the pages do
  const pages = ["app.js", "brief.js", "chat_words.js", "lesson.js", "views3d.js", "index.html"].map(src).join("\n"), wrong = [];
  const lesson = (lang) => { const p = page(lang, "?practice=1"); run(p, "ko_words.js", "ko.js", "practice.js", "lesson.js"); return p; };
  const k = lesson("ko"), e = lesson("en"), kl = k.SHAPE_UI.lesson.steps, el = e.SHAPE_UI.lesson.steps, names = (t) => [...String(t).matchAll(/\[([^\]]+)\]/g)].map((x) => x[1]);
  run(w, "chat_words.js");
  const bot = w.SHAPE_CHAT_WORDS, own = (x) => bot.ko[Object.keys(bot.en).find((n) => bot.en[n] === x)] || ko(x);  // a button of the bot, or of the pages
  out.steps = [kl.length, el.length, kl.filter((s) => !/[가-힣]/.test(s.text)).length, el.filter((s) => /[가-힣]/.test(s.title + s.text)).length];
  el.forEach((s, i) => { const a = names(s.text), b = names(kl[i].text); a.forEach((x) => {
    if (!pages.includes(x)) wrong.push("no button " + x); else if (a.length === b.length && own(x) !== x && !b.includes(own(x).replace(/^‹ /, ""))) wrong.push(x + " is " + own(x) + ", the lesson says " + b.join(", ")); }); });
  out.names = wrong;
  out.long = kl.concat(el).filter((s) => (s.text.match(/[.!?](?=\s|$)/g) || []).length !== 1).map((s) => s.text);
  out.play = (src("lesson.js").match(/mission|미션|congratulations|축하|well done|cheer|완료했어요|성공했/gi) || []);
  out.hello = kl[0].title;
  const told = el.map((s) => s.title + " " + s.text).join("\n");
  out.untold = ["Workflow", "The helper", "[Design the concept]", "[Autopilot off]", "[Turn on]", "\"!\" appears", "[Show me]", "Concept details", "[Move to Detail]", "CAD details", "[Parts list (Excel)]", "Maker's CAD file",
    "[Add file]", "[Ask for the change]", "Interview", "[Approve]", "[Play]"].filter((x) => !told.includes(x));

  // the agent the lesson has the person choose, and the ways out of a page the lesson does not show
  out.agent = [src("lesson.js").match(/AGENT = "([^"]+)"/)[1], el.map((s) => s.text).join(" ").match(/Choose ([^.]+\.\d+)\./)[1]];
  out.led = el.filter((s) => /\.field$/.test(s.with || "")).map((s) => s.title);

  // the practice
  sent.length = 0;
  const ask = async (method, to, body) => (await e.fetch(to, { method: method, body: body && JSON.stringify(body) })).json();
  out.move = !!(await ask("POST", "/api/p/example/move", { places: [] })).error;
  out.arm = (await ask("POST", "/api/robots?name=a.zip")).id;
  out.file = [(await ask("POST", "/api/p/example/file?name=a.png")).files, (await ask("DELETE", "/api/p/example/file?name=a.png")).files];
  out.once = (await ask("POST", "/api/p/example/autopilot", { on: true, once: true })).on;
  await ask("POST", "/api/p/example/run", { stage: "concept", args: [] });
  await ask("GET", "/api/p/example");
  for (const [m, u] of [["POST", "/api/update"], ["POST", "/api/p/example/share"], ["DELETE", "/api/p/example"], ["PUT", "/api/p/example/ko"]]) await ask(m, u, {});
  out.sent = sent.filter((x) => !x.startsWith("GET "));

  // the button that takes one round of fixes, as the short view asks for it
  const s = page("en"), A = { S: { auto: { on: false } }, h: (tag, o) => o, busy: () => false, waitNote: () => "", stage: () => ({}) };
  s.SHAPE_UI = { app: A };
  run(s, "problems.js");
  const can = { key: "a", id: "PB01", fix: { stage: "cad", module: "M01", args: ["--reply", "x"], text: "x", paid: true } }, cannot = { key: "b", id: "PB02" };
  const seen = (auto, list) => { A.S.auto = auto; const b = s.SHAPE_UI.problems.once(list); return b ? b.text : null; }, off = { on: false };
  out.button = [seen(off, [can]), seen(off, [cannot]), seen(off, []), seen({ on: true }, [can]), seen(null, [can])];
  console.log(JSON.stringify(out));
  process.exit(0);
})();
"""

node = shutil.which("node")
if not node:
    print("SKIP node is not on this computer")
    print(json.dumps({"passed": 0, "total": 0}))
    sys.exit(0)
done = subprocess.run([node, "-", str(WEB)], input=JS, capture_output=True, text=True, encoding="utf-8")
if done.returncode:
    sys.exit(done.stderr[-2000:])
got = json.loads(done.stdout)
read = {f: (WEB / f).read_text(encoding="utf-8") for f in ("brief.js", "app.js", "views3d.js", "app.css")}
sys.path.insert(0, str(WEB.parents[1] / "flow"))
import models  # noqa: E402
checks = {
    "the lesson has the person choose the agent a new project starts with": (got["agent"] == [models.FIRST, {r[0]: r[1] for r in models.BUILT_IN}[models.FIRST]], got["agent"]),
    "what may be typed beside a step does not open another page": (not got["led"], got["led"]),
    "the practice takes a file and gives it back": (got["file"] == [["a.png"], []], got["file"]),
    "every phrase of the pages has Korean": (not got["english"], got["english"]),
    "a Korean phrase fills only the blanks its English has": (not got["blanks"], got["blanks"]),
    "a text of thousands of letters does not hold the page": (not got["stuck"], ""),
    "the lesson has the same steps in both languages": (got["steps"][0] == got["steps"][1] < 47 and got["steps"][2:] == [0, 0], got["steps"]),
    "the lesson goes through every part of SHAPE": (not got["untold"], got["untold"]),
    "each step says one sentence, without praise or a game": (not got["long"] and not got["play"] and got["hello"] == "안녕하세요, 저는 SHAPE 봇이에요", [got["long"], got["play"], got["hello"]]),
    "the lesson names the buttons as the pages do": (not got["names"], got["names"]),
    "the practice answers a move, an arm of one's own and one round of fixes by itself": (got["move"] and got["arm"] == "auto" and not got["once"], [got["move"], got["arm"], got["once"]]),
    "the practice sends nothing that runs, writes or costs": (not got["sent"], got["sent"]),
    "one round of fixes is offered when there is a fix to send and the autopilot is off": (got["button"] == ["Fix and check once", None, None, None, None], got["button"]),
    "the short view shows that button and the place of the module that is picked": (
        "U.problems.once(" in read["brief.js"] and "view3.place()" in read["brief.js"] and re.search(r"\bplace: \(\) =>", read["app.js"]) is not None, ""),
    "Move a module stands in the player, which the short view keeps": (
        '"Move a module"' in read["views3d.js"] and not re.search(r"\.brief[^{}]*\.player[^{}]*\{[^}]*display:\s*none", read["app.css"]), ""),
}
for name, (good, why) in checks.items():
    print("PASS " + name if good else f"FAIL {name}  [{json.dumps(why, ensure_ascii=False)}]")
print(json.dumps({"passed": sum(bool(x[0]) for x in checks.values()), "total": len(checks)}))
sys.exit(0 if all(x[0] for x in checks.values()) else 1)
