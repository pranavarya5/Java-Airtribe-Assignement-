"""Generate a clean architecture diagram illustrating Agent <-> Multi-MCP interaction."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt

OUT_PATH = Path(__file__).resolve().parent / "mcp_architecture_diagram.png"


def generate_diagram(out_path: Path = OUT_PATH) -> Path:
    fig, ax = plt.subplots(figsize=(14, 7.2))
    ax.set_xlim(0, 14)
    ax.set_ylim(0, 7.2)
    ax.axis("off")
    fig.patch.set_facecolor("#FFFFFF")

    ax.text(7.0, 6.72, "Milestone 4: LangGraph Agent <-> Multi-MCP Architecture", ha="center", va="center", fontsize=15.5, fontweight="bold", color="#111827")
    ax.text(7.0, 6.30, "Zero direct file I/O in the agent — all tools & resources flow over JSON-RPC 2.0 (MCP 2024-11-05) stdio", ha="center", va="center", fontsize=9.8, color="#4B5563")

    def box(x: float, y: float, w: float, h: float, title: str, body: str, fc: str, ec: str, title_size: float = 10.2) -> None:
        p = mpatches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.06,rounding_size=0.14", facecolor=fc, edgecolor=ec, linewidth=1.9)
        ax.add_patch(p)
        ax.text(x + w / 2, y + h - 0.30, title, ha="center", va="center", fontsize=title_size, fontweight="bold", color="#111827")
        if body:
            ax.text(x + w / 2, y + (h - 0.42) / 2, body, ha="center", va="center", fontsize=8.0, color="#374151", linespacing=1.45)

    def arrow(x1: float, y1: float, x2: float, y2: float, label: str = "", lx: float = 0, ly: float = 0, color: str = "#374151", ls: str = "-", rad: float = 0.0) -> None:
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(arrowstyle="<|-|>", color=color, lw=1.8, linestyle=ls, connectionstyle=f"arc3,rad={rad}"))
        if label:
            ax.text(lx, ly, label, ha="center", va="center", fontsize=7.8, fontweight="bold", color=color, bbox=dict(boxstyle="round,pad=0.2", fc="#FFFFFF", ec="none"))

    # Top: LangGraph Agent container
    agent_bg = mpatches.FancyBboxPatch((0.6, 3.95), 12.8, 1.95, boxstyle="round,pad=0.06,rounding_size=0.18", facecolor="#EEF2FF", edgecolor="#4F46E5", linewidth=2.0)
    ax.add_patch(agent_bg)
    ax.text(7.0, 5.62, "Refactored LangGraph Agent (matching_agent.py)", ha="center", va="center", fontsize=11.0, fontweight="bold", color="#312E81")

    nodes = [
        (1.0, "parse_jd", "Intent &\nrouting"),
        (3.45, "extract_\nrequirements", "must-have vs\nnice-to-have"),
        (5.90, "mcp_search", "Hybrid RAG +\nMCP read_file"),
        (8.35, "mcp_persist_\nand_report", "DB save + MD\nexport"),
        (10.80, "human_\nfeedback", "Refine loop\nor END"),
    ]
    for x, title, sub in nodes:
        box(x, 4.20, 2.05, 1.12, title, sub, "#FFFFFF", "#4F46E5", title_size=9.3)
    for i in range(len(nodes) - 1):
        ax.annotate("", xy=(nodes[i + 1][0] - 0.04, 4.76), xytext=(nodes[i][0] + 2.09, 4.76), arrowprops=dict(arrowstyle="-|>,head_width=0.3,head_length=0.5", color="#4F46E5", lw=1.7))

    # Middle: MultiMCPClient bridge
    box(3.3, 2.65, 7.4, 0.90, "MultiMCPClient (mcp_client.py)", "Standardized JSON-RPC 2.0 stdio pipes  ·  initialize  ·  tools/list  ·  tools/call  ·  resources/list  ·  resources/read", "#FEF3C7", "#D97706", title_size=10.5)
    arrow(7.0, 3.93, 7.0, 3.57, label="MCP calls", lx=7.65, ly=3.75, color="#D97706")

    # Bottom Left: Filesystem MCP Server
    box(
        0.7,
        0.45,
        6.1,
        1.75,
        "Filesystem MCP Server (filesystem_mcp_server.py)",
        "Tools: read_file · list_files · write_file · search_in_file\n"
        "New MCP Tools: watch_directory() · batch_process()\n"
        "Resources: resume://files/{name} · resume://directory/summary · resume://config\n"
        "Error Codes: -32700 · -32600 · -32601 · -32602 · -32002",
        "#ECFDF5",
        "#059669",
        title_size=10.0,
    )

    # Bottom Right: Analytics DB MCP Server (Bonus)
    box(
        7.2,
        0.45,
        6.1,
        1.75,
        "Analytics DB MCP Server — Bonus (analytics_db_mcp_server.py)",
        "Tools: save_match_run · record_decision · get_top_candidates · get_pipeline_stats\n"
        "Resources: db://pipeline/stats · db://runs/recent\n"
        "Backend: Persistent SQLite Database (hiring_tracker.db)\n"
        "JSON-RPC 2.0 compliant over stdio",
        "#F3E8FF",
        "#7C3AED",
        title_size=10.0,
    )

    arrow(5.2, 2.63, 3.75, 2.22, label="JSON-RPC 2.0", lx=4.0, ly=2.47, color="#059669")
    arrow(8.8, 2.63, 10.25, 2.22, label="JSON-RPC 2.0", lx=10.0, ly=2.47, color="#7C3AED")

    plt.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(out_path, dpi=160, bbox_inches="tight")
    plt.close(fig)
    return out_path


if __name__ == "__main__":
    p = generate_diagram()
    print(f"Saved MCP diagram: {p}")

