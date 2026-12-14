# Policy claim checker

A support reply can give the right deadline and still promise a free extension.
This small Python checker reports each claim separately and quotes the policy
line that supports or contradicts it. It runs offline with Python 3.10+ and the
standard library.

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

The same check is available in Python.

```python
from checker import check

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

## Check the checker

```sh
python -m unittest -v
```

[examples.json](examples.json) pairs six original parcel-pickup scenarios with
expected verdicts. [The tests](test_checker.py) check source quotes, missing
facts, conflicting rules, prices, empty input and the file CLI. One test
generates 696 combinations of audiences, time limits and conditions. It checks
both the verdict and the evidence when an answer drops part of a rule.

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
