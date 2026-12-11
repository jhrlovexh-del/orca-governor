"""Typed records for the governance kernel.

The kernel is domain-agnostic. Callers supply roles, evidence, and proposals.
Dates used for freshness are caller-supplied ISO dates; nothing here reads the
clock, a mailbox, or a private planning store.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass
import json
from typing import Any


SCHEMA_VERSION = 1

DEFAULT_SOURCE_QUALITY = {
    "official_primary": 15,
    "peer_reviewed": 14,
    "primary_repository": 12,
    "secondary": 6,
    "unknown": 0,
}

DEFAULT_FRESHNESS_DAYS = {
    "volatile": 7,
    "policy": 30,
    "reviewed": 180,
    "evergreen": 365,
}

VERDICTS = ("VERIFIED", "UNVERIFIED", "STALE", "REJECTED")
ASSURANCE_STATUSES = ("PASS", "WARNING", "BLOCK")


def canonical_json(value: Any) -> str:
    """Stable JSON used for fingerprints and equality."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def fingerprint(value: Any) -> str:
    import hashlib

    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def as_data(value: Any) -> Any:
    """Convert dataclasses into JSON-ready objects."""
    if is_dataclass(value):
        return {key: as_data(item) for key, item in asdict(value).items()}
    if isinstance(value, dict):
        return {str(key): as_data(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [as_data(item) for item in value]
    return value


def require_text(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value.strip()


def require_int(value: Any, field_name: str, *, minimum: int | None = None) -> int:
    if type(value) is not int:
        raise ValueError(f"{field_name} must be an integer")
    if minimum is not None and value < minimum:
        raise ValueError(f"{field_name} must be >= {minimum}")
    return value


def json_value(value: Any, field_name: str) -> Any:
    """Return a detached JSON copy, or raise if the value cannot be stored."""
    try:
        return json.loads(canonical_json(value))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be JSON-serializable") from exc


def dedupe(items: list[str]) -> tuple[str, ...]:
    seen: list[str] = []
    for item in items:
        if item not in seen:
            seen.append(item)
    return tuple(seen)


@dataclass
class Budget:
    """Fan-out and cost caps. Costs are non-negative integers in one caller-defined unit."""

    max_fan_out: int = 3
    max_cost: int = 3

    def __post_init__(self) -> None:
        require_int(self.max_fan_out, "max_fan_out", minimum=0)
        require_int(self.max_cost, "max_cost", minimum=0)


@dataclass
class RoleCandidate:
    role_id: str
    priority: int
    estimated_cost: int
    relevant: bool
    reason: str

    def __post_init__(self) -> None:
        self.role_id = require_text(self.role_id, "role_id")
        require_int(self.priority, "priority")
        require_int(self.estimated_cost, "estimated_cost", minimum=0)
        if not isinstance(self.relevant, bool):
            raise ValueError("relevant must be a boolean")
        if not isinstance(self.reason, str):
            raise ValueError("reason must be a string")


@dataclass(frozen=True)
class SelectedRole:
    role_id: str
    priority: int
    estimated_cost: int
    reason: str
    order: int


@dataclass(frozen=True)
class SkippedRole:
    role_id: str
    reason_code: str
    detail: str


@dataclass
class RouteDecision:
    task_id: str
    profile: str
    selection_mode: str
    pruned: bool
    broadcast_requested: bool
    broadcast: bool
    selected: tuple[SelectedRole, ...]
    skipped: tuple[SkippedRole, ...]
    total_cost: int
    reason_codes: tuple[str, ...]


@dataclass
class EvidencePolicy:
    minimum_source_quality: int = 11
    freshness_days: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_FRESHNESS_DAYS))
    source_quality: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_SOURCE_QUALITY))

    def __post_init__(self) -> None:
        require_int(self.minimum_source_quality, "minimum_source_quality", minimum=0)
        self.freshness_days = dict(self.freshness_days)
        self.source_quality = dict(self.source_quality)
        for name, days in self.freshness_days.items():
            require_text(name, "freshness class")
            require_int(days, f"freshness_days.{name}", minimum=0)
        for name, score in self.source_quality.items():
            require_text(name, "source class")
            require_int(score, f"source_quality.{name}", minimum=0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "minimum_source_quality": self.minimum_source_quality,
            "freshness_days": dict(self.freshness_days),
            "source_quality": dict(self.source_quality),
        }


@dataclass
class EvidenceRecord:
    evidence_id: str
    title: str
    locator: str
    source_class: str
    access_scope: str
    freshness_class: str
    verified_on: str | None = None
    content_hash: str | None = None
    observed_hash: str | None = None
    claim_id: str | None = None
    claim: str | None = None
    claims_full_read: bool = False

    def __post_init__(self) -> None:
        self.evidence_id = require_text(self.evidence_id, "evidence_id")
        if not isinstance(self.title, str):
            raise ValueError("title must be a string")
        if not isinstance(self.locator, str):
            raise ValueError("locator must be a string")
        if not isinstance(self.claims_full_read, bool):
            raise ValueError("claims_full_read must be a boolean")
        for name in ("verified_on", "content_hash", "observed_hash", "claim_id", "claim"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, str):
                raise ValueError(f"{name} must be a string or null")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EvidenceRecord:
        if not isinstance(data, dict):
            raise ValueError("evidence must be an object")
        allowed = {
            "evidence_id",
            "title",
            "locator",
            "source_class",
            "access_scope",
            "freshness_class",
            "verified_on",
            "content_hash",
            "observed_hash",
            "claim_id",
            "claim",
            "claims_full_read",
        }
        unknown = set(data) - allowed
        if unknown:
            raise ValueError(f"unknown evidence fields: {sorted(unknown)}")
        return cls(
            evidence_id=data["evidence_id"],
            title=data["title"],
            locator=data["locator"],
            source_class=data["source_class"],
            access_scope=data["access_scope"],
            freshness_class=data["freshness_class"],
            verified_on=data.get("verified_on"),
            content_hash=data.get("content_hash"),
            observed_hash=data.get("observed_hash"),
            claim_id=data.get("claim_id"),
            claim=data.get("claim"),
            claims_full_read=data.get("claims_full_read", False),
        )


@dataclass
class EvidenceVerdict:
    evidence_id: str
    verdict: str
    score: int
    breakdown: dict[str, int]
    reason_codes: tuple[str, ...]
    claim_id: str | None
    claim: str | None


@dataclass
class TriageReport:
    as_of: str
    policy_fingerprint: str
    items: tuple[EvidenceVerdict, ...]
    counts: dict[str, int]
    conflicts: tuple[dict[str, Any], ...]


@dataclass
class RoleProposal:
    role_id: str
    status: str
    writes: dict[str, Any]
    evidence_ids: tuple[str, ...] = ()
    independent: bool = False
    risks: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        self.role_id = require_text(self.role_id, "role_id")
        if self.status not in ASSURANCE_STATUSES:
            raise ValueError("role status must be PASS, WARNING, or BLOCK")
        if not isinstance(self.writes, dict):
            raise ValueError("writes must be an object")
        self.writes = json_value(self.writes, "writes")
        self.evidence_ids = _text_tuple(self.evidence_ids, "evidence_ids")
        self.risks = _text_tuple(self.risks, "risks")
        if not isinstance(self.independent, bool):
            raise ValueError("independent must be a boolean")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RoleProposal:
        if not isinstance(data, dict):
            raise ValueError("role proposal must be an object")
        return cls(
            role_id=data["role_id"],
            status=data["status"],
            writes=data.get("writes") or {},
            evidence_ids=tuple(data.get("evidence_ids") or ()),
            independent=data.get("independent", False),
            risks=tuple(data.get("risks") or ()),
        )


@dataclass
class AssuranceDecision:
    status: str
    reason_codes: tuple[str, ...]
    merged_writes: dict[str, Any]
    conflicts: tuple[dict[str, Any], ...]
    reviewed_roles: tuple[str, ...]
    summary: str


@dataclass
class Proposal:
    proposal_id: str
    source_id: str
    base_state_version: int
    writes: dict[str, Any]
    evidence_ids: tuple[str, ...] = ()
    warning_acknowledged: bool = False

    def __post_init__(self) -> None:
        self.proposal_id = require_text(self.proposal_id, "proposal_id")
        self.source_id = require_text(self.source_id, "source_id")
        require_int(self.base_state_version, "base_state_version", minimum=0)
        if not isinstance(self.writes, dict):
            raise ValueError("writes must be an object")
        self.writes = json_value(self.writes, "writes")
        self.evidence_ids = _text_tuple(self.evidence_ids, "evidence_ids")
        if not isinstance(self.warning_acknowledged, bool):
            raise ValueError("warning_acknowledged must be a boolean")

    def payload(self) -> dict[str, Any]:
        """Identity of a proposal. The base version is compared separately."""
        return {
            "proposal_id": self.proposal_id,
            "source_id": self.source_id,
            "writes": self.writes,
            "evidence_ids": list(self.evidence_ids),
            "warning_acknowledged": self.warning_acknowledged,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Proposal:
        if not isinstance(data, dict):
            raise ValueError("proposal must be an object")
        return cls(
            proposal_id=data["proposal_id"],
            source_id=data["source_id"],
            base_state_version=data["base_state_version"],
            writes=data.get("writes") or {},
            evidence_ids=tuple(data.get("evidence_ids") or ()),
            warning_acknowledged=data.get("warning_acknowledged", False),
        )


@dataclass(frozen=True)
class AuditReceipt:
    receipt_id: str
    proposal_id: str
    source_id: str
    base_state_version: int
    published_version: int
    assurance_status: str
    reason_codes: tuple[str, ...]
    payload_fingerprint: str
    committed_at: str


@dataclass
class GovernedState:
    state_version: int
    facts: dict[str, Any] = field(default_factory=dict)
    receipts: tuple[AuditReceipt, ...] = ()

    def __post_init__(self) -> None:
        require_int(self.state_version, "state_version", minimum=0)
        if not isinstance(self.facts, dict):
            raise ValueError("facts must be an object")
        self.facts = json_value(self.facts, "facts")
        self.receipts = tuple(self.receipts)
        self._by_proposal: dict[str, AuditReceipt] = {}
        self._by_source: dict[str, AuditReceipt] = {}
        for receipt in self.receipts:
            if receipt.proposal_id in self._by_proposal:
                raise ValueError("duplicate proposal receipt")
            if receipt.source_id in self._by_source:
                raise ValueError("duplicate source receipt")
            self._by_proposal[receipt.proposal_id] = receipt
            self._by_source[receipt.source_id] = receipt

    def receipt_for_proposal(self, proposal_id: str) -> AuditReceipt | None:
        return self._by_proposal.get(proposal_id)

    def receipt_for_source(self, source_id: str) -> AuditReceipt | None:
        return self._by_source.get(source_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "state_version": self.state_version,
            "facts": self.facts,
            "receipts": [as_data(receipt) for receipt in self.receipts],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GovernedState:
        if not isinstance(data, dict):
            raise ValueError("state must be an object")
        if data.get("schema_version") != SCHEMA_VERSION:
            raise ValueError("unsupported state schema_version")
        receipts = tuple(_receipt_from_dict(item) for item in data.get("receipts") or ())
        return cls(
            state_version=data["state_version"],
            facts=data.get("facts") or {},
            receipts=receipts,
        )


@dataclass(frozen=True)
class GateResult:
    status: str
    committed: bool
    reason_codes: tuple[str, ...]
    receipt: AuditReceipt | None
    state_version: int


@dataclass
class CommitPolicy:
    allow_warning_commit: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.allow_warning_commit, bool):
            raise ValueError("allow_warning_commit must be a boolean")


@dataclass(frozen=True)
class FrozenArtifact:
    artifact_id: str
    state_version: int
    claims: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    fingerprint: str


@dataclass(frozen=True)
class Brief:
    status: str
    text: str
    fingerprint: str
    state_version: int
    reason_codes: tuple[str, ...]
    claims: tuple[str, ...]


def _receipt_from_dict(data: dict[str, Any]) -> AuditReceipt:
    payload = dict(data)
    payload["reason_codes"] = tuple(payload["reason_codes"])
    return AuditReceipt(**payload)


def _text_tuple(value: Any, field_name: str) -> tuple[str, ...]:
    if isinstance(value, str) or not isinstance(value, (list, tuple)):
        raise ValueError(f"{field_name} must be a list of strings")
    items = []
    for item in value:
        items.append(require_text(item, field_name))
    return dedupe(items)
