"""Normalize wording and attach inherited restrictions to each clause."""

import re
import unicodedata
from collections.abc import Iterator

from .models import Clause, Passage, Rule
from .parsing import clauses, split_prefixes

DAY_SHIFT = re.compile(r"(?:today|tomorrow|yesterday)", re.I)
GROUPED_NUMBER = re.compile(r"(?<![\w.,])\d{1,3}(?:,\d{3})+(?!\w|,\d)")
LITERAL = re.compile(
    r"\bcase[- ]sensitive\b|https?://|"
    r"\b(?:code|passcode|sku|id|pin)\s+(?:is\s+)?(?=[\w-]*(?-i:[A-Z0-9]))",
    re.I,
)


def normalize(text: str) -> str:
    """Keep word order, quantities, units, conditions and negation significant."""
    text = unicodedata.normalize("NFC", text)
    # Case folding or rewriting a URL path or a redemption code can silently
    # approve a different value. Require exact wording in these short clauses.
    if LITERAL.search(text):
        return " ".join(text.split())
    text = " ".join(text.casefold().replace("’", "'").split()).rstrip(".!")
    text = re.sub(r"\b(?:can't|cannot)\b", "can not", text)
    text = re.sub(r"\bwon't\b", "will not", text)
    text = re.sub(r"\b(is|are|do|does)n't\b", r"\1 not", text)
    text = re.sub(r"^customers (?=can |may |must )", "you ", text)
    text = re.sub(r"\bpick up\b", "collect", text)
    text = re.sub(r"\bworking (days?)\b", r"business \1", text)
    text = re.sub(r"\bpermitted\b", "allowed", text)
    text = re.sub(r"^you need ((?:a|an) [\w -]+)$", r"\1 is required", text)
    text = GROUPED_NUMBER.sub(lambda m: m[0].replace(",", ""), text)
    text = re.sub(r"([$£€₹])\s+(?=\d)", r"\1", text)
    # Strip trailing fractional zeros only on prices, never on IDs or version numbers.
    return re.sub(r"(?<=[$£€₹])\d+\.\d+\b", lambda m: m[0].rstrip("0").rstrip("."), text)


def qualify(passage: Passage) -> Iterator[Clause]:
    """Resolve each clause in reading order, retaining its original words.

    Opening restrictions survive a change of audience. Later restrictions
    belong to the current group until a new label starts another one.
    """
    active = {"label": passage.heading["text"]} if passage.heading else {}
    opening: dict[str, str] | None = None
    parts = clauses(passage.text)
    for index, part in enumerate(parts):
        inherited = active.copy()
        prefixes, body = split_prefixes(part)
        stated: dict[str, str] = {}
        for prefix in prefixes:
            if prefix.endswith(":"):
                # "Guests:" starts a new group and drops the previous group's
                # conditions. In "Until March, members: shipping is free", the
                # opening condition and anything earlier in this clause still apply.
                if opening is None:
                    opening = active.copy()
                active = {**opening, **stated}
                inherited = {key: value for key, value in opening.items() if key not in stated}
                kind = "label"
            else:
                # A day can change between clauses ("today ... but tomorrow ...").
                # Other limits accumulate, including a month plus a time of day.
                kind = normalize(prefix.removesuffix(","))
                if DAY_SHIFT.fullmatch(kind):
                    previous_days = [
                        key
                        for key in inherited
                        if DAY_SHIFT.fullmatch(key) and key not in (opening or {})
                    ]
                    for day in previous_days:
                        active.pop(day)
                        inherited.pop(day)
            active[kind] = prefix
            stated[kind] = prefix
            inherited.pop(kind, None)  # Already present in the original clause.

        # In "Until March; returns are free", only the second part states a fact.
        if not body and index + 1 < len(parts):
            continue
        # All conditions must hold, so their order does not matter.
        conditions = tuple(
            sorted(normalize(value.removesuffix(",")) for value in active.values())
        )
        rule = Rule(conditions, normalize(body))
        yield Clause(text=part, inherited=" ".join(inherited.values()), rule=rule)
