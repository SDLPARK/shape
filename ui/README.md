# ui: the flow in a browser

```
3_sim\.venv\Scripts\python.exe ui/app.py --projects <folder that holds the project folders>
```

Opens `http://127.0.0.1:8765/`. The page itself needs only Python 3.12 and a browser with WebGL, and installs nothing.

**Start it with the interpreter of the flow's environment** (`3_sim\.venv`, made by `uv sync` in `3_sim`), not with a bare
`python`. Each button runs the flow with the interpreter that started the page (or the one named by `--python`), and the flow
starts its tool server (`cadtwin.rigid.server`) with that same interpreter. An interpreter without the packages of `3_sim`
makes every stage end as `failed` after about two seconds, and the page shows no reason; the reason is in the project's
`<stage>/logs/*_stderr.txt` ("required MCP servers failed to initialize"). The page checks this when it starts (about five
seconds) and, when the tool server cannot start, says why and does not start. `--read-only` skips the check. Start one page per
port: Windows lets a second page take a port that is in use, and the browser may then still reach the first one.

| Stage | Shows |
|---|---|
| Input | the request: workflow, parts handled, space, budget, power, environment and safety; the `+` on the workflow field attaches photos, sketches, data sheets and STEP files (`input/files`), and a format the agent does not read is marked |
| Concept | the layout with the main parts of each module and the lines between modules (power, signal, air, vacuum, liquid, dust); each module's method, conditions, equipment and their sources; the requirements with their checks, the workflow with the operations of each step, the items handled, their seats and where a batch must end; each check by its kind (written down, computed, items traced, arm path planned); or the one line that says why no design is proposed; the time of each operation with its wait, the repeats (what repeats until what, who decides, how often at most) and the time of a batch as expected and at worst |
| CAD | the modules in the space with the arm, the wires and the hoses; in one module, how it works step by step with its motions to try, the parts with their makers and sources (the `−` beside a part hides it in the view, to see what stands behind it), the routes, the parts behind a requirement and the cautions at their places; the CAD check with what it looked at, which motions it moved, openings that are closed (a click goes near the spot) and numbers that fall short of a requirement; picked cautions, parts and findings go to a small fix of the CAD (`cad M01 --fix`), and each fix shows what came of it, the check before and after, the CAD before, and what is out of date now |
| Simulation | the review: each question with its proposed answer, where that answer is from (source, estimate or open) and the joint to move beside it; a changed value is marked, and Approve sends the answers as they stand; the order of the motions is a list of moves (joint, where to, when, how fast) to change row by row. Of a finished model: who answered (a person, or nobody: answers sent in the person's place are not a person's review), and every open value in one place (not applied, never asked, unknown, assumed, not looked at) with what the model holds for it; a line shows its joint or body; a joint that follows another one (`mimic`) cannot be chosen in the order of the motions, and its slider moves the joint it follows; the physical values of the model (mass, force, speed, acceleration) with where each is from (source, estimate, calculated, assumed) |
| System | the workflow replayed in the space with the arm and the items (a housing that an item stands inside is drawn see-through meanwhile); each row is shown, collides or is not shown (with how close a passing body came to an item, and how the arm came to it), and what is not shown is listed with the end of the batch; the checks with how far each looked (written down, shapes at rest, some poses, planned path, physics run), a check that looked at nothing does not pass, and a failed check goes to its time and place with the rest seen through; what was checked at four levels (literature, CAD and kinematic review, Isaac run, real experiment); the question whether to test the assets in Isaac Sim, the assets as one zip, and the versions each result was made from; the time and the wait of a row, a repeat with how the run went, a row with less room than the clearance, and what held an item from when to when; the checks say their level (kinematic: motion only; dynamic: with force and weight), and another run of the same assets (`scenario`) is picked above the rows with its own checks |

**Requirements.** One list serves three views (`web/requirements.js`): each row is the id, the sentence and two states that are
kept apart, where the requirement is in the CAD (Linked, Partly linked, Not linked, No CAD) and whether it is shown to be met
(Pass, Fail, Run error, Not run, Inconclusive). A linked requirement has not passed. A result judged on something that has changed
since carries "Re-verification needed" before it and is dimmed. The picked sentence opens in full under its row: source and
rationale, the verification plan (acceptance, by what and at which stage, conditions, method), where the design carries it (the
things its modules need for it, with their parts), the result with its evidence and the versions it was judged on, and its
revisions. The three views open different parts of it first:

| View | Opens first | A pick shows |
|---|---|---|
| Concept, tab Requirements | source, rationale and the plan; **Edit plan** changes them at once (`concept --edit`, no agent session), **Change the statement** opens the concept again (`concept --reply`) | the modules that carry it, in the layout |
| CAD, the space, tab Requirements | where the design carries it, and the plan to confirm before the simulation (Edit plan works here too) | the parts of every module that carry it, lit in the space |
| System, tab Requirements | the result and its evidence; a piece of evidence goes to the check or the rows it names | the modules that carry it |

In one module of the CAD, the lines of the Description and the rows of the Requirements tab show the same two states for what the
module needs (`M01-R2`): where it is in the CAD that is there now, and the result of each requirement it comes from. The CAD check
lists its criteria (function, motion, layout, interfaces, drive, safety, access, simplification: pass, fail, not known or stated
only) and how far the CAD is drawn. A project without `requirements` in `project.json` shows its requirements as written.

**Options.** The tab Options of the Concept view shows the chart of candidates (`web/options.js`; `design.json` functions, combinations,
selection, morph): at the top the recommended combination with its short reason, who chose it and whether a person has accepted it;
then each function with its candidates as cards (Stands, Not decided, Needs your agreement, Dropped; the one taken is marked), the
combinations that were examined (Recommended, Alternative, Rejected; Can be designed, Not decided, Needs your agreement, Cannot be
designed), their comparison criterion by criterion (words and numbers, no score), what would change the recommendation, and what is
left to confirm. A click on a card or a combination opens its grounds: the principle, how it meets each requirement with the source,
its conditions, the open values it rests on, the five points a combination was examined on. An opened candidate lights up the modules
that carry it out. "Take this candidate" and "Take this combination" gather the person's choice in a bar with room for words, and
"Design with this choice" sends it as one command (`concept --select K02`, or `--select F02=F02-B F03=F03-A`, with `--reply`): a design
session. A dropped candidate and a combination that cannot be designed cannot be taken; taking one that needs agreement is the
agreement. Accepting is the Accept of the concept. The choice is followed to the assets: a requirement opened in full names its
function, the candidate taken, the modules and the parts; in one module of the CAD the Requirements tab lists the chosen ways of
working with the parts that carry each out (`trace.json` ways; one without parts is marked, as in the CAD check); the System's
Requirements tab says which combination the assets follow. A concept without `functions` says that it has no chart.

**Problems and the way back.** A requirement opened in full shows, under "In the design", how it is carried out as the flow recorded
it (`links.json`, named by `requirements.links` of `project.json`): by function (what must happen and the way taken), by structure
(the module, what it needs, the parts that provide that and the body of the model each part is in) and by behaviour (the process
step, its operations, the joints, the steps of the CAD record and the rows of the replay). Every row is an id with what it does, and
a click shows it where it lives; what a later stage has not made yet is said so. The System view has the tab Problems
(`web/problems.js`; `problems` of `system/verification.json`, shown when the file has the list): one row per finding, with the stage
it goes back to. An opened problem says what is wrong (the checks, the rows of the replay and the requirements it touches), lists
the chain from the requirements over the module, what it needs, the operations and the body down to the parts, names the stage to
go back to with the reason, and holds the recommended fix as words in a box. "Send this fix" sends them as they are, and changed
words are sent as "Send my fix": one command of that stage (`cad M02 --reply "<words>" --problem <key>`, an agent session), after a
question. A problem no command can change says what can be done instead; other ways are listed under it. What was sent is shown at
once ("fix sent", from `stages.system.problems.sent`), and the problem stays until the system is made again and no longer finds
it. An opened problem marks its body in the scene and puts the replay at its first row. The requirement names its related problems,
and the Concept, CAD and Simulation views say which problems go back to them.

A result that is `done` was made. Where the project gives a `verdict`, the page says "made, not verified" until every check passed and nothing is open.
A decision that was not the person's (`decisions.jsonl`: the last accept, fix or submit of a stage or module, the Isaac question) is marked "… by <name> in the person's place".

New asks first what the project is for: building a new SDL, or turning an existing one into simulation assets.
Delete takes the open project off the list: its folder moves to `_deleted/<name>_<time>` in the projects folder and nothing is
erased. The directory links in it (the CAD library) are taken off, so the moved folder can be erased by any means. A project
with a running command is refused; a command of another project keeps running. Not offered with `--read-only` or `--by`.

The page reads `project.json` and the files it names, and each button runs one command of `flow/run.py`
([flow/README.md](../flow/README.md)). A field the project does not have is left out, so an older project shows as before.
Options: `ui/app.py --help`; `--read-only` runs and writes nothing; `--python <interpreter>` runs the flow with another interpreter than the page's; `--by <name>` records every command as made in the person's place.

The address holds the view, so a picture can be taken again: `#/<project>/<stage>/<module>?` with `tab=problems&problem=<key or id>` (System), `req=M03-R01`,
`part=P03`, `hide=P24,P51` (parts that start hidden), `caution=K02`, `opening=H01` (a closed opening, seen from near), `route=W03`, `source=M04-E08`, `tab=parts`, `before=1` (the CAD before its last fix), `step=3&at=0.5`,
`req=R03` with `tab=requirements` (Concept, the space of the CAD, System: a requirement opened in full), `check=C02` with `tab=checks` (Concept),
`tab=options` with `cand=F01-C` or `combo=K03` (Concept: a candidate or a combination opened), `way=F02-A` (one module of the CAD: a chosen way of working),
`check=S24` (System: a check at its time and place), `tab=gaps` (System: what the replay does not show), `t=31.5` (System: seconds), `scenario=X01=3` (System: another run),
`motion=head_lift&at=0.5` (a motion of the CAD at half its range), `near=1` (the layout on one module), `routes=0`, `collision=1`,
`cam=<azimuth>,<elevation>`, `zoom=1.3`, `bg=ffffff`, `labels=0`, `alone=1` (one module without the others), `figure=1` (the panes alone),
`new=build` (the form of a new project). `<html data-ready>` is set once the view has loaded.
