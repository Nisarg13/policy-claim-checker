"""Run the policy checker and preserve the original `from checker import check` API."""

from policy_checker import check
from policy_checker.cli import main

__all__ = ["check", "main"]


if __name__ == "__main__":
    main()
