"""Evidence gate.

Hard gates decide the verdict. The numeric score is an audit aid and never
promotes an abstract, a stale source, or a failed hash to VERIFIED.
"""

from __future__ import annotations

from datetime import date

from orca_governor.models import (
    VERDICTS,
    EvidencePolicy,
    EvidenceRecord,
    EvidenceVerdict,
    TriageReport,
    fingerprint,
)


ACCESS_SCOPES = ("full_text", "partial", "abstract_only", "metadata_only")
COMPLETENESS = {"full_text": 15, "partial": 4, "abstract_only": 0, "metadata_only": 0}
_UNVERIFIED_CODES = {
    "not_full_text",
    "below_source_quality",
    "missing_content_hash",
    "missing_verified_on",
    "unknown_source_class",
    "conflicting_claim",
}


def triage(
    records: list[EvidenceRecord],
    *,
    as_of: date,
    policy: EvidencePolicy | None = None,
) -> TriageReport:
    """Score each record and return a deterministic audit snapshot."""
    if not isinstance(as_of, date):
        raise TypeError("as_of must be a datetime.date")
    policy = policy or EvidencePolicy()
    items = [_judge(record, as_of, policy) for record in records]
    conflicts = _apply_conflicts(items)
    frozen = tuple(_freeze(item) for item in items)
    counts = {name: 0 for name in VERDICTS}
    for item in frozen:
        counts[item.verdict] += 1
    return TriageReport(
        as_of=as_of.isoformat(),
        policy_fingerprint=fingerprint(policy.to_dict()),
        items=frozen,
        counts=counts,
        conflicts=tuple(conflicts),
    )


def _judge(record: EvidenceRecord, as_of: date, policy: EvidencePolicy) -> EvidenceVerdict:
    if not isinstance(record, EvidenceRecord):
        raise TypeError("records must be EvidenceRecord values")
    codes: list[str] = []
    rejected = False

    def reject(code: str) -> None:
        nonlocal rejected
        codes.append(code)
        rejected = True

    title = record.title.strip()
    locator = record.locator.strip()
    if not title:
        reject("missing_title")
    if _bad_locator(locator):
        reject("missing_locator")
    if record.access_scope not in ACCESS_SCOPES:
        reject("invalid_access_scope")
    if record.freshness_class not in policy.freshness_days:
        reject("invalid_freshness_class")

    quality = policy.source_quality.get(record.source_class)
    if quality is None:
        quality = 0
        codes.append("unknown_source_class")
    if quality < policy.minimum_source_quality:
        codes.append("below_source_quality")

    verified_on: date | None = None
    age: int | None = None
    if record.verified_on:
        try:
            verified_on = date.fromisoformat(record.verified_on)
        except ValueError:
            reject("invalid_verified_on")
    else:
        codes.append("missing_verified_on")
    if verified_on is not None:
        age = (as_of - verified_on).days
        if age < 0:
            reject("future_verified_on")

    hashes_match = bool(record.content_hash and record.observed_hash and record.content_hash == record.observed_hash)
    if record.content_hash and record.observed_hash and record.content_hash != record.observed_hash:
        reject("hash_mismatch")
    elif not hashes_match:
        codes.append("missing_content_hash")

    if record.claims_full_read and record.access_scope != "full_text":
        reject("abstract_as_full_text")
    elif record.access_scope != "full_text":
        codes.append("not_full_text")

    window = policy.freshness_days.get(record.freshness_class)
    if (
        not rejected
        and verified_on is not None
        and age is not None
        and age >= 0
        and window is not None
        and age > window
    ):
        codes.append("stale")

    if rejected:
        verdict = "REJECTED"
    elif "stale" in codes:
        verdict = "STALE"
    elif any(code in _UNVERIFIED_CODES for code in codes):
        verdict = "UNVERIFIED"
    else:
        verdict = "VERIFIED"

    breakdown = {
        "source_quality": quality,
        "completeness": COMPLETENESS.get(record.access_scope, 0),
        "freshness": _freshness_score(age, window),
        "integrity": 5 if hashes_match else 0,
    }
    return EvidenceVerdict(
        evidence_id=record.evidence_id,
        verdict=verdict,
        score=sum(breakdown.values()),
        breakdown=breakdown,
        reason_codes=tuple(codes),
        claim_id=record.claim_id,
        claim=record.claim,
    )


def _freshness_score(age: int | None, window: int | None) -> int:
    if age is None or window is None or age < 0 or age > window:
        return 0
    if age <= window // 4:
        return 10
    if age <= window // 2:
        return 7
    return 4


def _bad_locator(locator: str) -> bool:
    if not locator:
        return True
    if "\\" in locator or locator.startswith("/") or ".." in locator.split("/"):
        return True
    if len(locator) > 1 and locator[1] == ":":
        return True
    return False


def _apply_conflicts(items: list[EvidenceVerdict]) -> list[dict[str, object]]:
    groups: dict[str, list[EvidenceVerdict]] = {}
    for item in items:
        if item.claim_id:
            groups.setdefault(item.claim_id, []).append(item)
    conflicts = []
    for claim_id, group in groups.items():
        texts = {(item.claim or "").strip() for item in group}
        if len(texts) <= 1:
            continue
        evidence_ids = [item.evidence_id for item in group]
        conflicts.append({"claim_id": claim_id, "evidence_ids": evidence_ids})
        for item in group:
            codes = list(item.reason_codes)
            if "conflicting_claim" not in codes:
                codes.append("conflicting_claim")
            verdict = "UNVERIFIED" if item.verdict == "VERIFIED" else item.verdict
            item.reason_codes = tuple(codes)
            item.verdict = verdict
    return conflicts


def _freeze(item: EvidenceVerdict) -> EvidenceVerdict:
    item.reason_codes = tuple(item.reason_codes)
    return item
