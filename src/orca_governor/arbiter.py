"""Independent assurance arbitration.

A BLOCK from any reviewed role stays in force. Agreeing proposals do not
outvote evidence. This module returns a verdict; it does not publish state.
"""

from __future__ import annotations

from typing import Any

from orca_governor.models import (
    ASSURANCE_STATUSES,
    AssuranceDecision,
    EvidenceVerdict,
    RoleProposal,
    canonical_json,
    dedupe,
)


HARD_CODES = {
    "duplicate_role",
    "invalid_role_status",
    "reviewer_authored_write",
    "missing_independent_review",
    "role_block",
    "unresolved_conflict",
    "merge_mismatch",
    "missing_evidence",
    "rejected_evidence",
    "unresolved_evidence",
}


def arbitrate(
    role_proposals: list[RoleProposal],
    verdicts: dict[str, EvidenceVerdict],
    *,
    proposed_writes: dict[str, Any],
    cited_evidence_ids: list[str] | tuple[str, ...] = (),
    resolutions: dict[str, str] | None = None,
) -> AssuranceDecision:
    """Compare role proposals with evidence verdicts and return one status."""
    if not isinstance(proposed_writes, dict):
        raise ValueError("proposed_writes must be an object")
    resolutions = dict(resolutions or {})
    codes: list[str] = []
    seen: set[str] = set()
    for proposal in role_proposals:
        if not isinstance(proposal, RoleProposal):
            raise TypeError("role_proposals must be RoleProposal values")
        if proposal.role_id in seen:
            codes.append("duplicate_role")
        seen.add(proposal.role_id)
        if proposal.status not in ASSURANCE_STATUSES:
            codes.append("invalid_role_status")
        if proposal.independent and proposal.writes:
            codes.append("reviewer_authored_write")
        if proposal.status == "BLOCK":
            codes.append("role_block")
        elif proposal.status == "WARNING":
            codes.append("role_warning")

    independents = [item for item in role_proposals if item.independent and not item.writes]
    if not independents:
        codes.append("missing_independent_review")

    merged, conflicts = _merge(role_proposals, resolutions)
    if conflicts:
        codes.append("unresolved_conflict")
        merged = {}
    elif canonical_json(proposed_writes) != canonical_json(merged):
        codes.append("merge_mismatch")

    cited: list[str] = []
    for evidence_id in cited_evidence_ids:
        if evidence_id not in cited:
            cited.append(evidence_id)
    for proposal in role_proposals:
        for evidence_id in proposal.evidence_ids:
            if evidence_id not in cited:
                cited.append(evidence_id)
        if proposal.writes and not proposal.independent and not proposal.evidence_ids:
            codes.append("missing_evidence")

    if any(item.writes and not item.independent for item in role_proposals) and not cited:
        codes.append("missing_evidence")

    for evidence_id in cited:
        verdict = verdicts.get(evidence_id)
        if verdict is None:
            codes.append("unresolved_evidence")
            continue
        if verdict.verdict == "REJECTED":
            codes.append("rejected_evidence")
        elif verdict.verdict == "STALE":
            codes.append("stale_evidence")
        elif verdict.verdict == "UNVERIFIED":
            codes.append("unverified_evidence")
        if "conflicting_claim" in verdict.reason_codes:
            codes.append("unresolved_conflict")

    reason_codes = dedupe(codes)
    if any(code in HARD_CODES for code in reason_codes):
        status = "BLOCK"
    elif any(code in {"stale_evidence", "unverified_evidence", "role_warning"} for code in reason_codes):
        status = "WARNING"
    else:
        status = "PASS"
    summary = status if not reason_codes else status + ": " + ",".join(reason_codes)
    return AssuranceDecision(
        status=status,
        reason_codes=reason_codes,
        merged_writes=merged,
        conflicts=tuple(conflicts),
        reviewed_roles=tuple(item.role_id for item in role_proposals),
        summary=summary,
    )


def _merge(
    role_proposals: list[RoleProposal],
    resolutions: dict[str, str],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    owners: dict[str, list[tuple[str, Any]]] = {}
    for proposal in role_proposals:
        if proposal.independent and not proposal.writes:
            continue
        if proposal.independent and proposal.writes:
            continue
        for field_name, value in proposal.writes.items():
            owners.setdefault(field_name, []).append((proposal.role_id, value))

    merged: dict[str, Any] = {}
    conflicts: list[dict[str, Any]] = []
    for field_name, entries in owners.items():
        distinct: list[tuple[str, Any]] = []
        for role_id, value in entries:
            if not any(canonical_json(value) == canonical_json(existing) for _, existing in distinct):
                distinct.append((role_id, value))
        if len(distinct) == 1:
            merged[field_name] = distinct[0][1]
            continue
        choice = resolutions.get(field_name)
        chosen = [value for role_id, value in entries if role_id == choice]
        if choice and chosen and all(canonical_json(value) == canonical_json(chosen[0]) for value in chosen):
            merged[field_name] = chosen[0]
            continue
        conflicts.append(
            {
                "field": field_name,
                "roles": [role_id for role_id, _ in entries],
            }
        )
    return merged, conflicts
