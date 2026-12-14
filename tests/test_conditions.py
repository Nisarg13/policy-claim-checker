"""Restrictions inherited by a claim from the surrounding policy."""

import unittest
from itertools import product

from policy_checker import check


class ConditionTests(unittest.TestCase):
    """Keep each restriction attached to the outcome it governs."""

    def test_lead_in_applies_to_every_clause(self) -> None:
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

    def test_lead_in_clause_with_a_verb_keeps_its_restriction(self) -> None:
        for lead_in, first, second in [
            ("Where a parcel is damaged,", "a refund is issued", "return shipping is free."),
            ("As soon as the parcel is scanned,", "the code is sent", "pickup is free."),
            (
                "Because the depot is closed,",
                "collection is not available",
                "refunds are issued.",
            ),
            ("Members who are verified:", "shipping is free", "returns are free."),
            ("Orders that are over $50:", "shipping is free", "returns are free."),
        ]:
            policy = f"{lead_in} {first} and {second}"
            with self.subTest(policy=policy):
                bare = check(policy, second.capitalize())["claims"][0]
                self.assertEqual(bare["verdict"], "unsupported")
                kept = check(policy, f"{lead_in} {second}")["claims"][0]
                self.assertEqual(kept["verdict"], "supported")

    def test_added_condition_keeps_the_original_restriction(self) -> None:
        for limit in ["For members,", "For orders over $50,"]:
            policy = (
                f"{limit} shipping is free and where a parcel is damaged, returns are free."
            )
            for answer, expected in [
                ("Where a parcel is damaged, returns are free.", "unsupported"),
                (f"{limit} returns are free.", "unsupported"),
                (f"{limit} where a parcel is damaged, returns are free.", "supported"),
            ]:
                with self.subTest(policy=policy, answer=answer):
                    self.assertEqual(check(policy, answer)["claims"][0]["verdict"], expected)

    def test_long_condition_after_a_join_keeps_both_requirements(self) -> None:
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

    def test_negating_a_condition_changes_which_rule_applies(self) -> None:
        policy = "Where a parcel is damaged, a refund is issued and returns are free."
        other = "Where a parcel is not damaged, returns are free."
        self.assertEqual(check(policy, other)["claims"][0]["verdict"], "unsupported")
        opposite = "Where a parcel is damaged, returns are not free."
        self.assertEqual(check(policy, opposite)["claims"][0]["verdict"], "contradicted")
        both = policy + "\n" + other
        self.assertEqual(check(both, other)["claims"][0]["verdict"], "supported")
        opposite_other = "Where a parcel is not damaged, returns are not free."
        self.assertEqual(check(other, opposite_other)["claims"][0]["verdict"], "contradicted")

    def test_compound_condition_stays_attached_to_each_benefit(self) -> None:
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

    def test_label_keeps_conditions_that_come_before_it(self) -> None:
        for policy, bare, kept in [
            (
                "For orders over $50, members: shipping is free.",
                "Members: shipping is free.",
                "For orders over $50, members: shipping is free.",
            ),
            (
                "Today, members: parking is free.",
                "Members: parking is free.",
                "Today, members: parking is free.",
            ),
            (
                "Until March; members: shipping is free.",
                "Members: shipping is free.",
                "Until March, members: shipping is free.",
            ),
            (
                "Until March, members: shipping is free; guests: returns are free.",
                "Guests: returns are free.",
                "Until March, guests: returns are free.",
            ),
        ]:
            with self.subTest(policy=policy, answer=bare):
                self.assertEqual(check(policy, bare)["claims"][0]["verdict"], "unsupported")
            with self.subTest(policy=policy, answer=kept):
                result = check(policy, kept)["claims"][0]
                self.assertEqual(result["verdict"], "supported")
                self.assertEqual(result["evidence"], [{"line": 1, "text": policy}])

    def test_condition_order_does_not_matter(self) -> None:
        policy = "For members, today shipping is free."
        for answer, expected in [
            ("Today, for members, shipping is free.", "supported"),
            ("For members, today shipping is not free.", "contradicted"),
            ("Today shipping is free.", "unsupported"),
        ]:
            with self.subTest(answer=answer):
                self.assertEqual(check(policy, answer)["claims"][0]["verdict"], expected)

    def test_multiword_subject_keeps_the_membership_restriction(self) -> None:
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

    def test_partial_answer_must_keep_the_condition_and_quote_the_source(self) -> None:
        for prefix in [
            "For orders over $50,",
            "Members:",
            "At participating stores",
            "Until March",
            "For orders over $1,000,",
            "After 5:30,",
            "This month",
            "Every Saturday",
            "Today",
        ]:
            policy = f"{prefix} shipping is free and returns are free."
            for part in ("shipping is free.", "returns are free."):
                with self.subTest(prefix=prefix, part=part):
                    claim = check(policy, f"{prefix} {part}")["claims"][0]
                    self.assertEqual(claim["verdict"], "supported")
                    self.assertEqual(claim["evidence"], [{"line": 1, "text": policy}])
                    self.assertEqual(check(policy, part)["claims"][0]["verdict"], "unsupported")

    def test_changed_or_unrelated_conditions_do_not_match(self) -> None:
        policy = "For orders over $50, shipping is free and returns are free."
        for answer in [
            "For orders over $10, returns are free.",
            "Members: shipping is free.",
            "For orders over $50, delivery is free.",
        ]:
            with self.subTest(answer=answer):
                self.assertEqual(check(policy, answer)["claims"][0]["verdict"], "unsupported")

    def test_mixed_answer_retains_scope_and_source_quotes(self) -> None:
        policy = "Members: shipping is free; returns are not free."
        answer = "Members: shipping is free and returns are free."
        claims = check(policy, answer)["claims"]
        self.assertEqual([c["verdict"] for c in claims], ["supported", "contradicted"])
        self.assertEqual(claims[1]["claim"], "returns are free.")
        self.assertEqual(claims[1]["condition"], "Members:")
        self.assertEqual(claims[1]["evidence"], [{"line": 1, "text": policy}])

    def test_scoped_policy_conflicts_need_review(self) -> None:
        policy = (
            "Members: shipping is free and returns are free.\nMembers: returns are not free."
        )
        result = check(policy, "Members: returns are free.")["claims"][0]
        self.assertEqual(result["verdict"], "unsupported")
        self.assertEqual({e["line"] for e in result["evidence"]}, {1, 2})

    def test_a_new_condition_replaces_the_previous_one(self) -> None:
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

    def test_conditional_benefits_keep_their_trigger(self) -> None:
        for prefix in [
            "If a parcel is damaged,",
            "When a parcel is lost,",
            "Unless it is late,",
        ]:
            for join in ["; ", " and "]:
                with self.subTest(prefix=prefix, join=join):
                    text = prefix + " a refund is issued" + join + "returns are free."
                    bare = check(text, "Returns are free.")["claims"][0]
                    self.assertEqual(bare["verdict"], "unsupported")
                    self.assertEqual(bare["evidence"], [])
                    kept = check(text, prefix + " returns are free.")["claims"][0]
                    self.assertEqual(kept["verdict"], "supported")
                    self.assertEqual(kept["evidence"][0]["text"], text)


class TimeLimitTests(unittest.TestCase):
    """Distinguish cumulative limits from a change of day."""

    def test_month_of_may_with_and_without_a_comma(self) -> None:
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

    def test_time_and_membership_both_apply(self) -> None:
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

    def test_time_applies_to_later_parts_until_the_audience_changes(self) -> None:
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

    def test_optional_comma_after_time_does_not_change_coverage(self) -> None:
        for text, answer in [
            ("Until March; returns are free.", "Until March, returns are free."),
            ("Until March, returns are free.", "Until March returns are free."),
            (
                "Members: shipping is free and today, returns are free.",
                "Members: shipping is free. Members: today returns are free.",
            ),
            (
                "Members: shipping is free and today returns are free.",
                "Members: shipping is free. Members: today, returns are free.",
            ),
        ]:
            with self.subTest(text=text):
                report = check("[required] " + text, answer)
                self.assertEqual(report["missing"], [])
                self.assertTrue(all(c["verdict"] == "supported" for c in report["claims"]))

    def test_new_time_window_preserves_the_audience(self) -> None:
        policy = "Members: today shipping is free and tomorrow parking is free."
        for answer, expected in [
            ("Members: tomorrow parking is free.", "supported"),
            ("Tomorrow parking is free.", "unsupported"),
            ("Members: today parking is free.", "unsupported"),
        ]:
            with self.subTest(answer=answer):
                self.assertEqual(check(policy, answer)["claims"][0]["verdict"], expected)

    def test_calendar_phrase_stops_before_a_multiword_subject(self) -> None:
        for when in ["Every Saturday", "This month", "Weekdays", "Next spring", "This May"]:
            with self.subTest(when=when):
                policy = f"{when} the desk opens and parking is free."
                qualified = check(policy, f"{when} parking is free.")["claims"][0]
                self.assertEqual(qualified["verdict"], "supported")
                unqualified = check(policy, "Parking is free.")["claims"][0]
                self.assertEqual(unqualified["verdict"], "unsupported")

    def test_simultaneous_time_limits_cannot_overwrite_one_another(self) -> None:
        for policy, kept, shortened in [
            (
                "During July, before 5 pm, parking is free.",
                "Before 5 pm, during July, parking is free.",
                "Before 5 pm, parking is free.",
            ),
            (
                "This month, every Saturday shipping is free.",
                "Every Saturday, this month shipping is free.",
                "Every Saturday shipping is free.",
            ),
            (
                "Until March, members: today shipping is free; guests: parking is free.",
                "Members: today, until March, shipping is free.",
                "Members: today shipping is free.",
            ),
            (
                "This month shipping is free and every Saturday returns are free.",
                "This month, every Saturday returns are free.",
                "Every Saturday returns are free.",
            ),
        ]:
            with self.subTest(policy=policy):
                self.assertEqual(check(policy, kept)["claims"][0]["verdict"], "supported")
                self.assertEqual(
                    check(policy, shortened)["claims"][0]["verdict"], "unsupported"
                )


class ScopeMatrixTests(unittest.TestCase):
    """Vary one restriction at a time and verify both verdict and evidence."""

    def test_audience_time_and_condition_combinations(self) -> None:
        audiences = ["Members:", "Guests:", "Plan B:"]
        times = [
            "today",
            "this month",
            "every Saturday",
            "until March",
            "weekdays",
            "as of June",
            "This May",
            "This May,",
            "Each April",
            "this winter",
            "next holiday season",
        ]
        limits = [
            "Members:",
            "For members,",
            "For orders over $50,",
            "Members who are verified:",
            "During March,",
        ]
        conditions = [
            "where a parcel is damaged,",
            "where a parcel is damaged and the seal is broken,",
            "because the store is closed,",
            "as soon as the parcel is scanned,",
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
                        evidence = (
                            [] if expected == "unsupported" else [{"line": 1, "text": policy}]
                        )
                        self.assertEqual(claims[0]["evidence"], evidence)
