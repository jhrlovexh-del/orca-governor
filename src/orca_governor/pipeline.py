"""Run one governance case from a JSON object through the five stages."""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
from typing import Any

from orca_governor.arbiter import arbitrate
from orca_governor.brief import seal, seal_verified, synthesize, verified_ids
from orca_governor.models import (
    Budget,
    Brief,
    CommitPolicy,
    EvidencePolicy,
    EvidenceRecord,
    GovernedState,
    Proposal,
    RoleCandidate,
    RoleProposal,
    as_data,
)
from orca_governor.proposal_gate import commit
from orca_governor.router import route
from orca_governor.triage import triage


def load_case(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("case file must contain a JSON object")
    return data


def route_case(case: dict[str, Any]):
    return route(
        [_role(item) for item in case["roles"]],
        budget=_budget(case["budget"]),
        task_id=case["task_id"],
        broadcast_requested=case.get("broadcast_requested", False),
    )


def triage_case(case: dict[str, Any]):
    return triage(
        [EvidenceRecord.from_dict(item) for item in case["evidence"]],
        as_of=date.fromisoformat(case["as_of"]),
        policy=_policy(case.get("policy")),
    )


def run_case(case: dict[str, Any]) -> dict[str, Any]:
    """Execute route, triage, assurance, the commit gate, and brief synthesis."""
    routed = route_case(case)
    report = triage_case(case)
    proposals = [RoleProposal.from_dict(item) for item in case["role_proposals"]]
    commit_proposal = Proposal.from_dict(case["proposal"])
    by_id = {item.evidence_id: item for item in report.items}
    assurance = arbitrate(
        proposals,
        by_id,
        proposed_writes=commit_proposal.writes,
        cited_evidence_ids=commit_proposal.evidence_ids,
        resolutions=case.get("resolutions") or {},
    )
    state = GovernedState(state_version=case["state_version"], facts=dict(case.get("facts") or {}))
    new_state, gate = commit(
        state,
        commit_proposal,
        verdicts=by_id,
        assurance=assurance,
        policy=_commit_policy(case.get("commit_policy")),
        committed_at=case["committed_at"],
    )
    verified = verified_ids(report.items)
    brief: Brief
    if gate.committed and assurance.status == "PASS":
        artifact = seal_verified(report, state_version=new_state.state_version, artifact_id=case["task_id"] + "-brief")
        if artifact is None:
            brief = Brief("REFUSED", "", "", new_state.state_version, ("no_verified_claims",), ())
        else:
            brief = synthesize(
                [artifact],
                state_version=new_state.state_version,
                max_chars=case.get("max_chars", 2000),
                verified=verified,
            )
    else:
        reason = "commit_refused" if not gate.committed else "brief_requires_pass"
        brief = Brief("NOT_RUN", "", "", state.state_version, (reason,), ())

    unverified_brief = None
    if case.get("show_unverified_brief_refusal"):
        draft = seal(
            artifact_id=case["task_id"] + "-unverified-draft",
            state_version=state.state_version,
            claims=[item.claim for item in report.items if item.claim][:1] or ["Unverified draft claim."],
            evidence_ids=[item.evidence_id for item in report.items if item.verdict != "VERIFIED"][:1] or ["missing"],
        )
        unverified_brief = synthesize(
            [draft],
            state_version=state.state_version,
            max_chars=case.get("max_chars", 2000),
            verified=verified,
        )
    return {
        "route": routed,
        "triage": report,
        "assurance": assurance,
        "gate": gate,
        "state": new_state,
        "brief": brief,
        "unverified_brief": unverified_brief,
    }


def check_expect(case: dict[str, Any], result: dict[str, Any]) -> list[str]:
    expect = case.get("expect") or {}
    problems: list[str] = []
    route_decision = result["route"]
    if "profile" in expect and result["route"].profile != expect["profile"]:
        problems.append(f"profile is {result['route'].profile}, expected {expect['profile']}")
    if "assurance" in expect and result["assurance"].status != expect["assurance"]:
        problems.append(f"assurance is {result['assurance'].status}, expected {expect['assurance']}")
    if "gate" in expect and result["gate"].status != expect["gate"]:
        problems.append(f"gate is {result['gate'].status}, expected {expect['gate']}")
    if "version" in expect and result["gate"].state_version != expect["version"]:
        problems.append(f"version is {result['gate'].state_version}, expected {expect['version']}")
    if "brief" in expect and result["brief"].status != expect["brief"]:
        problems.append(f"brief is {result['brief'].status}, expected {expect['brief']}")
    if "unverified_brief" in expect:
        actual = result["unverified_brief"].status if result["unverified_brief"] else None
        if actual != expect["unverified_brief"]:
            problems.append(f"unverified brief is {actual}, expected {expect['unverified_brief']}")
    found = {item.verdict for item in result["triage"].items}
    for verdict in expect.get("verdicts") or []:
        if verdict not in found:
            problems.append(f"triage did not produce {verdict}")
    if "claim" in expect and expect["claim"] not in result["brief"].text:
        problems.append("verified claim is missing from the brief")
    if "absent" in expect and expect["absent"] in result["brief"].text:
        problems.append("brief contains a claim that was not verified for this case")
    selected = [item.role_id for item in route_decision.selected]
    if "selected_ids" in expect and selected != expect["selected_ids"]:
        problems.append(f"selected {selected}, expected {expect['selected_ids']}")
    if "broadcast" in expect and route_decision.broadcast is not expect["broadcast"]:
        problems.append("broadcast flag does not match the case")
    skipped = {item.role_id: item.reason_code for item in route_decision.skipped}
    for role_id, reason_code in (expect.get("skipped") or {}).items():
        if skipped.get(role_id) != reason_code:
            problems.append(f"skip for {role_id} is {skipped.get(role_id)}, expected {reason_code}")
    if route_decision.broadcast:
        problems.append("router broadcast is true")
    if len(route_decision.selected) > case["budget"]["max_fan_out"]:
        problems.append("router exceeded max_fan_out")
    return problems


def render_report(result: dict[str, Any]) -> str:
    routed = result["route"]
    report = result["triage"]
    assurance = result["assurance"]
    gate = result["gate"]
    brief = result["brief"]
    selected = ",".join(item.role_id for item in routed.selected) or "(none)"
    skipped = ",".join(f"{item.role_id}:{item.reason_code}" for item in routed.skipped) or "(none)"
    counts = " ".join(f"{name}={report.counts[name]}" for name in ("VERIFIED", "UNVERIFIED", "STALE", "REJECTED"))
    lines = [
        f"task {routed.task_id}",
        f"route {routed.profile} mode={routed.selection_mode} cost={routed.total_cost} selected={selected}",
        f"skipped {skipped}",
        f"triage {counts}",
    ]
    for item in report.items:
        reasons = ",".join(item.reason_codes) or "-"
        lines.append(f"evidence {item.evidence_id} {item.verdict} score={item.score} reasons={reasons}")
    lines.append(f"assurance {assurance.status} reasons={','.join(assurance.reason_codes) or '-'}")
    lines.append(
        f"gate {gate.status} version={gate.state_version} reasons={','.join(gate.reason_codes) or '-'}"
    )
    lines.append(f"brief {brief.status} reasons={','.join(brief.reason_codes) or '-'}")
    if brief.text:
        lines.append(brief.text)
    if result.get("unverified_brief") is not None:
        refused = result["unverified_brief"]
        lines.append(
            f"unverified_brief {refused.status} reasons={','.join(refused.reason_codes) or '-'}"
        )
    return "\n".join(lines)


def dump_data(value: Any) -> str:
    return json.dumps(as_data(value), ensure_ascii=False, indent=2)


def _role(data: dict[str, Any]) -> RoleCandidate:
    return RoleCandidate(
        role_id=data["role_id"],
        priority=data["priority"],
        estimated_cost=data["estimated_cost"],
        relevant=data["relevant"],
        reason=data["reason"],
    )


def _budget(data: dict[str, Any]) -> Budget:
    return Budget(max_fan_out=data["max_fan_out"], max_cost=data["max_cost"])


def _policy(data: dict[str, Any] | None) -> EvidencePolicy | None:
    if not data:
        return None
    kwargs: dict[str, Any] = {}
    if "minimum_source_quality" in data:
        kwargs["minimum_source_quality"] = data["minimum_source_quality"]
    if "freshness_days" in data:
        kwargs["freshness_days"] = dict(data["freshness_days"])
    if "source_quality" in data:
        kwargs["source_quality"] = dict(data["source_quality"])
    return EvidencePolicy(**kwargs)


def _commit_policy(data: dict[str, Any] | None) -> CommitPolicy:
    data = data or {}
    return CommitPolicy(allow_warning_commit=data.get("allow_warning_commit", True))
