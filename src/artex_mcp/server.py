"""FastMCP server exposing 4 token-efficient tools for the ARTEX container."""

from __future__ import annotations

from typing import Any, Literal

from mcp.server.fastmcp import FastMCP

from artex_mcp.api_client import ArtexApiClient
from artex_mcp.config import ArtexSettings
from artex_mcp.docker_bridge import exec_in_container, query_db_json, read_output_slice, sql_quote

settings = ArtexSettings()
api_client = ArtexApiClient(settings)
mcp = FastMCP("artex-mcp")


@mcp.tool()
def artex_catalog(
    query: str = "",
    kind: Literal["all", "shell", "builtin"] = "all",
    limit: int = 20,
) -> dict[str, Any]:
    """Search ARTEX's tool catalog on demand without loading all schemas into context.

    Args:
        query: Optional case-insensitive substring to match tool key or description.
        kind: Filter by 'all', 'shell' (container CLIs), or 'builtin' (ARTEX internal).
        limit: Maximum items to return (1-50). Use <= 5 for full descriptions.
    """
    bounded_limit = max(1, min(limit, 50))
    clauses = ["enabled = true"]
    if kind in {"shell", "builtin"}:
        clauses.append(f"kind = {sql_quote(kind)}")
    clean_query = query.strip()
    if clean_query:
        pattern = sql_quote(f"%{clean_query}%")
        clauses.append(f"(key ILIKE {pattern} OR description ILIKE {pattern})")

    where_sql = " AND ".join(clauses)
    desc_expr = "description" if bounded_limit <= 5 else "left(description, 200) AS description"
    select_sql = (
        f"SELECT key, kind, {desc_expr} FROM tools "
        f"WHERE {where_sql} ORDER BY kind, key LIMIT {bounded_limit}"
    )
    count_sql = f"SELECT count(*) AS total FROM tools WHERE {where_sql}"

    try:
        items = query_db_json(settings, select_sql)
        total_rows = query_db_json(settings, count_sql)
        total = int(total_rows[0]["total"]) if total_rows else len(items)
        return {
            "ok": True,
            "total_matching": total,
            "returned": len(items),
            "items": items,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


@mcp.tool()
def artex_exec(
    command: str,
    timeout_seconds: int = 3600,
    workdir: str = "/app",
) -> dict[str, Any]:
    """Run a command inside the ARTEX container with bounded preview and log saving.

    Args:
        command: Shell command to run inside the container (via 'sh -lc').
        timeout_seconds: Max execution duration in seconds (clamped to server limits).
        workdir: Working directory inside the container (default '/app').
    """
    return exec_in_container(
        settings=settings,
        command=command,
        timeout_seconds=timeout_seconds,
        workdir=workdir,
    )


@mcp.tool()
def artex_read_output(
    file_path: str,
    start_line: int = 1,
    max_lines: int = 100,
) -> dict[str, Any]:
    """Read paginated lines from an output log saved by artex_exec.

    Args:
        file_path: Path or filename returned in artex_exec's 'output_file' field.
        start_line: 1-based line number to start reading from.
        max_lines: Number of lines to return (1-300).
    """
    return read_output_slice(
        settings=settings,
        file_path=file_path,
        start_line=start_line,
        max_lines=max_lines,
    )


@mcp.tool()
def artex_api(
    action: Literal[
        "health",
        "summary",
        "tasks",
        "assets",
        "findings",
        "mcp_servers",
        "traffic_hosts",
        "http_get",
        "http_post",
    ],
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Query ARTEX status, findings, assets, tasks, or call its REST API (/api/...).

    Args:
        action: Operation name ('health', 'summary', 'tasks', 'assets', 'findings',
            'mcp_servers', 'traffic_hosts', 'http_get', or 'http_post').
        params: Optional parameters (e.g. {'limit': 20, 'offset': 0} or
            {'path': '/api/tasks', 'body': {...}} for HTTP actions).
    """
    try:
        return api_client.dispatch(action=action, params=params)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
