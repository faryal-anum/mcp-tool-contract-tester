"""Core contract checking for Model Context Protocol (MCP) tools.

The module is deliberately dependency free.  It understands the payload
shapes returned by an MCP ``tools/list`` call, lints tool schemas for
quality and safety problems, validates example calls and results against
those schemas, and diffs two snapshots of a tool list so breaking changes
are visible before they reach an AI agent in production.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable

__all__ = [
    "Change",
    "CheckReport",
    "DiffReport",
    "Finding",
    "ValidationIssue",
    "check_tools",
    "diff_tools",
    "grade_for_score",
    "lint_tools",
    "load_tools",
    "parse_tools",
    "validate_arguments",
    "validate_result",
]

NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
MIN_DESCRIPTION_LENGTH = 20

DESTRUCTIVE_VERBS = (
    "delete",
    "drop",
    "destroy",
    "wipe",
    "send",
    "payment",
    "transfer",
    "execute",
    "shell",
)
SECRET_MARKERS = ("password", "token", "api_key", "apikey", "secret", "credential")
CONFIRMATION_NAMES = {
    "confirm",
    "confirmed",
    "confirmation",
    "dry_run",
    "dryrun",
    "acknowledge",
    "acknowledged",
}
PATH_MARKERS = ("path", "filepath", "file_path", "filename", "directory", "folder")
URL_MARKERS = ("url", "uri", "endpoint", "webhook", "callback")
ANNOTATION_HINTS = ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")

SEVERITY_PENALTY = {"error": 12, "warning": 4, "info": 1}


# --------------------------------------------------------------------------
# Data types
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Finding:
    """One lint finding attached to a tool (or to the whole tool list)."""

    severity: str  # "error" | "warning" | "info"
    code: str
    tool: str
    message: str
    fix: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True)
class ValidationIssue:
    """One argument or result validation problem, with a JSON-style path."""

    path: str
    code: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass
class CheckReport:
    """Scored result of linting a complete tool list."""

    tool_count: int
    score: int
    grade: str
    passed: bool
    min_score: int
    findings: list[Finding] = field(default_factory=list)

    @property
    def counts(self) -> dict[str, int]:
        counts = {"error": 0, "warning": 0, "info": 0}
        for finding in self.findings:
            counts[finding.severity] = counts.get(finding.severity, 0) + 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_count": self.tool_count,
            "score": self.score,
            "grade": self.grade,
            "passed": self.passed,
            "min_score": self.min_score,
            "counts": self.counts,
            "findings": [finding.to_dict() for finding in self.findings],
        }


@dataclass(frozen=True)
class Change:
    """One difference between two tool-list snapshots."""

    kind: str
    tool: str
    detail: str
    breaking: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DiffReport:
    """Breaking-change analysis between two tool-list snapshots."""

    changes: list[Change] = field(default_factory=list)

    @property
    def breaking(self) -> list[Change]:
        return [change for change in self.changes if change.breaking]

    @property
    def non_breaking(self) -> list[Change]:
        return [change for change in self.changes if not change.breaking]

    @property
    def semver(self) -> str:
        """Recommended semantic-version bump: major, minor, patch or none."""
        if self.breaking:
            return "major"
        additive = {"tool_added", "param_added_optional", "enum_value_added",
                    "required_removed"}
        if any(change.kind in additive for change in self.changes):
            return "minor"
        if self.changes:
            return "patch"
        return "none"

    def to_dict(self) -> dict[str, Any]:
        return {
            "semver": self.semver,
            "breaking_count": len(self.breaking),
            "non_breaking_count": len(self.non_breaking),
            "changes": [change.to_dict() for change in self.changes],
        }


# --------------------------------------------------------------------------
# Loading tools/list payloads
# --------------------------------------------------------------------------


def parse_tools(payload: Any) -> list[dict[str, Any]]:
    """Extract the tool list from any common MCP ``tools/list`` shape.

    Accepted shapes::

        {"tools": [ ... ]}
        [ ... ]                                  (bare list)
        {"result": {"tools": [ ... ]}}           (JSON-RPC envelope)
        {"jsonrpc": "2.0", "id": 1, "result": {"tools": [ ... ]}}

    Raises ``ValueError`` with a readable message for anything else.
    """
    if isinstance(payload, list):
        tools = payload
    elif isinstance(payload, dict):
        if isinstance(payload.get("tools"), list):
            tools = payload["tools"]
        elif isinstance(payload.get("result"), dict) and isinstance(
            payload["result"].get("tools"), list
        ):
            tools = payload["result"]["tools"]
        else:
            raise ValueError(
                "payload has no 'tools' list; expected {'tools': [...]}, "
                "a bare list, or {'result': {'tools': [...]}}"
            )
    else:
        raise ValueError(f"expected a JSON object or list, got {type(payload).__name__}")

    for index, tool in enumerate(tools):
        if not isinstance(tool, dict):
            raise ValueError(f"tool at index {index} is not a JSON object")
    return list(tools)


def load_tools(path: str | Path) -> list[dict[str, Any]]:
    """Load and parse a ``tools/list`` payload from a JSON file."""
    text = Path(path).read_text(encoding="utf-8")
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} is not valid JSON: {exc}") from exc
    return parse_tools(payload)


# --------------------------------------------------------------------------
# Schema and safety lint
# --------------------------------------------------------------------------


def _properties(schema: dict[str, Any]) -> dict[str, Any]:
    props = schema.get("properties")
    return props if isinstance(props, dict) else {}


def _required(schema: dict[str, Any]) -> list[str]:
    required = schema.get("required")
    if isinstance(required, list):
        return [item for item in required if isinstance(item, str)]
    return []


def _lint_property(
    tool_name: str,
    prop_name: str,
    prop_schema: Any,
    path: str,
    findings: list[Finding],
) -> None:
    if not isinstance(prop_schema, dict):
        findings.append(Finding(
            "error", "PROP_SCHEMA_NOT_OBJECT", tool_name,
            f"Property '{path}' schema is not a JSON object.",
            "Give every property a JSON Schema object, for example "
            '{"type": "string", "description": "..."}.',
        ))
        return

    if "type" not in prop_schema and "enum" not in prop_schema and "$ref" not in prop_schema:
        findings.append(Finding(
            "warning", "PROP_NO_TYPE", tool_name,
            f"Property '{path}' declares no type, so agents must guess its shape.",
            "Add an explicit JSON Schema 'type' such as string, integer or boolean.",
        ))

    description = prop_schema.get("description")
    if not isinstance(description, str) or not description.strip():
        findings.append(Finding(
            "warning", "PROP_NO_DESCRIPTION", tool_name,
            f"Property '{path}' has no description for the model to read.",
            "Describe what the value means, its units and any format expectations.",
        ))

    enum = prop_schema.get("enum")
    if enum is not None:
        if not isinstance(enum, list) or len(enum) == 0:
            findings.append(Finding(
                "error", "ENUM_EMPTY", tool_name,
                f"Property '{path}' declares an empty enum, so no value is valid.",
                "List at least one allowed value, or remove the enum.",
            ))
        elif len({json.dumps(value, sort_keys=True) for value in enum}) != len(enum):
            findings.append(Finding(
                "warning", "ENUM_DUPLICATE", tool_name,
                f"Property '{path}' enum contains duplicate values.",
                "Remove the duplicated enum entries.",
            ))

    if prop_schema.get("type") == "string" and not any(
        key in prop_schema for key in ("maxLength", "pattern", "enum", "format")
    ):
        findings.append(Finding(
            "warning", "UNBOUNDED_STRING", tool_name,
            f"String property '{path}' has no maxLength, pattern or enum bound.",
            "Bound the string with maxLength, a pattern, or an enum of allowed values.",
        ))

    # Safety review flags apply at every nesting level.
    lowered = prop_name.lower()
    if any(marker in lowered for marker in SECRET_MARKERS):
        findings.append(Finding(
            "error", "SECRET_PARAMETER", tool_name,
            f"Property '{path}' looks like a secret and would pass through the model.",
            "Keep credentials server-side; never accept passwords, tokens or API keys "
            "as tool arguments.",
        ))
    if any(marker in lowered for marker in PATH_MARKERS):
        findings.append(Finding(
            "warning", "PATH_PARAMETER_REVIEW", tool_name,
            f"Property '{path}' accepts a file path and needs traversal review.",
            "Resolve the path against an allow-listed base directory and reject '..' "
            "segments before touching the file system.",
        ))
    if any(marker in lowered for marker in URL_MARKERS):
        findings.append(Finding(
            "warning", "URL_PARAMETER_REVIEW", tool_name,
            f"Property '{path}' accepts a URL and needs SSRF review.",
            "Allow-list schemes and hosts, and block private or loopback addresses "
            "before fetching.",
        ))

    # Recurse into nested objects and array items.
    if prop_schema.get("type") == "object" or "properties" in prop_schema:
        for child_name, child_schema in _properties(prop_schema).items():
            _lint_property(tool_name, child_name, child_schema,
                           f"{path}.{child_name}", findings)
    items = prop_schema.get("items")
    if isinstance(items, dict):
        _lint_property(tool_name, prop_name, items, f"{path}[]", findings)


def _destructive_verb(tool: dict[str, Any]) -> str | None:
    haystack = f"{tool.get('name', '')} {tool.get('description', '')}".lower()
    words = set(re.split(r"[^a-z]+", haystack))
    for verb in DESTRUCTIVE_VERBS:
        if verb in words or verb in str(tool.get("name", "")).lower():
            return verb
    return None


def _has_confirmation(schema: dict[str, Any]) -> bool:
    for name, prop in _properties(schema).items():
        if name.lower() in CONFIRMATION_NAMES:
            return True
        if isinstance(prop, dict):
            description = str(prop.get("description", "")).lower()
            if "confirm" in description or "dry run" in description or "dry-run" in description:
                return True
    return False


def _lint_tool(tool: dict[str, Any], findings: list[Finding]) -> None:
    raw_name = tool.get("name")
    name = raw_name if isinstance(raw_name, str) and raw_name else "<unnamed>"

    if not isinstance(raw_name, str) or not NAME_PATTERN.match(raw_name):
        findings.append(Finding(
            "error", "INVALID_NAME", name,
            f"Tool name {raw_name!r} is not a valid snake_case identifier.",
            "Use a lowercase snake_case name starting with a letter, "
            "for example 'search_notes'.",
        ))

    description = tool.get("description")
    if not isinstance(description, str) or not description.strip():
        findings.append(Finding(
            "error", "MISSING_DESCRIPTION", name,
            "Tool has no description, so the model cannot tell when to call it.",
            "Write one or two sentences covering what the tool does, when to use "
            "it, and what it returns.",
        ))
    elif len(description.strip()) < MIN_DESCRIPTION_LENGTH:
        findings.append(Finding(
            "warning", "SHORT_DESCRIPTION", name,
            f"Tool description is only {len(description.strip())} characters long.",
            "Expand the description: purpose, when to use it, and the return shape.",
        ))

    schema = tool.get("inputSchema")
    if not isinstance(schema, dict):
        findings.append(Finding(
            "error", "MISSING_INPUT_SCHEMA", name,
            "Tool declares no inputSchema object.",
            'Add an inputSchema such as {"type": "object", "properties": {...}, '
            '"required": [...], "additionalProperties": false}.',
        ))
        schema = {}
    else:
        if schema.get("type") != "object":
            findings.append(Finding(
                "warning", "INPUT_SCHEMA_TYPE", name,
                "inputSchema type is not 'object'.",
                "MCP tool inputs are objects; set \"type\": \"object\".",
            ))
        if "additionalProperties" not in schema:
            findings.append(Finding(
                "warning", "ADDITIONAL_PROPERTIES_UNSET", name,
                "inputSchema does not set additionalProperties, so unknown "
                "arguments are silently accepted.",
                "Set \"additionalProperties\": false so misspelled arguments fail fast.",
            ))

    properties = _properties(schema)
    for required_name in _required(schema):
        if required_name not in properties:
            findings.append(Finding(
                "error", "REQUIRED_NOT_IN_PROPERTIES", name,
                f"Required field '{required_name}' is not declared in properties.",
                "Declare the field in properties or remove it from required.",
            ))

    for prop_name, prop_schema in properties.items():
        _lint_property(name, prop_name, prop_schema, prop_name, findings)

    annotations = tool.get("annotations")
    if annotations is not None and not isinstance(annotations, dict):
        findings.append(Finding(
            "warning", "ANNOTATIONS_NOT_OBJECT", name,
            "annotations is not a JSON object.",
            "Use an object with boolean readOnlyHint, destructiveHint and "
            "idempotentHint values.",
        ))
        annotations = {}
    annotations = annotations if isinstance(annotations, dict) else {}

    for hint in ANNOTATION_HINTS:
        if hint in annotations and not isinstance(annotations[hint], bool):
            findings.append(Finding(
                "warning", "ANNOTATION_NOT_BOOLEAN", name,
                f"Annotation {hint} is not a boolean.",
                f"Set {hint} to true or false.",
            ))

    read_only = annotations.get("readOnlyHint") is True
    destructive_hint = annotations.get("destructiveHint") is True
    verb = _destructive_verb(tool)

    if read_only and destructive_hint:
        findings.append(Finding(
            "error", "ANNOTATION_CONFLICT", name,
            "Tool claims readOnlyHint and destructiveHint at the same time.",
            "Pick one: a read-only tool cannot also be destructive.",
        ))
    if read_only and verb:
        findings.append(Finding(
            "error", "READONLY_BUT_DESTRUCTIVE", name,
            f"Tool is annotated read-only but its name or description says '{verb}'.",
            "Remove readOnlyHint, or rename and re-scope the tool so it truly "
            "only reads.",
        ))
    if verb and annotations.get("destructiveHint") is False:
        findings.append(Finding(
            "warning", "DESTRUCTIVE_HINT_FALSE", name,
            f"Tool mentions '{verb}' but destructiveHint is false.",
            "Set destructiveHint to true so clients can ask the user first.",
        ))
    if verb and not read_only:
        guarded = _has_confirmation(schema) or destructive_hint
        if not guarded:
            findings.append(Finding(
                "error", "DESTRUCTIVE_WITHOUT_CONFIRMATION", name,
                f"Tool can '{verb}' but has no confirmation or dry-run parameter "
                "and no destructiveHint annotation.",
                "Add a required boolean 'confirm' parameter (or a dry_run mode) "
                "and set destructiveHint to true.",
            ))


def lint_tools(tools: Iterable[dict[str, Any]]) -> list[Finding]:
    """Run every schema and safety check over a tool list."""
    tools = list(tools)
    findings: list[Finding] = []

    if not tools:
        findings.append(Finding(
            "error", "EMPTY_TOOL_LIST", "<server>",
            "The server exposes no tools at all.",
            "Publish at least one tool, or check that tools/list is wired up.",
        ))
        return findings

    seen: set[str] = set()
    for tool in tools:
        name = tool.get("name")
        if isinstance(name, str):
            if name in seen:
                findings.append(Finding(
                    "error", "DUPLICATE_TOOL_NAME", name,
                    f"Tool name '{name}' is declared more than once.",
                    "Rename one of the tools; agents address tools by name.",
                ))
            seen.add(name)
        _lint_tool(tool, findings)
    return findings


def grade_for_score(score: int) -> str:
    """Map a 0-100 score to a letter grade from A to F."""
    if score >= 90:
        return "A"
    if score >= 80:
        return "B"
    if score >= 70:
        return "C"
    if score >= 60:
        return "D"
    return "F"


def check_tools(
    tools: Iterable[dict[str, Any]], min_score: int = 80
) -> CheckReport:
    """Lint a tool list and score it against a release-gate threshold.

    Scoring starts at 100.  Each error costs 12 points, each warning 4 and
    each info finding 1, floored at 0.  The gate passes when the score is
    at or above ``min_score`` and there are no error findings.
    """
    tools = list(tools)
    findings = lint_tools(tools)
    penalty = sum(SEVERITY_PENALTY.get(f.severity, 1) for f in findings)
    score = max(0, 100 - penalty)
    has_error = any(f.severity == "error" for f in findings)
    return CheckReport(
        tool_count=len(tools),
        score=score,
        grade=grade_for_score(score),
        passed=score >= min_score and not has_error,
        min_score=min_score,
        findings=findings,
    )


# --------------------------------------------------------------------------
# Argument validation against inputSchema
# --------------------------------------------------------------------------


def _type_matches(expected: str, value: Any) -> bool:
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "null":
        return value is None
    return True  # Unknown schema types are not second-guessed.


def _validate_value(
    schema: dict[str, Any], value: Any, path: str, issues: list[ValidationIssue]
) -> None:
    expected = schema.get("type")
    if isinstance(expected, str) and not _type_matches(expected, value):
        issues.append(ValidationIssue(
            path, "TYPE_MISMATCH",
            f"expected {expected}, got {type(value).__name__}",
        ))
        return

    if "enum" in schema and isinstance(schema["enum"], list):
        if value not in schema["enum"]:
            issues.append(ValidationIssue(
                path, "ENUM_MISMATCH",
                f"value {value!r} is not one of {schema['enum']!r}",
            ))

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(schema.get("minimum"), (int, float)) and value < schema["minimum"]:
            issues.append(ValidationIssue(
                path, "BELOW_MINIMUM",
                f"value {value} is below minimum {schema['minimum']}",
            ))
        if isinstance(schema.get("maximum"), (int, float)) and value > schema["maximum"]:
            issues.append(ValidationIssue(
                path, "ABOVE_MAXIMUM",
                f"value {value} is above maximum {schema['maximum']}",
            ))

    if isinstance(value, str):
        if isinstance(schema.get("minLength"), int) and len(value) < schema["minLength"]:
            issues.append(ValidationIssue(
                path, "TOO_SHORT",
                f"length {len(value)} is below minLength {schema['minLength']}",
            ))
        if isinstance(schema.get("maxLength"), int) and len(value) > schema["maxLength"]:
            issues.append(ValidationIssue(
                path, "TOO_LONG",
                f"length {len(value)} exceeds maxLength {schema['maxLength']}",
            ))
        pattern = schema.get("pattern")
        if isinstance(pattern, str):
            try:
                if not re.search(pattern, value):
                    issues.append(ValidationIssue(
                        path, "PATTERN_MISMATCH",
                        f"value {value!r} does not match pattern {pattern!r}",
                    ))
            except re.error:
                issues.append(ValidationIssue(
                    path, "INVALID_PATTERN",
                    f"schema pattern {pattern!r} is not a valid regular expression",
                ))

    if isinstance(value, list):
        items = schema.get("items")
        if isinstance(items, dict):
            for index, item in enumerate(value):
                _validate_value(items, item, f"{path}[{index}]", issues)
        if isinstance(schema.get("minItems"), int) and len(value) < schema["minItems"]:
            issues.append(ValidationIssue(
                path, "TOO_FEW_ITEMS",
                f"{len(value)} items is below minItems {schema['minItems']}",
            ))
        if isinstance(schema.get("maxItems"), int) and len(value) > schema["maxItems"]:
            issues.append(ValidationIssue(
                path, "TOO_MANY_ITEMS",
                f"{len(value)} items exceeds maxItems {schema['maxItems']}",
            ))

    if isinstance(value, dict):
        properties = _properties(schema)
        for required_name in _required(schema):
            if required_name not in value:
                issues.append(ValidationIssue(
                    f"{path}.{required_name}" if path != "$" else required_name,
                    "MISSING_REQUIRED",
                    f"required argument '{required_name}' is missing",
                ))
        for key, item in value.items():
            child_path = f"{path}.{key}" if path != "$" else key
            if key in properties and isinstance(properties[key], dict):
                _validate_value(properties[key], item, child_path, issues)
            elif key not in properties and schema.get("additionalProperties") is False:
                issues.append(ValidationIssue(
                    child_path, "ADDITIONAL_PROPERTY",
                    f"argument '{key}' is not declared in the schema",
                ))


def validate_arguments(
    tool_or_schema: dict[str, Any], arguments: Any
) -> list[ValidationIssue]:
    """Validate one tool call's arguments against the tool's inputSchema.

    ``tool_or_schema`` may be a full tool object (its ``inputSchema`` is
    used) or a bare JSON Schema object.  An empty list means the call is
    valid.  Issue paths look like ``limit``, ``filters.tags[1]`` or
    ``address.city``.
    """
    if isinstance(tool_or_schema.get("inputSchema"), dict):
        schema = tool_or_schema["inputSchema"]
    else:
        schema = tool_or_schema
    issues: list[ValidationIssue] = []
    if not isinstance(arguments, dict):
        return [ValidationIssue(
            "$", "TYPE_MISMATCH",
            f"arguments must be a JSON object, got {type(arguments).__name__}",
        )]
    _validate_value(schema, arguments, "$", issues)
    return issues


# --------------------------------------------------------------------------
# Result validation
# --------------------------------------------------------------------------

_CONTENT_TYPES = {"text", "image", "audio", "resource", "resource_link"}


def validate_result(
    result: Any, expected_structured_type: str | None = None
) -> list[ValidationIssue]:
    """Validate an MCP tool result payload.

    Checks the ``content`` block list (text, image, audio, resource and
    resource_link blocks), the ``isError`` flag, and that
    ``structuredContent`` is a JSON object, optionally of an expected
    shape.  A JSON-RPC ``{"result": ...}`` envelope is unwrapped.
    """
    issues: list[ValidationIssue] = []
    if isinstance(result, dict) and isinstance(result.get("result"), dict) \
            and "content" not in result:
        result = result["result"]
    if not isinstance(result, dict):
        return [ValidationIssue(
            "$", "TYPE_MISMATCH",
            f"result must be a JSON object, got {type(result).__name__}",
        )]

    is_error = result.get("isError", False)
    if "isError" in result and not isinstance(is_error, bool):
        issues.append(ValidationIssue(
            "isError", "TYPE_MISMATCH", "isError must be a boolean",
        ))
        is_error = False

    content = result.get("content")
    if content is None:
        if "structuredContent" not in result:
            issues.append(ValidationIssue(
                "content", "MISSING_CONTENT",
                "result has neither content blocks nor structuredContent",
            ))
        content = []
    if not isinstance(content, list):
        issues.append(ValidationIssue(
            "content", "TYPE_MISMATCH", "content must be a list of blocks",
        ))
        content = []

    if is_error and not content:
        issues.append(ValidationIssue(
            "content", "ERROR_WITHOUT_MESSAGE",
            "isError is true but no content block explains the failure",
        ))

    for index, block in enumerate(content):
        path = f"content[{index}]"
        if not isinstance(block, dict):
            issues.append(ValidationIssue(
                path, "TYPE_MISMATCH", "content block must be a JSON object",
            ))
            continue
        block_type = block.get("type")
        if block_type not in _CONTENT_TYPES:
            issues.append(ValidationIssue(
                f"{path}.type", "UNKNOWN_CONTENT_TYPE",
                f"unknown content block type {block_type!r}",
            ))
            continue
        if block_type == "text" and not isinstance(block.get("text"), str):
            issues.append(ValidationIssue(
                f"{path}.text", "MISSING_TEXT",
                "text block must carry a string 'text' field",
            ))
        if block_type in ("image", "audio"):
            if not isinstance(block.get("data"), str) or not block["data"]:
                issues.append(ValidationIssue(
                    f"{path}.data", "MISSING_DATA",
                    f"{block_type} block must carry base64 'data'",
                ))
            if not isinstance(block.get("mimeType"), str) or not block["mimeType"]:
                issues.append(ValidationIssue(
                    f"{path}.mimeType", "MISSING_MIME_TYPE",
                    f"{block_type} block must declare a mimeType",
                ))
        if block_type == "resource":
            resource = block.get("resource")
            if not isinstance(resource, dict) or not isinstance(resource.get("uri"), str):
                issues.append(ValidationIssue(
                    f"{path}.resource.uri", "MISSING_URI",
                    "resource block must carry a resource object with a uri",
                ))
            elif "text" not in resource and "blob" not in resource:
                issues.append(ValidationIssue(
                    f"{path}.resource", "MISSING_RESOURCE_BODY",
                    "resource must carry either 'text' or 'blob'",
                ))
        if block_type == "resource_link" and not isinstance(block.get("uri"), str):
            issues.append(ValidationIssue(
                f"{path}.uri", "MISSING_URI",
                "resource_link block must carry a uri",
            ))

    if "structuredContent" in result:
        structured = result["structuredContent"]
        if not isinstance(structured, dict):
            issues.append(ValidationIssue(
                "structuredContent", "TYPE_MISMATCH",
                "structuredContent must be a JSON object",
            ))
        elif expected_structured_type is not None:
            # The expected type names a required top-level key whose value
            # type is checked when written as "key:type", e.g. "count:integer".
            if ":" in expected_structured_type:
                key, _, wanted = expected_structured_type.partition(":")
                if key not in structured:
                    issues.append(ValidationIssue(
                        f"structuredContent.{key}", "MISSING_REQUIRED",
                        f"structuredContent is missing '{key}'",
                    ))
                elif not _type_matches(wanted, structured[key]):
                    issues.append(ValidationIssue(
                        f"structuredContent.{key}", "TYPE_MISMATCH",
                        f"expected {wanted}, got {type(structured[key]).__name__}",
                    ))
    elif expected_structured_type is not None:
        issues.append(ValidationIssue(
            "structuredContent", "MISSING_STRUCTURED_CONTENT",
            "expected structuredContent but the result has none",
        ))

    return issues


# --------------------------------------------------------------------------
# Contract snapshot diff
# --------------------------------------------------------------------------


def _by_name(tools: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        tool["name"]: tool
        for tool in tools
        if isinstance(tool.get("name"), str)
    }


def _schema_of(tool: dict[str, Any]) -> dict[str, Any]:
    schema = tool.get("inputSchema")
    return schema if isinstance(schema, dict) else {}


def diff_tools(
    old_tools: Iterable[dict[str, Any]], new_tools: Iterable[dict[str, Any]]
) -> DiffReport:
    """Diff two tool-list snapshots and classify every change.

    Breaking: a tool or parameter disappears, a parameter changes type, a
    new required parameter appears, an existing parameter becomes
    required, or an enum value is removed.  Everything else (added tools,
    added optional parameters, added enum values, description edits) is
    non-breaking.  The report recommends a semver bump.
    """
    old_by_name = _by_name(old_tools)
    new_by_name = _by_name(new_tools)
    changes: list[Change] = []

    for name in sorted(old_by_name.keys() - new_by_name.keys()):
        changes.append(Change(
            "tool_removed", name,
            f"Tool '{name}' was removed; agents calling it will fail.", True,
        ))
    for name in sorted(new_by_name.keys() - old_by_name.keys()):
        changes.append(Change(
            "tool_added", name, f"Tool '{name}' was added.", False,
        ))

    for name in sorted(old_by_name.keys() & new_by_name.keys()):
        old_tool, new_tool = old_by_name[name], new_by_name[name]
        if old_tool.get("description") != new_tool.get("description"):
            changes.append(Change(
                "description_changed", name,
                f"Description of '{name}' changed.", False,
            ))

        old_schema, new_schema = _schema_of(old_tool), _schema_of(new_tool)
        old_props, new_props = _properties(old_schema), _properties(new_schema)
        old_required = set(_required(old_schema))
        new_required = set(_required(new_schema))

        for param in sorted(old_props.keys() - new_props.keys()):
            changes.append(Change(
                "param_removed", name,
                f"Parameter '{param}' was removed from '{name}'.", True,
            ))
        for param in sorted(new_props.keys() - old_props.keys()):
            if param in new_required:
                changes.append(Change(
                    "param_added_required", name,
                    f"New required parameter '{param}' on '{name}'; existing "
                    "calls do not send it.", True,
                ))
            else:
                changes.append(Change(
                    "param_added_optional", name,
                    f"Optional parameter '{param}' was added to '{name}'.", False,
                ))

        for param in sorted(old_props.keys() & new_props.keys()):
            old_prop = old_props[param] if isinstance(old_props[param], dict) else {}
            new_prop = new_props[param] if isinstance(new_props[param], dict) else {}

            if old_prop.get("type") != new_prop.get("type"):
                changes.append(Change(
                    "param_type_changed", name,
                    f"Parameter '{param}' on '{name}' changed type from "
                    f"{old_prop.get('type')!r} to {new_prop.get('type')!r}.", True,
                ))

            old_enum = old_prop.get("enum")
            new_enum = new_prop.get("enum")
            if isinstance(old_enum, list) and isinstance(new_enum, list):
                for value in old_enum:
                    if value not in new_enum:
                        changes.append(Change(
                            "enum_value_removed", name,
                            f"Enum value {value!r} was removed from '{param}' "
                            f"on '{name}'.", True,
                        ))
                for value in new_enum:
                    if value not in old_enum:
                        changes.append(Change(
                            "enum_value_added", name,
                            f"Enum value {value!r} was added to '{param}' "
                            f"on '{name}'.", False,
                        ))

            if param not in old_required and param in new_required:
                changes.append(Change(
                    "required_added", name,
                    f"Parameter '{param}' on '{name}' became required.", True,
                ))
            elif param in old_required and param not in new_required:
                changes.append(Change(
                    "required_removed", name,
                    f"Parameter '{param}' on '{name}' is no longer required.",
                    False,
                ))

    return DiffReport(changes=changes)
