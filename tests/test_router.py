"""Contract tests for the budgeted minimum-set router."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import support  # noqa: F401

import unittest

from orca_governor.models import Budget, RoleCandidate, as_data, canonical_json
from orca_governor.router import route


def role(role_id, priority, cost=1, relevant=True, reason="Needed for this task."):
    return RoleCandidate(role_id, priority, cost, relevant, reason)


class RouterTests(unittest.TestCase):
    def test_priority_order_and_minimum_set(self):
        decision = route(
            [role("low", 1), role("high", 50), role("mid", 20)],
            budget=Budget(3, 5),
            task_id="priority",
        )
        self.assertEqual([item.role_id for item in decision.selected], ["high", "mid", "low"])
        self.assertEqual(decision.profile, "complex")
        self.assertEqual(decision.selection_mode, "minimum_set")
        self.assertFalse(decision.broadcast)
        self.assertEqual(decision.total_cost, 3)

    def test_fan_out_cap_records_skip_reasons(self):
        candidates = [role(f"role-{index}", 100 - index) for index in range(5)]
        decision = route(candidates, budget=Budget(max_fan_out=3, max_cost=10), task_id="cap")
        self.assertEqual(len(decision.selected), 3)
        self.assertLess(len(decision.selected), len(candidates))
        skipped = {item.role_id: item.reason_code for item in decision.skipped}
        self.assertEqual(skipped["role-3"], "fan_out_cap")
        self.assertEqual(skipped["role-4"], "fan_out_cap")
        self.assertTrue(decision.pruned)
        self.assertFalse(decision.broadcast)

    def test_fan_out_zero_selects_nobody(self):
        decision = route([role("alpha", 10)], budget=Budget(0, 5), task_id="zero")
        self.assertEqual(decision.selected, ())
        self.assertEqual(decision.skipped[0].reason_code, "fan_out_cap")
        self.assertEqual(decision.profile, "fast_path")

    def test_cost_budget_skips_and_still_takes_a_later_cheaper_role(self):
        decision = route(
            [role("alpha", 100, 4), role("beta", 90, 4), role("gamma", 80, 1)],
            budget=Budget(3, 5),
            task_id="cost",
        )
        self.assertEqual([item.role_id for item in decision.selected], ["alpha", "gamma"])
        skipped = {item.role_id: item.reason_code for item in decision.skipped}
        self.assertEqual(skipped["beta"], "cost_budget")
        self.assertEqual(decision.total_cost, 5)

    def test_irrelevant_roles_are_not_used_to_fill_the_budget(self):
        decision = route(
            [role("keeper", 10, relevant=True), role("a", 9, relevant=False), role("b", 8, relevant=False)],
            budget=Budget(max_fan_out=5, max_cost=10),
            task_id="pad",
        )
        self.assertEqual([item.role_id for item in decision.selected], ["keeper"])
        self.assertEqual({item.reason_code for item in decision.skipped}, {"not_relevant"})
        self.assertEqual(decision.profile, "single")

    def test_broadcast_request_does_not_select_everyone(self):
        candidates = [role(f"role-{index}", 10 - index) for index in range(4)]
        decision = route(
            candidates,
            budget=Budget(2, 10),
            task_id="broadcast",
            broadcast_requested=True,
        )
        self.assertEqual(len(decision.selected), 2)
        self.assertFalse(decision.broadcast)
        self.assertTrue(decision.broadcast_requested)
        self.assertIn("broadcast_refused", decision.reason_codes)
        self.assertEqual(decision.selection_mode, "minimum_set")

    def test_duplicate_keeps_the_higher_priority(self):
        decision = route(
            [role("alpha", 1, reason="First copy."), role("alpha", 5, reason="Better copy.")],
            budget=Budget(3, 5),
            task_id="dup",
        )
        self.assertEqual(len(decision.selected), 1)
        self.assertEqual(decision.selected[0].priority, 5)
        self.assertEqual(decision.selected[0].reason, "Better copy.")
        self.assertEqual(decision.skipped[0].reason_code, "duplicate")

    def test_missing_reason_is_skipped(self):
        decision = route(
            [role("alpha", 10, reason="   ")],
            budget=Budget(3, 5),
            task_id="reason",
        )
        self.assertEqual(decision.selected, ())
        self.assertEqual(decision.skipped[0].reason_code, "missing_reason")

    def test_fast_path_when_nothing_is_relevant(self):
        decision = route(
            [role("alpha", 10, relevant=False, reason="Out of scope.")],
            budget=Budget(3, 5),
            task_id="fast",
        )
        self.assertEqual(decision.profile, "fast_path")
        self.assertEqual(decision.selected, ())
        self.assertEqual(decision.skipped[0].reason_code, "not_relevant")

    def test_repeat_calls_match(self):
        candidates = [role("b", 2), role("a", 3, relevant=False, reason="Skip.")]
        budget = Budget(3, 3)
        first = canonical_json(as_data(route(candidates, budget=budget, task_id="stable")))
        second = canonical_json(as_data(route(candidates, budget=budget, task_id="stable")))
        self.assertEqual(first, second)

    def test_negative_budget_is_rejected(self):
        with self.assertRaises(ValueError):
            Budget(max_fan_out=-1, max_cost=1)


if __name__ == "__main__":
    unittest.main()
