"""Automated 2-3 minute demo runner for recording the assignment video.

Clears the terminal, walks through the project structure (hiding secret files
like .env), runs the pytest suite, executes all three live LLM tool-calling
examples, and previews the generated summary file.

Usage:
    # Full paced demo (great for screen recording with Win + Shift + R)
    python demo.py

    # Fast dry-run without pauses
    python demo.py --fast

    # Offline mock mode (if no API key is configured)
    python demo.py --provider mock
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from llm_file_assistant import EXAMPLE_QUERIES, build_assistant

PROJECT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_DIR / "output"
RESUMES_DIR = PROJECT_DIR / "resumes"
HIDDEN_NAMES = {".env", "__pycache__", ".pytest_cache", ".git", ".venv", "venv"}


def _clear_screen() -> None:
    os.system("cls" if os.name == "nt" else "clear")


def _pause(seconds: float, fast: bool) -> None:
    if not fast and seconds > 0:
        time.sleep(seconds)


def _banner(step: str, title: str, subtitle: str = "") -> None:
    line = "=" * 72
    print(f"\n{line}")
    print(f"  {step} | {title}")
    if subtitle:
        print(f"  {subtitle}")
    print(f"{line}\n", flush=True)


def _print_project_structure() -> None:
    print("llm-file-assistant/")
    entries = sorted(
        (p for p in PROJECT_DIR.iterdir() if p.name not in HIDDEN_NAMES),
        key=lambda p: (p.is_file(), p.name.lower()),
    )
    for entry in entries:
        suffix = "/" if entry.is_dir() else ""
        print(f"  - {entry.name}{suffix}")

    if RESUMES_DIR.exists():
        print("\nSample resumes in resumes/ (PDF, DOCX, TXT):")
        for resume in sorted(RESUMES_DIR.iterdir(), key=lambda p: p.name.lower()):
            if resume.is_file():
                print(f"  * {resume.name}")


def _run_pytest() -> bool:
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-v"],
        cwd=str(PROJECT_DIR),
        check=False,
    )
    return result.returncode == 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the complete LLM File System Assistant demo cleanly for video recording."
    )
    parser.add_argument(
        "--provider",
        choices=("auto", "openai", "gemini", "anthropic", "mock"),
        default="auto",
        help="LLM backend to use (default: auto-detect from .env).",
    )
    parser.add_argument(
        "--fast",
        action="store_true",
        help="Skip pacing pauses for a quick dry run.",
    )
    parser.add_argument(
        "--no-clear",
        action="store_true",
        help="Do not clear the terminal at start.",
    )
    args = parser.parse_args(argv)

    os.chdir(PROJECT_DIR)
    if not args.no_clear:
        _clear_screen()

    # Reset output/ so the viewer sees file creation happen live
    if OUTPUT_DIR.exists():
        shutil.rmtree(OUTPUT_DIR)

    # Step 1: Overview
    _banner(
        "STEP 1/4",
        "LLM File System Assistant — Project Overview",
        "Part A: fs_tools.py  |  Part B: llm_file_assistant.py  |  8 Sample Resumes",
    )
    _print_project_structure()
    _pause(5.0, args.fast)

    # Step 2: Automated tests
    _banner(
        "STEP 2/4",
        "Verifying Core File System Tools (Part A)",
        "Running automated pytest suite across PDF, DOCX, TXT, search, write & errors",
    )
    ok = _run_pytest()
    if not ok:
        print("\nTests failed — stopping demo.", file=sys.stderr)
        return 1
    _pause(4.0, args.fast)

    # Step 3: Live LLM tool-calling examples
    try:
        assistant = build_assistant(provider=args.provider, verbose=True)
    except Exception as exc:
        print(f"\nError initializing assistant: {exc}", file=sys.stderr)
        return 1

    _banner(
        "STEP 3/4",
        f"Live LLM Tool Calling Demo (Part B — Provider: {assistant.provider_name.upper()})",
        "Executing all 3 assignment queries automatically with live tool traces",
    )
    _pause(2.0, args.fast)

    for idx, query in enumerate(EXAMPLE_QUERIES, start=1):
        print(f"\n--- Query {idx}/{len(EXAMPLE_QUERIES)}: \"{query}\" ---\n", flush=True)
        answer = assistant.ask(query)
        print(f"\nAssistant Response:\n{answer}\n", flush=True)
        _pause(5.0, args.fast)

    # Step 4: Preview generated summary file
    _banner(
        "STEP 4/4",
        "Generated Output File Verification",
        "Previewing the summary file created programmatically in output/",
    )
    summary_path = OUTPUT_DIR / "summary_resume_john_doe.md"
    if summary_path.exists():
        print(f"File: {summary_path.relative_to(PROJECT_DIR)} ({summary_path.stat().st_size} bytes)\n")
        print(summary_path.read_text(encoding="utf-8"))
    else:
        created_files = list(OUTPUT_DIR.glob("*")) if OUTPUT_DIR.exists() else []
        if created_files:
            chosen = created_files[0]
            print(f"File: {chosen.relative_to(PROJECT_DIR)} ({chosen.stat().st_size} bytes)\n")
            print(chosen.read_text(encoding="utf-8"))
        else:
            print("No summary file was generated inside output/.")

    _pause(4.0, args.fast)
    _banner("DONE", "Demo Complete — Thank You for Watching!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

