"""Recognize only contradictions that can be explained by a specific rule."""

import re
from dataclasses import dataclass
from decimal import Decimal

from .models import Rule
from .parsing import CONDITION

NEGATION = re.compile(r"\b(is|are|can|will|does) not\b")
# Restrict number comparisons to a single fixed amount or duration.
NON_FIXED = re.compile(
    r"\b(?:can|could|may|might|should|not|never|no|typically|normally|usually|"
    r"often|sometimes|generally|possibly|estimated|average)\b"
)
VALUE = re.compile(
    r"(?P<label>[^\d]+? (?:fee is|costs?|window is|period is|limit is|takes?|lasts?) )"
    r"(?P<currency>[$£€₹]?)(?P<number>\d+(?:\.\d+)?)"
    r"(?P<unit> (?:hours?|minutes?|(?:business )?days?|weeks?|months?|points?|%|per day)|%)?"
)


@dataclass(frozen=True)
class FixedValue:
    """One definite amount tied to its subject, currency and unit of measure."""

    label: str
    currency: str
    unit: str
    amount: Decimal

    def contradicts(self, other: "FixedValue") -> bool:
        """Compare magnitudes only when both statements measure the same thing."""
        return (
            self.label == other.label
            and self.currency == other.currency
            and self.unit == other.unit
            and self.amount != other.amount
        )


def fixed_value(text: str) -> FixedValue | None:
    """Extract one definite amount, ignoring estimates and possible outcomes."""
    match = VALUE.fullmatch(text)
    if not match or NON_FIXED.search(match["label"]):
        return None
    unit = (match["unit"] or "").strip().removesuffix("s")
    return FixedValue(match["label"], match["currency"], unit, Decimal(match["number"]))


def _opposite(negative: str, positive: str) -> bool:
    """Test whether removing one explicit negation leaves the other statement."""
    return (
        NEGATION.sub(r"\1", negative, count=1) == positive
        or re.sub(r"\bdo not ", "", negative, count=1) == positive
    )


def conflict(claim: Rule, policy: Rule) -> str | None:
    """Recognize narrow contradictions. A vocabulary difference proves nothing."""
    if claim.conditions != policy.conditions:
        return None
    actual, expected = claim.outcome, policy.outcome
    # A negation embedded in a condition may change eligibility, not the benefit.
    if actual == expected or CONDITION.search(actual) or CONDITION.search(expected):
        return None
    if _opposite(actual, expected) or _opposite(expected, actual):
        return "The policy states the opposite."

    stated, required = fixed_value(actual), fixed_value(expected)
    if stated and required and stated.contradicts(required):
        return f"The policy specifies {required.amount} instead of {stated.amount}."
    return None
