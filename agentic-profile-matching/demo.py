"""Automated 5-6 minute demo runner for recording the Agentic Profile Matching video.

Usage:
    python demo.py
    python demo.py --fast
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from agent_tools import PROJECT_DIR
from matching_agent import ProfileMatchingAgent
from scripts.generate_100_resumes import OUT_DIR as RESUMES_100_DIR, generate_100

HIDDEN_NAMES = {".env", "__pycache__", ".pytest_cache", ".git", ".venv", "venv", "chroma_db", "chroma_db_100"}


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


def _run_turn(agent: ProfileMatchingAgent, query: str, fast: bool, pause_sec: float = 5.0) -> None:
    print(f"\nYou > {query}\n", flush=True)
    out = agent.ask(query)
    print("[LangGraph Reasoning Trace]")
    for line in out["trace"]:
        print(f"  {line}")
    print(f"\nAgent >\n{out['response']}\n", flush=True)
    _pause(pause_sec, fast)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record-ready demo for Agentic Profile Matching.")
    parser.add_argument("--fast", action="store_true", help="Skip pauses for a quick dry run.")
    parser.add_argument("--no-clear", action="store_true", help="Do not clear screen at start.")
    args = parser.parse_args(argv)

    os.chdir(PROJECT_DIR)
    if not args.no_clear:
        _clear()

    # Step 1: Architecture overview
    _banner(
        "STEP 1/6",
        "LangGraph Agentic Profile Matching — Architecture",
        "Reuses M1 (fs_tools.py) + M2 (ChromaDB RAG) + New Agent Tools & StateGraph",
    )
    for item in sorted((p for p in PROJECT_DIR.iterdir() if p.name not in HIDDEN_NAMES), key=lambda p: (p.is_file(), p.name.lower())):
        suffix = "/" if item.is_dir() else ""
        print(f"  - {item.name}{suffix}")
    print("\nGraph Flow:")
    print("  START -> parse_jd -> extract_requirements -> search_resumes")
    print("        -> rank_candidates -> generate_report -> human_feedback_loop -> END")
    print("  (Includes follow-up shortcut edges + human feedback refinement loop!)")
    _pause(5.0, args.fast)

    # Step 2: Unit & integration tests
    _banner("STEP 2/6", "Automated Test Suite (pytest -v)", "Testing LangGraph state, tools, refinement diffs & 3-round screening")
    res = subprocess.run([sys.executable, "-m", "pytest", "-v"], cwd=str(PROJECT_DIR), check=False)
    if res.returncode != 0:
        return res.returncode
    _pause(4.0, args.fast)

    # Step 3: Part B — Conversational search + iterative refinement
    _banner("STEP 3/6", "Part B — Natural Language Search & Iterative Refinement", "Demonstrates stateful conversation + rank-change diff explanations")
    agent = ProfileMatchingAgent(in_memory=True, collection_name="demo_m2_pool")
    _run_turn(
        agent,
        "Find me candidates with React and 3+ years experience",
        args.fast,
        pause_sec=6.0,
    )
    _run_turn(
        agent,
        "Compare the top 3 matches side by side",
        args.fast,
        pause_sec=6.0,
    )

    # Step 4: Iterative refinement + pairwise explanation
    _banner("STEP 4/6", "Iterative Refinement & Pairwise Reasoning", "Agent re-ranks on updated requirements and explains movements")
    agent.reset()
    _run_turn(
        agent,
        "Senior Python Backend Engineer with 5+ years experience in Python, FastAPI, PostgreSQL, Docker, AWS. Nice to have: Redis, Kafka.",
        args.fast,
        pause_sec=5.0,
    )
    _run_turn(
        agent,
        "Now require Kubernetes and 6+ years experience",
        args.fast,
        pause_sec=6.0,
    )
    _run_turn(
        agent,
        "Why did John rank higher than Ananya?",
        args.fast,
        pause_sec=5.0,
    )

    # Step 5: Interview questions & saving report
    _banner("STEP 5/6", "Tailored Interview Questions & Report Export", "Uses Milestone 1 read_file + write_file tools")
    _run_turn(
        agent,
        "Generate interview questions for the top candidate",
        args.fast,
        pause_sec=6.0,
    )
    _run_turn(
        agent,
        "Save report to output/demo_match_report.md",
        args.fast,
        pause_sec=3.0,
    )

    # Step 6: Part C — 100-resume multi-round screening
    _banner(
        "STEP 6/6",
        "Part C — Multi-Round Screening (100 Resumes -> Top 10 -> Final Hire/No-Hire)",
        "Round 1: Initial Screen | Round 2: Deep Analysis | Round 3: Hire Recommendations",
    )
    if not RESUMES_100_DIR.exists() or len(list(RESUMES_100_DIR.iterdir())) < 100:
        generate_100(RESUMES_100_DIR)
    agent_100 = ProfileMatchingAgent(
        resumes_dir=RESUMES_100_DIR,
        chroma_dir=PROJECT_DIR / "chroma_db_100",
        collection_name="demo_100_pool",
    )
    _run_turn(
        agent_100,
        "Run multi-round screening on 100 resumes for a Senior Python Backend Engineer requiring 5+ years Python, FastAPI, PostgreSQL, Docker. Nice to have: AWS, Redis, Kubernetes.",
        args.fast,
        pause_sec=8.0,
    )

    _banner("DONE", "Demo Complete — Thank You for Watching!", "Visual diagram saved at state_machine_diagram.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

