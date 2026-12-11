# Architecture

`orca-governor` v0.1 is a pure decision kernel. A host such as Orca supplies the task, the clock, persistence, and any live agents. The kernel returns routing, evidence verdicts, an assurance status, a commit result, and, after a `PASS`, a frozen brief.

```text
budgeted-router -> evidence-gate -> assurance-arbiter -> proposal_gate -> brief-synth
```

```mermaid
flowchart LR
  router[budgeted-router] --> evidence[evidence-gate]
  evidence --> assurance[assurance-arbiter]
  assurance --> gate[proposal_gate]
  gate --> brief[brief-synth]
```

## Components

| Stage | Module | Result |
| --- | --- | --- |
| budgeted-router | `router.py` | Selected roles, skipped roles, and skip reasons |
| evidence-gate | `triage.py` | `VERIFIED` / `UNVERIFIED` / `STALE` / `REJECTED` plus an audit snapshot |
| assurance-arbiter | `arbiter.py` | `PASS` / `WARNING` / `BLOCK` and merged writes |
| proposal_gate | `proposal_gate.py` | A new state version and a receipt, or a refusal |
| brief-synth | `brief.py` | A length-capped brief, or a refusal |

`models.py` holds the typed records and canonical JSON fingerprints. `pipeline.py` runs one JSON case through the stages. `cli.py` exposes `route`, `triage`, `gate`, `pipeline`, and `demo`.

Skills in `skills/*/SKILL.md` are the agent-facing contracts for the same stages. They describe inputs, outputs, and the host boundary. They do not import the package.

## Routing

Candidates have `role_id`, `priority`, `estimated_cost`, `relevant`, and `reason`. The budget has `max_fan_out` and `max_cost`. Defaults are 3 and 3.

The router deduplicates by `role_id`, drops irrelevant roles, and then walks by descending priority. It selects a role only while both caps allow it. Remaining relevant roles are `fan_out_cap` or `cost_budget`. A `broadcast_requested` flag is recorded as `broadcast_refused`. The `broadcast` field on the decision is false, and `selection_mode` is `minimum_set`.

Profiles: `fast_path` for zero selected roles, `single` for one, `cross_domain` for two, `complex` for three or more. `pruned` is true when a relevant role was left out by a cap.

## Evidence

The caller passes `as_of` as a calendar date. Age is `as_of - verified_on` in days.

Default source scores:

| source_class | score |
| --- | --- |
| official_primary | 15 |
| peer_reviewed | 14 |
| primary_repository | 12 |
| secondary | 6 |
| unknown | 0 |

`minimum_source_quality` defaults to 11, so `secondary` and `unknown` cannot be `VERIFIED`.

Default freshness windows, in days: volatile 7, policy 30, reviewed 180, evergreen 365. Age equal to the window is still fresh. Age greater than the window is `STALE`.

`VERIFIED` requires a title, a logical locator, `access_scope` `full_text`, a known freshness class, a `verified_on` on or before `as_of`, matching `content_hash` and `observed_hash`, source quality at or above the floor, and no claim conflict. `claims_full_read: true` on an abstract, partial, or metadata record is `REJECTED` with `abstract_as_full_text`. An honestly labeled abstract is `UNVERIFIED` with `not_full_text`.

The same `claim_id` with two different claim strings adds `conflicting_claim`. A record that would have been `VERIFIED` becomes `UNVERIFIED`. `STALE` and `REJECTED` keep their verdicts.

The score is `source_quality + completeness + freshness + integrity`. Completeness is 15, 4, or 0. Integrity is 5 when the hashes match. The score is recorded for the audit and cannot change the verdict.

Claim text on a verdict is the claim text on the input. The gate adds no sentences.

## Assurance and the commit gate

Role proposals carry a status, writes, evidence ids, and `independent`. A write needs one independent proposal whose `writes` object is empty. That reviewer is not a second author of the change.

Hard results are `BLOCK`:

- any role status `BLOCK` (`role_block`)
- no independent reviewer, or a reviewer who also writes
- unresolved field conflict, or `proposed_writes` different from the merge
- `REJECTED` evidence, a missing evidence id, or `conflicting_claim`
- a write with no evidence ids

`STALE`, `UNVERIFIED`, and a role `WARNING` produce `WARNING` when nothing above applies. `PASS` is the remaining case: agreed writes, an independent reviewer, and only `VERIFIED` evidence.

`proposal_gate.commit` is the single publisher.

- The same `proposal_id` and payload returns the original receipt (`idempotent_replay`) and does not increase the version. This holds even when `base_state_version` is now behind.
- The same `proposal_id` with a different payload is `idempotency_conflict`.
- A new proposal that reuses a committed `source_id` is `duplicate_source`.
- `base_state_version` must equal `state_version`, or the result is `version_mismatch`.
- `BLOCK`, rejected evidence, and conflicts refuse the commit. `warning_acknowledged` has no effect on those codes.
- `WARNING` commits only when `warning_acknowledged` is true and `CommitPolicy.allow_warning_commit` is true.
- A `PASS` whose cited evidence is not all `VERIFIED` is `assurance_mismatch`.
- A successful commit publishes `state_version + 1`, merges `writes` into `facts`, and appends an `AuditReceipt`. The previous state object is left as it was.

Serialized state:

```json
{
  "schema_version": 1,
  "state_version": 5,
  "facts": {"quota_example_limit": 12},
  "receipts": []
}
```

`schema_version` 1 is the only readable schema. Receipt fields are `receipt_id`, `proposal_id`, `source_id`, `base_state_version`, `published_version`, `assurance_status`, `reason_codes`, `payload_fingerprint`, and `committed_at`.

## Briefs

`seal_verified` copies claims whose verdict is `VERIFIED` and seals them with a SHA-256 fingerprint of `artifact_id`, `state_version`, `claims`, and `evidence_ids`. Canonical JSON sorts keys and uses compact separators.

`synthesize` accepts that artifact only when every artifact shares the requested `state_version`, every fingerprint matches, and every evidence id is in the verified set. The rendered text is:

```text
state_version: 5
claims:
- The published quota-example limit is 12 units.
evidence: ev-primary
```

If `len(text)` exceeds `max_chars`, the result is `REFUSED` / `length_cap` and the text is empty. The pipeline seals a brief only after a committed `PASS`. A refused commit leaves the brief `NOT_RUN`.

## Work that stays in Orca

Orca retains these host responsibilities:

- scheduling and cron
- locks and multi-writer storage
- email and other channel delivery
- spawning and supervising agents

The kernel returns decisions and the next state document. The host persists that document, starts the selected roles, and delivers a frozen brief when it chooses to.

## Design choices in v0.1

- `as_of` and `committed_at` are caller inputs, so a run can be repeated byte for byte.
- State is an in-memory document with JSON serialization. There is no file journal and no lock.
- Over-cap briefs are refused whole. Claims are not dropped to fit the cap.
- When relevant roles exceed `max_fan_out`, the highest priorities are kept and the rest are recorded as `fan_out_cap`.
- A `WARNING` commit can update facts when the caller acknowledges it. Brief synthesis still waits for `PASS` and `VERIFIED` claims.
- Source-quality floors and freshness windows have defaults and can be replaced per call by an `EvidencePolicy`.
