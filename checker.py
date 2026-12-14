"""Compare short English support answers to a plain-text policy, offline."""

import argparse
import json
import re
import sys
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path


# Split independent clauses, but keep noun lists and conditional rules together.
VERB = (
    r"(?:is|are|can|cannot|(?-i:may|MAY)|must|will|do|does|needs?|costs?|takes?|offers?|ships?|"
    r"includes?|requires?|accepts?|opens?|closes?|sends?|provides?|lasts?|"
    r"pays?|guarantees?|promises?|delivers?|receives?|"
    r"isn't|aren't|can't|won't)"
)
PREDICATE = re.compile(rf"\b{VERB}\b", re.I)
JOIN = re.compile(r",?\s+(?:and|but)\s+", re.I)
CONDITION = re.compile(
    r"\b(?:if|unless|when|except|provided that|only|either|or)\b", re.I
)
# Splitting reported speech or a shared trailing restriction can turn a
# disclaimer or members-only offer into an unconditional promise.
REPORTED = re.compile(r"\b(?:that|whether|promise|guarantee|confirm|assume)\b", re.I)
TRAILING_LIMIT = re.compile(
    r"\bfor (?:members|subscribers|guests|orders|purchases)\b", re.I
)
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
    r"under|upon|with|within|without)\b", re.I,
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
DAY_SHIFT = re.compile(r"(?:today|tomorrow|yesterday)", re.I)
BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")
INITIALISM = re.compile(r"\b(?:[a-z]\.){2,}$", re.I)
GROUPED_NUMBER = re.compile(r"(?<![\w.,])\d{1,3}(?:,\d{3})+(?!\w|,\d)")
LITERAL = re.compile(
    r"\bcase[- ]sensitive\b|https?://|"
    r"\b(?:code|passcode|sku|id|pin)\s+(?:is\s+)?(?=[\w-]*(?-i:[A-Z0-9]))",
    re.I,
)


def shared_prefix(first: str) -> str:
    """Find the restriction that must accompany each coordinated clause."""
    boundary = PREFIX_END.search(first)
    if boundary:
        intro = first[:boundary.start()].strip()
        verb = PREDICATE.search(intro)
        if boundary.group() == ":":
            # "Members who are verified:" is a label. "Benefits include:" starts a
            # list, but a lead-in before it, as in "During the sale the rules are:",
            # is still found below.
            if not verb or RELATIVE.search(intro, 0, verb.start()):
                return first[:boundary.end()]
        # Recognize "This May," before lowercasing turns the month into the verb.
        elif not verb or CALENDAR.fullmatch(intro) or SUBORDINATE.match(first):
            return first[:boundary.end()]
    if when := CALENDAR.match(first):
        return when.group()
    if LEAD_IN.match(first) or TIME_LEAD.match(first):
        # In "At participating stores shipping is free", the word immediately
        # before the verb is the simple subject. Keep everything before it.
        verb = PREDICATE.search(first)
        if not verb:
            # "Until March; returns are free." The whole fragment is the restriction.
            return first
        return first[:verb.start()].rsplit(maxsplit=1)[0]
    return ""


def split_prefixes(text: str) -> tuple[list[str], str]:
    """Separate all leading restrictions from the outcome they qualify."""
    prefixes = []
    while prefix := shared_prefix(text):
        prefixes.append(prefix)
        text = text[len(prefix):].lstrip()
    return prefixes, text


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
            left = fragment[body_start:join.start()]
            if CONDITION.search(left) or REPORTED.search(left):
                continue
            _, right = split_prefixes(fragment[join.end():])
            if "and" in join.group().lower() and (
                CONDITION.search(right) or TRAILING_LIMIT.search(right)
            ):
                continue
            # "parcels and letters that are damaged" continues one noun phrase.
            verb = PREDICATE.search(right)
            if (
                not verb
                or not verb.start()
                or JOIN.search(right, 0, verb.start())
                or RELATIVE.search(right, 0, verb.start())
            ):
                continue
            parts.append(fragment[start:join.start()])
            start = join.end()
            body_start = len(fragment) - len(right)
        parts.append(fragment[start:])
    return parts


def sentences(line: str):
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
            following = line[gap.end():end].partition(";")[0]
            verb = PREDICATE.search(following)
            if not following[:1].isupper() or not verb or JOIN.search(following, 0, verb.start()):
                continue
        yield line[start:gap.start()]
        start = gap.end()
    yield line[start:]


def statements(line: str):
    """Yield portions of the original line so a reviewer can find each quote."""
    for part in sentences(BULLET.sub("", line)):
        sentence = part.strip()
        parts = clauses(sentence)
        if any(shared_prefix(p) for p in parts[:-1]):
            yield sentence
        else:
            yield from parts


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


@dataclass(frozen=True)
class Rule:
    conditions: tuple[str, ...]
    outcome: str


def qualified_parts(statement: str, heading: str = ""):
    """Yield the original clause, its inherited words and its normalized rule."""
    active = {"label": heading} if heading else {}
    opening = None  # Conditions in force before the first label cover the whole sentence.
    parts = clauses(statement)
    for index, part in enumerate(parts):
        inherited = active.copy()
        prefixes, body = split_prefixes(part)
        stated = {}
        for prefix in prefixes:
            if prefix.endswith(":"):
                # "Guests:" starts a new group and drops the previous group's
                # conditions. In "Until March, members: shipping is free", the
                # opening condition and anything earlier in this clause still apply.
                if opening is None:
                    opening = active.copy()
                active = {**opening, **stated}
                inherited = {k: v for k, v in opening.items() if k not in stated}
                kind = "label"
            else:
                # A day can change between clauses ("today ... but tomorrow ...").
                # Other limits accumulate, including a month plus a time of day.
                kind = normalize(prefix.removesuffix(","))
                if DAY_SHIFT.fullmatch(kind):
                    for old in list(inherited):
                        if DAY_SHIFT.fullmatch(old) and old not in (opening or {}):
                            active.pop(old)
                            inherited.pop(old)
            active[kind] = prefix
            stated[kind] = prefix
            inherited.pop(kind, None)  # Already present in the original clause.

        # In "Until March; returns are free", only the second part states a fact.
        if not body and index + 1 < len(parts):
            continue
        # All conditions must hold, so their order does not matter.
        conditions = tuple(sorted(normalize(p.removesuffix(",")) for p in active.values()))
        yield part, " ".join(inherited.values()), Rule(conditions, normalize(body))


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


def fixed_value(text: str):
    """Compare like units only. Two possible prices can both be valid."""
    match = VALUE.fullmatch(text)
    if not match or NON_FIXED.search(match["label"]):
        return None
    unit = (match["unit"] or "").strip().removesuffix("s")
    return (match["label"], match["currency"], unit), Decimal(match["number"])


def conflict(claim: Rule, policy: Rule) -> str | None:
    """Recognize narrow contradictions. A vocabulary difference proves nothing."""
    if claim.conditions != policy.conditions:
        return None
    a, b = claim.outcome, policy.outcome
    if a == b or CONDITION.search(a) or CONDITION.search(b):
        return None
    for negative, positive in ((a, b), (b, a)):
        if (
            NEGATION.sub(r"\1", negative, count=1) == positive
            or re.sub(r"\bdo not ", "", negative, count=1) == positive
        ):
            return "The policy states the opposite."
    left, right = fixed_value(a), fixed_value(b)
    if left and right and left[0] == right[0] and left[1] != right[1]:
        return f"The policy specifies {right[1]} instead of {left[1]}."
    return None


@dataclass(frozen=True)
class Passage:
    line: int
    text: str
    required: bool
    heading: tuple[int, str] | None

    def quote(self) -> dict:
        quote = {"line": self.line, "text": self.text}
        if self.heading:
            quote["heading"] = {"line": self.heading[0], "text": self.heading[1]}
        return quote

    def parts(self):
        return qualified_parts(self.text, self.heading[1] if self.heading else "")


def passages(document: str, *, policy: bool = False):
    """Keep a heading with its facts until a new label or a blank line."""
    heading = None
    group_required = False
    for number, raw in enumerate(document.lstrip("\ufeff").splitlines(), 1):
        if not raw.strip():
            heading, group_required = None, False
            continue
        line = BULLET.sub("", raw).strip()
        required = policy and line.startswith("[required]")
        if required:
            line = BULLET.sub("", line.removeprefix("[required]").strip())
        for text in statements(line):
            label = shared_prefix(text)
            if label.endswith(":") and label == text:
                heading, group_required = (number, text), required
                continue
            if label.endswith(":"):
                heading, group_required = None, False
            yield Passage(number, text, required or group_required, heading)


@dataclass(frozen=True)
class Fact:
    source: Passage
    keys: tuple[Rule, ...]


def policy_facts(reference: str):
    for source in passages(reference, policy=True):
        yield Fact(source, tuple(rule for _, _, rule in source.parts()))


def judge(key: Rule, facts: list[Fact]) -> dict:
    matches = [fact for fact in facts if key in fact.keys]
    conflicts = [
        (fact, reason)
        for fact in facts
        for policy_key in fact.keys
        if (reason := conflict(key, policy_key))
    ]
    if matches and conflicts:
        verdict, reason = "unsupported", "The policy conflicts with itself. Review both lines."
        sources = [matches[0], conflicts[0][0]]
    elif matches:
        verdict, reason = "supported", "Matches the policy after normalization."
        sources = [matches[0]]
    elif conflicts:
        source, reason = conflicts[0]
        verdict, sources = "contradicted", [source]
    else:
        verdict, reason, sources = "unsupported", "No matching policy statement found.", []
    return {
        "verdict": verdict,
        "reason": reason,
        "evidence": [fact.source.quote() for fact in sources],
    }


def check(reference: str, answer: str) -> dict:
    """Return ordered verdicts and required facts without a supported mention."""
    facts = list(policy_facts(reference))
    claims = []
    covered = set()
    for passage in passages(answer):
        group = []
        for part, prefix, rule in passage.parts():
            result = {"claim": part, **judge(rule, facts)}
            if prefix:
                result["condition"] = prefix
            group.append(result)
            if result["verdict"] == "supported":
                covered.add(rule)
        # A supported quote repeated in full still gets one verdict.
        if len(group) > 1 and all(
            c["verdict"] == "supported" and c["evidence"] == group[0]["evidence"]
            for c in group
        ):
            combined = {**group[0], "claim": passage.text}
            if passage.heading:
                combined["condition"] = passage.heading[1]
            else:
                combined.pop("condition", None)
            claims.append(combined)
        else:
            claims.extend(group)
    missing = [
        f.source.quote() for f in facts if f.source.required and not covered.issuperset(f.keys)
    ]
    return {"claims": claims, "missing": missing}


def format_quote(quote: dict) -> str:
    source = f"Line {quote['line']}: {quote['text']}"
    if heading := quote.get("heading"):
        return f"Line {heading['line']}: {heading['text']}  {source}"
    return source


def show(report: dict) -> None:
    if not report["claims"]:
        print("No answer claims found.")
    for item in report["claims"]:
        claim = f"{item.get('condition', '')} {item['claim']}".strip()
        print(f"  [{item['verdict']}] {claim}")
        if item["verdict"] != "supported":
            print(f"    {item['reason']}")
        for quote in item["evidence"]:
            print(f"    {format_quote(quote)}")
    for quote in report["missing"]:
        print(f"  [missing] {format_quote(quote)}")


def main() -> None:
    # Redirected Windows streams can otherwise fail on currency symbols.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(
        description=__doc__, epilog="Omit both texts to run the examples."
    )
    parser.add_argument("reference", nargs="?", help="policy text")
    parser.add_argument("answer", nargs="?", help="answer text")
    parser.add_argument("--files", action="store_true", help="read both arguments as UTF-8 paths")
    parser.add_argument("--json", action="store_true", help="print machine-readable results")
    args = parser.parse_args()

    if args.reference is None and not args.files:
        cases = json.loads(Path(__file__).with_name("examples.json").read_text(encoding="utf-8"))
        reports = {c["name"]: check(c["reference"], c["answer"]) for c in cases}
        if args.json:
            print(json.dumps(reports, indent=2))
        else:
            for name, report in reports.items():
                print(f"\n{name}")
                show(report)
        return

    if args.answer is None:
        parser.error("provide both a reference and an answer")
    reference, answer = args.reference, args.answer
    if args.files:
        try:
            reference = Path(reference).read_text(encoding="utf-8-sig")
            answer = Path(answer).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as error:
            parser.error(str(error))
    report = check(reference, answer)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        show(report)


if __name__ == "__main__":
    main()
