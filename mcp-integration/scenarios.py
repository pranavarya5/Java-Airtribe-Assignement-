"""6 end-to-end test scenarios verifying MCP protocol, watch/batch, and Multi-MCP agent."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from matching_agent import MCPProfileMatchingAgent
from mcp_client import MultiMCPClient

PROJECT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_DIR / "output"


def run_all_scenarios() -> list[dict[str, object]]:
    blocks: list[str] = ["# Milestone 4: MCP Integration — Test Scenarios Report\n"]
    summary: list[dict[str, object]] = []

    # Scenario 1: JSON-RPC 2.0 Handshake, Discovery & Standard Error Codes
    with MultiMCPClient(db_path=OUTPUT_DIR / "hiring_tracker.db") as mcp:
        fs_tools = [t["name"] for t in mcp.filesystem.list_tools()]
        fs_resources = [r["uri"] for r in mcp.filesystem.list_resources()]
        db_tools = [t["name"] for t in mcp.analytics_db.list_tools()]
        db_resources = [r["uri"] for r in mcp.analytics_db.list_resources()]
        bad_method = mcp.filesystem.request("nonexistent/method")
        bad_resource = mcp.filesystem.request("resources/read", {"uri": "resume://files/missing.pdf"})

        blocks.append(
            "## Scenario 1: JSON-RPC 2.0 Discovery & Error Handling\n"
            f"- **filesystem-mcp tools:** `{fs_tools}`\n"
            f"- **filesystem-mcp resources:** {len(fs_resources)} URIs (sample: `{fs_resources[:4]}`)\n"
            f"- **analytics-db-mcp tools:** `{db_tools}`\n"
            f"- **analytics-db-mcp resources:** `{db_resources}`\n"
            f"- **Unknown method error code:** `{bad_method['error']['code']}` ({bad_method['error']['message']})\n"
            f"- **Missing resource error code:** `{bad_resource['error']['code']}` ({bad_resource['error']['message']})\n"
        )
        summary.append({"scenario": "1. JSON-RPC 2.0 Discovery & Errors", "ok": bad_method["error"]["code"] == -32601 and bad_resource["error"]["code"] == -32002})

        # Scenario 2: watch_directory() live file detection
        with tempfile.TemporaryDirectory() as tmpdir:
            base = mcp.filesystem.call_tool("watch_directory", {"directory": tmpdir, "reset_baseline": True})
            new_file = Path(tmpdir) / "resume_new_candidate.txt"
            new_file.write_text("Alex Rivera\nPython Engineer\nExperience: 5 years\n", encoding="utf-8")
            detected = mcp.filesystem.call_tool("watch_directory", {"directory": tmpdir})
            new_file.write_text("Alex Rivera\nSenior Python Engineer\nExperience: 6 years\n", encoding="utf-8")
            modified = mcp.filesystem.call_tool("watch_directory", {"directory": tmpdir})
            blocks.append(
                "## Scenario 2: `watch_directory()` Live Change Detection\n"
                f"- **Baseline:** mode=`{base['mode']}`, tracked={base['files_tracked']}\n"
                f"- **After create:** `{detected['events']}`\n"
                f"- **After modify:** `{modified['events']}`\n"
            )
            summary.append({"scenario": "2. watch_directory() Detection", "ok": len(detected["events"]) == 1 and detected["events"][0]["event"] == "created"})

        # Scenario 3: batch_process() concurrent read & keyword search
        batch_search = mcp.filesystem.call_tool(
            "batch_process",
            {"directory": str((PROJECT_DIR.parent / "rag-profile-matching" / "resumes").resolve()), "operation": "search", "keyword": "Kubernetes"},
        )
        hits = [r for r in batch_search.get("results", []) if r.get("found")]
        blocks.append(
            "## Scenario 3: `batch_process()` Parallel Keyword Search\n"
            f"- **Files Processed:** {batch_search['total_files']} in **{batch_search['elapsed_ms']} ms** ({batch_search['max_workers']} workers)\n"
            f"- **Kubernetes Matches:** {len(hits)} resumes\n"
            + "\n".join(f"  - `{h['filename']}` ({h['match_count']} match(es))" for h in hits[:6])
            + "\n"
        )
        summary.append({"scenario": "3. batch_process() Parallel Search", "ok": batch_search["succeeded"] == 32 and len(hits) > 0})

    # Scenarios 4-6: Refactored Multi-MCP LangGraph Agent
    with MCPProfileMatchingAgent(db_path=OUTPUT_DIR / "hiring_tracker.db") as agent:
        r_disc = agent.ask("Discover MCP resources and tools")
        r_match = agent.ask("Senior Python Backend Engineer with 5+ years experience in Python, FastAPI, PostgreSQL, Docker")
        r_comp = agent.ask("Compare top 3 matches side by side")
        r_save = agent.ask("Save report to output/mcp_match_report.md")
        r_stats = agent.ask("Show pipeline stats from database")

        blocks.append(f"## Scenario 4: Multi-MCP Discovery via Agent\n{r_disc['response']}\n")
        blocks.append(f"## Scenario 5: LangGraph Match -> Compare -> MCP Save Report\n{r_match['response']}\n\n{r_comp['response']}\n\n{r_save['response']}\n")
        blocks.append(f"## Scenario 6: SQLite Analytics DB MCP Stats\n{r_stats['response']}\n")

        summary.append({"scenario": "4. Multi-MCP Discovery via Agent", "ok": "filesystem-mcp" in r_disc["response"] and "analytics-db-mcp" in r_disc["response"]})
        summary.append({"scenario": "5. Match -> Compare -> Save (MCP)", "ok": len(r_match["shortlist"]) >= 3 and "Saved report" in r_save["response"]})
        summary.append({"scenario": "6. SQLite DB MCP Analytics", "ok": "Total Match Runs" in r_stats["response"]})

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    report_path = OUTPUT_DIR / "mcp_scenarios_report.md"
    report_path.write_text("\n".join(blocks), encoding="utf-8")
    return summary


if __name__ == "__main__":
    results = run_all_scenarios()
    print(f"Completed {len(results)} MCP test scenarios:")
    for r in results:
        status = "PASS" if r["ok"] else "FAIL"
        print(f"  [{status}] {r['scenario']}")
    print(f"Saved report: {OUTPUT_DIR / 'mcp_scenarios_report.md'}")

