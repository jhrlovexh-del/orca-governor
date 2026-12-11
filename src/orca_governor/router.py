"""Budgeted minimum-set router.

Selects the smallest relevant role set that fits an explicit fan-out cap and
cost budget. Irrelevant roles are not added to fill either cap. A request to
contact every role is recorded and ignored.
"""

from __future__ import annotations

from orca_governor.models import (
    Budget,
    RoleCandidate,
    RouteDecision,
    SelectedRole,
    SkippedRole,
    dedupe,
)


def route(
    candidates: list[RoleCandidate],
    *,
    budget: Budget,
    task_id: str,
    broadcast_requested: bool = False,
) -> RouteDecision:
    """Return the selected and skipped roles with a reason for every skip."""
    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError("task_id must be a non-empty string")
    if not isinstance(broadcast_requested, bool):
        raise ValueError("broadcast_requested must be a boolean")
    task_id = task_id.strip()

    skipped: list[SkippedRole] = []
    best: dict[str, tuple[int, RoleCandidate]] = {}
    for index, role in enumerate(candidates):
        if not isinstance(role, RoleCandidate):
            raise TypeError("candidates must be RoleCandidate values")
        current = best.get(role.role_id)
        if current is None:
            best[role.role_id] = (index, role)
            continue
        _, kept = current
        if (role.priority, -role.estimated_cost) > (kept.priority, -kept.estimated_cost):
            skipped.append(
                SkippedRole(kept.role_id, "duplicate", "A higher-priority candidate with this role_id was kept.")
            )
            best[role.role_id] = (index, role)
        else:
            skipped.append(
                SkippedRole(role.role_id, "duplicate", "An earlier or higher-priority candidate with this role_id was kept.")
            )

    ordered = sorted(best.values(), key=lambda item: (-item[1].priority, item[1].estimated_cost, item[1].role_id))
    selected: list[SelectedRole] = []
    spent = 0
    for _, role in ordered:
        if not role.relevant:
            detail = role.reason.strip() or "The candidate is not relevant to this task."
            skipped.append(SkippedRole(role.role_id, "not_relevant", detail))
            continue
        if not role.reason.strip():
            skipped.append(
                SkippedRole(role.role_id, "missing_reason", "A relevant role needs an explicit selection reason.")
            )
            continue
        if len(selected) >= budget.max_fan_out:
            skipped.append(SkippedRole(role.role_id, "fan_out_cap", f"Fan-out cap is {budget.max_fan_out}."))
            continue
        if spent + role.estimated_cost > budget.max_cost:
            skipped.append(
                SkippedRole(
                    role.role_id,
                    "cost_budget",
                    f"Selecting this role would exceed the cost budget of {budget.max_cost}.",
                )
            )
            continue
        selected.append(
            SelectedRole(
                role_id=role.role_id,
                priority=role.priority,
                estimated_cost=role.estimated_cost,
                reason=role.reason.strip(),
                order=len(selected),
            )
        )
        spent += role.estimated_cost

    count = len(selected)
    if count == 0:
        profile = "fast_path"
    elif count == 1:
        profile = "single"
    elif count == 2:
        profile = "cross_domain"
    else:
        profile = "complex"
    reason_codes = ["broadcast_refused"] if broadcast_requested else []
    pruned = any(item.reason_code in {"fan_out_cap", "cost_budget"} for item in skipped)
    return RouteDecision(
        task_id=task_id,
        profile=profile,
        selection_mode="minimum_set",
        pruned=pruned,
        broadcast_requested=broadcast_requested,
        broadcast=False,
        selected=tuple(selected),
        skipped=tuple(skipped),
        total_cost=spent,
        reason_codes=dedupe(reason_codes),
    )
