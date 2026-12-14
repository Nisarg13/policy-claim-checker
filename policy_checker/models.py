"""Keep original evidence separate from the normalized rules used for matching."""

from dataclasses import dataclass
from typing import Literal, TypedDict

Verdict = Literal["supported", "contradicted", "unsupported"]


class SourceLine(TypedDict):
    """An exact excerpt and its one-based line number in the reference."""

    line: int
    text: str


class Quote(SourceLine, total=False):
    """A source excerpt, including the heading if it limits the quoted text."""

    heading: SourceLine


class ClaimDetails(TypedDict):
    """Fields present on every claim in the JSON report."""

    claim: str
    verdict: Verdict
    reason: str
    evidence: list[Quote]


class ClaimResult(ClaimDetails, total=False):
    """A verdict with any restriction inherited from an earlier clause or heading."""

    condition: str


class Report(TypedDict):
    """Ordered answer claims and required policy excerpts still missing."""

    claims: list[ClaimResult]
    missing: list[Quote]


@dataclass(frozen=True)
class Passage:
    """Original wording and context shared by one or more clauses on a line."""

    line: int
    text: str
    required: bool
    heading: SourceLine | None

    def quote(self) -> Quote:
        """Cite the original words even when matching used a normalized equivalent."""
        quote = Quote(line=self.line, text=self.text)
        if self.heading:
            quote["heading"] = self.heading.copy()
        return quote


@dataclass(frozen=True)
class Rule:
    """A hashable comparison key. A benefit and its restrictions must match together."""

    conditions: tuple[str, ...]
    outcome: str


@dataclass(frozen=True)
class Clause:
    """A claim fragment, the context omitted from it, and its comparison key."""

    text: str
    inherited: str
    rule: Rule
