"""Automated 3-4 minute demo script for recording the RAG Profile Matching video.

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
import time
from pathlib import Path

from evaluate import run_benchmark
from job_matcher import JobMatcher
from resume_rag import PROJECT_DIR, ResumeRAGPipeline

HIDDEN_NAMES = {".env", "__pycache__", ".pytest_cache", ".ipynb_checkpoints", ".git", ".venv", "venv", "chroma_db"}


def _clear() -> None:
    os.system("cls" if os.name == "nt" else "clear")


def _pause(sec: float, fast: bool) -> None:
    if not fast and sec > 0:
        time.sleep(sec)


def _banner(step: str, title: str, subtitle: str = "") -> None:
    bar = "=" * 76
    print(f"\n{bar}\n  {step} | {title}")
    if subtitle:
        print(f"  {subtitle}")
    print(f"{bar}\n", flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Record-ready demo for RAG Profile Matching.")
    parser.add_argument("--embedder", default="chroma", choices=("auto", "chroma", "tfidf", "openai", "gemini"))
    parser.add_argument("--fast", action="store_true")
    parser.add_argument("--no-clear", action="store_true")
    args = parser.parse_args(argv)

    os.chdir(PROJECT_DIR)
    if not args.no_clear:
        _clear()

    # Step 1: Project overview
    _banner(
        "STEP 1/5",
        "RAG-Based Profile Matching — Project Overview",
        "Reuses Milestone 1 fs_tools.py  |  32 Resumes (PDF/DOCX/TXT)  |  6 JDs  |  ChromaDB",
    )
    for item in sorted((p for p in PROJECT_DIR.iterdir() if p.name not in HIDDEN_NAMES), key=lambda p: (p.is_file(), p.name.lower())):
        suffix = "/" if item.is_dir() else ""
        print(f"  - {item.name}{suffix}")
    resumes = list((PROJECT_DIR / "resumes").glob("*"))
    counts = {ext: sum(1 for r in resumes if r.suffix.lower() == ext) for ext in (".pdf", ".docx", ".txt")}
    print(f"\nDataset: {len(resumes)} resumes {counts} | 6 Job Descriptions | Ground Truth Labels")
    _pause(4.0, args.fast)

    # Step 2: Automated tests
    _banner("STEP 2/5", "Automated Test Suite (pytest -v)", "Chunking, metadata extraction, ChromaDB & hybrid matching")
    res = subprocess.run([sys.executable, "-m", "pytest", "-v"], cwd=str(PROJECT_DIR), check=False)
    if res.returncode != 0:
        return res.returncode
    _pause(3.0, args.fast)

    # Step 3: Part A — Build ChromaDB RAG index
    _banner("STEP 3/5", "Part A — Building Persistent ChromaDB Vector Index", "Section-aware chunking + metadata extraction + embeddings")
    rag = ResumeRAGPipeline(embedder_provider=args.embedder)
    stats = rag.build_index(reset=True)
    print(json.dumps(stats, indent=2))
    print("\nSample extracted candidate metadata:")
    for cand in rag.list_candidates()[:4]:
        print(
            f"  - {cand['candidate_name']} | {cand['experience_years']:g} yrs | "
            f"{cand['degree_level']} | Skills ({cand['skill_count']}): {cand['skills'][:65]}..."
        )
    _pause(4.0, args.fast)

    # Step 4: Part B — Hybrid Job Matching with Must-Have Filters
    _banner("STEP 4/5", "Part B — Hybrid Job Matching Engine", "Semantic + Keyword search with must-have filter: '5+ years Python, FastAPI'")
    matcher = JobMatcher(rag)
    jd_path = PROJECT_DIR / "job_descriptions" / "jd_senior_python_backend.txt"
    match_out = matcher.match(
        job_description=jd_path.read_text(encoding="utf-8"),
        top_k=5,
        requirement_filter="5+ years Python, FastAPI",
        mode="hybrid",
    )
    print(json.dumps(match_out, indent=2))
    _pause(5.0, args.fast)

    # Step 5: Evaluation metrics
    _banner("STEP 5/5", "Performance Metrics — Retrieval Accuracy & Latency", "Comparing Semantic Only vs Keyword Only vs Hybrid vs Hybrid + Filters")
    report = run_benchmark(embedder=args.embedder, save_charts=True)
    print(f"{'Mode':<20} {'Hit@1':>7} {'Rec@5':>7} {'MRR':>7} {'NDCG@5':>8} {'Avg(ms)':>9} {'p95(ms)':>9}")
    print("-" * 74)
    for label, data in report["comparisons"].items():
        s = data["summary"]
        print(
            f"{label:<20} {s['hit_at_1']:>7.3f} {s['recall_at_5']:>7.3f} "
            f"{s['mrr']:>7.3f} {s['ndcg_at_5']:>8.3f} {s['avg_latency_ms']:>9.2f} {s['p95_latency_ms']:>9.2f}"
        )
    print("\nSaved: output/evaluation_report.json & output/benchmark_comparison.png")
    _pause(4.0, args.fast)
    _banner("DONE", "Demo Complete — Thank You for Watching!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

