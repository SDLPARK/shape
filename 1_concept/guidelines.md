# Guidelines for the concept design (stage 1)

You write one file, `design.json`. Everything the person and the next stage read (`system.md`, one description per
module) is written from it by `tools/concept.py`, so nothing can differ between the documents. Do not write those
documents yourself.

The design starts from the experiment, not from the mechanics: what must be made and how well, how published work
does each task and under which conditions, which laboratory device provides those conditions, and only then what is
added so that it runs without a person. Every number says where it comes from.

It is also not the first idea drawn out. For every function the workflow needs you set up the ways it can be done,
screen them against the requirements, put them together into combinations, examine those, and only then recommend
one and design it (`functions`, `combinations`, `selection`: field 16). `tools/concept.py chart` and `combine` record
that this was done before any module existed.

## Format (`cadtwin.concept.v5`)

```
{"schema": "cadtwin.concept.v5",
 "status": "complete" | "conditional" | "questions" | "infeasible",
 "infeasible": "<one line in English: why no design can meet the request>",
 "requirements": [{"id": "R01", "text": "<the person's words>", "group": "workflow" | "space" | "budget" | "power" | "safety" | "optional",
                   "level": "must" | "prefer" | "open", "limit": 1500, "unit": "W",
                   "source": "<where it comes from: the block of the request, a standard, a goal of the study>", "parent": "R01" | null,
                   "rationale": "<why it stands and where its number comes from>", "assumptions": ["<what it takes for granted>"],
                   "accept": "<what must be true for it to count as met, with its number>",
                   "verify": {"by": "check" | "replay" | "simulation" | "person" | "test",
                              "at": "concept" | "cad" | "sim" | "system" | "isaac" | "device",
                              "conditions": "<under which conditions it is shown>", "method": "<what is measured or looked at, and how>",
                              "checks": ["replay", "end_state"], "uncovered": ["<what `accept` states and no check compares>"],
                              "sense": "at_least" | "at_most", "operations": ["O05"]},
                   "binding": "as_written" | "result"}],
 "unknowns": [{"id": "U01", "what": "<the value nobody has fixed>", "needed_for": "<the decision that hangs on it>",
               "modules": ["M01"], "requirements": ["R03"], "assumed": "<the value taken for now>" | null,
               "decided_by": "person" | "test" | "supplier" | "cad", "critical": true}],
 "functions": [{"id": "F01", "text": "<what must happen to the item: a verb and an object, no device>", "requirements": ["R02"],
                "given": "<the words of the request that fix the way>" | null, "single": "<why no second way is worth looking at>" | null,
                "candidates": [{"id": "F01-A", "name": "...", "principle": "<how it does it physically>",
                                "meets": [{"requirement": "R02", "status": "yes" | "no" | "open", "why": "...",
                                           "basis": "source" | "estimate" | "open", "evidence": ["E03"]}],
                                "conditions": ["<when it can be used: material, scale, vessel, utility>"], "evidence": ["E03"],
                                "unknowns": ["U01"], "merges": ["F02"], "changes": "<what of the request's way it would change>" | null,
                                "agreed": "<the person's words that allow that change>" | null,
                                "unused": "<why no combination takes it>" | null}]}],
 "combinations": [{"id": "K01", "name": "...", "picks": {"F01": "F01-A", "F02": "F02-B"},
                   "checks": [{"on": "requirements" | "order" | "handover" | "interface" | "shared", "status": "ok" | "conflict" | "open",
                               "why": "...", "basis": "source" | "estimate" | "open", "evidence": ["E04"]}],
                   "compare": [{"criterion": "X1", "says": "<how it does on it, with a number and its unit where there is one>",
                                "basis": "source" | "estimate" | "open", "evidence": ["E04"]}],
                   "verdict": "recommended" | "alternative" | "rejected", "why": "<when it would be taken, or why not>"}],
 "selection": {"criteria": [{"id": "X1", "name": "...", "from": ["R12"], "why": "<when no requirement carries it>"}],
               "recommended": "K01", "why": "...",
               "depends_on": [{"unknown": "U01", "if": "<the value or the finding that would change it>", "then": "K02" | null}],
               "confirm": ["<what the person should look at before accepting>"]},
 "evidence": [{"id": "E01", "kind": "paper" | "manual" | "catalogue" | "standard" | "page", "title": "...", "url": "https://...",
               "doi": "10...." | null, "read": "abstract" | "full text" | "page", "checked": "2026-11-15", "note": "<what you took from it>"}],
 "modules": [{"id": "M01", "name": "plate_sealer", "title": "Plate sealer",
              "kind": "new" | "existing" | "manual", "needs_cad": true, "role": "process" | "carrier" | "utility" | "tool",
              "device": "<only for equipment the person placed: its id in input/layout.json>",
              "tool": {"opening_mm": [0, 40] | null, "grasp_mm": 120 | null, "closes": "<name in motions>" | null, "suction": true | false,
                       "step": "<file in input/robots/>" | null, "urdf": "<file in input/robots/>" | null},
              "asset": {"robot": "<its id in ROBOTS.md>", "gripper": "<optional>", "quote": "<only for a robot marked `share: no`>", "at": {"x": 0.60, "y": 0.40, "z": 0.02, "yaw_deg": 0, "on": "M04"},
                        "stops": [{"name": "at_sealer", "x": 1.40, "y": 0.60, "yaw_deg": 90}]},
              "requirements": ["R01", "R09"], "realizes": ["F01-A"],
              "purpose": "...", "principle": "...",
              "method": {"summary": "...",
                         "conditions": [{"name": "sealing temperature", "value": "...", "basis": "source" | "estimate" | "open", "evidence": ["E02"]}],
                         "quality": [{"name": "seal tightness", "target": "...", "check": "<how it is measured>", "basis": "...", "evidence": ["E02"]}]},
              "selection": {"criteria": ["<what the ways were compared on>"], "why": "..."} | {"given": true, "why": "<the request names it>"},
              "alternatives": [{"what": "<another way to do the task>", "rejected": "<why it was not taken>", "evidence": ["E05"]}],
              "equipment": {"mode": "automatic" | "automated_manual" | "custom", "maker": "...", "model": "...", "why": "...",
                            "evidence": ["E03"], "automation": ["<what is added to run it without a person>"], "open": ["..."],
                            "fit": [{"for": "R03" | "M01-R02" | "<name of a condition or quality target>", "needs": "<what the task needs>",
                                     "gives": "<what the device gives>", "basis": "source" | "estimate" | "open", "evidence": ["E03"]}]},
              "components": [{"id": "C01", "name": "...", "role": "...", "source": "buy" | "make" | "existing", "note": "...",
                              "provided_by": {"robot": "<its id in ROBOTS.md>", "part": "arm" | "tool", "tool": "<its name in ROBOTS.md>"},
                              "given": {"file": "<STEP file in input/files/>", "parts": [12, 13]},
                              "kind": "<linear actuator, motor, heater, press, power supply ...>", "maker": "...", "model": "...", "candidate": true,
                              "shape": "box" | "cylinder", "size_mm": [60, 60, 300], "axis": "z",
                              "at": {"x": 0.20, "y": 0.25, "z": 0.02, "yaw_deg": 0}, "motion": "<name in motions>",
                              "end": {"x": 0.20, "y": 0.35, "z": 0.02}, "sweep": {"size_mm": [w, d, h], "at": {...}},
                              "control": true, "why_here": "...", "basis": "source" | "estimate" | "open", "evidence": ["E04"]}],
              "motions": [{"name": "...", "type": "prismatic" | "revolute" | "continuous" | "orbit" | "other", "axis": "...", "range": "...",
                           "radius_mm": 1.0, "note": "..."}],
              "sequence": ["..."],
              "input_state": "...", "output_state": "...",
              "requires": [{"id": "M01-R01", "text": "...", "from": ["R01"]}],
              "size_m": [0.45, 0.30, 0.25], "place": {"x": 0.20, "y": 0.20, "yaw_deg": 0},
              "over": {"modules": ["M02", "M03"], "clear_m": 0.35} | null,
              "seats": [{"id": "S01", "name": "nest of the sealer", "item": "I01", "x": 0.20, "y": 0.22, "z": 0.085, "filled": false},
                        {"id": "S02", "name": "shelf", "item": "I01", "x": 0.12, "y": 0.10, "z": 0.02, "grid": [3, 2], "pitch_mm": [140, 100], "filled": true}],
              "power_w": 40, "cost": {"low": 0, "high": 0, "basis": "..."},
              "safety": ["..."], "sources": ["..."], "assumptions": ["..."], "open": ["..."]}],
 "items": [{"id": "I01", "name": "plate", "title": "96-well plate", "shape": "cylinder" | "box", "size_mm": [128, 86, 14],
            "mass_g": 40, "file": "input/files/plate.step", "quote": "<the words of the request that give its size>" | null, "basis": "...",
            "grip_below_top_mm": 8, "grip_at": {"at_mm": [-42, 0], "wide_mm": 20, "along": "y"} | null,
            "seats": [{"id": "S15", "name": "lid on the plate", "item": "I02", "at_mm": [0, 0, 12], "filled": true}]}],
 "batch": {"item": "I01", "count": 6, "ends": [{"item": "I01", "seat": "S07"}, {"item": "I02", "seat": "S15"}]},
 "links": [{"id": "L01", "from": "M01", "to": "M02", "item": "...", "by": "M05" | "operator", "note": "..."}],
 "operations": [{"id": "O01", "step": 1, "kind": "transfer", "item": "I01", "from": "S06", "to": "S01", "by": "M05" | "operator", "text": "..."},
                {"id": "O02", "step": 1, "kind": "transfer", "item": "I02", "from": "S15", "to": "S02", "by": "M02",
                 "motions": ["lid lift", "lid clamp"], "text": "..."},
                {"id": "O03", "step": 2, "kind": "act", "module": "M02", "motions": ["press"], "item": "I01", "from": "S01", "text": "...",
                 "wait_s": 60, "seconds": 600, "basis": "source" | "estimate" | "open"},
                {"id": "O04", "step": 3, "kind": "present", "item": "I03", "from": "S10", "to": "S10", "by": "M05", "grip": "top" | "side",
                 "at": {"seat": "S01", "above_mm": 20, "tilt_deg": 90, "hold_s": 5, "path_mm": [[-20, 0], [20, 0]]}, "text": "..."}],
 "repeats": [{"id": "X01", "operations": ["O05", "O06"], "until": "<the condition in words>", "decided_by": "O06", "max": 6, "expect": 1,
              "basis": "source" | "estimate" | "open", "else": "fail"}],
 "clearances": {"passing_mm": 2.0, "placing_mm": 1.0, "basis": "source" | "estimate" | "open", "why": "..."},
 "connections": [{"id": "W01", "kind": "power" | "signal" | "air" | "vacuum" | "liquid" | "dust",
                  "from": {"module": "M06", "port": "24 V DC out"}, "to": {"module": "M02", "port": "motor driver"}, "note": "..."}],
 "safeguards": [{"id": "G01", "kind": "stop" | "guard" | "interlock" | "electrical", "state": "designed" | "person" | "open" | "none",
                 "text": "<what does it, in one short sentence>", "why": "...", "modules": ["M05"],
                 "components": [{"module": "M05", "id": "C03"}], "connections": ["W07"]}],
 "workflow": [{"n": 1, "text": "<the step in the person's words>", "requirement": "R01", "module": "M01", "per": "sample" | "batch"}],
 "space": {"outline_m": [[0, 0], [2.0, 0], [2.0, 1.0], [0, 1.0]], "height_m": 1.2,
           "blocked": [{"outline_m": [[...]], "note": "..."}], "surface": "...",
           "solids": [{"id": "T1", "name": "<a table top, a beam>", "outline_m": [[...]] | "size_m": [w, d], "at": {"x": 0, "y": 0, "yaw_deg": 0},
                       "top_m": 0.9, "depth_m": 0.04, "fixed_to": "<only when a wall or the ceiling carries it>",
                       "section": {"what": "80 x 80 x 5 mm steel tube", "i_cm4": 141, "e_gpa": 210}, "note": "..."},
                      {"id": "T1L1", "name": "<a leg of T1>", "size_m": [0.06, 0.06], "at": {"x": 0.1, "y": 0.1}, "top_m": 0.86}]},
 "power_plan": {"peak_w": 0, "basis": "..."},
 "unlisted_robots": [{"name": "<a robot the request names that reference/ROBOTS.md does not list>", "kind": "arm" | "mobile" | "gripper",
                      "quote": "<the words of the request>"}],
 "questions": [{"id": "Q01", "text": "...", "why": "..."}]}
```

`checks`, `totals`, `rooms`, `process`, `layout`, `morph`, a module's `static` and `moved_from`, `verified` in a `provided_by`, the `screen` of a
candidate, the `state` of a combination and, unless you ask questions, `status` are written by the checker. Leave them out.

`basis` has three values everywhere: `source` (the value is taken from a source you name in `evidence`), `estimate`
(your own estimate) and `open` (it must be confirmed by the person or by a test before it is used).

## Fields

1. `requirements`: every task of the workflow and every condition, one each, in the person's own words and units.
   `group` says which block of the request it comes from. `level`: `must` unless the request calls it a wish
   (`prefer`) or leaves it undecided (`open`). A budget requirement carries its upper limit as a number in `limit`
   with the currency in `unit`; a power requirement its limit in watts. Do not change a number of the person.
   Write the statement so that it can be checked: what (which item, module or step), does or has what, under which
   condition, with which number; one thing per requirement. `source`: where it comes from (the block and the
   sentence of the request, a standard, a goal the request states); `parent`: the id of the requirement it refines,
   when it does (a requirement you derive from one of the person's to make it checkable names that one). `rationale`:
   why it stands and where its number comes from, in one or two sentences; when the request gives no reason, say
   what the task needs it for and mark it as your reading. `assumptions`: what it takes for granted (a sample
   property, a room condition, an existing utility). `rev` and `history` are written by the tool: leave them out.
   `accept`: what must be true for the requirement to count as met, as one sentence that can be decided, with its
   number where it has one ("each of the 6 plates ends covered on its shelf", "the high estimates add up to at
   most 40,000 EUR"). Do not repeat the requirement; say what is looked at. `verify`: how that is shown (`by`)
   and at which stage (`at`): `check` (a check a tool runs on the records and the geometry: `concept`, `cad`, `sim`
   or `system`), `replay` (the batch replayed with the assets, positions only: `system`), `simulation` (a run in the
   physics simulator, with forces: `isaac`), `person` (a person looks at the result and says so) or `test` (a test
   on the real device: `device`; this project does not carry it out, and the requirement then stays open here).
   Name the earliest stage that can really decide it: a sealing strength is not decided by a replay. `conditions`
   says under which conditions it is shown (which batch, which load, which positions, which settings of the run) and
   `method` what is measured or looked at and how the pass is decided from it, so that the check can be repeated; they
   are written before anything is run, and the results are filled in by the later stages, not by you.
   `checks` names the checks of the tools that test `accept`, out of the list below. Only they decide the
   requirement later: a record that says where it is carried, a part that names it, or a stage that was reached
   decide nothing.
   - `cost_sum` (concept): the high cost estimates of the modules add up to at most the limit of the requirement
   - `power_peak` (concept): the peak power of the modules is at most the limit of the requirement
   - `space` (concept): the footprints of the modules, as the concept sizes and places them, lie inside the outline,
     do not overlap and stay under the height limit
   - `batch` (concept): one batch followed on paper for the steps of the requirement: every item stands on the seat
     its operation takes it from, the seat it goes to is free and made for it, and every repeat can be played up to
     its limit
   - `batch_end` (concept): followed on paper, every item ends the batch on the seat `batch.ends` names
   - `margin` (cad): the numbers the CAD record works out for the requirement, or for what a module needs for it
     (`margins`: needs against has)
   - `model` (sim): the simulation model of every module that carries the requirement is built and its own checks
     passed
   - `layout` (system): the modules as drawn stand inside the space, under the height limit and clear of each other
   - `replay` (system): the rows of the batch that carry out the steps of the requirement are played by the models:
     none is missing, none runs into something, and the checks on those rows pass (positions only, no forces)
   - `end_state` (system): in the replay every item ends the batch where `batch.ends` says
   - `time` (system): the time the replay gives each operation the plan names in `verify.operations`, for every
     sample and round, against the `limit` of the requirement (`unit` s, min or h; `verify.sense`: `at_least` or
     `at_most`); with `verify.span: "batch"` in place of the operations, the time of the whole replayed batch, from
     its first row to the end of its last
   - `run` (isaac): what the physics simulator reports for the rows of its steps and for the modules that carry it:
     an item set down stays where the replay puts it, the joints reach their targets
   Name every check that compares what `accept` states and none that does not: a count or a place of the batch is
   compared by `batch`, `replay` or `end_state`; a duration the request states (hold for at least 5 min) by `time`,
   with its number in `limit` and `unit` and never by `replay`, which does not read how long a row lasts; a number the CAD must reach (a stroke, a clearance, a
   capacity) by `margin`, and then an entry of a module's `requires` that comes `from` this requirement states that
   number; a force, a grip or an item that must stay where it is set down by `run`. What `accept` states and none of
   these compares (a measuring accuracy, a temperature the content reaches, how clean something is) goes into
   `uncovered`, one sentence each: the requirement then stays undecided in this project and says why, which is the
   right result for it. A plan whose `by` is `check`, `replay` or `simulation` has `checks` or `uncovered`; one
   whose `by` is `person` or `test` needs neither. The tool marks every plan it finds without a mark as stated for the
   `accept` as it stands (`for`): never write or copy `for` yourself. Whenever you change `text`, `limit`, `accept`
   or `binding` of a requirement, write its `verify` again for the new wording, with its `checks` and `uncovered`
   and without `for`: a plan that keeps the mark of an earlier wording decides nothing.
   `binding` (a
   requirement of the workflow): `as_written` when the step must be done the way the request writes it (its order,
   its tool, its condition), `result` when only its outcome is asked and the way is yours to choose. When the
   request does not say, take `result` and say so in `assumptions`. Every `must` requirement has `source`,
   `rationale`, `accept` and `verify`; the checker leaves one without them undecided. An entry of a module's
   `requires` names the requirements it comes from in `from` (and the key of a request of another module it answers, as
   `M02:Q01`), and may carry its own `rationale`, `accept` and `verify` when its check differs from that of its parent.
2. `evidence`: every paper, standard, manual, catalogue or product page you took a method, a condition, a size or a
   price from, once, with an id. `read` says how much of it you read: `abstract` when only the abstract or a summary
   was open to you, `full text` when you read the section the value stands in, `page` for a product or catalogue
   page. `note` says in one sentence what you took. Never list a source you did not open.
3. `modules`: the units the system is made of. `kind`: `existing` for equipment the request says is there, `new`
   for a module to be designed, `manual` for work the request allows a person to do. `name` is a short lower-case
   name with underscores; it becomes a folder name. `requirements` lists every requirement the module carries or
   must respect. `role`: `process` for a module that does a task of the workflow, `carrier` for one that moves
   items between modules, `utility` for shared services (the control cabinet, dust collection), `tool` for a gripper of
   the person's own that an arm carries (below).
   `device`: when there is an `input/layout.json`, the person placed equipment before the design, and the design is built
   around it. `space.outline_m` is the rectangle from (0, 0) to `space.size_m`, `height_m` its third number when it is
   given. Every entry of `devices` is one module of kind `existing` that names it in `device` and keeps its `size_m`
   and its `place` as they are written there (metres and degrees, the middle of the footprint). An entry with a
   `robot` is that arm: the module's `asset` has this robot, `asset.at` has the entry's x, y and yaw_deg, and you
   give the height of the face it stands on. `points` are where items are put in and taken out, measured from the
   middle of the device before it is turned: a seat of the module lies there, within 50 mm. `file` is a STEP file in
   `input/files/` that shows the device: its components take their shapes from it (`given`, below). Never move,
   resize, replace or leave out what the person placed; put your own modules, the arm's stand and the control cabinet
   where they fit around it. When the workflow cannot be carried out with this layout, ask with `status`
   `"questions"`: say which device is in the way, by how much, and which move would solve it. A reply that asks to
   move such a device does not change this either: say in your final message that the person moves it on the layout
   of the concept page (`Move`).
   `asset` (optional): a robot arm that `reference/ROBOTS.md` lists is used as its maker provides it, CAD and
   simulation model, and is never drawn. Give its id from that list in `robot` and where its base stands in `at`
   (the frame of `space.outline_m`; `z` is the height of the face it stands on, `yaw_deg` its turn about the
   vertical; `roll_deg` 180 for an arm that hangs upside down from a beam or a ceiling, `z` then the underside it is
   bolted to: its base turned about its own x axis before the yaw). A robot arm belongs to the design only when the request asks for one or says one is there: take the
   one it names, or, when it asks for an arm without naming one, choose by reach, payload and price among the arms the
   list marks `share: yes`: the licence of their files lets the person share the finished project in public. An arm
   marked `share: no` is taken only when the person asked for that arm: `input/robots.json` gives its id, or the
   request or a reply names it, and then `quote` in `asset` gives those words as the person wrote them. A maker's name
   alone names no arm: take one of its arms marked `share: yes`, and one marked `share: no` only when it has no other.
   When no arm marked `share: yes` can do the work, ask the person. A reply about something else changes no arm.
   Every hand-over place the arm serves must lie within its reach.
   A design has as many robot arms and mobile robots as the request asks for or its work needs: there is no limit on
   their number, and they may be different robots. Each is a module of its own with its own `asset`, `by` of a
   `transfer` names the arm that carries it out, and one arm may hand an item to another at a seat both reach.
   A mobile robot of the list is an `asset` the same way, when the request asks for one or has one, chosen by the same
   rule of `share` and `quote` as an arm: `robot` its id,
   `at` where it waits (`x` and `y` of its middle, `yaw_deg` the way its front faces; it stands on the floor) and
   `stops`, every place it drives to, as `{"name", "x", "y", "yaw_deg"}` of its middle. Where it waits and at every
   stop its whole footprint (`size_mm` of the list, the length along its front) lies inside `space.outline_m` and off
   the blocked areas. What it carries stands on seats of its own module: a rack or a tray built on its top is drawn
   (`needs_cad` true; the description fields describe those parts, placed as the robot waits, their bottom on its top
   face, and so are its seats), `place` is where it waits and `size_m` holds the robot with them. It drives with an `act` of its module
   (field 10), and what stands on its seats goes with it. A robot arm may stand on it: the arm's `at` then has
   `"on": "<the id of the mobile robot's module>"`, is given in the frame of the space with the mobile robot where it
   waits, and goes with it; its reach is checked from where the mobile robot stands when it takes or sets an item.
   `gripper` (in `asset`, optional): the id of a gripper of the list's grippers that the arm carries in place of
   the one its line names. Choose one when the request names it, or when the items need an opening, a force or a
   payload the arm's own gripper does not give; without it the arm carries the gripper its line names.
   `input/robots.json`, when it is there, holds the robots the person chose before the concept, and the design follows
   it. `arm`: the id of a robot arm of the list, and every robot arm of the design is that robot; `"none"`: the design
   has no robot arm; `"auto"`: choose as above. `mobile`: the same for a mobile robot; with `"none"` the design has no
   mobile robot, and when the request asks for one, ask the person. `gripper`: the id of a gripper of the list, which
   every arm carries as `asset.gripper`; `"default"`: every arm carries the gripper its line names (no
   `asset.gripper`); `"own"`: a gripper of the person's own, as `own` describes it (`name`, and `step`, `urdf` or
   `text`; the files are in `input/robots/`); `"auto"`: choose by the request, as above: the gripper of the list it
   names, the one the arm's line names when it names none, and a gripper it names or describes that the list does not
   have as a gripper of the person's own, described by the words of the request (no file: the CAD stage draws it).
   The checker fails a design that differs from the choice.
   A robot arm or a gripper chosen there by its id, and a gripper chosen as `"default"` or `"own"`, goes before the
   words of the request: when the request names another one, the design uses the one chosen, does not stop to ask,
   and names the one of the request in the `open` of the arm's module.
   A gripper of the person's own is a module of its own with `role` `"tool"`. It has no `place`, `asset` or `seats`,
   because it rides on the arm, and every arm that carries it names the module's id in `asset.gripper`. Its `motions`
   hold the motion that closes it (and the one that opens it, when that is another), its description fields describe
   it (`input_state` and `output_state` may stay empty) and `size_m` is its envelope. `tool` gives what the system stage
   needs to mount it on the arm: `opening_mm`, the smallest and the largest distance between its fingers; `grasp_mm`,
   the distance from its mounting face to the line where it holds an item; `closes`, the name of the motion that
   closes it. A gripper that holds with a vacuum cup has `suction` true and no motions: its `opening_mm` and `closes`
   are `null` and `grasp_mm` is the distance from its mounting face to the face of the cup. Take each from the person's text or files. A value they do not give is `null`: never estimate it. The
   system stage measures it on the gripper's model. With a URDF (`urdf`: its file name, a `.zip` with its meshes included;
   `needs_cad` false) the model is that file, its motions are named as its joints, and the CAD and simulation stages
   pass it by. With a STEP (`step`: its file name; `needs_cad` true) the CAD stage takes the file as it is. With a
   text only (`needs_cad` true, no file) the CAD stage draws it from the description. Either way the simulation stage
   then gives it the joints of its motions.
   A robot arm or mobile robot the request names, by maker or by model, that the list does not have is not
   replaced by a listed one and is not drawn: unless `input/robots.json` chooses one in its place, stop before the
   design with `status` `"questions"`, one entry in `unlisted_robots` for each such robot (`name` as the request
   writes it, `kind` `arm` or `mobile`, `quote` the words of the request) and one question that asks the person to
   add its simulation assets or to name one of the list.
   An arm whose line says `motion no` has no motion data and would stand still in the simulation: never take it. When the
   request names it, ask in the same way, and name the listed arms nearest to it in reach and payload.
   A gripper the request names that the list does not have does not stop the design. Unless `input/robots.json`
   chooses another, it is a gripper of the person's own as above (a module of `role` `"tool"`, `needs_cad` true, no
   file), described from what the request and the maker's data sheet say of it: what neither gives is `null` and is
   named in the module's `open`.
   `needs_cad`: true for a new module. For an existing one it is true only for what is built around the device
   (a base plate, an adapter, a guard); the description fields then describe those new parts, and `components`
   names the device itself with source `existing`. Without such parts, and with a model of the device to be had,
   it is false.
   `provided_by` (a component): every component that the robot of the module's `asset` already contains says so:
   the arm itself (`part` `arm`) and the gripper it carries (`part` `tool` with the gripper's name from
   `reference/ROBOTS.md` in `tool`). The checker looks it up in the robot's files; such a component is not drawn and the CAD stage
   does not miss it. A gripper or tool the list does not have for that robot is a component of its own, to be
   bought or made and drawn.
   `given` (a component): when a STEP file of the person's shows the component itself, its shape is taken from there
   and never drawn anew. `file` is the file and `parts` the numbers of its parts in the list `reference/given/` has
   of that file (find them by assembly, name and box; take all that belong to the component, and leave out what only
   lies on it). They are cut out for the CAD stage, which loads them and draws only what is new around them. Say in
   `note` how the frame of the file lies in the frame the component is described in. Fingers or slides that a motion
   moves are components of their own, so that they can move.
4. `method` (a process module): how the task is done as an experiment. `summary`: the method in two or three
   sentences. `conditions`: every setting the result depends on (for heating: the temperature, the ramp, the hold
   time, the atmosphere; for pressing: the pressure, the hold time, the release), each with its value and
   its `basis`. A value from a paper is `source` only if that paper's material, scale and vessel are close enough to
   this request, and you say in `note` of the evidence what differs; a value from a paper of which you read only the
   abstract is `open`. A value for another material is never a verified default: mark it `estimate` or `open`.
   `quality`: what a good result is (yield, uniformity, recovered fraction, density, cracks), each with a
   target, the way to check it and its basis. A request that leaves a method, a material or a target to you asks for
   exactly this: propose it here and give the basis.
   `selection` and `alternatives` (a process module): how the way of doing the task was chosen. `alternatives`
   names the other ways you looked at that could do the same task (another principle, another kind of device, manual
   work where the request allows it), each with why it was not taken, in terms of the request (its conditions, the
   space, the budget, the samples) and with `evidence` where a source carries the reason. `selection` gives what the
   ways were compared on (`criteria`) and, in a sentence, why the chosen one is taken (`why`). When the request itself
   names the device or the method, `selection` is `{"given": true, "why": "<its words>"}` and no alternative is
   needed. Two or three real alternatives are enough; do not invent ways nobody would consider, and do not score
   them with numbers you cannot defend. A module that names in `realizes` the candidates it carries out has its
   choice in the chart (field 16) and needs neither of the two.
5. `equipment` (a process module): the device that does the task. Look first for a laboratory device that provides
   the conditions of `method`. `mode`: `automatic` when a device with its own control does the task and is only
   connected; `automated_manual` when a manual device does it and a robot or actuators work it (`automation` lists
   what is added: a lid actuator, a clamp, a feeder); `custom` when no device fits and the module is built here on
   the principle of a known device or method (`why` names that device or method, and `open` says how the module's
   performance will be checked). `maker`, `model` and `evidence` name the device; `why` says which conditions it
   meets, with the numbers of its specification. Changing how a device is used (another vessel, another fill,
   a robot instead of a hand) can change the result: say so in `open`.
   `fit`: the proof that the device suits, row by row: `for` names what is to be met (a requirement id, an id of
   this module's `requires`, or the name of a condition or quality target of `method`), `needs` the value the task
   needs, `gives` the value the device gives (its range, capacity, accuracy, from its specification), and `basis`
   with `evidence` says where `gives` comes from. Every condition of `method` has a row. A row whose `gives` you
   could not find is `open` with `gives` left out: the checker then counts what it is for as not shown. For a
   `custom` module `gives` is what the design is laid out for, an `estimate` until it is tested.
6. The description fields of a module with `needs_cad`:
   `principle`: how it does its job physically, in two to four sentences a designer can draw from.
   `components`: the main parts, each with its role and whether it is bought, made or already there. Start from
   parts that can be bought: for a bought part give its `kind` (linear actuator, stepper motor, linear guide,
   heater, press, pump, power supply ...), a `maker` and `model` that exist, and `candidate: true` while the CAD
   stage may still choose another one; its `size_mm` then comes from its data sheet (`basis` `source`, with
   `evidence`) or is your estimate. Made parts (a frame, a bracket, a holder, an adapter) are designed around the
   bought ones. Place every main component: `shape` and `size_mm` of its outer box (`box`: [width, depth, height];
   `cylinder`: [diameter, length] along `axis`, `z` when none is given) and `at`, the centre of the bottom face of
   that box in the frame of `space.outline_m`, in metres, with `yaw_deg` about the vertical. A component that moves
   names its motion in `motion` and gives where it stands at the far end of that motion in `end` (a slide, a lift),
   or, when it swings or tilts, the box that holds it over the whole motion in `sweep`. This rough layout is what the
   person sees: use the space well, and leave no part as a nameless box.
   A device that is bought or already in the laboratory is not one closed box either: take from its product page, or
   from the material the request gives, its own parts that move, open or connect (lids, doors, a split case, end caps
   or flanges, rails, valves, gas, vacuum and liquid ports, the controller), list them as its components, each that
   moves with its motion, and let the operations use them as the device is used (opened before it is loaded, closed
   and purged after).
   `control`: true for a power or control part (a power supply, a motor driver, a controller, a relay, a breaker,
   an emergency-stop relay). Such parts stand together in one module of role `utility`, the shared control cabinet,
   not in every module. A control part that must stay in its module (a driver built into a bought device, a sensor
   amplifier with a short lead) says why in `why_here`.
   `motions`: every part that moves relative to the module's frame: the kind of joint, the axis in words (vertical,
   along the width, about the holder's axis), and the `range`. A powered motion that sets the module's envelope or
   its clearances (a door or lid, a slide, a gantry axis, a lift) always gets its travel or angle as a number: the
   value the workflow fixes or the bought part's data sheet gives, or else your estimate from the sizes and the
   layout, written with its mark, as in "about 0.15 m (estimate from the layout)". A continuous rotation and the
   stroke inside a bought device need no range. A part that goes round a small circle without turning has the type `orbit` and its `radius_mm`. Any other motion that is neither one slide along
   a line nor one turn about an axis (a vibration) has the type `other`: its `note` says what it is and how large.
   Do not write either as a rotation.
   A Cartesian robot (a gantry, an XY table, a lift with a gripper, a linear transfer) is not taken from
   `reference/ROBOTS.md` and has no `asset`: it is a mechanism of the module it is built into, and it needs no choice
   and no question of the person. It has one entry in `motions` for each axis, in the order they carry each other
   (the first on the frame) and with its travel, and one for what grips. Its `components` name for each axis the guide,
   what moves it (a ball screw, a belt, a linear actuator), its motor with maker and model (a brake where it would fall
   without power), and the driver of that motor in the control cabinet.
   `sequence`: one use of the module, step by step, including who brings and who takes the item.
   `input_state`, `output_state`: the item as it arrives and as it leaves: container, open or closed, upright or
   not, held or standing free, what it contains.
   `requires`: what the geometry of this module must provide, as short sentences that can be checked on a CAD
   model, each with an id `<module>-R<n>` and the requirements it comes from. For example "holds one 96-well plate
   (128 x 86 mm) flat with its wells free from above".
   `safety`: the points of the request's environment and safety block that this module's design must take up, and
   places that need a second look: a spill path, a pinch point at a moving part, room for a connector or a cable
   that moves, a guard. These are notes for the designer, not proof that the point is solved.
   `safeguards` of the design (not of a module): one row or more for each of the four kinds. `stop`: how a person stops
   every motion, and from where. `guard`: what keeps people away from what moves. `interlock`: what stops a machine when
   its door or cover is opened. `electrical`: how the mains and a fault current are handled. `state` says how it stands:
   `designed` when components or connections of this design do it (name them in `components` and `connections`), `person`
   when the person has it already or has to provide it, `open` when it is not settled, `none` when this design has nothing
   it applies to, with the reason in `why`. A safeguard you only wish for is `open`. The person goes through these rows
   with the wiring after the layout; they do not replace a risk assessment.
7. `size_m` is the envelope of the module: width (x), depth (y), height (z) in metres. `place` is the centre of its
   footprint on the floor of the space, in the frame of `space.outline_m`, with `yaw_deg` about the vertical. A
   module the request says stands somewhere else (an existing cabinet next to the bench) gets
   `"outside": "<where it stands>"` instead of `place`: it is not drawn, the checks of the space leave it out and
   say so, and the later stages do not put it into the scene. The
   envelope holds every part of the module in every position of its motions: both ends of each travel (an open
   lid, an extended slide, a raised lift) and the covers, clamps, cables and connectors. No part of a module reaches
   into the envelope of another one or out of the space. The one exception is a carrier (a robot arm, a gantry),
   which must reach into other modules: its envelope holds its fixed parts and its rest pose, and the places it
   reaches are named in the `links`. A gantry whose frame stands over the modules it serves says so in `over`: their
   ids in `modules`, and in `clear_m` how high above the floor of the space the room under its frame and its raised
   axes is free; those modules stand inside its footprint and are lower than that. Where two modules meet (a cover over the gap between them, a hand-over
   place), say in the `requires` of both on which side of the border each part ends, with the sizes both need.
   The fixed things of the room that the modules stand on or hang from, and that are not drawn by a module (a given
   table, the beam of an overhead frame), are `space.solids`: an outline (or `size_m` [w, d] about `at`), `top_m` and
   `depth_m` (to the floor when not given). Nothing of the room hangs in the air: a table is its top and its legs or
   its frame, each leg a solid of its own from the floor to the underside of the top, and a beam has the posts that
   carry it; only what a wall or the ceiling carries says so in `fixed_to`. Where the request does not say where the
   legs are, put them at the corners, clear of what stands under the table, and say in `note` that they are estimated.
   The checker fails a solid that nothing carries down to the floor (Isaac Sim would not show it: a fixed collider
   does not fall). A table or a frame that is to be built for this system is a module, not a solid. The system draws
   them, puts them into Isaac Sim as fixed colliders and
   checks the modules and the arms against them; every body of a module that no joint moves must rest on the floor,
   on such a solid or on another body, and every arm's base on a drawn part of its module or on such a solid.
   Design everything that carries for its load, drawn by a module or not: a table, a frame, a stand, a bracket. The
   simulation takes every part as rigid and fixed, so it shows no support that bends, tips or is missing; the design
   must not have one. Every load has an unbroken way through drawn parts down to the floor, the wall or the ceiling.
   Supports stand under the load or on both sides of it, not in one line behind it; what has to hang out hangs out as
   little as the work allows and is braced or tied back. Count the weight twice for what moves: an arm weighs several
   times its payload and pulls hardest stretched out, the more so when it hangs from above. A solid an arm stands on or
   hangs from gives its `section`: what it is, the second moment of area about its weak way (`i_cm4`) and the stiffness
   of its material (`e_gpa`), as it has it or as you choose it. The checker works out from it how far the base of the
   arm gives and fails more than `placing_mm`. A frame a module draws is designed the same way: say in its `requires`
   what it carries and how little it may give.
   Leave room for whoever carries items to reach the hand-over place, and no more empty room than that.
8. `power_w`: the most the module draws while it works. `cost`: a range in the currency of the budget with its
   basis (a quoted part, a price class, an estimate). An item the budget does not cover is
   `{"excluded": true, "basis": "..."}`.
9. `items`: the things the system handles and moves: a plate, a tip rack, a tube, a lid. One entry per kind with its
   outer shape (`cylinder`: `size_mm` is [diameter, height]; `box`: [width, depth, height]), its mass and, when the
   request comes with a drawing or a STEP file of it, that file in `file`. Take the sizes from the request and its
   files; a size they do not give is your estimate, and `basis` says so. `quote` copies the words of the request
   that give the size, with their unit (six letters or more): the checker turns them into mm and compares them with
   `size_mm`, and it compares `size_mm` with what the file in `file` measures. "2x2 cm²" is a square of 20 x 20 mm.
   When the file and the request differ, take neither by yourself: ask the person. An item is not a module and no module
   draws it: the system stage sets the items on their seats. A cylinder stands upright. An item that is round about a
   lying axis (a roll on its spindle, a spool, a drum) is a `box` with `round`: "x" or "y", the axis it lies along: its
   size along that axis is its length and the other two are its diameter. The checks then turn it as a round body;
   without `round` its corners are taken to sweep out as it turns. An item with a square section that turns on a
   spindle and is not round says `round`: false.
   `made_by` (optional): the operation (an `act`) that makes an item which is not there as a body of its own when the
   batch starts: a sheet drawn off a roll, a piece cut from a strip, a powder poured out. Such an item still starts on
   a `filled` seat, the place where it lies once it is made, and no operation before that `act` has this `item`; the
   `act` itself may be written for the item it is made from. It is shown, and other things have to keep clear of it,
   only once that operation is over.
   Everything that is handled apart at any moment is an item of its own: a lid that comes off its plate, a cover, a
   filter, a tip. An item that stands on another one has a seat there: `seats` of the carrying item, with
   `at_mm`, the centre of its bottom face seen from the centre of the carrier's bottom face (a lid on a plate:
   [0, 0, <height of the plate up to where the lid sits>]). Such a seat moves with its item.
   `locked` (optional, on such a seat): true when what stands there is fastened to the item until a module takes
   it off (a screwed cap, a clamped lid): a gripper that holds the item then takes the two as one. State it only
   when the request, its files or the process say so (a station that unscrews the cap); what only lies on the item
   is not locked, and a gripper must hold the item below it.
   `grip_below_top_mm` (optional): how far below the item's top a gripper holds it, when 15 mm does not suit (an
   item that is poured from is held near its middle, so that the gripper stays clear of its mouth).
   `grip_at` (optional): the part of the item a gripper holds, when that is not its middle: a handle, a tab, a rim. Without it
   every check and the replay hold the item at its middle. `at_mm` is the point between the fingers, [x, y] from the middle of the
   item; `wide_mm` how wide the item is there; `along` "x" or "y", the direction the fingers close in. The fingers are as broad
   across that direction as `reference/ROBOTS.md` gives them: put the point where they meet nothing of the item but this part,
   over its end when it is shorter than they are broad. Take the numbers from the drawing of the item.
   `hollow` (a cylinder that is open at its top: a jar, a beaker, an uncapped vial): `{"wall_mm": 2, "floor_mm": 3}`, the
   thickness of its wall and of its floor. Without it the item is solid in every check and in the simulation, and a probe, a
   stirrer or a needle that goes into it stops on its mouth.
   `neck` (a cylinder that is narrower at its top: a vial, a bottle, a flask): `{"d_mm": 22, "from_mm": 45}`, the diameter of
   the neck and the height above the item's bottom where it starts. Without it the item is as wide at its top as at its foot,
   and it cannot be told whether what works on its cap or stopper clears its shoulder. Give it for every item that carries one.
   `seats` (in a module): every place where an item stands or is held in that module: a rack slot, the nest of an
   instrument, the holder of a heater, the gripper of a lid lifter that holds the lid while the plate is open, and the place
   where every item waits when a batch starts and where it must be when the batch ends. `x`, `y`, `z` are the centre of the item's bottom face in the frame of
   `space.outline_m`, in metres, `z` above the floor of the space; the item stands upright there. A row or a grid of
   equal seats is one entry with `grid` [along x, along y] and `pitch_mm`; its seats are counted `S02.1`, `S02.2`, ...
   along x first, from the given point (along y first with `first` "y", which the tool writes when the person turns the
   module). `filled`: an item stands there when a batch starts; every item of the batch
   starts on a filled seat. The whole item lies inside the envelope of its module. A seat a robot arm serves is
   reached straight from above by the arm's gripper,
   whose outer size `reference/ROBOTS.md` gives. Do not estimate the room it needs: `tools/concept.py` works it out
   for every such seat (the fingers beside the item, the linkage and the body above them) and the description of the
   module lists it in numbers. Write into `requires` that this room is free. A lid, a door or a cover over such a
   seat must move clear of the whole room: give its travel in `motions` as a number that does so. Seats that stand
   close together must leave the fingers' room free of the neighbouring items in at least one closing direction
   (along x or along y of the space); the check says for each seat which directions are free. When the list gives
   no outer size for the gripper, say so in `open` and keep the top of the item and 100 mm around it free.
10. `links`: one for every hand-over of an item from one module to the next: what is handed over and in which
   state, and who carries it (`by`: a module, or `operator`). Who carries follows the request: a robot arm, a
   mobile robot or another carrier only when the request asks for it or has it; a person (`operator`) wherever the
   request allows manual work; nobody where two modules hand over directly. Do not add a carrier the request did
   not ask for. If the request allows no manual work at that point and names no carrier, axes built into a module carry
   the item where the places lie along straight lines from each other; otherwise ask the person. The moves
   themselves are written as `operations`.
   `batch`: which item is the sample (`item`), how many of it one batch has (`count`), and where every kind of item
   must stand when the batch is over (`ends`: the kind and a seat, the id of a row of seats, or a list of them when it may be any of several). A request that
   ends with the samples back in a store, a rack or an output place says so here; every item that was taken apart
   (a lid) or used (a tip) ends somewhere too.
   `operations`: everything that happens to the items in one batch, in order, each under the workflow step it
   belongs to. The checker follows every item through the whole batch with them, so nothing may be left to be
   understood: taking a lid off and where it waits, putting it back, every carry between two seats, every pour,
   the way back to the store. Three kinds:
   `transfer`: an item goes from the seat `from` to the seat `to`. `by` is who moves it: a robot arm (the module
   with the `asset`), `operator`, or a module that moves the item with its own
   mechanism (a lid lifter, a shuttle, a gantry) between seats that mechanism reaches, its own or those of other
   modules; then `motions` names the motions of that module that do it, in
   order. One movement that takes several items on at once (a turntable, a belt with pockets) is one transfer per item,
   written one after the other, the item in front first, all with the same `motions`: the first has the time of the
   movement, the others `seconds` 0. The seats of such a module are stations, places in the space that stay where they are:
   the pockets go from one to the next, and the drawn pose has a pocket at every station.
   An item that such a module lets go above its seat, so that it falls onto it (a used tip into a waste well), has
   `drop_mm`: how many mm it falls. Without it the item is set down on the seat.
   `present`: who carries the item (`by`) takes it from `from`, holds it over the seat `at.seat` with the centre
   of its top `above_mm` above the top of what stands there, turned `tilt_deg` from upright, for `hold_s`, and sets
   it on `to` (often the seat it came from): pouring one container into another, showing a sample to a camera.
   When the work is a movement (brushing, wiping, spreading, scraping, stirring, pouring along a line), `at.path_mm` gives
   it: two or more points `[dx, dy]` or `[dx, dy, dz]` in mm from that place, along x, y and z of the layout. The item
   comes down over the first point, goes through the others in straight lines, held as it is, and leaves from the last;
   `hold_s` is then what the whole path takes. A stroke there and back is written out point by point. A tool that touches
   the work has `above_mm` equal to its own height, less by what it is pressed in (2 mm at most). Without `path_mm` the
   item stays still: a movement that only the text or a note describes is never carried out.
   `act`: a module (`module`) works with the motions it names in `motions` while the item (`item`, on the seat
   `from`) stays where it is: clamping, sealing it, heating it, measuring it. `motions` is empty when
   nothing of the module moves. When a person does it by hand (opens a door that has no drive), `by` is `operator`.
   A robot arm works only through `transfer` and `present`: the way there, taking hold, letting go and the way back to its
   rest pose belong to them. Its `motions` hold only what the CAD of its own module moves, and an `act` that waits until the arm is
   out of the way has none. A mobile robot drives with an `act` of its module whose `motions` is
   `["to <stop name>"]`; it stays at that stop until it drives again.
   A seat is named by its key (`S01`, `S06.3`), by the id of a row, a grid or a seat on an item that exists several
   times (`S06`, `S15`: for the n-th sample the n-th one), or by a list of keys, one per sample.
   Times are numbers, never words alone. Whenever the request or your method states how long something takes or
   how long to wait, the operation carries it: `seconds` (how long the operation lasts: "heat for 10 min" is 600)
   and `wait_s` (a fixed wait before it acts: "after 60 s the sensor reads" is 60), with their `basis`. The text may
   say it too; the later stages and the replay read the numbers.
   `repeats`: whenever operations are done again until something holds ("wash, measure, wash again if the reading is too high,
   at most 6 times"), write them once as operations and name the repeat: `operations` (the ones that are done again,
   in order; they follow each other in the list), `until` (the condition in words), `decided_by` (the operation
   whose result decides: a check, a measurement), `max` (the most rounds in all, counting the first), `expect` (the
   rounds you expect in a normal batch, with `basis`) and `else` (`fail`: when the condition is still not met after
   `max` rounds the batch stops as failed). Do not write the further rounds as more operations or a longer time. A
   round must end where it began: the checker plays every round up to `max`.
   `grip` (`transfer` and `present` by an arm): `top` (the gripper comes straight down over the item; the default)
   or `side` (the gripper lies level and holds the item from the side, its body beside the item). An arm cannot
   pour from an item it holds from the top: its gripper is in front of the mouth. A pour by an arm needs `side`,
   and a seat with free room beside the item where the gripper's body can be. A tool that has them offers two more
   (the robot's record says so): `suction` (the tool's vacuum cup on the middle of the item's top; the gripper stays
   as it is; a vacuum gripper always holds this way) and `rods` (the item held from above between the tips of the
   tool's two finger rods, which lie beside the tool's axis, so that the gripper's body stays outside a frame the item
   goes into; the rods close with the fingers). Use `rods` where the device's own program holds the part that way.
   A part that covers, clamps or blocks a seat another module serves (a lid, a door, a clamp, a hood) moves only in an
   operation of its own module. Write the whole order as operations: the `act` that opens it (with its motion), the
   `transfer` of the arm, the `act` that closes it, the work, the `act` that opens it again, the `transfer` that takes
   the item out. Nothing of a module moves during another module's operation, and a motion no operation names is
   never played; the checker fails a part that must give way for the arm and that no operation moves. What is done
   only when the cell is set up or serviced is not an operation of the batch.
11. `connections`: every line between two modules, one each: mains and low-voltage power, signal and bus cables,
   compressed air, vacuum, liquid and dust-collection hoses. `from` and `to` name the module and the port (the
   terminal, the socket, the fitting) the line ends at. Every powered new module is fed from the shared cabinet.
   Keep the lines short: stand the cabinet where its cables to the modules are short and where a person can reach
   it, and do not lead a line through the way of a moving part or of the carrier.
12. `workflow`: the steps of the request in order, each with the module that does it and `per`: `sample` when the
   step is done for each sample, `batch` when it is done once for all of them (heating a whole tray). Steps per
   sample that follow each other are gone through for the first sample, then for the second, and so on; give two
   such steps different values of `block` (any word) when the first is to be done for every sample before the
   second starts.
13. `power_plan` (optional): when not everything runs at once, the highest power drawn at one time and why.
    `clearances`: `passing_mm` is how far a moving part (a gripper body, a slide, a head) stays from an item it
    passes and does not hold, and from what stands on that item, with its `basis` and one sentence `why`. Lay out
    travel heights with it, and count an item with what stands on it (a plate with its lid is as high as both).
    Without it 2 mm applies. The descriptions carry it, and the later stages check it. `placing_mm` is how far off an
    item may be when something puts it into a place: the error of the arm with its grip, of a mechanism or of a
    person, and of where the place itself was mounted (about a millimetre for made parts), not the repeatability
    of the arm alone. Every place then leaves its item that much room on every side and has a lead-in, jaws open
    that much wider, and an item that an operation needs more exactly is centred or clamped by a moving part:
    count those parts and their motions in the modules. Without it 1 mm applies. The design is for the device as
    it is built and run: no hand-over, grip or passage is planned at a gap of zero.
14. `sources`: other references you used for a principle or a number that are not in `evidence` (the library, a
   file of the request), each as "what it is: where". `assumptions`: what you assumed or estimated. `open`: what is
   not decided and who must decide it. A number without a source is an assumption and is written as one.
15. `unknowns`: every value nobody has fixed that a decision of the design hangs on (a property of the sample, a
   quantity, a tolerance of the result, a size of an item the request does not give, a utility that may not be
   there), one entry each: `what` it is, `needed_for` (the decision: which device, which size, which travel), the
   `modules` and `requirements` it touches, `assumed` (the value you take for now, or null), `decided_by` (who can
   settle it: the `person`, a `test`, a `supplier`, or the `cad` stage), and `critical: true` when the choice of a
   device or a main dimension hangs on it. A critical value is never passed over in silence: ask the person (step
   13 of the session) or state the value you assume. A requirement an unknown touches is not counted as met by the
   checker, whatever else holds, and the descriptions of the modules it touches carry it to the next stage. A
   module's `open` keeps what is merely not decided yet and changes no choice.
16. `functions`, `combinations`, `selection`: how the ways of doing the tasks were found, combined and chosen. They
   are written before any module is designed (steps 2 to 5 of the session), and the tool records when.
   `functions`: what must physically happen to the items for the workflow to run, one each, as a verb and an object
   with no device in it ("heat the plate to 60 to 90 degrees C", "take the lid off the plate", "move a plate between two places"): every
   task of the workflow, and the supporting functions it cannot run without (rule 2). `requirements` names the
   requirements a function comes from; every `must` requirement of the workflow has one.
   `candidates`: the ways to carry out a function that work on different principles (another physical effect,
   another kind of device, manual work where the request allows it), as published work, standards and product pages
   show them. Each has a `name`, its `principle` in one or two sentences, its `evidence`, its `conditions` (when it
   can be used at all: the material, the scale, the vessel, a utility it needs) and its `unknowns` (the open values
   it rests on). `meets` sets it against every `must` requirement of its function and against any other requirement
   it bears on (the space, the budget, the power, safety), one row each: `yes`, `no` or `open`, with the reason and
   its `basis`. A `yes` needs grounds: a source whose relevant section you read, or your own estimate with its
   reasoning. Without them write `open`: missing grounds never count as met. The tool then says which candidates
   stand (`screen`): one with a `no` on a `must` requirement is dropped; one with an open or a missing row, a `yes`
   called a source without one that was read, or a critical open value with no value assumed, is not decided.
   List the candidates that someone who knows the field would consider, and no more: do not add one to fill the
   table. When the request fixes the way, write its words in `given` and the one candidate; when no second real way
   exists, say why in `single`.
   A candidate does the task the way the request writes it. One that would change the request is kept in the chart
   and marked: `merges` names the other functions it also does (two steps of the request done as one), `changes`
   says in a sentence what else it changes (a step skipped or moved, another tool or vessel than the one named).
   Such a candidate is not designed unless the person allowed it (`agreed`: their words, quoted word for word from the request or
   from a reply; the tool looks for them there, and words it does not find allow nothing). "Wash the plate, then dry it" is not met by a step that does both at once, however well
   that works: offer it to the person as an alternative.
   `combinations`: candidates put together, one for every function (`picks`; a candidate that merges another
   function is named for both). Do not list every product of the table: leave out what the screen dropped and form
   the combinations that really differ. Start from the centre, which takes for every function the candidate that
   stands with the fewest open points (open rows of `meets`, open values), and form the others by changing one or
   two picks of it, so that each shows what one other choice gains or costs. The tool records how many combinations
   the candidates that stand allow, how many you examined and how many picks each changes of the centre. Every
   candidate that stands is examined in at least one combination, or says in `unused` why it goes with nothing.
   A combination is examined on five points, with one or more rows of
   `checks` each: `requirements` (the conditions no single function carries: the space, the budget, the power,
   safety, taken together), `order` (the steps in the order the request gives, each done as its `binding` says),
   `handover` (the item leaves one candidate in the state the next one needs: its container, open or closed, held
   or standing, what is in it), `interface` (what the candidates need from each other and from the room: a supply, a
   signal, a mounting, reach) and `shared` (a device, a carrier or a place that two functions use: can each have it
   when it needs it). `ok` says why; `conflict` ends the combination; `open` is what you could not settle. When a
   point turns on a fact that can be looked up (a size, a range, whether two things fit), look it up now with the
   search tool and name the source; do not settle it by assumption. What stays without grounds stays `open`.
   `selection`: `criteria` are what the combinations that stand are compared on, each from a requirement (`from`: a
   wish of the person, a limit with room to spare) or with its reason (`why`). `compare`, in every combination
   without a conflict, says how it does on each criterion, in words and with a number and its unit where there is
   one. No scores, weights or sums: a number you cannot defend decides nothing, and the checker refuses the fields.
   `recommended` names one combination and `why` says in two sentences what decided. Every other combination gets
   its `verdict`: `alternative` (worth designing instead; `why` says when) or `rejected` (with the reason; one with
   a conflict is always rejected). `depends_on`: the open values and findings that would change the recommendation,
   each with what would have to turn out (`if`) and where the choice would then go (`then`); every critical open
   value under a picked candidate is named. `confirm`: what the person should look at before accepting. You
   recommend the best supported of the combinations you examined; you do not claim that it is the best possible.
   `realizes` (a module): the candidates of the recommended combination that the module carries out. Every picked
   candidate is carried out by a module, and no module carries out one that was not picked. The description of the
   module takes the candidate to the CAD stage, which draws that way of working and no other.

## Rules

1. Carry every `must` requirement. If the conditions cannot be met together, keep the requirement, leave the check
   failing and say in `open` what would have to give.
2. The fewest modules that still do the whole workflow. A task is not automatically a module: merge functions
   that share a mechanism or a place, and add a supporting function (holding, moving, opening, supplying,
   collecting, cleaning) only when the workflow cannot run without it.
3. States must connect: what leaves a module is what arrives at the next one. No step is left to a hand that the
   request does not allow: opening and closing a lid, docking, clamping and releasing, filling and emptying.
   The checker follows one whole batch through the `operations`: every item must stand on the seat an operation
   takes it from, every seat it goes to must be free and made for it, and at the end every item must stand where
   `batch.ends` says. It also plans every way of a robot arm from seat to seat, with its gripper and the item,
   through the placed components taken as boxes and past the items on the other seats; a way that meets something
   fails. Remove such a fail by changing the layout, the seats, the heights or the order of work, and place the
   components where they really are: the check is only as true as the boxes.
4. Use existing equipment and manual work only where the request allows it.
5. Say what is a fact from a source, what is an estimate, and what is a new design of yours.
6. You do not claim that the system works, is safe, can be built or is the cheapest, nor that a method gives the
   quality its paper reports. The concept is a proposal the later stages and the real experiment test. What the
   project can show is that the design agrees with the request as written (each requirement against its `accept`,
   in the way `verify` names); whether it serves what the person wants in the laboratory is theirs to judge.

## A plan of an existing device (goal twin)

When the device exists and its CAD is given, stage 1 plans instead of designing: the same `design.json`, with these
differences. `plan` is written: `{"of": "existing", "sources": ["cad", "video", "description", "photos"] (those given),
"assumptions": ["<a value no evidence gives, and what was taken>"], "open": ["<what stays unknown>"]}`. The modules are
those of the project with their ids and names as given, `kind` `"existing"`, `size_m` and `place` from the box of
their CAD; `requirements`, `functions`, `combinations`, `selection`, `method`, `equipment`, `components` and `requires`
are left out (the checker asks for none of them), `requirements` stays empty unless the description states one.
Every operation carries `basis` and `evidence`: a list of `{"kind": "video", "t_s": 12.5 | [75, 77]}`,
`{"kind": "description", "text": "<the sentence>", "ref": "<its source>"}`, `{"kind": "photo", "file": "..."}`,
`{"kind": "cad", "file": "..."}` or `{"kind": "assumption", "text": "<what was taken and why>"}`. A module whose model
exists carries `steps`, the motion sequence stage 3 plays, one row per move: `{"joint": "<a moving joint of the model>",
"to": <target in the joint's unit>, "start_s": 0.0 | "after": <index of an earlier step>, "wait_s": 0.5, "speed": null,
"operation": "O01", "wave": {"amplitude", "frequency_hz", "seconds"} (a swing), "basis": B, "evidence": [...], "note": "..."}`
(`start_s` or `after`, not both; `to` within the limits of the joint). The plan never sets `status` to `"questions"`:
what it would ask is written in `plan.open`, the value taken for now in `plan.assumptions`, and the row that rests on it
has an `assumption` as its evidence and `basis` `open`. The checker reports an operation without evidence as a failure,
one that rests on an assumption alone as `unknown`, a step whose joint the model does not have or whose target leaves
the limits as a failure, and does not compare the footprints of the modules with each other (they stand where the CAD
has them).
7. When the budget, the space or the power is so far short that no design of this kind can meet the `must`
   requirements (the cheapest device the workflow cannot do without costs more than the whole budget, the equipment
   cannot stand in the space, one device alone draws more than the supply), do not design: set `status` to
   `"infeasible"` and write the reason in `infeasible`, one line in English with the numbers that show it. Keep the
   requirements; the other lists may stay empty. A design that only misses a limit by a margin a cheaper part or a
   tighter layout could close is not infeasible: design it and leave the check failing (rule 1).
8. Sizes, ports and specifications of a product are facts you may use. Do not copy a maker's drawing, picture or
   text into the design, and do not download CAD files in this stage.
