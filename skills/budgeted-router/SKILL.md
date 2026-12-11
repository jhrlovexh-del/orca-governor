---
name: budgeted-router
description: Choose the minimum relevant role set under an explicit fan-out cap and cost budget.
---

# Budgeted router

## Purpose

Choose the smallest set of roles that can do the work, and record why every other role was skipped. The output is a routing decision. It does not spawn agents or publish state.

## When to use

Use this skill when a task names more than one possible role. Skip it for a pure lookup that no role needs to own.

## Input contract

```json
{
  "task_id": "demo-pass",
  "broadcast_requested": false,
  "budget": {"max_fan_out": 3, "max_cost": 3},
  "roles": [
    {
      "role_id": "source-analyst",
      "priority": 80,
      "estimated_cost": 1,
      "relevant": true,
      "reason": "A new primary source must be checked before any state change."
    }
  ]
}
```

`priority` is an integer. Higher values are considered first. `estimated_cost` is a non-negative integer in the same unit as `max_cost`. `relevant` is a boolean. A relevant role needs a non-empty `reason`.

## Output contract

```json
{
  "task_id": "demo-pass",
  "profile": "single",
  "selection_mode": "minimum_set",
  "pruned": false,
  "broadcast_requested": false,
  "broadcast": false,
  "total_cost": 1,
  "reason_codes": [],
  "selected": [
    {"role_id": "source-analyst", "priority": 80, "estimated_cost": 1, "reason": "A new primary source must be checked before any state change.", "order": 0}
  ],
  "skipped": [
    {"role_id": "planner", "reason_code": "not_relevant", "detail": "No schedule change is requested."}
  ]
}
```

`profile` is `fast_path` (0 roles), `single` (1), `cross_domain` (2), or `complex` (3 or more). Skip `reason_code` values are `duplicate`, `not_relevant`, `missing_reason`, `fan_out_cap`, and `cost_budget`.

## Rules

1. Deduplicate by `role_id`. Keep the higher priority, then the lower cost. Skip the other as `duplicate`.
2. Skip `relevant: false` as `not_relevant`. Do not spend budget on those roles.
3. Skip a relevant role with a blank reason as `missing_reason`.
4. Walk the remaining roles by descending priority, then ascending cost, then `role_id`.
5. Select a role only when `len(selected) < max_fan_out` and `total_cost + estimated_cost <= max_cost`.
6. Once the fan-out cap is reached, skip later relevant roles as `fan_out_cap`. A role that does not fit the cost budget is `cost_budget`; a later cheaper role may still be selected.
7. `broadcast_requested: true` adds `broadcast_refused` and still runs the minimum-set rules. `broadcast` stays false.
8. Set `pruned` when any relevant role is skipped for `fan_out_cap` or `cost_budget`.

The default caps are `max_fan_out` 3 and `max_cost` 3. Callers may pass tighter caps. A cap of 0 selects nobody.

## Boundaries

Orca keeps scheduling, locks, mail, and process spawning. This skill only returns the decision and the audit of selected versus skipped roles. A selected role is a responsibility to request, and the host decides whether a live agent runs.

## Examples

A quota-example update needs a source analyst and an independent reviewer. A planner, an implementer, and an archivist are marked `relevant: false`. With `max_fan_out` 3 the decision selects the two relevant roles and skips the others as `not_relevant`.

Five relevant roles and `max_fan_out` 3 select the three highest priorities. The other two are `fan_out_cap`. The decision's `broadcast` field is false.
