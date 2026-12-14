"""Evaluate claims against policy facts and track required coverage."""

from collections.abc import Sequence
from dataclasses import dataclass

from .comparison import conflict
from .models import ClaimResult, Clause, Passage, Report, Rule
from .parsing import passages
from .rules import qualify


@dataclass(frozen=True)
class PolicyFact:
    """Keep related rules together so a missing fact can cite the complete passage."""

    source: Passage
    rules: tuple[Rule, ...]


def _judge(clause: Clause, facts: Sequence[PolicyFact]) -> ClaimResult:
    """Find the first supporting and opposing quotes, regardless of their order."""
    support: Passage | None = None
    opposition: Passage | None = None
    explanation = ""

    # A later line may reverse an earlier rule. Stopping at the first match
    # would silently approve a claim when the policy itself is inconsistent.
    for fact in facts:
        if support is None and clause.rule in fact.rules:
            support = fact.source
        if opposition is None:
            for rule in fact.rules:
                if reason := conflict(clause.rule, rule):
                    opposition = fact.source
                    explanation = reason
                    break
        if support and opposition:
            return ClaimResult(
                claim=clause.text,
                verdict="unsupported",
                reason="The policy conflicts with itself. Review both lines.",
                evidence=[support.quote(), opposition.quote()],
            )

    if support:
        return ClaimResult(
            claim=clause.text,
            verdict="supported",
            reason="Matches the policy after normalization.",
            evidence=[support.quote()],
        )
    if opposition:
        return ClaimResult(
            claim=clause.text,
            verdict="contradicted",
            reason=explanation,
            evidence=[opposition.quote()],
        )
    return ClaimResult(
        claim=clause.text,
        verdict="unsupported",
        reason="No matching policy statement found.",
        evidence=[],
    )


def _combine_claims(passage: Passage, results: list[ClaimResult]) -> list[ClaimResult]:
    """Show a complete supported quote once and keep mixed verdicts separate."""
    if len(results) < 2:
        return results

    first = results[0]
    if any(
        result["verdict"] != "supported" or result["evidence"] != first["evidence"]
        for result in results
    ):
        return results

    combined = first.copy()
    combined["claim"] = passage.text
    # The original passage already contains any inline conditions.
    if passage.heading:
        combined["condition"] = passage.heading["text"]
    else:
        combined.pop("condition", None)
    return [combined]


def check(reference: str, answer: str) -> Report:
    """Check an answer against a plain-text policy without network access.

    Args:
        reference: Policy text. Mark a line or heading with `[required]` to
            require a supported mention of every fact it covers.
        answer: The reply to evaluate. Empty text produces no claims.

    Returns:
        A JSON-compatible dictionary with ordered `claims` and `missing`
        policy quotes. Each claim has a verdict, reason, evidence and, when
        needed, an inherited condition. Evidence line numbers start at one.
    """
    facts = [
        PolicyFact(source, tuple(clause.rule for clause in qualify(source)))
        for source in passages(reference, policy=True)
    ]
    claims: list[ClaimResult] = []
    covered: set[Rule] = set()

    for passage in passages(answer):
        results = []
        for clause in qualify(passage):
            result = _judge(clause, facts)
            if clause.inherited:
                result["condition"] = clause.inherited
            if result["verdict"] == "supported":
                covered.add(clause.rule)
            results.append(result)
        claims.extend(_combine_claims(passage, results))

    # Count the underlying rules, even if several are displayed as one claim.
    missing = [
        fact.source.quote()
        for fact in facts
        if fact.source.required and not covered.issuperset(fact.rules)
    ]
    return Report(claims=claims, missing=missing)
