"""Frozen-artifact brief synthesis.

The brief copies claims from artifacts of one state version. It checks each
artifact fingerprint and refuses evidence that is not in the verified set.
"""

from __future__ import annotations

from orca_governor.models import Brief, EvidenceVerdict, FrozenArtifact, TriageReport, fingerprint, require_int, require_text


def artifact_payload(artifact: FrozenArtifact) -> dict[str, object]:
    return {
        "artifact_id": artifact.artifact_id,
        "state_version": artifact.state_version,
        "claims": list(artifact.claims),
        "evidence_ids": list(artifact.evidence_ids),
    }


def seal(
    *,
    artifact_id: str,
    state_version: int,
    claims: list[str] | tuple[str, ...],
    evidence_ids: list[str] | tuple[str, ...],
) -> FrozenArtifact:
    """Seal caller-supplied claims. Synthesis still checks the verified set."""
    artifact_id = require_text(artifact_id, "artifact_id")
    require_int(state_version, "state_version", minimum=0)
    claim_list = tuple(require_text(item, "claim") for item in claims)
    evidence_list = tuple(require_text(item, "evidence_id") for item in evidence_ids)
    draft = {
        "artifact_id": artifact_id,
        "state_version": state_version,
        "claims": list(claim_list),
        "evidence_ids": list(evidence_list),
    }
    return FrozenArtifact(
        artifact_id=artifact_id,
        state_version=state_version,
        claims=claim_list,
        evidence_ids=evidence_list,
        fingerprint=fingerprint(draft),
    )


def seal_verified(
    report: TriageReport,
    *,
    state_version: int,
    artifact_id: str,
) -> FrozenArtifact | None:
    """Seal only claims whose triage verdict is VERIFIED."""
    claims: list[str] = []
    evidence_ids: list[str] = []
    for item in report.items:
        if item.verdict != "VERIFIED" or not (item.claim or "").strip():
            continue
        claims.append(item.claim.strip())
        evidence_ids.append(item.evidence_id)
    if not claims:
        return None
    return seal(
        artifact_id=artifact_id,
        state_version=state_version,
        claims=claims,
        evidence_ids=evidence_ids,
    )


def verified_ids(items: list[EvidenceVerdict] | tuple[EvidenceVerdict, ...]) -> set[str]:
    return {item.evidence_id for item in items if item.verdict == "VERIFIED"}


def synthesize(
    artifacts: list[FrozenArtifact],
    *,
    state_version: int,
    max_chars: int,
    verified: set[str],
) -> Brief:
    """Render one brief, or refuse when the frozen inputs are not usable."""
    require_int(state_version, "state_version", minimum=0)
    require_int(max_chars, "max_chars", minimum=1)
    claims: list[str] = []
    evidence_ids: list[str] = []
    seen_claims: set[str] = set()
    seen_evidence: set[str] = set()
    for artifact in artifacts:
        if not isinstance(artifact, FrozenArtifact):
            raise TypeError("artifacts must be FrozenArtifact values")
        if artifact.state_version != state_version:
            return _refused(("version_mismatch",), state_version)
        if fingerprint(artifact_payload(artifact)) != artifact.fingerprint:
            return _refused(("tampered_artifact",), state_version)
        for evidence_id in artifact.evidence_ids:
            if evidence_id not in verified:
                return _refused(("unverified_artifact",), state_version)
            if evidence_id not in seen_evidence:
                seen_evidence.add(evidence_id)
                evidence_ids.append(evidence_id)
        for claim in artifact.claims:
            if claim not in seen_claims:
                seen_claims.add(claim)
                claims.append(claim)
    if not claims:
        return _refused(("no_verified_claims",), state_version)
    lines = [f"state_version: {state_version}", "claims:"]
    lines.extend(f"- {claim}" for claim in claims)
    lines.append("evidence: " + ", ".join(evidence_ids))
    text = "\n".join(lines)
    if len(text) > max_chars:
        return _refused(("length_cap",), state_version)
    return Brief(
        status="FROZEN",
        text=text,
        fingerprint=fingerprint({"state_version": state_version, "text": text}),
        state_version=state_version,
        reason_codes=(),
        claims=tuple(claims),
    )


def _refused(reason_codes: tuple[str, ...], state_version: int) -> Brief:
    return Brief(
        status="REFUSED",
        text="",
        fingerprint="",
        state_version=state_version,
        reason_codes=reason_codes,
        claims=(),
    )
