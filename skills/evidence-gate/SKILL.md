---
name: evidence-gate
description: Assign VERIFIED, UNVERIFIED, STALE, or REJECTED using hard source, freshness, and hash gates.
---

# Evidence gate

## Purpose

Decide whether a source can support a claim. The verdict is one of `VERIFIED`, `UNVERIFIED`, `STALE`, or `REJECTED`. The score explains the record. It never upgrades a failed hard gate.

## When to use

Use this skill before assurance or a commit whenever a proposal cites sources. The caller supplies `as_of` as `YYYY-MM-DD`. The skill does not read the system clock.

## Input contract

```json
{
  "as_of": "2026-12-11",
  "policy": {
    "minimum_source_quality": 11,
    "freshness_days": {"volatile": 7, "policy": 30, "reviewed": 180, "evergreen": 365},
    "source_quality": {
      "official_primary": 15,
      "peer_reviewed": 14,
      "primary_repository": 12,
      "secondary": 6,
      "unknown": 0
    }
  },
  "evidence": [
    {
      "evidence_id": "ev-primary",
      "title": "Quota example primary record",
      "locator": "source:quota-example-primary",
      "source_class": "official_primary",
      "access_scope": "full_text",
      "freshness_class": "reviewed",
      "verified_on": "2026-12-10",
      "content_hash": "<sha256>",
      "observed_hash": "<sha256>",
      "claim_id": "quota-example-limit",
      "claim": "The published quota-example limit is 12 units.",
      "claims_full_read": false
    }
  ]
}
```

`access_scope` is `full_text`, `partial`, `abstract_only`, or `metadata_only`. `locator` is a logical id or an `https` URL. Drive letters, absolute paths, and `..` segments are rejected.

## Output contract

```json
{
  "as_of": "2026-12-11",
  "policy_fingerprint": "<sha256>",
  "counts": {"VERIFIED": 1, "UNVERIFIED": 0, "STALE": 0, "REJECTED": 0},
  "conflicts": [],
  "items": [
    {
      "evidence_id": "ev-primary",
      "verdict": "VERIFIED",
      "score": 45,
      "breakdown": {"source_quality": 15, "completeness": 15, "freshness": 10, "integrity": 5},
      "reason_codes": [],
      "claim_id": "quota-example-limit",
      "claim": "The published quota-example limit is 12 units."
    }
  ]
}
```

The `claim` text is copied from the input. The gate does not invent a claim, a quotation, or a source.

## Rules

Severity is `REJECTED`, then `STALE`, then `UNVERIFIED`, then `VERIFIED`.

`REJECTED` when any of these hold:

- missing title or a locator that is empty, absolute, or contains `..`
- `access_scope` or `freshness_class` is unknown
- `verified_on` is not `YYYY-MM-DD`, or it is later than `as_of`
- `content_hash` and `observed_hash` are both set and differ
- `claims_full_read` is true while `access_scope` is not `full_text` (`abstract_as_full_text`)

`STALE` when the record is not rejected and the age in days is greater than the freshness window. Age equal to the window is still inside the window. Default windows are volatile 7, policy 30, reviewed 180, and evergreen 365.

`UNVERIFIED` when the record is not rejected or stale and any of these hold:

- `access_scope` is not `full_text` (`not_full_text`). An abstract or a metadata row is not a full text.
- source quality is below `minimum_source_quality` (default 11)
- either hash is missing
- `verified_on` is missing
- the same `claim_id` appears with two different claim strings (`conflicting_claim`)

A `VERIFIED` record that conflicts is downgraded to `UNVERIFIED`. A `STALE` or `REJECTED` record keeps that verdict and gains `conflicting_claim`.

Score terms are source quality (from the table), completeness (`full_text` 15, `partial` 4, otherwise 0), freshness (10, 7, 4, or 0 inside the window), and integrity (5 when the hashes match).

## Boundaries

The gate reports verdicts and an audit snapshot. It does not fetch URLs, bypass access controls, or turn a search snippet into a quotation. Orca keeps network access and storage.

## Examples

A peer-reviewed `abstract_only` record with a high score stays `UNVERIFIED` and includes `not_full_text`.

An official full text whose `verified_on` is eight days before `as_of`, with `freshness_class` `volatile`, is `STALE`. The same record at seven days can be `VERIFIED`.

Two records that share `claim_id` `quota-example-limit` and disagree on 12 units versus 40 units both receive `conflicting_claim`.
