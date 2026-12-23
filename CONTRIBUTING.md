# Contributing

Thanks for your interest in improving the MCP Tool Contract Tester.

## Ground rules

- **Standard library only.** The package must keep working with a bare
  Python 3.10+ install. Please do not add runtime dependencies.
- **Every rule ships with a test.** New lint checks, validation behaviour
  or diff classifications need a matching test in `tests/test_core.py`.
- **Findings need fix hints.** A new finding code must tell the reader
  exactly how to clear it, and must be added to the finding-code table in
  the README.
- **Exit codes are stable.** `0` pass, `1` check failure, `2` usage or
  input error. Changes here are breaking changes.

## Development setup

```bash
git clone https://github.com/faryal-anum/mcp-tool-contract-tester.git
cd mcp-tool-contract-tester
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 examples/demo.py
```

No installation step is required; `PYTHONPATH=src` is enough. If you
prefer an editable install:

```bash
pip install -e .
mcp-contract-tester check examples/tools-good.json
```

## Making a change

1. Open an issue describing the contract problem you want to catch, with
   a small example `tools/list` payload if you have one.
2. Add the check in `src/mcp_contract_tester/core.py`, keeping the
   severity honest: errors block the release gate, warnings advise.
3. Add tests covering both the failing and the passing shape.
4. Run the full suite and the demo, then open a pull request explaining
   the rule, its severity, and an example finding message.

## Style

- Type hints on public functions, docstrings that explain the contract.
- Plain, direct finding messages: name the tool, the property, and the
  fix. Avoid jargon where a simple word works.
