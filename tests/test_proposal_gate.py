"""Contract tests for assurance arbitration and the single-commit gate."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import support  # noqa: F401

from datetime import date
import unittest

from orca_governor.arbiter import arbitrate
from orca_governor.models import (
    SCHEMA_VERSION,
    AssuranceDecision,
    CommitPolicy,
    EvidenceRecord,
    GovernedState,
    Proposal,
    RoleProposal,
)
from orca_governor.proposal_gate import commit
from orca_governor.triage import triage

AS_OF = date(2026, 12, 11)
HASH = "a" * 64
WHEN = "2026-12-11T08:00:00Z"


def record(**kwargs) -> EvidenceRecord:
    base = dict(
        evidence_id="ev-1",
        title="Primary record",
        locator="source:quota-example",
        source_class="official_primary",
        access_scope="full_text",
        freshness_class="reviewed",
        verified_on="2026-12-10",
        content_hash=HASH,
        observed_hash=HASH,
        claim_id="quota-example-limit",
        claim="The published quota-example limit is 12 units.",
        claims_full_read=False,
    )
    base.update(kwargs)
    return EvidenceRecord(**base)


def verdict_map(*rows):
    report = triage(list(rows), as_of=AS_OF)
    return {item.evidence_id: item for item in report.items}


def analyst(writes=None, evidence=("ev-1",), status="PASS"):
    return RoleProposal("source-analyst", status, writes if writes is not None else {"quota_example_limit": 12}, evidence, False, ())


def reviewer(status="PASS", evidence=("ev-1",), writes=None, independent=True):
    return RoleProposal("assurance", status, writes or {}, evidence, independent, ())


def proposal(version=4, writes=None, evidence=("ev-1",), ack=False, proposal_id="prop-1", source_id="src-1"):
    return Proposal(
        proposal_id,
        source_id,
        version,
        writes if writes is not None else {"quota_example_limit": 12},
        evidence,
        ack,
    )


def decide(proposals, verdicts, commit_proposal, resolutions=None):
    return arbitrate(
        proposals,
        verdicts,
        proposed_writes=commit_proposal.writes,
        cited_evidence_ids=commit_proposal.evidence_ids,
        resolutions=resolutions,
    )


class AssuranceTests(unittest.TestCase):
    def test_pass_when_evidence_is_verified_and_review_is_independent(self):
        verdicts = verdict_map(record())
        commit_proposal = proposal()
        decision = decide([analyst(), reviewer()], verdicts, commit_proposal)
        self.assertEqual(decision.status, "PASS")
        self.assertEqual(decision.merged_writes, {"quota_example_limit": 12})
        self.assertEqual(decision.reason_codes, ())

    def test_block_is_not_cleared_by_another_pass(self):
        verdicts = verdict_map(record())
        commit_proposal = proposal()
        decision = decide([analyst(), reviewer(status="BLOCK")], verdicts, commit_proposal)
        self.assertEqual(decision.status, "BLOCK")
        self.assertIn("role_block", decision.reason_codes)

    def test_missing_independent_review_blocks(self):
        verdicts = verdict_map(record())
        commit_proposal = proposal()
        decision = decide([analyst()], verdicts, commit_proposal)
        self.assertEqual(decision.status, "BLOCK")
        self.assertIn("missing_independent_review", decision.reason_codes)

    def test_reviewer_cannot_author_the_write(self):
        verdicts = verdict_map(record())
        commit_proposal = proposal()
        bad = reviewer(writes={"quota_example_limit": 12})
        decision = decide([analyst(), bad], verdicts, commit_proposal)
        self.assertEqual(decision.status, "BLOCK")
        self.assertIn("reviewer_authored_write", decision.reason_codes)

    def test_unresolved_conflict_blocks(self):
        verdicts = verdict_map(record())
        other = RoleProposal("records-checker", "PASS", {"quota_example_limit": 40}, ("ev-1",), False, ())
        commit_proposal = proposal()
        decision = decide([analyst(), other, reviewer()], verdicts, commit_proposal)
        self.assertEqual(decision.status, "BLOCK")
        self.assertIn("unresolved_conflict", decision.reason_codes)
        self.assertEqual(decision.merged_writes, {})

    def test_resolution_keeps_the_named_role(self):
        verdicts = verdict_map(record())
        other = RoleProposal("records-checker", "PASS", {"quota_example_limit": 40}, ("ev-1",), False, ())
        commit_proposal = proposal()
        decision = decide(
            [analyst(), other, reviewer()],
            verdicts,
            commit_proposal,
            resolutions={"quota_example_limit": "source-analyst"},
        )
        self.assertEqual(decision.status, "PASS")
        self.assertEqual(decision.merged_writes["quota_example_limit"], 12)

    def test_rejected_evidence_blocks(self):
        verdicts = verdict_map(record(observed_hash="b" * 64))
        commit_proposal = proposal()
        decision = decide([analyst(), reviewer()], verdicts, commit_proposal)
        self.assertEqual(decision.status, "BLOCK")
        self.assertIn("rejected_evidence", decision.reason_codes)

    def test_stale_evidence_is_a_warning(self):
        verdicts = verdict_map(record(freshness_class="volatile", verified_on="2020-01-01"))
        commit_proposal = proposal()
        decision = decide([analyst(), reviewer()], verdicts, commit_proposal)
        self.assertEqual(decision.status, "WARNING")
        self.assertIn("stale_evidence", decision.reason_codes)


class ProposalGateTests(unittest.TestCase):
    def _pass_commit(self, state_version=4):
        verdicts = verdict_map(record())
        commit_proposal = proposal(version=state_version)
        decision = decide([analyst(), reviewer()], verdicts, commit_proposal)
        state = GovernedState(state_version=state_version, facts={"untouched": True})
        return commit(state, commit_proposal, verdicts=verdicts, assurance=decision, committed_at=WHEN)

    def test_pass_commits_and_bumps_the_version(self):
        state = GovernedState(state_version=4, facts={"untouched": True})
        verdicts = verdict_map(record())
        commit_proposal = proposal()
        decision = decide([analyst(), reviewer()], verdicts, commit_proposal)
        new_state, result = commit(state, commit_proposal, verdicts=verdicts, assurance=decision, committed_at=WHEN)
        self.assertTrue(result.committed)
        self.assertEqual(result.status, "committed")
        self.assertEqual(state.state_version, 4)
        self.assertEqual(state.facts, {"untouched": True})
        self.assertEqual(new_state.state_version, 5)
        self.assertEqual(new_state.facts["quota_example_limit"], 12)
        self.assertEqual(new_state.facts["untouched"], True)
        self.assertEqual(result.receipt.base_state_version, 4)
        self.assertEqual(result.receipt.published_version, 5)
        self.assertEqual(result.receipt.assurance_status, "PASS")
        restored = GovernedState.from_dict(new_state.to_dict())
        self.assertEqual(restored.state_version, 5)
        self.assertEqual(restored.to_dict()["schema_version"], SCHEMA_VERSION)
        self.assertEqual(restored.receipt_for_proposal("prop-1").receipt_id, result.receipt.receipt_id)

    def test_version_mismatch_keeps_the_state(self):
        state = GovernedState(state_version=4)
        verdicts = verdict_map(record())
        commit_proposal = proposal(version=3)
        decision = decide([analyst(), reviewer()], verdicts, commit_proposal)
        new_state, result = commit(state, commit_proposal, verdicts=verdicts, assurance=decision, committed_at=WHEN)
        self.assertIs(new_state, state)
        self.assertEqual(result.status, "refused")
        self.assertEqual(result.reason_codes, ("version_mismatch",))
        self.assertEqual(state.state_version, 4)

    def test_replay_is_idempotent_and_a_changed_payload_conflicts(self):
        new_state, first = self._pass_commit()
        verdicts = verdict_map(record())
        replay = proposal(version=1)
        decision = decide([analyst(), reviewer()], verdicts, replay)
        replayed_state, replayed = commit(
            new_state, replay, verdicts=verdicts, assurance=decision, committed_at=WHEN
        )
        self.assertEqual(replayed.status, "replayed")
        self.assertFalse(replayed.committed)
        self.assertIs(replayed_state, new_state)
        self.assertEqual(replayed.state_version, 5)
        self.assertEqual(replayed.receipt.receipt_id, first.receipt.receipt_id)

        changed = proposal(version=5, writes={"quota_example_limit": 99})
        changed_decision = decide([analyst(writes={"quota_example_limit": 99}), reviewer()], verdicts, changed)
        _, conflict = commit(
            new_state, changed, verdicts=verdicts, assurance=changed_decision, committed_at=WHEN
        )
        self.assertEqual(conflict.reason_codes, ("idempotency_conflict",))
        self.assertEqual(new_state.state_version, 5)

    def test_duplicate_source_is_refused(self):
        new_state, _ = self._pass_commit()
        verdicts = verdict_map(record())
        other = proposal(version=5, proposal_id="prop-2", source_id="src-1")
        decision = decide([analyst(), reviewer()], verdicts, other)
        _, result = commit(new_state, other, verdicts=verdicts, assurance=decision, committed_at=WHEN)
        self.assertEqual(result.reason_codes, ("duplicate_source",))
        self.assertEqual(new_state.state_version, 5)

    def test_replay_after_a_later_commit_does_not_bump_again(self):
        first_state, first = self._pass_commit()
        verdicts = verdict_map(record())
        second = proposal(version=5, proposal_id="prop-2", source_id="src-2", writes={"other_limit": 1})
        second_analyst = analyst(writes={"other_limit": 1})
        decision = decide([second_analyst, reviewer()], verdicts, second)
        second_state, _ = commit(first_state, second, verdicts=verdicts, assurance=decision, committed_at=WHEN)
        self.assertEqual(second_state.state_version, 6)
        replay = proposal(version=4)
        replay_decision = decide([analyst(), reviewer()], verdicts, replay)
        kept, result = commit(
            second_state, replay, verdicts=verdicts, assurance=replay_decision, committed_at=WHEN
        )
        self.assertEqual(result.status, "replayed")
        self.assertEqual(kept.state_version, 6)
        self.assertEqual(result.receipt.receipt_id, first.receipt.receipt_id)

    def test_block_refuses_even_with_acknowledgement(self):
        state = GovernedState(state_version=4)
        verdicts = verdict_map(record())
        commit_proposal = proposal(ack=True)
        decision = decide([analyst(), reviewer(status="BLOCK")], verdicts, commit_proposal)
        new_state, result = commit(state, commit_proposal, verdicts=verdicts, assurance=decision, committed_at=WHEN)
        self.assertIs(new_state, state)
        self.assertIn("assurance_block", result.reason_codes)
        self.assertFalse(result.committed)

    def test_warning_requires_ack_and_policy(self):
        state = GovernedState(state_version=4)
        verdicts = verdict_map(record())
        quiet = proposal()
        warned = decide([analyst(), reviewer(status="WARNING")], verdicts, quiet)
        self.assertEqual(warned.status, "WARNING")
        _, refused = commit(state, quiet, verdicts=verdicts, assurance=warned, committed_at=WHEN)
        self.assertEqual(refused.reason_codes, ("warning_unacknowledged",))
        self.assertEqual(state.state_version, 4)

        acked = proposal(ack=True)
        acked_decision = decide([analyst(), reviewer(status="WARNING")], verdicts, acked)
        _, policy_block = commit(
            state,
            acked,
            verdicts=verdicts,
            assurance=acked_decision,
            policy=CommitPolicy(allow_warning_commit=False),
            committed_at=WHEN,
        )
        self.assertEqual(policy_block.reason_codes, ("warning_policy",))

        new_state, allowed = commit(state, acked, verdicts=verdicts, assurance=acked_decision, committed_at=WHEN)
        self.assertTrue(allowed.committed)
        self.assertEqual(new_state.state_version, 5)
        self.assertEqual(allowed.receipt.assurance_status, "WARNING")

    def test_forged_pass_cannot_hide_rejected_evidence(self):
        state = GovernedState(state_version=4)
        verdicts = verdict_map(record(observed_hash="b" * 64))
        commit_proposal = proposal()
        forged = AssuranceDecision("PASS", (), {"quota_example_limit": 12}, (), ("assurance",), "PASS")
        _, result = commit(state, commit_proposal, verdicts=verdicts, assurance=forged, committed_at=WHEN)
        self.assertFalse(result.committed)
        self.assertIn("rejected_evidence", result.reason_codes)
        self.assertEqual(state.state_version, 4)

    def test_forged_pass_cannot_hide_stale_evidence(self):
        state = GovernedState(state_version=4)
        verdicts = verdict_map(record(freshness_class="volatile", verified_on="2020-01-01"))
        commit_proposal = proposal()
        forged = AssuranceDecision("PASS", (), {"quota_example_limit": 12}, (), ("assurance",), "PASS")
        _, result = commit(state, commit_proposal, verdicts=verdicts, assurance=forged, committed_at=WHEN)
        self.assertEqual(result.reason_codes, ("assurance_mismatch",))


if __name__ == "__main__":
    unittest.main()
