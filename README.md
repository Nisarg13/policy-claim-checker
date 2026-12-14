# Policy claim checker

A support reply can give the right deadline and still promise a free extension.
This small Python checker reports each claim separately and quotes the policy
line that supports or contradicts it. It runs offline with Python 3.10+ and the
standard library.

## What it covers

| Brief | Where to find it |
| --- | --- |
| A function or CLI that returns a verdict for each claim | [`check()`](policy_checker/engine.py) and `python checker.py` |
| Three original cases: supported, unsupported, in between | *Supported*, *Unsupported promise* and *Mixed answer* in [examples.json](examples.json) |
| Tests that run them | `test_examples` in [tests/test_checker.py](tests/test_checker.py), run with `python -m unittest` |
| Stretch: required facts the answer left out | Lines marked `[required]`, reported under `missing` (*Omitted instruction*) |
| Stretch: contradicting and off-topic answers | *Contradiction* and *Off topic* in [examples.json](examples.json) |
| Stretch: where the checker gets it wrong | [Limits and the next change](#limits-and-the-next-change) |

## Try it

Run the six examples from the repository root.

```sh
python checker.py
```

To check your own reply, pass the policy first and the answer second.

```sh
python checker.py "The collection window is 48 hours." "The collection window is 48 hours, and we will extend it for free."
```

```text
  [supported] The collection window is 48 hours
    Line 1: The collection window is 48 hours.
  [unsupported] we will extend it for free.
    No matching policy statement found.
```

Use `--files` for two UTF-8 text files. Add `--json` to any command for structured output.

```sh
python checker.py --files policy.txt answer.txt --json
```

The same check is available in Python. The original `from checker import check`
import also works.

```python
from policy_checker import check

report = check(
    "Customers can collect parcels at the desk.\n[required] A pickup code is required.",
    "You can pick up parcels at the desk.",
)
assert report["claims"][0]["verdict"] == "supported"
assert report["missing"] == [{"line": 2, "text": "A pickup code is required."}]
```

Use `[required]` to mark a line the answer must cover. Every fact on that
line needs a supported mention. A blank answer leaves all marked facts missing.
The marker can go before or after a bullet.

An audience heading on its own line applies to the lines below it until a
blank line or another audience label. For example, given this policy,
“Shipping is free” leaves out who qualifies.

```
Members:
- [required] Shipping is free.
- Returns are free.
```

“Members: shipping is free” covers the required fact. The JSON evidence
includes the original line and a separate `heading` with its line number.
Marking the heading itself as `[required]` makes the whole group required.

## How the verdicts work

The checker splits both texts at sentence breaks, newlines and semicolons.
It also separates independent claims joined by *and* or *but*. A conjunction
inside a recognized opening condition stays with that condition. A noun phrase
such as “parcels and letters that are damaged” also stays in one claim.
Punctuation inside values such as `5:30` and `1,000` stays with the value.

For example, suppose the policy says “For orders over $50, shipping is free
and returns are free.” An answer can mention either benefit if it keeps the
$50 condition. “Returns are free” alone is unsupported. The evidence always
quotes the original policy sentence so you can see the restriction.

The checker tracks the audience and time separately. In “Members: shipping
is free and today returns are free”, the return benefit requires both
membership and the word “today”. A new audience label such as “Guests:”
starts a fresh group. A condition that opens the sentence before the first
label, as in “Until March, members: … guests: …”, still applies to every
group. Conditions can appear in any order. “Every Saturday” sets a time,
while “every online order” describes what the rule covers. “This May” works
with or without a comma. A list introduced by “benefits include:” keeps the
current audience.

The checker compares outcomes only when the conditions match. Suppose the
policy says “Where a parcel is damaged and the seal is broken, a refund is
issued and returns are free.”

| Answer | Verdict | Why |
| --- | --- | --- |
| Where a parcel is damaged and the seal is broken, returns are free. | Supported | Both conditions are present. |
| Where a parcel is damaged, returns are free. | Unsupported | The seal requirement is missing. |
| Where a parcel is not damaged and the seal is broken, returns are free. | Unsupported | The policy does not cover that situation. |
| Where a parcel is damaged and the seal is broken, returns are not free. | Contradicted | The same conditions lead to the opposite outcome. |

A fully supported quote gets one verdict. Mixed answers get separate
verdicts, with an optional `condition` field in JSON for clauses that
inherit a restriction. A time limit on its own does not count as another
required fact. For example, “Until March, returns are free” covers the
entire rule `[required] Until March; returns are free.`

| Verdict | Rule |
| --- | --- |
| **supported** | A complete policy statement matches after normalizing spacing, case, contractions and a few phrases such as “pick up” and “collect”. |
| **contradicted** | The same statement flips a recognized negation or changes a fixed amount or duration with the same unit and currency. |
| **unsupported** | No rule establishes a match. This includes off-topic claims and unfamiliar wording. If the policy both supports and contradicts the claim, the checker shows both quotes for review. |

“The fee is $1,000” matches “The fee is $1000.00”. A different possible
duration, as in “Refunds may take 10 days” versus “Refunds may take 5 days”,
is unsupported. Clauses containing a URL, an explicit case-sensitive marker
or a recognized alphanumeric code require matching wording and case.

## Project structure

Start with [`check()`](policy_checker/engine.py) to follow one reply from
policy text to a verdict. The command line uses this same function.

| File | Responsibility |
| --- | --- |
| [`checker.py`](checker.py) | Keeps the original command and Python import available. |
| [`policy_checker/cli.py`](policy_checker/cli.py) | Reads arguments and UTF-8 files, runs examples and prints text or JSON. |
| [`policy_checker/parsing.py`](policy_checker/parsing.py) | Finds headings, sentences and individual claims while retaining the original wording. |
| [`policy_checker/rules.py`](policy_checker/rules.py) | Normalizes wording and applies inherited restrictions to each claim. |
| [`policy_checker/comparison.py`](policy_checker/comparison.py) | Checks for opposite statements and conflicting fixed values. |
| [`policy_checker/engine.py`](policy_checker/engine.py) | Matches rules, selects evidence and reports missing facts. |
| [`policy_checker/models.py`](policy_checker/models.py) | Defines the internal data structures and the JSON report fields. |

## Run the tests

```sh
python -m unittest -v
```

The command runs 54 tests. [examples.json](examples.json) pairs six original
parcel-pickup scenarios with expected verdicts. The [tests](tests/) cover the
public API, CLI, splitting, conditions and required facts. The
[condition tests](tests/test_conditions.py) build 116 policies from audiences,
times and conditions, then check 696 answers against them for both the verdict
and the supporting quote.

The checker and tests use only the Python standard library. Contributors
with Ruff and mypy installed can also run `ruff format --check .`,
`ruff check .` and `python -m mypy`. Their settings are in
[`pyproject.toml`](pyproject.toml).

## How it was built

I built the checker with AI coding agents. Once the core worked, I ran review
rounds that tried to fool it with replies built to slip past the rules. The
most important finding was a false approval. The policy said “For orders over
$50, shipping is free and returns are free”, and splitting at *and* dropped
the $50 condition, so “Returns are free” was marked supported. Each case like
that became a failing test before the fix, which is why most tests live in
[tests/test_conditions.py](tests/test_conditions.py). When a rule that let
more answers through brought back a false approval, I narrowed the rule
rather than keep it.

## Limits and the next change

The checker misses valid paraphrases. “We keep parcels for two days” does
not match “The collection window is 48 hours”. The rules also rely on
punctuation and familiar verbs to decide which conditions apply. An unusual
sentence can cause a false approval if a restriction gets separated from
the promise it limits.

I would improve sentences with a shared subject first. “We store parcels
and send reminders” can get a single verdict even when the policy supports
only the first half. I would label a set of such replies and measure how
often a new splitter isolates the extra promise while keeping its conditions.

For an Academy-style tutor, I would mark the key prerequisite in each lesson
as required. If a learner describes publishing a draft but skips the approval
step, the tutor could ask “Who needs to approve it?” and show the lesson line
after the learner tries again. This is a proposed use with a fictional workflow.
