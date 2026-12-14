"""Command-line input, example runner and human-readable evidence formatting."""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from .engine import check
from .models import Quote, Report

EXAMPLES_PATH = Path(__file__).resolve().parent.parent / "examples.json"


def format_quote(quote: Quote) -> str:
    """Show both line numbers when a separate heading qualifies the quote."""
    source = f"Line {quote['line']}: {quote['text']}"
    if heading := quote.get("heading"):
        return f"Line {heading['line']}: {heading['text']}  {source}"
    return source


def show(report: Report) -> None:
    """Print each verdict next to the relevant evidence and any missing facts."""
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


def _example_reports() -> dict[str, Report]:
    """Read the bundled cases relative to this package, independent of the working directory."""
    examples = json.loads(EXAMPLES_PATH.read_text(encoding="utf-8"))
    return {case["name"]: check(case["reference"], case["answer"]) for case in examples}


def _parser() -> argparse.ArgumentParser:
    """Build the command-line interface without parsing process arguments at import."""
    parser = argparse.ArgumentParser(
        description="Compare short English support answers to a plain-text policy, offline.",
        epilog="Omit both texts to run the examples.",
    )
    parser.add_argument("reference", nargs="?", help="policy text")
    parser.add_argument("answer", nargs="?", help="answer text")
    parser.add_argument(
        "--files", action="store_true", help="read both arguments as UTF-8 paths"
    )
    parser.add_argument("--json", action="store_true", help="print machine-readable results")
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    """Run the examples or check a supplied policy and answer."""
    # Redirected Windows streams can otherwise fail on currency symbols.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")

    parser = _parser()
    args = parser.parse_args(argv)
    if args.reference is None and not args.files:
        reports = _example_reports()
        if args.json:
            print(json.dumps(reports, indent=2))
        else:
            for name, example in reports.items():
                print(f"\n{name}")
                show(example)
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
