"""Programmatically build notebooks/rag_experiments.ipynb using nbformat."""

from __future__ import annotations

from pathlib import Path

import nbformat as nbf

PROJECT_DIR = Path(__file__).resolve().parent.parent
NB_PATH = PROJECT_DIR / "notebooks" / "rag_experiments.ipynb"


def build_notebook() -> Path:
    nb = nbf.v4.new_notebook()
    nb.cells = [
        nbf.v4.new_markdown_cell(
            """# RAG-Based Profile Matching — Experimentation & Analysis

This notebook explores our Milestone 2 RAG pipeline built on top of Milestone 1's `fs_tools.py` and **ChromaDB**:
1. Dataset overview (32 resumes across PDF, DOCX, TXT + 6 job descriptions)
2. Section-aware chunking & structured metadata inspection
3. Comparing embedding backends (`ChromaDB all-MiniLM-L6-v2` vs `TF-IDF+SVD`)
4. Hybrid weight (`alpha`) sweep: Semantic vs Keyword vs Hybrid
5. Retrieval accuracy (`Hit@1`, `Recall@5`, `MRR`, `NDCG@5`) & latency benchmarks
6. Sample top-K matching output with must-have filtering (`"5+ years Python, FastAPI"`)
"""
        ),
        nbf.v4.new_code_cell(
            """import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

PROJECT_DIR = Path.cwd().resolve()
if PROJECT_DIR.name == "notebooks":
    PROJECT_DIR = PROJECT_DIR.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from resume_rag import ResumeRAGPipeline, chunk_resume_by_section, extract_metadata
from job_matcher import JobMatcher
from evaluate import evaluate_mode

ground_truth = json.loads((PROJECT_DIR / "job_descriptions" / "ground_truth.json").read_text(encoding="utf-8"))
resumes = sorted((PROJECT_DIR / "resumes").iterdir())
print(f"Resumes: {len(resumes)} | Job Descriptions: {len(ground_truth)}")
pd.Series([p.suffix for p in resumes]).value_counts().rename("count").to_frame()
"""
        ),
        nbf.v4.new_markdown_cell("## 1. Build ChromaDB Vector Index & Inspect Extracted Metadata"),
        nbf.v4.new_code_cell(
            """rag = ResumeRAGPipeline(
    resumes_dir=PROJECT_DIR / "resumes",
    collection_name="notebook_chroma_rag",
    embedder_provider="chroma",
    in_memory=True,
)
build_stats = rag.build_index(reset=True)
print("ChromaDB Build Stats:", json.dumps(build_stats, indent=2))

candidates_df = pd.DataFrame(rag.list_candidates())
candidates_df[["candidate_name", "title", "experience_years", "degree_level", "skill_count", "resume_path"]].head(12)
"""
        ),
        nbf.v4.new_markdown_cell("## 2. Resume Distribution & Section-Aware Chunking Analysis"),
        nbf.v4.new_code_cell(
            """raw_meta = rag.collection.get(include=["metadatas"])["metadatas"]
section_counts = pd.Series([m["section"] for m in raw_meta]).value_counts()

fig, axes = plt.subplots(1, 3, figsize=(15, 4))
section_counts.plot(kind="bar", ax=axes[0], color="#4F46E5", title="Chunks by Resume Section")
axes[0].set_ylabel("Chunk Count")
axes[0].tick_params(axis="x", rotation=25)

candidates_df["experience_years"].plot(kind="hist", bins=8, ax=axes[1], color="#0EA5E9", edgecolor="white", title="Experience Years Distribution")
axes[1].set_xlabel("Years of Experience")

candidates_df["degree_level"].value_counts().plot(kind="bar", ax=axes[2], color="#10B981", title="Highest Degree Level")
axes[2].tick_params(axis="x", rotation=0)

plt.tight_layout()
plt.show()
"""
        ),
        nbf.v4.new_markdown_cell("## 3. Hybrid Search Weight (`alpha`) Sweep\n`score = alpha * semantic + (1 - alpha) * keyword`"),
        nbf.v4.new_code_cell(
            """matcher = JobMatcher(rag)
alphas = [0.0, 0.25, 0.4, 0.6, 0.75, 1.0]
sweep_rows = []
for a in alphas:
    res = evaluate_mode(matcher, ground_truth, mode="hybrid", alpha=a)
    row = {"alpha": a, **res["summary"]}
    sweep_rows.append(row)

sweep_df = pd.DataFrame(sweep_rows)
sweep_df
"""
        ),
        nbf.v4.new_code_cell(
            """fig, ax = plt.subplots(figsize=(8, 4))
for col, color in [("hit_at_1", "#4F46E5"), ("recall_at_5", "#0EA5E9"), ("mrr", "#10B981"), ("ndcg_at_5", "#F59E0B")]:
    ax.plot(sweep_df["alpha"], sweep_df[col], marker="o", label=col, color=color, linewidth=2)
ax.set_title("Effect of Semantic Weight (alpha) on Retrieval Accuracy")
ax.set_xlabel("alpha (0 = Keyword Only, 1 = Semantic Only)")
ax.set_ylabel("Score (0 - 1)")
ax.set_ylim(0.4, 1.05)
ax.grid(alpha=0.3)
ax.legend()
plt.tight_layout()
plt.show()
"""
        ),
        nbf.v4.new_markdown_cell("## 4. Compare ChromaDB MiniLM Embeddings vs TF-IDF+SVD Baseline"),
        nbf.v4.new_code_cell(
            """tfidf_rag = ResumeRAGPipeline(
    resumes_dir=PROJECT_DIR / "resumes",
    collection_name="notebook_tfidf_rag",
    embedder_provider="tfidf",
    in_memory=True,
)
tfidf_stats = tfidf_rag.build_index(reset=True)
tfidf_matcher = JobMatcher(tfidf_rag)

comp_rows = []
for name, m in [("ChromaDB MiniLM (Semantic)", matcher), ("ChromaDB MiniLM (Hybrid 0.6)", matcher), ("TF-IDF+SVD (Hybrid 0.6)", tfidf_matcher)]:
    mode = "semantic" if "Semantic" in name else "hybrid"
    r = evaluate_mode(m, ground_truth, mode=mode, alpha=0.60)
    comp_rows.append({"pipeline": name, **r["summary"]})

pd.DataFrame(comp_rows)
"""
        ),
        nbf.v4.new_markdown_cell("## 5. Per-JD Results & Must-Have Filtering Example"),
        nbf.v4.new_code_cell(
            """filtered_eval = evaluate_mode(matcher, ground_truth, mode="hybrid", alpha=0.60, use_filters=True)
pd.DataFrame(filtered_eval["per_jd"])[["title", "top_3", "hit_at_1", "recall_at_5", "mrr", "ndcg_at_5", "latency_ms", "qualified_count"]]
"""
        ),
        nbf.v4.new_code_cell(
            """sample_jd = (PROJECT_DIR / "job_descriptions" / "jd_senior_python_backend.txt").read_text(encoding="utf-8")
output = matcher.match(sample_jd, top_k=5, requirement_filter="5+ years Python, FastAPI")
print(json.dumps(output, indent=2))
"""
        ),
        nbf.v4.new_markdown_cell(
            """## 6. Key Takeaways
- **Section-aware chunking** keeps `Summary`, `Skills`, `Experience`, and `Education` coherent inside each vector chunk, allowing section weighting and grounded reasoning explanations.
- **Hybrid search (`alpha=0.60`)** balances semantic role understanding (e.g., matching ML/NLP/LLM synonyms) with exact skill coverage for critical technologies (`Python`, `FastAPI`, `Kubernetes`, `Kafka`).
- **ChromaDB metadata filtering** efficiently enforces hard constraints like minimum years of experience (`experience_years >= 5`) before ranking.
- **Low latency**: In-process ChromaDB retrieval + scoring completes in milliseconds per job description.
"""
        ),
    ]
    NB_PATH.parent.mkdir(parents=True, exist_ok=True)
    nbf.write(nb, str(NB_PATH))
    return NB_PATH


if __name__ == "__main__":
    path = build_notebook()
    print(f"Created notebook: {path}")

