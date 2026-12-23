"""Command line interface for the MCP tool contract tester.

Exit codes
----------
0  success: the release gate passed, the diff has no breaking changes,
   or the validated call is valid.
1  check failure: the gate failed, the diff contains breaking changes,
   or the validated call is invalid.
2  usage or input error: bad arguments, a missing file, or invalid JSON.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from .core import check_tools, diff_tools, load_tools, validate_arguments
from .report import render_console, render_diff_console, render_html

__all__ = ["build_parser", "main"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mcp-contract-tester",
        description=(
            "Contract testing for Model Context Protocol (MCP) tools: lint "
            "tool schemas, enforce agent safety guardrails, validate calls, "
            "and detect breaking changes in CI."
        ),
        epilog="Exit codes: 0 = pass, 1 = check failure, 2 = usage or input error.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    check = subparsers.add_parser(
        "check", help="Lint a tools/list payload and apply the release gate."
    )
    check.add_argument("tools", help="Path to a tools/list JSON payload.")
    check.add_argument(
        "--min-score", type=int, default=80,
        help="Minimum passing score from 0 to 100 (default: 80).",
    )
    check.add_argument("--json", metavar="OUT", help="Write the JSON report to OUT.")
    check.add_argument("--html", metavar="OUT", help="Write the HTML report to OUT.")

    diff = subparsers.add_parser(
        "diff", help="Diff two tools/list snapshots for breaking changes."
    )
    diff.add_argument("old", help="Path to the previous tools/list JSON payload.")
    diff.add_argument("new", help="Path to the new tools/list JSON payload.")
    diff.add_argument("--json", metavar="OUT", help="Write the JSON diff to OUT.")

    validate = subparsers.add_parser(
        "validate-call", help="Validate one tool call against its inputSchema."
    )
    validate.add_argument("tools", help="Path to a tools/list JSON payload.")
    validate.add_argument("--tool", required=True, help="Name of the tool being called.")
    validate.add_argument(
        "--args", required=True,
        help='JSON object of arguments, for example \'{"query": "notes"}\'.',
    )
    return parser


def _load_or_report(path: str):
    try:
        return load_tools(path), None
    except FileNotFoundError:
        return None, f"error: file not found: {path}"
    except (ValueError, OSError) as exc:
        return None, f"error: {exc}"


def _write(path: str, content: str) -> str | None:
    try:
        Path(path).write_text(content, encoding="utf-8")
    except OSError as exc:
        return f"error: cannot write {path}: {exc}"
    return None


def _run_check(args: argparse.Namespace) -> int:
    if not 0 <= args.min_score <= 100:
        print("error: --min-score must be between 0 and 100", file=sys.stderr)
        return 2
    tools, error = _load_or_report(args.tools)
    if error:
        print(error, file=sys.stderr)
        return 2
    report = check_tools(tools, min_score=args.min_score)
    print(render_console(report))
    if args.json:
        problem = _write(args.json, json.dumps(report.to_dict(), indent=2) + "\n")
        if problem:
            print(problem, file=sys.stderr)
            return 2
        print(f"\nJSON report written to {args.json}")
    if args.html:
        problem = _write(args.html, render_html(report, tools=tools))
        if problem:
            print(problem, file=sys.stderr)
            return 2
        print(f"HTML report written to {args.html}")
    return 0 if report.passed else 1


def _run_diff(args: argparse.Namespace) -> int:
    old_tools, error = _load_or_report(args.old)
    if error:
        print(error, file=sys.stderr)
        return 2
    new_tools, error = _load_or_report(args.new)
    if error:
        print(error, file=sys.stderr)
        return 2
    diff = diff_tools(old_tools, new_tools)
    print(render_diff_console(diff))
    if args.json:
        problem = _write(args.json, json.dumps(diff.to_dict(), indent=2) + "\n")
        if problem:
            print(problem, file=sys.stderr)
            return 2
        print(f"\nJSON diff written to {args.json}")
    return 1 if diff.breaking else 0


def _run_validate_call(args: argparse.Namespace) -> int:
    tools, error = _load_or_report(args.tools)
    if error:
        print(error, file=sys.stderr)
        return 2
    tool = next((item for item in tools if item.get("name") == args.tool), None)
    if tool is None:
        known = ", ".join(str(item.get("name")) for item in tools) or "none"
        print(f"error: tool {args.tool!r} not found (known tools: {known})",
              file=sys.stderr)
        return 2
    try:
        arguments = json.loads(args.args)
    except json.JSONDecodeError as exc:
        print(f"error: --args is not valid JSON: {exc}", file=sys.stderr)
        return 2
    issues = validate_arguments(tool, arguments)
    if not issues:
        print(f"VALID  {args.tool} arguments satisfy the inputSchema.")
        return 0
    print(f"INVALID  {args.tool} arguments have {len(issues)} problem(s):")
    for issue in issues:
        print(f"  {issue.path:<28} [{issue.code}] {issue.message}")
    return 1


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return its exit code (0 pass, 1 failure, 2 usage)."""
    args = build_parser().parse_args(argv)
    if args.command == "check":
        return _run_check(args)
    if args.command == "diff":
        return _run_diff(args)
    if args.command == "validate-call":
        return _run_validate_call(args)
    return 2  # pragma: no cover - argparse enforces the subcommand set


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
