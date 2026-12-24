(function () {
  "use strict";
  // The lesson of the tutorial: the bot leads through a practice project (practice.js). One thing at a time: the light falls on what to
  // press, the rest of the page is held, and the lesson goes on by itself once it is done.
  const U = window.SHAPE_UI, X = U.practice;
  if (!X) return;
  const st = X.st, h = (...a) => U.app.h(...a), S = () => U.app.S, ko = document.documentElement.lang === "ko", T = (k, e) => (ko ? k : e);
  const $ = (q) => [].filter.call(document.querySelectorAll(q), (e) => e.offsetParent !== null || e.getClientRects().length)[0] || null;
  const named = (host, ...words) => [].filter.call(document.querySelectorAll(host + " button"), (b) => words.indexOf(U.words.label(b)) >= 0 && b.offsetParent)[0] || null;
  const go = (view, module) => () => { if (S().view !== view) U.app.go(view, module || null); };
  const put = (el, text) => { el.value = text; ["input", "change"].forEach((k) => el.dispatchEvent(new Event(k, { bubbles: true }))); el.focus(); };
  const chatOpen = () => !document.getElementById("chat").hidden, chatShut = () => U.chat.close();
  const brief = () => U.brief.set(false), chat = (to) => () => U.chat.open(to), press = (q) => () => { const e = $(q); if (e) e.click(); };
  let pressed = {};
  const FLOW = T("바이알 4개에 에탄올을 넣고 분말을 녹입니다.\n1. 바이알 뚜껑을 엽니다.\n2. 에탄올 10 mL를 넣습니다.\n3. 분말 0.1~1.5 g을 달아 넣습니다.\n4. 뚜껑을 닫고 다 녹을 때까지 섞습니다.\n5. 랙의 제자리에 놓습니다.\n로봇 팔이 바이알을 옮깁니다.",
    "Dissolve powder in ethanol in four vials.\n1. Take the cap off a vial.\n2. Add 10 mL of ethanol.\n3. Weigh 0.1 to 1.5 g of powder and add it.\n4. Cap the vial and mix until all is dissolved.\n5. Put it back into its place in the rack.\nA robot arm moves the vials.");
  const ASK = T("나머지 칸을 채워 줘. 예산은 7,500만 원이고 실험대 하나를 쓸 거야.", "Fill in the other boxes. The budget is 75,000 dollars and I have one bench.");
  const FIX = T("그리퍼가 뚜껑을 잡을 때 옆 부품과 5 mm 이상 떨어지게 해 줘.", "Leave at least 5 mm to the parts beside it when the gripper takes the cap.");

  // A step: `at` what to press or look at, `with` what else may be pressed, `done` when it goes on by itself (without it: a Next button),
  // `show` what brings it back when it is not on the screen, `fill` words the lesson can type for the person, `help` what it can do for them after a while.
  const LESSONS = [
    [T("인사", "Hello"), [
      { title: T("안녕하세요, 저는 SHAPE 봇이에요", "Hello, I am the SHAPE helper"), text: T("실험실을 처음부터 끝까지 함께 만들어 봅니다. 약 10분 걸립니다.\n연습 중에는 에이전트가 실행되지 않고 비용도 들지 않습니다.", "Let us build one laboratory together, from start to end. It takes about 10 minutes.\nThis is practice: no agent runs and nothing costs money."), lang: true, next: T("시작하기", "Start") }]],
    [T("새 프로젝트", "A new project"), [
      { at: () => $(".starts .start"), title: T("새 프로젝트를 만들어요", "Make a new project"), text: T("프로젝트 하나가 실험실 하나입니다.\n[새 자율 실험실 만들기]를 누르세요.", "One project is one laboratory.\nPress [Build a new SDL]."), done: () => !!$("dialog form") },
      { show: press(".starts .start"), at: () => $("dialog"), title: T("이름을 지어요", "Give it a name"), text: T("이름을 적고 [만들기]를 누르세요. 에이전트에는 추천 모델을 쓰세요.", "Type a name and press [Create]. Leave the agent as it is."), fill: [() => $("dialog input[type=text]"), T("내 첫 실험실", "My first lab")], done: () => st.made && !$("dialog") }]],
    [T("요청 입력", "Write the input"), [
      { enter: go("input"), at: () => $(".field[data-key=workflow]"), title: T("실험 순서를 적어요", "Write the workflow"), text: T("가장 중요한 칸입니다. 무엇을 얼마나 어떤 순서로 할지 자세히 적을수록 설계가 좋아집니다.\n직접 적거나 [예시 넣기]를 누르세요.", "This box matters most. The more you say about what, how much and in which order, the better the design.\nType it, or press [Use an example]."),
        fill: [() => $(".field[data-key=workflow] textarea"), FLOW], done: () => ((S().input || {}).fields || {}).workflow && S().input.fields.workflow.length >= 30 },
      { at: () => $("#chat-btn"), title: T("나머지는 봇에게 맡겨요", "Let the helper do the rest"), text: T("공간, 예산, 전력, 안전 정보도 필요합니다. 오른쪽 위의 봇을 누르세요.", "Space, budget, power and safety are needed as well. Press the helper at the top right."), done: chatOpen },
      { show: chat("talk"), at: () => $("#chat"), side: "left", title: T("편하게 부탁해요", "Ask in your own words"), text: T("원하는 내용을 적고 [보내기]를 누르세요. 봇이 빈칸을 채워 줍니다.", "Write what you want and press [Send]. The helper fills in the boxes."), fill: [() => $("#chat footer textarea"), ASK], done: () => !!((S().input || {}).fields || {}).budget },
      { enter: chatShut, at: () => $(".v-input>.box:nth-child(2) .body"), title: T("봇이 쓴 내용을 확인해요", "Check what the helper wrote"), text: T("틀린 곳은 여기서 고치세요. 사진이나 도면은 입력칸 아래 [+]로 첨부하세요.", "Change what is wrong right here. Add photos or drawings with [+] under a box.") }]],
    [T("콘셉트를 설계해요", "Design the concept"), [
      { at: () => $(".v-input footer button.primary"), title: T("다음 단계로 넘어가요", "Go to the next stage"), text: T("입력이 끝났습니다. [콘셉트 설계 시작]을 누르면 에이전트가 설계를 시작합니다.", "The input is ready. Press [Design the concept] and the agent starts."), done: () => !!$("dialog.pick") || !!st.job || st.concept === "done" },
      { show: press(".v-input footer button.primary"), at: () => $("dialog.pick"), title: T("로봇을 골라요", "Choose the robot"), text: T("정해 둔 로봇이 없다면 그대로 두세요. 알맞은 로봇이 선택됩니다.\n[콘셉트 설계 시작]을 누르세요.", "Leave it as it is if you have no robot in mind: one that fits is chosen.\nPress [Design the concept]."), done: () => !!st.job || st.concept === "done" },
      { at: () => $("#rail button:nth-child(2)"), wait: true, title: T("에이전트가 설계하고 있어요", "The agent is designing"), text: T("요청을 읽고 작업을 모듈로 나눠 배치합니다. 연습은 몇 초, 실제 설계는 한두 시간 걸립니다. 화면을 닫아도 설계는 계속됩니다.", "It reads the request, splits the work into modules and lays them out. Here it takes seconds; a real one takes an hour or two and goes on when this page is closed."), done: () => st.concept === "done" && S().view === "concept" && !!$("svg.plan") },
      { at: () => $(".v-concept>.box"), title: T("배치도를 봐요", "Look at the layout"), text: T("실험대를 위에서 본 모습입니다. 네모 하나가 모듈 하나입니다. 아무 모듈이나 누르세요.", "This is the bench from above. Each box is a module. Press any of them."), done: () => !!S().module },
      { at: () => $(".v-concept>.stack"), title: T("요약을 읽어요", "Read the summary"), text: T("모듈의 역할, 비용, 소비 전력이 나옵니다. 빨간 글씨는 꼭 확인하세요.", "It says what the module does, its cost and its power. Red text is what you have to look at.") }]],
    [T("알림 확인", "The \"!\""), [
      { at: () => $("#chat-btn"), title: T("!가 뜨면 봇을 눌러요", "Press the helper when \"!\" shows"), text: T("!가 뜨면 할 일이 있다는 뜻입니다. 봇을 눌러 확인하세요.", "\"!\" means that something waits for you. Press the helper to see what it is."), done: chatOpen },
      { show: chat("news"), at: () => $("#chat .news"), side: "left", title: T("알림을 눌러요", "Open the message"), text: T("맨 위 알림을 누르면 내용이 보입니다.", "Press the message at the top to read it."), done: () => chatOpen() && !$("#chat .news") },
      { show: chat("news"), at: () => $("#chat"), side: "left", title: T("할 일이 적혀 있어요", "It says what to do"), text: T("무슨 일이 있었고 무엇을 해야 하는지 알 수 있습니다. 파란 단추를 누르면 해당 위치로 이동합니다.\n궁금한 점은 여기서 물어보세요.", "You see what happened and what to do. The blue button takes you to the place to press.\nIf something is not clear, ask right here.") }]],
    [T("자세히 보기", "Move to Detail"), [
      { enter: () => { chatShut(); if (S().view !== "concept") U.app.go("concept", null); }, at: () => $(".to-detail"), title: T("더 알아봐요", "When you want to know more"), text: T("처음에는 핵심만 보입니다. 전체 내용을 보려면 [자세히 보기]를 누르세요.", "The page starts with the essentials. All the rest is behind [Move to Detail]. Press it."), done: () => U.brief.detail() },
      { at: () => $(".v-concept>.stack"), title: T("전체 내용이에요", "This is all of it"), text: T("요구 사항, 선택지, 실험 순서, 출처, 검사 결과가 탭마다 나옵니다. 둘러보고 [다음]을 누르세요.", "Requirements, options, the workflow, sources and checks each have a tab. Look around, then press [Next].") },
      { at: () => $(".to-detail"), title: T("요약으로 돌아가요", "Back to the summary"), text: T("같은 자리의 [요약으로]를 누르세요. 단계별로 선택한 보기 방식이 유지됩니다.", "Press [Back to the summary] in the same place. Each stage remembers your choice."), done: () => !U.brief.detail() },
      { at: () => named(".v-concept footer", "Accept"), title: T("마음에 들면 승인해요", "Accept it"), text: T("고칠 점이 있으면 적고 [수정 요청 보내기]를, 없으면 [승인]을 누르세요. 지금은 [승인]을 누르세요.", "To change something, write it in the box and press [Ask for the change]. If it is fine, press [Accept]. Press [Accept] now."), done: () => !!st.ok.concept }]],
    [T("Autopilot", "Autopilot"), [
      { at: () => $("#autopilot"), title: T("Autopilot이 뭔가요?", "What is Autopilot?"), text: T("켜 두면 단계마다 [승인]을 대신 눌러 끝까지 진행합니다. 자리를 비울 때 좋습니다.\n위의 [Autopilot 꺼짐]을 누르세요.", "When it is on it presses [Accept] for you and goes on to the end. It is good for when you are away.\nPress [Autopilot off] at the top."), done: chatOpen },
      { show: press("#autopilot"), at: () => $("#chat"), side: "left", title: T("한도를 정하고 켜요", "Set the limits and turn it on"), text: T("수정 횟수와 비용 한도를 정하세요. 한도에 이르면 멈추고 알려 줍니다. 파란 단추를 눌러 켜세요.", "You set how many fixes it may make and what it may cost. It stops and tells you at the limit. Turn it on with the blue button."), done: () => st.auto },
      { enter: () => { chatShut(); U.app.go("cad", null); }, at: () => $("#rail button:nth-child(3)"), wait: true, title: T("CAD가 자동으로 그려져요", "The CAD is drawn by itself"), text: T("모듈 다섯 개를 차례로 그립니다. 실제로는 몇 시간 걸리니 다른 일을 하셔도 됩니다.", "Five modules are drawn one after another. A real run takes some hours: do something else meanwhile."), done: () => st.cad === 5 && !!$("#chat-btn .chat-alert.red") }]],
    [T("제조사 CAD 파일", "A maker's CAD file"), [
      { at: () => $("#chat-btn"), title: T("빨간 !는 직접 확인해요", "A red \"!\" needs you"), text: T("로그인이 필요한 제조사 CAD 파일처럼 Autopilot이 받을 수 없는 파일도 있습니다. 봇을 누르세요.", "Some things even Autopilot cannot do, such as a maker's CAD file behind a login. Press the helper."), done: () => chatOpen() || !!$("dialog.get-list") },
      { show: chat("news"), at: () => [].filter.call(document.querySelectorAll("#chat .news"), (b) => !b.matches(".done"))[0], side: "left", title: T("맨 위 알림을 눌러요", "Open the message at the top"), text: T("CAD 파일을 직접 제공해야 한다는 알림입니다.", "It says that a CAD file has to come from you."), done: () => (chatOpen() && !$("#chat .news")) || !!$("dialog.get-list") },
      { show: chat("news"), at: () => $("#chat"), side: "left", title: T("목록을 열어요", "Open the list"), text: T("필요한 파일 목록을 보려면 단추를 누르세요.", "It says which files are needed. Press the button that opens the list."), help: [T("대신 열기", "Open it for me"), () => U.chat.files()], done: () => !!$("dialog.get-list") },
      { show: () => U.chat.files(), enter: chatShut, at: () => $("dialog.get-list a[href]"), with: "dialog.get-list a[href]", title: T("1. 파일을 받아요", "1. Get the file"), text: T("부품 옆 링크를 누르면 제조사 페이지가 열립니다. 연습에서는 STEP 파일을 바로 받습니다.", "The link beside the part opens the maker's page. Here a STEP file is downloaded at once."), done: () => pressed.link },
      { show: () => U.chat.files(), at: () => $("dialog.get-list td button"), title: T("2. 파일을 넣어요", "2. Add the file"), text: T("같은 줄의 단추를 누르고 다운로드 폴더에서 PM-42.step을 고르세요.", "Press the button in the same row and choose PM-42.step from your Downloads folder."), help: [T("대신 넣기", "Add it for me"), give], done: () => !!st.file && !!$("dialog.get-list .get-ok") },
      { show: () => U.chat.files(), at: () => $("dialog.get-list .row button.primary"), title: T("3. 계속 진행해요", "3. Say to go on"), text: T("파란 단추를 누르면 에이전트가 파일을 CAD에 넣습니다. 파일이 없는 부품은 비슷한 모양으로 둡니다.", "Press the blue button: the agent puts the file into the CAD. A part without a file keeps a similar shape."), done: () => st.get === "queued" || st.get === "sent" },
      { at: () => $("#rail button:nth-child(3)"), wait: true, title: T("파일을 CAD에 넣고 있어요", "Your file goes into the CAD"), text: T("끝나면 Autopilot을 잠시 끄고 직접 단추를 눌러 봅니다.", "After this Autopilot is turned off, and you do the next steps yourself."), done: () => st.get === "sent" && !st.job && U.app.todos().length > 0 }]],
    [T("CAD 확인", "Look at the CAD"), [
      { show: brief, enter: () => { chatShut(); if (S().view !== "cad" || S().module) U.app.go("cad", null); }, at: () => $(".brief-view .list [data-module=M02]"), title: T("모듈을 골라요", "Choose a module"), text: T("[확인 필요]가 붙은 M02를 누르세요.", "Press M02, which says [needs you]."), done: () => S().module === "M02" },
      { at: () => $(".v-cad>.box"), title: T("3D로 돌려 봐요", "Turn it in 3D"), text: T("끌어서 돌리고 휠로 확대하세요. 부품을 누르면 이름과 역할이 나옵니다.\n[렌더링]을 누르면 실제 재질이 보입니다. 다 보면 [닫기]를 누르세요.", "Drag to turn it, scroll to zoom. Press a part to see its name and what it does.\n[Render] shows real materials. Press [Close] when you have seen it.") },
      { show: brief, at: () => $(".brief-view a.bom"), title: T("부품 목록을 받아요", "Get the parts list"), text: T("[부품 목록 (엑셀)]을 누르면 엑셀 파일을 받습니다. 부품별 제조사, 품번, 링크, 선정 이유가 들어 있습니다.", "Press [Parts list (Excel)] and a real Excel file is downloaded, with the maker, part number, link and reason of each part."), done: () => pressed.bom },
      { at: () => $(".brief-view") || $(".v-cad>.box:nth-child(2)"), with: ".v-cad>.box:nth-child(2)>:not(footer)", title: T("CAD 정보를 봐요", "What the CAD stage tells"), text: T("빨간 상자 안의 내용은 꼭 확인하세요. 작동 원리, 배선, 출처, 주의 사항은 [자세히 보기]에 있습니다.", "The red box holds what you have to check. How it works, the wiring, sources and cautions are in Detail.") },
      { at: () => $(".v-cad>.box:nth-child(2)>footer"), title: T("수정을 요청해요", "Ask for a fix"), text: T("고칠 점을 말하듯이 적고 [수정 요청 보내기]를 누르세요.", "Write what to change and press [Ask for the change]. Plain words are enough."), fill: [() => $(".v-cad>.box:nth-child(2)>footer textarea"), FIX], done: () => (st.job || {}).kind === "fix" || st.redrawn },
      { at: () => $("#rail button:nth-child(3)"), wait: true, title: T("에이전트가 CAD를 고치고 있어요", "The agent changes the CAD"), text: T("수정한 CAD를 다시 검사합니다.", "It checks the CAD again after the change."), done: () => st.redrawn && !st.job && !!named(".v-cad footer", "Accept") },
      { at: () => named(".v-cad footer", "Accept"), title: T("CAD를 승인해요", "Accept the CAD"), text: T("괜찮으면 [승인]을 누르세요.", "If it looks right, press [Accept]."), done: () => !!st.ok.cad }]],
    [T("시뮬레이션 인터뷰", "The interview"), [
      { at: () => $("#rail button:nth-child(4)"), title: T("시뮬레이션으로 가요", "Go to the simulation"), text: T("CAD를 움직이는 모델로 바꾸는 단계입니다. 위의 [시뮬레이션]을 누르세요.", "Here the CAD becomes a model that moves. Press [Simulation] at the top."), done: () => S().view === "sim" },
      { show: () => U.app.go("sim", null), at: () => named(".v-sim", "Convert all"), title: T("모두 바꿔요", "Convert them all"), text: T("[모두 바꾸기]를 누르면 에이전트가 CAD를 읽고 물체와 관절을 제안합니다.", "Press [Convert all]: the agent reads the CAD and proposes the bodies and joints."), done: () => (st.job || {}).stage === "sim" || st.sim !== "idle" },
      { at: () => $("#rail button:nth-child(4)"), wait: true, title: T("질문을 준비하고 있어요", "The questions are on their way"), text: T("인터뷰에서는 에이전트가 CAD만으로 알 수 없는 내용을 묻습니다.", "The agent collects what the CAD alone does not tell. That is the interview."), done: () => st.sim === "asks" && S().view === "sim" && U.app.modules().some((m) => (m.sim || {}).status === "waiting") },
      { show: () => U.app.go("sim", null), at: () => $(".v-sim .list li[data-module=M04]"), title: T("질문이 있는 모듈을 열어요", "Open the module with questions"), text: T("[확인 필요]가 붙은 M04를 누르세요.", "Press M04, which says [needs you]."), done: () => S().module === "M04" || !!$(".v-sim .q") },
      { show: () => U.app.go("sim", "M04"), at: () => $(".v-sim>.box:nth-child(3)"), side: "left", title: T("아는 것만 답해요", "Answer what you know"), text: T("두 질문에 답하세요. 첫 질문에는 [+Z], 둘째 질문에는 [모터로 움직임]을 누르세요. 모르면 [모름]을 누르세요.\n나머지 질문에는 추천 답이 입력돼 있습니다. 접힌 줄을 눌러 확인하세요.", "Answer the two open questions: [+Z] for the first, [actuated] for the second. If you do not know, press [unknown].\nThe others are filled in as proposed; press the folded line to see them."), done: () => { const b = named(".v-sim footer", "Approve"); return !!b && !b.disabled; } },
      { show: () => U.app.go("sim", "M04"), at: () => named(".v-sim footer", "Approve"), title: T("답을 보내요", "Send the answers"), text: T("[승인]을 누르면 답에 따라 모델을 완성하고 모듈을 하나로 합칩니다.", "Press [Approve]: the model is finished with your answers, and then the whole laboratory is put together."), done: () => st.sim === "done" || (st.job || {}).kind === "submit" },
      { at: () => $("#rail button:nth-child(5)"), wait: true, title: T("모듈을 합치고 있어요", "The laboratory is put together"), text: T("모듈을 배치하고 실험 순서대로 작동시킵니다.", "The modules are placed and the workflow is run through."), done: () => st.system === "done" && !st.job }]],
    [T("시스템 재생", "Play the system"), [
      { at: () => $("#rail button:nth-child(5)"), title: T("완성된 실험실이에요", "The finished laboratory"), text: T("위의 [시스템]을 누르세요.", "Press [System] at the top."), done: () => S().view === "system" },
      { show: go("system"), at: () => $(".player button"), with: ".player", title: T("재생해 봐요", "Play it"), text: T("[재생]을 누르면 로봇이 실험 순서대로 움직입니다. 오른쪽에서 속도를 바꿀 수 있습니다.", "Press [Play]: the robot goes through the workflow. Change the speed on the right."), done: () => pressed.play },
      { show: go("system"), at: () => $(".v-system>.stack"), with: ".player", title: T("문제와 결과를 확인해요", "Problems and results"), text: T("빨간 항목은 [보기]를 눌러 원인과 고칠 곳을 확인하세요. [파일 내려받기]로 결과를 받거나 Isaac Sim이 있으면 물리 시뮬레이션을 해 보세요.", "[See it] shows where a red problem comes from and where to fix it. Download the result, or test it with physics if you have Isaac Sim.") }]],
    [T("수료", "Finished"), [
      { end: true, title: T("축하해요! 실험실을 완성했어요!", "Well done: you built a laboratory!"), text: T("세 가지만 기억하세요.\n1. 요청은 자세히 적고 막히면 봇에게 물어보세요.\n2. !가 뜨면 봇을 누르세요.\n3. 빨간 글씨는 꼭 확인하세요.", "Three things to remember.\n1. Write the input in detail, and ask the helper when you are stuck.\n2. Press the helper when \"!\" shows.\n3. Always look at red text.") }]]];
  const STEPS = [].concat.apply([], LESSONS.map(([name, rows], i) => rows.map((s) => Object.assign({ lesson: i, name: name }, s))));

  async function give() {
    const row = (await (await fetch("/api/p/example/get")).json()).parts[0], file = await (await X.real("/web/practice/PM-42.step")).blob();
    const input = $("dialog.get-list td button").parentNode.querySelector("input[type=file]"), box = new DataTransfer();
    box.items.add(new File([file], row.number + ".step"));
    input.files = box.files;
    input.dispatchEvent(new Event("change"));
  }

  // ---- the card and the light ----
  let card = null, hole = null, step = null, since = 0, seen = null, passing = false, drawn = -1, home = null, lost = 0;
  // A dialog the person opened on the way (a render, a video). It can be used like everywhere, and it closes when the lesson goes on.
  const extra = () => { const d = $("dialog[open]"), el = step.at && step.at(); return d && el && !d.contains(el) && !el.contains(d) ? d : null; };
  const words = (t) => t.split("\n").map((l) => h("p", {}, l.split(/(\[[^\]]+\])/).map((x) => (/^\[.*\]$/.test(x) ? h("b", { class: "ui", text: x.slice(1, -1) }) : x))));
  const button = (text, fn, cls) => h("button", { type: "button", class: cls || "", text: text, onclick: fn });
  function draw() {
    step = STEPS[st.at] || STEPS[STEPS.length - 1];
    since = Date.now();
    passing = false;
    home = null;
    lost = 0;
    if (step.enter && drawn !== st.at) step.enter();
    drawn = st.at;
    card.textContent = "";
    card.className = "lesson" + (step.at ? "" : " middle") + (step.end ? " end" : "");
    const n = LESSONS.length;
    card.append(h("header", {}, h("span", { class: "count", text: T("미션 ", "Mission ") + (step.lesson + 1) + " / " + n }), h("b", { text: step.name }), h("span", { class: "grow" }),
      step.end ? null : button(T("나가기", "Leave"), leave, "ghost")),
      h("div", { class: "lesson-bar" }, LESSONS.map((x, i) => h("i", { class: i < step.lesson || step.end ? "won" : i === step.lesson ? "now" : "", title: x[0] }))),
      h("div", { class: "lesson-body" }, U.chat.cubie(step.end ? "big" : ""), h("div", { class: "lesson-say" }, h("h3", { text: step.title }), words(step.text), step.wait ? h("p", { class: "lesson-wait" }, h("span", { class: "spin" }), T("잠시만 기다려 주세요", "One moment")) : h("p", { class: "lesson-seek" }, h("span", { class: "spin" }), T("화면을 여는 중입니다", "Opening the page")))),
      h("footer", {}, step.lang ? h("span", { class: "seg lang" }, [["ko", "한국어"], ["en", "English"]].map(([k, t]) => h("button", { type: "button", lang: k, class: (k === "ko") === ko ? "on" : "", text: t, onclick: () => { if ((k === "ko") !== ko) U.words.set(k); } }))) : null,
        st.at && !step.end ? button(T("이전", "Back"), () => { let i = st.at - 1; while (i > 0 && STEPS[i].done && STEPS[i].done()) i -= 1; if (!STEPS[i].done) { st.at = i; X.save(); draw(); } }, "ghost back") : null, h("span", { class: "grow" }),
        step.fill ? button(T("예시 넣기", "Use an example"), () => { const el = step.fill[0](); if (el) put(el, step.fill[1]); }) : null,
        step.end ? [button(T("대시보드로", "To the dashboard"), () => finish(true)), button(T("내 프로젝트 시작하기", "Start my own project"), () => finish(false), "primary")]
          : step.done ? null : button(step.next || T("다음", "Next"), next, "primary")));
    st.at && !step.end && STEPS.slice(0, st.at).every((s) => s.done) ? card.querySelector(".back").remove() : 0;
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
    const last = STEPS[st.at], to = STEPS[st.at + 1];
    if (!to) return;
    pressed = {};
    st.at += 1;
    X.save();
    if (to.lesson !== last.lesson) cheer();
    draw();
    if (extra()) extra().close();
  }
  function cheer() {
    const c = h("div", { class: "lesson-cheer", role: "status", text: T("미션을 완료했어요!", "Mission complete!") });
    document.body.appendChild(c);
    setTimeout(() => c.remove(), 1600);
  }
  function look() {
    if (!step) return;
    place();
    if (passing) return;
    if (!step.at || step.at()) { home = { view: S().view, module: S().module }; lost = 0; }
    else if (!step.wait) {
      lost += 1;
      if (lost % 10 === 5 && step.show) step.show();
      else if (lost === 10 && home && (home.view !== S().view || home.module !== S().module)) U.app.go(home.view, home.module);  // a button led away from what the step shows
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
      if (e.target.closest("a.bom")) pressed.bom = true;
      if (e.target.closest("dialog.get-list a[href]")) pressed.link = true;
      if (e.target.closest(".player button") && U.words.label(e.target.closest("button")) === "Play") pressed.play = true;
      return;
    }
    e.preventDefault();
    e.stopImmediatePropagation();
    if (e.type === "click") { card.classList.remove("shake"); void card.offsetWidth; card.classList.add("shake"); }
  }
  async function leave() {
    if (!card.querySelector(".sure")) {
      card.querySelector("footer").replaceChildren(h("span", { class: "sure grow", text: T("튜토리얼을 끝낼까요? 위쪽 파란 단추를 누르면 다시 열 수 있습니다.", "Leave the tutorial? The blue button at the top opens it again.") }),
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
