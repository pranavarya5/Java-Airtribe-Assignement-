"""Part A: JSON-RPC 2.0 compliant Filesystem MCP Server (stdio transport).

Implements the Model Context Protocol (``2024-11-05``) specification exposing:
- All Milestone 1 file system tools as standardized MCP tools & MCP resources:
  ``read_file``, ``list_files``, ``write_file``, ``search_in_file``
- Two new MCP-specific capabilities:
  - ``watch_directory()`` — detects added, modified, and deleted resumes
  - ``batch_process()`` — processes multiple files concurrently via ThreadPoolExecutor
- Full resource discovery endpoints:
  ``initialize``, ``ping``, ``tools/list``, ``tools/call``,
  ``resources/list``, ``resources/templates/list``, ``resources/read``
- Standard JSON-RPC 2.0 error codes:
  ``-32700`` Parse Error, ``-32600`` Invalid Request, ``-32601`` Method Not Found,
  ``-32602`` Invalid Params, ``-32603`` Internal Error, ``-32002`` Resource Not Found.

Usage (stdio MCP server):
    python filesystem_mcp_server.py
    python filesystem_mcp_server.py --config mcp_config.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urlparse

PROJECT_DIR = Path(__file__).resolve().parent
M1_DIR = PROJECT_DIR.parent / "llm-file-assistant"
if M1_DIR.exists() and str(M1_DIR) not in sys.path:
    sys.path.insert(0, str(M1_DIR))

from fs_tools import (  # noqa: E402
    list_files as m1_list_files,
    read_file as m1_read_file,
    search_in_file as m1_search_in_file,
    write_file as m1_write_file,
)

# JSON-RPC 2.0 & MCP Standard Error Codes
ERR_PARSE = -32700
ERR_INVALID_REQUEST = -32600
ERR_METHOD_NOT_FOUND = -32601
ERR_INVALID_PARAMS = -32602
ERR_INTERNAL = -32603
ERR_RESOURCE_NOT_FOUND = -32002

DEFAULT_CONFIG_PATH = PROJECT_DIR / "mcp_config.json"


def load_server_config(config_path: str | Path | None = None) -> dict[str, Any]:
    """Load configuration from ``mcp_config.json`` with environment overrides."""
    path = Path(config_path or os.getenv("MCP_CONFIG_PATH") or DEFAULT_CONFIG_PATH)
    raw: dict[str, Any] = {}
    if path.exists():
        raw = json.loads(path.read_text(encoding="utf-8"))

    fs_cfg = dict(raw.get("filesystem_server", {}))
    resumes_raw = fs_cfg.get("resumes_dir", "../rag-profile-matching/resumes")
    output_raw = fs_cfg.get("output_dir", "output")
    resumes_dir = (PROJECT_DIR / resumes_raw).resolve()
    output_dir = (PROJECT_DIR / output_raw).resolve()

    return {
        "protocolVersion": raw.get("protocolVersion", "2024-11-05"),
        "name": fs_cfg.get("name", "resume-filesystem-mcp"),
        "version": fs_cfg.get("version", "1.0.0"),
        "resumes_dir": resumes_dir,
        "output_dir": output_dir,
        "allowed_extensions": [e.lower() for e in fs_cfg.get("allowed_extensions", [".pdf", ".txt", ".docx", ".md", ".json"])],
        "blocked_filenames": {n.lower() for n in fs_cfg.get("blocked_filenames", [".env", ".env.local"])},
        "max_batch_workers": int(os.getenv("MCP_MAX_WORKERS", fs_cfg.get("max_batch_workers", 6))),
    }


def _jsonrpc_result(req_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": error}


def _snapshot_directory(directory: Path, extensions: set[str] | None = None) -> dict[str, dict[str, Any]]:
    """Capture filename -> {size, mtime_ns, filepath} snapshot for directory watching."""
    snap: dict[str, dict[str, Any]] = {}
    if not directory.exists() or not directory.is_dir():
        return snap
    for entry in directory.iterdir():
        if not entry.is_file():
            continue
        ext = entry.suffix.lower()
        if extensions and ext not in extensions:
            continue
        stat = entry.stat()
        snap[entry.name] = {
            "name": entry.name,
            "filepath": str(entry),
            "extension": ext,
            "size_bytes": stat.st_size,
            "mtime_ns": stat.st_mtime_ns,
        }
    return snap


def _diff_snapshots(
    before: dict[str, dict[str, Any]],
    after: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for name in sorted(after.keys() - before.keys()):
        events.append({"event": "created", "file": name, "size_bytes": after[name]["size_bytes"], "filepath": after[name]["filepath"]})
    for name in sorted(before.keys() - after.keys()):
        events.append({"event": "deleted", "file": name, "filepath": before[name]["filepath"]})
    for name in sorted(before.keys() & after.keys()):
        if before[name]["mtime_ns"] != after[name]["mtime_ns"] or before[name]["size_bytes"] != after[name]["size_bytes"]:
            events.append({"event": "modified", "file": name, "size_bytes": after[name]["size_bytes"], "filepath": after[name]["filepath"]})
    return events


class FilesystemMCPServer:
    """JSON-RPC 2.0 MCP server wrapping Milestone 1 tools, resources, watch & batch."""

    def __init__(self, config_path: str | Path | None = None) -> None:
        self.config = load_server_config(config_path)
        self._initialized = False
        self._watch_snapshots: dict[str, dict[str, dict[str, Any]]] = {}

    def _is_blocked(self, path_str: str) -> bool:
        return Path(path_str).name.lower() in self.config["blocked_filenames"]

    def _tool_definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "read_file",
                "description": "Read and extract text + metadata from a resume file (.pdf, .txt, .docx).",
                "inputSchema": {
                    "type": "object",
                    "properties": {"filepath": {"type": "string", "description": "Path to file to read."}},
                    "required": ["filepath"],
                },
            },
            {
                "name": "list_files",
                "description": "List files in a directory with metadata and optional extension filter.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "directory": {"type": "string", "description": "Directory path (defaults to configured resumes_dir)."},
                        "extension": {"type": "string", "description": "Optional extension filter (e.g., '.pdf')."},
                    },
                    "required": ["directory"],
                },
            },
            {
                "name": "write_file",
                "description": "Write UTF-8 text content to a file, creating parent directories if needed.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "filepath": {"type": "string"},
                        "content": {"type": "string"},
                    },
                    "required": ["filepath", "content"],
                },
            },
            {
                "name": "search_in_file",
                "description": "Case-insensitive keyword search inside a PDF, TXT, or DOCX file with context.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "filepath": {"type": "string"},
                        "keyword": {"type": "string"},
                        "context_chars": {"type": "integer", "default": 80},
                    },
                    "required": ["filepath", "keyword"],
                },
            },
            {
                "name": "watch_directory",
                "description": (
                    "Monitor a directory for newly created, modified, or deleted resume files. "
                    "Supports stateful diffing across calls or active polling for duration_seconds."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "directory": {"type": "string"},
                        "extensions": {"type": "array", "items": {"type": "string"}},
                        "interval_seconds": {"type": "number", "default": 0.25},
                        "duration_seconds": {"type": "number", "default": 0.0},
                        "reset_baseline": {"type": "boolean", "default": False},
                    },
                    "required": ["directory"],
                },
            },
            {
                "name": "batch_process",
                "description": (
                    "Process multiple files in a directory concurrently using ThreadPoolExecutor. "
                    "Supports operation='read' or operation='search' (with keyword)."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "directory": {"type": "string"},
                        "extension": {"type": "string"},
                        "operation": {"type": "string", "enum": ["read", "search"], "default": "read"},
                        "keyword": {"type": "string"},
                        "max_workers": {"type": "integer"},
                    },
                    "required": ["directory"],
                },
            },
        ]

    # --- Tool implementations ---

    def _call_watch_directory(self, args: dict[str, Any]) -> dict[str, Any]:
        directory = Path(args["directory"]).resolve()
        if not directory.exists() or not directory.is_dir():
            return {"success": False, "error": f"Directory not found: {directory}"}

        ext_list = args.get("extensions")
        ext_set = {e.lower() if e.startswith(".") else f".{e.lower()}" for e in ext_list} if ext_list else None
        key = str(directory)
        interval = max(0.05, float(args.get("interval_seconds", 0.25)))
        duration = max(0.0, min(30.0, float(args.get("duration_seconds", 0.0))))
        reset_baseline = bool(args.get("reset_baseline", False))

        if reset_baseline or key not in self._watch_snapshots:
            baseline = _snapshot_directory(directory, ext_set)
            if duration <= 0:
                self._watch_snapshots[key] = baseline
                return {
                    "success": True,
                    "directory": str(directory),
                    "mode": "baseline_registered",
                    "files_tracked": len(baseline),
                    "events": [],
                }
        else:
            baseline = self._watch_snapshots[key]

        events: list[dict[str, Any]] = []
        deadline = time.perf_counter() + duration
        current = _snapshot_directory(directory, ext_set)
        if duration > 0:
            while time.perf_counter() < deadline:
                time.sleep(interval)
                current = _snapshot_directory(directory, ext_set)
                step_events = _diff_snapshots(baseline, current)
                if step_events:
                    events.extend(step_events)
                    baseline = current
        else:
            events = _diff_snapshots(baseline, current)

        self._watch_snapshots[key] = current
        return {
            "success": True,
            "directory": str(directory),
            "mode": "polled" if duration > 0 else "snapshot_diff",
            "files_tracked": len(current),
            "event_count": len(events),
            "events": events,
        }

    def _call_batch_process(self, args: dict[str, Any]) -> dict[str, Any]:
        t0 = time.perf_counter()
        directory = args["directory"]
        extension = args.get("extension")
        operation = str(args.get("operation", "read")).lower()
        keyword = args.get("keyword")
        max_workers = max(1, min(16, int(args.get("max_workers") or self.config["max_batch_workers"])))

        if operation == "search" and not keyword:
            raise ValueError("Parameter 'keyword' is required when operation='search'.")

        files = m1_list_files(directory, extension=extension)
        results: list[dict[str, Any]] = []
        succeeded = 0
        failed = 0

        def _worker(entry: dict[str, Any]) -> dict[str, Any]:
            fp = entry["filepath"]
            if self._is_blocked(fp):
                return {"success": False, "filepath": fp, "error": "Access to blocked file denied."}
            if operation == "search":
                return m1_search_in_file(fp, str(keyword))
            return m1_read_file(fp)

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(_worker, entry) for entry in files]
            for fut in as_completed(futures):
                item = fut.result()
                if item.get("success"):
                    succeeded += 1
                else:
                    failed += 1
                # Trim very large text payloads only if searching; for read keep preview + metadata
                if operation == "read" and item.get("success") and len(item.get("content", "")) > 600:
                    item = dict(item)
                    item["content_preview"] = item["content"][:600]
                results.append(item)

        results.sort(key=lambda r: str(r.get("filename") or r.get("filepath", "")).lower())
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        return {
            "success": True,
            "directory": directory,
            "operation": operation,
            "keyword": keyword,
            "total_files": len(files),
            "succeeded": succeeded,
            "failed": failed,
            "max_workers": max_workers,
            "elapsed_ms": elapsed_ms,
            "results": results,
        }

    def _dispatch_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name == "read_file":
            fp = str(arguments.get("filepath", ""))
            if not fp:
                raise ValueError("Missing required parameter 'filepath'.")
            if self._is_blocked(fp):
                return {"success": False, "error": f"Access denied to protected file: {Path(fp).name}"}
            return m1_read_file(fp)

        if name == "list_files":
            directory = str(arguments.get("directory") or self.config["resumes_dir"])
            files = m1_list_files(directory, extension=arguments.get("extension"))
            safe_files = [f for f in files if not self._is_blocked(f["name"])]
            return {"success": True, "directory": directory, "count": len(safe_files), "files": safe_files}

        if name == "write_file":
            fp = str(arguments.get("filepath", ""))
            content = arguments.get("content")
            if not fp or content is None:
                raise ValueError("Parameters 'filepath' and 'content' are required.")
            if self._is_blocked(fp):
                return {"success": False, "error": f"Writing to protected file denied: {Path(fp).name}"}
            return m1_write_file(fp, str(content))

        if name == "search_in_file":
            fp = str(arguments.get("filepath", ""))
            kw = str(arguments.get("keyword", ""))
            ctx = int(arguments.get("context_chars", 80))
            if not fp or not kw:
                raise ValueError("Parameters 'filepath' and 'keyword' are required.")
            if self._is_blocked(fp):
                return {"success": False, "error": f"Access denied to protected file: {Path(fp).name}"}
            return m1_search_in_file(fp, kw, context_chars=ctx)

        if name == "watch_directory":
            if "directory" not in arguments:
                raise ValueError("Missing required parameter 'directory'.")
            return self._call_watch_directory(arguments)

        if name == "batch_process":
            if "directory" not in arguments:
                raise ValueError("Missing required parameter 'directory'.")
            return self._call_batch_process(arguments)

        raise KeyError(f"Unknown tool: {name}")

    # --- Resource discovery & reading ---

    def _list_resources(self) -> list[dict[str, Any]]:
        resources: list[dict[str, Any]] = [
            {
                "uri": "resume://directory/summary",
                "name": "Resume Directory Summary",
                "description": "Metadata listing of all resumes available via this MCP server.",
                "mimeType": "application/json",
            },
            {
                "uri": "resume://config",
                "name": "MCP Server Configuration",
                "description": "Active configuration of the filesystem MCP server (sanitized).",
                "mimeType": "application/json",
            },
        ]
        resumes_dir: Path = self.config["resumes_dir"]
        if resumes_dir.exists():
            for entry in m1_list_files(str(resumes_dir)):
                if self._is_blocked(entry["name"]):
                    continue
                mime = {
                    ".pdf": "application/pdf",
                    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    ".txt": "text/plain",
                }.get(entry["extension"], "application/octet-stream")
                resources.append(
                    {
                        "uri": f"resume://files/{quote(entry['name'])}",
                        "name": entry["name"],
                        "description": f"Resume document ({entry['size_readable']}, modified {entry['modified_date']})",
                        "mimeType": mime,
                    }
                )
        return resources

    def _read_resource(self, uri: str) -> dict[str, Any] | None:
        parsed = urlparse(uri)
        if parsed.scheme != "resume":
            return None

        if uri == "resume://config":
            safe_cfg = {
                "name": self.config["name"],
                "version": self.config["version"],
                "protocolVersion": self.config["protocolVersion"],
                "resumes_dir": str(self.config["resumes_dir"]),
                "allowed_extensions": self.config["allowed_extensions"],
                "max_batch_workers": self.config["max_batch_workers"],
            }
            return {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(safe_cfg, indent=2)}]}

        if uri == "resume://directory/summary":
            resumes_dir: Path = self.config["resumes_dir"]
            files = m1_list_files(str(resumes_dir)) if resumes_dir.exists() else []
            payload = {"directory": str(resumes_dir), "file_count": len(files), "files": files}
            return {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(payload, indent=2)}]}

        if parsed.netloc == "files" and parsed.path.startswith("/"):
            filename = unquote(parsed.path.lstrip("/"))
            if self._is_blocked(filename) or "/" in filename or "\\" in filename:
                return None
            target = self.config["resumes_dir"] / filename
            if not target.exists():
                return None
            data = m1_read_file(str(target))
            return {"contents": [{"uri": uri, "mimeType": "text/plain", "text": json.dumps(data, indent=2)}]}

        return None

    # --- JSON-RPC 2.0 Request Handler ---

    def handle_request(self, request: dict[str, Any]) -> dict[str, Any] | None:
        """Process a single parsed JSON-RPC 2.0 request dict and return its response."""
        if not isinstance(request, dict) or request.get("jsonrpc") != "2.0" or not isinstance(request.get("method"), str):
            return _jsonrpc_error(request.get("id") if isinstance(request, dict) else None, ERR_INVALID_REQUEST, "Invalid JSON-RPC 2.0 request.")

        req_id = request.get("id")
        method = request["method"]
        params = request.get("params") or {}
        is_notification = "id" not in request

        try:
            if method == "initialize":
                self._initialized = True
                result = {
                    "protocolVersion": self.config["protocolVersion"],
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": False, "listChanged": False},
                    },
                    "serverInfo": {"name": self.config["name"], "version": self.config["version"]},
                }
                return None if is_notification else _jsonrpc_result(req_id, result)

            if method == "notifications/initialized":
                return None

            if method == "ping":
                return None if is_notification else _jsonrpc_result(req_id, {"status": "ok"})

            if method == "tools/list":
                return _jsonrpc_result(req_id, {"tools": self._tool_definitions()})

            if method == "tools/call":
                tool_name = params.get("name")
                arguments = params.get("arguments") or {}
                if not isinstance(tool_name, str) or not isinstance(arguments, dict):
                    return _jsonrpc_error(req_id, ERR_INVALID_PARAMS, "tools/call requires string 'name' and object 'arguments'.")
                try:
                    payload = self._dispatch_tool(tool_name, arguments)
                except KeyError as exc:
                    return _jsonrpc_error(req_id, ERR_METHOD_NOT_FOUND, str(exc))
                except ValueError as exc:
                    return _jsonrpc_error(req_id, ERR_INVALID_PARAMS, str(exc))
                is_error = isinstance(payload, dict) and payload.get("success") is False
                return _jsonrpc_result(
                    req_id,
                    {
                        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
                        "isError": is_error,
                    },
                )

            if method == "resources/list":
                return _jsonrpc_result(req_id, {"resources": self._list_resources()})

            if method == "resources/templates/list":
                return _jsonrpc_result(
                    req_id,
                    {
                        "resourceTemplates": [
                            {
                                "uriTemplate": "resume://files/{filename}",
                                "name": "Resume File Resource",
                                "description": "Read extracted text and metadata for any resume file by name.",
                                "mimeType": "text/plain",
                            }
                        ]
                    },
                )

            if method == "resources/read":
                uri = params.get("uri")
                if not isinstance(uri, str) or not uri:
                    return _jsonrpc_error(req_id, ERR_INVALID_PARAMS, "resources/read requires a non-empty string 'uri'.")
                res = self._read_resource(uri)
                if res is None:
                    return _jsonrpc_error(req_id, ERR_RESOURCE_NOT_FOUND, f"Resource not found: {uri}")
                return _jsonrpc_result(req_id, res)

            return _jsonrpc_error(req_id, ERR_METHOD_NOT_FOUND, f"Method not found: {method}")

        except Exception as exc:
            return _jsonrpc_error(req_id, ERR_INTERNAL, f"Internal server error: {exc}")

    def serve_stdio(self) -> None:
        """Run the MCP JSON-RPC 2.0 loop over stdin/stdout (UTF-8 safe on Windows)."""
        if hasattr(sys.stdin, "reconfigure"):
            sys.stdin.reconfigure(encoding="utf-8")
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        for raw_line in sys.stdin:
            line = raw_line.strip()
            if not line:
                continue
            try:
                request = json.loads(line)
            except json.JSONDecodeError as exc:
                resp = _jsonrpc_error(None, ERR_PARSE, f"Parse error: {exc}")
                sys.stdout.write(json.dumps(resp, ensure_ascii=True) + "\n")
                sys.stdout.flush()
                continue

            response = self.handle_request(request)
            if response is not None:
                sys.stdout.write(json.dumps(response, ensure_ascii=True) + "\n")
                sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="JSON-RPC 2.0 Filesystem MCP Server.")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="Path to mcp_config.json.")
    args = parser.parse_args(argv)
    server = FilesystemMCPServer(config_path=args.config)
    server.serve_stdio()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

