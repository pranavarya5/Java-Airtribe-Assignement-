"""Standardized JSON-RPC 2.0 MCP stdio client and Multi-MCP session manager.

Spawns MCP server scripts as real subprocesses communicating strictly over
stdin/stdout JSON-RPC 2.0 lines, records protocol traces for explainability,
and exposes clean helper methods for tool & resource discovery and execution.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

PROJECT_DIR = Path(__file__).resolve().parent


class MCPStdioClient:
    """Client for a single JSON-RPC 2.0 MCP server over stdio."""

    def __init__(self, server_script: str | Path, extra_args: list[str] | None = None, name: str = "mcp") -> None:
        self.server_script = Path(server_script)
        self.extra_args = extra_args or []
        self.name = name
        self._proc: subprocess.Popen[str] | None = None
        self._next_id = 0
        self.server_info: dict[str, Any] = {}
        self.rpc_log: list[dict[str, Any]] = []

    def start(self) -> dict[str, Any]:
        if self._proc is not None and self._proc.poll() is None:
            return self.server_info

        cmd = [sys.executable, "-u", str(self.server_script), *self.extra_args]
        env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env=env,
            bufsize=1,
            cwd=str(PROJECT_DIR),
        )
        init_res = self.request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "langgraph-mcp-client", "version": "1.0.0"},
            },
        )
        self.server_info = init_res.get("result", {})
        self.notify("notifications/initialized", {})
        return self.server_info

    def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        if self._proc is None or self._proc.stdin is None:
            raise RuntimeError(f"MCP server '{self.name}' is not started.")
        payload = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        self._proc.stdin.write(json.dumps(payload) + "\n")
        self._proc.stdin.flush()

    def request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if self._proc is None or self._proc.stdin is None or self._proc.stdout is None:
            raise RuntimeError(f"MCP server '{self.name}' is not started.")
        self._next_id += 1
        req_id = self._next_id
        payload = {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}}
        self._proc.stdin.write(json.dumps(payload) + "\n")
        self._proc.stdin.flush()

        line = self._proc.stdout.readline()
        if not line:
            err_text = self._proc.stderr.read() if self._proc.stderr else ""
            raise RuntimeError(f"MCP server '{self.name}' closed unexpectedly. stderr={err_text}")
        response = json.loads(line)
        self.rpc_log.append({"server": self.name, "method": method, "id": req_id, "ok": "error" not in response})
        return response

    def list_tools(self) -> list[dict[str, Any]]:
        resp = self.request("tools/list")
        return resp.get("result", {}).get("tools", [])

    def list_resources(self) -> list[dict[str, Any]]:
        resp = self.request("resources/list")
        return resp.get("result", {}).get("resources", [])

    def read_resource(self, uri: str) -> Any:
        resp = self.request("resources/read", {"uri": uri})
        if "error" in resp:
            return {"success": False, "error": resp["error"]}
        contents = resp.get("result", {}).get("contents", [])
        if contents:
            text = contents[0].get("text", "")
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return text
        return None

    def call_tool(self, tool_name: str, arguments: dict[str, Any] | None = None) -> Any:
        resp = self.request("tools/call", {"name": tool_name, "arguments": arguments or {}})
        if "error" in resp:
            return {"success": False, "error": resp["error"]}
        content = resp.get("result", {}).get("content", [])
        if content:
            text = content[0].get("text", "")
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return text
        return resp.get("result")

    def close(self) -> None:
        if self._proc is None:
            return
        try:
            if self._proc.stdin:
                self._proc.stdin.close()
            self._proc.terminate()
            self._proc.wait(timeout=3)
        except Exception:
            self._proc.kill()
        finally:
            self._proc = None

    def __enter__(self) -> "MCPStdioClient":
        self.start()
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()


class MultiMCPClient:
    """Manages connections to both Filesystem MCP and Analytics DB MCP servers."""

    def __init__(
        self,
        fs_config_path: str | Path | None = None,
        db_path: str | Path | None = None,
    ) -> None:
        fs_args = ["--config", str(fs_config_path)] if fs_config_path else []
        db_args = ["--db-path", str(db_path)] if db_path else []
        self.filesystem = MCPStdioClient(PROJECT_DIR / "filesystem_mcp_server.py", extra_args=fs_args, name="filesystem-mcp")
        self.analytics_db = MCPStdioClient(PROJECT_DIR / "analytics_db_mcp_server.py", extra_args=db_args, name="analytics-db-mcp")

    def start_all(self) -> dict[str, Any]:
        return {
            "filesystem": self.filesystem.start(),
            "analytics_db": self.analytics_db.start(),
        }

    def close_all(self) -> None:
        self.filesystem.close()
        self.analytics_db.close()

    def __enter__(self) -> "MultiMCPClient":
        self.start_all()
        return self

    def __exit__(self, *_: Any) -> None:
        self.close_all()

