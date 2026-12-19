(function () {
  "use strict";
  // The autopilot presses, for the person, what the page offers at each step: it accepts what the agents propose, submits the
  // proposed answers, starts the next stage, tests in Isaac Sim where it can, and sends the recommended fixes. Words that only a
  // person could write come from a stand-in agent (flow/proxy.py). Every command it starts is recorded as by "autopilot".
  const U = window.SHAPE_UI;
  const AUTO = { auto: true };
  let acting = false, tried = {}, sentAt = 0, project = "", failedSince = "", readyFor = "", settled = 0, seen = {}, refused = 0, last = null;
  // The helper keeps what the autopilot did among its alerts, with what waited and how it was settled.
  const tell = (x) => { if (U.chat && U.chat.did) U.chat.did(x); };
  const SAME = 4;

  async function stop(why) {
    const a = U.app;
    await a.setAuto({ on: false, why: why });
    a.notify("Autopilot: " + why);
  }
  function once(key) {
    if (tried[key]) return false;
    tried[key] = true;
    return true;
  }
  async function run(stage, module, args) {
    const ok = await U.app.run(stage, module || null, args || [], AUTO);
    refused = ok ? 0 : refused + 1;
    if (ok) last = { stage: stage, module: module || null, args: args || [] };
    if (!ok && refused >= 3) await stop("could not start " + [stage, module].concat(args || []).filter(Boolean).join(" ").slice(0, 200) + ".");
    return ok;
  }

  async function stand(t) {
    const a = U.app, d = await a.api("POST", "/api/p/" + a.S.name + "/proxy", t);
    if (!d || d.error || !d.args) return stop("the stand-in could not answer " + [t.stage, t.module, t.kind].filter(Boolean).join(" ") + (d && d.error ? ": " + d.error : ""));
    return run(d.stage, d.module, d.args);
  }

  async function onTodo(t) {
    last = null;
    const out = await answer(t);
    if (last) tell(Object.assign({ todo: t }, last));
    return out;
  }
  async function again(stage, module, args) {
    const ok = await run(stage, module, args);
    if (ok) tell({ stage: stage, module: module, args: ["--retry"] });
    return ok;
  }
  async function answer(t) {
    const a = U.app, isaac = (a.stage("system") || {}).isaac || {}, sig = [t.kind, t.stage, t.module, t.request, a.stage("concept").version].join("|");
    if (["reply", "review", "checks"].indexOf(t.kind) >= 0) seen[sig] = (seen[sig] || 0) + 1;
    if (seen[sig] > SAME) return stop("the same step came back " + SAME + " times without being settled: " + [t.stage, t.module, t.kind, t.request].filter(Boolean).join(" ") + ".");
    switch (t.kind) {
      case "proceed": return run(t.stage, t.module, ["--proceed"]);
      case "reply": return stand(t);
      case "review": return t.request ? stand(t) : t.plan ? stop("a step it cannot take: " + t.text) : run(t.stage, t.module, ["--confirm"]);
      case "checks": return t.stage === "cad" ? stand(t) : null;
      case "revise": return run("cad", t.module);
      case "resume": return once("resume " + t.stage + t.module) ? run(t.stage, t.module, ["--retry"]) : stop(t.text);
      case "keep": return run("concept", null, ["--keep", t.module]);
      case "answers": return run("sim", t.module, ["--submit"]);
      case "again": return once("again " + t.module) ? run("sim", t.module) : stop(t.text);
      case "takeback": return once("takeback " + t.module) ? run("sim", t.module, ["--retry"]) : stop(t.text);
      case "isaac": return run("isaac", null, [isaac.status === "unavailable" ? "--no" : "--yes"]);
      default: return stop("a step it cannot take: " + (t.kind || "") + " " + (t.text || ""));
    }
  }

  async function fixes(version) {
    const a = U.app, S = a.S;
    if (readyFor !== version || S.view !== "system" || S.query.tab !== "problems") {
      readyFor = version;
      settled = 0;
      U.problems.ready = null;
      S.query = { tab: "problems" };
      a.go("system", null, true);
      return;
    }
    const r = U.problems.ready;
    if (!r || ++settled < 3) return;
    if (!r.count) return stop("done, no problem left.");
    if ((S.auto.used || 0) >= S.auto.cycles) return stop("done, " + S.auto.cycles + " rounds of fixes sent; " + r.count + " problems left.");
    if (!r.send) return stop("done, " + r.count + " problems left without a fix to send.");
    await a.setAuto({ used: (S.auto.used || 0) + 1 });
    sentAt = Date.now();
    r.send();
    tell({ fixes: r.count, round: S.auto.used || 1, of: S.auto.cycles });
  }

  async function step() {
    const a = U.app, S = a.S, dialog = document.getElementById("dialog");
    if (S.name !== project) { project = S.name; tried = {}; seen = {}; }
    if (!S.name || !S.P || !S.auto || !S.auto.on || a.busy() || (dialog && dialog.open)) return;
    if (S.auto.cap_usd && a.spent() >= S.auto.cap_usd) return stop("project spending (" + a.money(a.spent()) + ") has reached the cap of " + a.money(S.auto.cap_usd) + ".");
    const j = S.job || {};
    if (j.project === S.name && j.by === "autopilot" && j.exit && j.since !== failedSince && !(j.stage === "cad" || j.stage === "sim")) {
      failedSince = j.since;
      return stop(j.stage + " ended with exit " + j.exit + ": see its log.");
    }
    const sending = U.problems && U.problems.sending();
    if (sending && Date.now() - sentAt < 4000) return;
    const made = a.stage("system") || {}; // once the system is made, what one module asks of another stands among its problems and goes with their round of fixes
    const todos = a.todos().filter((t) => !a.held(t) && !(t.request && made.status === "done" && !made.stale));
    const first = todos.filter((t) => t.stage === "concept")[0] || (sending ? null : todos.filter((t) => !(t.kind === "checks" && t.stage === "system"))[0]);
    if (first) return onTodo(first);
    if (sending) return;
    const st = (k) => a.stage(k) || {}, mods = a.modules();
    const c = st("concept");
    if (c.status === "idle") return;
    if (c.status === "failed") return stop("the concept failed: see its log.");
    if (c.status !== "done") return;
    const cads = mods.filter((m) => m.needs_cad);
    if (cads.some((m) => !m.cad || m.cad.status === "idle")) return run("cad");
    const badCad = cads.filter((m) => m.cad && m.cad.status === "failed");
    if (badCad.length) return once("cad " + badCad.map((m) => m.id).join(",")) ? again("cad", null, ["--retry"]) : stop("the CAD of " + badCad.map((m) => m.id).join(", ") + " failed.");
    if (cads.some((m) => m.cad && m.cad.status !== "done")) return;
    const sims = mods.filter((m) => m.sim);
    // A maker CAD file that only a person can download: the helper asks for it, and the simulation models wait for the answer.
    if (sims.some((m) => m.sim.status === "idle" || !m.sim.status)) return U.chat && (await U.chat.holds()) ? null : run("sim");
    const badSim = sims.filter((m) => m.sim.status === "failed");
    if (badSim.length) return once("sim " + badSim[0].id) ? again("sim", badSim[0].id, ["--retry"]) : stop("the model of " + badSim[0].id + " failed.");
    if (sims.some((m) => m.sim.status !== "done")) return;
    const s = st("system");
    if (s.status === "failed") return once("system") ? again("system") : stop("the system failed: see its log.");
    if (s.status !== "done" || s.stale) return run("system");
    const isaac = s.isaac || {};
    if (["done", "failed"].indexOf(isaac.status) >= 0 && !isaac.stale) {
      const dg = isaac.diagnosis;
      if ((!dg || !dg.current) && (s.problems || {}).count && once("diagnose " + (s.version || "") + (isaac.report || ""))) return run("diagnose");
    } else if (["declined", "unavailable"].indexOf(isaac.status) < 0) return;
    return fixes(String(s.version || "") + "|" + String(isaac.status || ""));
  }

  setInterval(() => {
    if (acting || !U.app) return;
    acting = true;
    step().catch((e) => U.app.notify("Autopilot: " + e.message)).finally(() => { acting = false; });
  }, 3000);
})();
