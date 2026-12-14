"""Offline, rule-based checks for short English policy answers."""

from .engine import check
from .models import Report

__all__ = ["check", "Report"]
