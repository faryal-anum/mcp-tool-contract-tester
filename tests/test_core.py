"""Test suite for the MCP tool contract tester (unittest, stdlib only)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from mcp_contract_tester import (  # noqa: E402
    check_tools,
    diff_tools,
    grade_for_score,
    lint_tools,
    load_tools,
    parse_tools,
    render_console,
    render_diff_console,
    render_html,
    validate_arguments,
    validate_result,
)
from mcp_contract_tester.cli import main as cli_main  # noqa: E402

EXAMPLES = ROOT / "examples"


def clean_tool(name="search_notes", **overrides):
    tool = {
        "name": name,
        "description": "Search notes by keyword and return matching titles.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Keyword to search for.",
                    "maxLength": 200,
                }
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
    }
    tool.update(overrides)
    return tool


def codes(findings):
    return {finding.code for finding in findings}


class ParseToolsTests(unittest.TestCase):
    def test_tools_key_shape(self):
        self.assertEqual(len(parse_tools({"tools": [clean_tool()]})), 1)

    def test_bare_list_shape(self):
        self.assertEqual(len(parse_tools([clean_tool(), clean_tool("a_tool")])), 2)

    def test_result_envelope_shape(self):
        payload = {"jsonrpc": "2.0", "id": 1, "result": {"tools": [clean_tool()]}}
        self.assertEqual(parse_tools(payload)[0]["name"], "search_notes")

    def test_invalid_shape_raises(self):
        with self.assertRaises(ValueError):
            parse_tools({"nope": []})

    def test_non_object_tool_raises(self):
        with self.assertRaises(ValueError):
            parse_tools({"tools": ["search_notes"]})

    def test_scalar_payload_raises(self):
        with self.assertRaises(ValueError):
            parse_tools(42)

    def test_load_tools_from_file(self):
        tools = load_tools(EXAMPLES / "tools-good.json")
        self.assertEqual([t["name"] for t in tools],
                         ["search_notes", "create_note", "delete_note"])

    def test_load_tools_invalid_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_tools(bad)


class SchemaLintTests(unittest.TestCase):
    def test_clean_tool_has_no_findings(self):
        self.assertEqual(lint_tools([clean_tool()]), [])

    def test_missing_description_is_error(self):
        tool = clean_tool()
        del tool["description"]
        findings = lint_tools([tool])
        self.assertIn("MISSING_DESCRIPTION", codes(findings))

    def test_short_description_warns(self):
        findings = lint_tools([clean_tool(description="Search.")])
        self.assertIn("SHORT_DESCRIPTION", codes(findings))

    def test_invalid_name_is_error(self):
        findings = lint_tools([clean_tool(name="Search Notes!")])
        self.assertIn("INVALID_NAME", codes(findings))

    def test_missing_input_schema_is_error(self):
        tool = clean_tool()
        del tool["inputSchema"]
        self.assertIn("MISSING_INPUT_SCHEMA", codes(lint_tools([tool])))

    def test_property_without_type_warns(self):
        tool = clean_tool()
        tool["inputSchema"]["properties"]["query"] = {"description": "Keyword."}
        self.assertIn("PROP_NO_TYPE", codes(lint_tools([tool])))

    def test_property_without_description_warns(self):
        tool = clean_tool()
        tool["inputSchema"]["properties"]["query"] = {
            "type": "string", "maxLength": 10}
        self.assertIn("PROP_NO_DESCRIPTION", codes(lint_tools([tool])))

    def test_required_not_in_properties_is_error(self):
        tool = clean_tool()
        tool["inputSchema"]["required"] = ["query", "ghost"]
        self.assertIn("REQUIRED_NOT_IN_PROPERTIES", codes(lint_tools([tool])))

    def test_empty_enum_is_error(self):
        tool = clean_tool()
        tool["inputSchema"]["properties"]["query"]["enum"] = []
        self.assertIn("ENUM_EMPTY", codes(lint_tools([tool])))

    def test_duplicate_enum_warns(self):
        tool = clean_tool()
        tool["inputSchema"]["properties"]["query"]["enum"] = ["a", "b", "a"]
        self.assertIn("ENUM_DUPLICATE", codes(lint_tools([tool])))

    def test_unbounded_string_warns(self):
        tool = clean_tool()
        del tool["inputSchema"]["properties"]["query"]["maxLength"]
        self.assertIn("UNBOUNDED_STRING", codes(lint_tools([tool])))

    def test_pattern_bounds_string(self):
        tool = clean_tool()
        prop = tool["inputSchema"]["properties"]["query"]
        del prop["maxLength"]
        prop["pattern"] = "^[a-z]+$"
        self.assertNotIn("UNBOUNDED_STRING", codes(lint_tools([tool])))

    def test_additional_properties_unset_warns(self):
        tool = clean_tool()
        del tool["inputSchema"]["additionalProperties"]
        self.assertIn("ADDITIONAL_PROPERTIES_UNSET", codes(lint_tools([tool])))

    def test_duplicate_tool_name_is_error(self):
        findings = lint_tools([clean_tool(), clean_tool()])
        self.assertIn("DUPLICATE_TOOL_NAME", codes(findings))

    def test_empty_tool_list_is_error(self):
        findings = lint_tools([])
        self.assertEqual(codes(findings), {"EMPTY_TOOL_LIST"})

    def test_nested_property_linted(self):
        tool = clean_tool()
        tool["inputSchema"]["properties"]["filters"] = {
            "type": "object",
            "description": "Optional filters.",
            "properties": {"tag": {"type": "string"}},
        }
        findings = lint_tools([tool])
        self.assertIn("PROP_NO_DESCRIPTION", codes(findings))
        self.assertTrue(any("filters.tag" in f.message for f in findings))


class SafetyLintTests(unittest.TestCase):
    def destructive_tool(self, **overrides):
        tool = clean_tool(
            name="delete_note",
            description="Permanently delete one note by its identifier.",
            annotations={"readOnlyHint": False, "destructiveHint": False},
        )
        tool.update(overrides)
        return tool

    def test_destructive_without_confirmation_is_error(self):
        findings = lint_tools([self.destructive_tool()])
        self.assertIn("DESTRUCTIVE_WITHOUT_CONFIRMATION", codes(findings))

    def test_confirmation_parameter_guards_destructive_tool(self):
        tool = self.destructive_tool()
        tool["inputSchema"]["properties"]["confirm"] = {
            "type": "boolean", "description": "Confirm the deletion."}
        self.assertNotIn("DESTRUCTIVE_WITHOUT_CONFIRMATION",
                         codes(lint_tools([tool])))

    def test_destructive_hint_guards_destructive_tool(self):
        tool = self.destructive_tool(
            annotations={"readOnlyHint": False, "destructiveHint": True})
        self.assertNotIn("DESTRUCTIVE_WITHOUT_CONFIRMATION",
                         codes(lint_tools([tool])))

    def test_send_verb_needs_guard(self):
        tool = clean_tool(name="send_message",
                          description="Send a message to the selected channel now.",
                          annotations={})
        self.assertIn("DESTRUCTIVE_WITHOUT_CONFIRMATION", codes(lint_tools([tool])))

    def test_secret_parameter_is_error(self):
        tool = clean_tool()
        tool["inputSchema"]["properties"]["api_key"] = {
            "type": "string", "description": "Key.", "maxLength": 64}
        self.assertIn("SECRET_PARAMETER", codes(lint_tools([tool])))

    def test_password_parameter_is_error(self):
        tool = clean_tool()
        tool["inputSchema"]["properties"]["password"] = {
            "type": "string", "description": "Password.", "maxLength": 64}
        self.assertIn("SECRET_PARAMETER", codes(lint_tools([tool])))

    def test_path_parameter_flagged_for_review(self):
        tool = clean_tool()
        tool["inputSchema"]["properties"]["file_path"] = {
            "type": "string", "description": "Where to read.", "maxLength": 255}
        self.assertIn("PATH_PARAMETER_REVIEW", codes(lint_tools([tool])))

    def test_url_parameter_flagged_for_review(self):
        tool = clean_tool()
        tool["inputSchema"]["properties"]["webhook_url"] = {
            "type": "string", "description": "Callback target.", "maxLength": 255}
        self.assertIn("URL_PARAMETER_REVIEW", codes(lint_tools([tool])))

    def test_readonly_and_destructive_conflict(self):
        tool = clean_tool(annotations={"readOnlyHint": True,
                                       "destructiveHint": True})
        self.assertIn("ANNOTATION_CONFLICT", codes(lint_tools([tool])))

    def test_readonly_but_destructive_verb(self):
        tool = clean_tool(name="delete_note",
                          description="Delete a note permanently and forever.",
                          annotations={"readOnlyHint": True})
        self.assertIn("READONLY_BUT_DESTRUCTIVE", codes(lint_tools([tool])))

    def test_non_boolean_annotation_warns(self):
        tool = clean_tool(annotations={"readOnlyHint": "yes"})
        self.assertIn("ANNOTATION_NOT_BOOLEAN", codes(lint_tools([tool])))


class ScoringTests(unittest.TestCase):
    def test_good_example_scores_100(self):
        report = check_tools(load_tools(EXAMPLES / "tools-good.json"))
        self.assertEqual(report.score, 100)
        self.assertEqual(report.grade, "A")
        self.assertTrue(report.passed)

    def test_risky_example_fails_gate(self):
        report = check_tools(load_tools(EXAMPLES / "tools-risky.json"))
        self.assertFalse(report.passed)
        self.assertEqual(report.grade, "F")
        self.assertGreater(report.counts["error"], 0)

    def test_error_blocks_gate_even_with_low_threshold(self):
        tool = clean_tool()
        del tool["description"]
        report = check_tools([tool], min_score=0)
        self.assertFalse(report.passed)

    def test_grade_boundaries(self):
        self.assertEqual(grade_for_score(90), "A")
        self.assertEqual(grade_for_score(89), "B")
        self.assertEqual(grade_for_score(70), "C")
        self.assertEqual(grade_for_score(60), "D")
        self.assertEqual(grade_for_score(59), "F")

    def test_report_to_dict_is_json_serialisable(self):
        report = check_tools([clean_tool()])
        json.dumps(report.to_dict())


class ArgumentValidationTests(unittest.TestCase):
    def setUp(self):
        self.tool = {
            "name": "create_note",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "minLength": 1, "maxLength": 10,
                              "pattern": "^[A-Z]"},
                    "priority": {"type": "integer", "minimum": 1, "maximum": 5},
                    "score": {"type": "number"},
                    "pinned": {"type": "boolean"},
                    "visibility": {"type": "string", "enum": ["private", "shared"]},
                    "tags": {"type": "array", "items": {"type": "string"}},
                    "meta": {
                        "type": "object",
                        "properties": {"owner": {"type": "string"}},
                        "required": ["owner"],
                        "additionalProperties": False,
                    },
                },
                "required": ["title"],
                "additionalProperties": False,
            },
        }

    def issue_codes(self, args):
        return {issue.code for issue in validate_arguments(self.tool, args)}

    def test_valid_arguments_pass(self):
        args = {"title": "Roadmap", "priority": 3, "pinned": True,
                "visibility": "private", "tags": ["a"], "meta": {"owner": "me"}}
        self.assertEqual(validate_arguments(self.tool, args), [])

    def test_missing_required(self):
        self.assertIn("MISSING_REQUIRED", self.issue_codes({}))

    def test_type_mismatch(self):
        self.assertIn("TYPE_MISMATCH",
                      self.issue_codes({"title": "Ok", "priority": "high"}))

    def test_boolean_is_not_integer(self):
        self.assertIn("TYPE_MISMATCH",
                      self.issue_codes({"title": "Ok", "priority": True}))

    def test_enum_mismatch(self):
        self.assertIn("ENUM_MISMATCH",
                      self.issue_codes({"title": "Ok", "visibility": "public"}))

    def test_below_minimum_and_above_maximum(self):
        self.assertIn("BELOW_MINIMUM",
                      self.issue_codes({"title": "Ok", "priority": 0}))
        self.assertIn("ABOVE_MAXIMUM",
                      self.issue_codes({"title": "Ok", "priority": 9}))

    def test_string_length_bounds(self):
        self.assertIn("TOO_SHORT", self.issue_codes({"title": ""}))
        self.assertIn("TOO_LONG", self.issue_codes({"title": "A" * 11}))

    def test_pattern_mismatch(self):
        self.assertIn("PATTERN_MISMATCH", self.issue_codes({"title": "lowercase"}))

    def test_additional_property_rejected(self):
        self.assertIn("ADDITIONAL_PROPERTY",
                      self.issue_codes({"title": "Ok", "surprise": 1}))

    def test_nested_object_required(self):
        issues = validate_arguments(self.tool, {"title": "Ok", "meta": {}})
        self.assertTrue(any(i.path == "meta.owner" for i in issues))

    def test_array_item_type_with_index_path(self):
        issues = validate_arguments(self.tool, {"title": "Ok", "tags": ["a", 2]})
        self.assertTrue(any(i.path == "tags[1]" for i in issues))

    def test_non_object_arguments(self):
        issues = validate_arguments(self.tool, ["title"])
        self.assertEqual(issues[0].code, "TYPE_MISMATCH")

    def test_bare_schema_accepted(self):
        schema = self.tool["inputSchema"]
        self.assertEqual(validate_arguments(schema, {"title": "Ok"}), [])


class ResultValidationTests(unittest.TestCase):
    def test_valid_text_result(self):
        result = {"content": [{"type": "text", "text": "Done."}], "isError": False}
        self.assertEqual(validate_result(result), [])

    def test_result_envelope_unwrapped(self):
        result = {"result": {"content": [{"type": "text", "text": "Done."}]}}
        self.assertEqual(validate_result(result), [])

    def test_unknown_content_type(self):
        issues = validate_result({"content": [{"type": "hologram"}]})
        self.assertEqual(issues[0].code, "UNKNOWN_CONTENT_TYPE")

    def test_text_block_needs_text(self):
        issues = validate_result({"content": [{"type": "text"}]})
        self.assertEqual(issues[0].code, "MISSING_TEXT")

    def test_image_block_needs_data_and_mime(self):
        found = {i.code for i in validate_result({"content": [{"type": "image"}]})}
        self.assertEqual(found, {"MISSING_DATA", "MISSING_MIME_TYPE"})

    def test_resource_block_needs_uri_and_body(self):
        issues = validate_result({"content": [{"type": "resource",
                                                "resource": {}}]})
        self.assertEqual(issues[0].code, "MISSING_URI")
        issues = validate_result({"content": [{"type": "resource", "resource":
                                                {"uri": "file:///a.txt"}}]})
        self.assertEqual(issues[0].code, "MISSING_RESOURCE_BODY")

    def test_error_result_needs_message(self):
        issues = validate_result({"content": [], "isError": True})
        self.assertIn("ERROR_WITHOUT_MESSAGE", {i.code for i in issues})

    def test_is_error_must_be_boolean(self):
        issues = validate_result(
            {"content": [{"type": "text", "text": "x"}], "isError": "yes"})
        self.assertIn("TYPE_MISMATCH", {i.code for i in issues})

    def test_structured_content_must_be_object(self):
        issues = validate_result({"content": [], "structuredContent": [1, 2]})
        self.assertIn("TYPE_MISMATCH", {i.code for i in issues})

    def test_expected_structured_type_checked(self):
        result = {"content": [], "structuredContent": {"count": "two"}}
        issues = validate_result(result, expected_structured_type="count:integer")
        self.assertEqual(issues[0].path, "structuredContent.count")

    def test_missing_content_and_structured(self):
        issues = validate_result({})
        self.assertEqual(issues[0].code, "MISSING_CONTENT")


class DiffTests(unittest.TestCase):
    def base(self):
        return [clean_tool()]

    def test_identical_contracts_no_bump(self):
        diff = diff_tools(self.base(), self.base())
        self.assertEqual(diff.changes, [])
        self.assertEqual(diff.semver, "none")

    def test_tool_removed_is_breaking_major(self):
        diff = diff_tools(self.base(), [])
        self.assertEqual(diff.semver, "major")
        self.assertEqual(diff.breaking[0].kind, "tool_removed")

    def test_tool_added_is_minor(self):
        diff = diff_tools(self.base(), self.base() + [clean_tool("archive_note")])
        self.assertEqual(diff.semver, "minor")

    def test_param_removed_is_breaking(self):
        new = self.base()
        new[0]["inputSchema"]["properties"] = {}
        new[0]["inputSchema"]["required"] = []
        diff = diff_tools(self.base(), new)
        self.assertIn("param_removed", {c.kind for c in diff.breaking})

    def test_new_required_param_is_breaking(self):
        new = self.base()
        new[0]["inputSchema"]["properties"]["limit"] = {"type": "integer"}
        new[0]["inputSchema"]["required"].append("limit")
        diff = diff_tools(self.base(), new)
        self.assertIn("param_added_required", {c.kind for c in diff.breaking})

    def test_new_optional_param_is_minor(self):
        new = self.base()
        new[0]["inputSchema"]["properties"]["limit"] = {"type": "integer"}
        diff = diff_tools(self.base(), new)
        self.assertEqual(diff.semver, "minor")
        self.assertEqual(diff.breaking, [])

    def test_param_type_changed_is_breaking(self):
        new = self.base()
        new[0]["inputSchema"]["properties"]["query"]["type"] = "integer"
        diff = diff_tools(self.base(), new)
        self.assertIn("param_type_changed", {c.kind for c in diff.breaking})

    def test_enum_value_removed_breaking_added_minor(self):
        old = self.base()
        old[0]["inputSchema"]["properties"]["query"]["enum"] = ["a", "b"]
        new = self.base()
        new[0]["inputSchema"]["properties"]["query"]["enum"] = ["a", "c"]
        diff = diff_tools(old, new)
        kinds = {c.kind for c in diff.changes}
        self.assertEqual(kinds, {"enum_value_removed", "enum_value_added"})
        self.assertEqual(diff.semver, "major")

    def test_required_added_is_breaking(self):
        old = self.base()
        old[0]["inputSchema"]["required"] = []
        diff = diff_tools(old, self.base())
        self.assertIn("required_added", {c.kind for c in diff.breaking})

    def test_description_change_is_patch(self):
        new = self.base()
        new[0]["description"] = "Search notes by keyword and return titles plus tags."
        diff = diff_tools(self.base(), new)
        self.assertEqual(diff.semver, "patch")

    def test_example_v2_diff_is_minor(self):
        diff = diff_tools(load_tools(EXAMPLES / "tools-good.json"),
                          load_tools(EXAMPLES / "tools-v2.json"))
        self.assertEqual(diff.semver, "minor")
        self.assertEqual(len(diff.breaking), 0)
        self.assertEqual(len(diff.non_breaking), 4)


class ReportAndCliTests(unittest.TestCase):
    def test_console_report_mentions_score_and_gate(self):
        text = render_console(check_tools([clean_tool()]))
        self.assertIn("100/100", text)
        self.assertIn("PASS", text)

    def test_diff_console_mentions_semver(self):
        text = render_diff_console(diff_tools([clean_tool()], []))
        self.assertIn("major", text)
        self.assertIn("BREAKING", text)

    def test_html_report_is_self_contained(self):
        tools = load_tools(EXAMPLES / "tools-risky.json")
        page = render_html(check_tools(tools), tools=tools)
        self.assertIn("<!DOCTYPE html>", page)
        self.assertNotIn("http://", page)
        self.assertNotIn("https://", page)
        self.assertIn("DESTRUCTIVE_WITHOUT_CONFIRMATION", page)

    def test_html_escapes_tool_names(self):
        tool = clean_tool(name="x<script>")
        page = render_html(check_tools([tool]), tools=[tool])
        self.assertNotIn("<script>", page)

    def test_cli_check_good_exits_zero(self):
        self.assertEqual(cli_main(["check", str(EXAMPLES / "tools-good.json")]), 0)

    def test_cli_check_risky_exits_one(self):
        self.assertEqual(cli_main(["check", str(EXAMPLES / "tools-risky.json")]), 1)

    def test_cli_missing_file_exits_two(self):
        self.assertEqual(cli_main(["check", str(EXAMPLES / "nope.json")]), 2)

    def test_cli_diff_minor_exits_zero(self):
        code = cli_main(["diff", str(EXAMPLES / "tools-good.json"),
                         str(EXAMPLES / "tools-v2.json")])
        self.assertEqual(code, 0)

    def test_cli_diff_breaking_exits_one(self):
        code = cli_main(["diff", str(EXAMPLES / "tools-v2.json"),
                         str(EXAMPLES / "tools-good.json")])
        self.assertEqual(code, 1)

    def test_cli_validate_call_valid_and_invalid(self):
        good = str(EXAMPLES / "tools-good.json")
        self.assertEqual(
            cli_main(["validate-call", good, "--tool", "search_notes",
                      "--args", '{"query": "roadmap", "limit": 5}']), 0)
        self.assertEqual(
            cli_main(["validate-call", good, "--tool", "search_notes",
                      "--args", '{"limit": 500}']), 1)

    def test_cli_validate_call_unknown_tool_exits_two(self):
        code = cli_main(["validate-call", str(EXAMPLES / "tools-good.json"),
                         "--tool", "nope", "--args", "{}"])
        self.assertEqual(code, 2)

    def test_cli_check_writes_json_and_html(self):
        with tempfile.TemporaryDirectory() as tmp:
            json_out = Path(tmp) / "report.json"
            html_out = Path(tmp) / "report.html"
            code = cli_main(["check", str(EXAMPLES / "tools-good.json"),
                             "--json", str(json_out), "--html", str(html_out)])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(json_out.read_text())["score"], 100)
            self.assertIn("MCP Tool Contract Report", html_out.read_text())


if __name__ == "__main__":
    unittest.main()
