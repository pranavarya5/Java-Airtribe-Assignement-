"""Generate a clean visual state machine diagram for the LangGraph Profile Matching Agent.

Outputs:
    state_machine_diagram.png
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt

PROJECT_DIR = Path(__file__).resolve().parent
OUT_PATH = PROJECT_DIR / "state_machine_diagram.png"


def generate_diagram(out_path: Path = OUT_PATH) -> Path:
    fig, ax = plt.subplots(figsize=(14, 6.2))
    ax.set_xlim(0, 14)
    ax.set_ylim(0, 6.2)
    ax.axis("off")
    fig.patch.set_facecolor("#FFFFFF")

    ax.text(
        7.0,
        5.65,
        "LangGraph Agentic Profile Matching — State Machine Diagram",
        ha="center",
        va="center",
        fontsize=15,
        fontweight="bold",
        color="#111827",
    )
    ax.text(
        7.0,
        5.22,
        "Reuses Milestone 1 (fs_tools.py) & Milestone 2 (ChromaDB RAG) + New Agent Tools & Human Feedback Loop",
        ha="center",
        va="center",
        fontsize=9.5,
        color="#4B5563",
    )

    def box(x: float, y: float, w: float, h: float, title: str, sub: str, fc: str, ec: str) -> None:
        patch = mpatches.FancyBboxPatch(
            (x, y),
            w,
            h,
            boxstyle="round,pad=0.06,rounding_size=0.14",
            facecolor=fc,
            edgecolor=ec,
            linewidth=1.8,
        )
        ax.add_patch(patch)
        ax.text(x + w / 2, y + h * 0.62, title, ha="center", va="center", fontsize=9.8, fontweight="bold", color="#111827")
        if sub:
            ax.text(x + w / 2, y + h * 0.28, sub, ha="center", va="center", fontsize=7.6, color="#374151")

    def circle(cx: float, cy: float, r: float, label: str, fc: str, ec: str) -> None:
        c = mpatches.Circle((cx, cy), r, facecolor=fc, edgecolor=ec, linewidth=2.0)
        ax.add_patch(c)
        ax.text(cx, cy, label, ha="center", va="center", fontsize=8.5, fontweight="bold", color="#FFFFFF")

    def arrow(x1: float, y1: float, x2: float, y2: float, color: str = "#374151", ls: str = "-", rad: float = 0.0, label: str = "", lx: float = 0, ly: float = 0) -> None:
        ax.annotate(
            "",
            xy=(x2, y2),
            xytext=(x1, y1),
            arrowprops=dict(
                arrowstyle="-|>,head_width=0.35,head_length=0.55",
                color=color,
                lw=1.7,
                linestyle=ls,
                connectionstyle=f"arc3,rad={rad}",
            ),
        )
        if label:
            ax.text(lx, ly, label, ha="center", va="center", fontsize=7.8, fontweight="bold", color=color, bbox=dict(boxstyle="round,pad=0.18", fc="#FFFFFF", ec="none"))

    # Top main pipeline nodes
    y_main = 3.05
    h_main = 1.1
    circle(0.55, y_main + h_main / 2, 0.36, "START", "#111827", "#111827")
    box(1.25, y_main, 1.65, h_main, "parse_jd", "Intent & query\nrouting", "#EEF2FF", "#4F46E5")
    box(3.30, y_main, 1.85, h_main, "extract_\nrequirements", "must-have vs\nnice-to-have", "#E0F2FE", "#0284C7")
    box(5.55, y_main, 1.75, h_main, "search_resumes", "M2 ChromaDB\nhybrid RAG", "#ECFDF5", "#059669")
    box(7.70, y_main, 1.75, h_main, "rank_candidates", "Score, gaps &\n3-round screen", "#FEF3C7", "#D97706")
    box(9.85, y_main, 1.80, h_main, "generate_report", "Compare, Qs &\nMarkdown report", "#FCE7F3", "#DB2777")
    box(12.05, y_main, 1.50, h_main, "human_\nfeedback", "Approve or\nrefine criteria", "#F3E8FF", "#7C3AED")
    circle(12.80, 1.25, 0.36, "END", "#111827", "#111827")

    # Main straight arrows
    arrow(0.92, y_main + h_main / 2, 1.23, y_main + h_main / 2)
    arrow(2.92, y_main + h_main / 2, 3.28, y_main + h_main / 2, label="search /\nrefine", lx=3.10, ly=2.66, color="#4F46E5")
    arrow(5.17, y_main + h_main / 2, 5.53, y_main + h_main / 2)
    arrow(7.32, y_main + h_main / 2, 7.68, y_main + h_main / 2)
    arrow(9.47, y_main + h_main / 2, 9.83, y_main + h_main / 2)
    arrow(11.67, y_main + h_main / 2, 12.03, y_main + h_main / 2)
    arrow(12.80, y_main - 0.02, 12.80, 1.63, color="#111827", label="done", lx=13.25, ly=2.35)

    # Shortcut edge for follow-up intents (compare / explain / interview Qs / save)
    arrow(
        2.07,
        y_main + h_main + 0.04,
        10.75,
        y_main + h_main + 0.04,
        color="#DB2777",
        ls="--",
        rad=-0.16,
        label="Follow-up intents: compare / explain why / interview questions / save report",
        lx=6.4,
        ly=4.86,
    )

    # Human feedback loop back to extract_requirements
    arrow(
        12.40,
        y_main - 0.04,
        4.22,
        y_main - 0.04,
        color="#7C3AED",
        ls="--",
        rad=-0.20,
        label="Human Feedback Loop: adjust requirements & re-rank with diff explanations",
        lx=8.2,
        ly=2.12,
    )

    # Tools strip at the bottom
    box(1.25, 0.38, 10.65, 0.85, "Available Agent Tools", "M1: read_file · list_files · write_file · search_in_file   |   M2: rag_search_resumes (ChromaDB)   |   M3: extract_requirements · compare_candidates · generate_interview_questions", "#F9FAFB", "#9CA3AF")

    plt.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(out_path, dpi=160, bbox_inches="tight")
    plt.close(fig)
    return out_path


if __name__ == "__main__":
    p = generate_diagram()
    print(f"Saved diagram: {p}")
