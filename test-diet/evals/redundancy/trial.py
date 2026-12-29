#!/usr/bin/env python3
"""Offline decision fixture for judging.md; no dependencies or real services.

Run from the repository root:
    python3 test-diet/evals/redundancy/trial.py

This demonstrates why a mutation kill is insufficient without case-specific
coverage, why a removed intermediary cannot witness a final deletion, and why a
caller's test in a weaker gate does not replace a test in a stronger one.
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


# A higher number is a stronger gate. A test with no known gate counts as the weakest.
GATES = {"optional": 0, "nightly": 1, "required_pr": 2}


def decide(candidate, caller, gates, approved_gates=None):
    """Delete only with the same case and an equal or stronger gate.

    `approved_gates` holds gate changes that the owner approved and that are in place.
    """
    gates = {**gates, **(approved_gates or {})}
    cap_removed = lambda amount: amount
    pair = (candidate, caller)
    if failing(fee, pair) or set(failing(cap_removed, pair)) != set(pair):
        return "keep"
    strength = [GATES[gates.get(name, "optional")] for name in pair]
    return "delete" if strength[1] >= strength[0] else "keep"


class RedundancyDecisionFixture(unittest.TestCase):
    def test_true_duplicate_in_the_same_gate_goes(self):
        gates = {"unit_cap": "required_pr", "checkout_cap": "required_pr"}
        self.assertEqual(decide("unit_cap", "checkout_cap", gates), "delete")

    def test_same_gate_without_the_same_case_stays(self):
        gates = {"unit_cap": "required_pr", "checkout_regular": "required_pr"}
        self.assertEqual(decide("unit_cap", "checkout_regular", gates), "keep")

    def test_caller_in_a_weaker_or_unknown_gate_is_no_replacement(self):
        for weaker in ("nightly", "optional", None):
            with self.subTest(gate=weaker):
                gates = {"unit_cap": "required_pr"}
                if weaker:
                    gates["checkout_cap"] = weaker
                self.assertEqual(decide("unit_cap", "checkout_cap", gates), "keep")

    def test_only_an_approved_gate_change_permits_the_deletion(self):
        gates = {"unit_cap": "required_pr", "checkout_cap": "nightly"}
        self.assertEqual(decide("unit_cap", "checkout_cap", gates), "keep")
        approved = {"checkout_cap": "required_pr"}
        self.assertEqual(decide("unit_cap", "checkout_cap", gates, approved), "delete")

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
