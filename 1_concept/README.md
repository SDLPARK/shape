# 1_concept: workflow to module descriptions

One agent session turns the request into a concept: the modules, the hand-overs between them, the layout, and one
description per module for stage 2. The person reads it, may ask for changes, and accepts it.

| The agent gets | File |
|---|---|
| The request | `input/workflow.md`: workflow, space, budget, power, environment and safety, optional wishes |
| Its plan | [`prompts/concept.md`](prompts/concept.md) (`concept_reply.md` when the person replies) |
| The format | [`guidelines.md`](guidelines.md): `design.json`, the one file the agent writes |
| A checker and writer | [`concept.py`](concept.py) |
| References | `2_cad/library/LIBRARY.md`, the index of the CAD library; `robots/ROBOTS.md`, robot arms used as their makers provide them |

```
concept/design.json                   requirements R.., modules M.., hand-overs, workflow steps, layout, checks, totals
concept/system.md                     the whole system on one page
concept/descriptions/M01_<name>.txt   one module: principle, components, motion, one use, requirements M01-R..
```

`system.md` and the descriptions are written from `design.json` by `concept.py`, so they cannot disagree.

## Checks

`python concept.py check design.json` marks each as pass, fail or unknown (`render design.json OUT` writes the
documents):

1. every task has a module, and every change of module has a hand-over with both states written down;
2. the footprints lie inside the space, do not overlap, and stay under the height limit;
3. the cost ranges stay under the budget and the power under the limit;
4. every safety constraint is taken up by a module that says how;
5. every module that needs CAD has the fields stage 2 reads;
6. a robot taken from `robots/` is in the list, and the seats (or, without seats, the modules) it serves lie within
   its reach; its gripper opens wide enough for the items it moves, and the room it needs over each seat it serves is
   free of the items on the neighbouring seats in at least one closing direction;
7. every seat lies inside the envelope of its module with the whole item and what stands on it, and a link that
   moves an item names a seat of that item in both modules;
8. a component that names the module's robot asset in `provided_by` is found in that robot's files (the arm, or a
   tool with its joints and meshes), and an existing component of such a module that names none is listed;
9. every repeat (`repeats`: operations done again until a condition holds, at most `max` rounds) can be played up to
   its last round, and the times the operations state (`seconds`, `wait_s`) are added up for a normal batch and for
   every repeat at its limit (`totals.time_s`);
10. (format v5) every `must` requirement says what counts as met (`accept`) and how and at which stage that is shown
   (`verify`), and a requirement of the workflow whether it is bound as written or by its result (`binding`);
11. (v5) a requirement that an open value touches (`unknowns`) is left undecided, and an open value a device choice
   or a main dimension hangs on is asked of the person or carries the value assumed for now;
12. (v5) a process module says how its way of doing the task was chosen (`selection`) and which other ways were
   looked at (`alternatives`), and sets what the task needs against what its device gives, row by row
   (`equipment.fit`): a condition without a row, or a row that is open, is left undecided.

`walk(design, outcomes)` gives one batch row by row; `outcomes` says after how many rounds each repeat's condition is
met (or `"never"`: the batch then stops at the limit). Nothing here can tell whether a condition holds.

When the budget, the space or the power is far too short for any design, the agent proposes none: `status` is
`infeasible` and `infeasible` gives the reason in one line.

The checks compare the concept's own statements. They do not show that a mechanism works, is safe or can be built.
The alternatives are a comparison of statements too: no scores, and no claim that the chosen way is the best one.

13. (v5) every `must` requirement has its record: where it comes from (`source`), why it stands (`rationale`), what counts
   as met and how that is shown; the tool keeps a version and a history for each (`rev`, `history`).
14. (v5, kind `selection`) the chart of candidates: every must step of the workflow has a function; a function has
   candidates on different principles, or says why it has one; a candidate is set against the must requirements of its
   function, and one without grounds for a `yes` is not decided; one that would change the request is not taken without
   the person; the combinations are examined on five points and a point not looked at is not counted; the recommended
   combination stands, is compared without scores, names what would change it, and is what the modules carry out; and
   the record of `chart` and `combine` shows that the chart was set up before any module was designed.

`python concept.py chart design.json` and `python concept.py combine design.json` are the two gates of the session:
each prints how the candidates and the combinations stand and what is still to do, and writes one line into
`logs/morph.jsonl`. They need no modules; `check` needs the whole design.
