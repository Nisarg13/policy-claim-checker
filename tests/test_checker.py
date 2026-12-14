"""Public API, bundled cases, evidence and verdicts."""

import json
import unittest
from pathlib import Path

import checker
from policy_checker import check

ROOT = Path(__file__).resolve().parents[1]


class CheckerTests(unittest.TestCase):
    """Verify the public contract from raw text through to the complete report."""

    def test_examples(self) -> None:
        cases = json.loads((ROOT / "examples.json").read_text(encoding="utf-8"))
        for case in cases:
            with self.subTest(case=case["name"]):
                report = check(case["reference"], case["answer"])
                self.assertEqual([c["verdict"] for c in report["claims"]], case["expected"])
                self.assertEqual(
                    [m["text"] for m in report["missing"]], case.get("expected_missing", [])
                )
                for claim in report["claims"]:
                    self.assertIn(claim["claim"], case["answer"])
                    if claim["verdict"] != "unsupported":
                        self.assertTrue(claim["evidence"])
                    for quote in claim["evidence"]:
                        source = case["reference"].splitlines()[quote["line"] - 1]
                        self.assertIn(quote["text"], source)

    def test_word_overlap_is_not_proof(self) -> None:
        pairs = [
            ("Shipping is free for members.", "Shipping is free."),
            ("Refunds take 5 business days.", "Refunds take 5 days."),
            ("A guest can invite a host.", "A host can invite a guest."),
            ("You may get a refund.", "You will get a refund."),
            ("You can cancel if you call today.", "You can cancel."),
            ("The fee is $3.", "The fee is 3%."),
            ("", "Delivery is free."),
        ]
        for reference, answer in pairs:
            with self.subTest(answer=answer):
                result = check(reference, answer)["claims"][0]
                self.assertEqual(result["verdict"], "unsupported")
                self.assertEqual(result["evidence"], [])

    def test_conflicting_policy_needs_review_in_either_order(self) -> None:
        yes, no = "Shipping is free.", "Shipping isn't free."
        for reference in (yes + "\n" + no, no + "\n" + yes):
            result = check(reference, yes)["claims"][0]
            self.assertEqual(result["verdict"], "unsupported")
            self.assertEqual({q["line"] for q in result["evidence"]}, {1, 2})

    def test_do_not_and_cannot(self) -> None:
        for reference, answer in [
            ("We accept returns.", "We don't accept returns."),
            ("You cannot cancel.", "You can cancel."),
        ]:
            with self.subTest(answer=answer):
                self.assertEqual(
                    check(reference, answer)["claims"][0]["verdict"], "contradicted"
                )

    def test_money_and_sentence_boundaries(self) -> None:
        report = check("The fee is $2.50.", "The fee is $2.5. The fee is $25.")
        self.assertEqual(
            [c["verdict"] for c in report["claims"]], ["supported", "contradicted"]
        )

    def test_fixed_numbers_and_possible_amounts(self) -> None:
        for policy, answer, expected in [
            ("Refunds may take 5 days.", "Refunds may take 10 days.", "unsupported"),
            ("Orders can cost $10.", "Orders can cost $20.", "unsupported"),
            ("Refunds do not take 5 days.", "Refunds do not take 7 days.", "unsupported"),
            ("The fee is $1,000.", "The fee is $1000.00.", "supported"),
            ("The fee is $1,000.", "The fee is $1,500.", "contradicted"),
            ("The window is 1 day.", "The window is 2 days.", "contradicted"),
            ("The limit is 1,000 points.", "The limit is 2,000 points.", "contradicted"),
            ("The fee is $1,000.", "The fee is €1,000.", "unsupported"),
        ]:
            with self.subTest(policy=policy, answer=answer):
                self.assertEqual(check(policy, answer)["claims"][0]["verdict"], expected)

    def test_case_sensitive_values_preserve_case(self) -> None:
        for policy, literal in [
            ("Enter the case-sensitive code AbCd.", "AbCd"),
            ("Use code Save10 at checkout.", "Save10"),
            ("Use code SAVE at checkout.", "SAVE"),
            ("The passcode is AbCd.", "AbCd"),
            ("The help link is https://example.org/ReturnForm.", "ReturnForm"),
        ]:
            with self.subTest(policy=policy):
                changed = policy.replace(literal, literal.lower())
                self.assertEqual(check(policy, changed)["claims"][0]["verdict"], "unsupported")
                self.assertEqual(check(policy, policy)["claims"][0]["verdict"], "supported")
        policy = "Customers MAY collect parcels and parking is free."
        self.assertEqual(check(policy, "Parking is free.")["claims"][0]["verdict"], "supported")

    def test_original_import_still_uses_the_public_function(self) -> None:
        self.assertIs(checker.check, check)

    def test_report_is_json_serializable_with_a_heading(self) -> None:
        report = check("Members:\n[required] Shipping is free.", "Members: shipping is free.")
        self.assertEqual(json.loads(json.dumps(report)), report)
        self.assertEqual(report["claims"][0]["evidence"][0]["heading"]["line"], 1)
        self.assertEqual(report["missing"], [])
