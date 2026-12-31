# Milestone 4: MCP Integration (Multi-MCP + LangGraph)

A production-style **Model Context Protocol (MCP `2024-11-05`)** integration refactoring our LangGraph profile-matching agent so **all file I/O and hiring analytics** flow over standardized **JSON-RPC 2.0 stdio** servers instead of direct local tool calls.

## Architecture Diagram (Agent ↔ Multi-MCP)

![Agent to Multi-MCP Architecture Diagram](mcp_architecture_diagram.png)

## Project Structure

```text
mcp-integration/
├── filesystem_mcp_server.py      # Part A: JSON-RPC 2.0 Filesystem MCP Server (+ watch & batch)
├── analytics_db_mcp_server.py    # Bonus: JSON-RPC 2.0 SQLite Hiring Analytics DB MCP Server
├── mcp_client.py                 # Real stdio JSON-RPC 2.0 MCPStdioClient & MultiMCPClient
├── matching_agent.py             # Part B: Refactored LangGraph agent (zero direct fs_tools calls)
├── mcp_config.json               # Server configuration (dirs, extensions, blocked files, workers)
├── generate_diagram.py           # Generates mcp_architecture_diagram.png
├── mcp_architecture_diagram.png  # Visual Agent <-> Multi-MCP interaction diagram
├── scenarios.py                  # 6 end-to-end MCP test scenarios -> output/mcp_scenarios_report.md
├── demo.py                       # Record-ready 5-6 minute video demo runner (hides .env)
├── output/                       # Saved match report & scenarios report
├── tests/
│   └── test_mcp_integration.py   # Automated pytest suite
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

## Part A: Filesystem MCP Server (`filesystem_mcp_server.py`)

- **JSON-RPC 2.0 Compliant (`2024-11-05`):** Supports `initialize`, `notifications/initialized`, `ping`, `tools/list`, `tools/call`, `resources/list`, `resources/templates/list`, and `resources/read`.
- **Standard Error Codes:** `-32700` (Parse Error), `-32600` (Invalid Request), `-32601` (Method Not Found), `-32602` (Invalid Params), `-32603` (Internal Error), `-32002` (Resource Not Found).
- **Milestone 1 Tools Exposed as MCP Tools & Resources:**
  - Tools: `read_file`, `list_files`, `write_file`, `search_in_file`
  - Resources: `resume://files/{filename}`, `resume://directory/summary`, `resume://config`
- **New MCP-Specific Capabilities:**
  - **`watch_directory()`** — monitors a directory for `created`, `modified`, and `deleted` resume events (stateful snapshot diffing or active polling).
  - **`batch_process()`** — concurrently reads or searches multiple resume files using `ThreadPoolExecutor` with timing metrics.
- **Configuration & Security:** Driven by `mcp_config.json` + env overrides; blocks protected files such as `.env`.

## Part B: Refactored LangGraph Agent + Bonus Multi-MCP

- **No direct file system imports:** `matching_agent.py` delegates every file read, list, search, watch, batch, and write call to `filesystem_mcp_server.py` through `MultiMCPClient`.
- **Bonus Second MCP Server (`analytics_db_mcp_server.py`):** Persists match runs, candidate scores, and hiring decisions in **SQLite** and exposes `db://pipeline/stats` and `db://runs/recent` resources over JSON-RPC 2.0.

## Setup & Usage

```powershell
cd mcp-integration
pip install -r requirements.txt

# 1. Run automated pytest suite (JSON-RPC, error codes, watch, batch & Multi-MCP agent)
pytest -v

# 2. Run all 6 end-to-end MCP test scenarios
python scenarios.py

# 3. Run the record-ready 5-6 minute demo
python demo.py
```

### Raw JSON-RPC 2.0 Example
```json
{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "batch_process", "arguments": {"directory": "../rag-profile-matching/resumes", "operation": "search", "keyword": "Kubernetes"}}}
```

## 5–6 Minute Demo Video Outline
1. Open a standalone PowerShell window inside `mcp-integration/` and press **`Win + Shift + R`** selecting **only** that window.
2. Run `python demo.py`:
   - **Step 1/6:** Architecture overview
   - **Step 2/6:** `pytest -v` test suite
   - **Step 3/6:** Live MCP handshake, tool/resource discovery & JSON-RPC 2.0 error code `-32601`
   - **Step 4/6:** Live `watch_directory()` event detection & `batch_process()` parallel search across 32 resumes
   - **Step 5/6:** Refactored Multi-MCP LangGraph agent matching, comparing, saving report via MCP, and reading SQLite analytics
3. Briefly show `mcp_architecture_diagram.png` and `output/mcp_scenarios_report.md` (and ~30s of `filesystem_mcp_server.py` + `matching_agent.py`).

## Submission Checklist
- [x] `filesystem_mcp_server.py` (JSON-RPC 2.0, resources, `watch_directory`, `batch_process`, config)
- [x] Bonus `analytics_db_mcp_server.py` (SQLite Multi-MCP server)
- [x] Refactored `matching_agent.py` using `MultiMCPClient` (zero direct `fs_tools` imports)
- [x] Visual Agent ↔ MCP diagram (`mcp_architecture_diagram.png`)
- [x] 6 end-to-end test scenarios (`scenarios.py` → `output/mcp_scenarios_report.md`)
- [x] Automated `pytest` suite (`tests/test_mcp_integration.py`)
- [ ] Record 5–6 minute demo video & submit links

