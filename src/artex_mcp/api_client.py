"""ARTEX REST API and database state bridge."""

from __future__ import annotations

from typing import Any

import httpx

from artex_mcp.config import ArtexSettings
from artex_mcp.docker_bridge import get_container_status, query_db_json


class ArtexApiClient:
    """Thin client for ARTEX HTTP endpoints and read-only DB summaries."""

    def __init__(self, settings: ArtexSettings) -> None:
        self._settings = settings
        self._token: str | None = None

    def _login_headers(self, client: httpx.Client) -> dict[str, str]:
        """Return Authorization header if credentials are configured and login succeeds."""
        if self._token:
            return {"Authorization": f"Bearer {self._token}"}
        if not self._settings.api_password:
            return {}

        payload: dict[str, str] = {"password": self._settings.api_password}
        if self._settings.api_username:
            payload["username"] = self._settings.api_username

        resp = client.post("/api/auth/login", json=payload)
        if resp.status_code == 200:
            data = resp.json()
            token = data.get("token") or data.get("access_token")
            if isinstance(token, str) and token:
                self._token = token
                return {"Authorization": f"Bearer {token}"}
        return {}

    def _http_call(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Execute an HTTP call against a validated /api/... path."""
        clean_path = path.strip()
        if not clean_path.startswith("/api/"):
            return {"ok": False, "error": "HTTP path must start with '/api/'."}

        base = self._settings.api_url.rstrip("/")
        with httpx.Client(base_url=base, timeout=float(self._settings.http_timeout)) as client:
            headers = self._login_headers(client)
            resp = client.request(method, clean_path, json=body, headers=headers)
            if resp.status_code == 401 and self._token and self._settings.api_password:
                self._token = None
                headers = self._login_headers(client)
                resp = client.request(method, clean_path, json=body, headers=headers)

        content_type = resp.headers.get("content-type", "")
        parsed: Any
        if "application/json" in content_type:
            parsed = resp.json()
        else:
            parsed = resp.text[: self._settings.preview_chars]

        return {
            "ok": resp.is_success,
            "status_code": resp.status_code,
            "data": parsed,
        }

    def dispatch(self, action: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Dispatch a supported ARTEX query or API action."""
        opts = params or {}
        limit = max(1, min(int(opts.get("limit", 20)), 100))
        offset = max(0, int(opts.get("offset", 0)))

        if action == "health":
            artex_status = get_container_status(
                self._settings.container, timeout=self._settings.default_timeout
            )
            db_status = get_container_status(
                self._settings.db_container, timeout=self._settings.db_timeout
            )
            http_health: dict[str, Any]
            if artex_status == "running":
                try:
                    http_health = self._http_call("GET", "/api/health")
                except httpx.HTTPError as exc:
                    http_health = {"ok": False, "error": str(exc)}
            else:
                http_health = {"ok": False, "skipped": f"container status is {artex_status}"}
            return {
                "ok": True,
                "containers": {
                    self._settings.container: artex_status,
                    self._settings.db_container: db_status,
                },
                "api_health": http_health,
            }

        db_queries: dict[str, str] = {
            "summary": (
                "SELECT "
                "(SELECT count(*) FROM tools WHERE enabled = true) AS active_tools, "
                "(SELECT count(*) FROM mcp_servers WHERE enabled = true) AS active_mcp_servers, "
                "(SELECT count(*) FROM tasks WHERE deleted_at IS NULL) AS tasks, "
                "(SELECT count(*) FROM assets) AS assets, "
                "(SELECT count(*) FROM findings) AS findings, "
                "(SELECT count(*) FROM traffic_evidence_snapshots) AS traffic_snapshots"
            ),
            "tasks": (
                "SELECT id, name, status, paused, description, goal, created_at, updated_at "
                "FROM tasks WHERE deleted_at IS NULL "
                f"ORDER BY id DESC LIMIT {limit} OFFSET {offset}"
            ),
            "assets": (
                "SELECT id, type, domain, ip, port, url, service_name, status_code, "
                "left(page_title, 80) AS page_title, updated_at "
                "FROM assets "
                f"ORDER BY id DESC LIMIT {limit} OFFSET {offset}"
            ),
            "findings": (
                "SELECT id, task_id, vulnclass, name, severity, status, "
                "left(summary, 160) AS summary, created_at "
                "FROM findings "
                f"ORDER BY id DESC LIMIT {limit} OFFSET {offset}"
            ),
            "mcp_servers": (
                "SELECT id, name, transport, command, args, url, enabled, insecure, updated_at "
                "FROM mcp_servers ORDER BY id"
            ),
            "traffic_hosts": (
                "SELECT DISTINCT host, count(*) AS exchanges "
                "FROM traffic_evidence_snapshots "
                f"GROUP BY host ORDER BY exchanges DESC LIMIT {limit}"
            ),
        }

        if action in db_queries:
            rows = query_db_json(self._settings, db_queries[action])
            return {"ok": True, "action": action, "count": len(rows), "items": rows}

        if action in {"http_get", "http_post"}:
            path = str(opts.get("path", ""))
            body = opts.get("body") if isinstance(opts.get("body"), dict) else None
            method = "GET" if action == "http_get" else "POST"
            return self._http_call(method, path, body=body)

        supported = sorted(["health", *db_queries.keys(), "http_get", "http_post"])
        return {
            "ok": False,
            "error": f"Unknown action '{action}'. Supported actions: {', '.join(supported)}.",
        }
