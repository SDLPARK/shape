(function () {
  "use strict";
  // The practice project of the tutorial (/?practice=1). The page is the real one; what it asks of the viewer is answered here, from
  // the example that comes with SHAPE, a stage at a time. No agent runs, nothing is written and nothing costs money. The state is kept
  // in this tab only. lesson.js leads the person through it.
  const U = window.SHAPE_UI = window.SHAPE_UI || {}, root = document.documentElement, KEY = "shape.practice", LATER = "shape.practice.later";
  const mine = () => { try { return JSON.parse(localStorage.getItem("shape.chat") || "{}"); } catch (e) { return {}; } };
  if (!new URLSearchParams(location.search).has("practice")) {
    // The first time on this computer the tutorial comes by itself.
    if (root.hasAttribute("data-new") && !mine().used && !navigator.webdriver && !sessionStorage.getItem(LATER)) location.replace("/?practice=1");
    return;
  }
  const ko = root.lang === "ko", NAME = "example", ASKED = "M04", GIVEN = "M02", real = window.fetch.bind(window);
  const FRESH = { at: 0, made: false, title: "", fields: {}, robots: null, files: [], concept: "idle", ok: {}, auto: false, cad: 0, redrawn: false, sim: "idle", system: "idle", get: "open", file: null, answers: {}, job: null, home: null, store: {} };
  let st = null;
  try { st = JSON.parse(sessionStorage.getItem(KEY) || "null"); } catch (e) { st = null; }
  st = Object.assign({}, FRESH, st || {});
  const save = () => sessionStorage.setItem(KEY, JSON.stringify(st));

  // What the page keeps in the browser goes into the practice, not among the person's own settings.
  if (!st.store["shape.chat"]) Object.assign(st.store, { "shape.chat": JSON.stringify({ lang: root.lang, used: true, model: "claude-sonnet-5-5", notify: false, icon: false }),
    "shape.chat.seen": "1", "shape.chat.made": "1", "shape.chat.next": "1", "shape.chat.version": new Date().toISOString().slice(0, 10) });
  const chat = JSON.parse(st.store["shape.chat"]);
  if (chat.lang !== root.lang) st.store["shape.chat"] = JSON.stringify(Object.assign(chat, { lang: root.lang }));
  Object.defineProperty(window, "localStorage", { configurable: true, value: {
    getItem: (k) => (k in st.store ? st.store[k] : null), setItem: (k, v) => { st.store[k] = String(v); save(); }, removeItem: (k) => { delete st.store[k]; save(); },
    clear: () => { st.store = {}; save(); }, key: (i) => Object.keys(st.store)[i] || null, get length() { return Object.keys(st.store).length; } } });
  // A dialog of the page stays under the words of the lesson.
  HTMLDialogElement.prototype.showModal = function () { this.show(); };

  // ---- the work of the agents, in seconds ----
  const TAKES = { concept: 6, cad: 9, fix: 5, sim: 6, submit: 4, system: 5 }, CADS = 5;
  function start(stage, module, args) {
    const reply = args[0] === "--reply", kind = stage === "cad" && reply ? "fix" : stage === "sim" && args[0] === "--submit" ? "submit" : stage;
    st.job = { kind: kind, stage: stage, module: module || null, since: Date.now(), ends: Date.now() + TAKES[kind] * 1000 };
    save();
  }
  function run(stage, module, args) {
    if (args[0] === "--proceed") { st.ok[stage] = true; save(); if (stage === "concept" && st.auto) start("cad", null, []); return; }
    if (stage === "system" || /^The maker's CAD files/.test(args[1])) return;  // the bot sends a file by itself, and here it is in already
    start(stage, module, args);
  }
  function tick() {
    const j = st.job;
    if (j && Date.now() >= j.ends) {
      st.job = null;
      if (j.kind === "concept") st.concept = "done";
      if (j.kind === "cad") st.cad = CADS;
      if (j.kind === "fix" && st.get === "queued") { st.get = "sent"; st.auto = false; } else if (j.kind === "fix") st.redrawn = true;
      if (j.kind === "sim") st.sim = "asks";
      if (j.kind === "submit") { st.sim = "done"; start("system", null, []); }
      if (j.kind === "system") st.system = "done";
    } else if (j && j.kind === "cad") st.cad = Math.min(CADS - 1, Math.floor((Date.now() - j.since) / (TAKES.cad * 1000) * CADS));
    if (!st.job && st.auto && st.ok.concept && st.cad < CADS) start("cad", null, []);
    if (!st.job && st.get === "queued") start("cad", GIVEN, ["--reply"]);
    save();
  }
  const job = () => (st.job ? { running: true, project: NAME, stage: st.job.stage, module: st.job.module, since: st.job.since, exit: null, result: null, tail: [] } : { running: false, exit: null, result: null, tail: [] });
  const auto = () => ({ on: st.auto, cycles: 3, used: 0, cap_usd: 50, cad_wait_h: 12, cad_until: st.auto && !st.job && st.cad === CADS && st.get !== "sent" ? Date.now() / 1000 + 12 * 3600 : null });
  const input = () => ({ fields: st.fields, files: st.files, robots: st.robots, robot_files: [] });

  let base = null;
  const example = () => (base = base || real("/api/p/" + NAME).then((r) => r.json()));
  function todos(P, b) {
    const m = P.modules.filter((x) => x.id === ASKED)[0];
    if (st.job) return [];
    if (st.concept === "done" && !st.ok.concept) return [{ kind: "proceed", stage: "concept", module: null, text: "Read the concept, then press Accept.", files: {} }];
    if (st.cad === CADS && st.get === "sent" && !st.ok.cad) return [{ kind: "proceed", stage: "cad", module: GIVEN, text: "Look at the CAD, then press Accept.", files: {} }];
    if (st.sim === "asks") return [{ kind: "answers", stage: "sim", module: ASKED, text: "The agent asks you about this model.", files: { kinematics: m.sim.kinematics, dynamics: m.sim.dynamics } }];
    return st.system === "done" ? b.project.todos.filter((t) => t.kind === "isaac") : [];
  }
  async function project() {
    const b = await example(), P = JSON.parse(JSON.stringify(b.project)), idle = { status: "idle" };
    tick();
    const drawn = (i) => i < st.cad, S = P.stages, requirements = P.requirements;
    P.title = st.title;
    P.running = st.job ? { stage: st.job.stage, module: st.job.module } : null;
    if (st.concept !== "done") S.concept = { status: st.concept };
    P.modules = st.concept !== "done" ? [] : P.modules.map((m, i) => {
      const sim = m.sim;
      if (!drawn(i)) m.cad = { status: st.job && st.job.stage === "cad" && i === st.cad ? "running" : "idle" };
      m.sim = st.sim === "done" || (st.sim === "asks" && m.id !== ASKED) ? sim : st.sim === "asks" ? { status: "waiting", round: "1", kinematics: sim.kinematics, dynamics: sim.dynamics } : idle;
      return m;
    });
    if (st.cad < CADS) S.cad = { status: st.cad || (st.job || {}).stage === "cad" ? "running" : "idle" };
    if (st.sim !== "done") S.sim = { status: st.sim === "asks" ? "waiting" : "idle" };
    if (st.system !== "done") S.system = { status: "idle", isaac: { status: "idle" } };
    P.requirements = st.system === "done" ? requirements : null;
    P.todos = todos(P, b);
    P.todo = P.todos[0] || null;
    return { project: P, input: input(), job: job(), example: false, received: null, autopilot: auto(), did: [], machine: null, live: { running: [], stall_min: 90, quiet_min: 15 }, agent: b.agent, extensions: null };
  }

  // The one part of the practice that only the person can bring: a motor whose maker's file is a file of the tutorial.
  const parts = () => ({ folder: "input/vendor", parts: st.cad < CADS ? [] : [{ key: "practice-motor", module: GIVEN, part: "P60", name: "Lift motor", maker: "Practice Motors", product: ko ? "연습용 모터" : "Practice motor", number: "PM-42", group: "practice-motor", unit: "1",
    url: null, page: "maker", link: "/web/practice/PM-42.step", note: null, unseen: null, why: null, file: st.file, state: st.get, late: false, core: true }] });
  const WRITTEN = ko ? {
    space: "- 평평한 실험대 하나, 가로 1500 mm, 세로 900 mm\n- 실험대 위로 900 mm까지 사용 가능\n- 뒤쪽은 벽이라 앞쪽에서만 접근 가능",
    budget: "- 최대 7,500만 원\n- 구매 장비, 제작 부품, 제어 부품 모두 포함",
    power: "- 단상 220 V, 60 Hz\n- 로봇 팔을 포함해 최대 3 kW",
    safety: "- 후드 없는 실내 실험대, 20~25 °C\n- 에탄올은 불이 잘 붙으므로 열원과 불꽃에서 멀리 둠\n- 비상 정지 단추는 앞쪽에서 누를 수 있어야 함" } : {
    space: "- One flat bench, 1500 mm wide and 900 mm deep\n- 900 mm of height above the bench\n- The back is a wall; people reach in from the front only",
    budget: "- Upper limit US$ 75,000\n- Covers bought equipment, made parts and control parts",
    power: "- Single phase 220 V, 60 Hz\n- At most 3 kW, the robot arm included",
    safety: "- Open bench, 20 to 25 °C, no fume hood\n- Ethanol is flammable: keep it from heat and sparks\n- The emergency stop can be reached from the front" };
  const said = () => (st.concept === "idle" ? { fields: WRITTEN, cost_usd: 0,
    answer: ko ? "빈칸 네 개를 채웠습니다. 사실과 다른 부분만 고쳐 주세요." : "I filled in the four empty boxes. Change what does not fit your lab." }
    : { cost_usd: 0, answer: ko ? "연습 중에는 정해진 답만 드립니다. 튜토리얼을 마치면 무엇이든 물어보세요." : "This is practice, so I give set answers. After the tutorial, ask me anything." });

  async function api(method, p, body, url) {
    const [what, name, act] = p, get = method === "GET";
    if (what === "projects") {
      if (!get) { st.made = true; st.title = body.name || "Practice"; save(); return { name: NAME }; }
      tick();
      return { projects: st.made ? [{ name: NAME, title: st.title, example: false }] : [], job: job(), parallel: CADS, machine: null, flow: true, remove: false, share: false, hub: null };
    }
    if (what === "bot") {
      if (!get) await real("/api/bot", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body.lang && Object.keys(body).length === 1 ? body : {}) }).catch(() => null);
      return JSON.parse(st.store["shape.chat"]);
    }
    if (what === "robots" && !get) return Object.assign(await real("/api/robots").then((r) => r.json()), { id: "auto" });
    if (what === "downloads") return { files: [], now: Date.now() / 1000, folder: "" };
    if (what !== "p") return get ? undefined : {};
    if (!act) return get ? project() : {};
    if (act === "input") { st.fields = body; save(); return input(); }
    if (act === "file") {
      const file = url.searchParams.get("name");
      st.files = st.files.filter((n) => n !== file).concat(method === "POST" ? [file] : []);
      save();
      return input();
    }
    if (act === "robots" && !get) { st.robots = body; save(); return input(); }
    if (act === "run") { run(body.stage, body.module, body.args || []); return job(); }
    if (act === "move") return { error: ko ? "연습에서는 모듈을 옮기지 않습니다." : "Modules stay where they are in this practice." };
    if (act === "layout" || act === "size") return { refused: true, error: ko ? "연습에서는 장비를 배치하지 않습니다." : "Equipment is not placed in this practice." };
    if (act === "autopilot") { if (body.once) start("system", null, []); else if ("on" in body) st.auto = !!body.on; tick(); return auto(); }
    if (act === "chat") { await new Promise((r) => setTimeout(r, 1500)); return said(); }
    if (act === "answers") { Object.values(body.files || {}).forEach((rows) => rows.forEach((r) => { st.answers[r.id] = r.answer; })); save(); return {}; }
    if (act === "wiring") return {};  // the example shows its finished CAD, not what is drawn so far
    if (act === "pages") return parts();
    if (act === "vendor") { st.file = url.searchParams.get("name"); st.get = "added"; save(); return parts(); }
    if (act === "get") { if (!get && body.use) { st.get = "queued"; tick(); } return parts(); }
    return get ? undefined : {};
  }
  // Two questions of the interview are left for the person: the example has their answers.
  function asked(doc) {
    let left = 1;
    doc.questions = doc.questions.filter((q) => q.answer !== "");
    (doc.questions || []).forEach((q) => {
      q.seen = false;
      if (!left || (doc.part === "kinematics" ? q.id !== "up_axis" : q.kind !== "choice")) return;
      left -= 1;
      q.proposed = null; q.answer = ""; q.text = ""; q.current = null;
    });
    (doc.questions || []).forEach((q) => { if (q.id in st.answers) q.answer = st.answers[q.id]; });
    return doc;
  }
  const reply = (d, status) => new Response(JSON.stringify(d), { status: status || 200, headers: { "Content-Type": "application/json" } });
  window.fetch = async (to, o) => {
    const url = new URL(typeof to === "string" ? to : to.url, location.href), p = url.pathname.split("/").filter(Boolean).map(decodeURIComponent), method = ((o || {}).method || "GET").toUpperCase();
    if (url.origin !== location.origin) return real(to, o);
    if (p[0] === "api") {
      let body = {};
      try { body = typeof (o || {}).body === "string" ? JSON.parse(o.body) : {}; } catch (e) { body = {}; }
      const got = await api(method, p.slice(1), body, url);
      if (got !== undefined) return reply(got, got.refused ? 409 : 200);
    }
    if (p[0] === "f" && /^(kinematics|dynamics)\.json$/.test(p[p.length - 1]) && st.sim === "asks") return reply(asked(await (await real(to, o)).json()));
    return real(to, o);
  };
  U.practice = { st: st, save: save, real: real, leave: (to) => { sessionStorage.removeItem(KEY); sessionStorage.setItem(LATER, "1"); location.href = to || "/"; },
    done: () => real("/api/bot", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ lang: root.lang, used: true, tutorial: true }) }).catch(() => null) };
})();
