"""Single-commit proposal gate.

Optimistic concurrency uses base_state_version. The same proposal payload
replays the original receipt. BLOCK and rejected evidence refuse the commit
even when a caller sets an acknowledgement.
"""

from __future__ import annotations

from orca_governor.arbiter import HARD_CODES
from orca_governor.models import (
    AuditReceipt,
    CommitPolicy,
    EvidenceVerdict,
    GateResult,
    GovernedState,
    Proposal,
    AssuranceDecision,
    canonical_json,
    dedupe,
    fingerprint,
    json_value,
    require_text,
)


RESERVED_FIELDS = {"state_version", "receipts"}


def commit(
    state: GovernedState,
    proposal: Proposal,
    *,
    verdicts: dict[str, EvidenceVerdict],
    assurance: AssuranceDecision,
    policy: CommitPolicy | None = None,
    committed_at: str,
) -> tuple[GovernedState, GateResult]:
    """Commit one proposal or return the original state with a refusal."""
    if not isinstance(state, GovernedState):
        raise TypeError("state must be a GovernedState")
    if not isinstance(proposal, Proposal):
        raise TypeError("proposal must be a Proposal")
    if not isinstance(assurance, AssuranceDecision):
        raise TypeError("assurance must be an AssuranceDecision")
    committed_at = require_text(committed_at, "committed_at")
    if "T" not in committed_at:
        raise ValueError("committed_at must be an ISO-8601 timestamp")
    policy = policy or CommitPolicy()
    payload_fingerprint = fingerprint(proposal.payload())

    prior = state.receipt_for_proposal(proposal.proposal_id)
    if prior is not None:
        if prior.payload_fingerprint == payload_fingerprint and prior.source_id == proposal.source_id:
            return state, _result("replayed", False, ("idempotent_replay",), prior, state.state_version)
        return state, _result("refused", False, ("idempotency_conflict",), None, state.state_version)
    if state.receipt_for_source(proposal.source_id) is not None:
        return state, _result("refused", False, ("duplicate_source",), None, state.state_version)
    if proposal.base_state_version != state.state_version:
        return state, _result("refused", False, ("version_mismatch",), None, state.state_version)
    if any(field_name in RESERVED_FIELDS for field_name in proposal.writes):
        return state, _result("refused", False, ("reserved_field",), None, state.state_version)

    hard: list[str] = []
    soft: list[str] = []
    if proposal.writes and not proposal.evidence_ids:
        hard.append("missing_evidence")
    for evidence_id in proposal.evidence_ids:
        verdict = verdicts.get(evidence_id)
        if verdict is None:
            hard.append("unresolved_evidence")
            continue
        if verdict.verdict == "REJECTED":
            hard.append("rejected_evidence")
        elif verdict.verdict != "VERIFIED":
            soft.append("unverified_or_stale")
        if "conflicting_claim" in verdict.reason_codes:
            hard.append("unresolved_conflict")
    if assurance.status == "BLOCK" or any(code in HARD_CODES for code in assurance.reason_codes):
        hard.append("assurance_block")
    if "unresolved_conflict" not in assurance.reason_codes:
        if canonical_json(proposal.writes) != canonical_json(assurance.merged_writes):
            hard.append("merge_mismatch")
    if hard:
        return state, _result("refused", False, dedupe(hard), None, state.state_version)

    if soft or assurance.status == "WARNING":
        if assurance.status == "PASS":
            return state, _result("refused", False, ("assurance_mismatch",), None, state.state_version)
        if not policy.allow_warning_commit:
            return state, _result("refused", False, ("warning_policy",), None, state.state_version)
        if not proposal.warning_acknowledged:
            return state, _result("refused", False, ("warning_unacknowledged",), None, state.state_version)
    elif assurance.status != "PASS":
        return state, _result("refused", False, ("assurance_block",), None, state.state_version)

    published = state.state_version + 1
    receipt = AuditReceipt(
        receipt_id=fingerprint(
            {
                "proposal_id": proposal.proposal_id,
                "published_version": published,
                "payload_fingerprint": payload_fingerprint,
            }
        ),
        proposal_id=proposal.proposal_id,
        source_id=proposal.source_id,
        base_state_version=state.state_version,
        published_version=published,
        assurance_status=assurance.status,
        reason_codes=assurance.reason_codes,
        payload_fingerprint=payload_fingerprint,
        committed_at=committed_at,
    )
    facts = json_value(state.facts, "facts")
    facts.update(json_value(proposal.writes, "writes"))
    new_state = GovernedState(
        state_version=published,
        facts=facts,
        receipts=state.receipts + (receipt,),
    )
    return new_state, _result("committed", True, (), receipt, published)


def _result(
    status: str,
    committed: bool,
    reason_codes: tuple[str, ...],
    receipt: AuditReceipt | None,
    state_version: int,
) -> GateResult:
    return GateResult(
        status=status,
        committed=committed,
        reason_codes=reason_codes,
        receipt=receipt,
        state_version=state_version,
    )
