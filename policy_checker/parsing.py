"""Find claim boundaries without stripping the conditions or the original quote."""

import re
from collections.abc import Iterator

from .models import Passage, SourceLine

# Split independent clauses, but keep noun lists and conditional rules together.
VERB = (
    r"(?:is|are|can|cannot|(?-i:may|MAY)|must|will|do|does|needs?|costs?|takes?|offers?|ships?|"
    r"includes?|requires?|accepts?|opens?|closes?|sends?|provides?|lasts?|"
    r"pays?|guarantees?|promises?|delivers?|receives?|"
    r"isn't|aren't|can't|won't)"
)
PREDICATE = re.compile(rf"\b{VERB}\b", re.I)
JOIN = re.compile(r",?\s+(?:and|but)\s+", re.I)
CONDITION = re.compile(r"\b(?:if|unless|when|except|provided that|only|either|or)\b", re.I)
# Splitting reported speech or a shared trailing restriction can turn a
# disclaimer or members-only offer into an unconditional promise.
REPORTED = re.compile(r"\b(?:that|whether|promise|guarantee|confirm|assume)\b", re.I)
TRAILING_LIMIT = re.compile(r"\bfor (?:members|subscribers|guests|orders|purchases)\b", re.I)
# "Every Saturday" limits a rule. "Every online order" is its subject.
DAY = r"(?:mon|tues|wednes|thurs|fri|satur|sun)day"
# Only a capitalized "May" is a month. "This may change" is not a time limit.
MONTH = (
    r"(?:january|february|march|april|(?-i:May)|june|july|august|september|"
    r"october|november|december)"
)
CALENDAR = re.compile(
    rf"^(?:today|tomorrow|yesterday|tonight|(?:{DAY}|weekday|weekend)s?|"
    rf"(?:each|every|next|this)\s+(?:{DAY}|{MONTH}|weekday|weekend|day|week|month|"
    r"quarter|year|morning|afternoon|evening|night|holiday season|holidays?|season|"
    r"spring|summer|autumn|fall|winter))\b(?!-)",
    re.I,
)
TIME_LEAD = re.compile(
    r"^(?:after|as of|before|beginning|during|effective|since|starting|until|while)\b",
    re.I,
)
LEAD_IN = re.compile(
    r"^(?:at|between|by|for|from|in|on|once|outside|over|through|throughout|"
    r"under|upon|with|within|without)\b",
    re.I,
)
# A clause such as "Where a parcel is damaged," limits everything after its comma.
SUBORDINATE = re.compile(
    r"^(?:after|although|as long as|as soon as|because|before|for|given that|in case|"
    r"if|when|unless|provided|only if|only when|now that|once|since|so long as|"
    r"though|until|where|wherever|whenever|while)\b",
    re.I,
)
# "Members who are verified" and "letters that are damaged" describe a noun.
RELATIVE = re.compile(r"\b(?:who|whose|that|which)\b", re.I)
# A comma or colon between digits belongs to a value such as 1,000 or 5:30.
PREFIX_END = re.compile(r"(?!://)(?:(?<!\d)[,:]|[,:](?!\d))")
REQUIRED = "[required]"
BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")
INITIALISM = re.compile(r"\b(?:[a-z]\.){2,}$", re.I)


def shared_prefix(text: str) -> str:
    """Find the restriction that must accompany each coordinated clause."""
    boundary = PREFIX_END.search(text)
    if boundary:
        intro = text[: boundary.start()].strip()
        verb = PREDICATE.search(intro)
        if boundary.group() == ":":
            # "Members who are verified:" is a label. "Benefits include:" starts a
            # list, but a lead-in before it, as in "During the sale the rules are:",
            # is still found below.
            if not verb or RELATIVE.search(intro, 0, verb.start()):
                return text[: boundary.end()]
        # Recognize "This May," before lowercasing turns the month into the verb.
        elif not verb or CALENDAR.fullmatch(intro) or SUBORDINATE.match(text):
            return text[: boundary.end()]
    if when := CALENDAR.match(text):
        return when.group()
    if LEAD_IN.match(text) or TIME_LEAD.match(text):
        # In "At participating stores shipping is free", the word immediately
        # before the verb is the simple subject. Keep everything before it.
        verb = PREDICATE.search(text)
        if not verb:
            # "Until March; returns are free." The whole fragment is the restriction.
            return text
        return text[: verb.start()].rsplit(maxsplit=1)[0]
    return ""


def split_prefixes(text: str) -> tuple[list[str], str]:
    """Separate all leading restrictions from the outcome they qualify."""
    prefixes = []
    while prefix := shared_prefix(text):
        prefixes.append(prefix)
        text = text[len(prefix) :].lstrip()
    return prefixes, text


def _has_new_subject(text: str) -> bool:
    """Require a subject and its own verb after a conjunction.

    In "parcels and letters that are damaged" the verb describes the letters.
    Starting a new claim there would split a single noun phrase.
    """
    verb = PREDICATE.search(text)
    if not verb or verb.start() == 0:
        return False
    return not (JOIN.search(text, 0, verb.start()) or RELATIVE.search(text, 0, verb.start()))


def clauses(sentence: str) -> list[str]:
    """Split independent predicates, leaving noun lists and complex conditions intact."""
    parts = []
    for fragment in sentence.split(";"):
        fragment = fragment.strip()
        if not re.search(r"\w", fragment):
            continue
        start = 0
        _, body = split_prefixes(fragment)
        body_start = len(fragment) - len(body)
        for join in JOIN.finditer(fragment):
            # Split only after the outcome, never inside its conditions.
            if not PREDICATE.search(fragment, body_start, join.start()):
                continue
            left = fragment[body_start : join.start()]
            if CONDITION.search(left) or REPORTED.search(left):
                continue
            _, right = split_prefixes(fragment[join.end() :])
            if "and" in join.group().lower() and (
                CONDITION.search(right) or TRAILING_LIMIT.search(right)
            ):
                continue
            if not _has_new_subject(right):
                continue
            parts.append(fragment[start : join.start()])
            start = join.end()
            body_start = len(fragment) - len(right)
        parts.append(fragment[start:])
    return parts


def sentences(line: str) -> Iterator[str]:
    """Preserve dotted abbreviations in running text, including times and places."""
    start = 0
    for gap in SENTENCE_BREAK.finditer(line):
        if INITIALISM.search(line, start, gap.start()):
            # "5 p.m. PST" continues the time. "5 p.m. Returns are free."
            # starts a new sentence with a predicate of its own.
            next_gap = SENTENCE_BREAK.search(line, gap.end())
            end = next_gap.start() if next_gap else len(line)
            # In "PST and shipping is free", the verb belongs to the next
            # clause. It cannot turn "PST" into the start of a sentence.
            following = line[gap.end() : end].partition(";")[0]
            verb = PREDICATE.search(following)
            if (
                not following[:1].isupper()
                or not verb
                or JOIN.search(following, 0, verb.start())
            ):
                continue
        yield line[start : gap.start()]
        start = gap.end()
    yield line[start:]


def statements(line: str) -> Iterator[str]:
    """Yield portions of the original line so a reviewer can find each quote."""
    # A numbered item can itself contain a bulleted statement.
    for part in sentences(BULLET.sub("", line)):
        sentence = part.strip()
        parts = clauses(sentence)
        # Keep the original sentence as evidence when a later clause borrows
        # a restriction. Citing the fragment alone would hide who qualifies.
        if any(shared_prefix(part) for part in parts[:-1]):
            yield sentence
        else:
            yield from parts


def passages(document: str, *, policy: bool = False) -> Iterator[Passage]:
    """Keep a heading with its facts until a new label or a blank line."""
    heading: SourceLine | None = None
    group_required = False
    for number, raw in enumerate(document.lstrip("\ufeff").splitlines(), 1):
        if not raw.strip():
            heading, group_required = None, False
            continue
        # Accept both "- [required] ..." and "[required] - ..." in a policy.
        # An answer can never declare its own facts required.
        line = BULLET.sub("", raw).strip()
        required = policy and line.startswith(REQUIRED)
        if required:
            line = BULLET.sub("", line.removeprefix(REQUIRED).strip())
        for text in statements(line):
            label = shared_prefix(text)
            if label.endswith(":") and label == text:
                heading = SourceLine(line=number, text=text)
                group_required = required
                continue
            if label.endswith(":"):
                heading, group_required = None, False
            yield Passage(number, text, required or group_required, heading)
