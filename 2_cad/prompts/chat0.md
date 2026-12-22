Round 0, a change the person asks for. The person looks at the review page `{PAGE}` (your parts are listed there; a click shows a box around them). The person replied:

{REPLY}

- Make the change in `work/cad/build.py` and run it, so that it writes `{REVISED_NAME}` anew{CAD_BASE}. Change the code of the parts the change touches; a part the change does not touch keeps its name, its shape and its place, and a part that stays keeps its name even when its shape changes (the record, the model and the approvals hold on to the names). Update `revised_log.txt`, `work/cad_revisions.json` (its `note` says what changed and why, in their words) and, if it exists, `work/trace.json` (parts added, removed or renamed, with the routes, `explain`, `openings` and `margins` kept true to the CAD; a caution the change touches gets `status` "resolved" when the CAD now answers it and "needs_check" when no change of the CAD can settle it, with one sentence in `resolution` on what changed and what the real device must still confirm; the others stay as they are), and say in one sentence what you changed, in plain English, without coordinates or part ids. The review page is rebuilt after your reply.
- A file that is now in `input/vendor/` for a part whose record has `get` is that part's model from now on: bring it in as it is (`"model": "supplied"`, `"share": false`) and remove `get`.
- Ask nothing. Where their words leave a size or a place open, choose it yourself and say that it is your estimate. If they only comment or agree, answer in one sentence and change nothing.
- {TURNS_LEFT}
- Do not write `round0/DONE`: the person ends round 0.

Work only inside the current working directory, as before. Never stop processes by name or by filter; stop only a process you started, by its PID.
- If the change needs something of another module that the description does not give (a valve, a port, a line, a clear space there), do not leave it as a caution in words: add it to `"requests"` of `work/trace.json` (`{"id", "of": <the other module>, "connection": <the connection it changes, or null when it needs a new one or is not about a line>, "what", "why", "part", "caution"}`). It is given to the concept and to that module with the next words of the person there, and stays open until both have followed.
