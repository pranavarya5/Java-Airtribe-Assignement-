"""Part B: Hybrid semantic + keyword job matching engine backed by ResumeRAGPipeline.

Retrieves top-K matching resumes for a job description using ChromaDB vector
search combined with critical-skill keyword matching, applies must-have filters,
scores candidates on a 0-100 scale, and emits structured JSON with excerpts and
reasoning.

CLI Usage:
    python job_matcher.py --jd-file job_descriptions/jd_senior_python_backend.txt --require "5+ years Python, FastAPI"
    python job_matcher.py --jd "Looking for a Senior ML Engineer with PyTorch and RAG" --top-k 10
"""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path
from typing import Any

from resume_rag import (
    DEFAULT_CHROMA_DIR,
    DEFAULT_COLLECTION,
    DEFAULT_RESUMES_DIR,
    ResumeRAGPipeline,
    extract_skills,
)

SECTION_WEIGHTS: dict[str, float] = {
    "Skills": 1.10,
    "Experience": 1.08,
    "Summary": 1.00,
    "Projects": 0.98,
    "Education": 0.90,
    "Certifications": 0.90,
    "Header": 0.85,
}


def parse_requirement_filter(requirement: str | None) -> tuple[float | None, list[str]]:
    """Parse natural-language must-have strings like ``'5+ years Python, FastAPI'``."""
    if not requirement or not requirement.strip():
        return None, []
    years_match = re.search(r"(\d+(?:\.\d+)?)\+?\s*(?:years?|yrs?)", requirement, re.IGNORECASE)
    min_years = float(years_match.group(1)) if years_match else None
    must_skills = extract_skills(requirement)
    return min_years, must_skills


def _clean_excerpt(text: str, max_len: int = 240) -> str:
    """Trim redundant metadata prefixes and compact whitespace for readable excerpts."""
    cleaned = re.sub(r"^Candidate:[^\n]*\nSection:\s*([^\n]+)\n", r"[\1] ", text.strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 3].rstrip() + "..."


def _compute_keyword_score(
    jd_skills: list[str],
    candidate_skills: list[str],
    must_have_skills: list[str],
) -> tuple[float, list[str], list[str]]:
    """Compute critical-skill overlap score in [0, 1] along with matched & missing lists."""
    cand_set = set(candidate_skills)
    if not jd_skills:
        return 0.5, [], []

    matched = [skill for skill in jd_skills if skill in cand_set]
    missing = [skill for skill in jd_skills if skill not in cand_set]

    base_overlap = len(matched) / len(jd_skills)
    if must_have_skills:
        mh_matched = sum(1 for skill in must_have_skills if skill in cand_set)
        mh_ratio = mh_matched / len(must_have_skills)
        return (0.65 * base_overlap + 0.35 * mh_ratio), matched, missing
    return base_overlap, matched, missing


class JobMatcher:
    """Hybrid semantic + keyword candidate ranking engine on top of ``ResumeRAGPipeline``."""

    def __init__(self, rag: ResumeRAGPipeline) -> None:
        self.rag = rag

    def match(
        self,
        job_description: str,
        top_k: int = 10,
        alpha: float = 0.60,
        must_have_skills: list[str] | None = None,
        min_experience_years: float | None = None,
        requirement_filter: str | None = None,
        mode: str = "hybrid",
    ) -> dict[str, Any]:
        """Rank top-K resumes for a job description.

        Args:
            job_description: Free-text job description.
            top_k: Number of top unique candidates to return (default: 10).
            alpha: Weight given to semantic similarity vs keyword overlap in hybrid mode
                (``0.0`` = keyword only, ``1.0`` = semantic only, default ``0.60``).
            must_have_skills: Explicit list of required canonical skills.
            min_experience_years: Minimum required years of experience (pre-filtered in ChromaDB).
            requirement_filter: Optional natural-language filter e.g. ``"5+ years Python"``.
            mode: One of ``"hybrid"``, ``"semantic"``, or ``"keyword"``.

        Returns:
            Structured dict matching the assignment output schema::

                {
                  "job_description": "...",
                  "top_matches": [
                    {
                      "candidate_name": "...",
                      "resume_path": "...",
                      "match_score": 92,
                      "matched_skills": [...],
                      "relevant_excerpts": [...],
                      "reasoning": "..."
                    }
                  ],
                  ...
                }
        """
        t0 = time.perf_counter()
        if not job_description or not job_description.strip():
            raise ValueError("job_description must be a non-empty string.")

        parsed_years, parsed_skills = parse_requirement_filter(requirement_filter)
        effective_min_years = (
            min_experience_years if min_experience_years is not None else parsed_years
        )
        effective_must_skills = list(
            dict.fromkeys((must_have_skills or []) + parsed_skills)
        )

        jd_skills = extract_skills(job_description)
        for skill in effective_must_skills:
            if skill not in jd_skills:
                jd_skills.append(skill)

        # Pull enough chunks from ChromaDB to cover all candidate profiles
        total_chunks = self.rag.collection.count()
        chunk_hits = self.rag.query_chunks(
            query_text=job_description,
            n_results=max(top_k * 8, total_chunks),
            min_experience_years=effective_min_years,
        )

        # Group retrieved chunks by candidate resume
        by_candidate: dict[str, dict[str, Any]] = {}
        for hit in chunk_hits:
            meta = hit["metadata"]
            path_key = str(meta.get("resume_path", ""))
            if not path_key:
                continue
            section = str(meta.get("section", "Summary"))
            weighted_sim = hit["similarity"] * SECTION_WEIGHTS.get(section, 1.0)
            weighted_sim = min(1.0, weighted_sim)

            bucket = by_candidate.setdefault(
                path_key,
                {
                    "metadata": meta,
                    "chunks": [],
                },
            )
            bucket["chunks"].append(
                {
                    "section": section,
                    "similarity": hit["similarity"],
                    "weighted_sim": weighted_sim,
                    "text": hit["text"],
                }
            )

        ranked_matches: list[dict[str, Any]] = []
        effective_alpha = 1.0 if mode == "semantic" else (0.0 if mode == "keyword" else max(0.0, min(1.0, alpha)))

        for resume_path, bucket in by_candidate.items():
            meta = bucket["metadata"]
            cand_skills = [s.strip() for s in str(meta.get("skills", "")).split(",") if s.strip()]
            cand_skills_lower = {s.lower() for s in cand_skills}
            exp_years = float(meta.get("experience_years", 0.0))

            # Enforce strict must-have skill requirements
            if effective_must_skills and not all(
                req.lower() in cand_skills_lower for req in effective_must_skills
            ):
                continue

            chunks_sorted = sorted(bucket["chunks"], key=lambda c: c["weighted_sim"], reverse=True)
            top_sims = [c["weighted_sim"] for c in chunks_sorted[:2]]
            semantic_score = (
                0.65 * top_sims[0] + 0.35 * (sum(top_sims) / len(top_sims))
                if top_sims
                else 0.0
            )
            keyword_score, matched_skills, missing_skills = _compute_keyword_score(
                jd_skills, cand_skills, effective_must_skills
            )

            # Small experience-alignment bonus (up to +0.06)
            exp_bonus = 0.0
            if effective_min_years and effective_min_years > 0:
                if exp_years >= effective_min_years:
                    exp_bonus = min(0.06, 0.03 + 0.008 * (exp_years - effective_min_years))
            else:
                exp_bonus = min(0.04, exp_years * 0.005)

            combined = (
                effective_alpha * semantic_score
                + (1.0 - effective_alpha) * keyword_score
                + (exp_bonus if mode != "keyword" else 0.0)
            )
            match_score = int(round(max(0.0, min(1.0, combined)) * 100))

            matched_sections = list(dict.fromkeys(c["section"] for c in chunks_sorted[:3]))
            relevant_excerpts = [_clean_excerpt(c["text"]) for c in chunks_sorted[:2]]

            reasoning_parts = [
                f"Matched across {', '.join(matched_sections)} section(s)"
            ]
            if matched_skills:
                reasoning_parts.append(
                    f"covered {len(matched_skills)}/{len(jd_skills)} target skills ({', '.join(matched_skills[:6])})"
                )
            if missing_skills:
                reasoning_parts.append(f"missing {', '.join(missing_skills[:4])}")
            if effective_min_years:
                reasoning_parts.append(
                    f"{exp_years:g} yrs experience meets {effective_min_years:g}+ yrs requirement"
                )
            else:
                reasoning_parts.append(f"{exp_years:g} yrs experience")
            reasoning = "; ".join(reasoning_parts) + "."

            ranked_matches.append(
                {
                    "candidate_name": str(meta.get("candidate_name", "Unknown")),
                    "resume_path": resume_path,
                    "match_score": match_score,
                    "matched_skills": matched_skills,
                    "relevant_excerpts": relevant_excerpts,
                    "reasoning": reasoning,
                    "experience_years": exp_years,
                    "education": str(meta.get("education", "")),
                    "semantic_score": round(semantic_score * 100, 1),
                    "keyword_score": round(keyword_score * 100, 1),
                    "matched_sections": matched_sections,
                }
            )

        ranked_matches.sort(
            key=lambda m: (m["match_score"], m["keyword_score"], m["semantic_score"]),
            reverse=True,
        )
        latency_ms = round((time.perf_counter() - t0) * 1000, 2)

        return {
            "job_description": job_description.strip(),
            "top_matches": ranked_matches[:top_k],
            "filters_applied": {
                "mode": mode,
                "alpha": effective_alpha,
                "min_experience_years": effective_min_years,
                "must_have_skills": effective_must_skills,
                "jd_extracted_skills": jd_skills,
            },
            "total_qualified_candidates": len(ranked_matches),
            "latency_ms": latency_ms,
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Match a job description against indexed resumes.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--jd", help="Job description text string.")
    group.add_argument("--jd-file", help="Path to a job description text file.")
    parser.add_argument("--top-k", type=int, default=10, help="Number of top matches (default: 10).")
    parser.add_argument("--alpha", type=float, default=0.60, help="Hybrid semantic weight (default: 0.60).")
    parser.add_argument(
        "--mode",
        choices=("hybrid", "semantic", "keyword"),
        default="hybrid",
        help="Retrieval mode (default: hybrid).",
    )
    parser.add_argument(
        "--require",
        default=None,
        help="Natural-language must-have filter, e.g. '5+ years Python, FastAPI'.",
    )
    parser.add_argument("--min-years", type=float, default=None, help="Minimum years of experience.")
    parser.add_argument(
        "--skills",
        default=None,
        help="Comma-separated must-have skills, e.g. 'Python,FastAPI'.",
    )
    parser.add_argument("--resumes-dir", default=str(DEFAULT_RESUMES_DIR))
    parser.add_argument("--chroma-dir", default=str(DEFAULT_CHROMA_DIR))
    parser.add_argument("--collection", default=DEFAULT_COLLECTION)
    parser.add_argument(
        "--embedder",
        default="auto",
        choices=("auto", "chroma", "openai", "gemini", "huggingface", "tfidf"),
    )
    parser.add_argument("--output", default=None, help="Optional JSON file path to save output.")
    args = parser.parse_args(argv)

    jd_text = args.jd if args.jd else Path(args.jd_file).read_text(encoding="utf-8")
    must_skills = (
        [s.strip() for s in args.skills.split(",") if s.strip()] if args.skills else None
    )

    rag = ResumeRAGPipeline(
        resumes_dir=args.resumes_dir,
        chroma_dir=args.chroma_dir,
        collection_name=args.collection,
        embedder_provider=args.embedder,
    )
    if rag.collection.count() == 0:
        rag.build_index(reset=True)

    matcher = JobMatcher(rag)
    result = matcher.match(
        job_description=jd_text,
        top_k=args.top_k,
        alpha=args.alpha,
        must_have_skills=must_skills,
        min_experience_years=args.min_years,
        requirement_filter=args.require,
        mode=args.mode,
    )

    formatted = json.dumps(result, indent=2)
    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(formatted + "\n", encoding="utf-8")
    print(formatted)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

