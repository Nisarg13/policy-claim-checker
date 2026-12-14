"""Required facts, document headings and source locations."""

import unittest

from policy_checker import check


class RequiredFactTests(unittest.TestCase):
    """Only a supported mention covers a required policy fact."""

    def test_standalone_restriction_is_not_a_required_fact(self) -> None:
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

    def test_required_condition_covers_each_part(self) -> None:
        policy = "[required] Members: shipping is free and returns are free."
        first = "Members: shipping is free."
        both = first + " Members: returns are free."
        self.assertEqual(len(check(policy, first)["missing"]), 1)
        self.assertEqual(check(policy, both)["missing"], [])
        self.assertEqual(check(policy, policy.removeprefix("[required] "))["missing"], [])

    def test_only_explicit_requirements_count(self) -> None:
        policy = "Parking is free.\n[required] A permit is required."
        self.assertEqual(check(policy, "")["claims"], [])
        self.assertEqual(
            check(policy, "")["missing"], [{"line": 2, "text": "A permit is required."}]
        )
        self.assertEqual(check(policy, "You need a permit.")["missing"], [])

    def test_bom_bullets_and_unicode_keep_the_source_quote(self) -> None:
        text = "The café is open."
        for marker in ["\ufeff[required] ", "- [required] ", "1. [required] ", "[required] • "]:
            with self.subTest(marker=marker):
                policy = marker + text
                quote = {"line": 1, "text": text}
                self.assertEqual(check(policy, "")["missing"], [quote])
                report = check(policy, "\ufeffThe cafe\u0301 is open.")
                self.assertEqual(report["missing"], [])
                self.assertEqual(report["claims"][0]["evidence"], [quote])

    def test_separate_heading_scopes_bullets_and_is_quoted(self) -> None:
        policy = "Members:\n- [required] Shipping is free.\n- Returns are free."
        quote = {
            "line": 2,
            "text": "Shipping is free.",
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

    def test_heading_changes_and_blank_lines_end_the_scope(self) -> None:
        policy = "Members:\nParking is free.\nGuests:\nParking is not free.\n\nWi-Fi is free."
        answer = "Members: parking is free. Guests: parking is free. Wi-Fi is free."
        claims = check(policy, answer)["claims"]
        self.assertEqual(
            [c["verdict"] for c in claims], ["supported", "contradicted", "supported"]
        )
        self.assertEqual(claims[1]["evidence"][0]["heading"]["line"], 3)
        self.assertNotIn("heading", claims[2]["evidence"][0])

    def test_an_inline_label_ends_a_required_heading(self) -> None:
        policy = "[required] Members:\nShipping is free. Guests: returns are free."
        report = check(policy, "Members: shipping is free.")
        self.assertEqual(report["missing"], [])
        guest = check(policy, "Guests: returns are free.")["claims"][0]
        self.assertEqual(guest["verdict"], "supported")
        self.assertEqual(guest["evidence"], [{"line": 2, "text": "Guests: returns are free."}])
        wrong = check(policy, "Members: returns are free.")["claims"][0]
        self.assertEqual(wrong["verdict"], "unsupported")
