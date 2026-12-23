# MCP Tool Contract Tester

**Contract testing for Model Context Protocol (MCP) servers: lint tool schemas, enforce AI agent guardrails, validate tool calls and results, and catch breaking contract changes in CI — before your agents do.**

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)
![Tests](https://img.shields.io/badge/tests-87%20passing-brightgreen)
![License](https://img.shields.io/badge/license-MIT-green)

![MCP Tool Contract Tester dashboard](assets/dashboard.svg)

Every MCP server publishes a contract through `tools/list`. That payload
decides whether an AI agent calls your tools correctly, safely, or not at
all — yet it is usually reviewed by eye. This tool treats `tools/list` as
a testable contract: point it at a payload file and it scores schema
quality, flags unsafe tool surface (destructive actions without
confirmation, secret-bearing parameters, path and URL parameters that need
traversal and SSRF review), validates example calls and results against
the declared schemas, and diffs two snapshots so breaking changes fail
the build instead of breaking deployed agents.

Pure Python 3.10+ standard library. No dependencies, no server connection,
no network calls.

## Why this exists

| Failure mode | What happens in production | What this tool checks |
| --- | --- | --- |
| Weak tool schemas | The model guesses argument shapes and produces malformed calls | Descriptions, typed and documented properties, bounded strings, sane enums |
| Unsafe tool surface | A destructive or secret-handling tool is one prompt slip away from damage | Confirmation parameters, annotation hints, secret/path/URL parameter review |
| Silent breaking changes | A renamed parameter breaks every deployed agent prompt | Snapshot diff with breaking-change classification and a semver recommendation |
| Untested call shapes | Example calls in docs drift from the real schema | Argument and result validation with path-aware error messages |

## Quickstart

```bash
git clone https://github.com/faryal-anum/mcp-tool-contract-tester.git
cd mcp-tool-contract-tester

# Check a tools/list payload against the release gate
PYTHONPATH=src python3 -m mcp_contract_tester check examples/tools-good.json

# Or install it and use the console script
pip install -e .
mcp-contract-tester check examples/tools-good.json --min-score 80 --html report.html
```

Run the full demo (check, diff and call validation on the bundled
example servers):

```bash
python3 examples/demo.py
```

### Real demo output

```text
Well-designed notes server
==========================
Tools checked : 3
Score         : 100/100  (grade A)
Release gate  : PASS  (minimum score 80, no errors allowed)
Findings      : 0 error(s), 0 warning(s), 0 info

No findings. Every tool contract is clean.

Risky server: score 0/100 (grade F), gate FAIL, 11 errors, 17 warnings across 4 tools.
  [error] INVALID_NAME on DeleteEverything!!
  [warning] SHORT_DESCRIPTION on DeleteEverything!!
  [warning] ADDITIONAL_PROPERTIES_UNSET on DeleteEverything!!
  [error] REQUIRED_NOT_IN_PROPERTIES on DeleteEverything!!
  [error] ENUM_EMPTY on DeleteEverything!!
  ... and 23 more findings.

Contract diff: v1 -> v2
======================
Recommended version bump : minor
Breaking changes         : 0
Non-breaking changes     : 4

[ok      ] tool_added               archive_note             Tool 'archive_note' was added.
[ok      ] param_added_optional     create_note              Optional parameter 'pinned' was added to 'create_note'.
[ok      ] enum_value_added         create_note              Enum value 'archived' was added to 'visibility' on 'create_note'.
[ok      ] description_changed      search_notes             Description of 'search_notes' changed.

validate-call search_notes (valid args): 0 issue(s)
validate-call search_notes (invalid args): 4 issue(s)
  query        [MISSING_REQUIRED] required argument 'query' is missing
  limit        [ABOVE_MAXIMUM] value 500 is above maximum 50
  sort         [ENUM_MISMATCH] value 'random' is not one of ['newest', 'oldest', 'title']
  extra        [ADDITIONAL_PROPERTY] argument 'extra' is not declared in the schema

validate result payload: 0 issue(s)
```

## Features

- **Three payload shapes** — `{"tools": [...]}`, a bare list, or the
  JSON-RPC `{"result": {"tools": [...]}}` envelope, exactly as MCP
  clients receive them.
- **Schema lint** — missing or short descriptions, invalid snake_case
  names, missing `inputSchema`, untyped or undocumented properties
  (including nested objects and array items), required fields missing
  from properties, empty or duplicated enums, unbounded strings, and
  unset `additionalProperties`.
- **Safety lint (agent guardrails)** — destructive verbs (`delete`,
  `drop`, `send`, `transfer`, `execute`, `shell`, …) without a
  confirmation or dry-run parameter or a `destructiveHint`; secret-like
  parameters (`password`, `token`, `api_key`, `secret`) that would pass
  credentials through the model; file-path and URL parameters flagged for
  traversal and SSRF review; annotation consistency across
  `readOnlyHint`, `destructiveHint` and `idempotentHint`.
- **Argument validation** — types (string, integer, number, boolean,
  array, object, null), required fields, enums, numeric bounds, string
  length and pattern, nested objects, array items and
  `additionalProperties: false`, reported with JSON-style paths such as
  `filters.tags[1]`.
- **Result validation** — MCP content blocks (text, image, audio,
  resource, resource_link), `isError` handling, and `structuredContent`
  shape checks.
- **Contract diff** — breaking changes (tool or parameter removed,
  parameter type changed, new required parameter, enum value removed,
  parameter becoming required) separated from additive ones, with a
  **major / minor / patch / none** semver recommendation.
- **Scoring and release gate** — 0–100 score, A–F grade, configurable
  `--min-score`, and any error finding fails the gate outright.
- **Reports** — console summary table, JSON for tooling, and a
  self-contained dark HTML dashboard (inline SVG score ring and severity
  bars, tool cards, findings table; zero external assets).

## CLI reference

```text
mcp-contract-tester check tools.json [--min-score N] [--json out] [--html out]
mcp-contract-tester diff old.json new.json [--json out]
mcp-contract-tester validate-call tools.json --tool NAME --args '{"query": "notes"}'
```

| Command | Purpose |
| --- | --- |
| `check` | Lint a `tools/list` payload, print the summary table, apply the release gate, optionally write JSON and HTML reports |
| `diff` | Compare two snapshots, classify breaking versus non-breaking changes, recommend a version bump |
| `validate-call` | Validate one tool call's arguments against that tool's `inputSchema` |

### Exit codes

| Code | Meaning |
| --- | --- |
| `0` | Pass: gate passed, no breaking changes, or the call is valid |
| `1` | Check failure: gate failed, breaking changes found, or the call is invalid |
| `2` | Usage or input error: bad arguments, missing file, invalid JSON, unknown tool |

That split lets CI tell "the contract is bad" apart from "the checker was
invoked wrong".

### In CI

```yaml
- name: Check the MCP tool contract
  run: |
    pip install mcp-tool-contract-tester
    mcp-contract-tester check tools.json --min-score 80 --html contract-report.html
    mcp-contract-tester diff tools.previous.json tools.json
```

## Python API

```python
from mcp_contract_tester import (
    check_tools, diff_tools, load_tools, validate_arguments, validate_result,
)

tools = load_tools("tools.json")
report = check_tools(tools, min_score=80)
print(report.score, report.grade, report.passed)
for finding in report.findings:
    print(finding.severity, finding.code, finding.tool, finding.fix)

diff = diff_tools(load_tools("tools.v1.json"), tools)
print(diff.semver, len(diff.breaking), "breaking changes")

issues = validate_arguments(tools[0], {"query": "roadmap", "limit": 5})
result_issues = validate_result(
    {"content": [{"type": "text", "text": "Found 2 notes."}],
     "structuredContent": {"count": 2}},
    expected_structured_type="count:integer",
)
```

## Finding codes

| Code | Severity | Meaning |
| --- | --- | --- |
| `EMPTY_TOOL_LIST` | error | The server exposes no tools |
| `DUPLICATE_TOOL_NAME` | error | A tool name is declared more than once |
| `INVALID_NAME` | error | Tool name is not a lowercase snake_case identifier |
| `MISSING_DESCRIPTION` | error | Tool has no description for the model |
| `SHORT_DESCRIPTION` | warning | Description is under 20 characters |
| `MISSING_INPUT_SCHEMA` | error | Tool declares no `inputSchema` object |
| `INPUT_SCHEMA_TYPE` | warning | `inputSchema` type is not `object` |
| `ADDITIONAL_PROPERTIES_UNSET` | warning | Unknown arguments are silently accepted |
| `REQUIRED_NOT_IN_PROPERTIES` | error | A required field is not declared in properties |
| `PROP_NO_TYPE` | warning | Property declares no JSON Schema type |
| `PROP_NO_DESCRIPTION` | warning | Property has no description |
| `PROP_SCHEMA_NOT_OBJECT` | error | Property schema is not a JSON object |
| `ENUM_EMPTY` | error | Enum declares no allowed values |
| `ENUM_DUPLICATE` | warning | Enum contains duplicate values |
| `UNBOUNDED_STRING` | warning | String has no `maxLength`, `pattern`, `enum` or `format` |
| `DESTRUCTIVE_WITHOUT_CONFIRMATION` | error | Destructive tool has no confirmation/dry-run parameter and no `destructiveHint` |
| `SECRET_PARAMETER` | error | Parameter looks like a password, token or API key |
| `PATH_PARAMETER_REVIEW` | warning | File-path parameter needs traversal review |
| `URL_PARAMETER_REVIEW` | warning | URL parameter needs SSRF review |
| `ANNOTATION_CONFLICT` | error | `readOnlyHint` and `destructiveHint` are both true |
| `READONLY_BUT_DESTRUCTIVE` | error | Read-only tool whose name or description is destructive |
| `DESTRUCTIVE_HINT_FALSE` | warning | Destructive wording but `destructiveHint` is false |
| `ANNOTATION_NOT_BOOLEAN` | warning | An annotation hint is not a boolean |
| `ANNOTATIONS_NOT_OBJECT` | warning | `annotations` is not a JSON object |

Every finding includes a concrete fix hint in the console, JSON and HTML
reports.

## Scoring

Scoring starts at 100. Each error costs 12 points, each warning 4 and
each info finding 1, floored at 0. Grades: A ≥ 90, B ≥ 80, C ≥ 70,
D ≥ 60, F below 60. The release gate passes only when the score meets
`--min-score` (default 80) **and** there are no error findings, so one
dangerous tool cannot hide behind nine clean ones.

The bundled examples show both ends: the well-designed notes server
scores **100/100 (A, gate PASS)** with zero findings, while the risky
server scores **0/100 (F, gate FAIL)** with 11 errors and 17 warnings
across 4 tools.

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

Design reasoning, non-goals and extension points live in
[docs/design.md](docs/design.md).

## Project structure

```text
mcp-tool-contract-tester/
├── src/mcp_contract_tester/
│   ├── __init__.py      # public API exports and version
│   ├── core.py          # parsing, lint, scoring, validation, diff
│   ├── report.py        # console tables + self-contained HTML dashboard
│   ├── cli.py           # check / diff / validate-call, exit codes
│   └── __main__.py      # python -m mcp_contract_tester
├── tests/test_core.py   # 87 unittest cases, standard library only
├── examples/
│   ├── tools-good.json  # well-designed notes server (100/100)
│   ├── tools-risky.json # flawed server (0/100)
│   ├── tools-v2.json    # evolved contract for the diff demo
│   └── demo.py          # check + diff + validate-call walkthrough
├── assets/dashboard.svg # dashboard board
├── docs/design.md       # architecture and design decisions
├── pyproject.toml       # setuptools packaging, console script
└── ci/tests.yml         # CI workflow (Python 3.10 / 3.11 / 3.12)
```

## Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

87 tests cover payload parsing, every lint rule, safety guardrails,
scoring and grades, argument and result validation, contract diffing,
report rendering and CLI exit codes. The suite uses `unittest` so it runs
anywhere Python does, and also runs under `pytest` if you prefer it.

## Design decisions

- **Standard library only** — a CI checker should install instantly and
  add no supply-chain surface.
- **Findings carry fix hints** — every message says what to change, not
  just what is wrong.
- **Errors always fail the gate** — score alone never waves a dangerous
  tool through.
- **Diffing classifies impact** — breaking versus additive, with a semver
  recommendation, instead of a raw JSON diff.
- **Validation returns paths** — `filters.tags[1]` beats a bare boolean
  when debugging an agent trace.

## Roadmap

- Optional live-server mode that dumps `tools/list` over stdio, then runs
  the same checks.
- `outputSchema` linting and structured-result contract diffing.
- SARIF output for code-scanning dashboards.
- Config file for per-project rule severity overrides.
- Prompt and resource contract checks alongside tools.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). New rules need a test and a
finding-code table row; the standard-library-only rule is firm.

## License

MIT — see [LICENSE](LICENSE).

---

Built by **Faryal Anum, Software Engineer and Graphic Designer** —
trustworthy AI tooling, LLM testing and polished developer experience.
