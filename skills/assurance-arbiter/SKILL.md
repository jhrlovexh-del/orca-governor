---
name: assurance-arbiter
description: Return PASS, WARNING, or BLOCK for a proposed write. A BLOCK cannot be voted down or acknowledged away.
---

# Assurance arbiter

## Purpose

Compare role proposals with evidence verdicts and return one status: `PASS`, `WARNING`, or `BLOCK`. The arbiter separates review from publishing. The commit gate is the only writer.

## When to use

Use this skill after the evidence gate and before `proposal_gate`, whenever roles disagree or a shared fact would change. A task with no write and no conflict does not need a review cycle.

## Input contract

```json
{
  "proposed_writes": {"quota_example_limit": 12},
  "cited_evidence_ids": ["ev-primary"],
  "resolutions": {},
  "verdicts": {
    "ev-primary": {"verdict": "VERIFIED", "reason_codes": []}
  },
  "role_proposals": [
    {
      "role_id": "source-analyst",
      "status": "PASS",
      "writes": {"quota_example_limit": 12},
      "evidence_ids": ["ev-primary"],
      "independent": false,
      "risks": []
    },
    {
      "role_id": "assurance",
      "status": "PASS",
      "writes": {},
      "evidence_ids": ["ev-primary"],
      "independent": true,
      "risks": []
    }
  ]
}
```

Each role `status` is `PASS`, `WARNING`, or `BLOCK`. Exactly one independent reviewer is required for a write, and that reviewer's `writes` object is empty.

## Output contract

```json
{
  "status": "PASS",
  "reason_codes": [],
  "merged_writes": {"quota_example_limit": 12},
  "conflicts": [],
  "reviewed_roles": ["source-analyst", "assurance"],
  "summary": "PASS"
}
```

`merged_writes` is the value the commit gate may publish. On an unresolved conflict it is `{}` and `status` is `BLOCK`.

The commit proposal carries `proposal_id`, `source_id`, `base_state_version`, `writes`, `evidence_ids`, and `warning_acknowledged`. `base_state_version` must equal the current `state_version` or the gate answers `version_mismatch` and leaves the version unchanged.

## Rules

1. A role `BLOCK` adds `role_block`. Another role's `PASS` does not remove it.
2. A write needs at least one proposal with `independent: true` and empty `writes`. Otherwise the status is `BLOCK` with `missing_independent_review`.
3. An independent reviewer who also writes is `reviewer_authored_write` and `BLOCK`.
4. Two different values for one field, without `resolutions[field]` naming a role that proposed the kept value, are `unresolved_conflict` and `BLOCK`.
5. `proposed_writes` must equal the merge. A mismatch is `merge_mismatch` and `BLOCK`.
6. A cited id with verdict `REJECTED`, or any `conflicting_claim`, is `BLOCK`. A missing id is `unresolved_evidence` and `BLOCK`.
7. `STALE` or `UNVERIFIED` evidence, or a role `WARNING`, yields `WARNING` when no hard code is present.
8. `PASS` requires no hard codes and no warning codes. Every cited verdict is `VERIFIED`.
9. Hard codes include `role_block`, `rejected_evidence`, `unresolved_conflict`, `missing_independent_review`, `missing_evidence`, `merge_mismatch`, `reviewer_authored_write`, `duplicate_role`, and `unresolved_evidence`.

The commit gate repeats the hard checks. An acknowledgement cannot publish a `BLOCK`. A `WARNING` publishes only when `warning_acknowledged` is true and `allow_warning_commit` is true. A successful publish stores an immutable receipt and sets `state_version` to `base_state_version + 1`. The same `proposal_id` and payload returns that receipt (`idempotent_replay`) and does not publish again. The same `proposal_id` with a different payload is `idempotency_conflict`. A new proposal that reuses a committed `source_id` is `duplicate_source`.

## Boundaries

The arbiter does not rewrite another role's analysis, spawn a reviewer, or bump `state_version`. Orca keeps delivery and locks. A `PASS` here is an input to the commit gate, and the gate still checks the live version.

## Examples

Source analyst writes 12 and records-checker writes 40 for `quota_example_limit`, with no resolution. Assurance returns `BLOCK` and `unresolved_conflict` even if one of those roles said `PASS`.

All cited evidence is `VERIFIED`, the independent reviewer returns `WARNING` because a residual risk is listed, and the statuses otherwise agree. Assurance returns `WARNING`. The gate publishes only after `warning_acknowledged` is true.
