"""Interactive CLI chat interface for the LangGraph Profile Matching Agent.

Usage:
    python chat_cli.py
    python chat_cli.py --use-100-resumes
"""

from __future__ import annotations

import argparse
from pathlib import Path

from agent_tools import DEFAULT_RESUMES_DIR, PROJECT_DIR
from matching_agent import ProfileMatchingAgent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Interactive chat CLI for Agentic Profile Matching.")
    parser.add_argument("--resumes-dir", default=str(DEFAULT_RESUMES_DIR))
    parser.add_argument("--use-100-resumes", action="store_true", help="Use resumes_100/ for Part C multi-round screening.")
    parser.add_argument("--show-trace", action="store_true", default=True, help="Print LangGraph node & tool trace per turn.")
    args = parser.parse_args(argv)

    resumes_dir = PROJECT_DIR / "resumes_100" if args.use_100_resumes else Path(args.resumes_dir)
    chroma_dir = PROJECT_DIR / ("chroma_db_100" if args.use_100_resumes else "chroma_db")
    collection = "agentic_resumes_100" if args.use_100_resumes else "agentic_resumes_rag"

    print("Initializing LangGraph Profile Matching Agent...")
    agent = ProfileMatchingAgent(
        resumes_dir=resumes_dir,
        chroma_dir=chroma_dir,
        collection_name=collection,
    )
    print(f"Ready! Indexed {len(agent.rag.list_candidates())} resumes ({agent.rag.collection.count()} chunks).")
    print("Type a natural-language query, 'help', 'reset', or 'exit'.\n")

    while True:
        try:
            user_input = input("You > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting.")
            break

        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit", "q"}:
            print("Goodbye!")
            break
        if user_input.lower() == "reset":
            agent.reset()
            print("Agent state reset.\n")
            continue

        out = agent.ask(user_input)
        if args.show_trace:
            print("\n[Agent Reasoning Trace]")
            for step in out["trace"]:
                print(f"  {step}")
        print(f"\nAgent >\n{out['response']}\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

