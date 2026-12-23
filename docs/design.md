# Design Notes

## Problem

A Model Context Protocol server publishes its tools through `tools/list`.
That payload is a contract between the server and every AI agent that
connects to it, yet it is usually reviewed by eye, if at all. Three failure
modes follow:

1. **Weak schemas.** Missing descriptions, untyped properties and unbounded
   strings force the model to guess, which produces malformed calls.
2. **Unsafe surface.** A destructive tool without a confirmation step, or a
   parameter that asks the model to carry a password or API key, turns a
   prompt-injection slip into real damage.
3. **Silent breaking changes.** Renaming a parameter or removing an enum
   value breaks every deployed agent prompt that referenced the old shape,
   and nothing in a normal test suite notices.

This project treats `tools/list` as a testable contract and checks all
three failure modes from one payload file, with no server connection and
no third-party dependencies.

## Architecture

```mermaid
flowchart LR
    A[tools/list JSON] --> B[parse_tools<br/>3 payload shapes]
    B --> C[lint_tools<br/>schema + safety]
    B --> D[validate_arguments]
    B --> E[validate_result]
    B --> F[diff_tools<br/>snapshot compare]
    C --> G[check_tools<br/>score + grade + gate]
    G --> H[Console table]
    G --> I[JSON report]
    G --> J[HTML dashboard]
    F --> K[Semver recommendation]
    H --> L[CI exit code 0 / 1 / 2]
    K --> L
```

The package is split into three modules with one job each:

| Module | Responsibility |
| --- | --- |
| `core.py` | Parsing, linting, scoring, argument/result validation, diffing |
| `report.py` | Console tables and the self-contained HTML dashboard |
| `cli.py` | Argument parsing, file handling and exit codes |

## Key decisions

**Standard library only.** A contract checker belongs in CI, where every
extra dependency is install time and supply-chain surface. Python 3.10+
gives everything needed: `dataclasses`, `re`, `json`, `argparse`.

**Findings carry a fix hint.** A lint message that only names the problem
slows the reader down. Every finding includes the concrete change that
clears it, which also makes the HTML report useful to someone who has
never seen the rule set.

**Scoring is simple and explainable.** Start at 100, subtract 12 per
error, 4 per warning and 1 per info finding. The release gate also fails
on any error regardless of score, so a single dangerous tool cannot hide
behind nine clean ones. Thresholds are configurable with `--min-score`.

**Safety lint is name-and-description aware.** Destructive verbs
(`delete`, `send`, `transfer`, `execute`, `shell`, and friends) are
detected in the tool name and description, then cross-checked against
confirmation parameters and the MCP annotation hints (`readOnlyHint`,
`destructiveHint`, `idempotentHint`). Contradictions, such as a tool that
claims to be read-only while deleting, are errors.

**Diffing classifies, it does not just list.** Each change is labelled
breaking or non-breaking from the caller's point of view, and the report
recommends a semantic-version bump: major for breaking changes, minor for
additive ones, patch for description-only edits, none for identical
contracts.

**Validation returns paths, not booleans.** Argument issues carry
JSON-style paths such as `filters.tags[1]`, so a failing agent trace can
be debugged without re-running the call.

**Exit codes are a contract too.** `0` pass, `1` check failure, `2`
usage or input error. CI can distinguish "the contract is bad" from "the
checker was invoked wrong".

## Non-goals

- Connecting to a live MCP server over stdio or HTTP. The input is the
  `tools/list` payload, which any transport can dump to a file.
- Full JSON Schema draft support (`$ref` resolution, `allOf`/`anyOf`
  composition). The validator covers the subset MCP tools use in practice:
  types, required fields, enums, numeric and string bounds, patterns,
  nested objects, array items and `additionalProperties`.
- Judging description quality beyond presence and length. That needs a
  human or a model; this tool guarantees the description exists and is
  long enough to mean something.

## Extending

New lint rules are small functions that append `Finding` objects in
`core.py`; add a test in `tests/test_core.py` and a row in the README
finding-code table. New report formats belong in `report.py` and should
stay dependency free.
