[中文说明](README.zh-CN.md)

# orca-governor

Orca is the office and calendar that runs your agents. **orca-governor** is the simple checklist that keeps them from wasting calls, guessing facts, or overwriting each other.

Orca already picks the folder, the schedule, the messages, and where a result is stored. This project answers the four questions that checklist is for:

1. **Don't wake up every agent** (`budgeted-router`). Call only the few agents you actually need, set a clear limit, and write down why the rest were skipped.
2. **Check facts before quoting them** (`evidence-gate`). Tag each source `VERIFIED`, `UNVERIFIED`, `STALE`, or `REJECTED`. A short summary is not the whole source, and a score cannot let a guess through.
3. **Review before saving** (`assurance-arbiter` and `proposal_gate`). Proposing a change is separate from saving it. An independent check returns `PASS`, `WARNING`, or `BLOCK`. A `BLOCK` always stops the save. A version check (`base_state_version`) stops two agents from overwriting each other.
4. **Summarize only what passed** (`brief-synth`). The recap uses only the approved facts from that save. No last-minute guessing, and no quiet change of plan.

Version 0.1 is a Python 3.10+ library. It uses only the Python standard library. It does not start agents, read the clock, lock a file, or send a message. You (or a host such as Orca) do those jobs and hand this library the facts.

## What changes with orca-governor (Before vs. After)

Orca still picks the folder, the schedule, and the messages. The checklist is what changes on an ordinary run, when agents would otherwise wake everyone, quote a guess, or save over each other.

| Question | Without `orca-governor` (Orca alone / prompt-only) | With `orca-governor` |
| --- | --- | --- |
| **Who gets called** | Every agent can be woken, and the work can fan out with no cap. | Only the minimum needed roles run, capped by `max_fan_out` and `max_cost`. Every skipped role gets a written reason. |
| **What counts as a fact** | A guess, a stale page, or an abstract-only read can slip into the output. | Every source is tagged `VERIFIED`, `UNVERIFIED`, `STALE`, or `REJECTED` before anyone can cite it. |
| **How changes get saved** | Parallel workers can overwrite each other, or publish even when a reviewer objects. | An independent check returns `PASS`, `WARNING`, or `BLOCK`. `BLOCK` always stops the save. A version-checked single commit gate stores an immutable receipt. |
| **What goes into the final recap** | A summary can invent extra steps, or mix in claims that were never checked. | The brief only recaps `VERIFIED` facts from the saved version, under a strict length cap. If the save was refused, the brief stays `NOT_RUN`. |

Both included fixtures start at version 4. The split is easy to see:

- Without the checklist, the stale "40 units" notice and the abstract-only read can still be written into version 5 and copied into the recap.
- With `orca-governor`, `blocked_case` refuses the request to contact every role. The implementer is skipped for the fan-out cap, and the planner is skipped as not relevant, each with a written reason.
- The abstract is `UNVERIFIED`, the old notice is `STALE`, and the hash that does not match is `REJECTED`. Assurance returns `BLOCK`, so the save is refused.
- `blocked_case` stays at version 4, the facts stay empty, and the brief stays `NOT_RUN`.
- `passed_case` runs only source-analyst and assurance. The primary record is `VERIFIED`, assurance returns `PASS`, and the version check matches 4.
- One save stores a receipt and moves the document to version 5. The recap's only claim is "The published quota-example limit is 12 units."

## The checklist, in order

```text
budgeted-router -> evidence-gate -> assurance-arbiter -> proposal_gate -> brief-synth
```

1. **budgeted-router** (`router`) picks the smallest useful set of roles. Defaults are `max_fan_out` 3 and `max_cost` 3. Every skipped role gets a reason. A request to contact every role is refused (`broadcast_refused`). `selection_mode` stays `minimum_set`.
2. **evidence-gate** (`triage`) labels each source `VERIFIED`, `UNVERIFIED`, `STALE`, or `REJECTED`. An abstract is not a full text. A score is kept for the record and cannot override a hard rule.
3. **assurance-arbiter** (`arbiter`) returns `PASS`, `WARNING`, or `BLOCK`. One role's `PASS` does not cancel another role's `BLOCK`.
4. **proposal_gate** is the only step that saves. It saves when `base_state_version` matches the current version, the change is new, and the review allows it. The version goes up by one, and a receipt is stored. Sending the same proposal again returns that same receipt. A `BLOCK` always refuses the save. A `WARNING` can save only when the caller acknowledges it and the commit policy allows a warning save. There is no fifth skill: the arbiter skill states the save rules, and this module does the save.
5. **brief-synth** (`brief`) writes a short recap from the saved facts of that same version, using `VERIFIED` claims only, under a length cap. Text that is too long is refused as a whole. If the save was refused, the brief stays `NOT_RUN`.

The instructions agents read live in `skills/`. The code that enforces them lives in `src/orca_governor/`. The full rules are in `docs/architecture.md`.

## Try it

From the repository root:

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
python examples/run_demo.py
$env:PYTHONPATH = "src"
python -m orca_governor demo
```

The test modules add `src` to `sys.path`, so the unittest command needs no install step. `examples/run_demo.py` does the same. `python -m orca_governor` needs `PYTHONPATH=src`, or an editable install (`pip install -e .`) when setuptools is available.

Other commands, still with `PYTHONPATH=src`:

```powershell
python -m orca_governor route examples/fixtures/passed_case.json
python -m orca_governor triage examples/fixtures/blocked_case.json
python -m orca_governor gate examples/fixtures/passed_case.json
python -m orca_governor pipeline examples/fixtures/blocked_case.json
```

The demo prints a blocked case and a passed case. The blocked case keeps state version 4. The passed case saves version 5 and prints a short recap whose only claim is the verified quota-example sentence.

## Layout

```text
docs/architecture.md
skills/budgeted-router/SKILL.md
skills/evidence-gate/SKILL.md
skills/assurance-arbiter/SKILL.md
skills/brief-synth/SKILL.md
src/orca_governor/
examples/run_demo.py
examples/fixtures/
tests/
```

## What gets saved

A governed document has `schema_version` 1, an integer `state_version`, a `facts` object, and a list of receipts. Callers pass `as_of` when sources are checked. The library does not read the clock, take a lock, or send a message.

## License

MIT. See `LICENSE`.
