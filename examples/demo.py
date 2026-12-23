"""End-to-end demo: check, diff and validate-call on the example servers.

Run from the repository root:

    python3 examples/demo.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from mcp_contract_tester import (  # noqa: E402
    check_tools,
    diff_tools,
    load_tools,
    render_console,
    render_diff_console,
    validate_arguments,
    validate_result,
)

EXAMPLES = Path(__file__).resolve().parent


def main() -> int:
    good = load_tools(EXAMPLES / "tools-good.json")
    risky = load_tools(EXAMPLES / "tools-risky.json")
    v2 = load_tools(EXAMPLES / "tools-v2.json")

    print(render_console(check_tools(good), "Well-designed notes server"))
    print()
    risky_report = check_tools(risky)
    print(
        f"Risky server: score {risky_report.score}/100 "
        f"(grade {risky_report.grade}), gate "
        f"{'PASS' if risky_report.passed else 'FAIL'}, "
        f"{risky_report.counts['error']} errors, "
        f"{risky_report.counts['warning']} warnings across "
        f"{risky_report.tool_count} tools."
    )
    for finding in risky_report.findings[:5]:
        print(f"  [{finding.severity}] {finding.code} on {finding.tool}")
    print(f"  ... and {len(risky_report.findings) - 5} more findings.")
    print()

    print(render_diff_console(diff_tools(good, v2), "Contract diff: v1 -> v2"))
    print()

    search = next(tool for tool in good if tool["name"] == "search_notes")
    valid = validate_arguments(search, {"query": "roadmap", "limit": 5, "sort": "newest"})
    print(f"validate-call search_notes (valid args): {len(valid)} issue(s)")

    invalid = validate_arguments(
        search, {"limit": 500, "sort": "random", "extra": True}
    )
    print(f"validate-call search_notes (invalid args): {len(invalid)} issue(s)")
    for issue in invalid:
        print(f"  {issue.path:<12} [{issue.code}] {issue.message}")
    print()

    result_issues = validate_result(
        {
            "content": [{"type": "text", "text": "Found 2 notes."}],
            "structuredContent": {"count": 2},
            "isError": False,
        },
        expected_structured_type="count:integer",
    )
    print(f"validate result payload: {len(result_issues)} issue(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
