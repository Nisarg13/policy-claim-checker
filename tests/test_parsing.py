"""Boundaries between complete statements, lists, labels and qualifiers."""

import unittest

from policy_checker import check


class ParsingTests(unittest.TestCase):
    """Exercise punctuation and the phrases that must survive splitting."""

    def test_conjunctions_and_lists(self) -> None:
        reference = "A pass and a photo ID are required.\nThe counter is open."
        answer = (
            "A pass and a photo ID are required. The counter is open but it closes at noon."
        )
        claims = check(reference, answer)["claims"]
        self.assertEqual(
            [c["verdict"] for c in claims], ["supported", "supported", "unsupported"]
        )
        self.assertEqual(claims[-1]["claim"], "it closes at noon.")

    def test_determiner_on_the_subject_is_not_a_lead_in(self) -> None:
        for first in [
            "Every parcel is scanned",
            "This fee is $5",
            "Each order ships free",
            "Every online order ships free",
            "This express service is available",
            "This may change",
        ]:
            with self.subTest(first=first):
                policy = f"{first} and the code is sent by email."
                result = check(policy, "The code is sent by email.")["claims"][0]
                self.assertEqual(result["verdict"], "supported")

    def test_comma_after_the_verb_is_not_a_lead_in(self) -> None:
        policy = "The fee is $5, payable at the desk and returns are free."
        self.assertEqual(
            check(policy, "Returns are free.")["claims"][0]["verdict"], "supported"
        )

    def test_list_colon_does_not_reset_the_audience(self) -> None:
        for benefit in [
            "benefits include: free repairs.",
            "the plan includes: priority support and gift wrapping.",
        ]:
            with self.subTest(benefit=benefit):
                policy = f"Members: shipping is free and {benefit}"
                bare = check(policy, benefit)["claims"][0]
                self.assertEqual(bare["verdict"], "unsupported")
                self.assertEqual(bare["evidence"], [])
                kept = check(policy, f"Members: {benefit}")["claims"][0]
                self.assertEqual(kept["verdict"], "supported")
                self.assertEqual(kept["evidence"], [{"line": 1, "text": policy}])

    def test_colon_after_a_verb_keeps_the_lead_in(self) -> None:
        for policy in [
            "During the sale the rules are: shipping is free and returns are free.",
            "In the EU the terms are: shipping is free and returns are free.",
        ]:
            with self.subTest(policy=policy):
                bare = check(policy, "Returns are free.")["claims"][0]
                self.assertEqual(bare["verdict"], "unsupported")
                self.assertEqual(
                    [c["verdict"] for c in check(policy, policy)["claims"]], ["supported"]
                )

    def test_relative_clause_after_and_is_not_a_new_claim(self) -> None:
        policy = "Refunds are issued for parcels and letters that are damaged."
        shortened = check(policy, "Refunds are issued for parcels.")["claims"][0]
        self.assertEqual(shortened["verdict"], "unsupported")
        self.assertEqual([c["verdict"] for c in check(policy, policy)["claims"]], ["supported"])

    def test_numeric_punctuation_does_not_join_independent_claims(self) -> None:
        for first, second, expected in [
            ("The desk closes at 5:30", "Parking is not free.", "contradicted"),
            ("The limit is 1,000 points", "Parking is free.", "supported"),
        ]:
            with self.subTest(first=first):
                policy = f"{first}. {second}"
                claims = check(policy, f"{first} and parking is free.")["claims"]
                self.assertEqual([c["verdict"] for c in claims], ["supported", expected])
                self.assertEqual(claims[1]["evidence"], [{"line": 1, "text": second}])
                # The same splitter also runs on the reference.
                policy = f"{first} and parking is free."
                result = check(policy, "Parking is free.")["claims"][0]
                self.assertEqual(result["verdict"], "supported")

    def test_month_after_preposition_and_dotted_abbreviations(self) -> None:
        for prefix in [
            "Until May",
            "In May,",
            "During May,",
            "Before 5 p.m.",
            "For customers in the U.S.",
        ]:
            with self.subTest(prefix=prefix):
                policy = f"{prefix} shipping is free and parking is free."
                for benefit in ["shipping is free.", "parking is free."]:
                    self.assertEqual(
                        check(policy, benefit)["claims"][0]["verdict"], "unsupported"
                    )
                    result = check(policy, f"{prefix} {benefit}")["claims"]
                    self.assertEqual([c["verdict"] for c in result], ["supported"])
                    self.assertEqual(result[0]["evidence"][0]["text"], policy)
        hours = "Support is open from 9 a.m. to 5 p.m."
        self.assertEqual(len(check(hours, hours + " Shipping is free.")["claims"]), 2)
        self.assertEqual(
            check(hours, "Support is open from 9 a.m.")["claims"][0]["verdict"], "unsupported"
        )

    def test_denials_and_shared_qualifiers_do_not_become_promises(self) -> None:
        for text in [
            "We cannot promise that shipping is free and returns are free.",
            "It is not true that shipping is free and returns are free.",
            "We can't guarantee shipping is free and returns are free.",
            "Returns are free and shipping is free for members.",
        ]:
            with self.subTest(text=text):
                self.assertEqual(
                    check(text, "Returns are free.")["claims"][0]["verdict"], "unsupported"
                )
                self.assertEqual(check(text, text)["claims"][0]["verdict"], "supported")

    def test_an_independent_followup_promise_keeps_the_first_verdict(self) -> None:
        for extra in [
            "and a receipt is provided by email.",
            "and we guarantee next-day delivery.",
            "but we cannot guarantee a refund.",
            "but the fee is waived if you call today.",
        ]:
            with self.subTest(extra=extra):
                report = check("The fee is $10.", f"The fee is $10 {extra}")
                self.assertEqual(
                    [c["verdict"] for c in report["claims"]], ["supported", "unsupported"]
                )

    def test_abbreviation_does_not_drop_an_uppercase_qualifier(self) -> None:
        for shortened, qualifier in [
            ("The desk closes at 5 p.m.", "PST."),
            ("The desk closes at 5 p.m.", "Monday through Friday."),
            ("Offer valid in the U.S.", "Virgin Islands."),
        ]:
            full = f"{shortened} {qualifier}"
            for policy in [
                full,
                full[:-1] + " and shipping is free.",
                full[:-1] + "; parking is free.",
            ]:
                with self.subTest(policy=policy):
                    result = check(policy, shortened)["claims"][0]
                    self.assertEqual(result["verdict"], "unsupported")
                    exact = check(policy, full)["claims"]
                    self.assertEqual([c["verdict"] for c in exact], ["supported"])
                    quote = full if policy == full else full[:-1]
                    self.assertEqual(exact[0]["evidence"][0]["text"], quote)
