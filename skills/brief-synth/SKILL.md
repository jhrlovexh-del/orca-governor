---
name: brief-synth
description: Render a short brief from same-version frozen artifacts whose evidence is VERIFIED.
---

# Brief synthesis

## Purpose

Turn sealed, verified claims into one brief for a single `state_version`. The brief copies those claims. It does not add work, soften a verdict, or fill space.

## When to use

Use this skill after a `PASS` commit, when `seal_verified` has produced an artifact at the new version. If the commit was refused, or assurance was not `PASS`, do not publish a brief.

## Input contract

```json
{
  "state_version": 5,
  "max_chars": 500,
  "verified_ids": ["ev-primary"],
  "artifacts": [
    {
      "artifact_id": "demo-pass-brief",
      "state_version": 5,
      "claims": ["The published quota-example limit is 12 units."],
      "evidence_ids": ["ev-primary"],
      "fingerprint": "<sha256 of artifact_id, state_version, claims, evidence_ids>"
    }
  ]
}
```

The fingerprint is SHA-256 of the canonical JSON object with those four fields. Canonical JSON sorts keys and uses compact separators.

## Output contract

A frozen brief:

```json
{
  "status": "FROZEN",
  "state_version": 5,
  "reason_codes": [],
  "claims": ["The published quota-example limit is 12 units."],
  "text": "state_version: 5\nclaims:\n- The published quota-example limit is 12 units.\nevidence: ev-primary",
  "fingerprint": "<sha256 of state_version and text>"
}
```

A refusal has `status` `REFUSED`, an empty `text`, and one reason code:

- `version_mismatch` when an artifact's `state_version` differs from the requested version
- `tampered_artifact` when the fingerprint does not match the payload
- `unverified_artifact` when an evidence id is outside `verified_ids`
- `no_verified_claims` when nothing remains to say
- `length_cap` when `len(text)` is greater than `max_chars`

`len(text)` counts Unicode code points. A text that is exactly `max_chars` is accepted. Over-cap output is empty rather than trimmed.

## Rules

1. Read artifacts for one `state_version` only.
2. Recompute each fingerprint and stop on a mismatch.
3. Every evidence id must be in the verified set from the same triage snapshot. `UNVERIFIED`, `STALE`, and `REJECTED` ids cannot appear.
4. Copy claim strings in input order. Repeat a claim once. Do not paraphrase, translate, or add a next step.
5. Render the version line, a `claims:` list, and one `evidence:` line.
6. Refuse when the rendered text exceeds `max_chars`. Do not drop a claim to squeeze under the cap.
7. Run only after the commit gate has published that version with assurance `PASS`. A `WARNING` receipt updates state and does not by itself seal a brief.

## Boundaries

This skill does not re-route roles, re-score evidence, or change `state_version`. It does not send the brief. Orca keeps scheduling and channel delivery. A frozen payload stays as sealed; wording changes go back through triage, assurance, and the commit gate at a new version.

## Examples

After the quota-example proposal commits at version 5, the verified claim "The published quota-example limit is 12 units." is the only bullet. The stale "40 units" sentence is absent.

Sealing that 40-unit sentence under `ev-stale` and asking for a brief with a verified set that does not include `ev-stale` returns `REFUSED` and `unverified_artifact`.
