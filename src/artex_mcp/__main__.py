"""CLI entrypoint for Artex MCP."""

from artex_mcp.server import mcp


def main() -> None:
    """Run the Artex MCP server over stdio."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
