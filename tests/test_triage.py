"""Contract tests for evidence triage."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import support  # noqa: F401

from datetime import date
import unittest

from orca_governor.models import EvidencePolicy, EvidenceRecord, as_data, canonical_json
from orca_governor.triage import triage

AS_OF = date(2026, 12, 11)
HASH = "a" * 64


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


def judge(item, policy=None):
    report = triage([item], as_of=AS_OF, policy=policy)
    return report.items[0], report


class TriageTests(unittest.TestCase):
    def test_full_text_official_source_is_verified(self):
        verdict, report = judge(record())
        self.assertEqual(verdict.verdict, "VERIFIED")
        self.assertEqual(verdict.reason_codes, ())
        self.assertEqual(verdict.score, 45)
        self.assertEqual(verdict.claim, "The published quota-example limit is 12 units.")
        self.assertEqual(report.counts["VERIFIED"], 1)

    def test_abstract_is_unverified_even_with_a_positive_score(self):
        verdict, _ = judge(record(source_class="peer_reviewed", access_scope="abstract_only"))
        self.assertEqual(verdict.verdict, "UNVERIFIED")
        self.assertIn("not_full_text", verdict.reason_codes)
        self.assertGreater(verdict.score, 0)
        self.assertNotEqual(verdict.verdict, "VERIFIED")

    def test_claiming_a_full_read_of_an_abstract_is_rejected(self):
        verdict, _ = judge(
            record(access_scope="abstract_only", source_class="peer_reviewed", claims_full_read=True)
        )
        self.assertEqual(verdict.verdict, "REJECTED")
        self.assertIn("abstract_as_full_text", verdict.reason_codes)

    def test_partial_and_metadata_are_not_verified(self):
        partial, _ = judge(record(access_scope="partial"))
        metadata, _ = judge(record(access_scope="metadata_only"))
        self.assertEqual(partial.verdict, "UNVERIFIED")
        self.assertEqual(metadata.verdict, "UNVERIFIED")

    def test_freshness_window_boundary(self):
        fresh, _ = judge(record(freshness_class="volatile", verified_on="2026-12-04"))
        stale, _ = judge(record(freshness_class="volatile", verified_on="2026-12-03"))
        self.assertEqual(fresh.verdict, "VERIFIED")
        self.assertEqual(stale.verdict, "STALE")
        self.assertIn("stale", stale.reason_codes)
        self.assertGreater(stale.breakdown["source_quality"], 0)

    def test_hash_mismatch_is_rejected(self):
        verdict, _ = judge(record(observed_hash="b" * 64))
        self.assertEqual(verdict.verdict, "REJECTED")
        self.assertIn("hash_mismatch", verdict.reason_codes)

    def test_missing_hash_stays_unverified(self):
        verdict, _ = judge(record(content_hash=None, observed_hash=None))
        self.assertEqual(verdict.verdict, "UNVERIFIED")
        self.assertIn("missing_content_hash", verdict.reason_codes)

    def test_missing_or_local_locator_is_rejected(self):
        missing, _ = judge(record(locator="  "))
        rooted, _ = judge(record(locator="/tmp/quota-example"))
        self.assertEqual(missing.verdict, "REJECTED")
        self.assertIn("missing_locator", missing.reason_codes)
        self.assertEqual(rooted.verdict, "REJECTED")

    def test_future_verified_on_is_rejected(self):
        verdict, _ = judge(record(verified_on="2026-12-12"))
        self.assertEqual(verdict.verdict, "REJECTED")
        self.assertIn("future_verified_on", verdict.reason_codes)

    def test_secondary_source_fails_the_quality_floor(self):
        verdict, _ = judge(record(source_class="secondary"))
        self.assertEqual(verdict.verdict, "UNVERIFIED")
        self.assertIn("below_source_quality", verdict.reason_codes)
        self.assertGreater(verdict.score, 11)

    def test_quality_floor_can_be_lowered_by_policy(self):
        policy = EvidencePolicy(minimum_source_quality=1)
        verdict, _ = judge(record(source_class="secondary"), policy=policy)
        self.assertEqual(verdict.verdict, "VERIFIED")

    def test_conflicting_claims_are_not_verified(self):
        left = record(evidence_id="ev-a", claim="The published quota-example limit is 12 units.")
        right = record(evidence_id="ev-b", claim="The published quota-example limit is 40 units.")
        report = triage([left, right], as_of=AS_OF)
        self.assertEqual(len(report.conflicts), 1)
        self.assertEqual(report.conflicts[0]["claim_id"], "quota-example-limit")
        for item in report.items:
            self.assertEqual(item.verdict, "UNVERIFIED")
            self.assertIn("conflicting_claim", item.reason_codes)
            self.assertIn(item.claim, {left.claim, right.claim})

    def test_stale_conflict_keeps_the_stale_verdict(self):
        current = record(evidence_id="ev-now")
        old = record(
            evidence_id="ev-old",
            freshness_class="volatile",
            verified_on="2020-01-01",
            claim="The published quota-example limit is 40 units.",
        )
        report = triage([current, old], as_of=AS_OF)
        by_id = {item.evidence_id: item for item in report.items}
        self.assertEqual(by_id["ev-now"].verdict, "UNVERIFIED")
        self.assertEqual(by_id["ev-old"].verdict, "STALE")
        self.assertIn("conflicting_claim", by_id["ev-old"].reason_codes)

    def test_audit_snapshot_is_deterministic(self):
        rows = [record(), record(evidence_id="ev-2", access_scope="abstract_only", source_class="peer_reviewed")]
        first = canonical_json(as_data(triage(rows, as_of=AS_OF)))
        second = canonical_json(as_data(triage(rows, as_of=AS_OF)))
        self.assertEqual(first, second)
        report = triage(rows, as_of=AS_OF)
        self.assertEqual(report.as_of, "2026-12-11")
        self.assertEqual(len(report.policy_fingerprint), 64)
        self.assertEqual(report.counts["VERIFIED"], 1)
        self.assertEqual(report.counts["UNVERIFIED"], 1)
        self.assertEqual(report.counts["STALE"], 0)
        self.assertEqual(report.counts["REJECTED"], 0)


if __name__ == "__main__":
    unittest.main()
