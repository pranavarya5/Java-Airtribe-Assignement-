"""Automated 5-6 minute demo script for recording the Milestone 4 MCP Integration video.

Usage:
    python demo.py
    python demo.py --fast
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from matching_agent import MCPProfileMatchingAgent
from mcp_client import MultiMCPClient

PROJECT_DIR = Path(__file__).resolve().parent
HIDDEN_NAMES = {".env", "__pycache__", ".pytest_cache", ".git", ".venv", "venv", "chroma_db"}


def _clear() -> None:
    os.system("cls" if os.name == "nt" else "clear")


def _pause(sec: float, fast: bool) -> None:
    if not fast and sec > 0:
        time.sleep(sec)


def _banner(step: str, title: str, subtitle: str = "") -> None:
    bar = "=" * 78
    print(f"\n{bar}\n  {step} | {title}")
    if subtitle:
        print(f"  {subtitle}")
    print(f"{bar}\n", flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record-ready demo for Milestone 4 MCP Integration.")
    parser.add_argument("--fast", action="store_true")
    parser.add_argument("--no-clear", action="store_true")
    args = parser.parse_args(argv)

    os.chdir(PROJECT_DIR)
    if not args.no_clear:
        _clear()

    # Step 1: Overview
    _banner(
        "STEP 1/6",
        "Milestone 4: MCP Integration — Architecture Overview",
        "Zero direct file I/O in agent  |  2 JSON-RPC 2.0 MCP Servers (Filesystem + SQLite DB)",
    )
    for item in sorted((p for p in PROJECT_DIR.iterdir() if p.name not in HIDDEN_NAMES), key=lambda p: (p.is_file(), p.name.lower())):
        print(f"  - {item.name}{'/' if item.is_dir() else ''}")
    print("\nVisual diagram: mcp_architecture_diagram.png")
    _pause(4.0, args.fast)

    # Step 2: Automated tests
    _banner("STEP 2/6", "Automated Test Suite (pytest -v)", "Testing JSON-RPC 2.0 compliance, errors, watch, batch & Multi-MCP agent")
    res = subprocess.run([sys.executable, "-m", "pytest", "-v"], cwd=str(PROJECT_DIR), check=False)
    if res.returncode != 0:
        return res.returncode
    _pause(4.0, args.fast)

    # Step 3: Raw MCP protocol discovery & error handling
    _banner("STEP 3/6", "MCP Server Handshake, Resource Discovery & Error Codes", "Live stdio JSON-RPC 2.0 communication with both MCP servers")
    with MultiMCPClient(db_path=PROJECT_DIR / "output" / "demo_tracker.db") as mcp:
        print("filesystem-mcp info:", json.dumps(mcp.filesystem.server_info.get("serverInfo"), indent=2))
        print("filesystem-mcp tools:", [t["name"] for t in mcp.filesystem.list_tools()])
        print("filesystem-mcp config resource:", json.dumps(mcp.filesystem.read_resource("resume://config"), indent=2))
        print("\nanalytics-db-mcp tools:", [t["name"] for t in mcp.analytics_db.list_tools()])
        print("analytics-db-mcp resources:", [r["uri"] for r in mcp.analytics_db.list_resources()])
        bad = mcp.filesystem.request("unknown/method")
        print("\nJSON-RPC 2.0 error response for unknown method:", json.dumps(bad))
        _pause(5.0, args.fast)

        # Step 4: New MCP Capabilities (watch_directory + batch_process)
        _banner("STEP 4/6", "New MCP Capabilities: watch_directory() & batch_process()", "Live new-file event detection + parallel keyword search across 32 resumes")
        with tempfile.TemporaryDirectory() as tmpdir:
            mcp.filesystem.call_tool("watch_directory", {"directory": tmpdir, "reset_baseline": True})
            f = Path(tmpdir) / "resume_jordan_blake.txt"
            f.write_text("Jordan Blake\nPython Engineer\nExperience: 5 years\n", encoding="utf-8")
            ev = mcp.filesystem.call_tool("watch_directory", {"directory": tmpdir})
            print("watch_directory() detected event:", json.dumps(ev["events"], indent=2))

        resumes_dir = str((PROJECT_DIR.parent / "rag-profile-matching" / "resumes").resolve())
        batch = mcp.filesystem.call_tool("batch_process", {"directory": resumes_dir, "operation": "search", "keyword": "Kubernetes"})
        hits = [r["filename"] for r in batch["results"] if r.get("found")]
        print(f"\nbatch_process('Kubernetes'): processed {batch['total_files']} files in {batch['elapsed_ms']} ms")
        print(f"Matches ({len(hits)}): {', '.join(hits[:8])}")
        _pause(5.0, args.fast)

    # Step 5: Refactored Multi-MCP LangGraph Agent
    _banner("STEP 5/6", "Refactored LangGraph Agent (Multi-MCP End-to-End)", "Uses filesystem-mcp for I/O + analytics-db-mcp for SQLite persistence")
    with MCPProfileMatchingAgent(db_path=PROJECT_DIR / "output" / "demo_tracker.db") as agent:
        for q in (
            "Senior Python Backend Engineer with 5+ years experience in Python, FastAPI, PostgreSQL, Docker",
            "Compare top 3 matches side by side",
            "Save report to output/demo_mcp_report.md",
            "Show pipeline stats from database",
        ):
            print(f"\nYou > {q}")
            out = agent.ask(q)
            print("[MCP + Graph Trace]")
            for step in out["trace"]:
                print(f"  {step}")
            print(f"\nAgent >\n{out['response']}\n", flush=True)
            _pause(4.0, args.fast)

    _banner("DONE", "Milestone 4 Demo Complete — Thank You for Watching!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

