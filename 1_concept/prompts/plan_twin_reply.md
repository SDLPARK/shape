The person read the plan (`system.md`) and replied:

"{REPLY}"

Treat the reply as the person's own words about the existing device: a fact the evidence did not give, a correction of an operation or a motion step, or a change of what the simulation should show. Change `design.json` accordingly without asking back. A fact the person gives becomes the evidence of the rows it settles (`{"kind": "description", "text": "<the person's words>", "ref": "reply"}`, `basis` `source`), replaces the assumption it answers in `plan.assumptions` and `plan.open`, and the steps that rested on it are written again. Keep every module's `id` and `name` as they are, design nothing, and do not set `status` to `"questions"`: what the reply leaves open stays in `plan.open`. Then run `tools/concept.py check design.json`, remove every `fail` you can by correcting the plan, and run `tools/concept.py render design.json .`. `reference/modules.json` is written anew before every reply: a model finished since the plan was written is in it with its joints, and a step names a joint of the model (name, unit, limits, `axis`: the way the body goes when the value grows) as soon as the model is there.

Write the empty file `READY` last. Your final message says in two or three plain sentences what you changed and what is still assumed. It asks nothing.
