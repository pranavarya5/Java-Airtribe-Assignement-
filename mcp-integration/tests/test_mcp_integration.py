"""Automated pytest suite verifying JSON-RPC 2.0 MCP servers, client & refactored agent."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from filesystem_mcp_server import ERR_METHOD_NOT_FOUND, ERR_RESOURCE_NOT_FOUND, FilesystemMCPServer  # noqa: E402
from matching_agent import MCPProfileMatchingAgent  # noqa: E402
from mcp_client import MultiMCPClient  # noqa: E402

RESUMES_DIR = PROJECT_ROOT.parent / "rag-profile-matching" / "resumes"


class TestFilesystemMCPProtocol:
    def test_jsonrpc_handshake_and_discovery(self) -> None:
        server = FilesystemMCPServer()
        init = server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        assert init["jsonrpc"] == "2.0"
        assert init["result"]["protocolVersion"] == "2024-11-05"

        tools = server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tool_names = {t["name"] for t in tools["result"]["tools"]}
        assert {"read_file", "list_files", "write_file", "search_in_file", "watch_directory", "batch_process"}.issubset(tool_names)

        resources = server.handle_request({"jsonrpc": "2.0", "id": 3, "method": "resources/list"})
        uris = {r["uri"] for r in resources["result"]["resources"]}
        assert "resume://directory/summary" in uris
        assert "resume://config" in uris

    def test_jsonrpc_error_codes(self) -> None:
        server = FilesystemMCPServer()
        bad_method = server.handle_request({"jsonrpc": "2.0", "id": 10, "method": "does/not/exist"})
        assert bad_method["error"]["code"] == ERR_METHOD_NOT_FOUND

        missing_res = server.handle_request({"jsonrpc": "2.0", "id": 11, "method": "resources/read", "params": {"uri": "resume://files/nope.pdf"}})
        assert missing_res["error"]["code"] == ERR_RESOURCE_NOT_FOUND

    def test_watch_directory_detects_create_and_modify(self, tmp_path: Path) -> None:
        server = FilesystemMCPServer()
        r0 = server._dispatch_tool("watch_directory", {"directory": str(tmp_path), "reset_baseline": True})
        assert r0["mode"] == "baseline_registered"

        target = tmp_path / "resume_new.txt"
        target.write_text("Alex\nPython Engineer\n", encoding="utf-8")
        r1 = server._dispatch_tool("watch_directory", {"directory": str(tmp_path)})
        assert r1["event_count"] == 1
        assert r1["events"][0]["event"] == "created"

        target.write_text("Alex\nSenior Python Engineer\nExperience: 6 years\n", encoding="utf-8")
        r2 = server._dispatch_tool("watch_directory", {"directory": str(tmp_path)})
        assert any(e["event"] == "modified" for e in r2["events"])

    def test_batch_process_parallel_read_and_search(self) -> None:
        server = FilesystemMCPServer()
        batch = server._dispatch_tool(
            "batch_process",
            {"directory": str(RESUMES_DIR), "operation": "search", "keyword": "Python", "max_workers": 4},
        )
        assert batch["success"] is True
        assert batch["total_files"] == 32
        assert batch["succeeded"] == 32
        assert any(item.get("found") for item in batch["results"])


class TestMultiMCPClientAndAgent:
    def test_multi_mcp_stdio_roundtrip(self, tmp_path: Path) -> None:
        db_file = tmp_path / "test_tracker.db"
        with MultiMCPClient(db_path=db_file) as mcp:
            cfg = mcp.filesystem.read_resource("resume://config")
            assert cfg["name"] == "resume-filesystem-mcp"

            save = mcp.analytics_db.call_tool(
                "save_match_run",
                {
                    "role_title": "Backend Engineer",
                    "query": "Python FastAPI",
                    "candidates": [{"candidate_name": "John Doe", "match_score": 92, "decision": "STRONG HIRE"}],
                },
            )
            assert save["success"] is True
            stats = mcp.analytics_db.read_resource("db://pipeline/stats")
            assert stats["total_match_runs"] == 1
            assert stats["total_candidate_evaluations"] == 1

    def test_refactored_agent_has_no_direct_fs_tools_and_runs_e2e(self, tmp_path: Path) -> None:
        src = (PROJECT_ROOT / "matching_agent.py").read_text(encoding="utf-8")
        assert "from fs_tools import" not in src

        with MCPProfileMatchingAgent(db_path=tmp_path / "agent.db", embedder_provider="tfidf") as agent:
            disc = agent.ask("Discover MCP resources")
            assert "filesystem-mcp" in disc["response"]
            assert "analytics-db-mcp" in disc["response"]

            match = agent.ask("Senior Python Backend Engineer with 5+ years Python, FastAPI, PostgreSQL, Docker")
            assert len(match["shortlist"]) >= 3
            assert any("filesystem.tools/call list_files" in s for s in match["trace"])
            assert any("analytics-db.tools/call save_match_run" in s for s in match["trace"])

            dest = tmp_path / "mcp_report.md"
            save = agent.ask(f"Save report to {dest}")
            assert dest.exists()
            assert "Saved report via Filesystem MCP" in save["response"]

            stats = agent.ask("Show pipeline stats from database")
            assert "Total Match Runs:** 1" in stats["response"]

