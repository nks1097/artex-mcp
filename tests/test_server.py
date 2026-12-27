"""Unit tests for Artex MCP tools and safety guards."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch

from artex_mcp import server
from artex_mcp.config import ArtexSettings
from artex_mcp.docker_bridge import exec_in_container, read_output_slice


def _make_settings(tmp_path: Path, **overrides: object) -> ArtexSettings:
    defaults: dict[str, object] = {
        "ARTEX_OUTPUT_DIR": tmp_path,
        "ARTEX_PREVIEW_LINES": 5,
        "ARTEX_PREVIEW_CHARS": 500,
    }
    defaults.update(overrides)
    return ArtexSettings(**defaults)  # type: ignore[arg-type]


def test_exec_paused_container_returns_actionable_error(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    with patch("artex_mcp.docker_bridge.get_container_status", return_value="paused"):
        res = exec_in_container(settings, "echo hi")

    assert res["ok"] is False
    assert res["status"] == "paused"
    assert "docker unpause" in res["error"]


def test_exec_truncates_large_output_and_paginates(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    long_stdout = "\n".join(f"line-{i}" for i in range(1, 13))
    fake_proc = subprocess.CompletedProcess(
        args=["docker"], returncode=0, stdout=long_stdout, stderr=""
    )

    with (
        patch("artex_mcp.docker_bridge.get_container_status", return_value="running"),
        patch("artex_mcp.docker_bridge.subprocess.run", return_value=fake_proc),
    ):
        res = exec_in_container(settings, "seq 1 12")

    assert res["ok"] is True
    assert res["truncated"] is True
    assert res["total_lines"] == 12
    assert res["preview"] == "line-1\nline-2\nline-3\nline-4\nline-5"
    assert "output_file" in res

    page2 = read_output_slice(settings, res["output_file"], start_line=6, max_lines=4)
    assert page2["ok"] is True
    assert page2["returned_lines"] == 4
    assert page2["has_more"] is True
    assert page2["next_start_line"] == 10
    assert page2["content"] == "line-6\nline-7\nline-8\nline-9"


def test_read_output_blocks_path_traversal(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    res = read_output_slice(settings, "../secret.txt")
    assert res["ok"] is False
    assert "Access denied" in res["error"]


def test_catalog_builds_safe_sql_and_returns_counts(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    captured_sqls: list[str] = []

    def fake_query(_settings: ArtexSettings, sql: str) -> list[dict[str, object]]:
        captured_sqls.append(sql)
        if "count(*)" in sql:
            return [{"total": 1}]
        return [{"key": "tshark", "kind": "shell", "description": "Packet analysis"}]

    with (
        patch.object(server, "settings", settings),
        patch("artex_mcp.server.query_db_json", side_effect=fake_query),
    ):
        res = server.artex_catalog(query="tsh'ark", kind="shell", limit=5)

    assert res["ok"] is True
    assert res["total_matching"] == 1
    assert res["items"][0]["key"] == "tshark"
    assert "tsh''ark" in captured_sqls[0]
    assert "kind = 'shell'" in captured_sqls[0]


def test_mcp_exposes_exactly_four_tools() -> None:
    names = sorted(tool.name for tool in server.mcp._tool_manager.list_tools())
    assert names == ["artex_api", "artex_catalog", "artex_exec", "artex_read_output"]
