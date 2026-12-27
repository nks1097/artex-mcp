"""Docker execution, output pagination, and Postgres query helpers."""

from __future__ import annotations

import json
import subprocess
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from artex_mcp.config import ArtexSettings


def sql_quote(value: str) -> str:
    """Return a safely single-quoted SQL string literal for PostgreSQL."""
    return "'" + value.replace("\x00", "").replace("'", "''") + "'"


def get_container_status(container: str, timeout: int = 3600) -> str:
    """Return Docker container state status ('running', 'paused', 'exited', or 'missing')."""
    proc = subprocess.run(
        ["docker", "inspect", "--format", "{{.State.Status}}", container],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if proc.returncode != 0:
        return "missing"
    return proc.stdout.strip().lower() or "unknown"


def _ensure_running(
    container: str,
    auto_unpause: bool,
    timeout: int = 3600,
) -> tuple[bool, str]:
    """Verify container is running, optionally unpausing it when configured."""
    status = get_container_status(container, timeout=timeout)
    if status == "running":
        return True, status
    if status == "paused" and auto_unpause:
        unpause = subprocess.run(
            ["docker", "unpause", container],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        if unpause.returncode == 0:
            return True, "running"
        return False, f"paused (failed to auto-unpause: {unpause.stderr.strip()})"
    return False, status


def query_db_json(settings: ArtexSettings, select_sql: str) -> list[dict[str, Any]]:
    """Run a read-only SELECT against artex_db via psql and parse JSON rows."""
    ok, status = _ensure_running(
        settings.db_container,
        auto_unpause=settings.auto_unpause,
        timeout=settings.db_timeout,
    )
    if not ok:
        raise RuntimeError(
            f"Database container '{settings.db_container}' is not running (status={status})."
        )

    wrapped_sql = (
        f"SELECT coalesce(json_agg(row_to_json(q)), '[]'::json)::text FROM ({select_sql}) q;"
    )
    proc = subprocess.run(
        [
            "docker",
            "exec",
            "-i",
            settings.db_container,
            "sh",
            "-c",
            'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At',
        ],
        input=wrapped_sql,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=settings.db_timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or f"psql exited with code {proc.returncode}")

    raw = proc.stdout.strip() or "[]"
    data = json.loads(raw)
    if not isinstance(data, list):
        raise RuntimeError("Unexpected non-list JSON response from database.")
    return data


def _truncate_text(
    text: str,
    max_lines: int,
    max_chars: int,
) -> tuple[str, bool, int, int]:
    """Return (preview, truncated, total_lines, total_chars)."""
    lines = text.splitlines()
    total_lines = len(lines)
    total_chars = len(text)

    if total_lines <= max_lines and total_chars <= max_chars:
        return text, False, total_lines, total_chars

    sliced = "\n".join(lines[:max_lines])
    if len(sliced) > max_chars:
        sliced = sliced[:max_chars]
    return sliced, True, total_lines, total_chars


def _save_output(output_dir: Path, stdout: str, stderr: str) -> Path:
    """Persist full command output to a timestamped log file inside output_dir."""
    stamp = datetime.now(tz=UTC).strftime("%Y%m%d_%H%M%S")
    filename = f"exec_{stamp}_{uuid.uuid4().hex[:8]}.log"
    target = output_dir / filename
    parts = [stdout]
    if stderr:
        parts.append("\n--- STDERR ---\n" + stderr)
    target.write_text("".join(parts), encoding="utf-8")
    return target


def _decode_stream(stream: bytes | str | None) -> str:
    """Decode subprocess stream bytes or str safely."""
    if isinstance(stream, bytes):
        return stream.decode("utf-8", errors="replace")
    return stream or ""


def exec_in_container(
    settings: ArtexSettings,
    command: str,
    timeout_seconds: int | None = None,
    workdir: str = "/app",
) -> dict[str, Any]:
    """Execute a shell command inside the ARTEX container with bounded output."""
    if not command.strip():
        return {"ok": False, "error": "command must not be empty."}

    ok, status = _ensure_running(
        settings.container,
        auto_unpause=settings.auto_unpause,
        timeout=settings.default_timeout,
    )
    if not ok:
        hint = (
            "Run 'docker unpause artex' or set ARTEX_AUTO_UNPAUSE=true."
            if status == "paused"
            else "Ensure the ARTEX stack is running ('docker compose up -d')."
        )
        return {
            "ok": False,
            "status": status,
            "error": f"Container '{settings.container}' is not running (status={status}). {hint}",
        }

    raw_timeout = timeout_seconds if timeout_seconds is not None else settings.default_timeout
    bounded_timeout = max(1, min(raw_timeout, settings.max_timeout))

    try:
        proc = subprocess.run(
            [
                "docker",
                "exec",
                "-w",
                workdir or "/app",
                settings.container,
                "sh",
                "-lc",
                command,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=bounded_timeout,
        )
    except subprocess.TimeoutExpired as exc:
        partial_out = _decode_stream(exc.stdout)
        partial_err = _decode_stream(exc.stderr)
        saved = _save_output(settings.resolved_output_dir(), partial_out, partial_err)
        preview, _, total_lines, total_chars = _truncate_text(
            partial_out, settings.preview_lines, settings.preview_chars
        )
        return {
            "ok": False,
            "timed_out": True,
            "timeout_seconds": bounded_timeout,
            "total_lines": total_lines,
            "total_chars": total_chars,
            "output_file": str(saved),
            "preview": preview,
            "error": f"Command timed out after {bounded_timeout}s.",
        }

    stdout = proc.stdout or ""
    stderr = proc.stderr or ""
    preview, out_truncated, total_lines, total_chars = _truncate_text(
        stdout, settings.preview_lines, settings.preview_chars
    )
    err_preview, err_truncated, _, _ = _truncate_text(
        stderr, max(10, settings.preview_lines // 2), settings.preview_chars // 2
    )

    output_file: str | None = None
    if out_truncated or err_truncated:
        output_file = str(_save_output(settings.resolved_output_dir(), stdout, stderr))

    result: dict[str, Any] = {
        "ok": proc.returncode == 0,
        "exit_code": proc.returncode,
        "truncated": out_truncated or err_truncated,
        "total_lines": total_lines,
        "total_chars": total_chars,
        "preview": preview,
    }
    if err_preview:
        result["stderr_preview"] = err_preview
    if output_file:
        result["output_file"] = output_file
    return result


def read_output_slice(
    settings: ArtexSettings,
    file_path: str,
    start_line: int = 1,
    max_lines: int = 100,
) -> dict[str, Any]:
    """Read a bounded slice of lines from a saved output log inside output_dir."""
    base_dir = settings.resolved_output_dir()
    candidate = Path(file_path)
    resolved = candidate.resolve() if candidate.is_absolute() else (base_dir / candidate).resolve()

    if not resolved.is_relative_to(base_dir):
        return {
            "ok": False,
            "error": f"Access denied: path must reside inside '{base_dir}'.",
        }
    if not resolved.is_file():
        return {"ok": False, "error": f"Output file not found: '{resolved}'."}

    bounded_start = max(1, start_line)
    bounded_count = max(1, min(max_lines, 300))

    lines = resolved.read_text(encoding="utf-8", errors="replace").splitlines()
    total_lines = len(lines)
    start_idx = bounded_start - 1
    end_idx = min(total_lines, start_idx + bounded_count)
    selected = lines[start_idx:end_idx]

    return {
        "ok": True,
        "file_path": str(resolved),
        "start_line": bounded_start,
        "end_line": end_idx if selected else bounded_start - 1,
        "returned_lines": len(selected),
        "total_lines": total_lines,
        "has_more": end_idx < total_lines,
        "next_start_line": end_idx + 1 if end_idx < total_lines else None,
        "content": "\n".join(selected),
    }
