"""Bonus Second MCP Server: JSON-RPC 2.0 SQLite Hiring Analytics DB Server (stdio).

Demonstrates Multi-MCP integration by providing persistent candidate tracking,
match-run history, hiring decisions, and pipeline analytics over the exact same
Model Context Protocol (``2024-11-05``) JSON-RPC 2.0 interface.

Tools:
- ``save_match_run(role_title, query, candidates)``
- ``record_decision(candidate_name, role_title, decision, score, notes)``
- ``get_top_candidates(limit=10)``
- ``get_pipeline_stats()``

Resources:
- ``db://pipeline/stats``
- ``db://runs/recent``
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_CONFIG_PATH = PROJECT_DIR / "mcp_config.json"

ERR_PARSE = -32700
ERR_INVALID_REQUEST = -32600
ERR_METHOD_NOT_FOUND = -32601
ERR_INVALID_PARAMS = -32602
ERR_INTERNAL = -32603
ERR_RESOURCE_NOT_FOUND = -32002


def _utc_now() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds")


def _ok(req_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _err(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


class AnalyticsDBMCPServer:
    """JSON-RPC 2.0 MCP server persisting recruiting analytics in SQLite."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.protocol_version = "2024-11-05"
        self.name = "hiring-analytics-db-mcp"
        self.version = "1.0.0"
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS match_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role_title TEXT NOT NULL,
                    query TEXT NOT NULL,
                    candidate_count INTEGER NOT NULL,
                    top_candidate TEXT,
                    top_score INTEGER,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS candidate_decisions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id INTEGER,
                    candidate_name TEXT NOT NULL,
                    role_title TEXT NOT NULL,
                    decision TEXT NOT NULL,
                    score INTEGER NOT NULL,
                    notes TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (run_id) REFERENCES match_runs(id)
                );
                """
            )

    def _tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "save_match_run",
                "description": "Persist a completed matching run and top candidates into SQLite.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "role_title": {"type": "string"},
                        "query": {"type": "string"},
                        "candidates": {"type": "array", "items": {"type": "object"}},
                    },
                    "required": ["role_title", "query", "candidates"],
                },
            },
            {
                "name": "record_decision",
                "description": "Record or log a hiring decision for a specific candidate.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "candidate_name": {"type": "string"},
                        "role_title": {"type": "string"},
                        "decision": {"type": "string"},
                        "score": {"type": "integer"},
                        "notes": {"type": "string"},
                    },
                    "required": ["candidate_name", "role_title", "decision", "score"],
                },
            },
            {
                "name": "get_top_candidates",
                "description": "Return highest-scoring evaluated candidates from SQLite history.",
                "inputSchema": {
                    "type": "object",
                    "properties": {"limit": {"type": "integer", "default": 10}},
                },
            },
            {
                "name": "get_pipeline_stats",
                "description": "Return aggregate hiring pipeline metrics (runs, decisions, avg score).",
                "inputSchema": {"type": "object", "properties": {}},
            },
        ]

    def _get_stats(self) -> dict[str, Any]:
        with self._connect() as conn:
            total_runs = conn.execute("SELECT COUNT(*) FROM match_runs").fetchone()[0]
            total_decisions = conn.execute("SELECT COUNT(*) FROM candidate_decisions").fetchone()[0]
            avg_score_row = conn.execute("SELECT AVG(score) FROM candidate_decisions").fetchone()[0]
            breakdown_rows = conn.execute(
                "SELECT decision, COUNT(*) AS cnt FROM candidate_decisions GROUP BY decision ORDER BY cnt DESC"
            ).fetchall()
        return {
            "success": True,
            "total_match_runs": total_runs,
            "total_candidate_evaluations": total_decisions,
            "avg_candidate_score": round(float(avg_score_row), 1) if avg_score_row is not None else 0.0,
            "decision_breakdown": {r["decision"]: r["cnt"] for r in breakdown_rows},
        }

    def _dispatch_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "save_match_run":
            role = str(args.get("role_title", "Target Role"))
            query = str(args.get("query", ""))
            candidates = list(args.get("candidates", []))
            top_name = candidates[0].get("candidate_name") if candidates else None
            top_score = int(candidates[0].get("match_score", 0)) if candidates else 0
            now = _utc_now()
            with self._connect() as conn:
                cur = conn.execute(
                    "INSERT INTO match_runs (role_title, query, candidate_count, top_candidate, top_score, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (role, query[:400], len(candidates), top_name, top_score, now),
                )
                run_id = cur.lastrowid
                for c in candidates:
                    conn.execute(
                        "INSERT INTO candidate_decisions (run_id, candidate_name, role_title, decision, score, notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (
                            run_id,
                            str(c.get("candidate_name", "Unknown")),
                            role,
                            str(c.get("decision", "REVIEW")),
                            int(c.get("match_score", 0)),
                            str(c.get("notes", ""))[:200],
                            now,
                        ),
                    )
            return {"success": True, "run_id": run_id, "stored_candidates": len(candidates), "top_candidate": top_name}

        if name == "record_decision":
            with self._connect() as conn:
                cur = conn.execute(
                    "INSERT INTO candidate_decisions (run_id, candidate_name, role_title, decision, score, notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        None,
                        str(args["candidate_name"]),
                        str(args["role_title"]),
                        str(args["decision"]),
                        int(args["score"]),
                        str(args.get("notes", "")),
                        _utc_now(),
                    ),
                )
            return {"success": True, "decision_id": cur.lastrowid}

        if name == "get_top_candidates":
            limit = max(1, min(50, int(args.get("limit", 10))))
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT candidate_name, role_title, decision, score, created_at FROM candidate_decisions ORDER BY score DESC, id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return {"success": True, "candidates": [dict(r) for r in rows]}

        if name == "get_pipeline_stats":
            return self._get_stats()

        raise KeyError(f"Unknown tool: {name}")

    def handle_request(self, request: dict[str, Any]) -> dict[str, Any] | None:
        if not isinstance(request, dict) or request.get("jsonrpc") != "2.0" or not isinstance(request.get("method"), str):
            return _err(request.get("id") if isinstance(request, dict) else None, ERR_INVALID_REQUEST, "Invalid JSON-RPC 2.0 request.")
        req_id = request.get("id")
        method = request["method"]
        params = request.get("params") or {}
        is_notification = "id" not in request

        try:
            if method == "initialize":
                return None if is_notification else _ok(
                    req_id,
                    {
                        "protocolVersion": self.protocol_version,
                        "capabilities": {"tools": {"listChanged": False}, "resources": {"listChanged": False}},
                        "serverInfo": {"name": self.name, "version": self.version},
                    },
                )
            if method == "notifications/initialized":
                return None
            if method == "ping":
                return None if is_notification else _ok(req_id, {"status": "ok"})
            if method == "tools/list":
                return _ok(req_id, {"tools": self._tools()})
            if method == "tools/call":
                try:
                    payload = self._dispatch_tool(str(params.get("name", "")), dict(params.get("arguments") or {}))
                except KeyError as exc:
                    return _err(req_id, ERR_METHOD_NOT_FOUND, str(exc))
                except (ValueError, KeyError) as exc:
                    return _err(req_id, ERR_INVALID_PARAMS, str(exc))
                return _ok(req_id, {"content": [{"type": "text", "text": json.dumps(payload)}], "isError": False})
            if method == "resources/list":
                return _ok(
                    req_id,
                    {
                        "resources": [
                            {"uri": "db://pipeline/stats", "name": "Pipeline Stats", "mimeType": "application/json"},
                            {"uri": "db://runs/recent", "name": "Recent Match Runs", "mimeType": "application/json"},
                        ]
                    },
                )
            if method == "resources/read":
                uri = str(params.get("uri", ""))
                if uri == "db://pipeline/stats":
                    return _ok(req_id, {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(self._get_stats(), indent=2)}]})
                if uri == "db://runs/recent":
                    with self._connect() as conn:
                        rows = conn.execute("SELECT * FROM match_runs ORDER BY id DESC LIMIT 10").fetchall()
                    return _ok(req_id, {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps([dict(r) for r in rows], indent=2)}]})
                return _err(req_id, ERR_RESOURCE_NOT_FOUND, f"Resource not found: {uri}")
            return _err(req_id, ERR_METHOD_NOT_FOUND, f"Method not found: {method}")
        except Exception as exc:
            return _err(req_id, ERR_INTERNAL, f"Internal error: {exc}")

    def serve_stdio(self) -> None:
        if hasattr(sys.stdin, "reconfigure"):
            sys.stdin.reconfigure(encoding="utf-8")
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        for raw_line in sys.stdin:
            line = raw_line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
            except json.JSONDecodeError as exc:
                sys.stdout.write(json.dumps(_err(None, ERR_PARSE, f"Parse error: {exc}"), ensure_ascii=True) + "\n")
                sys.stdout.flush()
                continue
            resp = self.handle_request(req)
            if resp is not None:
                sys.stdout.write(json.dumps(resp, ensure_ascii=True) + "\n")
                sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="JSON-RPC 2.0 SQLite Hiring Analytics DB MCP Server.")
    parser.add_argument("--db-path", default=str(PROJECT_DIR / "output" / "hiring_tracker.db"))
    args = parser.parse_args(argv)
    server = AnalyticsDBMCPServer(db_path=args.db_path)
    server.serve_stdio()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

