"""Benchmark evaluation suite for the RAG-Based Profile Matching Engine.

Evaluates retrieval accuracy and query latency across all 6 job descriptions in
``job_descriptions/ground_truth.json``, comparing:
- Semantic-only search (ChromaDB dense embeddings)
- Keyword-only search (canonical skill overlap)
- Hybrid search (semantic + keyword with configurable alpha)

Metrics reported:
- Hit@1, Precision@K, Recall@K, MRR (Mean Reciprocal Rank), NDCG@K
- Average, p50, and p95 query latency (ms)

Usage:
    python evaluate.py
    python evaluate.py --embedder chroma --save-charts
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from job_matcher import JobMatcher
from resume_rag import DEFAULT_RESUMES_DIR, PROJECT_DIR, ResumeRAGPipeline

DEFAULT_GT_PATH = PROJECT_DIR / "job_descriptions" / "ground_truth.json"
DEFAULT_OUTPUT_DIR = PROJECT_DIR / "output"


def _dcg(relevances: list[int]) -> float:
    return sum((rel / math.log2(idx + 2)) for idx, rel in enumerate(relevances))


def _ndcg_at_k(ranked_names: list[str], relevant: set[str], k: int) -> float:
    top_k = ranked_names[:k]
    gains = [1 if name in relevant else 0 for name in top_k]
    ideal_len = min(len(relevant), k)
    ideal = [1] * ideal_len
    denom = _dcg(ideal)
    return (_dcg(gains) / denom) if denom > 0 else 0.0


def _average_metrics(rows: list[dict[str, Any]]) -> dict[str, float]:
    latencies = [r["latency_ms"] for r in rows]
    return {
        "hit_at_1": round(float(np.mean([r["hit_at_1"] for r in rows])), 4),
        "precision_at_5": round(float(np.mean([r["precision_at_5"] for r in rows])), 4),
        "recall_at_5": round(float(np.mean([r["recall_at_5"] for r in rows])), 4),
        "mrr": round(float(np.mean([r["mrr"] for r in rows])), 4),
        "ndcg_at_5": round(float(np.mean([r["ndcg_at_5"] for r in rows])), 4),
        "avg_latency_ms": round(float(np.mean(latencies)), 2),
        "p50_latency_ms": round(float(np.percentile(latencies, 50)), 2),
        "p95_latency_ms": round(float(np.percentile(latencies, 95)), 2),
    }


def evaluate_mode(
    matcher: JobMatcher,
    ground_truth: list[dict[str, Any]],
    mode: str,
    alpha: float = 0.60,
    use_filters: bool = False,
) -> dict[str, Any]:
    """Run all ground-truth JDs for a single retrieval mode and return detailed metrics."""
    per_jd: list[dict[str, Any]] = []
    for item in ground_truth:
        jd_path = PROJECT_DIR / item["filepath"]
        jd_text = jd_path.read_text(encoding="utf-8")
        relevant = set(item["relevant_candidates"])

        result = matcher.match(
            job_description=jd_text,
            top_k=10,
            alpha=alpha,
            mode=mode,
            must_have_skills=item["must_have_skills"] if use_filters else None,
            min_experience_years=item["min_experience_years"] if use_filters else None,
        )
        ranked = [m["candidate_name"] for m in result["top_matches"]]
        top5 = ranked[:5]
        denom = min(5, len(relevant)) if use_filters else 5
        hits_top5 = sum(1 for name in top5 if name in relevant)
        precision_at_5 = hits_top5 / denom if denom > 0 else 0.0
        recall_at_5 = hits_top5 / len(relevant) if relevant else 0.0
        hit_at_1 = 1.0 if (ranked and ranked[0] in relevant) else 0.0

        rr = 0.0
        for idx, name in enumerate(ranked, start=1):
            if name in relevant:
                rr = 1.0 / idx
                break

        ndcg = _ndcg_at_k(ranked, relevant, k=5)

        per_jd.append(
            {
                "jd_id": item["id"],
                "title": item["title"],
                "top_3": ranked[:3],
                "hit_at_1": hit_at_1,
                "precision_at_5": round(precision_at_5, 4),
                "recall_at_5": round(recall_at_5, 4),
                "mrr": round(rr, 4),
                "ndcg_at_5": round(ndcg, 4),
                "latency_ms": result["latency_ms"],
                "qualified_count": result["total_qualified_candidates"],
            }
        )

    return {
        "mode": mode,
        "alpha": alpha,
        "use_filters": use_filters,
        "summary": _average_metrics(per_jd),
        "per_jd": per_jd,
    }


def save_benchmark_chart(report: dict[str, Any], out_path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    labels = list(report["comparisons"].keys())
    metrics = ["hit_at_1", "recall_at_5", "mrr", "ndcg_at_5"]
    pretty = ["Hit@1", "Recall@5", "MRR", "NDCG@5"]

    x = np.arange(len(metrics))
    width = 0.8 / max(1, len(labels))

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.5))
    colors = ["#4F46E5", "#0EA5E9", "#10B981", "#F59E0B"]

    for idx, label in enumerate(labels):
        summary = report["comparisons"][label]["summary"]
        values = [summary[m] for m in metrics]
        ax1.bar(x + idx * width, values, width=width, label=label, color=colors[idx % len(colors)])

    ax1.set_title("Retrieval Accuracy Comparison")
    ax1.set_xticks(x + width * (len(labels) - 1) / 2)
    ax1.set_xticklabels(pretty)
    ax1.set_ylim(0, 1.25)
    ax1.set_ylabel("Score (0 - 1)")
    ax1.legend(fontsize=8, loc="upper center", ncol=2, frameon=True)
    ax1.grid(axis="y", alpha=0.3)

    lat_vals = [report["comparisons"][lbl]["summary"]["avg_latency_ms"] for lbl in labels]
    bars = ax2.bar(labels, lat_vals, color=colors[: len(labels)])
    ax2.set_title("Average Query Latency (ms)")
    ax2.set_ylabel("Milliseconds")
    ax2.set_ylim(0, max(lat_vals) * 1.18 if lat_vals else 100)
    ax2.tick_params(axis="x", rotation=15)
    ax2.grid(axis="y", alpha=0.3)
    for bar, val in zip(bars, lat_vals):
        ax2.text(bar.get_x() + bar.get_width() / 2, val + max(lat_vals) * 0.02, f"{val:.1f}ms", ha="center", va="bottom", fontsize=9)

    fig.suptitle(f"RAG Profile Matching Benchmark ({report['embedder']})", fontweight="bold")
    plt.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(out_path, dpi=150)
    plt.close(fig)


def run_benchmark(
    embedder: str = "chroma",
    alpha: float = 0.60,
    save_charts: bool = True,
    in_memory: bool = False,
) -> dict[str, Any]:
    ground_truth = json.loads(DEFAULT_GT_PATH.read_text(encoding="utf-8"))
    rag = ResumeRAGPipeline(
        resumes_dir=DEFAULT_RESUMES_DIR,
        embedder_provider=embedder,
        in_memory=in_memory,
    )
    build_stats = rag.build_index(reset=True)
    matcher = JobMatcher(rag)

    comparisons = {
        "Semantic Only": evaluate_mode(matcher, ground_truth, mode="semantic"),
        "Keyword Only": evaluate_mode(matcher, ground_truth, mode="keyword"),
        f"Hybrid (a={alpha})": evaluate_mode(matcher, ground_truth, mode="hybrid", alpha=alpha),
        "Hybrid + Filters": evaluate_mode(matcher, ground_truth, mode="hybrid", alpha=alpha, use_filters=True),
    }

    report: dict[str, Any] = {
        "embedder": rag.embedder.name,
        "build_stats": build_stats,
        "num_resumes": build_stats["resumes_indexed"],
        "num_chunks": build_stats["chunks_indexed"],
        "num_jds": len(ground_truth),
        "comparisons": comparisons,
    }

    DEFAULT_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    report_path = DEFAULT_OUTPUT_DIR / "evaluation_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    if save_charts:
        save_benchmark_chart(report, DEFAULT_OUTPUT_DIR / "benchmark_comparison.png")

    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate RAG profile matching accuracy and latency.")
    parser.add_argument(
        "--embedder",
        default="chroma",
        choices=("auto", "chroma", "openai", "gemini", "huggingface", "tfidf"),
    )
    parser.add_argument("--alpha", type=float, default=0.60)
    parser.add_argument("--save-charts", action="store_true", help="Save PNG benchmark chart.")
    args = parser.parse_args(argv)

    report = run_benchmark(embedder=args.embedder, alpha=args.alpha, save_charts=args.save_charts)
    print(f"\nEmbedder: {report['embedder']} | Resumes: {report['num_resumes']} | Chunks: {report['num_chunks']} | JDs: {report['num_jds']}")
    print(f"Index Build Time: {report['build_stats']['total_build_time_ms']:.1f} ms\n")
    print(f"{'Mode':<20} {'Hit@1':>7} {'Rec@5':>7} {'MRR':>7} {'NDCG@5':>8} {'Avg(ms)':>9} {'p95(ms)':>9}")
    print("-" * 74)
    for label, data in report["comparisons"].items():
        s = data["summary"]
        print(
            f"{label:<20} {s['hit_at_1']:>7.3f} {s['recall_at_5']:>7.3f} "
            f"{s['mrr']:>7.3f} {s['ndcg_at_5']:>8.3f} {s['avg_latency_ms']:>9.2f} {s['p95_latency_ms']:>9.2f}"
        )
    print(f"\nSaved JSON report to: {DEFAULT_OUTPUT_DIR / 'evaluation_report.json'}")
    if args.save_charts:
        print(f"Saved chart to:       {DEFAULT_OUTPUT_DIR / 'benchmark_comparison.png'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

