(function () {
  "use strict";
  // The lesson of the tutorial: the bot leads through a practice project (practice.js). One thing at a time: the light falls on what to
  // press, the rest of the page is held, and the lesson goes on by itself once it is done.
  const U = window.SHAPE_UI, X = U.practice;
  if (!X) return;
  const st = X.st, h = (...a) => U.app.h(...a), S = () => U.app.S, ko = document.documentElement.lang === "ko", T = (k, e) => (ko ? k : e);
  const $ = (q) => [].filter.call(document.querySelectorAll(q), (e) => e.offsetParent !== null || e.getClientRects().length)[0] || null;
  const named = (host, ...words) => [].filter.call(document.querySelectorAll(host + " button"), (b) => words.indexOf(U.words.label(b)) >= 0 && b.offsetParent)[0] || null;
  const go = (view, module) => () => { if (S().view !== view || (module && S().module !== module)) U.app.go(view, module || null); };
  const put = (el, text) => { el.value = text; ["input", "change"].forEach((k) => el.dispatchEvent(new Event(k, { bubbles: true }))); el.focus(); };
  const chatOpen = () => !document.getElementById("chat").hidden, chatShut = () => U.chat.close();
  const brief = () => U.brief.set(false), chat = (to) => () => U.chat.open(to), press = (q) => () => { const e = $(q); if (e) e.click(); };
  const news = () => $("#chat .news:not(.done)") || ($("#chat .seg .chat-alert") || { parentNode: $("#chat") }).parentNode, rail = (n) => $("#rail button:nth-child(" + n + ")"), cad = go("cad", "M02"), files = () => U.chat.files();
  const AGENT = "claude-opus-5-6", agent = () => $("dialog .field:has(select)");
  let pressed = {};
  const FLOW = T("바이알 4개에 에탄올을 넣고 분말을 녹입니다.\n1. 바이알 뚜껑을 엽니다.\n2. 에탄올 10 mL를 넣습니다.\n3. 분말 0.1~1.5 g을 달아 넣습니다.\n4. 뚜껑을 닫고 다 녹을 때까지 섞습니다.\n5. 랙의 제자리에 놓습니다.\n로봇 팔이 바이알을 옮깁니다.",
    "Dissolve powder in ethanol in four vials.\n1. Take the cap off a vial.\n2. Add 10 mL of ethanol.\n3. Weigh 0.1 to 1.5 g of powder and add it.\n4. Cap the vial and mix until all is dissolved.\n5. Put it back into its place in the rack.\nA robot arm moves the vials.");
  const ASK = T("나머지 칸을 채워 줘. 예산은 7,500만 원이고 실험대 하나를 쓸 거야.", "Fill in the other boxes. The budget is 75,000 dollars and I have one bench.");
  const FIX = T("그리퍼가 뚜껑을 잡을 때 옆 부품과 5 mm 이상 떨어지게 해 줘.", "Leave at least 5 mm to the parts beside it when the gripper takes the cap.");

  // A step: `at` what to press or look at, `with` what else may be pressed, `done` when it goes on by itself (without it: a Next button),
  // `show` what brings it back when it is not on the screen, `skip` when there is nothing to say, `fill` words the lesson can type for the person, `help` what it can do for them after a while.
  const STEPS = [
    { title: T("안녕하세요, 저는 SHAPE 봇이에요", "Hello, I am the SHAPE helper"), text: T("비용 없이 연습용 실험실을 하나 만들어 봅니다.", "Let's build a practice lab for free."), lang: true, next: T("시작하기", "Start") },
    { at: () => $(".starts .start"), title: T("새 프로젝트", "New project"), text: T("[새 자율 실험실 만들기]를 누르세요.", "Press [Build a new SDL]."), done: () => !!$("dialog form") },
    { show: press(".starts .start"), enter: () => { const e = $("dialog select"); if (e) e.focus(); }, at: agent, title: T("에이전트", "Agent"), text: T("Claude Opus 5.6을 고르세요.", "Choose Claude Opus 5.6."), done: () => st.made || ($("dialog select") || {}).value === AGENT },
    { show: press(".starts .start"), at: () => $("dialog .agent-with .row") || agent(), skip: () => !$("dialog .agent-with .row"), title: T("함께 켜지는 기능", "Comes with this agent"), text: T("이 에이전트를 고르면 이 기능으로 상세 설계(CAD)를 진행합니다.", "With this agent, the detail design (CAD) is done with this tool.") },
    { show: press(".starts .start"), at: () => $("dialog"), title: T("프로젝트 이름", "Project name"), text: T("이름을 적고 [만들기]를 누르세요.", "Type a name and press [Create]."), fill: [() => $("dialog input[type=text]"), T("내 첫 실험실", "My first lab")], done: () => st.made && !$("dialog") },

    { enter: go("input"), at: () => $(".field[data-key=workflow]"), title: T("실험 순서", "Workflow"), text: T("무엇을 얼마나, 어떤 순서로 할지 적으세요.", "Write what to do, how much and in which order."),
      fill: [() => $(".field[data-key=workflow] textarea"), FLOW], done: () => ((S().input || {}).fields || {}).workflow && S().input.fields.workflow.length >= 30 },
    { at: () => $("#chat-btn"), title: T("봇의 도움", "The helper"), text: T("봇을 눌러 나머지 칸을 채우세요.", "Press the helper to fill in the other boxes."), done: chatOpen },
    { show: chat("talk"), at: () => $("#chat"), side: "left", title: T("봇에게 부탁하기", "Ask the helper"), text: T("원하는 내용을 적고 [보내기]를 누르세요.", "Write what you want and press [Send]."), fill: [() => $("#chat footer textarea"), ASK], done: () => !!((S().input || {}).fields || {}).budget },
    { enter: chatShut, at: () => $(".v-input footer button.primary"), with: ".v-input .field textarea", title: T("다음 단계", "Next stage"), text: T("채운 내용을 확인하고 [콘셉트 설계 시작]을 누르세요.", "Check what was filled in and press [Design the concept]."), done: () => !!$("dialog.pick") || !!st.job || st.concept === "done" },
    { show: press(".v-input footer button.primary"), at: () => $("dialog.pick"), title: T("로봇 선택", "Robot"), text: T("정해 둔 로봇이 없으면 [콘셉트 설계 시작]을 누르세요.", "If you have no robot in mind, press [Design the concept]."), done: () => !!st.job || st.concept === "done" },

    { at: () => rail(2), wait: true, title: T("콘셉트 설계 중", "Designing the concept"), text: T("실제로는 한두 시간 걸립니다.", "This normally takes an hour or two."), done: () => st.concept === "done" && S().view === "concept" && !!$("svg.plan") },
    { at: () => $(".v-concept>.box"), title: T("배치도", "Layout"), text: T("모듈을 하나 누르세요.", "Press a module."), done: () => !!S().module },
    { at: () => $(".v-concept>.stack"), title: T("콘셉트 정보", "Concept details"), text: T("모듈의 역할, 비용, 전력을 보고 [자세히 보기]를 누르세요.", "See what the module does, its cost and power, then press [Move to Detail]."), done: () => U.brief.detail() },
    { at: () => $(".v-concept>.stack"), title: T("자세히 보기", "Detail"), text: T("탭을 살펴보고 [요약으로]를 누르세요.", "Check the tabs, then press [Back to the summary]."), done: () => !U.brief.detail() },

    { at: () => $("#chat-btn"), title: T("! 알림", "The \"!\""), text: T("!가 보이면 봇을 누르세요.", "When \"!\" appears, press the helper."), done: chatOpen },
    { show: chat("news"), at: news, side: "left", title: T("할 일 확인", "To do"), text: T("알림을 열고 [보여 주기]를 누르세요.", "Open the alert and press [Show me]."), done: () => pressed.show },
    { enter: () => { chatShut(); go("concept")(); }, show: go("concept"), at: () => named(".v-concept footer", "Accept"), title: T("콘셉트 승인", "Accept the concept"), text: T("[승인]을 누르세요.", "Press [Accept]."), done: () => !!st.ok.concept },

    { at: () => $("#autopilot"), title: T("Autopilot", "Autopilot"), text: T("[Autopilot 꺼짐]을 눌러 승인을 맡기세요.", "Press [Autopilot off] to let it accept for you."), done: chatOpen },
    { show: press("#autopilot"), at: () => $("#chat"), side: "left", title: T("Autopilot 켜기", "Turn on Autopilot"), text: T("비용 한도를 정하고 [켜기]를 누르세요.", "Set the cost limit and press [Turn on]."), done: () => st.auto },
    { enter: () => { chatShut(); U.app.go("cad", null); }, at: () => rail(3), wait: true, title: T("CAD 그리는 중", "Drawing the CAD"), text: T("실제로는 몇 시간 걸립니다.", "This normally takes a few hours."), done: () => st.cad === 5 && !!$("#chat-btn .chat-alert.red") },

    { at: () => $("#chat-btn"), title: T("빨간 !", "A red \"!\""), text: T("Autopilot이 대신할 수 없는 일이니 봇을 누르세요.", "Autopilot cannot do this one: press the helper."), done: () => chatOpen() || !!$("dialog.get-list") },
    { show: chat("news"), at: news, side: "left", title: T("제조사 CAD 파일", "Maker's CAD file"), text: T("알림을 열고 [부품 보기]를 누르세요.", "Open the alert and press [View parts]."), help: [T("대신 열기", "Open it for me"), files], done: () => !!$("dialog.get-list") },
    { show: files, enter: chatShut, at: () => $("dialog.get-list a[href]"), with: "dialog.get-list a[href]", title: T("파일 받기", "Get the file"), text: T("링크를 눌러 PM-42.step을 받으세요.", "Press the link to download PM-42.step."), done: () => pressed.link },
    { show: files, at: () => $("dialog.get-list td button"), title: T("파일 넣기", "Add the file"), text: T("[파일 추가]를 누르고 받은 파일을 고르세요.", "Press [Add file] and choose the file you downloaded."), help: [T("대신 넣기", "Add it for me"), give], done: () => !!st.file && !!$("dialog.get-list .get-ok") },
    { show: files, at: () => $("dialog.get-list .row button.primary"), title: T("파일 적용", "Use the file"), text: T("[계속]을 누르세요.", "Press [Continue]."), done: () => st.get === "queued" || st.get === "sent" },
    { at: () => rail(3), wait: true, title: T("CAD에 파일 넣는 중", "Putting the file into the CAD"), text: T("이제 Autopilot을 끄고 직접 이어 갑니다.", "Autopilot is off, so you continue by hand."), done: () => st.get === "sent" && !st.job && U.app.todos().length > 0 },

    { show: brief, enter: () => { chatShut(); if (S().view !== "cad" || S().module) U.app.go("cad", null); }, at: () => $(".brief-view .list [data-module=M02]"), title: T("CAD 확인", "Check the CAD"), text: T("M02를 누르세요.", "Press M02."), done: () => S().module === "M02" },
    { show: cad, at: () => $(".v-cad>.box"), title: T("3D 보기", "3D view"), text: T("끌어서 돌리고 부품을 눌러 보세요.", "Drag to turn it and press a part.") },
    { show: () => { cad(); brief(); }, enter: cad, at: () => ($(".brief-view a.bom") ? $(".brief-view") : $(".to-detail")), with: ".v-cad>.box:nth-child(2)>:not(footer)", title: T("CAD 정보", "CAD details"), text: T("빨간 글씨를 확인하고 [부품 목록 (엑셀)]을 누르세요.", "Check the red text and press [Parts list (Excel)]."), done: () => pressed.bom },
    { show: cad, enter: cad, at: () => $(".v-cad>.box:nth-child(2)>footer textarea") && $(".v-cad>.box:nth-child(2)>footer"), title: T("수정 요청", "Ask for a change"), text: T("고칠 점을 적고 [수정 요청 보내기]를 누르세요.", "Write what to change and press [Ask for the change]."), fill: [() => $(".v-cad>.box:nth-child(2)>footer textarea"), FIX], done: () => (st.job || {}).kind === "fix" || st.redrawn },
    { at: () => rail(3), wait: true, title: T("CAD 고치는 중", "Changing the CAD"), text: T("고친 뒤 다시 검사합니다.", "It is checked again after the change."), done: () => st.redrawn && !st.job && !!named(".v-cad footer", "Accept") },
    { show: cad, at: () => named(".v-cad footer", "Accept"), title: T("CAD 승인", "Accept the CAD"), text: T("[승인]을 누르세요.", "Press [Accept]."), done: () => !!st.ok.cad },

    { show: go("sim"), at: () => (S().view === "sim" ? named(".v-sim", "Convert all") : rail(4)), title: T("시뮬레이션", "Simulation"), text: T("[시뮬레이션]을 열고 [모두 바꾸기]를 누르세요.", "Open [Simulation] and press [Convert all]."), done: () => (st.job || {}).stage === "sim" || st.sim !== "idle" },
    { at: () => rail(4), wait: true, title: T("질문 준비 중", "Preparing the questions"), text: T("에이전트가 CAD를 읽고 있습니다.", "The agent is reading the CAD."), done: () => st.sim === "asks" && S().view === "sim" && U.app.modules().some((m) => (m.sim || {}).status === "waiting") },
    { show: go("sim"), at: () => $(".v-sim .list li[data-module=M04]"), title: T("시뮬레이션 인터뷰", "Interview"), text: T("M04를 눌러 질문을 보세요.", "Press M04 to see the questions."), done: () => S().module === "M04" || !!$(".v-sim .q") },
    { show: go("sim", "M04"), at: () => $(".v-sim>.box:nth-child(3)"), side: "left", title: T("질문에 답하기", "Answer the questions"), text: T("[+Z]와 [모터로 움직임]을 고르고 [승인]을 누르세요.", "Choose [+Z] and [actuated], then press [Approve]."), done: () => st.sim === "done" || (st.job || {}).kind === "submit" },
    { at: () => rail(5), wait: true, title: T("모듈 합치는 중", "Putting the modules together"), text: T("실험 순서대로 움직여 봅니다.", "The workflow is run through."), done: () => st.system === "done" && !st.job },

    { show: go("system"), at: () => (S().view === "system" ? $(".player button") : rail(5)), with: ".player", title: T("시스템", "System"), text: T("[시스템]을 열고 [재생]을 누르세요.", "Open [System] and press [Play]."), done: () => pressed.play },
    { end: true, title: T("튜토리얼을 마쳤습니다", "Tutorial complete"), text: T("막히면 봇에게 물어보세요.", "Ask the helper when you are stuck.") }];

  async function give() {
    const row = (await (await fetch("/api/p/example/get")).json()).parts[0], file = await (await X.real("/web/practice/PM-42.step")).blob();
    const input = $("dialog.get-list td button").parentNode.querySelector("input[type=file]"), box = new DataTransfer();
    box.items.add(new File([file], row.number + ".step"));
    input.files = box.files;
    input.dispatchEvent(new Event("change"));
  }

  // ---- the card and the light ----
  let card = null, hole = null, step = null, since = 0, seen = null, passing = false, drawn = -1, lost = 0;
  // A dialog the person opened on the way (a render, a video). It can be used like everywhere, and it closes when the lesson goes on.
  const extra = () => { const d = $("dialog[open]"), el = step.at && step.at(); return d && el && !d.contains(el) && !el.contains(d) ? d : null; };
  const words = (t) => t.split("\n").map((l) => h("p", {}, l.split(/(\[[^\]]+\])/).map((x) => (/^\[.*\]$/.test(x) ? h("b", { class: "ui", text: x.slice(1, -1) }) : x))));
  const button = (text, fn, cls) => h("button", { type: "button", class: cls || "", text: text, onclick: fn });
  function draw() {
    step = STEPS[st.at] || STEPS[STEPS.length - 1];
    since = Date.now();
    passing = false;
    lost = 0;
    if (step.enter && drawn !== st.at) step.enter();
    drawn = st.at;
    card.textContent = "";
    card.className = "lesson" + (step.at ? "" : " middle") + (step.end ? " end" : "");
    card.append(h("progress", { max: STEPS.length - 1, value: st.at, "aria-label": T("진행", "Progress") }),
      h("div", { class: "lesson-body" }, step.at ? step.wait && h("span", { class: "spin" }) : U.chat.cubie(""), h("div", { class: "lesson-say" }, h("h3", { text: step.title }), words(step.text),
        h("p", { class: "lesson-seek" }, h("span", { class: "spin" }), T("화면을 여는 중입니다", "Opening the page"))), step.end ? null : button(T("나가기", "Leave"), leave, "ghost leave")),
      h("footer", {}, step.lang ? h("span", { class: "seg lang" }, [["ko", "한국어"], ["en", "English"]].map(([k, t]) => h("button", { type: "button", lang: k, class: (k === "ko") === ko ? "on" : "", text: t, onclick: () => { if ((k === "ko") !== ko) U.words.set(k); } }))) : null,
        h("span", { class: "grow" }),
        step.fill ? button(T("예시 넣기", "Use an example"), () => { const el = step.fill[0](); if (el) put(el, step.fill[1]); }) : null,
        step.end ? [button(T("대시보드로", "To the dashboard"), () => finish(true)), button(T("내 프로젝트 시작하기", "Start my own project"), () => finish(false), "primary")]
          : step.done ? null : button(step.next || T("다음", "Next"), next, "primary")));
    place();
  }
  function place() {
    const el = step.at && step.at();
    if (el && seen !== el) { seen = el; el.scrollIntoView({ block: "nearest" }); }
    const r = el && (extra() || el).getBoundingClientRect(), W = innerWidth, H = innerHeight, c = card.getBoundingClientRect(), gap = 16;
    hole.hidden = !r;
    card.classList.toggle("seeking", !!step.at && !r);
    if (!r) { card.style.left = (step.at ? 24 : (W - c.width) / 2) + "px"; card.style.top = (step.at ? H - c.height - 24 : (H - c.height) / 2) + "px"; hole.hidden = !!step.at; if (!step.at) Object.assign(hole.style, { left: "50%", top: "50%", width: "0", height: "0" }); return; }
    const x = Math.max(4, r.left - 6), y = Math.max(4, r.top - 6), w = Math.min(W - 4, r.right + 6) - x, k = Math.min(H - 4, r.bottom + 6) - y;
    Object.assign(hole.style, { left: x + "px", top: y + "px", width: w + "px", height: k + "px" });
    const clampX = (v) => Math.max(12, Math.min(W - c.width - 12, v)), clampY = (v) => Math.max(12, Math.min(H - c.height - 12, v));
    const spots = { left: [x - gap - c.width, y + k / 2 - c.height / 2], right: [x + w + gap, y + k / 2 - c.height / 2], below: [x + w / 2 - c.width / 2, y + k + gap], above: [x + w / 2 - c.width / 2, y - gap - c.height] };
    const hides = ([a, b]) => Math.max(0, Math.min(a + c.width, x + w) - Math.max(a, x)) * Math.max(0, Math.min(b + c.height, y + k) - Math.max(b, y));
    const best = [step.side, "right", "left", "below", "above"].filter(Boolean).map((n) => [clampX(spots[n][0]), clampY(spots[n][1])]).sort((a, b) => hides(a) - hides(b))[0];
    card.style.left = best[0] + "px";
    card.style.top = best[1] + "px";
  }
  function next() {
    if (!STEPS[st.at + 1]) return;
    pressed = {};
    st.home = null;
    do st.at += 1; while (STEPS[st.at].skip && STEPS[st.at].skip());
    X.save();
    draw();
    if (extra()) extra().close();
  }
  function look() {
    if (!step) return;
    place();
    if (passing) return;
    if (!step.at || step.at()) {
      if (!st.home || st.home.hash !== location.hash) { st.home = { view: S().view, module: S().module, hash: location.hash }; X.save(); }
      lost = 0;
    }
    else if (!step.wait) {
      const to = st.home || S();
      lost += 1;
      if (lost % 10 === 5 && step.show) step.show();
      else if (lost === 10 && S().name && to.hash !== location.hash) U.app.go(to.view, to.module);  // a button led away from what the step shows, or the page was loaded again there
    }
    if (!step.done) return;
    if (step.done()) { passing = true; setTimeout(next, step.wait ? 200 : 450); return; }
    if (step.help && Date.now() - since > 15000 && !card.querySelector(".help")) card.querySelector("footer").appendChild(button(step.help[0], step.help[1], "help"));
  }
  function hold(e) {
    if (!e.isTrusted || !step) return;
    const el = step.at && step.at(), ok = card.contains(e.target) || (!step.wait && el && el.contains(e.target)) || (extra() && extra().contains(e.target)) || (step.with && e.target.closest(step.with)) || e.target === document.documentElement;
    if (ok) {
      if (e.type !== "click") return;
      const b = e.target.closest("button");
      if (e.target.closest("a.bom")) pressed.bom = true;
      if (e.target.closest("dialog.get-list a[href]")) pressed.link = true;
      if (b && b.closest(".player") && U.words.label(b) === "Play") pressed.play = true;
      if (b && b.closest("#chat") && b.textContent === U.chat.word("showMe")) pressed.show = true;
      return;
    }
    e.preventDefault();
    e.stopImmediatePropagation();
    if (e.type === "click") { card.classList.remove("shake"); void card.offsetWidth; card.classList.add("shake"); }
  }
  async function leave() {
    if (!card.querySelector(".sure")) {
      card.querySelector("footer").replaceChildren(h("span", { class: "sure grow", text: T("튜토리얼을 끝낼까요?", "Leave the tutorial?") }),
        button(T("계속하기", "Go on"), draw), button(T("그만하기", "Leave"), leave, "primary"));
      return;
    }
    await X.done();
    X.leave();
  }
  async function finish(hub) {
    await X.done();
    const d = hub ? await X.real("/api/projects").then((r) => r.json()).catch(() => ({})) : {};
    X.leave(hub ? d.hub || "/" : "/?new=1");
  }
  document.addEventListener("DOMContentLoaded", () => {
    hole = h("div", { class: "lesson-hole", hidden: true });
    card = h("section", { class: "lesson", role: "dialog", "aria-label": T("튜토리얼", "Tutorial"), "aria-live": "polite" });
    document.body.append(hole, card);
    document.documentElement.classList.add("practising");
    ["pointerdown", "mousedown", "click", "dblclick"].forEach((k) => window.addEventListener(k, hold, true));
    window.addEventListener("resize", place);
    const wait = setInterval(() => { if (!document.documentElement.dataset.ready && !$(".starts")) return; clearInterval(wait); draw(); setInterval(look, 200); }, 150);
  });
  U.lesson = { steps: STEPS, next: next, at: () => step };
})();
