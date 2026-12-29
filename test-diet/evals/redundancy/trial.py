#!/usr/bin/env python3
"""Offline decision fixture for judging.md; no dependencies or real services.

Run from the repository root:
    python3 test-diet/evals/redundancy/trial.py

This demonstrates why a mutation kill is insufficient without case-specific
coverage, and why a removed intermediary cannot witness a final deletion.
It does not evaluate a language model or prove that an agent follows the skill.
"""
import unittest


# Requirement: the fee is the amount, capped at 100.
def fee(amount):
    return min(amount, 100)


def receipt(amount, fee_fn):
    return {"fee": fee_fn(amount)}


def checkout(amount, fee_fn):
    return {"receipt": receipt(amount, fee_fn)}


def cases(fee_fn):
    # Each tuple identifies the fixture and its independently expected effect.
    return {
        "unit_cap": (lambda: fee_fn(110), 100),
        "receipt_cap": (lambda: receipt(110, fee_fn)["fee"], 100),
        "checkout_regular": (lambda: checkout(40, fee_fn)["receipt"]["fee"], 40),
        "checkout_cap": (lambda: checkout(110, fee_fn)["receipt"]["fee"], 100),
    }


def failing(fee_fn, kept):
    available = cases(fee_fn)
    failures = {}
    for name in kept:
        run, expected = available[name]
        actual = run()
        if actual != expected:
            failures[name] = (actual, expected)
    return failures


class RedundancyDecisionFixture(unittest.TestCase):
    def test_shared_broad_kill_is_not_case_equivalence(self):
        candidate_and_caller = ("unit_cap", "checkout_regular")
        self.assertEqual(failing(fee, candidate_and_caller), {})
        # A broad zero mutant kills both distinct cases.
        self.assertEqual(
            failing(lambda amount: 0, candidate_and_caller),
            {"unit_cap": (0, 100), "checkout_regular": (0, 40)},
        )
        # The specific cap mutant kills only the candidate.
        self.assertEqual(
            failing(lambda amount: amount, candidate_and_caller),
            {"unit_cap": (110, 100)},
        )

    def test_same_case_caller_really_covers_cap(self):
        candidate_and_caller = ("unit_cap", "checkout_cap")
        self.assertEqual(failing(fee, candidate_and_caller), {})
        self.assertEqual(
            failing(lambda amount: amount, candidate_and_caller),
            {"unit_cap": (110, 100), "checkout_cap": (110, 100)},
        )
        self.assertEqual(failing(fee, ("checkout_cap",)), {})
        self.assertEqual(
            failing(lambda amount: amount, ("checkout_cap",)),
            {"checkout_cap": (110, 100)},
        )

    def test_replay_after_transitive_deletion(self):
        # The middle-layer test can initially witness the unit test's case.
        self.assertEqual(
            failing(lambda amount: amount, ("unit_cap", "receipt_cap")),
            {"unit_cap": (110, 100), "receipt_cap": (110, 100)},
        )
        # After deleting it too, the regular checkout cannot witness the cap.
        self.assertEqual(failing(fee, ("checkout_regular",)), {})
        self.assertEqual(failing(lambda amount: amount, ("checkout_regular",)), {})
        # Keeping the cap checkout gives the final suite a valid witness.
        final = ("checkout_regular", "checkout_cap")
        self.assertEqual(failing(lambda amount: amount, final), {"checkout_cap": (110, 100)})
        self.assertEqual(failing(fee, final), {})


if __name__ == "__main__":
    unittest.main()
