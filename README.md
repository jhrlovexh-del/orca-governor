# orca-governor

`orca-governor` is a small, domain-agnostic governance kernel for multi-agent work. Orca already schedules work, delivers messages, and runs agents. This project covers the decisions Orca leaves open: which roles are worth invoking, which evidence can support a claim, whether an independent review passes, and whether one proposal may commit.

Version 0.1 is a Python 3.10+ library. The kernel uses the standard library only.

## Pipeline

```text
budgeted-router -> evidence-gate -> assurance-arbiter -> proposal_gate -> brief-synth
```

1. **budgeted-router** picks the minimum relevant role set under a fan-out cap and a cost budget. Every skipped role has a reason. A request to contact every role is refused.
2. **evidence-gate** labels each source `VERIFIED`, `UNVERIFIED`, `STALE`, or `REJECTED`. An abstract is not a full text. A score cannot override a hard gate.
3. **assurance-arbiter** returns `PASS`, `WARNING`, or `BLOCK`. One role's `PASS` does not cancel another role's `BLOCK`.
4. **proposal_gate** publishes a single commit when `base_state_version` matches, the payload is new, and assurance allows it. The version increases by one and an immutable receipt is stored.
5. **brief-synth** renders a brief from frozen artifacts of that same version, using verified claims only, under a length cap.

Agent contracts live in `skills/`. The executable rules live in `src/orca_governor/`. The blueprint is `docs/architecture.md`.

## Quickstart

From the repository root:

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
python examples/run_demo.py
$env:PYTHONPATH = "src"
python -m orca_governor demo
```

The test modules add `src` to `sys.path`, so the unittest command needs no install step. `examples/run_demo.py` does the same. `python -m orca_governor` needs `PYTHONPATH=src`, or an editable install (`pip install -e .`) when setuptools is available.

Other entry points, still with `PYTHONPATH=src`:

```powershell
python -m orca_governor route examples/fixtures/passed_case.json
python -m orca_governor triage examples/fixtures/blocked_case.json
python -m orca_governor gate examples/fixtures/passed_case.json
python -m orca_governor pipeline examples/fixtures/blocked_case.json
```

The demo prints a blocked case and a passed case. The blocked case keeps state version 4. The passed case commits version 5 and prints a frozen brief whose only claim is the verified quota-example sentence.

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

## State

A governed document has `schema_version` 1, an integer `state_version`, a `facts` object, and a list of receipts. Callers pass `as_of` into triage. The kernel does not read the clock, take a lock, or send a message.

## License

MIT. See `LICENSE`.
