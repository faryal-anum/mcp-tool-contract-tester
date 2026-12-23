"""Allow ``python -m mcp_contract_tester`` to run the CLI."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
