"""Run with python -m unittest -v from the repository root."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from itertools import product
from pathlib import Path

from checker import check

ROOT = Path(__file__).parent


class CheckerTests(unittest.TestCase):
    def test_examples(self):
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

    def test_word_overlap_is_not_proof(self):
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

    def test_conflicting_policy_needs_review_in_either_order(self):
        yes, no = "Shipping is free.", "Shipping isn't free."
        for reference in (yes + "\n" + no, no + "\n" + yes):
            result = check(reference, yes)["claims"][0]
            self.assertEqual(result["verdict"], "unsupported")
            self.assertEqual({q["line"] for q in result["evidence"]}, {1, 2})

    def test_do_not_and_cannot(self):
        for reference, answer in [
            ("We accept returns.", "We don't accept returns."),
            ("You cannot cancel.", "You can cancel."),
        ]:
            with self.subTest(answer=answer):
                self.assertEqual(check(reference, answer)["claims"][0]["verdict"], "contradicted")

    def test_money_and_sentence_boundaries(self):
        report = check("The fee is $2.50.", "The fee is $2.5. The fee is $25.")
        self.assertEqual([c["verdict"] for c in report["claims"]], ["supported", "contradicted"])

    def test_conjunctions_and_lists(self):
        reference = "A pass and a photo ID are required.\nThe counter is open."
        answer = "A pass and a photo ID are required. The counter is open but it closes at noon."
        claims = check(reference, answer)["claims"]
        self.assertEqual(
            [c["verdict"] for c in claims], ["supported", "supported", "unsupported"]
        )
        self.assertEqual(claims[-1]["claim"], "it closes at noon.")

    def test_lead_in_applies_to_every_clause(self):
        for reference in [
            "For orders over $50, shipping is free and returns are free.",
            "At participating stores shipping is free and returns are free.",
            "Until March shipping is free and returns are free.",
            "Members: shipping is free and returns are free.",
            "Members: shipping is free; returns are free.",
            "This month shipping is free and returns are free.",
            "Every Saturday shipping is free and returns are free.",
            "Starting in March shipping is free and returns are free.",
            "As of June shipping is free and returns are free.",
            "Today shipping is free and returns are free.",
            "Until March; returns are free.",
            "Every March shipping is free and returns are free.",
            "This summer shipping is free and returns are free.",
        ]:
            with self.subTest(reference=reference):
                result = check(reference, "Returns are free.")["claims"][0]
                self.assertEqual(result["verdict"], "unsupported")
                self.assertEqual(result["evidence"], [])
                self.assertEqual(
                    [c["verdict"] for c in check(reference, reference)["claims"]], ["supported"]
                )

    def test_determiner_on_the_subject_is_not_a_lead_in(self):
        for first in [
            "Every parcel is scanned", "This fee is $5", "Each order ships free",
            "Every online order ships free", "This express service is available",
            "This may change",
        ]:
            with self.subTest(first=first):
                policy = f"{first} and the code is sent by email."
                result = check(policy, "The code is sent by email.")["claims"][0]
                self.assertEqual(result["verdict"], "supported")

    def test_lead_in_clause_with_a_verb_keeps_its_restriction(self):
        for lead_in, first, second in [
            ("Where a parcel is damaged,", "a refund is issued", "return shipping is free."),
            ("As soon as the parcel is scanned,", "the code is sent", "pickup is free."),
            ("Because the depot is closed,", "collection is not available", "refunds are issued."),
            ("Members who are verified:", "shipping is free", "returns are free."),
            ("Orders that are over $50:", "shipping is free", "returns are free."),
        ]:
            policy = f"{lead_in} {first} and {second}"
            with self.subTest(policy=policy):
                bare = check(policy, second.capitalize())["claims"][0]
                self.assertEqual(bare["verdict"], "unsupported")
                kept = check(policy, f"{lead_in} {second}")["claims"][0]
                self.assertEqual(kept["verdict"], "supported")

    def test_comma_after_the_verb_is_not_a_lead_in(self):
        policy = "The fee is $5, payable at the desk and returns are free."
        self.assertEqual(check(policy, "Returns are free.")["claims"][0]["verdict"], "supported")

    def test_added_condition_keeps_the_original_restriction(self):
        for limit in ["For members,", "For orders over $50,"]:
            policy = f"{limit} shipping is free and where a parcel is damaged, returns are free."
            for answer, expected in [
                ("Where a parcel is damaged, returns are free.", "unsupported"),
                (f"{limit} returns are free.", "unsupported"),
                (f"{limit} where a parcel is damaged, returns are free.", "supported"),
            ]:
                with self.subTest(policy=policy, answer=answer):
                    self.assertEqual(check(policy, answer)["claims"][0]["verdict"], expected)

    def test_list_colon_does_not_reset_the_audience(self):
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

    def test_long_condition_after_a_join_keeps_both_requirements(self):
        for condition in [
            "as soon as the parcel is scanned,",
            "where a parcel is damaged and the seal is broken,",
        ]:
            with self.subTest(condition=condition):
                policy = f"Members: shipping is free and {condition} returns are free."
                answer = f"Members: shipping is free and {condition} returns are not free."
                claims = check(policy, answer)["claims"]
                self.assertEqual([c["verdict"] for c in claims], ["supported", "contradicted"])
                self.assertEqual(claims[1]["condition"], "Members:")
                self.assertEqual(claims[1]["claim"], f"{condition} returns are not free.")
                bare = check(policy, f"{condition} returns are free.")["claims"][0]
                self.assertEqual(bare["verdict"], "unsupported")

    def test_negating_a_condition_changes_which_rule_applies(self):
        policy = "Where a parcel is damaged, a refund is issued and returns are free."
        other = "Where a parcel is not damaged, returns are free."
        self.assertEqual(check(policy, other)["claims"][0]["verdict"], "unsupported")
        opposite = "Where a parcel is damaged, returns are not free."
        self.assertEqual(check(policy, opposite)["claims"][0]["verdict"], "contradicted")
        both = policy + "\n" + other
        self.assertEqual(check(both, other)["claims"][0]["verdict"], "supported")
        opposite_other = "Where a parcel is not damaged, returns are not free."
        self.assertEqual(check(other, opposite_other)["claims"][0]["verdict"], "contradicted")

    def test_month_of_may_with_and_without_a_comma(self):
        for when in ["This May", "Every May", "Next May"]:
            for comma in [",", ""]:
                with self.subTest(when=when, comma=comma):
                    policy = f"{when}{comma} shipping is free and returns are free."
                    answer = f"{when} shipping is free. {when}, returns are free."
                    report = check("[required] " + policy, answer)
                    self.assertEqual(
                        [c["verdict"] for c in report["claims"]], ["supported", "supported"]
                    )
                    self.assertEqual(report["missing"], [])
                    bare = check(policy, "Returns are free.")["claims"][0]
                    self.assertEqual(bare["verdict"], "unsupported")

    def test_compound_condition_stays_attached_to_each_benefit(self):
        condition = "Where a parcel is damaged and the seal is broken,"
        policy = f"{condition} a refund is issued and returns are free."
        for answer in [
            "Returns are free.",
            "A refund is issued.",
            "Where a parcel is damaged, returns are free.",
            "Where the seal is broken, returns are free.",
        ]:
            with self.subTest(answer=answer):
                self.assertEqual(check(policy, answer)["claims"][0]["verdict"], "unsupported")
        for benefit in ["a refund is issued.", "returns are free."]:
            result = check(policy, f"{condition} {benefit}")["claims"]
            self.assertEqual([c["verdict"] for c in result], ["supported"])
            self.assertEqual(result[0]["evidence"], [{"line": 1, "text": policy}])

    def test_label_keeps_conditions_that_come_before_it(self):
        for policy, bare, kept in [
            ("For orders over $50, members: shipping is free.",
             "Members: shipping is free.", "For orders over $50, members: shipping is free."),
            ("Today, members: parking is free.",
             "Members: parking is free.", "Today, members: parking is free."),
            ("Until March; members: shipping is free.",
             "Members: shipping is free.", "Until March, members: shipping is free."),
            ("Until March, members: shipping is free; guests: returns are free.",
             "Guests: returns are free.", "Until March, guests: returns are free."),
        ]:
            with self.subTest(policy=policy, answer=bare):
                self.assertEqual(check(policy, bare)["claims"][0]["verdict"], "unsupported")
            with self.subTest(policy=policy, answer=kept):
                result = check(policy, kept)["claims"][0]
                self.assertEqual(result["verdict"], "supported")
                self.assertEqual(result["evidence"], [{"line": 1, "text": policy}])

    def test_colon_after_a_verb_keeps_the_lead_in(self):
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

    def test_relative_clause_after_and_is_not_a_new_claim(self):
        policy = "Refunds are issued for parcels and letters that are damaged."
        shortened = check(policy, "Refunds are issued for parcels.")["claims"][0]
        self.assertEqual(shortened["verdict"], "unsupported")
        self.assertEqual([c["verdict"] for c in check(policy, policy)["claims"]], ["supported"])

    def test_condition_order_does_not_matter(self):
        policy = "For members, today shipping is free."
        for answer, expected in [
            ("Today, for members, shipping is free.", "supported"),
            ("For members, today shipping is not free.", "contradicted"),
            ("Today shipping is free.", "unsupported"),
        ]:
            with self.subTest(answer=answer):
                self.assertEqual(check(policy, answer)["claims"][0]["verdict"], expected)

    def test_multiword_subject_keeps_the_membership_restriction(self):
        for part in [
            "every online order is insured.",
            "each online order ships free.",
            "this premium service is available.",
        ]:
            with self.subTest(part=part):
                policy = f"Members: shipping is free and {part}"
                result = check(policy, part)["claims"][0]
                self.assertEqual(result["verdict"], "unsupported")
                self.assertEqual(result["evidence"], [])
                qualified = check(policy, f"Members: {part}")["claims"][0]
                self.assertEqual(qualified["verdict"], "supported")
                self.assertEqual(qualified["evidence"], [{"line": 1, "text": policy}])

    def test_time_and_membership_both_apply(self):
        policy = "Members: shipping is free and today returns are free."
        for answer, expected in [
            ("Members: shipping is free.", "supported"),
            ("Members: today returns are free.", "supported"),
            ("Members: today returns are not free.", "contradicted"),
            ("Today returns are free.", "unsupported"),
            ("Members: returns are free.", "unsupported"),
            ("Members: tomorrow returns are free.", "unsupported"),
            ("Returns are free.", "unsupported"),
        ]:
            with self.subTest(answer=answer):
                self.assertEqual(check(policy, answer)["claims"][0]["verdict"], expected)

    def test_time_applies_to_later_parts_until_the_audience_changes(self):
        policy = (
            "Members: this month shipping is free and returns are free. "
            "Members: today packing is free; guests: parking is free."
        )
        for answer, expected in [
            ("Members: this month returns are free.", "supported"),
            ("Members: returns are free.", "unsupported"),
            ("This month returns are free.", "unsupported"),
            ("Guests: parking is free.", "supported"),
            ("Guests: today parking is free.", "unsupported"),
        ]:
            with self.subTest(answer=answer):
                self.assertEqual(check(policy, answer)["claims"][0]["verdict"], expected)

    def test_standalone_restriction_is_not_a_required_fact(self):
        text = "Until March; returns are free."
        answer = "Until March returns are free."
        for policy, reply in [(text, answer), (answer, text), (text, text)]:
            with self.subTest(policy=policy, reply=reply):
                report = check("[required] " + policy, reply)
                self.assertEqual([c["verdict"] for c in report["claims"]], ["supported"])
                self.assertEqual(report["claims"][0]["evidence"], [{"line": 1, "text": policy}])
                self.assertEqual(report["missing"], [])
        for reply in ["Until March.", "Returns are free.", ""]:
            report = check("[required] " + text, reply)
            self.assertEqual(report["missing"], [{"line": 1, "text": text}])
            self.assertFalse(any(c["verdict"] == "supported" for c in report["claims"]))

    def test_optional_comma_after_time_does_not_change_coverage(self):
        for text, answer in [
            ("Until March; returns are free.", "Until March, returns are free."),
            ("Until March, returns are free.", "Until March returns are free."),
            ("Members: shipping is free and today, returns are free.",
             "Members: shipping is free. Members: today returns are free."),
            ("Members: shipping is free and today returns are free.",
             "Members: shipping is free. Members: today, returns are free."),
        ]:
            with self.subTest(text=text):
                report = check("[required] " + text, answer)
                self.assertEqual(report["missing"], [])
                self.assertTrue(all(c["verdict"] == "supported" for c in report["claims"]))

    def test_new_time_window_preserves_the_audience(self):
        policy = "Members: today shipping is free and tomorrow parking is free."
        for answer, expected in [
            ("Members: tomorrow parking is free.", "supported"),
            ("Tomorrow parking is free.", "unsupported"),
            ("Members: today parking is free.", "unsupported"),
        ]:
            with self.subTest(answer=answer):
                self.assertEqual(check(policy, answer)["claims"][0]["verdict"], expected)

    def test_calendar_phrase_stops_before_a_multiword_subject(self):
        for when in ["Every Saturday", "This month", "Weekdays", "Next spring", "This May"]:
            with self.subTest(when=when):
                policy = f"{when} the desk opens and parking is free."
                qualified = check(policy, f"{when} parking is free.")["claims"][0]
                self.assertEqual(qualified["verdict"], "supported")
                unqualified = check(policy, "Parking is free.")["claims"][0]
                self.assertEqual(unqualified["verdict"], "unsupported")

    def test_numeric_punctuation_does_not_join_independent_claims(self):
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

    def test_partial_answer_must_keep_the_condition_and_quote_the_source(self):
        for prefix in [
            "For orders over $50,", "Members:", "At participating stores",
            "Until March", "For orders over $1,000,", "After 5:30,",
            "This month", "Every Saturday", "Today",
        ]:
            policy = f"{prefix} shipping is free and returns are free."
            for part in ("shipping is free.", "returns are free."):
                with self.subTest(prefix=prefix, part=part):
                    claim = check(policy, f"{prefix} {part}")["claims"][0]
                    self.assertEqual(claim["verdict"], "supported")
                    self.assertEqual(claim["evidence"], [{"line": 1, "text": policy}])
                    self.assertEqual(check(policy, part)["claims"][0]["verdict"], "unsupported")

    def test_changed_or_unrelated_conditions_do_not_match(self):
        policy = "For orders over $50, shipping is free and returns are free."
        for answer in [
            "For orders over $10, returns are free.",
            "Members: shipping is free.",
            "For orders over $50, delivery is free.",
        ]:
            with self.subTest(answer=answer):
                self.assertEqual(check(policy, answer)["claims"][0]["verdict"], "unsupported")

    def test_mixed_answer_retains_scope_and_source_quotes(self):
        policy = "Members: shipping is free; returns are not free."
        answer = "Members: shipping is free and returns are free."
        claims = check(policy, answer)["claims"]
        self.assertEqual([c["verdict"] for c in claims], ["supported", "contradicted"])
        self.assertEqual(claims[1]["claim"], "returns are free.")
        self.assertEqual(claims[1]["condition"], "Members:")
        self.assertEqual(claims[1]["evidence"], [{"line": 1, "text": policy}])

    def test_scoped_policy_conflicts_need_review(self):
        policy = "Members: shipping is free and returns are free.\nMembers: returns are not free."
        result = check(policy, "Members: returns are free.")["claims"][0]
        self.assertEqual(result["verdict"], "unsupported")
        self.assertEqual({e["line"] for e in result["evidence"]}, {1, 2})

    def test_a_new_condition_replaces_the_previous_one(self):
        policy = "Members: shipping is free; guests: shipping is not free and returns are free."
        for answer, expected in [
            ("Members: shipping is free.", "supported"),
            ("Guests: shipping is free.", "contradicted"),
            ("Guests: returns are free.", "supported"),
            ("Members: returns are free.", "unsupported"),
            ("Returns are free.", "unsupported"),
        ]:
            with self.subTest(answer=answer):
                self.assertEqual(check(policy, answer)["claims"][0]["verdict"], expected)

    def test_required_condition_covers_each_part(self):
        policy = "[required] Members: shipping is free and returns are free."
        first = "Members: shipping is free."
        both = first + " Members: returns are free."
        self.assertEqual(len(check(policy, first)["missing"]), 1)
        self.assertEqual(check(policy, both)["missing"], [])
        self.assertEqual(check(policy, policy.removeprefix("[required] "))["missing"], [])

    def test_only_explicit_requirements_count(self):
        policy = "Parking is free.\n[required] A permit is required."
        self.assertEqual(check(policy, "")["claims"], [])
        self.assertEqual(
            check(policy, "")["missing"], [{"line": 2, "text": "A permit is required."}]
        )
        self.assertEqual(check(policy, "You need a permit.")["missing"], [])

    def test_simultaneous_time_limits_cannot_overwrite_one_another(self):
        for policy, kept, shortened in [
            ("During July, before 5 pm, parking is free.",
             "Before 5 pm, during July, parking is free.", "Before 5 pm, parking is free."),
            ("This month, every Saturday shipping is free.",
             "Every Saturday, this month shipping is free.", "Every Saturday shipping is free."),
            ("Until March, members: today shipping is free; guests: parking is free.",
             "Members: today, until March, shipping is free.", "Members: today shipping is free."),
            ("This month shipping is free and every Saturday returns are free.",
             "This month, every Saturday returns are free.", "Every Saturday returns are free."),
        ]:
            with self.subTest(policy=policy):
                self.assertEqual(check(policy, kept)["claims"][0]["verdict"], "supported")
                self.assertEqual(check(policy, shortened)["claims"][0]["verdict"], "unsupported")

    def test_conditional_benefits_keep_their_trigger(self):
        for prefix in ["If a parcel is damaged,", "When a parcel is lost,", "Unless it is late,"]:
            for join in ["; ", " and "]:
                with self.subTest(prefix=prefix, join=join):
                    text = prefix + " a refund is issued" + join + "returns are free."
                    bare = check(text, "Returns are free.")["claims"][0]
                    self.assertEqual(bare["verdict"], "unsupported")
                    self.assertEqual(bare["evidence"], [])
                    kept = check(text, prefix + " returns are free.")["claims"][0]
                    self.assertEqual(kept["verdict"], "supported")
                    self.assertEqual(kept["evidence"][0]["text"], text)

    def test_month_after_preposition_and_dotted_abbreviations(self):
        for prefix in ["Until May", "In May,", "During May,", "Before 5 p.m.",
                       "For customers in the U.S."]:
            with self.subTest(prefix=prefix):
                policy = f"{prefix} shipping is free and parking is free."
                for benefit in ["shipping is free.", "parking is free."]:
                    self.assertEqual(check(policy, benefit)["claims"][0]["verdict"], "unsupported")
                    result = check(policy, f"{prefix} {benefit}")["claims"]
                    self.assertEqual([c["verdict"] for c in result], ["supported"])
                    self.assertEqual(result[0]["evidence"][0]["text"], policy)
        hours = "Support is open from 9 a.m. to 5 p.m."
        self.assertEqual(len(check(hours, hours + " Shipping is free.")["claims"]), 2)
        self.assertEqual(check(hours, "Support is open from 9 a.m.")["claims"][0]["verdict"],
                         "unsupported")

    def test_denials_and_shared_qualifiers_do_not_become_promises(self):
        for text in [
            "We cannot promise that shipping is free and returns are free.",
            "It is not true that shipping is free and returns are free.",
            "We can't guarantee shipping is free and returns are free.",
            "Returns are free and shipping is free for members.",
        ]:
            with self.subTest(text=text):
                self.assertEqual(check(text, "Returns are free.")["claims"][0]["verdict"],
                                 "unsupported")
                self.assertEqual(check(text, text)["claims"][0]["verdict"], "supported")

    def test_an_independent_followup_promise_keeps_the_first_verdict(self):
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

    def test_fixed_numbers_and_possible_amounts(self):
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

    def test_bom_bullets_and_unicode_keep_the_source_quote(self):
        text = "The café is open."
        for marker in ["\ufeff[required] ", "- [required] ", "1. [required] ", "[required] • "]:
            with self.subTest(marker=marker):
                policy = marker + text
                quote = {"line": 1, "text": text}
                self.assertEqual(check(policy, "")["missing"], [quote])
                report = check(policy, "\ufeffThe cafe\u0301 is open.")
                self.assertEqual(report["missing"], [])
                self.assertEqual(report["claims"][0]["evidence"], [quote])

    def test_separate_heading_scopes_bullets_and_is_quoted(self):
        policy = "Members:\n- [required] Shipping is free.\n- Returns are free."
        quote = {
            "line": 2, "text": "Shipping is free.",
            "heading": {"line": 1, "text": "Members:"},
        }
        bare = check(policy, "Shipping is free. Returns are free.")
        self.assertEqual([c["verdict"] for c in bare["claims"]], ["unsupported", "unsupported"])
        self.assertEqual(bare["missing"], [quote])
        for answer in ["Members: shipping is free.", "Members:\nShipping is free."]:
            with self.subTest(answer=answer):
                report = check(policy, answer)
                self.assertEqual(len(report["claims"]), 1)
                self.assertEqual(report["claims"][0]["verdict"], "supported")
                self.assertEqual(report["claims"][0]["evidence"], [quote])
                self.assertEqual(report["missing"], [])

    def test_heading_changes_and_blank_lines_end_the_scope(self):
        policy = "Members:\nParking is free.\nGuests:\nParking is not free.\n\nWi-Fi is free."
        answer = "Members: parking is free. Guests: parking is free. Wi-Fi is free."
        claims = check(policy, answer)["claims"]
        self.assertEqual([c["verdict"] for c in claims], ["supported", "contradicted", "supported"])
        self.assertEqual(claims[1]["evidence"][0]["heading"]["line"], 3)
        self.assertNotIn("heading", claims[2]["evidence"][0])

    def test_an_inline_label_ends_a_required_heading(self):
        policy = "[required] Members:\nShipping is free. Guests: returns are free."
        report = check(policy, "Members: shipping is free.")
        self.assertEqual(report["missing"], [])
        guest = check(policy, "Guests: returns are free.")["claims"][0]
        self.assertEqual(guest["verdict"], "supported")
        self.assertEqual(guest["evidence"], [{"line": 2, "text": "Guests: returns are free."}])
        wrong = check(policy, "Members: returns are free.")["claims"][0]
        self.assertEqual(wrong["verdict"], "unsupported")

    def test_abbreviation_does_not_drop_an_uppercase_qualifier(self):
        for shortened, qualifier in [
            ("The desk closes at 5 p.m.", "PST."),
            ("The desk closes at 5 p.m.", "Monday through Friday."),
            ("Offer valid in the U.S.", "Virgin Islands."),
        ]:
            full = f"{shortened} {qualifier}"
            for policy in [
                full, full[:-1] + " and shipping is free.", full[:-1] + "; parking is free."
            ]:
                with self.subTest(policy=policy):
                    result = check(policy, shortened)["claims"][0]
                    self.assertEqual(result["verdict"], "unsupported")
                    exact = check(policy, full)["claims"]
                    self.assertEqual([c["verdict"] for c in exact], ["supported"])
                    quote = full if policy == full else full[:-1]
                    self.assertEqual(exact[0]["evidence"][0]["text"], quote)

    def test_case_sensitive_values_preserve_case(self):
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

    def test_cli_reports_bad_input_without_a_traceback(self):
        with tempfile.TemporaryDirectory() as folder:
            invalid = Path(folder) / "invalid.txt"
            invalid.write_bytes(b"\xff\xfe")
            for args in [["policy"], ["--files"], ["--files", "absent", "absent"],
                         ["--files", str(invalid), str(invalid)]]:
                with self.subTest(args=args):
                    result = subprocess.run(
                        [sys.executable, ROOT / "checker.py", *args],
                        cwd=folder, capture_output=True,
                    )
                    self.assertEqual(result.returncode, 2)
                    self.assertIn(b"error:", result.stderr)
                    self.assertNotIn(b"Traceback", result.stderr)

    def test_unicode_output_with_legacy_redirected_encoding(self):
        text = "The fee is ₹10."
        out = subprocess.check_output(
            [sys.executable, ROOT / "checker.py", text, text],
            env={**os.environ, "PYTHONIOENCODING": "cp1252"},
        )
        self.assertIn(f"[supported] {text}", out.decode("utf-8"))

    def test_cli_reads_utf8_files_and_writes_json(self):
        with tempfile.TemporaryDirectory() as folder:
            reference = Path(folder) / "policy.txt"
            answer = Path(folder) / "answer.txt"
            reference.write_text("The fee is £8.", encoding="utf-8-sig")
            answer.write_text("The fee is £9.", encoding="utf-8")
            output = subprocess.check_output(
                [sys.executable, ROOT / "checker.py", "--files", reference, answer, "--json"],
                cwd=folder, text=True,
            )
            self.assertEqual(json.loads(output)["claims"][0]["verdict"], "contradicted")


class ScopeMatrixTests(unittest.TestCase):
    """Vary one restriction at a time and verify both verdict and evidence."""

    def test_audience_time_and_condition_combinations(self):
        audiences = ["Members:", "Guests:", "Plan B:"]
        times = [
            "today", "this month", "every Saturday", "until March", "weekdays", "as of June",
            "This May", "This May,", "Each April", "this winter", "next holiday season",
        ]
        limits = [
            "Members:", "For members,", "For orders over $50,",
            "Members who are verified:", "During March,",
        ]
        conditions = [
            "where a parcel is damaged,", "where a parcel is damaged and the seal is broken,",
            "because the store is closed,", "as soon as the parcel is scanned,",
            "where a parcel is not damaged,",
        ]
        for groups, restrictions in [(audiences, times), (limits, conditions)]:
            for group, extra, join in product(groups, restrictions, [" and ", "; "]):
                policy = f"{group} shipping is free{join}{extra} returns are free."
                cases = [
                    (f"{group} shipping is free.", "supported"),
                    (f"{group} {extra} returns are free.", "supported"),
                    (f"{extra} returns are free.", "unsupported"),
                    (f"{group} returns are free.", "unsupported"),
                    ("Returns are free.", "unsupported"),
                    (f"{group} {extra} returns are not free.", "contradicted"),
                ]
                for answer, expected in cases:
                    with self.subTest(policy=policy, answer=answer):
                        claims = check(policy, answer)["claims"]
                        self.assertEqual([c["verdict"] for c in claims], [expected])
                        evidence = [] if expected == "unsupported" else [{"line": 1, "text": policy}]
                        self.assertEqual(claims[0]["evidence"], evidence)


if __name__ == "__main__":
    unittest.main()
