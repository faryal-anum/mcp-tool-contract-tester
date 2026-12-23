# Changelog

All notable changes to this project are documented here. The format
follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the
project uses [semantic versioning](https://semver.org/).

## [1.0.0] - 2026-12-23

### Added

- `tools/list` payload parsing for three shapes: `{"tools": [...]}`,
  a bare list, and the JSON-RPC `{"result": {"tools": [...]}}` envelope.
- Schema lint: missing or short descriptions, invalid tool names,
  missing `inputSchema`, untyped or undocumented properties, required
  fields absent from properties, empty or duplicated enums, unbounded
  strings, and unset `additionalProperties`.
- Safety lint: destructive verbs without a confirmation or dry-run
  parameter, secret-like parameter names, file-path and URL parameters
  flagged for traversal and SSRF review, and annotation-hint consistency
  checks (`readOnlyHint`, `destructiveHint`, `idempotentHint`).
- Argument validation against `inputSchema` with structured, path-aware
  issues: types, required fields, enums, numeric bounds, string length
  and pattern, nested objects, array items, `additionalProperties`.
- Result validation for MCP content blocks (text, image, audio,
  resource, resource_link), `isError` handling and `structuredContent`.
- Contract snapshot diff with breaking versus non-breaking
  classification and a semantic-version bump recommendation.
- Scoring from 0 to 100 with an A to F grade and a configurable release
  gate for CI.
- CLI with `check`, `diff` and `validate-call` subcommands and documented
  exit codes (0 pass, 1 check failure, 2 usage or input error).
- Self-contained dark HTML dashboard report with score ring, severity
  bars, tool cards and a findings table; no external assets.
- Example servers (`tools-good.json`, `tools-risky.json`,
  `tools-v2.json`), a runnable demo, design notes and a dashboard board.
- Test suite of 87 unittest cases covering parsing, linting, safety,
  scoring, validation, diffing, reporting and the CLI.
