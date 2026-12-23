"""MCP Tool Contract Tester.

Contract testing for Model Context Protocol (MCP) servers: lint tool
schemas, enforce AI agent safety guardrails, validate tool calls and
results, and detect breaking contract changes in CI.

Author: Faryal Anum, Software Engineer and Graphic Designer
"""

from .core import (
    Change,
    CheckReport,
    DiffReport,
    Finding,
    ValidationIssue,
    check_tools,
    diff_tools,
    grade_for_score,
    lint_tools,
    load_tools,
    parse_tools,
    validate_arguments,
    validate_result,
)
from .report import render_console, render_diff_console, render_html

__version__ = "1.0.0"

__all__ = [
    "Change",
    "CheckReport",
    "DiffReport",
    "Finding",
    "ValidationIssue",
    "__version__",
    "check_tools",
    "diff_tools",
    "grade_for_score",
    "lint_tools",
    "load_tools",
    "parse_tools",
    "render_console",
    "render_diff_console",
    "render_html",
    "validate_arguments",
    "validate_result",
]
