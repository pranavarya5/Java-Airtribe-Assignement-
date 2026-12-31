# RAG-Based Profile Matching

A complete **Retrieval-Augmented Generation (RAG) & Hybrid Job Matching** system built in Python using **ChromaDB**, section-aware resume chunking, structured metadata extraction, pluggable dense embeddings, and Milestone 1's file system tools (`../llm-file-assistant/fs_tools.py`).

## Project Structure

```text
rag-profile-matching/
├── resume_rag.py                  # Part A: Ingestion, chunking, metadata extraction, embeddings & ChromaDB
├── job_matcher.py                 # Part B: Hybrid semantic + keyword matcher, 0-100 scoring, filtering & JSON
├── evaluate.py                    # Benchmark suite: Hit@1, Precision@5, Recall@5, MRR, NDCG@5 & latency
├── demo.py                        # Automated 3-4 minute video demo runner (hides .env, clears terminal)
├── notebooks/
│   └── rag_experiments.ipynb      # Executed Jupyter notebook with analysis, alpha sweep & charts
├── scripts/
│   ├── generate_dataset.py        # Generates 32 resumes (PDF/DOCX/TXT) + 6 JDs + ground_truth.json
│   └── build_notebook.py          # Reproducible builder for rag_experiments.ipynb
├── resumes/                       # 32 diverse resumes (11 PDF, 11 DOCX, 10 TXT)
├── job_descriptions/              # 6 realistic job descriptions + ground_truth.json
├── output/                        # Sample match JSON, evaluation_report.json & benchmark_comparison.png
├── tests/
│   └── test_rag_matcher.py        # Automated pytest suite
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

## Part A: RAG System Setup (`resume_rag.py`)

- **Reuses Milestone 1:** Imports `list_files` and `read_file` directly from `../llm-file-assistant/fs_tools.py` to parse PDF, DOCX (paragraphs + tables), and TXT resumes.
- **Section-Aware Chunking:** Preserves logical sections (`Summary`, `Skills`, `Experience`, `Projects`, `Education`, `Certifications`) and uses sliding overlap only inside oversized sections.
- **Metadata Extraction:** Extracts `candidate_name`, `title`, `email`, `location`, canonical `skills` (85+ skill taxonomy), `experience_years`, `education`, and `degree_level` (`PhD`, `Masters`, `Bachelors`).
- **Pluggable Embeddings:**
  - `chroma` *(default)* — local ONNX **`all-MiniLM-L6-v2`** via ChromaDB (no API key required)
  - `openai` — OpenAI `text-embedding-3-small`
  - `gemini` — Google Gemini `gemini-embedding-001` (OpenAI-compatible endpoint)
  - `huggingface` — `sentence-transformers` (optional)
  - `tfidf` — fast zero-download `scikit-learn` TF-IDF + SVD baseline
- **Vector Database:** Persistent **ChromaDB** collection with cosine similarity and metadata pre-filtering (`where={"experience_years": {"$gte": ...}}`).

## Part B: Job Matching Engine (`job_matcher.py`)

- **Hybrid Search:** Combines ChromaDB semantic chunk similarity (weighted by resume section) with critical-skill keyword overlap (`alpha=0.60` default).
- **Must-Have Filtering:** Supports both structured flags (`--min-years`, `--skills`) and natural-language filters (`--require "5+ years Python, FastAPI"`).
- **Scoring & Explainability:** Returns a **0–100 `match_score`**, `matched_skills`, `relevant_excerpts`, and grounded `reasoning` naming matched sections, skills, and experience fit.

### Output Schema
```json
{
  "job_description": "...",
  "top_matches": [
    {
      "candidate_name": "John Doe",
      "resume_path": "resumes/resume_john_doe.pdf",
      "match_score": 89,
      "matched_skills": ["Python", "FastAPI", "PostgreSQL", "AWS"],
      "relevant_excerpts": ["[Skills] ..."],
      "reasoning": "Matched across Skills, Experience section(s); covered 11/11 target skills..."
    }
  ]
}
```

## Setup & Usage

```powershell
cd rag-profile-matching
pip install -r requirements.txt

# 1. Build the ChromaDB vector index (uses local MiniLM embeddings by default)
python resume_rag.py --build

# 2. Match a job description with must-have filtering
python job_matcher.py --jd-file job_descriptions/jd_senior_python_backend.txt --require "5+ years Python, FastAPI" --output output/sample_match.json

# 3. Run retrieval accuracy & latency benchmarks + save chart
python evaluate.py --embedder chroma --save-charts

# 4. Run automated tests
pytest -v

# 5. Open the experimentation notebook
jupyter notebook notebooks/rag_experiments.ipynb

# 6. Run the record-ready demo (for your 3-4 minute video)
python demo.py
```

## Benchmark Metrics

Measured across **32 resumes (145 section-aware chunks)** and **6 job descriptions** using ChromaDB `all-MiniLM-L6-v2` embeddings:

| Mode | Hit@1 | Recall@5 | MRR | NDCG@5 | Avg Latency (ms) | p95 Latency (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Semantic Only | 1.000 | 0.925 | 1.000 | 0.950 | 712.64 | 899.60 |
| Keyword Only | 1.000 | 1.000 | 1.000 | 0.997 | 533.35 | 730.80 |
| Hybrid (`alpha=0.6`) | 1.000 | 1.000 | 1.000 | 0.997 | 562.18 | 635.56 |
| Hybrid + Filters | 1.000 | 1.000 | 1.000 | 1.000 | 638.01 | 786.85 |

*(Reproduce with `python evaluate.py --embedder chroma --save-charts`. Latency reflects local CPU ONNX query embedding + ChromaDB cosine search.)*

![Benchmark Comparison](output/benchmark_comparison.png)

## 3–4 Minute Demo Video Outline

1. Open a standalone PowerShell window inside `rag-profile-matching/` and press `Win + Shift + R` selecting **only** that window.
2. Run `python demo.py`:
   - **Step 1/5:** Project layout & dataset summary (32 resumes, 6 JDs)
   - **Step 2/5:** Automated `pytest -v` test suite
   - **Step 3/5:** Live ChromaDB vector index build + extracted metadata sample
   - **Step 4/5:** Hybrid job matching JSON output with `"5+ years Python, FastAPI"` filter
   - **Step 5/5:** Accuracy (`Hit@1`, `Recall@5`, `MRR`, `NDCG@5`) & latency metrics table
3. Optionally show `notebooks/rag_experiments.ipynb` and `output/benchmark_comparison.png` for 20–30 seconds at the end.

## Submission Checklist
- [x] `resume_rag.py` reusing Milestone 1 `fs_tools.py`
- [x] Section-aware chunking + metadata extraction + ChromaDB persistence
- [x] `job_matcher.py` hybrid search, 0–100 scoring, reasoning & must-have filters
- [x] 32 diverse resumes (PDF, DOCX, TXT) + 6 job descriptions
- [x] Jupyter notebook (`notebooks/rag_experiments.ipynb`) with charts & comparisons
- [x] Evaluation metrics (`evaluate.py`, JSON report & PNG chart)
- [x] Automated `pytest` tests
- [ ] Record 3–4 minute demo video & submit links

