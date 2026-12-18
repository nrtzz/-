"""CLI entrypoint for ``python -m app.ziniao_mcp``."""

from app.ziniao_mcp.server import main

if __name__ == '__main__':
    raise SystemExit(main())
